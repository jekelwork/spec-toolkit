# Contract: `scripts/gh_git.py`

The only module in `scripts/` (outside the tests) that starts `gh` or `git`.

## Functions

```text
gh(*args, check=True, board=False, cwd=None, input=None, json=False, what=None) -> Result | parsed JSON
git(*args, check=True, cwd=None, input=None) -> Result
using(gh=None, git=None)  # context manager, tests only: swap the runner, restore on exit
```

- `args`: the arguments after the program name. Never a token.
- `check=True`: a non-zero exit raises `CommandError`. `check=False`: returns the `Result` whatever
  the exit code (FR-005).
- `board=True` (`gh` only): the call may carry the board credential (R5). Every other call runs
  without it.
- `cwd`: the working directory; default the repository root.
- `input`: text sent on standard input; default nothing (standard input closed).
- `json=True` (`gh` only): parse `stdout` as JSON and return it; invalid JSON raises
  `CommandError` naming the call. Not allowed with `check=False`.
- `what`: a short description used in the error message, such as `"the issue list"`.

## Result

`Result(returncode, stdout, stderr)`; text decoded as UTF-8.

## CommandError

`CommandError(Exception)` with `command` (program and first two arguments), `returncode` (None when
the program could not start), `stdout`, `stderr`. `str(error)` is one line:
`<what or command> failed: <first line of stderr, tokens masked>` or
`cannot run <program>: <reason>` when the program is missing.

## Rate limit

`gh` only: when the exit is non-zero and `stderr` or `stdout` matches `HTTP\s+429|rate limit`
(case-insensitive), wait 60 s and retry, at most 5 times, printing one line to stderr per wait:
`GitHub rate limit; waiting 60s before retry <n>/5`. After the last retry the call fails as any
other.

## Environment

Every `gh` call: the process environment minus `BOARD_GH_TOKEN`, plus `GH_PAGER=cat` and
`GH_PROMPT_DISABLED=1`. A `board=True` call with `BOARD_GH_TOKEN` set adds
`GH_TOKEN=<BOARD_GH_TOKEN>`. `git` calls: the process environment unchanged.

## Test runner (`fake_github.FakeGitHub`)

Implements the `gh` side of the runner: the same keyword arguments, records each call as
`Call(args, board)`, never records the environment, raises `AssertionError` on a command it does not
understand, and can be told to answer a call with a rate-limit error to test callers.
