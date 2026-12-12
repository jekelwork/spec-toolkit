# Implementation Plan: PR blast radius report

**Branch**: `223-spec-017-create-and-approve-spec-and-plan` | **Date**: 2026-12-12 | **Spec**: [spec.md](spec.md)

**Input**: Feature specification from `specs/017-pr-blast-radius-report/spec.md`

## Summary

On every pull request to `main`, one `pull_request_target` workflow checks out the base commit and
runs `scripts/pr_blast_radius.py`. The script reads the pull request's changed files and base-side
line ranges through the API, rates the change low, normal or high with ordered rules (an
incomplete file list, an unreadable configuration, a level-setting file or an irreversible failure
in reach make it high; otherwise route `paths` and their profiles decide), compares its ranges
with other open pull requests, typed issues and features using 003's overlap code, and creates or
updates one comment that only the workflow writes. Route `paths` are a backward-compatible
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
(`contents: read`, `issues: read`, `pull-requests: write`); never fails a check because of the
level; deterministic output for the same inputs

**Scale/Scope**: up to 3,000 changed files per pull request (API limit), tens of open items

## Constitution Check

*GATE: Must pass before Phase 0 research. Re-check after Phase 1 design.*

| Principle | Status |
| --- | --- |
| I. Toolkit scope | Pass: a published workflow and script every adopter gets; this repository's own routes and failures stay in its unpublished `project-context.toml`. |
| II. Spec-driven | Pass: planned roadmap entry 017; spec and plan merge before tasks. |
| III. Traceable work | Pass: Phases come from `tasks.md` on the Phase 1 branch (#224). |
| IV. Test-first | Pass: every rule gets an offline test first; guard tests for the level-setting list and the workflow's trust settings are shown failing with the rule removed. |
| V. Security | Pass with a recorded reading: least-privilege permissions, no secrets, no pull request code runs. The report runs on fork pull requests without maintainer approval (clarified); the rule guards running untrusted code, which this workflow never does, as `pr-conventions.yml` already does. The implementation pull request gets a `security-auditor` pass (FR-021). |
| VI. Neutrality | Pass: no names of this repository in published files; settings come from `project-context.toml`. |
| VII. Git workflow | Pass. |
| VIII. Automated enforcement | Pass: the level is computed by a script in CI; the level-setting list is guarded by a test that walks the imports; no new instruction-only rule. |

Post-design re-check: unchanged; no violations, so Complexity Tracking is empty.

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
└── pr-blast-radius.yml            # new: pull_request_target on the base commit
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

1. **Rating (US1, P1)**: route `paths` in the configuration; diff parsing; the level rules;
   `LEVEL_FILES` and its guard test; the comment and its writer; the workflow and its test.
   After this Phase every pull request gets a comment with a level.
2. **Overlaps (US2, P2)**: other pull requests as work items, exclusion of the pull request's
   own issue and feature, counts, "Overlaps not checked".
3. **Fork safety (US3, P3)**: tests for the comment author check, the head-moved skip, unsafe
   names, the door note; pilot fork run (quickstart).
4. **Docs (US4, P4)**: adopter documentation, example configuration, `scripts/README.md`.

## Blast radius

Irreversible failure in reach: protection-weakened — a real repository's rulesets, required checks, approvals or board are weakened without notice, so changes merge unreviewed.

Irreversible failure in reach: leak-to-template — a published file names this repository, its maintainers or its issues, or carries a secret, and every new project copies it.
- Escalated: shared contract changes; needs a `critical-review` review of this plan before the branch starts.
- Files: `scripts/blast_radius.py`, `scripts/project_context.py`, `scripts/test_blast_radius.py`, `scripts/test_project_context.py`, `scripts/README.md`, `./project-context.toml`, `./project-context.example.toml`, `docs/ci-and-conventions.md`
- Route: github-write · profile: critical-review
- Overlaps: #45 changes the same file `scripts/README.md`: fine in parallel, expect merge conflicts; #221 changes the same file `scripts/README.md`: fine in parallel, expect merge conflicts; specs/005-github-app-as-the-preferred-board-credential changes the same file `scripts/README.md`: fine in parallel, expect merge conflicts
- Compared: 11 issues and 4 features in progress (7 name no files; skipped 0 from outside contributors)

<!-- blast-radius: route=github-write profile=critical-review compared=15 -->

## Complexity Tracking

No violations.
