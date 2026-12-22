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

from scripts.canonical_json import duplicate_set_keys, load_ir_schema, loads  # noqa: E402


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


def _flatten(errors) -> Iterator:
    for error in errors:
        yield error
        yield from _flatten(error.context or [])


def validate(instance, validator: Optional[Draft202012Validator] = None) -> List[Issue]:
    """Top-level problems with an IR document, schema errors first."""
    validator = validator or make_validator()
    issues = [
        Issue(e.validator, _pointer(e.absolute_path), e.message)
        for e in sorted(validator.iter_errors(instance), key=lambda e: list(map(str, e.absolute_path)))
    ]
    if not issues:
        for pointer, key in duplicate_set_keys(instance, validator.schema):
            issues.append(Issue("x-pdk-set-key", pointer, f"duplicate key {key!r}"))
    return issues


def explain(instance, validator: Optional[Draft202012Validator] = None) -> List[Issue]:
    """Every problem including those nested under oneOf branches."""
    validator = validator or make_validator()
    issues = [
        Issue(e.validator, _pointer(e.absolute_path), e.message)
        for e in _flatten(validator.iter_errors(instance))
    ]
    if not issues:
        issues = validate(instance, validator)
    return issues


def main(argv=None) -> int:
    paths = [Path(p) for p in (argv if argv is not None else sys.argv[1:])]
    if not paths:
        print(__doc__, file=sys.stderr)
        return 2
    validator = make_validator()
    status = 0
    for path in paths:
        for issue in validate(loads(path.read_bytes()), validator):
            print(f"{path}: {issue.keyword} at {issue.pointer or '/'}: {issue.message}")
            status = 1
    return status


if __name__ == "__main__":
    sys.exit(main())
