# pdk-spec task runner. `just ci` runs exactly what CI runs, in the same order.
# CI installs tools first (`just bootstrap`); `ci` deliberately does not depend on it.

set shell := ["bash", "-euo", "pipefail", "-c"]

default:
    @just --list

# Install toolchains and pinned validators.
bootstrap:
    bun install --frozen-lockfile

# Run every unit, property and repository test.
test:
    python3 -m unittest discover -s tests -t .
    python3 -m unittest scripts/test_create_wp_issues.py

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

# Markdown lint and JSON well-formedness (schema-subset lint arrives with WP03).
lint:
    node_modules/.bin/markdownlint-cli2
    python3 scripts/check_json.py .

# Exactly what CI runs, in the same order.
ci: lint test
