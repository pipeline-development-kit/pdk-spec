"""Acceptance tests for WP-03: canonical IR serialisation (ADR 016).

pdk-cli WP-04 round-trips every conformance fixture byte for byte, so every
fixture must already be in canonical form: RFC 8785 (JCS) after sorting the
arrays the schema marks as sets (`x-pdk-set`) and keyed sets (`x-pdk-set-key`).
"""

from __future__ import annotations

import json
import re
import unittest

from tests.helpers import IR_SCHEMA, REPO_ROOT, case_dirs, import_script, run

# Built from code points so the source stays ASCII and escapes stay explicit.
BS = chr(0x5C)
EURO = chr(0x20AC)
RFC_8785_INPUT = (
    '{"numbers": [333333333.33333329, 1E30, 4.50, 2e-3, 0.000000000000000000000000001], '
    '"string": "' + BS + "u20ac$" + BS + "u000F" + BS + "u000aA'" + BS + "u0042"
    + BS + "u0022" + BS + "u005c" + BS + BS + BS + '"' + BS + '/", '
    '"literals": [null, true, false]}'
)
RFC_8785_OUTPUT = (
    '{"literals":[null,true,false],"numbers":[333333333.3333333,1e+30,4.5,0.002,1e-27],'
    '"string":"' + EURO + "$" + BS + "u000f" + BS + "nA'B" + BS + '"' + BS * 5 + '"/"}'
)
RFC_8785_SORTING = {
    EURO: "Euro Sign",
    chr(0x0D): "Carriage Return",
    chr(0xFB33): "Hebrew Letter Dalet With Dagesh",
    "1": "One",
    chr(0x1F600): "Emoji: Grinning Face",
    chr(0x80): "Control",
    chr(0xF6): "Latin Small Letter O With Diaeresis",
}
# ECMAScript Number.prototype.toString outputs (RFC 8785 Appendix B).
NUMBER_VECTORS = [
    (0.0, "0"),
    (-0.0, "0"),
    (5e-324, "5e-324"),
    (1.7976931348623157e308, "1.7976931348623157e+308"),
    (9007199254740992.0, "9007199254740992"),
    (-9007199254740992.0, "-9007199254740992"),
    (9007199254740991, "9007199254740991"),
    (295147905179352830000.0, "295147905179352830000"),
    (1e21, "1e+21"),
    (1e20, "100000000000000000000"),
    (1e-7, "1e-7"),
    (0.000001, "0.000001"),
    (123.456, "123.456"),
    (4.5, "4.5"),
    (0.002, "0.002"),
    (1e23, "1e+23"),
    (-1.5e-9, "-1.5e-9"),
]


