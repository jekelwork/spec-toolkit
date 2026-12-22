# Implementation Plan: One command module for gh and git

**Branch**: `335-spec-022-create-and-approve-spec-and-plan` | **Date**: 2026-12-21 | **Spec**: [spec.md](./spec.md)

## Summary

A new module, `scripts/gh_git.py`, becomes the only place outside the tests that starts `gh` or
`git`, and the only one that reads the board credential. It owns the working directory, the
environment (the board credential only on board commands marked `board=True`, never on `git`), the
rate-limit retry for every `gh` call that is safe to repeat, one `CommandError` with tokens masked,
and JSON parsing.
Scripts call `gh_git.run_gh(...)` and `gh_git.run_git(...)` directly; their own helpers go away.
Tests swap the runner once with `gh_git.using(gh=fake)`, where the fake is `scripts/fake_github.py`,
instead of `run=` lambdas and per-script patches; under the test suite the real `gh` refuses to
start, so a test that forgets the fake fails instead of reaching GitHub. An AST guard test lists the
files not yet moved and only lets the list shrink; a separate permanent list names the
self-contained scripts the agent hooks run on their own, which may start `git` themselves and
nothing else (today `autonomy.py`, from 021). The work comes in three Phases: the module with the
sync and `blast_radius.py` callers, then the bootstrap, then the remaining `git` callers. Design:
[research.md](research.md), [contract](contracts/gh-git-module.md).

## Technical Context

**Language/Version**: Python 3.11+, standard library only (constitution Technology Baseline).

**Primary Dependencies**: none new; `gh` and `git` as today.

**Storage**: none.

**Testing**: `unittest` in `scripts/`: new `test_gh_git.py` (the module: retry with a stub `sleep`,
error form, `check=False`, JSON, token routing, the `board=True` refusal, masking and the token
refusal, the fail-closed test mode, the `git` options `isolated`, `binary` and `errors`, the `gh`
`timeout`, missing program) and `test_gh_git_guard.py` (the AST guard, its shrinking list and its
self-contained exceptions). Existing tests of every moved script switch to
`gh_git.using(gh=FakeGitHub(...))`, and those that need Git use a real temporary repository (R7). `fake_github.py` gains the keyword interface of the contract and the `gh`
commands the bootstrap uses (Phase 2).

**Target Platform**: GitHub Actions (ubuntu) and the adopter's or maintainer's machine with `gh`
and `git`.

**Project Type**: CLI scripts inside the toolkit repository (all published).

**Performance Goals**: no extra call; a rate-limited call waits at most 5 × 60 s, as the sync does
today.

**Constraints**: no command's effect changes (FR-012, FR-016); exit codes stay; the board
credential only on board calls and tokens never in messages, kept output or recorded calls (FR-006,
FR-014); the test suite never reaches GitHub (FR-015); published files name no adopter
(constitution VI).

**Scale/Scope**: the module about 150 lines and its tests about 300; 21 scripts changed (15 that
start `gh` or `git`, 6 that use a shared helper); the largest test change is the bootstrap's
(`test_bootstrap_start.py`, `test_bootstrap.py`, `test_bootstrap_steps.py`) in Phase 2.

## Constitution Check

*GATE: Must pass before Phase 0 research. Re-checked after Phase 1 design: still passes.*

| Principle | Check | Result |
| --- | --- | --- |
| I. Toolkit Scope | Adopters get the same scripts with one shared retry and error form; nothing specific to this repository is published. | Pass |
| II. Spec-Driven Development | Entry 022 is `planned`; spec and plan merge in their own PR; `tasks.md` is generated on the Phase 1 branch. | Pass |
| III. Traceable Work Tracking | Three Phases become three Phase issues through the roadmap sync. | Pass |
| IV. Quality Gate | The module's behaviour gets failing tests first; moved scripts keep their tests green, switched to the fake; the guard is shown failing with a planted call, with a stale entry on either list, with a planted `gh` call or `shell=True` in a self-contained script, and with a self-contained script that imports a sibling script. | Pass |
| V. Security | The module decides which token each call carries; the board-credential rule, its restriction to board commands, masking and the fail-closed test mode (FR-006, FR-014, FR-015) are tested in Phase 1. `security-auditor` reviewed this spec and plan, and its findings are folded in. `security-auditor` also reviews the Phase 1 pull request (token routing). | Pass |
| VI. Neutrality | The module and its messages are generic. | Pass |
| VII. Git Workflow | Issue-backed branches, maintainer-approved commits, 0 required approvals. | Pass |
| VIII. Automated Enforcement | "Only the module starts `gh` or `git`, apart from `git` in the self-contained scripts of FR-010" and "no script swaps the runner" are the guard test, not prose (FR-008, FR-010). | Pass |
| Technology Baseline | Standard library only (`subprocess`, `ast`, `json`). | Pass |

## Phases

Each Phase is one Phase issue and one pull request; every file moves whole in one Phase, so the
guard list is per file.

