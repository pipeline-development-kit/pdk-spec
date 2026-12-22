"""Acceptance tests for WP-01: repository files (licence)."""

from __future__ import annotations

import hashlib
import unittest

from tests.helpers import REPO_ROOT


# sha256 of the verbatim text at https://www.apache.org/licenses/LICENSE-2.0.txt,
# byte for byte the same file as pdk-cli's LICENSE.
APACHE_2_0_SHA256 = "cfc7749b96f63bd31c3c42b5c471bf756814053e847c10f3eb003417bc523d30"


class LicenseTests(unittest.TestCase):
    def test_license_is_apache_2_0(self):
        path = REPO_ROOT / "LICENSE"
        self.assertTrue(path.is_file(), "LICENSE is missing")
        text = path.read_text(encoding="utf-8")
        self.assertIn("Apache License", text)
        self.assertIn("Version 2.0, January 2004", text)
        self.assertIn("http://www.apache.org/licenses/", text)
        self.assertIn("END OF TERMS AND CONDITIONS", text)

    def test_license_is_the_verbatim_apache_org_text(self):
        digest = hashlib.sha256((REPO_ROOT / "LICENSE").read_bytes()).hexdigest()
        self.assertEqual(digest, APACHE_2_0_SHA256)


if __name__ == "__main__":
    unittest.main()
