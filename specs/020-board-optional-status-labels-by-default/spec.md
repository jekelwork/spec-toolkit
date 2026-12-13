# Feature Specification: Board optional, status labels by default

**Feature Branch**: `298-spec-020-create-and-approve-spec-and-plan`

**Created**: 2026-12-13

**Status**: Draft

**Input**: `ROADMAP.md` entry 020; user description: "SPECIFY_FEATURE_DIRECTORY=specs/020-board-optional-status-labels-by-default — ROADMAP.md entry 020 (Board optional, status labels by default): make the GitHub Projects board an opt-in bootstrap step, and keep each Phase and Epic issue's status as a `status:*` label by default, set with the workflow's own `GITHUB_TOKEN`, so a new project needs no board credential and no board settings on GitHub's web page. The status labels are reconciled by the existing status logic in the status sync, the roadmap sync and the Phase issue sync; the board, its views, its workflows and 005's credential flow become the opt-in path, with the board's Status set by the same logic; `check`, `check --json`, the guide and the docs follow; the Board Status column of `roadmap_status.py` reads the labels, while completion stays an Epic closed as completed and a label never counts as done. Out of scope: removing board support, moving an existing board's history to labels beyond setting the current labels, platforms other than GitHub."

## Clarifications

### Session 2026-12-13

- Q: What happens to an existing project that already has a Projects board when it takes this update? → A: Nothing special: no other project uses the template yet, so no migration path is built or tested; a configuration that names a board is simply opted in.
- Q: How does a new project opt in to the Projects board? → A: `start` asks one question, "Use a Projects board?", with No as the default; the docs show how to turn the board on later.
- Q: Which issues get a status label, and what is the first one? → A: Only Epics and Phases; a new Epic or Phase starts as Planned (a later review added: a new Epic of a `needs-info` entry starts as Backlog, FR-004). Planning (`SPEC:`) issues get no status label; their branch and pull request move their Epic's label.
- Q: How are the five status labels spelled? → A: Lowercase with a space after the colon: `status: backlog`, `status: planned`, `status: in progress`, `status: in review`, `status: done`.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Bootstrap a project with no board and no credential (Priority: P1)

An adopter creates a repository from the template and runs the bootstrap with the defaults. They are
not asked who owns the repository, are not asked to create a board, a GitHub App or a token, and get
no manual step on GitHub's web page for board settings or board workflows. The bootstrap finishes on
a personal account and on an organization the same way.

**Why this priority**: The board credential and the board's web-page steps are the hardest part of
the bootstrap today, and the reason a personal-account adopter is pushed to create an organization.
Removing them from the default path is the main value of this entry.

**Independent Test**: Bootstrap a fresh repository from the template with the default answers, once
under a personal account and once under an organization. Count the to-dos and questions: neither
run asks the owner question or shows a board credential, board workflows or board views to-do, and
`check` reports the bootstrap complete.

**Acceptance Scenarios**:

1. **Given** a new repository under a personal account, **When** the adopter runs the bootstrap with
   the defaults, **Then** no Projects board is created, no board credential is asked for, the
   board-only steps in `check` and `check --json` are reported as done "No board" steps and never
   as to-dos, and the bootstrap completes.
2. **Given** the same under an organization, **When** the adopter runs the bootstrap with the
   defaults, **Then** the steps and the questions are the same as on a personal account.
3. **Given** a bootstrapped project without a board, **When** any status sync workflow runs, **Then**
   it succeeds with the workflow's own token and does not report a missing board credential.

---

### User Story 2 - See each Epic's and Phase's status without a board (Priority: P1)

A maintainer of a project without a board opens the repository's issues, or runs
`python3 scripts/roadmap_status.py`, and sees each Epic's and Phase's current status (Backlog,
Planned, In progress, In review, Done) as one `status:*` label, kept up to date by the same events
that move the board today: a branch, an open pull request, a merged pull request, a closed or
reopened issue.

**Why this priority**: Without a board the labels are the only status view; without them the
default path would lose information the board gives today.

