"""Acceptance tests for WP-03: the core IR schema and its conformance cases.

IR acceptance test 1: every conformance/ir/*/ir.json validates. The negative
cases under conformance/ir-invalid/ are each rejected with the violation their
README names.
"""

from __future__ import annotations

import json
import re

from tests.helpers import (
    IR_SCHEMA,
    REPO_ROOT,
    NoNetworkTestCase,
    case_dirs,
    import_script,
)

EXPECTED_VIOLATION = re.compile(r"^Expected violation: `([^`]+)` at `#([^`]*)`\s*$", re.M)
REQUIRED_POSITIVE_CASES = {
    "needs-from-output-token",
    "minimal",
    "trigger-push",
    "trigger-tag",
    "trigger-schedule",
    "trigger-manual",
    "trigger-call",
    "trigger-dialect",
    "step-use",
    "step-dialect-attrs",
    "value-secret",
    "value-param",
    "value-env",
    "value-matrix",
    "job-options",
    "meta-source-labels-sinks",
    "meta-overrides",
}
REQUIRED_INVALID_CASES = {
    "unknown-field",
    "missing-schema-version",
    "schema-version-major-2",
    "uppercase-node-id",
    "raw-string-command",
    "unknown-trigger-kind",
    "unknown-step-kind",
    "unknown-value-kind",
    "duplicate-needs",
    "nested-concat",
    "empty-optional-array",
    "absolute-source-file",
    "dialect-op-missing-op",
    "unversioned-dialect",
    "duplicate-env-name",
    "typed-map-env",
}


def spec_ir_example() -> dict:
    """The JSON block under "### Example" in the spec's IR section."""
    text = (REPO_ROOT / "docs" / "spec.md").read_text(encoding="utf-8")
    section = text.split("## Spec: IR and schema", 1)[1]
    example = section.split("### Example", 1)[1]
    block = re.search(r"```json\n(.*?)\n```", example, re.S)
    assert block, "no JSON block under the IR Example heading"
    return json.loads(block.group(1))


def all_refs(node):
    if isinstance(node, dict):
        for key, value in node.items():
            if key == "$ref":
                yield value
            else:
                yield from all_refs(value)
    elif isinstance(node, list):
        for value in node:
            yield from all_refs(value)


