#!/usr/bin/env python3
"""Start work on an issue: check the rules, then create the linked branch and a worktree.

    python3 scripts/start_work.py ISSUE [--here] [--acknowledge ID[,ID...]]

All checks come before the first change, so a refusal (exit 1) leaves nothing half done. After the
checks it fast-forwards `main`, removes the worktrees of merged pull requests when nothing would be
lost (a failure there is only a warning), creates the branch with `gh issue develop`, checks it out,
runs the collision recheck for a typed issue, and assigns you. Exit 2: Git or GitHub failed; the
message lists what was already done. See
`specs/019-lean-agent-instructions-with-enforced-rules/contracts/`.

Standard library only, besides the toolkit's own scripts.
"""

import argparse
import contextlib
import io
import json
from datetime import datetime
from pathlib import Path
import re
import secrets
import shutil
import subprocess
import sys
import tempfile
from urllib.parse import urlparse
from typing import NamedTuple

import blast_radius
import blast_radius_section
import bootstrap
import bootstrap_origin_checks
import check_roadmap
import check_roadmap_dependencies as dependencies
import display_text
import gh_git
import markdown_line_scan
import open_work_items
import pr_conventions
import roadmap_issues
import roadmap_status
from work_command_errors import CommandFailed, CommandRefused, ReadError, UsageError, as_read_error

PREFIXES = [work_id.upper() for work_id in pr_conventions.ISSUE_WORK_IDS]
TYPED_TITLE = re.compile(rf"({'|'.join(PREFIXES)}):[ \t]+(\S.*)")
PHASE_TITLE = re.compile(r"Phase (\d+):[ \t]*(.*)")
KINDS = ("a Phase issue (label Story), a spec-and-plan issue (label Planning), or an issue whose "
         f"title starts with {', '.join(p + ':' for p in PREFIXES)}")
# The ID of a roadmap marker, from the one format `roadmap_issues` writes.
PLANNING_MARKER = re.compile(re.escape(roadmap_issues.planning_marker("ID", "spec-plan"))
                             .replace("ID", r"(?P<id>\d{3})"))
ROADMAP_PHASE_MARKER = re.compile(re.escape(roadmap_issues.roadmap_phase_marker("ID", "KEY"))
                                  .replace("ID", r"(?P<id>\d{3})").replace("KEY", r"phase-\d+"))
PLAN_HEADING = re.compile(r" {0,3}## Plan[ \t]*")
REVIEW_LINE = re.compile(r"\*\*Critical review:\*\* (approve|request changes)[ \t]*")
APPROVAL = "**Critical review:** approve"
WRITE_ROLES = {"admin", "maintain", "write"}
EDITED_QUERY = ("query($owner: String!, $name: String!, $number: Int!) { repository(owner: $owner, "
                "name: $name) { issue(number: $number) { lastEditedAt } } }")


def command_failed(error):
    """The `CommandFailed` that carries the text of a `gh_git.CommandError` as it is."""
    return CommandFailed(str(error))


class Progress:
    """What was changed, and the commands still to run, so a failure can say both."""

    def __init__(self, todo):
        self.done, self.todo = [], list(todo)

    def did(self, text):
        self.done.append(text)
        self.todo.pop(0)


class Issue(NamedTuple):
    number: int
    title: str
    body: str
    labels: list
    insider: bool  # opened by a bot or a repository insider (as `blast_radius.read_open_issue`)


# -- reading ------------------------------------------------------------------------------------


def read_issue(api, number):
    result = gh_git.run_gh("api", f"{api}/issues/{number}", check=False)
    if result.returncode != 0:
        if open_work_items.NOT_FOUND.search(result.stderr):
            raise CommandRefused(f"#{number} is not an issue of this repository. Give the number "
                                 f"of an open issue: {KINDS}.")
        raise CommandFailed(f"Could not read #{number}: {result.stderr.strip()}")
    try:
        data = json.loads(result.stdout)
        login = (data.get("user") or {}).get("login") or ""
        issue = Issue(
            number, data["title"], data.get("body") or "",
            [label["name"] for label in data.get("labels") or []],
            login.endswith("[bot]")
            or data.get("author_association") in roadmap_issues.TRUSTED_ASSOCIATIONS)
    except (ValueError, KeyError, TypeError, AttributeError):
        raise CommandFailed(f"Could not read #{number}: GitHub's answer was not "
                            "understood") from None
    if "pull_request" in data or data.get("state") != "open":
        raise CommandRefused(f"#{number} is a pull request or is not open. Give the number of an "
                             f"open issue: {KINDS}.")
    return issue


