"""Reading agent session logs and grouping them into turns."""

import json


def read_events(transcript_path):
    events = []
    with open(transcript_path, encoding="utf-8") as transcript:
        for line in transcript:
            line = line.strip()
            if not line:
                continue
            try:
                events.append(json.loads(line))
            except json.JSONDecodeError:
                # The last line can be half-written while the agent is still appending.
                continue
    return events


def group_turns(events):
    """Split the session log into turns, one per user prompt, in order."""
    turns = []
    current = None
    session_start = {}
    for event in events:
        kind = event.get("type")
        data = event.get("data") or {}
        if kind == "session.start":
            session_start = data
        if kind == "user.message":
            current = {"user": event, "events": []}
            turns.append(current)
        elif current is not None:
            current["events"].append(event)
    return session_start, turns


def text_of(content):
    """Join the text blocks of a Claude message content (a string or a list of blocks)."""
    if isinstance(content, str):
        return content
    if not isinstance(content, list):
        return ""
    return "\n".join(
        block.get("text", "")
        for block in content
        if isinstance(block, dict) and block.get("type") == "text"
    )
