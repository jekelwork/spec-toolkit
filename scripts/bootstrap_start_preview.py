"""The preview of a `start` step and its digest: the text the person confirms, and the refs and file
hashes that prove nothing changed since (research D4). It only reads.
"""

import hashlib
import json
import os
from pathlib import Path
import re
from urllib.parse import quote

from bootstrap_start_session import ISSUE_STEP
import bootstrap_steps
from display_text import printable_text
import gh_git

DIGEST_LENGTH = 12
ANSI = re.compile(r"\x1b\[[0-9;?]*[ -/]*[@-~]")
NO_REF = "none"
NEW_ISSUE = "new"


def strip_ansi(text):
    return ANSI.sub("", text)


class Block(str):
    """A preview block; `digest_text` is what the digest covers (the block itself by default)."""

    digest_text = None


def preview_block(env, step, candidate=None):
    """The step's preview, without the `confirm:` line, prompt or hints (research D4).

    The one function behind every preview, so a terminal run, an exit-3 run and a `--confirm` run
    show, and hash, the same text. The result's `digest_text` is what the digest covers.
    """
    lines = [f"Step {step['id']}: {printable_text(step['title'])}"]
    if candidate is not None:
        branch = candidate.get("branch") or "no branch yet"
        lines.append(f"Bootstrap issue #{candidate['number']}: "
                     f"{printable_text(candidate['title'])} ({printable_text(branch)})")
    action = step.get("action") or {}
    if action.get("text"):
        lines.append(f"Action: {printable_text(action['text'])}")
    shown = env.action_for(step["id"]).preview(env, step, candidate)
    hashed = [*lines, *(getattr(shown, "digest_lines", None) or shown)]
    lines.extend(shown)
    block = Block(strip_ansi("\n".join(lines)))
    block.digest_text = strip_ansi("\n".join(hashed))
    return block


def confirm_line(step_id, digest):
    return f"confirm: {step_id}@{digest}"


CONFIRM_LABELS = {
    "bootstrap_issue": "Create or use the bootstrap issue",
    "project_context": "Create project-context.toml",
    "github_settings": "Apply GitHub settings",
    "pull_request": "Commit, push and open the bootstrap pull request",
    "first_sync": "Run the first sync",
}


def confirm_label(step, candidate_number=None):
    """A fixed name for the step (or the chosen issue), shown above the `confirm:` line."""
    if candidate_number is not None:
        return f'Confirm "Use bootstrap issue #{candidate_number}":'
    return f'Confirm "{CONFIRM_LABELS[step["id"]]}":'


def show_confirm(env, step, digest, candidate_number=None):
    """Print the two lines that end a preview: the step-name line and `confirm: <step-id>@<digest>`."""
    env.out(confirm_label(step, candidate_number))
    env.out(confirm_line(step["id"], digest))


def read_git_text(env, *git_args):
    """The stripped stdout of a `git` command run in the project root."""
    return gh_git.run_git(*git_args, cwd=env.root).stdout.strip()


class RefUnreadable(Exception):
    """A strict read of a ref could not be done; the message says what could not be read."""


def read_branch_tip(env, branch, strict=False):
    """The branch's tip on GitHub, `none` when it is not there or cannot be read.

    Strict: only an HTTP 404 means "not there" (as detection does); any other error raises
    `RefUnreadable`.
    """
    if not branch:
        return NO_REF
    try:
        return gh_git.run_gh("api", f"repos/{env.repo()}/branches/{quote(branch, safe='/')}",
                             "--jq", ".commit.sha").stdout.strip() or NO_REF
    except gh_git.CommandError as error:
        if strict and "HTTP 404" not in error.stderr:
            raise RefUnreadable(f"cannot read the tip of {branch} ({error})") from error
        return NO_REF


def read_refs(env, default_branch, step_id=None, candidate=None, strict=False):
    """HEAD, the default tip, the open PR's head and the branch tip, `none` where not applicable.

    The branch is the checked-out one when it is a bootstrap branch. For `bootstrap_issue` it is
    the chosen candidate's own branch instead (research D4), which may not be checked out; a
    candidate without a branch has none.
    Strict reads raise `RefUnreadable` instead of answering `none` for an error that is not a 404.
    """
    head = read_git_text(env, "rev-parse", "HEAD")
    default_tip = read_branch_tip(env, default_branch, strict)
    if step_id == ISSUE_STEP:
        branch = (candidate or {}).get("branch")
    else:
        current = read_git_text(env, "branch", "--show-current")
        branch = current if bootstrap_steps.BRANCH_PATTERN.match(current) else None
    pr_head = branch_tip = NO_REF
    if branch:
        try:
            listing = json.loads(gh_git.run_gh(
                "pr", "list", "--repo", env.repo(), "--head", branch, "--state", "open",
                "--json", "headRefOid").stdout)
            pr_head = listing[0]["headRefOid"] if listing else NO_REF
        except (gh_git.CommandError, ValueError, KeyError, TypeError,
                IndexError) as error:
            if strict:
                raise RefUnreadable(
                    f"cannot read the open pull requests of {branch} ({error})") from error
            pr_head = NO_REF
        if pr_head == NO_REF:
            branch_tip = read_branch_tip(env, branch, strict)
    return [head, default_tip, pr_head, branch_tip]


def file_hashes(env, paths):
    """The Git blob id of each path in path order, `deleted` for one that is gone."""
    hashes = []
    for path in sorted(paths):
        full_path = Path(env.root) / path
        if full_path.is_symlink():  # Git stores the link target, which may not exist
            hashes.append(gh_git.run_git("hash-object", "--stdin", input=os.readlink(full_path),
                                         cwd=env.root).stdout.strip())
        elif full_path.exists():
            hashes.append(read_git_text(env, "hash-object", path))
        else:
            hashes.append("deleted")
    return hashes


def compute_digest(env, step, block, files, issue=None, candidate=None):
    """First 12 hex characters of SHA-256 over the inputs of research D4, one per line."""
    lines = [step["id"]]
    if step["id"] == ISSUE_STEP:
        lines.append(str(issue if issue is not None else NEW_ISSUE))
    lines.extend((getattr(block, "digest_text", None) or block).split("\n"))
    lines.extend(file_hashes(env, files))
    lines.extend(read_refs(env, env.default_branch, step["id"], candidate))
    return hashlib.sha256("\n".join(lines).encode("utf-8")).hexdigest()[:DIGEST_LENGTH]


PREVIEW_CHANGED = ("the preview changed since you confirmed it; run `start` again to see the new one")


def repository_line(env):
    """The target repository as a preview line, so the digest binds it."""
    return f"Repository: {printable_text(env.repo())}"


def repository_head(env):
    """The `Repository:` line and the blank line that follows it, before the `Will …` lines."""
    return [repository_line(env), ""]
