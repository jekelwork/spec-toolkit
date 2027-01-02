# Implementation Plan: Autonomy modes

**Branch**: `321-spec-021-create-and-approve-spec-and-plan` | **Date**: 2026-12-13 | **Spec**: [spec.md](spec.md)

**Input**: Feature specification from `specs/021-autonomy-modes/spec.md`

## Summary

A new standard-library script, `scripts/autonomy.py`, works out the active mode as the lower of
the person's `autonomy.mode` Git config key (read only from the normal config files) and the
`[autonomy] max_mode` ceiling in `project-context.toml` on the default branch, and answers allowed
or ask for each action. Instructions point to it instead of stating the approval rule. Phase 2 has
`agent_setup.py sync` generate `PreToolUse` hooks for Claude Code, Codex and Copilot that run the
default branch's copy of the script and its hook modules through a small fail-closed loader on
every tool call: they block changes to the local controls the agent loads, ask before commands
that weaken the checks, and apply the mode to commits, pushes, pull requests and merges (in
`guarded`, the Codex and Copilot cloud-agent hooks only block). Phase 3 adds `can-merge`, which fetches the default branch and runs 017's level
code and eight fixed rules from its tip, a review proof comment parsed from `code-reviewer`'s
report, a pinned merge command and an audit comment. Later changes make `yolo` ask only about a
risk the hooks can name (FR-028), and make every mode ask before a comment or review is posted in
the person's name, unless the project turns that off (FR-029). A last one makes every mode ask before
deletions and settings on GitHub, pushes to the default branch or another remote, and issues and pull
requests in another repository (FR-030), and blocks the two labels only a person may add (FR-031).
Details: [research.md](research.md).

## Technical Context

**Language/Version**: Python 3.11+, standard library only; one-line shell launchers in the
generated hook files

**Primary Dependencies**: `git`, `gh` CLI; existing modules `project_context`, `pr_blast_radius`,
`pr_conventions` (Door line), `open_decisions`, `agent_setup`

**Storage**: none; Git config, `project-context.toml` and pull request comments

**Testing**: `unittest` (`scripts/test_autonomy.py`, `scripts/test_autonomy_hooks.py`,
`scripts/test_autonomy_merge.py`, additions to `test_agent_setup.py` and
`test_project_context.py`); fake `gh` (`scripts/fake_github.py`); temporary Git repositories for
config scopes; recorded hook inputs for all three agents

**Target Platform**: macOS and Linux developer machines; the Copilot cloud agent on GitHub runners
(guarding an agent the person runs, not running agents in CI)

**Project Type**: CLI script plus generated agent configuration in the toolkit template

**Performance Goals**: a hook decision in under 2 seconds on every shell command (most calls need no
Git or GitHub request); `can-merge` in under 20 seconds

**Constraints**: fail closed on every error; never read settings or code from the working copy or
the pull request; no secrets; no finding text in comments; bootstrap untouched

**Scale/Scope**: seven actions, three agents, eight merge rules, one setting per person

## Constitution Check

*GATE: Must pass before Phase 0 research. Re-check after Phase 1 design.*

