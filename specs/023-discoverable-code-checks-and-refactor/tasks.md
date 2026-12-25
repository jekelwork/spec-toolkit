---
description: 'Task list for Discoverable code checks and refactor'
---

# Tasks: Discoverable code checks and refactor

**Input**: Design documents from `specs/023-discoverable-code-checks-and-refactor/`
(plan.md, spec.md, research.md D1–D14, data-model.md, contracts/check-discoverable-code-cli.md,
quickstart.md)

**Tests**: Required. Constitution IV (quality gate) applies: every behaviour change has a test task
written before its implementation task, and the test is shown failing before the implementation
makes it pass; every guard test is shown failing with the rule it protects removed. Tests use
`unittest` with fixture modules written to temporary directories (and a temporary Git repository
for the base comparison); no unit test calls the network. The refactor Phases keep every existing
test unweakened (SC-006).

**Organization**: Each `## Phase` is one GitHub Phase issue (plan.md "Phases"). Phase 1 adds the
check (User Story 1). Phase 2 merges the copied helpers (User Story 2), Phase 3 fixes names,
docstrings, error openings and the sync script names (User Story 3), Phase 4 splits the large
modules (User Story 4). Phases 2 to 4 start after 022's pull requests that touch the same scripts
have merged (research D13), each after the previous Phase's pull request is merged.

## Format: `[ID] [P?] [Story] Description`

- **[P]**: Can run in parallel (different files, no dependencies on incomplete tasks)
- **[Story]**: Which user story the task belongs to (US1, US2, US3, US4)

---

## Phase 1: The discoverable-code check

**Goal**: one repository-only check, `scripts/check_discoverable_code.py`, reports the five rules
of data-model.md "Rule" against a committed baseline that only shrinks, runs as the `Discoverable
code` job of the `Toolkit source` workflow, and is excluded from the template export (User Story 1;
FR-001–FR-007; SC-001, SC-002, SC-005).

**Independent test**: quickstart "Phase 1 — the check", steps 1 to 7.

**Checkpoint**: the full `scripts/` suite passes with every new test seen failing first;
`python3 scripts/check_discoverable_code.py` prints `Discoverable code: ok (<k> known in the
baseline)` and exits 0; `python3 scripts/export_toolkit.py --check` passes; the `Discoverable code`
job passes on the pull request.

### Setup

- [x] T001 Run the full `scripts/` suite (`python3 -m unittest discover -s scripts -p 'test_*.py'`) and `python3 scripts/repository_checks.py` on the Phase 1 branch before any change and record that they pass, so later failures are this Phase's.

### File selection and the five rules (US1)

