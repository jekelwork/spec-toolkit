"""The state of the bootstrap pull request and of its merge."""

from dataclasses import dataclass
import json
import shlex
from urllib.parse import quote

import bootstrap_check
from bootstrap_origin_checks import MISMATCH_PR, origin_stop, stopped_step
from bootstrap_repository_reads import changed_paths, update_default_branch_command
from bootstrap_steps import (
    BOOTSTRAP_FILES, BRANCH_PATTERN, CHECK_COMMAND, PR_DOC, make_action, make_step,
    not_checked_step,
)
import gh_git

FAILED_CONCLUSIONS = ("FAILURE", "TIMED_OUT", "CANCELLED", "ACTION_REQUIRED", "STARTUP_FAILURE")
FAILED_STATES = ("FAILURE", "ERROR")


@dataclass
class PullRequests:
    """The bootstrap pull requests (head branch `<issue>-chore-bootstrap`), read once per run."""
    open: dict | None = None
    closed: dict | None = None  # the newest one closed without merging
    merged: dict | None = None  # the newest merged one
    error: str | None = None  # first line of the listing error
    current: str = ""  # the checked-out branch, read once per run


def read_pull_requests(root, repo):
    """List the bootstrap pull requests, then view the chosen open one (D2).

    The listing leaves out the status checks; `gh pr view` adds `headRefOid` and
    `statusCheckRollup` for the one open pull request only.
    """
    try:
        listing = json.loads(gh_git.run_gh(
            "pr", "list", "--repo", repo, "--state", "all", "--limit", "200", "--json",
            "number,title,state,headRefName,headRefOid,isCrossRepository").stdout)
        current = gh_git.run_git("branch", "--show-current", cwd=root).stdout.strip()
        found = PullRequests(current=current)
        ours = [item for item in listing
                if isinstance(item, dict) and not item.get("isCrossRepository")  # a fork's branch
                and BRANCH_PATTERN.match(item.get("headRefName") or "")]
        ours.sort(key=lambda item: (item.get("headRefName") != current, -item.get("number", 0)))
        for item in ours:
            if item.get("state") == "OPEN" and found.open is None:
                found.open = item
        for item in sorted(ours, key=lambda item: -item.get("number", 0)):
            if item.get("state") == "CLOSED" and found.closed is None:
                found.closed = item
            elif item.get("state") == "MERGED" and found.merged is None:
                found.merged = item
        if found.open is not None:
            found.open = {**found.open, **json.loads(gh_git.run_gh(
                "pr", "view", str(found.open["number"]), "--repo", repo, "--json",
                "headRefOid,statusCheckRollup").stdout)}
    except gh_git.CommandError as error:
        return PullRequests(error=bootstrap_check.first_line(error))
    except (ValueError, TypeError, KeyError):
        return PullRequests(error="the pull request list could not be read")
    return found


def _failing_checks(item):
    """Names of the failed checks, once each, from `statusCheckRollup` (runs and statuses).

    A `CANCELLED` run does not count when a later run of the same name succeeded.
    """
    checks = item.get("statusCheckRollup") or []
    names = []
    for index, check in enumerate(checks):
        name = check.get("name") or check.get("context") or "unnamed check"
        failed = (check.get("conclusion") in FAILED_CONCLUSIONS
                  or check.get("state") in FAILED_STATES)
        if failed and check.get("conclusion") == "CANCELLED" and any(
                (later.get("name") or later.get("context")) == name
                and later.get("conclusion") == "SUCCESS" for later in checks[index + 1:]):
            continue
        if failed and name not in names:
            names.append(name)
    return names


def _ancestry(root, commit, ref):
    """True when `ref` contains `commit`, False when not, None when git cannot tell (exit 128:
    `commit` or `ref` is not in this clone)."""
    try:
        gh_git.run_git("merge-base", "--is-ancestor", commit, ref, cwd=root)
    except gh_git.CommandError as error:
        return None if error.returncode == 128 else False
    return True


def _contains(root, commit, ref):
    """`_ancestry` is True; "cannot tell" counts as no."""
    return _ancestry(root, commit, ref) is True


