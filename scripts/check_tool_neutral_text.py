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
YAML frontmatter is skipped: the sub-agent `tools:` lists use Claude Code names on purpose
(Copilot accepts them as aliases, Codex ignores the field).

Exit 1 when there are findings, one `path:line: message` per line; 0 when clean.
"""

import fnmatch
import re
import sys
import tomllib
from pathlib import Path

FINDING_PREFIX = "Claude Code tool name without a Codex alternative:"
FINDING_FIX = ("name each tool's own tool on the same line, for example "
               "'Edit and Write in Claude Code and Copilot, `apply_patch` in Codex'.")

TOOL_NAMES = ("Edit|Write|Read|Grep|Glob|Bash|MultiEdit|NotebookEdit|WebFetch|WebSearch"
              "|TodoWrite|AskUserQuestion|ExitPlanMode")
NAMED_AS_TOOL = re.compile(
    rf"\b(?:{TOOL_NAMES})\b`?(?:(?:,\s*|\s+and\s+|\s+or\s+)`?(?:{TOOL_NAMES})\b`?)*\s+tools?\b")
CLAUDE_ONLY_NAME = re.compile(r"\b(?:TodoWrite|AskUserQuestion|ExitPlanMode|MultiEdit|NotebookEdit)\b")
CODEX_ALTERNATIVE = re.compile(r"Codex|apply_patch")
MANIFEST = Path("scripts") / "toolkit-export.toml"


def find_claude_only_tool_names(text):
    """[(line number, message)] for each line of a file's text that names a Claude Code tool
    without a Codex alternative. YAML frontmatter at the top is skipped."""
    lines = text.splitlines()
    first = 0
    if lines and lines[0].strip() == "---":
        closing = next((i for i, line in enumerate(lines[1:], 1) if line.strip() == "---"), None)
        first = 0 if closing is None else closing + 1
    findings = []
    for index in range(first, len(lines)):
        line = lines[index]
        if CODEX_ALTERNATIVE.search(line):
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
        return any(fnmatch.fnmatchcase(relative, pattern) for pattern in patterns)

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
