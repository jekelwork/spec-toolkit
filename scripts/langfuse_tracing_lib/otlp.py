"""Building OpenTelemetry (OTLP) spans and payloads."""

import hashlib
import json
import math
from datetime import datetime, timedelta, timezone

from .constants import MAX_TEXT_CHARS, MAX_TIMING_MS, SCOPE_NAME


def stable_id(length, *parts):
    """Derive a deterministic hex id (the first `length` characters of a SHA-256 of the parts).

    The same turn always gets the same ids, so a retried upload is recognisable in Langfuse.
    """
    return hashlib.sha256(":".join(parts).encode()).hexdigest()[:length]


EPOCH = datetime(1970, 1, 1, tzinfo=timezone.utc)


def to_nanos(timestamp):
    # Integer arithmetic: float seconds * 1e9 loses microsecond precision.
    delta = datetime.fromisoformat(timestamp.replace("Z", "+00:00")) - EPOCH
    seconds = delta.days * 86_400 + delta.seconds
    return str(seconds * 1_000_000_000 + delta.microseconds * 1_000)


def to_nanos_int(timestamp):
    return int(to_nanos(timestamp))


def from_nanos(nanos):
    # Exact integer arithmetic; datetime keeps microseconds, so sub-microsecond digits drop.
    seconds, remainder = divmod(int(nanos), 1_000_000_000)
    return EPOCH + timedelta(seconds=seconds, microseconds=remainder // 1_000)


def optional_ms(value):
    """Return a plausible finite timing in milliseconds, or None."""
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        return None
    if not 0 <= value <= MAX_TIMING_MS:
        return None
    return value


def nanos_minus_ms(nanos, milliseconds):
    return str(int(nanos) - round(milliseconds * 1_000_000))


def clip(text):
    if text is None:
        return None
    if not isinstance(text, str):
        text = json.dumps(text, ensure_ascii=False)
    if len(text) > MAX_TEXT_CHARS:
        return text[:MAX_TEXT_CHARS] + f"\n… [truncated {len(text) - MAX_TEXT_CHARS} characters]"
    return text


def attribute(key, value):
    if isinstance(value, bool):
        return {"key": key, "value": {"boolValue": value}}
    if isinstance(value, int):
        return {"key": key, "value": {"intValue": str(value)}}
    if isinstance(value, (list, tuple)):
        return {
            "key": key,
            "value": {"arrayValue": {"values": [{"stringValue": str(item)} for item in value]}},
        }
    return {"key": key, "value": {"stringValue": str(value)}}


def make_span(trace_id, span_id, parent_id, name, start, end, attributes, error=None):
    span = {
        "traceId": trace_id,
        "spanId": span_id,
        "name": name,
        "kind": 1,
        "startTimeUnixNano": start,
        "endTimeUnixNano": max(start, end, key=int),
        "attributes": [attribute(k, v) for k, v in attributes.items() if v is not None],
        "status": {"code": 2, "message": error} if error else {"code": 1},
    }
    if parent_id:
        span["parentSpanId"] = parent_id
    return span


def otlp_payload(spans, service="github-copilot"):
    return {
        "resourceSpans": [
            {
                "resource": {"attributes": [attribute("service.name", service)]},
                "scopeSpans": [{"scope": {"name": SCOPE_NAME, "version": "1"}, "spans": spans}],
            }
        ]
    }
