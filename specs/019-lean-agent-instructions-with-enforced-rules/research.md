# Research: Lean agent instructions with enforced rules

The Technical Context has no open questions; the two clarify sessions settled the product
questions. These are the design decisions behind the plan, revised after the critical plan review.

## R1. Where the toolkit rules live, and how every agent finds them

- **Decision**: keep the judgment rules inline in `AGENTS.md`; move moment-specific procedures into
  skills in `.agents/skills/`; name each skill by path in `AGENTS.md`.
- **Rationale**: Copilot and Codex read `AGENTS.md` and do not follow imports; Claude Code imports
  it through `CLAUDE.md`. All three load skills from `.agents/skills/` (through `agent_setup.py`).
  A path in `AGENTS.md` covers an agent that does not trigger the skill by its description.
- **Alternatives considered**: a separate toolkit rules file imported by `CLAUDE.md` (only Claude
  Code would load it); procedures in `docs/` (docs are for people and are not triggered).

## R2. The word budget and the adopter's section

- **Decision**: the toolkit part starts at the `## Toolkit rules` heading and runs to the end of
  the file; everything between the title and that heading is "Project rules", whatever headings
  the adopter uses. `scripts/test_agents_md_budget.py` counts whitespace-separated words of the
  toolkit part up to the `## Where to find what` heading, HTML comments excluded, and fails above
  800. The table is not counted (decided 2026-12-11, #265); `test_agents_index.py` keeps it to 6–16
  rows.
- **Rationale**: one fixed heading is a boundary adopters cannot break by adding `##` subsections.
- **Alternatives considered**: start and end comment markers (two things to keep intact); counting
  tokens (model-specific).

## R3. The rule map

- **Decision**: `docs/rule-map.md`, one Markdown table with columns Rule, Where, Kind (`check`,
  `partly`, `judgment`), Enforcer, Notes. Every top-level bullet in the toolkit part of `AGENTS.md`
  and in the toolkit's own skills starts with a bold lead sentence. `scripts/test_rule_map.py`
  checks that every lead has a row and every row's rule still exists; that every `check` or
  `partly` row names an enforcer that exists (a script path, a workflow job name, a `lefthook.yml`
  command, or a ruleset rule written by `bootstrap_github.py`); and that every `partly` or
  `judgment` row has a note. A row's Where may be a doc (for example
  `docs/review-and-approvals.md`), which then also falls under the Rule change check (R4).
- **Rationale**: a table people can read; the test makes it trustworthy. Takes over 013's former
  Phase 4.
- **Alternatives considered**: a TOML file (harder to read in review); annotations inside
  `AGENTS.md` (cost words from the budget).

## R4. The "Rule change" line (principle VIII bullet 4)

- **Decision**: a `**Rule change:**` line in the pull request template's Merge danger section.
  Accepted forms: `none` (wording only), `check - <enforcer>`, `prose - <why no check can>`; the
  unfilled template line and `<...>` placeholders fail, as the `Door:` check rejects `one-way | two-
  way`. It applies when the changed files include `AGENTS.md`, `agent-definitions/**`, a skill in
  `.agents/skills/**` that Spec Kit did not generate (files listed in
  `.specify/integrations/*.manifest.json`; vendored skills are included, because they carry local
  rules), `docs/rule-map.md`, or a file named in the rule map's Where column (read from the base
  commit, so a doc first mapped in the same pull request is covered from the next one). The
  bootstrap pull request is exempt.
- **How it runs**: a new subcommand `pr_conventions.py check-rule-change BRANCH --body-file FILE
  --changed-paths-file FILE`, mirroring the existing Door step: the workflow checks out the base
  commit, writes the body and the changed paths to files under `$RUNNER_TEMP`, runs the check
  without the GitHub token, and prints fixed messages that never echo the body or file names. The
  step runs with `if: always()` so a Door failure does not hide it. When the pull request reports
  more changed files than the files API returned, the check fails closed.
- **Rationale**: reuses the Door pattern, which already handles untrusted pull request input.
- **Alternatives considered**: a required section heading (harder to parse); a label (cannot carry
  the reason).

## R5. Format checks

- **Decision**: the `lefthook.yml` Prettier glob becomes `*.{yml,yaml,json}`. `.prettierignore`
  leaves out JSON that Spec Kit writes (`.specify/integration.json`, `.specify/init-options.json`,
  `.specify/integrations/*.json`). A new "YAML and JSON format" job in the Toolkit workflow runs
  `npm ci --ignore-scripts` and `npx --no-install prettier --check` on tracked YAML and JSON, with
  `contents: read`. "YAML and JSON format" joins `REQUIRED_CHECKS` in `scripts/bootstrap_github.py`,
  which adds missing check names to existing rulesets; `docs/bootstrap.md` says adopters can extend
  `.prettierignore`. The specific name avoids clashing with an adopter's own "Format" job.
