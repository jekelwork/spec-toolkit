"""The agent hook files that `agent_setup.py sync` writes for the autonomy hooks.

The files and their formats are in specs/021-autonomy-modes/contracts/hook-protocol.md "Files".
`.codex/hooks.json` and `.github/hooks/autonomy.json` are generated whole. In
`.claude/settings.json` only the autonomy hooks are generated: every other setting and hook there
is the repository's own. Each file holds one before-tool hook and one after-tool hook.
"""

import json
from pathlib import Path

import autonomy_hook_command

CLAUDE_SETTINGS = Path(".claude/settings.json")
CODEX_HOOKS = Path(".codex/hooks.json")
COPILOT_HOOKS = Path(".github/hooks/autonomy.json")
# Seconds. It must exceed the loader's own deadline: an agent that stops a hook lets the tool run.
HOOK_TIMEOUT_SECONDS = autonomy_hook_command.AUTONOMY_LOADER_DEADLINE_SECONDS + 5
# Every generated command holds it, so it tells an autonomy hook from any other.
AUTONOMY_HOOK_MARKER = autonomy_hook_command.AUTONOMY_DENY_PREFIX.strip()
CLAUDE_EVENT = "PreToolUse"
AFTER_TOOL_EVENT = "PostToolUse"


def matcher_group(agent, after_tool=False):
    """Returns the catch-all hook group of Claude Code or Codex, which share a format."""
    command = autonomy_hook_command.autonomy_hook_command(agent, after_tool=after_tool)
    hook = {"type": "command", "command": command, "timeout": HOOK_TIMEOUT_SECONDS}
    return {"matcher": "*", "hooks": [hook]}


def event_groups(agent):
    """Returns (event, group) for the before-tool and the after-tool hook of `agent`."""
    return [
        (CLAUDE_EVENT, matcher_group(agent)),
        (AFTER_TOOL_EVENT, matcher_group(agent, after_tool=True)),
    ]


def json_file_text(document):
    """Returns `document` as the text of a generated JSON file."""
    return json.dumps(document, indent=2, ensure_ascii=False) + "\n"


def whole_hook_files():
    """Returns {path: text} of the hook files that hold nothing but the autonomy hook."""
    copilot_hooks = {
        event: [{
            "type": "command",
            "bash": autonomy_hook_command.autonomy_hook_command("copilot", after_tool=after_tool),
            "timeoutSec": HOOK_TIMEOUT_SECONDS,
        }]
        for event, after_tool in (("preToolUse", False), ("postToolUse", True))
    }
    codex_hooks = {event: [group] for event, group in event_groups("codex")}
    return {
        CODEX_HOOKS: json_file_text({"hooks": codex_hooks}),
        COPILOT_HOOKS: json_file_text({"version": 1, "hooks": copilot_hooks}),
    }


def read_claude_settings(root):
    """Returns the parsed `.claude/settings.json` of `root`, {} when there is none.

    Raises ValueError when it is not an object whose `hooks`, if any, maps events to lists.
    """
    file = root / CLAUDE_SETTINGS
    if not file.is_file():
        return {}
    settings = json.loads(file.read_text(encoding="utf-8"))
    hooks = settings.get("hooks", {}) if isinstance(settings, dict) else None
    if not isinstance(hooks, dict) or not all(isinstance(g, list) for g in hooks.values()):
        raise ValueError("expected an object whose `hooks` maps each event to a list")
    return settings


def group_hooks(group):
    """Returns the hooks of a matcher group, [] when it has no list of them."""
    hooks = group.get("hooks") if isinstance(group, dict) else None
    return hooks if isinstance(hooks, list) else []


def is_autonomy_hook(hook):
    """True for a hook whose command is a generated autonomy hook."""
    return isinstance(hook, dict) and AUTONOMY_HOOK_MARKER in str(hook.get("command", ""))


def find_autonomy_groups(hooks):
    """Returns (event, group) for each group of the settings' `hooks` with an autonomy hook."""
    return [
        (event, group)
        for event, groups in hooks.items()
        for group in groups
        if any(map(is_autonomy_hook, group_hooks(group)))
    ]


def autonomy_settings_text(settings):
    """Returns the `.claude/settings.json` text holding only the autonomy hooks of `settings`,
    or None when it has none."""
    hooks = {}
    for event, group in find_autonomy_groups(settings.get("hooks", {})):
        autonomy = [hook for hook in group_hooks(group) if is_autonomy_hook(hook)]
        hooks.setdefault(event, []).append({**group, "hooks": autonomy})
    return json_file_text({"hooks": hooks}) if hooks else None


def without_autonomy_hooks(hooks):
    """Returns `hooks` without the autonomy hooks and without what they leave empty."""
    kept = {}
    for event, groups in hooks.items():
        remaining_groups = []
        for group in groups:
            others = [hook for hook in group_hooks(group) if not is_autonomy_hook(hook)]
            if len(others) == len(group_hooks(group)):
                remaining_groups.append(group)
            elif others:
                remaining_groups.append({**group, "hooks": others})
        if remaining_groups or not groups:
            kept[event] = remaining_groups
    return kept


def claude_settings_text(settings):
    """Returns the new `.claude/settings.json` text, or None when `settings` already holds
    exactly the generated autonomy hooks."""
    hooks = settings.get("hooks", {})
    wanted = event_groups("claude")
    found = find_autonomy_groups(hooks)
    if len(found) == len(wanted) and all(pair in found for pair in wanted):
        return None
    merged = without_autonomy_hooks(hooks)
    for event, group in wanted:
        merged[event] = [*merged.get(event, []), group]
    return json_file_text({**settings, "hooks": merged})


def holds_text(file, text):
    return file.is_file() and file.read_text(encoding="utf-8") == text


def plan_hook_files(root):
    """Returns ({path: text} of the hook files that differ, [problems that block writing])."""
    writes = {
        path: text
        for path, text in whole_hook_files().items()
        if not holds_text(root / path, text)
    }
    try:
        claude_text = claude_settings_text(read_claude_settings(root))
    except ValueError as error:
        return {}, [f"Cannot read the hooks of {CLAUDE_SETTINGS.as_posix()}: {error}"]
    if claude_text is not None:
        writes[CLAUDE_SETTINGS] = claude_text
    return writes, []


def find_hook_file_problems(root):
    """Returns a problem for each hook file that `sync` would change or cannot read."""
    writes, problems = plan_hook_files(root)
    return problems + [
        f"{path.as_posix()}: its autonomy hook differs from what sync writes; "
        "run `python3 scripts/agent_setup.py sync`"
        for path in writes
    ]


def write_hook_files(root, writes):
    """Writes the files of plan_hook_files and prints each."""
    for path, text in writes.items():
        (root / path).parent.mkdir(parents=True, exist_ok=True)
        (root / path).write_text(text, encoding="utf-8")
        print(f"wrote {path.as_posix()}")
