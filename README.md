# pdk-spec

The specification for **pdk**, the pipeline development kit.

**pdk** is a pipeline development kit: write CI/CD pipelines as typed constructs in your project's own language, govern them once with Cedar policies, and synthesise them to engine-native files. GitHub Actions is the first target; Jenkins follows.

> Status: specification stage. This repository holds the specification, the architecture decisions and the shared JSON Schemas and conformance fixtures that every other pdk repository pins.

## How it works

1. Teams write pipelines with the `pipeline-dev-kit` construct library (TypeScript, Python, Java, Go or .NET, via jsii).
2. The `pdk` CLI's `pdk synth` command runs the app and writes an engine-neutral IR (`pdk.out/ir.json`).
3. The `pdk` CLI (a single Rust binary) analyses the IR (tokens, capabilities, data-flow taint) and evaluates Cedar policy packs against it.
4. Synthesiser plugins lower the IR to engine files such as `.github/workflows/*.yml` or a `Jenkinsfile`.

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

## The `pdk` CLI

`pdk` is the command-line tool. You install it once (a single binary) and run it in your project; it is separate from the `pipeline-dev-kit` library you import in code.

| Command | Purpose |
| --- | --- |
| `pdk init` | Scaffold a project from a template |
| `pdk lint` | Fast IR rules and Cedar policy, no lowering |
| `pdk fix` | Apply suggested fixes |
| `pdk synth` | Generate engine files (`--check` fails on drift) |
| `pdk check` | Full gate: lint, lowering, capabilities, output validation |
| `pdk diff` | Compare generated files with what is committed |
| `pdk deploy` | Push targets that need it (Jenkins) |
| `pdk upgrade` | Update packages, plugins, policy packs and pinned actions; run codemods |
| `pdk explain` | Explain a rule or finding |
| `pdk import` | Import and pin an action, generate a typed wrapper |
| `pdk policy test` | Run Cedar policy tests |
| `pdk mcp` | MCP server for agents |

## Repositories

| Repository | Holds |
| --- | --- |
| [`pdk-spec`](https://github.com/pipeline-development-kit/pdk-spec) | This specification, ADRs, schemas and conformance fixtures (the shared contract) |
| [`pdk-cli`](https://github.com/pipeline-development-kit/pdk-cli) | The `pdk` command-line tool (Rust) and its crates |
| [`pdk-constructs`](https://github.com/pipeline-development-kit/pdk-constructs) | The construct library, published as `pipeline-dev-kit` (core, github, jenkins, patterns) |
| [`pdk-synth-github`](https://github.com/pipeline-development-kit/pdk-synth-github) | GitHub Actions synthesiser plugin |
| [`pdk-policy-packs`](https://github.com/pipeline-development-kit/pdk-policy-packs) | Built-in Cedar policy packs |
| [`pdk-action`](https://github.com/pipeline-development-kit/pdk-action) | The GitHub Action |
| [`pdk-templates`](https://github.com/pipeline-development-kit/pdk-templates) | `pdk init` templates, examples, nightly cross-repository end-to-end suite |

`pdk-synth-jenkins` is created in phase 2. See ADR 014 and the "Repositories and toolchain" section of the spec.

## Documents

| Document | What it holds |
| --- | --- |
| [docs/spec.md](docs/spec.md) | The full project and implementation specification, including work packages and acceptance tests |
| [docs/context.md](docs/context.md) | Design discussion and background: why the decisions were made, prior art, open threads |
| [docs/orchestration.md](docs/orchestration.md) | How to run the implementation with Claude Code sessions: roles, waves, prompts and the WP issue setup |
| [docs/adr/](docs/adr/README.md) | Architecture decision records |
| [AGENTS.md](AGENTS.md) | Working agreement for implementing agents |

## Schemas and conformance fixtures

| Path | What it holds |
| --- | --- |
| [schema/ir/v1/ir.schema.json](schema/ir/v1/ir.schema.json) | The core IR, JSON Schema 2020-12, in the codegen-friendly subset of ADR 004 and ADR 017; `Value` only where evaluated at run time (ADR 018). It checks shape only: reference checks belong to pdk-ir and pdk-analysis |
| [conformance/ir/](conformance/ir) | Valid IR cases, one directory each with `ir.json` and a `README.md` saying what the case pins down |
| [conformance/ir-invalid/](conformance/ir-invalid) | Invalid IR cases; each `README.md` names the expected violation (keyword and JSON Pointer) |

Every fixture `ir.json` is in canonical form (ADR 016): RFC 8785 with set-valued arrays sorted, UTF-8, no trailing newline. Rewrite a fixture into canonical form with `.venv/bin/python3 scripts/canonical_json.py --write <file>` and validate one with `.venv/bin/python3 scripts/ir_validate.py <file>`.

## Development

`just` is the entry point. Run `just bootstrap` once to install the pinned tooling (Bun, Node 22 LTS and Python 3.9 or later are required; markdownlint-cli2 runs on Node, see ADR 012, and the Python test and lint dependencies are installed into `.venv/` from the hash-pinned `requirements-dev.txt`). Then run `just ci` to run exactly what CI runs: the Markdown lint, the JSON well-formedness check, the schema-subset lint, the canonical-form check on conformance fixtures, and the tests. `just --list` shows every recipe.

`just release-tarball <version>` builds `dist/pdk-spec-<version>.tar.gz` and its `.sha256` deterministically (ADR 015). Pushing a `v<version>` tag runs `.github/workflows/release.yml`, which attaches both files to the GitHub release. `just codegen` has nothing to do here: the Rust and TypeScript IR types are generated in `pdk-cli` and `pdk-constructs`.

## Licence

Apache-2.0 (see [LICENSE](LICENSE) and [ADR 011](docs/adr/011-apache-2-licence.md)).
