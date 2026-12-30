# Feature Specification: Bootstrap pilot runs and fixes

**Feature Branch**: `125-spec-008-create-and-approve-spec-and-plan`

**Created**: 2026-12-30

**Status**: Draft

**Input**: `ROADMAP.md` entry 008; user description: "Further pilot runs of the guided bootstrap on fresh pilot repositories, and fixes for the issues they find, so the process from "Use this template" to the first roadmap sync works and reads clearly for a first-time adopter."

## User Scenarios & Testing *(mandatory)*

Words used below:

- **Pilot run**: one bootstrap of a fresh throwaway repository, from creating it to the first
  roadmap sync.
- **Round**: one or more pilot runs on the same toolkit version, followed by the fixes for what
  they found.
- **Finding**: something that went wrong, or was unclear, in a pilot run.
- **Clean run**: a full pilot run with no new finding that needs a fix (FR-008).

### User Story 1 - A first-time adopter gets through the bootstrap (Priority: P1)

A person who has never used the toolkit creates a repository from the template, asks their coding
agent to help with the bootstrap, and follows it to the first roadmap sync. Nothing blocks them,
and they understand each thing they are asked to approve or do.

**Why this priority**: This is the first thing every adopter does. The last full pilot of the guide
was in November; since then the project interview, the optional board, the new package manager and
the autonomy modes have changed what the adopter meets, and no full guided run has checked them
together.

**Independent Test**: Run the bootstrap once in each guide mode on fresh repositories and record
where the adopter got stuck, was misled or had to ask.

**Acceptance Scenarios**:

1. **Given** a fresh public repository made from the toolkit, **When** the adopter chooses "guide
   me" and follows the guide with the default answers, **Then** the bootstrap pull request merges,
   the first roadmap sync is applied and the guide reports the bootstrap complete.
2. **Given** another fresh repository, **When** the adopter chooses "do it for me", **Then** the
   same end state is reached, and every change was shown to the adopter and approved by them before
   it was made.
3. **Given** a fresh repository, **When** the adopter runs the bootstrap in a terminal without a
   guiding agent, **Then** the printed instructions alone bring them to the same end state, with a
   coding agent used only for the brief, the constitution and the roadmap.

---

### User Story 2 - The checks left open by the first bootstrap feature are settled (Priority: P1)

The maintainer can see, for each of the eight walkthroughs taken over from entry 001 (WS-17 to
WS-24), that it was run on the current toolkit and passed.

**Why this priority**: Entry 001 closed with these open, so today nobody can say that the behaviour
they describe works. Several of them also describe behaviour that has since changed on purpose.

**Independent Test**: Read the list of walkthroughs in this feature's quickstart and find a recorded
result for each one.

**Acceptance Scenarios**:

1. **Given** the eight walkthroughs as entry 001 wrote them, **When** this feature is planned,
   **Then** each is rewritten for the current behaviour, and anything dropped is named with the
   reason.
2. **Given** the rewritten walkthroughs, **When** the first round ends, **Then** each has a recorded
   result (pass, or fail with its finding).
3. **Given** a walkthrough that failed, **When** its fix is in, **Then** the walkthrough is run again
   in a later round and passes.

---

### User Story 3 - Findings become fixes, and the work ends (Priority: P2)

The maintainer gets each round's findings as one short list, sorted by whether they need a fix. The
ones that do are fixed and tested. The rounds stop at a clean run, and do not continue for small
wording points.

**Why this priority**: The pilots are only worth their time if the findings lead to fixes, and
without a clear finish line the rounds could go on forever.

**Independent Test**: Take one round's list and follow each finding to a merged fix, a new issue or
roadmap entry, or a recorded reason for leaving it.

**Acceptance Scenarios**:

1. **Given** a finding that needs a fix, **When** it is fixed, **Then** a test covers it where the
   behaviour can be tested, and the fix is in the version the next round runs on.
2. **Given** a finding that is only a matter of taste, **When** the round is closed, **Then** it is
   listed with a one-line reason and does not cause another round.
3. **Given** a finding that needs more than a fix, **When** the maintainer agrees, **Then** it becomes
   a new roadmap entry and is not built here.
4. **Given** a finding that bears on security, **When** it is recorded, **Then** it goes only to the
   maintainer and is not written on GitHub before its fix has merged.

---

### Edge Cases

- GitHub blocks some of the toolkit's workflows in new public repositories (issue #221), so the
  bootstrap pull request can never merge there. A round does not start before a new repository gets
  past this without a hand-made setting.
- The published template is older than the version under test. A run on it would report problems that
  are already fixed (FR-002).
- A run stops halfway, for example because the session ends or a usage limit is reached. Continuing
  in a new session is a normal thing for an adopter to do: the run goes on, and the interruption is
  noted in its record.
- A run is blocked by a finding so that later steps cannot be reached. The finding is recorded, and
  the steps after it count as not run, never as passed.
- The person running the pilot knows the toolkit too well to notice unclear text. They note every
  place where they used knowledge the guide did not give them.
- A finding is in a file that another open branch is changing. The fix waits or is agreed with that
  work first.
- A credential appears in a pilot's output or chat. The run stops, the credential is revoked, and the
  record names only that it happened.

## Requirements *(mandatory)*

### Functional Requirements

**Pilot runs**

