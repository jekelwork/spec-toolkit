# Contract: `scripts/gh_git.py`

The only module in `scripts/` (outside the tests) that starts `gh` or `git`, and the only one that
reads `BOARD_GH_TOKEN`.

## Functions

```text
run_gh(*args, check=True, board=False, retry=True, cwd=None, input=None, json=False, what=None,
       timeout=None) -> Result | parsed JSON
run_git(*args, cwd, check=True, input=None, isolated=False, binary=False, errors="strict") -> Result
using(gh)  # context manager, tests only: install a gh runner, restore on exit
```

- `args`: the arguments after the program name. A call whose `args` or `what` contains a known
  token value (see Masking) is refused before it starts; an empty token variable is ignored.
- `check=True`: a non-zero exit raises `CommandError`. `check=False`: returns the `Result` whatever
  the exit code (FR-005).
- `board=True` (`gh` only): the call may carry the board credential (Environment). Accepted only
  when `args` start with `api graphql` or `project`; otherwise `ValueError` before anything starts.
- `retry=False` (`gh` only): no rate-limit retry. The module already never retries commands that
  make several requests and are not safe to repeat (`issue create`, `pr create`, any command with
  `--project`).
- `cwd`: the working directory. Required for `git`, so no call depends on the process's current
  directory by accident; for `gh` the default is the repository root.
- `input`: text sent on standard input; default nothing (standard input closed).
- `json=True` (`gh` only): parse `stdout` as JSON and return it; invalid JSON raises
  `CommandError` naming the call. Not allowed with `check=False`.
- `what`: a short description used in the error message, such as `"the issue list"`.
- `isolated=True` (`git` only): drop every inherited `GIT_*` variable, so a calling hook's
  `GIT_DIR` or `GIT_INDEX_FILE` cannot point the call at another repository (the toolkit export).
- `binary=True` (`git` only): `stdout` is bytes, for reading file contents.
- `errors` (`git` only): how undecodable bytes are handled, as in Python's `str` decoding
  (`"replace"` or `"surrogateescape"` for listings of paths that may not be UTF-8).
- `timeout` (`gh` only): seconds; on expiry the call fails with `CommandError` (returncode None).
  Used by the bootstrap's `gh run view` calls.

## Result

`Result(returncode, stdout, stderr)`; text decoded as UTF-8 (`stdout` bytes with `binary=True`);
`stderr` masked. `stdout` is not masked: callers parse it (JSON, file contents).

## CommandError

`CommandError(Exception)` with `command` (the program and its subcommand, such as `gh issue edit`
or `git rev-parse`, never paths or values), `returncode` (None when the program could not start or
timed out), `stdout`, `stderr` (both masked). `str(error)` is one line:
`<what or command> failed: <first line of stderr>` or `cannot run <program>: <reason>`.

## Rate limit

`gh` only, except the commands above that are never retried and calls with `retry=False`: when the exit is non-zero and `stderr` matches `gh`'s error forms
(`HTTP 429`, `API rate limit exceeded`, `secondary rate limit`), or, for `api graphql`, `stdout`
holds an error of type `RATE_LIMITED`, wait 60 s and retry, at most 5 times, printing one line to
stderr per wait: `GitHub rate limit; waiting 60s before retry <n>/5`. After the last retry the call
fails as any other.

## Environment

- Every `gh` call: the process environment minus `BOARD_GH_TOKEN`, plus `GH_PAGER=cat` and
  `GH_PROMPT_DISABLED=1`. A `board=True` call, when `BOARD_GH_TOKEN` is set and not empty, adds
  `GH_TOKEN=<BOARD_GH_TOKEN>`.
- Every `git` call: the process environment minus `BOARD_GH_TOKEN`, plus `GIT_TERMINAL_PROMPT=0` and
  `LC_ALL=C`; with `isolated=True` also minus every `GIT_*` variable.

## Masking

Replaced by `***` in every message, `CommandError.stdout`/`stderr` and `Result.stderr`: the values
of `GH_TOKEN`, `GITHUB_TOKEN`, `BOARD_GH_TOKEN`, `GH_ENTERPRISE_TOKEN` and `GITHUB_ENTERPRISE_TOKEN`
when set, not empty and at least 8 characters long (the workflows pass `BOARD_GH_TOKEN` empty when
there is no board); strings shaped like GitHub tokens (`gh[pousr]_` followed by 36 or more letters and digits,
`github_pat_` followed by 20 or more); and the credentials part of a URL (`://user:secret@`).

## Tests

- Test mode is on whenever `unittest` is loaded (`"unittest" in sys.modules`), so it holds for one
  test file run on its own as well as for the whole suite, or when `GH_GIT_TEST=1` is set. When the
  module sees `unittest` it sets `GH_GIT_TEST=1` in `os.environ`, so scripts a test starts as child
  processes are in test mode too. In test mode the real `gh` runner raises `CommandError` at once instead of starting `gh`, so a test that forgets
  `using(gh=fake)` fails rather than using the machine's `gh` login.
- In test mode `GIT_ALLOW_PROTOCOL=file` is set for `git` calls, so pushes reach only local
  repositories.
- `fake_github.FakeGitHub` implements the `gh` side: the same keyword arguments and checks
  (`board=True` refusal, token refusal), records each call as `Call(args, board)`, never records
  the environment, raises `AssertionError` on a command it does not understand, and can answer a
  call with a rate-limit error.
