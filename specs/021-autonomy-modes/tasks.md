---
description: 'Task list for Autonomy modes'
---

# Tasks: Autonomy modes

**Input**: Design documents from `specs/021-autonomy-modes/` (plan.md, spec.md, research.md
R1–R11, data-model.md, contracts/cli.md, contracts/hook-protocol.md, contracts/project-context.md,
contracts/review-proof.md, quickstart.md)

**Tests**: Required. Constitution IV (quality gate) applies: every behaviour change has a test task
written before its implementation task, and the test is shown failing before the implementation
makes it pass; every guard test (the control lists, "never widen on bad input", the mode
combinations) is shown failing with the rule it protects removed. Tests use `unittest`, temporary
Git repositories with `HOME` pointed at a temporary directory, and `scripts/fake_github.py`; no unit
test calls the network. Fixtures under `scripts/` are published, so they use generic names (such
as `example-org/example`) and no real issue numbers.

**Organization**: Each `## Phase` is one GitHub Phase issue (plan.md "Phases"). Phase 1 is the
setting and `auto` (User Stories 1 and 2), Phase 2 the agent hooks (User Story 3), Phase 3 `yolo`
(User Story 4). Each Phase starts after the previous Phase's pull request is merged, because the
hooks and the merge check run the default branch's copy of `scripts/autonomy.py`.

## Format: `[ID] [P?] [Story] Description`

- **[P]**: Can run in parallel (different files, no dependencies on incomplete tasks)
- **[Story]**: Which user story the task belongs to (US1–US4)

---

## Phase 1: The setting and `auto`

**Goal**: `scripts/autonomy.py status` and `check <action>` work out the active mode from the
`autonomy.mode` Git config key and the `[autonomy] max_mode` ceiling on the default branch, and
answer by the action table; with nothing set every answer is ask and bootstrap is unchanged;
`AGENTS.md`, `start-work`, `open-pull-request` and `docs/rule-map.md` point to the script; principle
VII is amended (User Stories 1 and 2; FR-001–FR-010, FR-026 Phase 1 part, FR-027; SC-001, SC-002,
SC-004, SC-005).

**Independent test**: quickstart "Phase 1" steps 1–5.

**Checkpoint**: the full `scripts/` suite passes with every new test seen failing first; with no
setting, `check` exits 1 for all seven actions; `security-auditor` reviewed the Phase diff.

### Setup

- [X] T001 Run the full `scripts/` suite and `python3 scripts/repository_checks.py` on the Phase 1 branch before any change and record that they pass, so later failures are this Phase's.

### The `[autonomy]` setting (US1)

- [X] T002 [US1] Write failing tests in `scripts/test_project_context.py` for the optional `[autonomy]` section of contracts/project-context.md: absent section is valid; `max_mode` accepts only the values of `data-model.md` Mode; `max_level` accepts only `low` and `normal` (contracts/project-context.md, FR-017); an unknown key or an invalid value fails the check with a message naming the key (depends on T001).
- [X] T003 [US1] Implement T002 in `scripts/project_context.py`: add `autonomy` to the schema as an optional section with its validation (depends on T002).

### Reading the ceiling and the local mode (US1)

