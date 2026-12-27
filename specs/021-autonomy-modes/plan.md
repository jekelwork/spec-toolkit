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
report, a pinned merge command and an audit comment. Details: [research.md](research.md).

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
| III. Traceable work | Pass: Phases come from `tasks.md` on the Phase 1 branch (#322). FR-028 corrects hook code of Phase 2, which has merged, so it uses a typed `FIX:` issue and no new Phase. |
| IV. Test-first | Pass: every rule, source check and hook decision gets a failing test first; guard tests for the control list and for "never widen on bad input" are shown failing with the rule removed. |
| V. Security | Pass: fail closed (the loader denies on any failure), default-branch code only, no secrets, author and edit checks on the proof, no count of security findings in the public proof, the reviewer's `auditor_needed` blocks a merge, pinned merge call, `--admin` never. `security-auditor` reviewed the spec and this plan; each Phase pull request gets its own pass, since each changes who may commit or merge. FR-028 loosens `yolo` only, for five listed kinds, and each gets tests for the similar calls that must still ask. |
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
├── autonomy_harmless_calls.py   # new (after Phase 2): the five harmless kinds (FR-028)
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
project-context.toml             # changed: protection-weakened gains autonomy.py, hook and merge modules, imports, hook files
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

**After Phase 2, in its own typed issue (FR-028, SC-006)**: the class for the five harmless kinds of
research R4, which asks in `guarded` and `auto` and gives no decision in `yolo`. The list of reading
Git commands and the marks of code that starts a program go in a new hook module,
`scripts/autonomy_harmless_calls.py`, because both classifier modules are close to the 800-line
limit. It stands before `autonomy_git_classes` in `HOOK_MODULES` and imports no classifier module;
the control lists and the `protection-weakened` paths name it too. Tests first: each kind in all
three modes, and next to each kind every call that R4 says still asks or is denied.
`docs/autonomy-modes.md` gets the new table row, the changed row for calls the hook cannot tell are
safe, the changed description of `yolo` and the two limits named in R4. The pull request gets a
`security-auditor` pass.

## Blast radius

Irreversible failure in reach: protection-weakened — a real repository's rulesets, required checks, approvals or board are weakened without notice, so changes merge unreviewed.

Irreversible failure in reach: leak-to-template — a published file names this repository, its maintainers or its issues, or carries a secret, and every new project copies it.
- Escalated: shared contract changes; needs a `critical-review` review of this plan before the branch starts.
- Files: `scripts/autonomy.py`, `scripts/test_autonomy.py`, `scripts/autonomy_controls.py`, `scripts/autonomy_git_classes.py`, `scripts/autonomy_control_writes.py`, `scripts/autonomy_program_writes.py`, `scripts/autonomy_command_classes.py`, `scripts/autonomy_hooks.py`, `scripts/test_autonomy_hooks.py`, `scripts/agent_setup.py`, `scripts/test_agent_setup.py`, `scripts/project_context.py`, `scripts/test_project_context.py`, `scripts/fake_github.py`, `scripts/README.md`, `scripts/export_toolkit.py`, `scripts/toolkit-export.toml`, `scripts/test_export_toolkit.py`, `.claude/settings.json`, `agent-definitions/code-reviewer.md`, `./AGENTS.md`, `.agents/skills/start-work/SKILL.md`, `.agents/skills/open-pull-request/SKILL.md`, `.specify/memory/constitution.md`, `docs/rule-map.md`, `docs/autonomy-modes.md`, `./project-context.toml`, `./project-context.example.toml`, `scripts/agent_hook_files.py`
- Route: github-write · profile: critical-review
- Overlaps: #45 changes the same file `scripts/README.md`: fine in parallel, expect merge conflicts; #221 changes the same file `scripts/README.md`: fine in parallel, expect merge conflicts; specs/022-one-command-module-for-gh-and-git changes the same file `scripts/autonomy.py`: fine in parallel, expect merge conflicts; specs/023-discoverable-code-checks-and-refactor changes the same file `scripts/agent_setup.py`: fine in parallel, expect merge conflicts
- Compared: 11 issues and 6 features in progress (8 name no files; skipped 0 from outside contributors)

<!-- blast-radius: route=github-write profile=critical-review compared=17 -->

## Complexity Tracking

| Reading | Why needed | Simpler alternative rejected because |
| --- | --- | --- |
| Principle VII says agents never commit, push or open pull requests on their own and the maintainer merges. `auto` and `yolo` change that. | The roadmap entry's purpose: the maintainer grants these rights by hand in most sessions. A committed `max_mode` becomes the standing approval (Phase 1), and a `can-merge` pass stands in for the maintainer's merge (Phase 3). Each is a MINOR amendment through the constitution process, in its Phase's pull request. | Keeping the grant as a per-session prompt (`/autopilot`) leaves the rule unchecked and retyped every session. |
| Agents without enforced hooks never merge: an instruction, not a check (principle VIII). | The script cannot tell which agent called it, and any marker a hook sets an agent can set too (research R9). | Detecting the agent from environment variables: forgeable, so it would be a check that proves nothing. |
