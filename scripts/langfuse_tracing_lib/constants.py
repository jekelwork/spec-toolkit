"""Paths and limits shared across the tracing modules."""

import re
from pathlib import Path

CONFIG_FILE = Path(".langfuse.env")
RUNTIME_DIR = Path(".langfuse")
STATE_DIR = RUNTIME_DIR / "state"
LOG_FILE = RUNTIME_DIR / "hook.log"
TRACING_IGNORE_RULES = (
    "/.langfuse.env",
    "/.langfuse.env.*.tmp",
    "/.langfuse/",
)
TRACING_IGNORE_PROBES = (
    CONFIG_FILE,
    Path(".langfuse.env.probe.tmp"),
    STATE_DIR / "probe.json",
)
HOOK_FILE = Path(".github/hooks/langfuse.json")
CLAUDE_HOOK_FILE = Path(".claude/settings.json")
DEFAULT_LANGFUSE_URL = "http://localhost:3000"
# Plain HTTP is only safe to these loopback hosts (matching the local Docker Compose
# stack's default DEFAULT_LANGFUSE_URL); any other host must use HTTPS so Basic-auth
# credentials are never sent in cleartext over the network.
LOOPBACK_LANGFUSE_HOSTS = ("localhost", "127.0.0.1", "::1")
SCOPE_NAME = "langfuse-agent-tracing-hook"
# Langfuse keeps fields up to about 2 MB; tool output beyond this is rarely useful.
MAX_TEXT_CHARS = 100_000
LOG_MAX_BYTES = 1_000_000
UPLOAD_TIMEOUT_SECONDS = 15
MAX_TIMING_MS = 86_400_000
# Agent session ids are UUIDs; the id becomes a state file name, so allow only safe characters.
SESSION_ID_PATTERN = re.compile(r"[A-Za-z0-9_-]{1,128}")
