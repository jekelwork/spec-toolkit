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
  importing is safe and fast (well under the 10-second target for about 40 modules).
- **Alternatives:** `pylint` or `ruff` custom rules (third-party); regular expressions (cannot see
  function bodies or raise arguments reliably).

## D3 — Which files are checked

- **Decision:** the `.py` files in `scripts/` and its subfolders, except `test_*.py`,
  `scripts/langfuse_tracing_lib/` and `scripts/__pycache__/`. Three named test helpers,
  `fake_github.py`, `display_text_testing.py` and `skill_text_helpers.py`, are checked only for the
  file-name and size rules (FR-007). Every other module is checked for all rules, whoever imports
  it. `evals/` and `.specify/` are outside `scripts/`, so they are never read.
- **Rationale:** an explicit list is exact; a rule such as "imported only by tests" would also
  exempt real scripts that nothing imports (`export_toolkit.py`, `pr_ready.py`, `work_status.py`
  and others).
- **Alternatives:** classify helpers by who imports them (misclassifies eight scripts today); a
  configurable include list (more to maintain for one repository).

## D4 — Rule: bare-role file name

- **Decision:** a checked file fails when its stem, ignoring leading underscores, is one of
  `utils`, `util`, `helpers`, `helper`, `types`, `config`, `common`, `misc`, `handlers`,
  `constants`, `lib`, `core`, `base`. `__init__.py` and `__main__.py` pass. Key: the file path.
- **Rationale:** these are the role words the write-discoverable-code rules name; a domain prefix
  (`skill_text_helpers.py`) passes because the stem is not the bare word.
- **Alternatives:** flag any stem ending in a role word (would flag good names such as
  `skill_text_helpers.py`).

## D5 — Rule: function body copied across modules

- **Decision:** for every top-level function (and method) in a checked module, take its arguments
  and body without its docstring and name, dump it with `ast.dump`, and group equal dumps. A group
  with sites in two or more different files fails, one violation per site. Bodies with fewer than
  three statements are ignored. Key: `file` and `function name`; the message names the other
  sites.
- **Rationale:** exact structural equality has no false positives and ignores comments,
  formatting and docstrings; the three-statement floor skips one-line wrappers, which the spec
  says are not copies. A prototype on today's modules finds no exact copies, so the first baseline
  has no duplicate-body entries: the rule stops new copies, and US2 is checked by SC-004's search.
- **Alternatives:** a similarity ratio (finds near copies but needs a judgment threshold and
  reports pairs that differ in behaviour, as the audit showed for `phase_title`); flagging equal
  names (the audit's 35 names were mostly different functions).

## D6 — Rule: error message without a literal opening

- **Decision:** the rule reads two places: `raise E(...)` and `sys.exit(...)` (also
  `raise SystemExit(...)`).
  - An argument is *plainly text* when it is a string literal, an f-string, a `+` chain with a
    text operand, a `str(...)` call, a `%` or `.format` template on a string literal, or a
    `'<sep>'.join(...)` call.
  - For `raise E(...)`, the message is the first positional argument that is plainly text, else
    the first positional argument (or the `message=` keyword). So
    `argparse.ArgumentError(action, f"invalid choice ...")` is judged by its text, while
    `StepFailed(CHANGED, EXIT_CHANGED)` is judged by `CHANGED`. A raise of a call whose last
    name part, leading underscores ignored, does not start with a capital letter (a factory such as
    `raise unknown_field_diagnostic(...)`) is skipped: its message is not visible there.
  - For `sys.exit` and `SystemExit`, only an argument that is plainly text is a message. Numbers,
    names and other calls (`sys.exit(main())`, `sys.exit(code)`, `sys.exit(code + 1)`) are exit
    codes and are skipped.

  A message passes when it is a string literal, an f-string whose first part is literal text with
  at least one non-space character, a `+` chain whose leftmost operand passes, a `%` or `.format`
  template whose literal starts with text rather than a placeholder, or a conditional expression
  whose two branches both pass. It fails when it is a name, attribute, call (a `join` call
  included), subscript, or an f-string or template that starts with an interpolated value.
  Raises without arguments and re-raises (`raise`, `raise error`) are not messages. Key: the
  enclosing function's qualified name and the message source from `ast.unparse`, cut to 80
  characters and stripped of trailing spaces, so the key survives moved lines, and an editor that
  trims trailing spaces in the baseline does not break the entry.
- **Rationale:** FR-001 (messages in `raise` and `sys.exit`), FR-010 and the spec's edge cases:
  the message is the text the user sees.
  The scripts have 76 `sys.exit` calls with a non-number argument, and some print the error a user
  sees (`sys.exit(str(error))`), so leaving them out would miss the main error path. Treating
  names and other calls as exit codes avoids about 20 false positives such as `sys.exit(main())`.
  Picking the first text argument, skipping factories and accepting conditionals and templates
  with literal openings removed the remaining false positives found in Phase 1.
- **Alternatives:** line numbers in the key (break on every edit above the raise); checking
  `print` and logging calls too (out of scope); following a factory into its `return E(...)` (more
  code for a few call sites, which review covers).

## D7 — Rule: one-word or undocumented imported name

- **Decision:** build an index of the checked modules by module name (a hyphenated file maps to
  its stem). A name counts as imported when another checked module that is not a test helper (D3)
  uses it in one of these ways (FR-005a):
  - `from <module> import <name>`;
  - `import <module>`, then `<module>.<name>`;
  - binding a module from `importlib` and then using `<binding>.<name>`.

  An `importlib` binding is a name, at module level or inside a function, assigned from any of:
  - `importlib.util.module_from_spec` or `importlib.import_module`;
  - a same-file function whose body loads a module with `spec_from_file_location` and a literal
    file name. That is the pattern of `project_board._load_sync`,
    `bootstrap_steps._load_roadmap_sync` and `sync-task-issues.load_status_sync` today;
  - another module's such binding, either bound locally (`sync = project_board.sync` in
    `sync-roadmap-issues.py`) or used in a chain (`project_board.sync.load_issues` in
    `bootstrap_steps.py`).

  For each imported name defined at the top level of its module:
  - a name of one word fails (words split on `_` and on lower-to-upper case changes, leading
    underscores ignored; dunder names are skipped);
  - a function or class without a docstring fails;
  - a constant (an upper-case assignment) needs only two words.

  Key: the defining file and the name; the message names one importing module.
