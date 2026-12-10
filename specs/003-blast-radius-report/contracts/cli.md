# Contract: `scripts/blast_radius.py`

Run from the repository root. Reads open issues with `gh` and tracked files with `git ls-files`.
Nothing is written unless `--apply` is given.

## Exit codes (all subcommands)

| Code | Meaning |
| --- | --- |
| 0 | Report produced (with or without overlaps). Overlaps never change the exit code. |
| 1 | Usage or configuration error (unknown route, bad `[blast_radius]` section, file not found), or `issue-block --apply` on an issue opened by someone outside the project. |
| 2 | Open items could not be read (`gh` missing or not authenticated, network or API error), `refs/remotes/origin/main` does not exist (`could not read origin/main: run git fetch origin`, so a feature's files are never taken as naming none), `issue-block --apply` found the body changed or could not write it, or `plan-section --apply` could not write `plan.md`. The message says what failed; the output never says "no overlap". |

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
  `gh api -X PATCH {api}/issues/NUMBER -F body=@<file>`, through the same repository and API path as
  the reads (research R8).
- An existing block that is not well formed (research R8, report-format.md "Line openings") is not
  replaced: the new block is added at the end and stderr says `The existing Blast radius block in
  #NUMBER has lines the command did not write, so it was left in place and a new block was added.`
  (without `--apply`: `... so a new block would be added.`). The exit code stays 0. The same holds
  for `plan-section`, with "section" for "block" and `FEATURE_DIR/plan.md` for `#NUMBER`.
- A well-formed block under an HTML comment opened above it and still open at its heading (research
  R8 sets which `<!--` opens a comment and what closes it, within the limit stated there) is left in
  place the same way, and stderr says `The existing Blast radius block in #NUMBER may be hidden
  under an HTML comment left open above it, so it was left in place and a new block was added.`
  (without `--apply`: `... so a new block would be added.`). The exit code stays 0. The same holds
  for `plan-section`, as above.
- With `--apply`, an issue whose author is not a bot or a repository insider (owner, member or
  collaborator), whatever labels it carries (research R4), is not written: the command exits 1 and
  says `#NUMBER was opened by someone outside the project, so its body was not changed. File a
  typed issue owned by the project that links to #NUMBER, and write the block there.` Without
  `--apply` the block is printed, stderr says `#NUMBER was opened by someone outside the project,
  so --apply would not change it.` and the exit code is 0.
- With `--apply`, the body is read again just before writing (research R8). If it changed, nothing
  is written, the command exits 2 and says `#NUMBER changed after it was read, so nothing was
  written. Run the command again.` If the write fails, the command exits 2 and says `Could not
  write the Blast radius block to #NUMBER: <cause>`.
- With `--apply`, the block is printed only after the write succeeded; on exit 1 or 2 nothing is
  printed on stdout.
- `--in-reach` adds irreversible failures by `name`; path-matched failures are always included.

## `plan-section`

```text
python3 scripts/blast_radius.py plan-section FEATURE_DIR [--route ROUTE] --files PATH[:N[-M]] ...
    [--in-reach NAME ...] [--contract-change] [--apply]
```

- Item ID is `FEATURE_DIR`. `--files` is required: the section lists only the files the plan
  expects to change, which the hook's skill passes (reading the whole plan would invent
  collisions, R6).
- Prints the section; with `--apply`, writes it into `FEATURE_DIR/plan.md` before a
  `## Complexity Tracking` heading outside code fences and HTML comments, or at the end, replacing
  an existing section. If the write fails, `plan.md` is left unchanged, the command exits 2 and says
  `Could not write the Blast radius section to FEATURE_DIR/plan.md: <cause>`.

## `recheck`

```text
python3 scripts/blast_radius.py recheck (--feature FEATURE_DIR | --issue NUMBER)
```

- Feature: citations from the feature's `tasks.md` and, from `plan.md`, its Blast radius section's
  `Files:` line (the whole text when it has none), in the working tree.
- Issue: citations from the issue's current body.
- Prints `Warning: ...` overlap lines and the counts line, or the "could not run" line on exit 2.
  It never blocks: callers report exit 2 as a warning and continue.