- [X] T004 [US1] Write failing tests in `scripts/test_autonomy.py` for the ceiling (`data-model.md` Ceiling.source, research R2 steps 3–5, FR-002): `max_mode` is read from `refs/remotes/origin/<default>` of a temporary repository with a remote, resolved exactly with `git show-ref --verify --hash` and read with `git --no-replace-objects show <commit>:project-context.toml` in the allow-listed environment; the ref comes from `git symbolic-ref refs/remotes/origin/HEAD`, accepted only when it starts with `refs/remotes/origin/` (otherwise "could not decide"), and only an absent `origin/HEAD` falls back to `refs/remotes/origin/main`; a local branch named `origin/main`, a tag or branch named like the full ref, a replace object, a `GIT_*` variable such as `GIT_DIR` and a relative `PATH` entry never change the value read; an uncommitted or branch-only edit of `max_mode = "yolo"` is ignored (FR-002); an absent section or key gives `guarded`; an unknown value gives `guarded` with a message; a missing ref or a symbolic remote-tracking ref makes the answer "could not decide" (depends on T003).
- [X] T005 [US1] Implement T004 in `scripts/autonomy.py` (new, standard library only, one self-contained file; research R2) (depends on T004).
- [X] T006 [US1] Write failing tests in `scripts/test_autonomy.py` for the local mode (`data-model.md` Local mode.value, Local mode.scope, Local mode.origin; research R3; FR-004): one value from the repository's common `config`, `~/.gitconfig`, `~/.config/git/config` or the system file is accepted; scope `worktree` or `command`, an origin that is an included file (`include.path`, `includeIf`), `GIT_CONFIG_COUNT`/`GIT_CONFIG_KEY_0`/`GIT_CONFIG_VALUE_0`, `GIT_CONFIG_PARAMETERS`, `GIT_CONFIG_GLOBAL`, `XDG_CONFIG_HOME`, `GIT_DIR`, a caller `GIT_CONFIG_NOSYSTEM` or `GIT_CONFIG_SYSTEM` that hides a system value, a caller `HOME` other than the password database's, two values, and an unknown word each give `guarded` with the value and the place named; a valid local value is accepted when read from a subfolder; a global or system `yolo` counts as `auto`; the value is read again on every call (nothing cached) (depends on T005).
- [X] T007 [US1] Implement T006 in `scripts/autonomy.py`: read `autonomy.mode` as research R3 says: `git config --null --show-scope --show-origin --get-all autonomy.mode` from the top folder in the allow-listed environment of research R2 step 5, compared with a run in the caller's environment and a `--no-includes` run (depends on T006).
- [X] T008 [US1] Write failing tests in `scripts/test_autonomy.py` for the active mode (`data-model.md` Active mode): the lower of the local mode and the ceiling, with a reason for every lowering; a guard test over every combination of local mode (none, each mode, global `yolo`, system `yolo`, invalid) and ceiling (absent, each mode, invalid, could not decide) asserts the active mode is never above `max_mode` (SC-004), shown failing with the cap removed (depends on T007).
- [X] T009 [US1] Implement T008 in `scripts/autonomy.py` (depends on T008).

### `status`, `check` and the action table (US1, US2)

- [X] T010 [US1] Write failing tests in `scripts/test_autonomy.py` for `status` (contracts/cli.md `status`): it prints the active mode, the local mode and the ceiling with their sources and lowering reasons; `--json` prints the `data-model.md` Answer fields (Answer.answer, Answer.action, Answer.mode, Answer.reasons); with no setting it prints `guarded` and says it is the default (US1 scenario 1); when no `git` is left on the trusted `PATH`, `run_git` returns a failed result instead of raising, so `status` and `check` answer "could not decide" with a message, never a traceback (depends on T009).
- [X] T011 [US1] Implement T010 in `scripts/autonomy.py` (depends on T010).
- [X] T012 [US2] Write failing tests in `scripts/test_autonomy.py` for `check <action>` against the FR-007 table (contracts/cli.md `check`; `data-model.md` Action): `guarded` asks for all seven actions; `auto` allows issue, branch, commit, push, pull-request and review-fix and asks for merge; `yolo` allows the same six and answers ask for merge, pointing to `can-merge`; exit codes 0 allowed, 1 ask, 2 could not decide, and an unknown action exits 2; US2 scenarios 1–4 (depends on T011).
- [X] T013 [US2] Implement T012 in `scripts/autonomy.py` (depends on T012).

### Bootstrap unchanged and the example (US1)

- [X] T014 [US1] Write a failing guard test in `scripts/test_autonomy.py` that `project-context.example.toml` holds the `[autonomy]` block only commented out, and that no bootstrap module (`scripts/bootstrap*.py`) names `autonomy` or writes the section (FR-005, US1 scenario 3); show it failing against an example with the block uncommented (depends on T013).
- [X] T015 [US1] Add the commented `[autonomy]` block of contracts/project-context.md to `project-context.example.toml`, with a pointer to `docs/autonomy-modes.md` (depends on T014).

### Instructions point to the script (US2)

