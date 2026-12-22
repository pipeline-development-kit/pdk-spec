"""Acceptance tests for WP-01: the justfile exposes the standard recipes."""

from __future__ import annotations

import unittest

from tests.helpers import (
    REPO_ROOT,
    just_dump,
    recipe_body_text,
    recipe_dependencies,
    run,
)

STANDARD_RECIPES = {
    "bootstrap",
    "test",
    "test-all",
    "golden",
    "e2e",
    "mutants",
    "lint",
    "ci",
}

PLACEHOLDER_RECIPES = ["golden", "e2e", "mutants"]


class JustfileTests(unittest.TestCase):
    def setUp(self):
        self.assertTrue((REPO_ROOT / "justfile").is_file(), "justfile is missing")
        self.recipes = just_dump()["recipes"]

    def test_justfile_defines_every_standard_recipe(self):
        missing = STANDARD_RECIPES - set(self.recipes)
        self.assertEqual(missing, set(), f"missing recipes: {sorted(missing)}")

    def test_placeholder_recipes_print_nothing_to_do_and_exit_zero(self):
        for name in PLACEHOLDER_RECIPES:
            with self.subTest(recipe=name):
                result = run(["just", name])
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(
                    result.stdout.strip(), f"{name}: nothing to do in pdk-spec yet"
                )

    def test_test_recipe_runs_existing_wp_issue_script_tests(self):
        body = recipe_body_text(self.recipes["test"])
        self.assertIn("python3 -m unittest scripts/test_create_wp_issues.py", body)
        self.assertIn("python3 -m unittest discover -s tests -t .", body)

    def test_test_all_runs_everything_test_runs(self):
        recipe = self.recipes["test-all"]
        self.assertIn("test", recipe_dependencies(recipe))

    def test_ci_recipe_runs_lint_then_tests_in_order(self):
        recipe = self.recipes["ci"]
        self.assertEqual(recipe_dependencies(recipe), ["lint", "test"])
        self.assertEqual(recipe_body_text(recipe).strip(), "")

    def test_ci_does_not_depend_on_bootstrap(self):
        self.assertNotIn("bootstrap", recipe_dependencies(self.recipes["ci"]))

    def test_bootstrap_installs_pinned_lint_tooling(self):
        body = recipe_body_text(self.recipes["bootstrap"])
        self.assertIn("bun install --frozen-lockfile", body)


if __name__ == "__main__":
    unittest.main()
