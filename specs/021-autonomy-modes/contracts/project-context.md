# Contract: `[autonomy]` in `project-context.toml`

Optional section. Read only from the default branch as last fetched; `can-merge` fetches it
first.

```toml
[autonomy]
# The most any person's agent may do here: "guarded" (default), "auto" or "yolo".
max_mode = "auto"
# yolo only: the highest blast radius level an agent may merge, "low" (default) or "normal".
max_level = "low"
# Ask before an agent posts a comment or review in the person's name: true (default) or false.
# Turn it off when your agents post from a bot account.
ask_before_posting = true
```

| Key | Values | Default | Invalid value |
| --- | --- | --- | --- |
| `max_mode` | `guarded`, `auto`, `yolo` | `guarded` | counts as `guarded`; `project_context.py` check fails |
| `max_level` | `low`, `normal` | `low` | `can-merge` answers ask; the check fails |
| `ask_before_posting` | `true`, `false` (no quotes) | `true` | counts as `true`; the check fails |

Unknown keys in `[autonomy]` fail the `project_context.py` check. `project-context.example.toml`
gets the block above, commented out, with a pointer to `docs/autonomy-modes.md`. Bootstrap never
writes the section (FR-005).

This repository's `protection-weakened` failure gains only `scripts/autonomy.py`, the hook modules,
`scripts/autonomy_merge.py`, the modules they import and the generated hook files
([research.md R7](../research.md#r7-control-files-and-the-import-closure)).
