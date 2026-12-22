"""Acceptance tests for WP-01: the Markdown lint gate and the lint recipe."""

from __future__ import annotations

import shutil
import tempfile
import unittest

import re
from pathlib import Path

from tests.helpers import REPO_ROOT, just_dump, recipe_body_text, run

# Paths the Markdown gate deliberately skips (mirrors "ignores" in CONFIG).
DOCUMENTED_IGNORES = [
    re.compile(r"^CLAUDE\.md$"),
    re.compile(r"^tests/fixtures/lint/"),
]
PLANTED_VIOLATION = "\n\n#planted-violation-without-space\n"
REPORTED_FILE = re.compile(r"^(\S+\.md):\d+", flags=re.MULTILINE)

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


def tracked_markdown():
    result = run(["git", "ls-files", "*.md"], check=True)
    return sorted(line for line in result.stdout.splitlines() if line)


def is_documented_ignore(path: str) -> bool:
    return any(pattern.search(path) for pattern in DOCUMENTED_IGNORES)


class MarkdownGateCoverageTests(unittest.TestCase):
    """The repo-wide gate must lint every tracked document, not just some."""

    def setUp(self):
        self.assertTrue(
            MARKDOWNLINT.exists(),
            "markdownlint-cli2 is not installed; run `just bootstrap`",
        )

    def test_repo_lint_reports_a_planted_violation_in_every_tracked_document(self):
        expected = [p for p in tracked_markdown() if not is_documented_ignore(p)]
        self.assertIn("docs/spec.md", expected)
        with tempfile.TemporaryDirectory() as tmp:
            copy = Path(tmp)
            tracked = run(["git", "ls-files"], check=True).stdout.splitlines()
            for relative in tracked:
                source = REPO_ROOT / relative
                if not source.is_file():
                    continue
                target = copy / relative
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(source, target)
            for relative in tracked_markdown():
                with open(copy / relative, "a", encoding="utf-8") as handle:
                    handle.write(PLANTED_VIOLATION)
            (copy / "node_modules").symlink_to(REPO_ROOT / "node_modules")
            result = run(["just", "lint"], cwd=copy)
        output = result.stdout + result.stderr
        self.assertNotEqual(result.returncode, 0, output)
        reported = sorted(set(REPORTED_FILE.findall(output)))
        self.assertEqual(reported, expected)


class LintRecipeTests(unittest.TestCase):
    def test_lint_recipe_runs_markdown_and_json_checks(self):
        body = recipe_body_text(just_dump()["recipes"]["lint"])
        self.assertIn("node_modules/.bin/markdownlint-cli2", body)
        self.assertIn("python3 scripts/check_json.py .", body)


if __name__ == "__main__":
    unittest.main()
