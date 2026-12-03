# Contract: Blast radius report format

## Issue-body block

```markdown
## Blast radius

- Irreversible failures: none in reach.
- Files: `scripts/sync-roadmap-issues.py:380-388`, `scripts/test_sync_roadmap_issues.py`
- Route: code · profile: implementation
- Overlaps: #71 changes nearby lines in `scripts/sync-roadmap-issues.py` (420-431): do one after the other
- Compared: 9 issues and 2 features in progress (3 name no files; skipped 0 from outside contributors)

<!-- blast-radius: route=code profile=implementation compared=11 -->
```

When a failure is in reach, the first bullet names it with its configured `outcome`, and the
escalation line follows it:

```markdown
- Irreversible failure in reach: leak-to-template — <outcome text>.
- Escalated: needs a `## Plan` section in this issue and a `critical-review` review before the branch starts.
```

Other first-bullet forms: `Irreversible failures: no list set.` when the configuration has none.
With `--contract-change`, the escalation line says `shared contract changes`.

## `plan.md` section

The same lines under `## Blast radius`, except that the first line is a sentence, not a bullet
(FR-012): "Irreversible failure in reach: …", "No irreversible failure is in reach." or, when the
configuration has no list, "No irreversible-failure list is set." The escalation line reads:

```markdown
- Escalated: needs a `critical-review` review of this plan before the branch starts.
```

The provenance comment is the last line of the section.

## Overlap lines

One line per item pair, tightest class first, then by item ID; the two items are in ID order and
the ranges follow the same order. The classes print as "change the same lines" (`same-lines`),
"change nearby lines" (`same-area`) and "change the same file" (`same-file`). The block's and
section's `Overlaps:` bullet names only the other item and its range (`#71 changes nearby lines
in ... (420-431)`), joined with `; `, or `none`:

```text
#63 and #71 change the same lines in `scripts/sync-roadmap-issues.py` (380-388 and 385-390): don't work on both at once
#63 and #90 change nearby lines in `scripts/sync-roadmap-issues.py` (380-388 and 420-431): do one after the other
#63 and specs/011-board-auto-add-workflow-in-bootstrap change the same file `scripts/README.md`: fine in parallel, expect merge conflicts
```

Counts line, always printed:

```text
Compared 9 issues and 2 features in progress (3 name no files; skipped 0 from outside contributors).
```

When nothing could be compared: `Nothing compared: no open issue or feature in progress names a
file in this repository.` When items were compared and none overlaps: `No overlap.` followed by
the counts line.

## Provenance line

`<!-- blast-radius: route=<route|none> profile=<profile|none> compared=<n> -->`, the last line of
every block and section, and the end marker the script uses to replace it.

## Line openings

The script replaces a block or section only when every line between its `## Blast radius` heading
and its provenance line is blank (empty or only whitespace, with lines split as in research R8;
this wider blank applies only here, while the comment rule of R8 counts only spaces and tabs) or
starts with one of these openings (research R8); otherwise it adds a new one and leaves the old
text in place. It also leaves a well-formed block in place, and adds a new one, when an HTML
comment opened above its heading is still open there (research R8). The openings:

- Issue-body block: `- Irreversible failure in reach: `, `- Irreversible failures: `,
  `- Escalated: `, `- Files: `, `- Route: `, `- Overlaps: `, `- Compared: `.
- `plan.md` section: the same openings, plus the opening `Irreversible failure in reach: ` and the
  exact lines `No irreversible failure is in reach.` and `No irreversible-failure list is set.`
