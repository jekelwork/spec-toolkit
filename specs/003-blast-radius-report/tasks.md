---
description: 'Task list for Blast radius report'
---

# Tasks: Blast radius report

**Input**: Design documents from `specs/003-blast-radius-report/` (plan.md, spec.md, research.md
R1–R11, data-model.md, contracts/cli.md, contracts/report-format.md, contracts/project-context.md,
quickstart.md)

**Tests**: Required. Constitution IV (quality gate) applies: every behaviour change has a test task
written before its implementation task, and the test is shown failing before the implementation
makes it pass; every guard test is shown failing with the rule it protects removed. Tests use
`unittest`, `scripts/fake_github.py` for every `gh` call and temporary Git repositories for
`git ls-files` and `git show`; no test calls the network (FR-021). Skill and `AGENTS.md` text that
cannot be unit-tested gets a reference test (every command, file and doc anchor it names exists)
and, where the plan says so, a walkthrough recorded in the Phase pull request.

**Organization**: Each `## Phase` is one GitHub Phase issue and one pull request, in the plan's
suggested order of work. Phase 1 is the configuration and the collision report (User Story 1, the
MVP); Phase 2 is the issue-body block and the escalation rules (User Story 2); Phase 3 is the
branch-start rechecks (User Story 3); Phase 4 is the `plan.md` section through the `after_plan`
hook and the closing documentation (User Story 4). Each Phase starts after the previous Phase's
pull request is merged.

**Escalation (plan, Blast radius)**: this feature has both irreversible failures of this repository
in reach (`project-context.example.toml` is published; `scripts/project_context.py` is shared with
`bootstrap_github.py`). Each Phase pull request therefore gets the `code-reviewer` review on the
final diff, and Phases 1 and 2 also get a `security-auditor` pass (untrusted issue text is parsed,
issue bodies are written, `project_context.py` changes) before the pull request is opened. Phases 3
and 4 get only the `code-reviewer` review: they add no new parsing of untrusted text and no remote
write (`recheck` only reads, and `plan-section` writes only the local `plan.md` it is given).

**Files beyond the plan's Project Structure**: the guard tests for `AGENTS.md`, the
`blast-radius-plan` skill and the `after_plan` hook go in a new `scripts/test_blast_radius_rules.py`,
and the guard for the `roadmap-dependency-check` step goes in the existing
`scripts/test_roadmap_dependency_workflow.py`, which already tests that skill and
`.specify/extensions.yml`. Each Phase pull request names the ones it adds or changes.

## Format: `[ID] [P?] [Story] Description`

- **[P]**: Can run in parallel (different files, no dependencies on incomplete tasks)
- **[Story]**: Which user story the task belongs to (US1, US2, US3, US4)

---

## Phase 1: Configuration and collision report

**Goal**: `project-context.toml` can hold an optional `[blast_radius]` section with a route table
and an irreversible-failure list, validated by `project_context.py`; `scripts/blast_radius.py
collisions` reads the open typed issues and the features with open Phases, extracts their
citations, and reports every overlapping pair in its tightest class with the counts compared, or
says that nothing was compared (User Story 1; FR-001–FR-010, FR-020 and FR-021 for this Phase;
SC-001, SC-002, SC-004, SC-005).

**Independent test**: quickstart "Automated checks", scenarios 1 and 2: with a fixture of open
typed issues and features with open Phases whose citations are known, run `collisions` with and
without `--draft`; each pair is in its expected class, the counts match, and "No overlap" and
"Nothing compared" read differently.

**Checkpoint**: the full `scripts/` suite passes with every new test seen failing first;
`python3 scripts/project_context.py` validates this repository's `project-context.toml` with its
new section; `parse_context` still does not read `agents.toml`.

### Configuration (FR-001–FR-003)

