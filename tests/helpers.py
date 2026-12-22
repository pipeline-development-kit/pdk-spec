"""Shared helpers for the repository skeleton tests. Stdlib only."""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent


def run(args, cwd=REPO_ROOT, check=False):
    """Run a command and return the CompletedProcess with text output."""
    return subprocess.run(
        args, cwd=str(cwd), capture_output=True, text=True, check=check
    )


def require_tool(name: str) -> str:
    """Return the path of a required tool, failing loudly if it is missing."""
    path = shutil.which(name)
    if path is None:
        raise AssertionError(f"`{name}` is not installed; run `just bootstrap`")
    return path


def just_dump() -> dict:
    """The justfile as JSON, via `just --dump --dump-format json`."""
    require_tool("just")
    result = run(["just", "--dump", "--dump-format", "json"], check=True)
    return json.loads(result.stdout)


def recipe_body_text(recipe: dict) -> str:
    """Flatten a dumped recipe body into plain text lines."""
    lines = []
    for line in recipe.get("body", []):
        parts = []
        for fragment in line:
            if isinstance(fragment, str):
                parts.append(fragment)
            else:
                parts.append(json.dumps(fragment))
        lines.append("".join(parts))
    return "\n".join(lines)


def recipe_dependencies(recipe: dict) -> list:
    return [dep["recipe"] for dep in recipe.get("dependencies", [])]
