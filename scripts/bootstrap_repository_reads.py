"""What the bootstrap steps read about the repository: the default branch, the project context, the
working tree and the output of the toolkit's own scripts.

Every `gh` and `git` call goes through `gh_git`. Nothing here ever runs `git fetch` (research D2).
"""

from dataclasses import dataclass
import json
import shlex
import subprocess
from types import SimpleNamespace
from urllib.parse import quote

import bootstrap_check
from bootstrap_steps import BOOTSTRAP_FILES, CONTEXT_FILE, MERGE_MARKERS
import gh_git
import project_context

RAW_ACCEPT = "Accept: application/vnd.github.raw"


@dataclass
class RepositoryContext:
    """What was read about the default branch for the bootstrap steps."""

    default_branch: str | None
    bootstrap_merged: bool | None
    default_tip: str | None
    context_text: str | None = None  # the default branch's project-context.toml, read once
    error: str | None = None  # first line of the read error that made a field null


def run_python_script(argv, cwd, check=False):
    """Runs a `python3` toolkit script and returns `returncode`, `stdout` and `stderr`, with
    tokens masked as `gh_git` does; with `check`, a non-zero exit raises `gh_git.CommandError`,
    as does a script that cannot start."""
    command = " ".join(argv[:2])
    try:
        done = subprocess.run(argv, cwd=cwd, capture_output=True, text=True, check=False)
    except OSError as error:
        raise gh_git.CommandError(
            f"cannot run {argv[0]}: {gh_git.mask_tokens(str(error))}", command) from error
    stdout, stderr = gh_git.mask_tokens(done.stdout), gh_git.mask_tokens(done.stderr)
    if check and done.returncode != 0:
        reason = stderr.strip() or f"exit {done.returncode}"
        raise gh_git.CommandError(
            f"python3 {' '.join(argv[1:])} failed: {reason}", command, done.returncode,
            stdout, stderr)
    return SimpleNamespace(returncode=done.returncode, stdout=stdout, stderr=stderr)


def read_file(repo, branch, path, raw=False):
    """The file's text (raw content when asked) on `branch`, with CRLF turned into LF so it
    compares equal to a local text; None on a 404; other failures propagate."""
    url = f"repos/{repo}/contents/{path}?ref={quote(branch, safe='/')}"
    arguments = ("api", "-H", RAW_ACCEPT, url) if raw else ("api", url)
    try:
        return gh_git.run_gh(*arguments).stdout.replace("\r\n", "\n")
    except gh_git.CommandError as error:
        if "HTTP 404" in error.stderr:
            return None
        raise


def read_repository_context(repo):
    """Read the default branch, whether bootstrap is merged there and its tip (research D2).

    `project-context.toml` is read as raw text in the same call that proves it exists, so the
    validation and the approval count reuse that one read; a read error keeps its first line.
    """
    try:
        view = json.loads(
            gh_git.run_gh("repo", "view", repo, "--json", "defaultBranchRef").stdout)
        branch = view["defaultBranchRef"]["name"]
    except gh_git.CommandError as error:
        return RepositoryContext(None, None, None, error=bootstrap_check.first_line(error))
    except (ValueError, KeyError, TypeError):
        return RepositoryContext(None, None, None, error="the default branch could not be read")
    if not branch:
        return RepositoryContext(None, None, None, error="the default branch could not be read")
    missing, error_line, text = False, None, None
    for path in MERGE_MARKERS:
        try:
            found = read_file(repo, branch, path, raw=path == CONTEXT_FILE)
        except gh_git.CommandError as error:
            error_line = error_line or bootstrap_check.first_line(error)
            continue
        missing = missing or found is None
        if path == CONTEXT_FILE:
            text = found
    # one missing file proves bootstrap is not merged, even when another read failed
    merged = False if missing else (None if error_line else True)
    try:
        tip = gh_git.run_gh("api", f"repos/{repo}/branches/{quote(branch, safe='/')}",
                            "--jq", ".commit.sha").stdout.strip() or None
    except gh_git.CommandError:
        tip = None
    return RepositoryContext(branch, merged, tip, text, error_line)


def changed_entries(status_output):
    """`(status, path)` pairs of `git status --porcelain -z`; a rename or copy names two paths."""
    found = []
    entries = iter(status_output.split("\0"))
    for entry in entries:
        if len(entry) < 4:
            continue
        found.append((entry[:2], entry[3:]))
        if entry[0] in "RC" or entry[1] in "RC":
            second = next(entries, "")
            if second:
                found.append((entry[:2], second))
    return found


def changed_paths(status_output):
    """Paths named by `git status --porcelain -z`; a rename or copy names two paths."""
    return [path for _, path in changed_entries(status_output)]


def other_changes(root):
    """Uncommitted paths that are not bootstrap files, as (changed tracked, untracked): the
    untracked ones stay in the working tree when the branch is checked out (research D19)."""
    status = gh_git.run_git("status", "--porcelain", "-z", "--untracked-files=all",
                            cwd=root).stdout
    others = [(xy, path) for xy, path in changed_entries(status) if path not in BOOTSTRAP_FILES]
    return ([path for xy, path in others if xy != "??"],
            [path for xy, path in others if xy == "??"])


def read_local_context(root):
    """(context or None, error line or None) of the local project-context.toml."""
    path = root / CONTEXT_FILE
    if not path.is_file():
        return None, None
    try:
        return project_context.load_context(path), None
    except (ValueError, OSError, UnicodeError) as error:
        return None, bootstrap_check.first_line(error)


def read_board_context(root, ctx):
    """The parsed project-context.toml: the default branch's once merged, else the local one."""
    if ctx.bootstrap_merged:
        if ctx.context_text is None:
            raise ValueError("Could not read the project context: "
                             f"{ctx.error or 'project-context.toml is not readable'}")
        return project_context.parse_context(ctx.context_text)
    path = root / CONTEXT_FILE
    if not path.is_file():
        raise ValueError("project-context.toml is missing")
    return project_context.load_context(path)


def board_state(root, ctx):
    """True when the project context has a `[github_project]` section (the board is on), False
    when it has none (no board), None when the context cannot be read."""
    try:
        return "github_project" in read_board_context(root, ctx)
    except (ValueError, OSError, KeyError):
        return None


def read_project_name(root, ctx):
    """`[project] name` for the App's suggested name; empty when the context cannot be read."""
    try:
        return read_board_context(root, ctx)["project"]["name"]
    except (ValueError, OSError, KeyError):
        return ""


def update_default_branch_command(default):
    """The command that checks out the default branch and fast-forwards it to GitHub's."""
    quoted = shlex.quote(default)
    return f"git switch {quoted} && git pull --ff-only origin {quoted}"


def read_valid_context(root, ctx):
    """The validated project-context.toml (the default branch's once merged, else the local one),
    or None while it is missing or invalid."""
    if ctx.bootstrap_merged:
        try:
            return project_context.parse_context(ctx.context_text)
        except (ValueError, TypeError):
            return None
    return read_local_context(root)[0]
