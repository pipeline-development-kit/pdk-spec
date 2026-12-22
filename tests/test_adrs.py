"""Acceptance tests for WP-01: ADR 015 and the ADR template invariant."""

from __future__ import annotations

import re
import unittest

from tests.helpers import REPO_ROOT

ADR_DIR = REPO_ROOT / "docs" / "adr"
ADR_015 = ADR_DIR / "015-spec-lock-and-release-tarball.md"
ADR_FILE = re.compile(r"^(\d{3})-[a-z0-9-]+\.md$")


def adr_files():
    return sorted(p for p in ADR_DIR.iterdir() if ADR_FILE.match(p.name))


def readme_table_links():
    text = (ADR_DIR / "README.md").read_text(encoding="utf-8")
    return re.findall(r"^\| \[(\d{3})\]\(([^)]+)\) \|", text, flags=re.MULTILINE)


class Adr015Tests(unittest.TestCase):
    def setUp(self):
        self.assertTrue(ADR_015.is_file(), f"{ADR_015} is missing")
        self.text = ADR_015.read_text(encoding="utf-8")
        # Normalise wrapping so phrases can be matched across line breaks.
        self.flat = " ".join(self.text.split())

    def test_adr_015_spec_lock_is_proposed_and_dated(self):
        self.assertRegex(self.text, r"(?m)^# ADR 015: ")
        self.assertRegex(self.text, r"(?m)^- Status: Proposed\s*$")
        self.assertRegex(self.text, r"(?m)^- Date: 2026-12-22\s*$")

    def test_adr_015_records_the_spec_lock_contract(self):
        required = [
            # spec.lock format
            "`spec.lock`",
            '{"version": "<semver>", "sha256": "<hex>"}',
            '{"version": null, "sha256": null}',
            # release format
            "`v<version>`",
            "`pdk-spec-<version>.tar.gz`",
            "`pdk-spec-<version>.tar.gz.sha256`",
            "`schema/`",
            "`conformance/`",
            "no top-level directory",
            # sync script
            "`scripts/sync-spec.sh`",
            "`just sync-spec`",
            "POSIX shell",
            "spec.lock is unpinned; nothing to sync",
            "`$PDK_SPEC_TARBALL`",
            "`vendor/spec/` is committed",
        ]
        for phrase in required:
            with self.subTest(phrase=phrase):
                self.assertIn(phrase, self.flat)

    def test_adr_015_failure_modes_leave_vendor_spec_untouched(self):
        for failure in ["SHA-256 mismatch", "Half-pinned lock", "Missing tarball"]:
            with self.subTest(failure=failure):
                match = re.search(
                    rf"\*\*{failure}[^*]*\*\*(.+?)(?=\n\s*- \*\*|\n\n)",
                    self.text,
                    flags=re.DOTALL,
                )
                self.assertIsNotNone(match, f"no bullet for {failure}")
                body = " ".join(match.group(1).split())
                self.assertIn("exits non-zero", body)
                self.assertIn("leaves `vendor/spec/` untouched", body)
        self.assertIn("exactly one of `version` and `sha256`", self.flat)

    def test_adr_015_rejects_submodule_and_registry(self):
        rejected = re.search(
            r"## Rejected alternative\n(.+?)\n## ", self.text, flags=re.DOTALL
        )
        self.assertIsNotNone(rejected)
        self.assertIn("submodule", rejected.group(1))
        self.assertIn("registry", rejected.group(1))


class AdrTemplateTests(unittest.TestCase):
    def test_every_adr_follows_the_template(self):
        for path in adr_files():
            with self.subTest(adr=path.name):
                text = path.read_text(encoding="utf-8")
                number = ADR_FILE.match(path.name).group(1)
                self.assertRegex(text, rf"^# ADR {number}: \S")
                self.assertRegex(text, r"(?m)^- Status: \S")
                self.assertRegex(text, r"(?m)^- Date: \d{4}-\d{2}-\d{2}\s*$")
                headings = re.findall(r"(?m)^## (.+?)\s*$", text)
                self.assertEqual(
                    headings, ["Decision", "Rejected alternative", "Reason"]
                )

    def test_readme_table_lists_exactly_the_adr_files(self):
        on_disk = [(ADR_FILE.match(p.name).group(1), p.name) for p in adr_files()]
        self.assertEqual(readme_table_links(), on_disk)


if __name__ == "__main__":
    unittest.main()