- **FR-001**: Every pilot run MUST start from a new repository that has not been bootstrapped, and
  MUST go through every step from creating the repository to the first roadmap sync, unless a finding
  blocks it.
- **FR-002**: Every run MUST use the toolkit version under test, and its record MUST name that
  version. The final clean run MUST use a repository created from the published template, the way an
  adopter does it.
- **FR-003**: The first round MUST contain at least one "guide me" run, one "do it for me" run and
  one terminal-only run. The terminal-only run MUST be repeated when a later fix changes what the
  terminal prints.
- **FR-004**: Pilot runs MUST use the default answers (a personal account, no board), except one run
  in the first round that turns the board on, because WS-19 and WS-24 check the board credential.
- **FR-005**: A person MUST take the adopter's part in at least one "guide me" run per round. The
  agent under test MUST NOT be told that it is a pilot or what the expected results are.
- **FR-006**: No pilot repository, board or credential may be created, and no run that may cost more
  than 5 EUR may start, before the maintainer says yes. The request MUST name the repositories, the
  estimated cost and what the maintainer has to do by hand.

**Walkthroughs and findings**

- **FR-007**: WS-17 to WS-24 MUST be rewritten in this feature's quickstart for the current
  behaviour, each as starting state, input and expected result, and MUST be run in the first round.
  A part that no longer applies MUST be named with the reason.
- **FR-008**: Each finding MUST be sorted into one of two groups. It **needs a fix** when an adopter
  in ordinary use is blocked, does the wrong thing, approves something they did not see or could not
  understand, or is told something untrue. Everything else is **noted**. The maintainer decides when
  the group is unclear.
- **FR-009**: Each run's version, mode, coding agent, walkthrough results and findings MUST be
  recorded on GitHub in the pull request of the round's Phase, except findings that bear on security,
  which go only to the maintainer until their fix has merged.
- **FR-010**: Every finding that needs a fix MUST be fixed in this feature, or moved to an issue or a
  new roadmap entry with the maintainer's agreement. A noted finding MUST NOT cause another round.
- **FR-011**: Fixes MUST stay within the bootstrap commands, the bootstrap guide and the bootstrap
  documentation. New bootstrap steps or decisions, a change in who decides what, and changes larger
  than a fix MUST go to a new roadmap entry.
- **FR-012**: Every fix that changes behaviour MUST have an automated test that fails before the fix.
  A fix to guide text that no test can check MUST be checked in the next round.
- **FR-013**: After each round's fixes, the repository's automated checks (the ones T124 of entry 001
  names, as they are today) MUST pass.

**Finishing**

- **FR-014**: The feature MUST end when WS-17 to WS-24 have passed and one full "guide me" run, made
  after the last fix, is a clean run.
- **FR-015**: If the third round still has findings that need a fix, work MUST stop and the maintainer
  MUST be told what seems to cause them, with one recommended change, before a fourth round.
- **FR-016**: Pilot repositories and boards MUST be deleted or archived only after the maintainer says
  yes, and any credential made for a pilot MUST be revoked when its run ends.

### Key Entities

- **Pilot run**: the repository, toolkit version, mode, coding agent, account type, board on or off,
  how far it got, and its results.
- **Walkthrough**: an ID (WS-17 to WS-24), a starting state, an input, an expected result, and its
  latest result.
- **Finding**: what happened, in which run and step, its group (needs a fix, or noted), and where it
  ended up (fix, issue, roadmap entry, or left with a reason).
- **Round**: its runs, its findings and its fixes.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: All eight taken-over walkthroughs have a recorded pass on the current toolkit.
- **SC-002**: In the final run, an adopter gets from creating the repository to the first roadmap
  sync with 0 blocking problems and 0 steps that needed knowledge the guide did not give.
- **SC-003**: The final run has 0 new findings that need a fix.
- **SC-004**: 100% of the findings that need a fix end as a merged fix, an issue or a roadmap entry.
- **SC-005**: In every run, 100% of the changes made for the adopter were shown to them before they
  approved.
- **SC-006**: No run that may cost more than 5 EUR and no pilot repository was started without a
  recorded yes from the maintainer.

## Assumptions

Working choices, to be confirmed in clarify:

- The maintainer plays the adopter in one "guide me" run per round; an agent plays the adopter in the
  other runs.
- Claude Code is used for the full runs, with one extra run in GitHub Copilot in the first round.
  Codex is left out, because it is not installed on the maintainer's machine; the record says it was
  not tested.
- One clean "guide me" run finishes the feature (FR-014).
- Each round is its own Phase, added to the task list when the previous round shows it is needed.
- Issue #221 (workflows blocked in new public repositories) is fixed under its own issue before the
  first round, because it already has a plan there. It is a fix, not a new step.

Other assumptions:

- Pilot repositories are public and under the maintainer's personal account. On a free plan the
  branch rules that the bootstrap sets up work only on public repositories.
- Rounds before the last may use a fresh export of the version under test instead of the published
  template, so unfinished fixes are not published. The template was last published on 2026-12-15 and
  must be published again before the final run.
- Nobody outside uses the template yet, so fixes need no migration path.
- Automated evaluation of the guide with paid agent runs stays in entry 012. The pilots are ordinary
  sessions, and their cost is covered by FR-006.
- Entries 001, 004 and 010, which this feature depends on, are done.