class CanonicalJsonTests(unittest.TestCase):
    def setUp(self):
        self.canonical = import_script("canonical_json")
        self.schema = json.loads(IR_SCHEMA.read_text(encoding="utf-8"))

    def test_jcs_matches_the_rfc_8785_example(self):
        self.assertEqual(self.canonical.jcs(json.loads(RFC_8785_INPUT)), RFC_8785_OUTPUT)

    def test_jcs_sorts_keys_by_utf16_code_units(self):
        out = self.canonical.jcs(RFC_8785_SORTING)
        values = re.findall(r':"([^"]+)"', out)
        self.assertEqual(values, [
            "Carriage Return",
            "One",
            "Control",
            "Latin Small Letter O With Diaeresis",
            "Euro Sign",
            "Emoji: Grinning Face",
            "Hebrew Letter Dalet With Dagesh",
        ])

    def test_jcs_formats_numbers_like_ecmascript(self):
        for value, expected in NUMBER_VECTORS:
            with self.subTest(value=value):
                self.assertEqual(self.canonical.format_number(value), expected)

    def test_canonicalisation_rejects_lone_surrogates_nan_and_duplicate_keys(self):
        with self.assertRaises(self.canonical.CanonicalError):
            self.canonical.jcs(chr(0xD800))
        with self.assertRaises(self.canonical.CanonicalError):
            self.canonical.jcs(float("nan"))
        with self.assertRaises(self.canonical.CanonicalError):
            self.canonical.loads('{"a": 1, "a": 2}')
        with self.assertRaises(self.canonical.CanonicalError):
            self.canonical.loads('{"a": NaN}')

    def test_integers_outside_the_exact_double_range_are_rejected(self):
        for text in ["9007199254740992", "-9007199254740992", "123456789012345678901234567890"]:
            with self.subTest(integer=text):
                with self.assertRaises(self.canonical.CanonicalError) as caught:
                    self.canonical.loads('{"a": ' + text + "}")
                self.assertIn("integer out of range", str(caught.exception))
        with self.assertRaises(self.canonical.CanonicalError):
            self.canonical.format_number(2**53)
        self.assertEqual(self.canonical.loads('{"a": 9007199254740991}'), {"a": 2**53 - 1})

    def test_every_conformance_ir_json_is_canonical(self):
        cases = case_dirs("ir") + case_dirs("ir-invalid")
        self.assertGreater(len(cases), 0)
        for case in cases:
            with self.subTest(case=f"{case.parent.name}/{case.name}"):
                data = (case / "ir.json").read_bytes()
                self.assertEqual(
                    self.canonical.canonicalise(self.canonical.loads(data), self.schema), data
                )

    def test_canonical_form_is_utf8_without_trailing_newline(self):
        doc = {"schemaVersion": "1.0.0", "stacks": []}
        out = self.canonical.canonicalise(doc, self.schema)
        self.assertEqual(out, b'{"schemaVersion":"1.0.0","stacks":[]}')
        self.assertEqual(self.canonical.canonicalise({"s": EURO}, self.schema), ('{"s":"' + EURO + '"}').encode())
        for case in case_dirs("ir"):
            with self.subTest(case=case.name):
                self.assertFalse((case / "ir.json").read_bytes().endswith(b"\n"))

    def test_set_arrays_are_found_from_the_schema_and_sorted(self):
        doc = {
            "schemaVersion": "1.0.0",
            "dialects": ["jenkins/v1", "github/v1"],
            "stacks": [{"id": "repo", "pipelines": [{"id": "ci",
                "triggers": [{"kind": "push", "branches": ["release/*", "main"]}],
                "jobs": [{
                    "id": "b", "runner": "linux", "needs": ["z", "a"],
                    "matrix": [{"key": "os", "values": ["z", "a"]}, {"key": "node", "values": ["2", "1"]}],
                    "env": [{"name": "Z", "value": {"kind": "literal", "value": "1"}},
                            {"name": "A", "value": {"kind": "literal", "value": "2"}}],
                    "meta": {"path": "repo/ci/b", "labels": ["pii", "confidential"],
                             "overrides": [{"path": "/z", "value": {"kind": "boolean", "value": True}},
                                           {"path": "/a", "value": {"kind": "boolean", "value": True}}]},
                    "steps": [{"id": "s", "kind": "run", "command": {"kind": "literal", "value": "x"},
                               "outputs": ["b", "a"]}],
                }],
            }]}],
        }
        out = json.loads(self.canonical.canonicalise(doc, self.schema))
        job = out["stacks"][0]["pipelines"][0]["jobs"][0]
        self.assertEqual(out["dialects"], ["github/v1", "jenkins/v1"])
        self.assertEqual(out["stacks"][0]["pipelines"][0]["triggers"][0]["branches"], ["main", "release/*"])
        self.assertEqual(job["needs"], ["a", "z"])
        self.assertEqual([a["key"] for a in job["matrix"]], ["node", "os"])
        self.assertEqual(job["matrix"][1]["values"], ["z", "a"], "axis values keep authored order")
        self.assertEqual([e["name"] for e in job["env"]], ["A", "Z"])
        self.assertEqual(job["meta"]["labels"], ["confidential", "pii"])
        self.assertEqual([o["path"] for o in job["meta"]["overrides"]], ["/z", "/a"], "overrides keep order")
        self.assertEqual(job["steps"][0]["outputs"], ["a", "b"])

    def test_schema_marks_needs_labels_and_keyed_sets(self):
        defs = self.schema["$defs"]
        self.assertTrue(defs["Job"]["properties"]["needs"]["x-pdk-set"])
        self.assertTrue(defs["Meta"]["properties"]["labels"]["x-pdk-set"])
        self.assertTrue(self.schema["properties"]["dialects"]["x-pdk-set"])
        self.assertEqual(defs["Job"]["properties"]["env"]["x-pdk-set-key"], "name")
        self.assertEqual(defs["Job"]["properties"]["matrix"]["x-pdk-set-key"], "key")
        branch = lambda union, kind: next(
            b for b in defs[union]["oneOf"] if b["properties"]["kind"]["const"] == kind)
        self.assertEqual(branch("Step", "use")["properties"]["inputs"]["x-pdk-set-key"], "name")
        self.assertEqual(branch("Step", "dialect")["properties"]["attrs"]["x-pdk-set-key"], "name")
        self.assertEqual(branch("Trigger", "dialect")["properties"]["attrs"]["x-pdk-set-key"], "name")
        self.assertEqual(branch("AttrValue", "map")["properties"]["entries"]["x-pdk-set-key"], "name")
        self.assertNotIn("x-pdk-set", defs["Meta"]["properties"]["overrides"])

    def test_cli_check_and_write(self):
        import tempfile
        from pathlib import Path

        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "ir.json"
            path.write_text('{"stacks": [], "schemaVersion": "1.0.0"}\n')
            check = run(["python3", "scripts/canonical_json.py", "--check", str(path)])
            self.assertEqual(check.returncode, 1)
            self.assertIn("not in canonical form", check.stderr)
            write = run(["python3", "scripts/canonical_json.py", "--write", str(path)])
            self.assertEqual(write.returncode, 0, write.stderr)
            self.assertEqual(path.read_bytes(), b'{"schemaVersion":"1.0.0","stacks":[]}')
            again = run(["python3", "scripts/canonical_json.py", "--check", str(path)])
            self.assertEqual(again.returncode, 0, again.stderr)