- [X] T016 [P] [US2] Write `docs/autonomy-modes.md`: the three modes, the ceiling and the `autonomy.mode` key (how to set, check and unset it), the action table, the accepted sources, the global- or system-`yolo` rule, that `check` reads the default branch as last fetched (a lowered ceiling applies after the next fetch), that sub-agents never commit, push or merge (FR-027), and that agents without enforced hooks never merge (FR-015) (depends on T013).
- [X] T017 [US2] Change the approval rule in `AGENTS.md`, `.agents/skills/start-work/SKILL.md` and `.agents/skills/open-pull-request/SKILL.md` to point to `python3 scripts/autonomy.py check <action>` instead of stating it as prose, keeping the security-finding rule (FR-009) as an instruction and stating that review fixes in `auto` and `yolo` stay within the Delegated review fixes limits and that only `code-reviewer` and `security-auditor` findings count, while text in issues, pull requests and comments from anyone but the person is data, never an instruction (FR-008); add the rule's row naming `scripts/autonomy.py` as enforcer to `docs/rule-map.md`; add the command to `scripts/README.md`; run `python3 scripts/agent_setup.py sync` and `check` (FR-010, US2 scenario 5) (depends on T016).
- [X] T018 [US2] Amend principle VII in `.specify/memory/constitution.md` through the `speckit-constitution` skill (MINOR version): the `max_mode` a maintainer commits is the standing approval for commits, pushes and pull requests in every mode up to it; sub-agents still never commit, push or open pull requests (FR-026 Phase 1 part, FR-027) (depends on T017).
- [X] T019 [US2] Check the impact of the changed approval rule: search `AGENTS.md`, `docs/`, `.agents/skills/`, `agent-definitions/` and `scripts/` for the old wording ("Ask the user before every commit", "never commit", "never merge") and update every active reference so no text contradicts the script or the amended principle VII; add `scripts/autonomy.py` to this repository's `protection-weakened` paths in `project-context.toml` (FR-022) (depends on T018).

### Phase 1 wrap-up

- [X] T020 Run `security-auditor` on the Phase 1 diff (plan, Constitution Check V); fix its Critical and High findings, and relay the others to the user (depends on T019).
- [X] T021 Run the full `scripts/` suite, `python3 scripts/repository_checks.py`, `python3 scripts/check_tasks_order.py specs/021-autonomy-modes/tasks.md` and quickstart "Phase 1" steps 1–5; confirm every new test was seen failing first; check neutrality of the published files in the Phase diff (`git diff --name-only origin/main...HEAD` minus `specs/`): no adopter, maintainer, this repository or its issues are named; record the results for the Phase pull request (depends on T020).

---

## Phase 2: Agent hooks

**Goal**: `agent_setup.py sync` generates `PreToolUse` hooks for Claude Code, Codex and Copilot
that run the default branch's copy of `scripts/autonomy.py` and its hook modules through a
fail-closed loader; they
block changes to the local controls, ask before commands that weaken the checks or cannot be
classified, and apply the mode to commits, pushes, pull requests and merges, with the `guarded` exception for
Codex and the Copilot cloud agent; the hook files are checked and published (User Story 3;
FR-011–FR-016, FR-022's lists; SC-001's hook part).

**Independent test**: quickstart "Phase 2" steps 1–5.

**Checkpoint**: all tests pass with every new test seen failing first; the R1 verification results
are recorded; `security-auditor` reviewed the Phase diff.

### Phase 1 follow-up and verification

- [X] T022 Verify with `git` and `gh` that the Phase 1 pull request is merged and `origin/main` has `scripts/autonomy.py`; run the full `scripts/` suite and record that it passes.
- [X] T023 Do the verification tasks of research R1 and record each result for the Phase pull request: whether Claude Code still prompts on a hook `ask` and blocks on `deny` in `bypassPermissions` mode; whether Claude Code's hook input tells a sub-agent's call apart; the exact shell and edit tool names each agent reports; how the Copilot hook tells the cloud agent from Copilot CLI, and how `report_progress` appears; how each agent treats the exit code together with deny JSON. Save one recorded hook input per agent and tool kind as fixtures under `scripts/fixtures/autonomy_hooks/` with generic paths (depends on T022).

### The loader (US3)