**Independent Test**: In a project without a board, create an Epic and its Phase through the roadmap
sync, push a Phase branch, open a pull request and merge it. After each event the Phase and its Epic
carry exactly one status label matching what the board would show, and `roadmap_status.py` shows the
same value in its status column.

**Acceptance Scenarios**:

1. **Given** the roadmap sync creates a new Epic and its provisional Phase, **When** the sync
   finishes, **Then** each carries exactly one status label, `status: planned`.
2. **Given** an open Phase with no branch, **When** a Phase branch is pushed, **Then** the Phase's
   label becomes `status: in progress` and its Epic's label becomes `status: in progress`.
3. **Given** a Phase with a branch, **When** a trusted pull request for it opens, **Then** the
   Phase's and the Epic's labels become `status: in review`.
4. **Given** a Phase in review, **When** its issue is closed as completed, **Then** its label
   becomes `status: done`; the Epic stays open with `status: in progress` (or `status: in review`) until it is closed.
5. **Given** an Epic closed as completed, **When** the sync runs, **Then** its label is `status: done`.
6. **Given** an issue with two status labels, or one changed by hand to a value the logic does not
   derive, **When** the sync runs, **Then** the issue ends with exactly the one derived label.
7. **Given** an Epic whose label is `status: done` but which is still open, **When**
   `roadmap_status.py` evaluates dependencies, **Then** the Epic does not count as finished; only
   an Epic closed as completed does.

---

### User Story 3 - Opt in to the board (Priority: P2)

An adopter who wants the Projects board chooses it during the bootstrap. They then get today's
board: board creation, the board settings, the board workflows, the views and 005's credential flow
(a GitHub App on an organization, a classic token on a personal account), and the board's Status is
set by the same logic as the labels. The status labels are kept as well.

**Why this priority**: The board stays supported for teams that want a visual board, but it is no
longer on everyone's path.

**Independent Test**: Bootstrap a fresh repository and opt in to the board. `check` lists the board
steps as today; after the credential is set, a Phase branch moves both the board Status and the
label.

**Acceptance Scenarios**:

1. **Given** a new repository, **When** the adopter opts in to the board, **Then** the bootstrap
   offers the owner question, board creation, the board credential, the board workflows and the
   views exactly as before this feature.
2. **Given** an opted-in project with its credential set, **When** the status sync runs, **Then**
   the board Status and the status label of each Epic and Phase agree.
3. **Given** an opted-in project whose board credential is missing or broken, **When** the status
   sync runs, **Then** the labels are still set and the run says the board was skipped.

### Edge Cases

- A person adds, removes or changes a status label by hand: the status sync, which runs on
  `issues: labeled`, puts the derived label back; the label is a view, not an input.
- The sync's own label change does not start another workflow run, because changes made with the
  workflow's own token start no workflows; no workflow may rely on a status label change as its
  trigger.
- A status label is missing from the repository (deleted by hand, or a project bootstrapped before
  this feature): the sync creates it, or reports clearly what is missing, rather than failing
  silently.
- A retired Phase (closed as not planned by the Phase sync, or by hand without the paused marker):
  it carries no status label, as it leaves the board today. A paused Phase (closed as not planned
  with the paused marker) carries `status: backlog`.
- An Epic closed as not planned: its label is `status: backlog`, as its board Status is today.
- An issue that is neither an Epic nor a Phase (typed issues, bugs, the bootstrap issue): no status
  label is added and an existing one is left alone.
- An outsider's issue carrying a pasted roadmap marker: it gets no status label, because markers
  count only with the Epic, Story or Planning label, which only triage rights can set.
- A pull request from a fork of a public repository: it never moves a label, as it never moves the
  board Status today, and it does not start the job that can write issues (FR-021).
- An adopter's own label that starts with `status:` (such as `status: needs-info`): the syncs never
  add, remove or change it, because only the five exact names of FR-001 are status labels.
