# Research: Blast radius report

The decisions below settle the plan-level choices left open by the spec and its clarifications.
Each one follows the project rule of preferring the simplest, easiest-to-maintain option with the
best user experience.

## R1. One script with subcommands

- **Decision**: A single standard-library script, `scripts/blast_radius.py`, with four subcommands:
  `collisions` (the report), `issue-block` (write the block into a typed issue's body),
  `plan-section` (write the section into a feature's `plan.md`) and `recheck` (the branch-start
  warning for a feature or an issue). Its tests are in `scripts/test_blast_radius.py`.
- **Rationale**: The block, the section and the rechecks all reuse the same collision core and
  render the same report, so one module keeps the parsing, the classification and the format in one
  place. Subcommands match `bootstrap.py` (`init`, `github`, `check`, `start`).
- **Alternatives considered**: separate scripts per surface (duplicated loading and rendering); a
  library plus thin wrappers (more files for no gain).

## R2. Where the configuration lives

- **Decision**: An optional `[blast_radius]` section in `project-context.toml`, with
  `routes` (route name → profile name) and `irreversible_failures` (an array of tables with `name`,
  `outcome` and `paths`). `scripts/project_context.py` accepts the section as optional and validates
  it; profiles are checked against `[profiles.*]` in `agent-definitions/agents.toml`.
- **Rationale**: The roadmap entry puts both settings in `project-context.toml`. Making the section
  optional keeps every existing adopter valid (FR-002), and the shared `parse_context` keeps one
  validation path. Checking profiles against `agents.toml` stops a route that names a profile
  nobody defined.
- **Alternatives considered**: a separate `blast-radius.toml` (another file to find and validate);
  route rows with escalation conditions as data (the clarified escalation rule is the same for every
  route, so a per-row condition would be unused configuration).

## R3. How an irreversible failure is found to be in reach

- **Decision**: Each failure lists `paths` (globs over tracked files, using the same glob rules as
  `toolkit-export.toml`). The script marks a failure as a candidate when a cited file matches one of
  its paths. The agent writing the report confirms the candidates and can add others with
  `--in-reach <name>`; it cannot remove a candidate that a path matched. `--contract-change` marks
  a shared-contract change. Either one sets the profile to `critical-review`.
- **Rationale**: Clarification Q4 leaves the judgement to the writing agent, but a path match is a
  cheap, deterministic floor: a missed irreversible failure is worse than an extra review. The agent
  still adds failures that a path list cannot see.
- **Alternatives considered**: the agent alone (nothing catches a forgotten failure); a classifier
  agent (rejected in clarification Q4).

## R4. Which items are compared

- **Decision**: One `gh issue list --state open --json number,title,body,author,authorAssociation`
  call. Typed issues are open issues whose title starts with `CHORE:`, `CI:`, `DOCS:`, `FIX:`,
  `REFACTOR:` or `TEST:` (`SPEC:` issues are planning, not work in flight). Features with open
  Phases come from open issues that carry the existing `speckit-phase` marker (feature path from
  `roadmap_issues.phase_marker`). Only issues whose author is trusted
  (`roadmap_issues.TRUSTED_ASSOCIATIONS`) are compared; others are counted as skipped.
- **Rationale**: Reuses the sync's markers and trust rule; an outsider cannot plant collisions in a
  public repository.
- **Alternatives considered**: labels (adopters would have to keep them); search API (rate limits,
  eventual consistency).

## R5. Where a feature's `tasks.md` and `plan.md` are read

- **Decision**: For each feature with an open Phase, read the files from the branch linked to the
  open Phase issue (GraphQL `linkedBranches`) through the contents API; fall back to
  `origin/main` (`git show`), and count the feature as compared with no citations when neither has
  the files.
- **Rationale**: `tasks.md` is generated on the Phase 1 branch and reaches `main` only when the
  Phase merges, so `main` alone would miss the work that is actually in flight. The contents API
  needs no local fetch of other branches.
- **Alternatives considered**: `main` only (misses Phase branches); fetching every branch locally
  (slow, changes the checkout's refs).

## R6. Citation extraction

- **Decision**: Scan text for path-like tokens (inside backticks, links or plain text) and accept
  `path`, `path:N` and `path:N-M`. A token counts only when it is a file that `git ls-files` lists,
  or a bare basename that matches exactly one listed file. Any extension or none counts. In issue
  bodies and `plan.md`, the existing Blast radius block or section is read like any other text, so
  its `Files:` line counts.
- **Rationale**: Closes the kit's blind spot for unlisted extensions and extensionless files without
  a file-type setting; the tracked-file check stops typos and URLs from inventing collisions.
- **Alternatives considered**: a list of file types in `project-context.toml` (one more setting to
  keep in sync, and still misses new types).

## R7. Pair classification

- **Decision**: For each file two items share, classify by the closest pair of citations: "same
  lines" when ranges intersect; "same area" when the gap is at most 60 lines; otherwise "same file".
  A citation with no line number, or with a range wider than 40 lines, is a whole-file citation and
  gives "same file". Each item pair keeps its tightest class (same lines > same area > same file)
  and the file and ranges that gave it. The thresholds are module constants.
- **Rationale**: The spec's thresholds; constants are enough until the code shows they need tuning
  (assumption in the spec), and a missed collision is worse than a noisy one.
- **Alternatives considered**: settings in `project-context.toml` (unused configuration today).

## R8. Writing the block and the section

- **Decision**: The block starts at the line `## Blast radius` and ends at the provenance comment
  `<!-- blast-radius: route=<route> profile=<profile> compared=<n> -->`. Writing replaces an
  existing block found this way, or appends one at the end of the issue body; `plan.md` gets the
  section before `## Complexity Tracking` when that heading exists, otherwise at the end. The issue
  body is updated with `gh issue edit --body-file`; `--apply` is needed to write, and without it the
  block is printed (the same dry-run convention as `bootstrap.py github`).
- **Rationale**: Code writes the heading, so a hand-typed heading cannot hide a report (closes the
  kit's third blind spot); the provenance line doubles as the end marker, so no extra marker is
  needed.
- **Alternatives considered**: an issue comment (the kit's approach; the spec puts the block in the
  body so the latest version is the only one).

## R9. The `after_plan` hook

- **Decision**: Register `blast-radius.plan` as a mandatory `after_plan` hook in
  `.specify/extensions.yml`, backed by a new skill `.agents/skills/blast-radius-plan/SKILL.md`. The
  skill tells the agent to choose the route, list the files the plan expects to change and run
  `python3 scripts/blast_radius.py plan-section <feature dir> --route <route> [...]`. `extensions.yml`
  is not listed in any Spec Kit integration manifest, so it is edited in this repository directly,
  as for the existing roadmap hooks.
- **Rationale**: Clarification Q3. The skill is the only place that writes `plan.md` after
  `speckit-plan`, which keeps the "Spec Kit artifacts through skills" rule.
- **Alternatives considered**: see the spec's clarifications.

## R10. Rechecks

- **Decision**: `roadmap-dependency-check` gets one step after the dependency result: run
  `python3 scripts/blast_radius.py recheck --feature <feature dir>` and show its output as a
  warning, never adding it to the blocker set or asking for acknowledgement; exit code 2 (could not
  read) is reported as "recheck could not run" and does not stop the check. `AGENTS.md` gets the
  typed-issue rule (clarification Q2): after creating the branch, run
  `python3 scripts/blast_radius.py recheck --issue <number>` and show the warning.
- **Rationale**: Reuses the existing gate and rule locations; collisions stay warnings (FR-010).
- **Alternatives considered**: see the spec's clarifications.

## R11. Not adopted from the kit

- **Decision**: The kit's operational rules (write a report to disk before posting it; four to six
  agents in flight with at most two on the strongest profile) are not adopted, and there is no
  handling for confidential items.
- **Rationale**: Clarify did not add them to the scope. The block is written by one command with a
  dry-run, so writing to disk first adds nothing; agent concurrency is covered by
  `docs/sub-agents.md`.
