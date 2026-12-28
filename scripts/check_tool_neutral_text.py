#!/usr/bin/env python3
"""Check that the exported prose names no Claude Code tool without a Codex alternative.

    python3 scripts/check_tool_neutral_text.py [ROOT]

Everything the template exports must work the same in GitHub Copilot, Codex and Claude Code
(docs/coding-agents.md). The files read are `AGENTS.md`, `README.md`, `agent-definitions/*.md`,
`.agents/skills/**/*.md` and the `docs/*.md` files that `scripts/toolkit-export.toml` includes
(all of `docs/*.md` when that manifest is absent, as in an exported project).

A line is a finding when it names a Claude Code tool as a tool ("the Edit tool", "the Edit and
Write tools"), or names a tool only Claude Code has (`TodoWrite`, `AskUserQuestion`,
`ExitPlanMode`, `MultiEdit`, `NotebookEdit`), and does not also name Codex or `apply_patch`.
In YAML frontmatter only the `tools:` key is skipped: the sub-agent `tools:` lists use Claude
Code names on purpose (Copilot accepts them as aliases, Codex ignores the field); a `description:`
is checked. Manifest globs are matched with `path_globs`, as the export does.

Exit 1 when there are findings, one `path:line: message` per line; 0 when clean.
"""

import re
import sys
import tomllib
from pathlib import Path

import path_globs

FINDING_PREFIX = "Claude Code tool name without a Codex alternative:"
FINDING_FIX = ("name each tool's own tool on the same line, for example "
               "'Edit and Write in Claude Code, `apply_patch` in Codex'.")

TOOL_NAMES = ("Edit|Write|Read|Grep|Glob|Bash|MultiEdit|NotebookEdit|WebFetch|WebSearch"
              "|TodoWrite|AskUserQuestion|ExitPlanMode")
NAMED_AS_TOOL = re.compile(
    rf"\b(?:{TOOL_NAMES})\b`?(?:(?:,\s*|\s+and\s+|\s+or\s+)`?(?:{TOOL_NAMES})\b`?)*\s+tools?\b")
CLAUDE_ONLY_NAME = re.compile(r"\b(?:TodoWrite|AskUserQuestion|ExitPlanMode|MultiEdit|NotebookEdit)\b")
CODEX_ALTERNATIVE = re.compile(r"\bCodex\b|apply_patch")
MANIFEST = Path("scripts") / "toolkit-export.toml"


def tools_key_lines(lines):
    """Indexes of the frontmatter lines that belong to the `tools:` key: the key line and any
    indented or `- ` list lines after it. Empty when the file has no closed frontmatter."""
    if not lines or lines[0].strip() != "---":
        return set()
    closing = next((i for i, line in enumerate(lines[1:], 1) if line.strip() == "---"), None)
    if closing is None:
        return set()
    skipped = set()
    in_tools = False
    for index in range(1, closing):
        line = lines[index]
        if line.startswith("tools:"):
            in_tools = True
        elif not (in_tools and (line.startswith((" ", "\t", "- ")))):
            in_tools = False
        if in_tools:
            skipped.add(index)
    return skipped


def find_claude_only_tool_names(text):
    """[(line number, message)] for each line of a file's text that names a Claude Code tool
    without a Codex alternative. In YAML frontmatter at the top only the `tools:` key (and a
    list under it) is skipped."""
    lines = text.splitlines()
    skipped = tools_key_lines(lines)
    findings = []
    for index, line in enumerate(lines):
        if index in skipped or CODEX_ALTERNATIVE.search(line):
            continue
        if NAMED_AS_TOOL.search(line) or CLAUDE_ONLY_NAME.search(line):
            findings.append((index + 1, f"{FINDING_PREFIX} {FINDING_FIX}"))
    return findings


def exported_doc_files(root):
    """The `docs/*.md` files the export manifest includes and does not exclude; every `docs/*.md`
    when there is no manifest."""
    docs = sorted((root / "docs").glob("*.md"))
    manifest = root / MANIFEST
    if not manifest.is_file():
        return docs
    data = tomllib.loads(manifest.read_text(encoding="utf-8"))

    def listed(path, patterns):
        relative = path.relative_to(root).as_posix()
        return any(path_globs.glob_matches_path(pattern, relative) for pattern in patterns)

    return [path for path in docs
            if listed(path, data.get("include", [])) and not listed(path, data.get("exclude", []))]


def exported_prose_files(root):
    """The exported Markdown files this check reads, as paths below `root`."""
    files = [root / name for name in ("AGENTS.md", "README.md") if (root / name).is_file()]
    files += sorted((root / "agent-definitions").glob("*.md"))
    files += sorted((root / ".agents" / "skills").glob("**/*.md"))
    files += exported_doc_files(root)
    return files


def main(argv=None):
    args = sys.argv[1:] if argv is None else argv
    root = Path(args[0]) if args else Path(__file__).resolve().parent.parent
    found = False
    for path in exported_prose_files(root):
        for number, message in find_claude_only_tool_names(path.read_text(encoding="utf-8")):
            print(f"{path.relative_to(root).as_posix()}:{number}: {message}")
            found = True
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main())
