"""The `start` action of the pull_request step: commit, push and open the bootstrap pull request,
with the review notes when asked (research D7).
"""

import errno
import hashlib
import os
from pathlib import Path
import re
import shlex
import stat

import bootstrap_check
import bootstrap_origin_checks
import bootstrap_repository_reads
from bootstrap_start_issue import ISSUE_TITLE
from bootstrap_start_preview import (
    NO_REF, PREVIEW_CHANGED, RefUnreadable, read_git_text, read_refs, repository_head,
)
from bootstrap_start_session import (
    EXIT_CHANGED, EXIT_ERROR, EXIT_STOPPED, PULL_REQUEST, PreviewLines, StepAction, StepFailed,
    failure_with_all_stderr, git_credentials_hint_line, remote_mismatch,
)
import bootstrap_steps
from display_text import printable_text
import display_text
import gh_git

# The files the bootstrap commits are `bootstrap_steps.BOOTSTRAP_FILES`, from the pilot:
# `project-brief` writes only project-brief.md, `speckit-constitution` only the constitution and
# `roadmap-write` only ROADMAP.md, so nothing else is added. The brief is committed when it
# exists and changed; a repository without one is not affected (research D3).
COMMIT_MESSAGE = ISSUE_TITLE
PUSH_ARGUMENTS = ("push", "-u", "origin", "HEAD")  # of `git`
NOTES_FILE = "bootstrap-review-notes.md"
NOTES_IGNORE_ENTRY = f"/{NOTES_FILE}"
NOTES_LIMIT = 60_000  # characters; GitHub's body limit is 65 536, the margin holds `Closes #<n>`
# The body is one argument of `gh pr create`; Linux refuses an argument over 128 KiB (131 072
# bytes), and multibyte text can pass the character limit while exceeding that.
NOTES_BYTE_LIMIT = 100_000
NOTES_DIGEST_KEY = "pull_request_notes_sha256"  # in `env.session`: the notes the digest covered


class ReviewNotes:
    """The validated review notes: where they are, their text and their SHA-256."""

    def __init__(self, path, text, raw):
        self.path, self.text = path, text
        self.sha256 = hashlib.sha256(raw).hexdigest()


# What the notes must not carry into a public pull request body (security audit T136, D21).
# The error names the reason, never the match.
CREDENTIAL_PATTERN = re.compile(
    r"gh[pousr]_[A-Za-z0-9]|github_pat_[A-Za-z0-9]|-----BEGIN [A-Z ]*PRIVATE KEY-----"
    r"|AKIA[0-9A-Z]{16}")
CLOSING_KEYWORD_PATTERN = re.compile(
    r"\b(?:close[sd]?|fix(?:e[sd])?|resolve[sd]?)\b(?::[ \t]*|[ \t]+)<?"
    r"(?:(?:[\w.-]+/[\w.-]+)?#\d+"
    r"|https?://(?:www\.)?github\.com/[\w.-]+/[\w.-]+/issues/\d+)", re.I)
# An @ mention anywhere: not preceded by a letter, digit or `.` (so not an email address),
# followed by a user or team name.
MENTION_PATTERN = re.compile(r"(?<![A-Za-z0-9.])@[A-Za-z0-9][A-Za-z0-9-]*(?:/[A-Za-z0-9._-]+)?")


def _reason(error):
    return error.strerror or type(error).__name__


def _refuse_publishing_risks(text):
    if CREDENTIAL_PATTERN.search(text):
        raise ValueError(f"the review notes file {NOTES_FILE} contains something that looks like a "
                         "credential (a token, a private key header or an access key ID)")
    for line in text.splitlines():
        if CLOSING_KEYWORD_PATTERN.search(line):
            raise ValueError(f"the review notes file {NOTES_FILE} has a line with a closing keyword and "
                             "an issue reference, which would close an issue when the pull request merges")
        if MENTION_PATTERN.search(line):
            raise ValueError(f"the review notes file {NOTES_FILE} has an @ mention, "
                             "which would notify someone")


