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
- `blast_radius.routes: route name '<name>' must be lowercase words joined by hyphens` (the name
  cut to 80 characters; like every message, it is printed escaped and on one line)
- `blast_radius.irreversible_failures[<i>].<field> ...` naming the entry and field, including:
  - `blast_radius.irreversible_failures[<i>].paths: "<pattern>" must not have an empty or "." segment, a trailing "/", a backslash, or leading or trailing whitespace`
    (a `./` that names the root in a citation is not used in `paths`: write `README.md`, not
    `./README.md`)
  - `blast_radius.irreversible_failures[<i>].outcome: "<outcome>" must not contain <, > or @`

## Warning

The plain validation mode prints, on stderr and without failing:

- `Warning: blast_radius.irreversible_failures[<i>].paths: "<pattern>" matches no tracked file.`

When the tracked files cannot be listed (not a Git checkout, `git` missing), the warning is skipped
and validation still passes.
