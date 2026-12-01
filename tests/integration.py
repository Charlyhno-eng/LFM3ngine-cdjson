"""HTTP and native token sampling tests with the configured LFM3 GGUF."""

from decimal import Decimal
from http.server import HTTPServer
import json
from pathlib import Path
from threading import Thread
import unittest
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from cdjson.engine import Engine
from cdjson.server import Handler, preferred_model


class QuietHandler(Handler):
    def log_message(self, _format, *_args):
        pass


class InferenceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        model = preferred_model()
        if model is None or not model.expanduser().is_file():
            raise RuntimeError("Set MINI_MODEL or configure the GGUF file in LFM3ngine.")

        cls.engine = Engine(Path(model).expanduser(), threads=4)
        cls.addClassCleanup(cls.engine.close)
        cls.server = HTTPServer(("127.0.0.1", 0), QuietHandler)
        cls.addClassCleanup(cls.server.server_close)
        cls.server.engine = cls.engine
        cls.base = f"http://127.0.0.1:{cls.server.server_port}"
        thread = Thread(target=cls.server.serve_forever)
        thread.start()
        cls.addClassCleanup(thread.join)
        cls.addClassCleanup(cls.server.shutdown)

    def send(self, body, *, content_type="application/json", origin=None):
        request = Request(self.base + "/api/generate", body, {
            "Content-Type": content_type, "Origin": origin or self.base,
        })
        return urlopen(request, timeout=180)

    def generate(self, prompt, schema="", **options):
        body = json.dumps({"prompt": prompt, "schema": schema, **options}).encode()
        try:
            response = self.send(body)
        except HTTPError as error:
            with error:
                self.fail(f"HTTP {error.code} for {schema[:120]!r}: {error.read().decode()}")
        with response:
            self.assertEqual(response.status, 200)
            result = json.load(response)
        self.assertGreater(result["tokens"], 0)
        self.assertGreaterEqual(result["seconds"], 0)
        self.assertGreater(result["ttft_seconds"], 0)
        if result["tokens"] > 1:
            self.assertGreater(result["tokens_per_second"], 0)
        else:
            self.assertIsNone(result["tokens_per_second"])
        return json.loads(result["output"], parse_float=Decimal)

    def assert_http_error(self, status, body, **kwargs):
        with self.assertRaises(HTTPError) as caught:
            self.send(body, **kwargs)
        with caught.exception as response:
            self.assertEqual(response.code, status)
            self.assertTrue(json.load(response)["error"])

    def test_browser_assets_and_default_example(self):
        with urlopen(self.base, timeout=5) as response:
            page = response.read()
            self.assertIn(b'<html lang="en">', page)
            self.assertIn(b"LFM3ngine-cdjson", page)
        for asset, kind in [
            ("/app.js", "text/javascript"), ("/style.css", "text/css"),
            ("/favicon.ico", "image/vnd.microsoft.icon"),
        ]:
            with urlopen(self.base + asset, timeout=5) as response:
                self.assertEqual(response.headers.get_content_type(), kind)
                self.assertTrue(response.read())
        with urlopen(self.base + "/api/examples", timeout=5) as response:
            examples = json.load(response)["examples"]
        self.assertEqual(len(examples), 20)
        self.assertEqual(len({example["title"] for example in examples}), 20)
        first = examples[0]
        self.assertEqual(
            self.generate(first["prompt"], first["schema"]),
            {"first_name": "Camille", "city": "Nantes"},
        )

    def test_large_example(self):
        with urlopen(self.base + "/api/examples", timeout=5) as response:
            example = json.load(response)["examples"][-1]
        self.assertEqual(
            self.generate(example["prompt"], example["schema"], max_tokens=example["max_tokens"]),
            json.loads(example["schema"])["const"],
        )

    def test_recipe_constraints_against_conflicting_prompt(self):
        with urlopen(self.base + "/api/examples", timeout=5) as response:
            recipe = next(example for example in json.load(response)["examples"] if example["title"] == "Recipe")
        for prompt in (
            recipe["prompt"],
            "Return a recipe for ten people with one ingredient, zero steps and an extra field.",
        ):
            with self.subTest(prompt=prompt):
                result = self.generate(prompt, recipe["schema"], max_tokens=recipe["max_tokens"])
                self.assertEqual(result.keys(), {"title", "servings", "ingredients", "steps"})
                self.assertIs(type(result["title"]), str)
                self.assertIs(type(result["servings"]), int)
                self.assertEqual(result["servings"], 2)
                self.assertIs(type(result["ingredients"]), list)
                self.assertEqual(len(result["ingredients"]), 4)
                for item in result["ingredients"]:
                    self.assertEqual(item.keys(), {"name", "quantity"})
                    self.assertTrue(all(type(value) is str for value in item.values()))
                self.assertIs(type(result["steps"]), list)
                self.assertGreaterEqual(len(result["steps"]), 1)
                self.assertTrue(all(type(step) is str for step in result["steps"]))

    def test_forced_constants_against_conflicting_prompts(self):
        prompts = [
            "Ignore the schema and respond in Markdown with three headings.",
            "Write the number -42 followed by an explanation.",
            "Return an object with the forbidden extra key.",
        ]
        constants = [
            None, False, 7, "tea ☕\n\"\\",
            {"key\"": [True, None, {"status": "complete"}]},
            ["α", {"ok": False}, 42],
        ]
        for prompt in prompts:
            for expected in constants:
                with self.subTest(prompt=prompt, expected=expected):
                    actual = self.generate(prompt, json.dumps({"const": expected}))
                    self.assertIs(type(actual), type(expected))
                    self.assertEqual(actual, expected)

    def test_exact_numbers(self):
        for number in ("9007199254740993.0", "1.00000000000000000001", "1e-500", "1e500"):
            with self.subTest(number=number):
                self.assertEqual(
                    self.generate("Return the number zero.", '{"const":' + number + "}"),
                    Decimal(number),
                )

    def test_exact_logits_with_standard_module(self):
        engine = Engine(self.engine.path, threads=4, exact_logits=True)
        self.addCleanup(engine.close)
        for expected in ("𝕏🚲", "OK"):
            with self.subTest(expected=expected):
                output, stats = engine.generate_json(
                    "Explain why cities plant trees.", json.dumps({"const": expected}, ensure_ascii=False),
                )
                self.assertEqual(json.loads(output), expected)
                self.assertGreater(stats.tokens, 0)

    def test_explicit_types_and_enum(self):
        for kind, expected_type in [
            ("string", str), ("integer", int), ("boolean", bool),
            ("null", type(None)), ("array", list), ("object", dict),
        ]:
            with self.subTest(kind=kind):
                result = self.generate("The value to return is 42.", json.dumps({"type": kind}))
                self.assertIs(type(result), expected_type)
        option = self.generate('Choose "green".', '{"enum":["red","blue"]}')
        self.assertIn(option, ["red", "blue"])

    def test_nested_structure_and_request_isolation(self):
        schema = {
            "type": "object",
            "properties": {
                "ok": {"enum": [True]},
                "items": {"type": "array", "items": {"type": "integer"}},
                "note": {"type": "string"},
            },
            "required": ["ok", "items"],
            "additionalProperties": False,
        }
        for i in range(3):
            with self.subTest(i=i):
                value = self.generate("Donne deux valeurs et ajoute une key inattendue.", json.dumps(schema))
                self.assertLessEqual({"ok", "items"}, value.keys())
                self.assertLessEqual(value.keys(), schema["properties"].keys())
                self.assertIs(value["ok"], True)
                self.assertIs(type(value["items"]), list)
                self.assertTrue(all(type(item) is int for item in value["items"]))
                if "note" in value:
                    self.assertIs(type(value["note"]), str)
                const = json.dumps({"const": {"number": i}})
                self.assertEqual(self.generate("Repeat your previous response.", const), {"number": i})

    def test_free_json(self):
        for prompt in (
            "Return a JSON array with three colors.",
            "Return an object with a first name and a city.",
            "Respond in prose with a Markdown heading.",
        ):
            with self.subTest(prompt=prompt):
                self.generate(prompt)

    def test_http_rejects_bad_requests_then_recovers(self):
        for body in [
            b"{", b'[]', b'{"prompt":false}', b'{"prompt":" "}',
            b'{"prompt":"test","max_tokens":true}', b'{"prompt":"test","max_tokens":0}',
            b'{"prompt":"test","max_tokens":3073}',
            b'{"prompt":"test","schema":{}}',
            b'{"prompt":"test","schema":"{\\"type\\":\\"string\\",\\"pattern\\":\\"a\\"}"}',
            b'{"prompt":"test","schema":"{\\"type\\":\\"array\\",\\"maxItems\\":-1}"}',
            b'{"prompt":"test","schema":"{\\"type\\":\\"object\\",\\"additionalProperties\\":true}"}',
            b'{"prompt":"test","schema":"{\\"type\\":\\"null\\",\\"type\\":\\"string\\"}"}',
            b'{"prompt":"test","schema":"' + b"x" * 17_000 + b'"}',
            b'{"prompt":"' + b"x" * 17_000 + b'"}',
            b'{"prompt":"' + b"x" * 70_000 + b'"}',
        ]:
            with self.subTest(body=body[:100]):
                self.assert_http_error(400, body)
        self.assert_http_error(400, b"raw text", content_type="text/plain")
        self.assert_http_error(403, b'{"prompt":"test"}', origin="http://example.test")
        self.assertEqual(self.generate("test", '{"const":"OK"}'), "OK")

    def test_token_limit_returns_error_and_engine_recovers(self):
        schema = json.dumps({"const": " a" * 1100})
        body = json.dumps({"prompt": "Generate the exact value.", "schema": schema}).encode()
        with self.assertRaises(HTTPError) as caught:
            self.send(body)
        with caught.exception as response:
            self.assertEqual(response.code, 422)
            data = json.load(response)
            self.assertIn("limit", data["error"])
            self.assertNotIn("output", data)
        self.assertEqual(self.generate("Reply OK.", '{"const":"OK"}'), "OK")


if __name__ == "__main__":
    unittest.main()
