# Contract: work_status.py and open_decisions.py

## work_status.py

```bash
python3 scripts/work_status.py [--json]
```

Read-only. For the current branch prints: the branch and its issue (number, title, state), the open
pull request for the branch (number, state of checks), the items of the issue's "Open decisions"
comment, `git status --short`, and for a Phase branch the unchecked `T###` lines of the feature's
`tasks.md`. Missing parts are printed as "none". Comment text is read only from `OWNER`, `MEMBER`
or `COLLABORATOR` authors and printed as quoted data. Exit 0, or 2 when Git or GitHub cannot be
read.

## open_decisions.py

```bash
python3 scripts/open_decisions.py set ISSUE --file ITEMS.md
python3 scripts/open_decisions.py show ISSUE
```

- `set`: creates the comment marked `<!-- open-decisions -->` with the file's lines, or edits the
  existing one (by an `OWNER`, `MEMBER` or `COLLABORATOR`) in place; an empty file deletes the
  comment.
- `show`: prints the current items.
- A second comment with the marker is never created; when two exist, the command refuses and names
  both.
