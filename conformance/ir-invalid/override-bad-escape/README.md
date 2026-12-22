# override-bad-escape

An override's `path` contains `~2`. In a JSON Pointer, `~` must be followed by `0` or `1`.

Expected violation: `pattern` at `#/stacks/0/pipelines/0/jobs/0/meta/overrides/0/path`