- **Rationale:** the clarified answers (constants, `importlib`); following attribute use and
  chained use catches `blast_radius.gh` and `project_board.sync.load_issues`, the forms the code
  actually uses.
- **Alternatives:** checking every public name (286 findings, mostly names no other module uses).

## D8 — Rule: module size cap

- **Decision:** a checked file longer than 800 lines fails unless the baseline lists it. A listed
  file may change size freely; once it is 800 lines or shorter its entry is stale. Lines are
  counted as `len(text.splitlines())`. Key: the file path. Entries carry no size.
- **Rationale:** the revised clarification: the cap keeps every other module under 800 and keeps a
  split module under it, without blocking 020, 022 and others, which add code to today's eight
  large modules (`bootstrap_start.py`, `bootstrap_steps.py`, `blast_radius.py`,
  `sync-task-issues.py`, `bootstrap_github.py`, `sync-roadmap-issues.py`, `pr_blast_radius.py`,
  `agent_setup.py`).
- **Alternatives:** a strict "never grows" ratchet with a recorded size (blocks planned work, and
  every shrink would need a baseline edit); counting only code lines (harder to explain).

## D9 — Baseline format, commands and the base-branch comparison

- **Decision:**
  - A plain text file, one entry per line, sorted, tab-separated: `rule<TAB>file<TAB>name`, with
    `name` set to `-` for `bare-role-file` and `module-size` (no trailing tab for an editor to
    strip), and `#` comment lines allowed at the top.
  - The check runs with no arguments and compares with `origin/main`; `--base-ref <ref>` names
    another base. Local output and CI output are the same.
  - `--init-baseline` writes the first baseline and refuses when the file exists.
  - `--prune-baseline` removes stale entries, and rewrites the path of an entry whose file Git
    reports as renamed against the base branch. It never adds an entry.
  - Renames, for the prune and for the base comparison, come from `git diff --find-renames
    --name-status --merge-base <base>`: the merge base against the working tree, so a staged
    rename that is not committed yet is followed too (Git 2.30 or later). In CI the working tree is
    the checked-out commit, so the result is the same as against `HEAD`.
  - The base comparison reads `git show <base>:scripts/discoverable_code_baseline.txt` and fails on
    any entry not in it. The one exception (FR-003a): an added entry `(rule, new file, name)` passes
    only when the base has `(rule, old file, name)` and Git reports `old file` renamed to `new
    file`. A test pins that a new entry for a renamed file fails. When the base has no baseline yet
    (the pull request that adds the check), the comparison is skipped.
  - Rename detection uses Git's similarity rule, so Phase 3 renames the sync scripts in their own
    pull request, editing those files only where they name the renamed scripts; otherwise Git may
    report a delete and an add, and the size entries could not follow.
