# Research: Discoverable code checks and refactor

Decisions for the plan. Each names what was chosen, why, and what else was considered.

## D1 — One script, one test module, one baseline file

- **Decision:** `scripts/check_discoverable_code.py` holds the check, colocated with
  `scripts/test_check_discoverable_code.py`; the baseline is `scripts/discoverable_code_baseline.txt`.
  All three are excluded in `scripts/toolkit-export.toml`.
- **Rationale:** the file names say what they hold and grep uniquely; colocated tests follow the
  repository's layout; three exclude lines keep the export rule simple.
- **Alternatives:** a package under `scripts/discoverable_code/` (more files for one concept);
  adding the rules to `repository_checks.py` (exported, so the template would get them).

## D2 — Parse with the standard library `ast` module

- **Decision:** every rule reads the source with `ast.parse`; nothing is imported or run.
- **Rationale:** the Technology Baseline allows only the standard library; parsing without
  importing is safe and fast (well under the 10-second target for about 55 modules).
- **Alternatives:** `pylint` or `ruff` custom rules (third-party); regular expressions (cannot see
  function bodies or raise arguments reliably).

## D3 — Which files are checked

- **Decision:** the `.py` files in `scripts/` and its subfolders, except `test_*.py`,
  `scripts/langfuse_tracing_lib/` and `scripts/__pycache__/`. A module that only test modules import
  (for example `fake_github.py`, `display_text_testing.py`, `skill_text_helpers.py`) is a test
  helper: its definitions are not checked for the imported-name rule, but it still counts for the
  file-name and size rules. `evals/` and `.specify/` are outside `scripts/`, so they are never read.
- **Rationale:** FR-007 and the spec's edge cases; test helpers are imported only by tests, which
  the spec says do not count as "another module".
- **Alternatives:** a configurable include list (more to maintain for one repository).

## D4 — Rule: bare-role file name

- **Decision:** a checked file fails when its stem, ignoring leading underscores, is one of
  `utils`, `util`, `helpers`, `helper`, `types`, `config`, `common`, `misc`, `handlers`,
  `constants`, `lib`, `core`, `base`. `__init__.py` and `__main__.py` pass. Key: the file path.
- **Rationale:** these are the role words the write-discoverable-code rules name; a domain prefix
  (`skill_text_helpers.py`) passes because the stem is not the bare word.
- **Alternatives:** flag any stem ending in a role word (would flag good names such as
  `skill_text_helpers.py`).

## D5 — Rule: function body copied across modules

- **Decision:** for every top-level function (and method) in a checked non-test module, take its
  arguments and body without its docstring and name, dump it with `ast.dump`, and group equal
  dumps. A group with sites in two or more different files fails, one violation per site. Bodies
  with fewer than three statements are ignored. Key: `file` and `function name`; the message names
  the other sites.
- **Rationale:** exact structural equality has no false positives and ignores comments,
  formatting and docstrings; the three-statement floor skips one-line wrappers, which the spec
  says are not copies.
