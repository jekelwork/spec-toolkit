# Research: One command module for gh and git

All facts below were read from `scripts/` on `main` on 2026-12-21, after 020 merged.

## R1. Where `gh` and `git` are started today

- **Decision**: Use the AST rule of the guard test (R6) as the inventory. On 2026-12-21 it finds 15
  files that start `gh` or `git` themselves: `agent_setup.py` 3, `blast_radius.py` 5, `bootstrap.py`
  3, `bootstrap_check.py` 1, `bootstrap_github.py` 17, `bootstrap_start.py` 27, `bootstrap_steps.py`
  34, `check_spec_pr_phases.py` 3, `export_toolkit.py` 1, `pr_blast_radius.py` 1, `pr_ready.py` 1,
  `project_context.py` 1, `roadmap_gate.py` 4, `start_work.py` 1, `sync-task-issues.py` 2.
  `autonomy.py` arrived later with 021 and is a self-contained exception (R6), not a file to move.
  Six more reach `gh` only through a shared helper: `project_board.py`, `sync-roadmap-issues.py`,
  `sync-project-status.py` and `roadmap_status.py` (through `sync.load_issues`) through
  `sync-task-issues.py`'s `gh`, and `work_status.py` and
  `open_decisions.py` through `blast_radius.gh`.
- **Rationale**: The guard's own rule gives a list that cannot drift from what the guard checks.
- **Alternatives considered**: Counting only `["gh", ...]` lists (47 `gh`, 43 `git`) misses calls
  such as `run("gh", *args)`.

## R2. Three error styles become one

- **Decision**: The module raises one `CommandError` carrying the command shown short (the program
  and its subcommand, never paths or values), the exit code, `stdout` and `stderr`. Each script keeps its own exit code
  by translating `CommandError` at the one place it handles failures today: the sync scripts' `main`
  exits with `gh <args> failed: <stderr>` as now; `blast_radius.py` raises its `ReadError` from it;
  the bootstrap scripts already catch a `CommandError` and keep doing so.
- **Rationale**: Today the sync helper calls `sys.exit`, `blast_radius.gh` raises `ReadError`, and
  `bootstrap.run_command` raises `bootstrap_github.CommandError`. One error type in the module, and
  each script's own translation, keeps every exit code (FR-004) without a script-wide rewrite.
- **Alternatives considered**: Calling `sys.exit` inside the module (breaks the bootstrap, which
  must report and continue); one exception per script (no shared form).

## R3. How scripts reach the module, and how tests swap it

- **Decision**: `scripts/gh_git.py` has module functions `run_gh(...)` and `run_git(...)` that delegate to
  one runner object, `gh_git.RUNNER`. The real runner starts the programs. Tests swap the runner
  only with `with gh_git.using(gh=fake):`, which restores it on exit. No
  script assigns `RUNNER` or wraps `gh_git.run_gh`; the guard test fails if one does (FR-008). The seam
  fails closed: test mode is on whenever `unittest` is loaded (`"unittest" in sys.modules`; no
  script outside the tests imports it), so it holds for a single test file as well as for the whole
  suite; the module then sets `GH_GIT_TEST=1` so child processes a test starts inherit it. With it
  the real `gh` runner refuses to
  start, and `GIT_ALLOW_PROTOCOL=file` keeps `git` pushes local
  (FR-015). A test that forgets `using()` therefore fails instead of using the maintainer's `gh`
  login or acting on the working copy.
- **Rationale**: Scripts keep their signatures, the bootstrap's `run=` parameter and its 100+ test
  lambdas can go (SC-002), and the redirect in `bootstrap_steps.py` (`_sync_gh_through` and the swap
  of `project_board.sync.gh`) is no longer needed because both scripts already call the same module.
  There is one seam, used only by tests, instead of one per script.
  The entries are named `run_gh` and `run_git`, not `gh` and `git`: the discoverable-code check
  (roadmap entry 023) rejects one-word names that other modules import, and the name says it
  runs the program.
