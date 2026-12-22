# Agent working agreement

You are implementing **pdk** from the specification in [docs/spec.md](docs/spec.md). Background and the reasoning behind decisions are in [docs/context.md](docs/context.md); fixed decisions are in [docs/adr/](docs/adr/README.md).

The project is split across repositories in the `pipeline-development-kit` organisation (ADR 014); the spec's "Repositories and toolchain" section says which repository owns each work package. This repository, `pdk-spec`, owns the specification, ADRs, schemas and conformance fixtures. Changes that span repositories land in `pdk-spec` first.

Work one work package (WP) at a time, test-first, in small pull requests that each leave `just ci` green. Start with WP01 and follow the dependency column of the work-package table in the spec ("Delivery plan and work packages").

## Loop for every work package

1. Read the package row, its spec section and the ADRs it touches.
2. Write the acceptance tests and conformance cases first. Commit them failing, with a message starting `test(WP-nn):`.
3. Implement the smallest change that makes one test pass. Run `just test` after each step.
4. Refactor with the suite green. Add property tests for any new invariant.
5. Run `just ci` locally. Open a PR titled `WP-nn: <deliverable>` with the checklist below.

## Rules

- Never edit a golden file by hand. Re-record with `just golden` and explain every changed snapshot in the commit body.
- Never weaken, skip or delete a failing test to get green. If a test is wrong, fix it in its own commit with the reason.
- Never change the IR schema, the plugin protocol or a Cedar schema without an ADR in `docs/adr/` and a version bump that `pdk-schema-compat` agrees with.
- No network in tests. Record HTTP interactions as fixtures under `pdk-testkit`.
- No new dependency without a line in the PR explaining why, and its licence (Apache-2.0 compatible only).
- Generated code (typify, json-schema-to-typescript, diagnostics docs) is regenerated with `just codegen`, never edited.
- When the spec is ambiguous, choose the option that keeps output deterministic and testable, write the choice down as an ADR proposal, and carry on.
- JavaScript tooling is Bun (`bun install`, `bun run`, `bun test`); Node 22 LTS must also be installed because jsii requires it (ADR 012).
- The library package is `pipeline-dev-kit` (one jsii package with submodules); the CLI binary is `pdk`, built in the `pdk-cli` repository (ADR 013). Keep the two names distinct: `pdk` always means the CLI.

## Definition of done (PR checklist)

- [ ] Acceptance tests from the package row exist and pass.
- [ ] New behaviour is pinned by at least one conformance case or snapshot.
- [ ] Property tests cover any new invariant.
- [ ] Coverage gates for touched crates and packages still hold.
- [ ] `just ci` is green locally and in CI.
- [ ] Docs updated: reference pages, diagnostics codes, examples.
- [ ] Snapshot changes are explained in commit bodies.
- [ ] No TODOs without a linked issue.

## Open questions

Before publishing anything, check the "Risks and open questions" section of the spec. Do not claim registry names or publish packages without the project owner's go-ahead.
