# environment-from-matrix

A job fanned out over a `target` matrix axis whose deployment environment name comes from the matrix: `env-` followed by the `target` value.

The environment name is evaluated at run time, so it is a `Value` and can carry a matrix token (ADR 018). Matrix axis values are the known set of values, fixed at generation time, so they stay plain strings.
