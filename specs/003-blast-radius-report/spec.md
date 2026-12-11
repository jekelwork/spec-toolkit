# Feature Specification: Blast radius report

**Feature Branch**: `107-spec-003-create-and-approve-spec-and-plan`

**Created**: 2026-12-01

**Status**: Draft

**Input**: `ROADMAP.md` entry 003; user description: "SPECIFY_FEATURE_DIRECTORY=specs/003-blast-radius-report. Roadmap entry 003 \"Blast radius report\" (ROADMAP.md entry 003, including its Notes and open questions; first design in closed issue #87)."

## Clarifications

### Session 2026-12-01

- Q: Which outcomes go on this repository's own irreversible-failure list? → A: Two entries:
  (1) a repository's protection is silently weakened, when `bootstrap_github.py` changes a real
  repository's rulesets, required checks, approvals or board so that changes can get through
  unreviewed; (2) a leak to the public template, when `export_toolkit.py` publishes a file that
  names this repository, its maintainers or its issues, or that contains a secret.
- Q: What triggers the collision recheck when a typed-issue branch starts? → A: (Superseded on
  2026-12-11, see below.) An agent rule in `AGENTS.md`, next to the existing branch-creation rule:
  right after creating the branch, run the collision report for the issue and show its overlaps as a
  warning. No new branch-creating script and no Git hook (a checkout hook would run a branch's code
  just by checking it out).
- Q: How is the Blast radius section added to a feature's `plan.md`? → A: A new mandatory
  (`optional: false`) `after_plan` hook in `.specify/extensions.yml`, backed by a small skill that
  runs the collision report and writes or replaces the section; `speckit-plan` runs it
  automatically.
- Q: Who decides the route and whether an irreversible failure is in reach? → A: The agent that
  writes the block or section, from the project's route table and irreversible-failure list (not
  from the issue's type prefix), escalating to `critical-review` when unsure. No separate
  first-stage classifier agent.
- Q: Which routes does this repository's route table have? → A: Three: `docs` → `default`
  (documentation, skill and agent text); `code` → `implementation` (scripts and their tests);
  `github-write` → `critical-review` (workflows and scripts that write to real repositories, issues,
  boards or the public template). Any route escalates to `critical-review` when a shared contract
  changes (a CLI, a machine-readable format, a hook).
- Q: When a feature has open Phase issues, where does the collision report read its `tasks.md`
  and `plan.md`? → A: From every branch linked to one of its open Phase issues and from
  `origin/main`, combining their citations; a feature where none of them has the files is compared
  with no citations.
- Q: How should the report word its advice and counts for the people who read it? → A: In plain
  words, without jargon (decided by the agent under the maintainer's delegation, for a better user
  experience): each line says what the two items change and what to do: "#1 and #2 change the
  same lines in <file> (...): don't work on both at once", "... change nearby lines in <file>
  (...): do one after the other" (the "same area" class), "... change the same file <file>: fine
  in parallel, expect merge conflicts"; the counts line reads "Compared <n> issues and <m>
  features in progress (<k> name no files; skipped <s> from outside contributors)."; when nothing
  could be compared it starts with "Nothing compared:".
