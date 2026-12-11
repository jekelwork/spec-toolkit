# Implementation Plan: Lean agent instructions with enforced rules

**Branch**: `250-spec-019-create-and-approve-spec-and-plan` | **Date**: 2026-12-10 | **Spec**: [spec.md](spec.md)

**Input**: Feature specification from `specs/019-lean-agent-instructions-with-enforced-rules/spec.md`

## Summary

Cut `AGENTS.md` to an adopter-owned "Project rules" section plus at most 800 words of toolkit rules
that need judgment (from the `## Toolkit rules` heading on), and replace every rule a check can
enforce with that check (constitution principle VIII). Phase 1 moves procedures into two new skills
(`start-work`, `open-pull-request`), moves bootstrap-only text into `bootstrap-guide`, deletes prose
for rules that are already checked, and adds a rule map with a reference test, a word-budget test, a
pull request "Rule change" line check, a required YAML and JSON format check, and the principle in
bootstrap's constitution list. Phase 2 adds `start_work.py`; Phase 3 `pr_ready.py` with a shared
repository-checks script and the up-to-date ruleset rule; Phase 4 the Spec Kit checks (clarify or
spike recorded, the plan's Blast radius section, test-task order, pinned mandatory hooks, no
task-to-issue skill), `work_status.py` and `open_decisions.py`. Every Phase deletes the prose its
checks replace and updates the rule map.

## Technical Context

**Language/Version**: Python 3.11+ (standard library only); POSIX sh for Git hooks; YAML for
workflows

**Primary Dependencies**: `gh` CLI (REST and GraphQL), Git, lefthook and Prettier (Node tooling
only, versions locked in `package-lock.json`)

**Storage**: files in the repository (`AGENTS.md`, `docs/rule-map.md`, skills); GitHub issues,
comments and labels

**Testing**: `unittest` (`python3 -m unittest discover -s scripts -p 'test_*.py'`), with the
existing `fake_github.py` for GitHub calls; reference tests for instruction text; pilot runs on a
scratch repository for live GitHub behaviour

**Target Platform**: macOS and Linux (WSL on Windows) developer machines; GitHub Actions
`ubuntu-latest`

**Project Type**: toolkit of command-line scripts, CI workflows, skills and instruction files,
published as a GitHub template

**Performance Goals**: each command finishes in under 10 seconds on a typical repository, except
`pr_ready.py`, whose time is the local test suite's

**Constraints**: every check works the same for Copilot, Codex and Claude Code (FR-029); no
third-party Python packages; generated Spec Kit files are never edited by hand; published files
stay neutral (principle VI)

**Scale/Scope**: `AGENTS.md` is 4,235 words today; 4 Phases; 8 new scripts, 3 new skills, changes
to 3 workflow files

## Constitution Check

*GATE: Must pass before Phase 0 research. Re-check after Phase 1 design.*

| Principle | Check | Status |
| --- | --- | --- |
| I. Toolkit Scope | Serves every adopter: shorter instructions, a section for their rules, checks they inherit | Pass |
| II. Spec-Driven Development | Roadmap entry 019 is `planned`; this spec-and-plan PR merges before tasks | Pass |
| III. Traceable Work Tracking | Phases become Phase issues; `T###` stay checkboxes | Pass |
| IV. Quality Gate | Each check is test-first; each moved guard test is shown failing with its rule removed; instruction text gets reference tests | Pass (planned) |
| V. Security | `security-auditor` before the pull request of: Phase 1 (a `pull_request_target` step in `pr-conventions.yml`, a new required "YAML and JSON format" job, `REQUIRED_CHECKS` in `scripts/bootstrap_github.py`) and Phase 3 (the ruleset change). The new workflow steps copy the existing Door step's handling of untrusted input | Pass (planned) |
| VI. Neutrality | New scripts, skills and docs use only `project-context.toml` values; this repository's "Project rules" section stays empty, and a fresh-export test checks it | Pass |
| VII. Git Workflow | `start_work.py` pulls `main` and creates issue-backed branches; it never commits or pushes | Pass |
| VIII. Automated Enforcement | This entry implements it; rules a check covers only in part are mapped `partly` with the checked part named | Pass |
| Technology Baseline | Python stdlib, POSIX sh, Node only for Prettier and lefthook | Pass |
| Merge Gates | `code-reviewer` on every final diff; `security-auditor` where V applies | Pass (planned) |

Post-design re-check: Pass. The design adds no dependency and no agent-specific hook. The
`after_clarify` hook is a Spec Kit hook backed by a script and a CI check, which is how principle
VIII counts it.

## Project Structure

### Documentation (this feature)

