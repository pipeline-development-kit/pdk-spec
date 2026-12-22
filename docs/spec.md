# pdk: project and implementation specification

Dec 22, 2026 · @Joss Moffatt

## Summary

pdk is an open-source pipeline development kit. Teams write CI/CD pipelines as typed constructs in their project’s own language (TypeScript, Python, Java, Go, .NET). The `pdk` CLI, a single Rust binary, runs that code, compiles the result to an engine-neutral intermediate representation (IR), checks it and generates the engine files. Cedar policies govern that IR, and synthesiser plugins turn it into engine-native files. The first and primary target is GitHub Actions. Jenkins follows as the second target, which proves the plugin model.

This document is the build specification. It is written for an implementing agent working test-first: every component section ends with acceptance criteria phrased as tests, and the delivery plan orders work so each package can be validated in isolation.

### Goals

1. **One authoring model, many languages.** A pipeline written in Python and the same pipeline written in TypeScript produce byte-identical IR.
2. **Govern once.** Policies are written in Cedar against the IR, so one rule applies to every target engine and every authoring language.
3. **Generated files are correct by construction.** Synthesised GitHub workflows pass actionlint and the GitHub workflow schema, pin every action to a commit SHA, and grant least-privilege permissions.
4. **A standard CLI** with init, lint, fix, synth, check, diff, deploy, upgrade, explain, policy test and an MCP server for agents.
5. **Standard pipelines out of the box**, starting with a library pipeline (build, test, package, release, publish with provenance).
6. **Scales by plugin.** New engines are separate executables speaking a versioned protocol, so they release independently of the core.

### Non-goals (for 1.0)

- pdk is not a pipeline runtime. Execution history, runners, retries at run time and UIs stay with the engines.
- No hosted control plane or SaaS component. Everything runs locally and in CI.
- No round-tripping of hand-written YAML back into constructs (an importer may come later).
- No support for engines beyond GitHub Actions and Jenkins in 1.0. Airflow, Step Functions and Argo remain on the roadmap as proof the core dialect is engine-neutral.

### Glossary

| Term | Meaning |
| --- | --- |
| pdk | The command-line tool (`pdk synth`, `pdk check`, ...): one Rust binary that runs the app, analyses the IR, evaluates policy and calls synthesisers. Built in the `pdk-cli` repository. |
| pipeline-dev-kit | The construct library teams import to write pipelines (npm, PyPI, Maven, NuGet, Go). Built in the `pdk-constructs` repository. |
| Construct | A typed building block in the construct tree, as in AWS CDK (L1 raw engine primitive, L2 opinionated task, L3 pattern). |
| App | The user’s program that builds the construct tree, run by the CLI through the `app` command in `pdk.json`. |
| IR | The engine-neutral pipeline representation, serialised as JSON and defined by JSON Schema. |
| Assembly | The output directory `pdk.out/`: the IR, a manifest, and synthesised artefacts per target. |
| Dialect | A namespaced set of IR operations specific to one engine (for example `github`). The core dialect is portable. |
| Synthesiser | A plugin executable that lowers IR to engine files for one target. |
| Capability | A named feature an IR node requires (for example `dag.arbitrary`, `approval.manual`). Synthesisers declare which they support. |
| Policy pack | A versioned set of Cedar policies, schema extensions and tests. |

## Architecture

The IR file is the single contract between authoring and everything else. Authoring runs in the user’s language; analysis, policy and synthesis run in one Rust binary that never sees user code.

```mermaid
flowchart LR
  subgraph Authoring["Authoring: runs in the project's language, through jsii"]
    A[App<br/>pipelines.py, app.ts, App.java] --> B[Constructs + aspects<br/>pipeline-dev-kit] --> C[(IR assembly<br/>pdk.out/ir.json + manifest)]
  end
  subgraph CLI["pdk CLI, written in Rust: identical for every language"]
    D[Analysis<br/>tokens, capabilities, taint] --> E[Cedar policy<br/>packs, SARIF findings] --> F[Synthesisers<br/>github, jenkins<br/>JSON over stdio] --> G[Engine files<br/>.github/workflows, Jenkinsfile]
  end
  C -- "ir.json: the versioned contract" --> D
  H[pdk-action, MCP server, editors, developers] --> CLI
```

The two groups are process boundaries: the app runs as its own process, and each synthesiser is a separate executable.

### Data flow for `pdk synth` and `pdk check`

1. The CLI reads `pdk.json` and runs its `app` command (for example `python pipelines.py`) with `PDK_OUTDIR` set.
2. The app builds a construct tree through jsii. Aspects run over the tree, then `app.synth()` writes `pdk.out/ir.json` and `pdk.out/manifest.json`. Each IR node carries its construct path and a source location.
3. The CLI validates the IR against the schema version it declares, then runs the analysis passes: token resolution, implicit dependencies, cycle detection, capability inference and taint facts.
4. The CLI builds Cedar requests from the IR and the analysis facts, evaluates the configured policy packs and records findings with severities.
5. For each target in `pdk.json`, the CLI spawns the synthesiser plugin, sends the IR plus target config on stdin and receives files and diagnostics on stdout.
6. Files land in `pdk.out/<target>/`. Targets whose engine reads files from the repository (GitHub) are also written to their real location, such as `.github/workflows/`, when `synth` runs with `--write` (the default outside CI).

### Components

| Component | Language | Repository and path | Responsibility |
| --- | --- | --- | --- |
| IR schema | JSON Schema 2020-12 | `pdk-spec` `schema/` | Defines the IR, manifest and plugin protocol. Source of generated types. |
| `pipeline-dev-kit` | TypeScript (jsii) | `pdk-constructs` `src/core` | App, Stack, Pipeline, Job, Step constructs, tokens, aspects, IR serialisation. |
| `pipeline-dev-kit/github` | TypeScript (jsii) | `pdk-constructs` `src/github` | GitHub dialect constructs: actions, environments, permissions, reusable workflows. |
| `pipeline-dev-kit/patterns` | TypeScript (jsii) | `pdk-constructs` `src/patterns` | Standard pipelines such as `LibraryPipeline`. |
| `pdk-ir` | Rust | `pdk-cli` `crates/pdk-ir` | Generated IR types, loading, validation, canonical serialisation. |
| `pdk-analysis` | Rust | `pdk-cli` `crates/pdk-analysis` | Graph passes, capabilities, taint. |
| `pdk-policy` | Rust | `pdk-cli` `crates/pdk-policy` | Cedar schema, entity and request building, evaluation, suppressions. |
| `pdk-plugin` | Rust | `pdk-cli` `crates/pdk-plugin` | Plugin protocol types, host side and SDK for plugin authors. |
| `pdk` (the CLI) | Rust | `pdk-cli` `crates/pdk-cli` | The `pdk` binary and all commands, including the MCP server. |
| `pdk-synth-github` | Rust | `pdk-synth-github` | GitHub Actions synthesiser plugin. |
| `pdk-synth-jenkins` | Rust | `pdk-synth-jenkins` | Jenkins synthesiser plugin (phase 2). |
| Policy packs | Cedar | `pdk-policy-packs` | Baseline, supply-chain, data and github-hardening packs with tests. |
| `pdk-action` | Composite action | `pdk-action` | Runs the `pdk` CLI in GitHub Actions with SARIF, diff comments and suggestions. |

## Architecture decisions

These decisions are fixed for the implementing agent. Changing one needs a new ADR in `docs/adr/` and sign-off from the project owner.

