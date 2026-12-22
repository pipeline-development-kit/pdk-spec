# pdk-spec

The specification for **pdk**, the pipeline development kit.

**pdk** is a pipeline development kit: write CI/CD pipelines as typed constructs in your project's own language, govern them once with Cedar policies, and synthesise them to engine-native files. GitHub Actions is the first target; Jenkins follows.

> Status: specification stage. This repository holds the specification, the architecture decisions and (from WP03) the shared JSON Schemas and conformance fixtures that every other pdk repository pins.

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

## Development

`just` is the entry point. Run `just bootstrap` once to install the pinned lint tooling (Bun, Node 22 LTS and Python 3 are required; markdownlint-cli2 runs on Node, see ADR 012), then `just ci` to run exactly what CI runs: the Markdown lint, the JSON well-formedness check and the tests. `just --list` shows every recipe.

## Licence

Apache-2.0 (see [LICENSE](LICENSE) and [ADR 011](docs/adr/011-apache-2-licence.md)).