def _behind_default(root, ctx):
    """None when HEAD contains the default branch tip, else (title, action) for the fix (D4)."""
    if ctx.default_tip is None or ctx.default_branch is None:
        return ("the default branch tip could not be read",
                make_action("Fix the cause, then run the check again.", CHECK_COMMAND, PR_DOC))
    if _contains(root, ctx.default_tip, "HEAD"):
        return None
    pull = f"git pull origin {shlex.quote(ctx.default_branch)}"
    try:
        gh_git.run_git("cat-file", "-e", f"{ctx.default_tip}^{{commit}}", cwd=root)
        command = pull
    except gh_git.CommandError:
        command = f"git fetch origin && {pull}"  # the tip is not in this clone yet
    return (f"the branch is behind {ctx.default_branch}",
            make_action(f"Bring the branch up to date with {ctx.default_branch}.", command, PR_DOC))


def detect_pull_request(root, repo, ctx, prs, origin=None):
    """The bootstrap pull request: four ordered states with an open PR, three without (D2, D7)."""
    if ctx.bootstrap_merged:
        return make_step("pull_request", "done",
                         f"Bootstrap is on {ctx.default_branch}; the pull request is merged")
    if prs.error:
        return not_checked_step("pull_request", prs.error, PR_DOC)
    try:
        return _pull_request_step(root, repo, ctx, prs, origin)
    except gh_git.CommandError as error:
        return not_checked_step("pull_request", bootstrap_check.first_line(error), PR_DOC)


def _pull_request_step(root, repo, ctx, prs, origin=None):
    current = prs.current
    status = gh_git.run_git("status", "--porcelain", "-z", "--untracked-files=all",
                            cwd=root).stdout
    paths = changed_paths(status)
    own = [path for path in paths if path in BOOTSTRAP_FILES]
    others = [path for path in paths if path not in BOOTSTRAP_FILES]
    note = f"; other uncommitted files, not committed: {', '.join(others)}" if others else ""
    if prs.open is None:
        return _without_open_pull_request(root, repo, ctx, prs, current, own, note, origin)

    number, branch, oid = prs.open["number"], prs.open["headRefName"], prs.open["headRefOid"]
    details = {"pull_request": {"number": number, "branch": branch}}
    if current != branch:  # (1)
        local = branch in gh_git.run_git(
            "branch", "--format=%(refname:short)", cwd=root).stdout.split()
        left_out, unproven = bool(own), False
        if local and not own:
            held = _ancestry(root, branch, oid)  # exit 128 (head not here) counts as no
            unproven = held is None
            left_out = not held
        if left_out:
            why = (f"PR #{number}'s head commit is not in this clone" if unproven
                   else "has local work")
            return make_step(
                "pull_request", "todo",
                f"PR #{number} is open, but {branch} is not checked out and {why}",
                action=make_action(f"Check out {branch}.", f"git switch {shlex.quote(branch)}",
                                   PR_DOC),
                details=details)
        return make_step("pull_request", "done",
                         f"PR #{number} is open on {branch}; nothing local is left out",
                         details=details)
    if not _contains(root, oid, "HEAD"):  # (2)
        return make_step(
            "pull_request", "todo",
            f"HEAD does not contain PR #{number}'s head commit; someone else pushed",
            action=make_action(f"Bring {branch} up to date with GitHub.",
                               f"git pull --rebase origin {shlex.quote(branch)}", PR_DOC),
            details=details)
    ahead = gh_git.run_git("rev-parse", "HEAD", cwd=root).stdout.strip() != oid
    if own or ahead:  # (3)
        parts = ([f"uncommitted: {', '.join(own)}"] if own else []) + (
            ["commits not on GitHub"] if ahead else [])
        title = f"PR #{number} is open; to push: {'; '.join(parts)}{note}"
        return _offer("pull_request", title, "Commit and push the missing parts.", ctx, root,
                      details, repo, origin)
    return make_step("pull_request", "done", f"PR #{number} is open and up to date",
                     details=details)


