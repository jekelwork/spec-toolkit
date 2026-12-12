# Feature Specification: PR blast radius report

**Feature Branch**: `223-spec-017-create-and-approve-spec-and-plan`

**Created**: 2026-12-12

**Status**: Draft

**Input**: `ROADMAP.md` entry 017; user description: "On each pull request, CI works out a blast
radius from the pull request's actual diff and posts it on the pull request, so the human reviewer
can decide how carefully to review."

## Clarifications

### Session 2026-12-12

- Q: How should the report workflow be triggered so that pull request code never runs with a write
  token? → A: One `pull_request_target` workflow that checks out only the base commit, reads the
  diff through the API and posts the comment, as `pr-conventions.yml` does; no second
  `workflow_run` workflow.
- Q: Should the report run on a fork pull request right away, although principle V asks for
  maintainer approval before fork pull requests' workflows run? → A: Yes, right away: it runs no
  pull request code, only base-branch code on API data, as `pr-conventions.yml` already does; the
  pull request records that the approval rule guards running untrusted code.
- Q: When no irreversible failure and no level-setting file is touched, what makes a pull request
  low rather than normal? → A: Route paths decide: each route gets optional `paths` globs, and a
  file's level comes from its route's profile (`default` low, `implementation` normal,
  `critical-review` high); the pull request takes the highest, a file in no route is normal, and
  there is no size threshold.
- Q: Which open work should the report compare a pull request's changed lines with? → A: Other
  open pull requests by their changed lines, plus open typed issues and features with open Phases
  by their 003 citations.
- Q: Besides the comment, should the level also be set as a label or a check status? → A: No,
  comment only: no label or check that could be changed by hand or made required by mistake; 018
  reads the comment's hidden provenance line.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - See a pull request's danger level computed from its diff (Priority: P1)

A maintainer opens a pull request, made by a coding agent or a person, and wants to know how
carefully to review it. Today the only risk statement is what the author wrote: the `Door:` line
and the Blast radius block of 003, both based on the files the author named up front, which are
often wrong. With this feature, CI reads the files and lines the pull request actually changes,
and posts one comment that gives a danger level (low, normal or high), the irreversible failures
from `[blast_radius]` that the changed files touch, the review profile, and the counts of what it
compared. The comment is updated in place on every push.

**Why this priority**: The level from the real diff is the point of the feature; the overlaps
(story 2), the hardening (story 3) and the docs (story 4) build on it, and 018 (auto-merge) will
read this level.

**Independent Test**: On a pilot repository with a `[blast_radius]` section, open pull requests
that change (a) only documentation, (b) a script outside every failure's `paths`, (c) a file in a
failure's `paths`, and (d) `project-context.toml`. Each gets one comment with the expected level
and failures; pushing again to (b) updates the same comment instead of adding one.

**Acceptance Scenarios**:

1. **Given** a pull request whose changed files match a failure's `paths`, **When** CI runs,
   **Then** the comment says high and names that failure with its outcome.
2. **Given** a pull request that changes `project-context.toml`, the report workflow, or a script
   or rule that computes the level, **When** CI runs, **Then** the comment says high and says the
   change touches the files that set the level.
3. **Given** a pull request whose changed files match no failure and no level-setting file,
   **When** CI runs, **Then** the comment gives low or normal by the level rules (FR-007) and
   says that no irreversible failure is in reach.
4. **Given** a pull request that already has the report comment, **When** a new commit is pushed,
   **Then** the same comment is updated and no second report comment appears.
5. **Given** the pull request's head changes the level rules or the failure list to make itself
   low, **When** CI runs, **Then** the level is computed with the base branch's rules and
   configuration, and the change itself makes the level high.

---

### User Story 2 - See which open work changes the same files (Priority: P2)

