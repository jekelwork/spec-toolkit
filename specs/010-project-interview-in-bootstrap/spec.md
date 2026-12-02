# Feature Specification: Project interview in bootstrap

**Feature Branch**: `138-spec-010-create-and-approve-spec-and-plan`

**Created**: 2026-12-01

**Status**: Draft

**Input**: `ROADMAP.md` entry 010; user description: "Replace the bootstrap's one-line project description with a short guided interview (about eight questions, each with suggested answers and a \"propose something\" option). The answers become a new project brief (project-brief.md: what is built and why) and feed the constitution (how the team works) and the first roadmap draft, so a first-time adopter never decides which file a fact belongs in. Anything the agent proposed instead of the adopter is marked as an assumption or an open question. project.description is removed (an existing key is accepted and ignored). Full scope in, scope out and notes are in ROADMAP.md entry 010."

## Clarifications

### Session 2026-12-01

Decisions made by the agent with the maintainer's delegation (simplest option, best user
experience).

- Q: How does the adopter start the interview: through a new skill whose call the bootstrap shows, as for the constitution and the roadmap, or by the bootstrap guide asking the questions itself? → A: A new `project-brief` skill. The interview step's skill call runs it, so it works the same from the guide, from the terminal-only path and on its own, and the guide stays short.
- Q: Should the brief preview also give a rule of thumb for sorting facts (such as "if it would still be true for a different product, it belongs in the constitution")? → A: No. The agent sorts the facts, so the adopter needs only the one line saying what each file answers.
- Q: Where do the team answers (language and framework, where it runs, how strict testing is) live? → A: In the brief's "Starting choices" section. The constitution skill turns them into its technology baseline, dev environment and quality gate; once the constitution exists, it is the rule.
- Q: Does adding the interview step change the machine-readable status's format version? → A: Yes, to 2, because the documented rule raises it when a step is added. The bootstrap guide is updated in the same change to read version 2.
- Q: What happens when a command still passes `--description`? → A: It stops with one plain line saying the description is no longer used and the project questions replace it; nothing is written. A `description` key already in `project-context.toml` stays valid and is ignored.

### Session 2026-12-01 (review)

Decisions on code-review findings, made by the agent with the maintainer's delegation.

- Q: How is a review finding on the brief fixed, since the brief is part of the bootstrap pull request? → A: The `project-brief` skill also revises an existing brief when asked: it shows the changed brief and writes it only after a yes, like the constitution and roadmap skills. The bootstrap review and the completion summary name it as the way to change the brief.
- Q: How are assumptions and open questions marked when three answers share the "Starting choices" section? → A: Per answer, not per section. Each Assumptions line names the item and the proposal (for example "Testing: tests for the core logic (proposed by the agent)"), and "Not decided yet." can stand on a single Starting choices line.
- Q: How many suggested answers does each question offer, given that some coding agents' question tools show at most four choices? → A: Exactly two suggestions, plus "propose something for me" and "not sure yet": four choices, with the adopter's own words always possible.
- Q: Does question 6 ask one thing or two? → A: One: "Where will it run?" Its suggestions may include where changes are tried first; the constitution skill proposes the try-out place from the answer and marks it as its assumption when the answer does not say.
- Q: Does the bootstrap pull request preview also show the one-line purpose of each file? → A: No. The line appears once, above the brief, before the adopter's yes; the pull request preview only lists `project-brief.md` with the other files.
- Q: Does the rule that the brief is written only after the adopter's yes also hold for fixes during the bootstrap review? → A: No. Those fixes follow the review's rules: a fix that does not change what the brief decides is made without asking; a fix that changes an answer is the adopter's choice in the review's one question, and that choice is the yes.

### Session 2026-12-02

Decisions made by the maintainer for #203 (start the brief from an existing document) and on notes
from the Phase 1 walkthrough.