- **Rationale**: Prettier is already locked; the constitution says YAML and JSON are
  Prettier-formatted; a required check makes it hold at merge.
- **Alternatives considered**: a Python JSON formatter (would disagree with Prettier); a
  non-required job (would not block a merge).

## R6. The tasks order check

- **Decision**: `scripts/check_tasks_order.py` runs as a step of the "Spec and plan merge before
  tasks" job on the `tasks.md` files the pull request changes. Within each user-story Phase it
  treats a task as a test task when its text says "test" and names a path matching `test_*`,
  `*_test.*`, `tests/` or `*.test.*`, and as an implementation task when it names a non-test
  source path. It fails when the first implementation task comes before the first test task of the
  same story and both are certain; it warns when a task cannot be classified.
- **Rationale**: older features are not re-checked; Spec Kit task lines name paths, so most cases
  are certain.
- **Alternatives considered**: a tag on every task (changes the generated format).

## R7. Recording clarify, or a spike

- **Decision**: a new toolkit skill `clarify-record` and script
  `scripts/clarify_record.py <feature dir> [--spike] --apply`, registered as a mandatory
  `after_clarify` hook (`clarify-record.ensure`). The script adds `## Clarifications` with
  `- None (no questions, YYYY-MM-DD)`, or with `--spike` `- Skipped (spike, per user, YYYY-MM-DD)`,
  right after the header block when the section is missing; it changes nothing when the section
  exists. `check_spec_pr_phases.py clarify-recorded` fails when a pull request adds a `plan.md`
  whose `spec.md` has no `## Clarifications` section, and its message names the script. On a
  spike, clarify does not run, so the main session runs the `clarify-record` skill with `--spike`
  when the user says the work is a spike (the rule `AGENTS.md` keeps for skipping clarify).
- **Rationale**: the generated clarify skill cannot be edited, and `spec.md` is not edited by hand;
  a script hook is the pattern `blast_radius.py plan-section` already uses. The rule map marks the
  clarify rule `partly`: the check proves a record exists, not that clarify ran.

## R8. start_work.py

