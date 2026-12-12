# Data Model: Lean agent instructions with enforced rules

## Rule

One instruction that an agent or a person must follow.

| Field | Description | Validation |
| --- | --- | --- |
| Lead | The bold lead sentence in `AGENTS.md`, a toolkit skill, an agent definition or a doc | Unique within its file |
| Where | The file and section that states it | The file exists |
| Kind | `check`, `partly` or `judgment` | One of the three |
| Enforcer | What enforces it (see Enforcer) | Required for `check` and `partly`; must exist |
| Notes | For `partly`: which part is checked; for `judgment`: why no check can do it | Required for `partly` and `judgment` |

State: a rule starts as `judgment` or `partly` and moves to `check` when a Phase adds its enforcer;
the Phase then deletes its prose (or reduces it to a pointer) in the same pull request.

## Enforcer

| Type | How it is named in the rule map | How existence is checked |
| --- | --- | --- |
| Script | `scripts/<name>.py` with an optional subcommand | The file exists |
| CI check | the job name shown in the pull request checks | A job with that name exists in `.github/workflows/*.yml` |
| Git hook | `lefthook: <hook>/<command>` | The command exists in `lefthook.yml` |
| Ruleset | `ruleset: <rule>` | The rule is written by `scripts/bootstrap_github.py` |

## Rule map

`docs/rule-map.md`: one table of Rule rows; see [contracts/rule-map.md](contracts/rule-map.md).

## AGENTS.md sections

| Section | Owner | Read by toolkit tests |
| --- | --- | --- |
| Project rules (title to `## Toolkit rules`) | the adopting project | Never |
| Toolkit part (`## Toolkit rules` to the end) | the toolkit | Budget (rules up to `## Where to find what`), rule map and guard tests |

## Rule change line

The pull request body line `**Rule change:** <value>`; see
[contracts/pr-body-rule-change.md](contracts/pr-body-rule-change.md).

## Start-work outcome

| Field | Values |
| --- | --- |
| Issue kind | `phase`, `spec-plan`, `typed` (refused otherwise) |
| Branch | the conventional name |
| Location | `worktree` (default, `../<repository>-<issue>`) or `here` |
| Acknowledged blockers | the exact current blocker IDs, or none |
| Result | `created`, `refused: <rule>`, `failed: <cause>` |

## Open decisions comment

One issue comment whose body starts with `<!-- open-decisions -->`, written by the user `gh` is
logged in as (other comments are ignored), holding one line per item (label, state, reason). Created, edited in place, deleted when empty.

## Clarifications record

The `## Clarifications` section of `spec.md`: either `### Session YYYY-MM-DD` blocks from clarify,
or a single line written by `clarify_record.py`: `- None (no questions, YYYY-MM-DD)`, or
`- Skipped (spike, per user, YYYY-MM-DD)`.