- Q: When the adopter already has a project brief document, what does the `project-brief` skill do with it? → A: It writes `project-brief.md` in the standard format from that document and leaves the document itself unchanged and uncommitted. Answers taken from the document count as the adopter's own and are not marked; the skill asks only the questions the document does not answer, then shows the whole brief and writes it after a yes.
- Q: How does the adopter hand over an existing brief, and what if it is already at the repository root as `project-brief.md`? → A: They give a path to the document (any name or place) or paste its text. A file already named `project-brief.md` at the root marks the step done and is used as it is, with no format check; the docs say so in one line.
- Q: Does a follow-up question offer the same choices as the main questions? → A: Yes: two suggestions plus "propose something for me" and "not sure yet", and the adopter's own words. The follow-up answer is marked by its own source; only what the agent still fills in itself after the follow-up is an assumption.
- Q: Does the agent-written summary sentence count as an assumption? → A: No. It only restates the answers and is not marked; it adds no fact that is not in them. A proposed answer it repeats is already marked on its own line.
- Q: How does the constitution skill call map the brief's "Where it runs" onto the constitution's Dev environment (where changes are tried out before release)? → A: The call says so: where the product runs for users goes into the Technology baseline; the Dev environment comes from the try-out place when the answer names one, and otherwise the constitution skill proposes one and lists it as its assumption. The interview keeps seven questions.

### Session 2026-12-02 (review)

Decisions on code-review findings, made by the maintainer.

- Q: Does the question about an existing document count among the project questions? → A: No. It chooses how to answer, not what the project is; the interview still has seven project questions and the bootstrap eight in all.
- Q: Where does a restart begin, and is the document question asked when revising an existing brief? → A: A restart begins with the document question; revising an existing brief skips it.
- Q: What happens when a provided document contains a secret? → A: The agent stops, does not repeat it and follows the leaked-token rules; once the adopter confirms the token is revoked, it asks for a cleaned document or goes on with question 1. A 40-character hex string counts as a token only where a token is expected, so commit hashes in a document do not stop it.
- Q: How are vague answers, unreadable paths and leftover text in a document handled? → A: A vague answer in the document gets the one follow-up, like a typed answer. A path that cannot be read gets one retry, then the interview goes on with question 1. When some document text fits no section, the preview says so in one line between the purpose line and the brief.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Answer a few questions instead of writing a description (Priority: P1)

A first-time adopter bootstraps a new project in their coding agent. Today they type a one-line
description such as "todo app" and later a constitution prompt, and the agent invents almost
everything else. With this feature the bootstrap asks a short set of plain questions, one at a
time: what problem the product solves and for whom, what the first usable version does, what is
out of scope for now, how they will know it works, which language and framework they use, where it
runs, and how strict testing should be. Each question offers a few suggested answers, "propose
something for me" and "not sure yet". From the answers the agent writes a project brief, shows it,
and saves it after the adopter's yes.

**Why this priority**: This is the whole point of the feature. Without the interview, the
constitution and the roadmap are drafted from almost nothing.

**Independent Test**: Run the bootstrap on a scratch repository up to the interview, answer the
questions (mixing own answers, suggestions, "propose something" and "not sure yet"), and check that
`project-brief.md` holds the answers, with proposed answers listed as assumptions and "not sure
yet" answers listed as open questions.

**Acceptance Scenarios**:

1. **Given** a repository at the interview step, **When** the adopter answers every question,
   **Then** the agent shows the brief it will write, and writes `project-brief.md` only after the
   adopter's yes.
2. **Given** the adopter picks "propose something for me" for a question, **When** the brief is
   shown, **Then** the agent's proposal is in the brief and is listed under Assumptions.
3. **Given** the adopter picks "not sure yet" for a question, **When** the brief is shown, **Then**
   the question is listed under Open questions and nothing is invented for it.
4. **Given** the adopter gives a vague answer such as "todo app", **When** the agent reads it,
   **Then** it asks at most one follow-up question, with the same four choices as the main
   questions, before moving on, and anything it still has to fill in itself is listed under
   Assumptions.
