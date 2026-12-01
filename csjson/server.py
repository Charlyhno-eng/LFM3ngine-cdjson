"""Serve the local HTML interface and the constrained generation endpoint."""

import argparse
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
import os
from pathlib import Path
from time import perf_counter

from .build import LIBRARY, ROOT, SOURCE_PATH, prepare_build
from .engine import BUILD_REQUIRED, DEFAULT_MAX_TOKENS, Engine
from .examples import EXAMPLES
from .grammar import parse_json

ASSETS = {
    "/": ("index.html", "text/html"),
    "/app.js": ("app.js", "text/javascript"),
    "/style.css": ("style.css", "text/css"),
    "/favicon.ico": ("favicon.ico", "image/vnd.microsoft.icon"),
}


class Handler(BaseHTTPRequestHandler):
    def respond(self, status, content_type, body):
        self.send_response(status)
        if content_type.startswith("text/") or content_type == "application/json":
            content_type += "; charset=utf-8"
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def json_response(self, status, **data):
        self.respond(status, "application/json", json.dumps(data).encode())

    def do_GET(self):
        if self.path == "/api/engine":
            if self.check_local_request():
                self.json_response(
                    HTTPStatus.OK, source=getattr(self.server, "engine_source", ""),
                    ready=self.server.engine is not None,
                )
            return
        if self.path == "/api/examples":
            self.json_response(HTTPStatus.OK, examples=EXAMPLES)
            return
        asset = ASSETS.get(self.path)
        if asset is None:
            self.send_error(HTTPStatus.NOT_FOUND)
            return
        filename, content_type = asset
        self.respond(HTTPStatus.OK, content_type, (ROOT / "web" / filename).read_bytes())

    def check_local_request(self):
        expected_host = f"127.0.0.1:{self.server.server_port}"
        host = self.headers.get("Host")
        origin = self.headers.get("Origin")
        if host == expected_host and origin in (None, f"http://{expected_host}"):
            return True
        self.json_response(HTTPStatus.FORBIDDEN, error="Use the local address displayed when the server starts.")
        return False

    def do_POST(self):
        if self.path not in ("/api/generate", "/api/engine"):
            self.send_error(HTTPStatus.NOT_FOUND)
            return
        if not self.check_local_request():
            return
        try:
            if self.headers.get_content_type() != "application/json":
                raise ValueError("Send an application/json request body.")
            length = int(self.headers.get("Content-Length", "0"))
            if not 0 < length <= 65_536:
                raise ValueError("The request must be between 1 and 65,536 bytes.")
            self.connection.settimeout(10)
            data = parse_json(self.rfile.read(length).decode())
            if not isinstance(data, dict):
                raise ValueError("The request body must be a JSON object.")
            if self.path == "/api/engine":
                self.configure_engine(data)
            else:
                self.generate_json(data)
        except (ValueError, RecursionError, TimeoutError) as error:
            self.json_response(HTTPStatus.BAD_REQUEST, error=str(error))

    def configure_engine(self, data):
        source = data.get("source")
        if not isinstance(source, str) or not source.strip() or "\0" in source:
            raise ValueError("Enter the path to the LFM3ngine checkout.")
        try:
            checkout = Path(source).expanduser().resolve()
            with prepare_build(checkout) as library:
                # The candidate has its own path, so dlopen can distinguish it
                # from a previous build already mapped by this process.
                engine = Engine(self.server.model, self.server.threads, library=library)
        except (OSError, RuntimeError) as error:
            self.json_response(HTTPStatus.UNPROCESSABLE_ENTITY, error=str(error))
            return
        previous = self.server.engine
        self.server.engine = engine
        self.server.engine_source = str(checkout)
        if previous is not None:
            previous.close()
        self.json_response(HTTPStatus.OK, source=str(checkout), ready=True)

    def generate_json(self, data):
        engine = self.server.engine
        if engine is None:
            raise ValueError(getattr(self.server, "engine_issue", BUILD_REQUIRED))
        start = perf_counter()
        try:
            result, stats = engine.generate_json(
                data.get("prompt"), data.get("schema", ""), max_tokens=data.get("max_tokens", DEFAULT_MAX_TOKENS),
            )
        except (RuntimeError, OSError) as error:
            self.json_response(HTTPStatus.UNPROCESSABLE_ENTITY, error=str(error))
            return
        self.json_response(
            HTTPStatus.OK,
            output=result,
            tokens=stats.tokens,
            seconds=round(perf_counter() - start, 2),
            ttft_seconds=stats.first_seconds,
            tokens_per_second=stats.tokens_per_second if stats.tokens > 1 else None,
        )


def preferred_model():
    override = os.environ.get("MINI_MODEL")
    if override:
        return Path(override)
    config = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
    for directory in ("LFM3ngine", "mini-inference"):
        try:
            return Path((config / directory / "model-path").read_text().strip())
        except FileNotFoundError:
            continue
    return None


def main():
    parser = argparse.ArgumentParser(description="Local JSON generation with LFM3ngine")
    parser.add_argument("--model", type=Path, default=preferred_model(), help="Path to the LFM3 GGUF file")
    parser.add_argument("--threads", type=int, default=0, help="0 selects the thread count automatically")
    parser.add_argument("--port", type=int, default=8765)
    options = parser.parse_args()
    model = options.model.expanduser() if options.model else None
    if model is not None and not model.is_file():
        parser.error("Specify an LFM3 GGUF file with --model or MINI_MODEL.")
    if not 0 <= options.threads <= 256:
        parser.error("--threads must be between 0 and 256.")
    if not 1 <= options.port <= 65535:
        parser.error("--port must be between 1 and 65535.")

    with HTTPServer(("127.0.0.1", options.port), Handler) as server:
        server.model = model
        server.threads = options.threads
        server.engine = None
        server.engine_source = SOURCE_PATH.read_text() if SOURCE_PATH.is_file() else ""
        server.engine_issue = BUILD_REQUIRED
        if LIBRARY.is_file():
            try:
                server.engine = Engine(model, options.threads)
            except (RuntimeError, OSError) as error:
                server.engine_issue = str(error)
        print(f"http://127.0.0.1:{options.port}", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
        finally:
            if server.engine is not None:
                server.engine.close()


if __name__ == "__main__":
    main()
