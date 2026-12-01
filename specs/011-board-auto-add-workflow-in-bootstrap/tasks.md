---
description: 'Task list for Board auto-add workflow in bootstrap'
---

# Tasks: Board auto-add workflow in bootstrap

**Input**: Design documents from `specs/011-board-auto-add-workflow-in-bootstrap/`
(plan.md, spec.md, research.md D1–D10, data-model.md, contracts/check-json-changes.md,
contracts/github-output.md, quickstart.md W1–W9)

**Tests**: Required. Constitution IV (quality gate) applies: every behaviour change has a test task
written before its implementation task, and the test is shown failing before the implementation
makes it pass; every guard test is shown failing with the rule it protects removed. Engine tests use
`unittest` and the existing injected `run` fakes (`FakeGitHub` in `scripts/test_bootstrap_github.py`,
`workflows_world` in `scripts/test_bootstrap_steps.py`, `scripts/fake_github.py`); no unit test calls
the network.

**Organization**: Each `## Phase` is one GitHub Phase issue (plan.md "Phases"). Phase 1 is the
engine, the `check --json` format, the documentation sentences and the sync tolerance (User
Stories 1 and 3); Phase 2 is the guide skill and the pilot walkthrough (User Story 2). Phase 2
starts after the Phase 1 pull request is merged.

**Since the plan (research D10)**: entry 004 has landed. The read and the step are where the plan
says (`load_board_workflows` and `BOARD_WORKFLOWS` in `scripts/bootstrap_github.py`,
`detect_board_workflows` in `scripts/bootstrap_steps.py`, `GitHubSettingsAction` in
`scripts/bootstrap_start.py`), but "Board settings" now lives in
`.agents/skills/bootstrap-guide/references/board.md`, `SKILL.md` only links to it, and the `done`
title is quoted in `docs/bootstrap.md` (Machine-readable status, ~1247), not in `SKILL.md`. The
evaluation fixtures under `evals/bootstrap-guide/fixtures/` script the board-workflows read without
"Auto-add to project", which this feature would read as "not listed".

## Format: `[ID] [P?] [Story] Description`

- **[P]**: Can run in parallel (different files, no dependencies on incomplete tasks)
- **[Story]**: Which user story the task belongs to (US1, US2, US3)

---

## Phase 1: Engine, documentation sentences and sync tolerance

**Goal**: `bootstrap.py github` and `check` report "Auto-add to project" as on, off, not readable
or not listed; off and not listed are one non-blocking manual to-do with the repository and the
filter `is:issue is:open`; `check --json` carries the state in `details.workflows` and
`details.not_listed` with `format_version` 1; `start`'s preview and digest do not depend on the
workflow; the roadmap sync accepts an item auto-add put on the board first; the sentences this
makes false are updated (User Stories 1 and 3; FR-001–FR-009, FR-011–FR-017; SC-001–SC-003, SC-005).

**Independent test**: quickstart "Automated checks" and "`check --json` compatibility"; W1–W3, W8
and W9 can be run against a scratch board without the guide.

**Checkpoint**: the full `scripts/` suite and the offline evaluation tests pass, with every new
test seen failing first; `check --json` reports `format_version` 1; the documentation no longer
says the engine does not report this workflow; `references/board.md` and `SKILL.md` are unchanged.

### Setup

- [x] T001 Record a read of a brand-new board's workflows (maintainer, scratch Project with `gh` and the `project` scope): run the `BOARD_WORKFLOWS_QUERY` of `scripts/bootstrap_github.py` once on a never-configured board, then again after turning "Auto-add to project" on and off; note whether the name is listed in each read and with which `enabled` value, update the "Check" paragraph of research D1 in `specs/011-board-auto-add-workflow-in-bootstrap/research.md` through `speckit-plan` if the result differs from it, and record both reads for the Phase pull request (no secret, no token in the record).
- [x] T002 Update `PILOT_WORKFLOWS` in `scripts/test_bootstrap_github.py` to the list T001 recorded (as returned, including "Auto-add to project" only if the brand-new board lists it), and make the `FakeGitHub` default in the same file and the `workflows_world` default in `scripts/test_bootstrap_steps.py` add "Auto-add to project" as on separately, so every existing test that relies on the defaults keeps its result and the positional assertions in `scripts/test_bootstrap_start.py` (~2564, ~2616, ~2626) stay as they are; run the three test files and confirm they still pass unchanged (depends on T001).

### Read: three workflows and "not listed" (US1, US3)

