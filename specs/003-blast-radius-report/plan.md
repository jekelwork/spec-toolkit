# Implementation Plan: Blast radius report

**Branch**: `107-spec-003-create-and-approve-spec-and-plan` | **Date**: 2026-12-01 | **Spec**: [spec.md](spec.md)

**Input**: Feature specification from `specs/003-blast-radius-report/spec.md`

## Summary

Give every piece of work a short Blast radius report: its route and agent profile, any
irreversible failure in reach, and its overlaps with other work in flight, with the counts
compared. One standard-library script, `scripts/blast_radius.py`, holds the collision core and
renders the report in four places: a `collisions` report on demand, a block in a typed issue's body
(`issue-block`), a section in a feature's `plan.md` (`plan-section`, run by a new mandatory
`after_plan` hook), and a warning when a branch starts (`recheck`, called by
`roadmap-dependency-check` and by a new `AGENTS.md` rule for typed-issue branches). The route
table and the irreversible-failure list are an optional `[blast_radius]` section of
`project-context.toml`, validated by `project_context.py` against the profiles in `agents.toml`.
Decisions and alternatives are in [research.md](research.md).

## Technical Context

**Language/Version**: Python 3.11+, standard library only (constitution, Technology Baseline)

**Primary Dependencies**: `gh` CLI (issue list, the issue-body write with `gh api -X PATCH`,
GraphQL `linkedBranches`, contents API) and `git` (`ls-files`, `show`); existing helpers
`roadmap_issues` (Phase markers, trusted authors) and `project_context`

**Storage**: None; configuration in `project-context.toml`, output in issue bodies and `plan.md`

**Testing**: `unittest`, with `scripts/fake_github.py` (extended for open-issue listing, the
`gh api -X PATCH` issue-body write, `linkedBranches` and the contents API) for GitHub calls and
temporary Git repositories for `git ls-files`; no network in tests (FR-021)

**Target Platform**: Maintainer and agent machines (macOS, Linux) and the Toolkit workflow's
Repository tools job

**Project Type**: CLI script plus skill and governance text in a toolkit repository

**Performance Goals**: A report over 50 open items within 30 seconds (SC-005): one paginated
issue-list call, one `linkedBranches` query per open Phase issue, and at most two file reads per
linked branch plus `origin/main` for each feature

**Constraints**: Collisions never block (FR-010); exit 2, never "No overlap", when items cannot be
read (FR-009); published files stay neutral (constitution VI); no Spec Kit-generated file edited
(SC-006)

**Scale/Scope**: Tens of open issues and a handful of features with open Phases per repository

## Constitution Check

*GATE: Must pass before Phase 0 research. Re-check after Phase 1 design.*

| Principle | Check | Result |
| --- | --- | --- |
| I. Toolkit Scope | Serves every adopter through the template; the repository's own list and routes live in its unpublished `project-context.toml`. | Pass |
| II. Spec-Driven Development | Entry 003 is `planned`; this spec-and-plan PR merges before tasks. | Pass |
| III. Traceable Work Tracking | Reads Phase issues by the sync's markers; creates no issues; `T###` tasks unaffected. | Pass |
| IV. Quality Gate | Tests first for the script and the `project_context.py` validation; reference tests for the new skill, the `AGENTS.md` rule and the `roadmap-dependency-check` step; a guard test shows the escalation failing without its rule. | Pass |
| V. Security | No workflow, token or permission change. Untrusted issue authors are skipped, and an issue not opened by a bot or a repository insider is never written (R4); the script writes only with `--apply`, only the issue body or `plan.md` it was given, replaces only a well-formed block and writes nothing when the body changed since it was read (R8). Findings that bear on security stay out of issues and pull requests until their fix is merged; for a security finding that the merge gates require fixed and the maintainer rejects, the pull request records only that a security finding was rejected and that the maintainer holds the reason, an exception to the merge gates' "reason in the pull request" (FR-013, #220; see Complexity Tracking). Because it parses untrusted issue text, writes issue bodies and touches `project_context.py`, a `security-auditor` pass runs before the implementation pull request. | Pass |
| VI. Neutrality | The example section uses neutral values; skill and docs text name no adopter or issue; `toolkit-export.toml` already includes `scripts/**` and `.agents/**`. | Pass |
| VII. Git Workflow | Issue-backed branches; every commit approved by the maintainer. | Pass |
| Technology Baseline | Standard library, `gh`, `git`; no new dependency. | Pass |

Post-design re-check: unchanged, all pass.

## Project Structure

### Documentation (this feature)

```text
specs/003-blast-radius-report/
├── plan.md              # This file
├── research.md          # Phase 0: decisions R1–R11
├── data-model.md        # Phase 1: configuration, items, citations, overlaps, report
├── quickstart.md        # Phase 1: validation scenarios
├── contracts/
│   ├── cli.md           # blast_radius.py subcommands and exit codes
│   ├── report-format.md # block, section, overlap and provenance lines
│   └── project-context.md # [blast_radius] section and messages
└── tasks.md             # Generated on the Phase 1 branch, not here
```

### Source Code (repository root)

