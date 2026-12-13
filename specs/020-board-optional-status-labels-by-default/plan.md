# Implementation Plan: Board optional, status labels by default

**Branch**: `298-spec-020-create-and-approve-spec-and-plan` | **Date**: 2026-12-13 | **Spec**: [spec.md](spec.md)

**Input**: Feature specification from `specs/020-board-optional-status-labels-by-default/spec.md`

## Summary

Give every Epic and Phase one `status: …` label, derived by the rules that already set the board
Status, and written with the workflow's own `GITHUB_TOKEN`. Then make the board optional: a missing
`[github_project]` section in `project-context.toml` means "no board", `start` asks one question
with No as the default, and the board steps (owner question, board creation, credential, board
workflows, views) disappear from the default path.

The status sync (`scripts/sync-project-status.py`) gets a label output next to its board output
from the same rules (research D3). Its workflow splits into a `labels` job (issue write, no
secrets, checkout only) and a `board` job (issue read, board secrets), and neither runs for an
untrusted fork pull request (D5). The roadmap and Phase issue syncs create new Epics and Phases
with `status: planned` (a `needs-info` Epic with `status: backlog`) and reconcile labels for the issues they close or reopen (D4). A unit test
scans the workflows so no workflow can start on, or test for, a status label (D6).
`roadmap_status.py` shows the label instead of reading the board (D8). `check --json` stays at
format version 2 (D7).

Two Phases. Phase 1 adds the labels and their security rules and works on this repository, which
keeps its board. Phase 2 makes the board optional in the bootstrap, the guide and the docs.

## Technical Context

**Language/Version**: Python 3.11+, standard library only (constitution Technology Baseline);
GitHub Actions workflow YAML.

**Primary Dependencies**: none new. Labels use the `gh issue edit --add-label/--remove-label` and
`gh label create` calls the scripts already make.

**Storage**: GitHub issue labels; `project-context.toml` (the `[github_project]` section becomes
optional).

**Testing**: `unittest` in `scripts/`: `test_sync_project_status.py` (derivation table, label
reconcile, flags, token routing, foreign labels, non-roadmap issues), new
`test_workflow_status_labels.py` (FR-007 and the job split, FR-008, FR-021, FR-022),
`test_sync_roadmap_issues.py` and `test_sync_task_issues.py` (first label, state-change labels with
`--skip-project`), `test_roadmap_status.py` (column, key, FR-016/FR-020 results),
`test_project_context.py`, `test_bootstrap.py`, `test_bootstrap_start.py`,
`test_bootstrap_steps.py`, `test_bootstrap_github.py`, the guide's `test_bootstrap_guide_skill.py`
and `test_bootstrap_guide_safety.py`, and the offline eval scenario tests in
`evals/bootstrap-guide/`. `fake_github.py` already handles `--add-label` and `--remove-label`; it
gains `gh label list` and `gh label create`.

**Target Platform**: GitHub Actions (ubuntu) and the adopter's or maintainer's machine with `gh`.

**Project Type**: CLI tooling, workflows and a skill inside the toolkit repository (all published).

**Performance Goals**: no extra GitHub call per issue when the label is already right; one
`gh issue edit` per issue whose label changes.

**Constraints**: `format_version` stays 2; completion stays "Epic closed as completed"; labels are
never an input (FR-020); the label job holds no secret (FR-008); published text names no adopter
or issue of this repository (constitution VI); no paid eval run.

**Scale/Scope**: about 250 lines of script changes, one workflow rewritten into two jobs, about
500 lines of tests, edits in about 12 documentation and skill files.

## Constitution Check

*GATE: Must pass before Phase 0 research. Re-checked after Phase 1 design: still passes.*