```text
specs/019-lean-agent-instructions-with-enforced-rules/
├── plan.md
├── research.md
├── data-model.md
├── quickstart.md
├── contracts/
│   ├── agents-md-layout.md
│   ├── rule-map.md
│   ├── pr-body-rule-change.md
│   ├── start-work-cli.md
│   ├── pr-ready-cli.md
│   ├── spec-kit-checks.md
│   └── resume-and-open-decisions-cli.md
└── tasks.md             # created later by speckit-tasks on the Phase 1 branch
```

### Source Code (repository root)

```text
AGENTS.md                               # P1: Project rules + "## Toolkit rules" (≤800 words)
docs/rule-map.md                        # P1: rule → enforcer table (new)
docs/bootstrap.md                       # P1: "Automated enforcement" in the constitution list
docs/review-and-approvals.md            # P1: Rule change line next to Merge danger
.github/pull_request_template.md        # P1: Rule change line
.prettierignore                         # P1: leave out JSON written by Spec Kit
.agents/skills/start-work/SKILL.md      # P1 (steps), P2 (calls start_work.py) (new)
.agents/skills/open-pull-request/SKILL.md   # P1 (steps), P3 (calls pr_ready.py) (new)
.agents/skills/bootstrap-guide/         # P1: bootstrap-only text from AGENTS.md
.agents/skills/clarify-record/SKILL.md  # P4: after_clarify hook skill (new)
.specify/extensions.yml                 # P4: after_clarify hook entry
lefthook.yml                            # P1: Prettier glob adds JSON
.github/workflows/toolkit.yml           # P1: format job; P3: calls repository_checks.py
.github/workflows/pr-conventions.yml    # P1: Rule change check
.github/workflows/spec-pr-phases.yml    # P4: clarify, Blast radius, tasks-order checks
scripts/
├── pr_conventions.py                   # P1: check-rule-change subcommand
├── bootstrap_github.py                 # P1: new required check; P3: up-to-date rule
├── bootstrap_steps.py                  # P1: constitution section list
├── roadmap_issues.py                   # P1: issue-body pointer text (old lines kept as legacy)
├── toolkit-export.toml                 # P1: publish docs/rule-map.md and the new skills
├── test_agents_index.py                # P1: index allows 6 to 16 rows
├── test_blast_radius_rules.py         # P2: escalation rule names the critical-review comment
├── start_work.py                       # P2 (new)
├── repository_checks.py                # P3 (new): the Repository tools command list
├── pr_ready.py                         # P3 (new)
├── check_spec_pr_phases.py             # P4: clarify-recorded, blast-radius-section
├── check_tasks_order.py                # P4 (new)
├── clarify_record.py                   # P4 (new)
├── spec_kit_hooks.py                   # P4 (new): one reader for extensions.yml hooks
├── agent_setup.py                      # P4: pinned mandatory hooks, no taskstoissues skill
├── work_status.py                      # P4 (new)
├── open_decisions.py                   # P4 (new)
├── test_agents_md_budget.py            # P1 (new)
├── test_rule_map.py                    # P1 (new)
└── test_*.py                           # guard tests retargeted; one new test file per script
scripts/README.md                       # every new command documented
```

**Structure Decision**: the repository's existing layout. Scripts live flat in `scripts/` with a
`test_<name>.py` beside each, skills in `.agents/skills/<name>/SKILL.md`, docs in `docs/`. No new
top-level directory.

## Phases and delivery

Each Phase is one Phase issue and one or more pull requests. Each pull request deletes the prose
its checks replace, updates `docs/rule-map.md`, and keeps `AGENTS.md` within its budget. The plan
is escalated for every Phase (shared contracts change: new commands, a new pull request body line);
this plan's `critical-review` covers all four, and each Phase repeats it only if its design moves
away from this plan.

1. **Phase 1 - Slim AGENTS.md** (US1; FR-001 to FR-010, FR-009a). Order: first an inventory of
   today's rules with a word cost for each rule that stays, which becomes the rule map; then the
   skills receive the moved text; then `AGENTS.md` is cut; then the guard tests follow the text;
   then the budget test is switched on. The format check, the Rule change check and the export
   entries land in the same Phase.
   - *Noticed*: the budget, rule map, guard and fresh-export tests; the required "YAML and JSON
     format" check. Once `REQUIRED_CHECKS` names it, the "Default branch ruleset" check reports
     drift (on the Phase 1 pull request itself, then here and for adopters) until an admin runs
     `bootstrap.py github --apply`, which must happen only after the new job is on `main`;
     otherwise open pull requests wait for a check that never runs. Both go in the pull request and
     `docs/bootstrap.md`.
   - *Undone*: revert the pull request; the old `AGENTS.md` and tests come back together. The
     required check is removed in the repository's ruleset settings on GitHub, because bootstrap
     only adds check names.