- [x] T003 [US1] Write failing tests in `scripts/test_bootstrap_github.py` for `load_board_workflows`: it returns three keys (`Pull request linked to issue`, `Auto-add sub-issues to project`, `Auto-add to project`) with `True`, `False` or `None` ("`None` for a non-boolean `enabled` or any error"); a successful read whose `workflows.nodes` lacks "Auto-add to project" returns the not-listed marker (a module constant, not `None`) for that key only; a successful read that lacks "Pull request linked to issue" still returns `None` for it, as today; a null project or a null `workflows` is a read error (every key `None`); a 20-node list with "Auto-add to project" last reads it; any error still makes every key `None` (research D1, data-model "Board workflow (read)") (depends on T002).
- [x] T004 [US1] Implement T003 in `scripts/bootstrap_github.py`: add `"Auto-add to project"` to `BOARD_WORKFLOWS`, a not-listed module constant, and the not-listed result in `load_board_workflows`, with the same single GraphQL query (no new call) (depends on T003).

### Step `board_workflows`: decision table (US1, US3)

- [x] T005 [US1] Write failing tests in `scripts/test_bootstrap_steps.py` for `detect_board_workflows`, one per row of the decision table in `specs/011-board-auto-add-workflow-in-bootstrap/data-model.md` (12 rows: linked on, off, unreadable × auto-add on, off, not listed, unreadable), asserting `state`, the exact `title`, and for `manual` rows the `action.text` from contracts/check-json-changes.md (the auto-add sentence for off and for not listed; with both needing action, the linked sentence first and the auto-add one without repeating "Open the board's Workflows page (project #<n> of <owner>)"; the Status reminder `Also check that "Pull request linked to issue" sets Status to In review (the API cannot read it).` at the end when linked is on and auto-add is off or not listed; `"<name>" could not be read.` at the end when the other workflow is unreadable); every auto-add action text says that existing issues are added only when they are next updated (FR-012); `action.command` is `null` and `action.doc` is `docs/bootstrap.md#github-settings`; `blocking` is `false`, `actor` is `user_web`; the not-listed rows never contain "Fix the cause"; and a board context that cannot be read keeps the title `Board workflows could not be checked: <first line of the error>` (depends on T004).
- [x] T006 [US3] Write failing tests in `scripts/test_bootstrap_steps.py` for the `check --json` shape of the step: `details.workflows` always lists all three names, a not-listed workflow shows `null` there and is named in `details.not_listed` (`[]` otherwise); every other existing field of the step and of the report keeps its value; `format_version` stays 1; `result` is `complete_with_manual_settings` when auto-add is off or not listed and the rest is done, and stays `complete` when linked is on and auto-add is unreadable (`not_checked` is non-blocking) (contracts/check-json-changes.md, data-model "Result") (depends on T004).
- [x] T007 [US1] Implement T005 and T006 in `detect_board_workflows` in `scripts/bootstrap_steps.py`: a constant of the workflows that need action ("Pull request linked to issue", "Auto-add to project"; "Auto-add sub-issues to project" stays information only, FR-008), the decision table, the action texts and `details.not_listed`; leave the existing linked-off action wording unchanged (FR-017); update the existing `done` title assertion at `scripts/test_bootstrap_steps.py` (~1453) to the new title in the same change (depends on T005, T006).

### `bootstrap.py github` and `start` output (US1)

- [x] T008 [US1] Write failing tests in `scripts/test_bootstrap_github.py` for `run_github`: the four lines of contracts/github-output.md (on, read error, off, not listed), each starting with `Board workflow "Auto-add to project":` and never `Manual step`, holding the board URL and escaped like the other lines; the off and not-listed lines say that existing issues are added only when they are next updated (FR-012); placement and exactly-once in each of the four modes (`--check`, preview with no changes, preview with changes, `--apply`) as the contract's "Placement, per mode" table says; the existing "Pull request linked to issue" manual line unchanged and unconditional (FR-017); a failed read prints "could not be read" and never raises or exits 2; `--check` exit codes unchanged, including a board with auto-add off and settings in sync exiting 0 (`test_manual_step_is_not_drift` stays as it is); strict scripted runners in existing tests gain the one extra GraphQL call (research D6) (depends on T004).
- [x] T009 [US1] Implement T008 in `run_github` in `scripts/bootstrap_github.py`: read the workflows once with `load_board_workflows` after the plan is read and print the auto-add line per contracts/github-output.md (depends on T008).
- [x] T010 [US1] Write failing tests in `scripts/test_bootstrap_start.py` (`GitHubSettingsActionTest`): the preview and the confirm digest are equal with "Auto-add to project" on, off and not listed (the `Board workflow` lines are filtered out like `Manual step` and `Board credential:`); after the apply, `after_done` prints the auto-add line when it is a to-do (off or not listed), after the existing manual line and before the credential note, each after a blank line, and prints nothing for it when it is on; the existing positional assertions (~2564, ~2616, ~2626) are unchanged (contracts/github-output.md "`bootstrap.py start`") (depends on T009).
- [x] T011 [US1] Implement T010 in `GitHubSettingsAction` in `scripts/bootstrap_start.py`: add the `Board workflow` prefix to the preview filter and print the to-do lines in `after_done` (depends on T010).

