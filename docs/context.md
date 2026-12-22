# Design context

This file records the design discussion that led to the specification (December 2026). It explains *why* things are the way they are, so an implementer can make consistent choices where the spec is silent. The spec in [spec.md](spec.md) is authoritative where the two differ.

Working copies:

- Specification (Claude Doc): <https://claude.ai/artifact/HJVyyxpFYDF6WZxEupDqss> (exported to `docs/spec.md`)
- Architecture whiteboard: <https://claude.ai/artifact/Y5zZB7twQscWRf3wAx7BVd>

## The idea

"AWS CDK for pipelines": teams write pipelines in a general-purpose language and the tool transpiles them to specific engines. Three ideas carry over from CDK directly:

- **Construct levels.** L1 is a raw engine primitive, L2 an opinionated task, L3 a pattern (for example `LibraryPipeline`).
- **Aspects.** Visitors over the construct tree that add defaults (timeouts, owner labels, lineage) or check rules.
- **Escape hatches.** `addOverride` for engine fields with no typed API, so teams are never stuck. Overrides are recorded in the IR because they are where governance gets bypassed.

The project is a compiler: frontend (constructs in any jsii language) → IR → analysis and policy passes → backends (synthesisers).

## The hard part is semantics, not syntax

Engines model pipelines differently: GitHub Actions has jobs, `needs:` and expressions; Jenkins has stages and `parallel` blocks with no step outputs; Airflow thinks in schedules and backfills; Step Functions is a state machine. A lowest-common-denominator IR would be useless. Instead:

- Every IR node declares the **capabilities** it requires (`dag.arbitrary`, `outputs.job`, `approval.manual`, ...).
- Every synthesiser declares what it **supports** and what it can **degrade** (with a warning).
- Mismatches fail at compile time, never at run time.
- Engine-specific features live in **dialects** (borrowed from MLIR): a portable core dialect plus a namespaced dialect per engine (`github`, `jenkins`). A GitHub-dialect op sent to Jenkins fails the capability check.

## Governance

Governance is layered, and every layer works on the IR so one rule covers every engine and every language:

1. **Paved-road constructs** published by a platform team (soft, teams can drop to L1).
2. **Aspects** that mutate (inject tags, timeouts, lineage).
3. **Policy passes**: Cedar evaluated after synth and after escape-hatch overrides are applied.
4. **Deploy gate**: only signed, policy-passing output ships; hand edits are caught by the drift check.
5. **Runtime evidence**: normalised run events (CloudEvents fits) emitted by each backend, for audit.

Ownership model: the platform team owns constructs, aspects and policy packs; product teams own their pipelines; security owns rule severities and suppressions.

Data classification is part of the type system: outputs and secrets carry labels such as `pii` or `credential`, and "PII never reaches an unapproved sink" becomes a taint analysis over the DAG, not a pattern match over config.

### Why Cedar, and the split with the compiler

Cedar was chosen over OPA/Rego because it is schema-validated, analysable and readable by security teams. Cedar answers authorisation requests; it does not query graphs. So the compiler does the graph work (data flow, taint, reachability) and turns each result into a simple fact, and Cedar decides whether each fact is allowed: "may this job write to this sink, given that the data carries a PII label?" Policy annotations (`@id`, `@severity`, `@message`, `@fix`) drive lint output and suggested fixes.

## Comparison with commercial platforms (Harness and similar)

Themes those platforms are converging on, all of which pdk supports in its own way:

| Platform theme | pdk equivalent |
| --- | --- |
| Template libraries with pinned versions | L2/L3 constructs published as packages; lockfiles pin versions; deprecations warn at compile time |
| Policy as code (OPA) at save and run time | Cedar on the IR at synth time, plus gate steps emitted into the target engine for run-time checks |
| Pipelines stored in Git with versioning | Free: the pipeline is code; generated files are committed and diffed |
| DAG execution, dynamic pipelines | The IR is a DAG; runtime fan-out is a capability flag because engines differ |
| Dry run | `synth`, `diff` and a local executor that runs the IR with stubbed steps |
| AI agents and MCP | `pdk mcp`: the compiler's typed errors and policy results are the agent's feedback loop |

What makes an open-source pdk different:

1. **Engine-neutral.** It compiles to the engines an organisation already runs; no migration and no vendor lock-in.
2. **Semantic checks, not YAML checks.** A typed IR allows real static analysis (taint, guaranteed rollback paths), not just "does an approval step exist".
3. **No control plane.** Runs locally and in CI; suits regulated and air-gapped teams.
4. **An open IR spec** others can write frontends and backends for.
5. **Built for agents writing pipelines.**

Deliberately left to the engines: execution history, runners, rollback and UIs.

## Prior art

