# Contract: `scripts/check_discoverable_code.py`

Repository-only. Excluded from the template export with its tests and baseline.

## Invocation

```bash
python3 scripts/check_discoverable_code.py                  # check (CI and local)
python3 scripts/check_discoverable_code.py --init-baseline  # write the first baseline
python3 scripts/check_discoverable_code.py --prune-baseline # drop stale entries, lower sizes
```

Run from the repository root. The three forms are mutually exclusive; any other argument is a
usage error.

## Check

- Reads the checked files (research D3) and `scripts/discoverable_code_baseline.txt`.
- Writes nothing.
- Prints one line per new violation, then one line per stale entry, each starting with its literal
  label:
  - `Bare-role file name: <file>; <fix hint>`
  - `Duplicate function body: <file> <name> (also in <file> <name>[, ...]); <fix hint>`
  - `Error message without literal opening: <file>:<line> in <function>: <message source>; <fix hint>`
  - `Imported name too generic: <file> <name> (imported by <file>): <one word | no docstring>; <fix hint>`
  - `Module too long: <file> has <n> lines (limit <800 | recorded size>); <fix hint>`
  - `Stale baseline entry: <rule> <file> <name>; run python3 scripts/check_discoverable_code.py --prune-baseline`
- Ends with one summary line: `Discoverable code: <n> new, <m> stale` when anything fails, or
  `Discoverable code: ok (<k> known in the baseline)`.
- Exit 0: nothing new and nothing stale. Exit 1: something new or stale. Exit 2: usage error, a
  missing baseline (with a hint to run `--init-baseline`) or a file that cannot be parsed (naming
  the file).

## `--init-baseline`

- Exit 2 with `Baseline already exists: scripts/discoverable_code_baseline.txt` when the file
  exists.
- Otherwise writes every current violation as an entry, sorted, with a short header comment, and
  exits 0.

## `--prune-baseline`

- Removes stale entries and lowers each `module-size` entry to the module's current size when it
  is smaller; never adds an entry and never raises a size.
- Prints one line per change, then exits 0. New violations are not added; a later check still
  fails on them.

## Baseline file

`scripts/discoverable_code_baseline.txt`, UTF-8, `\n` line ends.

```text
# Known discoverable-code violations. Only shrinks: fix an entry, then run --prune-baseline.
bare-role-file	scripts/example/config.py
duplicate-body	scripts/open_decisions.py	read_comments
imported-name	scripts/display_text.py	printable
message-opening	scripts/agent_setup.py	read_agent: f'{source}: {error}'
module-size	scripts/bootstrap_start.py		2236
```

Fields are tab-separated: `rule`, `file`, `name` (empty for `bare-role-file` and
`module-size`), and `size` for `module-size` only. Lines are sorted; `#` lines are comments.

## Workflow job

`.github/workflows/toolkit-source.yml`, job `Discoverable code`: checkout without credentials, then
`python3 scripts/check_discoverable_code.py`. Runs on `pull_request` with `contents: read`, like
the `Toolkit export` job beside it.
