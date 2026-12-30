"""The `start` action of the bootstrap_issue step: create the issue and check out its branch
(research D3).
"""

import re
import shlex

import bootstrap_origin_checks
import bootstrap_repository_reads
from bootstrap_start_preview import read_git_text, repository_head
from bootstrap_start_session import (
    EXIT_ERROR, ISSUE_STEP, StepAction, StepFailed, failure_with_all_stderr,
    git_credentials_hint_line, remote_mismatch,
)
import bootstrap_steps
from display_text import printable_text
import gh_git

ISSUE_TITLE = "CHORE: bootstrap the project"  # the title docs/bootstrap.md uses
ISSUE_BODY = (f"{bootstrap_steps.BOOTSTRAP_MARKER}\n\n"
              "Tracks the one-time bootstrap of this repository: project context, constitution, "
              "roadmap, GitHub settings and the bootstrap pull request.\n")
ISSUE_NUMBER = re.compile(r"/issues/(\d+)")


class BootstrapIssueAction(StepAction):
    """Create, develop or check out the bootstrap issue's branch (research D3)."""

    def _local_branches(self, env):
        return read_git_text(env, "branch", "--format=%(refname:short)").split()

    def _carried_over(self, env):
        status = gh_git.run_git("status", "--porcelain", "-z", "--untracked-files=all",
                                cwd=env.root).stdout
        return bootstrap_repository_reads.changed_entries(status)

    def stop(self, env, step):
        """`git fetch` and `git switch` use `origin`, `gh issue create` and `gh issue develop`
        the repository `gh` uses: they must be the same one."""
        return remote_mismatch(env, bootstrap_origin_checks.MISMATCH_ISSUE)

    def preview(self, env, step, candidate=None):
        base = env.default_branch
        if candidate is None:
            lines = [f'Will create the issue "{ISSUE_TITLE}" with the bootstrap marker, then '
                     f"develop its branch <number>-chore-bootstrap from {base} and check it out."]
        elif candidate.get("branch") is None:
            number = candidate["number"]
            lines = [f"Will develop #{number}'s branch {number}-chore-bootstrap from {base} "
                     "and check it out."]
        else:
            branch = candidate["branch"]
            quoted = shlex.quote(branch)
            fetch = "" if branch in self._local_branches(env) else (
                f"fetch it with `git fetch origin {quoted}` and ")
            lines = [f"Will {fetch}check out {printable_text(branch)} with `git switch {quoted}`."]
        lines[:0] = repository_head(env)
        entries = self._carried_over(env)
        files = bootstrap_steps.BOOTSTRAP_FILES
        untracked = [path for xy, path in entries if xy == "??" and path not in files]
        carried = [path for xy, path in entries if not (xy == "??" and path not in files)]
        if untracked:
            lines.append("Untracked files, carried over and not committed: "
                         f"{printable_text(', '.join(untracked))}.")
        if carried:
            lines.append(f"Carried over to the branch: {printable_text(', '.join(carried))}. If the "
                         "branch already commits the same files, the checkout can fail; start "
                         "never stashes.")
        return lines

    def perform(self, env, step, candidate=None):
        created = candidate is None
        if created:
            candidate = {"number": self._create(env), "branch": None}
        number, branch = candidate["number"], candidate.get("branch")
        if branch is None:
            env.progress("Creating and checking out its branch…")
            # not retried: a second `--checkout` develop could fail on the branch the first made
            gh_git.run_gh("issue", "develop", str(number), "--base", env.default_branch,
                          "--name", f"{number}-chore-bootstrap", "--checkout", "--repo",
                          env.repo(), cwd=env.root, retry=False)
            if created:
                return f"Created issue #{number} and branch {number}-chore-bootstrap"
            return f"Created branch {number}-chore-bootstrap"
        try:
            if branch not in self._local_branches(env):
                env.progress(f"Fetching {printable_text(branch)}…")
                gh_git.run_git("fetch", "origin", branch, cwd=env.root)
            env.progress(f"Checking out {printable_text(branch)}…")
            gh_git.run_git("switch", branch, cwd=env.root)
        except gh_git.CommandError as error:
            raise StepFailed(f"Bootstrap step {ISSUE_STEP} failed: {failure_with_all_stderr(error)}"
                             f"{git_credentials_hint_line(error)}", EXIT_ERROR) from error
        return f"Checked out {printable_text(branch)}"

    def _create(self, env):
        env.progress("Creating the bootstrap issue…")
        created = gh_git.run_gh("issue", "create", "--title", ISSUE_TITLE, "--body", ISSUE_BODY,
                                "--repo", env.repo(), cwd=env.root).stdout
        found = ISSUE_NUMBER.search(created)
        if not found:
            raise StepFailed(
                f"Bootstrap step {ISSUE_STEP} failed: could not read the issue number from: "
                f"{created.strip() or 'no output'}; the "
                "issue was probably created, and rerunning start finds it by its marker")
        return int(found.group(1))
