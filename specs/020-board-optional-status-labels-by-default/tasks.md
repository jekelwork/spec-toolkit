---
description: 'Task list for Board optional, status labels by default'
---

# Tasks: Board optional, status labels by default

**Input**: Design documents from `specs/020-board-optional-status-labels-by-default/`
(plan.md, spec.md, research.md D1–D11, data-model.md, contracts/status-sync-workflow.md,
contracts/check-json-changes.md, contracts/cli-changes.md, quickstart.md P1–P8)

**Tests**: Required. Constitution IV (quality gate) applies: every behaviour change has a test task
written before its implementation task, and the test is shown failing before the implementation
makes it pass; every guard test is shown failing with the rule it protects removed. Tests use
`unittest` and the existing fakes (`scripts/fake_github.py`, the injected `run` fakes); no unit test
calls the network. Test fixtures under `scripts/` are published, so they use generic names (such as
`example-org/example`) and no real issue numbers.

**Organization**: Each `## Phase` is one GitHub Phase issue (plan.md "Phases"). Phase 1 adds the
status labels and the checks that guard them, and works with the board on or off (User Story 2).
Phase 2 makes the board optional in the bootstrap, the guide and the docs (User Stories 1 and 3).
Phase 2 starts after the Phase 1 pull request is merged.

## Format: `[ID] [P?] [Story] Description`

- **[P]**: Can run in parallel (different files, no dependencies on incomplete tasks)
- **[Story]**: Which user story the task belongs to (US1, US2, US3)

---

## Phase 1: Status labels and their security rules

**Goal**: every Epic and Phase carries exactly one status label, derived by the rules that set the
board Status, written with `GITHUB_TOKEN` by the status sync, the roadmap sync and the Phase issue
sync; with the board on, the board Status follows the same rule; the status sync runs as a
`labels` job (issue write, no secrets) and a `board` job; `roadmap_status.py` shows the label;
checks keep status labels out of workflow triggers and out of any decision (User Story 2;
FR-001–FR-008, FR-011's board value, FR-012, FR-015, FR-016, FR-018's label tests, FR-019–FR-023;
SC-003–SC-005).

**Independent test**: quickstart "Local checks"; after the merge, P7 on this repository (T023, the first task of Phase 2).

**Checkpoint**: the full `scripts/` suite passes with every new test seen failing first;
`python3 scripts/sync-project-status.py --all --labels-only` dry-runs one add line per unlabeled
Epic and Phase in this repository and none for other issues; `security-auditor` reviewed the
workflow change.

### Setup

- [x] T001 Run the full `scripts/` suite and `python3 scripts/repository_checks.py` on the Phase 1 branch before any change and record that they pass, so later failures are this Phase's.

### Labels and derivation (US2)

