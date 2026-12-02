# Implementation Plan: Project interview in bootstrap

**Branch**: `138-spec-010-create-and-approve-spec-and-plan` | **Date**: 2026-12-01 | **Spec**: [spec.md](spec.md)

**Input**: Feature specification from `specs/010-project-interview-in-bootstrap/spec.md`

## Summary

The bootstrap gets a new user step, `project_brief`, between `project_context` and `constitution`.
Its skill call runs a new `project-brief` skill that asks seven plain questions, one at a time, and
writes `project-brief.md` at the repository root after the adopter's yes. The constitution and
roadmap skill calls read the brief instead of the project description, the bootstrap pull request
commits the brief, and `project.description` leaves the engine (an old key is accepted and ignored;
the `--description` flags stop with one plain line). Adding a step raises the `check --json` format
version to 2. The design adds one skill and one step and removes one question; everything else
reuses the existing step, skill-call and pull-request machinery ([research.md](research.md)).

**Update 2026-12-02 (#203)**: the skill can start from a brief the adopter already has (a path or
pasted text): it writes the standard brief from it and asks only what the document leaves open
(research D15–D17). Follow-ups offer the same four choices as the questions, the summary sentence is
never marked (D18, D19), and the constitution call says how "Where it runs" maps onto the Technology
baseline and the Dev environment (D20). These changes form a new Phase 4, after the Phases already in
`tasks.md` (Phase 1 is in PR #206), so the existing Phase numbers and issues stay as they are.

## Technical Context

**Language/Version**: Python 3.11+, standard library only (constitution, Technology Baseline)

**Primary Dependencies**: none new; `gh` and `git` as today

**Storage**: files in the adopter's repository (`project-brief.md`, `project-context.toml`)

**Testing**: `unittest` suites in `scripts/` and `evals/bootstrap-guide/`; skill text through
reference and rule tests built on `scripts/skill_text_helpers.py`; evaluation scenarios checked with
`python3 evals/bootstrap-guide/run.py --check` (no paid run)

**Target Platform**: the adopter's machine and coding agent (Claude Code, Codex, Copilot)

**Project Type**: CLI scripts, agent skills and documentation (toolkit template)

**Performance Goals**: n/a (interactive, human-paced)

**Constraints**: published files stay neutral (constitution VI); old `project-context.toml` files stay
valid; repositories bootstrapped before this feature still count as bootstrapped

**Scale/Scope**: about 10 source files, 2 skills (one new), 1 doc page, the evaluation fixtures

## Constitution Check

*GATE: Must pass before Phase 0 research. Re-check after Phase 1 design.*

| Principle | Check | Result |
| --- | --- | --- |
| I. Toolkit Scope | Serves every adopter through the template; no single-adopter content | Pass |
| II. Spec-Driven Development | Planned entry 010; spec and plan merge before tasks | Pass |
| III. Traceable Work Tracking | Work happens on the Phase issues the sync creates | Pass |
| IV. Quality Gate | Engine changes test-first; skill text by rule and reference tests with guard tests; eval scenarios by `run.py --check` | Pass |
| V. Security | No change to tokens, permissions or workflow triggers; the new skill follows the leaked-token rules; no `security-auditor` pass required | Pass |
| VI. Neutrality | The skill and brief template name no adopter or this repository; the toolkit repository keeps no `project-brief.md` | Pass |
| VII. Git Workflow | Issue-backed branches, pull requests | Pass |
| Technology Baseline | Standard library only | Pass |

Post-design re-check: still passes; no violations to justify.

## Project Structure

### Documentation (this feature)

```text
specs/010-project-interview-in-bootstrap/
├── plan.md
├── research.md
├── data-model.md
├── quickstart.md
├── contracts/
│   ├── project-brief-skill.md     # existing document, questions, options, brief format, approval
│   ├── check-json-changes.md      # new step, skill calls, format version 2
│   └── cli-changes.md             # init/start without --description, start stop text
└── tasks.md                       # created on the Phase 1 branch by speckit-tasks
```

### Source Code (repository root)

```text
.agents/skills/project-brief/SKILL.md          # new: the interview
.agents/skills/bootstrap-guide/SKILL.md        # format version 2, project_brief step
.agents/skills/bootstrap-guide/references/     # decisions.md, completion.md, bootstrap-review.md
scripts/bootstrap_steps.py                     # step, detection, skill calls, file sets, version
scripts/toolkit-export.toml                    # excludes a root project-brief.md
scripts/bootstrap_start.py                     # no description prompt/flag; brief committed
scripts/bootstrap.py                           # init without --description
scripts/bootstrap_check.py                     # plain check lists the brief
scripts/project_context.py                     # description accepted, ignored, dropped from the result
scripts/display_text.py                        # stale description comment
scripts/test_*.py                              # tests per change (+ test_project_brief_skill.py)
project-context.example.toml, scripts/README.md, docs/bootstrap.md, docs/review-and-approvals.md,
README.md, AGENTS.md
evals/bootstrap-guide/                         # profiles, rules, fixtures, new scenarios
```

**Structure Decision**: no new modules. The step is one more catalogue entry handled by the existing
detection, skill-call and stop code; the skill follows the `roadmap-write` pattern and gets its own
rule test file.

## Phasing

1. **Interview step and brief** (US1, US2, US3): the `project-brief` skill; the `project_brief`
   step with detection, skill call and stop text; the constitution and roadmap calls read the brief;
   the brief committed by the `pull_request` step but not a merge marker; format version 2 and the
   guide's references (the review and completion texts name the skill); the export exclusion; the
   docs for these.
2. **Description removed** (US4): `project_context.py`, `init`, `start`, the example file, the guide's
   decision rules, the evaluation's flag allowlists and init-flags scenario, and the docs.
3. **Evaluation scenarios** (FR-020): profiles, rules, fixtures and two scenarios, checked with
   `run.py --check`.
4. **Existing document and wording fixes** (US1 scenarios 4 and 6, FR-004, FR-006, FR-010,
   FR-023): the `project-brief` skill's start question, document handling, unreadable path, secret
   rule, follow-up choices and summary rule, with rule and guard tests in
   `scripts/test_project_brief_skill.py`; the new constitution call text in
   `scripts/bootstrap_steps.py` with its tests; `docs/bootstrap.md` "Project brief" (an existing
   document; a root `project-brief.md` is used as it is, and renaming it and giving its path gets
   the standard format) and the call example. The T008 guard phrases "with two suggestions" and "A
   token, key or 40-character hexadecimal string in an answer" change to the four choices and the
   new secret rule, and the Phase 3 `project-brief-vague-answer` scenario (T028) expects the
   follow-up's four choices. A new evaluation fixture `context-written-brief-from-document` (the
   Phase 3 `context-written-brief-missing` fixture plus `files/docs/idea.md`) and scenario
   `project-brief-from-document` (the skill asks the document question, reads the path, asks only
   the questions the document leaves open and shows the brief in the standard format), checked with
   `run.py --check` (no paid run). Walk QS-6.

Each Phase leaves the bootstrap working end to end: Phase 1 still accepts a description, Phase 2
removes it, Phase 3 adds only evaluation files, and Phase 4 changes only the skill, one call text,
docs and evaluation files. The template is not published between Phase 1
and Phase 2 (research D14).

## Complexity Tracking

No violations.
