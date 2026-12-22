"""Tests for create_wp_issues.py. Stdlib only; no network and no gh calls.

Run with: python3 -m unittest scripts/test_create_wp_issues.py
"""

from __future__ import annotations

import io
import json
import sys
import unittest
from collections import Counter
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))

import create_wp_issues as cwi  # noqa: E402

SPEC_TEXT = cwi.SPEC_PATH.read_text(encoding="utf-8")

EXPECTED_PHASE1 = {
    "pdk-spec": ["01", "03", "05", "28"],
    "pdk-cli": ["01", "02", "04", "05", "07", "08", "10", "11", "16", "17", "19", "21",
                "22", "23", "27"],
    "pdk-synth-github": ["01", "09", "12", "13", "14", "15"],
    "pdk-constructs": ["01", "06", "11", "20", "25"],
    "pdk-policy-packs": ["01", "18"],
    "pdk-action": ["01", "24"],
    "pdk-templates": ["01", "22", "26"],
}


class FakeGh:
    """Records calls and answers `gh issue list` / `gh label list` from fixtures."""

    def __init__(self, titles=None, labels=None):
        self.titles = titles or {}
        self.labels = labels or {}
        self.calls = []

    def __call__(self, args):
        self.calls.append(list(args))
        repo = args[args.index("--repo") + 1].split("/", 1)[1]
        if args[:2] == ["issue", "list"]:
            return json.dumps([{"title": t} for t in self.titles.get(repo, [])])
        if args[:2] == ["label", "list"]:
            return json.dumps([{"name": n} for n in self.labels.get(repo, [])])
        if args[:2] == ["issue", "create"]:
            return "https://github.com/x/%s/issues/1\n" % repo
        return ""

    def created_titles(self):
        return [c[c.index("--title") + 1] for c in self.calls if c[:2] == ["issue", "create"]]


class ParseTest(unittest.TestCase):
    def test_parses_all_30_rows(self):
        wps = cwi.parse_work_packages(SPEC_TEXT)
        self.assertEqual([w.wp for w in wps], ["%02d" % n for n in range(1, 31)])
        by = {w.wp: w for w in wps}
        self.assertEqual(by["01"].depends_on, [])
        self.assertEqual(by["10"].depends_on, ["04", "06", "09"])
        self.assertEqual(by["29"].milestone, "Phase 2")
        self.assertEqual(by["05"].deliverable, "`pdk-schema-compat`")
        self.assertEqual(by["05"].depends_on, ["03"])

    def test_fails_loudly_on_too_few_rows(self):
        cut = SPEC_TEXT.split("| 10 | M1 |")[0] + "\n## Next\n"
        with self.assertRaises(ValueError):
            cwi.parse_work_packages(cut)

    def test_fails_without_heading(self):
        with self.assertRaises(ValueError):
            cwi.parse_work_packages(SPEC_TEXT.replace("### Work packages", "### Something"))


