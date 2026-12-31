# Rule map

Each rule of `AGENTS.md` and the toolkit's own skills, and what enforces it (the
constitution's principle on automated enforcement). A rule is `check` when a script, CI job, hook or ruleset enforces all of it,
`partly` when one enforces a part, and `judgment` when no check can. `scripts/test_rule_map.py`
keeps this table true: every bold lead in the toolkit part of `AGENTS.md` and in the skills listed
below has a row, every row's rule still exists, and every enforcer exists. A pull request that
changes a rule fills the `Rule change` line of its template (see
[Merge danger](review-and-approvals.md#merge-danger)).

| Rule | Where | Kind | Enforcer | Notes |
| --- | --- | --- | --- | --- |
| Ask `scripts/autonomy.py` before every commit, push and merge. | AGENTS.md | partly | scripts/autonomy.py check; scripts/autonomy_hooks.py | The script answers from the mode (docs/autonomy-modes.md). The agent hooks (`scripts/autonomy.py` with `scripts/autonomy_hooks.py` and the other hook modules, run from the default branch) ask or deny commits, pushes, pull requests and merges by the same answer, deny sub-agents' commits, pushes, pull requests and merges where the agent marks them, and deny changes to `autonomy.*` and `include*` config and to `origin` and its remote-tracking refs. In `yolo` the merge hook lets through only the merge that `can-merge` (`scripts/autonomy_merge.py`) allows. Issues, branches, review fixes, security-finding work, Codex sub-agents and agents without enforced hooks, which never merge, stay judgment |
| Prefer the `gh` CLI over a GitHub MCP. | AGENTS.md | judgment |  | A preference; both reach the same GitHub |
| Run Spec Kit steps only through the `speckit-*` skills. | AGENTS.md | partly | scripts/agent_setup.py check; scripts/spec_kit_hooks.py | The check fails when a mandatory hook is missing, disabled, `optional: true` or has a `condition`; the plan's Blast radius section and the `Clarifications` record are checked in CI (rows below); whether an agent ran the hooks, and hand edits, are judgment |
| Stop for the user's approval after clarify, and again before implementing. | AGENTS.md | partly | CI: Spec and plan merge before tasks; scripts/clarify_record.py | CI stops a new `tasks.md` until the spec and plan merged, and the hook records a skipped clarify; that the user approved, and code written before the merge, are judgment |
| Never apply the labels `prerequisites-acknowledged` and `combined-spec-pr-approved`. | AGENTS.md | partly | CI: Roadmap prerequisites | The job rejects `prerequisites-acknowledged` from a bot, an app or an unknown actor; an agent that uses a person's token, and who added `combined-spec-pr-approved`, are judgment |
| Suggest a roadmap entry for cross-cutting work. | AGENTS.md | judgment |  | Only a person or agent can see that work spans several Phases |
| Delegate by trigger, one writer per file. | AGENTS.md | judgment |  | Which agent takes a task is a call, and two writers cannot be seen by a check |
| Relay every review finding to the user. | AGENTS.md | judgment |  | What an agent tells the user cannot be checked |
| Keep findings that bear on security out of issues and pull requests. | AGENTS.md | judgment |  | Whether a finding bears on security is a call; tests pin the wording in `test_blast_radius_rules.py` |
| Start new work with `python3 scripts/start_work.py <issue>`. | .agents/skills/start-work/SKILL.md | partly | scripts/start_work.py; CI: Validate branch and link issue | The command refuses a dirty tree, pulls `main`, derives the branch name, checks the issue kind, the Blast radius block, the plan and review comment of escalated work, the roadmap checks and an existing branch, then creates and links the branch, runs the recheck and assigns the user; that an agent uses it and not a hand-made branch shows only in the branch name check |
| Never go beyond the requested task or phase. | .agents/skills/start-work/SKILL.md | judgment |  | Scope is what the person asked for |
| Pass `--acknowledge` only after the person agreed. | .agents/skills/start-work/SKILL.md | partly | scripts/start_work.py | The command accepts only the exact current blocker IDs; that the person agreed to start anyway is judgment |
| Do not move a typed issue onto the board. | .agents/skills/start-work/SKILL.md | partly | scripts/sync_project_status.py | The sync moves the status label of Phase and Epic issues (and, with a board, their cards) on the first push and does not read typed issues; a hand-made board move is not visible |
| Continuing on the issue-backed branch is not new work. | .agents/skills/start-work/SKILL.md | judgment |  | Whether work is new is a call |
| Work on the branch linked to the issue. | .agents/skills/start-work/SKILL.md | partly | scripts/start_work.py; lefthook: pre-push/branch-name.sh; CI: Validate branch and link issue | The command makes the branch for the issue you give it, and the hook and the job check the branch name and that it matches an open issue; choosing the right issue is judgment |
| Do not invent a task ID. | .agents/skills/start-work/SKILL.md | partly | CI: Validate branch and link issue | The branch must match an open issue or a spec directory; whether an ID was made up is judgment |
| An agent filing a typed issue writes its Blast radius block with the command. | .agents/skills/start-work/SKILL.md | partly | scripts/blast_radius.py issue-block | The command writes and validates the block; the route and the failures in reach are the agent's call |
| Escalate work that can cause an irreversible failure or changes a shared contract. | .agents/skills/start-work/SKILL.md | partly | scripts/start_work.py | The command refuses to create the branch without the `## Plan` section and a latest trusted `**Critical review:** approve` comment; whether a failure is in reach, and whether the review was real, are judgment |
| After creating a typed-issue branch, recheck for colliding open work. | .agents/skills/start-work/SKILL.md | partly | scripts/start_work.py; scripts/blast_radius.py recheck | The command runs the recheck right after it creates the branch; a branch made by hand is not rechecked unless the agent runs it |
| Implement only after the spec-and-plan pull request merged and the user approved. | .agents/skills/start-work/SKILL.md | partly | CI: Spec and plan merge before tasks | The job checks the merge for a Phase pull request; the user's approval and the analyze findings are judgment |
| Direct `tasks.md` maintenance is allowed in reviewed implementation pull requests. | .agents/skills/start-work/SKILL.md | judgment |  | Whether an edit is structural is a call |
| Between tasks, commit and push the Phase branch as `python3 -I scripts/autonomy.py check` allows. | .agents/skills/start-work/SKILL.md | partly | scripts/autonomy.py check; scripts/autonomy_hooks.py | The script answers from the mode, and the agent hooks ask or deny a commit or push by the same answer; agents without enforced hooks follow it by instruction |
| When tasks go through `tdd-implementer` without `speckit-implement`, run its hooks yourself. | .agents/skills/start-work/SKILL.md | judgment |  | Whether a hook ran is not recorded |
| Never recreate or repair roadmap issues by hand. | .agents/skills/start-work/SKILL.md | judgment |  | The sync finds issues by markers; no check sees a duplicate made by hand |
| Comment on the Phase issue after the first `tasks.md` push. | .agents/skills/start-work/SKILL.md | judgment |  | A missing comment cannot be told from one not needed |
| Do not create or assign GitHub issues for individual `T###` tasks. | .agents/skills/start-work/SKILL.md | partly | scripts/agent_setup.py check | The check fails when a `taskstoissues` skill or extension is installed; an issue made by hand is not visible |
| Before the final review and the pull request, run `python3 scripts/pr_ready.py`. | .agents/skills/open-pull-request/SKILL.md | partly | scripts/pr_ready.py; ruleset: required_status_checks | The command checks for uncommitted files, a branch behind `origin/main`, an unpushed head and the Repository tools checks; the ruleset requires an up-to-date branch at merge time; that an agent runs the command first, and whether the agent asked `autonomy.py check` for each commit, merge and push, are judgment |
| Before creating or opening any pull request, run the `code-review-and-quality` skill on the exact final diff, preferably through the `code-reviewer` agent. | .agents/skills/open-pull-request/SKILL.md | judgment |  | No check knows a review ran on the final diff |
| A changed diff gets a new review. | .agents/skills/open-pull-request/SKILL.md | judgment |  | Whether the diff changed since the review is not recorded |
| When the fixes are delegated, follow the delegated limits. | .agents/skills/open-pull-request/SKILL.md | judgment |  | Rounds of review fixes are a conversation |
| The bootstrap pull request has its own review rule. | .agents/skills/open-pull-request/SKILL.md | judgment |  | The review of the bootstrap pull request is conversation; the `bootstrap-guide` skill holds the exception |
| Check the impact of the change before opening the pull request. | .agents/skills/open-pull-request/SKILL.md | judgment |  | Which names a change affects is a search the agent does |
| Fill the pull request template. | .agents/skills/open-pull-request/SKILL.md | partly | CI: Validate branch and link issue; scripts/pr_conventions.py check-merge-danger | CI checks that the `Door:` line is filled in and that the Merge danger section uses no irreversible failure's name; whether the door call is right and the rest of the body is plain is judgment |
| Fill the Rule change line when the pull request changes a rule. | .agents/skills/open-pull-request/SKILL.md | partly | CI: Validate branch and link issue; scripts/pr_conventions.py check-rule-change | CI checks that the line is filled in; whether a check could enforce the rule is judgment |
| Move decided items out of the issue and into the pull request body. | .agents/skills/open-pull-request/SKILL.md | judgment |  | Which items are decided is a call |
| A decision that changes the spec or design goes through the Spec Kit skills first. | .agents/skills/open-pull-request/SKILL.md | judgment |  | Whether a decision changes the design is a call |
| Link the issue in the pull request body. | .agents/skills/open-pull-request/SKILL.md | check | scripts/pr_conventions.py update-body; CI: Validate branch and link issue | The job adds the right line when it is missing |
| A Phase pull request with unfinished prerequisites needs a person to add the `prerequisites-acknowledged` label. | .agents/skills/open-pull-request/SKILL.md | partly | CI: Roadmap prerequisites | The job rejects the label when a bot, an app or an unknown actor applied it; an agent acting through a person's token is judgment |
| Approvals come from the branch ruleset. | .agents/skills/open-pull-request/SKILL.md | check | ruleset: pull_request | The count is `[review] required_approvals`; the constitution wins |
| In `yolo`, record the review and merge through the merge check. | .agents/skills/open-pull-request/SKILL.md | partly | scripts/autonomy.py can-merge; scripts/autonomy_hooks.py | The merge hook lets through only a merge that `can-merge` allows, and a missing review proof fails it; whether the report recorded is the reviewer's own is judgment |
| Clarify is recorded in `spec.md` | docs/spec-workflow.md | partly | CI: Spec and plan merge before tasks; scripts/check_spec_pr_phases.py clarify-recorded; scripts/clarify_record.py | A new `plan.md` needs a `## Clarifications` section in its `spec.md`; the hook writes it when clarify asked nothing, or the spike line; whether clarify really ran is judgment |
| A plan has a well formed `## Blast radius` section | docs/spec-workflow.md | check | CI: Spec and plan merge before tasks; scripts/check_spec_pr_phases.py blast-radius-section | The section is written by `blast_radius.py plan-section`; CI fails a new plan (added, renamed or copied), or a changed one whose base version has the section, without a well formed one |
| A test task comes before its implementation task | docs/spec-workflow.md | partly | CI: Spec and plan merge before tasks; scripts/check_tasks_order.py | The check fails a changed `tasks.md` whose user-story Phase has an implementation task before its first test task; tasks the script cannot classify only warn, and that the constitution or spec requires tests is judgment |
| keeps the mandatory hooks mandatory | docs/spec-workflow.md | check | scripts/agent_setup.py check; scripts/spec_kit_hooks.py | Every hook the toolkit ships as mandatory must be present, enabled, `optional: false` and without a `condition` (the skills skip a hook that has one); adopters may add hooks |
| `tdd-implementer` follows the `tdd-code-quality` skill in every RED, GREEN and REFACTOR step | docs/sub-agents.md | partly | scripts/check_tdd_code_quality.py; scripts/spec_kit_hooks.py | The mandatory `after_implement` hook runs the check on the changed code (new bare-role file names, error messages that start with a value, added skipped or focused tests), and `agent_setup.py check` keeps the hook mandatory; findings are fixed or explained in the Quality pass, and the other rules of the skill are judgment |
| fails when a `taskstoissues` skill or extension is installed | docs/spec-workflow.md | check | scripts/agent_setup.py check; scripts/spec_kit_hooks.py | Applies to a skill under `.agents/skills/` and an extension under `.specify/extensions/` |
| must run only base-branch code | docs/ci-and-conventions.md | partly | scripts/test_bootstrap_actions_policy.py | Fails when the policy constants and the `pull_request_target` workflows differ, when such a workflow checks out another ref or repository, or fetches pull request code by the usual commands; other ways to run that code are judgment |
| No workflow or action reads a status label | docs/ci-and-conventions.md | check | scripts/test_workflow_status_labels.py | Scans every workflow and action, whole text and case-insensitive, for the five status label names, a quoted `status:` prefix, and reads of event or issue labels; only the three role-label conditions of the status sync are allowed |
| only the status scripts name one | docs/ci-and-conventions.md | check | scripts/test_workflow_status_labels.py | An AST scan of the scripts (tests excluded) finds a status label name or its shared constants outside `bootstrap_github.py`, the three syncs and `roadmap_status.py` |
| The status sync workflow keeps its two-job shape | docs/ci-and-conventions.md | check | scripts/test_workflow_status_labels.py | The `labels` job has `issues: write`, no secret and `--labels-only`; the `board` job has read permissions and the board credential; the jobs share one condition, run apart and gate pull requests on the default branch and a trusted author; both check out the default branch or base commit without persisted credentials and keep the head ref in `env:` |
| No script starts `gh` or `git` except `scripts/gh_git.py` | docs/ci-and-conventions.md | partly | scripts/test_gh_git_guard.py | An AST scan of the scripts (tests excluded) finds a list or call that starts `gh` or `git`, `shell=True` and `os.system`; in its `SELF_CONTAINED` scripts (today `autonomy.py`) only the `git` hits are skipped, and they may import only the standard library |
| only that module names the board credential `BOARD_GH_TOKEN` | docs/ci-and-conventions.md | partly | scripts/test_gh_git_guard.py | The same scan finds the literal name in code outside `gh_git.py`; docstrings, comments, `fake_github.py` and the tests are exempt, and a name built at run time is not seen |
| GitHub Copilot, Codex and Claude Code all get the same rules, skills and sub-agents | docs/coding-agents.md | partly | CI: Repository tools; scripts/agent_setup.py check; scripts/check_tool_neutral_text.py | `agent_setup.py check` fails when `.claude/skills` is not a symlink to `../.agents/skills`, `.github/skills/` comes back, a sub-agent source or `agent-definitions/agents.toml` is invalid, an old-layout `.github/agents/<name>.md` exists, or Git tracks a file in the sub-agent tool folders; `check_tool_neutral_text.py` fails exported prose that names a Claude Code tool (the Edit tool, `TodoWrite` and similar) without naming Codex or `apply_patch` on the same line; that a rule or skill works the same in all three tools in other ways is judgment |
| YAML and JSON format | docs/bootstrap.md | check | CI: YAML and JSON format; lefthook: pre-commit/prettier | Prettier runs on staged files and again over every tracked file in CI |
| Bootstrap review exception | docs/review-and-approvals.md | judgment |  | How a review is relayed is conversation; the `bootstrap-guide` skill carries the rule |

## Moved or removed rules

Rules that no longer have a bullet in `AGENTS.md`, and where each went.

- **Removed because it is stated or checked where the work happens:**
  - the step order, and test tasks first: the `plan-merged.check` hook and the "Spec and plan merge
    before tasks" job (`scripts/check_spec_pr_phases.py`, `scripts/check_tasks_order.py`);
  - roadmap dependencies: `scripts/start_work.py`, the `roadmap-dependency.check` hook and the
    "Roadmap prerequisites" job;
  - never inventing a task ID, and staying within the requested task: the `start-work` skill;
  - generated files ([Coding agents](coding-agents.md#coding-agents)): a "do not edit" header in the
    sub-agent files, and `scripts/agent_setup.py check` for the Spec Kit files;
  - the "Open decisions" comment and resuming after a context reset: `scripts/open_decisions.py` and
    `scripts/work_status.py`, both in the index of `AGENTS.md`;
  - the impact of a change: the `open-pull-request` skill;
  - dropped without a new place: the closing line `Hooks run: ...`, "no worklog file", "propose the
    next step, not a commit" and "reconcile new instructions with work under way".
- **Moved to the `start-work` skill:** filing a typed issue and its Blast radius block,
  escalation, the collision recheck, the Phase issue comment after the first push, no issues for `T###`
  tasks, the roadmap item's spec-and-plan and Phase 1 issues, never repairing roadmap issues by hand,
  the implementation gate (analyze findings, the merge check, no Phase sync first, no
  `taskstoissues` skills), `tasks.md` upkeep (mark only the finished task, prefer whole phases,
  blockers first, rerun analyze after structural edits), commits between tasks, and running the
  `before_implement` and `after_implement` hooks when `speckit-implement` is not used.
- **Replaced by `scripts/start_work.py`:** pulling `main` before a new branch, creating the linked
  branch with `gh issue develop`, assigning the user and the Phase branch name format (the skill's
  first bullet names the command). Moving a Phase or planning issue to In Progress stays with
  `scripts/sync_project_status.py`, and a typed issue stays off the board.
- **Moved to the `open-pull-request` skill:** updating from `origin/main`, the final review and its
  re-review, delegated review fixes, the push check, the template, the Door and Rule change lines,
  moving decided items, `Closes` and `Part of`, approvals, and the impact analysis (search for
  affected names, environment-variable consumers, compatibility, defaults, path normalization,
  stale references, historical records, contradictions in governance text).
- **Moved to the `bootstrap-guide` skill:** the bootstrap review exception and the bootstrap pull
  request rules.
- **Pointer to a check, text removed (019 Phase 4):** hand edits to the plan's Blast radius section
  (the CI step `blast-radius-section`; `blast_radius.py plan-section` and its skill write it), the
  exact spike wording `speckit.clarify: skipped (spike, per user)` (`scripts/clarify_record.py`), the
  `optional: false` explanation of mandatory hooks (pinned by `agent_setup.py check`; the `speckit-*` skills still define it), "`T###` tasks never become
  issues" and the `taskstoissues` ban in the implement bullet (`agent_setup.py check`; the `start-work`
  skill keeps the sentence), and the manual steps for the "Open decisions" comment and for reading the
  issue and pull request after a context reset (`scripts/open_decisions.py`, `scripts/work_status.py`).
- **Merged into another bullet:** "review every diff" is now part of "Delegate by trigger, one writer
  per file" (`code-reviewer` for each task, `security-auditor` for security-sensitive changes and the
  first deployment) and of the `open-pull-request` skill (the final diff); the overview (project name, project brief, constitution
  wins) is the opening paragraph of the toolkit part.
- **Pointer to a check, text removed:** roadmap IDs are feature IDs (`roadmap-entry-check` derives the
  directory; `scripts/check_roadmap_spec_ids.py`), the roadmap format and plan statuses
  (`scripts/check_roadmap.py`, `docs/roadmap-format.md`), `agent_setup.py check` before committing
  (lefthook `pre-commit/agent-setup` and the "Repository tools" job), the approval count (the ruleset
  rule `pull_request`), the Phase issue board status (`scripts/sync_project_status.py`), running the
  formatter (lefthook `pre-commit/prettier` and "YAML and JSON format"), and secrets in commits
  (lefthook `pre-commit/secrets` and the "Secret scan" job).
- **Already in the docs or skills, text removed:** the main session owns the three roadmap hooks, runs
  them once per feature or phase and hands `tdd-implementer` the guard result
  (`docs/roadmap-format.md`, `agent-definitions/tdd-implementer.md`); `roadmap-write` is the only
  skill that edits `ROADMAP.md` (its own skill); a standalone chore needs no invented roadmap entry,
  and acknowledging dependencies does not block specifying (`roadmap-dependency-check` and
  `roadmap-entry-check`); `docs/sub-agents.md` holds the collision rules and the `test-engineer`
  then `tdd-implementer` order; the human approvals of the review gate come from the ruleset.
- **Deleted as obsolete:** "move the typed issue to In Review" (typed issues stay off the project
  board, and a Phase issue moves with the status sync); "do not use `.specify/workflows/`" (nothing
  creates that folder); "snapshot and restore
  `process.env` in tests" (a rule for JavaScript tests, which this toolkit does not have; an adopter
  that needs it keeps it under "Project rules"); "do not mark single tasks completed in GitHub
  between tasks" (the sync does it).