| ADR | Decision | Rejected alternative | Reason |
| --- | --- | --- | --- |
| 001 | Rust for the CLI, analysis, policy and first-party synthesisers. | TypeScript CLI (as AWS CDK does). | Single static binary, native Cedar (`cedar-policy` crate), fast analysis, strong testing tools (proptest, insta, cargo-mutants). |
| 002 | TypeScript with jsii for constructs only. | Hand-written bindings per language. | jsii generates Python, Java, Go and .NET packages from one source. Proven by AWS CDK and projen. |
| 003 | IR defined in JSON Schema 2020-12, serialised as canonical JSON. | Protocol Buffers. | Readable and diffable artefacts, richer validation, no toolchain for plugin authors. Codegen risk is managed by a restricted schema subset (ADR 004). |
| 004 | Codegen-friendly schema subset: tagged unions via a `kind` property, no `allOf` composition, no `if`/`then`, `additionalProperties: false` everywhere. | Unrestricted JSON Schema. | Keeps generated Rust (typify) and TypeScript types clean and predictable. A lint check in CI enforces the subset. |
| 005 | Schema compatibility enforced by a purpose-built checker, `pdk-schema-compat`. | Manual review. | The IR is the contract between core, plugins and policies. Breaking changes must fail CI unless the major version is bumped. |
| 006 | Synthesisers are separate executables speaking JSON over stdin/stdout (the protoc plugin model). | In-process plugins or WASM. | Any language, independent release cycles, crash isolation, trivial to test with fixture files. WASM may be added later as a transport. |
| 007 | Cedar is the only policy engine. Graph analysis happens in the compiler; Cedar decides on derived facts. | OPA/Rego over raw IR. | Cedar is analysable, schema-validated and readable by security teams. It is not a graph query language, so the split is deliberate. |
| 008 | Policies are default-permit with `forbid` rules. A baseline `permit(principal, action, resource);` ships in every pack set. | Default-deny allow lists. | Findings map directly to the forbid policies that matched, which gives clear rule IDs, messages and suppressions. |
| 009 | Generated engine files are committed to the repository, with a do-not-edit header and a drift check (`pdk synth --check`). | Generate at CI time only. | GitHub reads workflows from the repository, reviewers see real diffs, and the bootstrap problem disappears. |
| 010 | Construct and policy APIs are deterministic: no clocks, randomness or network during synth. | Allow dynamic synth. | Byte-identical output is the foundation of snapshot testing and cross-language parity tests. |
| 011 | Licence: Apache-2.0. | MIT. | Patent grant; matches the CDK, jsii and Cedar ecosystems. |
| 012 | Bun for installs, workspaces, scripts and tests (`bun test`); Node 22 LTS stays installed. | pnpm with vitest. | One fast tool; Node remains required by jsii. |
| 013 | One jsii package `pipeline-dev-kit` with submodules; CLI binary `pdk`; built-in policy packs as `builtin:<name>`. | Scoped `@pdk/*` packages. | The npm name is owned and avoids the Puppet and Extism PDK clash. |
| 014 | Polyrepo under the `pipeline-development-kit` organisation: `pdk-spec`, `pdk-cli`, `pdk-synth-github`, `pdk-constructs`, `pdk-policy-packs`, `pdk-action`, `pdk-templates`. | One monorepo. | Each component releases on its own cycle, the Action must sit at a repository root for the Marketplace, and third-party synthesisers follow the same model as first-party ones. The `pdk-spec` repository is the shared contract. |

## Repositories and toolchain

