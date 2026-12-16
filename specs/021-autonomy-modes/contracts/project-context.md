# Contract: `[autonomy]` in `project-context.toml`

Optional section. Read only from the default branch (or the base commit for `can-merge`).

```toml
[autonomy]
# The most any person's agent may do here: "guarded" (default), "auto" or "yolo".
max_mode = "auto"
# yolo only: the highest blast radius level an agent may merge, "low" (default) or "normal".
max_level = "low"
```

| Key | Values | Default | Invalid value |
| --- | --- | --- | --- |
| `max_mode` | `guarded`, `auto`, `yolo` | `guarded` | counts as `guarded`; `project_context.py` check fails |
| `max_level` | `low`, `normal` | `low` | `can-merge` answers ask; the check fails |

Unknown keys in `[autonomy]` fail the `project_context.py` check. `project-context.example.toml`
gets the block above, commented out, with a pointer to `docs/autonomy-modes.md`. Bootstrap never
writes the section (FR-005).

This repository's `protection-weakened` failure gains the control paths of FR-022
([research.md R7](../research.md#r7-control-files-and-the-import-closure)).
