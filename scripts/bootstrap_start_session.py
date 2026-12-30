"""What every action of the `start` command shares: the run's environment, the exit codes, the
`StepAction` base class and the messages for a failed or stopped step.

A step's action is an object with these methods (all optional; `StepAction` has the defaults):

- `missing_flags(env, step)`: init flags still missing (only `project_context` has any);
- `invalid_values(env, step)`: a message when a given value is invalid, checked read-only
  before any preview;
- `prepare(env, step)`: in a terminal, asks for values the preview must show;
- `preview(env, step, candidate)`: the step's own preview lines;
- `commit_files(env, step)`: the paths the step will commit, hashed into the digest;
- `perform(env, step, candidate)`: the confirmed action; raises `StepFailed` to stop.
"""

from dataclasses import dataclass, field
import os
from pathlib import Path
import sys
import time
from typing import Callable

import bootstrap_github
import bootstrap_origin_checks
import bootstrap_report
import bootstrap_steps
from display_text import printable_lines
import display_text

EXIT_OK, EXIT_STOPPED, EXIT_ERROR, EXIT_CONFIRM, EXIT_CHANGED, EXIT_INTERRUPTED = (
    0, 1, 2, 3, 4, 130)
ISSUE_STEP = "bootstrap_issue"
UNSAFE_COMMAND = bootstrap_steps.UNSAFE_COMMAND_NOTE


def command_lines(command, indent="  "):
    """The lines that show `command`: the command exactly as it is, or the note that it is left
    out when it holds an unsafe character. A command is never escaped: an escaped one would not
    run as shown."""
    if not command:
        return []
    if display_text.has_unsafe(command):
        return [f"{indent}{UNSAFE_COMMAND}"]
    return [f"{indent}Command: {command}"]


class StepFailed(Exception):
    """A confirmed action stopped; `code` is the exit code and `message` goes to stderr."""

    def __init__(self, message, code=EXIT_ERROR):
        super().__init__(message)
        self.code = code

    def text(self):
        """The message, safe to print: it holds raw values and is escaped here, once."""
        return printable_lines(str(self))


class StepAction:
    """The defaults of a step action: nothing missing, nothing to hash, nothing to do yet."""

    def missing_flags(self, env, step):
        return []

    def invalid_values(self, env, step):
        return None

    def invalid_flags(self, env, step):
        """The flags whose given value fails the validation `invalid_values` runs, each with the
        validation message (never the value): `{flag: message}`, in flag order."""
        return {}

    def stop(self, env, step):
        """A reason to stop before any preview or digest, or None: `{"title", "text",
        "command"}` of the action the user must take first (a D12-style stop, exit 1)."""
        return None

    def explain(self, env, step):
        """Print what the engine's one-line action leaves out, just before a stop message (for
        `first_sync`, a failing dry run's output). Prints only; never changes anything."""

    def prepare(self, env, step):
        """In a terminal, ask for values the preview must show (before the preview)."""

    def preview(self, env, step, candidate=None):
        return []

    def commit_files(self, env, step):
        return []

    def perform(self, env, step, candidate=None):
        raise StepFailed(f"start cannot perform {step['id']} yet")

    def after_done(self, env, step):
        """Lines printed right after `Done: <step>: …` (already safe to print); none by default."""
        return []


STEP_ACTIONS = {}  # step id -> StepAction; bootstrap_start.py fills it
_DEFAULT_ACTION = StepAction()


def discard_pending_input():
    """Throw away what was typed ahead on a terminal, so an answer is always one given after the
    preview was shown. A no-op without a terminal or without `termios` (Windows); it never fails
    the run."""
    try:
        import termios
    except ImportError:
        return
    try:
        if sys.stdin.isatty():
            termios.tcflush(sys.stdin.fileno(), termios.TCIFLUSH)
    except (OSError, ValueError, AttributeError, termios.error):
        pass


def _stderr_line(text=""):
    """An error line on stderr, after stdout was flushed so the two streams keep their order."""
    sys.stdout.flush()
    print(text, file=sys.stderr, flush=True)


def _stdout_line(text=""):
    """A progress line on stdout, flushed at once so a long step shows it while it runs."""
    print(text, flush=True)


def bold_text(text):
    """`text` in bold, only when stdout is a terminal and `NO_COLOR` is unset or empty, so
    agents and logs never get escape codes (FR-010e)."""
    try:
        terminal = sys.stdout.isatty()
    except (AttributeError, ValueError):
        terminal = False
    if terminal and not os.environ.get("NO_COLOR"):
        return f"\033[1m{text}\033[0m"
    return text


