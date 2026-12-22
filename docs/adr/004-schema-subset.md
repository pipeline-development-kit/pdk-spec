# ADR 004: Codegen-friendly schema subset: tagged unions via a `kind` property, no `allOf` composition, no `if`/`then`, `additionalProperties: false` everywhere

- Status: Accepted
- Date: 2026-12-22

## Decision

Codegen-friendly schema subset: tagged unions via a `kind` property, no `allOf` composition, no `if`/`then`, `additionalProperties: false` everywhere.

## Rejected alternative

Unrestricted JSON Schema.

## Reason

Keeps generated Rust (typify) and TypeScript types clean and predictable. A lint check in CI enforces the subset.