class Adr016And017Tests(unittest.TestCase):
    def read(self, name):
        path = REPO_ROOT / "docs" / "adr" / name
        self.assertTrue(path.is_file(), f"{path} is missing")
        return path.read_text(encoding="utf-8"), " ".join(path.read_text(encoding="utf-8").split())

    def test_adr_016_canonical_json_is_proposed_and_records_the_rules(self):
        text, flat = self.read("016-canonical-json.md")
        self.assertRegex(text, r"(?m)^# ADR 016: ")
        self.assertRegex(text, r"(?m)^- Status: Proposed\s*$")
        self.assertRegex(text, r"(?m)^- Date: 2026-12-22\s*$")
        for phrase in ["RFC 8785", "`x-pdk-set`", "`x-pdk-set-key`", "UTF-8",
                       "no trailing newline", "Absent means empty", "sorted keys, compact",
                       "Consequences", "minor version", "pdk-ir (WP-04)"]:
            with self.subTest(phrase=phrase):
                self.assertIn(phrase, flat)

    def test_adr_017_maps_are_keyed_entry_arrays_is_proposed(self):
        text, flat = self.read("017-maps-as-keyed-entry-arrays.md")
        self.assertRegex(text, r"(?m)^# ADR 017: Maps are keyed entry arrays")
        self.assertRegex(text, r"(?m)^- Status: Proposed\s*$")
        self.assertRegex(text, r"(?m)^- Date: 2026-12-22\s*$")
        for phrase in ["ADR 004", "`additionalProperties: {$ref}`", "`AttrValue`", "pdk-ir",
                       "an empty list or map is a value"]:
            with self.subTest(phrase=phrase):
                self.assertIn(phrase, flat)

    def test_adr_018_value_only_where_evaluated_at_run_time_is_proposed(self):
        text, flat = self.read("018-value-only-where-evaluated-at-run-time.md")
        self.assertRegex(text, r"(?m)^# ADR 018: Value only where evaluated at run time")
        self.assertRegex(text, r"(?m)^- Status: Proposed\s*$")
        self.assertRegex(text, r"(?m)^- Date: 2026-12-22\s*$")
        for phrase in ["`environment.name`", "`concurrency.group`", "`approval.group`", "`ref`",
                       "`cron`", "matrix values", "every user-supplied string is a Value"]:
            with self.subTest(phrase=phrase):
                self.assertIn(phrase, flat)


if __name__ == "__main__":
    unittest.main()
