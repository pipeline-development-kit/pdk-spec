# step-dialect-attrs

A `dialect` step whose `attrs` use every `AttrValue` kind: `string`, `integer`, `boolean`, `list` (including an empty list), `map` and `value` (a token, here a secret).

`attrs` and the `map` entries are keyed sets, sorted by name in canonical form. List items keep their order. There are no floats and no nulls (ADR 017).
