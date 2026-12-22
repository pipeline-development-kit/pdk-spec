"""Acceptance tests for WP-01: repository files (licence)."""

from __future__ import annotations

import unittest

from tests.helpers import REPO_ROOT


class LicenseTests(unittest.TestCase):
    def test_license_is_apache_2_0(self):
        path = REPO_ROOT / "LICENSE"
        self.assertTrue(path.is_file(), "LICENSE is missing")
        text = path.read_text(encoding="utf-8")
        self.assertIn("Apache License", text)
        self.assertIn("Version 2.0, January 2004", text)
        self.assertIn("http://www.apache.org/licenses/", text)
        self.assertIn("END OF TERMS AND CONDITIONS", text)


if __name__ == "__main__":
    unittest.main()
