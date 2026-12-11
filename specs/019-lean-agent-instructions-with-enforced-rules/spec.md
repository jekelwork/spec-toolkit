# Feature Specification: Lean agent instructions with enforced rules

**Feature Branch**: `250-spec-019-create-and-approve-spec-and-plan`

**Created**: 2026-12-10

**Status**: Draft

**Input**: `ROADMAP.md` entry 019; user description: "SPECIFY_FEATURE_DIRECTORY=specs/019-lean-agent-instructions-with-enforced-rules. Roadmap entry 019 \"Lean agent instructions with enforced rules\" (its Description, Outcome, Scope and Notes), constitution principle VIII (Automated Enforcement), and the review findings recorded on issue #247."

## Clarifications

### Session 2026-12-10

- Q: How many words may the toolkit part of `AGENTS.md` hold, with a test failing above that? → A: 800 words.
- Q: How should `start_work.py` know that you, and not the agent, accepted a Phase's unfinished prerequisites? → A: The human-only `prerequisites-acknowledged` label on the Phase issue; the command checks that a person, not a bot or automation, added it. (Superseded by the later answer on acknowledging blockers.)
- Q: Where should `start_work.py` put the new branch? → A: A new sibling worktree by default, or the current checkout with `--here`; both are published in the template.
- Q: How should the "clarify ran before plan" check tell that clarify ran when it found nothing to ask? → A: `spec.md` always gets a `## Clarifications` section; when clarify records nothing, a toolkit script run as a mandatory `after_clarify` hook adds the section with `- None (no questions, <date>)`, since the generated clarify skill cannot be edited and `spec.md` is not edited by hand.
- Q: Should Phase 1 also make formatting fully enforced, so the "run the formatter" rule can be deleted? → A: Yes: JSON joins the pre-commit Prettier step, CI checks YAML and JSON formatting, and the prose rule is deleted; Markdown stays hand-written.
- Q: How should `start_work.py` accept a Phase's unfinished prerequisites, given that a label added with the maintainer's token cannot show who added it? → A: With `--acknowledge` naming the exact current blocker IDs; the command refuses when they differ from the fresh blocker set read from `origin/main` after a fetch. Getting the person's explicit say-so before passing the option stays a judgment rule in the `start-work` skill. (Decided by the agent under the maintainer's delegation, after the critical plan review.)
- Q: How should `start_work.py` treat the spec-and-plan planning issues the roadmap sync creates? → A: As a third kind of issue: no Blast radius block is needed, and the command runs the roadmap entry check instead of the dependency check. (Delegated decision.)
- Q: Should typed issues move on the board like Phase issues? → A: No. The board tracks roadmap Epics and Phases; typed issues stay off it, and the "move the issue to In Review" rule is deleted as obsolete. (Delegated decision.)
- Q: How is a spike, which skips clarify, recorded for the "clarify ran before plan" check? → A: By the same script: `clarify_record.py --spike` writes `- Skipped (spike, per user, <date>)` under `## Clarifications`, so the check only needs the section and no label exists. (Delegated decision.)
- Q: Where does the adopter's part of `AGENTS.md` end, and is the format check required for merge? → A: Everything between the title and the `## Toolkit rules` heading is the adopter's "Project rules"; the toolkit part starts at that heading. The format CI job ("YAML and JSON format") is a required check. (Delegated decision.)
- Q: Which files need the pull request's Rule change line? → A: `AGENTS.md`, agent definitions, any skill Spec Kit did not generate (vendored skills included), `docs/rule-map.md`, and any file the rule map names as a rule's location. (Delegated decision.)
- Q: Does this entry also check the `## Blast radius` section of `plan.md`? → A: Yes (maintainer decision on #255): CI fails a pull request that adds a feature's `plan.md`, or changes one that already has the section, when its `## Blast radius` section is missing or not well formed (structure only, offline, with `blast_radius.py`'s parser; not the collision comparison). Until then the `blast-radius.plan` hook instruction stays in force.

### Session 2026-12-11

- Q: Does the "Where to find what" table count toward the 800-word budget of the toolkit part? → A: No (maintainer decision, #265): the budget counts from `## Toolkit rules` up to the `## Where to find what` heading, HTML comments excluded; the table is bounded by its tested 6–16 row limit instead.

## User Scenarios & Testing *(mandatory)*

The people involved are the **maintainer** of a project made from the template (today: this
repository's maintainer), the **adopter** who creates a new project from the template and adds
their own rules, and the **coding agent** (Copilot, Codex or Claude Code) that reads `AGENTS.md`
and follows the skills.

### User Story 1 - A short AGENTS.md with room for the project's own rules (Priority: P1)

An adopter opens `AGENTS.md` in a new project and finds a short "Project rules" section at the
top that belongs to them, followed by a short toolkit section that holds only the rules that need
judgment. Procedures that matter at one moment (starting work, getting a pull request ready, the
bootstrap) load only at that moment, as skills. Rules that a check already enforces are no longer
repeated as prose; the toolkit section points to the check instead. A map lists every rule with
its enforcer, so nobody has to guess whether a rule is checked.

**Why this priority**: it is the user-visible goal of the entry. It shrinks what every agent loads
in every session and leaves room for the adopter; it adds only two small checks (the Rule change
line and the format check).

**Independent Test**: on a fresh export of the template, count the words of the toolkit part of
`AGENTS.md`, confirm the "Project rules" section is first and empty apart from a short note, and
run the reference tests: every enforcer the map names exists, every guard test passes against the
new file locations, and a removed rule makes its guard test fail.

**Acceptance Scenarios**:

1. **Given** the template after this Phase, **When** an adopter opens `AGENTS.md`, **Then** the
   first section is "Project rules", marked as theirs, the toolkit part starts at the
   `## Toolkit rules` heading, and the toolkit part stays within its word budget, even when the
   adopter adds `##` subsections of their own.
2. **Given** a rule that a check already enforces (for example branch names), **When** an agent
   reads `AGENTS.md`, **Then** the rule appears at most as a one-line pointer to its check.
3. **Given** an agent about to create a branch or a pull request, **When** it looks for the
   procedure, **Then** `AGENTS.md` names the `start-work` or `open-pull-request` skill, and the
   skill holds the steps.
4. **Given** a project that has finished its bootstrap, **When** an agent reads `AGENTS.md`,
   **Then** no bootstrap-only text is in it; that text is in the `bootstrap-guide` skill.
5. **Given** the rule map, **When** a contributor adds a rule to `AGENTS.md` or one of the
   toolkit's own skills without a map row, or names an enforcer that does not exist, **Then** a
   test fails and names the rule.
6. **Given** a pull request that changes a rule file (`AGENTS.md`, an agent definition, a skill
   Spec Kit did not generate, `docs/rule-map.md`, or a doc the rule map names),
   **When** CI runs, **Then** it fails until the body says that no rule changes, which check
   enforces the new or changed rule, or why no check can (principle VIII).
7. **Given** a new project's bootstrap, **When** the constitution step runs, **Then** its list of
   sections to cover includes "Automated enforcement".

---

### User Story 2 - Starting work is one command that refuses when a rule is broken (Priority: P2)

The maintainer or an agent starts work on an issue with one command. The command does the steps
the rules ask for in order, and stops with a message naming the rule when one is broken: it needs
a clean working tree, pulls `main`, derives the branch name from the issue, checks a typed
issue's title prefix and its Blast radius block, requires the `## Plan` section and the
critical-review comment when the block says an irreversible failure is in reach or a shared
contract changes, runs the roadmap dependency check for a Phase issue (or the entry check for a
spec-and-plan issue), creates the linked branch, runs the collision recheck and assigns the user.

**Why this priority**: it replaces the largest block of procedural prose (about ten rules) with
one command, and it is the moment when most of today's mistakes happened (wrong branch, unpulled
`main`).

**Independent Test**: on a scratch repository, run the command against a typed issue, a Phase
issue with an unfinished prerequisite, an issue with no Blast radius block, and a dirty working
tree; each case either creates the expected linked branch or stops with the expected message and
changes nothing.

**Acceptance Scenarios**:

1. **Given** a clean tree and a typed issue with a Blast radius block, **When** the command runs,
   **Then** `main` is pulled, the branch `<issue>-<type>-<slug>` is created and linked to the
   issue, the collision recheck prints its overlaps as warnings, and the user is assigned.
2. **Given** uncommitted changes, **When** the command runs, **Then** it stops before changing
   anything and says why.
3. **Given** a typed issue without a Blast radius block, or with a title that has no valid type
   prefix, **When** the command runs, **Then** it stops and names the missing part and the command
   that fixes it.
4. **Given** a typed issue whose block lists an irreversible failure in reach or a contract change,
   and no `## Plan` section or no critical-review comment, **When** the command runs, **Then** it
   stops and names what is missing.
5. **Given** a Phase issue whose entry has unfinished prerequisites, **When** the command runs
   without `--acknowledge`, or with IDs that differ from the current blocker set, **Then** it
   stops, lists the current blockers and shows the exact option to pass once the person agrees.
6. **Given** a Phase issue with no blockers, **When** the command runs, **Then** it creates the
   Phase branch named by the existing convention.
7. **Given** a spec-and-plan planning issue, **When** the command runs, **Then** it needs no Blast
   radius block, runs the roadmap entry check, and creates the `<issue>-spec-<id>-...` branch.

---

### User Story 3 - A pull request is checked as ready before it opens (Priority: P3)

Before a pull request is opened, one command confirms the mechanical parts of "ready": the branch
contains the latest `origin/main`, nothing is uncommitted, the pushed head equals the local head,
and the local Repository tools checks pass. At merge time, the ruleset also requires the branch to
be up to date.

**Why this priority**: it removes the pull request checklist prose and makes "update from `main`
before review" a fact rather than a promise.

**Independent Test**: on a scratch branch, run the command when the branch is behind `main`, when
a file is uncommitted, when the push did not reach the remote, and when a test fails; each case
stops with its own message; a ready branch passes. On a pilot repository, confirm bootstrap writes
the up-to-date rule into a new ruleset and adds it to an existing one.

**Acceptance Scenarios**:

1. **Given** a branch behind `origin/main`, **When** the command runs, **Then** it fails and says
   how to update the branch.
2. **Given** a local head that differs from the remote branch, **When** the command runs, **Then**
   it fails and shows both commits.
3. **Given** a failing local check, **When** the command runs, **Then** it fails and names the
   check.
4. **Given** a ready branch, **When** the command runs, **Then** it passes and prints what it
   checked.
5. **Given** a bootstrapped repository, **When** a pull request falls behind `main`, **Then** the
   ruleset blocks its merge until it is updated.

---

### User Story 4 - Spec Kit steps and resuming work are checked, not remembered (Priority: P4)

CI checks the Spec Kit artifacts that show whether the steps ran in order: a `plan.md` appears only
after clarify (or a spike) is recorded in `spec.md`, each user story's test task comes
before its first implementation task in `tasks.md`, the mandatory hooks in `.specify/extensions.yml`
are all present, and no skill that turns tasks into issues is installed. After a context reset,
one command prints what the agent needs to resume: the issue, the open pull request, the "Open
decisions" comment, `git status` and the unchecked tasks. A helper keeps the "Open decisions"
comment as one comment, edited in place and deleted when empty.

**Why this priority**: these rules are stated in several places today and are broken rarely, so
they come last; each check still removes prose.

**Independent Test**: in a fixture repository, add a `plan.md` without recorded clarify, a
`tasks.md` with an implementation task before its test task, an `extensions.yml` with a mandatory
hook removed, a `taskstoissues` skill, and a `plan.md` without its Blast radius section; each makes
CI fail with its own message. Run the resume command on a branch with an open pull request and an
"Open decisions" comment and compare its output with the known state.

**Acceptance Scenarios**:

1. **Given** a pull request that adds `plan.md` while `spec.md` has no `## Clarifications` section,
   **When** CI runs, **Then** it fails, naming the step and the `clarify_record.py` command.
2. **Given** a clarify run that asked no questions, **When** its `after_clarify` hook runs, **Then**
   `spec.md` gets `## Clarifications` with a single "None" line, and a second run changes nothing;
   for a spike, `--spike` writes a single "Skipped" line instead.
3. **Given** a `tasks.md` where a story's first implementation task comes before its test task,
   **When** CI runs, **Then** it reports the task IDs.
4. **Given** an `extensions.yml` with a mandatory hook removed or made optional, **When** CI runs,
   **Then** it fails and names the hook.
5. **Given** a skill that turns tasks into issues, **When** `agent_setup.py check` runs, **Then**
   it fails.
6. **Given** a branch linked to an issue, **When** the resume command runs, **Then** it prints the
   issue, the pull request (if any), the open decisions, the working-tree state and the unchecked
   tasks of the feature, without changing anything.
7. **Given** an "Open decisions" comment exists, **When** the helper writes the items again,
   **Then** the same comment is edited; **When** no items are left, **Then** the comment is
   deleted.

### Edge Cases

- A rule that a check covers only in part: the check enforces its part and the map marks the rule as
  partly enforced, with the rest kept as prose.
- An adopter's own rules in "Project rules", including their own `##` subsections, are never
  touched by the toolkit's tests or by a later template update of the toolkit part.
- The coding agent has no skill support for a moved procedure: `AGENTS.md` still names the skill
  file by path, so the agent can read it.
- `start_work.py` runs where the issue's branch already exists, or its worktree folder is already
  there: it does not create a second branch or overwrite the folder; it says what exists and how to
  continue on it.
- `start_work.py` runs on an issue opened by someone outside the project: it refuses, as
  `blast_radius.py issue-block` does, and points to filing a project-owned issue.
- GitHub is unreachable or the token lacks rights: every command stops with a clear message and
  changes nothing locally beyond what it already reported.
- A clarify run that asks no questions leaves no `## Clarifications` section on its own; the
  `after_clarify` hook adds the "None" section, so the check does not reject valid work.
- The bootstrap pull request is exempt where today's rules exempt it (its body is written by
  bootstrap).
- Guard tests that pin exact sentences move with the sentences; a test still fails when its rule is
  removed (principle IV).

## Requirements *(mandatory)*

### Functional Requirements

**Phase 1 - Slim AGENTS.md**

- **FR-001**: `AGENTS.md` MUST start with a "Project rules" section that the adopting project owns
  and that the toolkit's tests and checks never read or change. It runs from the title to the
  `## Toolkit rules` heading, where the toolkit part starts.
- **FR-002**: The toolkit part of `AGENTS.md` MUST hold only rules that need judgment, each as a
  short statement, plus pointers to checks, skills and docs; its rules MUST stay within 800 words,
  enforced by a test that counts the words from the `## Toolkit rules` heading up to the
  `## Where to find what` heading, HTML comments excluded. The "Where to find what" table is not
  counted; a test keeps it to 6–16 rows.
- **FR-003**: Moment-specific procedures MUST move into two new toolkit skills: `start-work`
  (starting a branch on an issue, including filing a typed issue and its Blast radius block) and
  `open-pull-request` (updating from `main`, the final review, the push check, the template, the
  decided items, approvals).
- **FR-004**: Text that applies only to the bootstrap pull request MUST move into the
  `bootstrap-guide` skill.
- **FR-005**: Prose for rules that existing checks already enforce MUST be replaced by a pointer
  or removed: branch names, the pull request issue link, plan merged before tasks, the roadmap
  dependency gate on Phase pull requests, spec IDs, the roadmap format, the `agent_setup.py check`
  rules, Phase board status, approvals, YAML and JSON formatting (FR-009a), secrets, and the pull
  request `Door:` line. The rule to move a typed issue to In Review is deleted: the board tracks
  roadmap Epics and Phases only.
- **FR-006**: A rule map MUST list every rule in `AGENTS.md` and in the toolkit's own skills that
  this entry touches, with its enforcer (a script, Git hook, CI check or ruleset), "partly" with
  the enforced part named, or "judgment"; a reference test MUST fail when a mapped enforcer does
  not exist or a rule in `AGENTS.md` has no row.
- **FR-007**: The guard tests that pin rule text in `AGENTS.md` MUST be moved to the rule's new
  location and MUST still fail when the rule is removed.
- **FR-008**: CI MUST fail a pull request that changes `AGENTS.md`, an agent definition, a skill
  Spec Kit did not generate (vendored skills included), `docs/rule-map.md`, or a file the rule map
  names as a rule's location, until its body has a Rule change line with one of three forms: no rule
  change, the check that enforces the new or changed rule, or why no check can.
- **FR-009**: Bootstrap's list of constitution sections MUST include "Automated enforcement", in
  `docs/bootstrap.md` and in the constitution step's skill call.
- **FR-009a**: The pre-commit Prettier step MUST cover JSON as well as YAML, and CI MUST fail a pull
  request whose YAML or JSON files are not formatted, as a required check named "YAML and JSON
  format"; files Spec Kit writes are left out. The "run the formatter" prose rule is then deleted.
  Markdown stays hand-written.
- **FR-010**: Issue bodies the roadmap sync writes MUST point to `AGENTS.md` and the skills, not to
  "`AGENTS.md` has the full rules".

**Phase 2 - Starting work**

- **FR-011**: A `start_work.py` command MUST take an issue number and either create the linked
  branch or stop before any change, naming the broken rule and how to fix it.
- **FR-012**: It MUST refuse when the working tree has uncommitted changes, and MUST pull `main`
  before creating the branch.
- **FR-013**: It MUST derive the branch name from the issue with the conventions
  `pr_conventions.py` already validates.
- **FR-014**: For a typed issue it MUST check the title prefix and that a Blast radius block
  exists; when the block lists an irreversible failure in reach or a contract change, it MUST
  require a `## Plan` section and a critical-review comment on the issue.
- **FR-015**: For a Phase issue it MUST fetch `origin`, run the roadmap dependency check against
  `origin/main`, and stop on blockers unless `--acknowledge` names exactly the current blocker
  IDs; it MUST offer no option that skips the check. For a spec-and-plan planning issue it MUST run
  the roadmap entry check instead and MUST NOT require a Blast radius block.
- **FR-016**: After creating the branch it MUST run the collision recheck and print its overlaps as
  warnings, and assign the user.
- **FR-017**: By default it MUST check the branch out in a new sibling worktree
  (`../<repository>-<issue>`), install the project's tooling there so the Git hooks run, and print
  the worktree's path; with `--here` it MUST check the branch out in the current checkout instead.
  Both modes are published with the template, and the main checkout stays on `main` in the default
  mode.
- **FR-018**: 003's FR-019 ("no script creates the branch") MUST be updated in its own pull request
  before Phase 2 is implemented, and the recheck rule in the `start-work` skill MUST then point to
  the command.

**Phase 3 - Ready for a pull request**

- **FR-019**: A `pr_ready.py` command MUST check that the branch contains `origin/main`, that
  nothing is uncommitted, that the pushed head equals the local head, and that the local
  Repository tools checks pass; it MUST fail with a message per failed check and pass otherwise.
- **FR-020**: Bootstrap's ruleset MUST require branches to be up to date before merging, and the
  ruleset check MUST report a ruleset without it.

FR-021 (typed issues on the board) was removed by clarification.

**Phase 4 - Spec Kit checks and resuming**

- **FR-022**: CI MUST fail a pull request that adds `plan.md` for a feature whose `spec.md` has no
  `## Clarifications` section.
- **FR-022a**: A toolkit script, run as a mandatory `after_clarify` hook, MUST add a
  `## Clarifications` section with `- None (no questions, <date>)` when clarify recorded nothing,
  or with `- Skipped (spike, per user, <date>)` when run with `--spike`, and MUST leave a section
  that already exists unchanged.
- **FR-023**: CI MUST report a `tasks.md` in which a user story's first implementation task comes
  before its test task.
- **FR-024**: A check MUST fail when a mandatory hook in `.specify/extensions.yml` is removed,
  disabled or made optional.
- **FR-025**: `agent_setup.py check` MUST fail when a skill that turns tasks into issues is
  installed.
- **FR-025a**: CI MUST fail a pull request that adds a feature's `plan.md`, or changes one that
  already has a `## Blast radius` section, when that file has no well-formed section ending in its
  provenance line. Older plans without the section are not checked. The check reads structure only,
  offline, with `blast_radius.py`'s own section parser; it does not redo the collision comparison.
- **FR-026**: A read-only `work_status.py` command MUST print, for the current branch, its issue,
  open pull request, "Open decisions" items, working-tree state and the feature's unchecked tasks.
- **FR-027**: A helper MUST keep a single "Open decisions" comment per issue: create it, edit it in
  place, and delete it when no items are left.

**Across Phases**

- **FR-028**: Each Phase MUST delete the prose its checks replace, in the same pull request, and
  update the rule map.
- **FR-029**: Every new check MUST work the same for Copilot, Codex and Claude Code (Git hooks, CI,
  rulesets or scripts); an agent's own hooks MAY add to it.
- **FR-030**: Every new behaviour MUST have a test written first and shown failing (principle IV);
  every new guard test MUST be shown failing with its rule removed.

### Key Entities

- **Rule**: one instruction an agent or person must follow; it has a text, a location (`AGENTS.md`,
  a skill, a doc) and an enforcer.
- **Enforcer**: what makes a rule hold without anyone remembering it: a script, Git hook, CI
  check or ruleset, "partly", or "judgment".
- **Rule map**: the table from each rule to its enforcer, checked by a reference test.
- **Project rules section**: the adopter-owned part of `AGENTS.md`, from the title to the
  `## Toolkit rules` heading.
- **Toolkit skill**: a skill this repository writes. Principle VIII exempts Spec Kit-generated and
  vendored skills from holding only judgment rules, but a vendored skill still needs the Rule
  change line when it changes, because it can carry local rules.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: The toolkit part of `AGENTS.md` shrinks from 4,235 words to at most 800 words of rules
  (the "Where to find what" table not counted), and stays there (the budget test passes on every
  pull request).
- **SC-002**: 100% of the rules in `AGENTS.md` have a rule-map row, and every enforcer a row names
  exists.
- **SC-003**: Starting work on an issue takes one command, down from about ten separate steps.
- **SC-004**: Every rule this spec lists as checkable is enforced by a check by the end of Phase 4,
  and its prose is gone or reduced to a pointer.
- **SC-005**: Each new check has at least one test that shows it failing on a broken input and one
  that shows it passing on a good input.
- **SC-006**: An adopter can add rules to "Project rules" and no toolkit test, check or later
  toolkit update changes or rejects them.

## Assumptions

- "A check can enforce a rule" means the rule can be decided from repository or GitHub state,
  without judgment, at a cost the roadmap accepts; a rule that is checkable only at an unaccepted
  cost (for example 013's review status) is marked "judgment" in the map with the reason.
- The `tasks.md` ordering check (FR-023) identifies test tasks by their text and file paths, so it
  reports a warning where it cannot tell; it fails only on certain cases.
- `start_work.py` and `pr_ready.py` are published with the template (they enforce the template's
  own rules), including the worktree mode.
- There are no external adopters yet, so moving rules needs no migration notes.
- Entry 013 keeps the gate command, the review status tied to a commit, and agent hooks; this entry
  does not build them. Entry 015 keeps the attention list, the ready queue and worktree `list` and
  `prune`.
- Agent definitions are out of scope: they are not slimmed in this entry.
- Work on 003 and 005 touches the same files (`AGENTS.md`, `docs/bootstrap.md`); merge conflicts
  are expected and resolved in whichever pull request lands second.
