# Data model: Blast radius report

All data is in memory for one run; nothing is stored apart from the configuration, the issue-body
block and the `plan.md` section.

## Configuration (`[blast_radius]` in `project-context.toml`, optional)

| Field | Type | Rules |
| --- | --- | --- |
| `routes` | table: route name → profile name | Route names match `[a-z0-9]+(-[a-z0-9]+)*`; each profile is a `[profiles.<name>]` in `agent-definitions/agents.toml` (checked by `blast_radius.py` and the `project_context.py` command, not by `parse_context`). Optional; an empty table means "not set". |
| `irreversible_failures` | array of tables | Optional; 0–5 entries (the guidance is two or three); an empty list means "not set". |
| `irreversible_failures[].name` | string | Same pattern as route names; unique. |
| `irreversible_failures[].outcome` | string | Non-empty, single line, without `<`, `>` or `@` (they would hide text or notify people in an issue): what goes wrong, its direction and magnitude. |
| `irreversible_failures[].paths` | array of strings | Non-empty; globs over tracked files with the `toolkit-export.toml` glob rules. A pattern with a `.` or empty segment (such as `./docs/**` or `docs//x`), a trailing `/`, a backslash, or leading or trailing whitespace is rejected, because it can never match a tracked path. The `project_context.py` command's plain validation mode warns, without failing, when a pattern matches no tracked file, and skips the warning when the tracked files cannot be listed. |

Unknown keys are errors, as in the rest of the file. A missing section or key is valid. Without a route
table, `--route` is not needed and the report gives `route=none profile=default` (the Route line
reads `none`); without an irreversible-failure list, the issue block says "no list set" and the `plan.md` section
"No irreversible-failure list is set."

## Work item

| Field | Meaning |
| --- | --- |
| `id` | `#<issue>` for a typed issue; `<feature dir>` (for example `specs/011-board-auto-add-workflow-in-bootstrap`) for a feature with an open Phase; the `--as` value for a draft. |
| `kind` | `typed-issue`, `feature` or `draft`. |
| `citations` | list of Citation; may be empty. |
| `source` | where it was read: issue body, or `tasks.md` / `plan.md` and the refs read (every linked branch of an open Phase issue, and `origin/main`). |

A draft with the same `id` as an open item replaces it. Untrusted issue authors are skipped and
counted.

## Citation

| Field | Meaning |
| --- | --- |
| `path` | a tracked file path |
| `start`, `end` | line range; both empty for a whole-file citation. A single line has `start == end`. A range wider than 40 lines is treated as whole-file. |

## Overlap

| Field | Meaning |
| --- | --- |
| `items` | the two item ids, ordered |
| `class` | `same-lines`, `same-area` or `same-file` (tightest first) |
| `path` | the file that gave the tightest class |
| `evidence` | the two citations that gave it (ranges or "whole file") |

One overlap per item pair.

## Comparison counts

| Field | Meaning |
| --- | --- |
| `typed_issues` | open typed issues compared |
| `features` | features with an open Phase compared |
| `without_citations` | of those, how many cited no tracked file |
| `skipped_untrusted` | issues skipped because their author is not trusted |

`compared = typed_issues + features`. "Nothing compared" is `compared - without_citations == 0`.

## Blast radius report

| Field | Meaning |
| --- | --- |
| `item` | the item the report is about |
| `files` | its citations |
| `route`, `profile` | from the route table (`none` and `default` when no table is set); profile is `critical-review` when escalated |
| `in_reach` | irreversible failures in reach (path candidates plus `--in-reach`) |
| `contract_change` | true when `--contract-change` was given |
| `overlaps` | overlaps that involve `item` |
| `counts` | Comparison counts |

Rendered as the issue-body block or the `plan.md` section; see
[contracts/report-format.md](contracts/report-format.md).
