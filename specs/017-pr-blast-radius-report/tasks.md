---
description: 'Task list for PR blast radius report'
---

# Tasks: PR blast radius report

**Input**: Design documents from `specs/017-pr-blast-radius-report/` (plan.md, spec.md, research.md
R1–R12, data-model.md, contracts/, quickstart.md)

**Tests**: Required. Constitution IV (quality gate) applies: every behaviour change has a test task
written before its implementation task, and the test is shown failing before the implementation
makes it pass; every guard test is shown failing with the rule it protects removed (FR-025). Tests
use `unittest` and `scripts/fake_github.py` (extended where needed) for every `gh` call; no test
calls the network.

**Organization**: Each `## Phase` is one GitHub Phase issue and one pull request, in the plan's
order. Phase 1 rates every pull request safely (User Stories 1 and 3, the MVP); Phase 2 adds the
overlaps (User Story 2); Phase 3 is the adopter documentation and the pilot runs (User Story 4).
Each Phase starts after the previous Phase's pull request is merged.

## Format: `[ID] [P?] [Story] Description`

- **[P]**: Can run in parallel (different files, no dependencies on incomplete tasks)
- **[Story]**: Which user story this task belongs to (US1–US4)

---

## Phase 1: Rating, safely (User Stories 1 and 3, Priority: P1) 🎯 MVP

**Goal**: every pull request to the default branch gets one comment with a level, a reason, the
failures in reach and the review profile, written by a locked-down `pull_request_target` workflow
that runs only default-branch code (FR-001–FR-019, FR-024–FR-026; overlaps come in Phase 2).

**Independent Test**: offline, `python3 -m unittest scripts/test_pr_blast_radius.py
scripts/test_pr_blast_radius_workflow.py scripts/test_project_context.py scripts/test_blast_radius.py`
passes, including guard tests shown failing with their rule removed; after the merge, pull requests
in this repository get the levels in quickstart.md's table.

### Tests first (write, run, show failing)

