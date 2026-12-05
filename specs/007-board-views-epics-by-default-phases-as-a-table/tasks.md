---
description: 'Task list for Board views: Epics by default, Phases as a table'
---

# Tasks: Board views: Epics by default, Phases as a table

**Input**: Design documents from `specs/007-board-views-epics-by-default-phases-as-a-table/`
(plan.md, spec.md, research.md D1–D8, data-model.md, contracts/phase-titles.md,
contracts/github-output.md, quickstart.md W1–W14)

**Tests**: Required. Constitution IV (quality gate) applies: every behaviour change has a test task
written before its implementation task, and the test is shown failing before the implementation
makes it pass; every guard test is shown failing with the rule it protects removed. Tests use
`unittest` and the existing injected fakes (`scripts/fake_github.py`, `FakeGitHub` in
`scripts/test_bootstrap_github.py`, the sync test fakes); no unit test calls the network.

**Organization**: Each `## Phase` is one GitHub Phase issue (plan.md "Phases"). Phase 1 is the
Phase titles (User Story 1); Phase 2 is the board views, the `start` notes, the guide sentence and
the documentation (User Stories 2 and 3). Phase 2 starts after the Phase 1 pull request is merged.

## Format: `[ID] [P?] [Story] Description`

- **[P]**: Can run in parallel (different files, no dependencies on incomplete tasks)
- **[Story]**: Which user story the task belongs to (US1, US2, US3)

---

## Phase 1: Phase titles with the roadmap ID

**Goal**: every Phase issue the syncs create or update for a roadmap feature is titled
`<ID> · Phase <N>: <name>` (the provisional Phase 1: `<ID> · Phase 1: Kickoff — <Epic name>`),
open Phase issues are retitled with the change visible on the existing dry-run line, closed ones
keep their titles, and the branch and pull request checks accept both title forms (User Story 1;
FR-001–FR-006, FR-015, FR-016; SC-001, SC-002).

**Independent test**: quickstart W1–W4; the dry runs of both syncs in this repository show the new
titles.

**Checkpoint**: the full `scripts/` suite passes with every new test seen failing first; no
published file quotes the old `Phase 1: Kickoff —` form as what the sync creates.

### Tests first (US1)