5. **Given** the brief is shown, **When** the adopter asks for a change, **Then** the agent revises
   it and shows it again; a change request is not a yes.
6. **Given** the adopter already has a project brief document, **When** the interview starts,
   **Then** the agent writes the brief in the standard format from that document, asks only the
   questions the document does not answer, and leaves the document itself unchanged.

---

### User Story 2 - The constitution and roadmap are drafted from the answers (Priority: P1)

After the brief is saved, the adopter runs the constitution step and then the roadmap step, as
today. The constitution's technology baseline, dev environment and quality gate come from the
adopter's answers instead of being invented, and the first roadmap is drafted from the brief and
the constitution.

**Why this priority**: The interview only pays off if its answers reach the two documents that
govern the project.

**Independent Test**: After the interview, send the constitution and roadmap skill calls the
bootstrap shows, unchanged. The drafted constitution names the language, where it runs and the
testing level from the brief; the roadmap's first entries come from the brief's first usable version and
scope.

**Acceptance Scenarios**:

1. **Given** a saved brief, **When** the bootstrap shows the constitution step, **Then** its skill
   call tells the skill to read the brief and to take the technology baseline, dev environment and
   quality gate from it.
2. **Given** a saved brief and constitution, **When** the bootstrap shows the roadmap step, **Then**
   its skill call tells the skill to draft the first roadmap from the brief and the constitution.
3. **Given** the constitution or roadmap skill fills in something that is neither in the brief nor
   in the adopter's answers, **When** it shows its draft, **Then** its summary lists that item as
   its own assumption.

---

### User Story 3 - The adopter knows what each file is for (Priority: P2)

Before the adopter approves the brief, they see in one line what each file answers: the brief says what is built and why, the
constitution says how the team works, the roadmap says in what order things are built. The adopter
never has to decide which file a fact belongs in: the agent sorts it.

**Why this priority**: Clear purpose for each file makes the review faster and keeps later edits
in the right place, but the bootstrap works without it.

**Independent Test**: Read the brief preview: it shows the one-line purpose of the brief, the
constitution and the roadmap. Read the bootstrap pull request preview: it lists the brief.

**Acceptance Scenarios**:

1. **Given** the brief is shown for approval, **When** the adopter reads it, **Then** a single line
   above it says what the brief, the constitution and the roadmap each answer.
2. **Given** the bootstrap pull request step, **When** its preview lists the files to commit,
   **Then** `project-brief.md` is among them.

---

### User Story 4 - The description is gone without breaking existing projects (Priority: P2)

The bootstrap no longer asks for a project description. A repository whose
`project-context.toml` still has a `description` key keeps working.

**Why this priority**: Removing the question shortens the bootstrap; keeping old files valid avoids
breaking projects that already finished it.

**Independent Test**: Validate a `project-context.toml` with and without `description`; both pass.
Run the `project_context` step with no description; it does not ask for one.

**Acceptance Scenarios**:

1. **Given** a new repository, **When** the `project_context` step runs, **Then** it asks for the
   board and the approval count as before but not for a description, and the written
   `project-context.toml` has no `description` key.
2. **Given** an existing `project-context.toml` with `description`, **When** it is validated,
   **Then** it passes and the value is ignored.
3. **Given** a command or script that still passes `--description`, **When** it runs, **Then** it
   stops with one plain line saying that the description is no longer used and the project
   questions replace it.

---

### Edge Cases

- The adopter stops in the middle of the interview: nothing is written; asking to continue the
  bootstrap later starts the interview again, from the question about an existing document.
- The adopter answers "not sure yet" to every question: the brief is still written, with every
  question listed under Open questions, and the bootstrap continues.
- `project-brief.md` already exists when the step is reached (written by hand or in an earlier
  session), even one not in the standard format: the step is done, the file is used as it is,
  and the interview is not run again. Asked to change an existing brief (for example after a
  review finding), the `project-brief` skill skips the document question, shows the changed brief
  and writes it only after a yes.
