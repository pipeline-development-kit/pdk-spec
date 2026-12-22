"""Acceptance tests for WP-03: the schema-subset lint (ADR 004, ADR 017).

IR acceptance test 3: the lint rejects a schema containing `allOf` and one
missing `additionalProperties: false`. Every other subset rule has a test too.
"""

from __future__ import annotations

import copy
import json
import tempfile
import unittest
from pathlib import Path

from tests.helpers import IR_SCHEMA, REPO_ROOT, import_script, just_dump, recipe_body_text, run

VALID = {
    "$schema": "https://json-schema.org/draft/2020-12/schema",
    "$id": "https://example.invalid/valid.schema.json",
    "type": "object",
    "properties": {
        "names": {
            "type": "array",
            "items": {"type": "string"},
            "uniqueItems": True,
            "x-pdk-set": True,
        },
        "env": {
            "type": "array",
            "items": {"$ref": "#/$defs/Entry"},
            "x-pdk-set-key": "name",
        },
        "shape": {"$ref": "#/$defs/Shape"},
    },
    "required": ["shape"],
    "additionalProperties": False,
    "$defs": {
        "Entry": {
            "type": "object",
            "properties": {"name": {"type": "string"}, "value": {"type": "string"}},
            "required": ["name", "value"],
            "additionalProperties": False,
        },
        "Shape": {"oneOf": [
            {
                "type": "object",
                "properties": {"kind": {"type": "string", "const": "circle"}, "radius": {"type": "integer"}},
                "required": ["kind", "radius"],
                "additionalProperties": False,
            },
            {
                "type": "object",
                "properties": {"kind": {"type": "string", "const": "square"}, "side": {"type": "integer"}},
                "required": ["kind", "side"],
                "additionalProperties": False,
            },
        ]},
    },
}
CIRCLE = "/$defs/Shape/oneOf/0"
SQUARE = "/$defs/Shape/oneOf/1"


def circle(s):
    return s["$defs"]["Shape"]["oneOf"][0]


def square(s):
    return s["$defs"]["Shape"]["oneOf"][1]


def mutate(fn):
    schema = copy.deepcopy(VALID)
    fn(schema)
    return schema


