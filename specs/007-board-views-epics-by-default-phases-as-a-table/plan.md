# Implementation Plan: Board views: Epics by default, Phases as a table

**Branch**: `111-spec-007-create-and-approve-spec-and-plan` | **Date**: 2026-12-03 | **Spec**: [spec.md](spec.md)

**Input**: Feature specification from `specs/007-board-views-epics-by-default-phases-as-a-table/spec.md`

## Summary

Two small changes that make the board readable.

Phase 1 (titles, US1): one helper builds the Phase title `<ID> · Phase <N>: <name>` from the feature directory's roadmap prefix, and both syncs use it (the roadmap sync for the provisional Phase 1, the Phase sync for `tasks.md` Phases). The existing update path retitles open Phase issues; the dry-run update line also shows the new title. The branch and pull request checks already accept the new form (research D1), so they only get tests. The closed-provisional-Phase-1 check matches both forms (D3).

Phase 2 (views, US2 and US3): `bootstrap.py github` reads the board's views with the board query it already makes and plans a new last area, `Views`: create `Epics` (board by Status, sorted by `Roadmap order`) and `Phases` (table grouped by parent Epic) when missing, and delete GitHub's default view (`View 1` with no filter, sort or grouping) when every other view is a toolkit view, so `Epics` opens first unless `Phases` comes before it (D4, recorded on a scratch board; D5). A view is recognised by name and never changed. "`Epics` not first" is a note printed once after an apply that created `Epics` behind another view, never drift (the API does not show the tab order). Because the views are ordinary plan lines, `github --check`, `check` and `start` pick them up with no new step or `check --json` field (D6); `start` only learns to carry the notes to after `Done: github_settings: …`. The guide passes on the notes; the docs describe the views and the manual fallback.

## Technical Context

**Language/Version**: Python 3.11+, standard library only.

**Primary Dependencies**: none new. `gh api` (REST view create) and `gh api graphql` (board read, view delete) through the existing runner.

**Storage**: N/A.

**Testing**: `unittest` in `scripts/`: `test_sync_roadmap_issues.py` (provisional title), `test_sync_task_issues.py` (Phase titles, retitle dry-run line, closed provisional Phase 1), `test_pr_conventions.py` (both title forms, GitHub's suggested branch, the ID never read as a Phase number), `test_bootstrap_github.py` (views read, plan lines, GitHub's default view, note in each mode, `Views` applied last, refused call with the scope hint, missing built-in field), `test_bootstrap_start.py` (both notes left out of the preview and digest, printed after `Done: github_settings: …`), `test_bootstrap_steps.py` / `test_bootstrap_check.py` (`github_settings` counts view lines; `check --json` unchanged), `test_bootstrap_guide_skill.py` (reference test for the guide sentence). Fakes gain a `views` list and the REST create and GraphQL delete calls.

**Target Platform**: the maintainer's or adopter's machine with `gh`; GitHub Actions (ubuntu) for the tests.

**Project Type**: CLI tooling, workflows' scripts and a skill inside the toolkit (all published).

**Performance Goals**: no extra GitHub call in `check` or `github` reads (the views come with `BOARD_QUERY`); an apply on a fresh board makes four more calls (one field-id read, two creates, one delete).

**Constraints**: `check --json` gets no new field and its format version does not change; `github --check` exit codes unchanged; existing views never changed; published text stays neutral; no new board field; Status options and status-sync rules unchanged.

**Scale/Scope**: Phase 1 about 20 lines of code and 100 lines of tests plus quoted-title updates in 5 documents; Phase 2 about 140 lines of code, 300 lines of tests, one guide sentence and two documentation sections.

## Constitution Check

| Principle | Status |
| --- | --- |
| I. Toolkit scope | Pass: helps every adopter's board; nothing repository-only enters published files. |
| II. Spec-driven | Pass: planned entry 007; this spec and plan merge before tasks. |
| III. Traceable work | Pass: Phase issues still one per `tasks.md` Phase, created by the syncs; only their titles change. |
| IV. Quality gate | Pass: test tasks before each implementation task; guard tests for the title rule and "never change an existing view"; reference test for the guide; walkthroughs in `quickstart.md`. |
| V. Security | Pass: no workflow, permission, token or trigger change. Bootstrap uses the user's existing `gh` login with the `project` scope it already needs; no `security-auditor` pass required. |
| VI. Neutrality | Pass: view names and notes are generic. |
| VII. Git workflow | Pass: issue-backed branches per Phase. |

Re-checked after design: no violations.

## Project Structure

### Documentation (this feature)

```text
specs/007-board-views-epics-by-default-phases-as-a-table/
├── plan.md
├── research.md
├── data-model.md
├── quickstart.md
├── contracts/
│   ├── phase-titles.md
│   └── github-output.md
└── tasks.md             # generated on the Phase 1 branch after this PR merges
```

### Source Code (repository root)

```text
scripts/
├── roadmap_issues.py          # phase_title(roadmap_id, number, name) helper; provisional_phase_title uses it
├── sync-roadmap-issues.py     # unchanged call, new title through provisional_phase_title
├── sync-task-issues.py        # Phase titles with the roadmap ID; dry-run title line; closed Phase 1 check
├── pr_conventions.py          # unchanged code; tests only
├── bootstrap_github.py        # BOARD_QUERY reads views and field databaseIds; Views area; notes; scope hint
├── bootstrap_start.py         # carries the notes to after `Done: github_settings: …`
├── bootstrap_steps.py         # github_settings already counts plan lines; only the area list in its title
└── test_*.py                  # see Testing
.agents/skills/bootstrap-guide/references/board.md   # one sentence about the notes
docs/bootstrap.md, scripts/README.md, docs/spec-workflow.md, AGENTS.md   # title form and views
```

**Structure Decision**: Existing scripts only; no new module.

## Phases

1. **Phase 1: Phase titles with the roadmap ID** (US1; FR-001 to FR-006). Tests first for each title case, the dry-run title line, the closed provisional Phase 1 and both title forms in `pr_conventions`; then the helper and the two syncs; then the documents and tests that quote `Phase 1: Kickoff`. Walkthroughs W1–W4.
2. **Phase 2: Board views in bootstrap** (US2, US3; FR-007 to FR-014). Tests first for the views read, each row of the data model's state table, `Views` applied last, the refused call, the drag note after an apply that created `Epics` behind another view, the missing-field note after the apply, both notes in `start`, and `check --json` unchanged; then `bootstrap_github.py` and `bootstrap_start.py`; then the guide sentence with its reference test and the docs. Walkthroughs W5–W14 on a scratch board.

Phase 2 edits `bootstrap_github.py`, `bootstrap_start.py` and the guide's board reference, which roadmap entries 001, 004, 005 and 011 also touch (001, 004 and 011 are done; 005 is not started); merge whichever is first and update the other from `main`.

## Complexity Tracking

None.
