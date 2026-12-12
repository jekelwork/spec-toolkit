---
description: 'Task list for Lean agent instructions with enforced rules'
---

# Tasks: Lean agent instructions with enforced rules

**Input**: Design documents from `specs/019-lean-agent-instructions-with-enforced-rules/` (plan.md,
spec.md, research.md R1–R14 and R11a, data-model.md, contracts/, quickstart.md)

**Tests**: Required. Constitution IV (quality gate) applies: every behaviour change has a test task
written before its implementation task, and the test is shown failing before the implementation
makes it pass; every moved or new guard test is shown failing with the rule it protects removed
(FR-030). Tests use `unittest`, `scripts/fake_github.py` for every `gh` call and temporary Git
repositories for Git state; no test calls the network. Instruction text gets reference tests.

**Organization**: Each `## Phase` is one GitHub Phase issue and one pull request, in the plan's
order. Phase 1 is the slim `AGENTS.md` (User Story 1, the MVP); Phase 2 is `start_work.py` (User
Story 2); Phase 3 is `pr_ready.py` and the up-to-date ruleset rule (User Story 3); Phase 4 is the
Spec Kit checks and resuming (User Story 4). Each Phase starts after the previous Phase's pull
request is merged, deletes the prose its checks replace and updates `docs/rule-map.md` (FR-028).

## Format: `[ID] [P?] [Story] Description`

- **[P]**: Can run in parallel (different files, no dependencies on incomplete tasks)
- **[Story]**: Which user story this task belongs to (US1–US4)

---

## Phase 1: Slim AGENTS.md (User Story 1, Priority: P1) 🎯 MVP

**Goal**: `AGENTS.md` starts with an adopter-owned "Project rules" section, and its toolkit part
(from `## Toolkit rules`) holds at most 800 words of judgment rules and pointers; procedures live
in skills; every rule is mapped to its enforcer; two new checks (Rule change line, YAML and JSON
format) land (FR-001 to FR-010, FR-009a).

**Independent Test**: on a fresh export, the toolkit part of `AGENTS.md` is within 800 words, the
"Project rules" section is first and empty apart from its comment, and `test_rule_map.py`,
`test_agents_md_budget.py` and the moved guard tests pass; removing a mapped rule makes its test
fail (quickstart QS-1 to QS-3).

### Inventory (blocks the rest of Phase 1)

- [x] T001 [US1] Inventory every rule in today's `AGENTS.md` (each bullet and sub-bullet) with its
  destination (stays in `AGENTS.md`, `start-work` skill, `open-pull-request` skill,
  `bootstrap-guide` skill, pointer to an existing check, or deleted as obsolete) and its Kind
  (`check`, `partly`, `judgment`) with the enforcer, as a draft of `docs/rule-map.md` (contract
  `contracts/rule-map.md`); estimate the word cost of what stays so it fits 800 words (R2, R3)

### Tests first (write, run, show failing)

- [x] T002 [P] [US1] Write `scripts/test_agents_md_budget.py`: counts whitespace-separated words of
  `AGENTS.md` from the `## Toolkit rules` heading to the end of the file, HTML comments excluded,
  fails above 800; asserts the first `##` heading after the title is `## Project rules` and that
  `## Toolkit rules` exists once; asserts adopter `##` subsections above `## Toolkit rules` do not
  count (fixture text) (FR-001, FR-002, R2)
- [x] T003 [P] [US1] Write `scripts/test_rule_map.py` per `contracts/rule-map.md`: every top-level
  bullet of the toolkit part of `AGENTS.md`, and of each toolkit skill listed in the map, starts
  with a bold lead; every lead has a row; every row's rule still exists at its Where; each `check`
  or `partly` enforcer exists (`scripts/<file>[ <subcommand>]`, `CI: <job name>` found in
  `.github/workflows/*.yml`, `lefthook: <hook>/<command>` in `lefthook.yml`, `ruleset: <rule>`
  written by `scripts/bootstrap_github.py`); `partly` and `judgment` rows have a note; enforcer
  empty only for `judgment`; with fixture maps for each failure (FR-006, R3)