- [x] T002 [US2] Write failing tests in `scripts/test_bootstrap_github.py`: `LABELS` holds the five status labels with the exact names, colors and descriptions of research D9 (`status: backlog` `EDEDED`, `status: planned` `1D76DB`, `status: in progress` `FEF2C0`, `status: in review` `C5DEF5`, `status: done` `2DA44E`, each "Status of an Epic or Phase, set by the sync"); extend the `labels_used_by` guard to `scripts/sync-project-status.py` and assert that its set of status labels is exactly the five (depends on T001).
- [x] T003 [US2] Implement T002 in `scripts/bootstrap_github.py`: add the five entries to `LABELS` and a `STATUS_LABELS` tuple of their names that the syncs and `roadmap_status.py` import, so the names live once (research D4) (depends on T002).
- [x] T004 [US2] Write failing tests in `scripts/test_sync_project_status.py` for the derivation, one per row of the Phase and Epic tables in data-model.md: a retired Phase (`is_retired`) gets none; a paused Phase `status: backlog`; closed `status: done`; trusted open PR `status: in review`; Phase branch `status: in progress`; otherwise `status: planned`; an Epic closed as not planned `status: backlog`, closed `status: done`, a child with a trusted open PR `status: in review`, a child with a branch or completed `status: in progress`, open without work `status: backlog` with `needs-info` and `status: planned` without; `desired_epic_status` now returns Planned or Backlog for an open Epic without work, so the board gets the same value (research D3); a `Story` issue without a Phase marker and a Planning issue get no label (FR-005, FR-023) (depends on T003).
- [x] T005 [US2] Implement T004 in `scripts/sync-project-status.py`: the label derivation next to `desired_status` and `desired_epic_status`, the Planned or Backlog value in `desired_epic_status`, roles from `roadmap_role` only for labels (depends on T004).
- [x] T006 [US2] Write failing tests in `scripts/test_sync_project_status.py` for the label reconcile (data-model "Reconcile"): adds the derived label and removes the other status labels; names match ignoring case, so `Status: Done` counts as `status: done` and is not added again; `status: needs-info` and every non-status label stay; a non-roadmap issue carrying `status: done` is left alone; nothing is written when nothing differs; each change prints `#N: add status: X` or `#N: remove status: Y` (with `[dry-run] ` in a dry run) and never the title or body; the writer refuses any name outside the five (FR-003, FR-006, FR-020, FR-023) (depends on T005).
- [x] T007 [US2] Implement T006 in `scripts/sync-project-status.py`: the label writer with `gh issue edit --add-label/--remove-label` through `sync.gh` (depends on T006).
- [x] T008 [US2] Write failing tests in `scripts/test_sync_project_status.py` for `ensure_status_labels`, and add `gh label list` and `gh label create` to `scripts/fake_github.py`: it lists labels like `bootstrap_github.plan_labels` (`--limit 500`; a repository with more than 30 labels), counts a case variant as present, creates only the missing ones of the five with their `LABELS` values and nothing else, treats an "already exists" answer as success, and in a dry run prints the labels it would create (research D4) (depends on T007).
- [x] T009 [US2] Implement T008 in `scripts/sync-project-status.py` (depends on T008).
- [x] T010 [US2] Write failing tests in `scripts/test_sync_project_status.py` for the script flags and token routing (contracts/status-sync-workflow.md): `--labels-only` never calls `project_board`; `--board-only` behaves as the script does today apart from the Epic value of T004; with neither, labels come first and a failing board call is reported without undoing or stopping the label writes (FR-012); `sync.ENV` has no `BOARD_GH_TOKEN`, and no label or issue write runs with a `GH_TOKEN` equal to the board token or a `BOARD_GH_TOKEN` key (FR-019); exit 0 on success (depends on T009).
- [x] T011 [US2] Implement T010: the flags and the order in `scripts/sync-project-status.py`, and `ENV` without `BOARD_GH_TOKEN` in `scripts/sync-task-issues.py` (`project_board.project_gh` keeps reading it from `os.environ`) (depends on T010).

### Roadmap and Phase issue syncs (US2)

- [x] T012 [US2] Write failing tests in `scripts/test_sync_roadmap_issues.py`: `ensure_status_labels` runs before the first create on an applying run; the Epic and the provisional Phase 1 are created with `status: planned`, a `needs-info` Epic with `status: backlog`, Planning issues without a status label (FR-004, FR-005); Epics and Phases that `close_as_not_planned`, `reopen_if_deferred` and `reopen_paused_phase` change, and Epics whose `needs-info` label is added or removed (both directions), get their label reconciled in the same run, after those changes and before the board part; a failing board call still leaves the labels written (FR-012); a dry run prints the label lines (depends on T011).
- [x] T013 [US2] Implement T012 in `scripts/sync-roadmap-issues.py` (depends on T012).
- [x] T014 [US2] Write failing tests in `scripts/test_sync_task_issues.py`: `ensure_status_labels` runs before the first create; each new Phase is created with `status: planned`; `retire_removed_phases` and `reopen_incomplete_epic` are recorded in `state_changes`, so a retired Phase loses its label and a reopened Epic loses `status: done` in the same run; `sync_phase_statuses` writes labels also with `--skip-project`; the label part runs before `sync_project`, and a failing board call leaves the labels written; the label dry-run lines count as pending changes for `--check` (research D4) (depends on T011).
- [x] T015 [US2] Implement T014 in `scripts/sync-task-issues.py` (depends on T014).

### Overview (US2)

- [x] T016 [P] [US2] Write failing tests in `scripts/test_roadmap_status.py`: a `Status label` column and a `status_label` JSON key from the Epic's labels (the label name, `-` with none, names joined by `, ` with several), no Project call and no board warning, `--skip-project` rejected as unknown; an open Epic labelled `status: done` and a closed-completed Epic labelled `status: backlog` give the same `--id NNN --json` results as with no labels (FR-015, FR-016, FR-020) (depends on T003).
- [x] T017 [US2] Implement T016 in `scripts/roadmap_status.py`: drop `load_board_statuses` and the flag, read the label from the loaded issues (depends on T016).

### Workflow and guard checks (US2)