@dataclass
class StartEnv:
    """What `start` is given: prompts, output, clock and the report, injected so tests control
    them. Its `gh` and `git` calls go through `gh_git`."""
    root: Path
    remote_default: Callable
    # () -> [(owner, name) or None, ...], from `git remote get-url --push --all origin`;
    # None: the push URLs are not checked
    push_remote_default: Callable = None
    is_tty: bool = False
    prompt: Callable = input
    # () -> None: discards input typed before the prompt; called right before every prompt
    flush_input: Callable = discard_pending_input
    out: Callable = print
    err: Callable = _stderr_line
    bold: Callable = bold_text  # (text) -> text, bold on a terminal only (FR-010e)
    # (text) -> None: a plain progress line on stdout (FR-010c, research D19): stderr carries
    # only errors. Callers pass GitHub-sourced values through `printable_text`.
    progress: Callable = _stdout_line
    actions: dict = field(default_factory=lambda: STEP_ACTIONS)
    report: Callable = None  # () -> the `check --json` document, read fresh each call
    default_branch: str = None  # from the latest report, set by the driver
    bootstrap_merged: bool = None  # likewise: whether bootstrap is merged on the default branch
    project_scope: str = None  # likewise: `prerequisites` `details.project_scope`, if reported
    init: Callable = None  # bootstrap.init(args, root, is_tty, prompt), injected by `run_bootstrap_start`
    validate_context: Callable = None  # bootstrap.validate(context); raises ValueError
    toml_string: Callable = None  # bootstrap.toml_string(text): how a string is written
    args: object = None  # the parsed options, set by `run_cli`
    session: dict = field(default_factory=dict)  # values a step gathered, keyed by step id
    clock: Callable = time.time  # seconds since the epoch; injected so polling never waits
    sleep: Callable = time.sleep
    _repo: str = None

    def __post_init__(self):
        if self.report is None:
            self.report = lambda: bootstrap_report.build_report(
                self.root, self.remote_default, self.push_remote_default)

    def ask(self, text):
        """The answer to a prompt, after input typed before it was discarded."""
        self.flush_input()
        return self.prompt(text)

    def action_for(self, step_id):
        return self.actions.get(step_id, _DEFAULT_ACTION)

    def need(self, name):
        """The injected function `name`, or a clear error when the caller did not supply it."""
        function = getattr(self, name)
        if function is None:
            raise ValueError(f"StartEnv.{name} was not supplied; bootstrap.py passes it to start")
        return function

    def repo(self):
        if self._repo is None:
            self._repo = bootstrap_github.repository_name(self.root, self.remote_default)
        return self._repo


class PreviewLines(list):
    """A step's preview lines. `digest_lines` (default: the lines themselves) is what the
    digest covers when that is more than what is shown (the `first_sync` summary, D19)."""

    digest_lines = None


def failure_with_all_stderr(error):
    """The text of a `gh_git.CommandError` followed by the rest of the program's stderr: its
    message keeps the first line only, and `git push` or `git switch` name the cause below it."""
    return "\n".join([str(error), *error.stderr.strip().split("\n")[1:]])


GIT_CREDENTIALS_HINT = ("Git needs credentials for this remote: run `gh auth setup-git`, then "
                        "run start again.")


def git_credentials_hint_line(error):
    """The hint as a last line of a failure when Git wanted to prompt for credentials, which
    `gh_git` turns off; else nothing."""
    return f"\n{GIT_CREDENTIALS_HINT}" if "terminal prompts disabled" in error.stderr else ""


PROJECT_CONTEXT = "project_context"


OWNER_TYPE = "owner_type"  # `StartEnv.session` key: (owner, kind) of the last owner-kind read


def read_owner_kind(env, owner):
    """`Organization`, `User` or None (unknown) for `owner`, read once per owner and run, so
    the project_context preview and the first sync's dry run share one read (data-model.md)."""
    if (env.session.get(OWNER_TYPE, (None,))[0] or "").lower() != owner.lower():
        env.session[OWNER_TYPE] = (owner, bootstrap_github.read_owner_type(owner))
    return env.session[OWNER_TYPE][1]


CREDENTIAL_NOTE = "board_credential_note"  # `StartEnv.session` key: the credential step, if not done


PULL_REQUEST = "pull_request"


FIRST_SYNC = "first_sync"


def remote_mismatch(env, mismatch, push=False):
    """A stop reason (`{"title", "text", "command"}`) when `origin`, read like the rest of
    `start` reads it (`env.remote_default`, which accepts SSH aliases and `ssh://` URLs), is not
    a GitHub repository or names another one than `gh` uses (`env.repo()`); None when they
    agree. `mismatch` is the title for the second case, with `{origin}` and `{target}`. A step
    that uses git against `origin` and `gh` on a repository checks it. With `push`, the push URL
    (`env.push_remote_default`; without one, the fetch URL again) must agree too, because
    `git push` goes there."""
    reads = bootstrap_origin_checks.OriginReads(env.remote_default, env.push_remote_default)
    reason = reads.stop(env.repo(), mismatch, push=push)
    return reason  # the title is escaped where it is printed


def output_lines(text):
    """Split on newlines only (`splitlines` also splits on `\\r` and others, which `printable_text`
    would then never see); the caller escapes each line where it prints it."""
    return text.rstrip("\n").split("\n") if text else []