- **Alternatives considered**: Passing a runner argument through every function (large signature
  churn in the sync scripts for no gain in tests); keeping per-script helpers that call the module
  (FR-013 allows thin callers, but they add a name per script to search for).

## R4. Rate-limit retry

- **Decision**: Keep today's timing from `sync-task-issues.py`, with a narrower match: a failed `gh`
  call whose `stderr` shows one of `gh`'s rate-limit forms (`HTTP 429`, `API rate limit exceeded`,
  `secondary rate limit`), or whose `api graphql` output holds an error of type `RATE_LIMITED`, is
  retried up to 5 times, 60 seconds
  apart, printing `GitHub rate limit; waiting 60s before retry n/5` to stderr. It applies to every
  `gh` call, the bootstrap included (clarify Q5), except commands that make several requests and
  are not safe to repeat (`issue create`, `pr create`, any command with `--project`), where a later
  request can fail after the first one landed. The module recognises those itself, so no caller has
  to remember; `retry=False` turns the retry off for any other call. A create through
  `gh api -X POST` is one request and keeps its retry. `git` calls are never
  retried. Today's match on any `rate limit` text in `stdout` is dropped: it can match an issue body. The real runner
  takes its `sleep` function as a constructor argument so the module's own tests do not wait.
- **Rationale**: The policy already runs in CI every day; making it universal is the change
  (SC-003).
- **Alternatives considered**: Reading GitHub's `retry-after` header (`gh` does not pass it through
  in its exit text).

## R5. Tokens

- **Decision**: `run_gh(..., board=True)` marks a board call, and is refused unless the command starts
  with `api graphql` or `project` (every `project_gh` call today fits). The module builds every `gh`
  and every `git` environment without `BOARD_GH_TOKEN`; for a board call, when `BOARD_GH_TOKEN` is
  set and not empty (the workflows pass it empty when there is no board), it adds
  `GH_TOKEN=<board token>`. A guard check fails when a Python file outside the module and the tests
  names `BOARD_GH_TOKEN`. Masking (contract) covers the token variables' values, token-shaped
  strings and URL credentials, in messages and in the output `CommandError` and `Result` keep; a
  call whose arguments contain a known token value is refused. The fake records arguments and the
  board mark, never the environment.
- **Rationale**: This is the rule `sync-task-issues.py`'s `ENV` and `project_board.project_gh`
  apply today (FR-006), moved to one place, as decided in clarify Q2.
- **Alternatives considered**: Callers passing `env` (clarify rejected it).

## R6. Guard test

- **Decision**: `scripts/test_gh_git_guard.py` parses every Python file in `scripts/` and its
  subfolders except `gh_git.py`, `fake_github.py`, `test_*.py` and the Langfuse tracing files
  (`langfuse_tracing.py`, `langfuse_tracing_lib/`: copied from another project, repository-only and
  never exported), and fails with `file:line` for (a) a list or tuple literal whose first element,
  or a call whose first positional argument, is the string `gh` or `git`; (b) a string starting with
  `gh ` or `git ` passed to a call that starts a process (`subprocess.*`, `os.system`, `os.popen`);
  (c) `os.system`, `os.exec*`, `os.spawn*` or `shell=True`; (d) any use of `gh_git.using` or
  `gh_git.RUNNER`, or `setattr` on `gh_git`; (e) the string `BOARD_GH_TOKEN`; and (f) an import of
  `unittest`, which test mode relies on. Message text such as `action("gh auth login")` or
  `f"git switch {branch}"` is not flagged: (b) looks only at process-starting calls, and f-strings
  are not commands. It does not chase constants or computed names: it catches the ordinary ways, and
  review catches deliberate ones. It holds `NOT_YET_MOVED`, a set of paths under `scripts/` that are
  skipped; it fails when a listed file no longer has a hit, so the list can only shrink. Phase 3
  deletes the set. A second, permanent mapping, `SELF_CONTAINED`, keyed by path under `scripts/`,
  names each self-contained script the agent hooks run on their own, with its reason (today
  `autonomy.py`: 021 research R2 runs the default branch's copy of that one file with `python3 -I`,
  so it imports nothing from the repository and starts `git` from a trusted PATH with its own
  environment). For those scripts the guard drops only the (a) and (b) hits whose program is `git`;
  every other rule and every `gh` hit still fails. The guard also fails when a listed script imports
  anything outside `sys.stdlib_module_names`, or has no `git` hit left (spec clarification
  2026-12-22). A relative import counts as outside the standard library; dynamic loading
  (`importlib`, `__import__`, `runpy`) is left to review, like the other deliberate ways. Once 021's
  hook loader exists, a follow-up outside 022's Phases adds a check that each entry is a file the
  loader runs. The guard is shown failing with a planted call (constitution IV).
