"""Building the OpenTelemetry spans of one agent turn."""

import json
from decimal import Decimal

from . import agents, otlp


def turn_key(turn):
    data = turn["user"].get("data") or {}
    value = data.get("interactionId") or turn["user"].get("id")
    return value if isinstance(value, str) and value else None


def turn_spans(session_id, session_start, turn, context):
    """Build the OpenTelemetry spans for one turn: an agent root with model calls and tools."""
    capture = context["capture_content"]
    user = turn["user"]
    user_data = user.get("data") or {}
    key = turn_key(turn)
    trace_id = otlp.stable_id(32, session_id, key)
    root_id = otlp.stable_id(16, session_id, key, "root")
    start = otlp.to_nanos(user["timestamp"])
    end = otlp.to_nanos(turn["events"][-1]["timestamp"]) if turn["events"] else start

    usage_by_call = {}
    tool_starts = {}
    subagents = {}
    spans = []
    final_output = None
    models = []
    for event in turn["events"]:
        kind = event.get("type")
        data = event.get("data") or {}
        if kind == "session.usage_record":
            usage = data.get("usage") or {}
            usage_by_call[usage.get("apiCallId")] = (event, usage)
        elif kind == "assistant.message":
            usage_event, usage = usage_by_call.get(data.get("apiCallId"), (None, {}))
            model = usage.get("model") or data.get("model")
            if model and model not in models:
                models.append(model)
            if data.get("content"):
                final_output = data["content"]
            call_end = otlp.to_nanos((usage_event or event)["timestamp"])
            call_start = otlp.nanos_minus_ms(call_end, otlp.optional_ms(usage.get("duration")) or 0)
            cache_read = usage.get("cacheReadTokens") or 0
            cache_write = usage.get("cacheWriteTokens") or 0
            # Copilot's inputTokens includes cached tokens; Langfuse sums the keys for the total.
            usage_details = {
                "input": max((usage.get("inputTokens") or 0) - cache_read - cache_write, 0)
                if usage.get("inputTokens") is not None
                else None,
                "output": usage.get("outputTokens"),
                "input_cache_read": cache_read or None,
                "input_cache_creation": cache_write or None,
                "output_reasoning": usage.get("reasoningTokens"),
            }
            tool_names = [request.get("name") for request in data.get("toolRequests") or []]
            output = data.get("content") or ""
            if tool_names:
                output = (output + "\n\n" if output else "") + "Tool calls: " + ", ".join(
                    str(name) for name in tool_names
                )
            ttft = otlp.optional_ms(usage.get("timeToFirstTokenMs"))
            attributes = {
                "langfuse.observation.type": "generation",
                "langfuse.observation.model.name": model,
                "langfuse.observation.usage_details": json.dumps(
                    {k: v for k, v in usage_details.items() if isinstance(v, int)}
                ),
                "langfuse.observation.output": otlp.clip(output) if capture else None,
                "langfuse.observation.completion_start_time": (
                    otlp.from_nanos(
                        int(call_start) + int(Decimal(str(ttft)) * 1_000_000)
                    ).isoformat()
                    if ttft
                    else None
                ),
                "langfuse.observation.metadata": json.dumps(
                    {
                        "provider": (usage.get("provider") or {}).get("label"),
                        "premium_request_cost": usage.get("cost"),
                        "finish_reason": usage.get("finishReason"),
                        "reasoning_effort": usage.get("reasoningEffort"),
                    }
                ),
            }
            spans.append(
                otlp.make_span(
                    trace_id,
                    otlp.stable_id(16, session_id, key, "call", str(data.get("apiCallId") or event["id"])),
                    root_id,
                    f"chat {model or 'model'}",
                    call_start,
                    call_end,
                    attributes,
                )
            )
        elif kind == "subagent.started":
            subagents[data.get("toolCallId")] = data
        elif kind == "subagent.completed":
            subagents.setdefault(data.get("toolCallId"), {}).update(completed=data)
        elif kind == "tool.execution_start":
            tool_starts[data.get("toolCallId")] = event
        elif kind == "tool.execution_complete":
            call_id = data.get("toolCallId")
            start_event = tool_starts.get(call_id, event)
            start_data = start_event.get("data") or {}
            name = start_data.get("toolName") or "tool"
            result = (data.get("result") or {}).get("content")
            subagent = subagents.get(call_id)
            metadata = {"tool_title": start_data.get("toolTitle") if capture else None}
            if subagent:
                completed = subagent.get("completed") or {}
                metadata.update(
                    subagent=subagent.get("agentName") or completed.get("agentName"),
                    subagent_model=completed.get("model") or subagent.get("model"),
                    subagent_total_tokens=completed.get("totalTokens"),
                    subagent_tool_calls=completed.get("totalToolCalls"),
                )
            error = None if data.get("success", True) else "Tool call failed"
            attributes = {
                "langfuse.observation.type": "agent" if subagent else "tool",
                "langfuse.observation.input": otlp.clip(start_data.get("arguments")) if capture else None,
                "langfuse.observation.output": otlp.clip(result) if capture else None,
                "langfuse.observation.level": "ERROR" if error else None,
                "langfuse.observation.metadata": json.dumps(
                    {k: v for k, v in metadata.items() if v is not None}
                ),
            }
            spans.append(
                otlp.make_span(
                    trace_id,
                    otlp.stable_id(16, session_id, key, "tool", str(call_id)),
                    root_id,
                    name,
                    otlp.to_nanos(start_event["timestamp"]),
                    otlp.to_nanos(event["timestamp"]),
                    attributes,
                    error,
                )
            )

    prompt = user_data.get("content")
    agent = context.get("agent", "copilot")
    tags = [agent, context["repository"]]
    trace_metadata = {
        "repository": context["repository"],
        "branch": context.get("branch"),
        "commit": context.get("commit"),
        "client": context.get("client"),
        agents.AGENTS[agent]["version_key"]: session_start.get(agents.AGENTS[agent]["version_field"]),
        "trigger": user_data.get("trigger"),
        "models": models,
    }
    root_attributes = {
        "langfuse.observation.type": "agent",
        "langfuse.trace.name": f"{agent} turn",
        "session.id": session_id,
        "langfuse.trace.tags": tags,
        "langfuse.trace.metadata": json.dumps({k: v for k, v in trace_metadata.items() if v}),
        "langfuse.trace.input": otlp.clip(prompt) if capture else None,
        "langfuse.trace.output": otlp.clip(final_output) if capture else None,
        "langfuse.observation.input": otlp.clip(prompt) if capture else None,
        "langfuse.observation.output": otlp.clip(final_output) if capture else None,
    }
    root = otlp.make_span(trace_id, root_id, None, f"{agent} turn", start, end, root_attributes)
    return [root, *spans]
