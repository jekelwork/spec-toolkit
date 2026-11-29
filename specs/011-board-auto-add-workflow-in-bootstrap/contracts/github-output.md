# Contract: `bootstrap.py github` output for the board workflow

`bootstrap.py github` (preview, `--apply`, `--check`) reads the board's workflows once
(research D6) and prints the lines below for "Auto-add to project". They never change the exit
code: `--check` exits 1 only when the plan has changes or warnings (`return 1 if plan.lines or
plan.warnings`: labels, board, ruleset, fork-PR approval, or a ruleset warning), so a board
workflow that is off is not drift.

## Lines

Every line starts with `Board workflow "Auto-add to project":`, never with `Manual step`, so that
`bootstrap.py start` can filter them out of its confirmed preview (research D6).

| State                  | Line printed                                                                                                                                                                                                                                                                                  |
| ---------------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| on                     | `Board workflow "Auto-add to project": on (its repository and filter are not checked)`                                                                                                                                                                                                        |
| read error             | `Board workflow "Auto-add to project": could not be read`                                                                                                                                                                                                                                     |
| off                    | `Board workflow "Auto-add to project": off. To do: in <board url> open Workflows, edit the existing "Auto-add to project" workflow (do not create another), choose this repository and set the filter "is:issue is:open" (not "label:bug", not pull requests); existing issues are added only when they are next updated.` |
| not listed             | `Board workflow "Auto-add to project": not found in the board's list. To do: in <board url> open Workflows, check it, and edit or enable the existing "Auto-add to project" workflow (do not create another) with this repository and the filter "is:issue is:open" (not "label:bug", not pull requests); existing issues are added only when they are next updated.` |

`<board url>` is the board URL the command already prints in its first line.

The existing manual line for "Pull request linked to issue" stays unconditional on purpose: the
Status the workflow sets cannot be read, so the line is printed whatever the workflow's state,
and its wording does not change (spec FR-017).

## Placement, per mode

The new line is printed once, after the existing blank line that follows the area, warning and
note lines, and before the credential lines, in every mode (it does not depend on a Status option
that exists only after the apply). The existing manual line keeps its own place.

| Mode                             | Order after the area, warning and note lines                                                                                                  |
| -------------------------------- | --------------------------------------------------------------------------------------------------------------------------------------------- |
| `--check`                        | blank, existing manual line, new line, credential lines; exit 0 or 1 as above                                                                 |
| preview, no changes              | blank, existing manual line, new line, credential lines                                                                                       |
| preview, with changes            | blank, new line, credential lines, then the "Preview only" hint (no existing manual line, as today)                                           |
| `--apply`                        | blank, new line, credential lines, then `Applied N change(s).` (when there are changes), blank, and the existing manual line last (as today) |

Each mode has a test that asserts the order and that the new line appears exactly once.

## `bootstrap.py start`

`GitHubSettingsAction.preview` drops lines that start with `Manual step`, `Board credential:` or
`Board workflow`, so its preview and the confirm digest do not depend on the workflow's state: a
change made between the preview and the confirm cannot cause a digest mismatch (exit 4). After
the apply, `after_done` prints the new line when it is a to-do (off or not listed), after the
existing manual line and before the credential note, each after a blank line. A test shows the
preview and the digest are equal with the workflow on, off and not listed.

## Escaping

Every line goes through the same escaping as the other lines of the command (they hold the board
URL, which GitHub controls). No line contains a secret.

## Errors

A failed read prints the "could not be read" line and the command continues; it never raises and
never exits 2 because of this read.