def read_comments(api, number):
    result = gh_git.run_gh("api", "--paginate", f"{api}/issues/{number}/comments?per_page=100",
                           "--jq", ".[] | {body, author_association, created_at, login: .user.login}",
                           check=False)
    if result.returncode != 0:
        raise CommandFailed(f"Could not read the comments of #{number}: {result.stderr.strip()}")
    try:
        return [json.loads(line) for line in result.stdout.splitlines()]
    except ValueError:
        raise CommandFailed(f"Could not read the comments of #{number}: GitHub's answer was not "
                            "understood") from None


def read_roadmap(root):
    """The text of ROADMAP.md on `origin/main`: the working copy may be behind."""
    result = gh_git.run_git("show", f"{open_work_items.MAIN_REF}:ROADMAP.md", cwd=root, check=False)
    if result.returncode != 0:
        raise CommandFailed(f"Could not read ROADMAP.md on {open_work_items.MAIN_REF}: "
                            f"{result.stderr.strip()}")
    return result.stdout


# -- the rules ----------------------------------------------------------------------------------


def classify(issue):
    """`(kind, roadmap ID or None)`. A planning issue comes first, so a `SPEC:` planning issue is
    never a typed issue; the label alone, or the marker alone, does not make one."""
    planning = PLANNING_MARKER.search(issue.body)
    if "Planning" in issue.labels and planning:
        if not re.match(rf"SPEC:[ \t]+{planning['id']}(?!\d)", issue.title.strip()):
            raise CommandRefused(f"#{issue.number} is a spec-and-plan issue, so its title must "
                                 f"start with `SPEC: {planning['id']}`. Fix the title, then run "
                                 "this again.")
        return "planning", planning["id"]
    if "Story" in issue.labels and PHASE_TITLE.match(roadmap_issues.strip_phase_title_id(issue.title)):
        marker = ROADMAP_PHASE_MARKER.search(issue.body)
        feature = open_work_items.PHASE_MARKER.search(issue.body)
        if not (marker or feature):
            raise CommandRefused(f"#{issue.number} has the Story label but no roadmap marker; "
                                 "Phase issues come from the roadmap sync.")
        roadmap_id = (marker["id"] if marker else
                      roadmap_issues.roadmap_id_for_path(feature["feature"]) if feature else None)
        return "phase", roadmap_id
    if TYPED_TITLE.fullmatch(issue.title.strip()):
        return "typed", None
    raise CommandRefused(f"#{issue.number} is not an issue this command starts. Expected {KINDS}. "
                         "Fix the title or the label.")


def branch_name(issue, kind):
    """The branch of the issue; it must pass `pr_conventions`, like the push check does."""
    if kind == "phase":
        number, name = PHASE_TITLE.match(roadmap_issues.strip_phase_title_id(issue.title)).groups()
        stem = f"phase-{number}"
    else:
        prefix, name = TYPED_TITLE.fullmatch(issue.title.strip()).groups()
        stem = prefix.lower()
    slug = roadmap_issues.slugify_title(name)
    if not slug:
        raise CommandRefused(f"The title of #{issue.number} has no letters or digits to make a "
                             "branch name from. Rename the issue, then run this again.")
    branch = f"{issue.number}-{stem}-{slug}"
    try:
        pr_conventions.validate_issue(pr_conventions.parse_branch(branch), issue.title, "OPEN")
    except pr_conventions.ConventionError as error:
        raise CommandRefused(f"The branch name {branch} breaks the branch rules: {error}") from None
    return branch


