"""Self-guarding suites: the recipes in `ci`'s closure run every gate, and fail.

A check that a recipe runs a command must not live only inside the suite that
command runs: if `test` stopped running `unittest discover`, the discovery
tests that look at the `test` recipe would never run to notice. So the
recipe pins are enforced twice, from different lines of `ci`:

* `scripts/check_justfile.py`, run by `lint`, pins the exact body and
  dependencies of every recipe in `ci`'s closure, the `-euo pipefail` shell,
  and rejects shebang and `[script]` recipes (they ignore `set shell`).
* These tests, run by `test`, pin the `check_justfile.py` line of `lint`
  literally, reject shebang and `[script]` recipes in the closure, and run the
  same check against the real justfile.

Mutating any body line of a recipe in the closure (appending `|| true` or
`; true`, adding a `-` prefix, deleting it) or turning a recipe into a
shebang or `[script]` recipe makes `just ci` fail.
"""

from __future__ import annotations

import copy
import json
import sys
import tempfile
import unittest
from pathlib import Path

from tests.helpers import (
    REPO_ROOT,
    import_script,
    just_dump,
    recipe_body_text,
    recipe_dependencies,
    run,
)

SCRIPT = REPO_ROOT / "scripts" / "check_justfile.py"
# Written out here on purpose, not read from the script: this pin guards the
# line that runs the script, so it must not depend on the script.
CHECK_LINE = ".venv/bin/python3 scripts/check_justfile.py"

LINE_MUTATIONS = {
    "or-true": lambda line: f"{line} || true",
    "semicolon-true": lambda line: f"{line}; true",
    "dash-prefix": lambda line: f"-{line}",
    "quiet-dash-prefix": lambda line: f"@-{line}",
    "delete": lambda line: None,
}


def body_lines(recipe: dict) -> list:
    return recipe_body_text(recipe).splitlines()


def text_lines(body: list) -> list:
    return ["".join(f for f in fragments if isinstance(f, str)) for fragments in body]


def mutate(dump: dict, recipe: str, line: str, mutation) -> dict:
    mutated = copy.deepcopy(dump)
    body = mutated["recipes"][recipe]["body"]
    lines = text_lines(body)
    assert line in lines, f"pinned line {line!r} is not in recipe {recipe!r}: {lines}"
    index = lines.index(line)
    replacement = mutation(line)
    if replacement is None:
        del body[index]
    else:
        body[index] = [replacement]
    return mutated


def ci_closure(recipes: dict) -> list:
    seen, todo = [], ["ci"]
    while todo:
        name = todo.pop(0)
        if name in seen:
            continue
        seen.append(name)
        todo.extend(recipe_dependencies(recipes[name]))
    return seen


