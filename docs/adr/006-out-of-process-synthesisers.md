# ADR 006: Synthesisers are separate executables speaking JSON over stdin/stdout (the protoc plugin model)

- Status: Accepted
- Date: 2026-12-22

## Decision

Synthesisers are separate executables speaking JSON over stdin/stdout (the protoc plugin model).

## Rejected alternative

In-process plugins or WASM.

## Reason

Any language, independent release cycles, crash isolation, trivial to test with fixture files. WASM may be added later as a transport.
