# Implementation Plan: Board auto-add workflow in bootstrap

**Branch**: `155-spec-011-create-and-approve-spec-and-plan` | **Date**: 2026-11-29 | **Spec**: [spec.md](spec.md)

**Input**: Feature specification from `specs/011-board-auto-add-workflow-in-bootstrap/spec.md`

## Summary

Report the board's built-in "Auto-add to project" workflow like the two board workflows the engine
already reads, and turn "it is off" (or "not found in the board's list") into a manual to-do with
the repository and the filter. The engine already asks GitHub which board workflows are on
(`load_board_workflows`, one GraphQL query) and turns the answer into the `board_workflows` step.
The plan adds the workflow's name to that one read, tells a name that is missing from a successful
answer ("not listed") apart from a read error, extends the step's decision table so one board
visit covers every workflow that needs action (spec clarification: no new step), prints the state
and the to-do from `bootstrap.py github` as lines that start with `Board workflow` (not `Manual
step`), which `bootstrap.py start` is changed to keep out of its confirmed preview (so its digest
cannot change) and to print after the apply, and edits the guide skill's "Board settings"
section. `check --json` gets one more key in `details.workflows` and a `details.not_listed` list;
`format_version` stays 1.

Two Phases. Phase 1 is the engine, the documentation sentences and tests that quote the changed
text, and the sync tolerance test (US1, US3). Phase 2 is the guide skill, its guards and the pilot
walkthrough (US2). Implementation starts after roadmap entry 004 finishes (it refactors
`bootstrap.py` and shortens the guide skill); this plan names the seams it builds on and what to
re-check when 004's Phase 2 and Phase 3 land (research D10).

## Technical Context

**Language/Version**: Python 3.11+, standard library only (constitution Technology Baseline).

**Primary Dependencies**: none new. The read uses the `gh api graphql` call the engine already
makes (`BOARD_WORKFLOWS_QUERY`).

**Storage**: N/A. Nothing is remembered between runs (spec edge case).

