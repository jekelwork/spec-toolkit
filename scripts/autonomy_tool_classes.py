"""Gives one agent tool call its classes for the autonomy hooks (research R4).

Shell tools get the classes of their command text and GitHub and Git-capable MCP tools the class of
their name. A tool that edits files, by its name, is checked for the controls its input names.
Every other tool gets none.

The hook loader runs it from the default branch's Git blob (autonomy.HOOK_MODULES), so it imports
only the standard library, autonomy_call_notes, autonomy_command_classes, autonomy_control_writes,
autonomy_controls and autonomy_posting_calls.
"""

import json
import os
import re
import shlex

import autonomy_command_classes
import autonomy_control_writes
import autonomy_controls
import autonomy_posting_calls
from autonomy_call_notes import (
    CALL_NOTES,
    COMMIT_CLASS,
    KNOWN_CLASS,
    MERGE_CLASS,
    PULL_REQUEST_CLASS,
    PUSH_CLASS,
    UNCLASSIFIED_CLASS,
    note_named_control,
    note_post,
    note_risk,
)

# Their input can hold a patch or file text, which is not a command.
FILE_EDIT_TOOLS = frozenset(
    ("Edit", "Write", "MultiEdit", "NotebookEdit", "apply_patch", "create", "edit",
     "str_replace_editor", "str_replace_based_edit_tool")
)
# Any other tool, an MCP one too, whose name holds one of these can write the paths it is given.
TAKING_AWAY_NAME_PARTS = ("move", "rename", "delete", "remove")
EDITING_NAME_PARTS = (
    "write", "edit", "create", "replace", "insert", "copy", "save", "put", "append", "patch",
    *TAKING_AWAY_NAME_PARTS,
)
# A tool whose name starts with one of these only reads; an MCP tool's can also end with it.
READING_NAME_WORDS = frozenset(("get", "list", "read", "search", "find", "view", "show"))
# Input keys that hold text or a command and no path.
TEXT_INPUT_KEYS = frozenset(
    ("content", "text", "old_string", "new_string", "old_str", "new_str", "file_text",
     "new_source", "query", "pattern", "description", "code", "message", "body", "title",
     "command", "prompt", "subject", "activeForm")
)
# A larger input is not read through: the call asks.
MAX_EDITED_PATHS = 1_000
MAX_PATCH_LENGTH = 1_000_000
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
    """Returns the set of classes of one hook input `call`, already parsed from JSON.

    Also leaves in autonomy_call_notes.CALL_NOTES what a reason about this call says.
    """
    CALL_NOTES.reset()
    name = call.get("tool_name") or call.get("toolName") or ""
    tool_input = call.get("tool_input", call.get("toolArgs"))
    # A patch can be the whole input, as plain text.
    raw_input = tool_input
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
    directory = str(call.get("cwd") or project_root)
    # A server's name says nothing about what its tool does.
    tool_name = name if mcp_tool is None else mcp_tool[1]
    # A GitHub or Git server's file tools write the repository's files, which the merge rules cover.
    if mcp_tool is not None and is_git_capable_server(mcp_tool[0]):
        return classify_mcp_tool(*mcp_tool)
    edited = classify_file_edit(tool_name, tool_input, raw_input, directory, project_root)
    if mcp_tool is not None:
        return classify_mcp_tool(*mcp_tool) | edited
    if name in FILE_EDIT_TOOLS:
        return edited
    command = tool_input.get(SHELL_INPUT_KEYS.get(name, "command"))
    if command is None:
        command = tool_input.get("command")
    if isinstance(command, list) and all(isinstance(word, str) for word in command):
        command = shlex.join(command)
    if not isinstance(command, str):
        return edited
    workdir = tool_input.get("workdir") or tool_input.get("cwd")
    if isinstance(workdir, str):
        directory = os.path.join(directory, workdir)
    return edited | autonomy_command_classes.classify_shell_text(command, directory, project_root)