- [x] T001 [P] [US1] Add tests to `scripts/test_project_context.py` for route values that are an inline table `{ profile = "...", paths = [...] }` (contracts/project-context.md): `profile` required and non-empty, `paths` optional list of strings, any other key an error naming it, each pattern checked like `irreversible_failures[].paths`; `check_route_profiles` checks the `profile` of both forms; the plain validation warns, without failing, when a route pattern matches no tracked file; a string route stays valid
- [x] T002 [P] [US1] Add tests to `scripts/test_blast_radius.py` that `blast_config` turns table routes into `routes` (name → profile) and `route_paths` (name → patterns, empty for a string route), and that `issue-block`, `plan-section` and `recheck` behave the same with table routes as with string routes
- [x] T003 [P] [US1] Create `scripts/test_pr_blast_radius.py` with diff-parsing tests (research R3, data-model ChangedFile): removed-line runs give old-side ranges; added lines with no removed line give a one-line range at the old line they follow (line 1 at the top); context lines are not counted; a renamed file's ranges belong to `previous_filename`; a file without `patch` is a whole-file change; more than 50 ranges in one file make it a whole-file change
- [x] T004 [US1] Add rating tests to `scripts/test_pr_blast_radius.py` (research R4, contracts/comment-format.md reason sentences): the rules apply in order (incomplete list or budget below the lower reserve, unreadable configuration, level-setting file, failure in reach, routes); each rule gives its exact reason sentence; a new or previous path counts; profile → level is `default` low, `critical-review` high, any other normal; a path in no route is normal with profile `implementation`; the highest level wins and, on a tie between routes, the first route in file order; no files is low; no route table gives normal; the profile is `critical-review` whenever the level is high
- [x] T005 [US1] Add guard tests to `scripts/test_pr_blast_radius.py` for the level-setting files (research R5): every change under `.github/workflows/` or `.github/actions/` is high; an added or renamed-to `scripts/<name>.py` whose `<name>` is in `sys.stdlib_module_names` is high; walking the imports of `scripts/pr_blast_radius.py` with `ast` finds no module under `scripts/` missing from `LEVEL_FILES`; every file-name string literal with an extension other than `.py` in those modules is in `LEVEL_FILES` or on the overlap-data list; show each guard failing with its rule removed
- [x] T006 [US1] Add rendering tests to `scripts/test_pr_blast_radius.py` (contracts/comment-format.md): the rated comment's lines and order; "none in reach" and "none configured"; at most five file names then "and <n> more"; the door note only for a two-way body with a high level, read with `pr_conventions.visible_pr_body_lines` (a `Door:` inside a comment or code block does not count); the marker line fullmatches the contract regex; the "not rated" form replaces the whole body; in Phase 1 the comment has no Overlaps and Compared lines (T021 adds them)
- [x] T007 [US3] Add safe-name tests to `scripts/test_pr_blast_radius.py` (FR-016, research R10): names with a backtick, `<!--`, `@team`, `#123`, `[x](y)`, a space or a non-ASCII letter are shown as "a file whose name cannot be shown" in the reason and failure lines and still count for every rule; names matching `[A-Za-z0-9._/+-]+` are shown in backticks
- [x] T008 [US1] Add run tests to `scripts/test_pr_blast_radius.py` with a fake `gh` (contracts/cli.md, research R3 and R7): reads happen in the order rate limit, pull request (H1), file pages, pull request (H2); when H2 differs from H1 nothing is written and the exit is 0; `changed_files >= 3000` reads no file pages and rates high; fewer entries than `changed_files` rates high; below 100 remaining requests no file pages are read and the level is high, rechecked before file pages after the first; a non-integer or non-positive pull request number exits 1
- [x] T009 [US3] Add comment-writing tests to `scripts/test_pr_blast_radius.py` (research R7, FR-015, FR-017, FR-005): comments are read from the last page backwards, at most 10 pages; only comments by `github-actions[bot]` that start with `## Blast radius:` and end with the marker count; the newest is updated and the other reports read are deleted; a marker comment by anyone else, and a bot comment that quotes a marker mid-body, are neither updated nor deleted; with no report a new one is created; `--apply` and `--not-rated` exit 1 unless `GITHUB_ACTIONS=true`; a failure after the comment was found writes the "not rated" form and exits 2; `--not-rated` skips when the report already rates the current head; with `--apply` the log gets one summary line, not the comment
- [x] T010 [US3] Create `scripts/test_pr_blast_radius_workflow.py` (research R2 and R11) that reads `.github/workflows/pr-blast-radius.yml` and checks: `pull_request_target` with types `opened`, `reopened`, `synchronize`, `ready_for_review` only; a job `if:` comparing the base ref with the default branch; permissions exactly `contents: read`, `issues: read`, `pull-requests: write`; no `secrets.`; no `${{` inside `run:`; `${{ }}` only for the allowed expressions in their allowed places; one SHA-pinned `actions/checkout` with `ref: ${{ github.sha }}` and `persist-credentials: false`; exactly two `run:` steps, the second with `if: failure() || cancelled()` running `--not-rated`; step timeouts 4 and 1 and job timeout 6; concurrency per pull request with `cancel-in-progress` and its comment; no `head.sha`, `head.ref`, `refs/pull/`, `merge_commit_sha`, cache or artifact action; the script it runs is in `LEVEL_FILES`; show each check failing on a broken copy of the workflow

### Implementation

- [x] T011 [US1] Accept table routes in `scripts/project_context.py` (`validate_blast_radius`, `check_route_profiles` and the unmatched-pattern warning) until T001 passes
- [x] T012 [US1] Add `route_paths` to `BlastConfig` in `scripts/blast_radius.py` (`blast_config` keeps `routes` as name → profile) until T002 passes
- [x] T013 [US1] Create `scripts/pr_blast_radius.py` with the diff parsing (`ChangedFile`, `FileList`) until T003 passes
- [x] T014 [US1] Add `LEVEL_FILES`, `LEVEL_GLOBS`, the stdlib-shadowing rule and `rate()` to `scripts/pr_blast_radius.py` until T004 and T005 pass
- [x] T015 [US1] Add the comment rendering, the safe-name formatter and the door note to `scripts/pr_blast_radius.py` until T006 and T007 pass
- [x] T016 [US1] Add `main` to `scripts/pr_blast_radius.py`: argument parsing, the quota checks, the read order with the head check, comment selection and writing, `--not-rated`, the `GITHUB_ACTIONS` guard and the one-line log, until T008 and T009 pass; extend `scripts/fake_github.py` only as the tests need
- [x] T017 [US1] Give this repository's routes `paths` in `project-context.toml` (`docs`: `docs/**`, `specs/**`, `README.md` and `ROADMAP.md`, so agent instructions, skills and the constitution are not low; `code`: scripts and evals; `github-write`: `.github/**`), and check `python3 scripts/project_context.py` passes without warnings
- [x] T018 [US1] Add the `pr_blast_radius.py` section to `scripts/README.md` (command, options, exit codes, never a required check)
- [x] T019 [US3] Create `.github/workflows/pr-blast-radius.yml` last, as research R2 describes, until T010 passes; run `npx prettier --check` on it; the Phase pull request records the principle V reading of FR-020 (plan.md, Complexity Tracking)

