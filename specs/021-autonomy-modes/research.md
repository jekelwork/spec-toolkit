# Research: Autonomy modes

All open points from the spec and the Technical Context are settled here.

## R1. What the three agents' hooks can do

**Decision**: The hooks **block** (deny) agent changes to the local controls in all three agents
(FR-014). An "ask" answer for a commit, push, pull request or merge maps per agent as below,
except that in `guarded` mode the Codex hook and the Copilot cloud-agent hook drop the asks
and leave them to the instructions: there an ask becomes a refusal, which would make `guarded`
stricter than today (spec, Session 2026-12-16). They keep every deny: the
local-control block, every merge and `--admin`; agents never merge today, so that is not
stricter.

| Agent | Hook file (generated, committed) | `ask` answer becomes | Hook crash or timeout |
| --- | --- | --- | --- |
| Claude Code | `.claude/settings.json` (`PreToolUse`) | `permissionDecision: "ask"` (the normal prompt) | the loader exits 2 with a deny on any failure; explicit `timeout` above the script's own deadline |
| Codex | `.codex/hooks.json` (`PreToolUse`) | `permissionDecision: "deny"` with a reason telling the agent to ask the person, who runs the command themselves (Codex has no `ask` in hooks) | Codex continues on a failed hook, so the loader and the script print a deny themselves; explicit `timeout` |
| Copilot (CLI and cloud agent) | `.github/hooks/autonomy.json` (`preToolUse`) | `permissionDecision: "ask"`; Copilot turns it into a deny where nobody can answer (autopilot, cloud agent) | Copilot fails closed on a crash; a timeout fails open, so `timeoutSec` is set well above the script's own deadline, after which the script denies |

**Rationale**: All three documents support `deny` from a `PreToolUse` hook for shell commands,
file edits (`Edit`/`Write`, Codex `apply_patch`, Copilot `create`/`edit` or `apply_patch`) and MCP tools, so the
user's condition for blocking (all three can block) holds. `ask` is not universal: Codex rejects it
and Copilot turns it into a deny without a person, so `ask` falls back to a deny with a reason in
those cases, which is never less safe. Both vendors call hooks "a guardrail, not a complete
enforcement boundary", which matches the spec's "stops mistakes, not a deliberate bypass".

