"""Acceptance tests for WP-01: the Markdown lint gate and the lint recipe."""

from __future__ import annotations

import shutil
import tempfile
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
        # The repository config ignores tests/fixtures/lint/ so the repo-wide
        # run stays green; lint a copy elsewhere with the same config instead.
        with tempfile.TemporaryDirectory() as tmp:
            shutil.copy(REPO_ROOT / "tests" / "fixtures" / "lint" / "bad.md", tmp)
            result = run(
                [str(MARKDOWNLINT), "--config", str(CONFIG), "--no-globs", "bad.md"],
                cwd=tmp,
            )
        output = result.stdout + result.stderr
        self.assertNotEqual(result.returncode, 0, output)
        self.assertIn("bad.md", output)
        for rule in ["MD009", "MD012", "MD018", "MD026"]:
            self.assertIn(rule, output)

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