def classify_file_edit(name, tool_input, raw_input, directory, project_root):
    """Returns the classes of the files the tool `name` edits: only a local control has one."""
    lowered = name.lower()
    is_file_tool = name in FILE_EDIT_TOOLS
    only_reads = re.split(r"[^a-z]+", lowered)[0] in READING_NAME_WORDS
    named_like_an_edit = any(part in lowered for part in EDITING_NAME_PARTS) and not only_reads
    if not (is_file_tool or named_like_an_edit) or name in SHELL_INPUT_KEYS:
        return frozenset()
    if tool_input.get("command") == "view":
        return frozenset()
    paths, patches = input_strings(tool_input)
    if "patch" not in lowered:
        patches = []
    if is_file_tool:
        texts = (raw_input, *(tool_input.get(key) for key in ("command", "patch", "input")))
        patches += [text for text in texts if isinstance(text, str) and text not in patches]
    if len(paths) > MAX_EDITED_PATHS or sum(map(len, patches)) > MAX_PATCH_LENGTH:
        note_control_among(paths)
        return frozenset((UNCLASSIFIED_CLASS,))
    writes = autonomy_control_writes.ControlWrites(project_root)
    # Moving or deleting a whole working copy or home folder asks, as in a shell command.
    takes_away = any(part in lowered for part in TAKING_AWAY_NAME_PARTS)
    found = set()
    for path in paths:
        found |= writes.write(directory, path, "", many=takes_away)
    for text in patches:
        found |= writes.patch(directory, text)
    if UNCLASSIFIED_CLASS in found:
        note_control_among([*paths, *patches])
    return frozenset(found)


def note_control_among(texts):
    """Notes the first local control that one of the `texts` of an unreadable file edit names."""
    path = autonomy_controls.first_control_path_named("\n".join(texts))
    if path is not None:
        note_named_control(path)


def input_strings(tool_input):
    """Returns the strings of `tool_input`, however deeply nested, that can be a path, and the
    ones of several lines, which can be a patch. Text keys are left out."""
    paths, patches, pending = [], [], [tool_input]
    while pending:
        value = pending.pop()
        if isinstance(value, dict):
            pending.extend(item for key, item in value.items() if key not in TEXT_INPUT_KEYS)
        elif isinstance(value, list):
            pending.extend(value)
        elif isinstance(value, str) and "\n" in value:
            patches.append(value)
        elif isinstance(value, str) and value:
            paths.append(value)
    return paths, patches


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


def is_git_capable_server(server):
    """True when the MCP server's name says it is GitHub or works on Git repositories."""
    server_parts = set(re.split(r"[^a-z0-9]+", server.lower()))
    return any(part == "gh" or part.startswith(GIT_CAPABLE_PART_PREFIXES) for part in server_parts)


def classify_mcp_tool(server, tool):
    """Returns the classes of the MCP tool `tool` of `server`; none means no decision."""
    is_git_capable = is_git_capable_server(server)
    if is_git_capable and tool in READ_ONLY_MCP_TOOLS:
        return frozenset()
    # `createPullRequest` and `pull-request` read as `create_pull_request`.
    name = re.sub(r"([a-z0-9])([A-Z])", r"\1_\2", tool).lower().replace("-", "_")
    classes = classes_of_mcp_tool_name(tool, name, is_git_capable)
    if not is_git_capable:
        return classes
    post = autonomy_posting_calls.post_of_mcp_tool(name)
    if post is not None:
        way = f"the tool {tool} of the MCP server {server}"
        changes = name.startswith("update")
        words = autonomy_posting_calls.posting_words(post, way, changes)
        return classes | {note_post(words)}
    name_words = re.findall("[a-z]+", name)
    only_reads = READING_NAME_WORDS.intersection(name_words[:1] + name_words[-1:])
    if classes == {KNOWN_CLASS} and not only_reads:
        note_risk(
            f"uses the tool {tool} of the MCP server {server}, which can change something"
        )
    return classes


def classes_of_mcp_tool_name(tool, name, is_git_capable):
    """Returns the classes that the MCP tool `tool` has by its `name` in snake case."""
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
    return frozenset((KNOWN_CLASS,))
