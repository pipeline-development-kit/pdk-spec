#!/usr/bin/env python3
"""Schema-subset lint: enforce ADR 004 and ADR 017 on pdk JSON Schemas.

Rules (each problem is reported as `<file>:#<json-pointer>: <rule>: <message>`):

  dollar-schema          the root declares `$schema` JSON Schema 2020-12
  no-allOf               `allOf` is not used (no composition)
  no-if-then-else        `if`, `then` and `else` are not used
  forbidden-keyword      `anyOf`, `not`, `patternProperties`, `dependentSchemas`,
                         `dependentRequired`, `unevaluatedProperties`,
                         `unevaluatedItems`, `$dynamicRef`, `$dynamicAnchor` and
                         `additionalItems` are not used
  additional-properties  every object schema (`type: object` or `properties`)
                         has `additionalProperties: false`; typed maps
                         (`additionalProperties: {schema}`) and open objects are
                         rejected (ADR 017)
  local-ref              every `$ref` points inside the file (`#/...`)
  single-type            `type` is a single string, never an array
  oneOf-kind             every `oneOf` branch is an object schema with a required
                         `kind` property holding a string `const`, and the consts
                         in one `oneOf` are distinct
  oneOf-inline           `oneOf` branches are written inline, never as `$ref`, so
                         typify emits internally tagged (`#[serde(tag = "kind")]`)
                         enums rather than untagged ones
  set-annotation         `uniqueItems: true` and `x-pdk-set: true` appear together,
                         only on arrays of strings
  set-key                `x-pdk-set-key: "<prop>"` sits on an array whose items are
                         objects with `<prop>` required and of type string
  unknown-extension      the only `x-` keywords are `x-pdk-set` and `x-pdk-set-key`

Usage: python3 scripts/lint_schema_subset.py PATH...   (files or directories;
directories are searched for `*.schema.json`). Exits 1 on any problem. Stdlib only.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Iterator, List, Optional, Tuple

DRAFT_2020_12 = "https://json-schema.org/draft/2020-12/schema"
FORBIDDEN = [
    "anyOf",
    "not",
    "patternProperties",
    "dependentSchemas",
    "dependentRequired",
    "unevaluatedProperties",
    "unevaluatedItems",
    "$dynamicRef",
    "$dynamicAnchor",
    "additionalItems",
]
EXTENSIONS = {"x-pdk-set", "x-pdk-set-key"}
# Keywords whose value is a single subschema.
SUBSCHEMA_KEYS = ["items", "contains", "propertyNames", "additionalProperties"]
# Keywords whose value is a list of subschemas.
SUBSCHEMA_LISTS = ["oneOf", "anyOf", "allOf", "prefixItems"]
# Keywords whose value maps names to subschemas.
SUBSCHEMA_MAPS = ["properties", "$defs", "patternProperties", "dependentSchemas"]

Problem = Tuple[str, str, str]  # (pointer, rule, message)


def _escape(token: str) -> str:
    return token.replace("~", "~0").replace("/", "~1")


def _subschemas(node: dict, pointer: str) -> Iterator[Tuple[dict, str]]:
    for key in SUBSCHEMA_KEYS:
        if isinstance(node.get(key), dict):
            yield node[key], f"{pointer}/{key}"
    for key in ["if", "then", "else", "not"]:
        if isinstance(node.get(key), dict):
            yield node[key], f"{pointer}/{key}"
    for key in SUBSCHEMA_LISTS:
        if isinstance(node.get(key), list):
            for index, sub in enumerate(node[key]):
                if isinstance(sub, dict):
                    yield sub, f"{pointer}/{key}/{index}"
    for key in SUBSCHEMA_MAPS:
        if isinstance(node.get(key), dict):
            for name, sub in node[key].items():
                if isinstance(sub, dict):
                    yield sub, f"{pointer}/{key}/{_escape(name)}"


class _Linter:
    def __init__(self, root: dict):
        self.root = root
        self.problems: List[Problem] = []

    def report(self, pointer: str, rule: str, message: str) -> None:
        self.problems.append((pointer, rule, message))

    def resolve(self, node) -> Optional[dict]:
        for _ in range(64):
            if not isinstance(node, dict) or "$ref" not in node:
                return node if isinstance(node, dict) else None
            ref = node["$ref"]
            if not isinstance(ref, str) or not ref.startswith("#/"):
                return None
            target = self.root
            for part in ref[2:].split("/"):
                part = part.replace("~1", "/").replace("~0", "~")
                if not isinstance(target, dict) or part not in target:
                    return None
                target = target[part]
            node = target
        return None

    def is_string_schema(self, node) -> bool:
        resolved = self.resolve(node)
        return isinstance(resolved, dict) and resolved.get("type") == "string"

    def run(self) -> List[Problem]:
        if self.root.get("$schema") != DRAFT_2020_12:
            self.report("", "dollar-schema", f"root must declare $schema {DRAFT_2020_12}")
        self.visit(self.root, "")
        return self.problems

    def visit(self, node: dict, pointer: str) -> None:
        if "allOf" in node:
            self.report(pointer, "no-allOf", "allOf composition is not allowed (ADR 004)")
        for key in ("if", "then", "else"):
            if key in node:
                self.report(pointer, "no-if-then-else", f"`{key}` is not allowed (ADR 004)")
        for key in FORBIDDEN:
            if key in node:
                self.report(pointer, "forbidden-keyword", f"`{key}` is not allowed in the subset")
        for key in node:
            if key.startswith("x-") and key not in EXTENSIONS:
                self.report(pointer, "unknown-extension", f"unknown extension keyword `{key}`")
        if "type" in node and not isinstance(node["type"], str):
            self.report(pointer, "single-type", "`type` must be a single string")
        if "$ref" in node:
            ref = node["$ref"]
            if not isinstance(ref, str) or not ref.startswith("#/"):
                self.report(pointer, "local-ref", f"$ref {ref!r} must point inside the file")
            elif self.resolve(node) is None:
                self.report(pointer, "local-ref", f"$ref {ref!r} does not resolve")
        if node.get("type") == "object" or "properties" in node:
            if node.get("additionalProperties") is not False:
                self.report(
                    pointer,
                    "additional-properties",
                    "object schemas need `additionalProperties: false`; "
                    "maps are keyed entry arrays (ADR 017)",
                )
        if isinstance(node.get("oneOf"), list):
            self.check_one_of(node["oneOf"], pointer)
        self.check_sets(node, pointer)
        for sub, sub_pointer in _subschemas(node, pointer):
            self.visit(sub, sub_pointer)

    def check_one_of(self, branches: list, pointer: str) -> None:
        seen = {}
        for index, branch in enumerate(branches):
            where = f"{pointer}/oneOf/{index}"
            if isinstance(branch, dict) and "$ref" in branch:
                self.report(where, "oneOf-inline", "write kind-union branches inline, not as $ref")
            resolved = self.resolve(branch)
            if (
                resolved is None
                or resolved.get("type") != "object"
                or not isinstance(resolved.get("properties"), dict)
            ):
                self.report(where, "oneOf-kind", "oneOf branches must be object schemas")
                continue
            kind = resolved["properties"].get("kind")
            const = kind.get("const") if isinstance(kind, dict) else None
            if not isinstance(const, str):
                self.report(where, "oneOf-kind", "oneOf branch needs a `kind` property with a string const")
                continue
            if "kind" not in resolved.get("required", []):
                self.report(where, "oneOf-kind", "oneOf branch must list `kind` in `required`")
            if const in seen:
                self.report(where, "oneOf-kind", f"kind {const!r} repeats branch {seen[const]}")
            else:
                seen[const] = index

    def check_sets(self, node: dict, pointer: str) -> None:
        is_set = node.get("x-pdk-set")
        unique = node.get("uniqueItems")
        if "x-pdk-set" in node and is_set is not True:
            self.report(pointer, "set-annotation", "`x-pdk-set` must be `true`")
        if is_set is True or unique is True:
            if not (is_set is True and unique is True):
                self.report(
                    pointer,
                    "set-annotation",
                    "`uniqueItems: true` and `x-pdk-set: true` must appear together",
                )
            if node.get("type") != "array" or not self.is_string_schema(node.get("items")):
                self.report(pointer, "set-annotation", "sets must be arrays of strings")
        if "x-pdk-set-key" in node:
            key = node["x-pdk-set-key"]
            items = self.resolve(node.get("items"))
            ok = (
                node.get("type") == "array"
                and isinstance(key, str)
                and isinstance(items, dict)
                and items.get("type") == "object"
                and key in items.get("required", [])
                and self.is_string_schema(items.get("properties", {}).get(key))
            )
            if not ok:
                self.report(
                    pointer,
                    "set-key",
                    "`x-pdk-set-key` needs an array of objects whose key property "
                    "is required and a string",
                )


def lint_schema(schema) -> List[Problem]:
    """Problems in one parsed schema, as (pointer, rule, message) tuples."""
    if not isinstance(schema, dict):
        return [("", "dollar-schema", "a schema file must be a JSON object")]
    return _Linter(schema).run()


def schema_files(paths) -> List[Path]:
    out = []
    for path in map(Path, paths):
        if path.is_dir():
            out.extend(sorted(path.rglob("*.schema.json")))
        else:
            out.append(path)
    return out


def main(argv=None) -> int:
    args = argv if argv is not None else sys.argv[1:]
    if not args:
        print(__doc__, file=sys.stderr)
        return 2
    files = schema_files(args)
    if not files:
        print("lint_schema_subset: no *.schema.json files found", file=sys.stderr)
        return 1
    status = 0
    for path in files:
        try:
            schema = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as err:
            print(f"{path}:: parse: {err}", file=sys.stderr)
            status = 1
            continue
        for pointer, rule, message in lint_schema(schema):
            print(f"{path}:#{pointer}: {rule}: {message}", file=sys.stderr)
            status = 1
    return status


if __name__ == "__main__":
    sys.exit(main())
