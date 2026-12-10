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

- **Decision**: An optional `[blast_radius]` section in `project-context.toml`, with two keys,
  each optional: `routes` (route name → profile name) and `irreversible_failures` (an array of
  tables with `name`, `outcome` and `paths`). `parse_context` in `scripts/project_context.py`
  checks only the section's structure, and handles it outside the required-sections check (every
  `SCHEMA` key is a required section today). Profile names are checked against `[profiles.*]` in
  `agent-definitions/agents.toml` by `blast_radius.py` and by the `project_context.py` command's
  plain validation mode (the one the Toolkit workflow runs), never inside `parse_context` and never
  in its `--board-owner-or-skip`, `--required-approvals` or `--bootstrap-state` modes, which the
  board sync and the ruleset step use. A missing key, or an empty table or list, means "not
  set".
- **Rationale**: The roadmap entry puts both settings in `project-context.toml`. Making the section
  optional keeps every existing adopter valid (FR-002). `parse_context` is shared with the
  bootstrap and the syncs, so it must not start depending on `agents.toml`: a missing or broken
  `agents.toml` would otherwise stop them. Checking profiles where they are used still stops a
  route that names a profile nobody defined.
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
  still adds failures that a path list cannot see. A file the work creates is not tracked yet, so
  `--files` cannot cite it and it never matches a failure's `paths`; for such a file the agent adds
  `--in-reach <name>` when a failure's `paths` cover it (the `blast-radius-plan` skill and the
  `AGENTS.md` typed-issue rule say so). A `--new` option that matched planned paths without citing
  them was considered and rejected (#255): it would change the CLI and the block format for a case
  the instruction covers.
- **Alternatives considered**: the agent alone (nothing catches a forgotten failure); a classifier
  agent (rejected in clarification Q4).

## R4. Which items are compared

- **Decision**: List open issues the way `sync-task-issues.py` does:
  `gh api --paginate {api}/issues?state=open&per_page=100`, dropping pull requests
  (`select(.pull_request == null)`), so no page limit cuts the list short. Typed issues are open
  issues whose title starts with `CHORE:`, `CI:`, `DOCS:`, `FIX:`, `REFACTOR:` or `TEST:` (`SPEC:`
  issues are planning, not work in flight). Features with open Phases come from open issues that
  carry the existing `speckit-phase` marker (feature path from `roadmap_issues.phase_marker`). Only
  issues that pass `roadmap_issues.is_trusted_author` are compared (bots, repository insiders and
  maintainer labels count as in the sync); others are counted as skipped. `issue-block --apply`
  writes only into an issue whose author is a bot or a repository insider (owner, member or
  collaborator), whatever labels the issue carries: a maintainer label does not count here,
  because it does not stop the author from editing the body. Any other issue is not written
  (exit 1), and the agent files a typed issue owned by the project that links to it, so the block
  and the `## Plan` section live only in a body that a trusted author controls.
- **Rationale**: Reuses the sync's markers and trust rule (writes use the stricter author-only
  rule); an outsider cannot plant collisions in a public repository, and cannot later change the
  block or the plan of work the project reviewed.
- **Alternatives considered**: labels (adopters would have to keep them); search API (rate limits,
  eventual consistency); writing into an outsider's issue and checking the block again before the
  branch starts (rejected: the reviewed plan would still sit in a body its author can rewrite); a
  flag to write anyway (rejected: one more option for a case a linked issue already covers).

## R5. Where a feature's `tasks.md` and `plan.md` are read

- **Decision**: For each feature with open Phase issues, read `tasks.md` and `plan.md` from every
  branch linked to one of its open Phase issues (GraphQL `linkedBranches`) through the contents API,
  and from `origin/main` (`git show`), and combine their citations. A feature where none
  of these has the files is compared with no citations.
- **Rationale**: `tasks.md` is generated on the Phase 1 branch and reaches `main` only when the
  Phase merges, so `main` alone would miss the work that is actually in flight. The contents API
  needs no local fetch of other branches.
