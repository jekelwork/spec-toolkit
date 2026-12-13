# Research: Board optional, status labels by default

Decisions for [plan.md](plan.md). Each gives the decision, why, and what else was considered.

## D1. The board setting is the `[github_project]` section

**Decision**: A project uses a board when `project-context.toml` has a `[github_project]` section,
and does not when the section is missing. The section becomes optional in
`project_context.parse_context` (its keys stay required when it is present). No new key.

**Rationale**: The section already holds the board's owner and number, so "the configuration names
a board" (FR-013) is literally true, this repository (which has the section) stays opted in with no
change, and there is nothing to keep in step. The board workflows already skip the board when no
owner is printed (`board-token` action, `--board-owner-or-skip`); a missing section becomes one
more skip reason ("the board is off").

**Alternatives**: `enabled = false` inside the section (two places that can disagree, and an owner
and number to fill in for a board that does not exist); a separate file (one more file to publish
and validate).

## D2. How the adopter opts in

**Decision**:

- `bootstrap.py init`: no board flag means no board, and an interactive `init` no longer prompts
  for a board. `--create-board` and `--project-number N` opt in, as today. The "GitHub owner" value
  is asked for and written only when the board is on.
- `bootstrap.py start` (`project_context` step): when neither board flag is given, it asks
  `Use a Projects board? [y/N]: `; Enter or `n` keeps the board off. Only `y` leads to the existing
  `GitHub Project number (empty to create one): ` prompt. The preview shows `project board = none`
  when the board is off.
- Turning the board on later: `bootstrap.py init --create-board` (or `--project-number N`) on an
  existing, valid `project-context.toml` without a board adds only the `[github_project]` section,
  inserted as text after `[project]`, so every other line (comments, `project.description`,
  `[blast_radius]`) stays byte for byte; `emit_toml` is not used here because it writes only the
  sections it knows and drops comments. Any other change to an existing file still needs
  `--force`. Then `bootstrap.py github --apply` and the board credential, as documented.
- The guide's decision rules ask the board question as one choice with "No board" first and
  recommended.

**Rationale**: One question with a safe default (clarification 2); the owner question of the
guide is raised only by the personal-account note, which `start` prints only when it creates a
board, so with the board off it never appears (FR-010). Reusing the existing flags avoids a new
command.

**Alternatives**: a new `--no-board` flag (one more flag; the default already means no board); a
separate `bootstrap.py board` command for later (more surface than reusing `init`).

## D3. One derivation, two outputs

**Decision**: `scripts/sync-project-status.py` keeps the one set of rules (`desired_status`,
`desired_epic_status`) and gets one more function that maps an issue to its status label:

- Phase: the rule's value (`Planned`, `In progress`, `In review`, `Done`; `Backlog` for a Phase
  closed as not planned that is not retired). A retired Phase (`sync.is_retired`) gets no status
  label.
- Epic: closed → `Done`, or `Backlog` when closed as not planned; open → the rule's value, and
  where the board rule returns "leave as it is" today (no child work yet): `Backlog` while the Epic
  has the `needs-info` label, otherwise `Planned`. `desired_epic_status` itself returns this value,
  so the board gets it too.
- Any other issue (no `roadmap_role` of `epic` or `phase`, a Planning issue, a `Story` issue
  without a Phase marker): no change at all (FR-005, FR-023).

The reconcile reads the issue's current labels only to compute what to add and remove among the
five names of FR-001 (FR-020). A label or board Status set by hand is put back on the next run.

**Rationale**: FR-002 needs exactly one label on every Epic and Phase, so the label cannot "stay
as it is" when it is missing. Deriving the value keeps the label a pure function of repository
data, and giving the board the same value removes the only case where board and label could differ
(SC-004, FR-011). The roadmap sync adds Epics to the board without a Status today, so this also
fills that gap.

**Alternatives**: keep the board's "leave as it is" (board and label would differ for every new
Epic); copy the board Status into the label (needs the board, and makes the label an input to
itself); a second rule set for labels (two sets of rules drift).

## D4. Who writes labels, and with which token

**Decision**:

- The status sync writes the label on every reconcile (`--issue N` and `--all`), with or without a
  board.
