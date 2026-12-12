# Data model: PR blast radius report

All values live in memory during one run; nothing is stored between runs except the comment.

## ChangedFile

One entry of the pull request's files list.

| Field | Meaning |
| --- | --- |
| `path` | The file's path at the head. |
| `previous_path` | The path before a rename, else none. A copy has none: its source is not changed. |
| `status` | GitHub's file status: `added`, `modified`, `removed`, `renamed` or `copied` (default `modified`); the rule for new scripts named like standard modules needs it. |
| `ranges` | Old-side line ranges `(start, end)` that changed, belonging to `previous_path` when there is one; empty means the whole file (no `patch`, more than 50 ranges, or a copy). |

Rules: both `path` and `previous_path` count for every level rule (R4). A path that does not
fullmatch `[A-Za-z0-9._/+-]+` is never printed (R10).

## FileList

| Field | Meaning |
| --- | --- |
| `files` | The `ChangedFile`s read. |
| `complete` | False when `changed_files` is 3,000 or more (no pages are read then), or fewer entries were read than `changed_files`. |

## BlastConfig (extended from 003)

| Field | Meaning |
| --- | --- |
| `routes` | Route name → profile name (unchanged, so 003's commands are unaffected). |
| `route_paths` | Route name → list of globs; a route without `paths` has an empty list. **New.** |
| `failures` | Irreversible failures with `name`, `outcome`, `paths` (unchanged). |

## Rating

The result of the level rules (research R4).

| Field | Meaning |
| --- | --- |
| `level` | `low`, `normal` or `high`. |
| `profile` | `critical-review` when high; else the deciding route's profile; else `implementation`. |
| `reason` | One plain sentence: which rule decided and the files, failures or route behind it. |
| `in_reach` | The failures in reach (possibly none), "none configured" when the project sets no failure list, or "not checked" when the files were not all read or the configuration could not be read. |

Level order: low < normal < high. Profile → level: `default` → low, `critical-review` → high,
any other → normal.

## WorkItem (extended from 003)

003's `WorkItem` (`id`, `kind`, `citations`, `source`) gets an optional `issues` field: the
Phase issue numbers of a feature, empty for other kinds. A pull request is a work item with id
`PR #<n>`, kind `pull-request`, and its old-side ranges as citations.

## PrReport

What the comment shows.

| Field | Meaning |
| --- | --- |
| `rating` | The `Rating`. |
| `door_mismatch` | True when the body says two-way and the level is high. |
| `overlaps` | 003 `Overlap`s that involve this pull request, or none when they could not be read. |
| `overlap_error` | The reason overlaps could not be checked, else none. |
| `counts` | Other pull requests, typed issues and features compared; how many name no files; how many pull requests were not compared (over the bounds); outside contributors' issues skipped. |
| `rules`, `head` | The default-branch commit whose rules rated it, and the head commit rated. |

## Report comment lifecycle

- **Absent** → the first run creates it.
- **Rated** (author `github-actions[bot]`, starts with `## Blast radius:`, marker as last line) →
  each run updates the newest in place and deletes any others it read.
- **Not rated** → a run that failed after finding it replaced it, best effort; the next good run
  rates it again.
- A comment with the marker from any other author is never read or changed.
- A run whose pull request head moved while it ran writes nothing; the newer run writes.
