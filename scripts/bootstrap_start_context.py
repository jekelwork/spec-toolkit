"""The `start` action of the project_context step: ask for the values and write project-context.toml
(research D13, D14).
"""

import argparse
import contextlib
import io

from bootstrap_start_session import (
    EXIT_ERROR, EXIT_STOPPED, PROJECT_CONTEXT, PreviewLines, StepAction, StepFailed,
    read_owner_kind,
)
import bootstrap_steps
from display_text import printable_text
import project_context

INIT_FIELDS = ("name", "owner", "project_number", "create_board",
               "required_approvals")
USE_BOARD_QUESTION = "Use a Projects board? [y/N]: "
OWNER_IGNORED_NOTICE = "--owner is ignored without --project-number or --create-board"
SCOPE_COMMAND = "gh auth refresh -s project"
PROJECT_SCOPE_TITLE = "The gh login lacks the project scope, needed for a Projects board"
# after the `y` answer, where no command line follows the message
PROJECT_SCOPE_MESSAGE = (f"{PROJECT_SCOPE_TITLE}: run {SCOPE_COMMAND}, then run start again, "
                         "or answer no for no board.")


def _board_is_on(values):
    """Whether the init values name a board: an existing one or one to create. Neither means the
    project has no board (no `[github_project]` section is written)."""
    return values["project_number"] is not None or bool(values["create_board"])


def _owner_note(owner):
    """The note shown when a new board will belong to a personal account (research D3)."""
    return [
        f"Note: {printable_text(owner)} is a personal account, so the new board will belong to it "
        "too. The safer board",
        "credential, a GitHub App, works only with a board owned by an organization (a free one "
        "is enough).",
        "To use it, answer no, move the repository to an organization and run start again (see",
        "docs/bootstrap.md#choose-the-owner). To stay on your personal account, confirm; you "
        "will use a",
        "classic token for the board later.",
    ]


