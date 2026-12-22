# meta-overrides

`meta.overrides` records escape-hatch overrides (`addOverride`) so policies can see them. Each override has a non-empty JSON Pointer `path` relative to the node, with `~1` escaping `/` and `~0` escaping `~`, and an `AttrValue`. Overrides keep their authored order: they are applied in sequence, so order matters.

An empty `list` (`items: []`) and an empty `map` (`entries: []`) are values in their own right, unlike an optional field, which is absent when empty (ADR 016, ADR 017).