- **Alternatives:** a similarity ratio (finds near copies but needs a judgment threshold and
  reports pairs that differ in behaviour, as the audit showed for `phase_title`); flagging equal
  names (the audit's 35 names were mostly different functions).

## D6 — Rule: error message without a literal opening

- **Decision:** for every `raise E(...)` whose first positional argument (or `message=` keyword)
  is a message, the message passes when it is a string literal, an f-string whose first part is
  literal text with at least one non-space character, or a `+` chain whose leftmost operand
  passes. It fails when it is a name, attribute, call, subscript, or an f-string that starts with
  an interpolated value. Raises without arguments, re-raises (`raise`, `raise error`) and
  non-string first arguments (`SystemExit(1)`) are not messages. Key: the enclosing function's
  qualified name and the message source from `ast.unparse`, cut to 80 characters, so the key
  survives moved lines.
- **Rationale:** FR-010 and the spec's edge cases; the source text keeps two raises in one
  function apart.
- **Alternatives:** line numbers in the key (break on every edit above the raise); checking
  `print` and logging calls too (out of scope; the rule is about errors that land in logs and
  terminals through exceptions).

## D7 — Rule: one-word or undocumented imported name

- **Decision:** build an index of the checked modules by module name (a hyphenated file maps to
  its stem). A name counts as imported when another checked non-test module has
  `from <module> import <name>`, or `import <module>` and uses `<module>.<name>`, or binds a module
  from `importlib` and uses `<binding>.<name>` (FR-005a). An `importlib` binding is a name assigned
  from `importlib.util.module_from_spec`, `importlib.import_module`, or a same-file function whose
  body loads a module with `spec_from_file_location` and a literal file name (the pattern of
  `project_board._load_sync`, `bootstrap_steps._load_roadmap_sync` and
  `sync-task-issues.load_status_sync` today), or from another module's such binding
  (`sync = project_board.sync` in `sync-roadmap-issues.py`). For each imported
  name defined at the top level of its module:
  - a name of one word fails (words split on `_` and on lower-to-upper case changes, leading
    underscores ignored; dunder names are skipped);
  - a function or class without a docstring fails;
  - a constant (an upper-case assignment) needs only two words.

  Key: the defining file and the name; the message names one importing module.
- **Rationale:** the clarified answers (constants, `importlib`); following attribute use catches
  `blast_radius.gh`-style calls, which the audit showed are the common form.
- **Alternatives:** checking every public name (286 findings, mostly names no other module uses).

## D8 — Rule: module size ratchet

- **Decision:** a checked file longer than 800 lines fails unless the baseline has a size entry
  for it; with an entry, it fails when it is longer than the recorded size, and when it is
  shorter, until the entry is lowered. Lines are counted as `len(text.splitlines())`. Key: the
  file path; the entry also stores the size.
- **Rationale:** the clarified ratchet; 800 lines sits below the five modules the audit found
  over 1,200 and above most of the rest.
- **Alternatives:** counting only code lines (harder to explain; the rule is about how much a
  reader lands in).

## D9 — Baseline format and commands

- **Decision:** a plain text file, one entry per line, sorted, tab-separated:
  `rule<TAB>file<TAB>name[<TAB>size]`, with `#` comment lines allowed at the top. The check runs
  with no arguments. `--init-baseline` writes the first baseline and refuses when the file already
  exists. `--prune-baseline` removes stale entries and lowers recorded sizes, and never adds an
  entry. There is no option that adds entries to an existing baseline.
- **Rationale:** text diffs show each fixed entry on its own line; JSON would be reformatted by
  Prettier and TOML would need a hand-written writer; having no "add" option makes "the baseline
  only shrinks" a property of the tool (SC-003), not of review.
- **Alternatives:** a JSON baseline (Prettier reflows it); regenerating the whole baseline on demand
  (lets new violations in silently).

## D10 — Output and exit codes

- **Decision:** one line per problem, starting with a literal rule label, for example
  `Duplicate function body: scripts/a.py read_comments (also in scripts/b.py); move it to one
  module and import it`. Exit 0 when nothing fails, 1 when something fails, 2 on a usage error
  or a file that cannot be parsed. Output is the same locally and in CI.
- **Rationale:** FR-002 and the repository's exit-code convention (`roadmap_status.py`,
  `start_work.py`).

## D11 — Where it runs

- **Decision:** a new `Discoverable code` job in `.github/workflows/toolkit-source.yml`, which is
  already excluded from the export and runs on `pull_request` with `contents: read`. The
  maintainer adds `Discoverable code` to the required status checks of this repository's `main`
  ruleset, as was done for `Toolkit export`, and `docs/publishing.md` records it. No Git hook runs
  it; the local command is `python3 scripts/check_discoverable_code.py`.
- **Rationale:** the clarified answer; reusing the source-only workflow means no new workflow file
  to exclude and no new trigger or permission (constitution principle V).
- **Alternatives:** a new workflow file (one more exclude line, same effect); a step in the
  exported `Repository tools` job (would ship to the template).

## D12 — The `sync-*.py` renames and the constitution

- **Decision:** Phase 3 renames `sync-project-status.py`, `sync-roadmap-issues.py` and
  `sync-task-issues.py` to snake_case. Before that pull request, a PATCH amendment of the
  constitution through `speckit-constitution`, in its own pull request, changes principle III's
  reference to the new name. The maintainer approves the amendment.
- **Rationale:** FR-012; a heading that keeps the old name would leave the old spelling in the one
  place a reader is told to look.
- **Alternatives:** keeping the `scripts/README.md` heading under the old name (a stale name, which
  the rules forbid).

## D13 — Order with 022 and other entries

- **Decision:** Phase 1 starts as soon as this plan merges. Phases 2 to 4 start after 022's
  pull requests that touch the same scripts have merged, and check for conflicts with 006, 020 and
  021 using `start_work.py`'s overlap report.
- **Rationale:** the roadmap entry's notes; Phase 1 only adds files.

## D14 — Merging `toml_string`

- **Decision:** before merging the two implementations, add tests that pin the output of both
  callers for the values they write today (plain text, quotes, backslashes, control characters,
  non-ASCII); the merged helper keeps the output those tests pin. It lives in a module named after
  TOML writing that both callers import.
- **Rationale:** constitution principle IV and FR-008; the two bodies differ (`json.dumps` against
  a hand-written escaper), so the tests decide which output is kept.