class ProjectContextAction(StepAction):
    """Write a missing `project-context.toml` with the existing `init` (never `--force`).

    Values come from the init flags; in a terminal `prepare` asks for the missing decisions
    first, so the preview shows every value that will be written (research D13).
    """

    def _values(self, env):
        gathered = env.session.get(PROJECT_CONTEXT)
        if gathered is not None:
            return dict(gathered)
        return {key: getattr(env.args, key, None) for key in INIT_FIELDS}

    def _resolved(self, env):
        """The values with the repository defaults for `--name` and `--owner` filled in."""
        values = self._values(env)
        if "remote" not in env.session:  # read once per run
            env.session["remote"] = env.remote_default()
        remote = env.session["remote"]
        if values["name"] is None:
            values["name"] = remote[1] if remote else env.root.name
        if values["owner"] is None and remote:
            values["owner"] = remote[0]
        return values

    def stop(self, env, step):
        """A board flag with the `project` scope missing stops before any board call or file."""
        if _board_is_on(self._values(env)) and env.project_scope == "missing":
            return {"title": PROJECT_SCOPE_TITLE,
                    "text": ("Run the command below, then run start again; or run start without "
                             "a board flag for no board."),
                    "command": SCOPE_COMMAND}
        return None

    def missing_flags(self, env, step):
        values = self._resolved(env)
        missing = []
        if _board_is_on(values) and values["owner"] is None:
            missing.append("--owner")
        if values["required_approvals"] is None:
            missing.append("--required-approvals")
        return missing

    def _failure(self, env, values):
        """The shared validation's error for the values, or None (read-only, research D13).

        The context is built the way `init` builds it; a value still missing is replaced by
        a valid placeholder, so only a value that is present can fail.
        """
        def given(key, placeholder):
            return placeholder if values[key] is None else values[key]

        context = {
            "project": {"name": values["name"]},
            "review": {"required_approvals": given("required_approvals", 0)},
        }
        if _board_is_on(values):
            context["github_project"] = {"owner": given("owner", "x"),
                                         "number": given("project_number", 1)}
        validate = env.need("validate_context")  # outside the try: a missing one is not invalid
        try:
            validate(context)
        except ValueError as error:
            return error
        return None

    def _error(self, env, values):
        """The message of `_failure`, or None."""
        error = self._failure(env, values)
        return None if error is None else str(error)

    def invalid_values(self, env, step):
        values = self._resolved(env)
        if self._values(env)["owner"] is not None and values["project_number"] is None:
            values["project_number"] = 1  # a placeholder, so a given owner is checked
        return self._error(env, values)

    def invalid_flags(self, env, step):
        """Every given init flag whose value fails the shared validation on its own, with the
        requirement it breaks, never the value: `{flag: requirement}`, in flag order."""
        given = self._values(env)
        base = dict.fromkeys(INIT_FIELDS)
        base.update(name="x", create_board=False)
        invalid = {}
        for key in ("name", "owner", "project_number", "required_approvals"):
            if given[key] is None:
                error = None
            elif key == "owner":  # checked whatever the board answer is
                error = self._failure(env, {**base, "owner": given[key], "project_number": 1})
            else:
                error = self._failure(env, {**base, key: given[key]})
            if error is not None:
                flag = f"--{key.replace('_', '-')}"
                invalid[flag] = self._reason(error, flag, given[key])
        return invalid

    @staticmethod
    def _reason(error, flag, value):
        """The requirement the error names, without the rejected value. `init`'s validation
        raises `InvalidValue`, which carries it; any other `ValueError` (the shared parser's
        `<section>.<key> <requirement>`) loses its leading key. `is not valid` when nothing
        is left."""
        if isinstance(error, project_context.InvalidValue):
            return error.requirement or "is not valid"
        return str(error).partition(" ")[2] or "is not valid"

    def _ask(self, env, text, flag):
        try:
            return env.ask(text).strip()
        except EOFError:
            raise StepFailed(f"Bootstrap step {PROJECT_CONTEXT} failed: input ended: pass {flag}",
                             EXIT_ERROR) from None

    def _ask_valid(self, env, values, key, text, flag, convert=str):
        """Ask until the answer converts and passes the shared validation."""
        while True:
            answer = self._ask(env, text, flag)
            try:
                value = convert(answer)
            except ValueError:
                env.out(printable_text(f"{flag}: '{answer}' must be a whole number"))
                continue
            problem = self._error(env, {**values, key: value})
            if problem is None:
                return value
            env.out(printable_text(problem))

    def _ask_use_board(self, env):
        """Ask `Use a Projects board? [y/N]` until the answer is yes or no; Enter means no."""
        while True:
            answer = self._ask(env, USE_BOARD_QUESTION,
                               "--no-input for no board, or a board flag")
            if answer.lower() in ("", "n", "no"):
                return False
            if answer.lower() in ("y", "yes"):
                return True

    def prepare(self, env, step):
        values = self._resolved(env)
        board_decided = _board_is_on(values)  # a board flag answers the question
        use_board = board_decided or self._ask_use_board(env)
        if not use_board and self._values(env)["owner"] is not None:
            env.out(OWNER_IGNORED_NOTICE)
        if use_board and env.project_scope == "missing":  # before the owner and number questions
            raise StepFailed(
                f"Bootstrap step {PROJECT_CONTEXT} stopped: {PROJECT_SCOPE_MESSAGE}", EXIT_STOPPED)
        if use_board:
            if values["owner"] is None:
                values["owner"] = self._ask_valid(
                    env, {**values, "project_number": 1}, "owner", "GitHub owner: ", "--owner")
            if not board_decided:
                number = self._ask_valid(
                    env, values, "project_number", "GitHub Project number (empty to create one): ",
                    "--project-number", convert=lambda answer: int(answer) if answer else None)
                values["project_number"], values["create_board"] = number, number is None
        if values["required_approvals"] is None:
            values["required_approvals"] = self._ask_valid(
                env, values, "required_approvals",
                "Required approvals (0 for a solo project) [0]: ", "--required-approvals",
                convert=lambda answer: int(answer) if answer else 0)
        env.session[PROJECT_CONTEXT] = values

    def preview(self, env, step, candidate=None):
        values = self._resolved(env)
        quote_text = env.need("toml_string")  # strings are shown exactly as they are written

        def shown(value):
            return "(missing)" if value is None else quote_text(value)

        lines = [f"Will write {bootstrap_steps.CONTEXT_FILE} with:",
                 f"  name = {shown(values['name'])}"]
        if _board_is_on(values):
            board = (f"a new board named {shown(values['name'])} will be created"
                     if values["create_board"] else f"#{values['project_number']}")
            lines += [f"  owner = {shown(values['owner'])}", f"  project board = {board}"]
        else:
            lines.append("  project board = none")
        lines.append(f"  required_approvals = {values['required_approvals']}")
        warning = (step.get("details") or {}).get("ruleset_warning")
        if warning:
            lines.append(f"Ruleset warning: {printable_text(warning)}")
        shown = PreviewLines(lines)
        if values["create_board"] and values["owner"] is not None and (
                read_owner_kind(env, values["owner"]) == "User"):
            # the note is advice, not what is written: the digest leaves it out, so an owner-kind
            # read that differs at the confirmation never causes exit 4 (research D3)
            shown += _owner_note(values["owner"])
            shown.digest_lines = lines
        return shown

    def perform(self, env, step, candidate=None):
        values = self._resolved(env)
        missing = self.missing_flags(env, step)
        if missing:  # init must never fill in a decision value, whatever the caller checked
            raise StepFailed(
                f"Bootstrap step {PROJECT_CONTEXT} failed: needs {', '.join(missing)}", EXIT_ERROR)
        init = env.need("init")
        arguments = argparse.Namespace(**values, force=False, yes=True)
        env.progress(f"Writing {bootstrap_steps.CONTEXT_FILE}…")
        written = io.StringIO()
        try:
            with contextlib.redirect_stdout(written):
                init(arguments, env.root, False, env.prompt)
        except (ValueError, OSError) as error:
            raise StepFailed(f"Bootstrap step {PROJECT_CONTEXT} failed: {error}", EXIT_ERROR) from error
        # init's own next steps are start's job: echo only its "Wrote <path>" line
        wrote = next((line for line in written.getvalue().splitlines()
                      if line.startswith("Wrote ")), None)
        # `init` escapes the path in its "Wrote" line itself
        return wrote if wrote else f"Wrote {bootstrap_steps.CONTEXT_FILE}"
