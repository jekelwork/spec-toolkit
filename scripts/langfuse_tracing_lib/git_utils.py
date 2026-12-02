"""Git helpers: running git and checking that credentials are ignored."""

import subprocess

from .constants import CONFIG_FILE, TRACING_IGNORE_PROBES, TRACING_IGNORE_RULES


def git_command(root, *args):
    return subprocess.run(
        ["git", *args],
        cwd=root,
        check=False,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )


def tracing_ignore_problem(root):
    """Return a reason setup must not write credentials, or None when Git ignores them."""
    try:
        repository = git_command(root, "rev-parse", "--is-inside-work-tree")
        if repository.returncode != 0 or repository.stdout.strip() != "true":
            return "run setup from a Git worktree so .gitignore can protect the credentials"

        tracked = git_command(root, "ls-files", "--error-unmatch", "--", str(CONFIG_FILE))
        if tracked.returncode == 0:
            return f"{CONFIG_FILE} is already tracked; remove it from Git before running setup"
        if tracked.returncode != 1:
            return f"cannot check whether {CONFIG_FILE} is tracked: {tracked.stderr.strip()}"

        missing = []
        for path in TRACING_IGNORE_PROBES:
            result = git_command(root, "check-ignore", "--quiet", "--no-index", "--", str(path))
            if result.returncode == 1:
                missing.append(str(path))
            elif result.returncode != 0:
                return f"cannot verify .gitignore: {result.stderr.strip()}"
    except OSError as error:
        return f"cannot run Git to verify .gitignore: {error}"

    if missing:
        rules = "\n".join(f"  {rule}" for rule in TRACING_IGNORE_RULES)
        return f"add these entries to .gitignore before running setup:\n{rules}"
    return None
