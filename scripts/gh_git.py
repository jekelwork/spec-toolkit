"""The one place that starts `gh` and `git` (spec 022, contracts/gh-git-module.md).

    gh_git.gh("issue", "list", json=True, what="the issue list")
    gh_git.git("rev-parse", "HEAD", cwd=root)

Both return a `Result` or raise one `CommandError`. Tests install a fake `gh` with `using()`.

Standard library only.
"""

import contextlib
import json as json_module
import os
from pathlib import Path
import re
import subprocess
import sys
import time
import types
from typing import NamedTuple

ROOT = Path(__file__).resolve().parent.parent

RATE_LIMIT_RETRIES = 5
RATE_LIMIT_WAIT_SECONDS = 60
RATE_LIMIT_STDERR = re.compile(r"HTTP 429|API rate limit exceeded|secondary rate limit",
                               re.IGNORECASE)
GRAPHQL_RATE_LIMITED = re.compile(r'"type":\s*"RATE_LIMITED"')

TOKEN_VARIABLES = ("GH_TOKEN", "GITHUB_TOKEN", "BOARD_GH_TOKEN", "GH_ENTERPRISE_TOKEN",
                   "GITHUB_ENTERPRISE_TOKEN")
MIN_MASKED_TOKEN_LENGTH = 8
TOKEN_SHAPES = re.compile(r"gh[pousr]_[A-Za-z0-9]{36,}|github_pat_[A-Za-z0-9_]{20,}")
URL_CREDENTIALS = re.compile(r"(?<=://)[^/@\s]+@")
OPTIONS_WITH_VALUE = {"git": ("-c", "-C", "--git-dir", "--work-tree", "--namespace"),
                      "gh": ("-R", "--repo")}


class Result(NamedTuple):
    """What a call returned: `stdout` is text, or bytes for `git(..., binary=True)`."""
    returncode: int
    stdout: str | bytes
    stderr: str


class CommandError(Exception):
    """A `gh` or `git` call failed. `command` is the program and subcommand only; `returncode` is
    None when the program could not start or timed out."""

    def __init__(self, message, command, returncode=None, stdout="", stderr=""):
        super().__init__(message)
        self.command = command
        self.returncode = returncode
        self.stdout = stdout
        self.stderr = stderr


def test_mode():
    """Whether tests are running: `unittest` is loaded or `GH_GIT_TEST=1`. Whenever `unittest`
    is loaded this also sets `GH_GIT_TEST=1`, so child processes a test starts are in test mode
    too."""
    if "unittest" in sys.modules:
        os.environ["GH_GIT_TEST"] = "1"
    return os.environ.get("GH_GIT_TEST") == "1"


test_mode()


def start_process(argv, *, cwd, env, input, timeout):
    """Start a program and wait for it. `input` is bytes on standard input, or None for none.
    In test mode `gh` is never started, so a test that forgot `using(gh=fake)` fails instead of
    using the machine's `gh` login."""
    if argv[0] == "gh" and test_mode():
        raise CommandError("cannot run gh: test mode refuses the real gh; "
                           "use gh_git.using(gh=fake)", command_name("gh", argv[1:]))
    return subprocess.run(argv, cwd=cwd, env=env, capture_output=True, timeout=timeout,
                          check=False, input=input,
                          stdin=subprocess.DEVNULL if input is None else None)


def command_name(program, args):
    """`gh issue edit` or `git rev-parse`: the program and its subcommand, never paths or values
    (the values of the options in `OPTIONS_WITH_VALUE` are skipped)."""
    words = []
    skip_next = False
    for argument in args:
        if skip_next:
            skip_next = False
        elif argument in OPTIONS_WITH_VALUE[program]:
            skip_next = True
        elif not argument.startswith("-"):
            words.append(argument)
    words_kept = 2 if program == "gh" and words[:1] != ["api"] else 1
    return " ".join([program, *words[:words_kept]])


def base_environment():
    """The process environment without `BOARD_GH_TOKEN`; only `board=True` calls carry it."""
    return {name: value for name, value in os.environ.items() if name != "BOARD_GH_TOKEN"}


def known_token_values():
    """The values of the token variables that are set and at least 8 characters long."""
    values = (os.environ.get(name, "") for name in TOKEN_VARIABLES)
    return sorted((value for value in values if len(value) >= MIN_MASKED_TOKEN_LENGTH),
                  key=len, reverse=True)


def mask_tokens(text):
    """`text` with token values, token-shaped strings and URL credentials replaced by `***`."""
    for value in known_token_values():
        text = text.replace(value, "***")
    return URL_CREDENTIALS.sub("***@", TOKEN_SHAPES.sub("***", text))


def refuse_unsafe_call(args, what, board):
    """Raise ValueError before a call starts when it holds a token value or marks a command
    other than `api graphql` or `project` as a board call. The fake in `fake_github.py` calls
    this too."""
    args = tuple(args)
    if any(value in text for text in (*args, what or "") for value in known_token_values()):
        raise ValueError("Refused call: its arguments hold a token value")
    if board and args[:2] != ("api", "graphql") and args[:1] != ("project",):
        raise ValueError("Refused call: board=True is only for `api graphql` and `project`")


