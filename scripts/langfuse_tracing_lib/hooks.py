"""Entry points for the agent hooks: upload new turns, never fail the agent."""

import json
import sys

from . import config, upload


def run_hook(root, args, stdin, agent):
    # The agent reads stdout as the hook's decision; an empty object changes nothing.
    try:
        settings = config.load_config(root)
        if not settings or not settings.get("enabled", True):
            return 0
        event = json.loads(stdin.read() or "{}")
        upload.upload_session(root, settings, event, agent)
    except Exception as error:  # noqa: BLE001 - tracing must never break the agent turn
        try:
            upload.log(root, f"error: {type(error).__name__}: {error}")
        except OSError:
            pass
    finally:
        print("{}")
    return 0


def run_copilot_hook(root, args, stdin=sys.stdin):
    return run_hook(root, args, stdin, "copilot")


def run_claude_hook(root, args, stdin=sys.stdin):
    return run_hook(root, args, stdin, "claude")
