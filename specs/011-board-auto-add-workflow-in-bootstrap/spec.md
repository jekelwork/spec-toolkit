# Feature Specification: Board auto-add workflow in bootstrap

**Feature Branch**: `155-spec-011-create-and-approve-spec-and-plan`

**Created**: 2026-11-29

**Status**: Draft

**Input**: `ROADMAP.md` entry 011; user description: "SPECIFY_FEATURE_DIRECTORY=specs/011-board-auto-add-workflow-in-bootstrap — ROADMAP.md entry 011 (Board auto-add workflow in bootstrap): make `bootstrap.py github` and `check --json` report the board's \"Auto-add to project\" workflow (on, off or not readable) and, when it is off, give a manual step to enable it for this repository with the filter `is:issue is:open` (no `label:bug`, no pull requests); the `bootstrap-guide` skill asks the user to do this and confirm; tests for the engine, the `check --json` format and the guide. Out of scope: setting the workflow through the API, reading or verifying its repository and filter, the documentation, board credentials, other board workflows."

## Clarifications

### Session 2026-11-29

- Q: Should the "Auto-add to project" check be added to the existing board-workflows step, or become a new, separate step? → A: Extend the existing board-workflows step: one step covers every board workflow that needs action, with one visit to the board's Workflows page, no new step in the machine-readable output, and the new state added next to the existing workflow states.
- Q: When one board workflow is known to be off but the other cannot be read, what does the single board-workflows step report? → A: A manual to-do for the one that is off, and the output also says which workflow could not be read; "could not be checked" only when no workflow is known to be off.
- Q: Should the machine-readable output's format version stay at 1? → A: Yes. The new workflow's state is an added field and the step keeps its meaning (a manual to-do stays a manual to-do), so by the existing rule (raise the version only when a field is removed or its meaning changes) the version does not change, and callers written for version 1 keep working.
- Q: When the board does not list the "Auto-add to project" workflow at all (as a brand-new board may), what does the step report? → A: A manual to-do with its own wording (the workflow was not found in the board's list; open Workflows and check it) and the same enable instruction; this case is never a dead-end "fix the cause" message, and the reminder to check the Status of "Pull request linked to issue" is kept. A genuine read error (no access, an answer that cannot be understood) stays "could not be checked" / not readable.
- Q: What happens to the documentation sentences this feature makes false (the sentences saying the engine does not report this workflow yet)? → A: This feature updates them; a requirement covers it. The how-to documentation for enabling the workflow stays out of scope, and the roadmap entry is not amended.
- Q: Does the existing manual line for the "Pull request linked to issue" workflow change its wording? → A: No. It is left untouched in this feature; any wording change is a separate chore.
- Q: Which status wins when both auto-add workflows ("Pull request linked to issue" and "Auto-add to project") are off? → A: Neither competes: both off gives one manual to-do that names both. The "Auto-add sub-issues to project" workflow never competes for the status either, because it is information only.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Learn that typed issues will not reach the board (Priority: P1)

An adopter bootstraps a project and gets a Project board. The board's built-in "Auto-add to project" workflow is off, so every typed issue they create later (`SPEC:`, `CI:`, `DOCS:`, `FIX:`, `CHORE:`, `REFACTOR:`, `TEST:`) is missing from the board until someone adds it by hand. Today nothing in the bootstrap output says so. The adopter runs `bootstrap.py github` (or `check`) and is told that the workflow is off, and exactly what to switch on.

**Why this priority**: This is the whole point of the feature. Without it the board silently misses work, and the adopter finds out only after issues are lost from view.

**Independent Test**: Run `bootstrap.py github` and `check` against a board whose "Auto-add to project" workflow is off. The output lists a manual step that names the workflow, where to find it, the repository to choose and the filter to use. Switch the workflow on and run again; the step is gone.

**Acceptance Scenarios**:

1. **Given** a board whose "Auto-add to project" workflow is off, **When** the adopter runs `bootstrap.py github`, **Then** the output lists a manual step to enable it for this repository with the filter `is:issue is:open`, without `label:bug` and without pull requests.
2. **Given** the same board, **When** the adopter runs `bootstrap.py check`, **Then** the board workflows step is reported as a manual to-do and names the same action.
3. **Given** a board whose "Auto-add to project" workflow is on, **When** the adopter runs either command, **Then** no manual step is listed for it and the report says it is on.
4. **Given** a board whose workflows cannot be read (no access, or an answer that cannot be understood), **When** the adopter runs either command, **Then** the report says the state could not be read, gives no manual step for it, and nothing is blocked.
5. **Given** a board whose list of workflows does not contain "Auto-add to project" (as a brand-new board may), **When** the adopter runs either command, **Then** the output gives a manual to-do that says the workflow was not found in the list and asks the adopter to open Workflows, check it and enable it with the same filter, and nothing is blocked.

---

### User Story 2 - The guide asks the adopter to enable it and confirm (Priority: P2)

An adopter bootstraps through the `bootstrap-guide` skill in their coding agent. When the board's "Auto-add to project" workflow is off, the guide tells the adopter in plain words what to do on the board (open its Workflows page, edit the existing "Auto-add to project" workflow, choose this repository, set the filter), asks them to confirm when it is done, and then checks the board again.

**Why this priority**: Most adopters bootstrap through the guide, not by reading command output. The step only helps if the guide actually asks for it.

**Independent Test**: Walk the guide on a scratch pilot repository whose board has the workflow off. The guide asks for the step, accepts the adopter's confirmation, re-checks, and moves on once the report shows the workflow on.

**Acceptance Scenarios**:

1. **Given** the workflow is off, **When** the guide reaches the board settings, **Then** it asks the adopter to enable it with the filter `is:issue is:open` and to reply when done.
2. **Given** the adopter replies that it is done, **When** the guide re-checks and the workflow is on, **Then** the guide reports it as done and continues.
3. **Given** the adopter replies that it is done but the workflow is still off, **When** the guide re-checks, **Then** it says so and asks again instead of pretending it is done.
4. **Given** the adopter chooses to skip it, **When** the guide continues, **Then** the bootstrap is not blocked and the open setting stays listed as a manual setting still open.

---

### User Story 3 - Tools and agents read the state without breaking (Priority: P3)

A coding agent or script reads `bootstrap.py check --json` to decide what to tell the adopter. The output carries the new workflow's state next to the existing board workflows, so a caller can tell on, off and not readable apart. Callers written before this feature keep working unchanged.

**Why this priority**: The machine-readable format is a shared contract; the feature must add to it without breaking existing callers.

**Independent Test**: Run `check --json` with the workflow on, off and unreadable and compare each result with the format's documented fields. Run the existing format tests unchanged.

**Acceptance Scenarios**:

1. **Given** any board state, **When** a caller reads `check --json`, **Then** the new workflow appears with its state (on, off, not readable, or not listed) in the same place as the other board workflows.
2. **Given** a caller written for the format as it is today, **When** it reads the new output, **Then** every field it already uses is present with the same meaning.

---

### Edge Cases

- **Both board workflows off:** when "Pull request linked to issue" and "Auto-add to project" are both off, the adopter gets one board to-do that names each workflow that is off, not two separate stops.
- **One workflow off, another not readable:** the adopter still gets the to-do for the one that is off, and the output names the workflow that could not be read; the step reads "could not be checked" only when no workflow is known to be off.
- **Workflow not in the board's list:** a board that does not list "Auto-add to project" gives a manual to-do with its own wording (not found; open Workflows and check it) and the same enable instruction, and the Status reminder for "Pull request linked to issue" is kept; it is never a dead-end "fix the cause" message.
- **Only the sub-issues workflow differs:** the existing "Auto-add sub-issues to project" workflow stays information only and never causes a to-do.
- **Free-plan limit on auto-add workflows:** a project on a free plan can have only a limited number of auto-add workflows. The step tells the adopter to edit the existing "Auto-add to project" workflow and never to create another one.
- **Workflow on but with another filter:** the engine cannot read the workflow's repository or filter. When the workflow is on, the report says only that it is on and never claims the filter is right.
- **Existing issues:** enabling the workflow does not add existing issues all at once; each is added only when it is next updated. The step says so, so the adopter is not surprised by a board that stays partly empty.
- **Epics and planning issues:** with the recommended filter the workflow also adds Epics, planning issues and Phase issues. The roadmap sync must keep working when auto-add has already put an Epic on the board before the sync sets its roadmap order, treating "already on the project" as success.
- **Board unreadable or no board yet:** the report says the state could not be checked and does not block the flow.
- **Re-running after the adopter enabled it:** the step disappears at the next run; nothing is remembered between runs.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: `bootstrap.py github` and `bootstrap.py check` MUST report whether the board's "Auto-add to project" workflow is on, off, not readable (a read error) or not listed (the board's list does not contain it).
- **FR-002**: When the workflow is off, the output MUST give a manual step that names the workflow, says to open the board's Workflows page and edit the existing workflow, and gives the repository to choose (this repository) and the filter `is:issue is:open` (no `label:bug`, no pull requests).
- **FR-003**: The manual step MUST tell the adopter to edit the existing "Auto-add to project" workflow and never to create another one, and MUST NOT depend on the plan's limit being known.
- **FR-004**: When the workflow is on, the output MUST NOT list a manual step for it and MUST NOT claim that its repository or filter is correct.
- **FR-005**: When a workflow's state cannot be read, the output MUST say so, list no manual step for it, and MUST NOT block the bootstrap. When another board workflow is known to be off, the step is still a manual to-do for that one, and the output also says which workflow could not be read; only when no workflow is known to be off does the step read "could not be checked". A workflow that is not listed is not a read error: it gives a manual to-do with its own wording (not found; open Workflows and check it) and the same enable instruction, keeps the Status reminder for "Pull request linked to issue", and never reads "fix the cause".
- **FR-006**: An off workflow MUST be a non-blocking manual to-do: the bootstrap continues, and the result reads as complete with manual settings still open until the workflow is on, as for the existing "Pull request linked to issue" workflow.
- **FR-007**: The existing board-workflows step MUST cover every board workflow that needs action (no separate step is added), and when more than one is off the adopter MUST get one board to-do that names each of them.
- **FR-008**: The existing "Auto-add sub-issues to project" workflow MUST stay information only, as today, with no action and no effect on completion.
- **FR-009**: `check --json` MUST carry the new workflow's state in the same place as the other board workflows, and every field existing callers use MUST keep its meaning. The format version MUST stay at 1: it changes only when a field is removed or its meaning changes, and this feature only adds a key in the workflows details and a `not_listed` list (no new step state), so callers written for version 1 keep working.
- **FR-010**: The `bootstrap-guide` skill MUST ask the adopter to enable the workflow with the filter `is:issue is:open` when it is off, ask for confirmation, re-check the board after the confirmation, and say so when the workflow is still off.
- **FR-011**: The engine and the guide MUST NOT set, create or change the workflow, and MUST NOT claim to have verified its repository or filter; enabling it and choosing the filter stay manual steps.
- **FR-012**: The step's text MUST say that existing issues are not added all at once and that each is added only when it is next updated.
- **FR-013**: The roadmap sync MUST treat an Epic, planning issue or Phase issue that auto-add put on the board first as already on the project, and a test MUST cover it.
- **FR-014**: Every behaviour change MUST have an automated test written before its implementation: tests for the engine's report and manual step, for the `check --json` fields (including that existing fields are unchanged), and a reference test for the guide's text. A walkthrough on a scratch pilot repository MUST be written as numbered scenarios (starting state, input, expected result) and recorded in the implementation pull request.
- **FR-015**: Text published to the template MUST stay neutral: no adopter, maintainer or this repository's issue names.
- **FR-016**: The documentation sentences that this feature makes false (the sentences saying the engine does not report this workflow yet) MUST be updated in the same change, together with the tests that quote them. The how-to documentation for enabling the workflow stays out of scope.
- **FR-017**: The existing manual line for the "Pull request linked to issue" workflow MUST keep its wording.

