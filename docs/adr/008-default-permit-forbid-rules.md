# ADR 008: Policies are default-permit with `forbid` rules

- Status: Accepted
- Date: 2026-12-22

## Decision

Policies are default-permit with `forbid` rules. A baseline `permit(principal, action, resource);` ships in every pack set.

## Rejected alternative

Default-deny allow lists.

## Reason

Findings map directly to the forbid policies that matched, which gives clear rule IDs, messages and suppressions.
