# ADR 005: Schema compatibility enforced by a purpose-built checker, `pdk-schema-compat`

- Status: Accepted
- Date: 2026-12-22

## Decision

Schema compatibility enforced by a purpose-built checker, `pdk-schema-compat`.

## Rejected alternative

Manual review.

## Reason

The IR is the contract between core, plugins and policies. Breaking changes must fail CI unless the major version is bumped.
