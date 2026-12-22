# pdk-spec task runner. `just ci` runs exactly what CI runs, in the same order.
# CI installs tools first (`just bootstrap`); `ci` deliberately does not depend on it.

set shell := ["bash", "-euo", "pipefail", "-c"]

default:
    @just --list

# Install toolchains and pinned validators (Bun packages, and Python packages into .venv).
bootstrap:
    bun install --frozen-lockfile
    python3 -m venv .venv
    .venv/bin/python3 -m pip install --disable-pip-version-check --quiet --require-hashes -r requirements-dev.txt

# Run every unit, property and repository test.
test:
    .venv/bin/python3 -m unittest discover -s tests -t .
    .venv/bin/python3 -m unittest scripts/test_create_wp_issues.py

# Run everything, ignoring the affected-only filter (same as `test` here).
test-all: test

# Re-record snapshots. pdk-spec has none yet.
golden:
    @echo "golden: nothing to do in pdk-spec yet"

# Parity suite and act smoke tests live in other repositories.
e2e:
    @echo "e2e: nothing to do in pdk-spec yet"

# Mutation testing applies to the Rust crates in pdk-cli and pdk-synth-github.
mutants:
    @echo "mutants: nothing to do in pdk-spec yet"

# Markdown lint, JSON well-formedness, the schema-subset lint (ADR 004, ADR 017),
# canonical form of every conformance IR fixture (ADR 016), and the justfile
# check that `ci` runs every gate without ignoring errors (pins `test` from
# outside the suite `test` runs).
lint:
    node_modules/.bin/markdownlint-cli2
    .venv/bin/python3 scripts/check_json.py .
    .venv/bin/python3 scripts/lint_schema_subset.py schema
    .venv/bin/python3 scripts/canonical_json.py --check conformance/*/*/ir.json
    .venv/bin/python3 scripts/check_justfile.py

# Generated IR types live where they are used, not here.
codegen:
    @echo "codegen: nothing to generate in pdk-spec; Rust types are generated in pdk-cli (WP-04) and TypeScript types in pdk-constructs (WP-06) from the vendored schema"

# Build dist/pdk-spec-<version>.tar.gz and its .sha256 (ADR 015). Version has no leading v.
release-tarball $version:
    python3 scripts/release_tarball.py "$version"

# Exactly what CI runs, in the same order.
ci: lint test