| Project | Relevance |
| --- | --- |
| AWS CDK, cdktf | Construct model, tokens, aspects, synth to an assembly, jsii multi-language |
| projen | Uses jsii; also writes GitHub workflow files from code |
| github-actions-cdk | jsii construct library for GitHub Actions workflows with Python bindings. Read its action wrappers and token handling before designing ours |
| Apache Beam | "Write once, run on many runners"; its capability matrix shows that runners never share semantics |
| Kubeflow Pipelines v2 | Python DSL compiled to a platform-neutral IR. Closest existing example of the architecture |
| Couler | Unified pipeline interface for Argo, Tekton and Airflow |
| Dagger | Pipelines as code for CI, but an engine rather than a transpiler |

Typed YAML generation alone is not the differentiator; the IR, Cedar governance, `fix`/`upgrade` and multi-engine lowering are.

## GitHub Actions synthesiser notes

- Typed action constructs are generated from `action.yml` by `pdk import`, which also pins the action to a commit SHA in `pdk.lock` (as CDK generates L1 constructs from the CloudFormation spec).
- Job outputs passed between jobs are tokens; the synthesiser writes `needs:` and the `${{ }}` expression.
- Values reaching a shell go through `env:` so no `run:` script ever contains `${{` (removes script injection by construction).
- `permissions:` are inferred per job from the steps used; workflow-level permissions are always `{}`.
- Outputs include workflows, composite actions and reusable workflows. An organisation's actions library built with pdk also gets generated typed wrappers, so consuming repos use internal actions as typed constructs.

## Jenkins synthesiser notes (phase 2)

| IR | Jenkins |
| --- | --- |
| Pipeline and jobs | Declarative `pipeline { stages { ... } }`, one `stage` per job, `agent { label ... }` |
| DAG | Levelled into stages with `parallel` blocks; warns when concurrency is lost; `exactDag` fails the capability check |
| Job outputs | No native step outputs: `stash`/`unstash`, or `env` set in a `script {}` block |
| Secrets | `withCredentials` / `credentials('id')`, mapped from logical names in `pdk.json` |
| Approvals | `input` step |
| Matrix, conditions | `matrix` directive, `when {}` |
| GitHub `permissions` | No equivalent: hard capability error |

Jenkins specifics:

- Not everything lives in the Jenkinsfile: triggers, folders and jobs need a Job DSL seed script or JCasC, which the manifest lists as a second artefact.
- Capabilities depend on the instance's installed plugins, so target config points at the instance's `plugins.txt`.
- Shared-library steps (`vars/*.groovy`) are the Jenkins equivalent of actions and get the same typed-wrapper treatment.
- Groovy is code, so tokens lower to `env`/`params` references with escaping, never string interpolation.

Example: the same pipeline lowers to `needs:`, a job output and an environment with reviewers on GitHub, and to the following on Jenkins:

```groovy
stage('build') { steps { script {
  env.BUILD_VERSION = sh(script: 'make build', returnStdout: true).trim()
}}}
stage('deploy') {
  input { message 'Deploy?'; submitter 'release' }
  steps { sh 'deploy "$BUILD_VERSION"' }
}
```

## Scaling synthesis

- Synthesisers are out-of-process plugins (the protoc model): IR in on stdin, files out on stdout, so third parties can write a GitLab or Tekton synthesiser in any language and release independently.
- A shared conformance suite (IR fixtures to golden outputs) tests every synthesiser and generates the capability matrix, so docs cannot drift from reality.
- Deterministic output, incremental synth (hash construct subtrees) and one IR per stack keep monorepos fast.

## IR format: JSON Schema versus protobuf

Protobuf was the first suggestion; JSON Schema was chosen after discussion (ADR 003). What matters is one source of truth that generates types, breaking-change detection, and readable artefacts. JSON Schema gives readable, diffable IR, richer validation and no toolchain for plugin authors; its weaknesses (awkward codegen, thin breaking-change tooling) are handled by a restricted schema subset (ADR 004) and a purpose-built compatibility checker (ADR 005). The owner has built a compiler-style JSON Schema validator before, which may be reusable or dogfooded here. The fallback, if codegen proves poor, is protobuf definitions serialised as proto3 JSON.

## Decisions made late in the discussion

- **Name.** "PDK" clashes with Puppet Development Kit and Extism. Libraries publish as `pipeline-dev-kit` (already owned on npm); the CLI binary stays `pdk`; the organisation is `pipeline-development-kit` (ADR 013).
- **JavaScript tooling.** Bun replaces pnpm and vitest; Node stays installed for jsii (ADR 012).
- **Repositories.** Split from a monorepo into one repository per released component under the `pipeline-development-kit` GitHub organisation, with `pdk-spec` as the shared contract; every repository name starts with `pdk-` (ADR 014).
- **First target.** GitHub Actions (CI/CD) first, Jenkins second, with data orchestration engines (Airflow, Step Functions, Argo) later as proof the core dialect is engine-neutral.
