# Implementation Plan: Discoverable code checks and refactor

**Branch**: `342-spec-023-create-and-approve-spec-and-plan` | **Date**: 2026-12-13 | **Spec**: [spec.md](spec.md)

**Input**: Feature specification from `specs/023-discoverable-code-checks-and-refactor/spec.md`

## Summary

Add one repository-only check, `scripts/check_discoverable_code.py`, that parses the scripts in
`scripts/` with `ast` and reports five kinds of problem: bare-role file names, function bodies
copied across modules, error messages without a literal opening, one-word or undocumented names
that another module imports, and modules over 800 lines (research D2 to D8). Known problems sit in
`scripts/discoverable_code_baseline.txt`. The tool can create that file once and prune it, but
never add to it, and in CI it compares the baseline with the base branch's copy, so the baseline
only shrinks except for Git-reported renames (D9). The check runs as a `Discoverable code` job in
the source-only `Toolkit source` workflow, its three files are excluded from the template export,
and its command is documented only in the excluded `docs/publishing.md` (D1, D11).

Then refactor in three more Phases, each removing its baseline entries:
- **Phase 2:** one home for the `Refused` and `Failed` exceptions, and one TOML string helper whose
  output is pinned by tests first (D14). `read_comments` stays with 022.
- **Phase 3:** names, docstrings, error openings and snake_case sync scripts, after a PATCH
  constitution amendment (D12).
- **Phase 4:** split `bootstrap_start.py`, `bootstrap_steps.py` and `blast_radius.py`.

Phase 1 can start when this plan merges. Phases 2 to 4 follow 022; 004 is already complete
(D13).

## Technical Context

**Language/Version**: Python 3.11+, standard library only (constitution Technology Baseline);
GitHub Actions workflow YAML.

**Primary Dependencies**: `ast` and `pathlib` from the standard library; no third-party packages.

**Storage**: one committed text file, `scripts/discoverable_code_baseline.txt` (D9).

**Testing**: `unittest`, in `scripts/test_check_discoverable_code.py`, with fixture modules
written to temporary directories. The refactor Phases rely on the existing `scripts/` test suites,
plus new pinning tests for `toml_string` (D14).

**Target Platform**: developer machines (macOS, Linux) and GitHub-hosted Ubuntu runners.

**Project Type**: repository tooling (CLI scripts and CI workflows).

**Performance Goals**: the check runs over all checked modules in under 10 seconds (SC-002).
Parsing about 40 modules with `ast` takes well under that.

**Constraints**:
- Nothing from this feature's check reaches the template (constitution principle VI, FR-006).
- No refactor changes a command's behaviour, exit codes or message meaning (FR-014).
- No Git hook runs the check (clarification 1).

**Scale/Scope**: about 40 non-test modules and 18.7k lines in `scripts/` today; 5 rules; eight
modules over 800 lines start in the baseline; Phase 4 splits three of them (1,300 to 2,240 lines).

## Constitution Check

_GATE: Must pass before Phase 0 research. Re-check after Phase 1 design._

| Principle | Status | Notes |
| --- | --- | --- |
| I. Toolkit Scope | Pass | The refactored scripts are exported and serve adopters. The check exists only for this repository and is excluded from the export. |
| II. Spec-Driven Development | Pass | Planned entry 023; this pull request holds only the spec and plan. Tasks are generated on the Phase 1 branch. |
| III. Traceable Work Tracking | Pass | Four Phases, each one issue. Phase 3 changes principle III's reference only through an amendment (D12). |
| IV. Quality Gate | Pass | Each rule gets failing tests first. `toml_string` gets pinning tests before the merge (D14). Refactors keep every existing test unweakened (SC-006). |
| V. Security | Pass | The new job reuses an existing `pull_request` workflow with `contents: read`, no secrets and `persist-credentials: false`. No new trigger or permission, so no `security-auditor` pass is required. |
| VI. Neutrality of Published Files | Pass | The check, its tests and its baseline are excluded, the job lives in an excluded workflow, and the command is documented only in the excluded `docs/publishing.md`, not in the exported `scripts/README.md`. Renamed exported files name nothing of this repository. |
| VII. Git Workflow | Pass | Issue-backed branches per Phase. The maintainer adds the required check to the ruleset by hand. |
| VIII. Automated Enforcement | Pass | The feature turns instruction-only naming rules into a CI check. Judgment parts (one concept per module, doc quality) stay with review, as the spec says. |
| Technology Baseline | Pass | Standard library only. |
| Publishing to the Template | Pass | Repository-only files are excluded (FR-006); `test_fresh_export.py` proves it once the three files are in its `EXCLUDED_FILES` list. |

Re-check after design: no change. The design adds no workflow file, trigger, permission or
dependency.

## Project Structure

### Documentation (this feature)

```text
specs/023-discoverable-code-checks-and-refactor/
├── spec.md
├── plan.md                       # this file
├── research.md                   # decisions D1–D14
├── data-model.md                 # rules, violations, baseline
├── quickstart.md                 # validation scenarios
├── contracts/
│   └── check-discoverable-code-cli.md
└── checklists/
    └── requirements.md
```

### Source Code (repository root)