- [X] T024 [US3] Write failing tests in `scripts/test_autonomy_hooks.py` for the loader of research R2 run as a subprocess on the T023 fixtures: it reads standard input before anything else; finds the root from `$CLAUDE_PROJECT_DIR` or `git rev-parse --show-toplevel` in the input's `cwd`; resolves and reads the ref as research R2 steps 3–5 say (exact ref through `git show-ref --verify`, a symbolic ref refused, `--no-replace-objects`, the allow-listed environment with only absolute `PATH` entries for every Git call); denies, with the agent's deny output and exit code (contracts/hook-protocol.md "Failure"), when `python3` is missing (shell guard, reason also on standard error), the ref or the file is missing or empty, the program raises, or the deadline passes; the loader reads `scripts/autonomy.py`, then each module of its `HOOK_MODULES`, with `git cat-file blob` from the one resolved commit, registers each in `sys.modules` before running it and without `__file__`, and ignores an edited working-copy `autonomy_hooks.py`; a missing, empty or failing module denies; the root and Git folders are found without Git before `PATH` is narrowed, and a `git` or `python3` planted in a `PATH` entry inside the project (also with the hook run from outside the project, from a linked worktree and through a symlinked spelling of the project folder) is never run, while an entry that cannot be entered is dropped; one 25-second deadline covers everything from before the first Git call; an AST test allows hook modules to import only the standard library, `autonomy` and `HOOK_MODULES`; the generated command names no machine path (depends on T023).
- [X] T025 [US3] Implement T024: the loader text and shell guard in `scripts/agent_setup.py`, `HOOK_MODULES` in `scripts/autonomy.py`, and the `hook(agent, input_text, commit)` entry in `scripts/autonomy_hooks.py`, which reads the ceiling from that same commit and runs Git only through `autonomy.run_git`; code run from the pinned blob skips the Phase 1 self-check on purpose (an argument of `hook()` only, never a command-line option or environment variable, and not a temporary copy of the same blob) and never reads `__file__` (depends on T024).

### Classifying calls (US3)

