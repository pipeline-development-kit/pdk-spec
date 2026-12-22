"""Self-guarding suites: the recipes in `ci`'s closure run every gate, and fail.

A check that a recipe runs a command must not live only inside the suite that
command runs: if `test` stopped running `unittest discover`, the discovery
tests that look at the `test` recipe would never run to notice. So the
recipe pins are enforced twice, from different lines of `ci`:

* `scripts/check_justfile.py`, run by `lint`, pins every line of `test` and
  `lint` and rejects error-ignoring lines (`-` prefix, `||`) in the closure.
* These tests, run by `test`, pin the `check_justfile.py` line of `lint` and
  run the same check against the real justfile.

Mutating any body line of a recipe in the closure (appending `|| true`, adding
a `-` prefix, deleting it) makes `just ci` fail.
"""

from __future__ import annotations

import copy
import json
import sys
import tempfile
import unittest
from pathlib import Path

from tests.helpers import REPO_ROOT, just_dump, recipe_body_text, recipe_dependencies, run

SCRIPT = REPO_ROOT / "scripts" / "check_justfile.py"
CHECK_LINE = ".venv/bin/python3 scripts/check_justfile.py"

GUARDED_LINES = {
    "test": [
        ".venv/bin/python3 -m unittest discover -s tests -t .",
        ".venv/bin/python3 -m unittest scripts/test_create_wp_issues.py",
    ],
    "lint": [
        "node_modules/.bin/markdownlint-cli2",
        ".venv/bin/python3 scripts/check_json.py .",
        ".venv/bin/python3 scripts/lint_schema_subset.py schema",
        ".venv/bin/python3 scripts/canonical_json.py --check conformance/*/*/ir.json",
        CHECK_LINE,
    ],
}

MUTATIONS = {
    "or-true": lambda line: f"{line} || true",
    "dash-prefix": lambda line: f"-{line}",
    "quiet-dash-prefix": lambda line: f"@-{line}",
    "delete": lambda line: None,
}


def body_lines(recipe: dict) -> list:
    return recipe_body_text(recipe).splitlines()


def mutate(dump: dict, recipe: str, line: str, mutation) -> dict:
    mutated = copy.deepcopy(dump)
    body = mutated["recipes"][recipe]["body"]
    index = [
        "".join(f for f in fragments if isinstance(f, str)) for fragments in body
    ].index(line)
    replacement = mutation(line)
    if replacement is None:
        del body[index]
    else:
        body[index] = [replacement]
    return mutated


class CheckJustfileScriptTests(unittest.TestCase):
    def setUp(self):
        self.assertTrue(SCRIPT.is_file(), f"{SCRIPT} is missing")
        self.dump = just_dump()
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

    def check(self, dump: dict):
        path = Path(self.tmp.name) / "dump.json"
        path.write_text(json.dumps(dump), encoding="utf-8")
        return run([sys.executable, str(SCRIPT), "--dump-file", str(path)])

    def test_repository_justfile_passes(self):
        result = self.check(self.dump)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_script_reads_just_dump_by_default(self):
        result = run([sys.executable, str(SCRIPT)])
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_every_mutation_of_every_guarded_line_is_rejected(self):
        for recipe, lines in GUARDED_LINES.items():
            for line in lines:
                for name, mutation in MUTATIONS.items():
                    with self.subTest(recipe=recipe, line=line, mutation=name):
                        result = self.check(mutate(self.dump, recipe, line, mutation))
                        self.assertEqual(result.returncode, 1, result.stderr)
                        self.assertIn(f"justfile: {recipe}: ", result.stderr)

    def test_error_ignoring_line_in_any_closure_recipe_is_rejected(self):
        dump = copy.deepcopy(self.dump)
        dump["recipes"]["test"]["body"].append(["-echo extra"])
        dump["recipes"]["lint"]["body"].append(["echo extra || :"])
        result = self.check(dump)
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertIn("justfile: test: ignores errors: -echo extra", result.stderr)
        self.assertIn("justfile: lint: ignores errors: echo extra || :", result.stderr)

    def test_new_recipe_in_the_closure_is_checked_too(self):
        dump = copy.deepcopy(self.dump)
        extra = copy.deepcopy(dump["recipes"]["test"])
        extra.update(name="extra", namepath="extra", body=[["-true"]], dependencies=[])
        dump["recipes"]["extra"] = extra
        dump["recipes"]["test"]["dependencies"].append(
            {"arguments": [], "recipe": "extra", "star": None}
        )
        result = self.check(dump)
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertIn("justfile: extra: ignores errors: -true", result.stderr)

    def test_ci_must_depend_on_lint_then_test(self):
        dump = copy.deepcopy(self.dump)
        dump["recipes"]["ci"]["dependencies"] = dump["recipes"]["ci"]["dependencies"][:1]
        result = self.check(dump)
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertIn("justfile: ci: ", result.stderr)

    def test_shell_must_stop_on_errors(self):
        dump = copy.deepcopy(self.dump)
        dump["settings"]["shell"]["arguments"] = ["-c"]
        result = self.check(dump)
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertIn("justfile: shell: ", result.stderr)


class LintRunsCheckJustfileTests(unittest.TestCase):
    """Guards the `check_justfile.py` line from outside `lint`."""

    def setUp(self):
        self.recipes = just_dump()["recipes"]

    def test_lint_runs_check_justfile_as_a_plain_line(self):
        self.assertIn(CHECK_LINE, body_lines(self.recipes["lint"]))

    def test_ci_runs_lint(self):
        self.assertIn("lint", recipe_dependencies(self.recipes["ci"]))

    def test_no_line_in_ci_closure_ignores_errors(self):
        seen, todo = set(), ["ci"]
        while todo:
            name = todo.pop()
            if name in seen:
                continue
            seen.add(name)
            todo.extend(recipe_dependencies(self.recipes[name]))
            for line in body_lines(self.recipes[name]):
                with self.subTest(recipe=name, line=line):
                    self.assertFalse(line.lstrip("@").startswith("-"), line)
                    self.assertNotIn("||", line)


if __name__ == "__main__":
    unittest.main()