- [x] T004 [P] [US1] Add tests in `scripts/test_pr_conventions.py` for `check-rule-change BRANCH
  --body-file FILE --changed-paths-file FILE` per `contracts/pr-body-rule-change.md`: passes as not
  applicable when no rule file changed; applies to `AGENTS.md`, `agent-definitions/**`, a
  non-generated skill (files listed in `.specify/integrations/*.manifest.json` are generated; a
  vendored skill applies), `docs/rule-map.md`, and a file named in the map's Where column; accepts
  `none`, `check - <text>`, `prose - <text>`; fails on a missing line, the unfilled template line,
  `<...>` placeholders and an empty text after the dash; exempts the bootstrap branch; messages
  never echo the body or file names (FR-008, R4)
- [x] T005 [P] [US1] Add a test in `scripts/test_bootstrap_github.py` that `REQUIRED_CHECKS`
  includes "YAML and JSON format" and that `merge_ruleset` adds it to an existing ruleset; add a
  test in `scripts/test_lefthook_config.py` that the pre-commit Prettier glob covers `json`; add a
  test that `.prettierignore` leaves out `.specify/integration.json`,
  `.specify/init-options.json` and `.specify/integrations/*.json`, and that the Toolkit workflow
  has a job named "YAML and JSON format" running `npm ci --ignore-scripts` and
  `npx --no-install prettier --check` with `contents: read` (FR-009a, R5)
- [x] T006 [P] [US1] Add a test in `scripts/test_bootstrap_steps.py` that the constitution step's
  section list includes "Automated enforcement", and a reference test that
  `docs/bootstrap.md#constitution` lists it (FR-009)
- [x] T007 [P] [US1] Add tests in `scripts/test_sync_roadmap_issues.py` that generated issue bodies
  point to `AGENTS.md` and the skills instead of "`AGENTS.md` has the full rules", and that bodies
  with the old lines are still recognised as regenerable (`_LEGACY_LINES`) (FR-010, R14)
- [x] T008 [P] [US1] Add a test in `scripts/test_fresh_export.py` that the exported `AGENTS.md`
  has an empty "Project rules" section (only its comment) and that `docs/rule-map.md` and the
  `start-work` and `open-pull-request` skills are exported (R13, FR-001)
- [x] T009 [US1] Run the new tests and record them failing (red) before T010

### Implementation

- [x] T010 [P] [US1] Create `.agents/skills/start-work/SKILL.md` holding the moved procedure for
  starting work: pull `main`, issue-backed branch names and `gh issue develop`, filing a typed
  issue with its Blast radius block (`blast_radius.py issue-block`), escalation with `## Plan` and
  the critical-review review, the collision recheck, assigning and moving the Phase issue; every
  top-level bullet starts with a bold lead (FR-003)
- [x] T011 [P] [US1] Create `.agents/skills/open-pull-request/SKILL.md` holding the moved
  procedure for a pull request: update from `origin/main` with approval, the final
  `code-reviewer` review and its re-review, the push check, filling the template (Door and Rule
  change lines), moving decided items, `Closes`/`Part of`, approvals; bold leads (FR-003)
- [x] T012 [P] [US1] Move bootstrap-only text from `AGENTS.md` (the bootstrap review exception and
  bootstrap pull request rules) into `.agents/skills/bootstrap-guide/SKILL.md` (FR-004)
- [x] T013 [US1] Rewrite `AGENTS.md` per `contracts/agents-md-layout.md`: `## Project rules` with
  its comment only, then `## Toolkit rules` with judgment rules as bold-lead bullets, pointers to
  checks, and the skills named by path; delete the prose for rules that checks already enforce
  and the "move a typed issue to In Review" rule (FR-002, FR-005); shrink "Where to find what" to
  6–16 rows; within 800 words (depends on T001, T010–T012)
- [x] T014 [US1] Write `docs/rule-map.md` from the T001 inventory: one row per bold lead of
  `AGENTS.md` and of the toolkit skills it lists, with Kind, Enforcer and Notes (FR-006)
- [x] T015 [US1] Move each guard test that pins `AGENTS.md` text to the rule's new location
  (`scripts/test_agents_index.py` with its minimum lowered to 6 and its message updated,
  `scripts/test_blast_radius_rules.py`, `scripts/test_blast_radius.py`,
  `scripts/test_bootstrap_guide_safety.py`, `scripts/test_bootstrap_steps.py`,
  `scripts/test_project_context.py`, `scripts/test_pr_template.py`,
  `scripts/test_roadmap_dependency_workflow.py`, `scripts/test_sync_roadmap_issues.py`); show each
  failing with its rule removed (FR-007, FR-030)
