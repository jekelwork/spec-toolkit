# Implementation Plan: GitHub App as the preferred board credential

**Branch**: `100-spec-005-create-and-approve-spec-and-plan` | **Date**: 2026-12-06 | **Spec**: [spec.md](spec.md)

**Input**: Feature specification from `specs/005-github-app-as-the-preferred-board-credential/spec.md`

## Summary

The workflows already accept a GitHub App on an organization board, so this entry is about the
path to it. One owner-kind read (`gh api users/<owner>`) drives three small additions:

1. **Owner note** in the `project_context` preview of `start`, shown only when a personal account
   owns the repository and the step creates the board: the App needs an organization; answer no
   to move first, or confirm to stay on the classic token (research D3). The confirmation is the
   choice; no new step, flag or state.
2. **Recommendation** in `check` (`board_credential`) and `github`: the App, with a pre-filled
   registration link and the two secret commands, where the owner is an organization; the classic
   token, with the reason, on a personal account (research D1, D2, D4, D5). States, `result` and
   exit codes do not change; `check --json` gets additive `details` keys, format version 2.
3. **Guidance**: `docs/bootstrap.md` gets the owner decision before the repository is created, the
   free-organization explanation, the Board credentials section with the App first, App key leak
   steps, and "delete the key file"; the guide presents the App first and turns the owner note into
   a two-option question (research D6, D7).

## Technical Context

**Language/Version**: Python 3.11+, standard library only.

**Primary Dependencies**: none new; `gh api` through the existing injected runner.

**Storage**: N/A.

**Testing**: `unittest` in `scripts/`: `test_bootstrap_github.py` (owner read, link and name,
`github` recommendation lines), `test_bootstrap_steps.py` / `test_bootstrap_check.py` (every row
of the contract table, details keys, `key_command` in `commands.user_only`, unchanged states, the
plain-text check lines), `test_bootstrap_start.py` (owner note shown and not shown, not in the
digest; new `github` lines kept out of the `github_settings` preview; the credential note with the
link), `test_bootstrap_guide_skill.py` and
`test_bootstrap_guide_safety.py` (reference tests; guard: the guide never asks for the key or its
path and never runs `gh secret set`).

**Target Platform**: the adopter's machine with `gh`; GitHub Actions (ubuntu) for the tests.

**Project Type**: CLI tooling, docs and a skill inside the toolkit (all published).

**Performance Goals**: at most one extra `gh api` call per run (`github` none: it reuses its board
query; `start` caches the owner kind in its session).

**Constraints**: no workflow, permission or secret-name change; `check --json` format version
stays 2; no prompt for a secret; the agent never sees the key or its path; published text neutral.

**Scale/Scope**: about 120 lines of code, 300 lines of tests, one guide reference section rewritten
and about 120 lines of docs.

## Constitution Check

| Principle | Status |
| --- | --- |
| I. Toolkit scope | Pass: helps every adopter choose the safer credential; nothing repository-only. |
| II. Spec-driven | Pass: planned entry 005; spec and plan merge before tasks. |
| III. Traceable work | Pass: one Phase, its issue created by the sync. |
| IV. Quality gate | Pass: tests before code; guard test for the key rule; reference tests for the guide; walkthroughs W1 to W6 in `quickstart.md`. |
| V. Security | Pass with a required step: secret guidance changes, so `security-auditor` runs on the implementation diff. No workflow, permission or trigger change; the key stays in the browser and the user's terminal. |
| VI. Neutrality | Pass: the App name comes from the adopter's project name. |
| VII. Git workflow | Pass: issue-backed branches. |

Re-checked after design: no violations.

## Project Structure

### Documentation (this feature)

```text
specs/005-github-app-as-the-preferred-board-credential/
├── plan.md
├── research.md
├── data-model.md
├── quickstart.md
├── contracts/
│   └── credential-output.md
└── tasks.md             # generated on the Phase 1 branch after this PR merges
```

### Source Code (repository root)

```text
scripts/
├── bootstrap_github.py      # read_owner_type, app_registration_url, app_name; report_credentials lines
├── bootstrap_steps.py       # detect_board_credential: owner-aware titles, actions, details; key_command
├── bootstrap_check.py       # plain-text check: shows the new Recommended/Warning lines
├── bootstrap_start.py       # owner note in the project_context preview; new github lines kept out of
│                            # the github_settings preview and digest; credential note with the link
└── test_*.py                # see Testing
.agents/skills/bootstrap-guide/references/board.md   # App first; owner question; delete the key file
.agents/skills/bootstrap-guide/SKILL.md               # pointer to the owner question, if needed
docs/bootstrap.md            # Choose the owner, Board credentials reorder, key leak, move later,
                             # machine-readable status tables; drop the published entry-005 mention
docs/spec-workflow.md, scripts/README.md              # credential wording and bootstrap.py output
```

**Structure Decision**: existing modules only; the owner read lives in `bootstrap_github.py` next
to the other `gh` reads, and both `check` and `start` call it.

## Phases

One Phase: the three parts share the owner read and the same docs section, and each is small.

## Complexity Tracking

None.
