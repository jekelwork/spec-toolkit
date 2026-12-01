# Contract: `[blast_radius]` in `project-context.toml`

Optional section. `parse_context` checks its structure; `blast_radius.py` and the
`project_context.py` command's plain validation mode also check the profile names against
`agents.toml` (rules in
[data-model.md](../data-model.md#configuration-blast_radius-in-project-contexttoml)).

## Example (`project-context.example.toml`, neutral values)

```toml
# Optional. Blast radius reports (scripts/blast_radius.py): which agent profile handles each kind
# of work, and the two or three outcomes nobody can undo and nobody notices by looking.
[blast_radius.routes]
docs = "default"
code = "implementation"

[[blast_radius.irreversible_failures]]
name = "data-loss"
outcome = "a migration deletes production records without a backup: every affected record is lost"
paths = ["migrations/**"]
```

## This repository (`project-context.toml`, not published)

```toml
[blast_radius.routes]
docs = "default"
code = "implementation"
github-write = "critical-review"

[[blast_radius.irreversible_failures]]
name = "protection-weakened"
outcome = "a real repository's rulesets, required checks, approvals or board are weakened without notice, so changes merge unreviewed"
paths = ["scripts/bootstrap_github.py", "scripts/project_board.py", "scripts/project_context.py"]

[[blast_radius.irreversible_failures]]
name = "leak-to-template"
outcome = "a published file names this repository, its maintainers or its issues, or carries a secret, and every new project copies it"
paths = ["scripts/export_toolkit.py", "scripts/toolkit-export.toml", "project-context.example.toml"]
```

## Validation messages

- `blast_radius.routes.<route>: profile "<name>" is not defined in agent-definitions/agents.toml`
- `blast_radius.routes: route names must be lowercase words joined by hyphens`
- `blast_radius.irreversible_failures[<i>].<field> ...` naming the entry and field.
