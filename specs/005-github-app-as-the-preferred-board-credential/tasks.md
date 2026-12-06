---
description: 'Task list for GitHub App as the preferred board credential'
---

# Tasks: GitHub App as the preferred board credential

**Input**: Design documents from `specs/005-github-app-as-the-preferred-board-credential/`
(plan.md, spec.md, research.md D1–D8, data-model.md, contracts/credential-output.md,
quickstart.md W1–W6)

**Tests**: Required. Constitution IV (quality gate) applies: every behaviour change has a test task
written before its implementation task, and the test is shown failing before the implementation
makes it pass; every guard test is shown failing with the rule it protects removed. Tests use
`unittest` and the existing injected fakes (`FakeGitHub` in `scripts/test_bootstrap_github.py`,
the fakes of `scripts/test_bootstrap_steps.py`, `scripts/test_bootstrap_check.py` and
`scripts/test_bootstrap_start.py`); no unit test calls the network.

**Organization**: One `## Phase`, one GitHub Phase issue (plan.md "Phases"). The user stories
share the owner-kind read and the Board credentials docs, so they are built together: US1 (owner
note, Choose the owner), US2 (registration link, secret commands, key handling), US3 (owner-aware
reporting), US4 (token guidance kept).

## Format: `[ID] [P?] [Story] Description`

- **[P]**: Can run in parallel (different files, no dependencies on incomplete tasks)
- **[Story]**: Which user story the task belongs to (US1–US4)

---

## Phase 1: GitHub App as the preferred board credential

**Goal**: an adopter on a personal account is asked once, before `project_context` creates the
board, whether to stay or move to an organization; on an organization, `check`, `github` and
`start` recommend the GitHub App with a pre-filled registration link and the two secret commands;
on a personal account they explain why the classic token is needed; the docs and the guide present
the App first and never handle the key (FR-001–FR-014; SC-001–SC-005).

**Independent test**: quickstart W1–W6.

**Checkpoint**: the full `scripts/` suite passes with every new test seen failing first; every row
of contracts/credential-output.md has a test; the guide's safety lint passes.

### Tests first

- [ ] T001 [P] [US2] [US3] In `scripts/test_bootstrap_github.py`, write failing tests for new helpers in `scripts/bootstrap_github.py`: (a) `read_owner_type(owner, run)` calls `gh api users/<owner> --jq .type` and returns `"Organization"` or `"User"`, and `None` when the call fails or returns anything else (data-model.md "Owner kind"); (b) `app_name(project_name)` keeps only ASCII letters, digits, spaces, `-` and `_`, trims, cuts to 28 characters, then appends `" board"`; returns `"board"` when nothing is left (research D2); (c) `app_registration_url(org, project_name, repo)` returns exactly `https://github.com/organizations/<org>/settings/apps/new?name=<name>&url=https://github.com/<repo>&public=false&webhook_active=false&issues=read&organization_projects=write` with every value URL-encoded and no `metadata` parameter (research D1); (d) `report_credentials` prints, after the existing `Board credential:` line, exactly one extra line per contracts/credential-output.md "`bootstrap.py github` credential lines" (organization with none or token only: `Recommended: …<link>…`; organization with both: `Note: PROJECT_BOARD_TOKEN is unused …`; personal account with the App or both: `Warning: a GitHub App cannot reach …`; otherwise none, also when the owner kind is unknown); (e) `run_github` passes the board query's owner `__typename` to `report_credentials` instead of a second owner read (research D4); (f) `github --check` exit codes are unchanged by the new lines.
- [ ] T002 [P] [US2] [US3] In `scripts/test_bootstrap_steps.py`, write failing tests for `detect_board_credential` covering every row of the `board_credential` table in contracts/credential-output.md (state, title, `action.text`, `action.command`, `action.doc`), including: the `organization secrets not checked` qualifier kept in the `optional` titles; `details.secrets` listing the token too when both are set; `details.owner_type` and `details.recommended` present only when the owner kind was read; `details.app_registration_url` and `action.key_command` (`gh secret set PROJECT_BOARD_APP_PRIVATE_KEY -R <repo> < `) only in the "Organization, none" and "Organization, token only" rows; the unknown-owner and `not_checked` rows unchanged from today. Also test: `escape_report` leaves `action.key_command` unescaped; `action()` drops an unsafe `key_command` like an unsafe `command`; `commands_report` lists `key_command` in `user_only` (never `agent_after_yes`); `format_version` stays 2; the owner kind is read once per `build_report`.
- [ ] T003 [P] [US3] In `scripts/test_bootstrap_check.py`, write failing tests that the plain-text `check` credential step (`_credential_step`) carries the `Recommended:` line as its note for an organization with none or token only, and the new `Warning:` line for a personal account with the App secrets; the existing title, state and the required-reviews hint are unchanged (contracts/credential-output.md "Plain-text `check`").
- [ ] T004 [P] [US1] [US2] In `scripts/test_bootstrap_start.py`, write failing tests: (a) the `project_context` preview prints the owner note of contracts/credential-output.md exactly, before the confirmation line, when the owner is a `User` and the step creates a board; (b) no note for an `Organization` owner, for `--project-number N`, or when the owner kind is unknown; (c) the note is left out of the preview digest, so a preview with the note and a `--confirm` run without it (owner kind changed or unreadable) get the same digest; (d) the `github_settings` preview and its digest leave out the new `Recommended:`, `Note: PROJECT_BOARD_TOKEN is unused` and `Warning: a GitHub App cannot reach` lines; (e) the credential note after `Done: github_settings: …` prints, for the "Organization, none" row only, `App registration link: <link>`, `App ID secret: <action.command>` and `Key secret: <action.key_command><path to the downloaded key file>`, and is unchanged for the other rows.