**Checkpoint**: every pull request is rated from its diff with default-branch code; nothing in a
pull request can lower its level, and fork contributors cannot fake the comment. The Phase pull
request gets a `security-auditor` pass (FR-026).

---

## Phase 2: Overlaps (User Story 2, Priority: P2)

**Goal**: the comment lists overlaps with other open pull requests, typed issues and features in
progress, within fixed bounds (FR-020–FR-023).

**Independent Test**: with a fake `gh` holding open pull requests, issues and a feature, the
comment lists each overlap in its 003 class with the right counts, and says "Overlaps not checked"
with the fixed phrase when reads fail, the quota is low or there are too many issues.

### Tests first (write, run, show failing)

- [x] T020 [P] [US2] Add tests to `scripts/test_blast_radius.py` that `WorkItem` has an `issues` field (the Phase issue numbers of a feature, empty for other kinds) and that `read_items` stops at `max_pages` pages of issues and raises a read error naming the cap, while its default stays unlimited for 003's commands
- [x] T021 [US2] Add overlap tests to `scripts/test_pr_blast_radius.py` (research R8): other pull requests are read with `per_page=31`, this one left out, at most 30 kept, and a full page adds "older open pull requests may not be compared"; a pull request whose one file page is full is skipped and counted as not compared; pull requests become `PR #n` items with old-side ranges and sort by number; overlaps use 003's classes, labels and advice with this pull request as `me`, at most 20 lines then "and <n> more", with unsafe names replaced; for a same-repository branch its issue and, for a Phase branch, its feature are left out, and for a fork nothing is; the Compared line has the counts of contracts/comment-format.md; "no overlap" and "nothing compared" read differently
- [x] T022 [US2] Add failure tests to `scripts/test_pr_blast_radius.py`: a read error, a `core` quota below 300 before the overlaps, a `graphql` quota below 300 before the feature queries, and more than 10 issue pages each give their fixed "Overlaps not checked" phrase and keep the level; no text from GitHub's answers reaches the comment

### Implementation

- [x] T023 [US2] Add `WorkItem.issues` and `read_items(max_pages=None)` to `scripts/blast_radius.py` until T020 passes
- [x] T024 [US2] Add the overlaps, counts and their failure phrases to `scripts/pr_blast_radius.py` until T021 and T022 pass

**Checkpoint**: the comment shows which open work changes the same lines, and never lets an
overlap read failure change the level.

---

## Phase 3: Docs and pilot (User Story 4, Priority: P3)

**Goal**: adopters can turn the report on and understand it, and the live behaviour is verified
(FR-024, SC-001, SC-003, SC-006).

**Independent Test**: following the docs on a fresh project from the template, with and without
`[blast_radius]`, gives the expected comment; the quickstart's fork steps pass on a pilot
repository.

### Tests first

- [x] T025 [P] [US4] Add a reference test to `scripts/test_pr_blast_radius_workflow.py` that `docs/ci-and-conventions.md` names the workflow, the script, every reason sentence's rule and the settings it reads, and that `project-context.example.toml` has a route with `paths` that `project_context.py` accepts

### Implementation

- [x] T026 [US4] Document the report in `docs/ci-and-conventions.md`: what the comment says, the level rules, the route `paths` setting, what happens without `[blast_radius]`, fork pull requests, the comment is advice and never proof, never a required check, keep "Allow GitHub Actions to create and approve pull requests" off, and that a low quota or many open issues turn overlaps off, and a drained quota makes pull requests high
- [x] T027 [US4] Show a route with `paths` in `project-context.example.toml` with neutral values, until T025 passes
- [x] T028 [US4] Run the quickstart's fork steps on a pilot repository and record the results in the Phase pull request, including that `/rate_limit` and the `linkedBranches` query work with `GITHUB_TOKEN`, and the run times of this repository's report runs against the 4-minute step limit (SC-001, SC-006)

**Checkpoint**: the feature is documented for adopters and verified live.

---

## Dependencies and execution order

- Phase 1 → Phase 2 → Phase 3, each after the previous Phase's pull request merges.
- In Phase 1, T001–T010 come before T011–T019; T019 (the workflow) is last.
- In Phase 2, T020–T022 come before T023–T024.

## Parallel opportunities

- T001, T002 and T003 touch different files and can be written in parallel.
- T020 can be written in parallel with T021.

## Implementation strategy

Phase 1 is the MVP: it rates every pull request safely. Phase 2 adds advice on merge order.
Phase 3 publishes the feature to adopters with live evidence.
