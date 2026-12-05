# Quickstart: validating Board views: Epics by default, Phases as a table

## Automated (every Phase)

```sh
python3 -m unittest discover -s scripts -p 'test_*.py'
python3 scripts/check_roadmap.py
python3 scripts/agent_setup.py check
```

## Phase 1 walkthroughs (titles)

| # | Starting state | Input | Expected |
| --- | --- | --- | --- |
| W1 | A scratch repository with a planned entry `001` and no `tasks.md` | `python3 scripts/sync-roadmap-issues.py --id 001` (dry run) | `create … 001 · Phase 1: Kickoff — <Epic name>` |
| W2 | W1 applied, then `specs/001-…/tasks.md` with two Phases | `python3 scripts/sync-task-issues.py --feature specs/001-…` (dry run, then `--apply`) | Phase 1 retitled to `001 · Phase 1: <name>` with `: title → …` on its dry-run line; Phase 2 created as `001 · Phase 2: <name>` |
| W3 | W2 applied | Create a branch with GitHub's "Create branch" on the Phase 2 issue, push, open a draft PR | "Validate branch and link issue" passes; the status sync moves the Phase to In review |
| W4 | This repository after the Phase 1 merge | The next Phase sync of an open feature | Its open Phase issues are retitled; closed ones are not |

## Phase 2 walkthroughs (views), on a scratch board

| # | Starting state | Input | Expected |
| --- | --- | --- | --- |
| W5 | A new board (`gh project create`) linked in `project-context.toml` | `python3 scripts/bootstrap.py github` | Three `Views:` lines (create Epics, create Phases, delete GitHub's default view); nothing changed |
| W6 | W5 | `python3 scripts/bootstrap.py github --apply` | Board opens on `Epics` (columns by Status, Epics in roadmap order); `Phases` is grouped by parent Epic |
| W7 | W6 | `python3 scripts/bootstrap.py github --check` | Exit 0, no `Views:` line, no note |
| W8 | A board with one view of its own named `Mine` | `python3 scripts/bootstrap.py github`, then `--apply` | Preview: two create lines, no note; apply: `Epics` and `Phases` created, `Mine` untouched, the note once after `Applied N change(s).` |
| W9 | W8 after dragging `Epics` first | `python3 scripts/bootstrap.py github --check` | Exit 0, no note (the tab position is not read; the note is never printed for an existing `Epics`) |
| W10 | A board with a `Phases` board view of its own | `python3 scripts/bootstrap.py github` | No line for `Phases`; only `Epics` is created if missing |
| W11 | W5 | `python3 scripts/bootstrap.py check --json` | `github_settings` is `todo` and counts the view changes; no new field |
| W12 | A bootstrap in the coding agent on a board like W8 | Follow the guide | `start` prints the drag note after `Done: github_settings: …`; the guide passes it on once and carries on (the missing-field note is covered by unit tests; it is hard to trigger on a live board) |
| W13 | An organization-owned board, if one is available | W5 and W6 | Same results through the organization path; otherwise record that the organization path is untested |
| W14 | A new board with a `Phases` view added by hand, so its tabs are GitHub's default view, `Phases` | `python3 scripts/bootstrap.py github`, then `--apply` | Preview: create Epics and delete GitHub's default view, no note; apply: tabs `Phases, Epics`, the drag note once after `Applied N change(s).` |

Record the results of W1–W4 in the Phase 1 pull request and W5–W14 in the Phase 2 pull request.
