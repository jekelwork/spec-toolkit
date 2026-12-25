---
description: 'Task list for One command module for gh and git'
---

# Tasks: One command module for gh and git

**Input**: Design documents from `specs/022-one-command-module-for-gh-and-git/`
(plan.md, spec.md, research.md R1–R9, data-model.md, contracts/gh-git-module.md, quickstart.md
steps 1–5)

**Tests**: Required. Constitution IV (quality gate) applies: every behaviour change has a test task
written before its implementation task, and the test is shown failing before the implementation
makes it pass; the guard test is shown failing with a planted call and with a stale entry on its
list. A moved script's test task removes the script from the guard's `NOT_YET_MOVED` list and
switches its tests to `gh_git.using(gh=FakeGitHub(...))`, so the guard and those tests fail until
the move is done. Tests use `unittest`, `scripts/fake_github.py` for `gh` and real temporary Git
repositories for `git` (research R7); no unit test calls the network. Test fixtures under
`scripts/` are published, so they use generic names (such as `example-org/example`), made-up token
values and no real issue numbers.

**Organization**: Each `## Phase` is one GitHub Phase issue and one pull request (plan.md
"Phases"); every script moves whole in one Phase, so the guard list is per file. Phase 1 adds the
module, the fake's keyword interface and the guard, and moves the sync, board and roadmap scripts
and the users of `blast_radius.py`'s `gh` (User Stories 1, 2 and 3). Phase 2 moves the bootstrap
and deletes the runtime swap (User Stories 1 and 2). Phase 3 moves the remaining `git` callers and
deletes the guard list (User Story 1). Each Phase starts after the previous Phase's pull request is
merged.

## Format: `[ID] [P?] [Story] Description`

- **[P]**: Can run in parallel (different files, no dependencies on incomplete tasks)
- **[Story]**: Which user story the task belongs to (US1, US2, US3)

---

## Phase 1: The module, the fake, the guard, the sync and blast_radius callers

**Goal**: `scripts/gh_git.py` runs every `gh` and `git` call of the sync, board and roadmap scripts
and of the users of `blast_radius.py`'s `gh`, with one error form, one rate-limit retry, the board
credential only on calls marked `board=True`, tokens masked, and a test mode that fails closed;
`scripts/fake_github.py` is its `gh` runner in tests; the guard test fails on any script outside its
shrinking list and its self-contained exceptions that starts `gh` or `git` itself (User Stories 1, 2
and 3; FR-001–FR-007, FR-009–FR-015, FR-016's `errors` and `timeout`; SC-001 and SC-002 for the
Phase 1 files, SC-003, SC-005).

**Independent test**: quickstart steps 1–3; quickstart step 5 (pilot) for the roadmap sync dry run
and `start_work.py`.

**Checkpoint**: the full `scripts/` suite passes with every new test seen failing first;
`NOT_YET_MOVED` lists only the files of Phases 2 and 3; `security-auditor` reviewed the token
routing; the Phase 1 files' tests hold no `run=` stand-in or patch of a command helper.

### Setup

- [x] T001 Run the full `scripts/` suite and `python3 scripts/repository_checks.py` on the Phase 1 branch before any change and record that they pass, so later failures are this Phase's. Phase 1's `critical-review` plan review (it touches `scripts/project_board.py`, `protection-weakened`) is the `security-auditor` review of the spec and plan, merged with them; its review of the Phase diff is T024.

### The module (US1)