- [x] T001 Write failing tests in `scripts/test_project_context.py` for the optional `[blast_radius]` section in `parse_context` (contracts/project-context.md, data-model "Configuration"): a context without the section, or with an empty `routes` table or an empty `irreversible_failures` list, is valid and every existing required-section message is unchanged; `blast_radius` is not reported as an unknown section; an unknown key in `[blast_radius]` or in a failure entry is an error naming it; route names must match `[a-z0-9]+(-[a-z0-9]+)*` ("blast_radius.routes: route names must be lowercase words joined by hyphens"); each route value is a non-empty string; `irreversible_failures` holds "0–5 entries"; each entry's `name` follows "Same pattern as route names; unique", `outcome` is "Non-empty, single line", `paths` is "Non-empty" array of strings; every message has the form `blast_radius.irreversible_failures[<i>].<field> ...`; and `parse_context` never opens `agent-definitions/agents.toml` (a test with no `agents.toml` present passes).
- [x] T002 Implement T001 in `scripts/project_context.py`: handle `blast_radius` outside the required-sections check of `SCHEMA` (every `SCHEMA` key stays a required section), validate the structure only, and return it in the parsed context (research R2) (depends on T001).
- [x] T003 Write failing tests in `scripts/test_project_context.py` for the command's plain validation mode (no `--board-owner-or-skip`, `--required-approvals` or `--bootstrap-state`): a route whose profile is not a `[profiles.<name>]` in `agent-definitions/agents.toml` fails with `blast_radius.routes.<route>: profile "<name>" is not defined in agent-definitions/agents.toml`; a valid section passes; the three other modes never read `agents.toml` and keep their output and exit codes with a broken or missing `agents.toml` (research R2) (depends on T002).
- [x] T004 Implement T003 in `main` of `scripts/project_context.py`: a small profile-name check used only by the plain validation mode, reading the `[profiles.*]` names from `agent-definitions/agents.toml` with `tomllib` (depends on T003).
- [x] T005 [P] Add the neutral example section of contracts/project-context.md to `project-context.example.toml` (routes `docs` and `code`; one failure `data-loss` on `migrations/**`; no name of an adopter, a maintainer or this repository), and this repository's section to `project-context.toml` (routes `docs` → `default`, `code` → `implementation`, `github-write` → `critical-review`; failures `protection-weakened` and `leak-to-template` with the `outcome` and `paths` of contracts/project-context.md); run `python3 scripts/project_context.py` and `python3 scripts/export_toolkit.py` (or the export test) to confirm both files are valid and only the example is published (depends on T004).

### Fake GitHub for open items (FR-021)

