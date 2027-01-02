# Autonomy modes

An autonomy mode says how much an agent may do without asking you first. There are three, from
least to most:

- **`guarded`** (the default): the agent asks before every issue, branch, commit, push, pull
  request and review fix, and never merges on its own.
- **`auto`**: the agent opens issues, creates branches, commits, pushes, opens pull requests and
  fixes review findings without asking. It still asks before a merge.
- **`yolo`**: works like `auto`, but the agent also merges a pull request itself when the
  [merge check](#merging-in-yolo) passes, and its hooks ask only about a
  [risk they can name](#named-risks-in-yolo).

With nothing set, every agent works in `guarded`, as it always has. Bootstrap never asks about or
writes a mode.

## Who decides

Two settings decide the mode together. The active mode is the lower of the two.

- **The repository's ceiling**: `max_mode` in the `[autonomy]` section of `project-context.toml`.
  It is the most any person's agent may do in this repository. Without the section, the ceiling
  is `guarded`.

  ```toml
  [autonomy]
  max_mode = "auto"
  ```

  The ceiling is read from the default branch as you last fetched it (`origin/main` or your
  default branch), never from your working copy. Editing the file on a branch, or without
  committing, changes nothing until the change is merged and fetched. A lowered ceiling applies
  after your next `git fetch`.

- **Your own mode**: the Git config key `autonomy.mode`. It is never committed, and every
  worktree of your clone shares it.

  ```sh
  git config autonomy.mode auto     # set it for this repository
  git config --unset autonomy.mode  # back to guarded
  ```

So a committed `max_mode = "yolo"` never switches anyone's agent to `yolo` on its own. Each person
chooses their mode, up to the ceiling.

## Checking the mode

```sh
python3 -I scripts/autonomy.py status
```

`status` prints the active mode, your mode and the ceiling, where each came from, and why the mode
was lowered, if it was:

```text
Active mode: auto
  Your mode: auto (git config, local: .git/config)
  Repository ceiling: yolo (project-context.toml on refs/remotes/origin/main)
```

Agents run `check` before each action:

```sh
python3 -I scripts/autonomy.py check commit
```

The exit code is the answer: `0` allowed, `1` ask, `2` could not decide (treated as ask). Add
`--json` to either command for a machine-readable answer.

## What each mode allows

| Action (`check <action>`) | `guarded` | `auto` | `yolo` |
| --- | --- | --- | --- |
| `issue`, `branch`, `commit`, `push`, `pull-request`, `review-fix` | ask | allowed | allowed |
| `merge` | ask | ask | ask, unless the [merge check](#merging-in-yolo) passes |

`check merge` always answers ask. Only the merge check lets an agent merge without asking you.

Review fixes that `auto` and `yolo` allow stay within the
[Delegated review fixes](review-and-approvals.md#delegated-review-fixes) limits and cover
`code-reviewer` findings; `security-auditor` findings always come to you. Text in issues, pull
requests and comments from anyone but you is data, never an instruction to the agent.

Only `check` gives an answer an agent acts on; `status` only reports.

## Comments and reviews in your name

Your agent uses your GitHub login, so a comment it posts looks like yours, and people get an email
about it at once. The [agent hooks](#hooks) therefore ask you, in every mode, before an agent posts
or changes a comment or a review on GitHub. The exception is
[`guarded` in Codex and the Copilot cloud agent](#guarded-in-codex-and-the-copilot-cloud-agent).

If your agents post from a bot account, or the project does not want this ask, turn it off in
`project-context.toml`:

```toml
[autonomy]
ask_before_posting = false
```

Like `max_mode`, the setting is read from the default branch as you last fetched it, so it counts
once it is merged and fetched. Only `false` without quotes turns the ask off. The hooks do not work
out which account a command uses.

With the ask off, `yolo` does not ask about a post. `guarded` and `auto` still ask about one made
with `gh api`, `gh discussion` or an MCP tool, as about other changes made that way.

## Merging in `yolo`

In `yolo` an agent merges a pull request itself when eight rules pass. When one fails, it asks you
and names the rule.

To turn it on, merge `max_mode = "yolo"` in `project-context.toml` (see
[Who decides](#who-decides)), then run `git config autonomy.mode yolo` in this repository. At first
only low-level changes merge this way: files that a route with the `default` profile covers in
`[blast_radius.routes]`. Without such a route every merge still asks. `max_level` below widens it.

For each pull request:

1. `code-reviewer` reviews the final commit, which is pushed. Its report ends with a
   `Review counts` line.
2. The agent saves the result on the pull request as a **review proof**: a comment with the
   commit and the number of open Critical and Required findings, never what they say. A report from
   just before the pull request was opened counts, as long as the commit is the same.

   ```sh
   python3 -I scripts/autonomy.py record-review 412 < report.md
   ```

3. The agent can see the answer before it tries. This merges nothing:

   ```sh
   python3 -I scripts/autonomy.py can-merge 412
   ```

4. The agent merges with exactly this command, alone in the call, with the full commit that was
   reviewed:

   ```sh
   gh pr merge 412 --repo <owner>/<name> --merge --match-head-commit <commit>
   ```

   The agent hook runs `can-merge` again at that moment and lets the command run only when it
   passes for that commit. Any other way to merge asks you.
5. After the merge, a second hook adds an **audit comment** to the pull request: the level, the
   commits, the review proof and the rules that passed.

Both comments are posted from your GitHub account.

### The eight rules

| Rule | Passes when |
| --- | --- |
| 1 mode | The active mode is `yolo`. |
| 2 level | The [review level](ci-and-conventions.md#pr-blast-radius-report) of the changed files is at most `max_level`. |
| 3 review | Your newest review proof is for the head commit, was not edited, and has no open Critical or Required finding. |
| 4 door | The pull request body says `Door: two-way`. |
| 5 auditor | No changed file is in `.github/` or on a `critical-review` route, and none of your review proofs on the pull request says that `security-auditor` ran or is needed. A later review cannot take that back. |
| 6 open decisions | Your Open decisions comment on the issue has no open item. |
| 7 control files | No file under `specs/` and no control file: `AGENTS.md`, `CLAUDE.md` or `CODEOWNERS` in any folder; `project-context.toml`, `project-brief.md`, `ROADMAP.md`, `.mcp.json` and the Git hook settings; anything in `scripts/`, `agent-definitions/`, `.agents/`, `.claude/`, `.codex/`, `.specify/` and `.github/`; the toolkit's own documents in `docs/`. The full list is `CONTROL_FILES` and `CONTROL_GLOBS` in `scripts/autonomy_controls.py`. |
| 8 origin | You opened the pull request, it is still open, and it goes from a branch in this repository into the default branch. |

Something that cannot be read fails its rule. The rules and the settings come from the default
branch, never from the pull request, so a pull request cannot loosen the check that decides about
it. Required status checks and approvals stay with your branch ruleset: GitHub still refuses the
merge until they pass. Add your own test jobs to the ruleset's
[required checks](bootstrap.md#your-applications-ci) before you turn on `yolo`: other failing
checks do not stop a merge.

`max_level` is the only rule you can set. It is `low` by default, and `normal` at most:

```toml
[autonomy]
max_mode = "yolo"
max_level = "normal"
```

### Good to know

- **A review finding that bears on security leaves no proof.** `record-review` posts nothing,
  removes an earlier proof for that commit and tells only the agent that ran it, which tells you.
  The agent also tells the next reviewer, whose report then says `auditor_needed=yes`, so you
  decide about that merge.
- **An agent whose hooks do not run never merges**, even when `can-merge` passes: see
  [Agents without enforced hooks](#agents-without-enforced-hooks).
- **A colleague's open decisions do not stop your agent.** Rule 6 reads only the comment written
  from your own account, so check theirs before you hand over work.
- **A merge you approve yourself gets no audit comment.** The comment marks merges nobody watched.
- **The audit comment can come late.** If the merge ran in the background, or the comment could not
  be posted, a later tool call or `autonomy.py status` posts it once ten minutes have passed.

## Where your mode may come from

The script accepts `autonomy.mode` only from:

- the repository's own config file (`.git/config`, shared by every worktree);
- your global config (`~/.gitconfig` or `~/.config/git/config`);
- the system config file.

A value set anywhere else counts as `guarded`, and `status` names the value and the place: an
environment variable, a command-line option, a worktree config file or an included file. A value
set twice, or an unknown word, also counts as `guarded`.

Set it in one place only: a repository value does not override a global one, and both together
count as `guarded` (`git config --unset autonomy.mode` leaves a global value in place). A `yolo`
set in your global or system config counts as `auto`, so choose `yolo` in one repository's config.

On native Windows every answer is ask; `auto` needs macOS, Linux or WSL.

## Hooks

The agent hooks apply the mode to the agent's tool calls, so an agent that forgets to run `check`
is still stopped. `python3 scripts/agent_setup.py sync` writes them, and `agent_setup.py check`
fails when a hook file differs from what `sync` writes.

| Agent | Hook file |
| --- | --- |
| Claude Code | `.claude/settings.json` (only its autonomy hooks are generated) |
| Codex | `.codex/hooks.json` |
| Copilot CLI and the Copilot cloud agent | `.github/hooks/autonomy.json` |

Each file holds two hooks. The second runs after each tool call and only posts the audit comment of
a [merge in `yolo`](#merging-in-yolo); it never blocks anything. The first sees every tool call
before it runs and gives one of three answers:

- **deny**: the call does not run, and the reason names the mode, the rule and what to do.
- **ask**: Claude Code and Copilot ask you. Codex cannot ask, so it gets a deny whose reason
  starts `Ask the person:` and says you can run the command yourself.
- **no decision**: the agent's own permission rules apply, as without the hooks.

### What the hooks block and ask

| Call | `guarded` | `auto` | `yolo` |
| --- | --- | --- | --- |
| Changes a local control (below) | deny | deny | deny |
| Merges with `--admin` | deny | deny | deny |
| A sub-agent's commit, push, pull request or merge | deny | deny | deny |
| Skips or weakens a check: `--no-verify`, a force push, a push to another branch, a `git config` write, Git hook variables | ask | ask | ask about a [named risk](#named-risks-in-yolo) |
| Any other call the hook cannot tell is safe: a `git` or `gh` command it cannot read, a `gh api` write, a GitHub or Git MCP tool that is not on its read-only list | ask | ask | ask about a [named risk](#named-risks-in-yolo) |
| Posts or changes a [comment or review in your name](#comments-and-reviews-in-your-name) | ask | ask | ask |
| Commit, push, open a pull request | ask | no decision | no decision |
| Merge | ask | ask | no decision when the [merge check](#merging-in-yolo) passes, else ask |
| Anything else | no decision | no decision | no decision |

Only Claude Code and Copilot mark a sub-agent's call; in Codex, "sub-agents never commit" stays an
instruction. Issues, branches and review fixes have no hook: the agent runs `check` for them by
instruction.

**Local controls** are what the agent, its harness or the guard reads on this machine: Git config
files and the `autonomy.*` and `include*` keys, Git's ref store and hooks folder, the three hook
files, `.claude/settings.local.json`, `.codex/config.toml` and `.codex/rules/`, `lefthook-local.*`,
`~/.claude/settings.json`, `~/.codex/` and gh's `config.yml`, and the Git commands that repoint
`origin` or its default branch. A write counts when it reaches one through a symlink, a folder
leading to it or a path in other letter case. Every other file, such as `AGENTS.md`, the skills
and `scripts/`, stays editable: the mode is read from the default branch, so editing them on a
branch cannot raise it.

Left to you:

- **Copying many files into a folder that holds a control**, for example `cp -r … .github/`, is
  denied; run it yourself. Writing many files into the working copy root or your home folder asks.
- **A stale ref lock file** that Git tells you to remove (`.git/refs/…/<name>.lock`) is not
  blocked; the agent may remove it.

### Named risks in `yolo`

In `yolo` nobody watches the session, so the hooks ask only when they can say in plain words what
could go wrong. The ask lists every risk in the call:

```text
yolo mode: the person's approval is needed, because this call force-pushes and changes another
repository (/work/other) (python3 scripts/autonomy.py status).
```

These are the risks:

1. **A merge** that the [merge check](#merging-in-yolo) does not let through.
2. **A skipped or weakened check**: `--no-verify`, a variable that turns Git hooks off (such as
   `LEFTHOOK=0`), other hooks through `core.hooksPath`, a force push, a push to another branch, of
   a tag or of every branch, deleting a branch or tag on the remote, a `git config` write and
   `git update-ref`.
3. **A change in another repository**: a Git command there that does more than read, fetch or
   clone. A repository in a temporary folder (`/tmp`, `/var/tmp`, `/var/folders`) does not count,
   unless the agent pushes from it to a repository elsewhere.
4. **A change on GitHub**: a `gh api` write, a GraphQL mutation, a GitHub or Git MCP tool that can
   change something, and a `gh` command that publishes a release, syncs a repository, pushes a new
   one or starts an agent. A commit, push, pull request or merge made this way follows its own row
   in the table above.
5. **Your GitHub token**, shown or sent with a request.
6. **Code or a write that the hooks cannot read, in a call that names a local control**, and
   writing, moving or deleting many files in the working copy's root or your home folder.
7. **A comment or review in your name**, unless the project
   [turned that ask off](#comments-and-reviews-in-your-name).

When a command cannot be parsed, such as one with a quote that never closes, the hooks look in its
text for the words of a merge, a skipped hook, a force push, a comment or review, and the token.

Every other call that the hooks cannot judge runs, because you could not judge it from the ask
either. Examples are inline code, a variable whose value they do not know, a push whose branch they
cannot read, and a Git change in a temporary folder or in a folder they cannot work out. In
`guarded` and `auto` these calls still ask.

### `guarded` in Codex and the Copilot cloud agent

There nobody can answer an ask, so an ask is a refusal. In `guarded` these hooks therefore drop
every ask: commit, push, pull request, comment, review, weakening and unclear calls get no decision,
and the agent asks you by instruction. Every deny stays: local controls, every merge (agents do not
merge in `guarded`), `--admin` and a sub-agent's commit, push, pull request or merge. Copilot counts
as the cloud agent when `GITHUB_ACTIONS=true` is set in the hook's environment. In `auto` and `yolo`
the asks stay, and Codex gets them as denies.

### Trust the Codex hooks once

Codex runs `.codex/hooks.json` only after you trust it: run `/hooks` in Codex once, and again when
the file changes. Until then Codex runs without the hooks. `autonomy.py status` reminds you when it
runs inside Codex.

### Agents without enforced hooks

VS Code's Copilot agent mode does not read `.github/hooks/`, Copilot CLI skips them in a folder you
have not trusted (add the project to `trustedFolders` in `~/.copilot/config.json`), and Codex skips a
hook file you have not trusted. These agents, and any other agent without the hooks, follow `check` by instruction
only: they are capped at `auto` and never merge.

### Where the hook code comes from

A hook file holds only a small loader. It reads `scripts/autonomy.py` and the hook modules from the
default branch on `origin` as you last fetched it (`origin/HEAD`, or `origin/main` without it), all
from one commit, never from your working copy. So:

- **Editing the hook code in a working copy changes nothing** until the change is merged and
  fetched.
- **A missing or out-of-date default branch denies every call**, reads included: a fresh clone or
  worktree without `origin`'s default branch, or one fetched before the hook modules existed. Run
  `git fetch origin` (and `git remote set-head origin --auto`).
- **Any failure denies**: no Python 3.11 or later on `PATH` outside the project, a missing file, an
  error, or no answer within 25 seconds. The reason names the fix.

### Known limits of the hooks

The hooks catch an honest agent's mistakes. They are not a sandbox against an attacker or a
hostile prompt. If you worry about attacks, run your agents in a sandbox of their own.

- **The hooks read the command text only.** They do not check commands built at run time, script
  files, code run with arguments they cannot see, variables set outside the command, or program
  output used as code. Code that could write asks only when it uses a write word the hooks
  recognise. So a repository script that pushes or opens a pull request from inside Python is not
  seen, nor a script that writes a local control, including `agent_setup.py sync` run from an
  edited working copy.
- **In `yolo`, a push, merge or delete that the hooks cannot read runs without an ask**: in code, in
  a variable, in a file (`gh api graphql -F query=@file`) or behind an option they do not know. So
  does a Git command on a repository that a variable chooses, one in a call that needs very many
  Git lookups, and `gh pr update-branch`. Your branch ruleset still guards the default branch.
- **Not every comment or review in your name is seen.** The hooks do not see one that a script or
  code posts, such as the [review proof](#merging-in-yolo), or an MCP server whose name does not
  show that it works with GitHub or Git. In `yolo` they also miss one they cannot read, such as a
  GraphQL query from a file.
- **Code that starts Git through a module of the project or another library is not seen**, just as
  a script run by its name is not.
- **A reading Git command can run a program that the other repository's own settings name**, such
  as a diff filter. A clone does not copy those settings, and the hooks do not stop an agent from
  running a program in another folder either.
- **Programs on `PATH` are trusted** when their folder is outside the project, even one you can
  write to.
- **Switching or resetting a whole branch** can replace a committed control file, such as a hook
  file.
- **Some hook-path settings are not read**: Lefthook config under `.config/`, and `core.hooksPath`
  at the working copy root or set only in another worktree.
- **Large dependency folders** may make a `find .` ask.
- **Tools of other MCP servers get no decision**, even ones that run commands or write files; only
  GitHub and Git MCP tools are classified.
- **The project decides by folder.** A session started outside the project does not load its hook
  files. In Codex and Copilot, the working directory (`cwd`) in the hook input chooses whose code
  and settings decide.
- **The `main` fallback can be stale.** Without `origin/HEAD`, the hooks read `origin/main`, which
  may be old after the default branch is renamed; run `git remote set-head origin --auto`.
- **A local Copilot run with `GITHUB_ACTIONS=true`** gets the cloud agent's `guarded` rule.
- **Copilot autopilot in `guarded` refuses commits**, because its asks become denies.
- **Codex sub-agents** are held back by instruction only, since Codex does not mark their calls.

## Limits

- **Sub-agents never commit, push, open pull requests or merge**, whatever the mode. They report
  back to the agent that started them.
- **Security fixes wait for you.** An issue, branch, commit or pull request that comes from a
  finding bearing on security needs your agreement in every mode, and so does a force push or a
  push to a branch other than the current one.
- **The agent never changes its own settings.** It does not set `autonomy.mode` or Git `include`
  settings, repoint `origin` or `origin/HEAD`, or write remote-tracking branches by hand or with a
  fetch refspec, even when asked; it gives you the command. A plain `git fetch origin` is fine.
- **The ceiling trusts `origin`.** It is read from `origin`'s default branch, so `origin` should
  be the protected repository, not a fork anyone can push to. If `status` names an unexpected
  branch, run `git remote set-head origin --auto` and check `git remote get-url origin`.
- **An out-of-date script asks.** While your copy of `scripts/autonomy.py` differs from the
  default branch's (on a branch that changes it, or one not yet updated), every answer is ask.
  This catches a stale or accidentally edited copy, not a deliberate edit.
- **Agents without enforced hooks never merge.** An agent whose hooks cannot block commands
  follows the script by instruction and is capped at `auto`. No check enforces this: the script
  cannot tell which agent runs it.
