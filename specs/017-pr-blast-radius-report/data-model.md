# Data model: PR blast radius report

All values live in memory during one run; nothing is stored between runs except the comment.

## ChangedFile

One entry of the pull request's files list.

| Field | Meaning |
| --- | --- |
| `path` | The file's path at the head. |
| `previous_path` | The path before a rename, else none. |
| `ranges` | Base-side line ranges `(start, end)` that changed; empty means the whole file (no `patch`). |

Rules: both `path` and `previous_path` count for every level rule (R4). A path that
`display_text.has_unsafe` rejects is never printed (R10).

## FileList

| Field | Meaning |
| --- | --- |
| `files` | The `ChangedFile`s read. |
| `complete` | False when the count read differs from the pull request's `changed_files`, or exceeds 3,000. |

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
| `in_reach` | The failures in reach; none when the list is empty; "not configured" when no list is set. |

Level order: low < normal < high. Profile → level: `default` → low, `critical-review` → high,
any other → normal.

## WorkItem (extended from 003)

003's `WorkItem` (`id`, `kind`, `citations`, `source`) gets an optional `issues` field: the
Phase issue numbers of a feature, empty for other kinds. A pull request is a work item with id
`PR #<n>`, kind `pull-request`, and its base-side ranges as citations.

## PrReport

What the comment shows.

| Field | Meaning |
| --- | --- |
| `rating` | The `Rating`. |
| `door_mismatch` | True when the body says two-way and the level is high. |
| `overlaps` | 003 `Overlap`s that involve this pull request, or none when they could not be read. |
| `overlap_error` | The reason overlaps could not be checked, else none. |
| `counts` | Other pull requests, typed issues, features compared; how many name no files; skipped. |
| `base`, `head` | The commits rated. |

## Report comment lifecycle

- **Absent** → the first run creates it.
- **Present** (author `github-actions[bot]`, marker line) → each run updates it in place.
- A comment with the marker from any other author is never read or changed.
- A run whose pull request head moved before writing writes nothing; the newer run writes.