- The constitution already exists when this step is first reached (a bootstrap started before this
  feature): the interview is not required and the bootstrap goes on to the next step.
- A repository bootstrapped before this feature has no brief: it still counts as bootstrapped.
- The terminal-only path (`start` without a coding agent): `start` stops at the interview step and
  says, in one line, to answer the project questions in the coding agent, the same way it stops at
  the constitution step today.
- An answer or a provided document contains something that looks like a secret (a token or key):
  the agent stops, does not repeat it, and follows the existing leaked-token rules. Once the adopter
  confirms the token is revoked, it asks for a cleaned document or goes on with question 1. A
  40-character hex string counts only where a token is expected, so a commit hash in a document is
  not a secret.
- The path to an existing document cannot be found or read: the agent says so in one line and asks
  once more; if that fails too, it goes on with question 1.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: The bootstrap MUST have an interview step after the `project_context` step and
  before the constitution step, reported by `check --json` like the other steps, with the skill
  call that runs the new `project-brief` skill, which conducts the interview.
- **FR-002**: The interview MUST ask seven questions, one at a time, in this order: (1) the problem
  and who has it, (2) what the first usable version does, (3) what is out of scope for now, (4) how
  success is measured, (5) the language and framework, (6) where it will run, (7) how strict
  testing is. Together with the unchanged approval-count question asked earlier, in the
  `project_context` step, this makes eight. The question about an existing document (FR-023) is
  not counted: it chooses how to answer, not what the project is.
- **FR-003**: Every question MUST offer exactly two suggested answers that fit what the adopter
  has said so far, plus "propose something for me" and "not sure yet"; the adopter can also type
  their own answer.
- **FR-004**: The agent MUST ask at most one follow-up per question, and only when the answer is
  too vague to write the brief from. A follow-up offers the same choices as FR-003, and its answer
  is marked by its own source (FR-006).
- **FR-005**: The agent MUST write `project-brief.md` at the repository root with: a one-sentence
  summary of the product first, then a section per product question, a "Starting choices" section
  with the team's answers (questions 5–7), an Assumptions section and an Open questions section.
- **FR-006**: Every answer the agent proposed (chosen through "propose something for me", or filled
  in because the answer was still vague after the follow-up) MUST appear under Assumptions as its
  own line naming the item and the proposal; every "not sure yet" answer MUST appear under Open
  questions, and its place in the brief says "Not decided yet.". Marking is per answer, including
  the three Starting choices lines. Answers the adopter gave or picked from the suggestions MUST
  NOT be marked. The summary sentence is not marked; it MUST only restate the answers and add no
  other fact.
- **FR-007**: The agent MUST show the full brief and write it only after the adopter's explicit
  yes to that text, except for fixes during the bootstrap review, which follow the review's rules
  (FR-012).
- **FR-008**: The brief preview MUST start with one line saying what each file answers: the brief,
  what is built and why; the constitution, how the team works; the roadmap, in what order. It
  gives no further sorting rule.
- **FR-009**: The interview step MUST be done when `project-brief.md` exists, and also when the
  constitution already exists (a bootstrap that passed that step before this feature).
- **FR-010**: The constitution skill call MUST tell the skill to read `project-brief.md` and to take
  the technology baseline, the dev environment and the quality gate from it, and to list anything
  it adds itself as an assumption in its summary. The call MUST say that where the product runs for
  users goes into the technology baseline, and that the dev environment (where changes are tried
  out before release) comes from the "Where it runs" answer when it names such a place; otherwise
  the skill proposes one and lists it as its assumption. The roadmap skill call MUST tell the skill
  to draft the first roadmap from the brief and the constitution.
- **FR-011**: The skill calls MUST NOT read the project description any more; the project name
  still comes from `project-context.toml`.
- **FR-012**: The bootstrap pull request MUST commit `project-brief.md` together with the other
  bootstrap files, and its preview MUST list it. The bootstrap review and the completion summary
  MUST name the `project-brief` skill as the way to change the brief.
