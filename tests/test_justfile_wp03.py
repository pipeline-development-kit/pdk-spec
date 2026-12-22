"""Acceptance tests for WP-03: justfile recipes for the venv, codegen and lint."""

from __future__ import annotations

import unittest

from tests.helpers import REPO_ROOT, just_dump, recipe_body_text, run


class JustfileWp03Tests(unittest.TestCase):
    def setUp(self):
        self.recipes = just_dump()["recipes"]

    def test_bootstrap_creates_venv_and_installs_hashed_requirements(self):
        body = recipe_body_text(self.recipes["bootstrap"])
        self.assertIn("python3 -m venv .venv", body)
        self.assertIn(".venv/bin/python3 -m pip install", body)
        self.assertIn("--require-hashes -r requirements-dev.txt", body)
        self.assertIn("bun install --frozen-lockfile", body)

    def test_requirements_pin_jsonschema_with_hashes(self):
        text = (REPO_ROOT / "requirements-dev.txt").read_text(encoding="utf-8")
        self.assertRegex(text, r"(?m)^jsonschema==4\.25\.1 \\$")
        for line in text.splitlines():
            if line and not line.startswith((" ", "#")):
                with self.subTest(requirement=line):
                    self.assertRegex(line, r"^[A-Za-z0-9_.-]+==[^ ]+( ; .+)? \\$")
        self.assertIn("--hash=sha256:", text)

    def test_test_and_lint_use_the_venv_python(self):
        test = recipe_body_text(self.recipes["test"])
        self.assertIn(".venv/bin/python3 -m unittest discover -s tests -t .", test)
        lint = recipe_body_text(self.recipes["lint"])
        self.assertIn(".venv/bin/python3 scripts/check_json.py .", lint)
        self.assertIn(".venv/bin/python3 scripts/lint_schema_subset.py schema", lint)

    def test_codegen_says_generated_types_live_in_consuming_repositories(self):
        result = run(["just", "codegen"])
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("pdk-cli", result.stdout)
        self.assertIn("pdk-constructs", result.stdout)
        self.assertTrue(result.stdout.startswith("codegen: "))


if __name__ == "__main__":
    unittest.main()
