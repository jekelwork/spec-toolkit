# Data model: Discoverable code checks and refactor

The check has no storage beyond the baseline file. These are the shapes it works with.

## Rule

One of five checks. Each has a stable identifier (used in the baseline), a label (the literal
opening of its message) and a fix hint.

| Identifier        | Label                                   | Fix hint                                                              |
| ----------------- | --------------------------------------- | --------------------------------------------------------------------- |
| `bare-role-file`  | `Bare-role file name`                   | Prefix the file name with its domain, for example `billing_config.py` |
| `duplicate-body`  | `Duplicate function body`               | Keep one definition in one module and import it from the others       |
| `message-opening` | `Error message without literal opening` | Start the message with fixed text that greps back to this line        |
| `imported-name`   | `Imported name too generic`             | Use at least two words; give a function or class a one-line docstring |
| `module-size`     | `Module too long`                       | Split the module by concept until each part is 800 lines or shorter   |

## Violation

One finding in the current code.

- `rule`: a Rule identifier.
- `file`: path relative to the repository root, `/`-separated.
- `name`: what was found. `bare-role-file` and `module-size`: `-`. `duplicate-body`: the
  function's qualified name. `message-opening`: `<qualified function>: <message source, at most 80
  characters>`. `imported-name`: the defined name.
- `line`: where it was found; shown in the message, never used to match.
- `detail`: extra text for the message (the other copies, one importing module, the size).

**Identity**: `(rule, file, name)`. Two violations with the same identity are one.

## Baseline entry

One line of `scripts/discoverable_code_baseline.txt`: `rule<TAB>file<TAB>name`.

- Matches a Violation with the same identity.
- **Stale** when no current Violation matches it. A `module-size` entry is stale once its module
  is 800 lines or shorter.

## Baseline

The sorted set of entries.

- Created once by `--init-baseline` from the current Violations; refused when the file exists.
- `--prune-baseline` removes stale entries and rewrites the paths of files Git reports as renamed
  against the base branch; it never adds an entry.
- **Base comparison** (`origin/main` by default, `--base-ref` in CI): every entry must also be in
  the base branch's baseline, with one exception: an added entry `(rule, new file, name)` passes
  only when the base has `(rule, old file, name)` and Git reports `old file` renamed to `new file`.
  Skipped when the base has no baseline.

## Result of a run

- **New**: Violations with no matching entry.
- **Stale**: entries as defined above.
- **Added**: entries not in the base baseline and not explained by a rename as defined above.
- Exit 0 when all three are empty, 1 otherwise, 2 on a usage error, an unreadable base ref or a
  file that cannot be parsed.

## Module index (internal)

Built once per run from the checked files.

- `module name → file` (a hyphenated file maps to its stem, for example `sync-task-issues`).
- `file → top-level definitions` (functions, classes, upper-case constants, each with its kind and
  whether it has a docstring).
- `file → importlib bindings` (binding name → module name), at module level and inside functions,
  following another module's binding whether bound locally or used in a chain.
- `file → names it imports from each module` (plain imports, attribute uses and chained uses).
- The three named test helpers (research D3) feed only the file-name and size rules.
