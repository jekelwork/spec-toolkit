# Data Model: Board views: Epics by default, Phases as a table

## Phase issue title

| Case | Title |
| --- | --- |
| Provisional Phase 1, roadmap entry `<ID>` | `<ID> · Phase 1: Kickoff — <Epic name>` |
| Phase from `tasks.md`, feature directory `specs/<ID>-<slug>` | `<ID> · Phase <N>: <Phase name>` |
| Phase from `tasks.md`, feature directory without a three-digit prefix | `Phase <N>: <Phase name>` |

Rules:

- `<ID>` is exactly the three-digit directory prefix (`roadmap_id_for_path`).
- Open Phase issues are retitled by the next applying sync; closed ones keep their title, except a provisional Phase 1 closed as completed whose title contains `Phase 1: Kickoff`, which may be retitled when `tasks.md` first appears (as today).
- A title matches branch Phase `N` when it contains `Phase N:` (unchanged rule, both forms).

## Board view (toolkit-managed)

| Name | Layout | Filter | Columns / grouping | Sort | Visible fields |
| --- | --- | --- | --- | --- | --- |
| `Epics` | board | `label:Epic` | columns by `Status` | `Roadmap order` ascending | Title, Assignees, Sub-issues progress |
| `Phases` | table | `label:Story` | grouped by `Parent issue` | none | Title, Assignees, Status, Linked pull requests |

Identity: the name only, ignoring case. An existing view with the name counts as present and is never changed. A missing one is a change on every run.

## GitHub's default view

A view named `View 1` with table layout, an empty or null filter, and no sort, grouping or column grouping. It is deleted after the missing toolkit views are created, and only when every other view on the board is named `Epics` or `Phases`.

## View states in one `bootstrap.py github` run

| Board state | Plan lines (`Views` area) | Note |
| --- | --- | --- |
| Only GitHub's default view (a fresh board) | create `Epics`, create `Phases`, delete GitHub's default view | none |
| GitHub's default view and `Epics` (an apply that stopped halfway) | create `Phases`, delete GitHub's default view | none |
| GitHub's default view, `Epics` and `Phases`, `Epics` before `Phases` (only the delete is left) | delete GitHub's default view | none |
| GitHub's default view, `Phases` and `Epics`, `Phases` before `Epics` | delete GitHub's default view | in every mode |
| GitHub's default view and `Phases`, `Epics` missing | create `Epics`, delete GitHub's default view | after the apply only |
| `Epics` and `Phases` present, `Epics` first | none | none |
| `Epics` present but not first | create `Phases` if missing | in every mode |
| Views of the adopter's own, `Epics` missing | create the missing ones | after the apply only |

A plan line is a change: drift under `--check`, a `github_settings` to-do in `check`. A note is never a change and is printed once. `Epics` counts as first when it is the first tab once a planned delete of GitHub's default view is done. When a built-in field is missing from a view the apply creates, one note names the view and the field (D7).
