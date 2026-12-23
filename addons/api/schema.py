"""The part of JSON Schema that openapi.json uses. An unknown keyword is an error, or a rule could be skipped unnoticed."""
import json
import math
import re

TYPES = {"object": dict, "array": list, "string": str, "boolean": bool, "null": type(None)}
SILENT = {"type", "description", "default", "example"}


def refuse(name):
    raise ValueError(name)


def load(text):
    """JSON without NaN and Infinity, which Python would take."""
    return json.loads(text, parse_constant=refuse)


def is_type(value, name):
    if name in TYPES:
        return isinstance(value, TYPES[name])
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        return False
    return name == "number" or value == int(value)


def same(a, b):
    return a == b and isinstance(a, bool) == isinstance(b, bool)


class Schemas:
    """`root` is the document that every $ref points into."""

    def __init__(self, root):
        self.root = root

    def resolve(self, node):
        while "$ref" in node:
            target = self.root
            for key in node["$ref"][2:].split("/"):
                target = target[key]
            node = {**target, **{k: v for k, v in node.items() if k != "$ref"}}
        return node

    def errors(self, value, schema, path="", strict=False):
        """[(path, message)]. `strict` refuses fields that the schema does not name: for tests, clients must ignore them."""
        schema = self.resolve(schema)
        types = schema.get("type", [])
        types = [types] if isinstance(types, str) else types
        if types and not any(is_type(value, t) for t in types):
            return [(path, "must be " + " or ".join(types))]
        found = []
        for keyword, rule in schema.items():
            if keyword in SILENT:
                continue
            check = getattr(self, "check_" + keyword, None)
            if check is None:
                raise ValueError(f"unknown keyword {keyword}")
            found += [(f"{path}/{at}".strip("/"), text) for at, text in check(value, rule, schema, strict)]
        return found

    # Each yields (path below the value, message).

    def check_enum(self, value, rule, *_):
        if not any(same(value, v) for v in rule):
            yield "", "must be one of " + ", ".join(map(str, rule))

    def check_const(self, value, rule, *_):
        if not same(value, rule):
            yield "", f"must be {rule}"

    def check_oneOf(self, value, rule, _, strict):
        if sum(not self.errors(value, option, strict=strict) for option in rule) != 1:
            yield "", "fits none, or more than one, of the possible forms"

    def check_minimum(self, value, rule, *_):
        if is_type(value, "number") and value < rule:
            yield "", f"must be at least {rule}"

    def check_maximum(self, value, rule, *_):
        if is_type(value, "number") and value > rule:
            yield "", f"must be at most {rule}"

    def check_minLength(self, value, rule, *_):
        if isinstance(value, str) and len(value) < rule:
            yield "", f"must have at least {rule} characters"

    def check_maxLength(self, value, rule, *_):
        if isinstance(value, str) and len(value) > rule:
            yield "", f"must have at most {rule} characters"

    def check_pattern(self, value, rule, *_):
        # Python lets $ match before a final line break, JavaScript does not.
        if isinstance(value, str) and ("\n" in value or not re.search(rule, value)):
            yield "", f"must match {rule}"

    def check_minItems(self, value, rule, *_):
        if isinstance(value, list) and len(value) < rule:
            yield "", f"must have at least {rule} items"

    def check_maxItems(self, value, rule, *_):
        if isinstance(value, list) and len(value) > rule:
            yield "", f"must have at most {rule} items"

    def check_items(self, value, rule, schema, strict):
        if isinstance(value, list) and len(value) <= schema.get("maxItems", len(value)):
            for i, item in enumerate(value):
                yield from self.errors(item, rule, str(i), strict)

    def check_required(self, value, rule, *_):
        if isinstance(value, dict):
            yield from ((name, "is missing") for name in rule if name not in value)

    def check_properties(self, value, rule, schema, strict):
        if isinstance(value, dict):
            for name in rule.keys() & value.keys():
                yield from self.errors(value[name], rule[name], name, strict)
            if (strict or "additionalProperties" in schema) and value.keys() - rule.keys():
                yield "", "has an unknown field, allowed are " + ", ".join(rule)

    def check_additionalProperties(self, value, rule, schema, strict):
        if rule is not False or "properties" not in schema:
            raise ValueError("additionalProperties can only be false, next to properties")
        return ()

    # Parameters

    def parse(self, text, schema):
        """The value of a parameter in an address. A text that does not fit its type comes back as it is."""
        kind = self.resolve(schema)["type"]
        if kind == "boolean":
            return {"true": True, "false": False}.get(text, text)
        if kind == "integer" and re.fullmatch("-?[0-9]{1,15}", text):
            return int(text)
        if kind == "number" and re.fullmatch(r"-?[0-9]{1,15}(\.[0-9]{1,30})?", text):
            return float(text)
        return text

    def with_defaults(self, value, properties):
        """The fields, with the default of those that were left out."""
        rules = {name: self.resolve(rule) for name, rule in properties.items()}
        return {**{name: rule["default"] for name, rule in rules.items() if "default" in rule}, **value}
