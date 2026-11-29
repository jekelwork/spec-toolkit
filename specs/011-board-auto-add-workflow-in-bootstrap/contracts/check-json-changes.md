# Contract changes: `bootstrap.py check` (board workflows)

Additions to [001's check-json contract](../../001-guided-bootstrap/contracts/check-json.md) (and
to the changes 004 makes to it). One rule of that contract is replaced, as stated below. The
state values keep their meaning, so `format_version` stays **1** (spec clarification 3, research
D7).

## `details.workflows` and `details.not_listed` of the `board_workflows` step

One more key in `workflows`. Values are `true`, `false` or `null` ("not readable") as for the
existing keys. A new list, `not_listed`, names the workflows the board's list does not contain
(only "Auto-add to project" can appear); it is `[]` otherwise. A not-listed workflow shows `null`
in `workflows`, so a caller that reads only `workflows` treats it as unknown, as before.

```json
"details": {
  "workflows": {
    "Pull request linked to issue": true,
    "Auto-add sub-issues to project": true,
    "Auto-add to project": false
  },
  "not_listed": []
}
```

A caller that reads only the two existing keys keeps working.

## Step `board_workflows`: title and action by case

The decision table with every title is in [data-model.md](../data-model.md). `state` values,
`blocking` (false), `actor` (`user_web`) and the other step fields keep their values.
`action.command` stays `null`; `action.doc` stays `docs/bootstrap.md#github-settings`. The
auto-add part of an action text is:

- off: `Open the board's Workflows page (project #<n> of <owner>), edit the existing "Auto-add to
  project" workflow (do not create another), choose this repository, set the filter to
  "is:issue is:open" (not "label:bug", not pull requests) and save. Existing issues are added only
  when they are next updated.`
- not listed: `The board's list of workflows does not contain "Auto-add to project". Open the
  board's Workflows page (project #<n> of <owner>), check it, and edit or enable the existing
  workflow (do not create another) with this repository and the filter "is:issue is:open" (not
  "label:bug", not pull requests). Existing issues are added only when they are next updated.`

When both workflows need action the linked sentence comes first, then the auto-add one without
repeating "Open the board's Workflows page (project #<n> of <owner>)". When linked is on and
auto-add is off or not listed, the text ends with the Status reminder (data-model.md). When the
other workflow could not be read, the text ends with `"<name>" could not be read.`

## The rule for `done` that this replaces

001's contract states: "`board_workflows` is `done` when 'Pull request linked to issue' is
enabled", with the title `Board workflow "Pull request linked to issue" is on; check that it sets
Status to In review (the API cannot read it)` and `action` null. This feature **replaces that
rule**: `done` now needs "Pull request linked to issue" **and** "Auto-add to project" on, with the
title `Board workflows "Pull request linked to issue" and "Auto-add to project" are on; check that
the first sets Status to In review (the API cannot read it)`. The condition for `done` for this step
changes on purpose (the meaning of the state does not): a board with the linked workflow on and auto-add off used to be `done` and is
now `manual`, because a typed issue would not reach the board. `state` still means what the format
says (`done` needs nothing from the user, `manual` is a non-blocking to-do), which is why
`format_version` stays 1; callers show `title` and `action.text` as they are.

## Display text

The display-text rule in 001 (the lines about escaped text: a caller shows `title`,
`action.text` and the strings in `details` as they are and never unescapes them) applies to the new
titles and texts unchanged. Nothing here asks a caller to parse them.

## What does not change

The `result` rule itself (`_result`: blocking `todo`, `waiting` or `not_checked` is incomplete; a
`manual` step reads "complete, with manual settings open"), the step order, the other steps'
fields, `next_step`, and every field outside `details.workflows`, `details.not_listed` and the
display texts above. Two effects follow from the rule (data-model.md, "Result").
