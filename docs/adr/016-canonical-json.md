# ADR 016: Canonical IR serialisation is RFC 8785 (JCS) with set-valued arrays sorted

- Status: Proposed
- Date: 2026-12-22

## Decision

The canonical serialisation of an IR document (`pdk.out/ir.json` and every conformance `ir.json`) is defined as follows:

1. **Sort sets.** Every array the IR schema marks as a set is sorted before serialising:
   - arrays of strings annotated `x-pdk-set` (`"x-pdk-set": true`, always together with `uniqueItems: true`), such as `needs`, `meta.labels`, `dialects`, step `outputs` and trigger `branches`, `paths` and `patterns`, are sorted by UTF-16 code units;
   - arrays of objects annotated `x-pdk-set-key` (`"x-pdk-set-key": "<prop>"`, keyed sets, ADR 017), such as `env`, `inputs`, `matrix`, `attrs`, job `outputs`, stack `secrets` and `params`, are sorted by the string value of `<prop>`, again by UTF-16 code units.

   Every other array keeps its authored order (for example `jobs`, `steps`, `triggers`, `concat` parts, matrix axis `values`, list attributes, `meta.sinks` and `meta.overrides`).
2. **Serialise with RFC 8785**, the JSON Canonicalization Scheme: object keys sorted by UTF-16 code units, no insignificant whitespace, ECMAScript number formatting and minimal string escaping.
3. **Encode as UTF-8, with no trailing newline** and no byte order mark.

**Absent means empty.** An optional array or object is either absent or non-empty: the schema gives every optional array `minItems: 1`, so `"needs": []` is invalid and a job without dependencies omits `needs`. Each IR value then has exactly one canonical text, which lets pdk-ir (in pdk-cli, WP-04) map optional collections to empty-by-default fields and still round-trip every fixture byte for byte.

Integers must lie within +-(2^53 - 1), the range every JSON implementation the IR crosses represents exactly; the canonicaliser rejects any other integer rather than rounding it.

**Consequences.** pdk-ir (WP-04) owns three related behaviours the schema cannot express. It serialises with this canonical form and round-trips every fixture byte for byte. It enforces unique keys in keyed sets (ADR 017). And it decides how a reader for one minor version treats a document from a newer minor version of the same major version (for example a 1.0 reader meeting fields added in 1.1): canonical form says nothing about unknown fields, so that policy belongs to pdk-ir, not to this ADR.

The reference implementation is `scripts/canonical_json.py` (`--check` and `--write`), which finds sets by walking the schema. A test asserts every `conformance/**/ir.json` is already canonical. Seeded property tests check that canonicalisation is idempotent and that reordering object keys or set elements does not change the output.

## Rejected alternative

An ad-hoc "sorted keys, compact" rule (for example `json.dumps(sort_keys=True, separators=(",", ":"))` in one language and `serde_json` in another), with sets left in whatever order the author produced.

## Reason

The IR must be byte-identical across authoring languages and round-trip byte for byte through pdk-ir. "Sorted keys, compact" leaves number formatting, string escaping and key ordering for non-ASCII keys to each JSON library, and those differ between Python, Rust, TypeScript, Java and Go. RFC 8785 pins all three and has implementations in every target language. Sorting sets from a schema annotation, rather than from a hard-coded list of field names, keeps the rule in one place as the schema grows. Requiring absent-or-non-empty removes the last source of two texts for one value.
