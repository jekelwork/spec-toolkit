# Implementation Plan: PR blast radius report

**Branch**: `223-spec-017-create-and-approve-spec-and-plan` | **Date**: 2026-12-12 | **Spec**: [spec.md](spec.md)

**Input**: Feature specification from `specs/017-pr-blast-radius-report/spec.md`

## Summary

On every pull request to the default branch, one `pull_request_target` workflow checks out the
default branch's latest commit and runs `scripts/pr_blast_radius.py`. The script reads the pull
request's head, its changed files and old-side line ranges through the API, rates the change low,
normal or high with ordered rules (a low API budget, an incomplete file list, an unreadable configuration, a
level-setting file such as any workflow, or an irreversible failure in reach make it high;
otherwise route `paths` and their profiles decide), compares its ranges with other open pull
requests, typed issues and features using 003's overlap code within fixed bounds, reads the head
again, and creates or updates one comment written as `github-actions[bot]`. The comment is advice
for people; nothing automatic trusts it, and file names are shown only when they are plainly
safe. Route `paths` are a backward-compatible
addition to `[blast_radius.routes]`. Details: [research.md](research.md).

## Technical Context

**Language/Version**: Python 3.11+, standard library only; Bash in the workflow steps

**Primary Dependencies**: `gh` CLI (preinstalled on GitHub runners); existing modules
`blast_radius`, `project_context`, `path_globs`, `display_text`, `pr_conventions`,
`roadmap_issues`

**Storage**: none; the pull request comment is the only state

**Testing**: `unittest` (`scripts/test_pr_blast_radius.py`, `scripts/test_pr_blast_radius_workflow.py`),
fake `gh` for GitHub calls; run by the Repository tools job

**Target Platform**: GitHub Actions `ubuntu-latest`; locally macOS or Linux with `gh`

**Project Type**: CLI script plus CI workflow in the toolkit template

**Performance Goals**: comment posted within five minutes of a push (SC-001); a run with 50 open
items finishes in under a minute

**Constraints**: no pull request code runs; no secrets; least-privilege `GITHUB_TOKEN`
(`contents: read`, `issues: read`, `pull-requests: write`); a 6-minute job limit; at most about 100 API
requests per run, and about 3 when the hourly quota runs low; never fails a check because of the level; deterministic output for the
same inputs

**Scale/Scope**: up to 3,000 changed files per pull request (API limit), tens of open items

## Constitution Check

*GATE: Must pass before Phase 0 research. Re-check after Phase 1 design.*

