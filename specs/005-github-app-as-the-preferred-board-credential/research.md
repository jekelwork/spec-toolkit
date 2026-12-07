# Research: GitHub App as the preferred board credential

## D1. How the App is created: a pre-filled registration link

- **Decision**: The engine builds GitHub's "register a GitHub App using URL parameters" link for
  the organization:
  `https://github.com/organizations/<org>/settings/apps/new?name=<name>&url=<repository URL>&public=false&webhook_active=false&issues=read&organization_projects=write`.
  Values are URL-encoded. `metadata=read` is not passed (GitHub always grants it). Every value on
  the form stays editable by the user before they click Create.
- **Rationale**: GitHub documents these parameters (base URL per owner kind; `name`, `url`,
  `public`, `webhook_active`, and each permission as `<permission>=read|write`; a permission left
  out is "No access"; the user can edit preselected values). The private key is generated on the
  App's settings page after creation, in the user's browser, so the key never reaches a script.
  The permission identifiers `issues` and `organization_projects` are the ones the App manifest's
  `default_permissions` uses; the live walkthrough (quickstart W1) confirms that the form shows
  Issues: Read-only and organization Projects: Read and write and nothing else.
- **Alternatives considered**: the manifest flow (rejected in clarify: its code exchange returns
  the private key to a script); written steps only (rejected: the user picks permissions by hand).

## D2. The App's name

- **Decision**: `<project name> board`, from `project-context.toml` `[project] name`: characters
  other than ASCII letters, digits, spaces, `-` and `_` are removed, the result is trimmed and cut
  to 28 characters, then ` board` is appended (34 at most); `board` alone when nothing is left. The name is a suggestion: App names are unique
  across GitHub, and the user edits it on the form when it is taken.
- **Rationale**: neutral (FR-014), recognisable on the organization's Apps page, never names this
  repository. Nothing downstream depends on the name (the workflows use the Client ID).
- **Alternatives considered**: the repository name (collides between organizations as easily, and
  less clear on an organization that holds several projects); a random suffix (hard to recognise).

## D3. Where the owner question is asked: the `project_context` step

- **Decision**: The question comes in the `project_context` preview, because `init --create-board`
  creates the board in that step (GitHub settings only adds fields and views later). When the
  repository owner is a personal account and the step will create a board, the preview gets a note:
  the board will belong to the personal account; a GitHub App, the safer board credential, cannot
  reach such a board; to use one, answer no, move the repository to an organization (free) and run
  `start` again; to stay, confirm and use a classic token later. The confirmation prompt is the
  choice, so no new flag, step, state or `check --json` field is needed. No note when the owner is
  an organization, when an existing board is given (`--project-number`), or when the owner kind
  cannot be read (one `gh api users/<owner>` call; a failure only drops the note).