- The roadmap sync creates the Epic (with `status: backlog` instead for a `needs-info` entry) and
  the provisional Phase 1 with `status: planned` among their
  labels; the Phase issue sync creates each new Phase with it. Both scripts' creation paths already
  set labels with `GITHUB_TOKEN`.
- The Phase issue sync's `sync_phase_statuses` (it calls the status sync's `reconcile` for the
  issues it closed or reopened, because changes made with `GITHUB_TOKEN` start no workflow) runs
  for labels always and for the board only when the board is not skipped. Today only Phase closes
  and reopens and the Epic close are recorded in `state_changes`; the retire path
  (`retire_removed_phases`) and the Epic reopen (`reopen_incomplete_epic`) are added, so a retired
  Phase loses its label and a reopened Epic loses `status: done` in the same run.
- In the roadmap and Phase issue syncs, label writes run before any board call, and a board call
  that fails is reported and does not stop the label writes (FR-012). Today `sync_project` runs
  before the closes and `sync_phase_statuses`; the order changes so the label part comes first.
- The status-label writer is new: the existing `update_labels` of the roadmap sync does nothing on
  an issue closed as completed, so it cannot set `status: done`.
- The roadmap sync collects the Epics and Phases it closes or reopens (`close_as_not_planned`,
  `reopen_if_deferred`, `reopen_paused_phase`), and the Epics whose `needs-info` label it adds or
  removes, and reconciles their labels after those changes and before the board part.
