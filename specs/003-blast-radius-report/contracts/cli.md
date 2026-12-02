# Contract: `scripts/blast_radius.py`

Run from the repository root. Reads open issues with `gh` and tracked files with `git ls-files`.
Nothing is written unless `--apply` is given.

## Exit codes (all subcommands)

| Code | Meaning |
| --- | --- |
| 0 | Report produced (with or without overlaps). Overlaps never change the exit code. |
| 1 | Usage or configuration error (unknown route, bad `[blast_radius]` section, file not found). |
| 2 | Open items could not be read (`gh` missing or not authenticated, network or API error). The message says what could not be read; the output never says "no overlap". |

## `collisions`

```text
python3 scripts/blast_radius.py collisions [--draft FILE --as ID] [--item ID]
```

- Without options: every overlap between open items.
- `--draft FILE --as ID`: read citations from `FILE` as item `ID` (an issue number such as `123`,
  or a feature directory); it replaces an open item with the same ID. Implies `--item ID`.
- `--item ID`: only overlaps that involve `ID`.
- Output: the overlap lines and the counts line from
  [report-format.md](report-format.md#overlap-lines).

## `issue-block`

```text
python3 scripts/blast_radius.py issue-block NUMBER [--route ROUTE] --files PATH[:N[-M]] ...
    [--in-reach NAME ...] [--contract-change] [--apply]
```

- `--route` is required when a route table is set, and must name one of its routes; without a table
  it is not needed (`route=none profile=default`). The same holds for `plan-section`.
- Builds the report for issue `NUMBER`, with the given files as its citations (a draft of the issue,
  so the comparison includes it). A `--files` entry that is not exactly one tracked file exits 1
  and names it, so the block never lists a file the report would ignore. The same holds for
  `plan-section`.
- Prints the block; with `--apply`, writes it into the issue body (replacing an existing block) with
  `gh issue edit NUMBER --body-file`.
- An existing block that is not well formed (research R8, report-format.md "Line openings") is not
  replaced: the new block is added at the end and stderr says `The existing Blast radius block in
  #NUMBER has lines the command did not write, so it was left in place and a new block was added.`
  (without `--apply`: `... so a new block would be added.`). The exit code stays 0. The same holds
  for `plan-section`, with "section" for "block" and `FEATURE_DIR/plan.md` for `#NUMBER`.
- `--in-reach` adds irreversible failures by `name`; path-matched failures are always included.

## `plan-section`

```text
python3 scripts/blast_radius.py plan-section FEATURE_DIR [--route ROUTE] --files PATH[:N[-M]] ...
    [--in-reach NAME ...] [--contract-change] [--apply]
```

- Item ID is `FEATURE_DIR`. `--files` is required: the section lists only the files the plan
  expects to change, which the hook's skill passes (reading the whole plan would invent
  collisions, R6).
- Prints the section; with `--apply`, writes it into `FEATURE_DIR/plan.md` before
  `## Complexity Tracking`, or at the end, replacing an existing section.

## `recheck`

```text
python3 scripts/blast_radius.py recheck (--feature FEATURE_DIR | --issue NUMBER)
```

- Feature: citations from the feature's `tasks.md` and, from `plan.md`, its Blast radius section's
  `Files:` line (the whole text when it has none), in the working tree.
- Issue: citations from the issue's current body.
- Prints `Warning: ...` overlap lines and the counts line, or the "could not run" line on exit 2.
  It never blocks: callers report exit 2 as a warning and continue.
