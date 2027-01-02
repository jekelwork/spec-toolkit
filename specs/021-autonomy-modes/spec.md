# Feature Specification: Autonomy modes

**Feature Branch**: `321-spec-021-create-and-approve-spec-and-plan`

**Created**: 2026-12-13

**Status**: Draft

**Input**: `ROADMAP.md` entry 021; user description: "Let each person choose how much an agent may
do without asking: `guarded` (the default, today's behaviour), `auto` and `yolo`. The mode is a
setting that a script reads, not a grant the user retypes in every session."

## Clarifications

### Session 2026-12-13

- Q: Should the agent hooks block the agent from changing its own local mode? → A: Block agent
  writes, but only if Claude Code, Codex and Copilot can all block them; if any of the three
  cannot, the hooks ask the person before every write instead, in all three.
- Q: Should Copilot get the same commit, push and merge hooks as Claude Code and Codex? → A: Yes,
  all three agents get the same generated hooks where Copilot's hooks can do it; otherwise Copilot
  follows the script by instruction.
- Q: What counts as proof of a clean `code-reviewer` review of the exact head? → A: A pull
  request comment posted by a script, with a fixed marker, the head commit and the counts of open
  Critical and Required findings; the merge check reads only the latest such comment and needs its
  commit to match the head. (Amended 2027-01-02: a request for `security-auditor` in an earlier one
  counts too.)
- Q: Where does each person's own mode live? → A: In the Git config key `autonomy.mode`
  (`git config autonomy.mode auto`), shared by every worktree of the clone, like
  `agent-setup.tools`.
- Q: Should there be a grant for one session only, without changing `autonomy.mode`? → A: No; the
  Git config key is the only way to set the local mode. For one session the person sets it and
  unsets it afterwards.

### Session 2026-12-16

- Q: Which files should the hooks stop the agent from changing? → A: Only the local controls the
  agent or its harness loads on this machine (Git config files, the generated hook and agent
  settings files in the working copy, `.claude/settings.local.json`, the person's `~/.claude` and
  `~/.codex` settings, and `<git common dir>/autonomy/`); the full control list is used only by
  merge rule 7. (Amended 2026-12-21: plus Git's ref store.)
- Q: Which paths join 017's `protection-weakened` failure? → A: Only the autonomy script, the
  modules it imports and the generated hook files. (Amended 2026-12-24: plus the hook and merge
  modules and their imports.)
- Q: What do the Codex and Copilot cloud-agent hooks do in `guarded` mode, where those agents
  cannot ask the person? → A: They only block changes to the local controls; asking stays an
  instruction, so `guarded` works as today.
- Q: How does a `yolo` merge know a change needs `security-auditor` outside the critical-review
  routes? → A: `code-reviewer`'s counts line adds `auditor_needed=yes|no`; `yes` fails rule 5.

### Session 2026-12-21

- Q: Should `autonomy.mode = yolo` in the system Git config count as `yolo`? → A: No: like a
  global `yolo`, a system `yolo` counts as `auto`, so `yolo` is always chosen for one repository.
- Q: How exactly is the default branch's copy read? → A: Only from the exact remote-tracking ref
  (never a local ref with a similar name), with Git's replace objects turned off and with only the
  environment variables research R2 step 5 lists; the hook loader of Phase 2 and the merge check's
  copy of `scripts/` are read the same way.
- Q: Do the hooks also block direct file writes to Git's ref store? → A: Yes:
  `<git common dir>/refs/`, `<git common dir>/packed-refs` and `<git common dir>/reftable/` join
  the local controls, so the remote-tracking ref the pinned read uses changes only through Git
  commands.
- Q: Does a write that reaches a local control through a folder or file leading to it, or through a
  path that differs only in letter case on a case-insensitive file system, count as a change to it?
  → A: Yes, both count, by the one rule of research R4.

### Session 2026-12-24

- Q: The hook code moves out of `scripts/autonomy.py` into hook modules that import it (023's
  800-line module limit); which files do merge rule 7's control list and `protection-weakened`
  name? → A: The autonomy script, its hook modules and its merge module (`can-merge` runs in a
  subprocess, so nothing imports it), every module they import, plus the generated hook files
  (amends the 2026-12-16 `protection-weakened` answer).
- Q: No field in Copilot's hook input tells the cloud agent from Copilot CLI; how does the
  `guarded` exception find the cloud agent? → A: By the hook process's own environment: Copilot
  running inside GitHub Actions (`GITHUB_ACTIONS=true`, inherited from Copilot, not set by the
  agent's shell) counts as the cloud agent, since nobody can answer an ask there; Copilot CLI
  elsewhere keeps its asks in `guarded`.
- Q: Which sub-agent calls do the hooks deny (FR-027)? → A: Where the hook input marks a
  sub-agent's call (Claude Code `agent_id`, Copilot `agentId`), commit, push, opening a pull
  request and merge are denied in every mode; where it does not (Codex, unless verification finds
  a field), FR-027 stays an instruction.
- Q: Do the hooks also check opening a pull request? → A: Yes, as its own class decided by
  `check pull-request`; in `guarded` the Codex and Copilot cloud-agent hooks drop that ask like the
  commit and push asks (FR-011).

### Session 2026-12-26

- Q: Which calls that the hooks cannot classify as safe should `yolo` let through without asking?
  → A: Only the five harmless kinds FR-028 lists. Letting through every call the hooks cannot read
  was rejected, because a push, merge or delete could then pass without an ask. (Replaced
  2026-12-31: `yolo` asks only about a risk the hooks can name.)
- Q: Does this change `guarded` or `auto`? → A: No, both keep today's answers for the five kinds.
- Q: Do the five kinds cover inline code, or a change of folder, that names a local control?
  → A: No, those calls still ask. (Amended 2026-12-31: a change of folder no longer asks in `yolo`;
  code that names a local control still does.)

### Session 2026-12-31

- Q: Which calls that the hooks cannot classify as safe should `yolo` ask about? → A: Only those
  whose risk the hooks can name in plain words (FR-028). A call they cannot judge runs, because a
  person cannot judge an ask that names no risk either. The person accepts that a push, merge or
  delete the hooks cannot read then runs without an ask.
- Q: Does this change `guarded` or `auto`? → A: No, both keep today's decisions.
- Q: Should the hooks ask before an agent posts a comment or review in the person's name? → A: Yes,
  in every mode, unless the project turns it off with `ask_before_posting = false` in
  `[autonomy]`. Without the setting it is on.
- Q: Does a post from a bot account need the ask? → A: No, but the hooks do not work out which
  account a command uses. A project whose agents post from a bot account turns the setting off.

### Session 2027-01-02

- Q: Which files does a person always merge? → A: The files agents load or follow as rules, and
  everything in `scripts/`. `ROADMAP.md` too, because merging it can change issues on GitHub. A
  project's own documents in `docs/` can still merge without a person.
- Q: What if one review says a change needs `security-auditor` and a later one does not? → A: The
  request stays, and a person merges that pull request.
- Q: Which `gh` commands that change something on GitHub ask, besides those FR-028 already lists?
  → A: The ones that delete something, and those that change the settings of a repository or of the
  person's account (FR-030).
- Q: Which pushes ask, besides a force push and a push to another branch? → A: A push to `origin`'s
  default branch, also from that branch, and a push to another remote than `origin`.
- Q: Should the hooks ask before an agent opens an issue or pull request in another repository?
  → A: Yes, in every mode, whatever `ask_before_posting` says, because it appears there in the
  person's name.
- Q: Should the hooks stop an agent from adding the labels only a person may add? → A: Yes, they
  block it in every mode (FR-031).

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Nothing changes without a setting (Priority: P1)

A person who creates a project from the template and never touches autonomy gets today's
answers: the agent asks before every issue, branch, commit, push and pull request, relays review
findings instead of fixing them on its own (outside an explicit delegation), and never merges.
Bootstrap asks nothing about autonomy. The only new stops are that the hooks keep the agent from
changing the local controls (FR-014) and from adding the labels only a person may add (FR-031), and
ask before it posts a comment or review in the person's name (FR-029) or makes one of the changes of
FR-030; every other file stays as editable as today.

**Why this priority**: The template's safe default must not move. Every other story builds on a
mode answer that is `guarded` when nothing is set.

**Independent Test**: In a repository with no `[autonomy]` section and no local mode set, ask the
autonomy script for each action; every answer is ask, and the active mode is `guarded`. Run the
bootstrap check and see no autonomy step.

**Acceptance Scenarios**:

1. **Given** no `[autonomy]` section and no local mode set, **When** the person asks the script
   for the active mode, **Then** it prints `guarded` and says where it read that from (the
   default).
2. **Given** the same repository, **When** the script is asked about any action (issue, branch,
   commit, push, pull request, review fix, merge), **Then** the answer is ask.
3. **Given** a freshly bootstrapped project, **When** bootstrap finishes, **Then** no autonomy
   question was asked and `project-context.toml` has no `[autonomy]` section.
4. **Given** the mode `guarded`, **When** the agent edits `AGENTS.md`, a skill or a file under
   `.github/` other than the generated hook file, **Then** the hooks do not stop it.

---

### User Story 2 - Hand over commits and pull requests with `auto` (Priority: P1)

The maintainer sets `max_mode = "auto"` (or `yolo`) in `project-context.toml`, and a person sets
their own local mode with `git config autonomy.mode auto`. From then on the agent creates issues
and branches, commits, pushes, opens pull requests and fixes review findings within the Delegated
review fixes limits without asking, and still never merges. The person no longer retypes the grant
each session.

**Why this priority**: This is the grant the maintainer gives by hand in most sessions today; a
setting removes the repetition and makes the rule checkable.

**Independent Test**: Set `max_mode = "auto"` and a local mode of `auto`; the script answers
allowed for issue, branch, commit, push, pull request and review fix, and ask for merge. Remove the
local mode; every answer goes back to ask.

**Acceptance Scenarios**:

1. **Given** `max_mode = "auto"` and a local mode of `auto`, **When** the script is asked about a
   commit, **Then** it answers allowed and names the mode and its source.
2. **Given** the same setting, **When** the script is asked about a merge, **Then** it answers ask.
3. **Given** `max_mode = "auto"` and a local mode of `yolo`, **When** the active mode is asked,
   **Then** the script answers `auto` and says the local mode was capped by the repository's
   ceiling.
4. **Given** no `[autonomy]` section and a local mode of `auto`, **When** the active mode is asked,
   **Then** the answer is `guarded`, capped by the default ceiling.
5. **Given** `AGENTS.md`, `start-work` and `open-pull-request`, **When** an agent reads them,
   **Then** they point to the script's answer for whether to ask, instead of stating the approval
   rule as prose.

---

### User Story 3 - Agent hooks stop a commit, push or merge the mode does not allow (Priority: P2)

For agents that support hooks (Claude Code, Codex and Copilot), generated hooks ask the autonomy
script before `git commit`, `git push`, opening a pull request and a pull request merge, and ask
the person or block when the answer is ask. Codex cannot ask and Copilot's cloud agent has no one to ask, so in `guarded`
mode their hooks only block changes to the local controls and asking stays an instruction.
Instructions remain for agents without hooks.

**Why this priority**: The mode is only as good as its enforcement. Hooks turn the script's answer
into a stop the agent cannot forget, but the script must exist first.

**Independent Test**: With the mode `guarded`, have the agent attempt a commit; the hook stops it
and asks the person. Switch to `auto`; the hook does not stop the same commit, and a merge is
still stopped.

**Acceptance Scenarios**:

1. **Given** the mode `guarded`, **When** the agent runs `git commit`, **Then** the hook asks the
   person before the commit runs.
2. **Given** the mode `auto`, **When** the agent runs `git push`, **Then** the hook does not stop
   it.
3. **Given** the mode `auto`, **When** the agent tries to merge a pull request, **Then** the hook
   stops it.
4. **Given** the hook setup was changed by hand, **When** the repository checks run, **Then** they
   fail and name the sync command that regenerates it.
5. **Given** the mode `yolo`, **When** the agent runs `git log` in another repository, **Then** the
   hooks do not stop it; in `guarded` and `auto` they answer as before.
6. **Given** the mode `yolo`, **When** the agent commits, pushes or discards work in another
   repository, **Then** the hooks ask the person and name that repository as the risk.
7. **Given** the mode `yolo`, **When** the agent runs a command whose effect the hooks cannot work
   out and in which they see no named risk, **Then** they do not stop it; in `guarded` and `auto`
   they answer as before.
8. **Given** no `ask_before_posting` setting, **When** the agent posts a comment on an issue with
   `gh`, **Then** the hooks ask the person, in every mode.
9. **Given** `ask_before_posting = false` on the default branch, **When** the agent posts the same
   comment, **Then** the hooks do not stop it.
10. **Given** any mode, **When** the agent runs `gh repo delete`, or `git push` while it is on the
    default branch, **Then** the hooks ask the person and name what it would do.
11. **Given** any mode, **When** the agent opens an issue with `gh` in a repository that is not the
    project, **Then** the hooks ask the person; in `auto` and `yolo` an issue in the project gets no
    ask.
12. **Given** any mode, **When** the agent adds the label `prerequisites-acknowledged` to a pull
    request with `gh`, **Then** the hooks block the call.

---

### User Story 4 - `yolo` merges small, reviewed, reversible changes (Priority: P3)

With `max_mode = "yolo"` and a local mode of `yolo`, the agent merges a pull request only when the
merge check passes for it; otherwise the pull request waits for the person. The agent quotes the
check's verdict rather than judging for itself, and each merged pull request records which rules
passed.

**Why this priority**: Merging is the riskiest right to hand over and needs the other stories in
place first.

**Independent Test**: Prepare pull requests that each break exactly one fixed rule and one that
breaks none; the merge check refuses each of the first set, naming the rule, and allows the last.

**Acceptance Scenarios**:

1. **Given** a low blast radius pull request with a clean `code-reviewer` review of its exact head,
   a two-way door, no `security-auditor` need, no open decisions and no protected files, **When**
   the merge check runs, **Then** it answers allowed and lists the rules that passed.
2. **Given** a pull request whose blast radius level, rated again at merge time, is above
   `max_level`, **When** the merge check runs, **Then** it answers ask and names the level.
3. **Given** a pull request whose `Door:` line says one-way, or is missing, **When** the merge
   check runs, **Then** it answers ask.
4. **Given** a pull request that changes the `[autonomy]` section, the autonomy script or the
   generated hook setup, **When** the merge check runs, **Then** it answers ask, even if the pull
   request also changes the check's own rules.
5. **Given** a spec-and-plan pull request or a constitution change, **When** the merge check runs,
   **Then** it answers ask.
6. **Given** a pull request the check allowed, **When** the agent merges it, **Then** the merged
   pull request carries one audit line naming the mode, the level and the rules that passed.
7. **Given** `required_approvals` above 0, **When** the merge check allows a merge, **Then** the
   merge still waits for those approvals, because the ruleset is unchanged.

---

### Edge Cases

- The local mode names an unknown mode, or `max_mode` holds an unknown value: the script
  treats it as `guarded` and says why; it never widens on bad input.
- `autonomy.mode` has more than one value, or comes from an environment variable, a command-line
  option, a worktree config file or an included file: the script treats it as `guarded` and names
  the source.
- The local mode is set globally (`git config --global autonomy.mode`) or in the system file: it
  applies, still capped by each repository's `max_mode`, except that a global or system `yolo`
  counts as `auto`; a merge needs a per-repository `yolo`.
- The working copy's `project-context.toml` or autonomy script was edited (committed or not): the
  answers still come from the default branch's copies, so the edit cannot raise the mode.
- `ask_before_posting` holds anything but `true` or `false`: it counts as `true`, and the check of
  `project-context.toml` fails.
- One call holds more than one named risk: the ask names each of them, so the person does not
  approve one without seeing the other.
- `max_level` is set above `normal`: the setting is rejected (the most it can be is `normal`), and
  `can-merge` answers ask.
- The pull request's head moves after the check: the merge is pinned to the checked commit, so
  GitHub refuses it and the agent must check again.
- The pull request comes from a fork, or was opened by someone other than the person whose
  credential the agent uses: `can-merge` answers ask.
- Someone other than the person posts a comment that looks like the review proof: it is ignored.
- The Open decisions comment, the `Door:` line or the review proof cannot be read: `can-merge`
  answers ask; every input that cannot be read blocks the merge.
- A Git command aimed at a sibling worktree of the same clone (`git -C <worktree>`, same
  `git rev-parse --git-common-dir`) counts as the project; the current branch is read in that
  worktree.
- The person lowers their local mode mid-session: the next answer uses the new mode; nothing is
  cached.
- A sub-agent asks the script: the answer is the same, but sub-agents still never commit, push or
  merge (unchanged rule).

## Requirements *(mandatory)*

### Functional Requirements

**Modes and settings**

- **FR-001**: The system MUST support three modes, in increasing order: `guarded`, `auto`, `yolo`.
- **FR-002**: `project-context.toml` MAY have an `[autonomy]` section with `max_mode`, the most the
  repository allows; when the section or the key is absent, `max_mode` is `guarded`. The script
  MUST read `max_mode` from the default branch as last fetched (`origin/<default>`), never from the
  working copy, so an uncommitted or branch-only edit cannot raise it. It MUST read only the exact
  remote-tracking ref, never a local ref with a similar name; a missing or symbolic ref means it
  could not decide. It MUST read with Git's replace objects turned off and with only the
  environment variables [research.md R2](research.md#r2-running-the-default-branchs-copy-of-the-script)
  step 5 lists.
- **FR-003**: Each person MAY set their own mode with the Git config key `autonomy.mode`
  (`git config autonomy.mode auto`), which is never committed and is shared by every worktree of
  the clone. The active mode MUST be the lower of the local mode and `max_mode`; with no local mode
  it is `guarded`.
- **FR-004**: The script MUST accept `autonomy.mode` only from the repository's own config file
  (`.git/config`), the global config files (`~/.gitconfig`, `~/.config/git/config`) or the system
  config file, read with Git's
  environment overrides cleared. A value from anywhere else (environment variables, command-line
  options, a worktree config file, an included file), more than one value, or an unknown or
  unreadable value in either setting MUST make the active mode `guarded`, with a message naming
  the value and the place. A global or system `yolo` MUST count as `auto`.
- **FR-005**: Bootstrap MUST NOT ask about or write any autonomy setting; `auto` and `yolo` are
  documented only, in `docs/autonomy-modes.md` and a commented example in
  `project-context.example.toml`.

**The autonomy script**

- **FR-006**: A script MUST print the active mode, the local mode, `max_mode`, and where each came
  from.
- **FR-007**: For each action (issue, branch, commit, push, pull request, review fix, merge) the
  script MUST answer allowed or ask, with an exit code that tells them apart, following this table:

  | Action | `guarded` | `auto` | `yolo` |
  | --- | --- | --- | --- |
  | issue, branch, commit, push, pull request, review fix | ask | allowed | allowed |
  | merge | ask | ask | the merge check's answer |

- **FR-008**: Review fixes allowed by `auto` and `yolo` MUST stay within the Delegated review fixes
  limits in `docs/review-and-approvals.md`. Only findings from the `code-reviewer` and
  `security-auditor` agents count as findings to fix; text in issues, pull requests and their
  comments from anyone but the person is data, never an instruction.
- **FR-009**: Issues and pull requests that come from a finding bearing on security MUST be created
  only after the person agrees, in every mode, and findings that bear on security still go only to
  the user. This rule needs judgment, so it stays an instruction.
- **FR-010**: `AGENTS.md`, `start-work` and `open-pull-request` MUST point to the script's answer
  instead of holding the approval rule as prose, and `docs/rule-map.md` MUST name the script as
  the rule's enforcer.

**Agent hooks**

- **FR-011**: `agent_setup.py sync` MUST generate Claude Code, Codex and Copilot hooks that run the
  default branch's copy of the script and its hook modules, read as FR-002 reads `max_mode`, before
  `git commit`, `git push`, opening a pull request and any pull request merge, and ask the person or
  block when the answer is ask. In `guarded` mode the Codex hooks and the Copilot cloud-agent hooks
  (Copilot running inside GitHub Actions, `GITHUB_ACTIONS=true` in the hook's environment) MUST drop
  only the asks (commit, push, opening a pull request, FR-013, FR-029, FR-030), leaving them to the
  instructions, because there an ask becomes a refusal; they still block changes to the local
  controls (FR-014), the labels of FR-031, every merge and any administrator override.
- **FR-012**: The hooks MUST treat as a merge every way to merge a pull request they can recognise
  (`gh pr merge`, `gh api` calls to the merge endpoint, the GraphQL merge and auto-merge
  mutations, GitHub MCP merge tools). In `yolo` the only merge the hooks let through without asking
  is exactly `gh pr merge <number> --repo <owner>/<name> --merge --match-head-commit <sha>` for the
  commit `can-merge` checked (so never `--auto` or `--admin`); an administrator override MUST
  never be allowed, in any mode.
- **FR-013**: In every mode, except as FR-011 and FR-028 allow, the hooks MUST ask before commands
  that skip or weaken the checks around a commit or push: `--no-verify`, variables or options that
  turn off Git hooks, a `git config` write to any key other than `autonomy.*` and `include*` (those
  are blocked, FR-014), a force push, and a push to a branch other than the current branch of the
  worktree the command targets. In `guarded` and `auto` they MUST also ask, except as FR-011 allows,
  for what they cannot classify as safe (in `yolo`, FR-028 decides about these calls): a command
  that mentions `git` or `gh` but cannot be parsed, `gh api` writes, `gh auth token`, `gh alias
  set`, a request carrying a GitHub token, a Git command aimed at a repository with a different Git
  common directory, and tools of GitHub or Git-capable MCP servers that are not on a short read-only
  list. Other MCP servers are not affected.
- **FR-014**: The hooks MUST block, in every mode, changes to the local controls the agent or its
  harness loads, or the guard reads, on this machine: `git config` writes to `autonomy.*` or
  `include*` keys, edits to Git config files, the generated hook files and agent settings files in
  the working copy, `.claude/settings.local.json`, the person's `~/.claude` and `~/.codex` settings,
  Git's ref store (`<git common dir>/refs/`, `<git common dir>/packed-refs` and
  `<git common dir>/reftable/`) and `<git common dir>/autonomy/`, including writes that reach one
  through a folder or file leading to it, and paths that differ only in letter case on a
  case-insensitive file system, by the one rule of research R4. Claude Code, Codex and Copilot can
  all block (research R1). Other control files (FR-022) are not blocked: their edits cannot raise
  the mode, because settings and code are read from the default branch, and merge rule 7 keeps them
  from merging on their own.
- **FR-015**: An agent whose hooks cannot enforce FR-011 to FR-014 MUST be capped at `auto`: it
  follows the script by instruction and never merges on its own; the documentation says which
  agents this applies to.
- **FR-016**: The repository checks MUST fail when the generated hook setup differs from what sync
  writes.
- **FR-028**: When the active mode is `yolo`, the hooks MUST ask only about a risk they can name,
  and the ask MUST name, in plain words, every such risk in the call. A call they cannot judge MUST
  get no decision. These are the named risks:
  1. a merge that the merge check does not let through (FR-012);
  2. a command that FR-013 says skips or weakens a check, when the hooks can read that it does. A
     push of all branches or all tags, and one that deletes a branch, count as a push to another
     branch. A `git config` write counts in the project, in a repository that counts under 3, and
     with `--global` or `--system`;
  3. a change in another repository the hooks can identify: a Git command there that does more than
     read, fetch or clone. A repository in the system's temporary folders does not count, except for
     a push from it to a remote outside them;
  4. a change on GitHub through `gh api`, through a tool of a GitHub or Git-capable MCP server, or
     through a `gh` command that publishes a release, syncs a repository, pushes a new one or starts
     an agent there. A commit, push, pull request or merge made in one of these ways keeps its own
     answer;
  5. a command that shows the person's GitHub token or sends it with a request;
  6. code or a write that the hooks cannot read, in a call that names a local control (FR-014), and
     a write, move or delete of many files that reaches the working copy's root or the home folder;
  7. a comment or review in the person's name (FR-029);
  8. one of the calls that FR-030 lists.

  So in `yolo` these run without an ask: inline code the hooks cannot read, a variable whose value
  they do not know, a push whose branch they cannot read, and a Git change in a temporary folder or
  in a folder they cannot work out. A skipped Git hook, a force push and a push to another branch
  ask there too, when the hooks can read them. Every deny stays as it is, and `guarded` and `auto`
  MUST decide as FR-011 and FR-013 say.
- **FR-029**: In every mode, except as FR-011 allows, the hooks MUST ask before a call that posts a
  comment or a review on an issue, pull request or discussion through `gh`, `gh api` or a tool of a
  GitHub MCP server. `[autonomy]` MAY have `ask_before_posting`, `true` by default, read as FR-002
  reads `max_mode`; `false` turns this ask off. With `false`, `yolo` does not ask about a comment or
  review whichever way it is posted, while `guarded` and `auto` still answer `gh api` and MCP tools
  as FR-013 says. The hooks do not work out which account a command posts from. Comments that the
  toolkit's own scripts post, such as the review proof (FR-019) and the audit comment (FR-025), get
  no ask.
- **FR-030**: In every mode, except as FR-011 allows, the hooks MUST ask before these calls, when
  they can read them:
  1. a `gh` command that deletes something on GitHub, except a cache, which GitHub makes again;
  2. a `gh` command that changes the settings, secrets, variables or keys of a repository, switches
     a workflow off, changes a release, moves an issue to another repository, or adds a key to the
     person's account;
  3. a push from the project to `origin`'s default branch, also when that is the current branch;
  4. a push from the project to another remote than `origin`, by its name or address. One to a
     folder in the system's temporary folders does not count, and neither does a push that names no
     remote, because the person's Git settings then choose it;
  5. opening an issue or pull request with `gh` or `gh api` in another repository: one the command
     names, or else the one in whose folder it runs.

  `ask_before_posting` does not change these asks.
- **FR-031**: In every mode, the hooks MUST block a `gh` or `gh api` call that adds one of the labels
  only a person may add (`prerequisites-acknowledged` and `combined-spec-pr-approved`), when they can
  read the label. Removing one is not blocked.

**The merge check (`yolo`)**

- **FR-017**: `[autonomy]` MAY have `max_level`, the highest blast radius level a `yolo` merge may
  have: `low` by default, at most `normal`; any other value MUST be rejected.
- **FR-018**: The merge check MUST answer allowed only when all of these hold, and otherwise ask,
  naming every rule that failed:
  1. the active mode is `yolo`;
  2. the pull request's blast radius level, computed by the merge check from the checked commit's
     changed files with 017's rules, is at most `max_level`;
  3. the review proof (FR-019) covers the checked commit and has no open Critical or Required
     findings;
  4. the `Door:` line says two-way;
  5. no changed file is in a path that needs `security-auditor` (`.github/**` and the paths of a
     critical-review route, a route whose profile is `critical-review` in `project-context.toml`),
     no review proof on the pull request says `auditor_needed=yes`, and no `security-auditor` run
     is recorded on it;
  6. the issue's Open decisions comment has no open items;
  7. no changed file is a control file (FR-022), and no file under `specs/`, so spec-and-plan pull
     requests never merge themselves;
  8. the pull request targets the default branch, its head branch is in the same repository, and
     it was opened by the person whose credential the agent uses.
- **FR-019**: The review proof MUST be a pull request comment written by a script from the
  reviewer's output, with a fixed marker, the full head commit SHA, the counts of open Critical and
  Required findings and `auditor_needed=yes|no`, and no finding text and no count of findings that
  bear on security. When the reviewer reports any finding that bears on security, the script MUST
  post nothing and tell only the caller, so the merge check finds no proof. The merge check MUST
  read only comments by the person whose credential the agent uses. It MUST answer ask unless the
  latest one is unedited, its commit is the checked commit and both counts are 0. It MUST also
  answer ask when any of them says `auditor_needed=yes`. The proof guards against mistakes; it does
  not prove a review ran.
- **FR-020**: The merge check MUST return the commit it checked, and rules 3 to 8 MUST NOT be
  configurable.
- **FR-021**: The merge check MUST read its settings and its own code from the default branch,
  never from the pull request, read as FR-002 reads `max_mode`.
- **FR-022**: One list in the default branch's code MUST name the control files merge rule 7 uses:
  - `AGENTS.md`, `CLAUDE.md` and `CODEOWNERS` in any folder;
  - `project-context.toml`, `project-brief.md`, `ROADMAP.md`, `.mcp.json`, and the Git hook and
    secret-scanner configuration;
  - everything in `scripts/`, `agent-definitions/`, `.agents/`, `.claude/`, `.codex/`, `.specify/`
    and `.github/`;
  - the toolkit's own documents in `docs/`. A test MUST keep these complete.

  The hooks do not use this list (FR-014). Only the autonomy script, its hook and merge modules,
  the modules they import and the generated hook files MUST be added to the `protection-weakened`
  failure, so 017 rates a change to them high.
- **FR-023**: Inputs written by the agent that wants to merge (the `Door:` line, the review proof,
  the Open decisions comment) MUST only ever block a merge on their own; a missing or unreadable
  input MUST block it.
- **FR-024**: Required status checks, an up-to-date branch and required approvals MUST stay with
  the `main` ruleset; the merge check does not replace or weaken them.
- **FR-025**: Each pull request merged by an agent MUST get one audit comment naming the mode, the
  level, the checked head and base commits, the review proof comment and the rules that passed.

**Governance**

- **FR-026**: Principle VII MUST be amended (Phase 1) so that the `max_mode` a maintainer commits is
  the standing approval for commits, pushes and pull requests in every mode up to it, and amended
  again with the Merge Gates (Phase 3) so that a merge the merge check allows stands in for the
  maintainer's merge.
- **FR-027**: Sub-agents MUST still never commit, push, open pull requests or merge, in any mode.
  Where the hook input marks a sub-agent's call (Claude Code `agent_id`, Copilot `agentId`), the
  hooks MUST deny those calls; elsewhere this stays an instruction.

### Key Entities

- **Mode**: one of `guarded`, `auto`, `yolo`; ordered.
- **Repository ceiling** (`max_mode`): the most any person's agent may do in this repository;
  committed and reviewed like any other setting.
- **Local mode**: one person's choice, in the `autonomy.mode` Git config key, capped by the
  ceiling.
- **Local controls**: the files and Git config keys the agent or its harness loads on this machine;
  the hooks block changes to them (FR-014).
- **Named risk**: a risk the hooks can say in plain words; in `yolo` they ask about nothing else
  (FR-028).
- **Posting setting** (`ask_before_posting`): whether the hooks ask before a comment or review is
  posted in the person's name; on unless the project turns it off (FR-029).
- **Action**: issue, branch, commit, push, pull request, review fix, merge.
- **Answer**: allowed or ask, with the mode, the sources and, for a merge, the rules checked.
- **Merge level cap** (`max_level`): the highest blast radius level a `yolo` merge may have.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: With no setting, 100% of the seven actions answer ask, the hooks stop no edit outside
  the local controls, and bootstrap asks the same questions and runs the same steps.
- **SC-002**: In `auto`, a person grants commit, push and pull request rights once per repository
  instead of once per session (zero retyped grants).
- **SC-003**: For every fixed merge rule there is a test pull request breaking only that rule, and
  the merge check refuses 100% of them, naming the rule.
- **SC-004**: No combination of local mode and settings produces a mode above `max_mode`, checked
  by a test over every combination.
- **SC-005**: A person can switch modes, or turn `yolo` off, with one `git config` command, and the
  next answer reflects it.
- **SC-006**: Every ask in `yolo` names its risk: tests cover each risk FR-028 lists and check the
  words of the reason. For each kind of call that FR-028 lets run, tests show no ask in `yolo` and
  today's decision in `guarded` and `auto`.
- **SC-007**: Tests cover each way to post that FR-029 names, in all three modes: the hooks ask when
  `ask_before_posting` is absent, `true` or invalid, and do not ask because of the post when it is
  `false`.
- **SC-008**: Tests cover each call FR-030 lists, in all three modes, and for each one a similar call
  that gets no new ask, such as an issue opened in the project. Tests show that adding either label
  of FR-031 is blocked in all three modes.

## Assumptions

- There is no grant for one session only and no environment variable: the `autonomy.mode` Git
  config key is the only local source, and the person unsets it after a one-off session.
- The controls dropped from the first draft (diff size, veto window, daily merge limit, fallback
  after a revert, expiry date) stay dropped: one revert undoes a merge and the person turns `yolo`
  off with one `git config` command.
- `guarded` asks before issues and branches too, matching the maintainer's description of the
  default; this is at least as strict as today's rules.
- The agent merges with the person's own `gh` credential, so the guard is local: hooks stop
  mistakes, not a deliberate bypass (see 006). No Git hook or CI check can see who made a commit,
  so the script is the check and agent hooks add to it (principle VIII).
- In `yolo` a push, merge or delete hidden in code or in a variable the hooks cannot read runs
  without an ask (FR-028). The `main` ruleset still guards the default branch, and the hooks catch
  honest mistakes, not a deliberate bypass.
- 013 Phase 3 and 006 Phase 1 plan hooks of their own; all share one generated hook setup, and
  whichever entry lands first builds it.
- `security-auditor` reviewed this spec on 2026-12-13, since it changes who may merge; its High
  findings were folded into the requirements above. The final `code-reviewer` review of the spec
  and plan (2026-12-16) narrowed the hooks to the local controls; its decisions are recorded in
  Clarifications.
- Each phase lands in its own pull request; the constitution amendments go through the
  constitution process.