The project is split across repositories in the [`pipeline-development-kit`](https://github.com/pipeline-development-kit) GitHub organisation, one per independently released component (ADR 014). The `pdk-spec` repository holds the contract every other repository depends on: the IR, dialect, plugin-protocol and config schemas, plus the shared conformance fixtures. `just` is the single entry point for humans and agents in every repository.

| Repository | Holds | Language | Released as | Work packages |
| --- | --- | --- | --- | --- |
| `pdk-spec` | This specification, ADRs, design context, all JSON Schemas (`schema/`), conformance fixtures (`conformance/`) | JSON Schema, Markdown | Tagged release with a schema and fixture tarball plus checksum | 03, schema half of 05, 28 (docs site) |
| `pdk-cli` | The `pdk` CLI and its crates: `pdk-ir`, `pdk-schema-compat`, `pdk-analysis`, `pdk-policy`, `pdk-plugin` (protocol host and plugin SDK), `pdk-yaml`, `pdk-fix`, `pdk-cli`, `pdk-testkit` | Rust | `pdk` binaries via cargo-dist; `pdk-plugin`, `pdk-yaml` and `pdk-testkit` on crates.io | 01, 02, 04, 05, 07, 08, 10, 11 (analysis), 16, 17, 19, 21, 22 (diff), 23, 27 |
| `pdk-synth-github` | The GitHub Actions synthesiser plugin, permissions registry, `pdk import` resolver for actions | Rust | `pdk-synth-github` binaries | 09, 12, 13, 14, 15 |
| `pdk-constructs` | The jsii construct library, published as `pipeline-dev-kit`: core, github, jenkins and patterns submodules, plus the cross-language parity suite | TypeScript (jsii), Bun | `pipeline-dev-kit` on npm, PyPI, Maven, NuGet and Go | 06, 11 (tokens), 20, 25 |
| `pdk-policy-packs` | Built-in Cedar packs (`baseline`, `supply-chain`, `data`, `github-hardening`) with tests | Cedar, YAML | Tagged release; the CLI embeds a pinned release at build time | 18 |
| `pdk-action` | The GitHub Action (at the repository root, as the Marketplace requires) | Composite action | Major-version tags (`v1`) | 24 |
| `pdk-templates` | `pdk init` templates and example projects per language; the nightly cross-repository end-to-end suite | Mixed | Tagged release consumed by `pdk init` | 22 (init), 26 (e2e) |
| `pdk-synth-jenkins` | The Jenkins synthesiser (phase 2; repository created when WP29 starts) | Rust | `pdk-synth-jenkins` binaries | 29 |

### How the repositories fit together

- **The contract flows one way.** `pdk-spec` releases versioned schemas and fixtures. Every other repository pins one release in `spec.lock` (version and SHA-256) and vendors it under `vendor/spec/` with `just sync-spec`. Tests never download anything (testing principle: no network).
- **Rust sharing.** `pdk-synth-github` and third-party synthesisers depend on `pdk-plugin`, `pdk-yaml` and `pdk-testkit` from crates.io. Until the first crates.io release they use git dependencies pinned to a `pdk-cli` tag.
- **Compatibility.** Each repository's README carries the range of `pdk-spec` versions it supports. `pdk-templates` runs a nightly end-to-end job that installs the latest release of every component together and fails if any pair is incompatible.
- **Dogfooding.** From WP24 onwards every repository's CI is written with `pipeline-dev-kit` and synthesised by the `pdk` CLI, using `pdk-action`.
- **Changes that span repositories** (for example a new IR field used by a construct and a synthesiser) land in order: `pdk-spec` first with an ADR, then `pdk-cli`, then the synthesiser and the construct library, each pinning the new `pdk-spec` release.

### Layout inside the `pdk-cli` repository

```text
pdk-cli/
├─ crates/
│  ├─ pdk-ir/                # typify-generated types, load, validate, canonical JSON
│  ├─ pdk-schema-compat/     # breaking-change checker
│  ├─ pdk-analysis/
│  ├─ pdk-policy/
│  ├─ pdk-plugin/            # protocol host and plugin SDK
│  ├─ pdk-yaml/              # deterministic YAML emitter
│  ├─ pdk-fix/               # fix providers and source edits (tree-sitter)
│  ├─ pdk-cli/               # the pdk binary
│  └─ pdk-testkit/           # golden helpers, conformance runner, IR generators
├─ vendor/spec/              # pinned schemas and conformance fixtures from `pdk-spec`
├─ spec.lock
├─ docs/{guide,reference}/
├─ justfile
└─ pdk.json                  # the repo dogfoods pdk for its own CI
```

The other repositories follow the same shape: source at the top level, `vendor/spec/` plus `spec.lock` where they consume schemas or fixtures, a `justfile`, and their own `pdk.json` once dogfooding starts.

### Toolchain

| Concern | Tool | Notes |
| --- | --- | --- |
| Rust | stable, edition 2021, `rust-toolchain.toml` pinned | clippy with `-D warnings`, rustfmt. |
| Node | Bun 1.x for installs, workspaces and scripts; Node 22 LTS kept alongside | Bun replaces pnpm (`bun install`, `bun run`, `bun.lock` committed). Node stays required: the jsii compiler, jsii-pacmak and the jsii runtime used by Python, Java, Go and .NET apps only support Node. A CI job runs the TypeScript examples under both Bun and Node to catch drift. |
| jsii | jsii, jsii-pacmak, jsii-srcmak | Build in the `jsii/superchain` container in CI. |
| Schema codegen | typify (Rust), json-schema-to-typescript (TS) | Generated code is committed and checked for drift. |
| Policy | `cedar-policy` crate | Pin a minor version; Cedar language version recorded in packs. |
| CLI | clap, miette for diagnostics |  |
| Testing | cargo-nextest, insta, proptest, cargo-mutants, cargo-llvm-cov, bun test, pytest, JUnit | See the testing strategy. |
| Output validation | actionlint, GitHub workflow schema from SchemaStore, nektos/act | Vendored at pinned versions inside `pdk-testkit`. |
| Task runner | just in every repository | Each repository's `just ci` runs exactly what its CI runs. |
| Releases | release-please (per package), cargo-dist for binaries | Signed checksums and SLSA provenance for every artefact. |

### Standard commands (`justfile`)

| Recipe | What it does |
| --- | --- |
| `just bootstrap` | Installs toolchains and pinned validators. |
| `just test` | Runs every unit, snapshot, property and conformance test affected by the change. |
| `just test-all` | Runs everything, ignoring the affected-only filter. |
| `just golden` | Re-records snapshots and prints the diff. Never run in CI. |
| `just e2e` | Runs the parity suite and act-based smoke tests. |
| `just mutants` | cargo-mutants on the analysis and policy crates (pdk-cli) or the synthesiser (pdk-synth-github). |
| `just lint` | clippy, rustfmt, eslint, schema-subset lint, Cedar validation. |
| `just ci` | Exactly what CI runs, in the same order. |

## Testing strategy

Every change starts with a failing test, and pdk is designed so that almost everything can be tested as a pure function: construct tree to IR, IR to findings, IR to files. Determinism (ADR 010) makes byte-exact snapshots possible, and the IR boundary means each layer is tested from fixture files without running the layers around it.

### Principles

1. **Red, green, refactor.** No production code without a failing test that demands it. A work package’s first commit is its acceptance tests.
2. **Test at the seam.** Each component has a file-based contract: IR in, output out. Tests use fixture files, not mocks of other components.
3. **Snapshots are reviewed code.** Golden files are committed. An updated snapshot needs a sentence in the commit body explaining why the output changed.
4. **Generated output is validated by independent tools.** Synthesised YAML must pass actionlint and the official workflow schema. pdk never only checks itself against itself.
5. **Properties beat examples for compilers.** Every analysis pass and lowering has property tests over generated IR graphs.
6. **Tests document behaviour.** Test names read as specifications: `needs_is_inferred_from_output_token`, not `test_3`.

### Test layers

| Layer | Scope | Tooling | Runs | Example |
| --- | --- | --- | --- | --- |
| Unit | One function or construct | cargo-nextest, bun test | Every change | Token `toString` round-trips through the token registry. |
| Snapshot (golden) | Component output for a fixture | insta (Rust), bun test snapshots | Every change | `conformance/ir/matrix-basic` lowers to the expected `ci.yml`. |
| Property | Invariants over generated inputs | proptest | Every change | For any acyclic IR, lowered `needs:` preserves the dependency order. |
| Conformance | A synthesiser against shared IR fixtures | `pdk-testkit` runner | Every change | Every fixture either matches its golden output or fails with the expected capability error. |
| Policy | Cedar packs against IR fixtures | `pdk policy test` | Every change | `unpinned-action.ir.json` yields exactly one finding, `supply-chain/pin-actions`. |
| Parity | Same pipeline authored in TS, Python, Java, Go | `just e2e` | Every PR touching `packages/` | All four apps produce byte-identical `ir.json`. |
| Contract | Plugin protocol | Fixture request and response files | Every change | `pdk-synth-github` answers `describe` with a schema-valid capability list. |
| CLI | Commands end to end on a temp project | assert\_cmd + insta | Every change | `pdk check` on a violating project exits 1 and prints SARIF matching the snapshot. |
| Smoke (act) | Generated workflows actually run | nektos/act in Docker | Nightly and release | The library pipeline’s `ci.yml` runs green on the example project. |
| Live | Real GitHub run | Sandbox repository | Nightly | `pdk-action` posts annotations and a diff comment on a scripted PR. |
| Mutation | Test-suite strength | cargo-mutants | Weekly and before release | No surviving mutants in `pdk-analysis` and `pdk-policy`. |

### Conformance fixtures

A conformance case is a directory, so one fixture feeds several test layers:

```text
conformance/ir/needs-from-output-token/
├─ ir.json                 # input IR
├─ README.md               # what behaviour this case pins down
├─ expected/
│  ├─ analysis.json        # resolved edges, capabilities, taint facts
│  ├─ findings.sarif       # baseline policy result
│  ├─ github/              # files pdk-synth-github must produce
│  └─ jenkins/             # or jenkins/ERROR.json with the expected capability error
└─ parity/                 # optional: the same pipeline in each language
    ├─ app.ts
    ├─ app.py
    ├─ App.java
    └─ main.go
```

The runner discovers cases automatically. Adding a behaviour means adding a case directory; the case fails until the implementation catches up.

### Required properties

The agent implements these as proptest suites with a shared IR generator in `pdk-testkit` (random DAGs of 1 to 40 jobs, random tokens, labels and dialect ops):

- **Schema closure:** every generated IR validates, and canonical serialisation is idempotent (`serialise(parse(x)) == x`).
- **Determinism:** synthesising the same IR twice yields byte-identical files; shuffling object key order in the input changes nothing.
- **Order preservation:** if job B depends on job A in the IR, A precedes B in every lowering (GitHub `needs:`, Jenkins stage order).
- **Cycle rejection:** any IR with a cycle produces exactly one `E-CYCLE` diagnostic naming the cycle.
- **Taint monotonicity:** adding a label to a source never removes a taint fact; removing an edge never adds one.
- **Valid output:** every lowering to GitHub passes the workflow JSON schema; a sampled subset also passes actionlint.
- **Capability soundness:** if a synthesiser lowers an IR without error, every required capability is in its declared set.

### Coverage and quality gates

| Gate | Threshold | Enforced by |
| --- | --- | --- |
| Line coverage, Rust crates | 85% overall, 95% for `pdk-analysis` and `pdk-policy` | cargo-llvm-cov in CI |
| Line coverage, jsii packages | 90% | bun test --coverage |
| Mutation score | No surviving mutants in analysis and policy; 80% elsewhere | cargo-mutants, weekly |
| Snapshot drift | Zero unreviewed snapshot changes | insta `--check` in CI |
| Generated code drift | Zero | `just codegen && git diff --exit-code` |
| Output validity | 100% of conformance outputs pass actionlint | conformance runner |
| Parity | 100% byte-identical IR across languages | parity job |

Coverage is a floor, not a target: a work package is done when its acceptance tests pass and its behaviour is pinned by conformance cases, whatever the percentage says.

## Spec: IR and schema

The IR is a JSON document describing one or more stacks of pipelines as typed graphs. It is the only thing analysis, policy and synthesisers ever read, so it must be complete, canonical and versioned.

### Document structure

| Element | Key fields | Notes |
| --- | --- | --- |
| `Assembly` | `schemaVersion`, `pdkVersion`, `stacks[]`, `dialects[]` | Root. `dialects` lists every dialect and version used, for example `github/v1`. |
| `Stack` | `id`, `pipelines[]`, `secrets[]`, `params[]` | A deployable unit; maps to a repository or a Jenkins folder. |
| `Pipeline` | `id`, `name`, `triggers[]`, `jobs[]`, `concurrency?`, `labels[]` |  |
| `Trigger` | `kind`: `push`, `pullRequest`, `tag`, `schedule`, `manual`, `call`, `dialect` | Portable triggers first; engine-specific ones as dialect ops. |
| `Job` | `id`, `runner`, `needs[]`, `steps[]`, `env`, `outputs[]`, `timeoutMinutes?`, `retry?`, `matrix?`, `approval?`, `environment?`, `condition?` | `runner` is a logical name mapped per target in `pdk.json`. |
| `Step` | `id`, `kind`: `run`, `use`, `dialect`; `inputs`, `outputs[]`, `env`, `condition?` | `use` references a reusable unit (an action, a shared-library step). |
| `Value` | `kind`: `literal`, `output`, `secret`, `param`, `env`, `matrix`, `concat` | Every user-supplied string field is a `Value`, never a raw string. This is how tokens survive into the IR. |
| `DialectOp` | `dialect`, `op`, `attrs` | Opaque to the core; validated against the dialect’s schema. |
| `Meta` (on every node) | `path`, `source?`, `labels[]` | `path` is the construct path; `source` is `{file, line, column}` for fixes. |

### Identity and determinism

- Node IDs are derived from the construct path: lower-case, `[a-z0-9-]`, unique within their parent. Collisions are a synth-time error, never auto-suffixed.
- Canonical JSON: keys sorted, no insignificant whitespace in `ir.json`, arrays in authored order except sets (`needs`, `labels`), which are sorted.
- No timestamps, hostnames or absolute paths. `source.file` is relative to the project root.

### Example

```json
{
  "schemaVersion": "1.0.0",
  "dialects": ["github/v1"],
  "stacks": [{
    "id": "repo",
    "pipelines": [{
      "id": "ci",
      "triggers": [{ "kind": "pullRequest", "branches": ["main"] }],
      "jobs": [
        { "id": "build", "runner": "linux",
          "steps": [{ "id": "compile", "kind": "run",
            "command": { "kind": "literal", "value": "make build" },
            "outputs": ["version"] }],
          "outputs": [{ "name": "version", "from": { "step": "compile", "output": "version" } }] },
        { "id": "deploy", "runner": "linux", "needs": ["build"],
          "approval": { "group": "release" },
          "steps": [{ "id": "ship", "kind": "run",
            "command": { "kind": "concat", "parts": [
              { "kind": "literal", "value": "deploy " },
              { "kind": "output", "job": "build", "name": "version" } ] } }] }
      ]
    }]
  }]
}
```

### Labels and taint

Labels classify data, for example `pii`, `confidential`, `credential`. They attach to secrets, params, step outputs and artefacts. Sinks are declared on steps through `meta.sinks`, for example `{kind: "externalNetwork"}`, `{kind: "artifactRegistry", name: "npm"}`, `{kind: "log"}`. Analysis propagates labels along `Value` references and artefact edges.

### Versioning

- `schemaVersion` follows semver. A minor bump may add optional fields; a major bump is anything `pdk-schema-compat` reports as breaking.
- The CLI accepts IR whose major version it knows and rejects others with `E-SCHEMA-VERSION`.
- Dialect schemas version independently (`github/v1`, `github/v2`).

### Acceptance tests

- [ ] Every file under `conformance/ir/*/ir.json` validates against the schema.
- [ ] `pdk-ir` round-trips every fixture byte for byte through parse and canonical serialise.
- [ ] The schema-subset lint rejects a schema containing `allOf` and one missing `additionalProperties: false`.
- [ ] `pdk-schema-compat` reports removing a required field, narrowing an enum and renaming a property as breaking, and adding an optional field as compatible (a table-driven test with at least 15 cases).
- [ ] Generated Rust and TypeScript types are committed and `just codegen` leaves no diff.
- [ ] Loading IR with an unknown major version fails with `E-SCHEMA-VERSION` and a message naming both versions.

## Spec: construct library (jsii)

`pipeline-dev-kit` gives every language the same construct model, token system and synth entry point; dialect packages add engine-specific constructs on top. All public APIs must compile under jsii, so they avoid generics, union types in signatures, and overloads.

All constructs ship as one jsii package, `pipeline-dev-kit`, with submodules for each dialect and the patterns, the way `aws-cdk-lib` bundles AWS CDK v2. Users install one dependency per language; third-party dialects ship as separate packages. The CLI binary is `pdk`, distributed separately by cargo-dist installers (shell, Homebrew, PowerShell); the npm package also exposes a `pdk` bin shim that downloads the matching signed binary.

| Ecosystem | Package | Import |
| --- | --- | --- |
| npm | `pipeline-dev-kit` | `import { App } from 'pipeline-dev-kit'`; `pipeline-dev-kit/github` |
| PyPI | `pipeline-dev-kit` | `from pipeline_dev_kit import App`; `pipeline_dev_kit.github` |
| Maven | `dev.joss:pipeline-dev-kit` | `dev.joss.pdk.App`; `dev.joss.pdk.github` |
| Go | `github.com/<owner>/pipeline-dev-kit-go/pdk` | `pdk.NewApp(...)`; `github` subpackage |
| NuGet | `PipelineDevKit` | `PipelineDevKit.App`; `PipelineDevKit.Github` |

### Core constructs

| Construct | Purpose | Key API |
| --- | --- | --- |
| `App` | Root; owns synth. | `new App()`, `app.synth()` writes `pdk.out/` using `PDK_OUTDIR`. |
| `Stack` | Groups pipelines that deploy together. | `new Stack(app, 'repo')` |
| `Pipeline` | One pipeline with triggers and jobs. | `addTrigger(Trigger.pullRequest({branches}))` |
| `Job` | A unit of execution on one runner. | `addStep(...)`, `output(name): IValue`, `dependsOn(job)` |
| `RunStep` | A shell command. | `new RunStep(job, 'test', {command: 'make test', outputs: ['coverage']})` |
| `UseStep` | Uses a reusable unit (an action or library step). | Usually created by generated dialect wrappers, not by hand. |
| `Secret`, `Param` | Typed inputs with labels. | `Secret.fromName('NPM_TOKEN', {labels: [Label.CREDENTIAL]})` |
| `Approval` | Manual gate before a job. | `{approval: Approval.group('release')}` |
| `Matrix` | Fan-out over a known set of values. | `Matrix.of({node: ['20', '22']})`, `matrix.value('node')` |
| `Artifact` | A file set passed between jobs. | `job.produce('dist', 'dist/**')`, `other.consume(artifact)` |

### Tokens

Any value not known at synth time is a token: job outputs, secrets, params and matrix values. Tokens behave like CDK tokens:

- In code they are `IValue` objects. Converting one to a string (for interpolation in Python f-strings or Java string concatenation) yields a unique placeholder like `${PDK::7f3a}`.
- At synth, every string field is scanned for placeholders and turned into a `concat` `Value` in the IR. An unresolvable placeholder is `E-TOKEN-UNRESOLVED` with the construct path.
- Referencing another job’s output adds an implicit dependency. Analysis records it; authors never write `needs` for data edges.

### Aspects

Aspects are visitors over the construct tree that run before serialisation, in registration order, each able to mutate or add nodes. `pipeline-dev-kit` ships three: `DefaultTimeouts`, `RequireOwnerLabel` and `SourceLocations` (records file and line for fixes from the jsii call stack). Platform teams publish their own aspects as ordinary packages.

### Escape hatches

`node.addOverride(path, value)` sets a raw field on the IR node, and dialect constructs expose `addDialectOverride` for engine fields with no typed API yet. Overrides are recorded in `meta.overrides` so policies can see and restrict them.

### Example in two languages

```typescript
const app = new App();
const ci = new Pipeline(new Stack(app, 'repo'), 'ci', {
  triggers: [Trigger.pullRequest({ branches: ['main'] })],
});
const build = new Job(ci, 'build', { runner: 'linux' });
const compile = new RunStep(build, 'compile', { command: 'make build', outputs: ['version'] });
const deploy = new Job(ci, 'deploy', { runner: 'linux', approval: Approval.group('release') });
new RunStep(deploy, 'ship', { command: `deploy ${compile.output('version')}` });
app.synth();
```

```python
app = App()
ci = Pipeline(Stack(app, "repo"), "ci",
              triggers=[Trigger.pull_request(branches=["main"])])
build = Job(ci, "build", runner="linux")
compile_ = RunStep(build, "compile", command="make build", outputs=["version"])
deploy = Job(ci, "deploy", runner="linux", approval=Approval.group("release"))
RunStep(deploy, "ship", command=f"deploy {compile_.output('version')}")
app.synth()
```

Both produce the IR shown in the previous section, byte for byte. That example is the first parity fixture.

### Acceptance tests

- [ ] Unit: placeholder strings round-trip to `concat` values, including tokens nested inside literals and repeated tokens.
- [ ] Unit: referencing `build`’s output from `deploy` adds `build` to `deploy.needs` in the IR.
- [ ] Unit: duplicate construct IDs under one parent throw with both construct paths in the message.
- [ ] Snapshot: each example under `examples/typescript` synthesises to its committed `ir.json`.
- [ ] Parity: the TypeScript, Python, Java and Go versions of every `conformance/*/parity` case produce identical `ir.json`.
- [ ] jsii: `jsii` compiles with zero warnings and `jsii-pacmak` builds all four target languages in CI.
- [ ] Aspects: an aspect that adds a timeout to every job is visible in the IR; aspect order is deterministic and tested.
- [ ] Overrides: `addOverride` appears in both the node and `meta.overrides`.

## Spec: analysis and capabilities

`pdk-analysis` turns raw IR into an `Analysis` document: resolved edges, required capabilities per node, and taint facts. It is a pure function `analyse(&Assembly) -> Result<Analysis, Vec<Diagnostic>>` and writes `pdk.out/analysis.json` for debugging and fixtures.

### Passes (in order)

| # | Pass | Output | Errors |
| --- | --- | --- | --- |
| 1 | Reference resolution | Every `output`, `secret`, `param` and `matrix` value points at a real node. | `E-REF-UNKNOWN` |
| 2 | Implicit edges | Data edges from output references and artefact consumption, merged with explicit `needs`. |  |
| 3 | Graph checks | Topological order; cycles; unreachable jobs. | `E-CYCLE`, `W-UNREACHABLE` |
| 4 | Capability inference | `required: Set<Capability>` per node and per pipeline. |  |
| 5 | Taint propagation | Facts `{label, source, sink, path[]}`. |  |
| 6 | Override audit | List of every `meta.overrides` entry with its node. |  |

### Capability catalogue (core, v1)

| Capability | Required when |
| --- | --- |
| `dag.parallel` | Two jobs have no ordering between them. |
| `dag.arbitrary` | The graph cannot be expressed as sequential levels without adding false dependencies. |
| `outputs.job` | A job output is referenced by another job. |
| `artifacts.pass` | An artefact is produced and consumed. |
| `matrix.static` | A job has a matrix. |
| `approval.manual` | A job has an approval. |
| `trigger.schedule`, `trigger.tag`, `trigger.manual`, `trigger.call` | The trigger kind is used. |
| `secrets.scoped` | A secret is used by fewer than all jobs (needs per-job scoping). |
| `environment.protected` | A job targets an environment with protection rules. |
| `dialect.<name>` | Any op from that dialect is present. |

Synthesisers declare `supported` capabilities and optional `degradable` ones with a strategy (for example Jenkins degrades `dag.arbitrary` to levelled stages with warning `W-DEGRADED`). A required capability that is neither supported nor degradable is `E-CAPABILITY` naming the node, capability and target.

### Taint rules

- Sources: secrets, params and outputs carrying labels.
- Propagation: a step that reads a labelled value labels all its outputs (conservative, no flow sensitivity inside a step); artefacts take the union of their producing step’s labels.
- Sinks: steps with `meta.sinks`, `use` steps whose reusable unit declares sinks in its metadata, and `run` steps with `network: true`.
- Output: one fact per distinct (label, sink) with the shortest path as evidence. Facts feed Cedar as requests (next section).

### Acceptance tests

- [ ] Conformance: each pass has at least three cases under `conformance/ir/analysis-*` with committed `expected/analysis.json`.
- [ ] Property: cycle rejection, order preservation and taint monotonicity (testing strategy) hold over 10,000 generated graphs.
- [ ] Unit: the levelling check flags a “diamond plus skip edge” graph as `dag.arbitrary` and a pure diamond as not.
- [ ] Unit: a secret labelled `credential` used in a step with `network: true` produces exactly one taint fact with a two-node path.
- [ ] Mutation: cargo-mutants finds no surviving mutants in `pdk-analysis`.
- [ ] Diagnostics carry the construct path and source location when present, and render through miette with a snapshot test.

## Spec: Cedar policy engine

`pdk-policy` turns the IR and analysis facts into Cedar entities and authorisation requests, evaluates them against policy packs, and reports every `forbid` that matched as a finding. Cedar never walks the graph: the compiler derives facts, and Cedar decides whether each fact is allowed (ADR 007).

### Entity model

The core schema lives in `schema/policy/core.cedarschema`; each dialect adds a schema fragment (for example `github.cedarschema`). Principals are jobs, so policies can scope by team or pipeline through the entity hierarchy.

```cedar
namespace Pdk {
  entity Team;
  entity Pipeline in [Team] { repo: String, labels: Set<String> };
  entity Job in [Pipeline] { runner: String, labels: Set<String> };
  entity Reusable { ref: String, owner: String, thirdParty: Bool };
  entity Sink { kind: String, name: String };
  entity Environment { protected: Bool };
  entity OverrideTarget { path: String };

  action useReusable appliesTo {
    principal: [Job], resource: [Reusable],
    context: { pinnedToSha: Bool, version: String } };
  action flowTo appliesTo {
    principal: [Job], resource: [Sink],
    context: { label: String, pathLength: Long } };
  action deployTo appliesTo {
    principal: [Job], resource: [Environment],
    context: { hasApproval: Bool } };
  action override appliesTo {
    principal: [Job], resource: [OverrideTarget],
    context: { justified: Bool } };
  action declare appliesTo {
    principal: [Job], resource: [Job],
    context: { hasTimeout: Bool, hasOwner: Bool } };
}
```

### Facts to requests

| Fact source | Request | Example rule it enables |
| --- | --- | --- |
| Every job | `declare` on itself | Every job has a timeout and an owner label. |
| Every `use` step | `useReusable` on the reusable unit | Third-party actions pinned to a SHA; owners on an allow list. |
| Every taint fact | `flowTo` on the sink | `pii` never reaches `externalNetwork`. |
| Every job with an environment | `deployTo` on the environment | Protected environments need an approval. |
| Every override | `override` on the target path | Overrides need a justification. |
| GitHub dialect: permissions | `grantPermission` on `Permission::"contents:write"` | `id-token: write` only in jobs labelled `publish`. |

### Policy conventions

Every `forbid` carries four annotations, enforced by `pdk policy validate`:

```cedar
@id("supply-chain/pin-actions")
@severity("error")
@message("Third-party actions must be pinned to a full commit SHA")
@fix("pin-action-sha")
forbid (
  principal,
  action == Pdk::Action::"useReusable",
  resource is Pdk::Reusable
) when { resource.thirdParty && !context.pinnedToSha };
```

- `@severity` is `error`, `warning` or `note`. Only `error` findings make `pdk check` exit with code 1.
- `@fix` names a fix provider registered in `pdk-fix`; it is optional.
- Every pack includes `permit(principal, action, resource);` so only `forbid` rules produce findings (ADR 008).

### Suppressions

Suppressions live in `pdk.json` or on constructs (`Suppressions.add(scope, 'supply-chain/pin-actions', {justification, expires})`). A justification is mandatory. Suppressed findings stay in the report with `suppressed: true`; an expired suppression raises `W-SUPPRESSION-EXPIRED`. Security teams can mark rules `unsuppressible` in pack metadata.

### Packs shipped in 1.0

| Pack | Rules (examples) |
| --- | --- |
| `baseline` | Job timeouts; owner label; justified overrides; approval before protected environments. |
| `supply-chain` | Pin third-party actions; action owner allow list; no `pull_request_target` combined with checkout of the PR head. |
| `data` | `pii` and `credential` labels never flow to `externalNetwork` or `log` sinks. |
| `github-hardening` | No `write-all`; `id-token: write` only in publish jobs; no secrets in jobs triggered by forks. |

Shipped packs are bundled in the pdk binary and referenced as builtin:\<name>; organisation packs are directories or npm packages. A pack is a directory with `pack.json` (name, version, Cedar language version, schema fragments), `policies/*.cedar` and `tests/*.yaml`.

### Policy tests

```yaml
name: unpinned third-party action is flagged
ir: ../../../conformance/ir/unpinned-action/ir.json
expect:
  findings:
    - rule: supply-chain/pin-actions
      node: repo/ci/build/checkout
      severity: error
```

`pdk policy test` runs every test in every configured pack. An empty `findings` list asserts the fixture is clean, so every rule gets both a positive and a negative case.

### Acceptance tests

- [ ] Every shipped policy validates against the merged schema in strict mode.
- [ ] Every rule has at least one positive and one negative policy test; CI fails a rule with fewer.
- [ ] `pdk policy validate` rejects a `forbid` missing `@id`, `@severity` or `@message`.
- [ ] A suppression without a justification fails config validation; an expired one produces `W-SUPPRESSION-EXPIRED`.
- [ ] Findings serialise to SARIF 2.1.0 that validates against the SARIF schema, with rule metadata from annotations.
- [ ] Property: adding a `permit` policy to a pack never removes a finding (forbid always wins).
- [ ] Mutation: no surviving mutants in request building (the most likely place for silent gaps).

## Spec: synthesiser plugin protocol

A synthesiser is an executable named `pdk-synth-<target>` that answers two commands with JSON on stdout. It never touches the filesystem: the CLI writes every file it returns. That makes every synthesiser testable with nothing but fixture files.

### Commands

| Command | Input (stdin) | Output (stdout) |
| --- | --- | --- |
| `pdk-synth-github describe` | none | `DescribeResponse`: protocol versions, target name, dialects understood, `supported` and `degradable` capabilities, config schema. |
| `pdk-synth-github synth` | `SynthRequest`: protocol version, IR, analysis, target config from `pdk.json`, lockfile entries. | `SynthResponse`: files (`path`, `contents`, `mode`), diagnostics, artefact manifest entries, optional lock updates requested. |

Exit code 0 means the response is valid JSON (diagnostics may still contain errors). Any other exit code is a crash; the CLI reports stderr as `E-PLUGIN-CRASH` with the plugin name and version.

### Rules for plugins

- Protocol negotiation: the CLI sends the highest version both sides list in `describe`; plugins must reject unknown major versions with a diagnostic, never guess.
- Deterministic output: same request, same bytes (enforced by the conformance runner, which calls every case twice).
- Paths are relative to the target’s output root and must not contain `..`. The CLI rejects absolute paths and escapes.
- No network access during `synth`. Anything that needs the network (resolving an action tag to a SHA) happens in `pdk import` or `pdk upgrade` and is recorded in `pdk.lock`.
- Unsupported dialect ops are diagnostics (`E-DIALECT-UNSUPPORTED`), never silently dropped.

### Discovery and versioning

`pdk.json` pins each target, and the CLI resolves the executable from, in order: an explicit `path`, the project’s `node_modules/.bin` or virtualenv, then `PATH`. A version mismatch with the pin is `E-PLUGIN-VERSION`.

```json
{
  "app": "python pipelines.py",
  "targets": {
    "github": { "plugin": "pdk-synth-github", "version": "^1.0.0",
                "runners": { "linux": "ubuntu-24.04" } }
  },
  "policy": { "packs": ["builtin:baseline", "builtin:supply-chain"] }
}
```

### Plugin SDK (`pdk-plugin` crate)

The SDK gives Rust plugin authors a `Synthesiser` trait (`describe()`, `synth(req) -> SynthResponse`), a `main!` macro that wires stdin and stdout, and a `conformance` feature that runs the shared fixture suite against the plugin. Third-party plugins in other languages use the JSON Schemas directly and the `pdk plugin test <path>` command.

### Acceptance tests

- [ ] Contract: request and response schemas validate the fixture files under `schema/plugin/v1/examples`.
- [ ] CLI: a fake plugin returning `../escape.yml` is rejected with `E-PLUGIN-PATH`; one exiting with code 3 yields `E-PLUGIN-CRASH` with its stderr.
- [ ] CLI: protocol negotiation picks the highest shared version and fails cleanly when none is shared (table-driven).
- [ ] `pdk plugin test` runs the conformance suite against any executable and prints a per-case pass/fail table.
- [ ] The conformance runner calls each case twice and fails on any byte difference.

## Spec: GitHub Actions dialect and synthesiser

`pdk-synth-github` (repository `pdk-synth-github`) is the primary target and the reference implementation of the plugin protocol. It produces three artefact kinds: workflows, composite actions and reusable workflows. Its output must be valid, pinned, least-privilege and stable enough to diff.

### Lowering table

| IR | GitHub output |
| --- | --- |
| `Pipeline` | `.github/workflows/<pipeline-id>.yml` |
| `Trigger` push, pullRequest, tag, schedule, manual, call | `on.push`, `on.pull_request`, `on.push.tags`, `on.schedule`, `on.workflow_dispatch`, `on.workflow_call` |
| `Job` | `jobs.<id>` with `runs-on` from the runner map in `pdk.json` |
| `needs` (explicit and implicit) | `needs:` sorted |
| Job output reference | `jobs.<id>.outputs` plus `${{ needs.<job>.outputs.<name> }}` at the use site |
| Step output | `echo "name=value" >> "$GITHUB_OUTPUT"` wrapper and `${{ steps.<id>.outputs.<name> }}` |
| `secret` value | `${{ secrets.<NAME> }}`, passed through `env:` (never inlined into `run:`, to avoid script injection) |
| `param` value | `inputs.<name>` for manual and call triggers |
| `matrix` | `strategy.matrix` and `${{ matrix.<key> }}` |
| `Approval` | A job `environment:` whose protection rules require reviewers; the environment name comes from the approval group mapping. |
| `Artifact` produce and consume | `actions/upload-artifact` and `actions/download-artifact`, pinned from `pdk.lock` |
| `timeoutMinutes`, `concurrency`, `condition` | `timeout-minutes`, `concurrency`, `if:` |
| Dialect `github.permissions` | `permissions:` (see inference below) |
| Dialect `github.compositeAction` | `.github/actions/<id>/action.yml` with `runs.using: composite` |
| Dialect `github.reusableWorkflow` | A workflow with `on.workflow_call` inputs, outputs and secrets |

### Expression safety

Untrusted context values (titles, branch names, PR bodies) are never interpolated into `run:` scripts. Every `Value` that reaches a shell is lowered to an `env:` entry and referenced as `"$PDK_V_<hash>"`. This removes a whole class of script-injection bugs by construction, and a property test checks that no lowered `run:` contains `${{`.

### Permissions inference

Each job’s `permissions:` is the union of what its steps need, from three sources in order: explicit dialect permissions on the step, the reusable unit’s metadata in the action registry (`schema/dialects/github/v1/permissions-registry.json`, seeded for common actions), and defaults for `run` steps (`contents: read`). The workflow-level block is always `permissions: {}`, so nothing is granted implicitly.

### Actions: import, pinning and wrappers

- `pdk import actions/checkout@v4` fetches `action.yml`, resolves the tag to a commit SHA and records it in `pdk.lock`.
- It generates a typed wrapper construct (inputs as typed props, outputs as `IValue` getters) in TypeScript, then uses jsii-srcmak to produce the module in the project’s language under `.pdk/imports/`.
- At synth time `uses:` is always `owner/repo@<sha> # v4.2.1`. A missing lock entry is `E-ACTION-UNLOCKED`.
- Composite actions and reusable workflows authored in pdk also get wrappers, so an organisation’s actions library becomes typed constructs for every consuming repository.

### YAML emission

`pdk-yaml` emits YAML with a fixed key order per object type (`name`, `on`, `permissions`, `concurrency`, `env`, `jobs`; within jobs `name`, `runs-on`, `needs`, `if`, `permissions`, `environment`, `timeout-minutes`, `strategy`, `outputs`, `env`, `steps`), block scalars for multi-line `run:`, and a header:

```yaml
# Generated by pdk 1.0.0 from repo/ci. Do not edit.
# Edit the pdk app and run `pdk synth`. Source: pipelines.py
```

### Acceptance tests

- [ ] Conformance: at least 40 cases covering every lowering-table row, each with committed expected files.
- [ ] Every expected file passes actionlint and the SchemaStore workflow schema (run inside the conformance runner).
- [ ] Property: no lowered `run:` contains `${{`; every `uses:` is pinned to a 40-character SHA.
- [ ] Property: lowered `needs:` respects IR order for any generated DAG.
- [ ] Unit: permissions inference for a job using checkout plus a deploy action yields exactly the registry’s union; workflow-level permissions are `{}`.
- [ ] Import: `pdk import` against a recorded HTTP fixture produces the expected lock entry and wrapper source (no live network in tests).
- [ ] Smoke: the example library pipeline’s generated workflows run green under act nightly.
- [ ] Snapshot: the emitted header and key order are pinned by a snapshot of a maximal workflow.

## Spec: the pdk CLI (lint, fix, upgrade)

The `pdk` CLI (one binary, built in the `pdk-cli` repository) is the only interface humans, CI and agents use; every other surface (pdk-action, MCP, editors) calls it. All commands share one output model, one exit-code scheme and one config file.

### Commands

| Command | Does | Key flags |
| --- | --- | --- |
| `pdk init [template]` | Scaffolds a project from `templates/` in the chosen language. | `--language`, `--template library\|service\|empty` |
| `pdk synth` | Runs the app, validates IR, lowers to every target, writes files. | `--target`, `--check` (fail on drift, write nothing), `--out` |
| `pdk lint` | Fast feedback: synth to IR only, analysis, policy. No lowering. | `--fix` |
| `pdk check` | The full gate: lint plus lowering, capability checks, output validation and drift. | `--target` |
| `pdk fix` | Applies suggested fixes from findings. | `--dry-run` (default shows a unified diff), `--rule` |
| `pdk diff` | Compares synthesised files with the committed ones or a git ref. | `--against <ref>` |
| `pdk deploy` | For targets that need pushing (Jenkins seed jobs): runs check, then deploys. A no-op with a message for GitHub. | `--target` |
| `pdk explain <rule\|finding>` | Rule description, why it fired, evidence path and fix. |  |
| `pdk import <ref>` | Imports an action or library step, pins it, generates a wrapper. | `--version` |
| `pdk upgrade` | Updates pdk packages, plugins, policy packs and pinned actions; runs codemods. | `--actions`, `--packs`, `--dry-run` |
| `pdk policy test\|validate` | Runs policy tests or validates packs against the schema. | `--pack` |
| `pdk plugin test <path>` | Runs the conformance suite against a plugin executable. |  |
| `pdk mcp` | Starts the MCP server on stdio. | `--allow-writes` |
| `pdk self update` | Updates the binary from signed releases. | `--version` |

### Shared conventions

- `--format human|json|sarif` on every command that reports; `human` is the default on a TTY, `json` otherwise.
- Exit codes: `0` clean, `1` error-severity findings or failed check, `2` usage or config error, `3` tool or plugin failure.
- Diagnostics use stable codes (`E-…`, `W-…`) documented in `docs/reference/diagnostics.md`, generated from a single Rust enum so docs and code cannot drift.
- `pdk.json` is validated against `schema/config/v1`; unknown keys are errors.

### Lint and fix

Lint rules are Cedar policies plus a small set of structural rules built into the CLI (unused outputs, unreachable jobs, empty pipelines). Fixes come in three tiers, implemented in `pdk-fix`:

| Tier | Edits | Example | Mechanism |
| --- | --- | --- | --- |
| 1 | `pdk.json` and `pdk.lock` | Add a missing lock entry. | Structured JSON edit. |
| 2 | A literal in user source at a known location | Replace `actions/checkout@v4` with the imported wrapper reference; add `timeout_minutes=30`. | `meta.source` plus tree-sitter queries per language (TypeScript, Python, Java, Go) to find and rewrite the literal or argument. |
| 3 | Anything else | Restructure a job. | Explanation and a suggested snippet only; never auto-applied. |

Every fix provider declares its tier, ships fixture tests (`before` source, finding, `after` source) for each language, and must be idempotent: applying it twice equals applying it once.

### Upgrade

- Reads pdk package versions from the project’s manifest (package.json, pyproject.toml, pom.xml or build.gradle, go.mod) through an adapter per ecosystem.
- Bumps to the newest version compatible with the CLI, then runs codemods registered for each crossed version range. Codemods are tier-2 fix providers keyed by version.
- `--actions` re-resolves every imported action to its latest tag within the pinned major, updates `pdk.lock` and regenerates wrappers.
- Always finishes with `pdk check` and prints a summary table of what changed.
- The scheduled `upgrade` workflow in pdk-action opens a PR with the result.

### Acceptance tests

- [ ] CLI snapshot tests (assert\_cmd + insta) for every command’s human and JSON output on fixture projects in `crates/pdk-cli/tests/projects/`.
- [ ] Exit codes: a table-driven test covering each code for each command.
- [ ] `pdk synth --check` exits 1 after a generated file is edited by hand, and names the file.
- [ ] Each fix provider passes before/after fixtures in all four languages and an idempotence test.
- [ ] `pdk upgrade --dry-run` on a fixture project pinned to an old version prints the codemods it would run, without writing.
- [ ] Diagnostics reference docs are regenerated by `just codegen` and checked for drift.

## Spec: pdk-action and MCP server

Both are thin shells over the CLI: they add transport, not logic. Anything they could compute themselves belongs in the CLI so it is tested once.

### pdk-action

A composite action at the root of the `pdk-action` repository that installs a pinned, checksum-verified `pdk` binary and runs one mode.

| Mode | Trigger | Behaviour |
| --- | --- | --- |
| `check` | `pull_request` | Runs `pdk check --format sarif`, uploads SARIF to code scanning, adds inline annotations, posts tier-1 and tier-2 fixes as review suggestions, and posts the per-target `pdk diff` as one sticky PR comment. |
| `synth-check` | `push` to main | Runs `pdk synth --check`; fails on drift. |
| `deploy` | `push` to main | Runs `pdk deploy` for targets that need it, after a passing check. |
| `upgrade` | `schedule` (weekly) | Runs `pdk upgrade`, then opens or updates a PR with the changes and the summary table. |

Inputs: `mode`, `version`, `working-directory`, `targets`, `fail-on` (`error` or `warning`). Permissions are documented per mode and kept minimal (`check` needs `contents: read`, `security-events: write`, `pull-requests: write`).

The pdk repository’s own CI is written in pdk and uses pdk-action, so every release is exercised by its own pipeline.

### MCP server (`pdk mcp`)

An MCP server over stdio so agents can author pipelines with the compiler as their feedback loop.

| Tool | Wraps | Writes files |
| --- | --- | --- |
| `pdk_synth` | `pdk synth --format json` | Only with `--allow-writes` |
| `pdk_check` | `pdk check --format json` | No |
| `pdk_explain` | `pdk explain` | No |
| `pdk_fix_preview` | `pdk fix --dry-run --format json` | No |
| `pdk_fix_apply` | `pdk fix` | Only with `--allow-writes` |
| `pdk_constructs` | Construct catalogue from jsii assemblies (names, props, docs) | No |
| `pdk_import` | `pdk import` | Only with `--allow-writes` |

Resources expose `pdk.out/ir.json`, `analysis.json` and the active policy packs read-only.

### Acceptance tests

- [ ] pdk-action: a workflow test in the sandbox repository opens a PR with a seeded violation and asserts the annotation, the suggestion and the diff comment exist (nightly live test).
- [ ] pdk-action: the install step fails when the downloaded binary’s checksum does not match.
- [ ] MCP: protocol tests with a scripted client call every tool against a fixture project and snapshot the JSON results.
- [ ] MCP: write tools return a permission error unless the server started with `--allow-writes`.

## Standard pipelines

`pipeline-dev-kit/patterns` ships L3 constructs that produce complete, policy-clean pipelines from a few lines. Each one passes the `baseline`, `supply-chain` and `github-hardening` packs with zero findings and no suppressions; that is part of its test suite.

### LibraryPipeline

Builds, tests, packages, releases and publishes a library for one ecosystem.

```python
LibraryPipeline(stack, "lib",
    ecosystem=Ecosystem.PYPI,
    versions=["3.11", "3.12", "3.13"],
    release=Release.release_please(),
    publish=Publish.trusted(environment="release"),
    provenance=True)
```

It generates two workflows:

| Workflow | Trigger | Jobs |
| --- | --- | --- |
| `ci.yml` | `pull_request`, `push` to main | `lint` → `test` (matrix over versions) → `build` (package once, upload artefact) |
| `release.yml` | `push` to main | `release-pr` (release-please opens or updates the release PR) → on a release: `build` → `attest` (SBOM and build provenance) → `publish` (environment `release`, the only job with `id-token: write`) |

Ecosystem adapters fill in the commands:

| Ecosystem | Lint and test | Package | Publish |
| --- | --- | --- | --- |
| npm | `npm ci`, `npm run lint`, `npm test` | `npm pack` | `npm publish --provenance` with trusted publishing where configured, else `NPM_TOKEN` |
| PyPI | `uv sync`, `ruff check`, `pytest` | `uv build` | `pypa/gh-action-pypi-publish` with trusted publishing |
| Maven | `mvn -B verify` | `mvn -B package` | `mvn deploy` to Maven Central with signing keys from secrets |
| crates.io | `cargo clippy`, `cargo nextest run` | `cargo package` | `cargo publish` with trusted publishing where configured, else `CARGO_REGISTRY_TOKEN` |
| Go | `go vet`, `go test ./...` | none | Tag only; the Go module proxy picks it up |

Every adapter exposes overrides (`lint_command`, `test_command`, extra steps before or after each job) so teams adopt the pattern without forking it.

### Other patterns in 1.0

| Pattern | Produces |
| --- | --- |
| `JsiiLibraryPipeline` | A library pipeline that runs jsii-pacmak and publishes to npm, PyPI, Maven, NuGet and Go in parallel jobs. pdk releases itself with it. |
| `ContainerImagePipeline` | Build with Buildx, scan, sign with cosign, push to a registry, attach SBOM and provenance. |
| `ServicePipeline` | Container image plus deploy jobs per environment in order (staging, then production), with approvals on protected environments. |
| `PolicyPackPipeline` | Validates, tests and publishes a Cedar policy pack. |
| `RustCliPipeline` | Builds release binaries per platform with checksums and provenance. pdk ships its CLI with it. |

### Acceptance tests (per pattern)

- [ ] Snapshot: the default configuration for every ecosystem lowers to committed workflow files.
- [ ] Policy: zero findings against the three packs, asserted in the pattern’s own test suite.
- [ ] Behaviour (structural assertions on the IR, not on YAML): only the publish job has `id-token: write`; publish depends on test and attest; publish runs only for a release; the matrix covers every requested version.
- [ ] Overrides: replacing the test command changes only that step (snapshot diff limited to one line).
- [ ] Smoke: each ecosystem’s example project runs `ci.yml` green under act nightly; `release.yml` is exercised in the sandbox repository against test registries (TestPyPI, a Verdaccio npm registry).

## Delivery plan and work packages

Delivery runs as seven milestones to 1.0, then a phase 2 for Jenkins. The order front-loads the test harness and a walking skeleton (TypeScript to IR to a runnable GitHub workflow) so every later package lands on a working, tested pipeline.

### Milestones and exit gates

1. **M0 Foundations.** Gate: `just ci` is green; the IR schema, round-trip tests and the conformance runner exist.
2. **M1 Walking skeleton.** Gate: `examples/typescript/hello` synthesises a workflow that passes actionlint and runs green under act.
3. **M2 GitHub completeness.** Gate: 40 or more GitHub conformance cases green; `pdk import` pins and wraps actions.
4. **M3 Analysis and policy.** Gate: four policy packs with full positive and negative tests; `pdk check` emits valid SARIF.
5. **M4 Multi-language.** Gate: the parity suite is byte-identical across TypeScript, Python, Java and Go.
6. **M5 Developer experience.** Gate: tier-1 and tier-2 fixes work in all four languages; `pdk upgrade` runs codemods.
7. **M6 Distribution and patterns, M7 Agents and docs.** Gate for 1.0: pdk’s own CI is synthesised by pdk; `LibraryPipeline` publishes to test registries nightly; MCP server and docs shipped.

### Work packages

Each package starts with its acceptance tests committed and failing. Packages without a dependency between them can run in parallel.

| WP | Milestone | Deliverable | Depends on | Done when |
| --- | --- | --- | --- | --- |
| 01 | M0 | Repository skeletons for every repository, justfiles, `spec.lock` and `just sync-spec`, bootstrap CI workflows | none | `just ci` green; clippy, rustfmt and eslint gates active. |
| 02 | M0 | `pdk-testkit`: golden helpers, conformance runner, IR generator | 01 | Runner discovers and runs a sample case; generator output validates (after 03). |
| 03 | M0 | IR schema v1 (core), subset lint, codegen | 01 | IR acceptance tests 1, 3 and 5 pass. |
| 04 | M0 | `pdk-ir`: load, validate, canonical serialise | 03 | Round-trip and version-mismatch tests pass. |
| 05 | M0 | `pdk-schema-compat` | 03 (pdk-spec CI wiring also needs the pdk-cli checker merged) | 15-case compatibility table passes; wired into CI. |
| 06 | M1 | `pipeline-dev-kit` minimum: App, Stack, Pipeline, Job, RunStep, synth | 03 | `examples/typescript/hello` IR snapshot matches. |
| 07 | M1 | `pdk-plugin` protocol and host | 03 | Protocol contract and path-escape tests pass. |
| 08 | M1 | `pdk-yaml` deterministic emitter | 01 | Key-order snapshot and determinism property pass. |
| 09 | M1 | `pdk-synth-github` minimum: pipelines, jobs, run steps, triggers | 07, 08 | Five conformance cases green and actionlint-clean. |
| 10 | M1 | `pdk synth` and `synth --check` | 04, 06, 09 | CLI snapshots and drift test pass; act smoke test green. |
| 11 | M2 | Tokens and implicit edges (core and analysis passes 1 to 3) | 06, 04 | Token unit tests; cycle and order properties hold. |
| 12 | M2 | GitHub lowering: outputs, secrets via env, params, matrix, artefacts, environments | 09, 11 | Lowering-table conformance cases green; no `${{` in `run:` property holds. |
| 13 | M2 | Permissions inference and registry | 12 | Permissions unit tests and conformance cases pass. |
| 14 | M2 | `pdk import`, `pdk.lock`, wrapper generation | 12 | Recorded-HTTP import test produces expected lock and wrapper. |
| 15 | M2 | Composite actions and reusable workflows as artefacts, with wrappers | 14 | Conformance cases green; a consuming fixture project uses a generated wrapper. |
| 16 | M3 | Capabilities and taint (passes 4 to 6) | 11 | Analysis conformance cases; taint monotonicity property; no surviving mutants. |
| 17 | M3 | `pdk-policy`: schema, requests, evaluation, suppressions, SARIF | 16 | Policy acceptance tests pass. |
| 18 | M3 | Policy packs and `pdk policy test` / `validate` | 17 | Every rule has positive and negative tests. |
| 19 | M3 | `pdk lint`, `pdk check`, `pdk explain` | 17, 10 | CLI snapshots and exit-code table pass. |
| 20 | M4 | jsii-pacmak for Python, Java, Go, .NET; app runners; parity suite | 06, 11 | Parity suite byte-identical for every case. |
| 21 | M5 | `pdk-fix` tiers 1 and 2 with tree-sitter, `pdk fix` | 19, 20 | Before/after fixtures in four languages; idempotence tests. |
| 22 | M5 | `pdk diff` and `pdk init` templates | 10, 20 | Each template synthesises cleanly and passes `pdk check`. |
| 23 | M5 | `pdk upgrade`, codemod framework, `pdk self update` | 21 | Dry-run fixture test; signed-release verification test. |
| 24 | M6 | pdk-action (all modes); pdk’s own CI moved onto pdk | 19, 21 | Live sandbox test passes; repo workflows are generated. |
| 25 | M6 | `pipeline-dev-kit/patterns`: LibraryPipeline (five ecosystems) and other patterns | 13, 18 | Pattern acceptance tests pass; zero findings. |
| 26 | M6 | Release engineering with RustCliPipeline and JsiiLibraryPipeline | 24, 25 | A tagged release publishes signed binaries and all jsii packages with provenance. |
| 27 | M7 | MCP server | 19, 21 | MCP protocol snapshot tests pass. |
| 28 | M7 | Docs site, generated construct and diagnostics reference | 19 | Docs build in CI; reference drift check passes. |
| 29 | Phase 2 | Jenkins dialect, `pdk-synth-jenkins`, Job DSL output, instance capabilities | 16, 07 | Shared conformance cases lower or fail with expected capability errors; generated Jenkinsfiles pass the declarative linter in a containerised Jenkins. |
| 30 | Phase 2 | Public plugin SDK and `pdk plugin test` | 29 | A sample third-party plugin in Python passes the conformance suite. |

## Agent working agreement

The implementing agent works one work package at a time, test-first, in small pull requests that each leave `just ci` green. This section should be copied into the repository as `AGENTS.md`.

### Loop for every work package

1. Read the package row, its spec section and the ADRs it touches.
2. Write the acceptance tests and conformance cases first. Commit them failing, with a message starting `test(WP-nn):`.
3. Implement the smallest change that makes one test pass. Run `just test` after each step.
4. Refactor with the suite green. Add property tests for any new invariant.
5. Run `just ci` locally. Open a PR titled `WP-nn: <deliverable>` with the checklist below.

### Rules

- Never edit a golden file by hand. Re-record with `just golden` and explain every changed snapshot in the commit body.
- Never weaken, skip or delete a failing test to get green. If a test is wrong, fix it in its own commit with the reason.
- Never change the IR schema, the plugin protocol or a Cedar schema without an ADR in `docs/adr/` and a version bump that `pdk-schema-compat` agrees with.
- No network in tests. Record HTTP interactions as fixtures under `pdk-testkit`.
- No new dependency without a line in the PR explaining why, and its licence (Apache-2.0 compatible only).
- Generated code (typify, json-schema-to-typescript, diagnostics docs) is regenerated with `just codegen`, never edited.
- When a spec is ambiguous, choose the option that keeps output deterministic and testable, write the choice down as an ADR proposal, and carry on.

### Definition of done (PR checklist)

- [ ] Acceptance tests from the package row exist and pass.
- [ ] New behaviour is pinned by at least one conformance case or snapshot.
- [ ] Property tests cover any new invariant.
- [ ] Coverage gates for touched crates and packages still hold.
- [ ] `just ci` is green locally and in CI.
- [ ] Docs updated: reference pages, diagnostics codes, examples.
- [ ] Snapshot changes are explained in commit bodies.
- [ ] No TODOs without a linked issue.

## Risks and open questions

The biggest risks are tooling friction (jsii, schema codegen) rather than design; each has a mitigation that can be tested early.

| Risk | Impact | Mitigation |
| --- | --- | --- |
| JSON Schema codegen produces awkward types | Slower core work, leaky APIs | ADR 004 subset plus a codegen snapshot test in WP03; fall back to hand-written Rust types validated against the schema if typify output is poor. |
| jsii restrictions and the Node runtime requirement | Friction for Python and Java users | Keep the jsii surface small; document the Node requirement prominently; parity tests catch binding bugs early (WP20). |
| GitHub expression and context semantics have edge cases | Workflows that validate but behave wrongly | act smoke tests nightly plus live sandbox runs; conformance cases for every expression form. |
| act does not perfectly match GitHub runners | False confidence | Treat act as smoke only; the live sandbox repository is the source of truth for release gating. |
| Tier-2 fixes across four languages are expensive | M5 slips | Ship TypeScript and Python first behind a feature flag; Java and Go follow in 1.x. |
| Cedar cannot express some policy a team wants | Pressure to add Rego | Add new derived facts in analysis instead; ADR 007 stays. |

### Open questions for the project owner

- [ ] **Name.** “PDK” is already used by Puppet (Puppet Development Kit) and Extism (plug-in development kits). Libraries publish as pipeline-dev-kit (already owned on npm) to avoid the clash; the CLI binary stays pdk. Check whether pdk on PATH conflicts for users who also have Puppet installed.
- [ ] **Governance.** Is this a personal open-source project or intended for a foundation later? It affects the CLA/DCO choice and the release signing identity.
- [ ] **Package names.** Claim `pipeline-dev-kit` on PyPI, NuGet and crates.io, confirm the Maven group ID `dev.joss`, and choose the Go module path.
- [x] **IR format.** This spec chooses JSON Schema (ADR 003). Confirm, or switch to protobuf definitions serialised as proto3 JSON before WP03 starts. Confirmed by the project owner on 2026-12-22: JSON Schema (ADR 003).
- [ ] **Jenkins priority.** Confirm Jenkins as the second target, ahead of GitLab CI.
