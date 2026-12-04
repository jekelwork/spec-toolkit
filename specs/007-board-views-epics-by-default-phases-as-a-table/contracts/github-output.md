# Contract: `bootstrap.py github` output for the board views

The views are a new area, `Views`, printed and applied after `Labels`, `Board`, `Ruleset` and `Actions`. Lines follow the existing `<Area>: <change>` form and are escaped like every other line.

## Preview on a fresh board

```text
Views: create view Epics (board, Epics by roadmap order)
Views: create view Phases (table, Phase issues grouped by parent Epic)
Views: delete GitHub's default view View 1
```

## The note

```text
Note: drag the Epics view to the first tab of the board so the board opens on it.
```

- Printed once, never counted as a change, never changing the exit code; `Epics` counts as first when it is the first tab once a planned delete of GitHub's default view is done.
- A second note names a view the apply created without a built-in field, for example `Note: the Phases view was created without "Parent issue" grouping; add it in the view's settings.` It is known only during the apply, so it is printed after `Applied N change(s).`, next to the drag note.
- When `Epics` exists and is not the first tab: in the notes block, in every mode (preview, `--apply`, `--check`).
- When the apply creates `Epics` behind another view by that rule (a view the apply does not delete, or `Phases` once GitHub's default view is deleted): after `Applied N change(s).` only (not in the preview, where `Epics` does not exist yet).
- `start`: both notes are left out of the `github_settings` preview, so the confirm digest does not depend on them, and printed after `Done: github_settings: …`, after a blank line, through the same session list as the manual board line.

## Exit codes and `check`

- `github --check`: exit 1 when a `Views:` line is planned (drift), as for any other area.
- `github --check --no-board`: reads no board and no views.
- `check` / `check --json`: the `github_settings` step counts the `Views:` lines in its "(N change(s))" title. No field is added and the format version does not change.

## A refused view call

`apply_plan`'s existing message names the area, and adds the `gh auth refresh -s project` hint for `Views` as it does for `Board`:

```text
Applied completely: Labels, Board, Ruleset, Actions; failed: Views: <GitHub's message> (a failed area may be partly applied; fix the cause and run the command again: it only changes what still differs)
```

`docs/bootstrap.md` gives the manual steps for creating the two views by hand.
