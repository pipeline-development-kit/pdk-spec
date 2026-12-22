# ADR 013: Libraries publish as one jsii package, `pipeline-dev-kit` (owned on npm), with submodules `github`, `jenkins` and `patterns`

- Status: Accepted
- Date: 2026-12-22

## Decision

Libraries publish as one jsii package, `pipeline-dev-kit` (owned on npm), with submodules `github`, `jenkins` and `patterns`; the CLI binary is `pdk`; shipped policy packs are bundled in the binary as `builtin:<name>`.

## Rejected alternative

Scoped `@pdk/*` packages.

## Reason

The unscoped npm name is already owned and avoids the clash with Puppet PDK and Extism PDK. One package per language mirrors AWS CDK v2 (`aws-cdk-lib`).
