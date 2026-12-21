# Feature Specification: Discoverable code checks and refactor

**Feature Branch**: `342-spec-023-create-and-approve-spec-and-plan`

**Created**: 2026-12-13

**Status**: Draft

**Input**: `ROADMAP.md` entry 023; user description: "SPECIFY_FEATURE_DIRECTORY=specs/023-discoverable-code-checks-and-refactor — ROADMAP.md entry 023 (Discoverable code checks and refactor): make the toolkit's Python scripts easy for coding agents to find their way around by plain-text search. Repository-only checks catch bare-role file names, function bodies copied across non-test modules, error messages that do not start with literal text, and names imported by another non-test module that have one word or no docstring, starting from a committed baseline of today's violations; then the code in `scripts/` is refactored in Phases (one home for copied helpers; names, docstrings, error messages and snake_case script names; splitting the largest modules) until the baseline holds only entries that 022 removes. The checks, their tests, their baseline and their workflow are excluded from the template export. Out of scope: `evals/`, `scripts/langfuse_tracing_lib/`, `.specify/` scripts, the `gh` and `git` command helpers and their JSON parsing (022), shell and JavaScript files, changing what any command does, a migration path."

## Clarifications

### Session 2026-12-13

- Q: Where does the check run, given that the local Git hook configuration is exported and the check must not be? → A: On every pull request in a repository-only workflow, and locally with one documented command; no Git hook.
- Q: Does the imported-name rule cover module-level constants, which cannot have a docstring? → A: Yes: an imported constant needs a name of at least two words; the docstring part applies only to functions and classes.
- Q: Do names used only through a module loaded with `importlib` count as imported by another module? → A: Yes: the check also follows `module.name` uses of a module bound from `importlib` in the same file.
- Q: Does the feature add a check on module size, or leave it to review? → A: Yes, capped at 800 lines. Revised after the plan review, because a strict "never grows" ratchet would block the code that 020, 022 and others add to today's large modules: no module may be longer than 800 lines unless the baseline lists it; a listed module may change size until it is 800 lines or shorter, and then its entry must be removed; a new module can never be listed.
- Q: Who merges the two `read_comments` copies, which both call `gh` and parse its JSON? → A: 022, with the other `gh` work; 023 merges only the `Refused` and `Failed` exceptions and the TOML string helper.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - A check stops new hard-to-find code (Priority: P1)

The maintainer, or a coding agent working for them, opens a pull request that adds a helper copied
from another module, a one-word function that another module imports, an error message that starts
with an interpolated value, a file called `utils.py`, or enough lines to push a module past 800.
The pull request fails a repository check that names each problem, the file and the name it found,
and what to do instead. Problems that were
already in the code when the check arrived are listed in a committed baseline and do not fail.
When someone fixes a baseline entry but leaves it in the baseline, the check fails too and says to
remove the entry. A pull request that adds an entry to the baseline fails too, so the baseline
only ever shrinks.

**Why this priority**: The check is what keeps the refactor from being undone. It is useful on its
own from the first day, needs nothing from the other stories or from 022, and can land while
other entries still change the same scripts.

**Independent Test**: Add one example of each problem to a scratch branch and see the check fail
with one message per problem; remove one baseline entry's cause and see the check fail until the
entry is removed; run the check on `main` and see it pass.

**Acceptance Scenarios**:

1. **Given** the check and its baseline on `main`, **When** a pull request adds a non-test module
   whose function body is the same as one in another non-test module, **Then** the check fails and
   names both places.
2. **Given** the check, **When** a pull request adds a function that another non-test module imports
   and whose name is one word, or that has no docstring, **Then** the check fails and names the
   definition and one importing module.
3. **Given** the check, **When** a pull request adds an error raised with a message that does not
   start with literal text, **Then** the check fails and names the file and the raise.
4. **Given** the check, **When** a pull request adds a file whose name is a bare role such as
   `utils.py`, `helpers.py`, `config.py`, `types.py`, `constants.py` or `common.py`, **Then** the
   check fails and names the file.
5. **Given** a baseline entry whose problem no longer exists, **When** the check runs, **Then** it
   fails and says which entry to remove.