- [x] T002 [US1] Write failing tests in the new `scripts/test_gh_git.py` for the module's calls and errors (contracts/gh-git-module.md "Functions", "Result", "CommandError"; data-model.md `Call.cwd`, `Call.input`, `Call.check`, `Call.json`, `Call.what`, `Call.timeout`, `Call.isolated`, `Call.binary`, `Call.errors`, `Result.returncode`, `Result.stdout`, `Result.stderr`, `CommandError.command`, `CommandError.returncode`, `Runner`), driving the real runner with a stub `spawn` and a stub `sleep` so no program starts: `run_gh(...)` and `run_git(...)` return `Result(returncode, stdout, stderr)` decoded as UTF-8 (data-model.md `Result.stdout`: str, or bytes with `binary=True`); `check=True` raises `CommandError` on a non-zero exit with `command` the program and its subcommand only (`gh issue edit`, `git rev-parse`, never paths or values), `returncode`, `stdout`, `stderr`, and `str(error)` one line `<what or command> failed: <first line of stderr>`; `check=False` returns the `Result` whatever the exit code (FR-005); `json=True` returns the parsed `stdout`, invalid JSON raises `CommandError` naming the call, and `json=True` with `check=False` is refused; a missing program raises `CommandError` `cannot run <program>: <reason>` with `returncode` None (data-model.md `CommandError.returncode`: int or None); `gh(..., timeout=)` expiry raises `CommandError` with `returncode` None; `git` without `cwd` is a `TypeError` (data-model.md `Call.cwd`: required for `git`); `board`, `retry` and `timeout` are accepted by `gh` only and `isolated`, `binary` and `errors` by `git` only (data-model.md `Call.board`, `Call.retry`, `Call.timeout`, `Call.isolated`, `Call.binary`, `Call.errors`); `gh` defaults `cwd` to the repository root; `input` is sent on standard input and without it standard input is closed; every `git` call sets `GIT_TERMINAL_PROMPT=0` and `LC_ALL=C`; `isolated=True` drops every inherited `GIT_*` variable; `binary=True` gives `stdout` as bytes; `errors="replace"` and `errors="surrogateescape"` decode non-UTF-8 paths as asked (FR-002, FR-004, FR-016) (depends on T001).
- [x] T003 [US1] Implement T002 in the new `scripts/gh_git.py`: `gh`, `git`, `Result`, `CommandError` and the real runner holding `spawn` and `sleep`, delegated to through `RUNNER` (research R2, R3), standard library only. Fields as data-model.md defines them: `Call.args` (strings after the program name), `Call.program` (`gh` or `git`), `Call.cwd` (required for `git`), `Call.input`, `Call.check`, `Call.json`, `Call.what`, `Call.timeout` (`gh` only), `Call.isolated`, `Call.binary`, `Call.errors` (`git` only), `Result.returncode`, `Result.stdout` (str, or bytes with `binary=True`), `Result.stderr`, `CommandError.command`, `CommandError.returncode` (int or None), `CommandError.stdout`, `CommandError.stderr` (depends on T002).
- [x] T004 [US1] Write failing tests in `scripts/test_gh_git.py` for the rate-limit retry (contract "Rate limit"; research R4): a failed `gh` call whose `stderr` holds `HTTP 429`, `API rate limit exceeded` or `secondary rate limit`, or an `api graphql` call whose `stdout` holds an error of type `RATE_LIMITED`, waits 60 s (stub `sleep`) and retries at most 5 times, printing `GitHub rate limit; waiting 60s before retry <n>/5` to stderr per wait, then fails as any other call; `rate limit` text in `stdout` of any other call is not a rate limit; `issue create`, `pr create`, any command with `--project` and any call with `retry=False` (data-model.md `Call.retry`) are never retried; `gh api -X POST` keeps its retry; `git` is never retried (FR-003, SC-003) (depends on T003).
- [x] T005 [US1] Implement T004 in `scripts/gh_git.py`, with `Call.retry` (`gh` only) as data-model.md defines it (depends on T004).

### Tokens and masking (US3)

- [x] T006 [US3] Write failing tests in `scripts/test_gh_git.py` for the environment and masking (contract "Environment", "Masking"; research R5), with made-up token values: every `gh` call gets the process environment minus `BOARD_GH_TOKEN` plus `GH_PAGER=cat` and `GH_PROMPT_DISABLED=1`; a `board=True` call (data-model.md `Call.board`) adds `GH_TOKEN=<BOARD_GH_TOKEN>` only when that variable is set and not empty; `board=True` on a command that does not start with `api graphql` or `project` raises `ValueError` before the stub `spawn` is called; every `git` call lacks `BOARD_GH_TOKEN`; the values (8 characters or more) of `GH_TOKEN`, `GITHUB_TOKEN`, `BOARD_GH_TOKEN`, `GH_ENTERPRISE_TOKEN` and `GITHUB_ENTERPRISE_TOKEN`, token-shaped strings (`gh[pousr]_` plus 36 or more letters and digits, `github_pat_` plus 20 or more) and URL credentials (`://user:secret@`) become `***` in `str(error)`, `CommandError.stdout`, `CommandError.stderr` and `Result.stderr`, while `Result.stdout` is returned unchanged; a call whose `args` or `what` holds a known token value is refused before it starts; an empty token variable is ignored (FR-006, FR-014; User Story 3 scenarios 1–4) (depends on T005).
- [x] T007 [US3] Implement T006 in `scripts/gh_git.py`, with `Call.board` (`gh` only) as data-model.md defines it and the masking applied to `CommandError.stdout`, `CommandError.stderr` and `Result.stderr` (data-model.md), never to `Result.stdout` (depends on T006).

### Test seam and the fake (US2)

