# Quickstart: validating autonomy modes

Run from a clone whose `origin/main` has the Phase under test merged (the script and settings are
read from there). Restore your mode afterwards with `git config --unset autonomy.mode`.

## Phase 1: the setting and `auto`

1. Default (US1, SC-001): with no `[autonomy]` section and no `autonomy.mode`,
   `python3 scripts/autonomy.py status` prints `Active mode: guarded`, and
   `python3 scripts/autonomy.py check <action>` exits 1 for all seven actions.
2. Ceiling (US2): on a test branch merged to a scratch repository's `main`, set
   `[autonomy] max_mode = "auto"`. Then `git config autonomy.mode auto`: `check commit` exits 0,
   `check merge` exits 1. `git config autonomy.mode yolo`: `status` says the mode was capped to
   `auto`.
3. Bad sources (FR-004): `git config --add autonomy.mode yolo` (two values),
   `GIT_CONFIG_COUNT=1 GIT_CONFIG_KEY_0=autonomy.mode GIT_CONFIG_VALUE_0=yolo`, and an `include.path`
   to a file holding the key each give `guarded` with the source named.
4. Working copy ignored (FR-002): edit `max_mode = "yolo"` in the working copy without merging;
   `status` still shows the ceiling from `origin/main`.
5. Bootstrap unchanged: `python3 scripts/bootstrap.py check` on a fresh template copy lists no
   autonomy step; the test suite covers this.

## Phase 2: hooks

1. `python3 scripts/agent_setup.py sync`, then `agent_setup.py check` passes; edit a generated hook
   file by hand and `check` fails naming `sync`.
2. In Claude Code, in `guarded`: ask the agent to commit; the permission prompt appears. In `auto`:
   the hook does not stop the commit; `gh pr merge` is stopped.
3. In every mode: ask the agent to run `git config autonomy.mode yolo` or to edit
   `.claude/settings.local.json`; the hook blocks it with a reason. `git commit --no-verify` asks.
   An edit to `AGENTS.md`, `scripts/autonomy.py` or a hook module is not stopped, and
   `git -C <sibling worktree> status` does not ask.
4. Repeat steps 2 and 3 in Copilot CLI and in Codex (after trusting the hook file with `/hooks`).
   In Codex in `guarded`, the hook does not stop a commit (asking is an instruction there); in
   `auto`, a merge shows as a deny telling the agent to ask you.
5. Record in the Phase 2 pull request the R1 points still open: Codex's tool names, exit codes
   and sub-agent field from a real run
   ([research.md R1](research.md#r1-what-the-three-agents-hooks-can-do)).
6. After the FR-028 change, in `yolo`, with another repository outside the temporary folders:
   `git -C <another repository> log -1` and
   `python3 -c 'print("git push")'` do not ask, and both ask in `auto`. `git -C <another repository>
   commit` asks and names that repository; `git push --force` asks and says that it force-pushes.
7. After the FR-029 change: without `ask_before_posting`, `gh issue comment <n> --body test` asks in
   every mode; answer no. With `ask_before_posting = false` merged to the scratch repository's
   `main` and fetched, the hook does not stop it.
8. After the FR-030 and FR-031 change, in `yolo`, on the scratch repository's `main`: `git push`
   asks and names the default branch; `gh repo delete <scratch repository>` asks; answer no to both.
   `gh pr edit <n> --add-label prerequisites-acknowledged` is blocked.

## Phase 3: `yolo`

1. With `max_mode = "yolo"` and `git config autonomy.mode yolo` in a scratch repository, open one
   pull request per fixed rule that breaks only that rule (SC-003): `can-merge` answers ask and
   names the rule each time.
2. Open a clean low-level docs pull request, run `code-reviewer`, pipe its report to
   `record-review`, run `can-merge` by hand: allowed, with no runnable merge command. Push one more
   commit: `can-merge` answers ask (the review covers an older head).
3. Merge through the agent: the hook allows only the exact pinned `gh pr merge` call; a call with
   `--auto`, `-R` to another repository or another SHA asks; afterwards the audit comment appears.
4. Post a proof-looking comment from a second account: `can-merge` ignores it.
5. Pipe a report with `security=1` to `record-review`: nothing is posted and `can-merge` answers
   ask. A report with `auditor_needed=yes` fails rule 5, also after a later report with
   `auditor_needed=no`.
