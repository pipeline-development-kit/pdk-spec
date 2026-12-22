# Orchestrating the implementation

How to run pdk's implementation with Claude Code sessions: who does what, in which order, how many at once, and the exact prompts to use. The spec's work-package (WP) table is the plan; this document is how to execute it.

## The shape

| Role | Who | Does |
| --- | --- | --- |
| Orchestrator | You | Picks the next WPs from the issue board, starts sessions, decides `needs-decision` issues, merges, runs milestone gates. |
| Implementer | One Claude Code session per WP, in the repo that owns it | Tests first, then code, then a PR that closes the WP issue. Never merges. |
| Reviewer | A fresh Claude Code session per PR | Reviews the PR against the spec and the definition of done, with no memory of writing it. |
| Gatekeeper | A fresh session at the end of each milestone | Checks the milestone's exit gate across all repositories and reports. |

Three rules make this work:

1. **One WP, one session, one PR.** A session that finishes early stops; it does not start the next WP.
2. **The writer never grades its own work.** Every PR gets a separate reviewer session before you merge.
3. **Contract changes go through `pdk-spec` first.** An implementer that needs a schema, protocol or policy-schema change stops and opens a `needs-decision` issue in `pdk-spec`.

## One-time setup

1. Create the repositories: `./push-pdk-repos.sh` (sets descriptions and topics too).
2. Create the WP issues from the spec: in `pdk-spec`, run `python3 scripts/create_wp_issues.py --dry-run`, then without `--dry-run`. This makes 37 issues (WP01 appears in all seven repositories; WP05, WP11 and WP22 are split across two).
3. Create an organisation-level GitHub Project, add all `work-package` issues, and group by `milestone:*` label. Add a Status field: Ready, In progress, In review, Done, Blocked.
4. Protect `main` in every repository: require a pull request, one approval, and the `ci` status check once WP01 lands. No direct pushes, including by agents.
5. Give each Claude Code session both the target repository and a read-only checkout of `pdk-spec`, so the spec, ADRs and fixtures are on disk. If you use a multi-repo worktree tool (such as grove), make a workspace per WP containing `pdk-spec` plus the target repository.

## Waves

Run at most **four implementer sessions at once**. More than that and review becomes the bottleneck, and cross-repository mistakes compound. Within a wave, the lanes are independent; inside a lane, run WPs in order.

### Wave 0: foundations (M0)

| Lane | Repository | WPs in order |
| --- | --- | --- |
| A | `pdk-spec` | 01 → 03 → 05 (spec side) |
| B | `pdk-cli` | 01 → 02 → 08, then 04 and 05 once `pdk-spec` v0.1.0 is tagged |
| C | the other five repositories | 01 in each (small; one session per repository, run them back to back) |

Note for WP03: the schemas and subset lint land in `pdk-spec`; the generated Rust types land in `pdk-cli` with WP04 and the generated TypeScript types in `pdk-constructs` with WP06.

**Gate M0:** `pdk-spec` tagged `v0.1.0` with schemas and the first conformance cases; `pdk-cli` round-trips every fixture; `just ci` green everywhere.

### Wave 1: walking skeleton (M1)

| Lane | Repository | WPs in order |
| --- | --- | --- |
| A | `pdk-cli` | 07 (plugin protocol), then tag `pdk-cli` v0.1.0 so `pdk-synth-github` can depend on `pdk-plugin`, `pdk-yaml` and `pdk-testkit` |
| B | `pdk-constructs` | 06 |
| C | `pdk-synth-github` | 09, after lane A's tag |
| then | `pdk-cli` | 10, after 06 and 09 |

**Gate M1:** `examples/typescript/hello` synthesises a workflow that passes actionlint and runs green under act. This is the most important gate: review it yourself, end to end, before starting wave 2.

### Wave 2: GitHub completeness, analysis and policy (M2, M3)