```text
scripts/
├── blast_radius.py            # new: collisions, issue-block, plan-section, recheck
├── test_blast_radius.py       # new
├── fake_github.py             # open-issue listing, body edits, linkedBranches, contents API
├── project_context.py         # optional [blast_radius] section and its validation
├── test_project_context.py    # new cases
└── README.md                  # new blast_radius.py section; project_context.py section
.agents/skills/
├── blast-radius-plan/SKILL.md          # new: the after_plan hook's skill
└── roadmap-dependency-check/SKILL.md   # collision recheck step (warning only)
.specify/extensions.yml        # after_plan: blast-radius.plan (mandatory)
project-context.example.toml   # neutral example section
project-context.toml           # this repository's routes and two irreversible failures
AGENTS.md                      # typed-issue block rule, escalation rule, branch-start recheck rule,
                               # "Where to find what" row
docs/spec-workflow.md          # hooks table row and a "Blast radius report" section
```

**Structure Decision**: Follow the existing layout: scripts and their `test_*.py` in `scripts/`,
skills in `.agents/skills/` (generated tool folders refreshed with `agent_setup.py sync`), hooks
in `.specify/extensions.yml`.

### Suggested order of work (from the roadmap entry)

1. Configuration: `[blast_radius]` in `project_context.py`, the example and this repository's
   values (FR-001–FR-003).
2. Collision core and `collisions`, with tests (FR-004–FR-010).
3. `issue-block` and the `AGENTS.md` rules (FR-011–FR-016).
4. `recheck`, the `roadmap-dependency-check` step and the typed-issue rule (FR-018–FR-019).
5. `plan-section`, the skill and the `after_plan` hook (FR-017), then documentation (FR-020).
6. Convergence (#255): the fixes converge found after step 5. The CI check that a pull request
   changing a feature's `plan.md` has a well-formed Blast radius section belongs to roadmap entry
   019 (Constitution VIII); until it exists, the mandatory `blast-radius.plan` hook instruction
   stays in force.

## Blast radius

Irreversible failure in reach: leak-to-template — `project-context.example.toml` is one of its
paths, and every published file this feature adds (the script, the skill, the example section, the
documentation) would carry a name of this repository, its maintainers or its issues into every new
project; and protection-weakened — `scripts/project_context.py` is one of its paths, and it is
shared with `bootstrap_github.py`, so a schema change that misreads `[review]` could set the wrong
approval count on a real repository.

- Escalated: needs a `critical-review` review of this plan before the branch starts (the
  spec-and-plan review by `code-reviewer`); shared contracts change (a CLI, the
  `project-context.toml` format, a Spec Kit hook).
- Files: `scripts/blast_radius.py`, `scripts/test_blast_radius.py`, `scripts/fake_github.py`,
  `scripts/project_context.py`, `scripts/test_project_context.py`, `project-context.example.toml`,
  `project-context.toml`, `.specify/extensions.yml`, `.agents/skills/blast-radius-plan/SKILL.md`,
  `.agents/skills/roadmap-dependency-check/SKILL.md`, `AGENTS.md`, `docs/spec-workflow.md`,
  `scripts/README.md`
- Route: code · profile: critical-review
- Overlaps: #45 changes the same file `AGENTS.md`: fine in parallel, expect merge conflicts;
  specs/011-board-auto-add-workflow-in-bootstrap changes the same file `scripts/README.md`: fine
  in parallel, expect merge conflicts
- Compared: 7 issues and 7 features in progress (6 name no files; skipped 0 from outside
  contributors), by hand before the script exists

<!-- blast-radius: route=code profile=critical-review compared=14 -->

## Blast radius

Irreversible failure in reach: protection-weakened — a real repository's rulesets, required checks, approvals or board are weakened without notice, so changes merge unreviewed.

Irreversible failure in reach: leak-to-template — a published file names this repository, its maintainers or its issues, or carries a secret, and every new project copies it.
- Escalated: shared contract changes; needs a `critical-review` review of this plan before the branch starts.
- Files: `scripts/blast_radius.py`, `scripts/project_context.py`, `scripts/test_blast_radius.py`, `scripts/test_project_context.py`, `scripts/test_blast_radius_rules.py`, `.agents/skills/blast-radius-plan/SKILL.md`, `./AGENTS.md`, `specs/003-blast-radius-report/contracts/cli.md`, `scripts/README.md`
- Route: code · profile: critical-review
- Overlaps: #45 changes the same file `./AGENTS.md`: fine in parallel, expect merge conflicts; #221 changes the same file `scripts/README.md`: fine in parallel, expect merge conflicts; specs/005-github-app-as-the-preferred-board-credential changes the same file `scripts/README.md`: fine in parallel, expect merge conflicts
- Compared: 10 issues and 6 features in progress (9 name no files; skipped 0 from outside contributors)

<!-- blast-radius: route=code profile=critical-review compared=16 -->

## Complexity Tracking

| Deviation | Why it is needed | Simpler alternative rejected because |
| --- | --- | --- |
| Merge Gates: for a security finding that the merge gates require fixed and the maintainer rejects, the pull request records only that a security finding was rejected and that the maintainer holds the reason (FR-013, #220). | The repository is public; the reason for rejecting a security finding can describe the weakness before any fix is merged. | Writing the reason in the pull request, as the Merge Gates ask, would publish it; the maintainer chose not to amend the constitution (#220). |
