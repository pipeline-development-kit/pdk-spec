# ADR 014: One repository per released component

- Status: Accepted (supersedes the single-monorepo layout in the first draft of the spec)
- Date: 2026-12-22

## Decision

The project lives in the `pipeline-development-kit` GitHub organisation as separate repositories: `pdk-spec`, `pdk-cli`, `pdk-synth-github`, `pdk-constructs`, `pdk-policy-packs`, `pdk-action` and `pdk-templates` (`pdk-synth-jenkins` in phase 2). Every repository name starts with `pdk-`. The `pdk-spec` repository is the shared contract: schemas and conformance fixtures are released from it and pinned by every other repository in `spec.lock`.

## Rejected alternative

One monorepo with Cargo and Bun workspaces orchestrated by moon.

## Reason

Each component releases on its own cycle; the GitHub Action must sit at a repository root for the Marketplace; and first-party synthesisers then follow exactly the model third-party ones will, which keeps the plugin protocol honest. The cost (cross-repository changes) is handled by a one-way contract from `pdk-spec`, pinned releases, and a nightly cross-repository end-to-end suite in `pdk-templates`.
