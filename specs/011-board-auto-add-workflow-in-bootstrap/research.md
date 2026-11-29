# Research: Board auto-add workflow in bootstrap

Decisions for the plan. Each has the decision, why, and what was rejected. Code references are to
the repository as it is when this plan is written; entry 004 changes some of them (D10).

## D1: One read, one more name

**Decision**: add `"Auto-add to project"` to `BOARD_WORKFLOWS` in `scripts/bootstrap_github.py`.
`load_board_workflows` then returns three keys (`True`, `False`, or `None` for a non-boolean
`enabled` or any error), from the same GraphQL query as today (`workflows(first: 20) { nodes {
name enabled } }`). A successful read whose list lacks "Auto-add to project" returns a distinct
marker for that key (a module constant, not `None`), so the step can tell "not listed" from a read
error (spec clarification 4).

**Why**: the function already turns every failure into `None` for every key ("D6: any error makes
the whole result None on purpose") and ignores names it does not look for. The query already
returns every workflow of the board, so no new call is needed in `check`.

**Rejected**: a second query for the new workflow (a second round trip for data the first call
already returns); a separate function (two readers to keep in step).

**Check**: a configured board has 7 built-in workflows and the earlier pilot recorded 6, so
`first: 20` still covers them. A test with 20 nodes where the wanted name is last guards the limit
(a board past 20 would read the name as not listed, a manual to-do to check it, which is safe).
The first Phase 1 task records a read of a brand-new board (never configured, then off after a
toggle) and updates this decision from it, and records the list in `PILOT_WORKFLOWS` as returned; the
`FakeGitHub` and `workflows_world` defaults add "Auto-add to project" as on separately, and tests
that pass explicit states add the key, so the positional `start` assertions stay as they are: the existing fixture
has no "Auto-add to project" entry, while a configured board can return it (this repository's board returns `enabled: true`).

## D2: Which workflows need action

**Decision**: a constant of the workflows that can make the step a to-do: "Pull request linked to
issue" and "Auto-add to project". "Auto-add sub-issues to project" stays in `details.workflows`
only (spec FR-008).

**Why**: keeps the existing rule for the sub-issues workflow and makes the set the step reasons
about explicit and testable.

## D3: The step's decision table (extend, not add)

**Decision** (spec clarifications 1 and 2): `detect_board_workflows` returns one step,
`board_workflows`, by this table (full version in [data-model.md](data-model.md)):

1. any workflow that needs action is known off, or auto-add is not listed: `manual`, with the
   title and action naming each one; if another one could not be read, the action says so;
2. none off or not listed, at least one that needs action unreadable (a genuine read error):
   `not_checked`, the title naming the unreadable ones;
3. both on: `done`, with the title saying both are on and that the Status of the linked workflow
   cannot be read (the existing reminder).

**Why**: one board visit, no new step id, and a known-off workflow is never hidden by an unreadable
one. A board that lacks the workflow in its list is a `manual` to-do (open Workflows, check it), because
a brand-new board may not list the workflow and "fix the cause" is something the adopter cannot
act on. Only a genuine read error is `not_checked`; linked on with auto-add unreadable therefore
leaves `done` (and loses the Status reminder, which is otherwise kept by appending it to the action
text of the on/off and on/not-listed rows) until the read works, which keeps `result` at
`complete` because `_result` ignores a non-blocking `not_checked`.

**Rejected**: a new step (spec clarification 1); "not checked wins" (hides a known-off workflow).

## D4: Wording of the manual step

**Decision**: the action text for the new workflow is one sentence that fits the existing
`action.text` field: open the board's Workflows page, edit the existing "Auto-add to project"
workflow (never create another: a free plan limits the number), choose this repository, set the
filter `is:issue is:open` (drop `label:bug`, and change `is:issue,pr` to `is:issue`), and note that
existing issues are added only when they are next updated. `action.command` stays `null` and
`action.doc` points to the existing GitHub-settings section.

**Why**: matches the facts the documentation already states, uses the existing field shape, and
does not claim to have read the filter.

## D5: A workflow that is on

**Decision**: when "Auto-add to project" is on, nothing is asked and nothing claims the filter is
right. The `done` title says both workflows are on. The guide does not ask the adopter to check the
filter (unlike the Status reminder), because that would turn every healthy board into a question;
the filter is checked only when the adopter enables it.

**Rejected**: a "check the filter" reminder like the Status one (more noise; spec FR-004 only asks
not to claim it is right).

## D6: `bootstrap.py github` reads and prints, exit codes unchanged

**Decision**: `run_github` reads the three workflows once with `load_board_workflows` after the plan
is read, and prints one line for "Auto-add to project" (state, plus the to-do when it is off or not
listed), starting with `Board workflow "Auto-add to project":`, not `Manual step`. It reads three
workflows but reports only auto-add: the linked workflow's manual line stays unconditional because
its Status cannot be read. `GitHubSettingsAction` in `bootstrap_start.py` reuses `run_github` and
keeps only lines outside the prefixes `Manual step` and `Board credential:` in its preview, which
feeds the confirm digest, so the new prefix is added to that filter and the lines are printed
after the apply instead; the digest then cannot change when the workflow is toggled between the
preview and the confirm. The placement in each mode is in the contract. It does not change
`plan.lines`, so it is not drift: `--check` exits 0 when only a board workflow is off, as for the existing manual step
(`test_manual_step_is_not_drift`). Exact lines are in [contracts/github-output.md](contracts/github-output.md).

**Why**: the repository's CI "Ruleset check" runs `github --check`; making a board setting an
exit-1 condition would fail that job for a setting the check cannot fix.

**Cost**: one extra GraphQL call in `github`; tests that use strict scripted runners add it.

**Rejected**: printing only in `check` (spec FR-001 names both commands); exit 1 on an off workflow.

## D7: `check --json` and the format version

**Decision** (spec clarification 3): `details.workflows` gains the key `"Auto-add to project"` and
`details.not_listed` is added; the `done` and `manual` titles change as display text; no field is
removed or changes meaning, so `format_version` stays 1. The 001 rule that `done` means the linked
workflow is on is replaced (auto-add must also be on); the contract note says so outright. Contract note: [contracts/check-json-changes.md](contracts/check-json-changes.md).

**Why**: the 001 contract rule ("raise only when a field is removed or its meaning changes"),
already applied for 004's additions.

**Check**: the step's `state` keeps its meaning (`manual` is a to-do). A report that was
`complete` can now read "complete, with manual settings open" on a board that has the workflow
off; that is the intended effect, not a change of meaning.

**Places that quote the changed text** (all updated in Phase 1, FR-016; the existing manual line
is not among them, FR-017): `docs/bootstrap.md` (the sentence saying the engine does not report
this workflow yet, the `details` row, the quoted `done` title); `scripts/README.md` (the same
sentence); `.agents/skills/bootstrap-guide/SKILL.md` (the quoted `done` title); the tests
`test_bootstrap_steps.py` (the `done` title) and `test_bootstrap_guide_safety.py` (the same
title, in its Machine-readable status phrases). The two documentation sentences also name this
repository's roadmap entry, against constitution VI; replacing them removes that.

## D8: The guide's text and its guards

**Decision**: edit the existing `manual` paragraph of the "Board settings" section of `SKILL.md`,
which says `manual` means "Pull request linked to issue", so that it branches on
`details.workflows` (and `details.not_listed`): the linked instruction only when that workflow is
`false`, and add one short paragraph (about 100 words) for auto-add. Guards: (a) the reference test (`test_bootstrap_guide_skill.py`) already checks that
commands, files and doc anchors named in the skill exist; the paragraph uses only the existing
`board_workflows` id, `python3 scripts/bootstrap.py check --json` and the GitHub-settings anchor;
(b) `test_bootstrap_guide_safety.py` gets phrases the paragraph must keep (the filter
`is:issue is:open`, "edit the existing workflow", "never create", "reply when done", re-check) and
a guard that the linked-workflow instruction is conditional on that workflow being the one that
is off, and a guard that the Status check fires whenever that workflow is `true` (state `done`, or
`manual` with it on), not only on `done`;
(c) the constitution's rule for guard tests: show each failing with the paragraph removed.

**Why**: the guide's conversational behaviour cannot be unit-tested (001 clarification), so text
guards plus a recorded walkthrough are the accepted way.

**Size**: entry 004 requires the always-loaded `SKILL.md` to shrink to half of its baseline words
by its Phase 3, so the paragraph stays short and self-contained so that 004's split can move it
with the rest of "Board settings".

## D9: The sync and an Epic added first (FR-013)

**Decision**: the sync already treats "already on the project" as success when adding an issue
(the tolerance in `scripts/project_board.py` is generic, not specific to sub-issues), and
`ensure_project_item` in `scripts/sync-roadmap-issues.py` looks the item up before adding. The
fake's `auto_add_sub_issues` models only sub-issues after their Epic and `pending_auto_adds` only
late visibility, so neither models an Epic or planning issue that auto-add put on the board first.
The direct way is to seed the project items (`fake.add_issue(...)`, as in
`scripts/test_project_board.py`, optionally with `hidden_items`). Tests in
`scripts/test_sync_roadmap_issues.py` and `scripts/test_project_board.py` cover both paths: the
item already visible, and the add refused as "already in the project" and then visible; each
asserts the sync sets the item's order and Status. If the test shows a gap, the fix
goes in the same Phase; otherwise only the test is added.

**Why**: with the recommended filter the workflow adds every new issue, so the case becomes
common; the existing tolerance was written for sub-issues only.

## D10: Seams and what depends on entry 004

**Builds on (today)**: `BOARD_WORKFLOWS` and `load_board_workflows` (`bootstrap_github.py`);
`detect_board_workflows` and the `board_workflows` definition (`bootstrap_steps.py`); the manual
line printed by `run_github`; `GitHubSettingsAction` in `bootstrap_start.py`; the "Board
settings" section of `SKILL.md`; the 001 `check --json`
contract and 004's additions to it.

**Re-check when 004's Phase 2 lands** (it refactors `bootstrap.py` and its modules and adds
`--report-exit`, `commands` and `steps[].skill_call`):

- whether the three functions above moved or were renamed (update the plan's file list);
- whether `commands.user_only` or `agent_after_yes` need no entry for this step (the step has no
  command, so none is expected);
- whether the fakes (`FakeGitHub`, `workflows_world`) changed shape.

**Re-check when 004's Phase 3 lands** (it splits `SKILL.md` into a core and `references/`): where
"Board settings" lives (probably `references/board.md`; entry 004's size budget counts only the
core file, so the paragraph does not touch it) and which test reads which file, so the phrase
guards follow the paragraph.

**Out of scope here**: a scenario for the new step in the evaluation harness; setting or
verifying the workflow; credentials. Entry 012's evaluation baseline may be affected: its scenario
fixtures can contain the `check --json` titles and `github` lines that change here. This feature
does not run that comparison; entry 012 updates the fixtures (deliberately out of scope).

**More Epics on the board**: with auto-add on, the sync's "already in project ... not visible yet;
rerun the sync" exit (`scripts/project_board.py`) may show up more often; a troubleshooting line is
not part of this feature.
