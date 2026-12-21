# Contract: `scripts/check_discoverable_code.py`

Repository-only. Excluded from the template export with its tests and baseline. Documented only in
`docs/publishing.md`, which is also excluded.

## Invocation

```bash
python3 scripts/check_discoverable_code.py                    # check against origin/main
python3 scripts/check_discoverable_code.py --base-ref <ref>   # check against another base
python3 scripts/check_discoverable_code.py --init-baseline    # write the first baseline
python3 scripts/check_discoverable_code.py --prune-baseline   # drop stale, follow renames
```

Run from the repository root. `--init-baseline` and `--prune-baseline` are mutually exclusive and
do not take `--base-ref`; `--prune-baseline` uses `origin/main` as its base for renames. `-h` and
`--help` print the four invocations above and exit 0. Any other argument is a usage error: it
prints `Usage error: <what is wrong>`, then the four invocations, to stderr and exits 2.

Renames are those `git diff --find-renames --name-status --merge-base <base>` reports: the merge
base against the working tree, so a staged rename is followed before it is committed.

## Check

- Reads the checked files (research D3), `scripts/discoverable_code_baseline.txt`, the base ref's
  baseline (`origin/main` unless `--base-ref` names another) and the renames Git reports against
  it.
- Writes nothing.
- Prints one line per problem, each starting with its literal label:
  - `Bare-role file name: <file>; <fix hint>`
  - `Duplicate function body: <file> <name> (also in <file> <name>[, ...]); <fix hint>`
  - `Error message without literal opening: <file>:<line> in <function>: <message source>; <fix hint>`
  - `Imported name too generic: <file> <name> (imported by <file>): <one word | no docstring>; <fix hint>`
  - `Module too long: <file> has <n> lines (limit 800); <fix hint>`
  - `Stale baseline entry: <rule> <file> <name>; run python3 scripts/check_discoverable_code.py --prune-baseline`
  - `Baseline entry added: <rule> <file> <name> is not in the base branch's baseline; fix the problem instead`
- Ends with one summary line: `Discoverable code: <n> new, <m> stale, <a> added` when anything
  fails, or `Discoverable code: ok (<k> known in the baseline)`.
- Exit 0: nothing new, stale or added. Exit 1: something new, stale or added. Exit 2: usage error,
  a missing baseline (with a hint to run `--init-baseline`), an unreadable base ref, or a file that
  cannot be parsed (naming the file).
- When the base has no baseline file, the comparison is skipped and the summary adds
  `; no baseline on <base>, comparison skipped` after its counts, or inside the parentheses of the
  ok line. An entry
  added for a file Git reports as renamed passes only when the base has the same rule and name for
  the old file.

## `--init-baseline`

- Exit 2 with `Baseline already exists: scripts/discoverable_code_baseline.txt` when the file
  exists.
- Otherwise writes every current violation as an entry, sorted, with a short header comment, prints
  `Baseline written: scripts/discoverable_code_baseline.txt (<n> entries)` and exits 0.

## `--prune-baseline`

- Removes stale entries, and rewrites the path of each entry whose file Git reports as renamed
  against `origin/main`. Never adds an entry.
- Prints one line per change (`Removed stale baseline entry: <rule> <file> <name>` or
  `Renamed baseline entry: <rule> <old file> <name> -> <new file>`), or
  `Baseline unchanged: nothing to prune`, then exits 0. New violations are not added; a later
  check still fails on them.
- Exit 2 on a missing baseline, an unreadable `origin/main` or its renames, or a file that cannot
  be parsed.

## Baseline file

`scripts/discoverable_code_baseline.txt`, UTF-8, `\n` line ends.

```text
# Known discoverable-code violations. Only shrinks: fix an entry, then run --prune-baseline.
bare-role-file	scripts/example/config.py	-
imported-name	scripts/display_text.py	printable
message-opening	scripts/agent_setup.py	read_agent: f'{source}: {error}'
module-size	scripts/bootstrap_start.py	-
```

Each line has exactly three tab-separated fields: `rule`, `file`, `name`; `name` is `-` for
`bare-role-file` and `module-size`. Lines are sorted; `#` lines are comments.

## Workflow job

`.github/workflows/toolkit-source.yml`, job `Discoverable code`: checkout with `fetch-depth: 0` and
`persist-credentials: false`, then `python3 scripts/check_discoverable_code.py --base-ref
"origin/$BASE_REF"` with `BASE_REF: ${{ github.base_ref }}` in the step's `env:`. Runs on
`pull_request` with `contents: read`, like the `Toolkit export` job beside it.
