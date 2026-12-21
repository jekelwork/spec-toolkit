# Data model: One command module for gh and git

No stored data. The in-memory shapes:

- **Call**: `args` (tuple of strings after the program name), `program` (`gh` or `git`), `board`
  and `retry` (bool, `gh` only), `cwd`, `input`, `check`, `json`, `what`, and for `git` `isolated`,
  `binary`, `timeout`. Built by `gh_git.gh` or `gh_git.git`;
  the fake records `args` and `board` only.
- **Result**: `returncode` (int), `stdout`, `stderr` (str).
- **CommandError**: `command` (program and first two arguments), `returncode` (int or None),
  `stdout`, `stderr`; message rules in [the contract](contracts/gh-git-module.md).
- **Runner**: the object `gh_git.RUNNER` delegates to. The real one holds `spawn` (starts a process)
  and `sleep`; the fake holds in-memory issues, labels, pull requests, board items and rate-limit
  counters.
- **Guard list** (`NOT_YET_MOVED` in the guard test): file names still allowed to start `gh` or
  `git`. Only shrinks; gone after Phase 3.
