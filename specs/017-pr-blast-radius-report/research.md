# Research: PR blast radius report

Each decision lists what was chosen, why, and what else was considered. The spec's clarifications
(2026-12-12, both rounds) are taken as given. FR numbers refer to `spec.md`.

## R1. One script, one workflow

- **Decision**: A new script `scripts/pr_blast_radius.py` with one command,
  `python3 scripts/pr_blast_radius.py <pr-number> [--apply]`, run by a new workflow
  `.github/workflows/pr-blast-radius.yml`. Without `--apply` it prints the comment; with it, and
  only inside GitHub Actions (`GITHUB_ACTIONS=true`, FR-005), it writes the comment. The pure parts
  (diff parsing, level, rendering, comment selection) are plain functions that the tests call
  directly; only `main` talks to GitHub. `--not-rated` writes only the "not rated" form for the
  current head (R7).
- **Rationale**: Same shape as `blast_radius.py`: a maintainer can run the exact report locally
  (`gh` logged in) and see what CI would post. The `GITHUB_ACTIONS` check prevents accidental posts
  from a local checkout; it is not a security boundary (anyone can set the variable), which is
  fine because only comments by `github-actions[bot]` count as the report.
- **Alternatives**: A step in `pr-conventions.yml` (rejected: that job is a required check; this
  report must never fail one because of the level, FR-013, and a failure in one would hide the
  other); a subcommand of `blast_radius.py` (rejected: that file is already 1,200 lines, and a
  separate module keeps the level-setting file list small).

## R2. Trust boundary: `pull_request_target` on the default branch's code

- **Decision**: `on: pull_request_target` with `types: [opened, reopened, synchronize,
  ready_for_review]` (no `edited`: a body edit costs API budget and only refreshes the door note,
  which the next push refreshes), and a job `if:` that the pull request's base is
  `github.event.repository.default_branch`. The job:
  - checks out `github.sha`, the default branch's latest commit, which is also where GitHub reads
    the workflow file for `pull_request_target`, with `persist-credentials: false`, so rules,
    code and workflow come from one commit;
  - sets `refs/remotes/origin/main` to that commit locally (`git update-ref`) so
    `blast_radius.read_items` reads features from it without a second fetch;
  - runs one `run:` step, `python3 scripts/pr_blast_radius.py "$PR_NUMBER" --apply`, with the
    number passed through `env`, never `${{ }}` inside `run:`;
  - has a second step, `if: failure() || cancelled()`, that runs the same script with
    `--not-rated` (R7);
  - has `timeout-minutes: 4` on the main step, `1` on the `--not-rated` step and `6` on the job,
    so a slow main step fails while the cleanup step still has time;
  - has `permissions: {contents: read, issues: read, pull-requests: write}`, no secrets, and a concurrency group per pull request with `cancel-in-progress`. The
    concurrency setting carries a comment saying the head check (R3) relies on it: the files API
    cannot be pinned to a commit, so a force-push from A to B and back to A during a run is safe
    only because the newest run is the one that finishes.
- **Rationale**: Clarified in the spec. Checking out `github.sha` rather than
  `pull_request.base.sha` keeps the scripts in step with the workflow file GitHub runs, and rates
  every pull request against the current rules. The diff's line numbers are relative to the pull
  request's own base, which may lag `main` by a few commits; for overlap advice that drift is
  acceptable.