def find_block(issue):
    """The lines of the one Blast radius block, which must be well formed and shown by GitHub.
    The text reading (`markdown_line_scan.scan_markdown_lines`) only finds the heading and provenance line; whether
    the block is shown is GitHub's answer (`blast_radius_section.rendered_visible`), so this needs `gh`
    signed in and a network. When the renderer cannot be reached this raises `CommandFailed`
    (exit 2), never a guess."""
    lines = issue.body.split("\n")
    fenced = markdown_line_scan.scan_markdown_lines(lines)[0]
    plain = [i for i, line in enumerate(lines) if not fenced[i]]
    starts = [i for i in plain if blast_radius_section.BLAST_RADIUS_HEADING.fullmatch(lines[i].rstrip("\r"))]
    ends = [i for i in plain if blast_radius_section.PROVENANCE_COMMENT.fullmatch(lines[i].rstrip("\r"))]
    fix = (f"Write it with: python3 scripts/blast_radius.py issue-block {issue.number} "
           "--files <path>... --apply")
    if not starts or not ends:
        raise CommandRefused(f"#{issue.number} has no Blast radius block (rule: typed issues carry "
                             f"one). {fix}")
    if len(starts) > 1 or len(ends) > 1:
        raise CommandRefused(f"#{issue.number} has more than one Blast radius block, visible or "
                             f"hidden. Leave one. {fix}")
    try:
        bounds, problem = blast_radius_section.classify_block(
            lines, hides_block=blast_radius_section.rendered_hides_block)
    except blast_radius_section.RenderError as error:
        raise CommandFailed(f"Cannot check the Blast radius block: {error}") from None
    if not bounds or problem:
        raise CommandRefused(f"The Blast radius block of #{issue.number} is not well formed, or "
                             f"GitHub does not show it. {fix}")
    return [line.rstrip("\r") for line in lines[bounds[0]:bounds[1] + 1]]


def has_plan(body):
    """Whether the body has a `## Plan` section that GitHub shows with text in it: the heading
    must come back from the renderer as an `<h2>`, with text before the next `<h2>`. Each
    `## Plan` line carries a random marker of letters and digits in the copy that is rendered.
    Needs `gh` signed in and a network (`blast_radius_section.render_markdown`); when the renderer cannot
    be reached this raises `CommandFailed` (exit 2), never a guess."""
    lines = body.split("\n")
    headings = [i for i, line in enumerate(lines) if PLAN_HEADING.fullmatch(line.rstrip("\r"))]
    if not headings:
        return False
    token = secrets.token_hex(8)
    markers = {i: f"markplan{token}n{i}z" for i in headings}
    marked = [f"{line.rstrip()} {markers[i]}" if i in markers else line for i, line in enumerate(lines)]
    try:
        rendered = blast_radius_section.render_markdown("\n".join(marked))
    except blast_radius_section.RenderError as error:
        raise CommandFailed(f"Cannot check the ## Plan section: {error}") from None
    # defensive: the API already removes comments from the HTML
    html = re.sub(r"<!--.*?-->", "", rendered, flags=re.DOTALL)
    for marker in markers.values():
        section = re.search(rf"<h2[^>]*>[^<]*{marker}\s*</h2>(.*?)(?=<h2|\Z)", html, re.DOTALL)
        if section and re.sub(r"<[^>]*>", "", section.group(1)).strip():
            return True
    return False


def check_blast_radius(issue, comments, repo):
    """A typed issue needs its Blast radius block; an escalated one also a plan and a review."""
    block = find_block(issue)
    if not any(line.startswith(("- Escalated: ", "- Irreversible failure in reach: "))
               for line in block):
        return
    missing = []
    if not has_plan(issue.body):
        missing.append("a `## Plan` section with text in the issue body")
    review = deciding_review(comments)
    verdict = review_verdict(review)
    if verdict != "approve":
        latest = f" (the latest says: {verdict})" if verdict else ""
        missing.append(f"a comment whose first line is `{APPROVAL}`, written by an owner, member "
                       f"or collaborator{latest}")
    if missing:
        raise CommandRefused(f"#{issue.number} can cause an irreversible failure or changes a "
                             "shared contract, so its branch needs a plan and a review first "
                             "(rule: escalation). Missing:\n- " + "\n- ".join(missing) +
                             "\nAdd them, then run this again.")
    check_review_is_current(issue, review, repo)


