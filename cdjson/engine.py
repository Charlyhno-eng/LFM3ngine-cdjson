"""Reusable Python bindings for the standard LFM3ngine module."""

import ctypes as c
import os
from pathlib import Path
from threading import Lock

from .build import LIBRARY
from .grammar import json_grammar, parse_json

DEFAULT_MAX_TOKENS = 1024
MAX_TOKENS = 3072
BUILD_REQUIRED = "Select an LFM3ngine checkout or build the module with python -m cdjson.build."
MINI_DONE = 0


class Options(c.Structure):
    _fields_ = [
        ("model_path", c.c_char_p),
        ("threads", c.c_int),
        ("context", c.c_int),
        ("max_tokens", c.c_int),
        ("seed", c.c_uint32),
        ("greedy", c.c_bool),
        ("quiet_backend", c.c_bool),
    ]


class Stats(c.Structure):
    _fields_ = [
        ("tokens", c.c_int),
        ("tokens_per_second", c.c_double),
        ("first_seconds", c.c_double),
    ]


Output = c.CFUNCTYPE(None, c.c_void_p, c.c_size_t, Stats, c.c_void_p)


class Result(c.Structure):
    _fields_ = [
        ("status", c.c_int),
        ("stats", Stats),
        ("context_reset", c.c_bool),
        ("error", c.c_char_p),
    ]


# Mirror engine.h and app/engine_module.h from the Linux C module.
class EngineApi(c.Structure):
    _fields_ = [
        ("open", c.CFUNCTYPE(c.c_void_p, c.POINTER(Options), c.POINTER(c.c_bool), c.POINTER(c.c_char_p))),
        ("close", c.CFUNCTYPE(None, c.c_void_p)),
        ("reset", c.CFUNCTYPE(None, c.c_void_p)),
        ("status", c.c_void_p),
        ("generate", c.c_void_p),
    ]


class EngineApiV4(c.Structure):
    _fields_ = [
        ("base", EngineApi),
        ("generate_grammar", c.CFUNCTYPE(
            Result, c.c_void_p, c.c_char_p, c.c_char_p, c.c_int, c.c_bool,
            c.POINTER(c.c_bool), Output, c.c_void_p,
        )),
    ]


class Engine:
    def __init__(self, path: Path | None, threads: int = 0, *, library: Path = LIBRARY,
                 exact_logits: bool = False):
        self.path = Path(path).expanduser() if path is not None else None
        self.threads = threads
        self.exact_logits = exact_logits
        self.handle = None
        self.lock = Lock()
        library = Path(library).resolve()
        if not library.is_file():
            raise RuntimeError(BUILD_REQUIRED)
        self.lib = c.CDLL(str(library))
        try:
            self.api = EngineApiV4.in_dll(self.lib, "mini_engine_api_v4")
        except ValueError as error:
            raise RuntimeError("Use an LFM3ngine checkout that exports mini_engine_api_v4 (d996790 or later).") from error

    def generate_json(self, prompt: str, schema: str = "", *, max_tokens: int = DEFAULT_MAX_TOKENS):
        """Generate JSON from schema text and return its original text and native statistics."""
        if not isinstance(prompt, str) or not prompt.strip() or "\0" in prompt:
            raise ValueError("Enter a prompt.")
        if len(prompt.encode()) > 16_384:
            raise ValueError("The prompt exceeds 16 KiB.")
        if not isinstance(schema, str) or len(schema.encode()) > 16_384:
            raise ValueError("The schema must be a string of at most 16 KiB.")
        grammar = json_grammar(schema)
        instruction = f"Respond with JSON only.\n\n{prompt}"
        if schema.strip():
            instruction += f"\n\nFollow this JSON schema:\n{schema}"
        output, stats = self.generate(instruction, grammar, max_tokens=max_tokens)
        try:
            parse_json(output)
        except (ValueError, RecursionError) as error:
            raise RuntimeError(f"The engine returned invalid JSON: {error}") from error
        return output, stats

    def generate(self, prompt, grammar, *, max_tokens=DEFAULT_MAX_TOKENS):
        if type(max_tokens) is not int or not 1 <= max_tokens <= MAX_TOKENS:
            raise ValueError(f"max_tokens must be an integer between 1 and {MAX_TOKENS}.")
        cancel = c.c_bool(False)
        with self.lock:
            if self.handle is None:
                if self.path is None:
                    raise RuntimeError("Set the GGUF path in LFM3ngine or start the server with --model or MINI_MODEL.")
                error = c.c_char_p()
                options = Options(
                    model_path=os.fsencode(self.path), threads=self.threads,
                    context=8192, max_tokens=MAX_TOKENS, greedy=True,
                )
                self.handle = self.api.base.open(c.byref(options), c.byref(cancel), c.byref(error))
                if self.handle is None:
                    raise RuntimeError(error.value.decode())

            chunks = bytearray()

            @Output
            def receive(piece, length, _stats, _data):
                chunks.extend(c.string_at(piece, length))

            self.api.base.reset(self.handle)
            result = self.api.generate_grammar(
                self.handle, prompt.encode(), grammar.encode(), max_tokens,
                self.exact_logits, c.byref(cancel), receive, None,
            )
            if result.error is not None:
                raise RuntimeError(result.error.decode())
            if result.status != MINI_DONE:
                raise RuntimeError("Generation reached its token limit before completing the JSON.")
            return chunks.decode(), result.stats

    def close(self):
        with self.lock:
            if self.handle is not None:
                self.api.base.close(self.handle)
                self.handle = None