| Principle | Status |
| --- | --- |
| I. Toolkit scope | Pass: a published script and generated hooks every adopter gets; `guarded` by default, the other modes documented only. |
| II. Spec-driven | Pass: planned roadmap entry 021; spec and plan merge before tasks. |
| III. Traceable work | Pass: Phases come from `tasks.md` on the Phase 1 branch (#322). FR-028 and FR-029 change hook code of Phase 2, which has merged, so each uses a typed issue and no new Phase. So do the change to the control files and the request for an audit, in merged Phase 3 code, and FR-030 with FR-031. |
| IV. Test-first | Pass: every rule, source check and hook decision gets a failing test first; guard tests for the control list and for "never widen on bad input" are shown failing with the rule removed. |
| V. Security | Pass: fail closed (the loader denies on any failure), default-branch code only, no secrets, author and edit checks on the proof, no count of security findings in the public proof, the reviewer's `auditor_needed` blocks a merge, pinned merge call, `--admin` never. `security-auditor` reviewed the spec and this plan; each Phase pull request gets its own pass, since each changes who may commit or merge. FR-028 loosens `yolo` only: every named risk gets tests that it still asks, and the tests of `guarded` and `auto` keep their decisions. FR-029 only adds an ask; any value but `false` leaves it on. FR-030 only adds asks and FR-031 a deny. A reason never holds a value that can be a secret. |
| VI. Neutrality | Pass: no names of this repository in published files; this repository's ceiling and control paths stay in its unpublished `project-context.toml`. |
| VII. Git workflow | Amendment needed (Complexity Tracking): agents committing, pushing and opening pull requests without per-change approval (Phase 1) and merging (Phase 3). |
| VIII. Automated enforcement | Pass: `autonomy.py` is the enforcer and the three agents' hooks only call it, so enforcement does not depend on one agent; the approval rule moves from prose to the script; the one instruction-only part (agents without hooks never merge) is justified in research R9. |

Post-design re-check: unchanged; the amendments are listed below.

## Project Structure

### Documentation (this feature)

```text
specs/021-autonomy-modes/
├── plan.md
├── research.md
├── data-model.md
├── quickstart.md
├── contracts/
│   ├── cli.md
│   ├── hook-protocol.md
│   ├── project-context.md
│   └── review-proof.md
└── tasks.md             # generated on the Phase 1 branch
```

### Source Code (repository root)

```text
scripts/
├── autonomy.py                  # new: status, check; starts can-merge (Phase 3)
├── autonomy_merge.py            # new (Phase 3): record-review, can-merge, audit
├── autonomy_hooks.py            # new (Phase 2): hook entry
├── autonomy_shell_words.py      # new (Phase 2): one-pass shell splitter
├── autonomy_shell_variables.py  # new (Phase 2): variables that carry git text
├── autonomy_command_classes.py  # new (Phase 2): command classes (wrappers, gh, curl)
├── autonomy_git_classes.py      # new (Phase 2): git command classes
├── autonomy_tool_classes.py     # new (Phase 2): tool-call classes (shell, MCP, edits)
├── autonomy_controls.py         # new (Phase 2): local controls and control files
├── autonomy_call_notes.py       # new (FR-028): class names, named risks and what a reason says
├── autonomy_harmless_calls.py   # removed (FR-028): named risks replace the harmless kinds
├── autonomy_git_reading.py      # new (FR-028): Git commands that only read, and where they run
├── autonomy_push_classes.py     # new (FR-028): the push rules, moved from autonomy_git_classes
├── autonomy_github_classes.py   # new (FR-028): gh, gh api and HTTP rules, moved from
│                                #   autonomy_command_classes
├── autonomy_posting_calls.py    # new (FR-029): which calls post, and ask_before_posting
├── autonomy_hook_command.py     # new (Phase 2): shell guard and loader text
│                                #   (more hook modules by concept as needed)
├── test_autonomy.py             # new (Phase 1)
├── test_autonomy_hooks.py       # new (Phase 2)
├── test_autonomy_merge.py       # new (Phase 3)
├── agent_setup.py               # changed: generate and check the hook files
├── test_agent_setup.py          # changed
├── project_context.py           # changed: [autonomy] validation
├── test_project_context.py      # changed
├── fake_github.py               # changed: comments with author and edit times, merge with SHA
├── export_toolkit.py            # changed: writes the published .claude/settings.json (R11)
├── toolkit-export.toml          # changed: publishes the hook files
├── test_export_toolkit.py       # changed: fresh-export test
└── README.md                    # changed: the command
.claude/settings.json            # generated hook entries only; the repository-only Langfuse Stop hook stays
.codex/hooks.json                # new, generated
.github/hooks/autonomy.json      # new, generated
agent-definitions/code-reviewer.md  # changed: the Review counts line (Phase 3)
AGENTS.md                        # changed: approval rule points to autonomy.py
.agents/skills/start-work/SKILL.md, .agents/skills/open-pull-request/SKILL.md  # changed
.specify/memory/constitution.md  # changed: principle VII (Phase 1), VII and Merge Gates (Phase 3)
docs/autonomy-modes.md           # new
docs/rule-map.md                 # changed
project-context.toml             # changed: protection-weakened gains autonomy.py, hook and merge modules, imports, hook files;
                                 #   ask_before_posting = false (FR-029)
project-context.example.toml     # changed: commented [autonomy] block
```

**Structure Decision**: Flat `scripts/` with a test file beside each script, as in the rest of the
repository; generated hook files sit where each agent looks for them.

## Phases (input for `speckit-tasks`)

1. **The setting and `auto` (US1 and US2, P1)**: `[autonomy]` validation; reading `max_mode` from
   `origin/<default>`; the Git config source rules; `status` and `check`; the action table;
   `AGENTS.md`, `start-work`, `open-pull-request` and `docs/rule-map.md` point to the script;
   `docs/autonomy-modes.md`; the example block; the principle VII amendment through the
   constitution process. The Phase pull request gets a `security-auditor` pass. After this Phase
   `auto` works by instruction.
2. **Agent hooks (US3, P2)**: the loader and its fail-closed tests (missing ref, missing file,
   missing `python3`, input on standard input); command classification, with sibling worktrees of
   the same clone counted as the project; the local-control block with `realpath` (FR-014);
   weakening and unclassified asks; MCP defaults for GitHub and Git-capable servers; `guarded` in
   Codex and the Copilot cloud agent keeping the denies and dropping the asks; the three hook files, their
   catch-all matchers, timeouts and output mapping; `agent_setup.py sync` and `check` (owning only
   the hook entries of `.claude/settings.json`); publishing the hooks (R11); the two control lists
   and the import-closure test; the narrower `protection-weakened` paths; the verification tasks of
   research R1. `docs/autonomy-modes.md` lists the known limits: repository scripts that push or
   open pull requests from inside Python are not seen by the hooks, a clone without the
   default-branch ref denies every call, and `check` and the hooks use the default branch as last
   fetched, so a lowered ceiling applies after the next fetch. The limits also name indirect
   writes to the local controls by a script, including `agent_setup.py sync` run from an edited
   working copy. The Phase pull request gets a `security-auditor` pass.
3. **`yolo` (US4, P3)**: the `Review counts` line with `auditor_needed`; `record-review`, which
   posts nothing when a finding bears on security; `can-merge` from the fetched default branch with
   rules 1–8 and a local `git diff -M`; the exact pinned merge call in the hook; the merge record,
   `audit` and the after-tool hook; the principle VII and Merge Gates amendment; the
   scratch-repository runs in the quickstart. The Phase pull request gets a `security-auditor`
   pass.

**After Phase 3, in two typed issues, in this order.** Each has its own pull request and
`security-auditor` pass.

1. **Named risks (FR-028, SC-006)**, research R4 "Named risks":
   - First a commit that only moves code, because `autonomy_git_classes.py` and
     `autonomy_command_classes.py` are at the 800-line limit: the class names and call notes, the
     push rules and the GitHub rules each get a module of their own. Every existing test passes
     unchanged, except the one that lists the loaded modules.
   - Then the risks: the notes, the classes known and unclassified in place of harmless, the
     decision step that asks in `yolo` only about a noted risk, and the reasons that list every
     risk. Until the second issue adds the class post, a post through `gh api` or an MCP tool counts
     as a change on GitHub.
   - `autonomy_harmless_calls.py` and its tests go. The Git commands that only read and the
     `git config` option lists move to `autonomy_git_reading.py`, `renders_markdown` to
     `autonomy_github_classes.py` and `leads_to_a_control` to `autonomy_controls.py`. What served
     only the harmless kinds is deleted, such as the tracking of fixed values in
     `autonomy_control_writes.py`.
   - Tests first: each risk in `yolo` with the words of its reason; one call with two risks names
     both; each kind of call FR-028 lets run, in all three modes; a call that names a control and
     holds only readable commands does not ask; no reason holds a value, also with a token in a
     setting's key or a URL. The tests of `guarded` and `auto` keep the decisions they check today.
2. **Ask before posting (FR-029, SC-007)**, research R12: the class post, `ask_before_posting` in
   the `[autonomy]` check, its reader, the commented key in `project-context.example.toml`, and
   `false` for this repository. Tests first: each way to post in all three modes, with the setting
   absent, `true`, `false` and invalid (`0` too); a post next to another risk names both; deleting
   a comment through `gh api` stays a change on GitHub.

Both update `HOOK_MODULES`, the control lists, the `protection-weakened` paths,
`scripts/README.md` and `docs/autonomy-modes.md`: the decision table, a section on named risks in
place of the one on harmless calls, the posting setting, and the known limits that R4 and R12 name.

**Also after Phase 3, in a typed issue of its own, before or after the two above**: the control
files and the request for an audit (FR-018 rule 5, FR-019, FR-022), research R5 to R7, with its own
pull request and `security-auditor` pass.

- It changes `CONTROL_FILES` and `CONTROL_GLOBS`; rule 5 and the removal of proofs in
  `autonomy_merge.py`; their tests; `auditor_needed` in `agent-definitions/code-reviewer.md`; the
  re-review rule of the open-pull-request skill; and the section "Merging in `yolo`" of
  `docs/autonomy-modes.md`. The other issues then no longer add their new modules to
  `CONTROL_FILES`.
- Tests first: each kind of file FR-022 names fails rule 7, `AGENTS.md`, `CLAUDE.md` and
  `CODEOWNERS` also in a subfolder; a document in `docs/` that is not the toolkit's passes it;
  rule 5 reads `auditor_needed` from every proof; `record-review` keeps a proof that says `yes`;
  the test of the document list fails with an entry removed.

**Last, in a typed issue of its own**: the calls of FR-030 and the labels of FR-031 (SC-008),
research R13, with its own pull request and `security-auditor` pass. It adds no hook module.

- It changes the `gh` rules in `autonomy_github_classes.py`, the push rules in
  `autonomy_push_classes.py`, the folder that `autonomy_command_classes.py` passes to the `gh` rules,
  the class and note for the labels in `autonomy_call_notes.py` and their deny in
  `autonomy_hooks.py`. In `docs/autonomy-modes.md` it changes the decision table and the line below
  it that says issues have no hook, the named risks, the list of denies and dropped asks in `guarded`
  for Codex and the cloud agent, and the known limits. In `docs/rule-map.md` it changes the rows about
  the labels.
- Tests first: each call of FR-030, in every form R13 lists, in all three modes with the words of its
  reason, also with `ask_before_posting = false`. Next to each, a call that gets no new ask:
  `gh cache delete`, `gh pr close`, `gh pr close --delete-branch=false`, an issue in the project,
  also with `--repo` and an `origin` over HTTPS, SSH and an SSH alias, `git push` on a work branch, a
  push from `main` to a folder in a temporary one, a push to `origin`'s own address, and
  `gh issue develop --checkout` with a push after it.
- Tests of the labels: each way to add either one is denied in all three modes, in other letter case,
  together with a merge, and for Codex and the Copilot cloud agent in `guarded`; removing one and
  creating the label are not denied. No reason shows a login from a URL.

## Blast radius

Irreversible failure in reach: protection-weakened — a real repository's rulesets, required checks, approvals or board are weakened without notice, so changes merge unreviewed.

Irreversible failure in reach: leak-to-template — a published file names this repository, its maintainers or its issues, or carries a secret, and every new project copies it.
- Escalated: shared contract changes; needs a `critical-review` review of this plan before the branch starts.
- Files: `scripts/autonomy.py`, `scripts/test_autonomy.py`, `scripts/autonomy_controls.py`, `scripts/autonomy_git_classes.py`, `scripts/autonomy_control_writes.py`, `scripts/autonomy_program_writes.py`, `scripts/autonomy_git_writes.py`, `scripts/autonomy_command_classes.py`, `scripts/autonomy_tool_classes.py`, `scripts/autonomy_hooks.py`, `scripts/test_autonomy_hooks.py`, `scripts/agent_setup.py`, `scripts/test_agent_setup.py`, `scripts/project_context.py`, `scripts/test_project_context.py`, `scripts/fake_github.py`, `scripts/README.md`, `scripts/export_toolkit.py`, `scripts/toolkit-export.toml`, `scripts/test_export_toolkit.py`, `.claude/settings.json`, `agent-definitions/code-reviewer.md`, `./AGENTS.md`, `.agents/skills/start-work/SKILL.md`, `.agents/skills/open-pull-request/SKILL.md`, `.specify/memory/constitution.md`, `docs/rule-map.md`, `docs/autonomy-modes.md`, `./project-context.toml`, `./project-context.example.toml`, `scripts/agent_hook_files.py`, `scripts/autonomy_merge.py`, `scripts/test_autonomy_merge.py`, `scripts/autonomy_call_notes.py`, `scripts/autonomy_github_classes.py`, `scripts/autonomy_push_classes.py`, `scripts/autonomy_git_reading.py`, `scripts/autonomy_posting_calls.py`, `scripts/test_autonomy_github_risks.py`, `scripts/test_autonomy_named_risks.py`, `scripts/test_autonomy_repository_risks.py`
- Route: github-write · profile: critical-review
- Overlaps: #45 changes the same file `scripts/README.md`: fine in parallel, expect merge conflicts; #450 changes the same file `.agents/skills/open-pull-request/SKILL.md`: fine in parallel, expect merge conflicts
- Compared: 10 issues and 4 features in progress (8 name no files; skipped 0 from outside contributors)

<!-- blast-radius: route=github-write profile=critical-review compared=14 -->

## Complexity Tracking

| Reading | Why needed | Simpler alternative rejected because |
| --- | --- | --- |
| Principle VII says agents never commit, push or open pull requests on their own and the maintainer merges. `auto` and `yolo` change that. | The roadmap entry's purpose: the maintainer grants these rights by hand in most sessions. A committed `max_mode` becomes the standing approval (Phase 1), and a `can-merge` pass stands in for the maintainer's merge (Phase 3). Each is a MINOR amendment through the constitution process, in its Phase's pull request. | Keeping the grant as a per-session prompt (`/autopilot`) leaves the rule unchecked and retyped every session. |
| Agents without enforced hooks never merge: an instruction, not a check (principle VIII). | The script cannot tell which agent called it, and any marker a hook sets an agent can set too (research R9). | Detecting the agent from environment variables: forgeable, so it would be a check that proves nothing. |