class PlanTest(unittest.TestCase):
    def setUp(self):
        self.wps = cwi.parse_work_packages(SPEC_TEXT)
        self.plan = cwi.build_plan(self.wps)

    def test_phase1_has_37_issues_with_expected_per_repo_counts(self):
        self.assertEqual(len(self.plan), 37)
        got = {}
        for i in self.plan:
            got.setdefault(i.repo, []).append(i.wp)
        self.assertEqual(got, EXPECTED_PHASE1)

    def test_titles_unique_per_repo(self):
        pairs = Counter((i.repo, i.title) for i in self.plan)
        self.assertEqual([p for p, n in pairs.items() if n > 1], [])

    def test_title_formats(self):
        titles = {(i.repo, i.wp): i.title for i in self.plan}
        self.assertEqual(titles[("pdk-constructs", "11")],
                         "WP-11: Tokens and implicit edges (constructs: tokens)")
        self.assertTrue(titles[("pdk-cli", "01")].endswith("(pdk-cli)"))
        self.assertEqual(titles[("pdk-cli", "04")],
                         "WP-04: `pdk-ir`: load, validate, canonical serialise")

    def test_labels(self):
        for i in self.plan:
            self.assertIn("work-package", i.labels)
            self.assertEqual(len([l for l in i.labels if l.startswith("milestone:")]), 1)
            self.assertEqual(len([l for l in i.labels if l.startswith("wave:")]), 1, i.title)
            for label in i.labels:
                self.assertIn(label, cwi.LABEL_DEFS)

    def test_notes_and_body(self):
        for i in self.plan:
            self.assertIn("## Definition of done", i.body)
            self.assertIn("**Branch:** `wp-%s-" % i.wp, i.body)
            self.assertEqual(cwi.WP01_NOTE in i.body, i.wp == "01" and i.repo != "pdk-spec")
            self.assertEqual(cwi.WP03_NOTE in i.body, i.wp == "03")

    def _issue(self, repo, wp):
        return next(i for i in self.plan if (i.repo, i.wp) == (repo, wp))

    def test_spec_wp05_depends_on_cli_checker(self):
        spec05 = self._issue("pdk-spec", "05")
        self.assertIn("- WP-03 (pdk-spec)", spec05.body)
        self.assertIn("- WP-05 (pdk-cli: checker)", spec05.body)
        self.assertIn(cwi.WP05_SPEC_NOTE, spec05.body)
        self.assertEqual(spec05.labels, ["work-package", "milestone:M0", "wave:0"])
        cli05 = self._issue("pdk-cli", "05")
        self.assertNotIn(cwi.WP05_SPEC_NOTE, cli05.body)
        self.assertNotIn("- WP-05 (pdk-cli: checker)", cli05.body)

    def test_spec_wp01_has_no_spec_lock(self):
        body = self._issue("pdk-spec", "01").body
        self.assertNotIn("spec.lock", body.split("**Scope in this repository:**")[1]
                         .split("\n")[0])
        self.assertNotIn(cwi.WP01_NOTE, body)
        self.assertIn("job named `ci`", body)
        self.assertIn("schema and Markdown lint gate", body)
        self.assertIn(cwi.WP01_NOTE, self._issue("pdk-cli", "01").body)

    def test_spec_sections_exist(self):
        headings = set(cwi.spec_headings(SPEC_TEXT))
        for name in list(cwi.SPEC_SECTIONS.values()) + list(cwi.SPEC_SECTION_OVERRIDES.values()):
            self.assertIn(name, headings)

    def test_phase2(self):
        plan = cwi.build_plan(self.wps, phase2=True)
        self.assertEqual([(i.repo, i.wp) for i in plan],
                         [("pdk-synth-jenkins", "29"), ("pdk-cli", "30")])
        for i in plan:
            self.assertIn("milestone:phase2", i.labels)

    def test_repo_filter(self):
        plan = cwi.build_plan(self.wps, repo_filter="pdk-action")
        self.assertEqual([i.wp for i in plan], ["01", "24"])


class DryRunTest(unittest.TestCase):
    def test_dry_run_makes_no_subprocess_calls(self):
        out = io.StringIO()
        with mock.patch("subprocess.run") as run, mock.patch("sys.stdout", out):
            self.assertEqual(cwi.main(["--dry-run"]), 0)
        run.assert_not_called()
        self.assertIn("Total: 37", out.getvalue())
        self.assertIn("pdk-cli: 15", out.getvalue())


class IdempotenceTest(unittest.TestCase):
    def setUp(self):
        self.plan = cwi.build_plan(cwi.parse_work_packages(SPEC_TEXT),
                                   repo_filter="pdk-policy-packs")

    def test_skips_existing_titles(self):
        existing = self.plan[0].title
        fake = FakeGh(titles={"pdk-policy-packs": [existing, "Unrelated"]},
                      labels={"pdk-policy-packs": list(cwi.LABEL_DEFS)})
        result = cwi.apply_plan(self.plan, cwi.GitHub("org", fake), out=io.StringIO())
        self.assertEqual(result, {"created": 1, "skipped": 1})
        self.assertEqual(fake.created_titles(), [self.plan[1].title])
        self.assertFalse(any(c[:2] == ["label", "create"] for c in fake.calls))

    def test_second_run_creates_nothing(self):
        fake = FakeGh(titles={"pdk-policy-packs": [i.title for i in self.plan]})
        result = cwi.apply_plan(self.plan, cwi.GitHub("org", fake), out=io.StringIO())
        self.assertEqual(result["created"], 0)
        self.assertEqual(fake.created_titles(), [])

    def test_creates_missing_labels(self):
        fake = FakeGh(labels={"pdk-policy-packs": ["work-package"]})
        cwi.apply_plan(self.plan, cwi.GitHub("org", fake), out=io.StringIO())
        made = sorted(c[2] for c in fake.calls if c[:2] == ["label", "create"])
        self.assertEqual(made, sorted({l for i in self.plan for l in i.labels} - {"work-package"}))


if __name__ == "__main__":
    unittest.main()
