"""Reading, validating and writing .langfuse.env."""

import contextlib
import os
import tempfile

from .constants import CONFIG_FILE, DEFAULT_LANGFUSE_URL


def config_path(root):
    return root / CONFIG_FILE


def env_bool(value, name):
    normalized = value.strip().lower()
    if normalized in ("1", "true", "yes", "on"):
        return True
    if normalized in ("0", "false", "no", "off"):
        return False
    raise ValueError(f"{name} must be true or false")


def load_config(root):
    path = config_path(root)
    if not path.is_file():
        return None
    values = {}
    for number, raw_line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        if "=" not in line:
            raise ValueError(f"{path}:{number}: expected NAME=value")
        name, value = line.split("=", 1)
        name = name.strip()
        if not name:
            raise ValueError(f"{path}:{number}: missing variable name")
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in ("'", '"'):
            value = value[1:-1]
        values[name] = value
    public_key = values.get("LANGFUSE_PUBLIC_KEY")
    secret_key = values.get("LANGFUSE_SECRET_KEY")
    if not public_key or not secret_key:
        return None
    return {
        "public_key": public_key,
        "secret_key": secret_key,
        "base_url": values.get("LANGFUSE_BASE_URL", DEFAULT_LANGFUSE_URL).rstrip("/"),
        "capture_content": env_bool(
            values.get("LANGFUSE_CAPTURE_CONTENT", "false"), "LANGFUSE_CAPTURE_CONTENT"
        ),
        "enabled": env_bool(
            values.get("LANGFUSE_TRACING_ENABLED", "true"), "LANGFUSE_TRACING_ENABLED"
        ),
    }


def write_config(root, config):
    path = config_path(root)
    values = {
        "LANGFUSE_PUBLIC_KEY": config["public_key"],
        "LANGFUSE_SECRET_KEY": config["secret_key"],
        "LANGFUSE_BASE_URL": config.get("base_url", DEFAULT_LANGFUSE_URL).rstrip("/"),
        "LANGFUSE_CAPTURE_CONTENT": str(bool(config.get("capture_content", False))).lower(),
        "LANGFUSE_TRACING_ENABLED": str(bool(config.get("enabled", True))).lower(),
    }
    if any("\n" in value or "\r" in value for value in values.values()):
        raise ValueError("Langfuse configuration values must not contain line breaks")
    content = (
        "# Langfuse tracing credentials for this repository. Do not commit this file.\n"
        + "\n".join(f"{name}={value}" for name, value in values.items())
        + "\n"
    )
    handle, temp_name = tempfile.mkstemp(dir=path.parent, prefix=f"{path.name}.", suffix=".tmp")
    try:
        os.fchmod(handle, 0o600)
        with os.fdopen(handle, "w", encoding="utf-8") as temp:
            temp.write(content)
        os.replace(temp_name, path)
        path.chmod(0o600)
    except BaseException:
        with contextlib.suppress(FileNotFoundError):
            os.unlink(temp_name)
        raise
    return path
