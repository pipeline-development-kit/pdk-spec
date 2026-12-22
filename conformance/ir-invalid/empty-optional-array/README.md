# empty-optional-array

A job has `needs: []`. Optional arrays are absent when empty, never present and empty (ADR 016).

Expected violation: `minItems` at `#/stacks/0/pipelines/0/jobs/0/needs`
