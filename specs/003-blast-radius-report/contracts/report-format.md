# Contract: Blast radius report format

## Issue-body block

```markdown
## Blast radius

- Irreversible failures: none in reach.
- Files: `scripts/sync-roadmap-issues.py:380-388`, `scripts/test_sync_roadmap_issues.py`
- Route: code · profile: implementation
- Overlaps: #71 same area in `scripts/sync-roadmap-issues.py` (380-388 and 420-431): sequence them
- Compared: 9 typed issues and 2 features with open Phases (3 cited no files; 0 skipped as untrusted)

<!-- blast-radius: route=code profile=implementation compared=11 -->
```

When a failure is in reach, the first bullet names it with its configured `outcome`, and the
escalation line follows it:

```markdown
- Irreversible failure in reach: leak-to-template — <outcome text>.
- Escalated: needs a full plan and a `critical-review` review before the branch starts.
```

Other first-bullet forms: `Irreversible failures: no list set.` when the configuration has none.
With `--contract-change`, the escalation line says `shared contract changes`.

## `plan.md` section

The same lines under `## Blast radius`, except that the first line is a sentence, not a bullet
(FR-012): "Irreversible failure in reach: …" or "No irreversible failure is in reach." The
provenance comment is the last line of the section.

## Overlap lines

One line per item pair, tightest class first, then by item ID. The block's and section's
`Overlaps:` bullet uses the same lines, joined with `; `, or `none`:

```text
#71 same lines in `scripts/sync-roadmap-issues.py` (380-388 and 385-390): do not branch both
#63 same area in `scripts/sync-roadmap-issues.py` (380-388 and 420-431): sequence them
specs/011-board-auto-add-workflow-in-bootstrap same file `scripts/README.md`: parallel work is possible, with mechanical conflicts
```

Counts line, always printed:

```text
Compared 9 typed issues and 2 features with open Phases (3 cited no files; 0 skipped as untrusted).
```

When nothing could be compared: `Nothing compared: no open typed issue or feature with an open
Phase cites a tracked file.` When items were compared and none overlaps: `No overlap.` followed by
the counts line.

## Provenance line

`<!-- blast-radius: route=<route|none> profile=<profile|none> compared=<n> -->`, the last line of
every block and section, and the end marker the script uses to replace it.