2. **Phase 2 - start_work.py** (US2; FR-011 to FR-018). Before implementation, a separate SPEC
   pull request amends 003's FR-019 (FR-018). `start-work` then calls the command, and the
   `open-pull-request` skill says that a Phase pull request with blockers still needs a person to
   add the `prerequisites-acknowledged` label for the roadmap gate.
   - *Noticed*: refusals name the rule; after an exit 2 the command prints what it already did.
   - *Undone*: delete the branch and the worktree it printed; nothing else is written.
3. **Phase 3 - pr_ready.py and the ruleset** (US3; FR-019, FR-020). Also escalated for
   `protection-weakened`: the ruleset change touches `scripts/bootstrap_github.py`.
   - *Noticed*: `bootstrap.py github --check` reports a ruleset without the up-to-date rule; after
     the merge the "Default branch ruleset" check fails, here and for adopters, until an admin
     runs `bootstrap.py github --apply` (written in the pull request and `docs/bootstrap.md`).
   - *Undone*: the setting is turned off in the repository's ruleset settings on GitHub;
     `--allow-weaken` does not touch it.
4. **Phase 4 - Spec Kit checks and resuming** (US4; FR-022 to FR-027, FR-022a).
   - *Noticed*: each check has a failing fixture; the clarify check's message names
     `clarify_record.py`.
   - *Undone*: revert the pull request; the hook entry and checks go together.

## Risks

- **Moving pinned text breaks guard tests silently**: each guard test is moved in the same commit
  as its text and shown failing with the rule removed (principle IV).
- **The budget is tight**: Phase 1 ended at 799 of 800 words; since 2026-12-11 (#265) the "Where to
  find what" table is not counted, which leaves room for later rules, and its rows stay 6 to 16.
- **Merge conflicts with 003 and 005**: both touch `AGENTS.md` and `docs/bootstrap.md`; Phase 1
  merges `origin/main` before its review.
- **Agents that do not load skills on their own**: `AGENTS.md` names each skill by path.
- **The tasks-order check misreads a task**: it fails only on certain cases and warns on the rest
  (research R6).
- **A new `pull_request_target` step reads untrusted input**: it runs the base commit's code and
  copies the Door step's handling (research R4).

## Blast radius

Irreversible failure in reach: protection-weakened — a real repository's rulesets, required checks, approvals or board are weakened without notice, so changes merge unreviewed.

Irreversible failure in reach: leak-to-template — a published file names this repository, its maintainers or its issues, or carries a secret, and every new project copies it.
- Escalated: shared contract changes; needs a `critical-review` review of this plan before the branch starts.
- Files: `./AGENTS.md`, `docs/rule-map.md`, `docs/bootstrap.md`, `docs/review-and-approvals.md`, `.github/pull_request_template.md`, `./.prettierignore`, `.agents/skills/start-work/SKILL.md`, `.agents/skills/open-pull-request/SKILL.md`, `.agents/skills/bootstrap-guide/SKILL.md`, `.specify/extensions.yml`, `./lefthook.yml`, `.github/workflows/toolkit.yml`, `.github/workflows/pr-conventions.yml`, `.github/workflows/spec-pr-phases.yml`, `scripts/pr_conventions.py`, `scripts/bootstrap_steps.py`, `scripts/roadmap_issues.py`, `scripts/bootstrap_github.py`, `scripts/check_spec_pr_phases.py`, `scripts/agent_setup.py`, `scripts/toolkit-export.toml`, `scripts/test_agents_index.py`, `scripts/test_agents_md_budget.py`, `scripts/test_blast_radius_rules.py`, `scripts/README.md`
- Route: code · profile: critical-review
- Overlaps: #16 changes the same file `.github/workflows/toolkit.yml`: fine in parallel, expect merge conflicts; #45 changes the same file `./AGENTS.md`: fine in parallel, expect merge conflicts; #221 changes the same file `docs/bootstrap.md`: fine in parallel, expect merge conflicts; #244 changes the same file `./.prettierignore`: fine in parallel, expect merge conflicts; specs/005-github-app-as-the-preferred-board-credential changes the same file `docs/bootstrap.md`: fine in parallel, expect merge conflicts
- Compared: 10 issues and 5 features in progress (8 name no files; skipped 0 from outside contributors)

<!-- blast-radius: route=code profile=critical-review compared=15 -->

## Complexity Tracking

No violations to justify.
