# needs-from-output-token

The IR example from the spec ("Spec: IR and schema", Example), unchanged apart from canonical form.

`deploy` depends on `build` explicitly through `needs` and uses `build`'s `version` output inside a `concat` command, so the reference is also a data edge. `deploy` has a manual approval for the `release` group. The case pins: a `pullRequest` trigger, `run` steps, `literal`, `output` and `concat` values, step and job outputs, `needs` and `approval`.

The construct-library example in the spec synthesises to this document byte for byte, so this is also the first parity fixture.
