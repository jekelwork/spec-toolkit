"""Reading an issue's or pull request's comments, and its one "Open decisions" comment.

`open_decisions.py` writes that comment. This module only reads, so a reader (the merge check of
`autonomy_merge.py`) loads no start-work or bootstrap script. Standard library only.
"""

import json

import gh_git
from work_command_errors import CommandFailed, CommandRefused, ReadError, as_read_error

OPEN_DECISIONS_MARKER = "<!-- open-decisions -->"


def current_login():
    """The login of the user `gh` is logged in as: the Open decisions comment is theirs."""
    try:
        with as_read_error("the gh user"):
            login = gh_git.run_gh("api", "user", "--jq", ".login").stdout.strip()
    except ReadError as error:
        raise CommandFailed(f"GitHub read failed: {error}") from None
    if not login:
        raise CommandFailed("Could not read the gh user: GitHub's answer was empty")
    return login


def read_comments(api, number):
    """Read all comments of an issue or pull request from GitHub, oldest first."""
    result = gh_git.run_gh(
        "api", "--paginate", f"{api}/issues/{number}/comments?per_page=100", "--jq",
        ".[] | {id, body, author_association, login: .user.login, created_at, updated_at, html_url}",
        check=False)
    if result.returncode != 0:
        raise CommandFailed(f"Could not read the comments of #{number}: {result.stderr.strip()}")
    try:
        return [json.loads(line) for line in result.stdout.splitlines()]
    except ValueError:
        raise CommandFailed(f"Could not read the comments of #{number}: GitHub's answer was not "
                            "understood") from None


def marked_comments(comments, login, marker=OPEN_DECISIONS_MARKER):
    """The comments of `login` that start with the marker."""
    return [c for c in comments
            if c.get("login") == login and (c.get("body") or "").startswith(marker)]


def items_of(comment):
    """The items of a marked comment: its lines without the marker, trimmed at both ends."""
    lines = [line for line in comment["body"].replace("\r\n", "\n").split("\n")
             if line.strip() != OPEN_DECISIONS_MARKER]
    text = "\n".join(lines).strip()
    return text.split("\n") if text else []


def one_comment(comments, number, login):
    """The one marked comment of an issue, None when there is none; two are a refusal."""
    found = marked_comments(comments, login)
    if len(found) > 1:
        ids = " and ".join(f"comment {c['id']} (by {c.get('login') or 'unknown'})" for c in found)
        raise CommandRefused(f"#{number} has two Open decisions comments: {ids}. Delete one, then "
                             "run this again.")
    return found[0] if found else None