- **Rationale:** text diffs show each fixed entry on its own line. The base comparison turns "the
  baseline only shrinks" (SC-003) into a check, catching hand edits and a delete-and-reinit, and
  still lets renames through. An entry re-keyed by a rename of its function or message counts as
  new, so a pull request that touches a listed problem fixes it.
- **Alternatives:** a JSON baseline (Prettier reflows it); trusting review to spot added lines
  (not deterministic, constitution principle VIII).

## D10 — Output and exit codes

- **Decision:** one line per problem, starting with a literal rule label, for example
  `Duplicate function body: scripts/a.py read_comments (also in scripts/b.py); move it to one
  module and import it`. Exit 0 when nothing fails, 1 when something fails, 2 on a usage error,
  an unreadable base ref or a file that cannot be parsed. Output is the same locally and in CI.
- **Rationale:** FR-002 and the repository's exit-code convention (`roadmap_status.py`,
  `start_work.py`).

## D11 — Where it runs

- **Decision:**
  - A new `Discoverable code` job in `.github/workflows/toolkit-source.yml`, which is already
    excluded from the export and runs on `pull_request` with `contents: read`. It checks out with
    `fetch-depth: 0` and `persist-credentials: false`, then runs
    `python3 scripts/check_discoverable_code.py --base-ref "origin/$BASE_REF"` with
    `BASE_REF: ${{ github.base_ref }}` in the step's `env:`, as `spec-pr-phases.yml` does.
  - `scripts/test_toolkit_source_workflow.py` pins the job's name and command.
  - After Phase 1 merges, the maintainer adds `Discoverable code` to the required status checks
    of this repository's `main` ruleset, as was done for `Toolkit export`. The Phase 1 issue keeps
    this as its closing item, and `docs/publishing.md` records it.
  - A bootstrap rerun keeps extra required checks (`bootstrap_github.py` merges them), so the
    hand-added check stays.
  - No Git hook runs the check. The local command, documented only in the excluded
    `docs/publishing.md`, is `python3 scripts/check_discoverable_code.py`.
- **Rationale:** the clarified answer. Reusing the source-only workflow adds no workflow file,
  trigger or permission (constitution principle V). Documenting the command only in
  `docs/publishing.md` keeps the exported `scripts/README.md` free of a file the template does not
  have (principle VI).
- **Alternatives:** a new workflow file (one more exclude line, same effect); a step in the
  exported `Repository tools` job (would ship to the template); a section in `scripts/README.md`
  (exported).

## D12 — The `sync-*.py` renames and the constitution

- **Decision:** Phase 3 renames `sync-project-status.py`, `sync-roadmap-issues.py` and
  `sync-task-issues.py` to snake_case, and updates the file names in the `importlib` loaders.
  Whether a loader becomes a plain import is decided in Phase 3 with a test proving every importer
  still shares one loaded module. Before that pull request, a PATCH amendment of the constitution
  through `speckit-constitution`, in its own pull request, rewords principle III's reference as
  "the roadmap sync section of `scripts/README.md`", which is valid before and after the rename.
  The maintainer approves the amendment. The Phase 3 pull request touches `project_board.py`, a
  `protection-weakened` path, so it gets a critical review and a filled `Door:` line.
- **Rationale:** FR-011 and FR-012. Wording without a file name never goes stale, and it lets the
  amendment merge at any time.
- **Alternatives:** amending to the new file name (the constitution would point at a section that
  does not exist until the rename merges); keeping the old name as a README heading (a stale name).

## D13 — Order with other entries

- **Decision:** Phase 1 starts as soon as this plan merges. Phases 2 to 4 start after 022's pull
  requests that touch the same scripts have merged, and check for conflicts with 006, 020 and 021
  using `start_work.py`'s overlap report. 004 is complete, so its Phase 2, which the roadmap entry
  asks Phase 4 to wait for, no longer holds anything back.
- **Rationale:** the roadmap entry's notes; Phase 1 only adds files.

## D14 — Merging `toml_string`

- **Decision:** the merged helper keeps `bootstrap.py`'s hand-written escaper, which escapes every
  control character including DEL (U+007F), as TOML requires; `agent_setup.py`'s `json.dumps`
  version leaves DEL unescaped. Before the merge, tests pin each caller's output for the values
  it writes today: plain text, quotes, backslashes, newlines, tabs, non-ASCII and today's agent
  definitions. Those must stay byte-for-byte the same. A test also pins that DEL and other control
  characters come out escaped. The helper lives in a module named after TOML writing that both
  callers import.
- **Rationale:** constitution principle IV and FR-008; the two bodies differ only on characters
  today's callers never write, so the pinned outputs agree and the TOML-correct escaper wins.