class CheckJustfileScriptTests(unittest.TestCase):
    def setUp(self):
        self.assertTrue(SCRIPT.is_file(), f"{SCRIPT} is missing")
        self.module = import_script("check_justfile")
        self.pinned = self.module.PINNED_BODIES
        self.dump = just_dump()
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

    def check(self, dump: dict):
        path = Path(self.tmp.name) / "dump.json"
        path.write_text(json.dumps(dump), encoding="utf-8")
        return run([sys.executable, str(SCRIPT), "--dump-file", str(path)])

    def assertRejected(self, dump: dict, where: str, message: str = ""):
        result = self.check(dump)
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertIn(f"justfile: {where}: {message}", result.stderr)

    def test_repository_justfile_passes(self):
        result = self.check(self.dump)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_script_reads_just_dump_by_default(self):
        result = run([sys.executable, str(SCRIPT)])
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_pins_cover_exactly_ci_closure(self):
        self.assertEqual(sorted(self.pinned), sorted(ci_closure(self.dump["recipes"])))
        self.assertIn(CHECK_LINE, self.pinned["lint"]["body"])

    def test_every_mutation_of_every_pinned_line_is_rejected(self):
        for recipe, pin in self.pinned.items():
            for line in pin["body"]:
                for name, mutation in LINE_MUTATIONS.items():
                    with self.subTest(recipe=recipe, line=line, mutation=name):
                        self.assertRejected(
                            mutate(self.dump, recipe, line, mutation), recipe
                        )

    def test_added_and_reordered_lines_are_rejected(self):
        for recipe, pin in self.pinned.items():
            with self.subTest(recipe=recipe, change="added"):
                dump = copy.deepcopy(self.dump)
                dump["recipes"][recipe]["body"].append(["echo extra"])
                self.assertRejected(dump, recipe, "body is ")
            if len(pin["body"]) > 1:
                with self.subTest(recipe=recipe, change="reordered"):
                    dump = copy.deepcopy(self.dump)
                    dump["recipes"][recipe]["body"].reverse()
                    self.assertRejected(dump, recipe, "body is ")

    def test_shebang_recipe_in_closure_is_rejected(self):
        for recipe in self.pinned:
            with self.subTest(recipe=recipe, change="shebang line"):
                dump = copy.deepcopy(self.dump)
                dump["recipes"][recipe]["shebang"] = True
                dump["recipes"][recipe]["body"].insert(0, ["#!/usr/bin/env bash"])
                self.assertRejected(dump, recipe, "is a shebang recipe")
            with self.subTest(recipe=recipe, change="shebang flag only"):
                dump = copy.deepcopy(self.dump)
                dump["recipes"][recipe]["shebang"] = True
                self.assertRejected(dump, recipe, "is a shebang recipe")

    def test_script_attribute_in_closure_is_rejected(self):
        for recipe in self.pinned:
            with self.subTest(recipe=recipe):
                dump = copy.deepcopy(self.dump)
                dump["recipes"][recipe]["attributes"].append({"script": None})
                self.assertRejected(dump, recipe, "has a [script] attribute")

    def test_new_recipe_in_the_closure_is_rejected(self):
        dump = copy.deepcopy(self.dump)
        extra = copy.deepcopy(dump["recipes"]["test"])
        extra.update(name="extra", namepath="extra", body=[["true"]], dependencies=[])
        dump["recipes"]["extra"] = extra
        dump["recipes"]["test"]["dependencies"].append(
            {"arguments": [], "recipe": "extra", "star": None}
        )
        self.assertRejected(dump, "test", "depends on ")
        self.assertRejected(dump, "extra", "is in ci's closure but has no pinned body")

    def test_ci_must_depend_on_lint_then_test(self):
        dump = copy.deepcopy(self.dump)
        dump["recipes"]["ci"]["dependencies"].reverse()
        self.assertRejected(dump, "ci", "depends on ")

    def test_shell_must_stop_on_errors(self):
        dump = copy.deepcopy(self.dump)
        dump["settings"]["shell"]["arguments"] = ["-c"]
        self.assertRejected(dump, "shell")

    def test_pinned_body_may_handle_errors_itself(self):
        """Exact pins replace the old blunt `||` rule, so this is allowed."""
        pinned = copy.deepcopy(self.pinned)
        line = "gate || { echo 'gate failed' >&2; exit 1; }"
        pinned["test"]["body"] = pinned["test"]["body"] + [line]
        dump = copy.deepcopy(self.dump)
        dump["recipes"]["test"]["body"].append([line])
        self.assertEqual(self.module.check(dump, pinned), [])


class LintRunsCheckJustfileTests(unittest.TestCase):
    """Guards the `check_justfile.py` line and closure shape from outside `lint`."""

    def setUp(self):
        self.recipes = just_dump()["recipes"]

    def test_lint_runs_check_justfile_as_a_plain_line(self):
        self.assertIn(CHECK_LINE, body_lines(self.recipes["lint"]))

    def test_ci_runs_lint(self):
        self.assertIn("lint", recipe_dependencies(self.recipes["ci"]))

    def test_no_recipe_in_ci_closure_is_a_shebang_or_script_recipe(self):
        for name in ci_closure(self.recipes):
            with self.subTest(recipe=name):
                recipe = self.recipes[name]
                self.assertFalse(recipe["shebang"])
                self.assertNotIn(
                    "script",
                    [a if isinstance(a, str) else next(iter(a)) for a in recipe["attributes"]],
                )


if __name__ == "__main__":
    unittest.main()