The reviewer also wants to know whether the pull request collides with other work in flight. The
comment lists the overlaps between the pull request's changed files and lines and the other open
work, in the plain-words classes of 003 ("change the same lines", "change nearby lines", "change
the same file"), with the counts of what was compared, so "no overlap" and "nothing compared" read
differently.

**Why this priority**: Overlaps help decide the merge order, but the level is useful without them.

**Independent Test**: With two open pull requests on a pilot repository that change intersecting
lines of one file, and an open typed issue citing that file, the report on each pull request lists
the other pull request as "same lines" and the issue in its class, with the counts.

**Acceptance Scenarios**:

1. **Given** another open item whose changes or citations intersect the pull request's changed
   lines, **When** CI runs, **Then** the comment lists that pair as "same lines" with 003's advice.
2. **Given** no other open item touches the changed files, **When** CI runs, **Then** the comment
   says there is no overlap and how many items it compared.
3. **Given** the open items cannot be read, **When** CI runs, **Then** the comment says the overlaps
   could not be checked and why, and still gives the level.
4. **Given** the pull request's own issue or feature is among the open items, **When** CI runs,
   **Then** it is not reported as overlapping with the pull request.

---

### User Story 3 - The report is safe on pull requests from forks (Priority: P3)

An outside contributor opens a pull request from a fork. The report still appears, but no code
from the pull request runs with a write token or a secret, nothing the pull request saves is
trusted, and nobody but the workflow can write or fake the report comment.

**Why this priority**: The toolkit is published as a template, and every adopter inherits the
workflow; a weakness here spreads to every project (principle V). It ranks after stories 1 and 2
only because it hardens them rather than adding what the reviewer sees.

**Independent Test**: From a fork of a pilot repository, open a pull request that edits the
report workflow, the level rules and the failure list, and adds a step that prints the
environment. The report comes from the base branch's code and says high; no secret or write token
reaches the fork's code; a comment typed by the contributor with the report's hidden marker is
not taken as the report.

**Acceptance Scenarios**:

1. **Given** a fork pull request, **When** CI runs, **Then** no pull request code runs, the report
   is computed with base-branch code and configuration, and no secret is available to the run.
2. **Given** a comment with the report's hidden marker that the workflow did not write, **When** CI
   runs, **Then** that comment is neither updated nor read as the report, and the workflow writes
   its own.
3. **Given** a fork pull request from an outside contributor, **When** it is opened, **Then** the
   report is posted right away, without waiting for maintainer approval (FR-015).

---

### User Story 4 - An adopter turns the report on and understands it (Priority: P4)

A team that created its project from the template wants the report. The documentation tells them
what the comment says, how the level is worked out, which settings in `project-context.toml` it
reads, what it reports when `[blast_radius]` is missing, and that the level never blocks a merge.

**Why this priority**: Needed to publish the feature, but only once the report works.

**Independent Test**: Follow the documentation on a fresh project from the template, with and
without a `[blast_radius]` section, and get the expected comment on a test pull request.

**Acceptance Scenarios**:

1. **Given** a project without a `[blast_radius]` section, **When** a pull request is opened,
   **Then** the comment says "none configured" for the failures and still gives a level.
2. **Given** the docs, **When** an adopter reads them, **Then** they can tell which files set the
   level and why changing them is always high.

---

### Edge Cases

- The files API leaves out a file's line ranges (a binary file, a very large diff, a rename
  without changes): the file counts as changed as a whole.
- A pull request changes more files than the files API can list (3000): the report fails closed,
  says it could not read every file, and gives high.
- A renamed or deleted file is matched against the failures' `paths` by both its old and new path.
- The base branch's `project-context.toml` is invalid: the comment says the configuration could not
  be read, and the level is high.
- Two pushes in quick succession: only the latest run's report stays; an older run never
  overwrites a newer head's report.
- A draft pull request gets the report like any other.
- The pull request body says `Door: two-way` and the level is high: the comment points out the
  mismatch; it never changes the body or fails a check.
- The workflow cannot post the comment (permissions, API failure): the run fails visibly, and no
  stale report from an older head is left looking current.

## Requirements *(mandatory)*

### Functional Requirements

**Trigger and trust**

- **FR-001**: On every pull request to the default branch (opened, reopened, a new push, or ready
  for review), CI MUST compute the blast radius report and post it on the pull request.
- **FR-002**: The report MUST be computed only from base-branch code and configuration and from the
  pull request's changed files and line ranges read through the GitHub API; no code or file from
  the pull request's head is run or read as configuration.
- **FR-003**: The workflow MUST have no secrets and least-privilege permissions (principle V), and
  no pull request code MUST run with a write token. It MUST be one `pull_request_target` workflow
  that checks out only the base commit and reads the diff through the API, the pattern
  `pr-conventions.yml` already uses.

**Level**

- **FR-004**: The report MUST give one level: low, normal or high.
- **FR-005**: The level MUST be high when any changed file matches the `paths` of an irreversible
  failure in the base branch's `[blast_radius]` list.
- **FR-006**: The level MUST be high when the pull request changes any file that sets the level:
  `project-context.toml`, the report workflow, and the scripts and rule files that compute the
  level, listed in one place in base-branch code.
- **FR-007**: Otherwise each changed file MUST take its level from the profile of the route whose
  `paths` match it: `default` gives low, `implementation` gives normal, `critical-review` gives
  high; a file that matches no route is normal, and the pull request takes the highest level of its
  files. There is no size threshold. These rules MUST be kept in one place and tested.
- **FR-008**: Each route in `[blast_radius.routes]` MUST be able to carry optional `paths` globs,
  checked like the failures' `paths` (003 FR-002); a route without `paths` matches no file, so
  existing configurations stay valid and give normal. When a file matches more than one route, the
  route with the stronger profile wins.
- **FR-009**: The report's review profile MUST be `critical-review` when the level is high, and
  otherwise the profile of the route that set the level (`implementation` for a file in no route).