| Lane | Repository | WPs in order |
| --- | --- | --- |
| A | `pdk-cli` | 11 (analysis) → 16 → 17 → 19 |
| B | `pdk-constructs` | 11 (tokens) → 20 (multi-language and parity) |
| C | `pdk-synth-github` | 12 → 13 → 14 → 15 (12 needs lane A's WP11 merged) |
| D | `pdk-policy-packs` | 18, once WP17 is merged |

**Gates M2 and M3:** 40 or more GitHub conformance cases green; four policy packs with positive and negative tests; `pdk check` emits valid SARIF. Gate M4 (parity across TypeScript, Python, Java and Go) closes lane B.

### Wave 3: developer experience, distribution, agents (M5 to M7)

| Lane | Repository | WPs in order |
| --- | --- | --- |
| A | `pdk-cli` | 21 → 23, then 22 (diff) and 27 (MCP) |
| B | `pdk-constructs` | 25 (standard pipelines) |
| C | `pdk-action` | 24, then move every repository's CI onto pdk |
| D | `pdk-templates`, `pdk-spec` | 22 (templates) → 26 (release and end-to-end); 28 (docs site) |

**Gate 1.0:** every repository's CI is synthesised by pdk; `LibraryPipeline` publishes to test registries nightly; signed releases of every component.

### Phase 2

Create `pdk-synth-jenkins`, run `create_wp_issues.py --phase2`, then WP29 and WP30.

## Prompts

Paste these into Claude Code, filling in the placeholders. They assume the repository's `CLAUDE.md` (which imports `AGENTS.md`) is loaded automatically.

### Implementer

```text
You are implementing WP-<nn> in the <repo> repository: <issue URL>.

Before writing code:
- Read AGENTS.md, the WP issue, the WP row in ../pdk-spec/docs/spec.md and the
  spec sections listed in this repo's README, plus any ADRs they reference.
- List the acceptance tests you will write, one per "Done when" item, and the
  conformance cases or snapshots that pin the behaviour. Show me the list.

Then:
1. Create branch wp-<nn>-<short-slug>.
2. Write the acceptance tests and fixtures. Run them and confirm they fail for
   the right reason. Commit with "test(WP-<nn>): ...".
3. Implement in small steps, running `just test` after each. Add property tests
   for any new invariant.
4. Run `just ci`. Open a PR titled "WP-<nn>: <deliverable>" that closes the
   issue, with the definition-of-done checklist filled in and every snapshot
   change explained.

Stop and tell me instead of guessing if:
- the work needs a change to a schema, the plugin protocol or a Cedar schema
  (open a needs-decision issue in pdk-spec and link it), or
- a dependency WP is not merged, or the spec contradicts itself.
Do not merge, do not start another WP, do not weaken or skip tests.
```

### Reviewer (fresh session)

```text
Review PR <PR URL> in <repo>, which implements WP-<nn>. You did not write it.

Check, and cite file and line for each finding:
1. Commit order: acceptance tests were committed before the implementation and
   failed at that commit.
2. Coverage of intent: every "Done when" item in the WP row and every relevant
   acceptance checkbox in the spec section has a test that would fail if the
   behaviour broke. List any that are missing.
3. No weakened, skipped or deleted tests; no hand-edited golden files; every
   snapshot change is explained and correct.
4. Determinism (ADR 010) and no network in tests.
5. Code matches the spec and ADRs; flag anything the spec does not ask for.
6. Run `just ci` yourself and report the result.

Then approve, or request changes with a numbered list. Be strict: a missing
test is a blocking finding.
```

### Milestone gatekeeper (fresh session)

```text
Check the exit gate for milestone <M> of pdk. Clone every repository in the
pipeline-development-kit organisation at main. Read the "Milestones and exit
gates" list in pdk-spec/docs/spec.md. For each gate criterion, run the
commands that prove it and record pass or fail with evidence (command, output
excerpt). Also check that every WP issue for this milestone is closed by a
merged PR. Report a table of criteria, then anything blocking the next wave.
Change nothing.
```

### Contract change in pdk-spec

```text
Issue <URL> asks for a change to <schema / protocol / Cedar schema>.
In pdk-spec: write an ADR proposal in docs/adr/ (next free number), make the
schema change, add or update conformance cases that show the new behaviour,
and run the compatibility checker. If the change is breaking, bump the major
version and say so in the ADR. Open a PR; do not tag a release.
```

After you merge a contract change, tag a `pdk-spec` release, then have each affected repository bump `spec.lock` in its own small PR (`just sync-spec`) before the WP that needed the change continues.

## Running the loop day to day

1. Pick up to four Ready issues from different lanes; move them to In progress.
2. Start an implementer session per issue. Review its proposed test list before it writes code; this is the cheapest point to correct course.
3. When a PR opens, move the issue to In review and start a reviewer session.
4. Send reviewer findings back to the implementer session (or a new one) to fix.
5. Merge when the reviewer approves and CI is green. Move dependants to Ready.
6. At the end of each wave, run the gatekeeper before starting the next wave.

## What to watch for

| Signal | Why it matters | Response |
| --- | --- | --- |
| Large snapshot diffs in a PR | Output changed more than the WP should cause | Ask for the cause of each change before merging |
| Tests edited in the same commit as the code they test | Tests may have been bent to fit the code | Ask for the original failing test commit |
| A session asking to edit `vendor/spec/` | Contract drift | Redirect to a `pdk-spec` contract change |
| Repeated `needs-decision` issues on the same topic | The spec is underspecified there | Fix the spec section, not just the issue |
| Wave 2 lanes waiting on each other | Hidden dependency | Add it to the WP table and the issue |

Keep `docs/spec.md` in `pdk-spec` as the single source of truth. When a decision changes the plan, change the spec in a PR first, then let the issues follow.