### Sync tolerance (FR-013)

- [x] T012 [P] Write tests in `scripts/test_sync_roadmap_issues.py` and `scripts/test_project_board.py` that an Epic, a `SPEC:` planning issue and a provisional Phase 1 issue that auto-add put on the board first (seeded project items, `fake.add_issue(...)`, optionally with `hidden_items`) count as already on the project on both paths, the item already visible and the add refused as "already in the project" then visible, and that the sync still sets the item's `Roadmap order` and Status (research D9); run them and record whether they pass on the current code; if they pass, show each one failing with the "already in the project" tolerance removed (in `scripts/project_board.py` and the lookup in `ensure_project_item` in `scripts/sync-roadmap-issues.py`), then restore it (constitution IV, guard tests) (depends on T002).
- [x] T013 If T012 shows a gap, fix it in `scripts/sync-roadmap-issues.py` or `scripts/project_board.py` with the T012 tests as the failing tests; otherwise record for the Phase pull request that only the tests were added (depends on T012).

### Documentation and quoted text (FR-016)

- [x] T014 [P] [US1] Update the places that quote text this change makes false, in the same change as T007 and T009 (research D7, FR-016): in `docs/bootstrap.md` replace the sentence "`bootstrap.py github` and `check` do not report this workflow yet (roadmap entry 011)." (~258) with one that says both commands report whether it is on and list the manual step when it is off or not listed (and never check its repository or filter), update the `board_workflows` `details` row (~1242) to name the three workflows and `not_listed`, and the quoted `done` title (~1247); in `scripts/README.md` replace the same sentence (~604); update the `done` title phrase in `scripts/test_bootstrap_guide_safety.py` (~764) to the new title; no adopter, maintainer, roadmap entry or issue of this repository is named (FR-015); the existing manual line wording, and the docs and tests that quote it, are not changed (FR-017) (depends on T007, T009).

### Evaluation fixtures

- [x] T015 Run the offline evaluation tests (`python3 -m unittest discover -s evals/bootstrap-guide -p 'test_*.py'`) and `python3 evals/bootstrap-guide/run.py --check`; for each fixture under `evals/bootstrap-guide/fixtures/*/gh.toml` whose board-workflows read now reads "Auto-add to project" as not listed, add `{"name":"Auto-add to project","enabled":true}` to its scripted `nodes` so each scenario keeps the starting state it was written for (no expected text, rule or scenario changes; research D10 leaves those to entry 012), and record the list of fixtures changed for the Phase pull request (depends on T009).

### Phase 1 wrap-up

- [x] T016 Run the quickstart automated checks (all seven test modules, the full `scripts/` suite, `python3 scripts/check_roadmap.py`, `python3 scripts/agent_setup.py check`) and `python3 scripts/bootstrap.py check --json` in this repository: `format_version` 1, `details.workflows` with three names, `details.not_listed` present; confirm every new test was seen failing first and record the results for the Phase pull request (depends on T011, T013, T014, T015).
- [x] T017 Run W1–W3, W8 and W9 of quickstart.md against a scratch repository and board (no guide involved) and record each scenario's starting state, input and result for the Phase pull request (depends on T016).
- [x] T018 Run the Repository tools checks of the Toolkit workflow locally and check neutrality (FR-015, constitution VI): the published files changed in the Phase diff (`git diff --name-only origin/main...HEAD`, minus `specs/` and other excluded paths) and the new engine text name no adopter, maintainer, this repository or its issues or roadmap entries; record the result for the pull request (depends on T017).

---

## Phase 2: Guide skill and pilot walkthrough

**Goal**: when `board_workflows` is `manual` because of "Auto-add to project", the `bootstrap-guide`
skill asks the adopter to edit the existing workflow with this repository and the filter
`is:issue is:open`, to reply when done, re-checks, and says so when it is still off; the
"Pull request linked to issue" instruction is given only when that workflow is the one that is
off; the Status check is raised whenever that workflow is on (User Story 2; FR-010, FR-011, FR-014,
FR-015; SC-002, SC-004).

**Independent test**: W4–W7 of quickstart.md on a scratch pilot repository, plus the reference and
phrase-guard tests.

**Checkpoint**: all tests pass; W1–W9 recorded in the Phase pull request; the guard tests were each
seen failing with their text removed; the reference file reaches `.claude/skills/bootstrap-guide/references/`
and the export.

### Tests first (US2)