### Key Entities

- **Board workflow**: one of the Project board's built-in automations, with a name and a state of on, off, not readable (a read error) or not listed (the board's list does not contain it). The toolkit reads this state; it does not set it.
- **Manual step**: a to-do the adopter does by hand on the board, with a title, an action text and a state. It does not stop the bootstrap.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: In every checked case where the workflow is off, `bootstrap.py github` and `check` list the manual step with the repository and the filter, and in no checked case do they list it when the workflow is on.
- **SC-002**: After the adopter enables the workflow, one re-run shows it as on and the to-do is gone.
- **SC-003**: All existing `check --json` format tests pass unchanged, and the format version does not change when the only change is the added workflow state.
- **SC-004**: On a scratch pilot repository, an adopter who follows the guide's step sees the next typed issue they create appear on the board without adding it by hand.
- **SC-005**: Zero unreadable-board or not-listed-workflow cases block the bootstrap or exit with an error.

## Assumptions

- A board whose workflow list does not contain "Auto-add to project" (a brand-new board, or a plan that lacks it) is treated as "not listed": a manual to-do to check it on the board, not a read error. What GitHub returns for a brand-new board is confirmed by a recorded read in the first Phase.
- The workflow's repository and filter cannot be read by the toolkit's query, so the report cannot tell a correct filter from a wrong one; this is accepted and stated in the output.
- Implementation starts after roadmap entry 004 finishes, because that entry refactors the engine and evaluates and simplifies the guide skill; the spec and plan can be written while it is in progress.
- Documentation for enabling the workflow is already published; this feature only updates the sentences it makes false (FR-016). Board credentials are a separate roadmap entry; other board workflows are out of scope.
