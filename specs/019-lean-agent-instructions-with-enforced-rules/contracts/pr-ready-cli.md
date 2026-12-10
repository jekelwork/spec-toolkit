# Contract: pr_ready.py

```bash
python3 scripts/pr_ready.py
```

Changes no files (it runs `git fetch origin` and the local checks). Runs on the current branch and
prints one line per check, `ok` or `FAIL: <reason>`:

1. Nothing uncommitted.
2. The branch contains `origin/main`; on failure says `git merge origin/main` and that the merge
   needs approval like a commit.
3. The remote branch exists and equals local `HEAD`; on failure shows both commits.
4. `python3 scripts/repository_checks.py` passes (the same command list the "Repository tools" job
   runs); on failure names the check.

Exit 0 when all pass, 1 when any fails, 2 when Git cannot run. The `open-pull-request` skill runs
the review after this passes.

## repository_checks.py

```bash
python3 scripts/repository_checks.py
```

Runs the Repository tools command list in order and stops at the first failure, naming it. The
Toolkit workflow's "Repository tools" job calls it, so the list exists once. Template-only steps run
only with `--template` (the job passes it when `is_template` is true); the secret-scanner test is
reported as skipped when Node is missing.

## Ruleset

The ruleset `bootstrap_github.py` writes requires branches to be up to date
(`strict_required_status_checks_policy: true`). For an existing ruleset, `--apply` turns it on and
`--check` reports it as drift; `--allow-weaken` never turns it off.
