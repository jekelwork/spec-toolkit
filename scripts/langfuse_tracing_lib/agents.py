"""Per-agent differences: how to load a session log and name the result."""

from . import claude_transcript, transcript

# The agent-specific parts; adding an agent is one entry. The key is the
# tag and trace-name prefix. `version_field` is read from session.start, `version_key` is
# the trace metadata key.
AGENTS = {
    "copilot": {
        "load": lambda transcript_path, root: transcript.read_events(transcript_path),
        "service": "github-copilot",
        "version_field": "copilotVersion",
        "version_key": "copilot_version",
    },
    "claude": {
        "load": claude_transcript.claude_events,
        "service": "claude-code",
        "version_field": "claudeVersion",
        "version_key": "claude_version",
    },
}
