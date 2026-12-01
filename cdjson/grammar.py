"""Generate GBNF for JSON and a small, explicit subset of JSON Schema."""

import json

JSON_RULES = r'''
ws ::= [ \t\r\n]?
json-value ::= json-object | json-array | json-string | json-number | json-boolean | json-null
json-object ::= "{" ws (json-string ws ":" ws json-value ws ("," ws json-string ws ":" ws json-value ws)*)? "}"
json-array ::= "[" ws (json-value ws ("," ws json-value ws)*)? "]"
json-string ::= "\"" ([^"\\\x00-\x1f] | "\\" (["\\/bfnrt] | "u" [0-9a-fA-F]{4}))* "\""
json-integer ::= "-"? ("0" | [1-9] [0-9]*)
json-number ::= json-integer ("." [0-9]+)? ([eE] [+-]? [0-9]+)?
json-boolean ::= "true" | "false"
json-null ::= "null"
'''

SCALARS = {"string", "integer", "number", "boolean", "null"}
MAX_ITEM_BOUND = 2000


def reject_constant(value):
    raise ValueError(f"{value} is not a valid JSON value.")


def parse_json(text):
    return json.loads(text, parse_constant=reject_constant)


def unique_members(pairs):
    members = {}
    for key, value in pairs:
        if key in members:
            raise ValueError(f"Duplicate JSON key in the schema: {key!r}.")
        members[key] = value
    return members


class JsonNumber:
    """Keep the original numeric lexeme of a schema literal."""

    def __init__(self, text):
        self.text = text


def compact_json(value):
    if isinstance(value, JsonNumber):
        return value.text
    if isinstance(value, list):
        return "[" + ",".join(map(compact_json, value)) + "]"
    if isinstance(value, dict):
        fields = (f"{compact_json(key)}:{compact_json(item)}" for key, item in value.items())
        return "{" + ",".join(fields) + "}"
    return json.dumps(value, ensure_ascii=False, allow_nan=False)


def literal(value):
    return json.dumps(compact_json(value), ensure_ascii=False)


class SchemaGrammar:
    def __init__(self):
        self.rules = []

    def rule(self, expression):
        name = f"schema-{len(self.rules)}"
        self.rules.append(f"{name} ::= {expression}")
        return name

    def compile(self, schema, depth=0):
        if not isinstance(schema, dict) or depth > 12:
            raise ValueError("Each subschema must be an object. The maximum nesting depth is 12.")
        if not schema:
            return "json-value"

        if set(schema) == {"const"}:
            return self.rule(literal(schema["const"]))
        if set(schema) == {"enum"}:
            values = schema["enum"]
            if not isinstance(values, list) or not values:
                raise ValueError("enum must be a non-empty array.")
            return self.rule(" | ".join(dict.fromkeys(map(literal, values))))

        kind = schema.get("type")
        if not isinstance(kind, str):
            raise ValueError("Specify a single type, an enum, or a const.")
        if kind in SCALARS:
            self.check_keys(schema, {"type"})
            return f"json-{kind}"
        if kind == "array":
            return self.array_rule(schema, depth)
        if kind == "object":
            return self.object_rule(schema, depth)
        raise ValueError(f"Unsupported type: {kind}.")

    @staticmethod
    def check_keys(schema, allowed):
        extra = schema.keys() - allowed
        if extra:
            raise ValueError(f"Unsupported keywords: {', '.join(sorted(extra))}.")

    @staticmethod
    def item_bound(schema, key, default):
        if key not in schema:
            return default
        value = schema[key]
        if isinstance(value, JsonNumber) and value.text.lstrip("-").isdigit():
            if len(value.text) <= len(str(MAX_ITEM_BOUND)):
                count = int(value.text)
                if 0 <= count <= MAX_ITEM_BOUND:
                    return count
        raise ValueError(f"{key} must be an integer between 0 and {MAX_ITEM_BOUND}.")

    def array_rule(self, schema, depth):
        self.check_keys(schema, {"type", "items", "minItems", "maxItems"})
        minimum = self.item_bound(schema, "minItems", 0)
        maximum = self.item_bound(schema, "maxItems", None)
        if maximum is not None and maximum < minimum:
            raise ValueError("maxItems must be greater than or equal to minItems.")
        item = self.compile(schema.get("items", {}), depth + 1)
        if maximum == 0:
            return self.rule('"[" ws "]"')

        # A nonempty array starts with one item, then repeats comma-item pairs.
        lower = max(0, minimum - 1)
        upper = "" if maximum is None else maximum - 1
        entries = f'{item} ws ("," ws {item} ws){{{lower},{upper}}}'
        if minimum == 0:
            entries = f"({entries})?"
        return self.rule(f'"[" ws {entries} "]"')

    def object_rule(self, schema, depth):
        self.check_keys(schema, {"type", "properties", "required", "additionalProperties"})
        properties = schema.get("properties", {})
        required = schema.get("required", [])
        if not isinstance(properties, dict) or len(properties) > 24:
            raise ValueError("properties must be an object with at most 24 properties.")
        if (not isinstance(required, list) or
                any(not isinstance(key, str) or key not in properties for key in required) or
                len(set(required)) != len(required)):
            raise ValueError("required must list declared properties without duplicates.")
        if not isinstance(schema.get("additionalProperties", False), bool):
            raise ValueError("additionalProperties must be a boolean.")
        if schema.get("additionalProperties"):
            raise ValueError("additionalProperties: true is unsupported. Use false for a closed object.")

        # Track whether a property has already been emitted, which determines
        # whether the next property needs a leading comma.
        first = tail = '"}"'
        for key, subschema in reversed(list(properties.items())):
            value = self.compile(subschema, depth + 1)
            field = f'{literal(key)} ws ":" ws {value} ws'
            optional = key not in required
            next_first = f" | {first}" if optional else ""
            next_tail = f" | {tail}" if optional else ""
            first, tail = (
                self.rule(f"{field} {tail}{next_first}"),
                self.rule(f'"," ws {field} {tail}{next_tail}'),
            )
        return self.rule(f'"{{" ws {first}')


def json_grammar(schema_text):
    if not schema_text.strip():
        return "root ::= ws json-value ws\n" + JSON_RULES
    compiler = SchemaGrammar()
    schema = json.loads(
        schema_text, parse_constant=reject_constant, parse_float=JsonNumber, parse_int=JsonNumber,
        object_pairs_hook=unique_members,
    )
    root = compiler.compile(schema)
    grammar = "\n".join([f"root ::= ws {root} ws", *compiler.rules, JSON_RULES])
    if len(grammar.encode()) > 32_768:
        raise ValueError("The grammar generated from this schema is too large.")
    return grammar
