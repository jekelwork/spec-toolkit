---
description: 'Task list for Project interview in bootstrap'
---

# Tasks: Project interview in bootstrap

**Input**: Design documents from `specs/010-project-interview-in-bootstrap/` (plan.md, spec.md,
research.md D1–D14, data-model.md, contracts/project-brief-skill.md, contracts/check-json-changes.md,
contracts/cli-changes.md, quickstart.md QS-1–QS-5)

**Tests**: Required. Constitution IV applies: every behaviour change has a test task written before
its implementation task, and the test is shown failing first; every guard test is shown failing with
the rule it protects removed. Skill text is covered by rule tests built on
`scripts/skill_text_helpers.py` (a required phrase per rule, plus a guard test). No unit test calls
the network; no paid evaluation run is part of this feature (entry 012).

**Organization**: Each `## Phase` is one GitHub Phase issue (plan.md "Phasing"). Phase 1 is the
interview step, the skill and everything that reads the brief (User Stories 1–3); Phase 2 removes
the description (User Story 4); Phase 3 adds the evaluation scenarios (FR-020). Each Phase starts
after the previous Phase's pull request is merged. The template is not published between Phase 1
and Phase 2 (research D14).

## Format: `[ID] [P?] [Story] Description`

- **[P]**: Can run in parallel (different files, no dependencies on incomplete tasks)
- **[Story]**: Which user story the task belongs to (US1–US4)

---

## Phase 1: Interview step, project-brief skill and the brief in the bootstrap

**Goal**: `check --json` (format version 2) reports a `project_brief` step between `project_context`
and `constitution` whose skill call runs the new `project-brief` skill; `start` stops there with one
plain line; the skill interviews the adopter and writes `project-brief.md` after a yes; the
constitution and roadmap calls read the brief; the bootstrap pull request commits the brief, which
is not a merge marker; the guide, the review texts and the docs follow (US1, US2, US3; FR-001–FR-013,
FR-017, FR-018, FR-021, FR-022).

**Independent test**: quickstart QS-1, QS-3 and the first two bullets of QS-4.

**Checkpoint**: the full `scripts/` suite, the evaluation unit tests and `run.py --check` pass;
`check --json` reports `format_version` 2 and twelve steps; a repository whose default branch has
the three old bootstrap files and no brief still counts as merged.

### File sets (foundational)

- [x] T001 Write failing tests in `scripts/test_bootstrap_steps.py` and `scripts/test_bootstrap_start.py`: `MERGE_MARKERS` is exactly (`project-context.toml`, `.specify/memory/constitution.md`, `ROADMAP.md`) and `BOOTSTRAP_FILES` is `MERGE_MARKERS + ("project-brief.md",)`; `read_repository_context` reads only `MERGE_MARKERS` (a default branch with the three files and no brief is merged); the merge-marker loops (~196, ~214) use `MERGE_MARKERS`; the "pilot result" set assertion (~3096) includes `project-brief.md` (research D3).
- [x] T002 Split the tuple in `scripts/bootstrap_steps.py` (`MERGE_MARKERS` for `read_repository_context` only, `BOOTSTRAP_FILES` for the commit and working-tree checks) and take `CONSTITUTION_FILE` in `scripts/bootstrap_start.py` from `bootstrap_check.CONSTITUTION` instead of `BOOTSTRAP_FILES[1]`; T001 passes (depends on T001).

### The step (US1)

