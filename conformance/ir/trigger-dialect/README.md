# trigger-dialect

An engine-specific trigger as a DialectOp: `github` / `workflowRun` with two attributes. The assembly declares `github/v1` in `dialects`.

`attrs` is a keyed set (ADR 017), so canonical form sorts the entries by name: `types` before `workflows`.