class IrSchemaTests(NoNetworkTestCase):
    def setUp(self):
        super().setUp()
        self.canonical = import_script("canonical_json")
        self.ir_validate = import_script("ir_validate")
        self.assertTrue(IR_SCHEMA.is_file(), f"{IR_SCHEMA} is missing")
        self.schema = json.loads(IR_SCHEMA.read_text(encoding="utf-8"))
        self.validator = self.ir_validate.make_validator(self.schema)

    def load(self, case_dir):
        return self.canonical.loads((case_dir / "ir.json").read_bytes())

    def test_ir_schema_is_a_valid_2020_12_schema_with_an_id(self):
        from jsonschema import Draft202012Validator

        self.assertEqual(self.schema["$schema"], "https://json-schema.org/draft/2020-12/schema")
        self.assertEqual(
            self.schema["$id"],
            "https://pipeline-development-kit.github.io/pdk-spec/schema/ir/v1/ir.schema.json",
        )
        Draft202012Validator.check_schema(self.schema)

    def test_schema_defines_every_core_node_from_the_document_structure_table(self):
        for name in ["Stack", "Pipeline", "Trigger", "Job", "Step", "Value", "Meta",
                     "DialectTrigger", "DialectStep", "AttrValue", "Override", "Sink"]:
            with self.subTest(definition=name):
                self.assertIn(name, self.schema["$defs"])
        self.assertEqual(self.schema["required"], ["schemaVersion", "stacks"])

    def test_every_conformance_ir_fixture_validates(self):
        cases = case_dirs("ir")
        self.assertGreater(len(cases), 0, "no conformance/ir cases found")
        for case in cases:
            with self.subTest(case=case.name):
                issues = self.ir_validate.validate(self.load(case), self.validator)
                self.assertEqual(issues, [], f"{case.name} does not validate")

    def test_required_conformance_cases_exist(self):
        self.assertLessEqual(REQUIRED_POSITIVE_CASES, {c.name for c in case_dirs("ir")})
        self.assertLessEqual(REQUIRED_INVALID_CASES, {c.name for c in case_dirs("ir-invalid")})

    def test_every_conformance_case_has_ir_json_and_readme_only(self):
        for kind in ("ir", "ir-invalid"):
            for case in case_dirs(kind):
                with self.subTest(case=f"{kind}/{case.name}"):
                    names = sorted(p.name for p in case.iterdir())
                    self.assertEqual(names, ["README.md", "ir.json"])
                    self.assertRegex(case.name, r"^[a-z0-9-]+$")

    def test_conformance_exercises_every_schema_definition(self):
        """Every $defs entry (so every Trigger, Step, Value, AttrValue and Sink
        kind, and both DialectOp forms) appears in at least one valid case."""
        seen = set()
        for case in case_dirs("ir"):
            seen |= self.canonical.defs_visited(self.load(case), self.schema)
        expected = {f"#/$defs/{name}" for name in self.schema["$defs"]}
        self.assertEqual(sorted(expected - seen), [], "definitions no case exercises")

    def test_needs_from_output_token_matches_the_spec_example(self):
        case = REPO_ROOT / "conformance" / "ir" / "needs-from-output-token"
        self.assertEqual(
            (case / "ir.json").read_bytes(),
            self.canonical.canonicalise(spec_ir_example(), self.schema),
        )

    def test_every_invalid_fixture_is_rejected_with_its_named_violation(self):
        cases = case_dirs("ir-invalid")
        self.assertGreater(len(cases), 0, "no conformance/ir-invalid cases found")
        for case in cases:
            with self.subTest(case=case.name):
                readme = (case / "README.md").read_text(encoding="utf-8")
                match = EXPECTED_VIOLATION.search(readme)
                self.assertIsNotNone(match, "README has no `Expected violation:` line")
                keyword, pointer = match.groups()
                instance = self.load(case)
                self.assertNotEqual(self.ir_validate.validate(instance, self.validator), [])
                found = {(i.keyword, i.pointer) for i in self.ir_validate.explain(instance, self.validator)}
                self.assertIn((keyword, pointer), found)

    def test_keyed_set_duplicates_are_reported_with_pointer(self):
        doc = self.load(REPO_ROOT / "conformance" / "ir" / "minimal")
        job = doc["stacks"][0]["pipelines"][0]["jobs"][0]
        value = {"kind": "literal", "value": "x"}
        job["env"] = [{"name": "A", "value": value}, {"name": "A", "value": value}]
        issues = self.ir_validate.validate(doc, self.validator)
        self.assertEqual(
            [(i.keyword, i.pointer) for i in issues],
            [("x-pdk-set-key", "/stacks/0/pipelines/0/jobs/0/env")],
        )

    def test_no_valid_fixture_repeats_a_keyed_set_key(self):
        for case in case_dirs("ir"):
            with self.subTest(case=case.name):
                self.assertEqual(self.canonical.duplicate_set_keys(self.load(case), self.schema), [])

    def test_schema_only_uses_local_refs(self):
        refs = list(all_refs(self.schema))
        self.assertGreater(len(refs), 0)
        for ref in refs:
            with self.subTest(ref=ref):
                self.assertTrue(ref.startswith("#/$defs/"))

    def record_retrievals(self):
        """Record calls to the validator's retrieve hook and to urlopen.

        The hook is wrapped (it still refuses); urlopen is replaced so that a
        fetch is recorded rather than failing into Unresolvable.
        """
        import jsonschema.validators
        import urllib.request
        from unittest import mock

        calls = {"retrieve": [], "urlopen": []}
        refuse = self.ir_validate._refuse_retrieval

        def recording_retrieve(uri):
            calls["retrieve"].append(uri)
            return refuse(uri)

        def recording_urlopen(target, *args, **kwargs):
            calls["urlopen"].append(getattr(target, "full_url", target))
            raise OSError("urlopen called during validation")

        for patcher in [
            mock.patch.object(self.ir_validate, "_refuse_retrieval", recording_retrieve),
            mock.patch.object(urllib.request, "urlopen", recording_urlopen),
            mock.patch.object(jsonschema.validators, "urlopen", recording_urlopen),
        ]:
            patcher.start()
            self.addCleanup(patcher.stop)
        return calls

    def test_validating_every_fixture_retrieves_nothing(self):
        calls = self.record_retrievals()
        validator = self.ir_validate.make_validator(self.schema)
        for case in case_dirs("ir") + case_dirs("ir-invalid"):
            self.ir_validate.validate(self.load(case), validator)
        self.assertEqual(calls, {"retrieve": [], "urlopen": []})

    def test_a_remote_ref_goes_to_the_refusing_hook_and_never_to_urlopen(self):
        from referencing.exceptions import Unresolvable

        calls = self.record_retrievals()
        schema = dict(self.schema)
        schema["properties"] = dict(schema["properties"])
        schema["properties"]["remote"] = {"$ref": "https://example.invalid/remote.json"}
        validator = self.ir_validate.make_validator(schema)
        doc = self.load(REPO_ROOT / "conformance" / "ir" / "minimal")
        doc["remote"] = 1
        with self.assertRaises(Unresolvable):
            list(validator.iter_errors(doc))
        self.assertEqual(calls["urlopen"], [], "validation tried to fetch over the network")
        self.assertEqual(calls["retrieve"], ["https://example.invalid/remote.json"])

    def test_cli_prints_keyword_and_pointer_and_exits_1(self):
        import contextlib
        import io

        case = REPO_ROOT / "conformance" / "ir-invalid" / "uppercase-node-id"
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            status = self.ir_validate.main([str(case / "ir.json")])
        self.assertEqual(status, 1)
        self.assertIn("pattern at /stacks/0/pipelines/0/jobs/0/id", out.getvalue())
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(
                self.ir_validate.main([str(REPO_ROOT / "conformance/ir/minimal/ir.json")]), 0
            )
