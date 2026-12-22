# ADR 017: Maps are keyed entry arrays

- Status: Proposed
- Date: 2026-12-22

## Decision

This ADR applies ADR 004 to maps; it does not change ADR 004. Every object schema in pdk's JSON Schemas has `additionalProperties: false`, so no schema has free-form keys. Data that is naturally a map is written as a **keyed entry array**:

- `env` (on jobs and steps) and `inputs` (on `use` steps) are arrays of `{name, value}` where `value` is a `Value`;
- `matrix` (on jobs) is an array of `{key, values}` where `values` is a non-empty array of strings in authored order;
- `attrs` (on dialect triggers and dialect steps) is an array of `{name, value}` where `value` is an `AttrValue`;
- job `outputs`, stack `secrets` and stack `params` are arrays of objects keyed by `name`.

Each such array is a **keyed set**. The schema marks it with `x-pdk-set-key: "<prop>"` naming the key property, which must be a required string on the item schema (the subset lint checks this). Keys within one array must be unique, and canonical form (ADR 016) sorts the entries by key. JSON Schema cannot express key uniqueness, so the reference validator (`scripts/ir_validate.py`) checks it after schema validation and reports a duplicate as `x-pdk-set-key` at the array's JSON Pointer. pdk-ir enforces the same rule when it loads IR.

Dialect attributes, which the core treats as opaque, are typed by `AttrValue`, a union tagged by `kind`:

- `string {value}`
- `integer {value}` (within the range a double represents exactly)
- `boolean {value}`
- `list {items: [AttrValue]}`
- `map {entries: [{name, value: AttrValue}]}`, itself a keyed set
- `value {value: Value}`, so tokens can appear in attributes

There are no floats and no nulls. `meta.overrides` uses `AttrValue` for override values too.

A `list` attribute's `items` and a `map` attribute's `entries` may be empty: an empty list or map is a value in its own right, so these required arrays carry no `minItems`. This differs from "absent means empty" (ADR 016), which applies to optional fields: an optional `env`, `inputs` or `attrs` is absent when there is nothing to say, never an empty array.

Unions tagged by `kind` (`Trigger`, `Step`, `Value`, `AttrValue`, `Sink`) are written as `oneOf` over inline object branches, never `$ref`s, so typify emits internally tagged enums; the subset lint enforces this (rule `oneOf-inline`).

The subset lint rejects typed maps (`additionalProperties: {$ref}` or any other schema), open objects (`additionalProperties: true` or missing) and any `x-` extension other than `x-pdk-set` and `x-pdk-set-key`.

## Rejected alternative

Typed maps via `additionalProperties: {$ref}` (with `propertyNames` for key patterns), plus an `x-pdk-opaque` escape hatch for dialect attributes. This would need ADR 004 amended, which needs the project owner's sign-off.

## Reason

ADR 004 says `additionalProperties: false` everywhere, and keyed entry arrays comply without an exception. They also give generated Rust and TypeScript a single shape (a vector of structs) with a deterministic order. Typed maps would generate `HashMap`s, whose iteration order is unspecified, and would leave canonical order to the serialiser alone. Typing attributes with `AttrValue` rather than leaving them opaque keeps floats and nulls, the two values most likely to serialise differently across languages, out of the IR, and lets tokens inside dialect attributes survive as `Value`s.
