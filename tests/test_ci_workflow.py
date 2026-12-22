"""Acceptance tests for WP-01: the bootstrap CI workflow.

The stdlib has no YAML parser, so these are structural text checks on a
deliberately simple workflow file.
"""

from __future__ import annotations

import re
import unittest

from tests.helpers import REPO_ROOT

WORKFLOW = REPO_ROOT / ".github" / "workflows" / "ci.yml"

PINNED_USES = re.compile(
    r"^\s*(?:-\s+)?uses:\s+[\w.-]+/[\w./-]+@[0-9a-f]{40}\s+#\s+v\d+(?:\.\d+){0,2}\s*$"
)


def top_level_block(text: str, key: str) -> str:
    """Return the lines indented under a top-level `key:`."""
    lines = text.splitlines()
    out = []
    inside = False
    for line in lines:
        if re.match(rf"^{re.escape(key)}:\s*$", line):
            inside = True
            continue
        if inside:
            if line and not line[0].isspace() and not line.startswith("#"):
                break
            out.append(line)
    return "\n".join(out)


class CiWorkflowTests(unittest.TestCase):
    def setUp(self):
        self.assertTrue(WORKFLOW.is_file(), f"{WORKFLOW} is missing")
        self.text = WORKFLOW.read_text(encoding="utf-8")

    def test_workflow_has_single_job_with_id_ci(self):
        jobs = top_level_block(self.text, "jobs")
        job_ids = re.findall(r"^  ([\w-]+):\s*$", jobs, flags=re.MULTILINE)
        self.assertEqual(job_ids, ["ci"])

    def test_workflow_triggers_on_pull_request_and_push_to_main(self):
        on = top_level_block(self.text, "on")
        self.assertRegex(on, r"(?m)^  pull_request:")
        self.assertRegex(on, r"(?m)^  push:\s*\n    branches:\s*\[\s*main\s*\]")

    def test_ci_job_runs_just_bootstrap_then_just_ci(self):
        runs = re.findall(r"^\s*(?:-\s+)?run:\s*(.+?)\s*$", self.text, re.MULTILINE)
        self.assertEqual(runs, ["just bootstrap", "just ci"])

    def test_every_third_party_action_is_pinned_to_full_commit_sha_with_version_comment(
        self,
    ):
        uses_lines = [
            line for line in self.text.splitlines() if re.search(r"\buses:", line)
        ]
        self.assertGreater(len(uses_lines), 0)
        for line in uses_lines:
            with self.subTest(line=line.strip()):
                self.assertRegex(line, PINNED_USES)


WORKFLOWS = sorted((REPO_ROOT / ".github" / "workflows").glob("*.yml"))
SETUP_JUST = re.compile(
    r"^(?P<indent> *)- uses: extractions/setup-just@\S+.*\n"
    r"(?P=indent)  with:\n"
    r"(?P=indent)    just-version: (?P<version>\S+) *$",
    re.MULTILINE,
)


class JustVersionTests(unittest.TestCase):
    """`check_justfile.py` parses `just --dump --dump-format json`, so a new
    `just` release must not change that format under CI unannounced."""

    def test_every_setup_just_step_pins_an_exact_version(self):
        versions = []
        for path in WORKFLOWS:
            text = path.read_text(encoding="utf-8")
            steps = text.count("uses: extractions/setup-just@")
            pinned = SETUP_JUST.findall(text)
            with self.subTest(workflow=path.name):
                self.assertEqual(len(pinned), steps, "setup-just step without just-version")
                for _indent, version in pinned:
                    self.assertRegex(version, r"^\d+\.\d+\.\d+$")
                    versions.append(version)
        self.assertGreater(len(versions), 0)
        self.assertEqual(len(set(versions)), 1, f"workflows disagree: {versions}")


if __name__ == "__main__":
    unittest.main()