- **Decision**: one script; all checks come before the first change.
  1. In the default mode the current checkout must be the one with `main` checked out (otherwise
     refuse and say where to run it); with `--here` any checkout. Refuse on uncommitted changes.
  2. `git fetch origin` (changes no files).
  3. Read the issue (`gh issue view`) and classify it, in this order: a spec-and-plan planning issue
     (the `Planning` label and the sync's marker, checked before the `SPEC:` title prefix), a Phase
     issue (the `Story` label and Phase title), or a typed issue (title prefix). Refuse anything
     else, and issues opened by someone outside the project (as `blast_radius.py issue-block` does).
  4. Typed issue: the Blast radius block must exist; when it lists an irreversible failure in
     reach or a contract change, the body needs a `## Plan` section and the issue a critical-review
     comment: a comment whose first line starts with `**Critical review:**` followed by `approve`,
     by an `OWNER`, `MEMBER` or `COLLABORATOR`. The latest such comment decides; its verdict is
     `approve` or `request changes`. The escalation rule, its guard test and the agents that post
     the comment move to this first line in Phase 2.
  5. Phase issue: `roadmap_status.py --id <ID> --json --roadmap <origin/main copy>`; on blockers,
     refuse unless `--acknowledge` lists exactly the current blocker IDs, and print the exact
     option to pass. Spec-and-plan issue: the roadmap entry check instead.
  6. Then: fast-forward `main`, `gh issue develop ISSUE --base main --name <branch>`, then the
     worktree (`git worktree add ../<repo>-<issue> <branch>`, then `npm ci` when `package.json`
     exists) or, with `--here`, a checkout in place; `blast_radius.py recheck --issue` (warnings
     only); assign the user.
  Exit codes: 0 done, 1 a rule refused (message names the rule and the fix), 2 Git or GitHub failed
  (the message lists what was already done).
- **Rationale**: checks before changes means a refusal leaves nothing half-done; reusing existing
  readers keeps one definition of each rule. The person's say-so before `--acknowledge` and the
  real review behind the critical-review comment stay judgment rules (the map marks both `partly`).
- **Alternatives considered**: the acknowledgement label on the Phase issue (cannot show who added
  it when the agent uses the maintainer's token); a shell script (harder to test).

## R9. pr_ready.py and the shared repository checks

- **Decision**: `scripts/repository_checks.py` holds the command list of the "Repository tools"
  job and runs it; the job calls it, so the list exists once. Steps that run only in the template
  repository are skipped unless `--template` is given (the job passes it when `is_template` is
  true), as principle IV allows; the secret-scanner test runs when Node is available and is
  reported as skipped otherwise. `pr_ready.py` runs `git fetch
  origin`, then: nothing uncommitted; `origin/main` is an ancestor of `HEAD`; `git ls-remote
  origin <branch>` equals `HEAD`; `repository_checks.py` passes. One line per check; exit 0 all
  pass, 1 any fails, 2 Git cannot run.
- **Rationale**: the mechanical part of "ready"; the review stays a separate step (013 owns a
  recorded review status).

## R10. Up-to-date branches

- **Decision**: `new_ruleset` sets `strict_required_status_checks_policy: true`; `merge_ruleset`
  plans a change from `false` or missing to `true`, and `--check` reports it as drift.
  `--allow-weaken` never sets it to `false`. Typed issues stay off the board (clarify), so the
  status sync is unchanged.
- **Rationale**: makes "update from `main`" a merge-time fact. The merge logic today only adds
  missing check names, so it needs this new branch and its tests.

## R11. Pinned mandatory hooks and no task-to-issue skill

- **Decision**: `scripts/spec_kit_hooks.py` holds one reader for `.specify/extensions.yml` (the
  subset Spec Kit writes), replacing the reader that lives only in a test today.
  `agent_setup.py check` uses it: every hook the toolkit ships as mandatory (a list in
  `agent_setup.py`) is present, enabled and `optional: false`; and no skill or Spec Kit extension
  with `taskstoissues` in its name is installed (`.agents/skills/`, `.specify/extensions/`, the
  `installed:` list). Adopters may add hooks.

## R11a. The plan.md Blast radius section check

- **Decision**: a new subcommand `check_spec_pr_phases.py blast-radius-section` in the Spec PR
  phases workflow reads each `plan.md` the pull request adds, and each modified one whose base
  version already has the section, at the pull request head. It fails when the section is missing,
  or when `blast_radius.classify_block` (with the plan section's line openings) reports it as not
  well formed. Older plans without the section (001, 004, 005, 007, 010, 011) are not checked, so a
  typo fix there needs no GitHub access. It imports the parser, so the writer and the check cannot
  disagree, and it needs no token or network.
- **Rationale**: decided on #255 under principle VIII; the hook instruction alone left a hand-edited
  or missing section unnoticed. Structure only, because the collision comparison needs GitHub and
  changes over time.
- **Alternatives considered**: rerunning `plan-section` in CI and comparing (rejected: needs a
  token and the open items change between runs).

## R12. work_status.py and open_decisions.py

- **Decision**: `work_status.py` is read-only and prints: branch and its issue, the open pull
  request for the branch, the "Open decisions" items, `git status --short`, and the unchecked
  `T###` lines of the feature's `tasks.md` (Phase branches); `--json` gives the same data. The
  Open decisions comment is the one whose body starts with `<!-- open-decisions -->` and that was
  written by the user `gh` is logged in as; other comments are ignored, and its text is printed as
  quoted data. `open_decisions.py set ISSUE --file ITEMS` (at most 64 KB) creates or edits that
  comment, and deletes it when the file is empty; when two exist, it refuses and names both. Both
  commands refuse (exit 1) when `origin` and `gh` name different repositories.
  The toolkit user owns the comment, so one rule decides it without a permission lookup, and
  nobody else's comment can stand in for it or block the command.
- **Rationale**: the comment format stays free text, and the helper only owns the marker and the
  one-comment rule. Keeping security findings out stays a judgment rule; a word filter would block
  harmless items and give false comfort.

## R13. Export and neutrality

- **Decision**: `scripts/toolkit-export.toml` includes `docs/rule-map.md` and the new skills. This
  repository's own "Project rules" section stays empty apart from its comment, so the export
  carries an empty one; a fresh-export test asserts it.

## R14. Issue body text

- **Decision**: the new pointer lines in `scripts/roadmap_issues.py` replace the old ones, and the
  old lines join `_LEGACY_LINES` so the first sync after the merge recognises them; expect the
  sync preview to list every regenerable issue body.
