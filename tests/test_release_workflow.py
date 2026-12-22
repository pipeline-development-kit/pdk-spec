"""Acceptance tests for WP-03: the tag-triggered release workflow (ADR 015).

Structural text checks, like test_ci_workflow.py (the stdlib has no YAML parser).
"""

from __future__ import annotations

import re
import unittest

from tests.helpers import REPO_ROOT
from tests.test_ci_workflow import PINNED_USES, top_level_block

WORKFLOW = REPO_ROOT / ".github" / "workflows" / "release.yml"


def job_block(text: str, job: str) -> str:
    jobs = top_level_block(text, "jobs")
    match = re.search(rf"(?ms)^  {re.escape(job)}:\s*\n(.*?)(?=^  [\w-]+:\s*$|\Z)", jobs)
    assert match, f"job {job} not found"
    return match.group(1)


class ReleaseWorkflowTests(unittest.TestCase):
    def setUp(self):
        self.assertTrue(WORKFLOW.is_file(), f"{WORKFLOW} is missing")
        self.text = WORKFLOW.read_text(encoding="utf-8")

    def test_triggers_only_on_push_of_v_tags(self):
        on = top_level_block(self.text, "on")
        self.assertRegex(on, r"(?m)^  push:\s*\n    tags:\s*\[\s*['\"]v\*['\"]\s*\]\s*$")
        self.assertNotIn("branches", on)
        self.assertNotIn("pull_request", on)

    def test_top_level_permissions_grant_nothing(self):
        self.assertRegex(self.text, r"(?m)^permissions:\s*\{\}\s*$")

    def test_jobs_are_verify_then_publish(self):
        jobs = top_level_block(self.text, "jobs")
        self.assertEqual(re.findall(r"(?m)^  ([\w-]+):\s*$", jobs), ["verify", "publish"])
        self.assertRegex(job_block(self.text, "publish"), r"(?m)^    needs:\s*verify\s*$")

    def test_only_publish_has_contents_write(self):
        verify = job_block(self.text, "verify")
        publish = job_block(self.text, "publish")
        self.assertRegex(verify, r"(?m)^    permissions:\s*\n      contents:\s*read\s*$")
        self.assertRegex(publish, r"(?m)^    permissions:\s*\n      contents:\s*write\s*$")
        self.assertEqual(self.text.count("contents: write"), 1)

    def test_verify_runs_just_bootstrap_then_just_ci(self):
        runs = re.findall(r"(?m)^\s*(?:-\s+)?run:\s*(.+?)\s*$", job_block(self.text, "verify"))
        self.assertEqual(runs, ["just bootstrap", "just ci"])

    def test_publish_builds_the_tarball_for_the_tag_version_and_uploads_both_files(self):
        publish = job_block(self.text, "publish")
        self.assertIn('just release-tarball "${GITHUB_REF_NAME#v}"', publish)
        self.assertIn('dist/pdk-spec-${GITHUB_REF_NAME#v}.tar.gz', publish)
        self.assertIn('dist/pdk-spec-${GITHUB_REF_NAME#v}.tar.gz.sha256', publish)
        self.assertIn("gh release", publish)
        self.assertIn("GH_TOKEN: ${{ github.token }}", publish)

    def test_no_expression_is_interpolated_into_a_run_script(self):
        in_run = False
        for line in self.text.splitlines():
            if re.match(r"^\s*(?:-\s+)?run:", line):
                in_run = True
            elif re.match(r"^\s*(?:-\s+)?[\w-]+:", line) and not line.startswith(" " * 10):
                in_run = False
            if in_run:
                with self.subTest(line=line.strip()):
                    self.assertNotIn("${{", line)

    def test_checkouts_do_not_persist_credentials(self):
        self.assertEqual(self.text.count("actions/checkout@"), self.text.count("persist-credentials: false"))

    def test_every_action_is_pinned_to_full_commit_sha_with_version_comment(self):
        uses = [line for line in self.text.splitlines() if re.search(r"\buses:", line)]
        self.assertGreater(len(uses), 0)
        for line in uses:
            with self.subTest(line=line.strip()):
                self.assertRegex(line, PINNED_USES)


if __name__ == "__main__":
    unittest.main()
