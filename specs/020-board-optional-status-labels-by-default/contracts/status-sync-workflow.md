# Contract: status sync workflow and scripts

## `.github/workflows/sync-project-status.yml`

Triggers: `push` (Phase and spec branches), `pull_request_target` (opened, reopened,
ready_for_review, converted_to_draft, closed), `issues` (closed, reopened, labeled, and new:
unlabeled), `schedule`, `workflow_dispatch` (default branch only).

Workflow-level `permissions: contents: read`. Two jobs ([research D5](../research.md#d5-status-sync-workflow-two-jobs)):

| Job      | `permissions`                                            | Secrets | Actions                            | Command                                    |
| -------- | -------------------------------------------------------- | ------- | ---------------------------------- | ------------------------------------------ |
| `labels` | `contents: read`, `issues: write`, `pull-requests: read` | none    | `actions/checkout` only            | `sync-project-status.py … --apply --labels-only` |
| `board`  | `contents: read`, `issues: read`, `pull-requests: read`  | board   | checkout, `./.github/actions/board-token` | `sync-project-status.py … --apply --board-only`, only when the action prints an owner |

Both jobs:

- `if:` adds, for `pull_request_target`, `head.repo.full_name == github.repository` or
  `author_association` in `OWNER`, `MEMBER`, `COLLABORATOR` (FR-021).
- check out the default branch, or `pull_request.base.sha` under `pull_request_target`, with
  `persist-credentials: false`; never the head (FR-022).
- for `issues` events, run only when the issue has the `Epic`, `Story` or `Planning` label.
- pass the branch and issue number only through `env:`.
- `concurrency`: `project-status-labels` and `project-status-board`, `cancel-in-progress: false`.

## `scripts/sync-project-status.py`

```text
sync-project-status.py (--issue N | --all) [--apply]
                       [--labels-only | --board-only]
                       [--project-owner OWNER] [--project-number N]
```

- Neither `--labels-only` nor `--board-only`: labels, then the board when a board is configured.
- `--labels-only`: never reads `project-context.toml`'s board, never calls `project_board`.
- `--board-only`: as the script works today (needs a configured board).
- With no `[github_project]` and no `--project-owner`/`--project-number`, the board part is skipped
  with `Board is off; board statuses skipped.`
- Label lines: `#N: add status: in progress`, `#N: remove status: planned`; dry run prefix
  `[dry-run] `.
- Exit 0 on success; non-zero on an API error, as today.

## Roadmap and Phase issue syncs

- All three syncs call `ensure_status_labels` once per applying run, before any issue create or
  edit: it creates only the missing ones of the five status labels.

- `sync-roadmap-issues.py` creates the Epic and the provisional Phase 1 with `status: planned`
  (a `needs-info` Epic with `status: backlog`; Planning issues without a status label), and
  reconciles the labels of the Epics and Phases it closes or reopens, and of the Epics whose
  `needs-info` label it changes, after those changes and before the board part.
- `sync-task-issues.py` creates each new Phase with `status: planned`; its `sync_phase_statuses`
  reconciles labels for every Phase and Epic it closed or reopened, also with `--skip-project`, and
  the board only without it.
- Both keep `--skip-project` for the board; the workflows pass it when no board owner is printed
  (the board is off, or no credential).

## Token routing (FR-019)

Label and issue writes: `sync.gh` with `GH_TOKEN` (the workflow's `GITHUB_TOKEN`). Board calls:
`project_board.project_gh` with `BOARD_GH_TOKEN`, including the issue-ID read it needs to add an
issue to the board. No other code reads `BOARD_GH_TOKEN`, and `sync.ENV` does not carry it.
