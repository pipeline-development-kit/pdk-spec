# ADR 009: Generated engine files are committed to the repository, with a do-not-edit header and a drift check (`pdk synth --check`)

- Status: Accepted
- Date: 2026-12-22

## Decision

Generated engine files are committed to the repository, with a do-not-edit header and a drift check (`pdk synth --check`).

## Rejected alternative

Generate at CI time only.

## Reason

GitHub reads workflows from the repository, reviewers see real diffs, and the bootstrap problem disappears.