def is_safe_to_repeat(args):
    """False for commands that make several requests, where a later one can fail after the first
    landed: `issue create`, `pr create` and any command with `--project`."""
    creates = tuple(args[:2]) in (("issue", "create"), ("pr", "create"))
    names_project = any(argument == "--project" or argument.startswith("--project=")
                        for argument in args)
    return not (creates or names_project)


def is_rate_limited(args, result):
    """Whether a failed `gh` call hit the GitHub rate limit, by `gh`'s error forms in stderr or,
    for `api graphql`, a RATE_LIMITED error in stdout."""
    if result.returncode == 0:
        return False
    if RATE_LIMIT_STDERR.search(result.stderr):
        return True
    is_graphql = tuple(args[:2]) == ("api", "graphql")
    return is_graphql and bool(GRAPHQL_RATE_LIMITED.search(result.stdout))


class Runner:
    """Starts `gh` and `git` through `spawn`; `sleep` waits between rate-limit retries."""

    def __init__(self, spawn=start_process, sleep=time.sleep):
        self.spawn = spawn
        self.sleep = sleep

    def gh(self, *args, check=True, board=False, retry=True, cwd=None, input=None, json=False,
           what=None, timeout=None):
        """Run `gh`; the contract lists the options."""
        if json and not check:
            raise ValueError("gh(json=True) needs check=True")
        refuse_unsafe_call(args, what, board)
        env = {**base_environment(), "GH_PAGER": "cat", "GH_PROMPT_DISABLED": "1"}
        if board and os.environ.get("BOARD_GH_TOKEN"):
            env["GH_TOKEN"] = os.environ["BOARD_GH_TOKEN"]
        result = self._run("gh", args, cwd=cwd or ROOT, env=env, input=input, check=check,
                           what=what, timeout=timeout, errors="replace", binary=False,
                           retry=retry and is_safe_to_repeat(args))
        if not json:
            return result
        try:
            return json_module.loads(result.stdout)
        except ValueError:
            command = command_name("gh", args)
            raise CommandError(f"{what or command} failed: output is not JSON", command,
                               result.returncode, mask_tokens(result.stdout),
                               result.stderr) from None

    def git(self, *args, cwd, check=True, input=None, isolated=False, binary=False,
            errors="strict"):
        """Run `git` in `cwd`; the contract lists the options. With the default
        `errors="strict"`, output that is not UTF-8 raises UnicodeDecodeError."""
        refuse_unsafe_call(args, None, board=False)
        env = {name: value for name, value in base_environment().items()
               if not (isolated and name.startswith("GIT_"))}
        env.update(GIT_TERMINAL_PROMPT="0", LC_ALL="C")
        if test_mode():
            env["GIT_ALLOW_PROTOCOL"] = "file"
        return self._run("git", args, cwd=cwd, env=env, input=input, check=check, what=None,
                         timeout=None, errors=errors, binary=binary, retry=False)

    def _run(self, program, args, *, cwd, env, input, check, what, timeout, errors, binary,
             retry):
        command = command_name(program, args)
        stdin = None if input is None else input.encode()
        waits = 0
        while True:
            try:
                process = self.spawn([program, *args], cwd=cwd, env=env, input=stdin,
                                     timeout=timeout)
            except subprocess.TimeoutExpired:
                raise CommandError(f"{what or command} failed: timed out after {timeout}s",
                                   command) from None
            except OSError as error:
                raise CommandError(f"cannot run {program}: {mask_tokens(str(error))}",
                                   command) from None
            stdout = process.stdout if binary else process.stdout.decode(errors=errors)
            stderr = mask_tokens(process.stderr.decode(errors="replace"))
            result = Result(process.returncode, stdout, stderr)
            if not (retry and is_rate_limited(args, result)) or waits == RATE_LIMIT_RETRIES:
                break
            waits += 1
            print(f"GitHub rate limit; waiting {RATE_LIMIT_WAIT_SECONDS}s before retry "
                  f"{waits}/{RATE_LIMIT_RETRIES}", file=sys.stderr)
            self.sleep(RATE_LIMIT_WAIT_SECONDS)
        if check and result.returncode != 0:
            reason = stderr.strip().split("\n")[0] or f"exit {result.returncode}"
            error_stdout = stdout.decode(errors="replace") if binary else stdout
            raise CommandError(f"{what or command} failed: {reason}", command,
                               result.returncode, mask_tokens(error_stdout), stderr)
        return result


RUNNER = Runner()


@contextlib.contextmanager
def using(gh):
    """Tests only: send `gh` calls to the callable `gh` (a fake) inside the block, then restore
    the previous runner, also on an exception. `git` keeps the real runner."""
    global RUNNER
    previous = RUNNER
    RUNNER = types.SimpleNamespace(gh=gh, git=previous.git)
    try:
        yield
    finally:
        RUNNER = previous


def gh(*args, **options):
    """Run `gh` through the installed runner and return a `Result`, or parsed JSON with
    `json=True`. A non-zero exit raises `CommandError` unless `check=False`."""
    return RUNNER.gh(*args, **options)


def git(*args, **options):
    """Run `git` in `cwd=` (required) through the real runner and return a `Result`."""
    return RUNNER.git(*args, **options)
