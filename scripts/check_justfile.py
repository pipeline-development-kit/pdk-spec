#!/usr/bin/env python3
"""Check that `just ci` runs every gate and stops on the first failure.

Reads `just --dump --dump-format json` (or the file given with --dump-file)
and reports each problem as `justfile: <where>: <message>` on stderr, exiting
1 if there is any:

  * every recipe in `ci`'s dependency closure has a pinned body and pinned
    dependencies below, and matches them exactly (every line, in order);
  * no recipe in the closure is a shebang recipe or has the `[script]`
    attribute, since those ignore the `set shell` flags;
  * the shell runs with `-euo pipefail`.

just renders the `-` (ignore errors) and `@` prefixes inside the line text,
so exact bodies also reject `-cmd`, `cmd || true` and `cmd; true`.

`lint` runs this script, so the pins on the `test` recipe live outside the
suite that `test` runs. tests/test_check_justfile.py pins this script's line
in `lint` from the other side. Stdlib only.

Usage: python3 scripts/check_justfile.py [--dump-file PATH]
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

SHELL = {"command": "bash", "arguments": ["-euo", "pipefail", "-c"]}

PINNED_BODIES = {
    "ci": {"dependencies": ["lint", "test"], "body": []},
    "lint": {
        "dependencies": [],
        "body": [
            "node_modules/.bin/markdownlint-cli2",
            ".venv/bin/python3 scripts/check_json.py .",
            ".venv/bin/python3 scripts/lint_schema_subset.py schema",
            ".venv/bin/python3 scripts/canonical_json.py --check conformance/*/*/ir.json",
            ".venv/bin/python3 scripts/check_justfile.py",
        ],
    },
    "test": {
        "dependencies": [],
        "body": [
            ".venv/bin/python3 -m unittest discover -s tests -t .",
            ".venv/bin/python3 -m unittest scripts/test_create_wp_issues.py",
        ],
    },
}


def body_lines(recipe: dict) -> list:
    """Body lines as text; interpolations are rendered as JSON."""
    return [
        "".join(f if isinstance(f, str) else json.dumps(f) for f in line)
        for line in recipe.get("body", [])
    ]


def dependencies(recipe: dict) -> list:
    return [dep["recipe"] for dep in recipe.get("dependencies", [])]


def attribute_names(recipe: dict) -> list:
    return [a if isinstance(a, str) else next(iter(a), "") for a in recipe.get("attributes", [])]


def closure(recipes: dict, root: str) -> list:
    seen, todo = [], [root]
    while todo:
        name = todo.pop(0)
        if name in seen or name not in recipes:
            continue
        seen.append(name)
        todo.extend(dependencies(recipes[name]))
    return seen


def check(dump: dict, pinned: dict = PINNED_BODIES) -> list:
    problems = []
    recipes = dump.get("recipes", {})
    shell = dump.get("settings", {}).get("shell")
    if shell != SHELL:
        problems.append(("shell", f"is {shell}, expected {SHELL}"))
    for name in pinned:
        if name not in recipes:
            problems.append((name, "recipe is missing"))
    for name in closure(recipes, "ci"):
        recipe = recipes[name]
        if recipe.get("shebang"):
            problems.append((name, "is a shebang recipe, which ignores `set shell`"))
        if "script" in attribute_names(recipe):
            problems.append((name, "has a [script] attribute, which ignores `set shell`"))
        if name not in pinned:
            problems.append((name, "is in ci's closure but has no pinned body"))
            continue
        deps = dependencies(recipe)
        if deps != pinned[name]["dependencies"]:
            problems.append(
                (name, f"depends on {deps}, expected {pinned[name]['dependencies']}")
            )
        lines = body_lines(recipe)
        if lines != pinned[name]["body"]:
            problems.append((name, f"body is {lines}, expected {pinned[name]['body']}"))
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
