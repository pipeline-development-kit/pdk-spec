"""Acceptance tests for WP-01: the Markdown lint gate and the lint recipe."""

from __future__ import annotations

import unittest

from tests.helpers import REPO_ROOT, just_dump, recipe_body_text, run

MARKDOWNLINT = REPO_ROOT / "node_modules" / ".bin" / "markdownlint-cli2"
CONFIG = REPO_ROOT / ".markdownlint-cli2.jsonc"


class MarkdownLintTests(unittest.TestCase):
    def setUp(self):
        self.assertTrue(CONFIG.is_file(), f"{CONFIG} is missing")
        self.assertTrue(
            MARKDOWNLINT.exists(),
            "markdownlint-cli2 is not installed; run `just bootstrap`",
        )

    def test_markdown_lint_fails_on_violating_fixture(self):
        result = run(
            [str(MARKDOWNLINT), "--no-globs", "tests/fixtures/lint/bad.md"]
        )
        self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("bad.md", result.stdout + result.stderr)

    def test_repository_markdown_passes_lint(self):
        result = run([str(MARKDOWNLINT)])
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)


class LintRecipeTests(unittest.TestCase):
    def test_lint_recipe_runs_markdown_and_json_checks(self):
        body = recipe_body_text(just_dump()["recipes"]["lint"])
        self.assertIn("node_modules/.bin/markdownlint-cli2", body)
        self.assertIn("python3 scripts/check_json.py .", body)


if __name__ == "__main__":
    unittest.main()
