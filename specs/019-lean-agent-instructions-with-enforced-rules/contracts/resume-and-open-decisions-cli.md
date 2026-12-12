# Contract: work_status.py and open_decisions.py

## work_status.py

```bash
python3 scripts/work_status.py [--json]
```

Read-only. For the current branch prints: the branch and its issue (number, title, state), the open
pull request for the branch (number, state of checks), the items of the issue's "Open decisions"
comment, `git status --short`, and for a Phase branch the unchecked `T###` lines of the feature's
`tasks.md`. Missing parts are printed as "none". The items come only from the Open decisions
comment defined below and are printed as quoted data. Exit 0; 1 when `origin` and `gh` name
different repositories; 2 when Git or GitHub cannot be read.

## open_decisions.py

```bash
python3 scripts/open_decisions.py set ISSUE --file ITEMS.md
python3 scripts/open_decisions.py show ISSUE
```

- The Open decisions comment is the one whose body starts with `<!-- open-decisions -->` and that
  was written by the user `gh` is logged in as. Other comments are ignored.
- `set`: creates that comment with the file's lines, or edits it in place; an empty file deletes
  it. The file may be at most 64 KB.
- `show`: prints the current items.
- A second comment is never created; when two such comments exist, the command refuses and names
  both. Exit 0; 1 refused (including `origin` and `gh` naming different repositories); 2 when Git
  or GitHub cannot be read.