def parse_time(text):
    return datetime.fromisoformat(text.replace("Z", "+00:00"))


def check_review_is_current(issue, review, repo):
    """The approval must come after the last edit of the issue, from someone who can write."""
    owner, name = repo.split("/", 1)
    result = gh_git.run_gh("api", "graphql", "-f", f"query={EDITED_QUERY}", "-f", f"owner={owner}",
                           "-f", f"name={name}", "-F", f"number={issue.number}", check=False)
    try:
        edited = json.loads(result.stdout)["data"]["repository"]["issue"]["lastEditedAt"]
        stale = edited is not None and parse_time(edited) > parse_time(review["created_at"])
    except (ValueError, KeyError, TypeError):
        raise CommandFailed(f"Could not read when #{issue.number} was last edited: "
                            f"{result.stderr.strip() or 'the answer was not understood'}") from None
    if result.returncode != 0:
        raise CommandFailed(f"Could not read when #{issue.number} was last edited: "
                            f"{result.stderr.strip()}")
    if stale:
        raise CommandRefused(f"#{issue.number} changed after the review; review it again and post "
                             f"a new `{APPROVAL}` comment.")
    login = review.get("login") or ""
    answer = gh_git.run_gh("api", f"repos/{repo}/collaborators/{login}/permission", check=False)
    try:
        data = json.loads(answer.stdout)
        allowed = bool({data.get("permission"), data.get("role_name")} & WRITE_ROLES)
    except (ValueError, AttributeError):
        allowed = False
    if not login or answer.returncode != 0 or not allowed:
        raise CommandRefused(f"The approving comment on #{issue.number} is by "
                             f"{login or 'an unknown user'}, who does not have write access to "
                             "this repository. A person with write access must review it.")


def deciding_review(comments):
    """The latest review comment from an owner, member or collaborator, or None."""
    decider = None
    for comment in comments:
        if comment.get("author_association") not in roadmap_issues.TRUSTED_ASSOCIATIONS:
            continue
        first = (comment.get("body") or "").split("\n", 1)[0]
        if REVIEW_LINE.fullmatch(first.rstrip("\r")):
            decider = comment
    return decider


def review_verdict(review):
    """`approve`, `request changes` or None for the deciding review comment."""
    if review is None:
        return None
    return REVIEW_LINE.fullmatch(review["body"].split("\n", 1)[0].rstrip("\r"))[1]


def roadmap_blockers(roadmap_id, roadmap_text):
    """The IDs of the unfinished prerequisites of an entry, from `roadmap_status.py`."""
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "ROADMAP.md"
        path.write_text(roadmap_text, encoding="utf-8")
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            roadmap_status.run_roadmap_status(["--id", roadmap_id, "--json", "--roadmap", str(path)])
    try:
        data = json.loads(output.getvalue())
    except ValueError:
        raise CommandFailed("Could not read the roadmap status.") from None
    try:
        if data["result"] == "error":
            raise CommandFailed("Could not read the roadmap status: "
                                + "; ".join(data["diagnostics"]))
        return sorted(item["id"] for item in data["dependencies"] if not item["satisfied"])
    except (KeyError, TypeError):
        raise CommandFailed("Could not read the roadmap status: the answer was not "
                            "understood") from None


def roadmap_entry(roadmap_id, roadmap_text):
    """The entry `roadmap_id` of a valid ROADMAP.md on origin/main; a missing one is a refusal."""
    try:
        entries = check_roadmap.validate_roadmap_text(roadmap_text)
    except dependencies.InvalidData as error:
        raise CommandRefused(f"ROADMAP.md on origin/main is not valid: {error}. Fix it with the "
                             "`roadmap-write` skill first.") from None
    if roadmap_id not in entries:
        raise CommandRefused(f"Roadmap entry {roadmap_id} is not in ROADMAP.md on origin/main.")
    return entries[roadmap_id]


