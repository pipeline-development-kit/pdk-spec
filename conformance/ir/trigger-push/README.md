# trigger-push

A `push` trigger filtered by branch and path globs, with its own `meta` (every trigger kind may carry `meta`, as every node does).

`branches` and `paths` are sets, so canonical form sorts them: `Makefile` sorts before `src/**` (UTF-16 code-unit order, ADR 016).
