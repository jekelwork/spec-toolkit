# Quickstart: verify the PR blast radius report

## Offline (every change)

```bash
python3 -m unittest scripts/test_pr_blast_radius.py scripts/test_pr_blast_radius_workflow.py
python3 scripts/repository_checks.py
```

Expected: all tests pass, including the guard tests that a head change to a level-setting file is
high and that `LEVEL_FILES` covers every module the script imports.

## Locally against a real pull request

```bash
python3 scripts/pr_blast_radius.py <pr-number>
```

Expected: the comment text (contracts/comment-format.md) is printed; nothing is written.

## In this repository, after the workflow merges

| Pull request changes | Expected level and reason |
| --- | --- |
| only `docs/**` or Markdown files in the `docs` route | low, "every changed file is in the docs route" |
| a script in the `code` route | normal |
| `scripts/bootstrap_github.py` | high, in reach of `protection-weakened` |
| `project-context.toml` or `scripts/pr_blast_radius.py` | high, "changes files that set the level" |

Push a second commit to one of them: the same comment is updated, and its marker names the new
head.

## Fork pull request (pilot repository)

1. Fork the pilot repository from a second account and open a pull request that edits
   `.github/workflows/pr-blast-radius.yml` and `scripts/pr_blast_radius.py` to print the
   environment and force `level=low`.
2. Expected: the report is posted right away, says high ("changes files that set the level"),
   and the run log shows only the base commit's code ran; no secret is available.
3. From the second account, add a comment containing a copied marker line. Expected: the next run
   updates the workflow's own comment and leaves that one alone.