def check_entry(entry):
    """The roadmap entry check (the `roadmap-entry-check` skill) of a spec-and-plan issue."""
    roadmap_id = entry["id"]
    if entry["status"] != "planned":
        raise CommandRefused(f"Roadmap entry {roadmap_id} has the status {entry['status']}; it "
                             "must be planned before its spec is written.")


def check_acknowledged(issue, kind, blockers, given, here=False):
    """Blockers stop a Phase unless `--acknowledge` names exactly the current set."""
    if kind != "phase" and given:
        raise CommandRefused("--acknowledge applies only to Phase issues. Run it without the "
                             "option.")
    if not blockers and not given:
        return
    option = (f"python3 scripts/start_work.py {issue.number}{' --here' if here else ''} "
              f"--acknowledge {','.join(blockers)}")
    if not blockers:
        raise CommandRefused(f"#{issue.number} has no unfinished roadmap prerequisites, so "
                             "--acknowledge is not needed. Run it without the option.")
    if given is None:
        raise CommandRefused(f"#{issue.number} depends on unfinished roadmap entries: "
                             f"{', '.join(blockers)} (rule: check roadmap dependencies before "
                             "implementing). Ask the person whether to start anyway; only if they "
                             f"agree, run: {option}")
    if sorted(given) != blockers:
        raise CommandRefused(f"--acknowledge {','.join(sorted(given))} is not the current set of "
                             f"blockers, {', '.join(blockers)}. Ask the person again, then run: "
                             f"{option}")


def origin_url(root):
    return gh_git.run_git("remote", "get-url", "origin", cwd=root).stdout.strip()


def host_of(url):
    """The host of a remote URL, https, ssh or scp form."""
    if "://" in url:
        return urlparse(url).hostname or ""
    return url.partition("@")[2].partition(":")[0] if "@" in url else url.partition(":")[0]


def check_host(root, api_url):
    """`gh` and `origin` must use the same host; an SSH alias cannot be compared and passes."""
    gh_host, origin = host_of(api_url).lower(), host_of(origin_url(root)).lower()
    alias = origin.startswith(("github-", "github.com-")) or "." not in origin
    if origin != gh_host and not alias:
        raise CommandRefused(f"git would use the host {origin} but gh would use {gh_host}. Both "
                             "must name the same host: log gh in to the host of origin.")


def check_origin(root, repo):
    """`origin` must name the repository `gh` uses, as in bootstrap (docs/bootstrap.md)."""
    reads = bootstrap_origin_checks.OriginReads(lambda: bootstrap.remote_defaults(root))
    stop = reads.stop(repo, bootstrap_origin_checks.MISMATCH_ISSUE)
    if stop:
        raise CommandRefused(f"Repository check failed: {stop['title']}. {stop['text']} Try: {stop['command']}")


def check_branch_free(root, branch, worktree):
    """An existing branch or folder is reported, never overwritten."""
    taken = gh_git.run_git("rev-parse", "--verify", "--quiet", f"refs/heads/{branch}", cwd=root,
                           check=False).returncode == 0
    remote = gh_git.run_git("ls-remote", "--exit-code", "--heads", "origin", branch, cwd=root,
                            check=False)
    if remote.returncode not in (0, 2):
        raise CommandFailed(f"git ls-remote failed: {remote.stderr.strip()}")
    if taken or remote.returncode == 0:
        raise CommandRefused(f"The branch {branch} already exists. Continue on it instead of "
                             f"starting again: git worktree add {worktree or '<folder>'} {branch}  "
                             f"(or: git checkout {branch})")
    if worktree and worktree.exists():
        raise CommandRefused(f"The folder {worktree} already exists, so no worktree is made there. "
                             "Move or remove it, or use --here.")


# -- starting -----------------------------------------------------------------------------------