- [x] T018 [US2] Write failing tests in the new `scripts/test_workflow_status_labels.py` (research D6, contracts/status-sync-workflow.md): (a) the whole-text scan of `.github/workflows/*.yml`/`*.yaml` and `.github/actions/**/action.yml`/`.yaml`, case-insensitive, fails on any of the five names, `'status:` or `"status:`, `github.event.label`, `github.event.issue.labels` and `GITHUB_EVENT_PATH`, with a fixture per form including `if: contains(toJSON(github.event.issue), 'status: done')` and a `run:` block comparing a label list with `status: done`, and passes the three role-label conditions of the status sync and the current `main` files; (b) `sync-project-status.yml` has workflow-level `permissions: contents: read`, a `labels` job with `contents: read`, `issues: write`, `pull-requests: read`, no `secrets.` and no action other than `actions/checkout`, a `board` job with `issues: read` that uses `./.github/actions/board-token`; both jobs carry the fork trust condition for `pull_request_target` (same repository, or `OWNER`, `MEMBER`, `COLLABORATOR`), the role-label condition for `issues` events, checkout of the default branch or `pull_request.base.sha` with `persist-credentials: false`, the head ref only in `env:`, and the concurrency groups `project-status-labels` and `project-status-board`; the `labels` job has no `needs: board`, so a failing board never stops the labels (FR-012); the `issues` trigger includes `unlabeled`; (c) the five names and a `status: ` label prefix appear in `scripts/*.py` (tests excluded) only in `bootstrap_github.py`, the three syncs and `roadmap_status.py` (FR-020); show each guard failing with its rule removed (FR-007, FR-008, FR-021, FR-022) (depends on T011).
- [x] T019 [US2] Implement T018 (b) in `.github/workflows/sync-project-status.yml`: the two jobs, the conditions, the `unlabeled` trigger, `--labels-only` and `--board-only` (depends on T018).
- [x] T020 Run `security-auditor` on the Phase 1 diff of `.github/workflows/sync-project-status.yml`, `scripts/sync-project-status.py` and the token routing (constitution V); fix Critical and High findings, relay the others to the maintainer only, and keep findings that bear on security out of the issue and the pull request (depends on T013, T015, T017, T019).

### Documentation (US2)