def read_review_notes(env):
    """The review notes from the fixed file at the repository root, or a ValueError naming the
    reason (never the content). Reads only; nothing is changed."""
    try:
        top = Path(read_git_text(env, "rev-parse", "--show-toplevel"))
    except gh_git.CommandError as error:
        raise ValueError(f"the repository root could not be found ({error})") from error
    path = top / NOTES_FILE
    try:  # one open, no check-then-read: a link swapped in meanwhile is refused too
        descriptor = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)  # not on a pipe
    except FileNotFoundError as error:
        raise ValueError(
            f"the review notes file {NOTES_FILE} is missing at the repository root ({top})") from error
    except OSError as error:
        if error.errno == errno.ELOOP:
            raise ValueError(
                f"the review notes file {NOTES_FILE} is a symbolic link; it must be a regular file"
            ) from error
        raise ValueError(
            f"the review notes file {NOTES_FILE} cannot be read ({_reason(error)})") from error
    try:
        if not stat.S_ISREG(os.fstat(descriptor).st_mode):
            raise ValueError(f"the review notes file {NOTES_FILE} is not a regular file")
        with os.fdopen(descriptor, "rb", closefd=False) as handle:
            raw = handle.read(NOTES_BYTE_LIMIT + 1)  # bounded: a huge file is never read whole
        if len(raw) > NOTES_BYTE_LIMIT:
            raise ValueError(f"the review notes file {NOTES_FILE} is longer than {NOTES_BYTE_LIMIT} bytes")
        text = raw.decode("utf-8")
    except UnicodeDecodeError as error:
        raise ValueError(f"the review notes file {NOTES_FILE} cannot be read as UTF-8 text") from error
    except OSError as error:
        raise ValueError(
            f"the review notes file {NOTES_FILE} cannot be read ({_reason(error)})") from error
    finally:
        os.close(descriptor)
    if not text.strip():
        raise ValueError(f"the review notes file {NOTES_FILE} is empty")
    if len(text) > NOTES_LIMIT:
        raise ValueError(f"the review notes file {NOTES_FILE} is longer than {NOTES_LIMIT} characters")
    for char, name in (("\t", "a tab"), ("\r", "a carriage return (Windows line ending)")):
        if char in text:
            raise ValueError(f"the review notes file {NOTES_FILE} contains {name}, which cannot be shown "
                             "safely; use spaces and line feeds only")
    if any(display_text.is_output_unsafe(char) for char in text if char != "\n"):
        raise ValueError(f"the review notes file {NOTES_FILE} contains a character that cannot be shown "
                         "safely (a control or format character other than a line feed)")
    _refuse_publishing_risks(text)
    try:
        gh_git.run_git("check-ignore", "-q", NOTES_FILE, cwd=top)
    except gh_git.CommandError as error:
        raise ValueError(f"Git does not ignore {NOTES_FILE}; add the line {NOTES_IGNORE_ENTRY} "
                         "to .gitignore so it is never committed") from error
    return ReviewNotes(path, text, raw)


def _status_entries(status):
    """`git status --porcelain -z` as (XY, path, original path or None); a rename or copy is
    one entry followed by its source."""
    tokens = iter(status.split("\0"))
    entries = []
    for token in tokens:
        if len(token) < 4:
            continue
        original = next(tokens, "") if token[0] in "RC" or token[1] in "RC" else None
        entries.append((token[:2], token[3:], original or None))
    return entries


CONSTITUTION_FILE = bootstrap_check.CONSTITUTION_PATH
SYNC_IMPACT_REPORT = "Sync Impact Report"
SYNC_IMPACT_REPORT_LINE = (f"Will remove the {SYNC_IMPACT_REPORT} comment at the top of "
                           f"{CONSTITUTION_FILE} before committing.")
# ASCII whitespace, then `<!--` ... the first `-->`; then the rest of that line when it is
# only whitespace, and the blank lines after it.
_LEADING_COMMENT = re.compile(
    r"\A[ \t\r\n]*<!--(?P<body>.*?)-->"
    r"(?:[ \t]*\r?\n(?:[ \t]*\r?\n)*|[ \t]*\Z)?",
    re.DOTALL)


def remove_sync_impact_report(text):
    """`text` without a leading Sync Impact Report comment (FR-006a, research D7); None when it
    does not start with a well-formed one."""
    found = _LEADING_COMMENT.match(text)
    if not found or SYNC_IMPACT_REPORT not in found.group("body"):
        return None
    return text[found.end():]


def _cleaned_constitution(env):
    """The constitution's text without its Sync Impact Report comment; None when there is
    nothing to remove (or the file cannot be read as UTF-8, which is left alone)."""
    path = Path(env.root) / CONSTITUTION_FILE
    try:
        # Never write through a link: neither the file nor any directory above it in the repo.
        if path.is_symlink() or path.resolve() != Path(env.root).resolve() / CONSTITUTION_FILE:
            return None
        text = path.read_bytes().decode("utf-8")
    except (OSError, RuntimeError, UnicodeDecodeError):  # RuntimeError: symlink loop (3.11/3.12)
        return None
    return remove_sync_impact_report(text)


