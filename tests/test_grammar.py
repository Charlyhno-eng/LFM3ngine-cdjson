"""Model-free acceptance tests against LFM3ngine's actual GBNF implementation."""

import ctypes
from itertools import combinations
import json
import random
import subprocess
import unittest

from csjson.build import BUILD
from csjson.grammar import json_grammar


class GrammarTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not (BUILD / "CMakeCache.txt").is_file():
            raise RuntimeError("Run uv run python -m csjson.build before running the tests.")
        subprocess.run(["cmake", "--build", str(BUILD), "--target", "csjson-grammar-probe"],
                       check=True, stdout=subprocess.DEVNULL)
        cls.lib = ctypes.CDLL(str(BUILD / "csjson-grammar-probe.so"))
        cls.lib.csjson_grammar_accepts.argtypes = [
            ctypes.c_char_p, ctypes.POINTER(ctypes.c_uint32), ctypes.c_size_t,
        ]
        cls.lib.csjson_grammar_accepts.restype = ctypes.c_int

    def assert_acceptance(self, grammar, examples, expected):
        for example in examples:
            with self.subTest(example=example):
                chars = (ctypes.c_uint32 * len(example))(*map(ord, example))
                result = self.lib.csjson_grammar_accepts(grammar, chars, len(example))
                self.assertEqual(result, expected, "1 = accepted, 0 = rejected, -1 = invalid grammar")

    def check(self, schema, accepted, rejected):
        grammar = json_grammar(schema).encode()
        self.assert_acceptance(grammar, accepted, 1)
        self.assert_acceptance(grammar, rejected, 0)

    def test_json_without_schema(self):
        self.check("", [
            "0", "-0", "10", "-0.1", "1e2", "1E+2", "0e-2", "true", "false", "null",
            '""', '"tea ☕ 漢字"', r'"\u00e9\uD83D\uDC08"', r'"\"\\\/\b\f\n\r\t"',
            '[]', '{}', ' {"a": [1,true,{"b":null}]}\n', "\t[\r]\n",
        ], [
            "", " ", "undefined", "True", "TRUE", "Null", "+1", "01", "-01", "1.",
            ".1", "1e", "1e+", "--1", "0x10", "NaN", "Infinity", 'null true', "0\u00a0",
            '"a\nb"', '"a\x00b"', '"a\x1fb"', r'"\q"', r'"\u11"', r'"\u00x0"',
            '"unterminated', "'a'", '[1,]', '[,1]', '[1 2]', '["a"', '{"a":}',
            '{"a" 1}', '{"a":1,}', '{a:1}', '{"a":1}x', '[]{}', 'null\x00',
            '```json\n{}\n```',
        ])

    def test_scalar_types(self):
        for kind, accepted, rejected in [
            ("string", ['"123"', '"null"', '""'], ['123', 'null', '[]']),
            ("boolean", ["true", "false"], ["0", '"true"', "True", "null"]),
            ("null", ["null"], ['"null"', "false", "[]"]),
            ("integer", ["0", "-2", "123456789012345678901234567890"], ["0.0", "1e2", "01", "true"]),
            ("number", ["1", "-0.5", "1E+02", "1e9999"], ['"1"', "1.", "NaN", "false"]),
        ]:
            with self.subTest(kind=kind):
                self.check(json.dumps({"type": kind}), accepted, rejected)

    def test_all_optional_property_combinations(self):
        fields = [f"field{i}" for i in range(7)]
        required = {fields[2], fields[5]}
        grammar = json_grammar(json.dumps({
            "type": "object",
            "properties": dict.fromkeys(fields, {"type": "integer"}),
            "required": sorted(required),
            "additionalProperties": False,
        })).encode()
        for size in range(len(fields) + 1):
            for keys in combinations(fields, size):
                value = dict.fromkeys(keys, 1)
                self.assert_acceptance(
                    grammar, [json.dumps(value)], int(required.issubset(keys))
                )
        self.assert_acceptance(grammar, [
            '{"field5":1,"field2":1}', '{"field2":1,"field5":1,"extra":2}',
            '{"field2":1,"field2":1,"field5":1}', '{"field2":false,"field5":1}',
            '{"field2":1,"field5":1,}', '{"field2":1,"field5":1} true',
        ], 0)

    def test_nested_schema_and_escaped_keys(self):
        schema = {
            "type": "array", "items": {
                "type": "object", "properties": {
                    'résumé"\\\n🐈': {"type": "array", "items": {"enum": [True, None, "yes"]}},
                    "meta": {"type": "object", "properties": {}},
                }, "required": ['résumé"\\\n🐈'],
            },
        }
        def encoded(values, **other):
            return json.dumps([{'résumé"\\\n🐈': values, **other}], ensure_ascii=False)

        self.check(json.dumps(schema), [
            "[]", encoded([]), encoded([True, None, "yes"], meta={}),
            encoded([True])[:-1] + "," + encoded(["yes"])[1:],
        ], [
            "{}", "[{}]", "[null]", encoded(True), encoded([False]), encoded(["Yes"]),
            encoded([1]), encoded([True], meta={"extra": True}), encoded([], extra=True),
        ])

    def test_enum_and_const_exact_literals(self):
        self.check('{"enum":[true,1,"1",null,["é"],{"k":"x"}]}',
                   ['true', '1', '"1"', 'null', '["é"]', '{"k":"x"}'],
                   ['false', '0', '1.0', '""', '["e"]', '{"k":"x","x":0}'])
        self.check('{"const":{"x":9007199254740993.0,"tiny":[1e-500,1E+500]}}',
                   ['{"x":9007199254740993.0,"tiny":[1e-500,1E+500]}'],
                   ['{"x":9007199254740992.0,"tiny":[0,1E+500]}', '{"x":9007199254740993.0}'])
        self.check(r'{"const":"\u0000\b\t\r\n\\\""}',
                   [json.dumps("\0\b\t\r\n\\\"")], ['"\0"', '""'])

    def test_unrestricted_subschema(self):
        self.check('{"type":"array","items":{}}',
                   ['[]', '[{},1,true,null,["é"]]'], ['{}', '[1,,2]', '[1] []'])
        self.check('{"type":"object","properties":{"a":{}},"additionalProperties":true}',
                   ['{}', '{"a": [{"b":null}]}'], ['{"b":1}', '{"a":}'])

    def test_random_json_and_malformed_mutations(self):
        rng = random.Random(351)
        grammar = json_grammar("").encode()

        def value(depth):
            scalars = [None, True, False, rng.randint(-10**30, 10**30),
                       rng.uniform(-1000, 1000), ''.join(rng.choices('az"\\\n🐈\0\f', k=8))]
            if depth and rng.random() < 0.6:
                slots = [value(depth - 1) for _ in range(rng.randrange(5))]
                return slots if rng.random() < 0.5 else {f"k{i}é": v for i, v in enumerate(slots)}
            return rng.choice(scalars)

        samples = [json.dumps(value(4), ensure_ascii=bool(i % 2)) for i in range(160)]
        self.assert_acceptance(grammar, samples, 1)
        self.assert_acceptance(grammar, (f"[{sample},]" for sample in samples), 0)
        self.assert_acceptance(grammar, (sample + " true" for sample in samples), 0)