- [x] T016 [US1] Implement `check-rule-change` in `scripts/pr_conventions.py` (T004 green); add the
  step to `.github/workflows/pr-conventions.yml` mirroring the Door step: base-commit code, no
  GitHub token, body and changed paths written to files under `$RUNNER_TEMP`, `if: always()`, fail
  closed when the pull request reports more changed files than the files API returned (FR-008, R4)
- [x] T017 [US1] Add the `**Rule change:**` line to `.github/pull_request_template.md` (Merge
  danger section) and describe it next to Merge danger in `docs/review-and-approvals.md`; update
  `scripts/test_pr_template.py` expectations (FR-008)
- [x] T018 [US1] Format checks (T005 green): `lefthook.yml` Prettier glob `*.{yml,yaml,json}`;
  `.prettierignore` entries for Spec Kit JSON; the "YAML and JSON format" job in
  `.github/workflows/toolkit.yml`; "YAML and JSON format" in `REQUIRED_CHECKS` in
  `scripts/bootstrap_github.py`; reformat any tracked JSON that fails; `docs/bootstrap.md` says
  adopters can extend `.prettierignore` and that an admin runs `bootstrap.py github --apply` only
  after the job is on `main` (FR-009a, R5)
- [x] T019 [P] [US1] Add "Automated enforcement" to the constitution section list in
  `scripts/bootstrap_steps.py` and `docs/bootstrap.md#constitution`; update the "10 to 16" note
  in `docs/bootstrap.md` to the new index range (T006 green, FR-009)
- [x] T020 [P] [US1] Replace "`AGENTS.md` has the full rules" in `scripts/roadmap_issues.py` with
  pointers to `AGENTS.md` and the skills, adding the old lines to `_LEGACY_LINES` (T007 green,
  FR-010, R14)
- [x] T021 [P] [US1] Add `docs/rule-map.md` and the new skills to `scripts/toolkit-export.toml`
  (T008 green, R13)
- [x] T022 [US1] Run `python3 scripts/agent_setup.py sync` and `check` for the new skills; run the
  full suite `python3 -m unittest discover -s scripts -p 'test_*.py'`, `npx prettier --check` on
  tracked YAML and JSON, `python3 scripts/check_roadmap.py`; all green
- [x] T023 [US1] Run quickstart QS-1 to QS-3 and record the results in the Phase pull request
  (the export check, the word count, a removed rule failing its test, the Rule change line on a
  test pull request, a misformatted JSON file)
- [x] T024 [US1] Phase 1 wrap-up: `security-auditor` on the diff (a `pull_request_target` step, a
  new required job, `REQUIRED_CHECKS`), `code-reviewer` on the final diff; the pull request says
  the admin runs `bootstrap.py github --apply` only after merge

**Checkpoint**: `AGENTS.md` is lean, every rule is mapped, and the two new checks run.

---

## Phase 2: Starting work (User Story 2, Priority: P2)

**Goal**: `scripts/start_work.py <issue>` starts work in one command or refuses before any change,
naming the rule (FR-011 to FR-018).

**Independent Test**: with `fake_github.py` and temporary repositories, a typed issue, a Phase
issue with a blocker, an issue without a Blast radius block, a planning issue and a dirty tree each
create the expected branch or stop with the expected message and change nothing (QS-4).

**Prerequisite**: a separate SPEC pull request amends 003's FR-019 ("no script creates the branch")
through `speckit-clarify`, merged before T028 (FR-018).

### Tests first

- [x] T025 [P] [US2] Write `scripts/test_start_work.py` per `contracts/start-work-cli.md`: refuses
  on uncommitted changes and (default mode) outside the `main` checkout; classifies planning issue
  (label and marker, before the `SPEC:` prefix), Phase issue, typed issue; refuses other issues and
  issues by outside authors; typed issue needs a Blast radius block and, when escalated, `## Plan`
  and a latest trusted `**Critical review:** approve` comment; Phase issue blockers refused unless
  `--acknowledge` names exactly the current set, with the exact option printed; planning issue
  runs the entry check; branch names match `pr_conventions.py`; existing branch or worktree folder
  is reported, not overwritten; exit 2 lists what was done; `--here` checks out in place