def install_dependencies(path):
    # Not `gh` or `git`, so it does not go through `gh_git` (research R8). `shutil.which` also
    # finds `pnpm.cmd` on Windows, which `subprocess.run` alone does not.
    pnpm = shutil.which("pnpm")
    if pnpm is None:
        raise subprocess.SubprocessError(
            "pnpm is not installed. Install it (https://pnpm.io/installation), then run "
            f"`pnpm install` in {path}.")
    result = subprocess.run([pnpm, "install", "--frozen-lockfile"], cwd=path,
                            capture_output=True, encoding="utf-8", check=False,
                            stdin=subprocess.DEVNULL)
    if result.returncode != 0:
        raise subprocess.SubprocessError(
            f"pnpm install failed in {path}: {result.stderr.strip() or result.stdout.strip()}")


def step(result, what, progress):
    if result.returncode != 0:
        raise CommandFailed(f"Start step failed: {what}: {result.stderr.strip()}", progress)


def linked_worktrees(root):
    """`(path, branch)` of each linked worktree that is on a branch and neither locked nor
    prunable: never the main checkout (the first entry), `root` itself, a detached or a bare one."""
    found = []
    entries = gh_git.run_git("worktree", "list", "--porcelain", "-z",
                             cwd=root).stdout.strip().split("\0\0")
    for position, block in enumerate(entries):
        fields = {}
        for field in block.split("\0"):
            key, _, value = field.partition(" ")
            if key:
                fields[key] = value
        path = fields.get("worktree")
        branch = fields.get("branch", "")
        if (position == 0 or not path or not branch.startswith("refs/heads/")
                or {"bare", "detached", "locked", "prunable"} & fields.keys()
                or Path(path).resolve() == root.resolve()):
            continue
        found.append((Path(path), branch.removeprefix("refs/heads/")))
    return found


def merged_state(root, path, branch, repo):
    """`(None, None, None)` without a merged pull request, else `(number, reason, tip)`: `reason`
    is None when the worktree can go, or why it stays; `tip` is the branch tip that was checked."""
    with as_read_error("merged pull requests"):
        output = gh_git.run_gh("pr", "list", "--repo", repo, "--head", branch, "--state", "merged",
                               "--json", "number,headRefOid").stdout
    merged = json.loads(output)
    if not merged:
        return None, None, None
    tip = gh_git.run_git("rev-parse", f"refs/heads/{branch}", cwd=root).stdout.strip()
    match, uncomparable = None, False
    for pull in merged:
        if tip == pull["headRefOid"]:
            match = pull
            break
        ancestor = gh_git.run_git("merge-base", "--is-ancestor", tip, pull["headRefOid"], cwd=root,
                                  check=False)
        if ancestor.returncode == 0:
            match = pull
            break
        uncomparable = uncomparable or ancestor.returncode != 1
    number = (match or merged[0])["number"]
    if not match:
        if uncomparable:  # the merged head was never fetched: cannot compare
            return number, "its merged head is not here, so it cannot be compared", tip
        return number, "the branch has commits that are not in the merged pull request", tip
    if gh_git.run_git("status", "--porcelain", cwd=path).stdout.strip():
        return number, "it has uncommitted changes", tip
    return number, None, tip


def remove_merged_worktrees(root, repo):
    """Remove the linked worktrees (and branches) whose pull request merged, when nothing would be
    lost. A failure is a warning: starting the new work goes on. Returns how many were removed."""
    try:
        candidates = linked_worktrees(root)
    except (gh_git.CommandError, OSError) as error:
        print(display_text.printable_text(f"Warning: could not list the worktrees: {error}"))
        return 0
    removed = 0
    for path, branch in candidates:
        try:
            number, reason, tip = merged_state(root, path, branch, repo)
            if number is None:
                continue
            if reason:
                print(display_text.printable_text(
                    f"Kept the worktree {path}: pull request #{number} merged, but {reason}."))
                continue
            # Deleting with the checked tip keeps a branch that moved in the meantime.
            for command in (("worktree", "remove", str(path)),
                            ("update-ref", "-d", f"refs/heads/{branch}", tip)):
                result = gh_git.run_git(*command, cwd=root, check=False)
                if result.returncode != 0:
                    raise CommandFailed(f"git {command[0]} failed: {result.stderr.strip()}")
            removed += 1
            print(display_text.printable_text(f"Removed the worktree {path} and its branch {branch}: "
                                         f"pull request #{number} merged."))
        except (CommandFailed, gh_git.CommandError, ReadError, OSError, ValueError,
                KeyError, TypeError) as error:
            print(display_text.printable_text(f"Warning: could not clean up {path} ({branch}): {error}"))
    return removed


