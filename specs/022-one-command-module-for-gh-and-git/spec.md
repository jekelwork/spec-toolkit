# Feature Specification: One command module for gh and git

**Feature Branch**: `335-spec-022-create-and-approve-spec-and-plan`

**Created**: 2026-12-19

**Status**: Draft

**Input**: `ROADMAP.md` entry 022; user description: "SPECIFY_FEATURE_DIRECTORY=specs/022-one-command-module-for-gh-and-git — ROADMAP.md entry 022 (One command module for gh and git): put every `gh` and `git` call that the toolkit's Python scripts make behind one command module that owns the command's arguments, working directory and environment (such as the token a call uses), the retry on rate limits, the mapping of failures to errors, and JSON parsing; make `scripts/fake_github.py` its second implementation for tests; replace the runtime swap of `project_board.sync.gh` in `bootstrap_steps.py` by passing the module in; add the module to the `protection-weakened` and `leak-to-template` paths; add a test that fails when a Python script outside the module and the tests starts `gh` or `git` itself. Out of scope: parsing `ROADMAP.md`, narrowing the bootstrap `Env`, shell scripts, changing what any command does, a migration path, platforms other than GitHub."

## Clarifications

### Session 2026-12-21

- Q: Should `gh` and `git` go through one command module, or one module each? → A: One module, with a `gh` entry and a `git` entry that share the error form, working directory and environment handling.
- Q: How does a script choose the token for a `gh` call? → A: The caller marks a call as a board call; only then does the module add the board credential, and it strips that credential from every other call.
- Q: Does the shared test fake also fake `git`? → A: No. The fake covers `gh` only; tests that need Git keep real temporary repositories.
- Q: How is the move split into Phases? → A: Three. Phase 1: the module, the fake, the guard test, and the sync and board scripts and the users of `blast_radius.py`'s `gh`. Phase 2: the bootstrap scripts. Phase 3: the remaining `git` callers. The guard test starts with a list of files not yet moved; each Phase shortens it and Phase 3 empties it.
- Q: Does the rate-limit retry also apply to the interactive bootstrap? → A: Yes, the same policy everywhere; each wait prints one line saying it is waiting for GitHub's rate limit and for how long.

### Session 2026-12-22

