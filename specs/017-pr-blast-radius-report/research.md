# Research: PR blast radius report

Each decision lists what was chosen, why, and what else was considered. The spec's clarifications
(2026-12-12) are taken as given.

## R1. One script, one workflow

- **Decision**: A new script `scripts/pr_blast_radius.py` with one command,
  `python3 scripts/pr_blast_radius.py <pr-number> [--apply]`, run by a new workflow
  `.github/workflows/pr-blast-radius.yml`. Without `--apply` it prints the comment; with it, it
  writes the comment. The pure parts (diff parsing, level, rendering) are plain functions that the
  tests call directly; only `main` talks to GitHub.
- **Rationale**: Same shape as `blast_radius.py`: a maintainer can run the exact report locally
  (`gh` logged in) and see what CI would post. One workflow keeps the trust boundary in one file.
- **Alternatives**: A step in `pr-conventions.yml` (rejected: that job is required and fails
  pull requests; this report must never fail a check, FR-011, and mixing them makes a failure in
  one hide the other); a subcommand of `blast_radius.py` (rejected: that file is already 1,200
  lines, and keeping the PR report separate makes the level-setting file list smaller to reason
  about).

## R2. Trust boundary: `pull_request_target` on the base commit

- **Decision**: `on: pull_request_target` with `types: [opened, reopened, synchronize,
  ready_for_review, edited]` and `branches: [main]`. The job checks out
  `github.event.pull_request.base.sha` with `persist-credentials: false`, sets
  `refs/remotes/origin/main` to that commit locally (`git update-ref`), and runs only Python from
  that checkout. Permissions: `contents: read`, `issues: read`, `pull-requests: write`. No
  secrets; only `GITHUB_TOKEN` through `GH_TOKEN`. Concurrency group per pull request with
  `cancel-in-progress: true`. `edited` is included so a changed `Door:` line refreshes the
  mismatch note (FR-014).
- **Rationale**: Clarified in the spec. `pr-conventions.yml` already uses the pattern, so adopters
  see one trust model. Setting `origin/main` to the base commit lets `blast_radius.read_items`
  read features' `tasks.md` and `plan.md` from "main" without a second fetch, which would need
  credentials on a private repository.
- **Alternatives**: `pull_request` plus `workflow_run` (rejected in clarify); fetching
  `origin/main` (rejected: needs credentials on private repositories, and the base commit is
  `main` as the pull request sees it).

## R3. Reading the diff

- **Decision**: `GET /repos/{repo}/pulls/{n}/files` (paginated, 100 per page) gives `filename`,
  `previous_filename`, `status` and `patch`. Changed line ranges come from the `patch`, on the
  **base side** (line numbers of the file on `main`), counting only `-` lines and the positions of
  `+` lines, not context lines: a run of removed lines `a..b` is a range; added lines with no
  removed line are a one-line range at the base line they follow (line 1 for the top of the
  file). A file without `patch` (binary, too large, a pure rename) is a whole-file change
  (FR-010). A removed or renamed file is matched by both names. When the number of files read
  differs from the pull request's `changed_files`, or exceeds 3,000 (the API limit), the list is
  incomplete and the level is high.
- **Rationale**: Base-side line numbers are what 003's citations use (they cite files on `main`),
  so a diff range and a citation can be compared directly. Leaving out context lines avoids
  false "same lines" from the three lines of context. Comparing `changed_files` is the only way to
  know the list is complete; failing closed keeps a huge pull request from looking low.
- **Alternatives**: Head-side line numbers (rejected: other items cite `main`); whole hunks with
  context (rejected: too many false same-lines overlaps); cloning the head (rejected: runs no
  pull request code, but brings untrusted files onto the runner for no gain).

## R4. The level rules, in order

- **Decision**: One function `rate(files, config, config_error)` returns the level, the reason
  and the profile. The first rule that applies wins:
  1. The file list is incomplete → high, "could not read every changed file".
  2. The base configuration could not be read → high, "the risk configuration could not be read".
  3. A changed path (new or previous) is a level-setting file (R5) → high, naming the files.
  4. A changed path matches an irreversible failure's `paths` → high, naming the failures.
  5. Otherwise each path takes the level of its route's profile (`default` low,
     `critical-review` high, any other profile normal); a path in no route is normal; the pull
     request takes the highest. The reason names the route that decided it.
  A pull request with no changed files is low. The profile is `critical-review` when high, else
  the deciding route's profile, else `implementation` (a file in no route).
- **Rationale**: Ordered rules give one deterministic answer and one reason. Profiles, not route
  names, decide, so an adopter's own route names work without code changes.
- **Alternatives**: A size threshold (rejected in clarify); a score that adds up signals
  (rejected: harder to explain and to test).

## R5. Level-setting files: one list, guarded by a test

- **Decision**: A constant `LEVEL_FILES` in `pr_blast_radius.py`: `project-context.toml`,
  `agent-definitions/agents.toml` (route profiles are checked against it),
  `.github/workflows/pr-blast-radius.yml`, `scripts/pr_blast_radius.py`, and every module under
  `scripts/` that it imports, directly or not. A test walks the imports with `ast` from
  `pr_blast_radius.py` and fails when a module under `scripts/` is missing from the list, and
  another fails when the workflow runs a script that is not in it.
