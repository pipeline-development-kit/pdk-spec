# job-options

The optional job fields not covered elsewhere: `timeoutMinutes`, `retry`, `env`, `environment`, `condition` on a job and on a step, and pipeline `name` and `concurrency`.

`needs`, step `outputs` and `env` are sets and are sorted in canonical form (`build` before `test`, `artifact` before `digest`, `CI` before `MODE`). Jobs keep their authored order. `ship` references a step output (`output` value with `step`) inside its own job; `DIGEST` reads `build`'s job output `digest` directly (an `output` value without `step` names the producing job). `plan` is an earlier step of the same job, as an output reference with `step` requires; pdk-analysis checks that (`E-REF-UNKNOWN`), not the schema.

`environment.name` and `concurrency.group` are evaluated at run time, so they are `Value`s; the pipeline `name` is fixed at generation time and stays a plain string (ADR 018). The runner name `linux.large` uses the dot the runner pattern allows.
