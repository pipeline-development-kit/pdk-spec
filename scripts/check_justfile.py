#!/usr/bin/env python3
"""Check that `just ci` runs every gate and stops on the first failure.

Reads `just --dump --dump-format json` (or the file given with --dump-file)
and reports each problem as `justfile: <where>: <message>` on stderr, exiting
1 if there is any:

  * `ci` depends on `lint` then `test`;
  * the shell runs with `-euo pipefail`;
  * `test` and `lint` each run every pinned line below, verbatim, as a line
    of their own;
  * no body line of any recipe in `ci`'s dependency closure ignores errors
    (a `-` prefix, or `||`).

`lint` runs this script, so the checks on the `test` recipe live outside the
suite that `test` runs. tests/test_check_justfile.py pins this script's line
in `lint` from the other side. Stdlib only.

Usage: python3 scripts/check_justfile.py [--dump-file PATH]
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

CI_DEPENDENCIES = ["lint", "test"]
SHELL = {"command": "bash", "arguments": ["-euo", "pipefail", "-c"]}

PINNED_LINES = {
    "test": [
        ".venv/bin/python3 -m unittest discover -s tests -t .",
        ".venv/bin/python3 -m unittest scripts/test_create_wp_issues.py",
    ],
    "lint": [
        "node_modules/.bin/markdownlint-cli2",
        ".venv/bin/python3 scripts/check_json.py .",
        ".venv/bin/python3 scripts/lint_schema_subset.py schema",
        ".venv/bin/python3 scripts/canonical_json.py --check conformance/*/*/ir.json",
        ".venv/bin/python3 scripts/check_justfile.py",
    ],
}


def body_lines(recipe: dict) -> list:
    """Body lines as text; interpolations are rendered as JSON."""
    return [
        "".join(f if isinstance(f, str) else json.dumps(f) for f in line)
        for line in recipe.get("body", [])
    ]


def dependencies(recipe: dict) -> list:
    return [dep["recipe"] for dep in recipe.get("dependencies", [])]


def closure(recipes: dict, root: str) -> list:
    seen, todo = [], [root]
    while todo:
        name = todo.pop(0)
        if name in seen or name not in recipes:
            continue
        seen.append(name)
        todo.extend(dependencies(recipes[name]))
    return seen


def ignores_errors(line: str) -> bool:
    return line.lstrip("@").startswith("-") or "||" in line


def check(dump: dict) -> list:
    problems = []
    recipes = dump.get("recipes", {})
    if "ci" not in recipes:
        return [("ci", "recipe is missing")]
    deps = dependencies(recipes["ci"])
    if deps != CI_DEPENDENCIES:
        problems.append(("ci", f"depends on {deps}, expected {CI_DEPENDENCIES}"))
    shell = dump.get("settings", {}).get("shell")
    if shell != SHELL:
        problems.append(("shell", f"is {shell}, expected {SHELL}"))
    for name, pinned in PINNED_LINES.items():
        lines = body_lines(recipes.get(name, {}))
        for line in pinned:
            if line not in lines:
                problems.append((name, f"does not run: {line}"))
    for name in closure(recipes, "ci"):
        for line in body_lines(recipes[name]):
            if ignores_errors(line):
                problems.append((name, f"ignores errors: {line}"))
    return problems


def main(argv=None) -> int:
    args = argv if argv is not None else sys.argv[1:]
    if args[:1] == ["--dump-file"] and len(args) == 2:
        text = Path(args[1]).read_text(encoding="utf-8")
    elif not args:
        text = subprocess.run(
            ["just", "--dump", "--dump-format", "json"],
            capture_output=True,
            text=True,
            check=True,
        ).stdout
    else:
        print(__doc__, file=sys.stderr)
        return 2
    problems = check(json.loads(text))
    for where, message in problems:
        print(f"justfile: {where}: {message}", file=sys.stderr)
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
