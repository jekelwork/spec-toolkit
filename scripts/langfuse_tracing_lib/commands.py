"""The developer commands: setup, status and remove."""

import getpass
import sys

from . import config, git_utils, langfuse_client
from .constants import (
    CLAUDE_HOOK_FILE,
    CONFIG_FILE,
    DEFAULT_LANGFUSE_URL,
    HOOK_FILE,
    LOG_FILE,
    RUNTIME_DIR,
    STATE_DIR,
)


def run_setup(root, args, prompt=input, secret_prompt=getpass.getpass):
    problem = git_utils.tracing_ignore_problem(root)
    if problem:
        print(f"error: {problem}", file=sys.stderr)
        return 1
    existing = config.load_config(root)
    url = args.langfuse_url or DEFAULT_LANGFUSE_URL
    if existing and not args.replace:
        answer = prompt(
            f"Tracing is already set up for {existing['base_url']}. Replace the keys? [y/N] "
        )
        if answer.strip().lower() not in ("y", "yes"):
            if args.capture_content is not None:
                # Without a flag the stored choice stays.
                existing["capture_content"] = args.capture_content
            if args.langfuse_url and args.langfuse_url.rstrip("/") != existing["base_url"]:
                # An explicit, *different* URL wins and is validated (no secret is
                # sent here, but the URL is stored for later `status`/upload calls);
                # an unchanged value — including one `install` defaulted from this
                # same stored config — is left untouched and not re-validated, so a
                # URL already in place before this check existed keeps working.
                problem = langfuse_client.validate_langfuse_url(args.langfuse_url)
                if problem:
                    print(f"error: {problem}", file=sys.stderr)
                    return 1
                existing["base_url"] = args.langfuse_url.rstrip("/")
            config.write_config(root, existing)
            print("Kept the existing keys.")
            return 0

    # A new secret is about to be sent to `url` (verify_keys) and/or stored for future
    # uploads, regardless of whether `url` is new, explicit, or simply carried over
    # from a stored config being replaced — so it's always validated and shown here,
    # before the secret is requested, so the user sees exactly where it's going.
    problem = langfuse_client.validate_langfuse_url(url)
    if problem:
        print(f"error: {problem}", file=sys.stderr)
        return 1
    print(f"Using Langfuse at {url}.")
    print(
        "Create the key with the \"Ingestion\" permission preset, not Full access: it grants "
        "exactly what this tool needs (Traces: create, Scores: save, Media: create, "
        "Project: read)."
    )
    public_key = prompt("Langfuse public key (pk-lf-...): ").strip()
    secret_key = secret_prompt("Langfuse secret key (sk-lf-...): ").strip()
    if not public_key.startswith("pk-lf-") or not secret_key.startswith("sk-lf-"):
        print("error: keys must start with pk-lf- and sk-lf-.", file=sys.stderr)
        return 1
    if not args.skip_verify:
        problem = langfuse_client.verify_keys(url, public_key, secret_key)
        if problem:
            print(f"error: {problem}", file=sys.stderr)
            return 1
    path = config.write_config(
        root,
        {
            "public_key": public_key,
            "secret_key": secret_key,
            "base_url": url.rstrip("/"),
            "capture_content": bool(args.capture_content),
            "enabled": True,
        },
    )
    print(f"Saved the keys to {path.relative_to(root)} (git-ignored and readable only by you).")
    print(
        "Done. Copilot and Claude Code sessions in this repository are traced from the next agent turn; "
        "no restart is needed."
    )
    print(f"Traces appear in Langfuse at {url}.")
    return 0


def run_status(root, args):
    settings = config.load_config(root)
    hook_ok = True
    for hook_file in (HOOK_FILE, CLAUDE_HOOK_FILE):
        present = (root / hook_file).is_file()
        hook_ok = hook_ok and present
        print(f"{'ok' if present else 'MISSING':<7}  repository hook {hook_file}")
    if not settings:
        print(f"{'MISSING':<7}  keys: run `python3 scripts/langfuse_tracing.py setup`")
        return 1
    problem = langfuse_client.verify_keys(settings["base_url"], settings["public_key"], settings["secret_key"])
    print(f"{'ok' if not problem else 'FAILED':<7}  Langfuse at {settings['base_url']}"
          + (f": {problem}" if problem else " accepts the keys"))
    print(f"content capture: {'on' if settings.get('capture_content', False) else 'off'}")
    log_path = root / LOG_FILE
    if log_path.is_file():
        lines = log_path.read_text(encoding="utf-8").splitlines()
        if lines:
            print(f"last hook run: {lines[-1]}")
    else:
        print("last hook run: none yet (send Copilot or Claude Code a prompt in this repository)")
    return 0 if hook_ok and not problem else 1


def run_remove(root, args):
    runtime = root / RUNTIME_DIR
    state = root / STATE_DIR
    if runtime.is_symlink() or state.is_symlink():
        print("error: refusing to remove tracing files through a symlink", file=sys.stderr)
        return 1

    removed = False
    for path in (root / CONFIG_FILE, root / LOG_FILE):
        if path.is_file():
            path.unlink()
            removed = True
    leftovers = []
    if state.is_dir():
        # Delete JSON state and leftover atomic-save temp files; preserve other entries.
        for file in (*state.glob("*.json"), *state.glob(".*.json.*.tmp")):
            if file.is_file():
                file.unlink()
        leftovers = sorted(state.iterdir())
        if not leftovers:
            state.rmdir()
        removed = True
    if runtime.is_dir() and not any(runtime.iterdir()):
        runtime.rmdir()
    print("Removed the keys; tracing is off." if removed else "Nothing to remove.")
    if leftovers:
        print(f"Left {len(leftovers)} other item(s) in {state} untouched; delete them yourself if unwanted:")
        for item in leftovers:
            print(f"  {item.name}")
    return 0
