# Research: Board views: Epics by default, Phases as a table

## D1. Phase title form

- **Decision**: `<ID> · Phase <N>: <Phase name>`; the provisional Phase 1 is `<ID> · Phase 1: Kickoff — <Epic name>`. The ID comes from `roadmap_issues.roadmap_id_for_path` (the feature directory's three-digit prefix); without one the title stays `Phase <N>: <Phase name>`. One helper in `roadmap_issues.py` builds it, and both syncs call it.
- **Rationale**: The ID first survives truncation; the middle dot is the roadmap's own example and reads as a separator. `pr_conventions.phase_title_matches_number` already searches `\bPhase\s+N\s*:` anywhere in the title, so it accepts the new form with no change, and the three-digit ID cannot be read as a Phase number because it is never followed by `:` (it is followed by ` · Phase`). GitHub's "Create branch" suggestion for `007 · Phase 1: Kickoff — …` is `<issue>-007-phase-1-kickoff-…`, which `PHASE_BRANCH_PATTERN` already accepts (an optional slug prefix before `phase-<N>`).
- **Alternatives**: `[007] Phase 1` (brackets are noisier and dropped from branch slugs anyway); `007 Phase 1` without a separator (reads as one number); dropping the Epic-name suffix on the provisional Phase 1 (it is the only hint of the feature in the issue list until `tasks.md` names Phase 1, so it stays).

## D2. Retitling existing issues

- **Decision**: No new guard. The Phase sync already updates open Phase issues whose title differs (`update_issue_content`), skips closed ones, and the roadmap sync does the same for the open provisional Phase 1. The dry run already prints `[dry-run] update #N (<label>)`; when the title changes, the same line ends with `: title → <new title>`, so the retitle is visible before an apply. It stays one `dry_run` line, because each `dry_run` call counts as one pending change (the `--check` count, `first_sync.details.pending_changes`, the pull request preview summary and the `start` digest).
- **Rationale**: Retitling open Phases is what makes the board readable on existing boards; nobody outside this repository uses the template yet, so an opt-out is not worth its code. Closed history stays as it was.
- **Alternatives**: retitle none (existing boards would stay confusing until every open Phase closes); retitle closed Phases too (rewrites history and needs `allow_closed` everywhere).

## D3. The closed provisional Phase 1 check

- **Decision**: `sync-task-issues.py` tests `"Phase 1: Kickoff" in title` instead of `title.startswith("Phase 1: Kickoff")`, which matches both the old and the new form.
- **Rationale**: Smallest change that keeps today's behaviour for old titles. The issue is already found by its `phase-1` marker; the title test only decides whether a completed provisional Phase 1 may still be retitled.
- **Alternatives**: a marker-only test (would also retitle a closed real Phase 1 whose title was set from `tasks.md`, which today is left alone).

## D4. Creating views through the API (recorded on a scratch board, 2026-12-03)

A throwaway private user project was created, used and deleted:

- A fresh board has one view: `View 1`, `TABLE_LAYOUT`, `filter: null`, no sort, grouping or column grouping.
- `POST /users/{login}/projectsV2/{number}/views` (organizations: `/orgs/{org}/projectsV2/{number}/views`) with `{"name":"Epics","layout":"board","filter":"label:Epic","visible_fields":[Title, Assignees, Sub-issues progress],"sort_by":[[<Roadmap order>,"asc"]],"vertical_group_by":[<Status>]}` returned 201 with every setting kept.
- The same call with `{"name":"Phases","layout":"table","filter":"label:Story","visible_fields":[Title, Assignees, Status, Linked pull requests],"group_by":[<Parent issue>]}` returned 201 grouped by `Parent issue`.
- Field ids for the REST call are each field's `databaseId` (GraphQL `ProjectV2FieldCommon.databaseId`).
- GraphQL `deleteProjectV2View(input: {viewId})` deleted `View 1`; the board's views were then `Epics`, `Phases` in that order, so `Epics` opened by default.
- The views query, in its default order and with `orderBy: {field: POSITION}`, returns the views in creation order; dragging a tab in the board's UI does not change it (recorded in the Phase 2 pilot, W9). The tab order cannot be read.
- The organization path was not recorded (no organization board was at hand); the Phase 2 pilot records it when one is available.
- **Decision**: create both views with REST (`gh api -X POST … --input <body>`, through the existing `gh_json(run, argv, body=…)`), then delete GitHub's default view with GraphQL. The owner path (`users` or `orgs`) comes from the board query's `repositoryOwner.__typename`, which `BOARD_QUERY` already reads.
- **Alternatives**: convert `View 1` with `updateProjectV2View` (cannot set sort or grouping); leave `View 1` and ask the adopter to drag `Epics` first (a manual step on every fresh board).

## D5. Reading views and recognising GitHub's default view

- **Decision**: `BOARD_QUERY` also reads `views(first: 50) { nodes { id name layout filter sortByFields(first: 1) { totalCount } groupByFields(first: 1) { totalCount } verticalGroupByFields(first: 1) { totalCount } } }` and each field's `databaseId`; `load_board` also returns the owner type. GitHub's default view is a view named `View 1` with table layout, an empty or null filter and all three counts 0. It is deleted when every other view on the board is named `Epics` or `Phases` (ignoring case), after the missing toolkit views are created; this also finishes an apply that stopped after creating only one of them. The views are listed in creation order, not tab order (D4), so bootstrap never reads a view's tab position; a view the apply creates is added as the last tab.
- **Rationale**: One query the board plan already makes; no extra call in `check`. Requiring the name keeps a single view the adopter renamed (and so made their own) out of reach; GitHub's interface is not localised, so the name is stable.
- **Alternatives**: a separate views query (one more call per run for no gain).

## D6. Where the views live in the plan and the status output

- **Decision**: A new area `Views` is appended to `AREAS` (`Labels, Board, Ruleset, Actions, Views`), so `apply_plan` applies it last; its lines read `Views: create view Epics (board, Epics by roadmap order)`, `Views: create view Phases (table, Phase issues grouped by parent Epic)` and `Views: delete GitHub's default view View 1`. Missing views make `plan.lines` non-empty, so `github --check` exits 1 and the `github_settings` step is a to-do, exactly as for a missing label; `check --json` gets no new field and its format version does not change. The note `Note: drag the Epics view to the first tab of the board so the board opens on it.` is never drift and is printed once, after `Applied N change(s).`, when the apply created `Epics` while another view stays before it. It is never printed for an `Epics` that already existed, because the API lists views in creation order and does not show the tab order (live W9; spec Session 2026-12-05). The apply adds each view it creates as the last tab, so the check is whether the board keeps a view the apply neither created nor deleted. `start` leaves it out of its preview (as it does the manual line, so the confirm digest does not depend on it) and prints it after `Done: github_settings: …`, through the same session list as the manual line. `apply_plan` adds the `gh auth refresh -s project` hint for the `Views` area too. `github --check --no-board` makes no board call and so reads no views.
- **Rationale**: Reuses the existing drift, preview, apply, `start` digest and error handling with no new step or field; a refused view call cannot stop the other areas because they are applied first, and `apply_plan`'s message already names the failed area.
- **Alternatives**: a new `board_views` step in `check --json` (a new contract field, guide text and tests for a one-time setup); putting the views in the `Board` area (a refused view call would stop the ruleset and Actions areas).

## D7. Visible fields and the board's columns

- **Decision**: `Epics`: board layout, columns by `Status`, cards sorted by `Roadmap order` ascending, visible `Title`, `Assignees`, `Sub-issues progress`. `Phases`: table, grouped by `Parent issue`, visible `Title`, `Assignees`, `Status`, `Linked pull requests`. `Status` and `Roadmap order` may not exist until the `Board` area creates them in the same apply, so the `Views` action reads the field ids again just before it creates the views. A built-in field the board does not return (`Parent issue`, `Sub-issues progress`, `Linked pull requests`) is left out of the view, not an error: the view is still created, without that column, grouping or sort, and the apply prints one `Note:` naming the view and the field (for example `Note: the Phases view was created without "Parent issue" grouping; add it in the view's settings.`). Because views are never changed afterwards, this note is the only place the adopter learns of it, so it is printed after `Applied N change(s).` and `start` carries it to after `Done: github_settings: …` like the drag note (tested in `test_bootstrap_start.py`).
- **Rationale**: Shows progress per Epic and per Phase with no new field (FR-017).
- **Alternatives**: a `Phase number` field (out of scope).

## D8. The guide and the documentation

- **Decision**: The guide's board reference gets one sentence: pass on, once, each note `start` prints after `Done: github_settings: …` (the drag note and the missing-field note of D7) and carry on. `docs/bootstrap.md` (the Board bullet and the GitHub settings section) and `scripts/README.md` describe the `Views` area, the delete of GitHub's default view and the manual steps when GitHub refuses a view call; the old "Configure two Project views" instruction in `scripts/README.md`, the module docstring of `bootstrap_github.py` and the area lists in `bootstrap_github.py` and `bootstrap_steps.py` ("labels, board, ruleset and fork approval") are updated to name the views.
- **Rationale**: The guide already applies the GitHub settings; the views come with them.
