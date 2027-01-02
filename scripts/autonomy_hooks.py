"""Autonomy agent hooks: what a hook call of Claude Code, Codex or Copilot gets as its answer.

The hook loader (autonomy_hook_command in scripts/autonomy_hook_command.py) runs this file from
the default branch's Git blob, after autonomy.py, so it imports only the standard library,
autonomy and the modules listed before it in autonomy.HOOK_MODULES, starts Git only through
autonomy.run_git and never reads its own file path. The loader also holds the one deadline of a
call.
"""

import json
import os
from typing import NamedTuple

import autonomy
import autonomy_merge_gate
import autonomy_posting_calls
import autonomy_tool_classes
from autonomy_call_notes import (
    ASK_THE_PERSON,
    CALL_NOTES,
    COMMIT_CLASS,
    KNOWN_CLASS,
    LOCAL_CONTROL_CLASS,
    MERGE_CLASS,
    POST_CLASS,
    PULL_REQUEST_CLASS,
    PUSH_CLASS,
    UNCLASSIFIED_CLASS,
    WEAKENING_CLASS,
    ControlChange,
)

HOOK_AGENTS = ("claude", "codex", "copilot")
HOOK_DENY_PREFIX = "Autonomy hook could not decide: "
ASK = "ask"
DENY = "deny"
# The words a reason uses for what a call does, in the order it names them.
ACTION_VERBS = {
    COMMIT_CLASS: "commit",
    PUSH_CLASS: "push",
    PULL_REQUEST_CLASS: "open a pull request",
    MERGE_CLASS: "merge",
}
# The classes that ask by themselves below yolo; in yolo only a post does.
ASKING_CLASSES = frozenset((WEAKENING_CLASS, KNOWN_CLASS, UNCLASSIFIED_CLASS, POST_CLASS))
# The input field that marks a sub-agent's call; Codex has none.
SUB_AGENT_FIELDS = {"claude": "agent_id", "copilot": "agentId"}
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
    return decision_hook_reply(
        agent, DENY, f"{HOOK_DENY_PREFIX}{autonomy.escape_untrusted_text(problem)}"
    )


def decision_hook_reply(agent, permission, reason):
    """Returns the ASK or DENY of `agent` in its own output shape and exit code.

    Codex has no ask, so it gets this only for a deny.
    """
    decision = {"permissionDecision": permission, "permissionDecisionReason": reason}
    if agent != "copilot":
        decision = {"hookSpecificOutput": {"hookEventName": "PreToolUse", **decision}}
    output = json.dumps(decision) + "\n"
    if permission == ASK or agent in ("codex", "copilot"):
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


def read_hook_mode(commit):
    """Returns the active mode: the person's setting capped by the ceiling of `commit`.

    A missing project-context.toml or [autonomy] section counts as a decided guarded. When the
    ceiling cannot be decided, `decided` is False and the caller denies.
    """
    local = autonomy.read_local_mode(PROJECT_ROOT)
    return autonomy.work_out_active_mode(local, read_hook_ceiling(PROJECT_ROOT, commit))


def drops_asks(agent, mode):
    """True in guarded mode for Codex and the Copilot cloud agent, where an ask is a refusal, so
    the hook leaves those calls to the instructions."""
    is_cloud_agent = agent == "copilot" and os.environ.get("GITHUB_ACTIONS") == "true"
    return mode == autonomy.GUARDED_MODE and (agent == "codex" or is_cloud_agent)


def choose_decision(classes, active, is_sub_agent, asks_are_dropped):
    """Returns (ASK or DENY, the rule in words) for a call with `classes`, or None for no
    decision. A deny wins over an ask.

    In yolo only a post asks by its class and the actions through `check`, so a noted risk is what
    asks about any other call."""
    if LOCAL_CONTROL_CLASS in classes:
        noted = CALL_NOTES.control_changes or [ControlChange("a local control", ASK_THE_PERSON)]
        return DENY, f"agents may not change {noted[0].what}; {noted[0].instead}"
    if CALL_NOTES.merges_with_admin:
        return DENY, "agents never merge with --admin, which skips branch protection"
    actions = [name for name in ACTION_VERBS if name in classes]
    if actions and is_sub_agent:
        verbs = " and ".join(ACTION_VERBS[name] for name in actions)
        return DENY, f"sub-agents may not {verbs}; hand it back to the main agent"
    if asks_are_dropped:
        if MERGE_CLASS in classes:
            return DENY, "agents do not merge; the person merges"
        return None
    # `check` answers ask for every merge; only the merge check of yolo lets one through.
    asked = [
        ACTION_VERBS[name]
        for name in actions
        if autonomy.decide_answer(active, name).answer != "allowed"
    ]
    risks = list(CALL_NOTES.risks)
    if active.mode == autonomy.YOLO_MODE:
        asking_classes = classes & {POST_CLASS}
        # A post that the project does not ask about is no reason here.
        risks += CALL_NOTES.posts if asking_classes else []
        asks = bool(risks or asked)
    else:
        asking_classes = classes & ASKING_CLASSES
        risks += CALL_NOTES.posts
        asks = bool(asking_classes or asked)
    if not asks:
        return None
    return ASK, ask_rule(asking_classes, asked, risks)