- **Alternatives**: `pull_request` plus `workflow_run` (rejected in clarify); `base.sha` as in
  `pr-conventions.yml` (rejected: it can differ from the workflow file's commit); fetching
  `origin/main` (rejected: needs credentials on private repositories).

## R3. Reading the diff, in a fixed order

- **Decision**: The run reads, in this order (FR-004):
  0. `GET /rate_limit` (does not count against the quota), read again before the file pages
     after the first and before the overlaps, because runs for different pull requests are not
     serialised: below 300 remaining `core` requests the overlaps are skipped; below 100 the pull
     request is rated high without reading more file pages (FR-018). The `graphql` resource gets
     the same 300 reserve before the feature queries. The first live run records that
     `GITHUB_TOKEN` sees the repository's shared quota there.
     A failed or malformed `rate_limit` read is a read error (exit 2) and nothing is written.
  1. `GET /pulls/{n}`: head commit H1, `changed_files`, head repository, branch name, body.
  2. When `changed_files >= 3000`, it reads no file pages: the list counts as incomplete (high).
     Otherwise `GET /pulls/{n}/files` (every page, 100 per page) gives `filename`,
     `previous_filename`, `status` and `patch`. The list is incomplete when fewer entries come back
     than `changed_files`.
  3. The overlap reads (R8).
  4. `GET /pulls/{n}` again: head commit H2. When H2 differs from H1, nothing is written and the
     run exits 0 ("the pull request changed while it was rated; the next run rates it").
  Line ranges come from the `patch` on the **old side**: a run of removed lines `a..b` is a range,
  and added lines with no removed line are a one-line range at the old line they follow (line 1 at
  the top). Context lines are not counted. A renamed file's ranges belong to `previous_filename`.
  A copied file is a new file at `filename`, changed as a whole: its `previous_filename` and its
  ranges (the source's) are dropped, since the source does not change.
  A file without `patch` (binary, too large, a pure rename) is a whole-file change (FR-012). More
  than 50 ranges in one file make it a whole-file change, which keeps `find_overlaps` bounded.
- **Rationale**: Old-side line numbers are what 003's citations use (they cite files on `main`).
  Reading the head before and after makes sure the files rated belong to the head stamped.
- **Alternatives**: Head-side line numbers (rejected: other items cite `main`); whole hunks with
  context (rejected: false "same lines" overlaps); cloning the head (rejected: brings untrusted
  files onto the runner for no gain).

## R4. The level rules, in order

- **Decision**: One function `rate(files, complete, config, config_error)` returns the level, the
  reason and the profile. The first rule that applies wins:
  1. The API budget is below the lower reserve (R3) → high, "the API budget is low"; otherwise
     an incomplete file list → high, "could not read every changed file".
  2. The configuration could not be read → high, "the risk configuration could not be read".
  3. A changed path (new or previous) is a level-setting file (R5) → high, naming the files.
  4. A changed path matches an irreversible failure's `paths` → high, naming the failures.
  5. Otherwise each path takes the level of its route's profile (`default` low,
     `critical-review` high, any other profile normal); a path in no route is normal; the pull
     request takes the highest, and the first file (in API order) at that level decides the
     reason and the profile.
  A pull request with no changed files is low. The profile is `critical-review` when high, else
  the deciding route's profile, else `implementation`.
- **Rationale**: Ordered rules give one deterministic answer and one reason. Profiles, not route
  names, decide, so an adopter's own route names work without code changes.
- **Alternatives**: A size threshold (rejected in clarify); a score that adds up signals
  (rejected: harder to explain and to test).

## R5. Level-setting files: one list, kept complete by tests

- **Decision**: Two constants in `pr_blast_radius.py`:
  - `LEVEL_FILES`: `project-context.toml`, `agent-definitions/agents.toml`,
    `scripts/pr_blast_radius.py` and every module under `scripts/` it imports, directly or not;
  - `LEVEL_GLOBS`: `.github/workflows/**` and `.github/actions/**`, because any workflow can write
    as `github-actions[bot]` and rewrite the comment.

  An added or renamed-to `scripts/<name>.py` whose `<name>` is in `sys.stdlib_module_names` is
  also level-setting, since it would shadow a standard module for every script in `scripts/`.
  Tests keep the list complete:
  - walking the imports with `ast` from `pr_blast_radius.py` finds no module under `scripts/`
    missing from `LEVEL_FILES`;
  - every file name with an extension other than `.py` written as a string literal in those
    modules is in `LEVEL_FILES` or on a short list of files that are data for overlaps only (for
    example `tasks.md`, `plan.md`);
  - the workflow runs only scripts in `LEVEL_FILES`.
- **Rationale**: FR-008 says "listed in one place and kept complete by a test"; the tests make the
  list impossible to forget (principle VIII). Workflows are high whatever an adopter's routes say.
- **Alternatives**: `scripts/**` as a glob (rejected: most code pull requests would be high and the
  level useless); running Python with `-I` or `PYTHONSAFEPATH` (rejected: the scripts import their
  siblings by name, so they would need path changes everywhere).

## R6. Route `paths` in `project-context.toml`

- **Decision**: A route's value is either a profile name, as today (`docs = "default"`), or an
  inline table `docs = { profile = "default", paths = ["docs/**", "**/*.md"] }`. `paths` is
  optional and checked with the same rules as the failures' `paths` (003 FR-002, `path_globs`);
  unknown keys are errors. A route without `paths` matches no changed file. When a path matches
  several routes, the one giving the higher level wins, and on a tie the first in file order.
  `blast_config` keeps `routes` as name → profile, so 003's commands need no change, and adds
  `route_paths` as name → patterns.
- **Rationale**: Backward compatible with every existing `project-context.toml`; one place holds a
  route's profile and its files.
- **Alternatives**: A separate `[blast_radius.route_paths]` table (rejected: two places to keep in
  step); table-only routes (rejected: breaks today's files for no gain).

## R7. One comment, advice for people

- **Decision**: The script works out the number of comment pages (100 per page) from the
  `comments` count of its second pull request read (H2, the freshest). It reads page 1, then the
  last pages backwards, at most 10 pages in all, so comments added after the report cannot push
  it out of reach, and a report on page 1 (where the first run writes it) is always found. A
  comment added after H2 can only be newer than the report, so missing it is harmless. It keeps
  those whose author is `github-actions[bot]`, whose body starts with
  `## Review level:` and whose last line fullmatches the marker (contracts/comment-format.md). It
  updates the newest (`PATCH`) and deletes the others it read, or creates one (`POST`) when there
  is none. Comments by any other author are
  never read or changed. When a run fails after it found the comment, it replaces the body with
  the "not rated" form (FR-017), best effort, and still exits 2; when the job is cancelled or
  times out, the workflow's second step does the same with `--not-rated`, which skips when the
  report already rates the current head (a newer run finished first). Tests: a bot comment
  from another workflow that only quotes a marker line in its middle is neither updated nor
  deleted. `sync-roadmap-preview.yml`'s find-
  and-update step is the model; `ensure_issue_comment` is not used, since it never updates.
- **Rationale**: The author check stops forgery by anyone without write access, which covers fork
  contributors. Someone with write access, or another workflow, can still write as that author;
  that is why every workflow change is high (R5) and why nothing automatic may trust the marker
  (FR-014): 018 re-rates the pull request itself.
- **Alternatives**: A check run's summary (rejected in clarify: comment only); signing the marker
  (rejected: needs a secret, which this workflow must not have).

## R8. Overlaps, with bounds

- **Decision**:
  - Other pull requests: `GET /pulls?state=open&base=<default>&sort=updated&direction=desc&per_page=31`
    (one page), minus this one, keeping at most 30. When the page is full (31 entries), the
    Compared line says that older open pull requests may not have been compared. For each, one page of its files (`per_page=100`);
    a full page means 100 or more files, so it is skipped and counted as not compared. Each read
    pull request becomes a work item `PR #n` with its old-side ranges.
  - Typed issues and features come from `blast_radius.read_items`, with the issue list capped at
    10 pages (a `max_pages` argument, default unlimited for 003's commands); past the cap the
    comment says the overlaps were not checked because there are too many open issues.
  - The pull request itself is a work item; `blast_radius.find_overlaps` classifies the pairs that
    involve it with 003's thresholds; at most 20 overlaps are shown, then "and <n> more overlaps".
  - Left out, for a branch of the same repository only: its issue (`pr_conventions.parse_branch`)
    and, for a Phase branch, the feature whose Phase issues include it. `WorkItem` gets an optional
    `issues` field (the Phase issue numbers of a feature) for that.
  - A read failure keeps the level and shows the fixed phrase "not checked, because GitHub could
    not be read" (FR-023); the details go to the job log through `display_text.printable`.
  - Pull request ids sort by number (`PR #9` before `PR #10`).
- **Rationale**: A run costs at most about 100 requests: 30 file pages of its own, 31 for other
  pull requests, 10 issue pages, 10 comment pages and the linked-branch queries of features in
  progress. The `GITHUB_TOKEN` quota is 1,000 an hour per repository and shared by every workflow,
  so the reserves in R3 keep a stream of pushes from starving the others: a run in the reserve
  costs about 3 requests. The `linkedBranches` GraphQL query is checked with `GITHUB_TOKEN`
  in the first live run; if the token cannot read it, overlaps show the fixed phrase, and the level
  is unaffected.
- **Alternatives**: Every open pull request with every page (rejected: one fork could use up the
  hourly budget of every workflow in the repository); skipping outside contributors' pull requests
  (rejected: a diff cannot plant a false citation).

## R9. The door note

- **Decision**: The body's door is read with `pr_conventions.visible_pr_body_lines` and
  `MERGE_DANGER_DOOR_LINE`. Only when it says two-way and the level is high does the comment add
  the door note (contracts/comment-format.md), which asks the reviewer to check the claim. The body
  is never echoed.
- **Rationale**: Reuses the parser the Door check already uses, so both read the same line.

## R10. File names in the comment and the log

- **Decision**: A path is shown only when it fullmatches `[A-Za-z0-9._/+-]+`; anything else is
  "a file whose name cannot be shown" and still counts for every rule (FR-016). The same function
  formats paths in the reason, the failure lines and the overlap lines (the comment builds its
  overlap lines through its own formatter, using 003's classes and advice). With `--apply` the
  script logs one summary line (`level=<level> profile=<profile> head=<sha>`), not the comment.
- **Rationale**: File names are chosen by the pull request author, and the comment is markdown
  written with a write token; a backtick, `<`, `@` or `[` would let a name end the code span and
  add mentions, links or an HTML comment. With the allowlist no log line can start with `::`.
- **Alternatives**: `display_text.has_unsafe` (rejected: it blocks only control characters);
  escaping markdown (rejected: harder to get right than an allowlist).

## R11. Tests and verification

- **Decision**: `scripts/test_pr_blast_radius.py` (diff parsing, rating, rendering, names, comment
  selection, read order, bounds, with a fake `gh`), and `scripts/test_pr_blast_radius_workflow.py`,
  which reads the workflow text and checks: the trigger and its types; permissions exactly
  `contents: read`, `issues: read`, `pull-requests: write`; no `secrets.`; no `${{` inside `run:`;
  `${{ }}` only for `github.event.pull_request.number` (in `env:` and the concurrency group),
  `github.event.pull_request.base.ref` and `github.event.repository.default_branch` (in the job
  `if:` only), `github.sha` (as the checkout `ref` only) and `github.token` (in `env:` only); one
  SHA-pinned `actions/checkout` with `persist-credentials: false`; exactly two `run:` steps, the
  second with `if: failure() || cancelled()`; no `head.sha`, `head.ref`, `refs/pull/` or
  `merge_commit_sha`; no cache or artifact action; the three `timeout-minutes` values; concurrency with
  `cancel-in-progress`; the script it runs is in `LEVEL_FILES`. Guard tests are shown
  failing with their rule removed (principle IV). Live verification: this repository's own pull
  requests after the merge, and one fork pull request on a pilot repository (quickstart).
- **Rationale**: Offline, deterministic tests for every rule; live checks only for what needs
  GitHub.

## R12. Publishing

- **Decision**: The workflow and script are published to the template (they match the export's
  `.github/workflows/*.yml` and `scripts/*.py` includes) and name nothing specific to this
  repository. `project-context.example.toml` shows a route with `paths`. Adopter docs go in
  `docs/ci-and-conventions.md` (what the comment says, the rules, the settings, forks, never a
  required check, keep "Allow GitHub Actions to create and approve pull requests" off) and
  `scripts/README.md` (the command). The docs also say that a drained API quota or a flood of
  issues turns the overlaps off and can make every pull request high: both fail closed.
- **Rationale**: Principle VI; adopters configure everything in `project-context.toml`.
