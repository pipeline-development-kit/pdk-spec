# ADR 001: Rust for the CLI, analysis, policy and first-party synthesisers

- Status: Accepted
- Date: 2026-12-22

## Decision

Rust for the CLI, analysis, policy and first-party synthesisers.

## Rejected alternative

TypeScript CLI (as AWS CDK does).

## Reason

Single static binary, native Cedar (`cedar-policy` crate), fast analysis, strong testing tools (proptest, insta, cargo-mutants).