- **Alternatives considered**: `main` only (misses Phase branches); fetching every branch locally
  (slow, changes the checkout's refs).

## R6. Citation extraction

- **Decision**: Scan text for path-like tokens (inside backticks, links or plain text) and accept
  `path`, `path:N` and `path:N-M`. A token written with a `/` is a path from the repository root:
  a leading `./` is removed, and it counts only when `git ls-files` lists it. A token without a `/`
  is a bare basename and counts only when exactly one listed file has it, so `README.md` is ignored
  when several exist (the spec's edge case) and `./README.md` names the root file. Any extension or
  none counts. In issue bodies,
  the whole body is read, so the block's `Files:` line counts. In a `plan.md` that has a
  Blast radius section, only that section's `Files:` line is read, from the section bounded as in
  R8 (the last one, when an older section was left in place); without one, the whole text is
  read. A plan mentions many files it will not change (Technical Context, Constitution Check), and
  reading them all would invent collisions.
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

- **Decision**: The block is found from its end: take the last provenance comment line
  `<!-- blast-radius: route=<route> profile=<profile> compared=<n> -->` outside code fences, then
  the nearest `## Blast radius` heading outside code fences before it; only those two lines bound
  the block. The bounded region counts as the block only when it is well formed: every line between
  the heading and the provenance line is blank or starts with one of the line openings the script
  writes (contracts/report-format.md "Line openings"). Writing replaces a well-formed block, unless
  an HTML comment is still open at its heading. Lines are read in order, split at `\r\n`, `\r` or
  `\n`, each from left to right, with one comment state; comments do not nest. A `-->` may share the
  dashes of the `<!--` before it, so the short forms `<!-->` and `<!--->` close on their own line
  (#226). Outside code fences and code spans (a run of backticks closed by a run of the same length
  on the same line; an unmatched backtick starts no span), a `<!--` that is not followed by `-->`
  later on its line opens a comment, so a provenance line, or a mid-line `<!-- a -->`, opens
  nothing. An HTML-block line starts, after up to three spaces, with `<` followed by a letter or `/`
  (an HTML block such as `<div>`). It counts only outside a code fence and when it does not start
  inside an open line comment, since a `<div>` shown as code or hidden in a comment starts no HTML
  block; under any other open comment it still counts (#226). From an HTML-block line up to the next
  blank line (one holding only spaces and tabs), fence lines do not count, since GitHub reads them
  as part of the HTML block (#226). A line comment is a `<!--` at the very start of a line, with no
  indentation, when no HTML-block line came since the last blank line. There are two kinds of open
  comment. One opened by a line comment closes at the first `-->` after it, on its own line or a
  later one; while it is open, a `<!--`, fence lines and backticks do not count. Any other `<!--`
  (indented, after `>` or a list marker, after a comment closed earlier on the same line, or inside
  an HTML block) opens a comment that a later `-->` line does not close on GitHub: while it is open,
  code fences and code spans still count and a `<!--` that is not a line comment is ignored; a line
  comment outside fences and spans closes it once that line comment's own `-->` comes, on the same
  line (as in a provenance line or a `<!-- -->` line) or a later one, and from that `<!--` on, the
  state is that line comment's. A mid-line `<!-- a -->` does not close it; GitHub shows the text
  after one, so this errs toward an extra block. The rule does not model every HTML block GitHub
  recognises: in a body that mixes HTML blocks with code fences or code spans (for example a tag
  that GitHub does not treat as starting a block, or a block such as `<pre>` that ends at its
  closing tag rather than at a blank line), the rule may read a line differently from GitHub, and a
  block can stay hidden after a write (#226). A block under an open comment is hidden on GitHub, so
  it is left in place, a new block is added where a new block goes, and the command says so
  (contracts/cli.md). A stray heading earlier in the body, a heading with no provenance line after
  it, or one inside a code fence is left as it is. When no such pair exists, the new block is added
  where a new block goes. When a pair exists but the region is not well formed (for example a
  provenance line pasted lower in the body, which a rendered issue hides, or a line added to the
  block by hand), nothing is replaced: the new block is added where a new block goes and the command
  says that an existing block was left in place (contracts/cli.md); this message wins when a block
  is both not well formed and hidden. So no hand-typed or outsider-typed text can make `--apply`
  delete a line that lacks the shape of the script's own lines. A new block goes at the end of an
  issue body; in `plan.md` a new section goes before a `## Complexity Tracking` heading that is
  outside code fences and HTML comments, otherwise at the end. So the place where a new block goes
  can be inside an open code fence or HTML comment only at the end of the text, and then it is
  closed first, the fence before the comment: the fence with a line of the opener's character
  (backtick or `~`), at least as many as in the opener and nothing else; the comment with a blank
  line and then a `<!-- -->` line. In render tests through GitHub's Markdown API (#220), a later
  `-->` line left the heading after it hidden for a `<!--` after `>`, after `<div>`, indented under
  a list item, and for a `<!-- -->` line inside a fence under a `<!--` after `>`; a blank line and a
  `<!-- -->` line made the heading visible in each of these, the fence closed first; a `<!--` inside
  an open line comment did not stop its `-->` from closing it; a line comment over several lines
  closed a `<!--` after `>`; a `<!--` after a `<div>` indented by two spaces stayed hidden after a
  later `-->` line; in #226, a `<!--` between fence-looking lines in an HTML block hid the heading
  after it, and a blank line and a `<!-- -->` line made it visible. The new block is always visible,
  except under the limit above, and the text before it is kept as it is. The issue body is updated
  with `gh api -X PATCH {api}/issues/NUMBER -F body=@<file>`, through the same repository and API
  path as the reads, so a `GH_REPO` setting cannot send the write to another repository; `--apply` is needed to write, and without it the block is
  printed (the same dry-run convention as `bootstrap.py github`). Writing is read-modify-write: the
  body is read again just before writing, and when it changed nothing is written and the command
  exits 2, so an edit made in the meantime is not lost. A small window between that read and the
  write remains; the documentation says so.
- **Rationale**: Code writes the heading, so a hand-typed heading cannot hide a report (closes the
  kit's third blind spot); the provenance line doubles as the end marker, so no extra marker is
  needed. The well-formed check stops a stray provenance line from stretching the region over the
  author's text; checking the script's own line openings, not just "a `- ` bullet", keeps an
  author's bullet list safe too. A block with a line the script does not write is then left in place
  and a fresh one is added, which is noisier but loses nothing. The HTML-block limit is accepted to
  keep the rule simple: the command writes only to bodies owned by bots and repository insiders, and
  agent-written bodies rarely hold HTML blocks (#226).
- **Alternatives considered**: an issue comment (the kit's approach; the spec puts the block in the
  body so the latest version is the only one); accepting any blank or `- ` line in the region
  (rejected: an author's own list between a block and a stray provenance line would be deleted);
  refusing `--apply` when the region is not well formed (rejected: appending loses nothing and
  needs no manual fix); accepting a concurrent edit as lost (rejected: a second read costs one
  call, and running again is a simple fix); replacing a block hidden under an open comment in place
  (rejected: the new block would stay hidden); counting only a `<!--` that starts a line (the #210
  rule; replaced in #220: GitHub also hides text after a `<!--` that follows `>`, a list marker, a
  closed comment or an HTML block line); modelling GitHub's renderer exactly (rejected in #220:
  much more code that breaks when GitHub changes, to avoid at most one needless block); putting a
  `<!-- -->` line before every block heading instead of detecting hidden blocks (rejected in #220:
  a block in the middle would make text after it visible that was hidden); a line with only `-->`
  as the closer (rejected in #220: it does not close the comment shapes above). Since #220 a stray
  `<!--` in plain text, which GitHub shows as text, counts as an open comment: it may add a
  needless block but never hides one.

## R9. The `after_plan` hook

- **Decision**: Register `blast-radius.plan` as a mandatory `after_plan` hook in
  `.specify/extensions.yml`, backed by a new skill `.agents/skills/blast-radius-plan/SKILL.md`. The
  skill tells the agent to choose the route, list the files the plan expects to change and run
  `python3 scripts/blast_radius.py plan-section <feature dir> --route <route> [...]`.
  `extensions.yml` is not listed in any Spec Kit integration manifest, so it is edited in this
  repository directly, as for the existing roadmap hooks.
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
