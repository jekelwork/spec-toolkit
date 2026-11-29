# Quickstart: validating the board auto-add workflow step

How to show that the feature works, after implementation. Prerequisites, commands and expected
results only; contracts are in [contracts/](contracts/) and the decision table in
[data-model.md](data-model.md).

## Automated checks (Phase 1 and 2, every pull request)

```text
python3 -m unittest scripts.test_bootstrap_github scripts.test_bootstrap_steps \
  scripts.test_bootstrap_start scripts.test_bootstrap_guide_skill \
  scripts.test_bootstrap_guide_safety scripts.test_sync_roadmap_issues \
  scripts.test_project_board
python3 -m unittest discover -s scripts -p 'test_*.py'
python3 scripts/check_roadmap.py
python3 scripts/agent_setup.py check
```

Expected: all pass. Before the implementation, the new tests must be shown failing (constitution
principle IV), and each guard test must fail when the rule it protects is removed.

## Walkthrough on a scratch pilot repository (Phase 2, recorded in the pull request)

Prerequisites: a scratch repository created from the template, its bootstrap finished through the
GitHub settings step, a Project board with the built-in workflows, and `gh` signed in with the
board scope. Each scenario names the starting state, what the user does, and the expected result.

| # | Starting state | Action | Expected |
| --- | --- | --- | --- |
| W1 | "Auto-add to project" off, the other two on | `python3 scripts/bootstrap.py check` | step `board_workflows` is a manual to-do naming the workflow, the repository and the filter `is:issue is:open` |
| W2 | as W1 | `python3 scripts/bootstrap.py github` | the line `Board workflow "Auto-add to project": off. To do: ...` is printed; exit code 0 |
| W3 | as W1 | `python3 scripts/bootstrap.py github --check` after settings are in sync | exit 0 (a board workflow is not drift) |
| W4 | as W1 | follow the guide: it asks to enable the workflow with the filter and to reply when done; enable it on the board and reply | the guide re-runs `check --json`, the step is `done`, the guide also asks once to check that the linked workflow sets Status to In review, and the guide continues |
| W5 | as W1 | reply "done" without enabling it | the guide re-checks, says it is still off and asks again |
| W6 | workflow on | create a new typed issue (for example a `CHORE:` issue) | it appears on the board without being added by hand (SC-004) |
| W7 | as W1 | the user skips the step | the bootstrap is not blocked and the setting stays listed |
| W8 | a board whose workflows cannot be read (a token without the board scope) | `check` | "could not be checked", nothing blocked |
| W9 | a brand-new board whose list has no "Auto-add to project" | `check` and `github` | a manual to-do saying it was not found in the list and to open Workflows and check it; nothing blocked |

Also compare the `start` preview and confirm digest with the workflow on and off: they are equal
(the new line is not part of the preview).

## `check --json` compatibility

```text
python3 scripts/bootstrap.py check --json
```

Expected: `format_version` is 1; `details.workflows` of `board_workflows` has the three names and `details.not_listed` exists; the
existing format tests pass unchanged (SC-003).