### Implementation

- [ ] T005 [US2] [US3] In `scripts/bootstrap_github.py`, add `read_owner_type`, `app_name`, `app_registration_url` and the owner-aware lines in `report_credentials` (taking the owner kind as an argument; `run_github` passes the board's `__typename` from `load_board`, or `read_owner_type` when the board was not loaded); make T001 pass (depends on T001).
- [ ] T006 [US2] [US3] In `scripts/bootstrap_steps.py`, extend `action()` with an optional `key_command` (dropped when unsafe, never escaped by `escape_report`), make `commands_report` list it in `user_only`, and make `detect_board_credential(repo, run, owner_type=…)` build the contract rows; `build_report` reads the owner kind once (from the repository owner, which equals the board owner) and passes it; make T002 pass (depends on T002, T005).
- [ ] T007 [US3] In `scripts/bootstrap_check.py`, make `_credential_step` carry the `Recommended:` line in its note alongside the warnings; make T003 pass (depends on T003, T005).
- [ ] T008 [US1] [US2] In `scripts/bootstrap_start.py`: return `PreviewLines` from `ProjectContextAction.preview` with the owner note shown but left out of `digest_lines`, reading the owner kind once per run into `env.session`; filter the new `github` lines in `GitHubSettingsAction.preview`; print the link and the two commands in `after_done` for the "Organization, none" row; reuse the owner kind from the session in `_dry_run`'s credential read; make T004 pass (depends on T004, T006).

### Guide and documentation

- [ ] T009 [P] [US1] [US2] [US4] In `scripts/test_bootstrap_guide_skill.py` and `scripts/test_bootstrap_guide_safety.py`, write failing reference and guard tests: the guide's `references/board.md` names `action.key_command` and `details.app_registration_url`, links `docs/bootstrap.md#choose-the-owner` and `#board-credentials` (anchors exist), tells the user to delete the key file after the secrets are confirmed, and states the owner question as one two-option choice whose "stay" answer is the `project_context` confirmation; guard: the guide never asks for the key, its contents or its path, never completes or runs `key_command`, and the safety lint still passes; `docs/bootstrap.md` has `### Choose the owner`, no published mention of roadmap entry 005, and the App key leak steps in the order "new key, set the secret, delete the leaked key". Show each guard failing with its rule removed.
- [ ] T010 [US1] [US2] [US4] Update `.agents/skills/bootstrap-guide/references/board.md` (Board token section: the App first on an organization with the link and the two commands from the report, "Only select repositories", reuse of the organization's App, delete the key file, the token as the fallback with today's rules kept; a new short section for the owner note at `project_context`) and, if needed, one pointer in `.agents/skills/bootstrap-guide/SKILL.md`; run `python3 scripts/agent_setup.py sync`; make T009's guide tests pass (depends on T009, T006).
- [ ] T011 [US1] [US2] [US3] [US4] Update `docs/bootstrap.md` per research D7: a one-line owner pointer in Quick start; `### Choose the owner` under "Create the repository from the template" (FR-003 explanation, GitHub Free limits, PowerShell note); Board credentials reordered (App first, comparison table with the organization-wide Projects scope, then the token, every fact of today's token text kept); "Organization board (GitHub App)" around the link, "Only select repositories", organization secrets limited to selected repositories, delete the key file; switching from the token (delete the secret, revoke the token); App key leak steps; "Move to an organization later" (FR-005a); the Machine-readable status `action`, `user_only` and `board_credential` details rows; remove the published mention of roadmap entry 005. Also update `docs/spec-workflow.md` (no "simple path for any board" for the token) and the `bootstrap.py` credential output in `scripts/README.md`. Run Prettier; make T009's doc tests pass (depends on T009).

### Phase 1 wrap-up

- [ ] T012 Run the full `scripts/` suite, `python3 scripts/check_roadmap.py`, `python3 scripts/agent_setup.py check` and Prettier; confirm every new test was seen failing first; check neutrality (constitution VI) of the published files in `git diff --name-only origin/main...HEAD`; run `security-auditor` on the diff (constitution V) and `code-reviewer` on the final diff (depends on T005–T011).
- [ ] T013 Run the walkthroughs that need no organization (W3, W5 on a scratch personal repository; W6 for the personal-account case) and record them in the Phase pull request; list W1, W2, W4 and the organization part of W6 as pending a scratch organization (depends on T012).

---

## Dependencies and execution order

- T001–T004 and T009 are independent test tasks and can be written in parallel.
- T005 before T006 and T007; T006 before T008 and T010.
- T011 depends only on T009.
- T012 after all implementation; T013 last.

## Parallel opportunities

- Tests: T001, T002, T003, T004, T009 (different files).
- After T005: T007 alongside T006; after T009: T011 alongside the code tasks.

## Implementation strategy

One Phase and one pull request: the owner-kind read is shared by every part, and each part is
small. The docs and guide land with the code so the texts they quote match the engine.