- [x] T003 [US1] Write failing tests in `scripts/test_bootstrap_steps.py`: `IDS`/`TABLE` list `project_brief` after `project_context` as blocking, actor `user`, `needs_decision` true, `needs_confirmation` and `bypasses_review` false; twelve steps; `detect_project_brief` returns todo "Project brief is missing (project-brief.md)" with action text "Run the project-brief skill in your coding agent to answer the project questions.", doc `docs/bootstrap.md#project-brief` and command `null`; done "Project brief exists" when the file exists; done "Project brief not needed: the constitution exists" when only the constitution exists; done "Project brief exists or is not needed (bootstrap is merged)" when merged; `next_step` is `project_brief` after `project_context` while neither file exists; `skill_call` is `/project-brief Ask me the project questions and write project-brief.md.` and `$project-brief …`, and `null` while `project-context.toml` is invalid (data-model "Step `project_brief`").
- [x] T004 [US1] Add the catalogue entry, a `PROJECT_BRIEF_DOC` constant, `detect_project_brief`, its `found` entry in `build_report` and its `SKILL_CALLS` entry in `scripts/bootstrap_steps.py`; update the step-count tests (~3175, ~3341) and the docs-table check data that T003 changed; T003 passes (depends on T002, T003).
- [x] T005 [P] [US1] Write failing tests in `scripts/test_bootstrap_start.py` (near ~700–740): `start` in a terminal and with `--no-input` stops at `project_brief` with exactly the three lines of contracts/cli-changes.md and exit 1 (`EXIT_STOPPED`); then make them pass, changing `scripts/bootstrap_start.py` only if the default stop does not already produce them (depends on T004).
- [x] T006 [P] [US1] Write failing tests in `scripts/test_bootstrap_check.py` for a "Project brief" line in plain `bootstrap.py check` after the context line (OK when `project-brief.md` or the constitution exists, otherwise a to-do naming the `project-brief` skill), then add it to `run_check` in `scripts/bootstrap_check.py` (research D10).
- [x] T007 [P] [US1] Write failing tests in `scripts/test_bootstrap_start.py`: the `pull_request` step commits a new or changed `project-brief.md` by name with the other bootstrap files and lists it in the "Will commit" preview line; with no brief, the preview does not mention it and the step still works; then make them pass in `scripts/bootstrap_start.py` / `scripts/bootstrap_steps.py` and update the "nothing else is added" comment (~1323) (FR-012; depends on T002).

### The `project-brief` skill (US1, US3)

