"""Idempotent comments for GitHub issue synchronization."""

import json

import gh_git


def ensure_issue_comment(api, issue_number, comment, marker, apply):
    """Post an issue comment once, even when a later close request must be retried."""
    if not apply:
        print(f"[dry-run] comment on #{issue_number}: {comment}")
        return True

    output = gh_git.run_gh(
        "api",
        "--paginate",
        f"{api}/issues/{issue_number}/comments?per_page=100",
        "--jq",
        ".[] | {body}",
        what=f"the comments of #{issue_number}",
    ).stdout
    comments = [json.loads(line).get("body", "") for line in output.splitlines()]
    if any(marker in body or comment == body.strip() for body in comments):
        return False

    gh_git.run_gh(
        "api",
        "-X",
        "POST",
        f"{api}/issues/{issue_number}/comments",
        "-f",
        f"body={comment}\n\n{marker}",
        what=f"commenting on #{issue_number}",
    )
    return True
