# Data Model: Board auto-add workflow in bootstrap

No stored data. The feature adds one value to an existing read and one rule to an existing step.

## Board workflow (read)

| Field | Meaning                                                                                                                                                  |
| ----- | -------------------------------------------------------------------------------------------------------------------------------------------------------- |
| name  | One of the three names the toolkit asks for: `Pull request linked to issue`, `Auto-add sub-issues to project`, `Auto-add to project`                     |
| state | `true` (on), `false` (off), `null` (not readable: error, no board, or `enabled` not a boolean), or, for `Auto-add to project` only, "not listed" (below) |

"Not listed": the read succeeded but the board's list does not contain the name "Auto-add to
project" (a brand-new board may not list it until it is configured; the first Phase 1 task records
what GitHub returns). `load_board_workflows` marks it with a distinct value (a module constant,
not `None`), so the step can tell it from a read error, where every key is `None`. The name of
"Pull request linked to issue" missing from a successful read stays `None`, as today.

The toolkit never reads a workflow's repository, filter or Status setting, and never writes any
workflow (spec FR-011).

## Which workflows need action

| Workflow                       | Needs action when                | Effect                                       |
| ------------------------------ | -------------------------------- | -------------------------------------------- |
| Pull request linked to issue   | off (unchanged)                  | `board_workflows` is `manual`                |
| Auto-add to project            | off or not listed (new)          | `board_workflows` is `manual`                |
| Auto-add sub-issues to project | never (unchanged)                | reported in `details.workflows` only (FR-008) |

## The `board_workflows` step: decision table

Inputs: the state of the linked workflow (on, off, unreadable) and of auto-add (on, off, not
listed, unreadable). `manual` when any workflow that needs action is known off or not listed;
`not_checked` only when none is, and one is unreadable; `done` when both are on.

| Linked     | Auto-add     | Result        | Title                                                                                                                            |
| ---------- | ------------ | ------------- | -------------------------------------------------------------------------------------------------------------------------------- |
| on         | on           | `done`        | `Board workflows "Pull request linked to issue" and "Auto-add to project" are on; check that the first sets Status to In review (the API cannot read it)` |
| off        | on           | `manual`      | `Board workflow "Pull request linked to issue" is off` (unchanged)                                                               |
| on         | off          | `manual`      | `Board workflow "Auto-add to project" is off`                                                                                    |
| off        | off          | `manual`      | `Board workflows "Pull request linked to issue" and "Auto-add to project" are off`                                               |
| on         | not listed   | `manual`      | `Board workflow "Auto-add to project" was not found in the board's list`                                                         |
| off        | not listed   | `manual`      | `Board workflow "Pull request linked to issue" is off and "Auto-add to project" was not found in the board's list`               |
| off        | unreadable   | `manual`      | `Board workflow "Pull request linked to issue" is off` (unchanged), the action adds `"Auto-add to project" could not be read.`  |
| unreadable | off          | `manual`      | `Board workflow "Auto-add to project" is off`, the action adds `"Pull request linked to issue" could not be read.`              |
| unreadable | not listed   | `manual`      | `Board workflow "Auto-add to project" was not found in the board's list`, the action adds `"Pull request linked to issue" could not be read.` |
| on         | unreadable   | `not_checked` | `Board workflows could not be checked: the "Auto-add to project" workflow could not be read`                                     |
| unreadable | on           | `not_checked` | `Board workflows could not be checked: the "Pull request linked to issue" workflow could not be read` (as today)                 |
| unreadable | unreadable   | `not_checked` | `Board workflows could not be checked: the "Pull request linked to issue" and "Auto-add to project" workflows could not be read` |

In every row where linked is on and auto-add is off or not listed, the action text ends with the
Status reminder `Also check that "Pull request linked to issue" sets Status to In review (the API cannot read it).`, so the reminder that only the `done` title carried is not lost
(clarification 4); the guide's Status check therefore also fires for these rows. It is not carried
when auto-add is unreadable (`not_checked`), which is the one case where the reminder waits for a
successful read.

The whole-read error (the query fails, so every key is `None`) is the last row. A board context
that cannot be read at all keeps today's title `Board workflows could not be checked: <first line
of the error>`. The `manual` actions are in [contracts/check-json-changes.md](contracts/check-json-changes.md).
"Not listed" is a `manual` to-do because the adopter can act on it (open Workflows, check, enable);
it never reads "fix the cause". "Not listed" needs a successful read with a non-null project and a
`workflows.nodes` list that lacks the name; a null project or null `workflows` is a read error
(every key `None`), and a test covers it.

`state` values, `blocking: false`, `actor: user_web`, `needs_decision: false` and the other step
fields do not change. `details.workflows` always lists all three workflows.

## Format

`details.workflows` gains the key `Auto-add to project`; a "not listed" workflow shows `null`
there, and a new list `details.not_listed` names such workflows (an empty list otherwise), so a
caller can tell it from a read error. No key is removed or renamed; `format_version` stays 1. See
[contracts/check-json-changes.md](contracts/check-json-changes.md).

## Result

The overall `result` changes in two cases, both through rules that already exist:

- auto-add off or not listed (the step becomes a non-blocking `manual`): `complete` becomes
  `complete_with_manual_settings`;
- linked on and auto-add unreadable: the step goes from `done` to `not_checked`, but `_result`
  (`scripts/bootstrap_steps.py`) counts only blocking `not_checked` steps, so `result` stays
  `complete`.