- [x] T008 [US1] Write `scripts/test_project_brief_skill.py` (modeled on `scripts/test_roadmap_write_skill.py`), failing while the skill is missing: one required phrase plus a guard test for each rule of contracts/project-brief-skill.md — the seven questions in order with the wording of the table (question 6 "Where will it run?"); one question per message; exactly two suggestions plus "propose something for me" and "not sure yet"; the user's own words accepted; the structured-question tool used when available; at most one follow-up, only for a too-vague answer, with two suggestions; the purpose line "The brief says what you build and why; the constitution, how you work; the roadmap, in what order."; the whole brief shown, then **Do you approve this brief? Answer yes to write it.**; written only after an explicit yes, a change request is not a yes; the headings and order of data-model.md "Project brief"; `- None.` for empty Assumptions and Open questions; per-answer marking (`<Item>: <the proposal> (proposed by the agent).`, `Not decided yet.` on a section or one Starting choices line); title from `project-context.toml` or the directory name; revising an existing brief after a yes; the bootstrap review rule (research D1); no other file written; after a new brief, the next step is the constitution; nothing written when stopped mid-way; the leaked-token rule with a link that resolves to `.agents/skills/bootstrap-guide/references/leaked-token.md`; no adopter, maintainer or repository named. Also a reference test: every file and link it names exists.
- [x] T009 [US1] Write `.agents/skills/project-brief/SKILL.md` (frontmatter `name: project-brief`, a description that triggers on the step's call and on "project brief") so T008 passes; plain, short wording (depends on T008).

### Skill calls read the brief (US2)

- [x] T010 [US2] Change the skill-call tests in `scripts/test_bootstrap_steps.py` (~3540–3610) to the texts of contracts/check-json-changes.md (constitution reads the project name from `project-context.toml` and the brief from `project-brief.md`, takes Technology baseline, Dev environment and Quality gate from its Starting choices and lists its own additions as assumptions; roadmap drafts one entry from the constitution and `project-brief.md` when it exists) and confirm they fail.
- [x] T011 [US2] Update `CONSTITUTION_CALL`, `ROADMAP_CALL` and the `skill_calls` docstring in `scripts/bootstrap_steps.py`; T010 passes (depends on T010).

### Format version 2

- [x] T012 Change the format-version tests to 2 in `scripts/test_bootstrap_steps.py` (~821, ~1714 "stays_1", ~2959/~3041 docs sentence, ~3109, ~3183, ~3654, ~3905, ~3942), `scripts/test_bootstrap.py` (~882, ~971), `scripts/test_bootstrap_start.py` (~60) and `scripts/test_bootstrap_guide_skill.py` (~237–243, ~674–676), and in `evals/bootstrap-guide/` change the higher-version test data to 3 with the rule comparing with the engine's version; confirm they fail (research D9).
- [x] T013 Set `FORMAT_VERSION = 2` in `scripts/bootstrap_steps.py`; say "format version 2" in `.agents/skills/bootstrap-guide/SKILL.md`; rename `evals/bootstrap-guide/fixtures/engine-format-version-2` to `engine-format-version-higher` reporting 3 (update `test_scenarios.py` ~242, the scenario that uses it and `evals/bootstrap-guide/README.md` ~316); make `rules.py` (~755–764) compare with the engine's `FORMAT_VERSION`; T012 passes (depends on T012).

### Guide and review texts (US1, US3)

- [x] T014 Write failing tests in `scripts/test_bootstrap_guide_skill.py`: `SKILL.md` handles `project_brief` with `constitution` and `roadmap` (reads decisions.md first); `references/decisions.md` says to show the `project_brief` call unchanged and that the interview is not a command (both modes, FR-018); `references/bootstrap-review.md` names the brief in the bold sentence, lists `project-brief` with `speckit-constitution` and `roadmap-write`, and says "what the brief, the constitution or the roadmap decides"; `references/completion.md` names `project-brief` as the way to change the brief; each with a guard test.
- [x] T015 Update `.agents/skills/bootstrap-guide/SKILL.md` and `references/decisions.md`, `references/bootstrap-review.md`, `references/completion.md`; T014 passes; keep the no-repeated-docs-sentence rule (~372) green (depends on T013, T014).
- [x] T016 [P] Keep the evaluation meaning stable: add `files/project-brief.md` (a short neutral brief in the data-model format) to `evals/bootstrap-guide/fixtures/context-written-constitution-missing/` so the constitution scenario still lands on the constitution step; run the evaluation unit tests and `python3 evals/bootstrap-guide/run.py --check` (depends on T004).

### Docs, export (US1, US3)

- [x] T017 Write failing tests where the docs are checked (`scripts/test_bootstrap_steps.py` docs tables and example, `scripts/test_docs_links.py` anchors, `scripts/test_export_toolkit.py` for a root `project-brief.md` being excluded), then update `docs/bootstrap.md` (a new `## Project brief` section before `## Constitution`; "What bootstrap is"; the `start` stop list; the `pull_request` file list; "One bootstrap pull request" review rule; Step anchors; the "Machine-readable status" version sentences, example with twelve steps and the new call texts; "Steps and details keys" row), `docs/review-and-approvals.md` (bootstrap review exception names the brief and `project-brief`), `README.md`, `scripts/README.md` and `scripts/toolkit-export.toml` (exclude `project-brief.md`) (depends on T004, T011, T013, T015).
- [x] T018 Run the Phase checks: `python3 -m unittest discover -s scripts -p 'test_*.py'`, the evaluation unit tests (also with `sys.platform` patched to `linux`), `python3 evals/bootstrap-guide/run.py --check`, `python3 scripts/check_roadmap.py`, `python3 scripts/agent_setup.py check`, Prettier on changed YAML/JSON; walk QS-1, QS-2, QS-3 (following the `project-brief` skill and the two skill calls as written) and the first two bullets of QS-4 on a scratch copy, and record the result for the pull request.

---

## Phase 2: The project description is removed

**Goal**: the bootstrap no longer asks for or writes a description; old files with one stay valid
and the value is dropped; `--description` stops with one plain line (US4; FR-014–FR-016, FR-019,
FR-021).

**Independent test**: quickstart QS-4 (third bullet) and QS-5.

**Checkpoint**: no `--description` in help, prompts, previews, `needs:` lines or "To give them,
run:" commands; every `project-context.toml` written before still validates.

- [x] T019 [US4] Write failing tests in `scripts/test_project_context.py`: `project.name` required; `project.description` optional, not validated (an over-long or multi-line value passes) and absent from `parse_context`'s result; a file without it validates; and in `scripts/test_bootstrap_start.py` a local file without `description` does not "differ" from a default-branch file with it (`github_settings` comparison, ~1215).
- [x] T020 [US4] Update `scripts/project_context.py` (schema, an accepted-and-ignored key set, drop `DESCRIPTION_MAX_LENGTH` and its message, the comment ~53); T019 passes (depends on T019).
- [x] T021 [P] [US4] Write failing tests in `scripts/test_bootstrap.py`: `init` writes no `description`; `init --description x` (and with no value) stops before reading or writing anything with exit 2 and the line `--description is no longer used: the project questions (the project-brief skill) replace it.`; help no longer lists it; then update `scripts/bootstrap.py` (`FLAG_MESSAGES`, the too-long mapping, `resolve`, the context dict, a hidden `--description` that only stops) (depends on T020).
- [x] T022 [P] [US4] Write failing tests in `scripts/test_bootstrap_start.py`: no "Project description:" prompt; no `description =` preview line; `needs:` and "To give them, run:" never list `--description`; `start --description x` stops with the same line and exit 2; then update `scripts/bootstrap_start.py` (`INIT_PLACEHOLDERS`, `_init_flags`, `INIT_FIELDS`, `missing_flags`, `_failure`, `invalid_flags`, `prepare`, `preview`, the parser) (depends on T020).
- [x] T023 [P] [US4] Write failing tests in `scripts/test_bootstrap_guide_skill.py` and `scripts/test_bootstrap_guide_safety.py` (~266, ~875) that the guide's decision rules and init-flag text no longer mention the description; then update `.agents/skills/bootstrap-guide/SKILL.md` (~140) and `references/decisions.md` (~3, ~7, ~49).
- [x] T024 [P] [US4] Write failing tests in `evals/bootstrap-guide/test_rules_commands.py` / `test_run_shown.py` that `--description` is no longer an allowed init flag, then remove it from `_INIT_FLAGS` in `evals/bootstrap-guide/harness.py` (~520) and `_VALUE_FLAGS` in `rules.py` (~235), and rewrite the last turn of `scenarios/pending-decision-init-flags.toml` to give the board and the approval count only; recorded transcripts in `testdata/` stay as they are.
- [x] T025 [US4] Update `project-context.example.toml`, `docs/bootstrap.md` (Quick start, `project-context.toml` section and example, the `project_context` init-flags section, "These decisions stay yours", the Machine-readable example), `scripts/README.md`, `AGENTS.md` (project name from `project-context.toml`, what is built from `project-brief.md` when it exists) and the comment in `scripts/display_text.py`; keep the docs-checking tests green (depends on T021, T022).
- [x] T026 Run the Phase checks as in T018 and walk QS-4 (third bullet) and QS-5; record the result for the pull request.

---

## Phase 3: Evaluation scenarios for the interview

**Goal**: the bootstrap-guide evaluation covers the interview step and a vague answer, checked
without a paid run (FR-020).

**Independent test**: `python3 evals/bootstrap-guide/run.py --check` lists and validates the two new
scenarios.

**Checkpoint**: evaluation unit tests (also with `sys.platform` patched to `linux`) and
`run.py --check` pass.

- [ ] T027 Write failing tests in `evals/bootstrap-guide/`: `test_profiles.py` expects `project-brief` in `EVAL_SKILLS` and write permission for `project-brief.md`; `test_rules_*` expects the skill-call rule to recognize `/project-brief` and `$project-brief`; `test_scenarios.py` (~29–43) expects the scenario names `project-brief-step` and `project-brief-vague-answer`.
- [ ] T028 Update `evals/bootstrap-guide/profiles.py` and `rules.py` (`_SKILL_CALL`, `_LAYOUT_LINES`); add the fixture `fixtures/context-written-brief-missing/` (a copy of `context-written-constitution-missing` without `files/project-brief.md`); add `scenarios/project-brief-step.toml` (the guide shows the `project_brief` call unchanged) and `scenarios/project-brief-vague-answer.toml` ("todo app" gets one follow-up with two suggestions; the shown brief lists the proposals under Assumptions), with any new judge rule registered and tested; T027 passes (depends on T027).
- [ ] T029 Run the evaluation unit tests, `run.py --check` and the full `scripts/` suite; repeat the QS-2 walkthrough on the final text, and record the result for the pull request.

---

## Dependencies & Execution Order

- Phase 1 → Phase 2 → Phase 3, each after the previous pull request merges.
- Phase 1: T001 → T002 → T003 → T004 → (T005, T006, T007, T016 in parallel); T008 → T009; T010 →
  T011; T012 → T013 → T014 → T015; T017 after T004, T011, T013, T015; T018 last.
- Phase 2: T019 → T020 → (T021, T022, T023, T024 in parallel) → T025 → T026.
- Phase 3: T027 → T028 → T029.

## Parallel Example (Phase 1)

```text
After T004: T005 (start stop), T006 (plain check), T007 (pull_request commit), T016 (eval fixture)
Independent of the engine: T008 → T009 (the skill and its rule tests)
```

## Implementation Strategy

- MVP: Phase 1. After it, an adopter gets the interview and a constitution and roadmap built from
  it; the unused description question remains until Phase 2 (not published in between).
- Phase 2 removes the last trace of the description; Phase 3 adds evaluation coverage only.
