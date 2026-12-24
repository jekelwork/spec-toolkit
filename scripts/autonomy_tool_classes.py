"""Gives one agent tool call its classes for the autonomy hooks (research R4).

Shell tools get the classes of their command text, GitHub and Git-capable MCP tools the class of
their name, and every other tool none.

The hook loader runs it from the default branch's Git blob (autonomy.HOOK_MODULES), so it imports
only the standard library and autonomy_command_classes.
"""

import json
import os
import re
import shlex

import autonomy_command_classes
from autonomy_command_classes import (
    COMMIT_CLASS,
    MERGE_CLASS,
    PULL_REQUEST_CLASS,
    PUSH_CLASS,
    UNCLASSIFIED_CLASS,
)

# Their input can hold a patch or file text, which is not a command.
FILE_EDIT_TOOLS = frozenset(
    ("Edit", "Write", "MultiEdit", "NotebookEdit", "apply_patch", "create", "edit",
     "str_replace_editor", "str_replace_based_edit_tool")
)
# Tools that send text to a running shell, and the input key that holds it.
SHELL_INPUT_KEYS = {
    "exec_command": "cmd",
    "write_stdin": "chars",
    "write_bash": "input",
    "write_powershell": "input",
}
# A server is GitHub or Git-capable when a part of its name is `gh` or starts with one of these.
GIT_CAPABLE_PART_PREFIXES = ("bitbucket", "forge", "git")
# A tool opens a pull request when its name holds one of these names and verbs, and no word that
# makes it about reading or reviewing one.
PULL_REQUEST_NAMES = ("pull_request", "pullrequest", "merge_request")
OPENING_WORDS = frozenset(("create", "new", "open"))
NOT_OPENING_WORDS = frozenset(
    ("comment", "comments", "get", "list", "read", "review", "reviews", "search")
)
READ_ONLY_MCP_TOOLS = frozenset(
    ("get_commit", "get_file_contents", "get_label", "get_latest_release", "get_me",
     "get_release_by_tag", "get_tag", "get_team_members", "get_teams", "issue_read", "get_issue",
     "list_branches", "list_commits", "list_issue_types", "list_issues", "list_pull_requests",
     "list_releases", "list_tags", "pull_request_read", "get_pull_request", "search_code",
     "search_issues", "search_pull_requests", "search_repositories", "search_users",
     "git_branch", "git_diff", "git_diff_staged", "git_diff_unstaged", "git_log", "git_show",
     "git_status")
)
COMMIT_AND_PUSH_MCP_TOOLS = frozenset(
    ("create_branch", "create_or_update_file", "delete_file", "push_files")
)


def classify_tool_call(agent, call, project_root):
    """Returns the set of classes of one hook input `call`, already parsed from JSON."""
    name = call.get("tool_name") or call.get("toolName") or ""
    tool_input = call.get("tool_input", call.get("toolArgs"))
    if isinstance(tool_input, str):
        try:
            tool_input = json.loads(tool_input)
        except ValueError:
            # A patch given as it is.
            tool_input = None
    if not isinstance(tool_input, dict):
        tool_input = {}
    # Copilot's cloud agent commits and pushes with it.
    if agent == "copilot" and name == "report_progress":
        return frozenset((COMMIT_CLASS, PUSH_CLASS))
    mcp_tool = split_mcp_tool_name(agent, name)
    if mcp_tool is not None:
        return classify_mcp_tool(*mcp_tool)
    if name in FILE_EDIT_TOOLS:
        return frozenset()
    command = tool_input.get(SHELL_INPUT_KEYS.get(name, "command"))
    if command is None:
        command = tool_input.get("command")
    if isinstance(command, list) and all(isinstance(word, str) for word in command):
        command = shlex.join(command)
    if not isinstance(command, str):
        return frozenset()
    directory = call.get("cwd") or project_root
    workdir = tool_input.get("workdir") or tool_input.get("cwd")
    if isinstance(workdir, str):
        directory = os.path.join(directory, workdir)
    return autonomy_command_classes.classify_shell_text(command, directory, project_root)


def split_mcp_tool_name(agent, name):
    """Returns (server, tool) for an MCP tool's name, else None.

    Claude Code and Codex name one `mcp__<server>__<tool>`, Copilot `<server>-<tool>`.
    """
    if name.startswith("mcp__"):
        server, _separator, tool = name.removeprefix("mcp__").partition("__")
        return server, tool
    if agent == "copilot" and "-" in name:
        server, _separator, tool = name.rpartition("-")
        return server, tool
    return None


def classify_mcp_tool(server, tool):
    """Returns the classes of the MCP tool `tool` of `server`; none means no decision."""
    server_parts = set(re.split(r"[^a-z0-9]+", server.lower()))
    is_git_capable = any(
        part == "gh" or part.startswith(GIT_CAPABLE_PART_PREFIXES) for part in server_parts
    )
    if is_git_capable and tool in READ_ONLY_MCP_TOOLS:
        return frozenset()
    # `createPullRequest` and `pull-request` read as `create_pull_request`.
    name = re.sub(r"([a-z0-9])([A-Z])", r"\1_\2", tool).lower().replace("-", "_")
    words = set(re.split(r"[^a-z]+", name))
    names_a_pull_request = any(part in name for part in PULL_REQUEST_NAMES)
    if names_a_pull_request and words & OPENING_WORDS and not words & NOT_OPENING_WORDS:
        return frozenset((PULL_REQUEST_CLASS,))
    if "merge" in name and ("pull" in name or is_git_capable):
        return frozenset((MERGE_CLASS,))
    if not is_git_capable:
        return frozenset()
    if tool in COMMIT_AND_PUSH_MCP_TOOLS or words & {"commit", "push"}:
        return frozenset((COMMIT_CLASS, PUSH_CLASS))
    return frozenset((UNCLASSIFIED_CLASS,))
