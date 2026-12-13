# Quickstart: validate board optional, status labels by default

Runs that show the feature works. Data shapes are in [data-model.md](data-model.md), commands and
workflows in [contracts/](contracts/).

## Prerequisites

- `gh` logged in; Python 3.11+; `npm ci` run in the checkout.
- For the pilot runs (P1-P6): two scratch repositories created from the template, one under a
  personal account and one under an organization (constitution I: live behaviour is verified on a
  scratch pilot). Delete or archive them afterwards (ask the maintainer).

## Local checks

```bash
python3 scripts/repository_checks.py          # every Repository tools step, incl. the new tests
python3 -m unittest scripts/test_sync_project_status.py scripts/test_workflow_status_labels.py \
  scripts/test_roadmap_status.py scripts/test_project_context.py scripts/test_bootstrap*.py
python3 scripts/sync-project-status.py --all --labels-only   # dry run on this repository
```

Expected: all pass. The dry run lists one `[dry-run] #N: add status: …` line per Epic and Phase
that has no label yet, and none for typed or Planning issues.

## Pilot walkthrough

| #  | Do                                                                                         | Expect                                                                                     |
| -- | ------------------------------------------------------------------------------------------ | ------------------------------------------------------------------------------------------ |
| P1 | Personal-account pilot: run `python3 scripts/bootstrap.py start`, press Enter at `Use a Projects board? [y/N]` | No owner question, no board created; `check --json` has `"board": false`, both board steps `done`, result `complete` after merge and first sync |
| P2 | Organization pilot: the same                                                               | The same steps and questions as P1 (US1 scenario 2)                                         |
| P3 | P1 pilot: add a roadmap entry, merge, let the roadmap sync apply                           | Epic and provisional Phase 1 carry `status: planned`; the Planning issue has no status label |
| P4 | Push the Phase 1 branch; open a pull request; merge it; close the Phase issue as completed (a Phase PR says `Part of #N`, and a provisional Phase 1 has no `tasks.md` to close it from) | Phase and Epic: `status: in progress`, then `status: in review`; after the close the Phase is `status: done`, the Epic not `done` until it is closed |
| P5 | Add `status: done` by hand to an open Phase; add `status: needs-info` to it                | The sync puts back the derived label; `status: needs-info` stays                            |
| P6 | From a second account that is not a collaborator (the owner's own fork is trusted), open a pull request from a fork of the public pilot whose branch names the Phase | The status sync's jobs are skipped; labels do not change                                   |
| P7 | This repository (board on): run the status sync for all issues                             | Every Epic and Phase gets a label, and its board Status matches it (SC-004); Epics without work move to Planned (or Backlog for `needs-info`) on the board |
| P8 | P1 pilot: run `bootstrap.py init --create-board`, then `bootstrap.py github --apply`       | `[github_project]` added, nothing else changed; board steps appear in `check` as today      |

Record the walkthrough in the Phase 2 pull request (constitution IV).