- [x] T008 [US2] Write failing tests in `scripts/test_gh_git.py` for the test mode and the seam (contract "Tests"; research R3): with `unittest` loaded the real `gh` runner raises `CommandError` at once without calling `spawn`, also when only this test file runs; importing the module sets `GH_GIT_TEST=1` in `os.environ`; a child `python3` process started from a test that imports `gh_git` and calls `gh_git.run_gh("api", "user")` fails with the test-mode error, not a network error; `GH_GIT_TEST=1` alone turns test mode on in a process without `unittest`; in test mode `git` calls set `GIT_ALLOW_PROTOCOL=file`, so a push to a non-file remote of a temporary repository is refused; `with gh_git.using(gh=fake):` sends `gh` calls to `fake` and restores the previous runner on exit and on an exception, and `git` keeps the real runner inside it (FR-008, FR-015) (depends on T007).
- [x] T009 [US2] Implement T008 in `scripts/gh_git.py` (depends on T008).
- [x] T010 [US2] Write failing tests in `scripts/test_gh_git.py` for the fake as the module's `gh` runner (contract "Tests"; data-model.md `Runner`): `FakeGitHub` accepts the keyword arguments of `gh_git.run_gh` through `gh_git.using(gh=fake)`; applies the module's own `board=True` refusal and token refusal; records each call as `Call(args, board)` and never the environment; returns parsed JSON for `json=True`; raises `AssertionError` on a command it does not understand; and can answer a call with a rate-limit error that the module retries (FR-007). The bootstrap tests keep their own test-local fake (`FakeGitHub` in `scripts/test_bootstrap_github.py`) until Phase 2 folds it in (T028, T029) (depends on T009).
- [x] T011 [US2] Implement T010 in `scripts/fake_github.py`, reusing `gh_git`'s checks rather than copying them (depends on T010).

### Guard (US1)