**Still to verify during implementation** (results in the Phase 2 pull request): the exact tool
names and exit codes together with deny JSON per agent, as test fixtures from real sessions; a real
Codex run (the results below for Codex come from its documentation), including whether Codex marks
a sub-agent's call; how `report_progress` appears in the cloud agent; and the hook process's
working directory in Codex and Copilot (if it is not reliably the project, the generated hook sets
it where the hook format allows, as Copilot's `cwd` does, or the docs name it as a known limit).

**Verified on 2026-12-23** (spec-and-plan update, SPEC #392), by Claude Code 2.1.356 and Copilot CLI
1.0.109 runs and Codex's documentation:

- Claude Code still prompts on a hook `ask` in `bypassPermissions` mode, so no deny fallback is
  needed; `deny` blocks, and exit 2 always blocks.
- Sub-agent calls carry `agent_id` and `agent_type` (Claude Code) and `agentId`, `agentType` and
  `parentAgentId` (Copilot), so the hook denies commit, push, opening a pull request and merge
  from sub-agents (FR-027).
- Copilot's `toolArgs` is an object for `bash` and a raw patch string for `apply_patch`; Copilot
  edits can arrive as `apply_patch`.
- No payload field tells the Copilot cloud agent from Copilot CLI. The cloud agent runs inside
  GitHub Actions, so the hook treats Copilot with `GITHUB_ACTIONS=true` in its own environment
  (inherited from Copilot, not set by the agent's shell) as the cloud agent, which follows the
  `guarded` rule above; Copilot CLI elsewhere keeps its asks. `report_progress` is not in
  Copilot's hooks reference; the hook classifies it by its tool name as commit and push
  (unverified in the cloud agent).
- Sub-agent detection keys on `agent_id` or `agentId`, not on the agent type: a main session
  started with an agent definition can carry a type without an id.

**Alternatives considered**: Settings-level permission rules (`permissions.deny` in Claude Code,
Codex execution-policy rules): agent-specific, cannot read the mode, and Codex's rules cannot ask.
Git hooks for commit and push: they cannot tell an agent's commit from the person's (principle
VIII note in the roadmap).

Sources: Claude Code hooks reference (code.claude.com/docs/en/hooks), Codex hooks
(learn.chatgpt.com/docs/hooks), Copilot CLI hooks reference
(docs.github.com/en/copilot/reference/copilot-cli-reference/cli-hooks-reference), read on
2026-12-13.

## R2. Running the default branch's copy of the script

**Decision**: Each hook runs a small fixed **loader**, written into the hook file by
`agent_setup.py sync` with no machine-specific value in it:
`command -v python3 >/dev/null || { printf '<deny>'; echo '<reason>' >&2; exit <code>; }; cd /; python3 -I -S -c "<loader>" <agent>`,
run under `/bin/sh -c`; any exit code of `python3` other than the agent's allowed ones (0, and 2
for Claude Code) becomes a deny.
`-S` also skips the `site` module, so no `.pth` file or `sitecustomize` runs before the loader;
the loader and the hook modules need only the standard library.
Before looking up `python3`, the shell guard narrows `PATH` to its absolute entries outside the
project, so an interpreter inside the project (an activated `.venv`, for example) never stands in
for the loader. It finds the project by walking up to the first `.git` from `$CLAUDE_PROJECT_DIR`
when set (the same start as step 2), else from the hook's working directory; with no `.git` found
it keeps only the absolute entries, and the loader then denies at step 2. Entries and the root are
compared as physical paths (`pwd -P`), ignoring letter case where the file system does.
The shell guard denies when `python3` is missing, with the reason on standard error as well,
because Claude Code reads it there on exit 2. The loader:

1. reads the agent's hook input from standard input first, so it is never lost;
2. finds the project root and its Git folders without running Git: from `$CLAUDE_PROJECT_DIR` in
   Claude Code, or the hook input's `cwd` in Codex and Copilot, it walks up to the first `.git`
   and follows a `.git` file's `gitdir` and the `commondir` file, as the Phase 1 script does; only
   then does it narrow `PATH` (step 5) and confirm the root with
   `git rev-parse --show-toplevel`, denying on a mismatch (a session started outside the project
   is not guarded; the docs say so);
3. finds the default-branch ref at run time as a full ref: `git symbolic-ref
   refs/remotes/origin/HEAD`, accepted only if it starts with `refs/remotes/origin/` (otherwise
   deny), else `refs/remotes/origin/main`;
4. resolves that exact ref to a commit with `git -C <root> show-ref --verify --hash <ref>` and
   refuses it when it is itself a symbolic ref (`git symbolic-ref --quiet <ref>` succeeds); a
   missing or symbolic ref denies, and Git never falls back to a tag or branch with a similar
   name. It then runs `git -C <root> --no-replace-objects cat-file blob
   <commit>:scripts/autonomy.py`, and the same for each hook module that file names in its
   `HOOK_MODULES` tuple (for example `autonomy_hooks`), all from this one `<commit>`, so the loader
   text never changes when modules are split or renamed;
5. runs every Git call in an allow-listed environment: `PATH` with only its absolute entries
   outside the project and its Git folders (as the Phase 1 script reads them),
   `HOME` from the password database (an empty or relative home counts as none) and `LC_ALL=C`,
   and nothing else;
6. if any step fails or returns nothing, prints the agent's deny (reason: the fix, for example
   `git remote set-head origin --auto`) and exits with the agent's deny code (R1);
7. otherwise registers each text as a fresh module in `sys.modules` under its name before running
   it (`autonomy` first), never from disk and without `__file__`, and calls
   `autonomy_hooks.hook(agent, input_text, commit)`, which reads the ceiling from that same commit.
   One deadline covers everything from before the first Git call (each with a subprocess timeout)
   to the answer; a deny is printed if anything raises or the deadline passes.

`scripts/autonomy.py` stays a standalone, standard-library-only command-line script that imports no
sibling module, because `python3 -I` leaves the script's folder off the import path; the hook code
lives in hook modules that import it, and each module stays within 023's 800-line limit. Hook
modules import only the standard library, `autonomy` and the modules of `HOOK_MODULES` (an AST
test checks it),
and they run Git only through `autonomy.run_git`, so 022's guard still names one file. Phase 3
code (`record-review`, `can-merge`, `audit`) goes in `autonomy_merge.py`. `can-merge`, run by hand
through `autonomy.py can-merge` or by the merge hook, extracts `scripts/` at the fetched default
branch tip as below and runs `autonomy_merge.py` there in a subprocess, with that folder on its
import path, so it and `pr_blast_radius`'s imports all come from that commit. The script reads the ceiling as steps 3 to 5 read the script. `can-merge` first runs
`git fetch origin <default>` with the person's environment minus the variables that choose a
repository or objects (`GIT_DIR`, `GIT_WORK_TREE`, `GIT_COMMON_DIR`, `GIT_INDEX_FILE`,
`GIT_OBJECT_DIRECTORY`, `GIT_ALTERNATE_OBJECT_DIRECTORIES`, `GIT_NAMESPACE`) or set configuration
(`GIT_CONFIG_PARAMETERS`, `GIT_CONFIG_COUNT` and its `GIT_CONFIG_KEY_<n>` and
`GIT_CONFIG_VALUE_<n>`), so SSH keys, proxies and credential helpers keep working.
`GIT_CONFIG_GLOBAL`, `GIT_CONFIG_SYSTEM` and `GIT_CONFIG_NOSYSTEM` stay, because they name a whole
file the person chose and the fetch reads no mode from them. It then resolves
the fetched `origin/<default>` tip (not the pull request's base) as in steps 3 to 5 and extracts
`scripts/` at that commit, with replace objects off and in the step 5 environment, into a temporary
directory and runs there, so 017's level code, the ceiling and rule 8's check of the base branch all
come from the current default branch.

**Rationale**: FR-002, FR-011 and FR-021 need the answer to come from reviewed code and settings,
not the working copy, and only the exact remote-tracking ref, read with replace objects off and
without Git environment overrides, is the reviewed copy. Reading standard input before anything
else, and printing the deny in the loader, closes both failure paths a shell pipe would have (lost
input, empty program exiting 0). A full ref avoids `origin/main` resolving to a local branch of that
name, and `git -C <root>` keeps a `cd` elsewhere from changing which repository decides.
`docs/autonomy-modes.md` names the remaining limits: with `origin/HEAD` missing, the `main` fallback
can be stale after a default branch rename, and in Codex and Copilot the hook input's `cwd` decides
which repository's script runs. `check` and the hooks read the default branch as last fetched, so a
ceiling lowered on `main` applies in them after the next fetch; only `can-merge` fetches. Nothing is
resolved at sync time, so the committed and published hook files are the same in every clone and
name no machine path (principle VI). Extracting at the default branch's tip rather than the base
stops a pull request aimed at another branch from choosing the code that checks it, and a ceiling
lowered on `main` applies at once.

**Alternatives considered**: `git show … | python3 -I -`: the pipe replaces the hook input with
the program text, and a failed `git show` gives an empty program that exits 0, so it fails open.
A temporary `git worktree` per call: slow and leaves state behind.

**Known limit** (documented): a deliberate rewrite of `refs/remotes/origin/<default>` is the kind
of bypass the guard does not claim to stop by itself. The hooks block the Git commands that can
repoint it (control change, R4): `git remote set-head` without `--auto`, `git symbolic-ref` or
`git update-ref` on `refs/remotes/`, `git remote set-url`, `add`, `rename` or `remove` on
`origin`, `git fetch` or `git pull` with an explicit refspec or `--refmap` that writes under
`refs/remotes/`, and `git fast-import`; other `git update-ref` calls ask (weakening). Deleting the
remote-tracking ref (`git branch -dr`) makes the answer "could not decide", never a higher mode,
and `git replace` has no effect on the read (step 4). Direct file writes to the ref store are
blocked too (FR-014). A clone
without the ref (some CI checkouts) denies every call the hook sees, with the fix as the reason;
the docs say so.

## R3. Reading `autonomy.mode` safely

**Decision**: Run `git config --null --show-scope --show-origin --get-all autonomy.mode` from the
repository's top folder in the allow-listed environment of R2 step 5, which leaves out every
`GIT_CONFIG_*` variable, `GIT_CONFIG_PARAMETERS`, `GIT_DIR`, `XDG_CONFIG_HOME` and the caller's
`HOME`. Run it again with the caller's environment and with `--no-includes`; a value either run
adds or hides gives `guarded`, naming it.
Accept exactly one value, whose scope is `local`, `global` or `system` and whose origin file is the
repository's common `config`, `~/.gitconfig` or `~/.config/git/config`, or the system file.
Anything else (scope `worktree` or `command`, an origin that is an included file, two or more
values, an unknown word) gives `guarded` with a message naming the source. A global or system
`yolo` counts as `auto`.

**Rationale**: Security review H1: the mode must come only from files the person sets on purpose.
`--show-origin` reveals included files, so `include`/`includeIf` tricks are refused rather than
followed.

**Alternatives considered**: Parsing `.git/config` directly: misses legitimate global settings
and re-implements Git's parser.

## R4. Which commands the hooks recognise

**Decision**: The hook gets the shell command text and splits it into simple commands on `;`,
`&&`, `||`, `|`, newlines and `$(...)`/backticks with its own one-pass splitter (not `shlex`, which
misses `$(...)` inside quotes and heredocs and slows down on long words). Each simple command is
classified:

- **commit**: `git commit`, `git commit-tree`, `git merge`, `git rebase`, `git cherry-pick`,
  `git am`, `git revert`, `git pull` (they create commits);
- **push**: `git push`;
- **pull request**: `gh pr create`, `gh api` with a write method on a `repos/<owner>/<name>/pulls`
  path, `gh api graphql` whose query names `createPullRequest`, and MCP tools that open a pull
  request (for example `create_pull_request`); decided by `check pull-request`, and denied from a
  sub-agent like commit, push and merge (FR-027);
- **merge**: `gh pr merge`, `gh api` with a write method on a `pulls/<n>/merge` path, `gh api
  graphql` whose query names `mergePullRequest` or `enablePullRequestAutoMerge`, and any MCP tool
  whose name contains `merge` and `pull`;
- **post** (ask in every mode unless the project turns it off, FR-029): a call that posts a
  comment or review, listed in R12;
- **human-only label** (blocked, FR-031): a call that adds one of the two labels, described in R13;
- **weakening** (ask, FR-013; in `yolo` by "Named risks" below): `--no-verify` or `-n` on commit or
  push, `LEFTHOOK=0`, `LEFTHOOK=false` or `LEFTHOOK_EXCLUDE`, `-c core.hooksPath=…`, a `git config`
  write to any other key, other `git update-ref` calls, a force push (`-f`, `--force`,
  `--force-with-lease`, `+refspec`), a push to a branch other than the current branch of the
  worktree the command targets;
- **control change** (blocked, FR-014): any `git config` write to `autonomy.*` or `include*`, the
  Git commands that can repoint the default branch's remote-tracking ref (R2 "Known limit"), and
  any shell write (redirect, `tee`, `sed -i`, `cp`, `mv`, `rm`, `chmod`, `ln`, `python -c`, …) that
  reaches a local control (R7) or a Git config file, by this one rule: (a) a write counts when its
  effective target is a control or lies inside one; for `cp`, `mv`, `ln` and `install` into a folder
  the effective target is the folder plus the source's file name; (b) a command that writes many
  files into a folder (`cp -r`, `tar -x -C`, `unzip -d`, `rsync`) counts when that folder is a
  control, lies inside one or is a leading folder under (c), and asks when it is the working copy
  root or the home folder; (c) a command that moves, deletes or replaces a folder or file leading to
  a control counts, for every control, up to but not including the working copy root and the home
  folder; for Git this includes the common dir, a worktree's `.git` file and
  `<git common dir>/worktrees/<name>/` with its `gitdir` and `commondir` files; (d) other writes
  inside a leading folder are not affected (for example `rm .git/index.lock`). Paths are compared
  after `realpath`, and case-insensitively when the file system is (macOS by default).

Before classifying, the hook unwraps wrapper commands (`env`, `command`, `exec`, `timeout`,
`nice`, `sudo`, `xargs`, `find -exec`, `eval`, `sh -c`, `bash -c`), reads `VAR=value` prefixes and
earlier `export`s, and skips Git's global options (`-C`, `-c`, `--git-dir`, `--work-tree`). It
asks when (in `yolo` only when the call holds a named risk, see "Named risks" below):

- a command it cannot parse, or an interpreter's `-c` text, mentions `git` or `gh`;
- `git commit` or `git push` carries an option it does not recognise (Git accepts shortened long
  options and bundled short ones), or `git push` uses `--all`, `--mirror`, `--delete` or `--tags`;
- a `VAR=value` prefix or `export` sets `GIT_*`, `HUSKY`, `SKIP`, `LEFTHOOK*` or `GH_*`;
- `gh api` would write (method worked out as gh does: `-X`, or `-f`/`-F`/`--input` meaning POST),
  or `gh auth token`, `gh alias set` or `curl` with a GitHub token appears;
- a Git command targets a repository whose `git rev-parse --git-common-dir` differs from the
  project's (`git -C`, `--git-dir`, a `cd`); a sibling worktree of the same clone is the project.

Tools of GitHub and Git-capable MCP servers (a list in the hook modules) default to ask (in `yolo`
by "Named risks") unless they are on a short read-only list; other MCP servers get no decision.
Tools that create or change files or branches on GitHub (for example `create_or_update_file` and
`push_files`) count as commit and push, `create_pull_request` counts as pull request, and merge-like
names count as merge. Every agent uses a catch-all matcher and the script filters, so a tool the
matcher list forgot is still seen.

File-edit tools and shell writes are checked against the local control list after resolving each
target with `realpath`, so an absolute path, a `..` path or a symlink cannot avoid it. Defining a
Git or gh alias is a `git config` write or a `gh alias set`; an existing Git alias is read with
`git config alias.<name>` and classified by what it expands to, and a gh top-level command the hook
does not know asks. A command that gets no class but whose words, option values or input texts
(here-strings, heredocs and piped literal text) mention `git` or `gh` asks (the backstop). Only
`echo`, `printf`, `cat`, `grep`, `head`, `tail`, `wc`, `ls`, `which`, `type`, `whereis`, `touch`,
`mkdir`, `rmdir`, `rm`, `cp` and `mv` are exempt, none of which runs a command, and only when no
word holds a substitution, a backtick or (for `printf`) `-v`.

**Named risks** (FR-028): in `yolo` the class of an unclear call asks about nothing by itself. A
rule that knows a risk notes it beside the class it gives, in the words the person will read, as
`local_control` notes what a denied call changes. The decision step asks in `yolo` when a risk was
noted. Only that step reads the mode; the classifier does not know it. Three classes ask below
`yolo` and add nothing in it:

- **weakening**, as above;
- **known**: the hooks can read the call, and it asks only because FR-013 says so. These are a Git
  command in another repository or in a folder the hooks cannot work out, a `gh api` write, the `gh`
  commands that ask, a request to GitHub that logs in or writes, a tool of a GitHub or Git-capable
  MCP server, and a `cd` or `pushd` that asks only because the path's name holds `git` or `gh`;
- **unclassified**: every other call that asks, because the hooks cannot work out what it does.

These are the risks and when each is noted. The numbers are those of FR-028.

1. **Merge.** Nothing is noted: the merge class asks unless the merge check lets the call through,
   and only a call with no other class and no noted risk goes to that check.
2. **Skips or weakens a check.** Every call of the class weakening notes a risk, except a push that
   is only tried out (`-n`) and the `git config` and `update-ref` cases named here:
   - wherever the command runs: `--no-verify` on a push or on any command of the class commit that
     takes it, and `-n` on `git commit` and `git am`; `LEFTHOOK=0`, `LEFTHOOK=false`,
     `LEFTHOOK_EXCLUDE`, `LEFTHOOK_CONFIG` and `HUSKY=0`; `SKIP=…` in a script that mentions `git`;
     `core.hooksPath` given with `-c`, `--config-env` or a `GIT_CONFIG_*` variable; a force push; a
     push to a readable branch that is not the current one; `--all`, `--branches`, `--mirror`,
     `--tags`, `--prune` and `--delete` or `-d` on a push; a refspec with an empty source; a push
     without a refspec when the settings `push.default` or `remote.<name>.push` and `.mirror` can
     make it send another branch. A shortened long option counts as the option it starts;
   - `git update-ref`, and a `git config` write to a key that is not denied, in the project or in
     another repository that risk 3 would count; a `git config` write with `--global` or `--system`
     wherever it runs;
   - a write into a tracked folder that `core.hooksPath` names.

   A `+` or an empty source in a refspec is read first, also when the folder or the current branch
   is unknown. After `git checkout <name>` or `git switch <name>`, where `<name>` is the only
   operand and a local branch or a branch of a remote has that name, a later push in the same folder
   is compared with `<name>`, for the risk only: the class stays as today. When the only operand is
   `.` or an existing file and no branch has that name, the current branch stays as it was. After
   any other one, such as `git checkout -`, the current branch is unknown, and this comparison notes
   nothing.
3. **Changes another repository**: a Git command whose repository the hooks can find, by its common
   Git folder, that is neither the project nor in a temporary folder. A push from a repository in a
   temporary folder counts too, unless its remote is a folder in one. So does a push from a folder
   that has no repository yet, when the call itself clones one from outside the temporary folders.
   These commands do not count:
   - one of `annotate`, `archive`, `blame`, `bugreport`, `cat-file`, `check-attr`, `check-ignore`,
     `check-mailmap`, `check-ref-format`, `cherry`, `clone`, `count-objects`, `describe`,
     `diagnose`, `diff`, `diff-files`, `diff-index`, `diff-tree`, `difftool`, `fast-export`,
     `fetch`, `for-each-ref`, `fsck`, `grep`, `hash-object`, `log`, `ls-files`, `ls-remote`,
     `ls-tree`, `merge-base`, `merge-tree`, `name-rev`, `patch-id`, `range-diff`, `rev-list`,
     `rev-parse`, `shortlog`, `show`, `show-branch`, `show-ref`, `status`, `var`, `verify-commit`,
     `verify-pack`, `verify-tag` and `whatchanged`;
   - `branch` or `tag` that only lists; `remote` alone or with `-v`, `show`, `get-url` or `update`;
     `stash list` and `stash show`; `notes list` and `notes show`; `worktree list`;
     `sparse-checkout list`; `submodule status`; `reflog` alone or with `show`; `symbolic-ref` with
     one name and no delete option; `config` with `get`, `list`, a reading option written in full,
     or one key and no option.

   A word the hooks cannot read counts as a name or a value, and words from `xargs` or `find -exec`
   count as nothing. An alias counts as what it expands to; one that runs a shell command is
   unclassified. A file that an option writes (`--output`) is checked as any other write. The
   temporary folders are `/tmp`, `/var/tmp` and `/var/folders`, compared after `realpath`. They
   stand in one constant that the tests replace, since the tests make their repositories there.
4. **Changes something on GitHub**: `gh api` with a readable write method, except a merge, opening a
   pull request, a post (R12) and a POST to `markdown` or `markdown/raw`; `gh api graphql` with the
   word `mutation` in a query given as text, unless every mutation it names is one of those or a
   commit. Such a query can be read although it holds GraphQL variables such as `$id`; one from a
   file, from `--input` or from a shell variable cannot; `gh release create` and `new`,
   `gh repo sync`, `gh repo create --push`, `gh agent-task create` and assigning Copilot; and a tool
   of a GitHub or Git-capable MCP server that has no class of its own, unless its name starts or
   ends with a word for reading (`get`, `list`, `read`, `search`, `find`, `view`, `show`). The words
   name the tool and do not say that the change is on GitHub, because a Git server changes local
   files.
5. **Shows or sends the person's GitHub token**: `gh auth token`, `gh auth status --show-token`, a
   `curl` call that holds a GitHub token or the name of its variable, and a request to github.com
   that logs in (an `Authorization` header, `.netrc`, `--user`).
6. **Cannot be read and names a local control, or writes many files:**
   - the class unclassified, in a call that names a local control: its text holds the path of one,
     or a command in it runs in a folder that is one, lies inside one or leads to one by (c). These
     count as the path of one:
     - what `CONTROL_PATH_IN_CODE` finds, and `.config/git`, `.config/gh` and `.github/hooks`;
     - `.git/`, `.claude/`, `.codex/`, `.github/`, `.config/` and the variables `CLAUDE_CONFIG_DIR`,
       `CODEX_HOME` and `GH_CONFIG_DIR`, each before a part the hooks cannot read, and these
       variables also before a file's name; `XDG_CONFIG_HOME` before `/git` or `/gh`; and the home
       folder's `.codex/` before any part;
     - a path whose last part is `.git`, when a write, move or delete names it;
     - `core.hooksPath`, `autonomy.mode`, `include.path` and `--git-path`, and `--git-dir` or
       `--git-common-dir` in a call that also holds `/config`, `/hooks`, `/refs` or `/packed-refs`.

     This is narrower than `CONTROL_NAME`, which also finds `.git` and `.claude` alone, so that the
     reason is true. A test checks that each path of `LOCAL_CONTROL_PATHS` is found;
   - a write, move or delete of many files that reaches the working copy's root or the home folder:
     (b) above, and the same for files that Git takes from another version.
7. **Posts a comment or review in the person's name**: the class post (R12).
8. **One of the calls of FR-030**, listed in R13. Each also gets the class known, so `guarded` and
   `auto` ask too.

When the splitter cannot parse a text, no command in it gets its class. The hooks then look in the
text itself for `gh pr merge`, a `pulls/<n>/merge` path, the two merge mutations, `--admin`,
`--no-verify`, the hook variables of risk 2, `git push` with a force option or a `+`,
`gh auth token` and the `gh` commands that post (R12). They note what they find as named in a
command they cannot parse.

The words name what the person needs in order to decide: the option, the Git setting's key, the
branch, the folder of the other repository, the method and path of the GitHub request, the MCP tool,
or the control. They never hold the value of a setting, a variable or a header, because it can be a
secret. For the same reason a setting's key with a middle part is given as its first and last parts
(`url.….insteadOf`), and a URL without its login and query. The ask lists every noted risk once, in
every mode. Below `yolo` a call without one keeps today's words, "a call the hook cannot tell is
safe".

**Rationale**: Security review H4 and M5. Parsing every form is impossible, so below `yolo` the rule
is: when unsure, ask. In `yolo` nobody watches the session, and an ask that names no risk leaves the
agent idle and teaches the person to approve without reading. The first version of FR-028 listed
five harmless kinds. A list of what may run never ends, and the asks that stayed were as hard to
judge as before. An approximate replay of recorded calls gave 786 asks in `yolo` with that list.
About 190 of them stay with named risks, 84 of those for merges. Naming the risks also replaces the
marks that told harmless code from code that starts a program, the hardest part of the hooks to read
and to keep correct.

What `yolo` gives up: a push, merge or delete in code, in a variable, in a file
(`gh api graphql -F query=@file`) or behind an unknown option runs when the hooks cannot read it. So
does a Git command on a repository that a variable chooses (`git -C "$W"`, `GIT_DIR`), and one past
the limit of Git queries for a call. `gh pr update-branch` runs too, as FR-028 does not name it. The
`main` ruleset still guards the default branch, every deny stays, and the hooks catch honest
mistakes, not attackers. The hooks also miss code that starts Git through a module of the project or
another library, as they miss a script run by its name. A reading Git command can run a program that
the other repository's own settings name, such as a diff filter. A clone does not copy those
settings, and the hooks do not stop an agent from running a program in another folder either.

**Alternatives considered** (FR-028): The list of five harmless kinds, which this replaces, for the
reasons above. Asking about nothing but merges in `yolo`: the hooks can name other risks, and the
person can judge those. Giving the classifier the mode: every rule and its tests would then depend
on it. Giving each risk a class of its own: the decision would be the same for all of them, and only
the words differ.

## R5. Review proof and audit comment

**Decision**: `code-reviewer`'s report ends with one fixed line,
`Review counts: head=<sha> critical=<n> required=<n> security=<n> auditor=<yes|no> auditor_needed=<yes|no>`.
`autonomy.py record-review <pr>` reads the report on standard input, refuses a report without that
line or whose `head` is not the pull request's current head, posts nothing (and tells only the
caller) when `security` is above 0, and otherwise posts the comment, without the `security`
count, described in
[contracts/review-proof.md](contracts/review-proof.md). `can-merge` takes the newest comment by the login `gh api user` returns that carries the marker;
if that comment was edited or does not match the template exactly, the answer is ask (an older
clean proof never stands in for it). `auditor=yes` and `auditor_needed=yes` count from every marked
comment of that login, edited ones too, because they only ever block. `record-review` never deletes
a comment that holds one of them.

**Rationale**: Clarify Q3 chose a marked comment. Parsing the reviewer's own line means the counts
are copied, not typed (FR-019, security review M1); the author and edit checks close the outsider
forgery (H3). `auditor=yes` records a `security-auditor` run and `auditor_needed=yes` the
reviewer's call that one is needed, both for rule 5 (security review M2). A public count of
security findings would reveal that one is open, so it never leaves the caller (AGENTS.md).

**Alternatives considered**: A commit status (013 Phase 2): rejected in clarify.

## R6. Rule 5 without judgment

**Decision**: Rule 5 fails when any changed file matches a critical-review route (a route whose
profile is `critical-review`), or any of the person's review proofs on the pull request says
`auditor=yes` or `auditor_needed=yes`. `.github/**` is a control file, so rule 7 already covers it.

**Rationale**: Security review M2: rule 5 must be a check, not the merging agent's opinion. The
routes do not catch every change principle V gives to `security-auditor` (`scripts/**` uses the
implementation profile), so `code-reviewer` states `auditor_needed` in the counts line, which
`record-review` copies; `yes` only ever blocks (FR-023). The person answers such a request, not a
later review (Clarify 2027-01-02). Reviews also run before the pull request is open, so the
open-pull-request skill hands the earlier `Review counts` line to the next review, and
`code-reviewer` repeats a `yes` it finds there. The cost: after a mistaken `yes`, the person merges
that pull request.

## R7. Control files and the import closure

**Decision**: Two lists, both in the hook module `scripts/autonomy_controls.py`, listed in
`HOOK_MODULES`, so one module and one test keep every control path complete and `autonomy.py`
stays a small command-line script:

- `LOCAL_CONTROL_PATHS`, used only by the hooks (FR-014): what the agent or its harness loads, or
  the guard reads, on this machine. The Git config files of R3 including the common `config` of
  every worktree, the generated hook files and agent settings files in the working copy
  (`.claude/settings.json`, `.codex/hooks.json`, `.github/hooks/autonomy.json`),
  `.claude/settings.local.json`, `~/.claude/settings.json`, `~/.codex/config.toml` and
  `~/.codex/hooks.json`, `lefthook-local.yml`, gh's `config.yml`, Git's ref store
  (`<git common dir>/refs/`, `<git common dir>/packed-refs` and `<git common dir>/reftable/`,
  written only through Git commands), and `<git common dir>/autonomy/`.
- `CONTROL_FILES` and `CONTROL_GLOBS`, the FR-022 list, used only by rule 7. Folders and file names
  are globs (`scripts/**`, `.claude/**`, `**/CLAUDE.md`), so a new script or agent file needs no new
  entry. `lefthook.yml`, its local variants and `.lefthook/**` stay on it. The toolkit's documents
  are listed one by one; a test fails when a file in this repository's `docs/` is missing. It lives
  in `test_export_toolkit.py`, which projects do not get, so a project's own documents never fail
  it.

Only `scripts/autonomy.py`, the hook modules, `autonomy_merge.py`, their imports and the generated
hook files are added to the `protection-weakened` failure in this repository's
`project-context.toml`, and the example file gets them in a commented block. The test in
`test_autonomy.py` that walks their imports keeps both complete. The same walk over `CONTROL_FILES`
in `test_autonomy_hooks.py` goes, because `scripts/**` covers every script.

**Rationale**: Blocking every FR-022 file would stop normal work on `AGENTS.md`, skills and
`.github/` in every mode, and add nothing: settings and code come from the default branch, so
editing them in the working copy cannot raise the mode, and rule 7 keeps them from merging on
their own. Copying the whole list into `protection-weakened` would rate every skill or
`AGENTS.md` change high (final review, 2026-12-16). Whole folders keep the list short (Clarify
2027-01-02). The costs: a project's own files in `scripts/` also wait for a person, and so does
every document in this repository's `docs/`.

**Alternatives considered**: One entry per script: every new module needs another one. All of
`docs/`: a project's own documents could no longer merge in `yolo`, which is its main use at the
default `max_level`.

## R8. Codex trust and Copilot surfaces

**Decision**: `.codex/hooks.json` is committed and generated; Codex runs project hooks only after
the person trusts them (`/hooks`), and re-asks when the hash changes, so the docs tell the person to
trust it once. Until trusted, Codex is treated as an agent without enforced hooks (FR-015): the
docs say so and `autonomy.py status` prints a reminder when `CODEX_*` variables are present. VS
Code's Copilot agent mode is not covered by `.github/hooks/`; the docs list it under FR-015.

## R9. Capping agents without enforced hooks (FR-015)

**Decision**: In an agent with hooks, a merge goes through only when the hook itself runs
`can-merge` at the moment of the merge command and the command's `--match-head-commit` SHA equals
the commit `can-merge` checked; the agent's own earlier `can-merge` run is only advice. An agent
without enforced hooks (VS Code agent mode, an untrusted Codex hook file) has no such gate, so
`AGENTS.md` and `docs/autonomy-modes.md` say it never merges. That part is an instruction, and the
Phase 3 pull request says why no check can enforce it (principle VIII): the script cannot tell
which agent called it, and any marker the hook could set, an agent could set too.

**Alternatives considered**: An environment variable set by the hook launcher: the agent can set
the same variable, so it proves nothing.

## R10. Changed files, the pinned merge and the audit record

**Decision**:

- `can-merge` fetches the head SHA and computes the changed files locally with
  `git diff --name-status -M <base>...<head>`, checking both paths of a rename, instead of the
  capped file list of the API.
- The only merge the hook lets through in `yolo` is exactly
  `gh pr merge <n> --repo <owner>/<name> --merge --match-head-commit <40-hex>`, alone in the call,
  with no `VAR=` prefix, matching the verdict the hook has just computed.
- When the hook allows that merge it writes the verdict to `<git common dir>/autonomy/<pr>-<sha>.json`
  (a local control path shared by all worktrees). The after-tool hook posts the audit comment only
  after confirming the pull request is merged with that head, and deletes the record either way;
  a record left behind is swept the same way by the next after-tool hook or by `status`, never by
  a pre-tool call.
- Run by hand, `can-merge` prints the verdict and "the merge hook checks again; agents without
  enforced hooks never merge", never a runnable merge command (FR-015).

**Rationale**: Plan review findings on the file list, the merge target and the audit state.

## R11. Publishing the hooks to the template

**Decision**: `scripts/toolkit-export.toml` publishes `.codex/hooks.json` and
`.github/hooks/autonomy.json`. `.claude/settings.json` stays excluded because it also holds this
repository's Langfuse `Stop` hook; instead the export cuts the exported ref's own
`.claude/settings.json` down to its autonomy hooks (`agent_hook_files.autonomy_settings_text`), so
every exported file comes from the same commit. In this repository,
`sync` owns only the autonomy entries under `hooks` in `.claude/settings.json` and `check`
compares only those, so the hand-written Langfuse `Stop` hook is neither overwritten nor
reported. A fresh-export test
checks that a new project gets all three hook files, that `agent_setup.py check` passes there, and
that no Langfuse hook is published.

**Rationale**: Today `.claude/settings.json` is excluded from the export, so adopters would get no
Claude Code hooks (FR-011), and the two new files match no include pattern, so the export would
stop on unclassified files.

## R12. Posting in the person's name (FR-029)

**Decision**: The class **post** covers these calls:

- `gh issue comment` and `gh pr comment` without `--delete-last`, `gh discussion comment` without
  `--delete`, and `gh pr review`; `gh issue` and `gh pr` with `close` or `reopen` and `--comment` or
  `-c`;
- `gh api` with a write method other than `DELETE` on a path that ends in `comments`,
  `comments/<id>`, `comments/<id>/replies`, `reviews`, `reviews/<id>` or `reviews/<id>/events`;
- `gh api graphql` whose query names a mutation that adds or changes a comment or review:
  `addComment`, `updateIssueComment`, `addDiscussionComment`, `updateDiscussionComment`,
  `submitPullRequestReview`, or a name that starts with `addPullRequestReview` or
  `updatePullRequestReview`;
- a tool of a GitHub or Git-capable MCP server whose name holds the word `comment`, `reply` or
  `review`, also in the plural, and no word for reading, deleting, dismissing, resolving or
  requesting. The `request` in `pull_request` does not count as one.

Posts through `gh api`, an MCP tool or `gh discussion`, which ask today for another reason, get the
class known as well. So with the ask turned off, `guarded` and `auto` answer them as
before, and `yolo` does not ask. A post is not also noted as a change on GitHub, but any other
change in the same call is.

`[autonomy] ask_before_posting` is read from `project-context.toml` at the commit the hook runs
from, like `max_mode`, and only for a call with the class post. Only the TOML boolean `false` turns
the ask off. A missing key, any other value (`0` and `"false"` too) and a file that cannot be read
count as `true`, and the check of the file accepts only a boolean. The reader
stands in the hook module of the posting rules, because `autonomy.py` is at the 800-line limit.

**Rationale**: "Never post in my name without my yes" was only a written instruction. The commands
that post most often got no answer from the hooks in any mode, because they change no code. A post
cannot be taken back: people get an email at once. A project setting fits, because whether posts go
out in a person's name depends on how the project's agents log in. It is on by default, since a new
project starts with a person's own login.

Comments that the toolkit's own scripts post get no ask, because the hooks see the script's name and
not the request inside it. For the same reason a comment posted from a script of the project, or
from code, is not seen. Neither is one through an MCP server whose name does not show that it works
with GitHub or Git. Both go into the known limits in `docs/autonomy-modes.md`.

**Alternatives considered**: Finding out whether the login is a bot: it needs a GitHub request for
each call, a token in the command can change the answer, and a mistake would post in the person's
name. A setting for each person, in Git config: the spec makes it a rule of the project, and a
local one could be turned off without a review. An autonomy action of its own (`check post`): the
hooks decide without one, and the spec asks for no command.

## R13. Deletions, settings, other places and the human-only labels (FR-030, FR-031)

**Decision**: These calls note a risk and get the class known. The numbers are those of FR-030. A
call that only prints help (`--help`, `-h`) notes nothing.

1. **Deletes something on GitHub**: a `gh` command with the word `delete` as a whole part of its
   second word (`delete`, `delete-asset`, `item-delete`) or with `remove` as that word, except under
   `gh cache`, `gh extension` (a local program) and `gh alias` (denied as a local control);
   `gh repo deploy-key delete`, `gh repo autolink delete` and `gh issue artifact delete`; a `comment`
   command with `--delete-last` or `--delete`; and `gh pr close` with `--delete-branch` or `-d`, also
   bundled (`-dc`), but not with `=false`.
2. **Changes settings on GitHub**: `gh repo edit`, `archive`, `unarchive` and `rename`;
   `gh repo deploy-key add` and `gh repo autolink create`; `gh secret set` and `gh variable set`;
   `gh workflow disable`; `gh release edit`, which can publish a draft, and `gh release upload`;
   `gh issue transfer`; `gh ssh-key add` and `gh gpg-key add`.
3. **Pushes to the default branch**: a push from the project to `origin` whose destination is
   `origin`'s default branch, read as for `max_mode` (`origin/HEAD`, or `main` without it). `origin`
   is the remote when the push names it, its address or no remote. A destination that is written out
   counts whatever the current branch is (`git push origin topic:main`, also after
   `gh pr checkout 5`). Without a refspec, and with `HEAD` or `@`, it is the current branch that the
   risks of R4 follow, so `git switch main && git push` counts, and when that branch is unknown
   nothing is noted. `gh issue develop` with `--checkout` or `-c` makes it unknown, as
   `gh pr checkout` does. A push that R4 already names as one to another branch keeps only those
   words.
4. **Pushes to another remote**: a push from the project whose remote, the first operand or
   `--repo`, can be read and is neither `origin` nor its address. Nothing is noted when every address
   of that remote is a folder in a temporary one. The words show an address as R4 says, without login
   and query.
5. **Opens an issue or pull request in another repository**: `gh issue create` and `new`,
   `gh pr create` and `new`, and `gh api` with a write method on `repos/<owner>/<name>/pulls`. The
   repository is the one that `-R`, `--repo` or the path names (`OWNER/NAME`, `HOST/OWNER/NAME` or a
   URL). Without a name, or with gh's own placeholder (`{owner}`), it is the one in the address of
   `origin` in the folder where `gh` runs, in a temporary folder too. A name or folder the hooks
   cannot read notes nothing. An issue through `gh api` already asks as a change on GitHub.

Items 3 to 5 compare a repository with `origin`'s address in the project by owner and name, without
`.git` and without regard to letter case. The host does not count, because an SSH alias can stand in
its place (`git@github-work:o/r.git`). When `origin`'s address cannot be read, item 5 notes nothing.

A push that is only tried out notes nothing, as in R4. Items 3 and 4 hold for the project only: a
push from another repository asks by risk 3, and one from a temporary folder by where it goes.

**Human-only labels** (FR-031) have a class of their own, which is denied in every mode, also where
the asks are dropped and when the call merges or posts too. These calls get it: `--label` or `-l` of
`gh issue` and `gh pr` `create` and `new`, and `--add-label` of `edit`, with one of the two names in
the comma-separated value; and `gh api` with a write method other than `DELETE` and a field `labels`
or `labels[]` with one of the names. Letter case does not count, as on GitHub. Creating the label
itself with `gh label create`, as the bootstrap does, is not a use of it. The names stand in the hook
module of the GitHub rules, because that module may import only hook modules. A test compares them
with the ones that `roadmap_gate.py` and `check_spec_pr_phases.py` read.

**Rationale**: `gh api -X DELETE repos/<owner>/<name>` asked, and the shorter `gh repo delete` did
not. Each of these calls is rare, can be named in plain words, and is hard to take back or visible
to other people. `yolo` counts on the `main` ruleset, but not every project has one. The rule about
the labels was only a written one. It is a deny and not an ask, because the person adds the label
with one click, and the point of the label is that a person did.

What the hooks still miss: a repository that `GH_REPO` or a fork's own `gh` settings choose, a label
or repository in a variable, a label in a file (`--input`) or a GraphQL mutation (both ask as a
change on GitHub when they can be read), the remote that the Git settings choose for a push without
one, `gh pr revert`, and every one of these calls in a text that cannot be parsed. An MCP tool that
opens a pull request in another repository is not seen either, and one that adds a label asks instead
of being denied. These go into the known limits in `docs/autonomy-modes.md`.

**Alternatives considered**: Asking about every `gh` command that is not on a reading list: agents
close issues, edit pull requests and move board cards all day, and the person could only approve
them unread. Leaving the default branch to the ruleset: a project on a free plan can have a private
repository without one. Letting `ask_before_posting` decide about other repositories: this setting is
for projects whose agents post there with their own account, and another repository is outside that
choice.
