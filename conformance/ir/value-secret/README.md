# value-secret

A `secret` value passed to a step through `env`. The secret is labelled `credential` in its `meta.labels`, and the step sets `network: true`, so it is a taint sink (input for the analysis passes).
