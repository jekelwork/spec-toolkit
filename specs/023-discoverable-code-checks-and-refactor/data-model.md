# Data model: Discoverable code checks and refactor

The check has no storage beyond the baseline file. These are the shapes it works with.

## Rule

One of five checks. Each has a stable identifier (used in the baseline), a label (the literal
opening of its message) and a fix hint.

| Identifier         | Label                         | Fix hint                                                                  |
| ------------------ | ----------------------------- | ------------------------------------------------------------------------- |
| `bare-role-file`   | `Bare-role file name`         | Prefix the file name with its domain, for example `billing_config.py`     |
| `duplicate-body`   | `Duplicate function body`     | Keep one definition in one module and import it from the others           |
| `message-opening`  | `Error message without literal opening` | Start the message with fixed text that greps back to this raise |
| `imported-name`    | `Imported name too generic`   | Use at least two words; give a function or class a one-line docstring     |
| `module-size`      | `Module too long`             | Split the module by concept, or lower its baseline size after it shrinks  |

## Violation

One finding in the current code.

- `rule`: a Rule identifier.
- `file`: path relative to the repository root, `/`-separated.
- `name`: what was found. `bare-role-file` and `module-size`: empty. `duplicate-body`: the
  function's qualified name. `message-opening`: `<qualified function>: <message source, at most 80
  characters>`. `imported-name`: the defined name.
- `size`: for `module-size` only, the module's line count.
- `line`: where it was found; shown in the message, never used to match.
- `detail`: extra text for the message (the other copies, one importing module, the limit).

**Identity**: `(rule, file, name)`. Two violations with the same identity are one.

## Baseline entry

One line of `scripts/discoverable_code_baseline.txt`: `rule<TAB>file<TAB>name[<TAB>size]`.

- Matches a Violation with the same identity.
- **Stale** when no current Violation matches it, or, for `module-size`, when the module is now
  shorter than the recorded `size`.
- `module-size` entries carry `size`; no other rule does.

## Baseline

The sorted set of entries.

- Created once by `--init-baseline` from the current Violations; refused when the file exists.
- `--prune-baseline` removes stale entries and lowers `module-size` sizes to the current size;
  it never adds an entry.
- Any other change to the file is a hand edit and goes through review.

## Result of a run

- **New**: Violations with no matching entry, plus `module-size` Violations longer than their
  entry's `size`.
- **Stale**: entries as defined above.
- Exit 0 when both are empty, 1 otherwise, 2 on a usage error or a file that cannot be parsed.

## Module index (internal)

Built once per run from the checked files.

- `module name → file` (a hyphenated file maps to its stem, for example `sync-task-issues`).
- `file → top-level definitions` (functions, classes, upper-case constants, each with its kind and
  whether it has a docstring).
- `file → importlib bindings` (binding name → module name), following one level of
  `name = other_module.binding`.
- `file → names it imports from each module` (plain imports and attribute uses).
- Test modules and test helpers (D3) feed only the file-name and size rules.
