# Quickstart: validating Lean agent instructions with enforced rules

Run from the repository root. Each scenario names its Phase; run it once that Phase is merged.

## Prerequisites

- `npm ci` has run (Git hooks and Prettier available).
- `gh auth status` succeeds; a scratch pilot repository for the live scenarios.

## QS-1 (Phase 1): AGENTS.md is short and owned in part by the adopter

```bash
python3 -m unittest scripts.test_agents_md_budget scripts.test_rule_map scripts.test_agents_index
```

Expected: pass. Then add 10 lines and a `##` subsection to "Project rules" and rerun: still pass.
Add 50 words to the toolkit part: the budget test fails and prints the count. Remove a rule's lead
from `AGENTS.md` without removing its map row: the rule map test fails and names it.

## QS-2 (Phase 1): moved guard tests still guard

For each guard test retargeted in Phase 1, delete the sentence it protects from its new file and run
the test: it fails. Restore the sentence: it passes. Record each in the pull request.

## QS-3 (Phase 1): Rule change line and format checks

On a test pull request that edits `AGENTS.md` without a `**Rule change:**` line: the PR conventions
check fails. Add `**Rule change:** none`: it passes. Commit a misformatted JSON file: the pre-commit
hook reformats it; push one with `--no-verify`: the required "YAML and JSON format" check fails.
Export the template (`scripts/export_toolkit.py`): its "Project rules" section is empty and
`docs/rule-map.md` is included.

## QS-4 (Phase 2): starting work

On the pilot repository: run `start_work.py` with uncommitted changes (refused, nothing changed);
on a typed issue without a Blast radius block (refused, names `issue-block`); on a Phase issue with
an unfinished prerequisite (refused, lists blockers and the exact `--acknowledge` option); rerun
with a wrong ID set (refused) and with the printed option (branch and worktree created, recheck
printed, user assigned); rerun (refused: the branch exists); run on a spec-and-plan issue (no
Blast radius block needed, entry check runs).

## QS-5 (Phase 3): ready for a pull request

On a branch behind `main`: `pr_ready.py` fails on check 2. Merge `origin/main`, push, rerun: passes.
On the pilot, `bootstrap.py github --check` reports the missing up-to-date rule; `--apply` adds it
to the existing ruleset.

## QS-6 (Phase 4): Spec Kit checks and resuming

In a fixture: a pull request adding `plan.md` without `## Clarifications` fails Spec PR phases and
names `clarify_record.py`; one adding a `plan.md` without `## Blast radius` fails and names the
`blast-radius-plan` skill, while a typo fix in a plan that never had the section passes. Run
`clarify_record.py` twice on a spec without the section: one "None" line, second run changes
nothing; with `--spike` on another: one "Skipped" line. A `tasks.md` with an implementation task
before its test task fails `check_tasks_order.py`. Set a mandatory hook to `optional: true`:
`agent_setup.py check` fails. Run `work_status.py` on a Phase branch with an open pull request and
compare with GitHub. Run `open_decisions.py set` twice and then with an empty file: one comment,
edited, then deleted.

## QS-7 (every Phase): nothing grew back

```bash
python3 -m unittest discover -s scripts -p 'test_*.py'
python3 scripts/check_roadmap.py && python3 scripts/agent_setup.py check
```

Expected: all pass, and `docs/rule-map.md` has no `judgment` row for a rule this Phase made
checkable.