- [x] T012 [US1] Write the new `scripts/test_gh_git_guard.py` (research R6): parse every Python file in `scripts/` and its subfolders except `gh_git.py`, `fake_github.py`, `test_*.py`, `langfuse_tracing.py` and `langfuse_tracing_lib/`, and fail with `file:line` on (a) a list or tuple literal whose first element, or a call whose first positional argument, is the string `gh` or `git`; (b) a string starting with `gh ` or `git ` passed to `subprocess.*`, `os.system` or `os.popen`; (c) `os.system`, `os.exec*`, `os.spawn*` or `shell=True`; (d) any use of `gh_git.using` or `gh_git.RUNNER`, or `setattr` on `gh_git`; (e) the string `BOARD_GH_TOKEN`; (f) an import of `unittest`. Hold `NOT_YET_MOVED` (data-model.md `Guard list`: only shrinks, gone after Phase 3), the set of every file that has a hit on the Phase 1 branch, skip those files, and fail when a listed file has no hit. Add fixture cases per rule, the non-hits `action("gh auth login")`, `f"git switch {branch}"` and a docstring naming `gh`, and show the test failing with `subprocess.run(["gh", "api", "user"])` planted in a file not on the list and with a stale entry on the list (FR-006's check, FR-010; quickstart step 1) (depends on T003).
- [x] T048 [US1] Add `SELF_CONTAINED` to `scripts/test_gh_git_guard.py` (spec clarification 2026-12-22; research R6; data-model.md `Self-contained exception`): a mapping from path under `scripts/` to reason, today only `autonomy.py` (021 research R2). For a listed script drop only the (a) and (b) hits whose program is `git`; every other rule and every `gh` hit still fails. Fail when a listed script imports anything outside `sys.stdlib_module_names` (a relative import counts as outside) or has no `git` hit left. Show the guard failing with `subprocess.run(["gh", "api", "user"])`, with `shell=True` and with a sibling-script import planted in a listed fixture script, and with a stale entry; then name the exception in `scripts/README.md`, `docs/rule-map.md` and `docs/ci-and-conventions.md` (FR-001, FR-010; SC-001; quickstart step 1) (depends on T012).

### Sync and board scripts (US1, US2, US3)

- [x] T013 [US3] Write failing tests in `scripts/test_sync_task_issues.py` and `scripts/test_project_board.py`: remove `sync-task-issues.py` and `project_board.py` from `NOT_YET_MOVED` in `scripts/test_gh_git_guard.py`; replace every patch of `sync.gh`, `project_board.project_gh` and `subprocess.run` for `gh` with `gh_git.using(gh=FakeGitHub(...))`, and every `git` stand-in with a temporary repository; assert from the fake's recorded calls that the board script's calls are `board=True` and every issue, label and pull request call is not (User Story 3 scenarios 1–2); assert that a failed call still exits with `gh <args> failed: <stderr>` as today (research R2) (depends on T011, T012).
- [x] T014 [US3] Implement T013 in `scripts/sync-task-issues.py` and `scripts/project_board.py`: `ENV`, the retry constants and `RATE_LIMIT_ERROR` go; `gh` becomes a thin caller of `gh_git.run_gh` that keeps its `sys.exit` translation and stays until Phase 2, because `bootstrap_steps.py` still swaps it and the sync's own functions such as `load_issues` keep calling it by name; `origin_repo` calls `gh_git.run_git(..., cwd=ROOT)`; `project_gh` goes and its callers call `gh_git.run_gh(..., board=True)` (research R5, R8; FR-006, FR-013). Done with the board calls going through the thin `sync.gh(..., board=True)` while other sync scripts still went through `sync.gh`; they switch to `gh_git.run_gh` when Phase 2 removes the thin `sync.gh` (T035) (depends on T013).
- [x] T015 [US1] Write failing tests in `scripts/test_sync_roadmap_issues.py`, `scripts/test_sync_project_status.py` and `scripts/test_roadmap_status.py`: switch their `sync.gh` patches and stand-ins to `gh_git.using(gh=FakeGitHub(...))`, and assert that `scripts/sync-roadmap-issues.py` and `scripts/sync-project-status.py` call `gh_git.run_gh` directly (the fake records the calls with `sync.gh` left untouched) and keep their exit codes and messages on a failed call (FR-004, FR-012) (depends on T014).
- [x] T016 [US1] Implement T015 in `scripts/sync-roadmap-issues.py` and `scripts/sync-project-status.py`, each `main` translating `CommandError` as the sync does today; `scripts/roadmap_status.py` keeps reading through `sync.load_issues` and changes only where T015 requires it (depends on T015).
- [x] T017 [P] [US1] Write failing tests in `scripts/test_roadmap_gate.py`: remove `roadmap_gate.py` from `NOT_YET_MOVED`; replace its `subprocess.run` stand-ins with `gh_git.using(gh=FakeGitHub(...))` and keep the exit codes and messages of each failure path (depends on T011, T012).
- [x] T018 [P] [US1] Implement T017 in `scripts/roadmap_gate.py`: its four `gh` calls go through `gh_git.run_gh`, and the `subprocess.SubprocessError` handling becomes `gh_git.CommandError` (depends on T017).

### blast_radius and its users (US1, US2)

- [x] T019 [US1] Write failing tests in `scripts/test_blast_radius.py`: remove `blast_radius.py` from `NOT_YET_MOVED`; replace the patches of `blast_radius.gh`, `blast_radius.run` and `blast_radius.gh_read` with `gh_git.using(gh=FakeGitHub(...))` and temporary repositories; assert that a failed read still raises `ReadError` naming what was read (`could not read <what>: ...`), that `git ls-files` decodes with `errors="replace"` (data-model.md `Call.errors`), and that the Markdown render call (`RENDER_COMMAND`) sends its text on standard input through the module (research R2, R8; FR-013, FR-016) (depends on T011, T012).
- [x] T020 [US1] Implement T019 in `scripts/blast_radius.py`: `run`, `gh` and `gh_read` go; `gh_read`'s naming becomes `gh_git.run_gh(..., what=)` and `ReadError` is raised from `CommandError`; `RENDER_COMMAND` no longer names the program (depends on T019).
- [x] T021 [US1] Write failing tests in `scripts/test_start_work.py`, `scripts/test_work_status.py`, `scripts/test_open_decisions.py` and `scripts/test_pr_blast_radius.py`: remove `start_work.py` and `pr_blast_radius.py` from `NOT_YET_MOVED`; switch every `blast_radius.gh`/`gh_read`/`run` patch and `run=` stand-in to `gh_git.using(gh=FakeGitHub(...))` and temporary repositories; assert that `start_work.py` still runs `npm ci` and reports its failure as before; keep every exit code and message (depends on T020).
- [x] T022 [US1] Implement T021 in `scripts/start_work.py`, `scripts/work_status.py`, `scripts/open_decisions.py` and `scripts/pr_blast_radius.py`: `start_work.git`/`git_output` go and every caller calls `gh_git.run_gh` or `gh_git.run_git(..., cwd=)` directly; `npm ci` runs through `subprocess` in `start_work.py` (research R8) (depends on T021).

### Configuration, review and documentation

- [x] T023 Add `scripts/gh_git.py` and `scripts/test_gh_git_guard.py` to the `protection-weakened` and `leak-to-template` paths in `project-context.toml`, and confirm that `python3 scripts/export_toolkit.py --check` lists `scripts/gh_git.py` and no manifest change is needed (FR-011; research R9) (depends on T012).
- [x] T024 Run `security-auditor` on the Phase 1 diff of `scripts/gh_git.py`, `scripts/fake_github.py`, `scripts/project_board.py` and `scripts/sync-task-issues.py` (token routing, masking, test mode; constitution V); fix Critical and High findings, relay the others to the maintainer only, and keep findings that bear on security out of the issue and the pull request (depends on T014, T022).
- [x] T025 [P] Update the text Phase 1 makes false: `scripts/README.md` (the module, its options, the test seam and the guard, where the helpers of the moved scripts were described), `docs/rule-map.md` (the guard test as the enforcer of "only the module starts `gh` or `git`" and of the board-credential rule), and every other doc or skill that names a removed helper (`project_gh`, `blast_radius.gh`, `gh_read`, `start_work.git`); run `python3 scripts/agent_setup.py sync` if a skill changed (depends on T022).

### Phase 1 wrap-up

- [x] T026 Run the full `scripts/` suite, `python3 scripts/repository_checks.py`, `python3 scripts/check_tasks_order.py specs/022-one-command-module-for-gh-and-git/tasks.md`, quickstart steps 1–3 and, on a scratch pilot repository, quickstart step 5 for the roadmap sync dry run and `start_work.py`; run the quickstart step 4 grep on the Phase 1 test files and confirm it prints nothing for them; confirm every new test was seen failing first; check neutrality of the published files in the Phase diff (`git diff --name-only origin/main...HEAD` minus `specs/`): no adopter, maintainer, this repository, its issues or a real token are named; record the results for the Phase pull request (depends on T023, T024, T025, T048).

---

## Phase 2: The bootstrap

**Goal**: the bootstrap scripts call `gh_git` directly; the `run=` parameter, `run_command`,
`run_timed`, `run_captured`, `gh_json`, `bootstrap_github.CommandError`, `_sync_gh_through`, the
swap of `project_board.sync.gh` and the thin `sync.gh` are gone; the bootstrap's `gh` calls retry on
a rate limit with the one-line message; the bootstrap tests use the fake and temporary Git
repositories (User Stories 1 and 2; FR-003 for the bootstrap, FR-007, FR-008, FR-009, FR-016's
`timeout`; SC-002 for the bootstrap tests).

**Independent test**: quickstart steps 1–3; quickstart step 5 with a fresh bootstrap on a scratch
pilot repository.

**Checkpoint**: all tests pass with every new test seen failing first; `NOT_YET_MOVED` lists only
the files of Phase 3; no script replaces a function of another module at runtime; the fresh
bootstrap gives the same issues, labels, branches, rulesets, policies, board and messages as
before, apart from wording, and the write list matches `main`'s.

### Setup

- [x] T027 Before the branch starts, write the Phase 2 `critical-review` plan and get its review (it touches `scripts/bootstrap_github.py` and `scripts/project_board.py`, `protection-weakened`; `start-work`); then run the full `scripts/` suite and `python3 scripts/repository_checks.py` on the Phase 2 branch and record that they pass. Phase 2 lands in two pull requests: A is T049, T050, T028, T029 and T051 (`bootstrap_github.py` and the one fake); B is T030–T037.
- [x] T049 Before any Phase 2 change, on `main`: write down, per protection test scenario (`scripts/test_bootstrap_github.py` and the settings and ruleset tests of `scripts/test_bootstrap_start.py` and `scripts/test_bootstrap_steps.py`), every write the bootstrap makes, as argv, body and order, normalised so the two sides compare: no leading `gh`, `--input <path>` and `--input -` written the same, bodies as parsed JSON, calls in order within each scenario. Keep the list outside the repository, and record in the pull request body the command that builds it and the `main` commit it was built on (3a93675), so T051 and T037 can rebuild it; T051 and T037 require the normalised lists to be equal (FR-012) (depends on T027).
- [x] T050 [US2] Fold the test-local `FakeGitHub` of `scripts/test_bootstrap_github.py` (its repository state, rulesets, labels, board, owner type, status options, recorded writes and exact `gh` error texts, and helpers such as `is_write`, `body` and `view`) into `scripts/fake_github.py` as a refactor with no behaviour change: one label model; request bodies, working directories and timeouts kept as the fake's own state, not on `Call`; delete the test-local class and switch `scripts/test_bootstrap.py` and `scripts/test_bootstrap_check.py` (whose `CheckGitHub` subclasses it) to import it from `fake_github`; the suite stays green (FR-007) (depends on T049).

### Bootstrap GitHub calls (US1, US2)

- [x] T028 [US2] Write failing tests in `scripts/test_bootstrap_github.py`, and in the tests of every caller of `bootstrap_github` functions (`GitHubSettingsActionTest` and `SettingsRun` in `scripts/test_bootstrap_start.py`, `SettingsGitHub` in `scripts/test_bootstrap_steps.py`, `scripts/test_bootstrap_check.py`, `scripts/test_bootstrap.py`), so the suite stays green after T029: remove `bootstrap_github.py` from `NOT_YET_MOVED`; switch those `gh` calls to `gh_git.using(gh=fake_github.FakeGitHub(...))`; extend the fake's tests in `scripts/test_gh_git.py` to every `gh` command the bootstrap uses, each unknown command still an `AssertionError`; assert that a write `gh` answers with an empty body (the real empty reply, not `{}`) still counts as done; that each error check (`is_denied`, `denied_hint`, `scope_hint`, the board and private-repository checks, `read_file`'s 404, `ruleset_warning`'s 403, `gh_too_old`) still classifies `gh`'s real stderr, including a second-line hint, by reading `error.stderr`; that request bodies reach the fake through `input=` with `--input -`; that no bootstrap call is `board=True`; that `gh repo view` keeps its working directory; that the bootstrap reports a `gh_git.CommandError` where it reported its own; and, once per caller (`bootstrap_steps.py`, `bootstrap_check.py`, `bootstrap_start.py` and `bootstrap.main`), that a `bootstrap_github` read or write failing through the fake is still reported as before ("not checked", or the "Applied completely: …; failed: …" report), never a traceback (research R2, R8; FR-012) (depends on T050).
- [x] T029 [US2] Implement T028 in `scripts/bootstrap_github.py` and at every call site of its functions in `scripts/bootstrap_steps.py`, `scripts/bootstrap_start.py`, `scripts/bootstrap_check.py` and `scripts/bootstrap.py`: drop `run=`, `gh_json` and the file's `CommandError`; make `bootstrap.run_command`, `bootstrap_start.run_timed` and `bootstrap_start.run_captured` raise `gh_git.CommandError` (with `command`, `stdout` and `stderr` masked by `gh_git.mask_tokens`; for a `python3` run `command` is set directly, such as `python3 agent_setup.py`, and the message keeps today's full text), so the error checks in `bootstrap_steps.py` and `bootstrap_check.py` can read `error.stderr` already, and switch every `except` of the old class in the four bootstrap scripts to `gh_git.CommandError`; parse JSON only when the reply is not empty; classify errors from `error.stderr`; send bodies on standard input; no call gains a different token (FR-007, FR-012) (depends on T028).
- [x] T051 Wrap-up of pull request A: the checks of T037 for the files A changes, the write-list diff against T049 and the grep for `bootstrap(_github)?\.CommandError` (printing nothing) included, and its `critical-review` review (depends on T029).
- [x] T030 [US1] Write failing tests in `scripts/test_bootstrap_start.py`: remove `bootstrap_start.py` from `NOT_YET_MOVED`; switch to the fake and temporary repositories; assert that the `gh run view` calls pass `timeout=` (read from the fake's own state, not `Call`) and that on expiry the contract's `timed out` failure still means "still running", while `cannot run gh` stays an error; that a rate-limited `gh` call prints `GitHub rate limit; waiting 60s before retry <n>/5` on `sys.stderr` (clarify Q5; FR-003, FR-016); that `gh issue develop --checkout` is not retried (`retry=False`) and runs in the repository root (from the fake's own record of the working directory); that one small helper tells a timeout from other failures, tested with and without `what=`; that the `python3` runs (`agent_setup.py sync`, the sync dry run) keep their output and exit-code handling through a small local `subprocess` helper; and that nothing is written before confirmation, checked from the temporary repository's refs, HEAD, index and remote before and after (depends on T051).
- [x] T031 [US1] Implement T030 in `scripts/bootstrap_start.py`: `run_timed` and `run_captured` go; the `python3` runs use the local `subprocess` helper (depends on T030).
- [x] T032 [US1] Write failing tests in `scripts/test_bootstrap.py`, `scripts/test_bootstrap_check.py` and `scripts/test_start_work.py`: remove `bootstrap.py` and `bootstrap_check.py` from `NOT_YET_MOVED`; switch to the fake and temporary repositories; keep every exit code and step result; assert that the `gh`-missing checks saw the fake's `gh auth status` call; assert that `start_work.py` still gets the remote defaults without `bootstrap.run_command` (depends on T031).
- [x] T033 [US1] Implement T032 in `scripts/bootstrap.py`, `scripts/bootstrap_check.py` and `scripts/start_work.py`: `run_command` and the `run=` parameter go; `bootstrap.remote_defaults` takes no runner; `bootstrap_github.runner_command_error` goes once no runner calls it (depends on T032).

### The runtime swap (US2)

- [x] T034 [US2] Write failing tests in `scripts/test_bootstrap_steps.py`, `scripts/test_bootstrap.py`, `scripts/test_bootstrap_start.py`, `scripts/test_project_board.py`, `scripts/test_sync_task_issues.py` and `scripts/test_sync_roadmap_issues.py`: remove `bootstrap_steps.py` from `NOT_YET_MOVED`; switch the `run=` stand-ins and test-local worlds to the fake and temporary repositories; assert that the missing-issues check reads issues through `gh_git.run_gh` with `project_board.sync.gh` untouched, that `_sync_gh_through` is gone, that `sync-task-issues.py` has no `gh` attribute, that exactly the calls that are board calls today are `board=True` (from the fake's recorded calls), that each failure names its call through `what=` (User Story 2 scenario 3; FR-008), and that a default-branch `project-context.toml` with CRLF line endings read through `gh` still compares equal to the local text (the old runner turned CRLF into LF) (depends on T033).
- [x] T035 [US2] Implement T034 in `scripts/bootstrap_steps.py`, `scripts/bootstrap.py`, `scripts/bootstrap_start.py`, `scripts/sync-task-issues.py`, `scripts/project_board.py` and `scripts/fake_github.py`: delete `_sync_gh_through`, the swap of `project_board.sync.gh`, the thin `sync.gh` and the fake's temporary positional mode; `load_issues`, the other sync functions and `project_board.py` call `gh_git.run_gh` directly (research R8); `bootstrap.run_for_steps`, the seam left by T033, goes too, with `bootstrap_start.main(run=)` and `Env.run`, so no `run=` stand-in is left for the quickstart step 4 grep; `bootstrap_steps.read_file` turns CRLF into LF, as the old runner did (depends on T034).

### Documentation and wrap-up

- [x] T036 [P] Update the text Phase 2 makes false: `scripts/README.md`, `docs/bootstrap.md` and any other current doc that describes `run=`, `run_command`, `run_timed`, `run_captured` or the bootstrap's own errors (historical specs stay), and the rate-limit wait line in the bootstrap (depends on T035).
- [x] T037 Wrap-up of pull request B, and of A for its files: run the full `scripts/` suite, `python3 scripts/repository_checks.py`, `python3 scripts/check_tasks_order.py specs/022-one-command-module-for-gh-and-git/tasks.md` and quickstart steps 1–3; regenerate the write list of T049 from the fake and require the normalised lists to be equal; on a scratch pilot repository, from the same starting state with `main` and with the branch, compare the ruleset, the fork-approval policy, the labels and the board's fields and views for a fresh bootstrap, a re-run ("Nothing to change"), an existing weaker ruleset (merged up), an existing stricter one (refused without `--allow-weaken`) and `github --check` (no writes), comparing GitHub state, not debug logs; run the quickstart step 4 grep on the bootstrap test files, the grep of T051 again and a check that every `gh_git.using(gh=` argument comes from `fake_github`, each printing nothing; get the `critical-review` review of the Phase diff; check neutrality as in T026; record the results for the pull request (depends on T036).

---

## Phase 3: The remaining git callers

**Goal**: `agent_setup.py`, `check_discoverable_code.py`, `check_spec_pr_phases.py`,
`export_toolkit.py`, `pr_ready.py` and `project_context.py` call `gh_git.run_git` with the settings
they rely on today; the guard has no `NOT_YET_MOVED` list left, only its permanent `SELF_CONTAINED`
exceptions (User Story 1; FR-001, FR-010's last Phase, FR-016; SC-001, SC-002).

**Independent test**: quickstart steps 1–4; quickstart step 5 (pilot) for a toolkit export and `pr_ready.py`.

**Checkpoint**: all tests pass with every new test seen failing first; `NOT_YET_MOVED` is deleted
and the guard passes over every script, `SELF_CONTAINED` ones only for their `git` hits; the
quickstart step 4 grep prints nothing; the toolkit export gives the same files as before.

### Setup

- [ ] T038 Before the branch starts, write the Phase 3 `critical-review` plan and get its review (it touches `scripts/project_context.py`, `protection-weakened`, and `scripts/export_toolkit.py`, `leak-to-template`; `start-work`); then run the full `scripts/` suite and `python3 scripts/repository_checks.py` on the Phase 3 branch and record that they pass.

### Git callers (US1)

- [ ] T039 [US1] Write failing tests in `scripts/test_export_toolkit.py`: remove `export_toolkit.py` from `NOT_YET_MOVED`; assert with a temporary repository that `git` calls pass `isolated=True` (data-model.md `Call.isolated`), so a `GIT_DIR` or `GIT_INDEX_FILE` set by a calling hook does not reach them, and that blob reads pass `binary=True` and return the exact bytes (data-model.md `Call.binary`, `Result.stdout`); the exported file list is unchanged (research R8; FR-012, FR-016) (depends on T038).
- [ ] T040 [US1] Implement T039 in `scripts/export_toolkit.py`: `git` and `git_text` go (depends on T039).
- [ ] T041 [P] [US1] Write failing tests in `scripts/test_pr_ready.py` and `scripts/test_agent_setup.py`: remove `pr_ready.py` and `agent_setup.py` from `NOT_YET_MOVED`; assert with temporary repositories that their checks and messages are unchanged now that `GIT_TERMINAL_PROMPT=0` and `LC_ALL=C` come from the module (depends on T038).
- [ ] T042 [P] [US1] Implement T041 in `scripts/pr_ready.py` and `scripts/agent_setup.py`: `pr_ready.git`/`git_output` and `agent_setup.run_git` go (depends on T041).
- [ ] T043 [P] [US1] Write failing tests in `scripts/test_project_context.py`, `scripts/test_check_spec_pr_phases.py` and `scripts/test_check_discoverable_code.py`: remove `project_context.py`, `check_spec_pr_phases.py` and `check_discoverable_code.py` (added by 023 after the inventory) from `NOT_YET_MOVED`; assert that `check_discoverable_code.py`'s `git` calls go through `gh_git.run_git(..., cwd=root, check=False)`, so a missing base baseline and an unreadable base ref give unchanged results; assert that `project_context.py` reads `git` listings with `errors="surrogateescape"` (data-model.md `Call.errors`) and that `check_spec_pr_phases.py` passes `cwd=Path.cwd()`, with unchanged results (depends on T038).
- [ ] T044 [P] [US1] Implement T043 in `scripts/project_context.py`, `scripts/check_spec_pr_phases.py` and `scripts/check_discoverable_code.py`, whose `run_git` helper goes (research R8) (depends on T043).
- [ ] T052 [P] [US1] Write failing tests in `scripts/test_project_board.py`: importing `project_board.py` does not load `sync-task-issues.py` (today `_load_sync` does, for its importers `roadmap_status.py`, `sync-roadmap-issues.py`, `sync-project-status.py` and `bootstrap_steps.py`), and those importers' existing tests still pass (found in the Phase 2 review) (depends on T038).
- [ ] T053 [P] [US1] Implement T052: one small shared loader those importers use, and `_load_sync` goes from `scripts/project_board.py` (depends on T052).
- [ ] T045 [US1] Delete `NOT_YET_MOVED` (data-model.md `Guard list`) and its stale-entry check from `scripts/test_gh_git_guard.py`, and show the guard failing with a planted `subprocess.run(["git", "status"])` in any script not on `SELF_CONTAINED` (FR-010; quickstart step 1) (depends on T040, T042, T044).

### Documentation and wrap-up

- [ ] T046 [P] Update the text Phase 3 makes false: `scripts/README.md` and `docs/rule-map.md` (the guard has no `NOT_YET_MOVED` list; `SELF_CONTAINED` stays) and every doc that names a removed `git` helper, and the new loader from T053 (depends on T045, T053).
- [ ] T047 Run the full `scripts/` suite, `python3 scripts/repository_checks.py`, `python3 scripts/check_tasks_order.py specs/022-one-command-module-for-gh-and-git/tasks.md` and quickstart steps 1–4 (step 4 now over every test file); compare `python3 scripts/export_toolkit.py --check` with the result before the Phase; run quickstart step 5 for this Phase on a scratch pilot repository (a toolkit export and `python3 scripts/pr_ready.py` on a branch, compared with the same runs before the Phase: same files, checks and messages, apart from wording; SC-006); get the `critical-review` review of the Phase diff; check neutrality of the published files in the Phase diff as in T026; record the results for the Phase pull request (depends on T046).

---

## Dependencies and execution order

- **Phase 1 before Phase 2 before Phase 3**: each Phase builds on the module and the guard list of
  the one before, and starts after its pull request is merged.
- **Within Phase 1**: T001 first. One writer of `scripts/gh_git.py` and `scripts/test_gh_git.py`:
  T002 → T003 → T004 → T005 → T006 → T007 → T008 → T009 → T010 → T011. T012 after T003. Then the
  sync and board scripts T013 → T014 → T015 → T016, `roadmap_gate.py` T017 → T018, and
  `blast_radius.py` and its users T019 → T020 → T021 → T022, each chain after T011 and T012; the
  three chains touch separate files, apart from the guard list, which each test task shortens by its
  own entries. T048 after T012. T023 after T012. T024 after T014 and T022. T025 after T022.
  Wrap-up T026 last.
- **Within Phase 2**: T027 first. Pull request A: T049 → T050 → T028 → T029 → T051. Pull request B,
  after A merges: T030 → T031 → T032 → T033 → T034 → T035 → T036 → T037.
- **Within Phase 3**: T038 first. T039 → T040, T041 → T042 and T043 → T044 in any order; T045 after
  all three; T052 → T053 any time before T046; T046 → T047 last.
- **Test before implementation**: every implementation task depends on the test task before it and
  is done only after that test was seen failing.

## Parallel opportunities

- Phase 1: T017–T018 (`roadmap_gate.py`) alongside T013–T016 and T019–T022. T025 alongside T024.
- Phase 3: T041–T042, T043–T044 and T052–T053 alongside T039–T040.

## Parallel example: Phase 1

```text
Task: "T017 roadmap_gate tests switched to the fake in scripts/test_roadmap_gate.py"
Task: "T019 blast_radius tests switched to the fake in scripts/test_blast_radius.py"
```

## Implementation strategy

- **MVP**: Phase 1 (User Stories 1, 2 and 3 for the sync, board and `blast_radius.py` callers).
  After it, the scripts that run in CI every day share one retry, one error form and one token rule,
  their tests use one fake, and the guard stops new direct calls.
- **Each Phase is one pull request**, reviewed by `code-reviewer` on the final diff, with the
  recorded checks and pilot results in its body and `Part of #<phase issue>`.
- `security-auditor` reviews the token routing of Phase 1 (T024); every Phase gets a
  `critical-review` plan and review because it touches a `protection-weakened` or
  `leak-to-template` path (plan, Constitution Check V).