- **FR-013**: A repository whose bootstrap pull request merged without a brief MUST still count as
  bootstrapped.
- **FR-014**: The bootstrap MUST NOT ask for a project description, and `project-context.toml`
  files written from now on MUST NOT contain one.
- **FR-015**: Validation of `project-context.toml` MUST accept and ignore an existing
  `project.description` key.
- **FR-016**: `bootstrap.py init --description` and `start --description` MUST stop with one plain
  line saying the description is no longer used and that the project questions replace it.
- **FR-017**: `start` without a coding agent MUST stop at the interview step with the instruction to
  answer the project questions in the coding agent, like it stops at the constitution step.
- **FR-018**: In both "guide me" and "do it for me" modes the interview runs the same way: answering
  questions is not a command, so the mode does not change it.
- **FR-019**: `docs/bootstrap.md`, the README, `scripts/README.md`,
  `project-context.example.toml` and the bootstrap-guide skill MUST describe the interview and no
  longer mention the description.
- **FR-020**: The bootstrap-guide evaluation MUST gain scenarios for the interview step, including a
  vague answer ("todo app"), checked for validity without a paid run.
- **FR-021**: Automated tests MUST cover the new step and its done conditions, the skill calls, the
  brief's sections and its assumption and open-question marking (through the skill text), the
  accepted-and-ignored description key and the rejected `--description` flags.
- **FR-022**: The machine-readable status's format version MUST become 2, and the bootstrap guide
  MUST read version 2.
- **FR-023**: Before the first question, the agent MUST ask whether the adopter already has a
  project brief document; revising an existing brief skips this question. If so, the adopter gives
  a path to it (any name or place) or pastes its text, and the agent MUST take the answers from that
  document (they count as the adopter's own and are not marked), give a vague one the one follow-up
  (FR-004), ask only the questions the document does not answer (FR-003 and FR-004 apply to them),
  and write `project-brief.md` in the format of FR-005. When some document text fits no section,
  the preview MUST say so in one line between the purpose line and the brief. A path that cannot
  be read gets one retry, then the interview goes on with question 1. The agent MUST NOT change,
  move, copy or commit the source document, nor save pasted text anywhere else.

### Key Entities

- **Project brief** (`project-brief.md`): what is built and why. A one-sentence summary, the four
  product answers, Starting choices (the team's answers), Assumptions and Open questions. Committed
  in the bootstrap pull request and read by the constitution and roadmap skills.
- **Interview answer**: one answer to one question, with its source: the adopter's own words (typed
  or taken from their document), a picked suggestion, the agent's proposal (an assumption) or "not
  sure yet" (an open question).

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: An adopter answers seven interview questions, with at most one follow-up per
  question; with the approval count asked earlier, the bootstrap asks eight project questions in
  all. The question about an existing document is not one of them.
- **SC-002**: With "todo app" as the first answer and suggestions picked for the rest, the drafted
  constitution names a language, a place it runs and a testing level, all taken from the brief.
- **SC-003**: Every item the agent invented appears under Assumptions or Open questions in the brief,
  or in the constitution or roadmap skill's summary; a reviewer finds no unmarked invented fact.
- **SC-004**: The bootstrap asks no description, and every `project-context.toml` written before this
  feature still validates.

## Assumptions

- The interview runs in the adopter's coding agent through the `project-brief` skill, like the
  constitution and roadmap steps; a terminal-only bootstrap already needs a coding agent for those
  steps.
- The brief lives at the repository root, where `roadmap-write` already looks for it.
- Repositories that already have a constitution are out of scope for the interview (roadmap entry
  010 scope out); their bootstrap goes on without a brief.
- Spec Kit's generated `speckit-constitution` skill is not edited; the brief reaches it through the
  skill call.
- Paid evaluation runs are not part of this feature (roadmap entry 012).
- Implementation starts only after entry 004 is complete (it is).
