# Architecture decision records

Each file records one decision. To change a decision, add a new ADR that supersedes it; never edit an accepted one in place.

| ADR | Title |
| --- | --- |
| [001](001-rust-toolchain.md) | Rust for the CLI, analysis, policy and first-party synthesisers |
| [002](002-jsii-constructs.md) | TypeScript with jsii for constructs only |
| [003](003-json-schema-ir.md) | IR defined in JSON Schema 2020-12, serialised as canonical JSON |
| [004](004-schema-subset.md) | Codegen-friendly schema subset: tagged unions via a `kind` property, no `allOf` composition, no `if`/`then`, `additionalProperties: false` everywhere |
| [005](005-schema-compat-checker.md) | Schema compatibility enforced by a purpose-built checker, `pdk-schema-compat` |
| [006](006-out-of-process-synthesisers.md) | Synthesisers are separate executables speaking JSON over stdin/stdout (the protoc plugin model) |
| [007](007-cedar-only-policy.md) | Cedar is the only policy engine |
| [008](008-default-permit-forbid-rules.md) | Policies are default-permit with `forbid` rules |
| [009](009-commit-generated-files.md) | Generated engine files are committed to the repository, with a do-not-edit header and a drift check (`pdk synth --check`) |
| [010](010-deterministic-synth.md) | Construct and policy APIs are deterministic: no clocks, randomness or network during synth |
| [011](011-apache-2-licence.md) | Licence: Apache-2.0 |
| [012](012-bun.md) | Bun for JavaScript installs, workspaces, scripts and tests (`bun test`) |
| [013](013-package-naming.md) | Libraries publish as one jsii package, `pipeline-dev-kit` (owned on npm), with submodules `github`, `jenkins` and `patterns` |
| [014](014-polyrepo.md) | One repository per released component |
| [015](015-spec-lock-and-release-tarball.md) | Consumers pin `pdk-spec` releases in `spec.lock` and vendor them with `scripts/sync-spec.sh` (proposed) |
| [016](016-canonical-json.md) | Canonical IR serialisation is RFC 8785 (JCS) with set-valued arrays sorted (proposed) |
| [017](017-maps-as-keyed-entry-arrays.md) | Maps are keyed entry arrays (proposed) |
| [018](018-value-only-where-evaluated-at-run-time.md) | Value only where evaluated at run time (proposed) |

New ADRs use the next free number and the same template: Status, Date, Decision, Rejected alternative, Reason.
