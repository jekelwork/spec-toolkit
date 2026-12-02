#!/usr/bin/env python3
"""Trace coding-agent sessions in this repository to Langfuse.

GitHub Copilot (VS Code Copilot session target and Copilot CLI) and Claude Code are
supported. The repository hooks .github/hooks/langfuse.json (Copilot) and
.claude/settings.json (Claude Code) run `copilot-hook` or `claude-hook` after every agent
turn. The hook reads the session log that the agent passes it and uploads the new
turns to Langfuse as OpenTelemetry traces. The hook exists only in this
repository, so agent use elsewhere is not traced, and it does nothing until a developer
has run `setup`.

Developer commands:
  setup   Ask for the Langfuse project keys, check them, and store them in
          .langfuse.env in this repository (git-ignored and mode 600). An API key
          created with the "Ingestion" permission preset (Traces: create, Scores:
          save, Media: create, Project: read) is all this tool needs; Full access
          is not required.
  status  Show whether tracing is set up, whether Langfuse accepts the keys, and the
          last upload.
  remove  Delete the stored keys, upload state and log. Tracing stops immediately.
  install Copy this script, its repository hooks, and the .gitignore/
          .claude/settings.json rules into another (target) repository, then run
          setup there. Run from this repository, pointed at the target.

Called by the repository hook:
  copilot-hook  Read the agentStop event on stdin and upload new turns. Never fails the
                agent turn: problems go to .langfuse/hook.log in this repository.
  claude-hook   The same for Claude Code's Stop event (agent-specific parts: AGENTS).
"""

import sys
from pathlib import Path

from langfuse_tracing_lib import cli, config

ROOT = Path(__file__).resolve().parents[1]


def main(argv=None, root=ROOT):
    handlers = dict(cli.HANDLERS)
    extend = None
    try:
        from langfuse_tracing_installer import cli as installer_cli
    except ImportError:
        # A target repository gets no installer package, so `install` is not offered there.
        pass
    else:
        extend = installer_cli.add_install_subcommand
        handlers.update(installer_cli.HANDLERS)
    args = cli.build_parser(extend=extend, description=__doc__).parse_args(argv)
    try:
        return handlers[args.command](root, args)
    except ValueError as error:
        print(f"error: cannot parse {config.config_path(root)}: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
