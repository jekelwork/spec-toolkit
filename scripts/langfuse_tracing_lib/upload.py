"""Uploading new turns of a session and keeping the log and upload state."""

import contextlib
import json
import os
import tempfile
import time
from pathlib import Path

from . import agents, langfuse_client, otlp, spans, transcript
from .constants import LOG_FILE, LOG_MAX_BYTES, SESSION_ID_PATTERN, STATE_DIR


def log(root, message):
    path = root / LOG_FILE
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.is_file() and path.stat().st_size > LOG_MAX_BYTES:
        path.write_text("", encoding="utf-8")
    stamp = time.strftime("%Y-%m-%d %H:%M:%S")
    with path.open("a", encoding="utf-8") as handle:
        handle.write(f"{stamp} {message}\n")


def load_state(root, session_id):
    path = root / STATE_DIR / f"{session_id}.json"
    if not path.is_file():
        return set()
    return set(json.loads(path.read_text(encoding="utf-8")).get("uploaded", []))


def save_state(root, session_id, uploaded):
    path = root / STATE_DIR / f"{session_id}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    content = json.dumps({"uploaded": sorted(uploaded)}) + "\n"
    # Write a temp file in the same directory, then rename over the state file, so a crash
    # or hook timeout never leaves a half-written state file (which would resend turns).
    handle, temp_name = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.", suffix=".tmp")
    try:
        with os.fdopen(handle, "w", encoding="utf-8") as temp:
            temp.write(content)
        os.replace(temp_name, path)
    except BaseException:
        # Keep the previous state file; remove the temp file and let the caller see the error.
        with contextlib.suppress(FileNotFoundError):
            os.unlink(temp_name)
        raise


def upload_session(root, config, event, agent="copilot"):
    """Upload the turns of the session that are not uploaded yet. Return how many were sent.

    Logs a summary line (sent and skipped counts) so `status` can show it as the last run.
    """
    session_id = event.get("sessionId") or event.get("session_id")
    transcript_path = event.get("transcriptPath") or event.get("transcript_path")
    if session_id is not None and not (
        isinstance(session_id, str) and SESSION_ID_PATTERN.fullmatch(session_id)
    ):
        # Never use an unvalidated id in a file path; do not echo it into the log either.
        log(root, f"skipped: invalid session id in hook input (keys: {sorted(event)})")
        return 0
    if not session_id or not transcript_path or not Path(transcript_path).is_file():
        log(root, f"skipped: no transcript in hook input (keys: {sorted(event)})")
        return 0
    events = agents.AGENTS[agent]["load"](transcript_path, root)
    session_start, turns = transcript.group_turns(events)
    uploaded = load_state(root, session_id)
    git = session_start.get("context") if isinstance(session_start.get("context"), dict) else {}
    context = {
        "capture_content": bool(config.get("capture_content", False)),
        "repository": Path(git.get("gitRoot") or root).name,
        "branch": git.get("branch"),
        "commit": git.get("headCommit"),
        "client": session_start.get("producer"),
        "agent": agent,
    }
    sent = 0
    skipped = 0

    def summary():
        return f"uploaded {sent} turn(s), skipped {skipped} malformed turn(s) of session {session_id}"

    for turn in turns:
        key = spans.turn_key(turn)
        if key is None:
            # No id to remember it by, so it cannot be tracked in state; skip it each run.
            log(root, "error: skipped malformed turn without interactionId or id")
            skipped += 1
            continue
        # agentStop fires after a turn ends, so each turn is uploaded once, complete.
        # Langfuse appends re-sent spans instead of replacing them.
        if key in uploaded:
            continue
        try:
            payload = otlp.otlp_payload(
                spans.turn_spans(session_id, session_start, turn, context),
                agents.AGENTS[agent]["service"],
            )
        except Exception as error:  # noqa: BLE001 - one malformed turn must not block later turns
            log(root, f"error: skipped malformed turn {key}: {type(error).__name__}: {error}")
            # Marked processed so the same broken turn is not retried and logged every run.
            uploaded.add(key)
            save_state(root, session_id, uploaded)
            skipped += 1
            continue
        try:
            langfuse_client.post_traces(config, payload)
        except Exception:
            log(root, f"upload failed at turn {key}; before the failure: {summary()}")
            raise
        # Persist per turn so a later failure or hook timeout does not resend this one.
        uploaded.add(key)
        try:
            save_state(root, session_id, uploaded)
        except Exception as error:
            # Remote and local state cannot be updated atomically; say which half happened.
            log(
                root,
                f"error: upload succeeded for turn {key} but local progress could not be "
                f"saved ({type(error).__name__}: {error}); the turn may be uploaded again "
                "(duplicate) on retry",
            )
            raise
        sent += 1
    log(root, summary())
    return sent