- [x] T026 [P] [US2] Update `scripts/test_blast_radius_rules.py` so the escalation rule names the
  `**Critical review:**` first line (R8)
- [x] T027 [US2] Run T025–T026 and record them failing

### Implementation

- [x] T028 [US2] Implement `scripts/start_work.py` (R8 steps 1–6, exit codes 0/1/2), reusing
  `blast_radius.py`, `roadmap_status.py` and `pr_conventions.py` readers
- [x] T029 [US2] Make `.agents/skills/start-work/SKILL.md` call `start_work.py`, keep the person's
  say-so before `--acknowledge` as judgment; the critical-review posting instructions (escalation
  rule in `AGENTS.md`, agent definitions) use the `**Critical review:**` first line; the
  `open-pull-request` skill says a Phase pull request with blockers still needs a person to add the
  `prerequisites-acknowledged` label
- [x] T030 [US2] Delete the start-work prose the command replaces, update `docs/rule-map.md`,
  document the command in `scripts/README.md`, add it to `scripts/toolkit-export.toml`; switch
  `scripts/test_agents_md_budget.py` to count up to the `## Where to find what` heading (FR-002),
  shown failing on a fixture with a long table first; replace the start-work sentence "There is no
  Git hook and no branch-creating script" and its guard in `scripts/test_blast_radius_rules.py` to
  match 003's amended FR-019
- [x] T031 [US2] Run the full suite and QS-4 on a scratch repository; Phase 2 wrap-up with
  `code-reviewer` on the final diff

**Checkpoint**: starting work is one command.

---

## Phase 3: Ready for a pull request (User Story 3, Priority: P3)

**Goal**: `scripts/pr_ready.py` checks the mechanical parts of "ready", and bootstrap's ruleset
requires up-to-date branches (FR-019, FR-020).

**Independent Test**: a branch behind `main`, an uncommitted file, an unpushed head and a failing
check each fail with their own message; a ready branch passes; bootstrap plans the up-to-date rule
(QS-5).

### Tests first

- [x] T032 [P] [US3] Write `scripts/test_repository_checks.py` per `contracts/pr-ready-cli.md`:
  runs the command list in order, stops at the first failure naming it, template-only steps only
  with `--template`, secret-scanner test reported as skipped without Node
- [x] T033 [P] [US3] Write `scripts/test_pr_ready.py`: one line per check; fails when
  `origin/main` is not an ancestor, when files are uncommitted, when `git ls-remote` differs from
  `HEAD` (shows both), when `repository_checks.py` fails; exit 0/1/2
- [x] T034 [P] [US3] Add tests in `scripts/test_bootstrap_github.py`: `new_ruleset` sets
  `strict_required_status_checks_policy: true`; `merge_ruleset` plans `false` or missing → `true`;
  `--check` reports it as drift; `--allow-weaken` never sets it to `false` (R10)
- [x] T035 [US3] Run T032–T034 and record them failing

### Implementation

- [x] T036 [US3] Implement `scripts/repository_checks.py` and make the "Repository tools" job in
  `.github/workflows/toolkit.yml` call it (passing `--template` when `is_template` is true)
- [x] T037 [US3] Implement `scripts/pr_ready.py` (R9)
- [x] T038 [US3] Implement the up-to-date rule in `scripts/bootstrap_github.py` (R10); note the
  admin `--apply` step in `docs/bootstrap.md`
- [x] T039 [US3] Make `.agents/skills/open-pull-request/SKILL.md` call `pr_ready.py`; delete the
  prose it replaces; update `docs/rule-map.md`, `scripts/README.md`,
  `scripts/toolkit-export.toml`
- [x] T040 [US3] Run the full suite and QS-5; Phase 3 wrap-up with `security-auditor` (ruleset
  change) and `code-reviewer` on the final diff

**Checkpoint**: "ready" is checked, and merge requires an up-to-date branch.

---

## Phase 4: Spec Kit checks and resuming (User Story 4, Priority: P4)

**Goal**: CI checks the Spec Kit artifacts, and resuming after a context reset is one command
(FR-022 to FR-027, FR-022a, FR-025a).

