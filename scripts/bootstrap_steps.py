"""The guided-bootstrap step catalogue: the steps in order, how one step's state and action are
built, and the file names, links and patterns the steps share.
"""

from collections import namedtuple
from dataclasses import dataclass, field
import re

import display_text

STATES = ("done", "todo", "manual", "optional", "waiting", "not_checked")
NON_BLOCKING_ONLY = ("manual", "optional")
CONTEXT_FILE = "project-context.toml"
BRIEF_FILE = "project-brief.md"
# The merge markers decide whether the bootstrap merged; the brief is not one (research D3).
MERGE_MARKERS = (CONTEXT_FILE, ".specify/memory/constitution.md", "ROADMAP.md")
# The files the bootstrap commits and the working-tree checks treat as its own.
BOOTSTRAP_FILES = MERGE_MARKERS + (BRIEF_FILE,)

# The fixed, run-independent part of a step: the catalogue table of data-model.md.
Definition = namedtuple(
    "Definition", "id blocking actor needs_decision needs_confirmation bypasses_review")


STEP_CATALOGUE = (
    Definition("prerequisites", True, "user", False, False, False),
    Definition("bootstrap_issue", True, "engine", False, True, True),
    Definition("project_context", True, "engine", True, True, True),
    Definition("project_brief", True, "user", True, False, False),
    Definition("constitution", True, "user", True, False, False),
    Definition("roadmap", True, "user", True, False, False),
    Definition("github_settings", True, "engine", False, True, True),
    Definition("board_credential", False, "user", False, False, False),
    Definition("board_workflows", False, "user_web", False, False, False),
    Definition("pull_request", True, "engine", False, True, False),
    Definition("merge", True, "user_web", False, False, False),
    Definition("first_sync", True, "engine", False, True, True),
)
_BY_ID = {entry.id: entry for entry in STEP_CATALOGUE}


@dataclass
class Step:
    id: str
    title: str
    state: str
    blocking: bool
    actor: str
    needs_decision: bool
    needs_confirmation: bool
    performable: bool
    bypasses_review: bool
    action: dict | None = None
    details: dict = field(default_factory=dict)


class StepError(ValueError):
    """`make_step` was called with an invalid step or state: a wiring bug, never a check result."""


def make_step(step_id, state, title, performable=False, action=None, details=None):
    """Build a Step from its catalogue definition, enforcing the data-model rules."""
    if step_id not in _BY_ID:
        raise StepError(f"unknown step id: {step_id}")
    if state not in STATES:
        raise StepError(f"unknown state: {state}")
    entry = _BY_ID[step_id]
    if state in NON_BLOCKING_ONLY and entry.blocking:
        raise StepError(f"state {state} is only allowed on non-blocking steps, not {step_id}")
    if performable and not entry.needs_confirmation:
        raise StepError(f"step {step_id} needs no confirmation, so it cannot be performable")
    return Step(
        id=step_id, title=title, state=state, blocking=entry.blocking, actor=entry.actor,
        needs_decision=entry.needs_decision, needs_confirmation=entry.needs_confirmation,
        performable=bool(performable),
        bypasses_review=entry.bypasses_review, action=action, details=details or {})


UNSAFE_COMMAND_NOTE = ("The command is left out: it contains characters that cannot be shown "
                       "safely, so work it out by hand after checking the names involved.")


def make_action(text, command=None, doc=None, key_command=None):
    """A step's action. A command is never escaped (an escaped one would not run as shown): one
    with an output-unsafe character is dropped and `text` says why.

    `key_command` is a command the user completes with a file path (contracts/credential-output.md);
    it is handled like `command`, and it is in the action only when there is one."""
    if command is not None and display_text.has_unsafe(command):
        text, command = f"{text} {UNSAFE_COMMAND_NOTE}", None
    if key_command is not None and display_text.has_unsafe(key_command):
        text, key_command = f"{text} {UNSAFE_COMMAND_NOTE}", None
    result = {"text": text, "command": command, "doc": doc}
    if key_command is not None:
        result["key_command"] = key_command
    return result


# The whole name must match, and every name it accepts also passes `pr_conventions`'
# ISSUE_BRANCH_PATTERN (the CI branch check): a branch name is interpolated into commands that
# are printed for the user to run, and only such a branch can carry the bootstrap pull request.
BRANCH_PATTERN = re.compile(r"([1-9][0-9]*)-chore-bootstrap(?:-[a-z0-9]+)*\Z")
BOOTSTRAP_MARKER = "<!-- spec-toolkit:bootstrap -->"
ISSUE_DOC = "docs/bootstrap.md#bootstrap-issue"


CONTEXT_DOC = "docs/bootstrap.md#project-contexttoml"
PROJECT_BRIEF_DOC = "docs/bootstrap.md#project-brief"
CONSTITUTION_DOC = "docs/bootstrap.md#constitution"
ROADMAP_DOC = "docs/bootstrap.md#roadmap"
SETTINGS_DOC = "docs/bootstrap.md#github-settings"


PR_DOC = "docs/bootstrap.md#one-bootstrap-pull-request"
CHECK_COMMAND = "python3 scripts/bootstrap.py check"


NOT_CHECKED_PREFIX = "Could not be checked: "


def not_checked_step(step_id, reason, doc, fix=None, details=None):
    """`fix` replaces the generic action, for a cause another step already knows how to fix."""
    return make_step(step_id, "not_checked", f"{NOT_CHECKED_PREFIX}{reason}",
                     action=dict(fix) if fix else
                     make_action("Fix the cause, then run the check again.", CHECK_COMMAND, doc),
                     details=details)


SYNC_DOC = "docs/bootstrap.md#how-the-syncs-behave"
