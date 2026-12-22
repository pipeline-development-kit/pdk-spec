#!/usr/bin/env python3
"""Canonical serialisation of pdk IR documents (ADR 016).

The canonical form is RFC 8785 (JSON Canonicalization Scheme) applied after
sorting every set-valued array the IR schema marks:

- `x-pdk-set: true` arrays of strings are sorted by UTF-16 code units;
- `x-pdk-set-key: "<prop>"` arrays of objects ("keyed sets", ADR 017) are
  sorted by the string value of `<prop>`, again by UTF-16 code units.

Output is UTF-8 with no trailing newline. Stdlib only.

Usage:
  python3 scripts/canonical_json.py --check FILE...   # exit 1 if not canonical
  python3 scripts/canonical_json.py --write FILE...   # rewrite in place
"""

from __future__ import annotations

import argparse
import json
import math
import random
import sys
from decimal import Decimal
from pathlib import Path
from typing import Any, Callable, List, Optional, Tuple

REPO_ROOT = Path(__file__).resolve().parent.parent
IR_SCHEMA_PATH = REPO_ROOT / "schema" / "ir" / "v1" / "ir.schema.json"


class CanonicalError(ValueError):
    """The input cannot be canonicalised (duplicate keys, NaN, lone surrogates)."""


# --- parsing ----------------------------------------------------------------


def _reject_duplicates(pairs):
    out = {}
    for key, value in pairs:
        if key in out:
            raise CanonicalError(f"duplicate key {key!r} in one object")
        out[key] = value
    return out


def _reject_constant(name):
    raise CanonicalError(f"invalid JSON: {name} is not a JSON value")


# Integers must be exact IEEE-754 doubles, as RFC 8785 and every JSON
# implementation the IR crosses (JavaScript, Rust, Java, Go) agree on.
MAX_SAFE_INTEGER = 2**53 - 1


def _parse_int(text: str) -> int:
    # Check the length first so huge literals never reach int().
    digits = text.lstrip("-")
    if len(digits) > 16 or abs(int(text)) > MAX_SAFE_INTEGER:
        raise CanonicalError(
            f"integer out of range: {text[:24]}{'...' if len(text) > 24 else ''} "
            f"is outside +-{MAX_SAFE_INTEGER}"
        )
    return int(text)


def loads(data) -> Any:
    """Parse JSON text or bytes.

    Rejects duplicate keys, NaN and Infinity, integers outside +-(2^53 - 1)
    and malformed JSON or UTF-8, all as CanonicalError with a clear message.
    """
    if isinstance(data, bytes):
        try:
            data = data.decode("utf-8")
        except UnicodeDecodeError as err:
            raise CanonicalError(f"not UTF-8: byte {err.start}") from None
    try:
        return json.loads(
            data,
            object_pairs_hook=_reject_duplicates,
            parse_constant=_reject_constant,
            parse_int=_parse_int,
        )
    except json.JSONDecodeError as err:
        raise CanonicalError(f"invalid JSON: {err.msg} at line {err.lineno} column {err.colno}") from None


def load_ir_schema() -> dict:
    return loads(IR_SCHEMA_PATH.read_bytes())


# --- RFC 8785 serialisation --------------------------------------------------


def _utf16_key(text: str) -> bytes:
    return text.encode("utf-16-be", "surrogatepass")


def _string(text: str) -> str:
    for ch in text:
        if 0xD800 <= ord(ch) <= 0xDFFF:
            raise CanonicalError("lone surrogate in string")
    # json.dumps with ensure_ascii=False escapes exactly what RFC 8785 requires:
    # '"', '\\', the short forms \b \f \n \r \t, and other controls as \u00xx.
    return json.dumps(text, ensure_ascii=False)