- Two syncs write the same issue at once and leave it with no status label, two, or a wrong one: the
  next status sync run, at the latest the scheduled full reconcile, corrects it (FR-023).
- The scheduled full reconcile runs on a repository with many issues: it changes only labels that
  differ, so a run with nothing to do writes nothing.

## Requirements *(mandatory)*

### Functional Requirements

**Status labels**

- **FR-001**: The toolkit MUST define five status labels, one per status, named exactly
  `status: backlog`, `status: planned`, `status: in progress`, `status: in review` and
  `status: done`, and the bootstrap MUST create them with the other labels it creates.
- **FR-002**: Every Epic and Phase issue MUST carry exactly one status label,
  derived by the same rules that derive its board Status (issue state and reason, branches,
  trusted open pull requests, and for an Epic its spec-plan issue and Phases). A retired Phase MUST
  carry none. An open Epic with no child work yet is `status: planned`, or `status: backlog` while
  it has the `needs-info` label, and with the board on its board Status is set the same way.
- **FR-003**: The status sync, the roadmap sync and the Phase issue sync MUST set the status labels
  with the workflow's own token, whether or not a board is configured, and MUST remove any other of
  the five status labels from the issue. A status label is exactly one of the five names of FR-001
  (matched as GitHub matches label names, ignoring case, so `Status: Done` is `status: done`); the
  syncs MUST NOT add, remove or change any other label.
- **FR-004**: A new Epic and a new Phase MUST start with `status: planned` (a new Epic of a
  `needs-info` entry with `status: backlog`).
- **FR-005**: Planning (spec-plan) issues MUST NOT get a status label, as they get no board Status
  today; their branch and pull request move their Epic's label.
- **FR-006**: A sync run MUST change a label only when it differs from the derived one, and MUST
  print each change, and in a dry run each change it would make.
- **FR-007**: Workflows MUST NOT use a status label change as their trigger or condition. A
  repository check MUST fail when any `on:` label filter, job or step `if:`, or other workflow
  expression refers to one of the five status label names or to a `status:` label prefix (for
  example `startsWith(github.event.label.name, 'status')`, or a step reading
  `github.event.label.name` to compare it with a status label). The status sync's own unfiltered
  `issues: labeled` trigger is allowed, and the roadmap's `[status: ...]` text is not a match.
- **FR-008**: In the status sync workflow, only the job that writes status labels MUST get the right
  to write issues; no other permission of the workflow is raised. That job MUST receive no board
  secret and use no action other than checkout. With the board on, board updates MUST run in a
  separate job with only the right to read issues.

**Board as an option**

- **FR-009**: The board MUST be off unless the adopter opts in. `start` MUST ask exactly one board
  question ("Use a Projects board?") with No as the default, so pressing Enter keeps the board off;
  the docs MUST show how to turn the board on later.
- **FR-010**: With the board off, the bootstrap MUST NOT ask the owner question, create a board, ask
  for a board credential, or show the board settings, board workflows, board credential or board
  views as to-dos; `check` MUST report the board-only steps as done "No board" steps and count the
  bootstrap complete without them.
- **FR-011**: With the board on, the bootstrap MUST offer the board steps and 005's credential flow
  as before this feature, and the board Status MUST be set by the same logic as the labels.
- **FR-012**: With the board on and its credential missing or failing, the syncs MUST still set the
  labels (label writes run before board calls, and a failing board call never stops them) and MUST
  report that the board was skipped or failed, as they report it today.
- **FR-013**: The board setting MUST be read from the project's configuration, so a project that
  names a board there (such as this repository) is opted in. No migration path, migration step or
  migration test for other existing projects is in scope.
- **FR-014**: `check --json` MUST show whether the board is on, and with the board off MUST NOT list
  the board-only steps as to-dos; a change to the meaning of an existing field MUST follow the
  existing format version rule.

**Overview and completion**

- **FR-015**: `roadmap_status.py` MUST show each Epic's status from its status label, without any
  board access; the board read and its warning MUST go.
