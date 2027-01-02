"""Names the classes of the autonomy hooks and holds what a reason says about the one call being
classified.

The hook loader runs it from the default branch's Git blob (autonomy.HOOK_MODULES), so it uses
only the standard library.
"""

from dataclasses import dataclass, field
from typing import NamedTuple

COMMIT_CLASS = "commit"
PUSH_CLASS = "push"
PULL_REQUEST_CLASS = "pull-request"
MERGE_CLASS = "merge"
WEAKENING_CLASS = "weakening"
LOCAL_CONTROL_CLASS = "local-control"
UNCLASSIFIED_CLASS = "unclassified"
# The hooks can read the call, and it asks only because FR-013 says so.
KNOWN_CLASS = "known"
# Posts a comment or a review. It is added to a call's other classes and never replaces one.
POST_CLASS = "post"

ASK_THE_PERSON = "ask the person to make that change themselves"

# The words of the risks that more than one hook module notes.
NO_VERIFY_RISK = "skips the Git hooks (--no-verify)"
HOOKS_PATH_RISK = "uses other Git hooks (core.hooksPath)"


class ControlChange(NamedTuple):
    """One local-control change of a call: what it changes and what to do instead, in words."""

    what: str
    instead: str


@dataclass
class CallNotes:
    """What the hook's reason says about the one call being classified, which the classes leave
    out. classify_tool_call resets it, so it holds the last call's notes only."""

    control_changes: list = field(default_factory=list)
    merges_with_admin: bool = False
    names_a_control: bool = False
    # The words of the noted risks as keys: in the order noted, each once, and quick to add to.
    risks: dict = field(default_factory=dict)
    # The words of the posts, kept apart because a setting of the project can turn their ask off.
    posts: dict = field(default_factory=dict)

    def reset(self):
        self.control_changes.clear()
        self.merges_with_admin = False
        self.names_a_control = False
        self.risks.clear()
        self.posts.clear()


CALL_NOTES = CallNotes()


def note_risk(words):
    """Notes a risk of the call for the reason of an ask: a verb phrase that follows "this call",
    such as "force-pushes"."""
    CALL_NOTES.risks[words] = None


def note_post(words):
    """Returns POST_CLASS after noting the `words` of a comment or review that the call posts: a
    verb phrase like the one of note_risk."""
    CALL_NOTES.posts[words] = None
    return POST_CLASS


def note_named_control(path):
    """Notes that a call the hooks cannot read names the local control `path`; only the first."""
    if not CALL_NOTES.names_a_control:
        CALL_NOTES.names_a_control = True
        note_risk(f"cannot be read by the hook and names a local control ({path})")


def local_control(what, instead=ASK_THE_PERSON):
    """Returns LOCAL_CONTROL_CLASS after noting `what` the call changes, for the deny reason."""
    CALL_NOTES.control_changes.append(ControlChange(what, instead))
    return LOCAL_CONTROL_CLASS