6. **Given** the check, **When** a pull request makes a module that the baseline does not list
   longer than 800 lines, **Then** the check fails and names the module, its size and the limit;
   **When** a listed module becomes 800 lines or shorter, **Then** the check fails until its entry
   is removed.
7. **Given** the baseline on the pull request's base branch, **When** the pull request's baseline
   has an entry the base does not have, **Then** the check fails and names the entry, unless the
   base has the same rule and name for the file Git reports as renamed to this one; a new entry
   for a renamed file still fails.
8. **Given** the toolkit export of `main`, **When** it is built, **Then** none of the check's files,
   its baseline or its workflow are in it, and the exported template's own tests and checks still
   pass.

---

### User Story 2 - One home for each copied helper (Priority: P2)

A maintainer or agent searching for where a helper is defined finds exactly one definition. The
helpers that today exist as copies in two modules (the `Refused` and `Failed` exceptions in
`open_decisions.py` and `start_work.py`, plus whatever else the check reports) live in one module
that the others import, and `toml_string`'s two implementations in `agent_setup.py` and
`bootstrap.py` become one. `read_comments` stays with 022, since both copies read `gh` output.

**Why this priority**: Copies drift apart and are the clearest risk of the findings. It depends on
the check (to prove nothing new appears) and should land after 022 where both touch the same
scripts.

**Independent Test**: Search the non-test modules for each former copy's definition and find one;
run the full test suite and see it pass unchanged in behaviour; see the baseline lose the
duplicate entries.

**Acceptance Scenarios**:

1. **Given** the refactored scripts, **When** someone searches for the definition of `Refused`,
   `Failed` or the TOML string helper, **Then** each has one definition in a non-test module, and
   both former callers keep their exit codes and the `done` and `todo` details of `Failed`.
2. **Given** both former callers of `toml_string`, **When** they write the same values as before,
   **Then** the output is byte-for-byte the same as before for every value a test pins.
3. **Given** the baseline, **When** this story is done, **Then** it has no duplicate-body entries
   other than those 022 removes.
4. **Given** today's `agent_setup.py` agent definitions, **When** `agent_setup.py sync` writes them
   with the merged helper, **Then** the files are byte-for-byte the same as before.

---

### User Story 3 - Names, docstrings and messages that answer a search (Priority: P3)

A maintainer or agent who sees a name in an import, or an error in a log, finds its definition with
one plain-text search. Generic names that other non-test modules import (for example
`blast_radius.Parser`, `scan` and `recheck`, `display_text.printable`, `quoted`, `cut` and
`inline`, `path_globs.matches` and `check_roadmap_spec_ids.check`) get names of at least two words
and a one-line docstring in plain words; error messages start with literal text that greps back to
the raise; the hyphenated `sync-*.py` scripts get snake_case names.

**Why this priority**: It touches many files and their docs, so it comes after the copies are gone.

**Independent Test**: For each renamed name, one search finds one definition; every reference in
code, tests, docs, skills, workflows and `project-context.toml` paths uses the new name; the
baseline has no entries for these rules other than those 022 removes.

**Acceptance Scenarios**:

1. **Given** a renamed name, **When** someone searches the repository for its old name, **Then**
   only historical records (merged specs, roadmap notes, changelog-like text) still contain it.
2. **Given** a renamed script, **When** a user runs the command the docs now show, **Then** it does
   what the old command did.
3. **Given** the constitution's reference to the `sync-roadmap-issues.py` section of
   `scripts/README.md`, **When** that script is renamed, **Then** the reference still resolves, or it
   was changed through a constitution amendment in its own pull request before the rename.
4. **Given** an error message seen in a log, **When** someone searches for its opening words,
   **Then** the search lands on the raise.

---

### User Story 4 - Each large module answers one question (Priority: P4)

A maintainer or agent who lands in `bootstrap_start.py`, `bootstrap_steps.py` or `blast_radius.py`
from a search finds a module that holds one concept, with the other concepts moved to modules named
after them.

**Why this priority**: The largest gain for reading but the largest diff; it goes last so it works
on code the earlier stories already cleaned.

**Independent Test**: Each of the three modules is smaller and each new module's name says what it
holds; the full test suite passes; reviewers confirm one concept per module (no check can).

