# meta-overrides

`meta.overrides` records escape-hatch overrides (`addOverride`) so policies can see them. Each override has a JSON Pointer `path` relative to the node (the empty pointer means the node itself) and an `AttrValue`. Overrides keep their authored order: they are applied in sequence, so order matters.