- **FR-016**: Completion and dependency checks MUST stay "Epic closed as completed"; a status label,
  including `status: done`, MUST NEVER count as done.

**Documentation and tests**

- **FR-017**: The bootstrap guide (`bootstrap-guide` skill), `docs/bootstrap.md` and the other docs
  that describe the board as required MUST describe the board as optional, the labels as the default,
  and the opt-in.
- **FR-018**: Automated tests MUST cover the label reconciliation for each status and transition,
  the board-off and board-on bootstraps, the `check --json` output, the workflow-trigger check of
  FR-007 (each matched form and the allowed unfiltered trigger), the completion rule of FR-016, an
  adopter's own `status: foo` label left alone, a non-roadmap issue carrying `status: done` left
  alone, the board credential never reaching a label or issue write (FR-019), and the same
  dependency results for an open Epic labelled `status: done` and a closed-completed Epic labelled
  `status: backlog` as with no labels (FR-020).

**Security**

- **FR-019**: Status labels and every other issue write MUST use only the workflow's own
  `GITHUB_TOKEN`. The board credential (GitHub App token or classic token) MUST be used only for
  Projects calls and the issue reads they need (such as an issue's ID to add it to the board), and
  MUST NOT be passed to any label or issue write.
- **FR-020**: No script, gate, hook or skill MAY derive a decision from a status label: not a
  dependency, prerequisite or merge gate, not a start or In Progress move, and not the derived status
  itself. The reconcile reads current labels only to compute what to write. `roadmap_status.py` MUST
  show the label as display data, clearly separate from the roadmap's plan status and from
  completion.
- **FR-021**: Pull request events from forks that the existing trusted-pull-request rule does not
  trust MUST NOT start the job that holds the right to write issues.
- **FR-022**: The status sync MUST run only code from the default branch or, for
  `pull_request_target`, the pull request's base commit; never code from the pull request head, and
  never with checkout credentials persisted.
- **FR-023**: The syncs MUST change labels only on Epic and Phase issues that carry both the
  roadmap marker and the Epic or Story label (stricter than today's board rule, which takes any
  `Story` issue), and MUST NOT change the labels, body,
  state or comments of any other issue. When concurrent syncs leave an Epic or Phase with no, two or
  a wrong status label, the next status sync run MUST correct it; the scheduled full reconcile is the
  authority.

### Key Entities

- **Status label**: one of the five repository labels of FR-001 on an Epic or Phase issue; a view of derived state, never an input (FR-020).
- **Board setting**: whether the project uses a Projects board; off by default, on when the adopter
  opts in or the configuration already names a board.
- **Epic, Phase, spec-plan issue**: the roadmap issues the syncs already create; only Epics and
  Phases carry a status.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: A default bootstrap asks for no board credential and has zero manual steps on GitHub's
  web page for the board, on both a personal account and an organization.
- **SC-002**: A default bootstrap has at least three fewer to-dos or questions than today (owner
  question, board credential, board workflows).
- **SC-003**: After each status-changing event, 100% of open Epics and Phases carry exactly one
  status label that matches the derived status, within one sync run, and at the latest after the
  next scheduled full reconcile.
- **SC-004**: In an opted-in project, the board Status and the label of every Epic and Phase agree
  after a full sync.
- **SC-005**: No dependency or completion check gives a different result with status labels than
  before this feature.

## Assumptions

- The status logic of `scripts/sync-project-status.py` stays the source of the derived status; this
  feature adds a second output (labels), not a second set of rules.
- Labels written with `GITHUB_TOKEN` start no other workflow runs (GitHub's documented behavior);
  so the status sync's own `issues: labeled` trigger does not loop.
- The roadmap sync and the Phase issue sync already have `issues: write`; in the status sync only
  the label-writing job gains it (FR-008).
- Board support, the GitHub App flow of 005 and the views of 007 stay as they are for opted-in
  projects; removing them is out of scope.
- No other project uses the template yet, so there is no migration for existing adopters.
