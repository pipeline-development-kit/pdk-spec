# raw-string-environment-name

A job's `environment.name` is a raw string. It is evaluated at run time, so it is a `Value` (ADR 018).

Expected violation: `type` at `#/stacks/0/pipelines/0/jobs/0/environment/name`