- [x] T001 [P] [US1] In `scripts/test_sync_roadmap_issues.py`, write failing tests that `roadmap_issues.provisional_phase_title(entry)` returns `"<ID> · Phase 1: Kickoff — <Epic name>"` (separator ` · `: space, U+00B7, space) for an entry with ID `007`, and that a roadmap sync dry run creates the provisional Phase 1 with that title and, for an open provisional Phase 1 still titled `Phase 1: Kickoff — <Epic name>`, prints one line `[dry-run] update #<N> (provisional Phase 1): title → 007 · Phase 1: Kickoff — <Epic name>` (contracts/phase-titles.md); update the existing assertions that quote the old title (research D1, D2).
- [x] T002 [P] [US1] In `scripts/test_sync_task_issues.py`, write failing tests: (a) a `tasks.md` in `specs/007-x/` creates Phase issues titled `007 · Phase <N>: <name>`; (b) a feature directory without a three-digit prefix keeps `Phase <N>: <name>` (data-model.md "Phase issue title"); (c) an open Phase issue with the old title gets exactly one dry-run line ending `: title → 007 · Phase 2: <name>`, and the `--check` pending count counts it once; a body-only change keeps today's line with no `title →` ending; (d) a closed Phase issue is not retitled; (e) a provisional Phase 1 closed as completed may still be retitled when its title is the old `Phase 1: Kickoff — X` or the new `007 · Phase 1: Kickoff — X`, and a closed completed Phase 1 whose title came from `tasks.md` is not (research D3); update the existing assertions that quote the old title.
- [x] T003 [P] [US1] In `scripts/test_pr_conventions.py`, add tests for the table in contracts/phase-titles.md: `phase_title_matches_number("007 · Phase 1: Kickoff — X", 1)` is true; branch `212-007-phase-1-kickoff-x` (GitHub's suggested name) parses as Phase 1 and validates against that title; the old form still matches; `phase_title_matches_number("002 · Phase 1: Kickoff — X", 2)` is false. These guard existing behaviour (research D1), so show each failing with the rule broken (for example, temporarily matching `\bPhase\s+N\b` without the colon, or a regex that reads the leading digits) and record it.

### Implementation (US1)

- [x] T004 [US1] In `scripts/roadmap_issues.py`, add one helper that builds a Phase title from a roadmap ID (or `None`), a Phase number and a name — `f"{roadmap_id} · Phase {number}: {name}"`, or `f"Phase {number}: {name}"` when the ID is `None` — and make `provisional_phase_title(entry)` use it with the name `Kickoff — <Epic name>`; make T001's title test pass (depends on T001).
- [x] T005 [US1] In `scripts/sync-task-issues.py`, build each Phase's title with the T004 helper and `roadmap_issues.roadmap_id_for_path(feature_path)` (in `parse_feature` or `phase_title`, keeping `phase["title"]` as the label the dry run prints); in `update_issue_content`, end the existing dry-run line with `: title → <new title>` when the title differs (one `dry_run` call, research D2); change the closed-provisional test from `startswith("Phase 1: Kickoff")` to `"Phase 1: Kickoff" in title` (research D3); make T001 and T002 pass (depends on T002, T004).
- [x] T006 [US1] Update the text that quotes the provisional Phase 1 title or the Phase title form to the new form, keeping historical records under `specs/0*` unchanged: `AGENTS.md` ("Phase 1: Kickoff — <Epic name>"), `docs/spec-workflow.md`, `scripts/README.md` (including the Phase sync and roadmap sync sections and the roadmap item walkthrough); `ROADMAP.md` is changed only through `roadmap-write` and is left as is (its entry 007 already shows the new form as an example); run the Conditional Impact Analysis contradiction check for `AGENTS.md` (depends on T005).

### Phase 1 wrap-up

- [x] T007 Run the full `scripts/` suite, `python3 scripts/check_roadmap.py`, `python3 scripts/agent_setup.py check` and Prettier on changed Markdown; confirm every new test was seen failing first; run `python3 scripts/sync-roadmap-issues.py` and `python3 scripts/sync-task-issues.py --feature specs/007-board-views-epics-by-default-phases-as-a-table` as dry runs in this repository and record the planned retitles and creates (W1, W2 on this repository's data) for the Phase pull request (depends on T003, T006).
- [x] T008 Record W3 (a Phase branch created from GitHub's suggested name for a new-form title passes the branch check; the T003 tests and this branch's own check cover it) and plan W4 (after the merge, the next Phase sync retitles open Phase issues only) in the Phase pull request, and check neutrality (FR-016, constitution VI) of the published files in `git diff --name-only origin/main...HEAD` (depends on T007).

---

## Phase 2: Board views in bootstrap

**Goal**: `bootstrap.py github --apply` creates the `Epics` board and the `Phases` table, deletes
GitHub's default view when every other view is a toolkit view, never changes an existing view,
applies the views last, and prints the drag note and the missing-field note once; `start` carries
both notes to after `Done: github_settings: …`; `check --json` is unchanged; the guide passes the
notes on; the docs describe the views (User Stories 2 and 3; FR-007–FR-017; SC-003–SC-006).

**Independent test**: quickstart W5–W14 on a scratch board, plus the unit, reference and guard tests.

**Checkpoint**: all tests pass with every new test seen failing first; W5–W14 recorded in the Phase
pull request; existing `check --json` format tests pass unchanged.

### Tests first (US2, US3)

- [x] T009 [US2] In the `FakeGitHub` of `scripts/test_bootstrap_github.py` (the bootstrap tests use that fake, not `scripts/fake_github.py`), give the board a `views` list (default: the toolkit views already present, `Epics` first, so existing tests keep their results), field `databaseId`s, the owner type, the REST view create (`POST users|orgs/<owner>/projectsV2/<number>/views`, recording the body) and the GraphQL `deleteProjectV2View`; run the existing bootstrap test modules and confirm they still pass unchanged.
- [x] T010 [US2] In `scripts/test_bootstrap_github.py`, write failing tests for each row of the data-model.md "View states" table: the exact `Views:` lines of contracts/github-output.md; the create bodies (`Epics`: `layout` board, `filter` `label:Epic`, `vertical_group_by` Status, `sort_by` `[[<Roadmap order>, "asc"]]`, visible Title, Assignees, Sub-issues progress; `Phases`: `layout` table, `filter` `label:Story`, `group_by` Parent issue, visible Title, Assignees, Status, Linked pull requests); the delete only for a view named `View 1` with table layout, an empty or null filter and no sort, grouping or column grouping, only when every other view is named `Epics` or `Phases` (ignoring case), and only after the creates; the `orgs` path for an organization owner; name matching ignoring case; an existing same-name view never changed or duplicated (guard: show it failing with the name check removed).
- [x] T011 [US2] In `scripts/test_bootstrap_github.py`, write failing tests for the run: `Views` is applied after `Labels`, `Board`, `Ruleset` and `Actions`; a refused view call fails with `apply_plan`'s message naming `Views` and the `gh auth refresh -s project` hint; field ids are read again before the creates (a `Roadmap order` field created by the `Board` area in the same apply is used); a built-in field missing from the board is left out of the view and one `Note:` names the view and the field after `Applied N change(s).`; the drag note `Note: drag the Epics view to the first tab of the board so the board opens on it.` is printed once, after `Applied N change(s).`, only when the apply created `Epics` and a view the apply does not delete stays before it; never for an `Epics` that already existed (in any mode) and never when the apply leaves Epics first; `--check` exits 1 for a `Views:` line and 0 for the note alone; `--check --no-board` reads no views.
- [x] T012 [P] [US3] In `scripts/test_bootstrap_start.py`, write failing tests that both notes are left out of the `github_settings` preview and confirm digest and are printed after `Done: github_settings: …`, after a blank line, through the same session list as the manual board line.
- [x] T013 [P] [US3] In `scripts/test_bootstrap_steps.py` (or `scripts/test_bootstrap_check.py`), write failing tests that a missing toolkit view makes `github_settings` a `todo` whose "(N change(s))" title counts the `Views:` lines, that the `done` title names the views, and that `check --json` gains no field and keeps its format version (FR-012, SC-006).

### Implementation (US2, US3)

- [x] T014 [US2] In `scripts/bootstrap_github.py`: extend `BOARD_QUERY` with the views (research D5) and each field's `databaseId`; return the owner type from `load_board`; append `Views` to `AREAS`; plan the `Views` lines, notes and actions (create through `gh_json(run, ["gh", "api", "-X", "POST", …], body=…)`, delete through GraphQL, field ids re-read inside the action); print the after-apply notes after `Applied N change(s).`; add `Views` to the `scope_hint` condition in `apply_plan`; update the module docstring and the "Nothing to change" line to name the views; make T010 and T011 pass (depends on T009, T010, T011).
- [x] T015 [US3] In `scripts/bootstrap_start.py`, keep both notes out of the `github_settings` preview and carry them from `perform` to `after_done` with the manual board line; in `scripts/bootstrap_steps.py`, name the views in the `github_settings` `done` title; make T012 and T013 pass (depends on T012, T013, T014).
- [x] T016 [US3] Write a failing reference test in `scripts/test_bootstrap_guide_skill.py` and a phrase guard in `scripts/test_bootstrap_guide_safety.py` that the board section of `.agents/skills/bootstrap-guide/references/board.md` tells the guide to pass on, once, each `Note:` that `start` prints after `Done: github_settings: …` (the drag note and the missing-field note) and not to block on them; show the guard failing with the sentence removed (FR-013; spec PR review nit) (depends on T015).
- [x] T017 [US3] Add that one sentence to the board section of `.agents/skills/bootstrap-guide/references/board.md` to pass T016, and run `python3 scripts/agent_setup.py sync` (depends on T016).
- [x] T018 [P] [US2] Update `docs/bootstrap.md` (the Board bullet and the GitHub settings section: the two views, the delete of GitHub's default view, the notes, and the manual steps to create both views by hand when GitHub refuses a view call) and `scripts/README.md` (the `github` section's areas, and replace the "Configure two Project views" instruction); keep the text neutral (FR-014, FR-016) (depends on T014).
- [x] T019 [P] Fix the spec PR review nit in `specs/007-board-views-epics-by-default-phases-as-a-table/plan.md` (lines 13 and 74 say "the note" where `start` carries both notes: "the notes") and widen spec FR-013 to both notes (analyze finding I1), through `speckit-clarify` and `speckit-plan`, in its own `SPEC:` pull request before the Phase 2 pull request (spec and plan changes during a Phase go in a separate SPEC pull request first).

### Phase 2 wrap-up

- [ ] T020 Run the full `scripts/` suite, the offline evaluation tests, `python3 scripts/agent_setup.py check`, `python3 scripts/check_roadmap.py` and Prettier; confirm every new test was seen failing first; record the results for the Phase pull request (depends on T017, T018).
- [ ] T021 Run W5–W14 of quickstart.md on a scratch board (and an organization board if one is available, else record W13 as untested), and record each scenario's starting state, input and result in the Phase pull request (depends on T020).
- [ ] T022 Check neutrality of the Phase 2 diff's published files (constitution VI) and record it for the pull request (depends on T021).

---

## Dependencies and execution order

- Phase 1 (T001–T008) has no prerequisite; Phase 2 (T009–T022) starts after the Phase 1 pull request merges.
- Phase 1: T001, T002, T003 in parallel → T004 → T005 → T006 → T007 → T008.
- Phase 2: T009 → T010, T011 → T014; T012, T013 in parallel → T015 (after T014) → T016 → T017; T018 after T014; T019 any time; T020 → T021 → T022.

## Parallel opportunities

- T001, T002 and T003 touch different test files.
- T012 and T013 touch different test files; T018 and T019 touch documentation only.

## Parallel example: Phase 1

```text
tdd-implementer: T001 (scripts/test_sync_roadmap_issues.py)
tdd-implementer: T003 (scripts/test_pr_conventions.py)
then T002 → T004 → T005 in one agent, because they share sync-task-issues.py and roadmap_issues.py
```

## Implementation strategy

Phase 1 (User Story 1) is the MVP: it fixes the confusing cards on every existing board with
about 20 lines of code. Phase 2 adds the views for new boards. Each Phase is one pull request.