```text
scripts/
├── check_discoverable_code.py          # Phase 1, new, not exported
├── test_check_discoverable_code.py     # Phase 1, new, not exported
├── discoverable_code_baseline.txt      # Phase 1, new, not exported
├── toolkit-export.toml                 # Phase 1, three exclude lines
├── test_fresh_export.py                # Phase 1, the three files in EXCLUDED_FILES
├── test_toolkit_source_workflow.py     # Phase 1, pins the "Discoverable code" job
├── open_decisions.py, start_work.py    # Phase 2, shared Refused / Failed
├── agent_setup.py, bootstrap.py        # Phase 2, one TOML string helper
├── blast_radius.py, display_text.py,   # Phase 3, renames, docstrings, error openings
│   path_globs.py, check_roadmap_spec_ids.py, …
├── sync-project-status.py → sync_project_status.py   # Phase 3
├── sync-roadmap-issues.py → sync_roadmap_issues.py   # Phase 3
├── sync-task-issues.py    → sync_task_issues.py      # Phase 3
├── project_board.py, bootstrap_steps.py   # Phase 3, importlib loader file names
└── bootstrap_start.py, bootstrap_steps.py, blast_radius.py   # Phase 4, split by concept

.github/workflows/toolkit-source.yml    # Phase 1, new "Discoverable code" job
docs/publishing.md                      # Phase 1, the command, the job and the required check
scripts/README.md                       # Phase 3, renamed sync script headings
.specify/memory/constitution.md         # Phase 3, PATCH amendment in its own pull request
```

**Structure Decision**: all code stays in `scripts/`, the repository's single source folder. The
check's files are flat beside the scripts they check, as the other check scripts are
(`check_roadmap.py`, `check_tasks_order.py`). Phase 4 adds new modules in `scripts/`, named after
the concept each holds; the tasks decide their exact names.

## Phases

1. **The check (US1, P1).**
   - Tests first: each rule, the baseline commands, the base comparison and renames; the three
     files added to `EXCLUDED_FILES` in `scripts/test_fresh_export.py`; the `Discoverable code`
     job's name and command pinned in `scripts/test_toolkit_source_workflow.py`.
   - Then the script, the first baseline (`--init-baseline` on the branch's `main` base), the
     export excludes, the workflow job and the `docs/publishing.md` section.
   - Closing item on the Phase 1 issue: the maintainer adds `Discoverable code` to the ruleset's
     required checks after the merge.
   - `leak-to-template` is in reach (`scripts/toolkit-export.toml`). This plan and its
     critical-review approval cover it.
   - The pull request's `Door:` line is one-way unless it says why the export stays unchanged for
     published files.
2. **One home for copies (US2, P2).** After 022's overlapping pull requests merge.
   - `Refused` and `Failed` move to one module that both callers import, keeping exit codes and
     `Failed`'s `done` and `todo`.
   - `toml_string`: pinning tests first, then one helper (D14).
   - Prune the baseline.
3. **Names and messages (US3, P3).**
   - First, a constitution PATCH amendment in its own pull request (D12), approved by the
     maintainer.
   - Then rename the sync scripts in their own pull request, editing those files only where they
     name the renamed scripts, so Git reports the renames and the baseline follows them (D9). It
     updates every reference, including the `importlib` loaders (FR-011), and prunes the baseline.
     It touches `project_board.py` (`protection-weakened`), so it gets a critical review and a
     filled `Door:` line.
   - Then rename the generic imported names, add docstrings and literal error openings, and prune
     the baseline.
4. **Split the large modules (US4, P4).** Split the three modules by concept until every resulting
   module is 800 lines or shorter, prune their size entries, and check that the export still
   passes.

## Blast radius

Irreversible failure in reach: protection-weakened — a real repository's rulesets, required checks, approvals or board are weakened without notice, so changes merge unreviewed.

Irreversible failure in reach: leak-to-template — a published file names this repository, its maintainers or its issues, or carries a secret, and every new project copies it.
- Escalated: shared contract changes; needs a `critical-review` review of this plan before the branch starts.
- Files: `scripts/toolkit-export.toml`, `scripts/test_fresh_export.py`, `scripts/test_toolkit_source_workflow.py`, `.github/workflows/toolkit-source.yml`, `docs/publishing.md`, `scripts/README.md`, `scripts/open_decisions.py`, `scripts/start_work.py`, `scripts/agent_setup.py`, `scripts/bootstrap.py`, `scripts/blast_radius.py`, `scripts/display_text.py`, `scripts/path_globs.py`, `scripts/check_roadmap_spec_ids.py`, `scripts/sync-project-status.py`, `scripts/sync-roadmap-issues.py`, `scripts/sync-task-issues.py`, `scripts/project_board.py`, `scripts/bootstrap_start.py`, `scripts/bootstrap_steps.py`, `.specify/memory/constitution.md`
- Route: code · profile: critical-review
- Overlaps: #45 changes the same file `scripts/README.md`: fine in parallel, expect merge conflicts; #221 changes the same file `scripts/README.md`: fine in parallel, expect merge conflicts; #339 changes the same file `scripts/blast_radius.py`: fine in parallel, expect merge conflicts; #340 changes the same file `scripts/README.md`: fine in parallel, expect merge conflicts; specs/020-board-optional-status-labels-by-default changes the same file `scripts/README.md`: fine in parallel, expect merge conflicts
- Compared: 12 issues and 6 features in progress (9 name no files; skipped 0 from outside contributors)

<!-- blast-radius: route=code profile=critical-review compared=18 -->

## Complexity Tracking

No constitution violations to justify.
