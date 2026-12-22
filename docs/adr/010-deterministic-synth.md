# ADR 010: Construct and policy APIs are deterministic: no clocks, randomness or network during synth

- Status: Accepted
- Date: 2026-12-22

## Decision

Construct and policy APIs are deterministic: no clocks, randomness or network during synth.

## Rejected alternative

Allow dynamic synth.

## Reason

Byte-identical output is the foundation of snapshot testing and cross-language parity tests.