| Principle | Check | Result |
| --- | --- | --- |
| I. Toolkit Scope | Every adopter gets a simpler default bootstrap; this repository keeps its board through its own configuration, nothing specific to it is published. | Pass |
| II. Spec-Driven Development | Entry 020 is `planned`; spec and plan go in their own PR; `tasks.md` is generated on the Phase 1 branch after the merge. | Pass |
| III. Traceable Work Tracking | Two Phases become two Phase issues through the roadmap sync; labels add a view and change no issue the syncs create. | Pass |
| IV. Quality Gate | Every behaviour change gets a failing test first; the FR-007 guard is shown failing with the rule removed; skill text gets reference tests and the pilot walkthrough (quickstart.md). | Pass |
| V. Security | The status sync gains `issues: write` only in a job without secrets and actions other than checkout; untrusted fork PRs start neither job; trusted code only. `security-auditor` reviewed the spec and an earlier revision of this plan; `code-reviewer` reviewed the final revision (together the critical review the Blast radius section asks for; the later changes are not security-relevant). `security-auditor` also reviews the Phase 1 workflow change and the Phase 2 credential-gating change (`board-token` action, `board_owner_or_skip`) before their pull requests. | Pass |
| VI. Neutrality | Label names and texts are generic; the docs name no adopter or issue of this repository. | Pass |
| VII. Git Workflow | Issue-backed branches, maintainer-approved commits, 0 required approvals. | Pass |
| VIII. Automated Enforcement | "No workflow starts on a status label" (FR-007), "labels only through `GITHUB_TOKEN`" (FR-019), the job split and trust condition (FR-008, FR-021, FR-022) and "labels never count as done" (FR-016, FR-020) are tests, not only text. | Pass |
| Technology Baseline | Stdlib Python only; the workflow test scans text without a YAML parser. | Pass |

## Project Structure

### Documentation (this feature)

```text
specs/020-board-optional-status-labels-by-default/
├── plan.md              # This file
├── research.md          # Phase 0: decisions D1-D11
├── data-model.md        # Phase 1: label derivation, board setting, check --json, overview row
├── quickstart.md        # Phase 1: local checks and the pilot walkthrough
├── contracts/
│   ├── status-sync-workflow.md   # jobs, permissions, script flags, token routing
│   ├── check-json-changes.md     # additions to check --json (format version 2)
│   └── cli-changes.md            # init, start, github, roadmap_status
├── checklists/requirements.md
└── tasks.md             # NOT created here (generated on the Phase 1 branch)
```

### Source Code (repository root)

```text
.github/workflows/
├── sync-project-status.yml    # two jobs: labels (issues: write, no secrets), board (secrets)
├── sync-roadmap-issues.yml    # unchanged apart from comments; --skip-project when no board owner
└── sync-phase-issues.yml      # the same
.github/actions/board-token/action.yml   # skip notice when the board is off
scripts/
├── sync-project-status.py     # label derivation and reconcile; --labels-only, --board-only
├── sync-roadmap-issues.py     # Epic (backlog for needs-info) and Phase 1 created with a status label
├── sync-task-issues.py        # new Phases with status: planned; state-change labels always
├── project_board.py           # unchanged token routing (project_gh); helper reuse only
├── roadmap_status.py          # Status label column, status_label key, no board read
├── project_context.py         # [github_project] optional; board_owner_or_skip "board is off"
├── bootstrap.py               # init: no board by default; add the section to an existing file
├── bootstrap_start.py         # project_context: "Use a Projects board? [y/N]"
├── bootstrap_steps.py         # board steps done when off; top-level board field; first_sync
├── bootstrap_github.py        # LABELS gains five status labels; github without a board
├── fake_github.py             # label calls
├── test_workflow_status_labels.py   # new: FR-007, FR-008, FR-021, FR-022 checks
└── test_*.py                  # see Testing
.agents/skills/bootstrap-guide/      # SKILL.md, references/board.md, references/decisions.md
.agents/skills/github-project-tasks/SKILL.md
docs/bootstrap.md, docs/spec-workflow.md, docs/roadmap-format.md, docs/rule-map.md
scripts/README.md, project-context.example.toml
evals/bootstrap-guide/         # offline fixtures and scenario tests for the board-off default
```

**Structure Decision**: no new module. The label rules live next to the board rules in
`sync-project-status.py`, which the Phase issue sync already loads, so there is one derivation.

## Phases

### Phase 1: Status labels and their security rules (US2; FR-001 to FR-008, FR-011's board value, FR-012, FR-015, FR-016, FR-019 to FR-023, and FR-018's label tests)

Works with the board on or off, so this repository uses it at once.