- [x] T021 [P] Update the text Phase 1 makes false (plan Phase 1 step 3): `scripts/README.md` (status sync flags and labels, roadmap status column and removed `--skip-project`, the syncs' first label and state-change labels), `docs/spec-workflow.md` (status labels; the Epic rule no longer "otherwise unchanged"), `docs/bootstrap.md` (the workflow table row and the `GITHUB_TOKEN` note), `docs/roadmap-format.md` (read progress from the status label), `docs/rule-map.md` (the new checks of T018), `docs/ci-and-conventions.md` (the sync table), `.agents/skills/roadmap-dependency-check/SKILL.md` (status labels are not completion evidence); run `python3 scripts/agent_setup.py sync` (depends on T019).

### Phase 1 wrap-up

- [x] T022 Run the full `scripts/` suite, `python3 scripts/repository_checks.py`, `python3 scripts/check_tasks_order.py specs/020-board-optional-status-labels-by-default/tasks.md` and the quickstart "Local checks" dry run; confirm every new test was seen failing first; check neutrality of the published files in the Phase diff (`git diff --name-only origin/main...HEAD` minus `specs/`): no adopter, maintainer, this repository or its issues are named; record the results for the Phase pull request (depends on T020, T021).

---

## Phase 2: Board optional in the bootstrap

**Goal**: a missing `[github_project]` section means no board; `start` asks `Use a Projects board?
[y/N]` with No as the default; with the board off there is no owner question, no board creation,
no credential and no board to-dos, and `check --json` reports `board: false` with the board steps
as done "No board" steps at `format_version` 2; every reader of the board configuration handles a
project without a board; the guide and the docs describe the board as optional (User Stories 1
and 3; FR-009, FR-010, FR-011's board-on bootstrap, FR-013, FR-014, FR-017, FR-018's bootstrap and
`check --json` tests; SC-001, SC-002).

**Independent test**: quickstart P1–P6 and P8 on scratch pilot repositories.

**Checkpoint**: all tests pass with every new test seen failing first; the existing board-on tests
pass unchanged; `security-auditor` reviewed the credential-gating change; P1–P6 and P8 recorded in
the Phase pull request.

### Phase 1 follow-up

- [x] T023 First, now that Phase 1 is merged: run `python3 scripts/bootstrap.py github --apply` to create the five labels (the ruleset check reports them missing until then; the pull request body says so), then the status sync for all issues (**Run workflow** with no issue), and check this repository against quickstart P7; record the result in the Phase 2 pull request (it runs here because the Phase sync closes Phase 1 only when all its tasks are checked).

### Configuration (US1)

- [x] T024 [US1] Write failing tests in `scripts/test_project_context.py` (after T023): `parse_context` accepts a file without `[github_project]` and still rejects a section missing `owner` or `number`; `board_owner_or_skip` returns no owner with a "board is off" notice when the section is missing, whatever credential is set; the `--repository-owner` check passes without the section (research D1).
- [x] T025 [US1] Implement T024 in `scripts/project_context.py` (depends on T024).
- [x] T026 [US1] Write failing tests in `scripts/test_bootstrap.py` (contracts/cli-changes.md): `init` with no board flag writes no `[github_project]` section, needs no `--owner` and, interactive, asks no board question; `--create-board` and `--project-number N` write the section as today; on an existing valid file without a board, either flag adds only the section, inserted as text after `[project]`, keeping comments, `project.description` and `[blast_radius]` byte for byte, and prints `Added the board to project-context.toml.`; any other change to an existing file still needs `--force` (research D2) (depends on T025).
- [x] T027 [US1] Implement T026 in `scripts/bootstrap.py` (depends on T026).
- [x] T028 [US1] Write failing tests in `scripts/test_bootstrap_start.py` for the `project_context` step: with no board flag it asks `Use a Projects board? [y/N]: `; Enter, `n` or `no` mean no board and no owner or number prompt; `y` or `yes` lead to the existing owner and number prompts; other answers ask again; the preview line is `  project board = none`; with `--confirm` and no board flag the board is off; the personal-account owner note never shows with the board off; the `validate_context` preview builds no `github_project` table; the existing board-on tests pass unchanged (FR-009, FR-010, FR-011) (depends on T027).
- [x] T029 [US1] Implement T028 in `scripts/bootstrap_start.py` (depends on T028).

### Status report and GitHub settings (US1, US3)

- [x] T030 [US1] Write failing tests in `scripts/test_bootstrap_steps.py` (contracts/check-json-changes.md): with the board off, the top-level `board` is `false`; `board_credential` is `done` with `No board: no board credential needed` and `board_workflows` `done` with `No board: no board workflows to set` (its `actor` stays `user_web`, `details.workflows` all `null`, `details.not_listed` `[]`), both with `details.board` `false` and `action` `null`; all 12 steps; `format_version` 2; `github_settings` checks labels, ruleset and fork approval only and its title names only those; `first_sync` previews with `--skip-project`; `result` `complete` once the blocking steps are done; with the board on, `board` and `details.board` are `true` and everything else is as today; `board` is `null` when the context is missing or invalid; `_board_context` handles a missing section (FR-010, FR-014) (depends on T029).
- [x] T031 [US1] Implement T030 in `scripts/bootstrap_steps.py` (depends on T030).
- [x] T032 [US1] Write failing tests in `scripts/test_bootstrap_github.py`: `bootstrap.py github` with the board off makes no board call, prints `Board: off` in place of the board URL and checks or creates the five status labels; `plan_settings` and `run_github` do not read `github_project.owner` when the section is missing; `github --check --no-board` (the ruleset check workflow's command) passes on a context without a board (depends on T031).
- [x] T033 [US1] Implement T032 in `scripts/bootstrap_github.py` (depends on T032).
- [x] T034 [US1] Write failing tests in `scripts/test_sync_task_issues.py`, `scripts/test_sync_roadmap_issues.py` and `scripts/test_sync_project_status.py`: with no `[github_project]` section and no `--skip-project`, `sync-task-issues.project_arguments` (also used by the roadmap sync) and `sync-project-status.parse_arguments` skip the board with `Board is off; board statuses skipped.` (or the sync's own skip line) instead of a traceback, and the labels are still written (depends on T033).
- [x] T035 [US1] Implement T034 in `scripts/sync-task-issues.py` and `scripts/sync-project-status.py` (depends on T034).
- [x] T036 Update `.github/actions/board-token/action.yml` comments and description for the "board is off" skip (the logic is in `project_context.board_owner_or_skip`, T025); run `security-auditor` on the `board-token` action and `board_owner_or_skip` changes (constitution V), fix Critical and High findings and relay the others to the maintainer only (depends on T035).

### Guide and docs (US1, US3)

- [x] T037 [US1] Write failing tests in `scripts/test_bootstrap_guide_safety.py` and `scripts/test_bootstrap_guide_skill.py`: the decision rules ask the board question once, as one choice with "No board" first and recommended; with `board` `false` the guide never mentions the board steps, the board credential or the owner question; the owner question still applies with the board on; the reference test covers every command, field and doc anchor the new text names (`board`, `details.board`, `python3 scripts/bootstrap.py init --create-board`); show each guard failing with its text removed (depends on T031).
- [x] T038 [US1] Edit `.agents/skills/bootstrap-guide/SKILL.md`, `.agents/skills/bootstrap-guide/references/decisions.md`, `.agents/skills/bootstrap-guide/references/board.md` and `.agents/skills/bootstrap-guide/references/completion.md` to pass T037, keeping the additions short; run `python3 scripts/agent_setup.py sync` (depends on T037).
- [x] T039 [US3] Write a failing test in `scripts/test_sync_roadmap_issues.py` that the Epic body's Completion section names the status label instead of "or on the board" (depends on T013).
- [x] T040 [US3] Implement T039 in `scripts/roadmap_issues.py`; the next roadmap sync rewrites every Epic body once, which is accepted (research D11) (depends on T039).
- [x] T041 [P] Update the docs (research D11, FR-017): `docs/bootstrap.md` (quick start without the owner decision; "Choose the owner" and "Board credentials" under an "Optional: a Projects board" section with the opt-in and the later `init --create-board`; the `check --json` fields `board` and `details.board`), the root `README.md`, `project-context.example.toml` (`[github_project]` optional), `.agents/skills/github-project-tasks/SKILL.md`, `.agents/skills/start-work/SKILL.md` (the status sync moves Phases and Epics); run `python3 scripts/agent_setup.py sync` (depends on T033).
- [x] T042 Update the offline evaluation fixtures under `evals/bootstrap-guide/fixtures/` and the scenario tests for a board-off default (each fixture keeps the starting state it was written for; board-on fixtures keep their `[github_project]`); run `python3 -m unittest discover -s evals/bootstrap-guide -p 'test_*.py'` and `python3 evals/bootstrap-guide/run.py --check`, with `sys.platform` patched to Linux for the tests CI runs on Linux; no paid evaluation run (depends on T038).

### Phase 2 wrap-up

- [x] T043 Run the full `scripts/` suite, the offline evaluation tests, `python3 scripts/repository_checks.py` and `python3 scripts/bootstrap.py check --json` in this repository (board on: `board` `true`, steps as before); confirm every new test was seen failing first; record the results for the Phase pull request (depends on T036, T038, T040, T041, T042).
- [x] T044 Run quickstart P1–P6 and P8 on two scratch pilot repositories (a personal account and an organization) and record each scenario's starting state, input and result in the Phase pull request; ask the maintainer before deleting or archiving the pilots (depends on T043).
- [x] T045 Check neutrality of the published files in the Phase 2 diff as in T022 and record the result (depends on T044).

---

## Dependencies and execution order

- **Phase 1 before Phase 2**: Phase 2's board-off syncs and status report build on the labels,
  the flags and `STATUS_LABELS` of Phase 1. Phase 2 starts after the Phase 1 pull request is
  merged.
- **Within Phase 1**: T001 first. `scripts/bootstrap_github.py`: T002 → T003. One writer of
  `scripts/sync-project-status.py`: T004 → T005 → T006 → T007 → T008 → T009 → T010 → T011. Then
  the roadmap sync (T012 → T013) and the Phase sync (T014 → T015) in either order, and T016 → T017
  any time after T003. T018 → T019 after T011. T020 after T013, T015, T017 and T019; T021 after
  T019. Wrap-up T022 last.
- **Within Phase 2**: T023 first (Phase 1 follow-up). T024 → T025 → T026 → T027 → T028 → T029 → T030 → T031 → T032 → T033 → T034
  → T035 → T036. T037 → T038 after T031. T039 → T040. T041 after T033. T042 after T038. Wrap-up
  T043 → T044 → T045 last.
- **Test before implementation**: every implementation task depends on the test task before it and
  is done only after that test was seen failing.

## Parallel opportunities

- Phase 1: T016–T017 (`roadmap_status.py`) alongside T004–T011. T012–T013 and T014–T015 touch
  separate files. T021 alongside T020.
- Phase 2: T039–T040 and T041 alongside T024–T036.

## Parallel example: Phase 1

```text
Task: "T016 status label column tests in scripts/test_roadmap_status.py"
Task: "T004 derivation tests in scripts/test_sync_project_status.py"
```

## Implementation strategy

- **MVP**: Phase 1 (User Story 2). After it, every Epic and Phase in this repository carries its
  status label, the board and the label agree, and `roadmap_status.py` shows the label, with no
  change to the bootstrap.
- **Each Phase is one pull request**, reviewed by `code-reviewer` on the final diff, with the
  recorded checks and walkthrough scenarios in its body and `Part of #<phase issue>`.
- `security-auditor` reviews the workflow change of Phase 1 (T020) and the credential-gating
  change of Phase 2 (T036) before their pull requests (plan, Constitution Check V).
