# duplicate-env-name

A job's `env` has two entries named `MODE`. `env` is a keyed set (`x-pdk-set-key: name`, ADR 017); JSON Schema cannot express key uniqueness, so the reference validator and pdk-ir check it.

Expected violation: `x-pdk-set-key` at `#/stacks/0/pipelines/0/jobs/0/env`
