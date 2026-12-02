"""Converting Claude Code transcripts into Copilot-shaped events."""

from pathlib import Path

from . import otlp, transcript


NON_PROMPT_PREFIXES = (
    "<command-name>",
    "<command-message>",
    "<local-command-",
    "<bash-input>",
    "<bash-stdout>",
    "<bash-stderr>",
)

TASK_NOTIFICATION_PREFIX = "<task-notification>"


def find_git_root(cwd, root=None):
    """Return the nearest directory at or above cwd that contains `.git`, or None.

    A cwd inside `root` (the hook's repository) resolves to root itself, so a checkout
    nested in another git repository keeps its own name.
    """
    if not isinstance(cwd, str) or not cwd:
        return None
    path = Path(cwd).resolve()
    if root is not None and (Path(root).resolve() == path or Path(root).resolve() in path.parents):
        return str(root)
    for candidate in (path, *path.parents):
        if (candidate / ".git").exists():
            return str(candidate)
    return None


def claude_events(transcript_path, root=None):
    """Convert a Claude Code transcript into the Copilot-shaped events that turn_spans reads.

    One Claude API message is written as several lines (one per content block) that share
    message.id; they become one model call. Sub-agent (sidechain) lines are skipped; the
    `Task`/`Agent` tool call that started a sub-agent becomes subagent.started and, when the
    result carries a `toolUseResult` object, subagent.completed.
    """
    events = []
    calls = {}
    subagent_ids = set()
    session_start = None
    # Timestamp of the latest event in the turn (prompt, tool result or end of a call).
    last_ts = None
    for line in transcript.read_events(transcript_path):
        if not isinstance(line, dict) or line.get("isSidechain"):
            continue
        kind = line.get("type")
        message = line.get("message") if isinstance(line.get("message"), dict) else {}
        timestamp = line.get("timestamp")
        if kind not in ("user", "assistant") or not isinstance(timestamp, str):
            continue
        if kind == "assistant" and message.get("model") == "<synthetic>":
            # Claude Code's own messages (for example "No response requested"): no API call.
            continue
        if session_start is None:
            session_start = {
                "type": "session.start",
                "timestamp": timestamp,
                "data": {
                    "producer": "claude-code",
                    "claudeVersion": line.get("version"),
                    "context": {
                        "gitRoot": find_git_root(line.get("cwd"), root),
                        "branch": line.get("gitBranch"),
                    },
                },
            }
            events.append(session_start)
        content = message.get("content")
        if kind == "user":
            if line.get("isMeta") or line.get("isCompactSummary"):
                continue
            for block in content if isinstance(content, list) else []:
                if isinstance(block, dict) and block.get("type") == "tool_result":
                    result = block.get("content")
                    tool_result = line.get("toolUseResult")
                    if block.get("tool_use_id") in subagent_ids and isinstance(tool_result, dict):
                        completed = {
                            "toolCallId": block.get("tool_use_id"),
                            "agentName": tool_result.get("agentType"),
                            "model": tool_result.get("resolvedModel") or tool_result.get("model"),
                            # Async launches report neither; blocking results may (unconfirmed).
                            "totalTokens": tool_result.get("totalTokens"),
                            "totalToolCalls": tool_result.get("totalToolCalls")
                            if tool_result.get("totalToolCalls") is not None
                            else tool_result.get("totalToolUseCount"),
                        }
                        events.append(
                            {
                                "type": "subagent.completed",
                                "timestamp": timestamp,
                                "data": {k: v for k, v in completed.items() if v is not None},
                            }
                        )
                    events.append(
                        {
                            "type": "tool.execution_complete",
                            "timestamp": timestamp,
                            "data": {
                                "toolCallId": block.get("tool_use_id"),
                                "success": not block.get("is_error"),
                                "result": {
                                    "content": result if isinstance(result, str) else transcript.text_of(result)
                                },
                            },
                        }
                    )
            last_ts = timestamp
            prompt = transcript.text_of(content)
            origin = line.get("origin")
            has_tool_result = isinstance(content, list) and any(
                isinstance(block, dict) and block.get("type") == "tool_result" for block in content
            )
            if isinstance(origin, dict):
                is_notification = origin.get("kind") == "task-notification"
                is_prompt = origin.get("kind") == "human"
            else:
                is_notification = prompt.strip().startswith(TASK_NOTIFICATION_PREFIX)
                is_prompt = not is_notification and not prompt.strip().startswith(NON_PROMPT_PREFIXES)
            # After a background task ends Claude keeps working, but the Stop hook already
            # uploaded the earlier turn, so the notification starts a turn of its own.
            # (A notification riding on a tool_result line belongs to the running turn.)
            is_notification = is_notification and not has_tool_result
            if (is_prompt or is_notification) and prompt.strip():
                data = {"content": prompt, "interactionId": line.get("uuid")}
                if is_notification:
                    data["trigger"] = "task-notification"
                events.append(
                    {
                        "type": "user.message",
                        "id": line.get("uuid"),
                        "timestamp": timestamp,
                        "data": data,
                    }
                )
            continue
        call_id = message.get("id") or line.get("uuid")
        call = calls.get(call_id)
        if call is None:
            usage_event = {"type": "session.usage_record", "timestamp": timestamp, "data": {}}
            message_event = {
                "type": "assistant.message",
                "id": line.get("uuid"),
                "timestamp": timestamp,
                "data": {"apiCallId": call_id, "content": "", "toolRequests": []},
            }
            call = calls[call_id] = {
                # The request was sent after the previous event of the turn.
                "start": last_ts or timestamp,
                "usage": usage_event,
                "message": message_event,
                "fields": {"apiCallId": call_id},
            }
            events.extend([usage_event, message_event])
        data = call["message"]["data"]
        text = transcript.text_of(content)
        if text:
            data["content"] = (data["content"] + "\n" if data["content"] else "") + text
        for block in content if isinstance(content, list) else []:
            if isinstance(block, dict) and block.get("type") == "tool_use":
                data["toolRequests"].append({"name": block.get("name")})
                events.append(
                    {
                        "type": "tool.execution_start",
                        "timestamp": timestamp,
                        "data": {
                            "toolCallId": block.get("id"),
                            "toolName": block.get("name"),
                            "arguments": block.get("input"),
                        },
                    }
                )
                if block.get("name") in ("Task", "Agent"):
                    subagent_ids.add(block.get("id"))
                    tool_input = block.get("input") if isinstance(block.get("input"), dict) else {}
                    started = {
                        "toolCallId": block.get("id"),
                        "agentName": tool_input.get("subagent_type"),
                        "model": tool_input.get("model"),
                    }
                    events.append(
                        {
                            "type": "subagent.started",
                            "timestamp": timestamp,
                            "data": {k: v for k, v in started.items() if v is not None},
                        }
                    )
        fields = call["fields"]
        fields["model"] = message.get("model") or fields.get("model")
        fields["finishReason"] = message.get("stop_reason") or fields.get("finishReason")
        if isinstance(message.get("usage"), dict):
            # Only a line that carries usage replaces the totals; a later line without it must not reset them.
            usage = message["usage"]
            cache_read = usage.get("cache_read_input_tokens") or 0
            cache_write = usage.get("cache_creation_input_tokens") or 0
            # Copilot's inputTokens includes cached tokens, and turn_spans splits them out again.
            fields.update(
                inputTokens=(usage.get("input_tokens") or 0) + cache_read + cache_write,
                outputTokens=usage.get("output_tokens"),
                cacheReadTokens=cache_read,
                cacheWriteTokens=cache_write,
            )
        # Start-to-last-line approximates request latency: the lines of a streamed message are
        # written nearly together, so the wait for the response is the gap before the first one.
        fields["duration"] = max(otlp.to_nanos_int(timestamp) - otlp.to_nanos_int(call["start"]), 0) / 1_000_000
        call["usage"]["timestamp"] = call["message"]["timestamp"] = timestamp
        call["usage"]["data"] = {"usage": dict(fields)}
        last_ts = timestamp
    return events
