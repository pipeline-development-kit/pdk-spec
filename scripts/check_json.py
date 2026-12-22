#!/usr/bin/env python3
"""Check that every *.json file under a directory is well-formed JSON.

Rejects syntax errors and duplicate object keys. Prints one line per
problem as `<path>:<line>:<column>: <message>` on stderr and exits 1 if
any file is malformed. Stdlib only.

Usage: python3 scripts/check_json.py [ROOT]
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

SKIPPED_DIRS = {".git", "node_modules", "target", "pdk.out"}
SKIPPED_PATHS = {("tests", "fixtures", "lint")}


class DuplicateKey(ValueError):
    pass


def _reject_duplicates(pairs):
    seen = {}
    for key, value in pairs:
        if key in seen:
            raise DuplicateKey(f"duplicate key {key!r}")
        seen[key] = value
    return seen


def _is_skipped(relative: Path) -> bool:
    parts = relative.parts[:-1]
    if any(part in SKIPPED_DIRS for part in parts):
        return True
    return any(parts[: len(skip)] == skip for skip in SKIPPED_PATHS)


def json_files(root: Path):
    for path in sorted(root.rglob("*.json")):
        relative = path.relative_to(root)
        if path.is_file() and not _is_skipped(relative):
            yield relative


def check_file(root: Path, relative: Path):
    """Return an error line for a malformed file, or None if it is fine."""
    try:
        text = (root / relative).read_text(encoding="utf-8")
    except UnicodeDecodeError as err:
        return f"{relative.as_posix()}:1:1: not UTF-8 ({err.reason})"
    try:
        json.loads(text, object_pairs_hook=_reject_duplicates)
    except json.JSONDecodeError as err:
        return f"{relative.as_posix()}:{err.lineno}:{err.colno}: {err.msg}"
    except DuplicateKey as err:
        return f"{relative.as_posix()}:1:1: {err}"
    return None


def main(argv=None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    root = Path(argv[0] if argv else ".").resolve()
    errors = [e for e in (check_file(root, f) for f in json_files(root)) if e]
    for error in errors:
        print(error, file=sys.stderr)
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