1. Tests first, each shown failing:
   - the derivation tables in data-model.md, every row, Phase and Epic, for the label and, with
     the board on, the board Status (an open Epic without work gets Planned, or Backlog with
     `needs-info`);
   - reconcile: adds the derived label, removes the other status labels, leaves
     `status: needs-info` and every non-status label, writes nothing when nothing differs, prints
     only number and label, leaves Planning and non-roadmap issues (also one carrying
     `status: done`) alone;
   - `--labels-only` never calls `project_board`; `--board-only` matches today's behaviour; a
     `ensure_status_labels` creates only the missing ones of the five, with the `LABELS` values,
     before any create or edit, in all three syncs, and the roadmap and Phase syncs create issues
     on a repository that had none of the five;
   - token routing: `sync.ENV` has no `BOARD_GH_TOKEN`; no label or issue write runs with a
     `GH_TOKEN` equal to the board token or a `BOARD_GH_TOKEN` key;
   - roles: a `Story` issue without a Phase marker gets no label; `Status: Done` counts as
     `status: done` (no repeated add);
   - the five names: the label writer refuses any other name; the repository test allows the
     names only in `bootstrap_github.py`, the three syncs and `roadmap_status.py`; the `LABELS`
     guard covers `sync-project-status.py` with exactly the five;
   - the roadmap sync reconciles labels for the Epics and Phases it closes or reopens; the Phase
     sync records `retire_removed_phases` and `reopen_incomplete_epic` in `state_changes`, so a
     retired Phase loses its label and a reopened Epic loses `status: done` in the same run;
   - FR-012: in the roadmap and Phase syncs a failing board call is reported and the labels are
     still written (label part first); in the status sync the `labels` job does not depend on the
     `board` job;
   - `ensure_status_labels`: more than 30 existing labels, a case variant counts as present, and
     "already exists" from a concurrent create counts as success; its dry-run lines count as
     pending changes;
   - roadmap sync and Phase sync create Epics and Phases with `status: planned`, a `needs-info`
     Epic with `status: backlog`, Planning issues without a status label; adding or removing
     `needs-info` on an Epic moves its label (both directions); `sync_phase_statuses` writes labels
     with `--skip-project`;
   - `roadmap_status.py`: `Status label` column and `status_label` key from the Epic's labels, no
     Project call; an open Epic labelled `status: done` and a closed-completed Epic labelled
     `status: backlog` give the same `--id --json` results as with no labels;
   - `test_workflow_status_labels.py`: each FR-007 form in a fixture fails (whole-text scan,
     research D6, including the `toJSON`, `run:` and `GITHUB_EVENT_PATH` forms), the allowlisted
     role-label conditions and the unfiltered
     `issues: labeled` trigger passes; the status sync has workflow-level `contents: read`, a
     `labels` job with `issues: write`, no `secrets.` and only `actions/checkout`, a `board` job
     with `issues: read`; both jobs carry the fork trust condition and the role-label condition for
     `issues` events, check out trusted code with `persist-credentials: false`, and the `issues`
     trigger includes `unlabeled`.
2. Implement: `LABELS` additions; the derivation and reconcile in `sync-project-status.py` and its
   flags; the creation labels in both syncs; `sync_phase_statuses`; `roadmap_status.py`; the
   workflow split.
3. Docs that Phase 1 makes false: `scripts/README.md` (status sync, roadmap status, sync sections),
   `docs/spec-workflow.md` and `docs/bootstrap.md` workflow table and `GITHUB_TOKEN` note,
   `docs/roadmap-format.md`, `docs/rule-map.md`, `docs/ci-and-conventions.md`,
   `.agents/skills/roadmap-dependency-check/SKILL.md` (status labels are not completion evidence).
   Test fixtures use generic names and no real issue numbers (they are published).
4. `security-auditor` reviews the workflow diff before the pull request (constitution V). The
   ruleset check reports the five new labels as missing until they exist, so the pull request body
   says so, and right after the merge run `python3 scripts/bootstrap.py github --apply` (labels),
   then the status sync once for all issues, and check this repository against quickstart P7.

### Phase 2: Board optional in the bootstrap (US1, US3; FR-009, FR-010, FR-011's board-on bootstrap, FR-013, FR-014, FR-017, and FR-018's bootstrap and `check --json` tests)

1. Tests first, each shown failing: `parse_context` accepts a file without `[github_project]` and
   still rejects a partial section; every reader of `[github_project]` handles its absence
   (`bootstrap_github.plan_settings` and its owner check at about line 906, `run_github` at about
   992, `bootstrap_steps._board_context` at about 915, `project_context.board_owner_or_skip` and the
   `--repository-owner` CLI check, `sync-task-issues.project_arguments`, which the roadmap sync
   also calls, `sync-project-status.parse_arguments`, and the `validate_context` preview in
   `bootstrap_start.py` at about 1094): with the board off and no `--skip-project`, each sync and
   board reader skips the board with the "board is off" notice instead of a traceback, and the
   preview builds no `github_project` table; and `github --check --no-board`, which the ruleset check
   workflow runs, passes on a context without a board; `board_owner_or_skip` prints the "board is off" notice;
   `init` with no board flag writes no section and needs no owner, and on an existing file adds
   only the section, keeping comments, `project.description` and `[blast_radius]` byte for byte; `start` asks `Use a Projects board? [y/N]`, Enter means no board, `y` reaches
   the number prompt, the preview shows `project board = none`; with the board on, the existing
   board-step tests of `test_bootstrap_steps.py` and `test_bootstrap_start.py` still pass unchanged
   (FR-011 regression); `check --json` with the board off
   (contract), result `complete`, `format_version` 2, all 12 steps; `github` with the board off
   makes no board call and creates the status labels; the guide's reference and phrase tests for
   the new text; the offline eval scenarios for a board-off bootstrap.
