# Contract: `check --json` changes (format version 2)

Additions to the report documented in `docs/bootstrap.md` ("Machine-readable status"). The
`format_version` stays `2`: no field is removed, no meaning changes, no `state`, `actor` or
`result` value and no step is added ([research D7](../research.md#d7-check---json-with-the-board-off)).

## New top-level field

| Field   | Meaning                                                                                     |
| ------- | ------------------------------------------------------------------------------------------- |
| `board` | `true` when `project-context.toml` has a `[github_project]` section, `false` when it has none. `null` when `project-context.toml` is missing or invalid. |

## Board steps with the board off

```json
{
  "id": "board_credential",
  "title": "No board: no board credential needed",
  "state": "done",
  "blocking": false,
  "actor": "user",
  "needs_decision": false,
  "needs_confirmation": false,
  "performable": false,
  "action": null,
  "details": { "board": false }
}
```

`board_workflows` is the same (its `actor` stays `user_web`) with the title `No board: no board workflows to set` and
`details` `{"board": false, "workflows": {…all null}, "not_listed": []}`. With the board on, both
steps are as before and carry `details.board: true`.

## `github_settings` with the board off

Its title lists only what is checked: `GitHub settings match (labels, ruleset, fork approval)`,
or the existing to-do wording without "board" and "views". The board calls are not made.

## Callers

A caller written for version 2 keeps working: it sees `done` steps. The `bootstrap-guide` skill
reads `board` and, when it is `false`, never mentions the board steps, the board credential or the
owner question.