- **Rationale**: FR-006 says "listed in one place"; the import-walking test makes the list
  impossible to forget when someone adds an import (principle VIII: a check, not a rule in
  prose). The whole of `project-context.toml` counts (spec assumption).
- **Alternatives**: A glob like `scripts/**` (rejected: makes most code pull requests high and the
  level useless); prose in docs (rejected: not enforced).

## R6. Route `paths` in `project-context.toml`

- **Decision**: A route's value is either a profile name, as today (`docs = "default"`), or an
  inline table `docs = { profile = "default", paths = ["docs/**", "**/*.md"] }`. `paths` is
  optional and checked with the same rules as the failures' `paths` (003 FR-002, `path_globs`);
  unknown keys are errors. A route without `paths` matches no changed file. When a path matches
  several routes, the stronger profile (by the level it gives) wins, and within the same level the
  first route in file order. `blast_config` keeps `routes` as name → profile, so 003's commands
  need no change, and adds `route_paths` as name → patterns.
- **Rationale**: Backward compatible with every existing `project-context.toml`; one place holds
  a route's profile and its files.
- **Alternatives**: A separate `[blast_radius.route_paths]` table (rejected: two places to keep in
  step); table-only routes (rejected: breaks today's files for no gain).

## R7. One comment, written only by the workflow

- **Decision**: The comment ends with the hidden marker line
  `<!-- pr-blast-radius: level=<level> profile=<profile> base=<sha> head=<sha> -->`. The script
  lists the pull request's issue comments and takes the first whose author is
  `github-actions[bot]` and whose body has a line matching the marker; it updates that comment
  (`PATCH`) or creates one (`POST`). Comments by anyone else are ignored, marker or not. Before
  writing, it reads the pull request again; when its head commit changed, it writes nothing and
  exits 0 with "a newer push will be rated" (the newer run writes).
- **Rationale**: The author check is what makes the comment unforgeable (FR-013); the head check
  keeps an older run from overwriting a newer report (edge case), on top of `cancel-in-progress`.
- **Alternatives**: `ensure_issue_comment` from `github_issue_comments.py` (rejected: it creates
  once and never updates, and does not check the author); a check run's summary (rejected in
  clarify: comment only).

## R8. Overlaps

- **Decision**: The open pull requests to `main` other than this one are read (`GET
  /pulls?state=open&base=main`), and each one's files as in R3; each becomes a work item `PR #n`
  whose citations are its base-side ranges. Open typed issues and features come from
  `blast_radius.read_items` unchanged. The pull request itself is a work item with its own ranges;
  `blast_radius.find_overlaps` classifies the pairs that involve it, with 003's thresholds. Its own
  issue (from the branch name, `pr_conventions.parse_branch`) and, for a Phase or spec branch, its
  own feature are left out. `WorkItem` gets an optional `issues` field (the Phase issue numbers of
  a feature) so a Phase branch's feature can be found. Read failures leave the level intact and
  print "Overlaps not checked: <reason>." (FR-018).
- **Rationale**: Reuses 003's comparison and wording, so the report reads like the issue block.
  A diff is a fact, so other pull requests are compared whoever opened them; their paths are
  printed only when `display_text.has_unsafe` allows (the same filter `tracked_files` applies).
- **Alternatives**: Skipping outside contributors' pull requests like their issues (rejected: a
  diff cannot plant a false citation, and a real collision is still useful).

## R9. The door note

- **Decision**: The body's door is read with `pr_conventions.visible_pr_body_lines` and
  `MERGE_DANGER_DOOR_LINE`. Only when it says two-way and the level is high does the comment add:
  "The pull request says two-way; this change is rated high." The body is never echoed.
- **Rationale**: Reuses the parser the Door check already uses, so both read the same line.

## R10. Unsafe file names

- **Decision**: A changed path with a character `display_text.has_unsafe` rejects is never printed;
  it still counts for every rule, and the reason says "a file whose name cannot be shown".
- **Rationale**: File names are chosen by the pull request author, and the comment is markdown
  written with a write token.

## R11. Tests and verification

- **Decision**: `scripts/test_pr_blast_radius.py` (unit tests of parsing, rating, rendering,
  comment selection, with a fake `gh`), and `scripts/test_pr_blast_radius_workflow.py` (parses the
  workflow YAML text: trigger, `branches`, permissions, checkout of the base commit,
  `persist-credentials: false`, no `secrets.` reference, concurrency, the script it runs is in
  `LEVEL_FILES`). Both run in the Repository tools job with the other `scripts/test_*.py`. Guard
  tests are shown failing with the rule removed (principle IV). Live verification: this
  repository's own pull requests after the merge, and one fork pull request on a pilot repository
  (quickstart).
- **Rationale**: Offline, deterministic tests for every rule; live checks only for what needs
  GitHub.

## R12. Publishing

- **Decision**: The workflow and script are published to the template (they match the export's
  `.github/workflows/*.yml` and `scripts/*.py` includes) and name nothing specific to this
  repository. `project-context.example.toml` shows a route with `paths`. Adopter docs go in
  `docs/ci-and-conventions.md` (what the comment says, the rules, the settings, forks) and
  `scripts/README.md` (the command).
- **Rationale**: Principle VI; adopters configure everything in `project-context.toml`.