- **Rationale**: Standard library only (`ast`), no false positives from text such as docstrings.
- **Alternatives considered**: A text grep (matches comments and docs); a lint plugin (third-party).
  For `autonomy.py`: putting it on `NOT_YET_MOVED` (it would never leave, breaking "only shrinks");
  copying the module's settings into it (it already has stricter ones of its own).

## R7. Git in tests

- **Decision**: The fake covers `gh` only (clarify Q3). Tests that need Git use a real temporary
  repository, with a local bare repository as `origin` where a push is needed, and the module's
  real `git` pointed at it through `cwd`. Tests may still run `git` themselves to set up such a
  repository; the guard does not scan tests.
- **Rationale**: Local Git is fast and deterministic; faking it would duplicate Git.

## R8. Shared helpers

- **Decision**: The module is new. Per-script `git` settings move into named options so FR-012
  holds: `export_toolkit.py`'s removal of `GIT_*` becomes `isolated=True` and its blob reads
  `binary=True`; `pr_ready.py`'s `GIT_TERMINAL_PROMPT=0` and `agent_setup.py`'s `LC_ALL=C` become
  the default for every `git` call; `bootstrap_start.py`'s time limit on `gh run view` becomes
  `run_gh(..., timeout=)`; `blast_radius.py`'s and `project_context.py`'s lenient decoding of `git`
  listings becomes `errors="replace"` and `errors="surrogateescape"`. `git` calls always pass `cwd`;
  `check_spec_pr_phases.py`, which relies on the current directory today, passes `Path.cwd()`. Each
  gets a test. `sync-task-issues.py`'s `gh` and `ENV`, `project_board.project_gh`,
  `blast_radius.run`/`gh`/`gh_read`, `bootstrap.run_command`, `bootstrap_github.gh_json` (its
  callers use `json=True`), `bootstrap_start.run_timed`/`run_captured`, `pr_ready.git`/`git_output`,
  `start_work.git`/`git_output`, `export_toolkit.git`/`git_text`, `agent_setup.run_git` and
  `check_discoverable_code.run_git` (added by 023 after the inventory in R1) are removed;
  their callers call `gh_git.run_gh` or `gh_git.run_git` directly. `blast_radius.gh_read`'s naming of what
  failed becomes the `what=` argument of `gh_git.run_gh` (FR-013). `bootstrap_github.CommandError` is
  replaced by `gh_git.CommandError`, which the bootstrap catches where it catches its own today.
  `start_work.py`'s `npm ci`, which goes through `blast_radius.run` today, runs through `subprocess`
  in `start_work.py` (not `gh` or `git`, so outside the module). `sync-task-issues.py`'s `gh` stays
  as a thin caller of the module during Phase 1 only, because `bootstrap_steps.py` still swaps it
  until Phase 2 deletes the swap; Phase 2 removes it.
- **Rationale**: Growing one of the two shared helpers would keep its script-specific error style
  (`sys.exit` or `ReadError`) in the shared path.

## R9. Export and irreversible-failure paths

- **Decision**: `scripts/gh_git.py` is already exported by the `scripts/**` include in
  `scripts/toolkit-export.toml`; no manifest change is needed, and `export_toolkit.py --check` shows
  it. `project-context.toml` gains `scripts/gh_git.py` in both `protection-weakened` and
  `leak-to-template` paths in Phase 1, and so does `scripts/test_gh_git_guard.py`, because weakening
  its list is what would let a direct call bypass the module (FR-011).
