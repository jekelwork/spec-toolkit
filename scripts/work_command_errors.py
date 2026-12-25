"""The refusal and the failure that the work commands raise."""


class CommandRefused(Exception):
    """A rule stops the command; nothing was changed (exit 1)."""


class CommandFailed(Exception):
    """Git or GitHub failed (exit 2); `done` lists what was changed before it."""

    def __init__(self, message, progress=None):
        super().__init__(message)
        self.done = list(progress.done) if progress else []
        self.todo = list(progress.todo) if progress else []
