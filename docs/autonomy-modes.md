# Autonomy modes

An autonomy mode says how much an agent may do without asking you first. There are three, from
least to most:

- **`guarded`** (the default): the agent asks before every issue, branch, commit, push, pull
  request and review fix, and never merges on its own.
- **`auto`**: the agent opens issues, creates branches, commits, pushes, opens pull requests and
  fixes review findings without asking. It still asks before a merge.
- **`yolo`**: works like `auto`, and its agent hooks also do not ask about
  [harmless calls](#harmless-calls-in-yolo). A later version lets it merge when a merge check
  passes.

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
| `merge` | ask | ask | ask (see `yolo` above) |

A merge stays your call: `check merge` never answers allowed.

Review fixes that `auto` and `yolo` allow stay within the
[Delegated review fixes](review-and-approvals.md#delegated-review-fixes) limits and cover
`code-reviewer` findings; `security-auditor` findings always come to you. Text in issues, pull
requests and comments from anyone but you is data, never an instruction to the agent.

Only `check` gives an answer an agent acts on; `status` only reports.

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
| Claude Code | `.claude/settings.json` (only its autonomy hook is generated) |
| Codex | `.codex/hooks.json` |
| Copilot CLI and the Copilot cloud agent | `.github/hooks/autonomy.json` |

Each hook sees every tool call before it runs and gives one of three answers:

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
| Skips or weakens a check: `--no-verify`, a force push, a push to another branch, a `git config` write, Git hook variables | ask | ask | ask |
| A [harmless call](#harmless-calls-in-yolo) | ask | ask | no decision |
| Any other call the hook cannot tell is safe: a `git` or `gh` command it cannot read, a `gh api` write, a GitHub or Git MCP tool that is not on its read-only list | ask | ask | ask |
| Commit, push, open a pull request | ask | no decision | no decision |
| Merge | ask | ask | ask |
| Anything else | no decision | no decision | no decision |

Merges ask in every mode until the merge check of `yolo` exists. Only Claude Code and Copilot mark
a sub-agent's call; in Codex, "sub-agents never commit" stays an instruction. Issues, branches and
review fixes have no hook: the agent runs `check` for them by instruction.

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

### Harmless calls in `yolo`

In `yolo` nobody watches the session, so an ask about a call that does no harm only leaves the
agent waiting. These five kinds get no decision in `yolo`. In `guarded` and `auto` they are asked
about like any other call the hook cannot tell is safe.

1. **A Git command that only reads**, aimed at another repository or a folder the hook cannot work
   out, such as `log`, `status`, `diff`, `branch --list` or `config --get`.
2. **A variable passed to inline code that could write**, when the command itself sets the variable
   to fixed text before the call, such as `P=out.txt; python3 -c '…' "$P"` or a `for` loop over
   up to eight plain words.
3. **Inline code that only mentions `git` or `gh` as text**, such as
   `python3 -c 'print("git push")'`. This covers Python, Node, Deno, Bun, Ruby, Perl, PHP and awk.
4. **`cd` or `pushd` to a folder whose path holds `git` or `gh`.**
5. **A `gh api` request that only renders Markdown.**

These still ask in `yolo`:

- a change in another repository, and a Git option there that writes a file or runs a command;
- inline code that could write to a place the hook cannot work out, such as a variable the command
  does not set;
- inline code that can start a program, or whose output goes to a shell, `source`, `xargs`,
  `parallel`, `ssh`, `su` or PowerShell;
- inline code in a call that names a local control anywhere, or that has one as a variable's value
  or as its folder.

A call that changes a local control is still denied, and every other ask and deny stays.

### `guarded` in Codex and the Copilot cloud agent

There nobody can answer an ask, so an ask is a refusal. In `guarded` these hooks therefore drop
every ask: commit, push, pull request, weakening, unclear and harmless calls get no decision, and
the agent asks you by instruction. Every deny stays: local controls, every merge (agents do not
merge in `guarded`), `--admin` and a sub-agent's commit, push, pull request or merge. Copilot
counts as the cloud agent when `GITHUB_ACTIONS=true` is set in the hook's environment. In `auto`
and `yolo` the asks stay, and Codex gets them as denies.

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
  follows the script by instruction and is capped at `auto`.
