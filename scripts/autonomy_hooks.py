"""Autonomy agent hooks: what a hook call of Claude Code, Codex or Copilot gets as its answer.

The hook loader (autonomy_hook_command in scripts/autonomy_hook_command.py) runs this file from
the default branch's Git blob, after autonomy.py, so it imports only the standard library,
autonomy and the modules listed before it in autonomy.HOOK_MODULES, starts Git only through
autonomy.run_git and never reads its own file path. The loader also holds the one deadline of a
call.
"""

import json
from typing import NamedTuple

import autonomy

HOOK_AGENTS = ("claude", "codex", "copilot")
HOOK_DENY_PREFIX = "Autonomy hook could not decide: "
# The hook loader sets both before it calls hook(): the project root it confirmed, so no code here
# works it out again, and the full ref of the default branch, for reasons to name.
PROJECT_ROOT = None
DEFAULT_BRANCH_REF = None


class HookReply(NamedTuple):
    """What a hook process writes and exits with; the loader unpacks it in this order."""

    stdout: str
    stderr: str
    exit_code: int


def deny_hook_reply(agent, problem):
    """Returns the deny of `agent` for a call the hook could not decide.

    Claude Code gets exit code 2 and the reason on standard error too; Codex and Copilot get exit
    code 0 with the deny JSON. An unknown agent gets the Claude Code form, which blocks everywhere.
    """
    reason = f"{HOOK_DENY_PREFIX}{autonomy.escape_untrusted_text(problem)}"
    decision = {"permissionDecision": "deny", "permissionDecisionReason": reason}
    if agent != "copilot":
        decision = {"hookSpecificOutput": {"hookEventName": "PreToolUse", **decision}}
    output = json.dumps(decision) + "\n"
    if agent in ("codex", "copilot"):
        return HookReply(output, "", 0)
    return HookReply(output, reason + "\n", 2)


def no_decision_hook_reply(agent):
    """Returns the answer that leaves the call to the agent's own permission rules."""
    return HookReply("{}\n" if agent == "codex" else "", "", 0)


def read_hook_ceiling(repository, commit, home_dir=None, system_config_file=None):
    """Reads the repository ceiling from `commit`, the one the loader runs this code from.

    The self-check is off, because code run from a Git blob has no file to compare. That is
    deliberately no command-line option or environment variable, so an agent cannot switch it
    off. Test seams (production passes none): `home_dir` and `system_config_file`.
    """
    return autonomy.read_ceiling(
        repository,
        home_dir,
        system_config_file,
        compare_own_copy=False,
        commit=commit,
        commit_ref=DEFAULT_BRANCH_REF,
    )


def decide_hook_call(agent, input_text, commit):
    """Decides one hook call. No call is classified yet, so a readable one gets no decision.

    A decision that needs the ceiling reads it with read_hook_ceiling and `commit`.
    """
    if agent not in HOOK_AGENTS:
        raise ValueError(f"Autonomy hook got an unknown agent {agent!r}")
    try:
        call = json.loads(input_text)
    except ValueError:
        call = None
    if not isinstance(call, dict):
        raise ValueError("Autonomy hook cannot read the hook input as a JSON object")
    return no_decision_hook_reply(agent)


def hook(agent, input_text, commit):
    """Answers one agent hook call with a HookReply; never raises, so any error is a deny."""
    try:
        return decide_hook_call(agent, input_text, commit)
    except BaseException as error:
        return deny_hook_reply(agent, f"{type(error).__name__}: {error}")