class PullRequestAction(StepAction):
    """Commit, push and open, but only the parts that are missing (research D7).

    Only `bootstrap_steps.BOOTSTRAP_FILES` are committed, by name: other changed files are
    listed, never added.
    """

    def _state(self, env):
        """`git status` and the checked-out branch; a failed read stops with exit 2."""
        try:
            status = gh_git.run_git("status", "--porcelain", "-z", "--untracked-files=all",
                                    cwd=env.root).stdout
            return status, read_git_text(env, "branch", "--show-current")
        except gh_git.CommandError as error:
            raise StepFailed(
                f"Bootstrap step {PULL_REQUEST} failed: cannot read the working tree state ({error})",
                EXIT_ERROR) from error

    def stop(self, env, step):
        """Not on a bootstrap branch, or a bootstrap file is gone: committing would lose it."""
        status, branch = self._state(env)
        if not bootstrap_steps.BRANCH_PATTERN.match(branch):
            return {"title": "no bootstrap branch is checked out",
                    "text": "Check out the bootstrap issue's branch (the bootstrap_issue step), "
                            "for example git switch <issue-number>-chore-bootstrap.",
                    "command": None}
        reason = remote_mismatch(env, bootstrap_origin_checks.MISMATCH_PR, push=True)
        if reason:
            return reason
        entries = _status_entries(status)
        conflicted = sorted({path for xy, path, _ in entries if "U" in xy or xy in ("DD", "AA")})
        if conflicted:  # `git commit -- <paths>` cannot run during a merge
            many = len(conflicted) > 1
            return {"title": f"{', '.join(conflicted)} "
                             f"{'have merge conflicts' if many else 'has a merge conflict'}",
                    "text": "Resolve the merge conflict, then run start again.",
                    "command": "git status"}
        gone, commands = [], []
        for xy, path, original in entries:
            renamed = "R" in xy and original
            target = original if renamed else path
            not_ours = target not in bootstrap_steps.BOOTSTRAP_FILES
            if not_ours or os.path.lexists(Path(env.root) / target):
                continue
            gone.append(target)
            old, new = shlex.quote(target), shlex.quote(path)  # the real names, never escaped
            if renamed:  # `git mv` also puts the index entry back
                commands.append(f"git mv -- {new} {old}")
            elif xy[0] == "D":  # gone from the index too, so a plain restore finds nothing
                commands.append(f"git restore --staged --worktree -- {old}")
            else:
                commands.append(f"git restore -- {old}")
        if not gone:
            return None
        names = ", ".join(sorted(set(gone)))
        return {"title": f"{names} deleted; the removal would not be committed",
                "text": "Restore it first, then run start again.",
                "command": "; ".join(dict.fromkeys(commands))}

    def _plan(self, env):
        """What is missing: the files to commit, the other changed files, the parts to run."""
        status, branch = self._state(env)
        paths = bootstrap_repository_reads.changed_paths(status)
        found = bootstrap_steps.BRANCH_PATTERN.match(branch)
        if not found:  # `stop` catches this first; never build a "Closes #None"
            raise StepFailed(f"Bootstrap step {PULL_REQUEST} failed: no bootstrap branch is checked out",
                             EXIT_STOPPED)
        files = bootstrap_steps.BOOTSTRAP_FILES
        own = sorted({path for path in paths if path in files})
        others = sorted({path for path in paths if path not in files})
        try:
            head, default_tip, pr_head, branch_tip = read_refs(
                env, env.default_branch, strict=True)
        except RefUnreadable as error:
            raise StepFailed(f"Bootstrap step {PULL_REQUEST} failed: {error}", EXIT_ERROR) from error
        if default_tip == NO_REF:
            raise StepFailed(f"Bootstrap step {PULL_REQUEST} failed: cannot read the tip of "
                             f"{env.default_branch} (not found)", EXIT_ERROR)
        remote = pr_head if pr_head != NO_REF else branch_tip
        return {"own": own, "others": others, "branch": branch,
                "issue": found.group(1), "default_tip": default_tip,
                "clean_constitution": CONSTITUTION_FILE in own
                and _cleaned_constitution(env) is not None,
                "commit": bool(own), "push": bool(own) or head != remote,
                "open": pr_head == NO_REF}

    def _contained(self, env, plan):
        """The files changed since the merge base with the default branch, plus the ones that
        will be committed."""
        try:
            listing = gh_git.run_git("diff", "--name-only", "-z",
                                     f"{plan['default_tip']}...HEAD", cwd=env.root).stdout
        except gh_git.CommandError as error:
            raise StepFailed(f"Bootstrap step {PULL_REQUEST} failed: cannot list the files ({error}); "
                             "run `git fetch origin` and start again", EXIT_ERROR) from error
        return sorted({path for path in listing.split("\0") if path} | set(plan["own"]))

    def commit_files(self, env, step):
        return self._plan(env)["own"]

    @staticmethod
    def _wants_notes(env):
        return bool(getattr(env.args, "review_notes", False))

    def _notes(self, env, plan):
        """The review notes when `--review-notes` was given and the pull request is still to be
        created, else None; a notes problem stops with exit 2 before anything is changed."""
        if not (self._wants_notes(env) and plan["open"]):
            return None
        try:
            return read_review_notes(env)
        except ValueError as error:
            raise StepFailed(f"Bootstrap step {PULL_REQUEST} failed: {error}", EXIT_ERROR) from error

    def invalid_values(self, env, step):
        if not self._wants_notes(env):
            return None
        plan = self._plan(env)  # its own failures keep their exit code
        try:
            self._notes(env, plan)
        except StepFailed as error:
            return str(error).removeprefix(f"Bootstrap step {PULL_REQUEST} failed: ")
        return None

    def preview(self, env, step, candidate=None):
        plan = self._plan(env)
        notes = self._notes(env, plan)
        env.session[NOTES_DIGEST_KEY] = notes.sha256 if notes is not None else None
        lines = repository_head(env)
        if plan["clean_constitution"]:
            lines.append(SYNC_IMPACT_REPORT_LINE)
        if plan["commit"]:
            lines.append(f"Will commit {printable_text(', '.join(plan['own']))} with the message "
                         f'"{COMMIT_MESSAGE}".')
        if plan["push"]:
            lines.append(f"Will push the branch with `git {' '.join(PUSH_ARGUMENTS)}`.")
        if plan["open"]:
            lines.append(f"Will open a pull request that closes #{plan['issue']}.")
        if notes is not None:
            lines.append(f"Will add these review notes from {printable_text(str(notes.path))} to the "
                         "pull request body:")
            lines.extend(f"  | {line}".rstrip() for line in notes.text.splitlines())
        elif self._wants_notes(env) and not plan["open"]:
            lines.append("The pull request already exists; the review notes are not added.")
        if plan["others"]:
            lines.append("Other changed files, not committed: "
                         f"{printable_text(', '.join(plan['others']))}")
        files = self._contained(env, plan)
        if files:
            lines.append(f"The pull request will contain: {printable_text(', '.join(files))}")
        if notes is None:
            return lines
        shown = PreviewLines(lines)
        shown.digest_lines = [*lines, f"Review notes SHA-256: {notes.sha256}"]
        return shown

    def perform(self, env, step, candidate=None):
        plan = self._plan(env)
        if not (plan["commit"] or plan["push"] or plan["open"]):
            raise StepFailed(f"Bootstrap step {PULL_REQUEST} failed: nothing to commit, push or open",
                             EXIT_STOPPED)
        notes = self._notes(env, plan)  # read again, before anything is changed
        if notes is not None and notes.sha256 != env.session.get(NOTES_DIGEST_KEY):
            raise StepFailed(f"Stopped: {PREVIEW_CHANGED}", EXIT_CHANGED)  # edited since the digest was checked
        body = f"Closes #{plan['issue']}" + (f"\n\n{notes.text}" if notes else "")
        done = []
        cleaned = _cleaned_constitution(env) if plan["clean_constitution"] else None
        if cleaned is not None:  # None: the file changed since the plan; leave it alone
            try:
                (Path(env.root) / CONSTITUTION_FILE).write_bytes(cleaned.encode("utf-8"))
            except OSError as error:
                raise StepFailed(
                    f"Bootstrap step {PULL_REQUEST} failed: cannot remove the {SYNC_IMPACT_REPORT} "
                    f"comment from {CONSTITUTION_FILE} ({error})", EXIT_ERROR) from error
        try:
            if plan["commit"]:
                files = len(plan["own"])
                env.progress(f"Committing {files} {'file' if files == 1 else 'files'}…")
                gh_git.run_git("add", "--", *plan["own"], cwd=env.root)
                gh_git.run_git("commit", "-m", COMMIT_MESSAGE, "--", *plan["own"], cwd=env.root)
                done.append("committed")
            if plan["push"]:
                env.progress("Pushing the branch…")
                gh_git.run_git(*PUSH_ARGUMENTS, cwd=env.root)
                done.append("pushed")
            if plan["open"]:
                env.progress("Opening the pull request…")
                created = gh_git.run_gh(
                    "pr", "create", "--repo", env.repo(), "--head", plan["branch"],
                    "--base", env.default_branch, "--title", COMMIT_MESSAGE,
                    "--body", body, cwd=env.root).stdout
                done.append("opened")
        except gh_git.CommandError as error:
            earlier = (f" (already {' and '.join(done)}; rerunning start does the rest)"
                       if done else "")
            raise StepFailed(f"Bootstrap step {PULL_REQUEST} failed: {failure_with_all_stderr(error)}{earlier}"
                             f"{git_credentials_hint_line(error)}", EXIT_ERROR) from error
        if plan["open"]:
            url = printable_text(created.strip())
            number = re.search(r"/pull/(\d+)$", url)
            done[-1] = ("opened pull request " + (f"#{number.group(1)} " if number else "")
                        + f"({url})")  # no "." right after the URL, which it would join
        result = ", ".join(done)
        return result[0].upper() + result[1:]