2. Implement in `project_context.py`, `bootstrap.py`, `bootstrap_start.py`, `bootstrap_steps.py`,
   `bootstrap_github.py`, `sync-task-issues.py`, `sync-project-status.py`, the `board-token`
   action. `security-auditor` reviews the `board-token` action and `board_owner_or_skip` change
   before the pull request (constitution V).
3. Guide and docs (research D11): `bootstrap-guide` asks the board question once with "No board"
   recommended and skips every board instruction when `board` is `false`; `docs/bootstrap.md`
   quick start without the owner decision, "Choose the owner" and "Board credentials" under an
   "Optional: a Projects board" section with the opt-in and the later `init --create-board`;
   `project-context.example.toml` marks `[github_project]` optional;
   `.agents/skills/github-project-tasks/SKILL.md`; `.agents/skills/start-work/SKILL.md`; the
   guide's `references/completion.md` (no board workflow check without a board); the root
   `README.md`; the Epic body text in `roadmap_issues.py` (names the status label instead of the
   board).
4. Pilot walkthrough P1-P6 and P8 (quickstart.md), recorded in the pull request.

## Blast radius

Irreversible failure in reach: protection-weakened — a real repository's rulesets, required checks, approvals or board are weakened without notice, so changes merge unreviewed.

Irreversible failure in reach: leak-to-template — a published file names this repository, its maintainers or its issues, or carries a secret, and every new project copies it.
- Escalated: shared contract changes; needs a `critical-review` review of this plan before the branch starts.
- Files: `.github/workflows/sync-project-status.yml`, `.github/workflows/sync-roadmap-issues.yml`, `.github/workflows/sync-phase-issues.yml`, `.github/actions/board-token/action.yml`, `scripts/sync-project-status.py`, `scripts/sync-roadmap-issues.py`, `scripts/sync-task-issues.py`, `scripts/roadmap_status.py`, `scripts/roadmap_issues.py`, `scripts/project_context.py`, `scripts/bootstrap.py`, `scripts/bootstrap_start.py`, `scripts/bootstrap_steps.py`, `scripts/bootstrap_github.py`, `scripts/fake_github.py`, `.agents/skills/bootstrap-guide/SKILL.md`, `.agents/skills/bootstrap-guide/references/board.md`, `.agents/skills/bootstrap-guide/references/decisions.md`, `.agents/skills/bootstrap-guide/references/completion.md`, `.agents/skills/github-project-tasks/SKILL.md`, `.agents/skills/roadmap-dependency-check/SKILL.md`, `.agents/skills/start-work/SKILL.md`, `docs/bootstrap.md`, `docs/spec-workflow.md`, `docs/roadmap-format.md`, `docs/rule-map.md`, `docs/ci-and-conventions.md`, `scripts/README.md`, `./README.md`, `./project-context.example.toml`
- Route: github-write · profile: critical-review
- Overlaps: #45 changes the same file `scripts/sync-task-issues.py`: fine in parallel, expect merge conflicts; #221 changes the same file `.github/workflows/sync-project-status.yml`: fine in parallel, expect merge conflicts; #317 changes the same file `scripts/README.md`: fine in parallel, expect merge conflicts; #318 changes the same file `docs/spec-workflow.md`: fine in parallel, expect merge conflicts; #323 changes the same file `scripts/README.md`: fine in parallel, expect merge conflicts; #324 changes the same file `scripts/sync-task-issues.py`: fine in parallel, expect merge conflicts; #325 changes the same file `scripts/fake_github.py`: fine in parallel, expect merge conflicts
- Compared: 17 issues and 4 features in progress (8 name no files; skipped 0 from outside contributors)

<!-- blast-radius: route=github-write profile=critical-review compared=21 -->

## Complexity Tracking

No constitution violations to justify.
