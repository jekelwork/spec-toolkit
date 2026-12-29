"""The errors that the work commands raise and catch, and the words they print for them."""

import contextlib

import display_text
import gh_git


class CommandRefused(Exception):
    """A rule stops the command; nothing was changed (exit 1)."""


class CommandFailed(Exception):
    """Git or GitHub failed (exit 2); `done` lists what was changed before it."""

    def __init__(self, message, progress=None):
        super().__init__(message)
        self.done = list(progress.done) if progress else []
        self.todo = list(progress.todo) if progress else []


class ReadError(Exception):
    """Something could not be read; the report must not say "No overlap"."""


class WriteError(Exception):
    """Something could not be written to GitHub."""


def error_text(message):
    """An error message as one escaped line, safe to print (the values in it are not trusted)."""
    return display_text.error_text(message, single_line=True)


def command_failure_text(error):
    """Why a `gh_git.CommandError` failed, as the commands print it: the stripped standard error
    of the program, or the error's own text when the program could not start or timed out."""
    return str(error) if error.returncode is None else error.stderr.strip()


@contextlib.contextmanager
def as_read_error(what):
    """Turn a `gh` call that fails inside the block into `ReadError("could not read <what>: ...")`."""
    try:
        yield
    except gh_git.CommandError as error:
        raise ReadError(f"could not read {what}: {command_failure_text(error)}") from error


class UsageError(Exception):
    """A usage or configuration problem: exit 1."""
