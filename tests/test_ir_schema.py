"""Acceptance tests for WP-03: the core IR schema and its conformance cases.

IR acceptance test 1: every conformance/ir/*/ir.json validates. The negative
cases under conformance/ir-invalid/ are each rejected with the violation their
README names.
"""

from __future__ import annotations

import json
import re

from tests.ir_semantics import output_reference_problems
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
    "environment-from-matrix",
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
    "override-empty-path",
    "override-bad-escape",
    "backslash-source-file",
    "raw-string-environment-name",
    "uppercase-runner",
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
                     "AttrValue", "Override", "Sink"]:
            with self.subTest(definition=name):
                self.assertIn(name, self.schema["$defs"])
        self.assertEqual(self.schema["required"], ["schemaVersion", "stacks"])
        kinds = {b["properties"]["kind"]["const"]: b for b in self.schema["$defs"]["Trigger"]["oneOf"]}
        self.assertEqual(set(kinds["dialect"]["required"]), {"kind", "dialect", "op"})
        steps = {b["properties"]["kind"]["const"]: b for b in self.schema["$defs"]["Step"]["oneOf"]}
        self.assertEqual(set(steps["dialect"]["required"]), {"id", "kind", "dialect", "op"})

    def test_root_is_titled_assembly(self):
        self.assertEqual(self.schema["title"], "Assembly")

    def test_description_assigns_reference_checks_to_pdk_ir_and_pdk_analysis(self):
        description = self.schema["description"]
        for phrase in ["pdk-ir", "pdk-analysis", "E-REF-UNKNOWN", "unique node IDs"]:
            with self.subTest(phrase=phrase):
                self.assertIn(phrase, description)

    def test_values_only_where_evaluated_at_run_time(self):
        """ADR 018: run-time fields are Values; generation-time fields are strings."""
        defs = self.schema["$defs"]
        kinds = lambda union: {b["properties"]["kind"]["const"]: b for b in defs[union]["oneOf"]}
        is_value = lambda node: node.get("$ref") == "#/$defs/Value"
        self.assertTrue(is_value(defs["Environment"]["properties"]["name"]))
        self.assertTrue(is_value(defs["Concurrency"]["properties"]["group"]))
        plain = {
            "pipeline name": defs["Pipeline"]["properties"]["name"],
            "approval group": defs["Approval"]["properties"]["group"],
            "use ref": kinds("Step")["use"]["properties"]["ref"],
            "cron": kinds("Trigger")["schedule"]["properties"]["cron"],
            "branches": kinds("Trigger")["push"]["properties"]["branches"]["items"],
            "paths": kinds("Trigger")["pullRequest"]["properties"]["paths"]["items"],
            "tag patterns": kinds("Trigger")["tag"]["properties"]["patterns"]["items"],
            "matrix values": defs["MatrixAxis"]["properties"]["values"]["items"],
        }
        for field, node in plain.items():
            with self.subTest(field=field):
                self.assertFalse(is_value(node))
                resolved = defs[node["$ref"].rsplit("/", 1)[1]] if "$ref" in node else node
                self.assertEqual(resolved["type"], "string")

    def test_every_trigger_kind_may_carry_meta(self):
        for branch in self.schema["$defs"]["Trigger"]["oneOf"]:
            with self.subTest(kind=branch["properties"]["kind"]["const"]):
                self.assertEqual(branch["properties"]["meta"], {"$ref": "#/$defs/Meta"})

    def test_runner_pattern(self):
        self.assertEqual(
            self.schema["$defs"]["Job"]["properties"]["runner"]["pattern"], "^[a-z0-9][a-z0-9._-]*$"
        )

    def test_kind_unions_have_inline_branches_with_kind_consts(self):
        for name in ["Trigger", "Step", "Value", "ConcatPart", "Sink", "AttrValue"]:
            for index, branch in enumerate(self.schema["$defs"][name]["oneOf"]):
                with self.subTest(union=name, branch=index):
                    self.assertNotIn("$ref", branch)
                    self.assertEqual(branch["type"], "object")
                    self.assertIn("const", branch["properties"]["kind"])

    def test_concat_part_branches_equal_value_branches_without_concat(self):
        """ConcatPart is Value minus concat; the inline copies must not drift."""
        defs = self.schema["$defs"]
        expected = [b for b in defs["Value"]["oneOf"] if b["properties"]["kind"]["const"] != "concat"]
        self.assertEqual(defs["ConcatPart"]["oneOf"], expected)

    def test_output_value_description_states_the_step_rule(self):
        branch = next(b for b in self.schema["$defs"]["Value"]["oneOf"]
                      if b["properties"]["kind"]["const"] == "output")
        for phrase in ["containing job", "earlier step", "producing job", "E-REF-UNKNOWN"]:
            with self.subTest(phrase=phrase):
                self.assertIn(phrase, branch["description"])

    def test_each_string_constraint_is_defined_once(self):
        """Shared patterns live in $defs, so codegen emits one newtype per pattern."""
        patterns, min_lengths = [], []

        def walk(node, pointer):
            if isinstance(node, dict):
                if isinstance(node.get("pattern"), str):
                    patterns.append((node["pattern"], pointer))
                if "minLength" in node:
                    min_lengths.append(pointer)
                for key, value in node.items():
                    walk(value, f"{pointer}/{key}")
            elif isinstance(node, list):
                for index, value in enumerate(node):
                    walk(value, f"{pointer}/{index}")

        walk(self.schema, "")
        seen = {}
        for pattern, pointer in patterns:
            with self.subTest(pattern=pattern):
                self.assertNotIn(pattern, seen, f"{pointer} repeats {seen.get(pattern)}")
                seen[pattern] = pointer
        self.assertEqual(min_lengths, ["/$defs/NonEmptyString"])

    def test_valid_fixtures_follow_the_output_reference_rule(self):
        for case in case_dirs("ir"):
            with self.subTest(case=case.name):
                self.assertEqual(output_reference_problems(self.load(case)), [])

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

    def test_conformance_exercises_every_definition_and_union_branch(self):
        """Every $defs entry and every oneOf branch (so every Trigger, Step,
        Value, ConcatPart, AttrValue and Sink kind) appears in a valid case."""
        seen = set()
        for case in case_dirs("ir"):
            seen |= self.canonical.defs_visited(self.load(case), self.schema)
        self.assertEqual(sorted(self.canonical.schema_locations(self.schema) - seen), [],
                         "definitions or branches no case exercises")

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
                issues = self.ir_validate.validate(self.load(case), self.validator)
                self.assertIn((keyword, pointer), {(i.keyword, i.pointer) for i in issues})
                self.assertNotIn("oneOf", {i.keyword for i in issues if i.pointer != pointer},
                                 "errors are reported inside the branch chosen by kind")

    def test_errors_are_reported_inside_the_branch_chosen_by_kind(self):
        case = REPO_ROOT / "conformance" / "ir-invalid" / "dialect-op-missing-op"
        issues = self.ir_validate.validate(self.load(case), self.validator)
        self.assertEqual([(i.keyword, i.pointer) for i in issues],
                         [("required", "/stacks/0/pipelines/0/jobs/0/steps/1")])
        self.assertIn("'op'", issues[0].message)

    def test_unknown_kind_is_one_issue_naming_the_known_kinds(self):
        case = REPO_ROOT / "conformance" / "ir-invalid" / "unknown-step-kind"
        issues = self.ir_validate.validate(self.load(case), self.validator)
        self.assertEqual([(i.keyword, i.pointer) for i in issues],
                         [("oneOf", "/stacks/0/pipelines/0/jobs/0/steps/0")])
        for phrase in ["'shell'", "'run'", "'use'", "'dialect'"]:
            self.assertIn(phrase, issues[0].message)

    def test_a_non_object_where_a_union_is_expected_is_a_type_issue(self):
        case = REPO_ROOT / "conformance" / "ir-invalid" / "raw-string-command"
        issues = self.ir_validate.validate(self.load(case), self.validator)
        self.assertEqual([(i.keyword, i.pointer) for i in issues],
                         [("type", "/stacks/0/pipelines/0/jobs/0/steps/0/command")])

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

    def run_cli(self, script, content: bytes):
        import os
        import tempfile

        from tests.helpers import run

        handle = tempfile.NamedTemporaryFile(prefix="pdk-spec-wp03-cli-", suffix=".json", delete=False)
        self.addCleanup(os.unlink, handle.name)
        handle.write(content)
        handle.close()
        return run([".venv/bin/python3", script, *(["--check"] if "canonical" in script else []), handle.name])

    def test_cli_reports_bad_input_without_a_traceback(self):
        bad_inputs = {
            "duplicate key": b'{"schemaVersion": "1.0.0", "schemaVersion": "1.0.0", "stacks": []}',
            "invalid JSON": b'{"schemaVersion": ',
            "integer out of range": b'{"schemaVersion": "1.0.0", "stacks": [], "x": 123456789012345678901234567890}',
            "not UTF-8": b'{"a": "' + bytes([0xFF]) + b'"}',
        }
        for script in ["scripts/ir_validate.py", "scripts/canonical_json.py"]:
            for problem, content in bad_inputs.items():
                with self.subTest(script=script, problem=problem):
                    result = self.run_cli(script, content)
                    self.assertEqual(result.returncode, 1, result.stderr)
                    self.assertNotIn("Traceback", result.stderr + result.stdout)
                    self.assertIn(problem, result.stderr)