- **FR-010**: A file whose line ranges the API leaves out MUST count as a whole-file change, and a
  pull request whose files the API cannot all list MUST be high.
- **FR-011**: The level MUST never block a merge or fail a check; it only informs the reviewer. It
  MUST be posted only in the comment: no label and no check status.

**Comment**

- **FR-012**: The comment MUST give the level and the reason for it, the irreversible failures in
  reach with their outcomes (or "none", or "none configured"), the review profile, the overlaps,
  and the counts of what was compared, in the plain words of 003's report, and end with a hidden
  provenance line giving the level, the profile, the base commit and the head commit it rated.
- **FR-013**: There MUST be exactly one report comment per pull request, written only by the
  workflow and updated in place on every run; a comment carrying the report's marker from any
  other author MUST be ignored.
- **FR-014**: When the pull request body's `Door:` line says two-way and the level is high, the
  comment MUST say so; the declared door is never used to set the level.

**Forks**

- **FR-015**: Fork pull requests MUST be handled safely and consistently with principle V's rule
  that outside contributors' fork pull requests need maintainer approval before their workflows
  run. The report MUST run on a fork pull request right away, without that approval, because it
  runs no pull request code: the rule guards running untrusted code, and this run reads the diff
  only as data, as `pr-conventions.yml` already does. The pull request that adds the workflow MUST
  record this reading of the rule (constitution governance: a deviation is justified in the pull
  request).

**Overlaps**

- **FR-016**: The comment MUST list overlaps between the pull request's changed files and lines and
  the other open work, using 003's collision classes and thresholds, leaving out the pull request's
  own issue or feature.
- **FR-017**: Other open pull requests MUST be compared by their changed files and line ranges, and
  open typed issues and features with open Phases by 003's citations.
- **FR-018**: When the open items cannot be read, the comment MUST say the overlaps could not be
  checked and why, and still give the level.

**Documentation and tests**

- **FR-019**: The workflow, the comment, the level rules, the settings read and the fork behaviour
  MUST be documented for adopters, in published files that name no adopter or this repository
  (principle VI).
- **FR-020**: Each behaviour MUST have automated tests that run without network access, written
  before the code (principle IV), including guard tests showing that a head change to the
  level-setting files cannot lower the level.
- **FR-021**: The workflow change MUST get a `security-auditor` pass before its pull request
  (principle V).

### Key Entities

- **Changed file**: a path in the pull request's diff, with its previous path for a rename, its
  status, and its changed line ranges, or "whole file" when the API gives none.
- **Level**: low, normal or high, with the reason that set it (a failure in reach, a level-setting
  file, or the route that matched the file).
- **Route paths**: optional globs on a route in `[blast_radius.routes]` that map changed files to
  the route and its profile.
- **Level-setting files**: the configuration, workflow, scripts and rules that compute the level;
  any change to them is high.
- **PR blast radius report**: the level and reason, the failures in reach, the profile, the
  overlaps, the counts and the hidden provenance line, posted as one comment.
- **Open item**: another open pull request (by its changed lines) or an open typed issue or feature
  (by its 003 citations).

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: Every pull request to the default branch has exactly one report comment within five
  minutes of each push, and it names the head commit it rated.
- **SC-002**: On a fixture of diffs with known expected levels, 100% get the expected level, and no
  diff that touches a failure's `paths` or a level-setting file is rated below high.
- **SC-003**: No change in a pull request's head (code, configuration or comment) lowers the level
  its own report gives, shown by guard tests and one fork pull request on a pilot repository.
- **SC-004**: A reader can tell "no overlap" from "nothing compared" from the comment alone in 100%
  of reports.
- **SC-005**: No report ever blocks a merge or fails a required check.
- **SC-006**: The first 30 rated pull requests in this repository give 018 the evidence its entry
  asks for: the maintainer can record, per pull request, whether the level matched the review it
  needed.

## Assumptions

- GitHub is the only platform; the report uses the GitHub API and the `gh` CLI already in CI.
- The report reuses 003's pieces: the irreversible-failure list and its `paths` globs, the route
  table and profiles, the collision classes and thresholds (60 and 40 lines) and the report
  wording; it does not change how 003's issue-body block or `plan.md` section are written.
- Any change to `project-context.toml` counts as a change to the files that set the level, not only
  a change inside `[blast_radius]`, because the file is small, rarely changed, and a whole-file
  rule cannot be fooled by moving the section.
- The comment's markdown is the only output; no report file is saved between runs.
- A coding agent or model never runs in CI (out of scope); the level comes only from rules.
- This repository's own `[blast_radius]` section (two failures, three routes) is used as the first
  real configuration; its three routes get `paths` (for example documentation and skill text for
  `docs`, scripts and tests for `code`, workflows for `github-write`).
- The agent-written route of 003's issue block and `plan.md` section stays the agent's choice; the
  new route `paths` are read only by this report.