1. **Phase 1: the module, the fake, the guard, the sync and `blast_radius.py` callers.** Add
   `gh_git.py`, `test_gh_git.py`, `test_gh_git_guard.py` (list: every file of Phases 2 and 3;
   permanent exception list: `autonomy.py`), the fake's keyword interface. Move
   `sync-task-issues.py`, `project_board.py`, `sync-roadmap-issues.py`, `sync-project-status.py`,
   `roadmap_gate.py`, `roadmap_status.py`, `blast_radius.py`,
   `start_work.py`, `work_status.py`, `open_decisions.py`, `pr_blast_radius.py`, and their tests.
   `sync-task-issues.py`'s `gh` stays as a thin caller of the module until Phase 2, because the
   bootstrap still swaps it (R8); the sync's own functions, such as `load_issues`, keep calling that
   `gh` by name so the swap still takes effect. Add `scripts/gh_git.py` and `scripts/test_gh_git_guard.py` to the
   `protection-weakened` and `leak-to-template` paths. Touches `project_board.py`
   (`protection-weakened`): `critical-review` plan and review; `security-auditor` on the token
   routing.
2. **Phase 2: the bootstrap.** Move `bootstrap.py`, `bootstrap_check.py`, `bootstrap_github.py`,
   `bootstrap_start.py`, `bootstrap_steps.py`; drop the `run=` parameter and `run_command`, and
   delete `_sync_gh_through`, the swap of `project_board.sync.gh` and the thin `sync.gh`. Extend the fake to the
   bootstrap's `gh` commands; bootstrap tests use temporary Git repositories. Touches
   `bootstrap_github.py` (`protection-weakened`): `critical-review` plan and review.
3. **Phase 3: the remaining `git` callers.** Move `agent_setup.py`, `check_discoverable_code.py`
   (added by 023 after the inventory), `check_spec_pr_phases.py`, `export_toolkit.py`,
   `pr_ready.py`, `project_context.py`; delete the guard list (the permanent exception list stays).
   Touches `project_context.py` (`protection-weakened`) and `export_toolkit.py`
   (`leak-to-template`): `critical-review` plan and review.

## Project Structure

### Documentation (this feature)

```text
specs/022-one-command-module-for-gh-and-git/
├── plan.md
├── research.md
├── data-model.md
├── quickstart.md
├── contracts/gh-git-module.md
└── tasks.md             # generated on the Phase 1 branch
```

### Source Code (repository root)

```text
scripts/
├── gh_git.py                 # new: the command module
├── test_gh_git.py            # new: the module's tests
├── test_gh_git_guard.py      # new: the AST guard, its shrinking list and its permanent exceptions
├── fake_github.py            # the test runner for gh (keyword interface, more commands)
├── (21 scripts moved onto gh_git, listed per Phase above, and their tests)
project-context.toml          # gh_git.py and test_gh_git_guard.py added to two irreversible-failure paths
docs/ and scripts/README.md   # the module and the test seam described where the helpers were
```

**Structure Decision**: one new module next to the scripts it serves; no package, matching how
`scripts/` is laid out today.

## Blast radius

Irreversible failure in reach: protection-weakened — a real repository's rulesets, required checks, approvals or board are weakened without notice, so changes merge unreviewed.

Irreversible failure in reach: leak-to-template — a published file names this repository, its maintainers or its issues, or carries a secret, and every new project copies it.
- Escalated: shared contract changes; needs a `critical-review` review of this plan before the branch starts.
- Files: `scripts/sync-task-issues.py`, `scripts/project_board.py`, `scripts/sync-roadmap-issues.py`, `scripts/sync-project-status.py`, `scripts/roadmap_gate.py`, `scripts/roadmap_status.py`, `scripts/blast_radius.py`, `scripts/start_work.py`, `scripts/work_status.py`, `scripts/open_decisions.py`, `scripts/pr_blast_radius.py`, `scripts/bootstrap.py`, `scripts/bootstrap_check.py`, `scripts/bootstrap_github.py`, `scripts/bootstrap_start.py`, `scripts/bootstrap_steps.py`, `scripts/agent_setup.py`, `scripts/check_discoverable_code.py`, `scripts/check_spec_pr_phases.py`, `scripts/export_toolkit.py`, `scripts/pr_ready.py`, `scripts/project_context.py`, `scripts/fake_github.py`, `scripts/repository_checks.py`, `./project-context.toml`, `scripts/README.md`
- Route: code · profile: critical-review
- Overlaps: #45 changes the same file `scripts/sync-task-issues.py`: fine in parallel, expect merge conflicts; #221 changes the same file `scripts/bootstrap.py`: fine in parallel, expect merge conflicts; specs/021-autonomy-modes changes the same file `scripts/pr_blast_radius.py`: fine in parallel, expect merge conflicts; specs/023-discoverable-code-checks-and-refactor changes the same file `scripts/sync-task-issues.py`: fine in parallel, expect merge conflicts
- Compared: 12 issues and 5 features in progress (7 name no files; skipped 0 from outside contributors)

<!-- blast-radius: route=code profile=critical-review compared=17 -->

## Complexity Tracking

None.
