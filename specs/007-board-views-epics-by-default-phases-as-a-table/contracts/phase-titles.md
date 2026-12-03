# Contract: Phase issue titles

Consumers: the roadmap sync (`sync-roadmap-issues.py`), the Phase sync (`sync-task-issues.py`), the branch and pull request checks (`pr_conventions.py`), the status sync (`sync-project-status.py`, through `phase_title_matches_number`), and people reading the board.

## Produced titles

```text
007 · Phase 1: Kickoff — Board views: Epics by default, Phases as a table   # provisional, roadmap sync
007 · Phase 2: Board views                                                  # from tasks.md "## Phase 2: Board views"
Phase 2: Board views                                                        # tasks.md in a directory without a roadmap prefix
```

The separator is ` · ` (space, U+00B7 MIDDLE DOT, space).

## Accepted by the checks (both forms, unchanged rule)

| Branch | Issue title | Result |
| --- | --- | --- |
| `212-phase-1-kickoff` | `007 · Phase 1: Kickoff — X` | match |
| `212-007-phase-1-kickoff-x` (GitHub's suggestion) | `007 · Phase 1: Kickoff — X` | match |
| `212-phase-2-board-views` | `Phase 2: Board views` | match (old form) |
| `212-phase-2-board-views` | `002 · Phase 1: Kickoff — X` | no match: the ID is never read as a Phase number |

## Sync dry-run line when a title changes

```text
[dry-run] update #212 (Phase 2: Board views): title → 007 · Phase 2: Board views
```

Today's line is `[dry-run] update #212 (Phase 2: Board views)`; the `: title → …` ending is added only when the title differs. It stays one line, so it still counts as one pending change.