- Q: How does someone name a file whose name is not unique, such as the root `README.md` when
  several `README.md` files exist? → A: With a leading `./` (`./README.md`): a name with a `/` is
  read as a path from the repository root, while a bare name with no `/` counts only when exactly
  one tracked file has it (decided by the agent under the maintainer's delegation).

### Session 2026-12-02

- Q: When an issue's Blast radius block holds a line the command does not write (a hand edit, or a
  hidden provenance line pasted lower in the body), what should writing the block again do? → A:
  Leave that text in place, add a new block and say so; "exactly one block" holds otherwise (#204).
- Q: For a typed issue that is escalated, what is the plan it needs before its branch
  starts? → A: A `## Plan` section in the issue body: the approach, the files to change, how the
  change is verified, and how a mistake would be noticed or undone; an agent on the
  `critical-review` profile reviews it, with the result (without unfixed security findings) as a
  comment on the issue, before its branch starts (what the comment may say: see the later answer
  below).
- Q: When someone outside the project opened a typed issue, what should writing the block with
  `--apply` do? → A: Refuse: nothing is written, the command exits 1 and says to file a typed issue
  owned by the project that links to it, so the block and the plan live only in an issue opened by
  a bot or a repository insider; a maintainer label does not count for writing (#210).
- Q: What may the review result posted on an escalated issue contain, and what happens when the work
  fixes a security problem? → A: That the review ran, its verdict and the findings that do not bear
  on security; in the whole repository, every finding that bears on security, from `code-reviewer`
  or `security-auditor`, stays out of issues and pull requests until its fix is merged on `main`,
  and goes to the user. Work that fixes a security problem that is not public gets no public typed
  issue or `## Plan`: the agent stops and asks the user (#210).
- Q: Should writing the block check that nobody edited the issue body between reading and writing
  it? → A: Yes: the body is read again just before writing; if it changed, or the write fails,
  nothing is written, the command exits 2 and says so, and the block is printed only after a
  successful write (#210).
- Q: How strict should the check of the irreversible-failure list be? → A: Paths with a `.` or
  empty segment, a trailing `/`, a backslash, or leading or trailing whitespace, and outcomes with
  `<`, `>` or `@`, are rejected; the plain validation mode warns, without failing, when a path
  pattern matches no tracked file, and skips the warning when the tracked files cannot be listed
  (#210).
- Q: What should writing the block do when an HTML comment opened above an existing block (and
  never closed before it) hides that block on GitHub? → A: Leave it in place, add a visible new
  block and say that the old one is hidden under an open comment (#210). Only a `<!--` that starts
  a line outside code fences opens a comment, as on GitHub (superseded by the 2026-12-03 answer);
  a block both hidden and holding a line the command does not write gets the "has lines the command
  did not write" message; and a code fence or HTML comment still open where the new block goes is
  closed first, so the new block is always visible (#210).

### Session 2026-12-03

- Q: How should the block command treat HTML comments that GitHub leaves open in ways a
  line-start rule misses (a `<!--` after `>` or a list marker, a second `<!--` later on a line that
  already closed one, a `<!--` inside an HTML block such as `<div>`)? → A: A wider rule: any `<!--`
  outside code fences and code spans that is not closed later on its line opens a comment. One that
  starts a line closes on a line containing `-->`; any other one stays open until a comment that
  starts a line is closed. A comment still open where a new block goes is closed with a blank line
  and a `<!-- -->` line. The rule errs toward adding a block, never toward hiding one (#220;
  research R8 defines which `<!--` starts a line; limited by the #226 answer below).
- Q: The constitution's merge gates record the reason for a rejected review finding in the pull
  request; what does a pull request record for a security finding the maintainer rejects? → A:
  For a security finding the merge gates require fixed, only that a security finding was rejected
  and that the maintainer holds the reason, with no details; the constitution is not changed
  (#220).
- Q: How far should the comment rule model HTML blocks that hold code fences or code spans? → A:
  Only as far as research R8 states; a body that mixes HTML blocks with code may be read differently
  from how GitHub shows it, and a block in such a body can stay hidden after a write. This limit is
  documented and accepted to keep the rule simple, since the command writes only to bodies owned by
  bots and repository insiders and agent-written bodies rarely hold HTML blocks (#226).

### Session 2026-12-11

- Q: After roadmap entry 019 moves the typed-issue rules out of `AGENTS.md` and adds
  `start_work.py`, what triggers the collision recheck when a typed-issue branch starts? → A: The
  `start-work` skill holds the rule, and `scripts/start_work.py` runs the recheck right after it
  creates the branch; there is still no Git hook. This supersedes the 2026-12-01 answer that no
  script creates the branch (maintainer decision, #266; 019 FR-018).

## User Scenarios & Testing *(mandatory)*

### User Story 1 - See which work in flight cites the same files (Priority: P1)

A maintainer or coding agent is about to start work: a new typed issue (`FIX:`, `CHORE:`, `CI:`,
`DOCS:`, `REFACTOR:`, `TEST:`) or a roadmap feature's Phase. They run one collision command,
optionally with a draft of the work they are about to file, and see which other open items cite the
same files, how close the cited lines are, and how many items were compared. Today typed issues are
worked in parallel and keep landing in the same few files, and nothing warns about it.

**Why this priority**: The collision report is the core of the feature. The issue-body block, the
branch-start rechecks and the `plan.md` section all reuse it.

**Independent Test**: With a fixture of open typed issues and features with open Phases whose
citations are known, run the command with and without a draft. Each pair is reported in the
expected class, the counts match the fixture, and "no overlap" and "nothing compared" read
differently.

**Acceptance Scenarios**:

1. **Given** two open typed issues whose bodies cite intersecting line ranges of the same file,
   **When** the command runs, **Then** the pair is reported as "same lines" with the advice "don't
   work on both at once".
2. **Given** two items whose cited ranges in one file are apart but within 60 lines, **When** the
   command runs, **Then** the pair is reported as "same area" (nearby lines) with the advice "do
   one after the other".
3. **Given** two items that cite the same file without line numbers, or with a range wider than 40
   lines, **When** the command runs, **Then** the pair is reported as "same file" with the advice
   "fine in parallel, expect merge conflicts".
4. **Given** a draft of work not yet filed, passed with an ID, **When** the command runs, **Then**
   the draft is compared with every open item, and with an existing item of the same ID replaced
   by the draft.
5. **Given** open items exist but none cites a file the draft cites, **When** the command runs,
   **Then** it says there is no overlap and states how many typed issues and features with open
   Phases it compared, and how many of them cited no files.
6. **Given** nothing could be compared (no open items, or none with citations), **When** the
   command runs, **Then** the output says that nothing was compared, never "no overlap".

---

### User Story 2 - A typed issue is filed with its Blast radius block (Priority: P2)

The agent that files a typed issue already knows the cause and the files. When it creates the
issue, a Blast radius block is written into the issue body: the files it expects to change, the
route and the agent profile for that route, any irreversible failure in reach, and its overlaps with
other work in flight together with the counts compared. Work that has an irreversible failure in
reach, or that changes a shared contract, is escalated: it gets a plan and a review by an agent on
the `critical-review` profile (such as `code-reviewer`) before its branch starts.

**Why this priority**: Typed issues have nothing that orders them, so the issue body at creation is
where the team first sees a collision or a dangerous change.

**Independent Test**: File a typed issue on a scratch pilot repository through the documented
command. The body ends with a Blast radius block in the documented format, with a heading the
command wrote and a hidden provenance line. Running the command again replaces the block instead
of adding a second one.

**Acceptance Scenarios**:

1. **Given** a typed issue's files, route and the project's configuration, **When** the block is
   written, **Then** it lists the files, the route and its profile, the irreversible failures in
   reach (or "none in reach"), and the overlaps with the counts compared.
2. **Given** an irreversible failure is in reach, **When** the block is written, **Then** its first
   line names that failure with its direction and magnitude, the profile is `critical-review`, and
   it says the work needs a `## Plan` section in the issue and a `critical-review` review before
   the branch starts.
3. **Given** a block already exists in the issue body, **When** the block is written again, **Then**
   the old block is replaced and the rest of the body is unchanged. If the old block holds a line
   the command does not write, it is left in place, a new block is added and the command says so.
4. **Given** any block, **When** it is written, **Then** its heading comes from the command, not
   from hand-typed text, and it ends with a hidden provenance line giving the route, the profile and
   how much was compared.
5. **Given** a typed issue opened by someone outside the project, **When** the block is written
   with `--apply`, **Then** nothing is written, the command exits 1 and says to file a typed issue
   owned by the project that links to it.

---

### User Story 3 - Collisions are rechecked when a branch starts (Priority: P3)

Collisions depend on what is in flight at the moment work starts, not when it was planned. When a
roadmap feature's Phase starts implementing, and when a typed issue's branch starts, the collision
report runs again for that work and its overlaps are shown as a warning.

**Why this priority**: The first report can be days old by the time the branch starts; the recheck
keeps the warning current without blocking anyone.

**Independent Test**: With a fixture where another open item cites the same file as the Phase's
`tasks.md`, run the `before_implement` dependency check: the collision appears as a warning, the
result is not a blocker, and no acknowledgement is asked for. Start a typed-issue branch the
documented way and see the same kind of warning.

**Acceptance Scenarios**:

1. **Given** a feature whose `tasks.md` cites a file that another open item cites, **When**
   `roadmap-dependency.check` runs before implementing, **Then** the overlap is reported as a
   warning, per file, and is never part of the blocker set.
2. **Given** a typed issue with a Blast radius block, **When** an agent creates its branch and
   follows the `start-work` skill (or runs `start_work.py`), **Then** the collision report runs for
   that issue and its overlaps are shown as a warning.
3. **Given** the collision report cannot read the open items (no access, network error), **When**
   a recheck runs, **Then** it says the recheck could not run and why, and the branch is not
   blocked.

---

### User Story 4 - A roadmap feature's plan has a Blast radius section (Priority: P4)

A roadmap feature's `plan.md` gets a Blast radius section: the files the plan expects to change,
the route and profile, any irreversible failure in reach, and the overlaps with the counts compared.
It is reviewed in the spec-and-plan pull request, the last point where the answer can still change
the design. The plan template and the `speckit-plan` skill are generated by Spec Kit and are not
edited, so the section is added by a hook.

**Why this priority**: It completes the coverage for roadmap features, and it depends on the
collision report and the block format from the earlier stories.

**Independent Test**: Run `speckit-plan` on a scratch feature: after it finishes, `plan.md` has a
Blast radius section in the documented format, without any change to Spec Kit-generated files.

**Acceptance Scenarios**:

1. **Given** a plan that names the files it expects to change, **When** planning finishes, **Then**
   `plan.md` has a Blast radius section whose first sentence names the irreversible failure in reach
   (with direction and magnitude) or says in one sentence that none is in reach.
2. **Given** the section already exists, **When** planning runs again, **Then** the section is
   replaced, not duplicated.

### Edge Cases

- A bare filename that matches several tracked files (two `README.md`) is ignored rather than
  guessed, because a guess invents collisions; a basename that matches exactly one tracked file
  counts as that file. Writing `./README.md` names the root file.
- A cited path that is not tracked by Git (a typo, a deleted file) is ignored and does not count as
  a citation.
- Files of any type count, including `json` files and files without an extension such as `LICENSE`.
- Two items overlap in several places: the pair is reported once, with its tightest evidence (same
  lines before same area before same file), never the union of their spans.
- `tasks.md` paths carry no line numbers, so overlaps with a Phase are reported per file ("same
  file").
- A typed issue body that has no Blast radius block is still read for citations, and is counted as
  compared.
- The project's configuration has no irreversible-failure list: the report says no list is set,
  never "none in reach".
- A route that is not in the route table, or a profile that is not defined in `agents.toml`: the
  configuration check fails with a message that names the route or profile.
- An item compared with itself (the draft has the same ID as an open item) is never reported as its
  own overlap.
- A Blast radius block that holds a line the command does not write (a hand edit, or a hidden
  provenance line pasted lower in the body): writing again leaves that text in place, adds a new
  block and says so.
- A Blast radius block hidden on GitHub under an HTML comment opened above it and not closed before
  it: writing again leaves it in place, adds a visible new block and says the old one may be
  hidden. This holds for a comment opened indented, after `>` or a list marker, after a comment
  closed earlier on the same line, or inside an HTML block, which a later `-->` line does not close
  on GitHub.
- A stray `<!--` in plain text that GitHub shows as text: it still counts as an open comment, so
  writing again may add a needless new block; it never hides one.
- A body that mixes HTML blocks with code: the command may read it differently from how GitHub
  shows it, and a block can stay hidden after a write (research R8).
- A body that ends inside an open code fence or HTML comment: the fence or comment is closed before
  the new block, so the new block is still visible and the text before it is unchanged.
- The issue body is edited by someone else after the command read it: the body is read again just
  before writing, and when it changed nothing is written and the command exits 2 and says to run it
  again (a very short window between that read and the write remains).
- An irreversible-failure path that can never match a tracked file as written (a `.` or empty
  segment such as `./docs/**` or `docs//x`, a trailing `/`, a backslash, surrounding whitespace) is
  rejected; one that is well formed but matches no tracked file yet only gives a warning, so a
  path for a file still to be added can be listed.

## Requirements *(mandatory)*

### Functional Requirements

**Configuration**

- **FR-001**: `project-context.toml` MUST hold, per adopter, an irreversible-failure list (a short
  list of concrete outcomes that nobody can undo and nobody notices by looking) and a
  route-to-profile table whose profiles name profiles defined in
  `agent-definitions/agents.toml`.
- **FR-002**: The project-context validation MUST reject a route table entry that names an unknown
  profile, an empty route name, or a malformed irreversible-failure entry, with a message naming the
  entry. A malformed entry includes a path with a `.` or empty segment, a trailing `/`, a
  backslash, or leading or trailing whitespace, and an outcome with `<`, `>` or `@`. The plain
  validation mode MUST warn, without failing, when a path pattern matches no tracked file, and
  skip that warning when the tracked files cannot be listed. Both settings MUST be optional: a
  project without them still validates, and reports say the setting is missing.
- **FR-003**: `project-context.example.toml` MUST show both settings with neutral example values
  (no names of adopters, maintainers or this repository).

**Collision report**

- **FR-004**: A collision command MUST read file citations from the bodies of open typed issues and
  from the `tasks.md` and `plan.md` of features that have an open Phase issue.
- **FR-005**: It MUST extract `path:line`, `path:from-to` and bare-path citations, and bare
  filenames resolved against the files Git tracks only when the basename is unambiguous; a leading
  `./` names a path from the repository root. Citations of files Git does not track MUST be
  ignored.
- **FR-006**: It MUST group citations by file and classify each pair of items as "same lines"
  (ranges intersect), "same area" (ranges within 60 lines), or "same file" (no line numbers, or a
  range wider than 40 lines), keeping only the tightest evidence for each pair.
- **FR-007**: It MUST accept a draft of an item that is not filed or not updated yet, with an ID,
  and compare it as if it were open, replacing an open item with the same ID.
- **FR-008**: Every report MUST state how many typed issues and features with open Phases it
  compared and how many of them cited no files, and MUST say "nothing compared" instead of "no
  overlap" when nothing could be compared.
- **FR-009**: When the open items cannot be read, the command MUST exit with a clear error that says
  what could not be read; it MUST never report "no overlap" in that case.
- **FR-010**: Overlaps MUST be warnings: no collision ever blocks a branch, a merge or a check.

**Blast radius block and section**

- **FR-011**: A command MUST write the Blast radius block into a typed issue's body: the heading
  (written by the command), the files expected to change, the route and its profile, the
  irreversible failures in reach or "none in reach", and the overlaps with the counts compared.
  Writing it again MUST replace the block and leave the rest of the body unchanged; a block that
  holds a line the command does not write, or that sits under an HTML comment opened above it and
  not closed before it (research R8), MUST be left in place, with a new block added and a note
  saying which of the two it is (the first, when both hold); the new block MUST be visible, so a
  code fence or HTML comment still open where it goes is closed first. In a body that mixes HTML
  blocks with code, which research R8 does not fully model, a block under an open comment may not
  be detected and can stay hidden after a write. A `<!--` outside code fences and
  code spans that is not closed later on its line opens a comment; one at the very start of a line,
  outside an HTML block, closes at the next `-->`, any other one only when such a line comment is
  closed, and the command closes one with a blank line and a `<!-- -->` line (research R8). The
  command MUST write nothing, and exit 1, for an issue whose author is not a bot or a repository
  insider, whatever labels the issue carries (research R4), saying to file a typed issue owned by
  the project that links to it. It MUST read the body again just before writing and, when the body
  changed or the write fails, change nothing and exit 2; with `--apply` the block is printed only
  after the write succeeded.
- **FR-012**: When an irreversible failure is in reach, the block and the `plan.md` section MUST name
  it in their first sentence with its direction and magnitude, and MUST set the profile to
  `critical-review`; when none is in reach, they MUST say so in one sentence.
- **FR-013**: Work with an irreversible failure in reach, or that changes a shared contract, MUST
  be escalated: a plan and a review by an agent on the `critical-review` profile before its branch
  starts. For a typed issue, the plan is a `## Plan` section in the issue body giving the approach,
  the files to change, how the change is verified, and how a mistake would be noticed or undone, and
  the review's result is a comment on the issue saying that the review ran, its verdict and the
  findings that do not bear on security; for a roadmap feature the plan is its `plan.md`. In the
  whole repository, every finding that bears on security, from `code-reviewer` or
  `security-auditor`, MUST stay out of issues and pull requests until its fix is merged on `main`,
  and goes to the user; when the maintainer rejects such a finding that the constitution's merge
  gates require fixed, the pull request records only that a security finding was rejected and that
  the maintainer holds the reason. Work that fixes a security problem that is not public MUST NOT
  get a public typed issue or `## Plan`: the agent stops and asks the user. For a shared-contract
  change, the agent first suggests a roadmap entry, as `AGENTS.md` already asks; if the user keeps
  the typed issue, it gets the `## Plan` section.
- **FR-014**: The agent writing the block or section MUST choose the route from the route table and
  judge the irreversible failures in reach from the project's list, not from the issue's type
  prefix; when unsure, it MUST escalate to `critical-review`. No separate classifier agent is used.
- **FR-015**: Each block and section MUST end with a hidden provenance line giving the route, the
  profile and how much was compared.
- **FR-016**: The `start-work` skill (formerly `AGENTS.md`) MUST have the rule that an agent filing
  a typed issue writes its Blast radius block through the command, and the escalation rule in
  FR-013.
- **FR-017**: A roadmap feature's `plan.md` MUST get a Blast radius section with the same content as
  the block, added by a mandatory `after_plan` hook registered in `.specify/extensions.yml` and
  backed by a skill in `.agents/skills/`, without editing Spec Kit-generated files.

**Branch-start rechecks**

- **FR-018**: `roadmap-dependency.check` (`before_implement`) MUST run the collision report for the
  feature being implemented and show its overlaps as a warning, never as part of the blocker set and
  never needing acknowledgement.
- **FR-019**: When a typed-issue branch starts, the collision report MUST run for that issue and its
  overlaps MUST be shown as a warning. The trigger is the `start-work` skill's rule next to the
  branch-creation rule (run the report right after creating the branch); `scripts/start_work.py`
  (roadmap entry 019) runs it right after it creates the branch. No Git hook runs it.

**Documentation and tests**

- **FR-020**: The commands, the configuration, the block format and the rechecks MUST be documented
  (`scripts/README.md` and the relevant `docs/` page), and the published files MUST stay neutral.
- **FR-021**: Each behaviour MUST have automated tests that run without network access, against
  fixtures of open items.

### Key Entities

- **Irreversible failure**: a concrete outcome that nobody can undo and nobody notices by looking,
  with the areas of the repository that put it in reach. Two or three per project.
- **Route**: a kind of work (for example a fix, a docs change, a workflow change) mapped to an agent
  profile from `agents.toml`; any route escalates to `critical-review` when an irreversible failure
  is in reach or a shared contract (a CLI, a machine-readable format, a hook) changes.
- **Work item**: an open typed issue, a feature with an open Phase, or a draft, with its ID and its
  file citations.
- **Citation**: a tracked file, optionally with a line or a line range.
- **Overlap**: a pair of work items, the shared file, and its class (same lines, same area, same
  file).
- **Blast radius report**: files, route, profile, irreversible failures in reach, overlaps, counts
  compared and the hidden provenance line; written as an issue-body block or a `plan.md` section.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: On a fixture with known overlaps, every pair is reported in its expected class and no
  pair is reported twice.
- **SC-002**: In 100% of runs, a reader can tell "no overlap" from "nothing compared" from the
  output alone, and sees how many items were compared.
- **SC-003**: Every typed issue filed through the documented command after this feature ships has
  exactly one Blast radius block with a provenance line, also after it is written again, unless
  the block holds a line the command does not write, a provenance line was pasted lower in the
  body, or a `<!--` above the block counts as an open comment (research R8).
- **SC-004**: No collision blocks a branch, merge or check; every recheck failure is reported as a
  warning with its cause.
- **SC-005**: The collision report for a repository with 50 open items finishes within 30 seconds.
- **SC-006**: No Spec Kit-generated file is changed by hand to add the `plan.md` section.

## Assumptions

- GitHub is the only platform; open items are read with the `gh` CLI the toolkit already uses.
- Citation overlap is a proxy for edit overlap; false positives are preferred to missed
  collisions, so the 60-line and 40-line thresholds start at those values and may be tuned later.
- Only the current issue body is read for a typed issue; the Blast radius block is replaced in place,
  so the latest version is always the one compared.
- A feature's `tasks.md` and `plan.md` are read from every branch linked to one of its open Phase
  issues and from `origin/main`, and their citations are combined, because `tasks.md` reaches `main`
  only when a Phase merges; a feature where none of them has the files is compared with no
  citations.
- All issues in one repository share its visibility, so this version has no handling for
  confidential items.
- This repository's own irreversible-failure list and route table live in its
  `project-context.toml`, which is not published to the template. Its irreversible-failure list has
  two entries: silently weakened repository protection (what `bootstrap_github.py` changes in a real
  repository) and a leak to the public template (what `export_toolkit.py` publishes). Its route
  table has three routes: `docs` → `default`, `code` → `implementation`, `github-write` →
  `critical-review`.
- No report is written per `T###` task, and none in a roadmap entry, because no files are known yet
  at that point.