class SchemaSubsetLintTests(unittest.TestCase):
    def setUp(self):
        self.lint = import_script("lint_schema_subset")

    def rules(self, schema):
        return [(pointer, rule) for pointer, rule, _ in self.lint.lint_schema(schema)]

    def assertRejected(self, schema, rule, pointer):
        self.assertIn((pointer, rule), self.rules(schema))

    def test_lint_accepts_a_valid_subset_schema(self):
        self.assertEqual(self.rules(VALID), [])

    def test_lint_accepts_the_shipped_ir_schema(self):
        schema = json.loads(IR_SCHEMA.read_text(encoding="utf-8"))
        self.assertEqual(self.rules(schema), [])

    def test_lint_rejects_a_schema_containing_allOf(self):
        schema = mutate(lambda s: s["$defs"].update(
            Both={"allOf": [{"$ref": "#/$defs/Entry"}, {"$ref": "#/$defs/Entry"}]}))
        self.assertRejected(schema, "no-allOf", "/$defs/Both")

    def test_lint_rejects_an_object_schema_missing_additionalProperties_false(self):
        schema = mutate(lambda s: s["$defs"]["Entry"].pop("additionalProperties"))
        self.assertRejected(schema, "additional-properties", "/$defs/Entry")

    def test_lint_rejects_properties_without_type_object_missing_additionalProperties(self):
        schema = mutate(lambda s: s["$defs"].update(Loose={"properties": {"a": {"type": "string"}}}))
        self.assertRejected(schema, "additional-properties", "/$defs/Loose")

    def test_lint_rejects_typed_map_and_open_objects(self):
        typed_map = mutate(lambda s: s["properties"].update(map={
            "type": "object",
            "propertyNames": {"pattern": "^[A-Z]+$"},
            "additionalProperties": {"$ref": "#/$defs/Entry"},
        }))
        self.assertRejected(typed_map, "additional-properties", "/properties/map")
        open_true = mutate(lambda s: s["$defs"]["Entry"].update(additionalProperties=True))
        self.assertRejected(open_true, "additional-properties", "/$defs/Entry")
        opaque = mutate(lambda s: s["properties"].update(attrs={"type": "object", "x-pdk-opaque": True}))
        self.assertRejected(opaque, "additional-properties", "/properties/attrs")
        self.assertRejected(opaque, "unknown-extension", "/properties/attrs")

    def test_lint_rejects_if_then_else(self):
        schema = mutate(lambda s: circle(s).update(
            {"if": {"required": ["radius"]}, "then": {"required": ["kind"]}, "else": {"required": []}}))
        self.assertRejected(schema, "no-if-then-else", CIRCLE)
        for key in ("if", "then", "else"):
            with self.subTest(keyword=key):
                alone = mutate(lambda s: circle(s).update({key: {"required": ["radius"]}}))
                self.assertRejected(alone, "no-if-then-else", CIRCLE)

    def test_lint_rejects_oneOf_branch_that_is_not_an_object(self):
        schema = mutate(lambda s: s["$defs"]["Shape"]["oneOf"].append({"type": "string"}))
        self.assertRejected(schema, "oneOf-kind", "/$defs/Shape/oneOf/2")

    def test_lint_rejects_oneOf_branch_without_a_kind_const(self):
        schema = mutate(lambda s: square(s)["properties"].update(kind={"type": "string"}))
        self.assertRejected(schema, "oneOf-kind", SQUARE)

    def test_lint_rejects_oneOf_branch_whose_kind_is_not_required(self):
        schema = mutate(lambda s: square(s).update(required=["side"]))
        self.assertRejected(schema, "oneOf-kind", SQUARE)

    def test_lint_rejects_duplicate_kind_consts_in_one_oneOf(self):
        schema = mutate(lambda s: square(s)["properties"].update(kind={"type": "string", "const": "circle"}))
        self.assertRejected(schema, "oneOf-kind", SQUARE)

    def test_lint_rejects_ref_branches_in_kind_unions(self):
        """Inline branches make typify emit `#[serde(tag = "kind")]` enums."""
        def to_ref(s):
            s["$defs"]["Square"] = s["$defs"]["Shape"]["oneOf"][1]
            s["$defs"]["Shape"]["oneOf"][1] = {"$ref": "#/$defs/Square"}
        schema = mutate(to_ref)
        self.assertRejected(schema, "oneOf-inline", SQUARE)

    def test_lint_rejects_codegen_unfriendly_keywords(self):
        cases = {
            "anyOf": [{"$ref": "#/$defs/Entry"}],
            "not": {"type": "string"},
            "patternProperties": {"^x": {"type": "string"}},
            "dependentSchemas": {"a": {"required": ["b"]}},
            "dependentRequired": {"a": ["b"]},
            "unevaluatedProperties": False,
            "unevaluatedItems": False,
            "$dynamicRef": "#meta",
            "$dynamicAnchor": "meta",
            "additionalItems": False,
        }
        for keyword, value in cases.items():
            with self.subTest(keyword=keyword):
                schema = mutate(lambda s: s["$defs"].update(Bad={keyword: value}))
                self.assertRejected(schema, "forbidden-keyword", "/$defs/Bad")

    def test_lint_rejects_non_local_ref(self):
        schema = mutate(lambda s: s["properties"].update(other={"$ref": "https://example.invalid/x.json"}))
        self.assertRejected(schema, "local-ref", "/properties/other")
        dangling = mutate(lambda s: s["properties"].update(other={"$ref": "#/$defs/Missing"}))
        self.assertRejected(dangling, "local-ref", "/properties/other")

    def test_lint_rejects_type_arrays(self):
        schema = mutate(lambda s: s["$defs"]["Entry"]["properties"].update(value={"type": ["string", "null"]}))
        self.assertRejected(schema, "single-type", "/$defs/Entry/properties/value")

    def test_lint_rejects_set_annotation_without_uniqueItems(self):
        schema = mutate(lambda s: s["properties"]["names"].pop("uniqueItems"))
        self.assertRejected(schema, "set-annotation", "/properties/names")

    def test_lint_rejects_uniqueItems_without_set_annotation(self):
        schema = mutate(lambda s: s["properties"]["names"].pop("x-pdk-set"))
        self.assertRejected(schema, "set-annotation", "/properties/names")

    def test_lint_rejects_sets_of_non_strings(self):
        schema = mutate(lambda s: s["properties"]["names"].update(items={"type": "integer"}))
        self.assertRejected(schema, "set-annotation", "/properties/names")

    def test_lint_rejects_set_key_that_items_do_not_require(self):
        schema = mutate(lambda s: s["properties"]["env"].update({"x-pdk-set-key": "id"}))
        self.assertRejected(schema, "set-key", "/properties/env")

    def test_lint_rejects_set_annotation_that_is_not_true(self):
        schema = mutate(lambda s: s["properties"]["names"].update({"x-pdk-set": False}))
        schema["properties"]["names"].pop("uniqueItems")
        self.assertRejected(schema, "set-annotation", "/properties/names")

    def test_lint_rejects_set_key_on_a_non_array(self):
        schema = mutate(lambda s: s["properties"]["env"].update(type="string"))
        self.assertRejected(schema, "set-key", "/properties/env")

    def test_lint_rejects_set_key_whose_key_property_is_not_a_string(self):
        schema = mutate(lambda s: s["$defs"]["Entry"]["properties"].update(name={"type": "integer"}))
        self.assertRejected(schema, "set-key", "/properties/env")

    def test_lint_rejects_oneOf_branch_without_type_object(self):
        schema = mutate(lambda s: square(s).pop("type"))
        self.assertRejected(schema, "oneOf-kind", SQUARE)

    def test_lint_requires_2020_12_dollar_schema(self):
        schema = mutate(lambda s: s.update({"$schema": "http://json-schema.org/draft-07/schema#"}))
        self.assertRejected(schema, "dollar-schema", "")

    def test_lint_cli_reports_json_pointer_and_rule_and_exits_1(self):
        with tempfile.TemporaryDirectory() as tmp:
            bad = Path(tmp) / "bad.schema.json"
            bad.write_text(json.dumps(mutate(lambda s: s["$defs"]["Entry"].pop("additionalProperties"))))
            good = Path(tmp) / "good.schema.json"
            good.write_text(json.dumps(VALID))
            result = run(["python3", "scripts/lint_schema_subset.py", tmp])
            self.assertEqual(result.returncode, 1)
            self.assertIn(f"{bad}:#/$defs/Entry: additional-properties:", result.stderr)
            self.assertNotIn(str(good), result.stderr)
            ok = run(["python3", "scripts/lint_schema_subset.py", str(good)])
            self.assertEqual(ok.returncode, 0, ok.stderr)

    def test_just_lint_runs_the_schema_subset_lint_on_schema_dir(self):
        body = recipe_body_text(just_dump()["recipes"]["lint"])
        self.assertIn("scripts/lint_schema_subset.py schema", body)
        self.assertTrue((REPO_ROOT / "schema").is_dir())


if __name__ == "__main__":
    unittest.main()