def format_number(value) -> str:
    """ECMAScript Number.prototype.toString, as RFC 8785 section 3.2.2.3 requires."""
    if isinstance(value, bool):
        raise TypeError("booleans are not numbers")
    if isinstance(value, int):
        if abs(value) > MAX_SAFE_INTEGER:
            raise CanonicalError(f"integer out of range: {value} is outside +-{MAX_SAFE_INTEGER}")
        return str(value)
    if not math.isfinite(value):
        raise CanonicalError("NaN and Infinity are not valid JSON")
    if value == 0:
        return "0"
    sign = "-" if value < 0 else ""
    # repr() is the shortest string that round-trips, as ECMAScript requires.
    parsed = Decimal(repr(abs(value))).as_tuple()
    digits = "".join(str(d) for d in parsed.digits).lstrip("0")
    exponent = parsed.exponent + (len(digits) - len(digits.rstrip("0")))
    digits = digits.rstrip("0")
    k = len(digits)
    # value == 0.<digits> * 10**n
    n = k + exponent
    if k <= n <= 21:
        out = digits + "0" * (n - k)
    elif 0 < n <= 21:
        out = digits[:n] + "." + digits[n:]
    elif -6 < n <= 0:
        out = "0." + "0" * (-n) + digits
    else:
        e = n - 1
        out = digits[0] + ("." + digits[1:] if k > 1 else "")
        out += "e" + ("+" if e >= 0 else "-") + str(abs(e))
    return sign + out


def jcs(value) -> str:
    """Serialise a parsed JSON value per RFC 8785 (no set handling)."""
    if value is None:
        return "null"
    if value is True:
        return "true"
    if value is False:
        return "false"
    if isinstance(value, (int, float)):
        return format_number(value)
    if isinstance(value, str):
        return _string(value)
    if isinstance(value, list):
        return "[" + ",".join(jcs(v) for v in value) + "]"
    if isinstance(value, dict):
        keys = sorted(value, key=_utf16_key)
        return "{" + ",".join(_string(k) + ":" + jcs(value[k]) for k in keys) + "}"
    raise TypeError(f"not a JSON value: {type(value).__name__}")


# --- schema-aware walking ------------------------------------------------------


def _resolve(schema_node: dict, root: dict) -> dict:
    seen = 0
    while isinstance(schema_node, dict) and "$ref" in schema_node:
        ref = schema_node["$ref"]
        if not ref.startswith("#/"):
            raise CanonicalError(f"non-local $ref {ref!r}")
        node = root
        for part in ref[2:].split("/"):
            node = node[part.replace("~1", "/").replace("~0", "~")]
        schema_node = node
        seen += 1
        if seen > 64:
            raise CanonicalError("$ref loop")
    return schema_node


SetVisitor = Callable[[str, list, dict], None]


def walk_sets(instance, visit: SetVisitor, schema: Optional[dict] = None) -> None:
    """Call visit(pointer, array, array_schema) for every set-valued array.

    Arrays are visited after their elements, so visitors may reorder them.
    """
    root = schema if schema is not None else load_ir_schema()
    _walk(instance, root, root, "", "#", visit, set())


def _kind_branch(schema_node: dict, instance, root: dict) -> Optional[int]:
    """The index of the oneOf branch whose `kind` const matches the instance."""
    if not isinstance(instance, dict):
        return None
    for index, branch in enumerate(schema_node["oneOf"]):
        resolved = _resolve(branch, root)
        if resolved.get("properties", {}).get("kind", {}).get("const") == instance.get("kind"):
            return index
    return None


def _walk(instance, schema_node, root, pointer, location, visit, seen):
    """Walk instance and schema together.

    `pointer` is the JSON Pointer into the instance; `location` the schema
    location (`#/$defs/...`, extended by `/oneOf/<i>` for chosen branches).
    `seen` collects the $ref targets and union branches the instance uses.
    """
    if isinstance(schema_node, dict) and "$ref" in schema_node:
        location = schema_node["$ref"]
        seen.add(location)
    schema_node = _resolve(schema_node, root)
    if not isinstance(schema_node, dict):
        return
    if "oneOf" in schema_node:
        index = _kind_branch(schema_node, instance, root)
        if index is not None:
            branch_location = f"{location}/oneOf/{index}"
            seen.add(branch_location)
            _walk(instance, schema_node["oneOf"][index], root, pointer, branch_location, visit, seen)
        return
    if isinstance(instance, dict):
        for name, sub in schema_node.get("properties", {}).items():
            if name in instance:
                token = name.replace("~", "~0").replace("/", "~1")
                _walk(instance[name], sub, root, f"{pointer}/{token}",
                      f"{location}/properties/{token}", visit, seen)
    elif isinstance(instance, list):
        items = schema_node.get("items")
        if items is not None:
            for index, element in enumerate(instance):
                _walk(element, items, root, f"{pointer}/{index}", f"{location}/items", visit, seen)
        if schema_node.get("x-pdk-set") is True or "x-pdk-set-key" in schema_node:
            visit(pointer, instance, schema_node)