**Testing**: `unittest` in `scripts/`: `test_bootstrap_github.py` (the read, the `github` output
per mode), `test_bootstrap_steps.py` (the step's decision table), `test_bootstrap_start.py` (the
preview and digest stay unchanged; the to-do after the apply), `test_bootstrap_guide_skill.py` and
`test_bootstrap_guide_safety.py` (the guide's text and the quoted titles),
`test_sync_roadmap_issues.py` and `test_project_board.py` (FR-013). The fakes (`FakeGitHub`,
`workflows_world`) gain the new workflow (`PILOT_WORKFLOWS` stays as recorded); the default fixtures keep it on so the
positional assertions in `test_bootstrap_start.py` (~2564, ~2616, ~2626) stay as they are.

**Target Platform**: the maintainer's or adopter's machine with `gh`; GitHub Actions (ubuntu)
for the unit tests.

**Project Type**: CLI tooling and a skill inside the toolkit repository (both published).

**Performance Goals**: no extra GitHub call in `check` (same query); one extra query in
`bootstrap.py github` and therefore two in `start`'s `github_settings` step (preview and apply) (research D6).

**Constraints**: engine changes are additive to `format_version` 1; `github --check` exit codes
stay as they are; `start`'s preview and confirm digest stay as they are; the API cannot set the
workflow or read its repository and filter, so nothing claims either; the existing manual line for
"Pull request linked to issue" keeps its wording (FR-017); published text names no adopter and no
issue of this repository.

**Scale/Scope**: about 80 lines of engine code, about 200 lines of tests, an edit of one skill
paragraph plus one short paragraph (about 120 words), seven documentation, skill and test places
that quote text that changes (research D7), one contract note.

## Constitution Check

*GATE: Must pass before Phase 0 research. Re-checked after Phase 1 design: still passes.*

| Principle | Check | Result |
| --- | --- | --- |
| I. Toolkit Scope | The step serves every adopter whose board has the workflow off or missing from its list; nothing is specific to this repository. | Pass |
| II. Spec-Driven Development | Entry 011 is `planned`; spec and plan go in their own PR; `tasks.md` is generated on the Phase 1 branch after the merge. | Pass |
| III. Traceable Work Tracking | Two Phases become two Phase issues through the roadmap sync; no `T###` issues. | Pass |
| IV. Quality Gate | Each behaviour change gets a failing test first (decision table, `github` output per mode, `start` preview and digest, `check --json` keys, sync tolerance); the guard tests for the skill text must fail when the text is removed (research D8); the guide change gets a reference test and a recorded pilot walkthrough (quickstart.md). | Pass |
| V. Security | No new secret, token scope, workflow or trigger. The read uses the board scope the check already needs; no value is printed. No `security-auditor` pass is required. | Pass |
| VI. Neutrality | Engine text, skill text and documentation name no adopter and no issue of this repository. The two documentation sentences that name this repository's roadmap entry are replaced, which removes an existing violation. | Pass |
| VII. Git Workflow | Issue-backed branches, maintainer-approved commits, 0 required approvals. | Pass |
| Technology Baseline | Stdlib Python only. | Pass |

## Project Structure

### Documentation (this feature)

```text
specs/011-board-auto-add-workflow-in-bootstrap/
├── plan.md              # This file
├── research.md          # Phase 0: decisions D1-D10
├── data-model.md        # Phase 1: the workflow states and the step's decision table
├── quickstart.md        # Phase 1: validation scenarios and the pilot walkthrough
├── contracts/
│   ├── check-json-changes.md   # additions to the 001/004 check --json contract
│   └── github-output.md        # lines `bootstrap.py github` prints, per mode
├── checklists/requirements.md
└── tasks.md             # NOT created here (generated on the Phase 1 branch)
```

### Source Code (repository root)

```text
scripts/
├── bootstrap_github.py        # BOARD_WORKFLOWS and the not-listed result; run_github prints the block
├── bootstrap_steps.py         # detect_board_workflows: the extended decision table
├── bootstrap_start.py         # GitHubSettingsAction: filters the `Board workflow` lines out of the
│                              #   preview (digest) and prints the to-do lines in after_done
├── fake_github.py             # unchanged unless a test needs a new switch (FR-013 uses seeded items)
├── test_bootstrap_github.py   # read, not-listed, and github output per mode; PILOT_WORKFLOWS, FakeGitHub
├── test_bootstrap_steps.py    # decision table; workflows_world default; the quoted `done` title (~1453)
├── test_bootstrap_start.py    # preview and digest unchanged; the to-do after the apply (~2564-2626)
├── test_bootstrap_guide_skill.py   # reference test additions
├── test_bootstrap_guide_safety.py  # phrase guards; the quoted `done` title (~687)
├── test_sync_roadmap_issues.py, test_project_board.py   # an item auto-add put on the board first
.agents/skills/bootstrap-guide/SKILL.md   # "Board settings": edit the manual paragraph, add one
docs/bootstrap.md          # the sentence about the engine not reporting this workflow (~259), the
                           #   quoted `done` title and the `details` row (~1176-1182)
scripts/README.md          # the same sentence (~597)
```

**Structure Decision**: no new module. The read and the decision stay where the two existing
workflows already are, so entry 004's refactor moves them as one unit. The existing manual line
for "Pull request linked to issue" is not touched (FR-017).

## Phases

### Phase 1: Engine, documentation sentences and sync tolerance (US1, US3)

1. First task: a recorded read of a brand-new board (never-configured auto-add, then off after a
   toggle) to confirm what GitHub returns for the workflow's name; update the `PILOT_WORKFLOWS`
   fixture and research D1 from it. The "not listed" rows of the decision table stay either way;
   the recording decides how common the case is.
2. Tests first (each shown failing): `load_board_workflows` returns three keys and tells a missing
   name from a read error; the decision table in data-model.md (every row); `check --json`
   carries `details.workflows["Auto-add to project"]` and `details.not_listed`, and every existing
   field is unchanged (`format_version` 1); `github` prints the block in each of its four modes
   (research D6, contracts/github-output.md) and its exit codes do not change; `start`'s preview
   and digest are the same with the workflow on, off and not listed, and its after-apply output
   prints the to-do line when needed.
3. Implement `BOARD_WORKFLOWS`, the not-listed marker, `detect_board_workflows`, the `run_github`
   block and the `GitHubSettingsAction` filter (a third prefix, `Board workflow`) and its
   `after_done` lines.
4. FR-013: tests that an Epic, a planning issue and a Phase issue that auto-add put on the board
   first count as "already on the project" in the sync, on both paths (already visible; refused,
   then visible); fix only if a test shows a gap.
5. FR-016: update the places that quote text this change makes false, with their tests, in the same
   change (research D7): the "do not report this workflow yet" sentences in `docs/bootstrap.md` and
   `scripts/README.md` (they also name this repository's roadmap entry), the `details` row and the
   quoted `done` title in `docs/bootstrap.md` (Machine-readable status), the same title in
   `.agents/skills/bootstrap-guide/SKILL.md`, and the two tests that assert it
   (`test_bootstrap_steps.py`, `test_bootstrap_guide_safety.py`), plus the contract note that
   replaces the 001 rule for `done`. The existing manual line wording (and the tests and docs that
   quote it) is not changed (FR-017).

### Phase 2: Guide skill and pilot walkthrough (US2)

1. Tests first: reference test (the text names only `board_workflows`, commands and doc anchors
   that exist) and phrase guards in `test_bootstrap_guide_safety.py`, each shown failing with its
   text removed, including a guard that the "Pull request linked to issue" instruction is
   conditional on that workflow being the one that is off, and a guard that the Status check fires
   when that workflow is `true` (state `done`, or `manual` with it on).
2. Edit the existing `manual` paragraph of "Board settings" (it says `manual` always means "Pull
   request linked to issue") to branch on `details.workflows` (which workflow is `false`, or
   listed in `details.not_listed`), and add the auto-add instruction: edit the existing workflow
   (never create another), choose this repository, set `is:issue is:open`, reply when done;
   re-run `check --json`; say so if it is still off or not found. The existing Status check
   (today raised only when `board_workflows` is `done`) is raised once, after the settings are
   applied, whenever "Pull request linked to issue" is `true`, so it also fires when that workflow
   is on and auto-add is the one to do. Keep the addition short.
3. Run the pilot walkthrough (quickstart.md, scenarios W1-W9) on a scratch repository and board,
   and record it in the implementation pull request.

## Complexity Tracking

No constitution violations to justify.
