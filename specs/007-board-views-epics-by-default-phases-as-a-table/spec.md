# Feature Specification: Board views: Epics by default, Phases as a table

**Feature Branch**: `111-spec-007-create-and-approve-spec-and-plan`

**Created**: 2026-12-03

**Status**: Draft

**Input**: `ROADMAP.md` entry 007; user description: "Make the project board readable: Phase issues get titles that start with their roadmap ID (Phase 1), and bootstrap sets up an Epic board as the default view plus a table of Phases grouped by their parent Epic (Phase 2). Use the full entry text in ROADMAP.md (scope in/out, notes). Research already done: GitHub's REST API can create project views (name, layout table|board|roadmap, filter, visible fields, sort, group by, column grouping), with no update, delete or reorder endpoint; GraphQL can create, update (name, layout, filter, visible fields) and delete views; the first view tab is the default and no API reorders tabs. Project fields include \"Parent issue\" and \"Sub-issues progress\". Keep it simple, with plain user-facing text."

## Clarifications

### Session 2026-12-03

The maintainer was away and delegated these decisions; the agent chose the simplest option each time, to be confirmed at review.

- Q: What do the toolkit's views hang their identity on, and what happens when a view with the same name already exists? → A: The views are named `Epics` and `Phases`. A view with one of these names counts as present and is left exactly as it is, whatever its layout or settings; bootstrap never adds a second one. A maintainer who wants the toolkit's view instead renames or deletes their own and runs the apply again. (Agent decision, per the maintainer's delegation.)
- Q: How does the Epic board become the first tab on a fresh board, given that no API reorders tabs? → A: GitHub's default view is the view a new board starts with: named `View 1`, table layout, no filter, sort or grouping. When the board has that view and every other view on it is a toolkit view, the apply creates the missing toolkit views and then deletes it, so only the toolkit views remain and `Epics` is first unless `Phases` comes before it (Session 2026-12-04); the same rule finishes the job when an earlier apply stopped halfway. Any other view is never changed or deleted. (Agent decision, per the maintainer's delegation.)
- Q: In what order are the Epic cards shown within each Status column? → A: By the board's `Roadmap order` field, ascending, so Epics follow the roadmap. The Phases table is grouped by parent Epic and not sorted (Phase issues have no `Roadmap order`). (Agent decision, per the maintainer's delegation.)
- Q: What exact form does a Phase title take? → A: `<ID> · Phase <N>: <Phase name>`, with a middle dot between the ID and `Phase`, as in the roadmap example; the provisional Phase 1 keeps its ` — <Epic name>` suffix. (Agent decision, per the maintainer's delegation.)
- Q: Where are the views reported, and what happens when a view call fails? → A: With the existing board settings, so nothing new is added to the status output: a missing view is one more change in the `bootstrap.py github` preview and apply, and makes the existing GitHub settings step of `check` a to-do until the apply runs; `check --json` gets no new field. "`Epics` is not the first tab" is a note, never a change and never blocking: `bootstrap.py github` prints it after an apply that created `Epics` behind another view (Session 2026-12-05); `start` prints it after `Done: github_settings: …`, and the guide passes it on once. The views are applied last, after every other setting, so a failed view call never stops the labels, board fields or ruleset; it fails like any other setting, with the manual steps in `docs/bootstrap.md`. (Agent decision, per the maintainer's delegation.)
- Q: Does the guide pass on only the drag note, or every note `start` prints after `Done: github_settings: …`? → A: Every such note: the drag note and the note that a view was created without a built-in field (research D7), each once, never blocking. (Agent decision, per the maintainer's delegation; analyze finding I1.)

### Session 2026-12-04

- Q: When the board has GitHub's default view and `Phases` but no `Epics`, the apply creates `Epics` and deletes the default view, leaving the tabs as `Phases, Epics`. Is the drag note printed after that apply? → A: Yes. The apply created `Epics` behind `Phases`, so the note is printed once after that apply; no note when the delete leaves `Epics` first. (Maintainer decision, issue #236; narrowed in Session 2026-12-05.)

### Session 2026-12-05

- Q: The live W9 walkthrough showed that GitHub's API lists a board's views in creation order and does not show the tab order, even after a manual drag. When is the drag note printed? → A: Only once, after an apply that created `Epics` while another view stays before it (a view the apply does not delete). It is never printed for an `Epics` that already existed, in any mode, because its tab position cannot be read. (Maintainer decision, issue #236.)

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Tell Phase issues apart at a glance (Priority: P1)

A maintainer looks at the board, the issue list or a pull request title and sees several cards called "Phase 1: …" or "Phase 2: …". Today nothing in the title says which roadmap item each belongs to, so cards of different Epics look alike, and a truncated title hides the Epic name at the end. With this feature every Phase issue the toolkit creates starts with its roadmap ID, for example `007 · Phase 1: Kickoff — Board views: Epics by default, Phases as a table` or `003 · Phase 2: Issue-body block and escalation rules`, so the roadmap item is the first thing the reader sees.

**Why this priority**: It fixes the confusion on every board, list and pull request, including boards that already exist, and it is what the views of User Story 2 show. Titles come first because they change what the views display.

**Independent Test**: Run the roadmap sync and the Phase sync (dry run and apply) on a scratch repository with a planned entry and a `tasks.md`. Every created or updated Phase issue starts with the entry's three-digit ID. Create a Phase branch from GitHub's suggested name for such an issue and open a pull request: the branch and pull request checks accept it.

**Acceptance Scenarios**:

1. **Given** a planned roadmap entry without `tasks.md`, **When** the roadmap sync creates its provisional Phase 1, **Then** the title is `<ID> · Phase 1: Kickoff — <Epic name>`.
2. **Given** a `tasks.md` with Phases, **When** the Phase sync creates or updates the Phase issues, **Then** each title is `<ID> · Phase <N>: <Phase name>`.
3. **Given** a feature directory without a three-digit roadmap prefix, **When** the Phase sync runs, **Then** the titles keep today's `Phase <N>: <Phase name>` form.
4. **Given** open Phase issues with today's titles, **When** a sync applies after this feature lands, **Then** the open ones are retitled to the new form and the change shows in the dry run first; closed Phase issues keep their titles.
5. **Given** a Phase issue with the new title, **When** a branch is created with GitHub's suggested name or with the documented `<issue>-phase-<N>-<title>` name, and a pull request is opened, **Then** the branch and pull request checks recognise it as that Phase, exactly as they do today.
6. **Given** a provisional Phase 1 that was already closed as completed under the new title, **When** `tasks.md` first appears, **Then** the Phase sync may still retitle it, as it does today for the old title.

---

### User Story 2 - Open the board and see one card per roadmap item (Priority: P2)

An adopter finishes bootstrap and opens the project board. The first tab, which GitHub opens by default, is an Epic board: one card per roadmap entry, in Status columns, with its sub-issue progress. A second tab is a table of Phase issues grouped by their parent Epic, showing each Phase's Status and linked pull request. The adopter did not build either view by hand.

**Why this priority**: The default view is what every adopter sees first; today a fresh board has only GitHub's default table, which mixes Epics, planning issues and Phases.

**Independent Test**: On a fresh scratch board, run `bootstrap.py github --apply`. Open the board: the first tab is the Epic board and the Phases table exists, grouped by parent Epic. Run `bootstrap.py github` and `check` again: nothing is left to do for the views.

**Acceptance Scenarios**:

1. **Given** a fresh board with only GitHub's default view, **When** the adopter runs `bootstrap.py github --apply`, **Then** the `Epics` board (board layout, filtered to Epics, cards in roadmap order) and the `Phases` table (filtered to Phase issues, grouped by parent Epic, showing Status and linked pull request) are created, GitHub's default view is deleted, and `Epics` is the first tab.
2. **Given** the same board before the apply, **When** the adopter runs `bootstrap.py github` without `--apply`, **Then** the preview lists both view changes and changes nothing.
3. **Given** a board that already has a view named `Epics` or `Phases`, **When** bootstrap runs, **Then** it leaves that view exactly as it is, counts it as present and does not create a duplicate.
4. **Given** a board with views of its own, **When** bootstrap runs, **Then** it creates only the missing toolkit views, never changes or deletes the adopter's own views, and, when it created `Epics` behind them, prints a note once after the apply to drag `Epics` to the first tab.
5. **Given** a view call that GitHub refuses, **When** the adopter runs `bootstrap.py github --apply`, **Then** every other setting is already applied, the error names the views, and `docs/bootstrap.md` gives the manual steps to create them.
6. **Given** a board with GitHub's default view and a `Phases` view but no `Epics`, **When** the adopter runs `bootstrap.py github --apply`, **Then** `Epics` is created, GitHub's default view is deleted, the tabs are `Phases, Epics`, and the note to drag `Epics` to the first tab is printed once after `Applied N change(s).`.

---

### User Story 3 - The guide and the status output know about the views (Priority: P3)

An adopter bootstraps through the `bootstrap-guide` skill, or a tool reads `bootstrap.py check --json`. Missing views count as GitHub settings that still differ, so the guide's existing "apply the GitHub settings" step sets them up with everything else. The guide passes on, once, each note `start` prints after the GitHub settings are applied: drag `Epics` to the first tab, or add a field a view was created without.

**Why this priority**: Most adopters bootstrap through the guide; the notes only help if the guide passes them on. The machine-readable output is a shared contract and must not break existing callers.

**Independent Test**: Run `check --json` for a board with the views set up and with a view missing, and compare each result with the documented fields. Walk the guide on a scratch board where the apply creates `Epics` behind the adopter's own views.

**Acceptance Scenarios**:

1. **Given** a board with a toolkit view missing, **When** a caller reads `check --json`, **Then** the existing GitHub settings step is a to-do that counts the view among its changes, and no field is added or changes meaning.
2. **Given** the apply created `Epics` behind another view, **When** the guide shows the GitHub settings result, **Then** it passes on the note to drag `Epics` to the first tab once, and the bootstrap is not blocked.
3. **Given** the apply created a view without a built-in field the board did not return, **When** the guide shows the GitHub settings result, **Then** it passes on that note once, and the bootstrap is not blocked.

---

### Edge Cases

- **Feature directory without a roadmap prefix:** the Phase titles keep today's form, and nothing fails.
- **Long titles:** the roadmap ID is at the start, so it stays visible when GitHub truncates a long title on a card or in a list.
- **Closed Phase issues:** they keep their old titles; only open ones are retitled, so no closed history is rewritten.
- **Mixed old and new titles:** while some issues have old titles, every check that reads a Phase title or branch accepts both forms.
- **Phase number in the title vs. the branch:** a title that starts with a roadmap ID never confuses the Phase-number check (for example, entry `002` and Phase 1 must not be read as Phase 2).
- **A board that already has its own views:** bootstrap never renames, reconfigures or deletes an adopter's own view; it only adds missing toolkit views. The one view it deletes is GitHub's default view (named `View 1`, table layout, no filter, sort or grouping), only when every other view is a toolkit view, and only after the toolkit views exist. A renamed or reconfigured first view is the adopter's own and stays.
- **An apply that stopped halfway:** if `Epics` was created and `Phases` was refused, the next apply creates `Phases` and then deletes GitHub's default view, because every other view is a toolkit view.
- **A toolkit view removed later:** the views are part of the board settings, so a deleted `Epics` or `Phases` shows as a change again and the next apply creates it; an adopter who prefers their own view keeps it under the same name.
- **A same-name view with other settings:** an existing `Phases` kanban board, for example, counts as the `Phases` view and is left alone; the adopter renames or deletes it and reruns the apply to get the table.
- **`Phases` ahead of a new `Epics`:** a board with GitHub's default view and `Phases` but no `Epics` ends the apply as `Phases, Epics` once the default view is deleted, so the apply prints the drag note.
- **No way to reorder or read tabs:** no API moves a tab, and the API lists views in creation order, not tab order. So when the apply creates `Epics` behind other views, it prints a note once to drag it first, which never blocks; it never reports the position of an `Epics` that already exists, because that cannot be read.
- **A refused view call:** the views are applied after every other setting, so the labels, board fields and ruleset are in place; the error names the views and the docs give the manual steps.
- **No board yet or board unreadable:** the views are read with the rest of the board, so they are reported exactly like any other board setting that cannot be read.
- **Re-running:** a second apply changes nothing and creates no duplicate views.

## Requirements *(mandatory)*

### Functional Requirements

**Titles (Phase 1)**

- **FR-001**: The provisional Phase 1 issue the roadmap sync creates MUST be titled `<ID> · Phase 1: Kickoff — <Epic name>`, where `<ID>` is the entry's three-digit roadmap ID.
- **FR-002**: The Phase issues the Phase sync creates or updates from `tasks.md` MUST be titled `<ID> · Phase <N>: <Phase name>` when the feature directory has a three-digit roadmap prefix, and keep `Phase <N>: <Phase name>` when it does not.
- **FR-003**: When a sync applies, open Phase issues whose title differs from the generated one MUST be retitled, and the dry run MUST show each retitle first. Closed Phase issues MUST keep their titles, except the existing case in which a provisional Phase 1 closed as completed may be retitled when `tasks.md` first appears.
- **FR-004**: The check that decides whether a closed provisional Phase 1 may still be retitled MUST recognise it by its marker or by both the old and the new title, not only by the old title prefix.
- **FR-005**: The branch and pull request checks MUST recognise a Phase branch and match its Phase number against the issue title for both the old and the new title form, and MUST NOT read the roadmap ID as a Phase number.
- **FR-006**: Documentation, skills and tests that quote the Phase title form MUST be updated to the new form.

**Board views (Phase 2)**

- **FR-007**: `bootstrap.py github` MUST plan, and with `--apply` set up, two views on the board: `Epics` (board layout, filtered to Epic issues, Status columns, cards sorted by `Roadmap order`, showing sub-issue progress) and `Phases` (table layout, filtered to Phase issues, grouped by parent Epic, showing Status and linked pull request).
- **FR-008**: GitHub's default view is a view named `View 1` with table layout and no filter, sort or grouping. When the board has it and every other view is named `Epics` or `Phases`, the apply MUST create the missing toolkit views first and then delete it, so only the toolkit views remain and `Epics` is the first tab unless `Phases` comes before it. Otherwise the apply MUST create only the missing views without changing any existing view (FR-010 covers the note when the apply creates `Epics` behind another view).
- **FR-009**: Bootstrap MUST recognise its views by name only (`Epics`, `Phases`, ignoring case, as for labels): an existing view with that name counts as present whatever its settings, is never changed, and is never duplicated. A missing toolkit view is a change on every run until it exists. Apart from FR-008's default view, bootstrap MUST NOT rename, reconfigure or delete any view.
- **FR-010**: `bootstrap.py github` without `--apply`, `github --check` and `bootstrap.py check` MUST report a missing toolkit view as a change, like any other board setting, without changing anything. After an apply that created `Epics` while another view stays before it (a view the apply does not delete), `bootstrap.py github` MUST print a note once after `Applied N change(s).` to drag `Epics` to the first tab; `start` MUST also print it after `Done: github_settings: …`. It MUST NOT print that note for an `Epics` that already existed, because the API does not show the tab order. When the apply creates a view without a built-in field the board did not return, `bootstrap.py github` MUST print one note naming the view and the field after `Applied N change(s).`, and `start` MUST print it after `Done: github_settings: …`. Notes are never changes and never make `--check` fail.
- **FR-011**: The apply MUST make the view changes after every other setting, so a refused view call cannot stop the labels, board fields, ruleset or fork approval. A refused call fails like any other setting, naming the views, and `docs/bootstrap.md` MUST give the manual steps to create them.
- **FR-012**: `check --json` MUST NOT gain a field or change a field's meaning for this feature; the views are part of the existing GitHub settings step.
- **FR-013**: The `bootstrap-guide` skill MUST pass on, once, each note the `start` output shows after `Done: github_settings: …` (the "drag `Epics` to the first tab" note and the note that a view was created without a built-in field), and MUST NOT block on them.
- **FR-014**: `docs/bootstrap.md` MUST describe the two views, what the apply does and the manual fallback, and the text this feature makes false (the manual "configure two Project views" instruction in `scripts/README.md`, and the lists of what the board settings cover) MUST be updated.

**Both Phases**

- **FR-015**: Every behaviour change MUST have an automated test written before its implementation and shown to fail first. Skill text that cannot be unit-tested MUST get a reference test, and the views' live behaviour MUST be verified on a scratch pilot board, recorded in the implementation pull request.
- **FR-016**: Text published to the template MUST stay neutral: no adopter, maintainer or this repository's issue names.
- **FR-017**: No new board field is added, the Status options and the status-sync rules do not change, and platforms other than GitHub stay out of scope.

### Key Entities

- **Phase issue title**: the roadmap ID (when the feature has one), the Phase number and the Phase name; for the provisional Phase 1, the Epic name.
- **Board view**: a named tab on the project board with a layout (board or table), a filter, its visible fields and an optional grouping. Its position decides which tab opens by default.
- **Board setting change**: one line of the `bootstrap.py github` plan (here: create a view, delete GitHub's default view) with the call that makes it; missing changes make the GitHub settings step a to-do.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: Every Phase issue the toolkit creates for a roadmap feature starts with its roadmap ID; on a board with several Epics, no two Phase cards of different Epics share the same visible title start.
- **SC-002**: All existing branch, pull request and sync tests pass, with added cases for the new title form, and a Phase branch created from GitHub's suggested name for a new-form issue passes the checks.
- **SC-003**: On a fresh scratch board, one `bootstrap.py github --apply` leaves `Epics` as the first tab, with Epics in roadmap order, and `Phases` grouped by parent Epic, with no manual view work.
- **SC-004**: A second apply on the same board makes zero changes and creates zero duplicate views.
- **SC-005**: A refused view call leaves every other GitHub setting applied, and the "`Epics` not first" note never makes `--check` fail.
- **SC-006**: All existing `check --json` format tests pass unchanged, and the format version does not change.

## Assumptions

- GitHub's API can create views with a layout, filter, visible fields, sort and grouping, and can delete a view; it cannot reorder tabs, and it lists views in creation order, not tab order (a manual drag does not change that order; recorded live in W9). Creating both views with their sort and grouping, and deleting the default view, were recorded on a throwaway user board (research D4); the Phase 2 pilot re-checks them, and on an organization board if one is available (the organization path is not yet recorded).
- The Epic issues carry the `Epic` label and the Phase issues the `Story` label, as the syncs create them today; the views filter on these labels.
- Nobody outside this repository uses the template yet, so retitling open Phase issues needs no opt-out; existing boards with their own "Phases" kanban keep it, and the adopter can delete it.
- Board credentials (entry 005) and the status-sync rules are unchanged; the views use whatever credential bootstrap already uses for the board.
- Phase 2 edits the `bootstrap-guide` skill and the board setup that other entries also touch; its pull request is sequenced to avoid conflicts, with no hard prerequisite.
