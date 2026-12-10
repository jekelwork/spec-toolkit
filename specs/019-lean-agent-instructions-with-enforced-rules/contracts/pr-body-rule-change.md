# Contract: the "Rule change" line

The pull request template gains, in the Merge danger section:

```markdown
**Rule change:** none | check - <enforcer> | prose - <why no check can enforce it>
```

- **Forms**: `none` (wording only, no rule changes); `check -` and the enforcer of the new or
  changed rule; `prose -` and why no check can enforce it. Text after the dash is required. The
  unfilled template line and `<...>` placeholders fail.
- **When it applies**: the changed files include `AGENTS.md`, `agent-definitions/**`, a skill in
  `.agents/skills/**` that Spec Kit did not generate (vendored skills included), `docs/rule-map.md`,
  or a file named in the Where column of `docs/rule-map.md` (read from the base commit). Otherwise
  the check passes as not applicable. The bootstrap pull request is exempt.
- **Command**: `python3 scripts/pr_conventions.py check-rule-change BRANCH --body-file FILE
  --changed-paths-file FILE`. Exit 0 pass or not applicable, 1 fail. Fixed messages that never
  echo the body or file names.
- **Workflow step** (PR conventions): runs the base commit's code without the GitHub token, reads
  the body and the changed paths from files under `$RUNNER_TEMP`, runs with `if: always()`, and
  fails closed when the pull request reports more changed files than the files API returned.