def defs_visited(instance, schema: Optional[dict] = None) -> set:
    """The $defs and union branches an instance exercises (for coverage tests).

    Locations look like `#/$defs/Job` and `#/$defs/Trigger/oneOf/3`.
    """
    root = schema if schema is not None else load_ir_schema()
    seen: set = set()
    _walk(instance, root, root, "", "#", lambda *_: None, seen)
    return seen


def schema_locations(schema: Optional[dict] = None) -> set:
    """Every $defs entry and every oneOf branch under them, as defs_visited names them."""
    root = schema if schema is not None else load_ir_schema()
    out = set()
    for name, definition in root.get("$defs", {}).items():
        location = f"#/$defs/{name}"
        out.add(location)
        for index, _ in enumerate(definition.get("oneOf", [])):
            out.add(f"{location}/oneOf/{index}")
    return out


def _set_sort_key(array_schema: dict) -> Callable:
    key_name = array_schema.get("x-pdk-set-key")
    if key_name is None:
        return lambda item: _utf16_key(item) if isinstance(item, str) else b""
    return lambda item: (
        _utf16_key(item[key_name])
        if isinstance(item, dict) and isinstance(item.get(key_name), str)
        else b""
    )


def sort_sets(instance, schema: Optional[dict] = None):
    """Sort every set-valued array in place and return the instance."""

    def visit(_pointer, array, array_schema):
        array.sort(key=_set_sort_key(array_schema))

    walk_sets(instance, visit, schema)
    return instance


def shuffle_sets(instance, rng: random.Random, schema: Optional[dict] = None):
    """Shuffle every set-valued array in place (used by property tests)."""
    walk_sets(instance, lambda _p, array, _s: rng.shuffle(array), schema)
    return instance


def duplicate_set_keys(instance, schema: Optional[dict] = None) -> List[Tuple[str, str]]:
    """(pointer, key) for every keyed-set element whose key repeats (ADR 017)."""
    problems: List[Tuple[str, str]] = []

    def visit(pointer, array, array_schema):
        key_name = array_schema.get("x-pdk-set-key")
        if key_name is None:
            return
        seen = set()
        for item in array:
            if isinstance(item, dict) and isinstance(item.get(key_name), str):
                key = item[key_name]
                if key in seen:
                    problems.append((pointer, key))
                seen.add(key)

    walk_sets(instance, visit, schema)
    return problems


def canonicalise(instance, schema: Optional[dict] = None) -> bytes:
    """Canonical IR bytes: sets sorted, then RFC 8785, UTF-8, no trailing newline."""
    copy = loads(json.dumps(instance))
    sort_sets(copy, schema)
    return jcs(copy).encode("utf-8")


def is_canonical(data: bytes, schema: Optional[dict] = None) -> bool:
    return canonicalise(loads(data), schema) == data


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true")
    mode.add_argument("--write", action="store_true")
    parser.add_argument("files", nargs="+", type=Path)
    args = parser.parse_args(argv)
    schema = load_ir_schema()
    status = 0
    for path in args.files:
        try:
            data = path.read_bytes()
            canonical = canonicalise(loads(data), schema)
        except (CanonicalError, OSError) as err:
            print(f"{path}: error: {err}", file=sys.stderr)
            status = 1
            continue
        if canonical == data:
            continue
        if args.write:
            path.write_bytes(canonical)
        else:
            print(f"{path}: not in canonical form", file=sys.stderr)
            status = 1
    return status


if __name__ == "__main__":
    sys.exit(main())