class SchemaValidationTests(unittest.TestCase):
    def test_rejects_bad_schemas(self):
        cases = [
            "{", "null", "[]", "true", '"string"', '{"type":["string","null"]}',
            '{"type":"date"}', '{"type":"string","pattern":"x"}', '{"$ref":"#"}',
            '{"type":"number","minimum":0}', '{"type":"array","items":false}',
            '{"type":"array","items":[]}', '{"type":"object","properties":[]}',
            '{"type":"object","required":"a"}', '{"type":"object","required":["a"]}',
            '{"type":"object","properties":{"1":{}},"required":[1]}',
            '{"type":"object","properties":{"a":{}},"required":["a","a"]}',
            '{"type":"object","additionalProperties":{}}', '{"enum":[]}', '{"enum":"A"}',
            '{"enum":[NaN]}', '{"const":Infinity}', '{"const":true,"type":"boolean"}',
            '{"type":"null","type":"string"}', '{"const":{"key":1,"key":2}}',
            json.dumps({"type": "object", "properties": {str(i): {} for i in range(25)}}),
            '{"type":"array","items":' * 13 + '{}' + '}' * 13,
            json.dumps({"const": '"' * 10_000}),
        ]
        for schema in cases:
            with self.subTest(schema=schema[:160]):
                with self.assertRaises(ValueError):
                    json_grammar(schema)


if __name__ == "__main__":
    unittest.main()
