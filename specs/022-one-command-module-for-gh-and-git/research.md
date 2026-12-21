# Research: One command module for gh and git

All facts below were read from `scripts/` on `main` on 2026-12-21, after 020 merged.

## R1. Where `gh` and `git` are started today

- **Decision**: Use the AST rule of the guard test (R6) as the inventory. On 2026-12-21 it finds 15
  files that start `gh` or `git` themselves: `agent_setup.py` 3, `blast_radius.py` 5, `bootstrap.py`
  3, `bootstrap_check.py` 1, `bootstrap_github.py` 17, `bootstrap_start.py` 27, `bootstrap_steps.py`
  34, `check_spec_pr_phases.py` 3, `export_toolkit.py` 1, `pr_blast_radius.py` 1, `pr_ready.py` 1,
  `project_context.py` 1, `roadmap_gate.py` 4, `start_work.py` 1, `sync-task-issues.py` 2.
  Five more reach `gh` only through a shared helper: `project_board.py`, `sync-roadmap-issues.py`
  and `sync-project-status.py` through `sync-task-issues.py`'s `gh`, and `work_status.py` and
  `open_decisions.py` through `blast_radius.gh`.
- **Rationale**: The guard's own rule gives a list that cannot drift from what the guard checks.
- **Alternatives considered**: Counting only `["gh", ...]` lists (47 `gh`, 43 `git`) misses calls
  such as `run("gh", *args)`.

## R2. Three error styles become one

- **Decision**: The module raises one `CommandError` carrying the command shown short (program and
  first two arguments), the exit code, `stdout` and `stderr`. Each script keeps its own exit code
  by translating `CommandError` at the one place it handles failures today: the sync scripts' `main`
  exits with `gh <args> failed: <stderr>` as now; `blast_radius.py` raises its `ReadError` from it;
  the bootstrap scripts already catch a `CommandError` and keep doing so.
- **Rationale**: Today the sync helper calls `sys.exit`, `blast_radius.gh` raises `ReadError`, and
  `bootstrap.run_command` raises `bootstrap_github.CommandError`. One error type in the module, and
  each script's own translation, keeps every exit code (FR-004) without a script-wide rewrite.
- **Alternatives considered**: Calling `sys.exit` inside the module (breaks the bootstrap, which
  must report and continue); one exception per script (no shared form).

## R3. How scripts reach the module, and how tests swap it

- **Decision**: `scripts/gh_git.py` has module functions `gh(...)` and `git(...)` that delegate to
  one runner object, `gh_git.RUNNER`. The real runner starts the programs. Tests swap the runner
  only with `with gh_git.using(gh=fake):` (and optionally `git=`), which restores it on exit. No
  script assigns `RUNNER` or wraps `gh_git.gh`; the guard test fails if one does (FR-008).
- **Rationale**: Scripts keep their signatures, the bootstrap's `run=` parameter and its 100+ test
  lambdas can go (SC-002), and the redirect in `bootstrap_steps.py` (`_sync_gh_through` and the swap
  of `project_board.sync.gh`) is no longer needed because both scripts already call the same module.
  There is one seam, used only by tests, instead of one per script.
- **Alternatives considered**: Passing a runner argument through every function (large signature
  churn in the sync scripts for no gain in tests); keeping per-script helpers that call the module
  (FR-013 allows thin callers, but they add a name per script to search for).

## R4. Rate-limit retry

- **Decision**: Keep today's policy from `sync-task-issues.py`: a failed `gh` call whose `stderr` or
  `stdout` matches `HTTP 429` or `rate limit` (case-insensitive) is retried up to 5 times, 60 seconds
  apart, printing `GitHub rate limit; waiting 60s before retry n/5` to stderr. It applies to every
  `gh` call, the bootstrap included (clarify Q5). `git` calls are never retried. The real runner
  takes its `sleep` function as a constructor argument so the module's own tests do not wait.
- **Rationale**: The policy already runs in CI every day; making it universal is the change
  (SC-003).
- **Alternatives considered**: Reading GitHub's `retry-after` header (`gh` does not pass it through
  in its exit text).

## R5. Tokens

- **Decision**: `gh(..., board=True)` marks a board call. The module builds every `gh` environment
  from the process environment without `BOARD_GH_TOKEN`, plus `GH_PAGER=cat` and
  `GH_PROMPT_DISABLED=1`; for a board call, when `BOARD_GH_TOKEN` is set, it adds
  `GH_TOKEN=<board token>`. `CommandError` messages and the fake's recorded calls hold arguments
  only, never the environment, and any token value that `gh` echoes in `stderr` is replaced by
  `***` before the message is built.
- **Rationale**: This is the rule `sync-task-issues.py`'s `ENV` and `project_board.project_gh`
  apply today (FR-006), moved to one place, as decided in clarify Q2.
- **Alternatives considered**: Callers passing `env` (clarify rejected it).

## R6. Guard test

- **Decision**: `scripts/test_gh_git_guard.py` parses every `scripts/*.py` except `gh_git.py`,
  `fake_github.py` and `test_*.py`, and fails with `file:line` for (a) a list or tuple literal whose
  first element is the string `gh` or `git`, (b) a call whose first positional argument is that
  string, and (c) an assignment to `gh_git.RUNNER` or `gh_git.gh`/`gh_git.git`. It holds
  `NOT_YET_MOVED`, a set of file names that are skipped; it fails when a listed file no longer has
  a hit, so the list can only shrink. Phase 3 deletes the set. The guard is shown failing with a
  planted call (constitution IV).
- **Rationale**: Standard library only (`ast`), no false positives from text such as docstrings.
- **Alternatives considered**: A text grep (matches comments and docs); a lint plugin (third-party).

## R7. Git in tests

- **Decision**: The fake covers `gh` only (clarify Q3). Tests that need Git use a real temporary
  repository, with a local bare repository as `origin` where a push is needed, and the module's
  real `git` pointed at it through `cwd`. Tests may still run `git` themselves to set up such a
  repository; the guard does not scan tests.
- **Rationale**: Local Git is fast and deterministic; faking it would duplicate Git.

## R8. Shared helpers

- **Decision**: The module is new. `sync-task-issues.py`'s `gh` and `ENV`, `project_board.project_gh`,
  `blast_radius.run`/`gh`/`gh_read`, `bootstrap.run_command`, `pr_ready.git`/`git_output`,
  `start_work.git`/`git_output`, `export_toolkit.git`/`git_text`, `agent_setup.run_git` are removed;
  their callers call `gh_git.gh` or `gh_git.git` directly. `blast_radius.gh_read`'s naming of what
  failed becomes the `what=` argument of `gh_git.gh` (FR-013).
- **Rationale**: Growing one of the two shared helpers would keep its script-specific error style
  (`sys.exit` or `ReadError`) in the shared path.

## R9. Export and irreversible-failure paths

- **Decision**: `scripts/gh_git.py` is already exported by the `scripts/**` include in
  `scripts/toolkit-export.toml`; no manifest change is needed, and `export_toolkit.py --check` shows
  it. `project-context.toml` gains `scripts/gh_git.py` in both `protection-weakened` and
  `leak-to-template` paths in Phase 1 (FR-011).
