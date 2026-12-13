# Data model: Board optional, status labels by default

## Status label

One of five repository labels (FR-001; names, colors and descriptions in
[research D9](research.md#d9-label-names-colors-descriptions)):
`status: backlog`, `status: planned`, `status: in progress`, `status: in review`, `status: done`.

- Matched by name ignoring case, as GitHub matches label names: `Status: Done` is `status: done`
  (FR-003). `status: needs-info` is not a status label and is never touched.
- Only on Epic and Phase issues as `roadmap_role` identifies them (roadmap marker plus the Epic or
  Story label); a `Story` issue without a Phase marker is not a Phase for labels. Planning issues
  and every other issue never get one, and an existing one on them is left alone (FR-005, FR-023).
- A view, never an input: no script, gate, hook or skill decides from it (FR-020).

### Derived label of a Phase

First match wins. Signals are the ones `sync-project-status.py` already reads.

| Phase issue                                              | Label                 |
| -------------------------------------------------------- | --------------------- |
| Retired (`is_retired`: closed as not planned, not paused) | none (all removed)   |
| Closed as not planned, not retired (paused)              | `status: backlog`     |
| Closed (completed)                                       | `status: done`        |
| Open, a trusted open pull request closes it or its Phase branch has one | `status: in review` |
| Open, its Phase branch exists                            | `status: in progress` |
| Open, otherwise                                          | `status: planned`     |

### Derived label of an Epic

| Epic issue                                                        | Label                 |
| ----------------------------------------------------------------- | --------------------- |
| Closed as not planned                                             | `status: backlog`     |
| Closed (completed)                                                | `status: done`        |
| Open, a child (spec-plan issue or Phase) has a trusted open PR    | `status: in review`   |
| Open, a child has a branch or is closed as completed              | `status: in progress` |
| Open, otherwise, with the `needs-info` label                      | `status: backlog`     |
| Open, otherwise                                                   | `status: planned`     |

With the board on, the board Status follows the same table; the board no longer leaves an open
Epic without work as it is ([research D3](research.md#d3-one-derivation-two-outputs)).

### First label

A new Epic, a new provisional Phase 1 and every new Phase are created with `status: planned`; a
new Epic of a `needs-info` entry with `status: backlog` (FR-004).

### Reconcile

For one issue: `add = {derived} - current`, `remove = (current ∩ five names) - {derived}`. Nothing
is written when both are empty (FR-006). Each change prints `#N: add status: X` or
`#N: remove status: Y` (`[dry-run] ` first in a dry run), with the issue number and label only,
never the issue's body or title.

## Board setting

| `project-context.toml`              | Board | Board steps in `check`     | Board calls in the syncs |
| ----------------------------------- | ----- | -------------------------- | ------------------------ |
| no `[github_project]` section       | off   | `done` ("No board: …")     | none                     |
| `[github_project]` with owner, number | on  | as before this feature      | when a credential is set |

`[github_project]`, when present, still needs both `owner` and `number`, validated as today.

## `check --json` (format version 2)

Additions and changes only; [contracts/check-json-changes.md](contracts/check-json-changes.md) has
the fields.

| Field                                   | Board on            | Board off                                   |
| --------------------------------------- | ------------------- | ------------------------------------------- |
| `board` (new, top level)                | `true`              | `false` (`null` when the context is missing or invalid) |
| `board_credential` state, title         | as today            | `done`, `No board: no board credential needed` |
| `board_workflows` state, title          | as today            | `done`, `No board: no board workflows to set`  |
| `details.board` of both steps (new)     | `true`              | `false`                                     |
| `github_settings` scope                 | labels, board, views, ruleset, fork approval | labels, ruleset, fork approval |
| `first_sync` dry run                    | as today            | always `--skip-project`                     |

## `roadmap_status.py` row

| Key (JSON)     | Column         | Value                                                         |
| -------------- | -------------- | ------------------------------------------------------------- |
| `status_label` | `Status label` | The status label's name (`status: planned`), `-` with none, names joined by `, ` with several |

Replaces `board_status` / `Board Status`. Completion columns (`Epic state`, `Open blockers`) and
`--id NNN --json` evaluation do not change.
