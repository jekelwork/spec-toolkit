"""Talking to the Langfuse HTTP API."""

import base64
import json
import urllib.error
import urllib.parse
import urllib.request

from .constants import LOOPBACK_LANGFUSE_HOSTS, UPLOAD_TIMEOUT_SECONDS


def basic_auth(public_key, secret_key):
    return base64.b64encode(f"{public_key}:{secret_key}".encode()).decode()


def validate_langfuse_url(url):
    """Return a problem description if `url` isn't safe to send Basic-auth credentials
    to, otherwise None.

    Only http/https schemes are accepted. Plain http:// is accepted only to a loopback
    host (localhost, 127.0.0.1, ::1 or 127.x.x.x — this matches the local Docker
    Compose stack's default http://localhost:3000, the only locally testable way to
    run this); any other host must use https://, so the keys are never sent in
    cleartext to a network-reachable host.
    """
    parsed = urllib.parse.urlsplit(url)
    if parsed.scheme not in ("http", "https"):
        return f"{url} must use http:// or https://, not {parsed.scheme or '(no scheme)'}://"
    if parsed.scheme == "http":
        host = (parsed.hostname or "").lower()
        if host not in LOOPBACK_LANGFUSE_HOSTS and not host.startswith("127."):
            return (
                f"{url} uses plain http:// to a non-local host; Basic-auth credentials "
                "would be sent in cleartext. Use https://, or http:// only to "
                "localhost/127.0.0.1."
            )
    return None


def verify_keys(base_url, public_key, secret_key):
    """Return None when Langfuse accepts the keys, otherwise a problem description."""
    request = urllib.request.Request(
        base_url.rstrip("/") + "/api/public/projects",
        headers={"Authorization": f"Basic {basic_auth(public_key, secret_key)}"},
    )
    try:
        with urllib.request.urlopen(request, timeout=10):
            return None
    except urllib.error.HTTPError as error:
        if error.code in (401, 403):
            return f"Langfuse at {base_url} rejected the keys (HTTP {error.code})."
        return f"Langfuse at {base_url} answered HTTP {error.code}."
    except (urllib.error.URLError, OSError) as error:
        return f"Langfuse is not reachable at {base_url} ({error})."


# Transcript to OpenTelemetry


def post_traces(config, payload):
    body = json.dumps(payload).encode()
    request = urllib.request.Request(
        config["base_url"].rstrip("/") + "/api/public/otel/v1/traces",
        data=body,
        method="POST",
        headers={
            "Authorization": f"Basic {basic_auth(config['public_key'], config['secret_key'])}",
            "Content-Type": "application/json",
            "x-langfuse-ingestion-version": "4",
        },
    )
    with urllib.request.urlopen(request, timeout=UPLOAD_TIMEOUT_SECONDS) as response:
        return response.status