**Independent Test**: fixtures for a `plan.md` without recorded clarify, a `tasks.md` with an
implementation task before its test task, a mandatory hook removed, a `taskstoissues` skill and a
`plan.md` without its Blast radius section each fail with their own message; `work_status.py` and
`open_decisions.py` match the known state (QS-6).

### Tests first

- [x] T041 [P] [US4] Write `scripts/test_clarify_record.py`: adds `## Clarifications` with
  `- None (no questions, YYYY-MM-DD)` after the header block, or `- Skipped (spike, per user,
  YYYY-MM-DD)` with `--spike`; a second run changes nothing; without `--apply` prints only
- [x] T042 [P] [US4] Add tests in `scripts/test_check_spec_pr_phases.py` for `clarify-recorded`
  (added `plan.md` with no `## Clarifications` in `spec.md` fails, message names
  `clarify_record.py`) and `blast-radius-section` (added `plan.md`, or modified one whose base has
  the section, fails when the section is missing or not well formed by
  `blast_radius.classify_block`; older plans without the section pass; message names the
  `blast-radius-plan` skill)
- [x] T043 [P] [US4] Write `scripts/test_check_tasks_order.py`: fails when a story's first certain
  implementation task precedes its first certain test task (prints both IDs); warns on tasks it
  cannot classify (R6)
- [x] T044 [P] [US4] Write `scripts/test_spec_kit_hooks.py` and add tests in
  `scripts/test_agent_setup.py`: each toolkit-mandatory hook present, enabled and
  `optional: false`; no skill or extension with `taskstoissues` in its name (R11)
- [x] T045 [P] [US4] Write `scripts/test_work_status.py` and `scripts/test_open_decisions.py` per
  `contracts/resume-and-open-decisions-cli.md`: read-only output and `--json`; comment text only
  from trusted authors, printed as quoted data; one comment created, edited, deleted when empty;
  refuses with two marked comments (R12)
- [x] T046 [US4] Run T041–T045 and record them failing

### Implementation

- [x] T047 [US4] Implement `scripts/clarify_record.py` and `.agents/skills/clarify-record/SKILL.md`;
  register the mandatory `after_clarify` hook `clarify-record.ensure` in `.specify/extensions.yml`
- [x] T048 [US4] Implement `clarify-recorded` and `blast-radius-section` in
  `scripts/check_spec_pr_phases.py` and add both steps to `.github/workflows/spec-pr-phases.yml`
- [x] T049 [US4] Implement `scripts/check_tasks_order.py` and add its step to the "Spec and plan
  merge before tasks" job
- [x] T050 [US4] Implement `scripts/spec_kit_hooks.py`, use it in `scripts/agent_setup.py` and
  `scripts/test_roadmap_dependency_workflow.py` (replacing the test-only reader)
- [x] T051 [US4] Implement `scripts/work_status.py` and `scripts/open_decisions.py`
- [x] T052 [US4] Delete the prose these checks replace in `AGENTS.md` (including the
  `blast-radius.plan` hook instruction 003 kept in force), update `docs/rule-map.md`,
  `scripts/README.md`, `scripts/toolkit-export.toml`
- [x] T053 [US4] Run the full suite and QS-6 and QS-7; Phase 4 wrap-up with `code-reviewer` on the
  final diff

**Checkpoint**: every rule the spec lists as checkable is enforced (SC-004).

---

## Dependencies and execution order

- Phase 1 → Phase 2 → Phase 3 → Phase 4; each starts after the previous pull request merges.
- Phase 2 also waits for the SPEC pull request that amends 003's FR-019.
- Within a Phase: tests (written and shown failing) → implementation → prose deleted and rule map
  updated → full suite → reviews.
- In Phase 1, T001 comes first; T013 needs T010–T012; T014 needs T013; T015 needs T013.

## Parallel opportunities

- Phase 1 tests T002–T008 touch different files and can be written in parallel.
- T010, T011 and T012 are different skills; T019, T020 and T021 are different files.
- Phase 3 tests T032–T034 and Phase 4 tests T041–T045 can each be written in parallel.

## Implementation strategy

Phase 1 is the MVP: it delivers the short `AGENTS.md`, the rule map and the two new checks. Each
later Phase removes another block of prose behind a new command or check, and can ship on its own.
