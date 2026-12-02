"""The argparse parser and command table for the tracing script."""

import argparse

from . import commands, hooks
from .cli_flags import add_capture_content_flag
from .constants import DEFAULT_LANGFUSE_URL

HANDLERS = {
    "setup": commands.run_setup,
    "status": commands.run_status,
    "remove": commands.run_remove,
    "copilot-hook": hooks.run_copilot_hook,
    "claude-hook": hooks.run_claude_hook,
}


def build_parser(extend=None, description=None):
    """Build the parser; `extend(subparsers)` lets a caller add more subcommands."""
    parser = argparse.ArgumentParser(
        description=description, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    subparsers = parser.add_subparsers(dest="command", required=True)
    setup = subparsers.add_parser("setup", help="Store your Langfuse keys")
    setup.add_argument(
        "--langfuse-url",
        default=None,
        help=f"Langfuse base URL (default {DEFAULT_LANGFUSE_URL}; when keys are kept, "
        "the stored URL is kept unless you pass this). Must be https://, or http:// "
        "only to localhost/127.0.0.1",
    )
    add_capture_content_flag(setup)
    setup.add_argument("--skip-verify", action="store_true", help="Do not check the keys")
    setup.add_argument("--replace", action="store_true", help="Replace keys without asking")
    subparsers.add_parser("status", help="Show whether tracing works")
    subparsers.add_parser("remove", help="Delete the stored keys and state")
    subparsers.add_parser("copilot-hook", help="Called by .github/hooks/langfuse.json")
    subparsers.add_parser("claude-hook", help="Called by .claude/settings.json")
    if extend is not None:
        extend(subparsers)
    return parser
