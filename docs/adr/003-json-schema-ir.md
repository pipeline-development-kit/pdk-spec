# ADR 003: IR defined in JSON Schema 2020-12, serialised as canonical JSON

- Status: Accepted
- Date: 2026-12-22

## Decision

IR defined in JSON Schema 2020-12, serialised as canonical JSON.

## Rejected alternative

Protocol Buffers.

## Reason

Readable and diffable artefacts, richer validation, no toolchain for plugin authors. Codegen risk is managed by a restricted schema subset (ADR 004).
