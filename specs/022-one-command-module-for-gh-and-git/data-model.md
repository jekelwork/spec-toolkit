# Data model: One command module for gh and git

No stored data. The in-memory shapes:

- **Call**: `args` (tuple of strings after the program name), `program` (`gh` or `git`), `board`
  and `retry` (bool, `gh` only), `cwd` (required for `git`), `input`, `check`, `json`, `what`,
  `timeout` (`gh` only), and for `git` `isolated`, `binary`, `errors`. Built by `gh_git.run_gh` or `gh_git.run_git`;
  the fake records `args` and `board` only.
- **Result**: `returncode` (int), `stdout` (str, or bytes with `binary=True`), `stderr` (str).
- **CommandError**: `command` (the program and its subcommand), `returncode` (int or None),
  `stdout`, `stderr`; message rules in [the contract](contracts/gh-git-module.md).
- **Runner**: the object `gh_git.RUNNER` delegates to. The real one holds `spawn` (starts a process)
  and `sleep`; the fake holds in-memory issues, labels, pull requests, board items and rate-limit
  counters.
- **Guard list** (`NOT_YET_MOVED` in the guard test): paths under `scripts/` still allowed to start `gh` or
  `git`. Only shrinks; gone after Phase 3.
- **Self-contained exception** (`SELF_CONTAINED` in the guard test): path under `scripts/` → reason,
  for scripts the agent hooks run on their own with `python3 -I`, which cannot import the module and
  start `git` themselves (spec FR-010; 021 research R2). Today only `autonomy.py`. Permanent. Exempt
  only from `git` hits; the guard fails on any other hit, on an import outside the standard library,
  and when a listed script has no `git` hit left.
