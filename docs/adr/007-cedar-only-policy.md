# ADR 007: Cedar is the only policy engine

- Status: Accepted
- Date: 2026-12-22

## Decision

Cedar is the only policy engine. Graph analysis happens in the compiler; Cedar decides on derived facts.

## Rejected alternative

OPA/Rego over raw IR.

## Reason

Cedar is analysable, schema-validated and readable by security teams. It is not a graph query language, so the split is deliberate.
