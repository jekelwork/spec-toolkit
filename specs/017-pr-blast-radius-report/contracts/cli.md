# Contract: `scripts/pr_blast_radius.py`

```text
python3 scripts/pr_blast_radius.py <pr-number> [--apply]
```

- Reads the pull request, its files, the open pull requests, issues and features through `gh`
  (`GH_TOKEN` in CI, the user's login locally), and the configuration and code of the current
  checkout.
- Without `--apply`: prints the comment it would write; writes nothing.
- With `--apply`: creates or updates the report comment (comment-format.md), unless the pull
  request's head moved since it was read.
- Repository: `GITHUB_REPOSITORY` when set, else the `gh` default repository.

## Exit codes

| Code | Meaning |
| --- | --- |
| 0 | The comment was printed or written, or skipped because the head moved. |
| 1 | Usage error (bad pull request number). |
| 2 | The pull request or its files could not be read, or the comment could not be written. |

A failure to read the open items for overlaps is not an exit 2: the comment says "Overlaps not
checked" and the level stands (FR-018). An invalid configuration is not an exit code either: it
makes the level high (research R4).

## Workflow

`.github/workflows/pr-blast-radius.yml` runs
`python3 scripts/pr_blast_radius.py "$PR_NUMBER" --apply` from the base commit, with the
permissions and trigger in research R2. The job never runs on the head's code.