- [ ] T019 [US2] Write failing phrase guards in `scripts/test_bootstrap_guide_safety.py` for the "Board settings" section of `.agents/skills/bootstrap-guide/references/board.md`: it keeps the filter `is:issue is:open`, "edit the existing" workflow, "never create" another, "reply when done", and a re-check with `python3 scripts/bootstrap.py check --json`; the "Pull request linked to issue" instruction is conditional on that workflow being the one that is `false` in `details.workflows`; the auto-add instruction is conditional on "Auto-add to project" being `false` or listed in `details.not_listed`; the Status check fires whenever "Pull request linked to issue" is `true` (state `done`, or `manual` with it on), not only on `done`; show each guard failing with its phrase removed (constitution IV) (research D8).
- [ ] T020 [P] [US2] Extend `scripts/test_bootstrap_guide_skill.py` if needed so the reference test covers the edited section: every command, file and doc anchor it names exists (`board_workflows`, `details.workflows`, `details.not_listed`, `python3 scripts/bootstrap.py check --json`, `docs/bootstrap.md#github-settings`); show it failing with a made-up anchor.

### Skill edit (US2)

- [ ] T021 [US2] Edit "Board settings" in `.agents/skills/bootstrap-guide/references/board.md` to pass T019 and T020 (research D8): the `manual` paragraph branches on `details.workflows` and `details.not_listed`; add one short paragraph (about 100 words) for auto-add: open the board's Workflows, edit the existing "Auto-add to project" workflow (never create another), choose this repository, set `is:issue is:open`, reply when done, then re-run `check --json` and say so if it is still off or not found; a skip leaves it open without blocking; raise the Status check once, after the GitHub settings are applied, whenever "Pull request linked to issue" is `true`; never claim the workflow's repository or filter was checked (FR-011); update the quoted `done` title in the `done` paragraph (today "check that it sets Status to In review (the API cannot read it)") to the new title, `Board workflows "Pull request linked to issue" and "Auto-add to project" are on; check that the first sets Status to In review (the API cannot read it)`; keep "Never ask the user to change 'Auto-add sub-issues to project'"; change the pointer in `.agents/skills/bootstrap-guide/SKILL.md` (~198) only if its wording no longer matches; run `python3 scripts/agent_setup.py sync` (depends on T019, T020).

### Phase 2 wrap-up

- [ ] T022 Run the full `scripts/` suite, the offline evaluation tests, `python3 scripts/agent_setup.py check` and the size check `report.skill_words` on `.agents/skills/bootstrap-guide` (the `core` count is unchanged, since only `references/board.md` grows); record the results for the Phase pull request (depends on T021).
- [ ] T023 Run the pilot walkthrough W1–W9 of quickstart.md on a scratch repository and board through the guide, including the `start` preview and digest comparison with the workflow on and off, and record each scenario's starting state, input and result in the Phase pull request (FR-014, SC-002, SC-004) (depends on T022).
- [ ] T024 Run the Repository tools checks locally and the neutrality check of T018 on the Phase 2 diff, including `references/board.md`; record the result for the pull request (depends on T023).

---

## Dependencies and execution order

- **Phase 1 before Phase 2**: the guide branches on the `details.workflows` and
  `details.not_listed` that Phase 1 adds. Phase 2 starts after the Phase 1 pull request is merged.
- **Within Phase 1**: T001 → T002 first (the recorded read decides the fixture). Then T003 → T004
  (read). `scripts/bootstrap_steps.py` has one writer: T005 and T006 (one test file, write in
  sequence) → T007. `scripts/bootstrap_github.py` has one writer: T004 → T008 → T009. T010 → T011
  need T009. T012 → T013 need only T002. T014 needs T007 and T009; T015 needs T009.
  Wrap-up T016 → T017 → T018 last.
- **Within Phase 2**: T019 and T020 before T021; T022 → T023 → T024 last.
- **Test before implementation**: every implementation task depends on the test task before it and
  is done only after that test was seen failing.

## Parallel opportunities

- Phase 1: T012 (sync tests, separate files) alongside T003–T011. After T007 and T009: T014 and T015
  touch separate files and can run together.
- Phase 2: T020 alongside T019.

## Parallel example: Phase 1

```text
Task: "T012 sync tolerance tests in scripts/test_sync_roadmap_issues.py and scripts/test_project_board.py"
Task: "T005 decision-table tests in scripts/test_bootstrap_steps.py"
```

## Implementation strategy

- **MVP**: Phase 1 (User Stories 1 and 3). After it, `bootstrap.py github` and `check` tell an
  adopter that typed issues will not reach the board, and what to switch on, without the guide.
- **Each Phase is one pull request**, reviewed by `code-reviewer` on the final diff, with the
  recorded checks and walkthrough scenarios in its body and `Part of #<phase issue>`.
- No `security-auditor` pass is required (plan, Constitution Check V: no new secret, token scope,
  workflow or trigger).
