#!/usr/bin/env python3
"""Check that every *.json file under a directory is well-formed JSON.

Rejects syntax errors and duplicate object keys. Prints one line per
problem as `<path>:<line>:<column>: <message>` on stderr and exits 1 if
any file is malformed. Syntax errors are reported where the parser stops;
a duplicate key is reported at the opening brace of the object that
contains it (the stdlib parser does not expose key positions). Skips
`.git/`, `node_modules/`, `.venv/`, `dist/` and the deliberately broken lint fixtures.
Stdlib only.

Usage: python3 scripts/check_json.py [ROOT]
"""

from __future__ import annotations

import json
import sys
from json.decoder import JSONObject
from json.scanner import py_make_scanner
from pathlib import Path

SKIPPED_DIRS = {".git", "node_modules", ".venv", "dist"}
SKIPPED_PATHS = {("tests", "fixtures", "lint")}


class DuplicateKey(ValueError):
    def __init__(self, key, doc=None, pos=0):
        super().__init__(f"duplicate key {key!r}")
        self.key = key
        self.located = doc is not None
        doc = doc or ""
        self.lineno = doc.count("\n", 0, pos) + 1
        self.colno = pos - (doc.rfind("\n", 0, pos) + 1) + 1


def _reject_duplicates(pairs):
    seen = {}
    for key, value in pairs:
        if key in seen:
            raise DuplicateKey(key)
        seen[key] = value
    return seen


class _StrictDecoder(json.JSONDecoder):
    """A decoder that knows where each object starts when a key repeats."""

    def __init__(self):
        super().__init__(object_pairs_hook=_reject_duplicates)

        def parse_object(s_and_end, *args, **kwargs):
            doc, end = s_and_end
            try:
                return JSONObject(s_and_end, *args, **kwargs)
            except DuplicateKey as err:
                if err.located:
                    raise  # already located by the innermost object
                raise DuplicateKey(err.key, doc, end - 1) from None

        self.parse_object = parse_object
        # The C scanner ignores parse_object; the pure-Python one honours it.
        self.scan_once = py_make_scanner(self)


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
        _StrictDecoder().decode(text)
    except json.JSONDecodeError as err:
        return f"{relative.as_posix()}:{err.lineno}:{err.colno}: {err.msg}"
    except DuplicateKey as err:
        return f"{relative.as_posix()}:{err.lineno}:{err.colno}: {err}"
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
