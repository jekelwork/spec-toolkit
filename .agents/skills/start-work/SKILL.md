---
name: start-work
description: Start work on an issue. Use before creating a branch, filing a typed issue (CHORE, CI, DOCS, FIX, REFACTOR, SPEC, TEST), starting a Phase or spec-and-plan branch, moving an issue to In Progress, or implementing a Phase or its next task. Covers pulling main, branch names, the Blast radius block, escalation, the collision recheck and the Phase issue comment.
---

# Start work

Run the roadmap checks first: `roadmap-dependency-check` before implementing, `roadmap-entry-check`
before specifying. This skill covers the rest of starting. Every item below is a rule; the checks
that enforce part of it are named in `docs/rule-map.md`.

## Before the branch

- **Always pull `main` before creating a new branch** (a new feature, Phase or issue): run
  `git fetch origin && git checkout main && git pull --ff-only origin main` (stash or ask the user
  first if the working tree is dirty), then create the issue-backed branch from the freshly pulled
  `main`.
- **Continuing on the issue-backed branch is not new work.** For the next `T###` task, or
  implementing right after `tasks.md` was generated on the Phase branch, run `git fetch origin` to
  compare dependency data with `origin/main`, but do not stash or switch to `main`.
- **Work on the branch linked to the issue.** `T###` items have no issues or branches. Look up the
  Phase issue number and title first. Phase branches are `<github-issue>-phase-<phase-number>-<kebab-case-title>`,
  or GitHub's full-title suggestion, which includes `phase-<phase-number>` in the slug. A
  roadmap item's spec-and-plan branch uses its planning issue (for example
  `<issue>-spec-008-create-and-approve-spec-and-plan`), and its Phase 1 branch uses the provisional
  `<ID> · Phase 1: Kickoff — <Epic name>` story, where `tasks.md` is generated.
- **Create linked branches with GitHub's issue "Create branch" action or `gh issue develop <issue> --base main --name <branch> --checkout`.**
  If the current branch is `main`, ask the user to create or approve creation of the issue-backed
  branch before editing.
- **Assign the user and move the issue to In Progress with the `gh` CLI.** This is for a Phase issue
  and the planning issue of a roadmap item. A typed issue stays off the board: do not move it to
  In Progress or In Review.

## Work that is not a Spec Kit task

- **Do not invent a task ID.** Repository work that is not a Spec Kit task gets an issue whose title
  starts with `CHORE:`, `CI:`, `DOCS:`, `FIX:`, `REFACTOR:`, `SPEC:` or `TEST:`, and a branch named
  `<github-issue>-<lowercase-type>-<kebab-case-title>`.
- **An agent filing a typed issue writes its Blast radius block with the command.** Run
  `python3 scripts/blast_radius.py issue-block <number> --files <path>... --apply`
  ([usage](../../../scripts/README.md#issue-block)), adding `--route <route>` when
  `project-context.toml` sets a route table, `--in-reach <name>` for each irreversible failure in
  reach and `--contract-change` for a shared-contract change. Choose the route from that table and
  the failures in reach from the project's list of irreversible failures, not from the type prefix;
  when unsure whether a failure is in reach, add it with `--in-reach`, and when unsure whether a
  shared contract changes, add `--contract-change`. Add `--in-reach <name>` for a failure whose
  `paths` cover a file the work creates, because `--files` cannot cite a file that does not exist
  yet. If the command exits 1 saying the issue was
  opened by someone outside the project, file a typed issue owned by the project that links to that
  issue, and write the block there; for any other exit 1, fix the command or the cause the message
  names. If it exits 2 (the body changed, or reading the issue or the open items, or writing the
  issue, failed), run the command again once; if it fails again, show the error to the user.
- **Escalate work that can cause an irreversible failure or changes a shared contract.** Work with an
  irreversible failure in reach, or a shared-contract change, gets a plan and a review by an agent on
  the `critical-review` profile (`code-reviewer` or `security-auditor`) before its branch starts. For
  a typed issue the plan is a `## Plan` section in the issue body giving the approach, the files to
  change, how the change is verified, and how a mistake would be noticed or undone, and the
  review's result is posted as a comment on the issue that says only that the review ran, its verdict
  and the findings that do not bear on security (findings that bear on security go to the user; see
  the security rule in `AGENTS.md`). For a shared-contract change, first suggest a roadmap entry (see
  the "Suggest a roadmap entry" rule in `AGENTS.md`); if the user keeps the typed issue, it gets the `## Plan`
  section. A security problem that is not public is handled as `AGENTS.md` says.
- **After creating a typed-issue branch, recheck for colliding open work.** Right after creating
  the branch, run `python3 scripts/blast_radius.py recheck --issue <number>`
  ([usage](../../../scripts/README.md#recheck)) and show the overlaps it prints as a warning. It
  never blocks the branch or asks the user to acknowledge anything; if it exits 1, fix the issue
  number and run it again; if it still exits 1, show the message and continue; if it exits 2
  ("recheck could not run"), say so and continue. There is no Git hook and no branch-creating script
  for this: the agent runs it.

## Implementing

- **Implement only after the spec-and-plan pull request merged and the user approved.** After
  `speckit-analyze`, report its findings and resolve the CRITICAL ones. Verify the merge with `git`
  and `gh` before starting. Do not require a GitHub Phase sync first: the Phase issues sync after the
  implementation pull request merges. `T###` tasks never become issues; never run
  `speckit-taskstoissues` or the Spec Kit `github` extension's `speckit-github-taskstoissues`.
- **Direct `tasks.md` maintenance is allowed in reviewed implementation pull requests.** Rerun
  `speckit-analyze` after structural edits (Phases, tasks, dependencies), not after checkbox-only or
  wording changes. Mark only the finished task done, and prefer completing a whole phase at once;
  if not, do the tasks that block other tasks first.
- **Between tasks, propose a commit and push the Phase branch once the user approves.** Ask for the
  commit and the push together, showing the files, the commit message and the remote branch; if
  the user approves only the commit, do not push. Propose several commits when a task grows past
  about 10 files or hundreds of lines. Sub-agents never push.
- **When tasks go through `tdd-implementer` without `speckit-implement`, run its hooks yourself.**
  Run the `before_implement` hooks before the first task, and the `after_implement` hooks, in order,
  after the last task of each phase and before the pull request.
- **Never recreate or repair roadmap issues by hand.** CI syncs them and finds them by markers, not
  titles. If an expected planning issue is missing, inspect the latest sync run and its dry-run
  output first; never create a duplicate. Use the `SPEC: <ID> Create and approve spec and plan`
  issue for the spec-and-plan branch before specifying, and the provisional Phase 1 issue for task
  generation and implementation after that pull request merges.

## After the first push of a Phase branch

- **Comment on the Phase issue after the first `tasks.md` push.** Once `speckit-tasks` and
  `speckit-analyze` have finished on the Phase branch, with CRITICAL findings resolved, the user
  approves committing `tasks.md` and pushing the branch. Then add a short comment on the Phase issue
  with what the assignee and the Development panel do not already show: tasks generated and
  analyzed, the number of tasks, and that implementation starts after approval.
- **Do not create or assign GitHub issues for individual `T###` tasks.** When working a whole phase
  in one session, do not mark single tasks completed in GitHub between tasks.