- [x] T006 [P] Extend `scripts/fake_github.py` for the reads `blast_radius.py` makes, with tests in the same change in `scripts/test_blast_radius.py` that use it: the paginated open-issue listing `{api}/issues?state=open&per_page=100` (pull requests included, so the script's `select(.pull_request == null)` is exercised), the GraphQL `linkedBranches` query for an issue, and the contents API `repos/<owner>/<repo>/contents/<path>?ref=<branch>` returning base64 content or 404; a switch that makes every read fail like an unauthenticated `gh`; existing users of the fake keep their behaviour (run `scripts/test_sync_task_issues.py`, `scripts/test_sync_roadmap_issues.py` and `scripts/test_project_board.py` unchanged).

### Collision core (FR-004–FR-008)

- [x] T007 [US1] Write failing tests in `scripts/test_blast_radius.py` for citation extraction (research R6, data-model "Citation"), against a temporary Git repository: `path`, `path:N` and `path:N-M` in backticks, links and plain text; a bare basename counts only when exactly one tracked file has it (two `README.md` are ignored); an untracked path, a typo and a URL are ignored; `json` files and extensionless files such as `LICENSE` count; a single line has `start == end`; a range wider than 40 lines is a whole-file citation; in a `plan.md` with a `## Blast radius` section only its `Files:` line is read, without one the whole text is read (depends on T006).
- [x] T008 [US1] Implement T007 in `scripts/blast_radius.py` (new, standard library only): tracked files from `git ls-files`, the token scan and the `Citation` value (depends on T007).
- [x] T009 [US1] Write failing tests in `scripts/test_blast_radius.py` for pair classification (research R7, data-model "Overlap"): intersecting ranges are `same-lines`; a gap of at most 60 lines is `same-area` (60 is, 61 is not); a whole-file citation or no line numbers gives `same-file`; an item pair that overlaps in several files or places is reported once with its tightest class and the file and two citations that gave it, never a union of spans; an item is never paired with itself; the 60 and 40 thresholds are module constants (depends on T008).
- [x] T010 [US1] Implement T009 in `scripts/blast_radius.py` (depends on T009).
- [x] T011 [US1] Write failing tests in `scripts/test_blast_radius.py` for reading the work items (research R4, R5, data-model "Work item"), with the fake: typed issues are open issues titled `CHORE:`, `CI:`, `DOCS:`, `FIX:`, `REFACTOR:` or `TEST:` (not `SPEC:`), and their whole body is read; features come from open issues with the `speckit-phase` marker (feature path from `roadmap_issues.phase_marker`), several open Phase issues of one feature make one item; a feature's `tasks.md` and `plan.md` are read from every branch linked to one of its open Phase issues and from `origin/main`, and their citations are united; a feature with no files anywhere is compared with no citations; issues whose author fails `roadmap_issues.is_trusted_author` are skipped and counted in `skipped_untrusted`; pull requests in the listing are dropped; a listing longer than one page is read in full (depends on T010).
- [x] T012 [US1] Implement T011 in `scripts/blast_radius.py`, reusing `roadmap_issues` for the marker and the trust rule (depends on T011).

### `collisions` command and its output (FR-007–FR-010)

- [x] T013 [US1] Write failing tests in `scripts/test_blast_radius.py` for `collisions` (contracts/cli.md, contracts/report-format.md "Overlap lines"), one per acceptance scenario of User Story 1: same lines with "don't work on both at once", same area with "do one after the other", same file with "fine in parallel, expect merge conflicts"; one line per pair, tightest class first, then by item ID; `--item ID` limits to pairs with that item; `--draft FILE --as ID` compares the draft with every open item and replaces an open item with the same ID; the counts line `Checked <n> issues and <m> features in progress (<k> name no files; <s> from outside contributors skipped).` is always printed; `No overlap.` when items were compared and none overlaps; `Nothing compared: no open issue or feature in progress names a file in this repository.` when `compared - without_citations == 0`, never `No overlap.`; exit 0 with or without overlaps; exit 1 for a missing draft file or a bad `[blast_radius]` section, including a route whose profile is not a `[profiles.<name>]` in `agent-definitions/agents.toml` (the message of T003; research R2); `--as 123` and `--as '#123'` both name issue #123 and replace its open item, and `--as specs/<dir>` names that feature; exit 2 with a message naming what could not be read when the listing fails, and the output never says "No overlap" (FR-009); a fixture of 50 open items runs well within 30 seconds (SC-005) (depends on T012).
- [x] T014 [US1] Implement T013 in `scripts/blast_radius.py`: the `collisions` subcommand with `argparse` subcommands for later Phases left out until they are built (depends on T013).

### Documentation (FR-020)

- [x] T015 [P] [US1] Document `[blast_radius]` in the `project_context.py` section of `scripts/README.md` and add a `blast_radius.py` section with `collisions`, its options, output and exit codes; add a row "Blast radius report: collisions, route table and irreversible-failure list" to "Where to find what" in `AGENTS.md`; keep both neutral; run `scripts/test_docs_links.py` and `scripts/test_agents_index.py` (depends on T014).

### Phase 1 wrap-up

- [x] T016 Run every check of the Toolkit workflow's Repository tools job locally (constitution IV) and `python3 scripts/project_context.py`; run quickstart scenarios 1 and 2 against this repository and record the output for the Phase pull request (depends on T005, T015).
- [x] T017 Run `security-auditor` on the Phase 1 diff (untrusted issue text parsing, `project_context.py`); fix Critical and High findings and relay the rest to the user (depends on T016).

**Checkpoint**: User Story 1 works on its own: `collisions` is usable from the command line.

---

## Phase 2: Issue-body block and escalation rules

**Goal**: `blast_radius.py issue-block` writes a Blast radius block into a typed issue's body,
replacing an existing one in place; failures in reach are found from the configured `paths` plus
`--in-reach`, and escalation sets the profile to `critical-review`; `AGENTS.md` tells the agent
filing a typed issue to write the block through the command and states the escalation rule
(User Story 2; FR-011–FR-016; SC-003).

**Independent test**: quickstart scenarios 3 and 4 on a scratch pilot repository: run
`issue-block --apply` twice on a `CHORE:` issue and see exactly one block ending with the
provenance line; a file under an irreversible failure's `paths` names the failure first and sets
`critical-review`.

**Checkpoint**: the full `scripts/` suite passes; the guard tests for the `AGENTS.md` rules fail
with each rule removed.

### Report and block rendering (FR-011, FR-012, FR-014, FR-015)

- [x] T018 [US2] Write failing tests in `scripts/test_blast_radius.py` for building the report (research R3, data-model "Blast radius report"): a cited file that matches an irreversible failure's `paths` (with the `toolkit-export.toml` glob rules, `path_globs.matches`) makes it in reach; `--in-reach NAME` adds a configured failure by name and an unknown name exits 1 naming it; a path-matched failure cannot be removed; `--contract-change` or any failure in reach sets the profile to `critical-review`; without either, the profile is the route's; `--route` must name a configured route (exit 1 naming it) and is not needed without a route table (`route=none profile=default`); with no irreversible-failure list the report says "no list set", never "none in reach".
- [x] T019 [US2] Implement T018 in `scripts/blast_radius.py` (depends on T018).
- [x] T020 [US2] Write failing tests in `scripts/test_blast_radius.py` for the block format of contracts/report-format.md "Issue-body block": the `## Blast radius` heading; bullets in order (irreversible failures, the `Escalated:` line when escalated, `` - Escalated: needs a `## Plan` section in this issue and a `critical-review` review before the branch starts. ``, saying `shared contract changes` for `--contract-change`, files, route and profile, overlaps joined with `; ` or `none`, compared); the first bullet `Irreversible failure in reach: <name> — <outcome>.` when one is in reach, `Irreversible failures: none in reach.` or `Irreversible failures: no list set.` otherwise; the last line `<!-- blast-radius: route=<route|none> profile=<profile|none> compared=<n> -->` (depends on T019).
- [x] T021 [US2] Implement T020 in `scripts/blast_radius.py` (depends on T020).

### Writing the block (FR-011)

- [x] T022 [US2] Write failing tests in `scripts/test_blast_radius.py` for finding and replacing the block (research R8): the block is bounded by the last provenance line outside code fences and the nearest `## Blast radius` heading outside code fences before it; it is replaced only when well formed (every line between the heading and the provenance line is blank, including a trailing `\r`, or starts with one of the line openings of contracts/report-format.md "Line openings"), and the rest of the body is unchanged byte for byte; a stray heading earlier in the body, a heading with no provenance line after it, and a heading or provenance line inside a code fence are left alone, and the new block is appended at the end; a pair whose region is not well formed (a provenance line pasted lower in the body, a hand-added line, an author's own bullet list) is left in place and the new block is appended; a well-formed block under an HTML comment still open at its heading is left in place and the new block is appended (research R8; the comment rule below is the #210 rule, replaced by T044): only a line outside code fences that starts, after up to three spaces, with `<!--` opens a comment, which stays open until a line containing `-->`, the opening line included, and fence lines do not count while a comment is open, so a mid-line or code-span `<!--` opens nothing; where the new block goes, an open code fence is closed with a line of the opener's character at least as long, and then an open HTML comment with a blank line and `-->`, so the new block is visible and the text before it is unchanged; writing twice gives exactly one block (SC-003); no body text outside the bounded block can make the write delete other text; a `plan.md` Blast radius `Files:` line is read from the last section bounded the same way (research R5, R6).
- [x] T023 [US2] Implement T022 in `scripts/blast_radius.py` (depends on T022).
- [x] T024 [US2] Write failing tests in `scripts/test_blast_radius.py` for the `issue-block` subcommand (contracts/cli.md): `NUMBER [--route ROUTE] --files PATH[:N[-M]] ...` uses the files as a draft of the issue, so the comparison includes it and replaces its current body's citations; without `--apply` the block is printed and nothing is written; with `--apply` the body is written once with `gh issue edit NUMBER --body-file`; when an existing block is not well formed, stderr says it was left in place and a new block was added ("would be added" without `--apply`) and the exit code stays 0; a well-formed block under an open HTML comment gets the "is hidden under an HTML comment left open above it" message instead, and a block that is both gets the "has lines the command did not write" message (contracts/cli.md); with `--apply`, an issue whose author is not a bot or an `OWNER`, `MEMBER` or `COLLABORATOR`, whatever its labels, exits 1 with the exact message and nothing written, and without `--apply` the block is printed with the "--apply would not change it" note on stderr and exit 0; the body is read again just before writing, and when it changed the command exits 2 with the "changed after it was read" message and nothing written; a failed write exits 2 with "Could not write the Blast radius block to #NUMBER: <cause>"; with `--apply` the block is printed only after the write succeeded, and stdout is empty on exit 1 or 2; a closed or missing issue exits 1; exit 2 when the issue or the open items cannot be read, with nothing written (depends on T023).
- [x] T025 [US2] Implement T024 in `scripts/blast_radius.py` (depends on T024).

### `AGENTS.md` rules (FR-013, FR-014, FR-016)

- [x] T026 [US2] Write failing guard tests in a new `scripts/test_blast_radius_rules.py` for `AGENTS.md`: the rule that an agent filing a typed issue writes its Blast radius block with `python3 scripts/blast_radius.py issue-block ... --apply`, choosing the route from the route table and the failures in reach from the project's list, not from the type prefix, and escalating to `critical-review` when unsure (FR-014, FR-016); the escalation rule that work with an irreversible failure in reach or a shared-contract change gets a `## Plan` section in the issue body (approach, files to change, verification, how a mistake would be noticed or undone) and a review by an agent on the `critical-review` profile before its branch starts, with the review result posted as an issue comment that says only that the review ran, its verdict and the findings that do not bear on security, and a shared-contract change first suggested as a roadmap entry (FR-013); on exit 1 the agent files a typed issue owned by the project that links to the outsider's issue, and on exit 2 it runs the command again; across the repository, findings that bear on security, from `code-reviewer` or `security-auditor`, stay out of issues and pull requests until their fix is merged on `main` and go to the user, and work on a security problem that is not public gets no public typed issue or `## Plan` (the agent stops and asks the user), and when the maintainer rejects a security finding that the merge gates require fixed, the pull request records only that one was rejected and that the maintainer holds the reason (#220), with matching guards for `AGENTS.md` "Keeping Track Across Sessions", `docs/review-and-approvals.md` and the pull-request mode of `agent-definitions/code-reviewer.md` (FR-013); every command and anchor the rules name exists; show each guard failing with its phrase removed (constitution IV).
- [x] T027 [US2] Add the two rules of T026 to `AGENTS.md`, next to the typed-issue rule in "Implementing Tasks from tasks.md" ("Do not invent a task ID"); check them against the existing rules for contradictions (Conditional Impact Analysis, governance text); document `issue-block` in the `blast_radius.py` section of `scripts/README.md`, including that the body is read again before writing (exit 2 when it changed, with a small window left), the refusal of an outsider's issue and the hidden-block message (research R4, R8); update the "unfixed security findings" wording in `AGENTS.md` "Keeping Track Across Sessions" (with the rejected-security-finding exception of FR-013) and `docs/review-and-approvals.md`, and make the pull-request mode of `agent-definitions/code-reviewer.md` hold back findings that bear on security (check `.agents/skills/code-review-and-quality/SKILL.md` and `agent-definitions/security-auditor.md` the same way), then run `python3 scripts/agent_setup.py sync` (depends on T026).

### Configuration validation (FR-002)

- [x] T042 [US2] Write failing tests in `scripts/test_project_context.py` for the stricter irreversible-failure list (data-model.md, contracts/project-context.md): a path with a `.` or empty segment, a trailing `/`, a backslash, or leading or trailing whitespace is rejected with the exact `paths: "<pattern>" must not have ...` message; an outcome with `<`, `>` or `@` is rejected with the exact `outcome: "<outcome>" must not contain <, > or @` message; the plain validation mode prints `Warning: blast_radius.irreversible_failures[<i>].paths: "<pattern>" matches no tracked file.` on stderr and still passes, and skips the warning when the tracked files cannot be listed; `parse_context` and the other modes do not list tracked files.
- [x] T043 [US2] Implement T042 in `scripts/project_context.py`; document the rules and the warning in the `project_context.py` section of `scripts/README.md` (depends on T042).

### HTML comment rules (FR-011, #220, #226)

- [x] T044 [US2] Write failing tests in `scripts/test_blast_radius.py` for the open-comment rule of research R8 as merged in #220, replacing T022's line-start rule: one comment state, no nesting, each line read left to right; outside code fences and code spans (matched backtick runs on one line; an unmatched backtick starts no span), a `<!--` not followed by `-->` later on its line opens a comment, so a provenance line or a mid-line `<!-- a -->` opens nothing; a line comment (a `<!--` in column 0 when no line since the last blank line starts, after up to three spaces, with `<` and a letter or `/`) closes at the first `-->`, and while it is open a `<!--`, fence lines and backticks do not count; any other `<!--` (indented, after `>` or a list marker, after a comment closed earlier on the same line, after an HTML block line such as `<div>` or `  <div>`) stays open through later `-->` lines, fences and code spans still count while it is open, a `<!--` that is not a line comment is ignored, and it closes only when a line comment outside fences and spans closes (on its own line, as a provenance line or a `<!-- -->` line, or over several lines), the state following that line comment from its `<!--` on; a mid-line `<!-- a -->` does not close it; a `<!-- -->` line inside a fence does not close it; a block hidden by any of these is left in place, the new block is appended and stderr says `... may be hidden under an HTML comment left open above it ...` (contracts/cli.md); at the end of the text an open fence is closed first, then an open comment with a blank line and a `<!-- -->` line; a stray `<!--` in plain text counts as open (one needless block, never a hidden one); writing twice settles on one block (SC-003); the `plan.md` `## Complexity Tracking` and last-section lookups use the same rule; cover each render case listed in research R8. Its review round also built and tested three rules later merged in #226: a blank line holds only spaces and tabs, the short forms `<!-->` and `<!--->` close on their own line, and an HTML-block line inside a fence or starting inside an open line comment does not count.
- [x] T045 [US2] Implement T044 in `scripts/blast_radius.py`; update the `issue-block` section of `scripts/README.md` for the comment rule, the `<!-- -->` closer and the "may be hidden" message (depends on T044).

- [x] T046 [US2] Write failing tests in `scripts/test_blast_radius.py` for the R8 rules merged in #226 that T044 does not already cover: from an HTML-block line up to the next blank line (one holding only spaces and tabs), fence lines do not count, so a `<!--` there opens a comment of the other kind and a block under it is left in place with the "may be hidden" note, while a blank line and a `<!-- -->` line still close it; an HTML-block line inside a fence or starting inside an open line comment starts no such range; lines split at `\r\n`, `\r` or `\n` and the body outside the replaced block stays byte for byte; writing twice settles on one block (SC-003). The documented limit of R8 (bodies that mix HTML blocks with code) needs no test.
- [x] T047 [US2] Implement T046 in `scripts/blast_radius.py`; update the comment-rule bullet of `issue-block` in `scripts/README.md` for fence lines in an HTML block and the documented limit (depends on T046).

### Phase 2 wrap-up

- [x] T028 Run every check of the Toolkit workflow's Repository tools job locally (constitution IV); run quickstart scenarios 3 and 4 on a scratch pilot repository, plus one `issue-block --apply` on a pilot issue whose body leaves a `> <!--` comment open, checking on GitHub that the new block is visible (research R8), and record each run's input and result for the Phase pull request (depends on T025, T027, T043, T045, T047).
- [x] T029 Run `security-auditor` on the Phase 2 diff (issue-body writes, block bounds); fix Critical and High findings and relay the rest to the user (depends on T028).

**Checkpoint**: User Stories 1 and 2 work independently.

---

## Phase 3: Branch-start rechecks

**Goal**: `blast_radius.py recheck` runs the collision report for a feature or a typed issue and
prints its overlaps as warnings; `roadmap-dependency-check` runs it for the feature being
implemented, outside the blocker set; `AGENTS.md` runs it right after a typed-issue branch is
created; a recheck that cannot read the open items is a warning and blocks nothing (User Story 3;
FR-010, FR-018, FR-019; SC-004).

**Independent test**: quickstart scenario 5: with a fixture where another open item cites a file
in the Phase's `tasks.md`, the recheck prints the overlap as a warning and exits 0; with `gh`
logged out it exits 2 with a "could not run" message and no "No overlap".

**Checkpoint**: the full `scripts/` suite passes; the skill and `AGENTS.md` guard tests fail with
each rule removed.

### `recheck` subcommand (FR-018, FR-019)

- [x] T030 [US3] Write failing tests in `scripts/test_blast_radius.py` for `recheck` (contracts/cli.md): `--feature FEATURE_DIR` reads citations from the feature's `tasks.md` (per file, since its paths have no line numbers) and from its `plan.md` Blast radius `Files:` line, or the whole text when it has none, in the working tree, as a draft replacing the same feature's open item; `--issue NUMBER` reads the issue's current body; each overlap is printed as `Warning: <overlap line>`, then the counts line; exit 0 with or without overlaps; exit 2 prints a "Blast radius recheck could not run: <cause>" line and never "No overlap"; exactly one of `--feature` and `--issue` is required.
- [x] T031 [US3] Implement T030 in `scripts/blast_radius.py` (depends on T030).

### `roadmap-dependency-check` and `AGENTS.md` (FR-018, FR-019)

- [x] T032 [US3] Write failing guard tests in `scripts/test_roadmap_dependency_workflow.py` for the new step in `.agents/skills/roadmap-dependency-check/SKILL.md`: after the dependency result, run `python3 scripts/blast_radius.py recheck --feature <feature dir>`, show its output as a warning, never add it to the blocker set or ask for acknowledgement, and report exit 2 as "recheck could not run" without stopping the check (research R10); and in `scripts/test_blast_radius_rules.py` for the `AGENTS.md` rule next to the branch-creation rule: right after creating a typed-issue branch, run `python3 scripts/blast_radius.py recheck --issue <number>` and show the overlaps as a warning, with no Git hook and no branch-creating script; show each guard failing with its phrase removed (constitution IV).
- [x] T033 [US3] Add the step of T032 to `.agents/skills/roadmap-dependency-check/SKILL.md` and the rule to `AGENTS.md` ("Create linked branches ..." in "Implementing Tasks from tasks.md"); check them against the existing gate rules for contradictions; run `python3 scripts/agent_setup.py sync`; document `recheck` in the `blast_radius.py` section of `scripts/README.md` and the warning in "Roadmap dependency guard" of `docs/spec-workflow.md` (depends on T031, T032).

### Phase 3 wrap-up

- [x] T034 Run every check of the Toolkit workflow's Repository tools job locally (constitution IV); run quickstart scenario 5: `recheck --feature specs/003-blast-radius-report` on this repository, then on a scratch pilot repository create a typed issue's branch the documented way and follow the `AGENTS.md` rule, so `recheck --issue <n>` runs right after the branch is created and shows its overlaps as a warning; then run a recheck with an invalid `GH_TOKEN` (exit 2, "could not run", no "No overlap"); record each run's input and result for the Phase pull request (depends on T033).

**Checkpoint**: User Stories 1–3 work independently.

---

## Phase 4: `plan.md` section and documentation

**Goal**: `blast_radius.py plan-section` writes the Blast radius section into a feature's
`plan.md`; a mandatory `after_plan` hook, `blast-radius.plan`, backed by the new
`blast-radius-plan` skill, runs it after every `speckit-plan` without any change to Spec
Kit-generated files; the feature is documented end to end (User Story 4; FR-012, FR-015, FR-017,
FR-020; SC-006).

**Independent test**: quickstart scenario 6: run `speckit-plan` on a pilot feature; `plan.md` gets
one `## Blast radius` section, and `git diff` shows no change to a file listed in
`.specify/integrations/*.manifest.json`.

**Checkpoint**: the full `scripts/` suite passes; the hook, the skill and the documentation pass
their reference tests.

### `plan-section` subcommand (FR-012, FR-015, FR-017)

- [x] T035 [US4] Write failing tests in `scripts/test_blast_radius.py` for `plan-section` (contracts/cli.md, contracts/report-format.md "`plan.md` section"): `FEATURE_DIR [--route ROUTE] --files ...` with `--files` required; the item ID is `FEATURE_DIR`; the first line is a sentence, `Irreversible failure in reach: <name> — <outcome>.` or `No irreversible failure is in reach.` or `No irreversible-failure list is set.`, then the same bullets as the block, with the escalation line `` - Escalated: needs a `critical-review` review of this plan before the branch starts. ``, and the provenance line last; without `--apply` it is printed; with `--apply` it is written before a `## Complexity Tracking` heading outside code fences and HTML comments when one exists, otherwise at the end (an open fence or comment at the end is closed first, as in T022 and T044), and an existing well-formed section is replaced (bounded as in T022, with the comment rule of T044 and T046 and the `plan.md` line openings), not duplicated, while one that is not well formed is left in place with the stderr note, and the new section is placed after that region (not before a `## Complexity Tracking` above it), so repeated `--apply` settles on one replaceable section; a failed write leaves `plan.md` unchanged and exits 2 with "Could not write the Blast radius section to FEATURE_DIR/plan.md: <cause>"; a missing `FEATURE_DIR/plan.md` exits 1.
- [x] T036 [US4] Implement T035 in `scripts/blast_radius.py` (depends on T035).

### Hook and skill (FR-017)

- [x] T037 [US4] Write failing tests in `scripts/test_blast_radius_rules.py`: `.specify/extensions.yml` has an `after_plan` hook `blast-radius.plan` with `enabled: true` and `optional: false`; `.agents/skills/blast-radius-plan/SKILL.md` exists with front matter, tells the agent to choose the route from the route table, list only the files the plan expects to change, judge failures in reach from the project's list (escalating when unsure) and run `python3 scripts/blast_radius.py plan-section <feature dir> --route <route> --files ... --apply`; every command, file and anchor it names exists; no file listed in `.specify/integrations/*.manifest.json` mentions the hook or the skill (SC-006); show each guard failing with its phrase or entry removed (constitution IV).
- [x] T038 [US4] Add the hook to `.specify/extensions.yml` and write `.agents/skills/blast-radius-plan/SKILL.md` to pass T037 (research R9); run `python3 scripts/agent_setup.py sync` and `python3 scripts/agent_setup.py check` (depends on T036, T037).

### Documentation (FR-020)

- [x] T039 [P] [US4] Add the `after_plan` row to the hooks table in "Hooks and enforcement" and a "Blast radius report" section to `docs/spec-workflow.md` (where the report appears, what it contains, that collisions are warnings, the escalation rule); document `plan-section` in the `blast_radius.py` section of `scripts/README.md`; update the `AGENTS.md` "Where to find what" row to point to the new section; keep all of it neutral; run `scripts/test_docs_links.py` and `scripts/test_agents_index.py` (depends on T038).

### Phase 4 wrap-up

- [x] T040 Run every check of the Toolkit workflow's Repository tools job locally (constitution IV); run quickstart scenario 6 on a scratch pilot feature through `speckit-plan` and record the `plan.md` section and the `git diff` of Spec Kit-generated files for the Phase pull request (depends on T039).
- [x] T041 Run the export neutrality check on the whole feature's published files (`scripts/blast_radius.py`, `.agents/skills/blast-radius-plan/SKILL.md`, `project-context.example.toml`, `scripts/README.md`, `docs/spec-workflow.md`, `AGENTS.md`): no name of this repository, its maintainers or its issues; record the result for the Phase pull request (depends on T040).

**Checkpoint**: all four user stories work.

---

## Phase 5: Convergence

**Goal**: close the gaps `speckit-converge` found after Phase 4 (#255). The plan-document fixes
(the `gh api -X PATCH` write, the `route=none` wording, research R3) and the move of the `plan.md`
section CI check to roadmap entry 019 were made in the SPEC pull request for #255; this Phase holds
the code and rule changes.

**Escalation**: `scripts/project_context.py` is a path of `protection-weakened`, the published
skill and `AGENTS.md` change (`leak-to-template`), and the route-name message is part of the
`project-context.toml` contract, so the Phase pull request gets a `security-auditor` pass as well
as the `code-reviewer` review.

**Checkpoint**: the full `scripts/` suite passes; a second `speckit-converge` finds no gap.

- [x] T048 [US4] Write failing guard tests in `scripts/test_blast_radius_rules.py`: the `blast-radius-plan` skill (step 4) and the `AGENTS.md` typed-issue rule say to add `--in-reach <name>` when a failure's `paths` cover a file the work creates; show each guard failing with its phrase removed, per research R3 (partial)
- [x] T049 [US4] Add that sentence to `.agents/skills/blast-radius-plan/SKILL.md` step 4 and to the `AGENTS.md` typed-issue rule to pass T048 (governance check for contradictions; `agent_setup.py sync` and `check`) (depends on T048)
- [x] T050 [US1] Write a failing test in `scripts/test_blast_radius.py`: when `refs/remotes/origin/main` does not exist, reading a feature's `tasks.md` or `plan.md` exits 2 with `could not read origin/main: run git fetch origin` (after the command's usual prefix) (never `No overlap.`) instead of treating the feature as naming no files; a missing file on an existing `origin/main` stays "absent"; add `refs/remotes/origin/main` to the fixtures of the other test classes that read features, per FR-009 (partial)
- [x] T051 [US1] Check the ref once in `scripts/blast_radius.py` (`git rev-parse --verify --quiet refs/remotes/origin/main^{commit}`) to pass T050, and name the case in the exit-2 row of `contracts/cli.md` and in `scripts/README.md` (depends on T050)
- [x] T052 [US1] Write a failing test in `scripts/test_blast_radius.py`: `collisions --item ID` without a draft leaves ID out of the counts, as `recheck` and the draft path do, and prints `Nothing compared: ...` when no other item names a file; assert the exact message and counts line, per US1/AC6 (partial)
- [x] T053 [US1] Treat the `--item` item like the draft in `scripts/blast_radius.py` (out of the counts and the nothing-compared test) to pass T052 (depends on T052)
- [x] T054 [US1] Write failing tests in `scripts/test_project_context.py`: a bad route name fails with `blast_radius.routes: route name '<name>' must be lowercase words joined by hyphens` (contracts/project-context.md); a name with a line feed, an ESC character or more than 80 characters is printed escaped, on one line and cut, by `project_context.py` and `blast_radius.py`, and so is an unknown key in `[blast_radius]`, per FR-002 (partial)
- [x] T055 [US1] Name the route with `display_text.quoted` in `scripts/project_context.py` and print every error message of `project_context.py` and `blast_radius.py` with `display_text.error_text(error, single_line=True)` to pass T054 (depends on T054)
- [x] T056 Update the `scripts/blast_radius.py` module docstring to describe all four subcommands, per research R1 (contradicts)
- [ ] T057 Run every check of the Toolkit workflow's Repository tools job locally and the export neutrality check on the changed published files; record the results for the Phase pull request (depends on T049, T051, T053, T055, T056)

---

## Dependencies and execution order

### Phase dependencies

- **Phase 1** has no prerequisite Phase; it is the MVP.
- **Phase 2** needs Phase 1 merged (the collision core and the configuration).
- **Phase 3** needs Phase 1 merged (the collision core); it follows Phase 2 because both add
  rules to the same part of `AGENTS.md`.
- **Phase 4** needs Phase 2 merged (the report and the bounded replace); it can follow Phase 3 or
  go in parallel with it in a separate worktree, since the two touch different sections of
  `scripts/README.md` and `AGENTS.md`.
- **Phase 5** needs Phase 4 merged and the SPEC pull request for #255 (the Phase 5 tasks and the
  contract text they test).

### Within each Phase

- Each test task comes before its implementation task and is shown failing first.
- `scripts/blast_radius.py` and `scripts/test_blast_radius.py` have one writer at a time, so the
  core tasks of a Phase run in order.
- The wrap-up tasks run last.

## Parallel opportunities

- T001–T005 (configuration track) and T006–T014 (collision track) run in parallel; T005 itself
  follows T004 within its track.
- T006 (fake GitHub) can start alongside T001–T004.
- T039 (documentation) touches no file of T035–T038 once T038 is done.

## Parallel example: Phase 1

```text
Agent A (tdd-implementer): T001 → T002 → T003 → T004 → T005 in scripts/project_context.py,
  scripts/test_project_context.py, project-context.example.toml, project-context.toml
Agent B (tdd-implementer): T006 → T007 → … → T014 in scripts/fake_github.py,
  scripts/blast_radius.py, scripts/test_blast_radius.py
```

Agent B reads the `[blast_radius]` section only from T013 on (exit 1 for a bad section); start T013
after T002 is merged into the branch.

## Implementation strategy

1. **MVP**: Phase 1. `collisions` already answers "which work in flight cites the same files"
   on demand.
2. Phase 2 puts the report where typed issues are created, with the escalation.
3. Phase 3 keeps the warning current at branch start.
4. Phase 4 adds the `plan.md` section through the hook and closes the documentation.

Each Phase is one pull request with its own review; stop after any Phase and the merged ones still
work.