def ask_rule(asking_classes, asked, risks):
    """Returns the words of an ask: the noted `risks` with the `asked` actions, else the one
    reason of the `asking_classes` or the actions."""
    if risks:
        because = f"this call {join_risks(risks)}"
        if asked:
            to_do = " and ".join(asked)
            return f"the person's approval is needed to {to_do}, and because {because}"
        return f"the person's approval is needed, because {because}"
    if WEAKENING_CLASS in asking_classes:
        return "the person's approval is needed for a command that skips or weakens a check"
    if asking_classes:
        return "the person's approval is needed for a call the hook cannot tell is safe"
    return f"the person's approval is needed to {' and '.join(asked)}"


def join_risks(risks):
    """Returns the words of the noted `risks` as one list: `a`, `a and b` or `a, b and c`."""
    *earlier, last = risks
    return f"{', '.join(earlier)} and {last}" if earlier else last


def parse_hook_call(input_text):
    """Returns the hook input as a dict; raises ValueError when it is no JSON object."""
    try:
        call = json.loads(input_text)
    except ValueError:
        call = None
    if not isinstance(call, dict):
        raise ValueError("Autonomy hook cannot read the hook input as a JSON object")
    return call


def shell_command_text(agent, call):
    """Returns the command text of a shell tool call, else None; an MCP tool is no shell."""
    name = call.get("tool_name") or call.get("toolName") or ""
    if autonomy_tool_classes.split_mcp_tool_name(agent, name) is not None:
        return None
    tool_input = call.get("tool_input", call.get("toolArgs"))
    if isinstance(tool_input, str):
        try:
            tool_input = json.loads(tool_input)
        except ValueError:
            return None
    if not isinstance(tool_input, dict):
        return None
    command = tool_input.get(autonomy_tool_classes.SHELL_INPUT_KEYS.get(name, "command"))
    return command if isinstance(command, str) else None


def needs_merge_check(classes, active, is_sub_agent):
    """True for a call that only merges, by the main agent in yolo, without --admin and without
    a noted risk."""
    return (
        classes == {MERGE_CLASS}
        and active.mode == autonomy.YOLO_MODE
        and not is_sub_agent
        and not CALL_NOTES.merges_with_admin
        and not CALL_NOTES.risks
    )


def decide_hook_call(agent, input_text, commit):
    """Decides one hook call by the classes of the tool call; only a call with a class reads the
    mode."""
    if agent not in HOOK_AGENTS:
        raise ValueError(f"Autonomy hook got an unknown agent {agent!r}")
    call = parse_hook_call(input_text)
    classes = autonomy_tool_classes.classify_tool_call(agent, call, str(PROJECT_ROOT))
    if POST_CLASS in classes and not autonomy_posting_calls.asks_before_posting(
        str(PROJECT_ROOT), commit
    ):
        classes -= {POST_CLASS}
    if not classes:
        return no_decision_hook_reply(agent)
    active = read_hook_mode(commit)
    if not active.decided:
        # The deny prefix already says that it could not decide.
        causes = [m.removeprefix("Could not decide: ") for m in active.ceiling.messages]
        return deny_hook_reply(agent, " ".join(causes))
    is_sub_agent = SUB_AGENT_FIELDS.get(agent) in call
    if needs_merge_check(classes, active, is_sub_agent):
        command = shell_command_text(agent, call)
        refusal = autonomy_merge_gate.merge_refusal(str(PROJECT_ROOT), command)
        rule = f"the person's approval is needed to merge, because {refusal}"
        decision = None if refusal is None else (ASK, rule)
    else:
        decision = choose_decision(classes, active, is_sub_agent, drops_asks(agent, active.mode))
    if decision is None:
        return no_decision_hook_reply(agent)
    permission, rule = decision
    reason = f"{active.mode} mode: {rule}"
    # Codex cannot ask, so its ask is a deny that names who can go on.
    if permission == ASK and agent == "codex":
        permission = DENY
        reason = reason.replace("the person's approval", "their approval")
        reason = f"Ask the person: {reason}, and they can run the command themselves"
    reason = autonomy.escape_untrusted_text(f"{reason} (python3 scripts/autonomy.py status).")
    return decision_hook_reply(agent, permission, reason)


def after_tool_hook(agent, input_text, commit):
    """Posts the audit comment of a finished merge (FR-025); the loader calls it for the
    after-tool event only while a merge record waits, and swallows every error."""
    call = parse_hook_call(input_text)
    command = shell_command_text(agent, call)
    tool_input = call.get("tool_input")
    # A background merge has not run yet, so its record stays for the later sweep.
    if isinstance(tool_input, dict) and tool_input.get("run_in_background") is True:
        command = None
    autonomy_merge_gate.run_audit(str(PROJECT_ROOT), command, commit, DEFAULT_BRANCH_REF)


def hook(agent, input_text, commit):
    """Answers one agent hook call with a HookReply; never raises, so any error is a deny."""
    try:
        return decide_hook_call(agent, input_text, commit)
    except BaseException as error:
        return deny_hook_reply(agent, f"{type(error).__name__}: {error}")
