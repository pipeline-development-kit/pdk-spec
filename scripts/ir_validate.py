#!/usr/bin/env python3
"""Reference validator for pdk IR documents.

Validates against schema/ir/v1/ir.schema.json (JSON Schema 2020-12) and then
checks what the schema cannot express: keys in keyed sets (`x-pdk-set-key`,
ADR 017) are unique. Every `$ref` resolves inside the schema file; the
registry refuses to retrieve anything else, so validation never touches the
network.

Usage: python3 scripts/ir_validate.py FILE...
Prints `<file>: <keyword> at <pointer>: <message>` per problem; exits 1 on any.
"""

from __future__ import annotations

import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Iterator, List, Optional

from jsonschema import Draft202012Validator
from referencing import Registry, Resource
from referencing.exceptions import NoSuchResource

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from scripts.canonical_json import (  # noqa: E402
    CanonicalError,
    duplicate_set_keys,
    load_ir_schema,
    loads,
)


@dataclass(frozen=True)
class Issue:
    keyword: str
    pointer: str
    message: str


def _refuse_retrieval(uri: str):
    raise NoSuchResource(ref=uri)


def make_validator(schema: Optional[dict] = None) -> Draft202012Validator:
    schema = schema if schema is not None else load_ir_schema()
    resource = Resource.from_contents(schema)
    registry = Registry(retrieve=_refuse_retrieval).with_resource(
        schema["$id"], resource
    )
    return Draft202012Validator(schema, registry=registry)


def _pointer(path) -> str:
    return "".join(
        "/" + str(p).replace("~", "~0").replace("/", "~1") for p in path
    )


def _branch_index(branches, kind) -> Optional[int]:
    for index, branch in enumerate(branches):
        if isinstance(branch, dict) and branch.get("properties", {}).get("kind", {}).get("const") == kind:
            return index
    return None


def _issues(error) -> Iterator[Issue]:
    """Issues for one schema error, descending into the oneOf branch chosen by kind."""
    pointer = _pointer(error.absolute_path)
    if error.validator != "oneOf":
        yield Issue(error.validator, pointer, error.message)
        return
    instance, branches = error.instance, error.validator_value
    kinds = [b.get("properties", {}).get("kind", {}).get("const") for b in branches]
    if not isinstance(instance, dict):
        yield Issue("type", pointer, f"{instance!r} is not of type 'object'")
        return
    if "kind" not in instance:
        yield Issue("required", pointer, "'kind' is a required property")
        return
    index = _branch_index(branches, instance["kind"])
    if index is None:
        known = ", ".join(repr(k) for k in kinds)
        yield Issue("oneOf", pointer, f"unknown kind {instance['kind']!r}; expected one of {known}")
        return
    for sub in error.context or []:
        if sub.relative_schema_path and sub.relative_schema_path[0] == index:
            yield from _issues(sub)


def _sort_key(issue: Issue):
    return (issue.pointer, issue.keyword, issue.message)


def validate(instance, validator: Optional[Draft202012Validator] = None) -> List[Issue]:
    """Problems with an IR document, schema errors first.

    Errors under a kind union are reported inside the branch the instance's
    `kind` selects, never as a bare `oneOf` failure; an unknown kind is one
    `oneOf` issue naming the known kinds.
    """
    validator = validator or make_validator()
    issues = sorted({i for e in validator.iter_errors(instance) for i in _issues(e)}, key=_sort_key)
    if not issues:
        for pointer, key in duplicate_set_keys(instance, validator.schema):
            issues.append(Issue("x-pdk-set-key", pointer, f"duplicate key {key!r}"))
    return issues


def main(argv=None) -> int:
    paths = [Path(p) for p in (argv if argv is not None else sys.argv[1:])]
    if not paths:
        print(__doc__, file=sys.stderr)
        return 2
    validator = make_validator()
    status = 0
    for path in paths:
        try:
            instance = loads(path.read_bytes())
        except (CanonicalError, OSError) as err:
            print(f"{path}: error: {err}", file=sys.stderr)
            status = 1
            continue
        for issue in validate(instance, validator):
            print(f"{path}: {issue.keyword} at {issue.pointer or '/'}: {issue.message}")
            status = 1
    return status


if __name__ == "__main__":
    sys.exit(main())
