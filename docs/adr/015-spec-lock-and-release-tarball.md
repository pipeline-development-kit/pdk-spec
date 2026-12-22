# ADR 015: Consumers pin `pdk-spec` releases in `spec.lock` and vendor them with `scripts/sync-spec.sh`

- Status: Proposed
- Date: 2026-12-22

## Decision

Every repository that consumes the shared schemas or conformance fixtures pins one `pdk-spec` release and vendors it. `pdk-spec` itself does not consume its own releases and has neither a `spec.lock` nor a `sync-spec` recipe.

**Lock file.** `spec.lock` sits at the consuming repository's root and is JSON of the form `{"version": "<semver>", "sha256": "<hex>"}`, where `version` is a `pdk-spec` release version without the leading `v` and `sha256` is the lowercase hex SHA-256 of that release's tarball. While a repository is unpinned, both values are null: `{"version": null, "sha256": null}`. A lock with exactly one of `version` and `sha256` set is half-pinned and is an error.

**Release format.** A `pdk-spec` release is a git tag `v<version>` with two GitHub release assets:

- `pdk-spec-<version>.tar.gz`, a gzipped tar archive containing `schema/` and `conformance/` at the archive root, with no top-level directory;
- `pdk-spec-<version>.tar.gz.sha256`, the SHA-256 checksum of the tarball.

**Sync script.** Each consumer carries an identical POSIX shell script, `scripts/sync-spec.sh`, invoked by `just sync-spec`. It behaves as follows:

- **Unpinned lock** (both values null): prints `spec.lock is unpinned; nothing to sync` and exits 0.
- **Pinned lock:** obtains the tarball from the path in `$PDK_SPEC_TARBALL` if that variable is set (this is how tests run, with no network), and otherwise downloads the `pdk-spec-<version>.tar.gz` release asset for tag `v<version>`. It verifies the tarball's SHA-256 against `spec.lock`, then replaces `vendor/spec/` with the archive contents.
- **SHA-256 mismatch:** the script exits non-zero and leaves `vendor/spec/` untouched.
- **Half-pinned lock** (exactly one of the two values set): the script exits non-zero and leaves `vendor/spec/` untouched.
- **Missing tarball** (`$PDK_SPEC_TARBALL` names a file that does not exist, or the download fails): the script exits non-zero and leaves `vendor/spec/` untouched.

`vendor/spec/` is committed, so builds and tests never need the network; `just sync-spec` is only run when the pin changes.

## Rejected alternative

A git submodule pointing at `pdk-spec`, or publishing the schemas and fixtures to a package registry (npm, crates.io) and depending on them there.

## Reason

A checksummed tarball pinned in a one-line JSON lock is language-neutral, so the Rust, TypeScript, Cedar and composite-action repositories all consume it the same way with a small shell script and no extra toolchain. Committing `vendor/spec/` keeps tests offline and makes every contract change a reviewable diff. Submodules add clone-time friction and pin to commits rather than released versions; a registry would tie the contract to one language ecosystem and add a publishing step to every spec release.