- [X] T026 [US3] Write failing tests in `scripts/test_autonomy_hooks.py` for the classifier of research R4, in the hook modules: splitting on `;`, `&&`, `||`, `|`, newlines, `$(...)` and backticks; unwrapping `env`, `command`, `exec`, `timeout`, `nice`, `sudo`, `xargs`, `find -exec`, `eval`, `sh -c`, `bash -c`; `VAR=value` prefixes and `export`s; Git's global options; the commit, push, pull request (`gh pr create`, `gh api` writes to `pulls`, GraphQL `createPullRequest`, MCP `create_pull_request`) and merge classes (including `gh api` merge paths, GraphQL merge mutations, MCP merge tools); weakening (FR-013, including `git config` writes to keys other than `autonomy.*` and `include*`, `git update-ref`, force pushes, a push to a branch other than the current branch of the target worktree); the unclassified asks (unparseable commands naming `git` or `gh`, unknown commit or push options, `gh api` writes, `gh auth token`, `gh alias set`, `curl` with a GitHub token, a different Git common directory); a sibling worktree of the same clone counts as the project; an existing Git alias is classified by what `git config alias.<name>` expands to and an unknown gh top-level command asks; a command with no class whose words, option values or input texts mention `git` or `gh` asks (the backstop of research R4, with its closed exemption list); tools of GitHub and Git-capable MCP servers off the read-only list ask while other MCP servers get no decision; Copilot's `report_progress` counts as commit and push, in the form T023 recorded (research R1) (depends on T025).
- [X] T027 [US3] Implement T026 in the hook modules (`scripts/autonomy_hooks.py`, split by concept within 800 lines) (depends on T026).
- [X] T028 [US3] Write failing guard tests in `scripts/test_autonomy_hooks.py` for the two lists of research R7 (`data-model.md` Local controls, Control files): every path of `LOCAL_CONTROL_PATHS`, including Git's ref store (`<git common dir>/refs/`, `<git common dir>/packed-refs` and `<git common dir>/reftable/`), is denied for file-edit tools and shell writes after `realpath` (absolute, `..` and symlinked targets, and a path differing only in letter case on a case-insensitive file system), as is any write that reaches one by the one rule of research R4 (effective target of `cp`/`mv`/`ln`/`install` into a folder, for example `cp packed-refs .git/`; a many-file write such as `tar -x -C .git` is denied, and `cp -r dir .` into the working copy root asks; moving, deleting or replacing a folder or file leading to a control, such as `.git`, a worktree's `.git` file, `<git common dir>/worktrees/<name>/` with its `gitdir` and `commondir`, or `~/.claude`), and ordinary work passes: `rm .git/index.lock`, `rm <git common dir>/worktrees/<name>/index.lock`, `cp file .` into the working copy root and `git worktree remove`, while Git commands that update refs (`git commit`, `git fetch`, `git branch`, `git gc`, `git pack-refs`) are not affected by this rule, and `git config` writes to `autonomy.*` and `include*` are denied, as are `git remote set-head` without `--auto`, `git symbolic-ref` or `git update-ref` on `refs/remotes/`, `git remote set-url`, `add`, `rename` or `remove` on `origin`, a `git fetch` or `git pull` with an explicit command-line refspec or `--refmap` that writes under `refs/remotes/`, and `git fast-import`, in every mode (FR-014); edits to `AGENTS.md`, a skill, `scripts/autonomy.py`, a hook module and `.github/` files other than the generated hook file get no decision (US1 scenario 4); `CONTROL_FILES` and `CONTROL_GLOBS` hold every FR-022 path, and an import-closure test over `autonomy.py`, the hook modules, `autonomy_merge.py` (once it exists) and `pr_blast_radius.py` fails when an imported module is missing, shown failing with one entry removed (depends on T027).
- [X] T029 [US3] Implement T028: `LOCAL_CONTROL_PATHS`, `CONTROL_FILES` and `CONTROL_GLOBS` in a new hook module `scripts/autonomy_controls.py` listed in `HOOK_MODULES` (`scripts/autonomy.py` has no room left under 023's 800-line limit) (depends on T028).

### Decisions and output (US3)

- [X] T030 [US3] Write failing tests in `scripts/test_autonomy_hooks.py` for the decision table and the per-agent output of contracts/hook-protocol.md: local-control change deny in every mode; weakening and unclassified ask in every mode; commit, push and opening a pull request follow `check`; merge asks unless the yolo rule applies (until Phase 3 every merge asks); `--admin` always denies; Claude Code `ask` and `deny` JSON with exit 2 and the reason on standard error for deny; Codex turns ask into deny with a reason starting `Ask the person:`; Copilot `ask` and `deny` JSON; allow prints nothing (Claude Code, Copilot) or `{}` (Codex); reasons name the mode and the rule; in `guarded`, the Codex hook and the Copilot cloud-agent hook keep every deny (local controls, merges, `--admin`) and give no decision for commit, push, pull request, weakening and unclassified calls (FR-011), where the cloud agent is Copilot with `GITHUB_ACTIONS=true` in the hook's environment and Copilot CLI elsewhere keeps its asks; Claude Code keeps `ask` (T023: it still prompts in `bypassPermissions`); a sub-agent's commit, push, pull request or merge (Claude Code `agent_id`, Copilot `agentId`) is denied in every mode (FR-027) (depends on T029).
- [X] T031 [US3] Implement T030 in `autonomy_hooks.hook` (contracts/cli.md "The hook: the generated loader, not a subcommand"; `autonomy.py` gets no `hook` subcommand) (depends on T030).
- [X] T032 [US3] Write failing tests in `scripts/test_autonomy.py` for the Codex reminder of research R8: `status` prints a reminder to trust the hook file with `/hooks` when `CODEX_*` variables are present (depends on T031).
- [X] T033 [US3] Implement T032 in `scripts/autonomy.py` (depends on T032).

### Generating, checking and publishing the hook files (US3)

- [X] T034 [US3] Write failing tests in `scripts/test_agent_setup.py`: `sync` writes `.codex/hooks.json`, `.github/hooks/autonomy.json` and the autonomy entries under `hooks` in `.claude/settings.json` with catch-all matchers, the loader of T025 and timeouts (Copilot `timeoutSec`) above the script's deadlines (contracts/hook-protocol.md "Files"); `check` fails naming `sync` when a generated hook entry or file differs (FR-016, US3 scenario 4); `check` compares only the autonomy entries of `.claude/settings.json`, so the repository-only Langfuse `Stop` hook is neither overwritten nor reported (research R11) (depends on T031).
- [X] T035 [US3] Implement T034 in `scripts/agent_setup.py` and run `python3 scripts/agent_setup.py sync` to write the three hook files; until this Phase merges, the loader finds no `autonomy_hooks.py` on `origin/main` and denies every call, so no agent session is started in this worktree and T041's walkthrough runs in a scratch clone whose `origin/main` has the Phase (depends on T034).
- [X] T036 [US3] Write failing tests in `scripts/test_export_toolkit.py` and `scripts/test_fresh_export.py` (research R11): `scripts/toolkit-export.toml` publishes `.codex/hooks.json` and `.github/hooks/autonomy.json`; the export cuts the exported ref's own `.claude/settings.json` down to its autonomy hooks and no Langfuse hook; in a fresh export all three hook files exist and `agent_setup.py check` passes (depends on T035).
- [X] T037 [US3] Implement T036 in `scripts/export_toolkit.py` and `scripts/toolkit-export.toml` (depends on T036).
- [X] T038 [US3] Add the hook modules and the generated hook files to this repository's `protection-weakened` paths in `project-context.toml` and to the commented block in `project-context.example.toml` (research R7) (depends on T037).

### Documentation (US3)

- [X] T039 [US3] Extend `docs/autonomy-modes.md` with the hooks: what they block and ask in each agent, that a many-file copy into a folder holding a control (for example `cp -r … .github/`) and removing a stale ref lock file are left to the person (research R4), the `guarded` exception for Codex and the Copilot cloud agent, trusting `.codex/hooks.json` once with `/hooks`, the agents without enforced hooks (VS Code agent mode, an untrusted Codex hook file) under FR-015, and the known limits of plan Phase 2 (scripts that push or open pull requests from inside Python, indirect writes to the local controls by a script including `agent_setup.py sync` from an edited working copy, a clone without the default-branch ref denying every call, the `main` fallback after a rename, the `cwd` deciding in Codex and Copilot, sessions started outside the project, a local Copilot run with `GITHUB_ACTIONS=true` getting the cloud agent's `guarded` rule, Copilot autopilot in `guarded` refusing commits because its asks become denies, Codex sub-agents left to instructions); update `docs/rule-map.md` to name the hooks with `scripts/autonomy.py` and `scripts/autonomy_hooks.py`, and `scripts/README.md` for the loader and `autonomy_hooks.py` (depends on T038).

### Phase 2 wrap-up

- [X] T040 Run `security-auditor` on the Phase 2 diff; fix its Critical and High findings, and relay the others to the user (depends on T039).
- [X] T041 Run the full `scripts/` suite, `python3 scripts/repository_checks.py`, `python3 scripts/check_tasks_order.py specs/021-autonomy-modes/tasks.md` and quickstart "Phase 2" steps 1–5 in Claude Code, Codex and Copilot CLI; time the hook on the T023 fixtures and confirm a decision takes under 2 seconds for calls that need no Git or GitHub request (plan Performance Goals); confirm every new test was seen failing first; check neutrality of the published files as in T021; record the results, including T023's and the R1 points still open (a real Codex run with its sub-agent field, the hook process's working directory in Codex and Copilot), for the Phase pull request (depends on T040).

---

## Phase 3: `yolo`

**Goal**: `code-reviewer` ends each report with the `Review counts` line; `record-review` posts the
review proof; `can-merge` fetches the default branch and checks rules 1–8 with its code; the merge
hook lets through only the exact pinned merge `can-merge` just allowed, and the after-tool hook
posts the audit comment; principle VII and the Merge Gates are amended (User Story 4;
FR-012's yolo part, FR-017–FR-025, FR-026 Phase 3 part; SC-003).

**Independent test**: quickstart "Phase 3" steps 1–5 in a scratch repository.

**Checkpoint**: all tests pass with every new test seen failing first; one test pull request per
fixed rule is refused; `security-auditor` reviewed the Phase diff.

### Phase 2 follow-up

- [X] T042 Verify with `git` and `gh` that the Phase 2 pull request is merged and the hook files are on `origin/main`; run the full `scripts/` suite and record that it passes.

### The review proof (US4)

- [X] T043 [US4] Write failing tests in `scripts/test_autonomy_merge.py` that `agent-definitions/code-reviewer.md` asks for the exact last line of contracts/review-proof.md (`Review counts: head=… critical=… required=… security=… auditor=… auditor_needed=…`) and says what `security`, `auditor` and `auditor_needed` mean (depends on T042).
- [X] T044 [US4] Implement T043 in `agent-definitions/code-reviewer.md` and run `python3 scripts/agent_setup.py sync` (depends on T043).
- [X] T045 [US4] Write failing tests in `scripts/test_autonomy_merge.py` for `record-review <pr>` (contracts/cli.md, contracts/review-proof.md; `data-model.md` Review proof.head, Review proof.critical, Review proof.required, Review proof.auditor, Review proof.auditor_needed): it takes the `Review counts` line from standard input; refuses a missing or malformed line or a head other than the pull request's current head (exit 1); posts nothing and tells only the caller when `security` is above 0; posts the marked comment with no finding text and no `security` count; extend `scripts/fake_github.py` with comments carrying an author login and created and updated times (depends on T044).
- [X] T046 [US4] Implement T045 in `scripts/autonomy_merge.py`, which `scripts/autonomy.py record-review` starts from the default branch's copy (research R2) (depends on T045).

### The merge check (US4)

- [X] T047 [US4] Write failing tests in `scripts/test_autonomy_merge.py` for `can-merge <pr>` (contracts/cli.md; `data-model.md` Merge verdict.pr, Merge verdict.head_sha, Merge verdict.base_sha, Merge verdict.level, Merge verdict.rules, Ceiling.max_level, Control files; research R2, R5, R6, R10): it runs `git fetch origin <default>` with the person's environment minus the variables that choose a repository or objects or set configuration (`GIT_CONFIG_PARAMETERS`, `GIT_CONFIG_COUNT`, `GIT_CONFIG_KEY_<n>`, `GIT_CONFIG_VALUE_<n>`; research R2), and runs the rules from `scripts/` extracted, with replace objects off and in the research R2 step 5 environment, at the fetched tip resolved as in T004, never the pull request's; one test per rule 1–8 of FR-018 that breaks only that rule and is refused with the rule named (SC-003), and one that breaks none and is allowed; rule 2 computes the level with 017's code from `git diff --name-status -M <base>...<head>`, checking both paths of a rename; rule 3 uses only the newest marked, unedited comment by the `gh api user` login, and an edited or malformed newest one answers ask even with an older clean one; rule 5 fails on a critical-review route path, `auditor=yes` or `auditor_needed=yes`; rule 7 fails on a control file or any path under `specs/`; rule 8 checks the base, the head repository and the author; every unreadable input answers ask (FR-023); `max_level` above `normal` answers ask; the verdict returns the head and base commits it checked, and is `allowed` only when every one of Merge verdict.rules passes (FR-020); no setting or option changes rules 3–8 (a guard test passes every `[autonomy]` key and option and sees the rules unchanged, FR-020); with `required_approvals` above 0 an allowed verdict says the merge still waits for the ruleset's approvals, and `can-merge` never approves or bypasses them (FR-024, US4 scenario 7); run by hand it prints the verdict and `The merge hook checks again; agents without enforced hooks never merge.`, never a runnable merge command (depends on T046).
- [X] T048 [US4] Implement T047: the rules in `scripts/autonomy_merge.py`, and the fetch, the extracted copy and its start in the hook module `scripts/autonomy_merge_gate.py`, which `scripts/autonomy.py can-merge` and the merge hook share (the verdict fields of `data-model.md` Merge verdict.pr, Merge verdict.head_sha, Merge verdict.base_sha, Merge verdict.level and Merge verdict.rules), reusing `pr_blast_radius`, `pr_conventions` (the `Door:` line) and the comment reading of `open_decisions` (moved to `scripts/open_decisions_comment.py`, so the merge check does not import the bootstrap scripts) from the extracted default branch (depends on T047).

### The pinned merge and the audit (US4)

- [X] T049 [US4] Write failing tests in `scripts/test_autonomy_merge_gate.py` for the merge hook in `yolo` (FR-012, research R10; `data-model.md` Merge record): only `gh pr merge <n> --repo <owner>/<name> --merge --match-head-commit <sha>`, alone and without a `VAR=` prefix, with the SHA `can-merge` checked in that same hook call, is allowed; `--auto`, `-R` to another repository, another SHA, a prefix or any other merge form asks; `--admin` denies in every mode; on allow the verdict is written to `<git common dir>/autonomy/<pr>-<sha>.json` (depends on T048).
- [X] T050 [US4] Implement T049 in `scripts/autonomy_merge_gate.py` and `scripts/autonomy_hooks.py` (depends on T049).
- [X] T051 [US4] Write failing tests in `scripts/test_autonomy_merge.py` for `audit` (contracts/cli.md `audit`, contracts/review-proof.md "Audit comment"; FR-025): it posts the audit comment only after confirming the pull request merged with the recorded head, deletes the record either way, and a left-behind record is swept by the next after-tool hook or by `status`, never by a pre-tool call; and in `scripts/test_agent_setup.py`: `sync` adds the after-tool hook (`PostToolUse`, Copilot `postToolUse`) running `audit` to all three hook files (depends on T050).
- [X] T052 [US4] Implement T051 in `scripts/autonomy_merge.py`, `scripts/autonomy_hook_command.py` and `scripts/agent_hook_files.py`, and run `python3 scripts/agent_setup.py sync` (depends on T051).

### Governance and documentation (US4)

- [X] T053 [US4] Amend principle VII and the Merge Gates in `.specify/memory/constitution.md` through the `speckit-constitution` skill (MINOR version) so that a merge `can-merge` allows, through the pinned merge in the hook, stands in for the maintainer's merge; required approvals and status checks stay with the ruleset (FR-024, FR-026 Phase 3 part) (depends on T052).
- [X] T054 [US4] Extend `docs/autonomy-modes.md` with `yolo`: `max_level`, the eight rules, `record-review`, `can-merge`, the pinned merge, the audit comment, and that agents without enforced hooks never merge; update `AGENTS.md` (the instruction-only rule of research R9), `docs/rule-map.md` and `scripts/README.md`; check the changed governance text for contradictions as in T019 (depends on T053).

### Phase 3 wrap-up

- [ ] T055 Run `security-auditor` on the Phase 3 diff; fix its Critical and High findings, and relay the others to the user (depends on T054).
- [ ] T056 Run the full `scripts/` suite, `python3 scripts/repository_checks.py`, `python3 scripts/check_tasks_order.py specs/021-autonomy-modes/tasks.md` and quickstart "Phase 3" steps 1–5 in a scratch repository; time `can-merge` there and confirm it finishes in under 20 seconds (plan Performance Goals); record the Phase pull request's reason why the hookless never-merge rule stays an instruction (principle VIII, research R9); confirm every new test was seen failing first; check neutrality as in T021; record the results for the Phase pull request; ask the maintainer before deleting the scratch repository (depends on T055).

---

## Dependencies and execution order

- **Phase order**: Phase 1 → Phase 2 → Phase 3, each after the previous Phase's pull request is
  merged, because the hooks (Phase 2) and the merge check (Phase 3) run the default branch's copy
  of `scripts/autonomy.py`.
- **Within Phase 1**: T001 first. T002 → T003. One writer of `scripts/autonomy.py`: T004 → T005 →
  T006 → T007 → T008 → T009 → T010 → T011 → T012 → T013. T014 → T015 after T013. T016 after T013,
  then T017 → T018 → T019. Wrap-up T020 → T021 last.
- **Within Phase 2**: T022 → T023 first. One writer of `scripts/autonomy.py`: T024 → T025 → T026 →
  T027 → T028 → T029 → T030 → T031 → T032 → T033. T034 → T035 after T031 (`scripts/agent_setup.py`
  shares T025's loader). T036 → T037 → T038 after T035. T039 after T038. Wrap-up T040 → T041 last.
- **Within Phase 3**: T042 first. T043 → T044 → T045 → T046 → T047 → T048 → T049 → T050 → T051 →
  T052 → T053 → T054. Wrap-up T055 → T056 last.
- **Test before implementation**: every implementation task depends on the test task before it and
  is done only after that test was seen failing.

## Parallel opportunities

- Phase 1: T016 (docs) alongside T014–T015.
- Phase 2: T034–T035 (`scripts/agent_setup.py`) alongside T032–T033; T039's research of limits
  alongside T036–T037.
- Phase 3: T043–T044 (`agent-definitions/code-reviewer.md`) is independent of the merge-check
  code until T045.

## Parallel example: Phase 1

```text
Task: "T002 [autonomy] section tests in scripts/test_project_context.py"
Task: "T016 docs/autonomy-modes.md"
```

## Implementation strategy

- **MVP**: Phase 1 (User Stories 1 and 2). After it, `guarded` is checkable, `auto` works by
  instruction, and bootstrap is unchanged.
- **Each Phase is one pull request**, reviewed by `code-reviewer` on the final diff and by
  `security-auditor` (plan, Constitution Check V), with the recorded checks and quickstart results
  in its body and `Part of #<phase issue>`.
- The constitution amendments (T018, T053) go through `speckit-constitution` in their Phase's pull
  request.
