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


def job_permissions(block: str):
    """The scopes under a job's `permissions:` key, as stripped lines.

    Returns None if the job has no block-form permissions (an inline value such
    as `permissions: write-all` is returned as a one-item list of that value).
    """
    lines = block.splitlines()
    for index, line in enumerate(lines):
        match = re.match(r"^    permissions:\s*(.*?)\s*$", line)
        if not match:
            continue
        if match.group(1):
            return [match.group(1)]
        scopes = []
        for scope in lines[index + 1:]:
            if scope.strip() and not scope.startswith("      "):
                break
            if scope.strip():
                scopes.append(scope.strip())
        return scopes
    return None


class ReleaseWorkflowTests(unittest.TestCase):
    def setUp(self):
        self.assertTrue(WORKFLOW.is_file(), f"{WORKFLOW} is missing")
        self.text = WORKFLOW.read_text(encoding="utf-8")

    def test_triggers_only_on_push_of_v_tags(self):
        on = top_level_block(self.text, "on")
        self.assertRegex(on, r"(?m)^  push:\s*\n    tags:\s*\[\s*['\"]v\*['\"]\s*\]\s*$")
        self.assertNotIn("branches", on)
        self.assertNotIn("pull_request", on)

    def test_top_level_permissions_are_exactly_empty(self):
        top = re.findall(r"(?m)^permissions:(.*)$", self.text)
        self.assertEqual([t.strip() for t in top], ["{}"])
        self.assertEqual(top_level_block(self.text, "permissions").strip(), "")

    def test_jobs_are_verify_then_publish(self):
        jobs = top_level_block(self.text, "jobs")
        self.assertEqual(re.findall(r"(?m)^  ([\w-]+):\s*$", jobs), ["verify", "publish"])
        self.assertRegex(job_block(self.text, "publish"), r"(?m)^    needs:\s*verify\s*$")

    def test_verify_permissions_are_exactly_contents_read(self):
        self.assertEqual(job_permissions(job_block(self.text, "verify")), ["contents: read"])

    def test_publish_permissions_are_exactly_contents_write(self):
        self.assertEqual(job_permissions(job_block(self.text, "publish")), ["contents: write"])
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

    def test_publish_never_overwrites_an_existing_release(self):
        publish = job_block(self.text, "publish")
        self.assertNotIn("--clobber", self.text)
        self.assertNotIn("gh release upload", self.text)
        self.assertNotIn("gh release view", self.text)
        self.assertRegex(publish, r'gh release create "\$GITHUB_REF_NAME" .*--verify-tag')

    def test_publish_checks_the_tagged_commit_is_on_main_before_building(self):
        publish = job_block(self.text, "publish")
        self.assertRegex(publish, r"(?m)^          fetch-depth: 0\s*$")
        check = 'git merge-base --is-ancestor "$GITHUB_SHA" origin/main'
        self.assertIn(check, publish)
        self.assertLess(publish.index(check), publish.index("just release-tarball"))


if __name__ == "__main__":
    unittest.main()
