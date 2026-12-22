# job-options

The optional job fields not covered elsewhere: `timeoutMinutes`, `retry`, `env`, `environment`, `condition` on a job and on a step, and pipeline `name` and `concurrency`.

`needs`, step `outputs` and `env` are sets and are sorted in canonical form (`build` before `test`, `artifact` before `digest`, `CI` before `MODE`). Jobs keep their authored order. `ship` references a step output (`output` value with `step`) inside its own job; whether `plan` exists is checked by analysis (`E-REF-UNKNOWN`), not by the schema.