- [x] T002 [US1] Write failing tests in the new `scripts/test_check_discoverable_code.py` for the checked files (research D3, FR-007): every `.py` file in `scripts/` and its subfolders is read except `test_*.py`, `scripts/langfuse_tracing_lib/` and `scripts/__pycache__/`; `fake_github.py`, `display_text_testing.py` and `skill_text_helpers.py` feed only the file-name and size rules and never count as importers; nothing outside `scripts/` is read; and for the `bare-role-file` rule (research D4; data-model.md Rule `bare-role-file`, Violation.name `-`): each listed stem, with and without leading underscores, fails in the top folder and a subfolder, while `__init__.py`, `__main__.py` and a domain-prefixed stem such as `skill_text_helpers.py` pass (depends on T001).
- [x] T003 [US1] Implement T002 in the new `scripts/check_discoverable_code.py`: the file walk, the `ast.parse` of each file (a file that cannot be parsed is a usage error named in its message, exit 2), the Violation shape of data-model.md (`rule`, `file`, `name`, `line`, `detail`) and the `bare-role-file` rule (depends on T002).
- [x] T004 [US1] Write failing tests in `scripts/test_check_discoverable_code.py` for the `duplicate-body` rule (research D5; data-model.md Rule `duplicate-body`, Violation.name): two top-level functions, or methods, with the same arguments and body in two different files fail, one violation per site, each naming the others; different names and different docstrings still count as a copy; bodies of fewer than three statements, equal bodies within one file, and same-named functions with different bodies pass (depends on T003).
- [x] T005 [US1] Implement T004 in `scripts/check_discoverable_code.py` (depends on T004).
- [x] T006 [US1] Write failing tests in `scripts/test_check_discoverable_code.py` for the `message-opening` rule (research D6, spec Edge Cases; data-model.md Violation.name for `message-opening`): `raise E(...)` with its first positional or `message=` argument; `sys.exit(...)` and `raise SystemExit(...)` only for a string literal, an f-string, a `+` chain or `str(...)`; a literal, an f-string opening with non-space literal text and a `+` chain whose leftmost operand passes all pass; an f-string opening with a value (`f"{name}: broken"`), `str(error)`, a name, an attribute, a call or a subscript fail; `raise`, `raise error`, `raise X from error` without a message, `sys.exit(main())`, `sys.exit(1)` and `sys.exit(code)` are skipped; the key is the enclosing qualified function name plus the `ast.unparse` source cut to 80 characters, so adding lines above the raise keeps the key. Review refined how the message is picked (the first plainly-text argument, factories skipped, conditionals and literal-opening templates pass); research D6 as amended by #370 is the current rule (depends on T005).
- [x] T007 [US1] Implement T006 in `scripts/check_discoverable_code.py` (depends on T006).
- [x] T008 [US1] Write failing tests in `scripts/test_check_discoverable_code.py` for the module index and the `imported-name` rule (research D7, FR-005a, FR-009's check part; data-model.md Rule `imported-name`, Violation.name and "Module index"): `from m import name`, `import m` then `m.name`, a module-level and an in-function binding from `importlib.util.module_from_spec` or `importlib.import_module`, a same-file loader function using `spec_from_file_location` with a literal file name (the `project_board._load_sync` pattern), another module's binding bound locally (`sync = project_board.sync`) and used in a chain (`project_board.sync.load_issues`), and a hyphenated file mapped to its stem; a one-word name fails (words split on `_` and lower-to-upper changes, leading underscores ignored, dunders skipped), a function or class without a docstring fails, an upper-case constant needs only two words; a name imported only by tests or by the three test helpers, or not imported at all, passes; the message names one importing module and whether the name is `one word` or has `no docstring` (depends on T007).
- [x] T009 [US1] Implement T008 in `scripts/check_discoverable_code.py` (depends on T008).
- [x] T010 [US1] Write failing tests in `scripts/test_check_discoverable_code.py` for the `module-size` rule (research D8; data-model.md Rule `module-size`, Baseline entry stale rule): a checked file of 801 lines fails with its size and the limit, one of 800 passes, lines are counted with `splitlines()`, and the three test helpers are checked too (depends on T009).
- [x] T011 [US1] Implement T010 in `scripts/check_discoverable_code.py` (depends on T010).

### Baseline, base comparison and output (US1)

- [x] T012 [US1] Write failing tests in `scripts/test_check_discoverable_code.py` for the baseline and the run result (research D9, D10; contracts/check-discoverable-code-cli.md "Check", "`--init-baseline`", "Baseline file"; data-model.md Baseline entry, Baseline, "Result of a run"): the file is read as sorted `rule<TAB>file<TAB>name` lines with `#` comments; an entry matches on `(rule, file, name)` and never on the line; a violation with no entry is new, an entry with no violation is stale (a `module-size` entry once its module is 800 lines or shorter); each problem prints its literal label line of the contract, including `Stale baseline entry: ...; run python3 scripts/check_discoverable_code.py --prune-baseline`; the summary line is `Discoverable code: <n> new, <m> stale, <a> added` or `Discoverable code: ok (<k> known in the baseline)`; a missing baseline exits 2 with a hint to run `--init-baseline`; `--init-baseline` writes every current violation sorted under the header comment and exits 0, and with the file present exits 2 with `Baseline already exists: scripts/discoverable_code_baseline.txt` and leaves it unchanged; `--init-baseline` with `--prune-baseline` or with `--base-ref`, and any unknown argument, are usage errors (exit 2); the check writes nothing (depends on T011).
- [x] T013 [US1] Implement T012 in `scripts/check_discoverable_code.py`: argument parsing, baseline reading and writing, matching, output and exit codes; each problem line opens with its rule's data-model.md Rule.label and ends with its Rule.fix hint, for all five rules (depends on T012).
- [x] T014 [US1] Write failing tests in `scripts/test_check_discoverable_code.py`, in a temporary Git repository, for the base comparison and `--prune-baseline` (FR-003a; research D9; contracts/check-discoverable-code-cli.md "Check" and "`--prune-baseline`"): with no options the base is `origin/main`, `--base-ref <ref>` names another; an entry not in the base's baseline prints `Baseline entry added: ...` and exits 1; an entry `(rule, new file, name)` passes only when the base has `(rule, old file, name)` and `git diff --find-renames --name-status --merge-base <base>` reports the rename (staged renames included), while a new entry for a renamed file still fails; when the base has no baseline the comparison is skipped and the summary says so; an unreadable base ref exits 2; `--prune-baseline` removes stale entries and rewrites renamed paths against `origin/main`, prints one line per change, never adds an entry and exits 0, after which the check passes; deleting the baseline and running `--init-baseline` with an added entry is caught by the base comparison (depends on T013).
- [x] T015 [US1] Implement T014 in `scripts/check_discoverable_code.py` (depends on T014).
- [x] T016 [US1] Write a failing test in `scripts/test_check_discoverable_code.py` that calls the check's run function in `scripts/check_discoverable_code.py` directly (not the CLI) on this repository's own `scripts/` against its committed baseline, with the base comparison turned off by that function's argument, and asserts exit 0 and a run under 10 seconds (SC-002, FR-004); it fails until T017 writes the baseline (depends on T015).
- [x] T017 [US1] Generate `scripts/discoverable_code_baseline.txt` with `python3 scripts/check_discoverable_code.py --init-baseline` on the branch rebased on `origin/main`, read every entry against the audit in the roadmap notes, and report to the maintainer any finding that looks like a false positive of a rule rather than a real violation (fix the rule with a test first, then regenerate). If `main` changes the checked scripts before this Phase merges, delete the file and regenerate it on the rebased branch, so the first baseline lists exactly `main`'s violations (FR-004) (depends on T016).

### Export, workflow and docs (US1)

- [x] T018 [P] [US1] Write a failing test: add `scripts/check_discoverable_code.py`, `scripts/test_check_discoverable_code.py` and `scripts/discoverable_code_baseline.txt` to `EXCLUDED_FILES` in `scripts/test_fresh_export.py` (FR-006, SC-005) (depends on T001).
- [x] T019 [P] [US1] Implement T018 in `scripts/toolkit-export.toml`: three exclude lines with a comment saying the check, its tests and its baseline are repository-only (`leak-to-template` is in reach; plan.md "Blast radius"); then run `python3 scripts/export_toolkit.py --check` (depends on T018).
- [x] T020 [P] [US1] Write failing tests in `scripts/test_toolkit_source_workflow.py` (research D11; contracts/check-discoverable-code-cli.md "Workflow job"): a job named `Discoverable code` checks out with `fetch-depth: 0` and `persist-credentials: false` and runs `python3 scripts/check_discoverable_code.py --base-ref "origin/$BASE_REF"` with `BASE_REF: ${{ github.base_ref }}` in that step's `env:` and no `${{` in its `run:`; the workflow keeps `pull_request` as its only trigger and `contents: read` as its only permission; replace `test_runs_only_the_manifest_check` with a test that the `Toolkit export` job still runs only the manifest check and the workflow has exactly these two jobs; show each guard failing with its rule removed (depends on T001).
- [x] T021 [US1] Implement T020 in `.github/workflows/toolkit-source.yml`: the `Discoverable code` job beside `Toolkit export`, with every action pinned to a full commit SHA (depends on T020).
- [x] T022 [US1] Document the check in `docs/publishing.md` only (research D11, constitution VI): the local command and its three options, that the baseline only shrinks and how to fix or prune an entry, the `Discoverable code` job in `Toolkit source`, the maintainer adding `Discoverable code` to the `main` ruleset's required checks after this Phase merges, and the three files in "What is excluded, and why"; do not name the check in `scripts/README.md` or any other exported file (depends on T017, T019, T021).

### Phase close

- [x] T023 Delete `scripts/discoverable_code_baseline.txt`, run `--init-baseline` again on the branch rebased on `origin/main` and confirm `git diff` shows no change (FR-004); run quickstart "Phase 1 — the check" steps 1 to 6 on a scratch branch that is never pushed, then the full `scripts/` suite, `python3 scripts/repository_checks.py`, `python3 scripts/agent_setup.py check` and `python3 scripts/check_tasks_order.py specs/023-discoverable-code-checks-and-refactor/tasks.md`, and record the results in the pull request (depends on T022).
- [x] T024 Run `code-reviewer` on the Phase 1 diff with the `critical-review` profile (`leak-to-template` is in reach through `scripts/toolkit-export.toml`); fix Critical and Required findings, relay the others with file:line, and fill the pull request's `Door:` line with why the export of published files stays unchanged (plan.md Phase 1) (depends on T023).

**After merge (maintainer)**: add `Discoverable code` to the required status checks of the `main` ruleset; this is the closing item of the Phase 1 issue (research D11).

---

## Phase 2: One home for each copied helper

**Goal**: `Refused`, `Failed` and the TOML string helper each have one definition in a non-test
module that their callers import, with exit codes, `Failed`'s `done` and `todo`, and every pinned
output byte-for-byte unchanged; the baseline loses the matching entries (User Story 2; FR-008,
FR-014, FR-015, FR-016; SC-004, SC-006).

**Independent test**: quickstart "Phases 2 to 4", plus `python3 scripts/agent_setup.py sync`
leaves today's generated agent files byte-for-byte unchanged.

**Checkpoint**: the full `scripts/` suite passes unchanged in behaviour; `python3
scripts/check_discoverable_code.py` exits 0 and the baseline diff only removes lines.

### Setup

- [x] T025 Run `python3 scripts/start_work.py` for this Phase's issue after 022's overlapping pull requests merged, read its overlap report for 006, 020, 021 and 022, run the full `scripts/` suite and `python3 scripts/check_discoverable_code.py`, and record that they pass (research D13).

### `Refused` and `Failed` (US2)

- [x] T026 [US2] Write failing tests in the new `scripts/test_work_command_errors.py` (named after the shared module of T027): `CommandRefused` and `CommandFailed` (T027) are importable from one module, `CommandFailed` carries `done` and `todo`, and `open_decisions` and `start_work` use the same two classes; extend `scripts/test_open_decisions.py` and `scripts/test_start_work.py` only where they do not already pin each caller's exit code for a refusal and a failure and the `done` and `todo` lines of a failure (depends on T025).
- [x] T027 [US2] Implement T026: move `Refused` and `Failed` into the new `scripts/work_command_errors.py` as `CommandRefused` and `CommandFailed` (two words, because the discoverable-code check reports a one-word name imported from another module and takes no new baseline entry for a moved name), each with a one-line docstring, update every user such as `scripts/work_status.py`, and import them in `scripts/open_decisions.py` and `scripts/start_work.py`; the new module needs no export change, since `scripts/**` is included (depends on T026).

### TOML string helper (US2)

- [x] T028 [US2] Write pinning tests in the new `scripts/test_toml_text.py` that pass against today's code before the merge (research D14): for `agent_setup.py`'s and `bootstrap.py`'s helpers, the output for plain text, quotes, backslashes, newlines, tabs, non-ASCII and every string today's agent definitions write is the same in both and recorded literally; add to `scripts/test_agent_setup.py` a test that `agent_setup.py sync` on today's `agent-definitions/` writes byte-for-byte today's files; then add the failing tests: one helper in `toml_text` writes those same bytes and escapes DEL (U+007F) and every other control character as TOML requires, and both callers use it (depends on T027).
- [x] T029 [US2] Implement T028 in the new `scripts/toml_text.py` from `bootstrap.py`'s escaper with a one-line docstring, and import it in `scripts/agent_setup.py` and `scripts/bootstrap.py`, removing both old definitions (depends on T028).

### Phase close

- [x] T030 [US2] Run `python3 scripts/check_discoverable_code.py --prune-baseline` and commit only the removed lines of `scripts/discoverable_code_baseline.txt`; confirm with `grep -rn "class Command\(Refused\|Failed\)\|class \(Refused\|Failed\)\|def toml_string" scripts --include='*.py'` outside `test_*.py` that each has one definition, that `read_comments` and the other `gh` and `git` helpers are untouched (FR-016), and that no duplicate-body entry remains other than those 022 owns (depends on T029).
- [ ] T031 Run the full `scripts/` suite, `python3 scripts/repository_checks.py`, `python3 scripts/agent_setup.py check` and `python3 scripts/export_toolkit.py --check`, then `code-reviewer` on the Phase 2 diff; fix Critical and Required findings and relay the others with file:line (depends on T030).

---

## Phase 3: Names, docstrings and messages that answer a search

**Goal**: the hyphenated sync scripts have snake_case names, generic imported names have names of
at least two words and one-line docstrings, error messages start with literal text, and the
baseline loses the matching entries (User Story 3; FR-009–FR-012, FR-014, FR-015; SC-004, SC-006).

**Independent test**: quickstart "Phases 2 to 4", plus no active reference to
`sync-project-status`, `sync-roadmap-issues` or `sync-task-issues` remains, and the constitution
amendment merged first.

**Checkpoint**: the full `scripts/` suite passes; `python3 scripts/check_discoverable_code.py` exits
0 and the baseline holds no `imported-name` or `message-opening` entries other than those 022 owns.

Three pull requests, in order: the constitution amendment (T033), the script renames (T034–T038),
then the names and messages (T039–T044).

### Setup

- [ ] T032 Run `python3 scripts/start_work.py` for this Phase's issue after the Phase 2 pull request merged, read its overlap report, run the full `scripts/` suite and `python3 scripts/check_discoverable_code.py`, and record that they pass (research D13).

### Constitution amendment

- [ ] T033 Through `speckit-constitution`, in its own pull request approved by the maintainer, make a PATCH amendment that rewords principle III's reference to the `sync-roadmap-issues.py` section of `scripts/README.md` as "the roadmap sync section of `scripts/README.md`" in `.specify/memory/constitution.md`, and update every link that points at that heading (FR-012, research D12). The rename pull request starts only after this merges (depends on T032).

### Sync script renames (US3)

- [ ] T034 [US3] Write failing tests: rename `scripts/test_sync_project_status.py`, `scripts/test_sync_roadmap_issues.py` and `scripts/test_sync_task_issues.py`'s loaders and command lines to the snake_case files `sync_project_status.py`, `sync_roadmap_issues.py` and `sync_task_issues.py`; add a test that every importer (`project_board.py`, `bootstrap_steps.py`, the roadmap and task syncs) still shares one loaded status-sync module per process (FR-011, research D12); add a reference test that no active file (docs, skills, workflows, `project-context.toml`, `docs/rule-map.md`, the `importlib` loaders) names a hyphenated sync script, with merged specs and the roadmap notes allowed (depends on T033).
- [ ] T035 [US3] Implement T034: `git mv` the three scripts to `scripts/sync_project_status.py`, `scripts/sync_roadmap_issues.py` and `scripts/sync_task_issues.py`, editing them only where they name the renamed scripts so Git reports the renames (research D9), and update the loader file names in `scripts/project_board.py`, `scripts/bootstrap_steps.py` and `scripts/sync_task_issues.py`; keep each loader sharing one module, or replace it with a plain import only if T034's sharing test still passes (depends on T034).
- [ ] T036 [US3] Update every active reference to the old names: `.github/workflows/*.yml`, `scripts/README.md` headings and links, `docs/`, `.agents/skills/`, `agent-definitions/`, `project-context.toml` and `project-context.example.toml` paths, `docs/rule-map.md` and `scripts/toolkit-export.toml` if it names them; then run `python3 scripts/agent_setup.py sync` so the generated files follow, and `python3 -m unittest scripts.test_docs_links` and `python3 scripts/agent_setup.py check` so every new reference resolves (constitution IV) (depends on T035).
- [ ] T037 [US3] Run `python3 scripts/check_discoverable_code.py --prune-baseline` so the entries follow the renames, and the check; it exits 0 (depends on T036).
- [ ] T038 [US3] Run `code-reviewer` with the `critical-review` profile on the rename diff (`project_board.py` puts `protection-weakened` in reach) and fill the pull request's `Door:` line; fix Critical and Required findings and relay the others with file:line (depends on T037).

### Names and error messages (US3)

- [ ] T039 [US3] Write failing tests for the renamed imported names: in each affected `scripts/test_*.py` (for example `test_blast_radius.py`, `test_display_text.py`, `test_path_globs.py`, `test_check_roadmap_spec_ids.py`), import and call the two-word names chosen for every `imported-name` baseline entry that 022 does not own, such as `blast_radius.Parser`, `scan` and `recheck`, `display_text.printable`, `quoted`, `cut` and `inline`, `path_globs.matches` and `check_roadmap_spec_ids.check`; list the old-to-new names in the pull request (FR-009) (depends on T038).
- [ ] T040 [US3] Implement T039: rename each name in its module in `scripts/`, give each function and class a one-line docstring with the plain-words phrase a search would use, and update every caller, test, doc, skill and workflow that names it (depends on T039).
- [ ] T041 [US3] Write failing tests in the affected `scripts/test_*.py` modules for every `message-opening` baseline entry 022 does not own: the message the user sees starts with literal text and keeps its meaning (FR-010, FR-014); an existing test that already pins the full message is updated to the new opening only, never removed (depends on T040).
- [ ] T042 [US3] Implement T041: give each of those `raise` and `sys.exit` messages in `scripts/` a literal opening that greps back to the raise, keeping its meaning and the command's exit code (depends on T041).
- [ ] T043 [US3] Run `python3 scripts/check_discoverable_code.py --prune-baseline` and commit only removed lines of `scripts/discoverable_code_baseline.txt`; confirm SC-004 with one `grep -rn "def <name>\|class <name>"` per renamed name outside `test_*.py`, and that the old names appear only in historical records (depends on T042).
- [ ] T044 Run the full `scripts/` suite, `python3 scripts/repository_checks.py`, `python3 scripts/agent_setup.py check`, `python3 scripts/export_toolkit.py --check` and `python3 scripts/pr_ready.py`, then `code-reviewer` on the names-and-messages diff; fix Critical and Required findings and relay the others with file:line (depends on T043).

---

## Phase 4: Each large module answers one question

**Goal**: `bootstrap_start.py`, `bootstrap_steps.py` and `blast_radius.py` are split by concept
into modules named after what they hold, each 800 lines or shorter, with no change in commands,
effects or message meaning; their size entries leave the baseline (User Story 4; FR-013–FR-015;
SC-006).

**Independent test**: quickstart "Phases 2 to 4", plus every resulting module is 800 lines or
shorter and the exported template's checks pass.

**Checkpoint**: the full `scripts/` suite passes; the baseline holds only entries 022 owns and the
size entries of the large modules this Phase does not split.

### Setup

- [ ] T045 Run `python3 scripts/start_work.py` for this Phase's issue after the Phase 3 pull requests merged, read its overlap report, run the full `scripts/` suite and `python3 scripts/check_discoverable_code.py`, and record that they pass; in the pull request, list the concepts each of the three modules holds and the new module name for each (plan.md "Structure Decision").

### Split (US4)

- [ ] T046 [US4] Write failing tests that import each moved function from its new module, in the existing `scripts/test_blast_radius.py` and its sibling `scripts/test_blast_radius_*.py` files, keeping every existing assertion; the size limit itself is already guarded by T016's run of the check on this repository (depends on T045).
- [ ] T047 [US4] Implement T046: split `scripts/blast_radius.py` by concept into new `scripts/` modules named after what each holds, each 800 lines or shorter, and update its callers, tests and `scripts/README.md` (depends on T046).
- [ ] T048 [US4] Write failing tests that import each moved function from its new module in `scripts/test_bootstrap_steps.py` and `scripts/test_bootstrap_start.py` (or the existing tests that cover them), keeping every existing assertion (depends on T047).
- [ ] T049 [US4] Implement T048: split `scripts/bootstrap_steps.py` and `scripts/bootstrap_start.py` by concept into new `scripts/` modules named after what each holds, each 800 lines or shorter, and update their callers, tests, `scripts/README.md` and `docs/bootstrap.md` where they name moved code (depends on T048).

### Phase close

- [ ] T050 [US4] Run `python3 scripts/check_discoverable_code.py --prune-baseline` and commit only removed lines; confirm the baseline holds only entries 022 owns and the size entries of modules over 800 lines this Phase does not split (FR-015, SC-003) (depends on T049).
- [ ] T051 Run the full `scripts/` suite, `python3 scripts/repository_checks.py`, `python3 scripts/agent_setup.py check`, `python3 scripts/export_toolkit.py --check`, `python3 -m unittest scripts.test_fresh_export` and `python3 scripts/pr_ready.py`, then `code-reviewer` on the Phase 4 diff; fix Critical and Required findings and relay the others with file:line (depends on T050).

---

## Dependencies & Execution Order

### Phase Dependencies

- **Phase 1** (US1): starts now; needs nothing from 022 (research D13).
- **Phase 2** (US2): after the Phase 1 pull request and 022's overlapping pull requests merged.
- **Phase 3** (US3): after Phase 2; the constitution amendment (T033) merges before the rename pull
  request, and the rename pull request before the names-and-messages pull request.
- **Phase 4** (US4): after Phase 3.

### Within Each Phase

- Each test task is written and seen failing before its implementation task.
- Phase 1: the rules (T002–T011) build on each other in `scripts/check_discoverable_code.py`, so
  they run in order; the baseline (T012–T017) needs all five rules; the export (T018–T019) and the
  workflow (T020–T021) are independent of the script and of each other; the docs (T022) come last.
- Every Phase ends with its baseline prune, the full checks and a `code-reviewer` pass.

### Parallel Opportunities

- Phase 1: T018–T019 (export) and T020–T021 (workflow) can run beside T002–T017 (the script), since
  they touch different files.
- Phase 2: T026–T027 (`Refused`, `Failed`) and T028–T029 (TOML helper) touch different files and
  can run in parallel; the prune (T030) waits for both.
- Phases 3 and 4 run in order, because their renames and splits touch the same modules.

---

## Parallel Example: Phase 1

```bash
# One writer per file: the script and its tests on one track, the export and workflow on others.
Task: "T002–T017 check script and tests in scripts/check_discoverable_code.py and scripts/test_check_discoverable_code.py"
Task: "T018–T019 export excludes in scripts/test_fresh_export.py and scripts/toolkit-export.toml"
Task: "T020–T021 Discoverable code job in scripts/test_toolkit_source_workflow.py and .github/workflows/toolkit-source.yml"
```

---

## Implementation Strategy

### MVP First (Phase 1 only)

1. Complete Phase 1: the check, its baseline, the export excludes, the workflow job and the docs.
2. **Stop and validate**: quickstart steps 1 to 7; the check passes on `main` and fails on each
   kind of new problem.
3. Merge; the maintainer makes `Discoverable code` a required check. From then on no pull request
   of any entry can add a listed kind of problem.

### Incremental Delivery

1. Phase 1 → the check stops new problems (MVP).
2. Phase 2 → copies merged; the baseline shrinks.
3. Phase 3 → names, docstrings, messages and script names fixed; the baseline shrinks.
4. Phase 4 → the large modules split; the baseline holds only what 022 owns and unsplit size
   entries.

---

## Notes

- The caller owns this file; sub-agents never edit it.
- Every task that changes code goes through `tdd-implementer`, with the `code-reviewer` review of
  each task's diff.
- Commit and push only with the maintainer's approval, between tasks.