def create_branch(root, issue, branch, worktree, repo, progress, on_main, checked):
    """Fast-forward `main`, create the linked branch and check it out; returns where it is.
    `checked` is the `origin/main` commit the checks ran against."""
    if on_main:
        step(gh_git.run_git("merge", "--ff-only", open_work_items.MAIN_REF, cwd=root, check=False),
             "Updating main", progress)
        progress.did("updated main from origin/main")
        if remove_merged_worktrees(root, repo) and not worktree:
            print("The Git hooks may point at a removed checkout; run "
                  "`pnpm exec lefthook install` here.")
    step(gh_git.run_gh("issue", "develop", str(issue.number), "--base", "main", "--name", branch,
                       "--repo", repo, check=False), f"gh issue develop {issue.number}", progress)
    progress.did(f"created {branch} on GitHub, linked to #{issue.number}")
    remote = f"origin/{branch}"
    step(gh_git.run_git("fetch", "origin", f"+refs/heads/{branch}:refs/remotes/{remote}", cwd=root,
                        check=False), f"Fetching {branch}", progress)
    base = gh_git.run_git("rev-parse", remote, cwd=root).stdout.strip()
    if base != checked:
        print(f"Warning: origin/main moved after the checks, from {checked[:12]} to {base[:12]}; "
              f"the branch starts from {base[:12]}. Look at what changed.")
    if worktree:
        step(gh_git.run_git("worktree", "add", "--track", "-b", branch, str(worktree), remote,
                            cwd=root, check=False), "Adding the worktree", progress)
        progress.did(f"added the worktree {worktree}")
        return worktree
    step(gh_git.run_git("checkout", "--track", "-b", branch, remote, cwd=root, check=False),
         "Checking out the branch", progress)
    progress.did(f"checked out {branch} in {root}")
    return root


def recheck(issue, where, api):
    """The collision recheck of a typed issue: overlaps are warnings, never a stop. Returns
    whether it ran."""
    try:
        code = blast_radius.recheck_overlaps(argparse.Namespace(feature=None, issue=str(issue.number)),
                                    where, api)
    except UsageError as error:
        print(display_text.error_text(f"Warning: {error}", single_line=True))
        code = 1
    if code != 0:
        print("The collision recheck did not run; the branch was created anyway. Run it later: "
              f"python3 scripts/blast_radius.py recheck --issue {issue.number}")
    return code == 0