def _offer(step_id, title, text, ctx, root, details, repo=None, origin=None):
    """A todo that `start` performs, unless the branch is behind the default branch (D7) or
    `origin` is not the repository `gh` uses (`start` stops there too)."""
    behind = _behind_default(root, ctx)
    if behind:
        return make_step(step_id, "todo", f"{title}; {behind[0]}", action=behind[1],
                         details=details)
    reason = origin_stop(origin, repo, MISMATCH_PR, push=True)
    if reason:
        return stopped_step(step_id, title, reason, PR_DOC, details)
    return make_step(step_id, "todo", title, performable=True, action=make_action(text, None, PR_DOC),
                     details=details)


def _without_open_pull_request(root, repo, ctx, prs, current, own, note, origin=None):
    details = {}
    earlier = prs.merged if ctx.bootstrap_merged is False and prs.merged else prs.closed
    title = "No bootstrap pull request yet"
    if earlier:
        state = "merged" if earlier is prs.merged else "closed"
        details["earlier_pull_request"] = {"number": earlier["number"], "state": state}
        what = ("merged without the bootstrap files" if state == "merged"
                else "closed without merging")
        title = f"PR #{earlier['number']} was {what}; a new pull request is needed"
    if not BRANCH_PATTERN.match(current):
        return make_step(
            "pull_request", "todo", f"{title}; no bootstrap branch is checked out",
            action=make_action("Check out the bootstrap issue's branch (the bootstrap_issue step).",
                               None, PR_DOC), details=details)
    try:
        tip = gh_git.run_gh("api", f"repos/{repo}/branches/{quote(current, safe='/')}",
                            "--jq", ".commit.sha").stdout.strip() or None
    except gh_git.CommandError as error:
        if "HTTP 404" not in error.stderr:  # any other error is not "not pushed"
            raise  # detect_pull_request turns it into `not_checked`
        tip = None  # the branch is not pushed yet
    if tip and not _contains(root, tip, "HEAD"):
        return make_step(
            "pull_request", "todo", f"{title}; HEAD does not contain {current} on GitHub",
            action=make_action(f"Bring {current} up to date with GitHub.",
                               f"git pull --rebase origin {shlex.quote(current)}", PR_DOC),
            details=details)
    if not own and gh_git.run_git(
            "rev-parse", "HEAD", cwd=root).stdout.strip() == ctx.default_tip:
        return make_step(  # nothing to put in a pull request
            "pull_request", "todo", f"{title}; nothing is committed beyond {ctx.default_branch}",
            action=make_action("Commit the bootstrap files first, then open the pull request.", None,
                               PR_DOC), details=details)
    return _offer("pull_request", f"{title}{note}", "Push the branch and open the pull request.",
                  ctx, root, details, repo, origin)


def detect_merge(ctx, prs):
    """Waiting while the bootstrap PR is open; todo when there is none to merge (D2)."""
    if ctx.bootstrap_merged:
        return make_step("merge", "done", f"Bootstrap is on {ctx.default_branch}")
    if prs.error:
        return not_checked_step("merge", prs.error, PR_DOC)
    if prs.open:
        number, branch = prs.open["number"], prs.open["headRefName"]
        failing = _failing_checks(prs.open)
        title = f"PR #{number} is open and waiting to be merged"
        if failing:
            title = f"{title}; failing checks: {', '.join(failing)}"
        if ctx.default_branch is None:  # gh could not tell the default branch
            merge_action = make_action(f"Review and merge PR #{number} on GitHub.", None, PR_DOC)
        else:
            merge_action = make_action(
                f"Review and merge PR #{number} on GitHub, then run the command below.",
                update_default_branch_command(ctx.default_branch), PR_DOC)
        return make_step(
            "merge", "waiting", title,
            action=merge_action,
            details={"pull_request": {"number": number, "branch": branch},
                     "failing_checks": failing})
    if prs.merged and ctx.bootstrap_merged is False:
        return make_step(
            "merge", "todo",
            f"PR #{prs.merged['number']} was merged but the bootstrap files are not on "
            f"{ctx.default_branch}; check what it contained",
            action=make_action("Check what the merged pull request contained.", None, PR_DOC))
    return make_step(
        "merge", "todo", "There is no open bootstrap pull request to merge",
        action=make_action("Open the pull request first: see the pull_request step.", None, PR_DOC))