**Acceptance Scenarios**:

1. **Given** the split, **When** the test suite and the Repository tools checks run, **Then** they
   pass with no change in commands, effects or message meaning.
2. **Given** the split, **When** the export is built, **Then** the new modules are exported and the
   exported template's checks pass.

### Edge Cases

- A name used only through a module loaded with `importlib` (the hyphenated sync scripts, the
  `project_board.sync` module): it counts as imported when another module uses it as
  `module.name` on a module it bound from `importlib`, including a binding inside a function and a
  chained use such as `project_board.sync.load_issues`.
- An imported module-level constant (for example `OK`, `HEADING`, `PLANNING`): needs a name of at
  least two words; no docstring is required.
- A name imported only by tests: does not count as imported by another module.
- A message built as `"literal: " + value` or `f"literal {value}"`: passes; `f"{value}: ..."`,
  `str(error)` or a variable holding the message: fails.
- An exception raised again without a new message (`raise`, `raise error`, `raise X from error`
  where X has no message argument): not counted.
- `SystemExit` or `sys.exit` with an exit code (a number, or a call that returns one such as
  `sys.exit(main())`): not a message, not counted; with a text message (a string, an f-string, a
  `+` chain or `str(...)`): counted.
- Two functions with the same name but different bodies: not a copy; only identical bodies
  (ignoring their docstrings and the function's own name) count.
- Short bodies (one or two statements, for example a one-line wrapper): too small to count as a
  copy.
- Adding lines above a problem: the entry still matches, because entries are keyed by rule, file
  and name, not by line number.
- Renaming a file that has entries: the entries' paths are updated by the baseline command, which
  follows the renames Git reports; the base-branch comparison accepts them.
- Rewording a non-literal error message, renaming the function around it, renaming a listed name
  or moving a listed function to another file: the old entry is stale and the new violation is not
  in the base baseline, so the pull request must fix the problem it touched.
- Splitting a listed module: each resulting module must be 800 lines or shorter, since a new module
  cannot be listed.
- Code under `evals/`, `scripts/langfuse_tracing_lib/`, `.specify/` and test modules: not checked.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: The repository MUST have one check that reports, for the Python modules in `scripts/`
  outside the excluded areas: bare-role file names; function bodies identical across two or more
  non-test modules; error messages (in `raise` and `sys.exit`) that do not start with literal text;
  names defined in one non-test module and imported by another that have one word, or, for a
  function or class, no docstring; and modules longer than 800 lines.
- **FR-002**: Each report MUST name the rule, the file, the name or raise it found, and what to do
  instead, in one line that starts with literal text.
- **FR-003**: The check MUST read a committed baseline of known violations, keyed by rule, file and
  name (not line number), and MUST fail only on violations missing from the baseline and on
  baseline entries whose violation no longer exists. A module-size entry lists a module that may be
  longer than 800 lines; it is stale once the module is 800 lines or shorter.
- **FR-003a**: The check MUST also read the baseline of a base branch (`origin/main` by default, the
  pull request's base in CI) and fail on any entry the base does not have. The one exception: an
  added entry `(rule, new file, name)` passes only when the base has `(rule, old file, name)` and
  Git reports `old file` renamed to `new file`. No command of the check adds an entry to an existing
  baseline.
- **FR-004**: The first baseline MUST list exactly the violations on `main` when the check lands,
  generated by the check itself, so it is reproducible.
- **FR-005**: The check MUST run on every pull request in a workflow that the toolkit export
  excludes, and MUST be runnable locally with one documented command whose output matches CI's,
  base comparison included. No Git hook runs it.
- **FR-005a**: A name counts as imported by another non-test module when that module imports it
  with an `import` statement, or uses it as `module.name` on a module it bound from `importlib`.
- **FR-006**: The check, its tests, its baseline and its workflow MUST be excluded in
  `scripts/toolkit-export.toml`; the exported template MUST contain none of them and MUST still
  pass its own tests and checks.
- **FR-007**: Test modules (`test_*.py`), `evals/`, `scripts/langfuse_tracing_lib/` and `.specify/`
  MUST NOT be checked. The named test helpers `fake_github.py`, `display_text_testing.py` and
  `skill_text_helpers.py` are checked only for file name and size.
- **FR-008**: The `Refused` and `Failed` exceptions MUST each have one definition that
  `open_decisions.py` and `start_work.py` import, keeping each caller's exit codes and the `done`
  and `todo` details of `Failed`. `toml_string`'s two implementations MUST become one that writes
  valid TOML for every string, including control characters; for every value today's callers
  write, including today's agent definitions, the output stays byte-for-byte the same.
- **FR-009**: Generic names that other non-test modules import MUST be renamed to names of at least
  two words; each function and class among them MUST have a one-line docstring containing the
  plain-words phrase a search would use. Constants need no docstring.
- **FR-010**: Error messages MUST start with literal text; the meaning of each message MUST stay
  the same, its wording MAY change.
- **FR-011**: The hyphenated `sync-*.py` scripts MUST get snake_case names, and every reference to
  them (docs, skills, workflows, tests, `project-context.toml` paths, `docs/rule-map.md`, and the
  file names in the `importlib` loaders of `project_board.py`, `bootstrap_steps.py` and
  `sync-task-issues.py`) MUST be updated in the same pull request; each loader keeps sharing one
  loaded module per process, as today.
- **FR-012**: Before the rename, a constitution amendment in its own pull request MUST change
  principle III's reference to the `sync-roadmap-issues.py` section of `scripts/README.md` into
  wording that names no script file (for example "the roadmap sync section of
  `scripts/README.md`"), so it is valid before and after the rename.
- **FR-013**: `bootstrap_start.py`, `bootstrap_steps.py` and `blast_radius.py` MUST be split so that
  each resulting module holds one concept named by its file name and is 800 lines or shorter.
- **FR-014**: No refactor MAY change what a command does, its exit codes, its effects or the meaning
  of its messages; script names and message wording MAY change.
- **FR-015**: Each Phase that fixes violations MUST remove their baseline entries in the same pull
  request. After the last Phase, the baseline MUST hold only entries whose fix 022 owns and the
  module-size entries of modules over 800 lines that Phase 4 does not split.
- **FR-016**: The `gh` and `git` command helpers and the parsing of their JSON (for example
  `git_output`, `read_comments` and the `gh`-reading `read_json` copies) MUST NOT be refactored by
  this feature; they stay with 022.

### Key Entities

- **Violation**: one finding of the check: its rule, file and name (or a short description of the
  raise), and the line where it was found (shown, not used for matching).
- **Baseline**: the committed list of known violations, keyed by rule, file and name; it can only
  shrink, and the check compares it with the base branch's copy.
- **Rule**: one of the five checks (bare-role file name, duplicate body, non-literal error message,
  one-word or undocumented imported name, module size), each with its own fix hint.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: A pull request that adds any one of the five kinds of problem fails the check with a
  message naming the file and the name, 5 out of 5 kinds.
- **SC-002**: The check runs over all checked modules in under 10 seconds on a developer laptop.
- **SC-003**: The baseline only shrinks: no pull request after the first adds an entry, and after
  the last Phase it holds only entries whose fix 022 owns and size entries of modules Phase 4 does
  not split.
- **SC-004**: For every former copy and every renamed name, one plain-text search for its
  definition in the non-test modules returns exactly one hit.
- **SC-005**: The exported template contains 0 files of the check and passes its own tests and
  checks.
- **SC-006**: Every existing test passes after each Phase without being weakened, skipped or
  deleted.

## Assumptions

- No project uses the template yet, so renamed scripts need no aliases or migration path.
- The rules are the maintainer's working style for this repository; the refactored code is
  exported, the checks are not (constitution principles I and VI).
- Phases 2 to 4 land after 022 where both touch the same scripts; Phase 1 needs nothing from 022.
- 800 lines is the size limit for a module the baseline does not list; whether a module holds one
  concept stays a review judgment.
- 004 is complete, so its Phase 2 no longer holds back the Phase 4 split of the bootstrap modules.
- A plain-text search means a search of the repository's files for a literal string, as a coding
  agent does.
- Shell and JavaScript files are out of scope; a later entry can extend the rules to them.