- Label writes go through `sync.gh`, which uses `GH_TOKEN` (the workflow's `GITHUB_TOKEN`). Board
  calls go through `project_board.project_gh`, the only place that reads `BOARD_GH_TOKEN`
  (FR-019); it also reads an issue's ID for the board, which FR-019 allows. `sync.ENV` drops
  `BOARD_GH_TOKEN` (today it copies the whole environment), so `sync.gh` never carries it. A test
  fails if a label or issue write runs with a `GH_TOKEN` equal to the board token or with a
  `BOARD_GH_TOKEN` key in its environment.
- The five names live once, in `bootstrap_github.LABELS`; the syncs and `roadmap_status.py` take
  them from there. The label writer refuses any name outside the five. A repository test allows
  the five names (and a `status: ` label prefix) in code only in `bootstrap_github.py`, the three
  syncs and `roadmap_status.py` (tests, docs and specs are not scanned), so no other script, gate
  or hook can start deciding from a status label (FR-020). The existing guard that a sync applies
  only labels listed in `LABELS` is extended to `sync-project-status.py`, whose set must be exactly
  the five names.
- One helper, `ensure_status_labels(repository)`, runs once per applying run in all three syncs,
  before any issue is created or edited. It reuses the label listing of
  `bootstrap_github.plan_labels` (`--limit 500`, names compared ignoring case), then runs
  `gh label create` for each of the five `LABELS` status entries that is missing, with its fixed
  name, color and description, and nothing else; an "already exists" answer (another sync created
  it at the same moment) counts as success. `gh issue create --label` fails when a label does not
  exist, so the labels must exist before the roadmap or Phase sync creates an issue (also on a
  repository bootstrapped before this feature). A dry run prints the labels it would create; like
  every other `[dry-run]` line, these and the label changes count as pending changes in
  `sync-task-issues.py --check` and in `first_sync`'s `details.pending_changes`.

**Rationale**: The first label must exist as soon as the issue does: issues created with
`GITHUB_TOKEN` start no `issues` event, and the status sync does not listen to `opened` anyway.

**Alternatives**: let only the status sync write labels and wait for its daily run (new issues
would stay unlabeled for up to a day); a separate label workflow (one more workflow to secure).

## D5. Status sync workflow: two jobs

**Decision**: `.github/workflows/sync-project-status.yml` gets workflow-level
`permissions: contents: read` and two jobs with the same triggers:

| Job      | Permissions                                            | Secrets                                  | Runs                                  |
| -------- | ------------------------------------------------------ | ---------------------------------------- | ------------------------------------- |
| `labels` | `contents: read`, `issues: write`, `pull-requests: read` | none                                     | always (trusted events only)          |
| `board`  | `contents: read`, `issues: read`, `pull-requests: read`  | board App or token, via `board-token`    | only when the board-token action prints an owner |

- `sync-project-status.py` gets `--labels-only` and `--board-only`; with neither it does both (for
  the Phase issue sync and manual runs). The `labels` job runs `--labels-only` and never receives a
  secret; its only action is `actions/checkout` (FR-008).
- Both jobs keep checking out the default branch, or the base commit under `pull_request_target`,
  with `persist-credentials: false` (FR-022); the untrusted head ref stays in `env:`.
- Both jobs run under `pull_request_target` only when
  `github.event.pull_request.head.repo.full_name == github.repository` or the author association is
  `OWNER`, `MEMBER` or `COLLABORATOR`, the same rule as `is_trusted_pull_request` (FR-021).
- Concurrency groups `project-status-labels` and `project-status-board`, each
  `cancel-in-progress: false`.
- The `issues` trigger adds `unlabeled`, so removing a status label by hand is put back at once.
- For `issues` events both jobs run only when the issue has the `Epic`, `Story` or `Planning`
  label (`contains(github.event.issue.labels.*.name, 'Epic')` and the same for the other two), so
  an issue author cannot fill the queue and push out a pending scheduled reconcile. These three
  exact expressions are the FR-007 scan's only allowlist entries in this file; they test role
  labels, never status labels.

**Rationale**: GitHub grants `permissions` per job, not per step, so a split is the only way to
keep the issue write right away from the board secrets and the third-party token action (security
review, finding 2). One job per output also lets the label job run with the board off.

**Alternatives**: one job with `issues: write` (board secrets and issue write in one job); a
separate workflow for labels (the triggers and trust condition would be duplicated in two files).
The roadmap sync and the Phase issue sync already hold `issues: write` and the board credential in
one job each; this feature does not change that (spec scope: FR-008 names the status sync). Their
board calls already use only `BOARD_GH_TOKEN` through `project_gh`.

## D6. No workflow is started by a status label

**Decision**: Facts checked on `main` (2026-12-13): only `sync-project-status.yml` listens to
`issues: labeled`, unfiltered; `roadmap-gate.yml` and `spec-pr-phases.yml` listen to pull request
`labeled`, and status labels are put only on issues; no workflow reads `github.event.label.name`.
Labels written with `GITHUB_TOKEN` start no workflow, so the label job cannot start itself. A
person who changes a status label starts the status sync, which puts the derived label back.

The FR-007 check is a unit test, `scripts/test_workflow_status_labels.py`, which runs in the
Repository tools job with the other `scripts/` tests. Standard library only, so it scans the
whole text of every `.github/workflows/*.yml`/`*.yaml` and `.github/actions/**/action.yml`/`.yaml`
file (comments included), case-insensitively. It fails when the text contains:

- any of the five status label names;
- the string prefix `'status:` or `"status:`;
- `github.event.label` (any property);
- `github.event.issue.labels`;
- `GITHUB_EVENT_PATH` (a `run:` step could read the event file with `jq '.label.name'`).

Exact allowlist entries: the three role-label conditions of the status sync (D5). Pull request
label reads such as `spec-pr-phases.yml`'s `github.event.pull_request.labels.*.name` match none of
the patterns, so they need no entry. No workflow uses any of these forms today (checked on
`main`, 2026-12-13). It passes the status sync's unfiltered `issues: labeled` trigger, and text
outside these files, such as `ROADMAP.md`'s `[status: planned]`, is not scanned. Fixture tests cover
each failing form, including an `if:` with `contains(toJSON(github.event.issue), 'status: done')`
and a `run:` block that compares a label list with `status: done`, and the guard is shown failing
with the rule removed (constitution IV). A whole-text scan is stricter than FR-007 needs and simpler
than parsing `on:`, `if:` and `${{ }}` without a YAML parser.

**Alternatives**: a separate script under `repository_checks.py` (the scripts test suite already is
a step of that job, so a test is the smallest form); a YAML parser (not in the standard library).

## D7. `check --json` with the board off

**Decision**: `format_version` stays `2`. The report keeps all 12 steps. With the board off,
`board_credential` and `board_workflows` are `done`, with the titles `No board: no board
credential needed` and `No board: no board workflows to set`, `action` `null`, and
`details.board` `false` (`board_workflows` keeps its `details.workflows` and `details.not_listed`
keys, all `null`/empty). `github_settings` checks and applies labels, ruleset and fork approval
only, and its title drops "board" and "views". A new top-level field `board` is `true` or `false`.
`first_sync` previews with `--skip-project`. The guide reads `board` and never mentions board steps
when it is `false`.

**Rationale**: The format rule raises the version only for a removed field, a changed meaning, a
new `state`, `actor` or `result` value or a new step; `done` keeps its meaning ("nothing left to
do"), and the rest are additions. Callers written for version 2 keep working.

**Alternatives**: a new state such as `not_needed` (raises the version for every caller); leaving
the steps out (breaks "always all 12").

## D8. `roadmap_status.py` reads labels

**Decision**: The `Board Status` column becomes `Status label` and the JSON key `board_status`
becomes `status_label`, read from the Epic's labels that the script already loads (`issues` with
`labels`). No Project call, no board warning; `--skip-project` is removed. A missing label shows
`-`; two or more show their names joined by `, ` (display only, FR-020). Completion and the
dependency evaluation do not change and never look at labels (FR-016).

**Rationale**: FR-015 and FR-020; nobody outside this repository uses the template yet, so the key
and flag are renamed and removed rather than kept for compatibility.

**Alternatives**: keep `board_status` as the key (the name would lie once the board is optional).

## D9. Label names, colors, descriptions

**Decision** (FR-001, clarification 4), added to `bootstrap_github.LABELS`:

| Name                  | Color    | Description                                  |
| --------------------- | -------- | -------------------------------------------- |
| `status: backlog`     | `EDEDED` | Status of an Epic or Phase, set by the sync  |
| `status: planned`     | `1D76DB` | Status of an Epic or Phase, set by the sync  |
| `status: in progress` | `FEF2C0` | Status of an Epic or Phase, set by the sync  |
| `status: in review`   | `C5DEF5` | Status of an Epic or Phase, set by the sync  |
| `status: done`        | `2DA44E` | Status of an Epic or Phase, set by the sync  |

The existing guard test (a sync script applies only labels listed in `LABELS`) covers them.

## D10. Concurrent writers

**Decision**: The status sync's label job and the Phase issue sync can write one issue at the same
time. No shared lock: each run writes only the difference between the labels it read and the label
it derived, and the scheduled full reconcile (daily, 05:17 UTC) is the authority that fixes a
missing, duplicate or wrong label (FR-023, SC-003).

**Alternatives**: one shared concurrency group across workflows (slows every sync and still allows
stale reads across the schedule).

## D11. Docs, guide, evals

**Decision**: Phase 2 updates every text that calls the board required or reads Status from the
board: `docs/bootstrap.md` (quick start, Choose the owner becomes part of the board opt-in, Board
credentials, the workflow table and the `GITHUB_TOKEN` note, the `check --json` fields), 
`docs/spec-workflow.md`, `docs/roadmap-format.md`, `docs/rule-map.md`,
`docs/ci-and-conventions.md` (the sync table says the status sync needs a board credential and the
Phase sync adds Phases to the board), `scripts/README.md`,
`project-context.example.toml`, the `bootstrap-guide` skill and its `references/board.md` and
`references/decisions.md` and `references/completion.md` (the board workflow check), and
`.agents/skills/github-project-tasks/SKILL.md`, `.agents/skills/start-work/SKILL.md` (the status
sync moves Phases and Epics, not planning issues), and the root `README.md` (it lists the board
and its credential among the default bootstrap steps). The Epic body that
`roadmap_issues.py` writes ("or on the board") changes to name the status label; the next roadmap
sync rewrites every Epic body once, which is accepted. Test fixtures under `scripts/` are published, so
they use generic names (such as `example-org/example`) and no real issue numbers. The guide's offline
eval fixtures and scenario tests are updated; no paid eval run.

**Rationale**: FR-017; constitution IV requires reference tests for skill text.