- Q: May a script start `git` itself when it cannot import the module? → A: Only a self-contained script that the agent hooks run on its own (021 research R2: they run the default branch's copy of that one file with `python3 -I`, importing nothing from the repository). The guard names each such script, with its reason, in a permanent exception list kept apart from the list of files not yet moved; today that is only `scripts/autonomy.py`.

## User Scenarios & Testing *(mandatory)*

The people served here are the toolkit's maintainers and contributors (people and coding agents)
who change its scripts, and the adopters who run those scripts. Adopters see no new behaviour,
apart from the retry and more uniform error messages described below.

### User Story 1 - Change how the toolkit calls GitHub in one place (Priority: P1)

A contributor needs to change something about every GitHub call the toolkit makes, for example to
add a mark to every body an agent writes (roadmap entry 006), to retry on a rate limit, or to change
which token a call carries. Today they must find and change each script's own way of starting `gh`.
After this feature they change the command module, and every script follows.

**Why this priority**: This is the reason for the entry. 006 waits for it, and every later change to
how scripts reach GitHub gets cheaper and safer once there is one place to make it.

**Independent Test**: Search `scripts/` for Python code outside the command module, the tests and
the self-contained scripts of FR-010 that starts `gh` or `git` or builds their command lines; the
guard test finds none. Then change one behaviour in the module (for example, log every call) and see
it apply to a sync script, a bootstrap script and `start_work.py` without touching them.

**Acceptance Scenarios**:

1. **Given** the toolkit's Python scripts after this feature, **When** the guard test runs, **Then**
   it passes, and it fails with the file and line when a script outside the module, the tests and
   the self-contained scripts of FR-010 starts `gh` or `git` itself.
2. **Given** a `gh` call that GitHub refuses with a rate limit, **When** any script makes it,
   **Then** the call is retried in the same way, with the same limit and the same message, whichever
   script made it.
3. **Given** a `gh` or `git` call that fails, **When** any script makes it, **Then** the failure is
   reported in the same form (what was attempted, the cause GitHub or Git gave), and the script's
   exit code means what it meant before.

---

### User Story 2 - Test a script against one fake GitHub (Priority: P2)

A contributor writes or changes a test for a script that reads or writes GitHub. Instead of writing
a `run` function for that test, or patching that script's private helper, they hand the script the
shared fake, `scripts/fake_github.py`, set up the issues, labels and pull requests the test needs,
and check the calls it recorded.

**Why this priority**: Tests are where the cost of many call styles shows most: today the tests carry
well over a hundred stand-ins and patches of this kind. One fake that every script accepts makes tests
shorter, and a test that forgets to install the fake fails instead of reaching the real GitHub.

**Independent Test**: Run the test suite with no network and no `gh` login; every test that covers a
script's GitHub calls passes through the fake, and none patches a script's own command helper.

**Acceptance Scenarios**:

1. **Given** a test for any script that calls GitHub, **When** it runs, **Then** it uses the shared
   fake through the module, and the fake fails loudly on a command it does not understand.
2. **Given** a test that does not install the fake, **When** the script under test calls `gh`,
   **Then** the call fails at once and nothing reaches GitHub, even with the maintainer's `gh`
   login on the machine.
3. **Given** a script that used to need a runtime swap of another module's function to redirect its
   commands (the bootstrap redirecting the board script's calls), **When** it runs, **Then** both
   scripts call the module directly, and no script replaces a function of another module while it
   runs.

---

### User Story 3 - The board credential reaches only board calls (Priority: P2)

An adopter who opted in to the Projects board stores the board credential as a secret. Today the
sync scripts keep it out of every call except the board's. After the move, the module decides which
token each call carries, and it keeps the same rule: the board credential is used only for calls
that write or read the board, never for other calls, and never appears in an error message or log.

**Why this priority**: Moving the token choice into one place makes the rule easier to check, but a
mistake there would affect every call at once. The rule must hold before and after the move.

**Independent Test**: With a board credential set in the environment, run each sync script against
the fake and check which calls carried it: only board calls did. Force a board call to fail and
check that the error text does not contain the credential.

**Acceptance Scenarios**:

1. **Given** a board credential in the environment, **When** a script makes an issue, label or pull
   request call, **Then** that call does not carry the board credential.
2. **Given** a board credential in the environment, **When** a script makes a board call, **Then**
   that call carries the board credential as its `gh` token.
3. **Given** a board credential in the environment, **When** a script runs `git` or marks a call
   that is not a board command as a board call, **Then** `git` runs without the credential and the
   wrongly marked call is refused before it starts.
4. **Given** a failing call, **When** the module reports it, **Then** no token value appears in the
   report, in the output it keeps, or in what the fake records.

---

### Edge Cases

- A script that the agent hooks run on its own, from the default branch's copy and with
  `python3 -I`, cannot import the module: it starts `git` itself and the guard names it as a
  permanent exception with its reason (FR-010).
- A script runs in a GitHub Actions workflow with `GITHUB_TOKEN` and no `gh` login: calls behave as
  they do today.
- A rate limit outlasts every retry: the call fails with the same kind of error as any other failure,
  naming the rate limit, and the script exits as it does today on a failed call.
- A call is expected to fail sometimes (for example, looking up a label or branch that may not
  exist): the caller can still ask for the result without the module turning it into an error, as
  the scripts' `check=False` calls do today.
- `gh` or `git` is not installed: the module reports which program is missing, in the same
  form for every script.
- A call returns output that is not valid JSON where JSON was asked for: the module reports it as a
  failure of that call, not as a crash.
- A script that is copied into adopters' projects (the template) uses the module: the module is
  copied with it, and the export check lists it.
- A test needs real Git behaviour (for example, a temporary repository with commits): it may still
  run `git` itself, because the tests are outside the guard.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: The toolkit MUST have one command module, with one entry for `gh` and one for `git`,
  through which every Python script in `scripts/`, other than the module itself, the tests and the
  self-contained scripts of FR-010, runs `gh` and `git`.
- **FR-002**: The module MUST own, for each call: the command's arguments, the working directory, the
  environment (including which token the call carries), the retry on rate limits, the mapping of a
  failure to an error, and parsing JSON output when the caller asks for it.
- **FR-003**: Every `gh` call, in every script including the interactive bootstrap, MUST be retried
  on a rate limit with one shared policy (how many times, how long to wait). A rate limit MUST be
  recognised only from `gh`'s own error forms, not from any text in the output, and a command that
  makes several requests and is not safe to repeat (such as creating an issue or a pull request)
  MUST NOT be retried after its first request may have landed. Each wait MUST print one
  line saying it is waiting for GitHub's rate limit and for how long. Today's policy in the sync
  scripts is the starting point.
- **FR-004**: A failed call MUST be reported in one shared form that names what was attempted and the
  cause `gh` or `git` gave. Scripts MUST keep their exit codes and the meaning of their messages; the
  wording of a message MAY change.
- **FR-005**: A caller MUST be able to make a call whose failure it handles itself, and get the exit
  status and output back without an error being raised.
- **FR-006**: The board credential MUST reach only board calls, as today. A caller MUST mark a call
  as a board call to get it; the module MUST refuse the mark on a command that is not a board
  command (the GraphQL API and `gh project`). The module alone reads the board credential (only
  when it is set and not empty), adds it only to marked calls and strips it from every other `gh`
  call and from every `git` call. A check MUST fail when a Python file in `scripts/` other than the
  module and the tests names the board credential.
- **FR-007**: `scripts/fake_github.py` MUST be a second implementation of the module's `gh` entry
  for tests, extended to every `gh` command the moved scripts use, and MUST fail loudly on any
  command it does not understand. It does not fake `git`: tests that need Git keep real temporary
  repositories.
- **FR-008**: Scripts MUST call the module directly; only tests install another runner, through the
  module's own test seam. No script MUST replace a function of another module at runtime; the swap
  of `project_board.sync.gh` in `bootstrap_steps.py` MUST be gone.
- **FR-009**: Tests MUST use the fake through the module instead of their own `run` functions or
  patches of a script's private command helper.
- **FR-010**: A test MUST fail, naming the file and line, when a Python script in `scripts/` outside
  the module and the tests starts `gh` or `git` or builds their command line itself (including through
  a shell, `os.system` or `os.exec*`), or installs or changes the module's runner. Until the last
  Phase, the test MUST hold an explicit list of files not yet moved; each Phase MUST shorten the
  list, the test MUST fail when a listed file no longer needs to be listed, and the last Phase MUST
  empty and remove the list. Separately, the test MUST hold a permanent exception list of
  self-contained scripts that the agent hooks run on their own and that therefore start `git`
  themselves (today only `scripts/autonomy.py`), each keyed by its path under `scripts/` and given
  a reason. A listed script is exempt only from the hits that start or build a `git` command; every
  other rule, and any `gh` hit, still fails it. The test MUST fail when a listed script imports
  anything but standard-library modules, or no longer starts `git`.
- **FR-011**: The module's path and the guard test's path MUST be added to the
  `protection-weakened` and `leak-to-template` irreversible-failure paths in `project-context.toml`,
  and the module MUST be exported to adopters by the toolkit export manifest.
- **FR-012**: No command's effect on GitHub or Git MUST change: the same calls, in the same order,
  with the same inputs, apart from the retries FR-003 adds or drops.
- **FR-013**: The two command helpers already shared today (`gh` in `sync-task-issues.py`, used by
  the sync scripts and the board script, and `gh` in `blast_radius.py`, used by `start_work.py`,
  `work_status.py`, `open_decisions.py` and `pr_blast_radius.py`) MUST end up as thin callers of the
  module or be removed.
- **FR-014**: Tokens MUST NOT appear in what the module reports or keeps: the values of every
  GitHub token variable in the environment, token-shaped strings and credentials in URLs MUST be
  masked in error messages and in the error output (standard error) a call returns or keeps; the
  standard output is returned unchanged because callers parse it. The module MUST
  refuse to start a call whose arguments contain a known token value. The fake records arguments
  and the board mark only, never the environment.
- **FR-015**: Under tests, whether the whole suite or one test file runs, the real `gh` MUST fail
  closed: when no fake is installed, a `gh` call fails at once instead of using the machine's `gh`
  login, also in scripts a test starts as child processes, and a real `git` call cannot reach a
  network remote.
- **FR-016**: `git` calls MUST keep the settings scripts rely on today: no inherited `GIT_*`
  variables where a script isolates itself from the calling repository (the toolkit export), no
  credential prompts, a fixed locale for parsed output, byte output where a script reads file
  contents, and lenient decoding where a script reads paths that may not be UTF-8. Every `git` call
  MUST name its working directory. A `gh` call MUST be able to set a time limit, as the bootstrap
  does today.

### Key Entities *(include if feature involves data)*

- **Command module**: the one place that runs `gh` and `git` for the scripts; holds the retry policy,
  the token rule and the error form.
- **Fake GitHub**: the test implementation of the module; holds in-memory issues, labels, pull
  requests, board items and rate-limit counters, and records every call.
- **Call**: one run of `gh` or `git`: its arguments, working directory, environment, whether its
  failure is the caller's to handle, and whether JSON is expected.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: Outside the module, the tests and the self-contained scripts named in the guard's
  exception list (FR-010), zero Python files in `scripts/` start `gh` or `git` or
  build their command lines (on 2026-12-21: 15 files by the guard's own rule, listed in research
  R1; `autonomy.py` arrived later with 021 and is a self-contained exception), and the guard test
  enforces it.
- **SC-002**: Zero tests patch a script's own command helper or pass a hand-written `run` function
  for GitHub calls (today: well over a hundred such stand-ins and patches across the test files).
- **SC-003**: Every `gh` call in every script that is safe to repeat retries on a rate limit (today:
  only the calls that go through the sync scripts' helper).
- **SC-004**: Adding a mark to every agent-written body (006) needs a change to the module and its
  tests only, not to each script that writes a body.
- **SC-005**: The full test suite passes with no network access and no `gh` login.
- **SC-006**: The bootstrap, the sync workflows and `start_work.py` give the same results on a pilot
  repository before and after the move.

## Assumptions

- No project uses the template yet, so no migration path or compatibility layer for old helper names
  is built.
- The scripts keep their command-line interfaces; only how they reach `gh` and `git` changes.
- Shell scripts (such as `scripts/specify.sh`), GitHub Actions workflow files and the coding agents'
  own `gh` commands are outside this feature.
- Parsing `ROADMAP.md` and narrowing the bootstrap `Env` are separate, possible later work.
- 020 (status labels) has landed; its new calls are moved with the rest.
- The work changes files on the `protection-weakened` and `leak-to-template` paths, so its pull
  requests get a `critical-review` plan and review, and `security-auditor` reviews this spec because
  the module decides which token each call carries.
- The work comes in three Phases (see Clarifications). Phase 1 touches `project_board.py` and
  Phase 2 `bootstrap_github.py` (`protection-weakened`); Phase 3 touches `project_context.py`
  (`protection-weakened`) and `export_toolkit.py` (`leak-to-template`).
- Whether one of the two shared helpers grows into the module, or the module is new and both become
  thin callers, is left to the plan.