- **Rationale**: simplest possible UX: one note at the one point where the decision still costs
  nothing. Before `project_context` nothing records the owner, so a user who moves only updates
  `origin` (`git remote set-url`); the bootstrap issue and its branch move with the repository.
  The guide turns the note into a two-option question ("Stay on my personal account and create the
  board" / "Move to an organization first"); "stay" counts as the explicit yes for the step, so the
  user answers once. The note links to a new `### Choose the owner` section (D7).
- **Alternatives considered**: a new blocking decision step (rejected in clarify: blocking); asking
  at `github_settings` (too late: the board already exists by then); asking at `prerequisites`
  (earlier than needed, and asks users who pass an existing board).

## D4. What `check` and `github` report

- **Decision**: `detect_board_credential` and `report_credentials` learn the owner kind and
  recommend as below. The owner kind is read once per run: `start` keeps it in `env.session`,
  `github` reuses the `__typename` its board query already returns (`load_board`), and `check`
  makes the one `gh api users/<owner>` call. The plain-text `check` builds its credential line by
  parsing the `github --check` lines (`bootstrap_check._credential_step`), so it learns the new
  `Recommended:`, `Warning:` and unused-token `Note:` lines too. `start`'s `github_settings` preview leaves the new lines
  out of the preview and its digest, like the `Board credential:` line today, so an owner-kind read
  that changes between preview and confirmation never causes exit 4.

  | Owner        | Secrets set     | State      | Recommendation                                             |
  | ------------ | --------------- | ---------- | ---------------------------------------------------------- |
  | Organization | none            | `optional` | the App (create it, or add this repository to the organization's App): link and secret commands |
  | Organization | token only      | `done`     | switch to the App, then revoke the token and delete the secret |
  | Organization | App             | `done`     | none                                                       |
  | Organization | both            | `done`     | the App is used: revoke the token, then delete its secret |
  | User         | none            | `optional` | the classic token command, with "an App cannot reach a personal-account board" |
  | User         | token           | `done`     | none                                                       |
  | User         | App, or both    | `optional` | warn: the App cannot reach the board and wins over the token; delete the App secrets and use the token |
  | unknown      | none            | as today   | as today, plus a one-sentence hint that an organization should use the App (no `recommended` key) |
  | unknown      | any other       | as today   | as today (no recommendation)                               |
  | Organization or unknown | one App secret | `optional` | as today: name the missing secret              |
  | User         | one App secret  | `optional` | delete the leftover App secret; use the token              |

  New `details` keys on `board_credential`, all optional: `owner_type` (`Organization`, `User` or
  absent when unread), `recommended` (`app` or `token`, absent when unknown), and
  `app_registration_url` (present when the App is recommended and not configured). The step's
  `action.command` stays a single runnable command: the App ID command for an organization, the
  token command for a personal account. The key command (D5) is the one command that is not
  runnable as is, so it goes in its own field, `action.key_command`, treated like `action.command`
  (never escaped; dropped when unsafe) and listed in `commands.user_only`; the docs' `action` and
  `user_only` definitions are extended to name it. `format_version` stays `2`: the field and keys
  are additive. When organization secrets were not checked, the title keeps today's
  `organization secrets not checked` qualifier.
- **Rationale**: the recommendation appears only where the App can work (FR-009, SC-004). The
  state rules do not change, so `result`, `next_step` and exit codes do not change.
- **Alternatives considered**: a new step (rejected: more surface, same information); reading the
  owner kind from the board query (`github` has it, `check` does not always load the board).

## D5. The key secret command

- **Decision**: `gh secret set PROJECT_BOARD_APP_PRIVATE_KEY -R <owner>/<repo> < ` followed by
  the key file's path, which the user adds by dragging the downloaded file into the terminal (or
  typing its path). The redirection needs a POSIX shell (macOS, Linux, WSL or Git Bash); in
  PowerShell, or without a terminal, the user sets the secret on GitHub's secrets page instead. The
  App ID command uses the prompting form like the token today:
  `gh secret set PROJECT_STATUS_APP_ID -R <owner>/<repo>`, and the user pastes the Client ID shown
  on the App's page.
- **Rationale**: a PEM key is multi-line, and `gh`'s prompt reads one line, so the key must come
  from the file by redirection. Dragging a file into a terminal pastes its path in every common
  terminal. The agent never builds or runs either command and never sees the path.
- **Alternatives considered**: `--body "$(cat key.pem)"` (puts the key on a command line, visible
  to other processes); a toolkit script that reads the file (the key would pass through a script).

## D6. Deleting the key file, and reuse across repositories

- **Decision**: After `check` confirms the secret names, the guide tells the user once to delete
  the downloaded key file. A second repository of the same organization is added to the App's
  installation ("Only select repositories" is recommended: "All repositories" widens Issues read
  to every repository); its secrets are set as organization secrets limited to selected
  repositories when the plan allows it for that repository, else per repository with a newly
  generated key. Because `check` cannot see whether the App exists, its App advice always offers
  both: create the App, or add this repository to the organization's existing App. The docs say
  that everyone who can push to any repository holding the key can use it for all of them, so
  repositories with different collaborators, or with private issues, get separate Apps.
- **Rationale**: clarify answer; the workflows read only the secret.

## D7. Docs and guide

- **Decision**: `docs/bootstrap.md`: a one-line pointer in the quick start and a new
  `### Choose the owner` section under "Create the repository from the template" (the free
  organization explanation of FR-003); the Board credentials section reordered (App first, a short
  comparison table stating the App's organization-wide Projects scope, then the token);
  "Organization board (GitHub App)" rewritten around the link; leaked-credential guidance for the
  App key (new key first, then delete the leaked one); switching from the token (revoke the token,
  then delete the secret); a "Move to an organization later" subsection (transfer,
  `git remote set-url`, `gh project create` under the organization, `github_project.owner` and
  `number` changed in a reviewed pull request, then `github --apply`). The machine-readable status
  tables, `scripts/README.md` (the `bootstrap.py` credential output), `docs/spec-workflow.md` (which
  calls the token "the simple path for any board") and the published mention of roadmap entry 005
  in `docs/bootstrap.md` (constitution VI) are updated too. `start`'s credential note after
  `Done: github_settings: …` also prints the registration link and the secret commands for the
  organization rows, so a terminal-only user gets them. The guide's
  `references/board.md` presents the App first; a new short section tells the guide to turn the
  `project_context` owner note into a two-option question. The safety rules are unchanged and
  extended to the key path. 001's FR-021 stays as history.
- **Rationale**: FR-002, FR-003, FR-010 to FR-012; plain, short text (maintainer preference).

## D8. Verification

- **Decision**: unit tests for the link, the name, the owner read, every row of D4's table, the
  `project_context` note and its absence cases; reference and guard tests for the guide; live
  walkthroughs on a scratch organization and a scratch personal account (quickstart), recorded in
  the pull request. A `security-auditor` pass runs on the implementation diff (constitution V:
  secrets guidance changes).
