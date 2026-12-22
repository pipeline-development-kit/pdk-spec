# ADR 018: Value only where evaluated at run time

- Status: Proposed
- Date: 2026-12-22

## Decision

An IR field is a `Value` (the kind-tagged union of `literal`, `output`, `secret`, `param`, `env`, `matrix` and `concat`) exactly when the engine evaluates it while the pipeline runs. A field the engine reads, or pdk resolves, when the pipeline is generated is a plain string.

Values, evaluated at run time:

- `command` on `run` steps, `env` and `inputs` values, and `condition` on jobs and steps;
- `environment.name`, so a job can target an environment named from a matrix axis or a param;
- `concurrency.group`, so a group can include, for example, the branch name.

Plain strings, fixed when the pipeline is generated:

- the pipeline `name`;
- `approval.group`, mapped to an engine environment through `pdk.json`;
- the `ref` of a `use` step, resolved to a pinned commit through `pdk.lock`;
- the `cron` of a `schedule` trigger and the trigger `branches`, `paths` and `patterns` globs;
- matrix values, which are the "known set of values" the spec's `Matrix` construct fans out over;
- names and identifiers (node IDs, runner names, output, param, secret and environment-variable names, labels, dialect and op names).

A token placed in a generation-time field has nowhere to go in the IR, so the construct library must reject it at synth time; the diagnostic is for WP-06 to specify.

## Rejected alternative

Reading the spec literally: "every user-supplied string is a Value, never a raw string", so every string field in the IR, including names, globs, cron expressions and action references, would be a `Value`.

## Reason

Tokens stand for data that exists only once the pipeline runs: job outputs, secrets, params, matrix values. Engines read triggers, schedules, approval mappings and action references before anything runs, and pdk resolves `ref` and `approval.group` itself at generation time, so a token in those fields could never be evaluated. Typing them as `Value` would make every consumer handle an impossible case and would push a guaranteed error from the type system into analysis. Typing only run-time fields as `Value` keeps tokens where they can survive into the engine and makes invalid IR unrepresentable elsewhere.