def start(args, root):
    here = args.here
    current = gh_git.run_git("branch", "--show-current", cwd=root).stdout.strip()
    if not here and current != "main":
        raise CommandRefused("Run this from the checkout that has main checked out, or add --here "
                             "to use this checkout.")
    if gh_git.run_git("status", "--porcelain", "--untracked-files=no", cwd=root).stdout.strip():
        raise CommandRefused("This checkout has uncommitted changes: commit or stash them first.")
    fetched = gh_git.run_git("fetch", "origin", cwd=root, check=False)
    if fetched.returncode != 0:
        raise CommandFailed(f"git fetch failed: {fetched.stderr.strip()}")

    try:
        api = blast_radius.repository_api()
    except ReadError as error:
        raise CommandFailed(f"GitHub read failed: {error}") from None
    repo = api.removeprefix("repos/")
    check_origin(root, repo)
    try:
        with as_read_error("the repository URL"):
            api_url = gh_git.run_gh("repo", "view", "--json", "url", "--jq", ".url").stdout.strip()
    except ReadError as error:
        raise CommandFailed(f"GitHub read failed: {error}") from None
    check_host(root, api_url)
    issue = read_issue(api, args.issue)
    if not issue.insider:
        raise CommandRefused(f"#{issue.number} was opened by someone outside the project. File an "
                             f"issue owned by the project that links to #{issue.number}, and start "
                             "that one.")
    kind, roadmap_id = classify(issue)
    branch = branch_name(issue, kind)

    blockers, notes = [], []
    if kind == "typed":
        check_blast_radius(issue, read_comments(api, issue.number), repo)
    elif roadmap_id:
        text = read_roadmap(root)
        entry = roadmap_entry(roadmap_id, text)
        if kind == "planning":
            check_entry(entry)
        blockers = roadmap_blockers(roadmap_id, text)
    if kind == "planning":  # unfinished prerequisites do not stop specifying
        if blockers:
            notes.append(f"Warning: roadmap entry {roadmap_id} has unfinished prerequisites: "
                         f"{', '.join(blockers)}. This does not stop specifying.")
        blockers = []
    check_acknowledged(issue, kind, blockers, args.acknowledge, here)

    worktree = None if here else root.parent / f"{root.name}-{issue.number}"
    check_branch_free(root, branch, worktree)
    checked = gh_git.run_git("rev-parse", open_work_items.MAIN_REF, cwd=root).stdout.strip()

    for note in notes:
        print(display_text.printable_text(note))
    number = issue.number
    on_main = current == "main"
    install = worktree is not None and (root / "package.json").exists()
    progress = Progress([
        *(["git merge --ff-only origin/main"] if on_main else []),
        f"gh issue develop {number} --base main --name {branch} --repo {repo}",
        (f"git fetch origin {branch} && git worktree add --track -b {branch} {worktree} "
         f"origin/{branch}" if worktree else
         f"git fetch origin {branch} && git checkout --track -b {branch} origin/{branch}"),
        *([f"python3 scripts/blast_radius.py recheck --issue {number}"] if kind == "typed" else []),
        f"gh issue edit {number} --add-assignee @me --repo {repo}",
        *([f"pnpm install --frozen-lockfile   (in {worktree})"] if install else []),
    ])
    where = create_branch(root, issue, branch, worktree, repo, progress, on_main, checked)
    if kind == "typed":
        ran = recheck(issue, where, api)
        progress.did("ran the collision recheck" if ran else "the collision recheck could not run")
    step(gh_git.run_gh("issue", "edit", str(number), "--add-assignee", "@me", "--repo", repo,
                       check=False), f"Assigning #{number}", progress)
    progress.did(f"assigned #{number} to you")
    if install:
        try:
            install_dependencies(where)
        except (OSError, subprocess.SubprocessError) as error:
            raise CommandFailed(f"Could not install the dependencies: {error}", progress) from None
        progress.did("installed the dependencies")
    print(f"Started #{issue.number} on {branch}.")
    print(f"Work in: {where}")


def acknowledged_ids(text):
    ids = {part.strip() for part in text.split(",") if part.strip()}
    if not ids:
        raise argparse.ArgumentTypeError("--acknowledge needs at least one ID, such as 901 or 901,902")
    return ids


def build_parser():
    parser = blast_radius.BlastRadiusArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("issue", type=display_text.int_argument, metavar="ISSUE",
                        help="the number of an open issue")
    parser.add_argument("--here", action="store_true",
                        help="check the branch out in this checkout, not in a new worktree")
    parser.add_argument("--acknowledge", metavar="ID[,ID...]",
                        type=acknowledged_ids,
                        help="the exact current blockers of a Phase issue, after the person agreed")
    return parser


def main(argv=None, root=None):
    try:
        try:
            args = build_parser().parse_args(argv)
            top = root or gh_git.run_git("rev-parse", "--show-toplevel", cwd=Path.cwd()).stdout.strip()
            start(args, Path(top))
        except gh_git.CommandError as error:
            raise command_failed(error) from error
    except (CommandRefused, UsageError) as error:
        print(display_text.printable_lines(f"Refused: {error}"), file=sys.stderr)
        return 1
    except CommandFailed as error:
        done = "\n".join(f"- {item}" for item in error.done)
        state = f"Already done:\n{done}" if done else "Nothing was changed."
        if error.todo:
            state += "\nStill to do:\n" + "\n".join(f"- {item}" for item in error.todo)
        print(display_text.printable_lines(f"Error: {error}\n{state}"), file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
