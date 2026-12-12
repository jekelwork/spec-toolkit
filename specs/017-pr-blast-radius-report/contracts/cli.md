# Contract: `scripts/pr_blast_radius.py`

```text
python3 scripts/pr_blast_radius.py <pr-number> [--apply | --not-rated]
```

- Reads the pull request, its files, the open pull requests, issues and features through `gh`
  (`GH_TOKEN` in CI, the user's login locally), and the configuration and code of the current
  checkout, in the order of research R3.
- Without `--apply`: prints the comment it would write; writes nothing.
- With `--apply`: only when `GITHUB_ACTIONS` is `true` (FR-005); otherwise it exits 1 saying that
  only CI writes the report. It creates or updates the report comment (comment-format.md), unless
  the pull request's head moved while it ran, and logs one summary line instead of the comment.
- With `--not-rated`: only in GitHub Actions, like `--apply`; reads the pull request's head and
  replaces the report comment, if there is one and it does not already rate that head, with the
  "not rated" form. The workflow runs it
  when the main step fails, is cancelled or times out.
- Repository: `GITHUB_REPOSITORY` when set, else the `gh` default repository.
- `<pr-number>` must be a positive integer; it is the only value from outside put into API paths.

## Exit codes

| Code | Meaning |
| --- | --- |
| 0 | The comment was printed or written, or skipped because the head moved. |
| 1 | Usage error: a bad pull request number, or `--apply` or `--not-rated` outside GitHub Actions. |
| 2 | The API budget, the pull request or its files could not be read (nothing is written then), or the comment could not be written. |

A failure to read the open items for overlaps is not an exit 2: the comment says "Overlaps not
checked" and the level stands (FR-023). An invalid configuration is not an exit code either: it
makes the level high (research R4).

## Workflow

`.github/workflows/pr-blast-radius.yml` runs
`python3 scripts/pr_blast_radius.py "$PR_NUMBER" --apply` from the default branch's latest commit,
with the trigger, permissions and limits in research R2. The job never runs the head's code, and
it must never be a required check.
