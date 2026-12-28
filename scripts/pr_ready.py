#!/usr/bin/env python3
"""Check the mechanical parts of "ready for a pull request" on the current branch.

    python3 scripts/pr_ready.py

Changes no files (it runs `git fetch origin` and the local checks). Prints one line per check,
`ok` or `FAIL: <reason>`. Exit 0: all pass. Exit 1: a check failed. Exit 2: Git cannot run.
The review (`code-reviewer`) comes after this passes. See
`specs/019-lean-agent-instructions-with-enforced-rules/contracts/pr-ready-cli.md`.

Standard library only, besides the toolkit's own scripts.
"""

import argparse
from pathlib import Path
import subprocess
import sys

import display_text
import gh_git

MAIN_REF = "origin/main"


def run_repository_checks(root):
    """Run `repository_checks.py`; return `(exit code, its output)`."""
    result = subprocess.run([sys.executable, str(Path(root) / "scripts/repository_checks.py")],
                            cwd=root, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                            encoding="utf-8", stdin=subprocess.DEVNULL, check=False)
    return result.returncode, result.stdout


def check_committed(root, branch):
    status = gh_git.run_git("status", "--porcelain", cwd=root).stdout
    changed = [line for line in status.splitlines() if line]
    if changed:
        return (f"{len(changed)} uncommitted change(s) (`git status` lists them). Commit them "
                "(a commit needs your approval) or remove them.")


def check_up_to_date(root, branch):
    try:
        gh_git.run_git("merge-base", "--is-ancestor", MAIN_REF, "HEAD", cwd=root)
    except gh_git.CommandError as error:
        if error.returncode != 1:  # 1 is Git's "no"; anything else means it could not answer
            raise
        return (f"the branch lacks commits of {MAIN_REF}. Run `git merge {MAIN_REF}`; the merge "
                "needs approval like a commit.")


def is_ancestor(root, commit, descendant):
    """Whether `commit` is an ancestor of `descendant`; a commit not fetched here counts as not."""
    result = gh_git.run_git("merge-base", "--is-ancestor", commit, descendant,
                            cwd=root, check=False)
    return result.returncode == 0


def check_pushed(root, branch):
    if not branch:
        return "HEAD is not on a branch. Check out the branch, then push it."
    head = gh_git.run_git("rev-parse", "HEAD", cwd=root).stdout.strip()
    answer = gh_git.run_git("ls-remote", "origin", f"refs/heads/{branch}", cwd=root).stdout.strip()
    remote = answer.split()[0] if answer else None
    if remote is None:
        return f"{branch} is not pushed to origin. Push it (needs approval)."
    if remote != head:
        both = f"origin has {remote}, HEAD is {head}"
        if is_ancestor(root, remote, "HEAD"):
            return f"{both}. The branch is ahead: push it (needs approval)."
        if is_ancestor(root, "HEAD", remote):
            return f"{both}. The branch is behind origin: run `git pull --ff-only`."
        return (f"{both}. The branch and origin have diverged: merge `origin/{branch}` "
                "(needs approval like a commit), then push.")


def check_repository_checks(root, branch):
    code, output = run_repository_checks(root)
    if code == 0:
        return None
    # The last line is the failed check; unittest's own FAIL lines come before it.
    lines = [line for line in output.splitlines() if line.strip()]
    last = lines[-1] if lines else ""
    detail = last[len("FAIL: "):] if last.startswith("FAIL: ") else f"exit code {code}"
    print(display_text.printable_lines(output), file=sys.stderr)
    return f"repository_checks.py failed: {detail}"


CHECKS = (
    ("committed", check_committed),
    ("up to date with main", check_up_to_date),
    ("pushed", check_pushed),
    ("repository checks", check_repository_checks),
)


def ready(root):
    """Print one line per check; return the number of failures."""
    gh_git.run_git("fetch", "origin", cwd=root)
    branch = gh_git.run_git("branch", "--show-current", cwd=root).stdout.strip()
    if branch == "main":
        print("branch: FAIL: pr_ready checks a pull request branch; you are on main. Check out "
              "the issue's branch.")
        return 1
    failures = 0
    for name, check in CHECKS:
        reason = check(root, branch)
        if reason:
            failures += 1
        print(display_text.printable_lines(f"{name}: " + (f"FAIL: {reason}" if reason else "ok")),
              flush=True)
    return failures


def main(argv=None, root=None):
    argparse.ArgumentParser(description=__doc__.split("\n\n")[0]).parse_args(argv)
    try:
        if root is None:
            shown = gh_git.run_git("rev-parse", "--show-toplevel", cwd=Path.cwd())
            root = shown.stdout.strip()
        return 1 if ready(Path(root)) else 0
    except gh_git.CommandError as error:
        # Git's later lines often hold the remedy, so print all of its error text.
        detail = f"{error.command} failed: {error.stderr.strip()}" if error.stderr else str(error)
        print(display_text.printable_lines(f"Error: {detail}"), file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