| Principle | Status |
| --- | --- |
| I. Toolkit scope | Pass: a published workflow and script every adopter gets; this repository's own routes and failures stay in its unpublished `project-context.toml`. |
| II. Spec-driven | Pass: planned roadmap entry 017; spec and plan merge before tasks. |
| III. Traceable work | Pass: Phases come from `tasks.md` on the Phase 1 branch (#224). |
| IV. Test-first | Pass: every rule gets an offline test first; guard tests for the level-setting list and the workflow's trust settings are shown failing with the rule removed. |
| V. Security | Pass, with one reading recorded in Complexity Tracking: least-privilege permissions, no secrets, no pull request code runs, safe file names, bounded API use. A `security-auditor` reviewed this design; the implementation pull request gets its own pass (FR-026). |
| VI. Neutrality | Pass: no names of this repository in published files; settings come from `project-context.toml`. |
| VII. Git workflow | Pass. |
| VIII. Automated enforcement | Pass: the level is computed by a script in CI; the level-setting list is guarded by a test that walks the imports; no new instruction-only rule. |

Post-design re-check: unchanged after the review round; the one recorded reading is below.

## Project Structure

### Documentation (this feature)

```text
specs/017-pr-blast-radius-report/
├── plan.md
├── research.md
├── data-model.md
├── quickstart.md
├── contracts/
│   ├── cli.md
│   ├── comment-format.md
│   └── project-context.md
└── tasks.md             # generated on the Phase 1 branch
```

### Source Code (repository root)

```text
.github/workflows/
└── pr-blast-radius.yml            # new: pull_request_target on default-branch code
scripts/
├── pr_blast_radius.py             # new: diff parsing, rating, overlaps, comment
├── test_pr_blast_radius.py        # new
├── test_pr_blast_radius_workflow.py  # new
├── blast_radius.py                # changed: BlastConfig.route_paths, WorkItem.issues
├── project_context.py             # changed: route tables with profile and paths
├── test_blast_radius.py           # changed
├── test_project_context.py        # changed
└── README.md                      # changed: the command
project-context.toml               # changed: this repository's route paths
project-context.example.toml       # changed: a route with paths
docs/ci-and-conventions.md         # changed: the report for adopters
```

**Structure Decision**: Flat `scripts/` with a test file beside each script, as in the rest of the
repository; one new workflow file.

## Phases (input for `speckit-tasks`)

1. **Rating, safely (US1 and US3, P1)**: route `paths` in the configuration; diff parsing; the
   level rules; `LEVEL_FILES`, `LEVEL_GLOBS` and their guard tests; safe file names; the quota
   check, the read order and head check; comment selection, "not rated" (`--not-rated`) and writing
   only in CI; the door note;
   the workflow and its lockdown test. The workflow file is added last in this Phase, after every
   safety behaviour it relies on has its test, and the Phase pull request gets the
   `security-auditor` pass. After this Phase every pull request gets a comment with a level.
2. **Overlaps (US2, P2)**: other pull requests as work items within the bounds, exclusion of the
   pull request's own issue and feature for same-repository branches, counts, "Overlaps not
   checked".
3. **Docs and pilot (US4, P3)**: adopter documentation, example configuration,
   `scripts/README.md`; the fork pull request on a pilot repository (quickstart).

## Blast radius

Irreversible failure in reach: protection-weakened — a real repository's rulesets, required checks, approvals or board are weakened without notice, so changes merge unreviewed.

Irreversible failure in reach: leak-to-template — a published file names this repository, its maintainers or its issues, or carries a secret, and every new project copies it.
- Escalated: shared contract changes; needs a `critical-review` review of this plan before the branch starts.
- Files: `scripts/blast_radius.py`, `scripts/project_context.py`, `scripts/test_blast_radius.py`, `scripts/test_project_context.py`, `scripts/README.md`, `./project-context.toml`, `./project-context.example.toml`, `docs/ci-and-conventions.md`, `scripts/pr_blast_radius.py`, `scripts/test_pr_blast_radius.py`, `scripts/test_pr_blast_radius_workflow.py`
- Route: github-write · profile: critical-review
- Overlaps: #45 changes the same file `scripts/README.md`: fine in parallel, expect merge conflicts; #221 changes the same file `scripts/README.md`: fine in parallel, expect merge conflicts; #412 changes the same file `scripts/README.md`: fine in parallel, expect merge conflicts; specs/021-autonomy-modes changes the same file `scripts/project_context.py`: fine in parallel, expect merge conflicts; specs/022-one-command-module-for-gh-and-git changes the same file `scripts/blast_radius.py`: fine in parallel, expect merge conflicts; specs/023-discoverable-code-checks-and-refactor changes the same file `scripts/blast_radius.py`: fine in parallel, expect merge conflicts
- Compared: 12 issues and 7 features in progress (8 name no files; skipped 0 from outside contributors)

<!-- blast-radius: route=github-write profile=critical-review compared=19 -->

## Complexity Tracking

| Reading | Why needed | Simpler alternative rejected because |
| --- | --- | --- |
| Principle V says outside contributors' fork pull requests need maintainer approval before their workflows run; this workflow runs on them right away (FR-020). | The rule guards against running untrusted code; this workflow runs only default-branch code and reads the diff as data, as `pr-conventions.yml` already does, and GitHub does not hold `pull_request_target` runs for approval anyway. Waiting would leave fork pull requests without a report, which is when the reviewer needs it most. | Holding the report until a maintainer approves adds a manual step and a label or re-run to manage. A PATCH amendment of principle V to say "workflows that run pull request code" is possible later; it is not needed for this reading. |
