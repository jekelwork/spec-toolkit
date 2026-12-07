# Feature Specification: GitHub App as the preferred board credential

**Feature Branch**: `100-spec-005-create-and-approve-spec-and-plan`

**Created**: 2026-12-06

**Status**: Draft

**Input**: `ROADMAP.md` entry 005; user description: "Let every adopter, solo developers included, use a GitHub App as the preferred credential for the toolkit's board automation, and keep the classic personal access token as a supported, documented fallback. Clarify chooses between two designs: an organization-owned GitHub Projects board (the App needs an organization, a free one is enough), or an issue-based board that an App can serve on a personal account too. Use the full entry text in ROADMAP.md (outcome, scope in/out, depends on 001, notes and the open questions for clarify)."

## Starting point

What exists today, so the requirements below describe only the change:

- The three board sync workflows already accept either credential: a GitHub App (the secrets
  `PROJECT_STATUS_APP_ID` and `PROJECT_BOARD_APP_PRIVATE_KEY`, permissions Issues: read and
  organization Projects: write) or a classic personal access token (`PROJECT_BOARD_TOKEN`). The App
  wins when both are set. Issue writes always use the workflow's own `GITHUB_TOKEN`; the board
  credential is used only for the Projects board, and without one, board sync is skipped with a
  notice.
- GitHub Apps and fine-grained tokens cannot reach a Project owned by a personal account (confirmed
  in a pilot: "Could not resolve to a ProjectV2"), and the board owner must equal the repository
  owner. So the App works today only when an organization owns the repository and the board.
- The bootstrap engine's `board_credential` step reports which credential is configured, from secret
  names only, and offers the classic token command. The `bootstrap-guide` skill and the Board
  credentials section of `docs/bootstrap.md` lead with the classic token and treat the App as the
  organization option. Nothing helps the adopter create the App, and nothing asks about the owner
  before the repository and board exist.
- 001's FR-021 (classic token guidance in the guide) is superseded by this spec; its text stays as
  history.

## Clarifications

### Session 2026-12-06

- Q: Which board design does entry 005 build? → A: The organization-board design: the Projects
  board stays, the App is preferred on an organization (a free one is enough), and the classic token
  stays the fallback for personal accounts. The issue-board designs (with an App, or with
  `GITHUB_TOKEN` only) are rejected because the workflows already support the App on an
  organization board, and entries 007 and 011 built Projects views and auto-add on top of the
  Projects board. (Maintainer decision.)
- Q: How does the adopter create the GitHub App? → A: From a pre-filled App registration link the
  engine supplies (name, minimal permissions, no webhook already filled in); the user creates the
  App, then generates and downloads the key on the App's page. The manifest flow is not used, even
  in the user's own terminal, because its code exchange hands the private key to a script; written
  steps alone are not enough because the user would pick permissions by hand. (Maintainer decision.)
- Q: The bootstrap runs in a clone, so the repository exists already. What happens when a personal
  account owns it? → A: Before the board is created (the `project_context` step, which creates it),
  `start` and the guide ask once: stay on the personal account (classic token later) or move the
  repository to an organization now. The user moves it on GitHub, updates `origin` and runs `start`
  again. Non-blocking. (Maintainer decision; step name corrected after the plan review.)
- Q: What does the user do with the downloaded key file once the secret is set? → A: Delete it
  (and empty the trash). The workflows read the key only from the secret, so the file is not used
  again; when a key is needed for another repository's secret, the user generates a new one on the
  App's page (an App can have several active keys). Local key storage is entry 006's concern.
  (Maintainer decision.)

### Plan review 2026-12-06

Findings of the spec-and-plan review that changed the spec, decided by the agent under the
maintainer's delegation (simplicity and bootstrap UX first):

- The board is created by the `project_context` step (`init --create-board`), not by GitHub
  settings; FR-002, FR-005, US1 and the Assumptions now say so.
- Moving after the board exists: `github --apply` never creates a board, so the docs give the
  manual path (FR-005a).
- A personal account with both credentials set: the App secrets win and cannot reach the board, so
  board sync fails; `check` warns and says to delete the App secrets (US3 scenario 3, FR-009).
- Switching from the token to the App: deleting the secret does not revoke the token, so the text
  also says to revoke it (FR-009).
- The guide's owner question counts as the step's confirmation when the user stays, so the user
  answers one question, not two (FR-002).

### Phase 1 review 2026-12-06

- Q: In which order are the leaked App key steps done? → A: Generate a new key, delete the leaked
  key right away, then set the secret again with the new key (FR-011). This keeps the time the
  leaked key works as short as possible; board sync fails until the secret is set. It matches
  today's docs. (Agent decision under the maintainer's delegation.)

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Choose the owner and the credential knowingly (Priority: P1)

An adopter starting a new project, often a solo developer on a personal GitHub account, reaches the
point where the repository and board are about to be set up. Before anything is created, the
bootstrap (engine, guide and docs) tells them in plain words that the toolkit's preferred board
credential is a GitHub App, why it is safer than a classic token, and that on the organization
design the App needs the repository and board to belong to an organization. It explains that a
private person can create a free organization in a few minutes, without a company or any legal
registration, how to do it, and what it means for them. The adopter then chooses: the App (with an
organization) or the classic token (staying on the personal account).

**Why this priority**: The owner cannot be changed cheaply after the board exists (a personal
board does not move with the repository), so this decision has to come first; everything else in
this feature depends on it being made knowingly.

**Independent Test**: Walk through the bootstrap guide and `docs/bootstrap.md` from a fresh
template on a scratch account. Before the repository or board is created, the adopter is shown the
owner and credential choice with the security comparison and the free-organization explanation,
and can pick either path.

**Acceptance Scenarios**:

1. **Given** an adopter who has not created the repository yet, **When** they follow the quick
   start in `docs/bootstrap.md`, **Then** the owner and credential decision is presented before the
   repository is created, with the reason (Apps cannot reach a personal-account board).
2. **Given** a guided bootstrap in a clone of a personal-account repository with no board yet,
   **When** `start` or the guide reaches the `project_context` step, which creates the board,
   **Then** it asks once, before the board is created, whether to stay on the personal account or move to an organization, and
   either answer lets the bootstrap continue.
3. **Given** the adopter is at that decision, **When** they read the explanation, **Then** it
   states that a free organization needs no company or registration, how to create one, that the
   organization owns the repository and board while they stay its owner, and the GitHub Free limits
   that apply.
4. **Given** the adopter chooses to stay on the personal account, **When** they continue, **Then**
   the classic token path is described as a supported fallback with its risks, and nothing pushes
   them back to the App.

---

### User Story 2 - Create and install a minimal App safely (Priority: P1)

An adopter who chose the App creates it from a pre-filled registration link, so the name,
permissions and settings are already filled in and they choose no permissions by hand. They
generate the private key on GitHub's page and download it themselves, install the App on the
repository, and set the two secrets in their own terminal or on GitHub's secrets page. The coding
agent never sees, reads, lists, moves or passes on the private key or its path.

**Why this priority**: This is the outcome the entry promises: the App path that is safer than the
token must also be one an adopter can complete without hand-picking permissions and without the key
passing through the agent.

**Independent Test**: On a scratch organization, follow the App path from the guide. The App is
created with exactly the minimal permissions, installed on the repository, both secrets are set by
the user, and the next board sync uses the App. The agent session's transcript contains neither the
key nor its path.

**Acceptance Scenarios**:

1. **Given** the adopter chose the App, **When** they open the registration link the engine
   supplies, **Then** GitHub's form is pre-filled with the App name, the minimal permissions, no
   webhook and installation limited to the owner's account.
2. **Given** the App exists, **When** the adopter generates the key, **Then** they download it in
   their browser and set it as a secret in a separate terminal window or on GitHub's page; the
   guide never asks for the key, its path, or to run the secret command itself.
3. **Given** the organization already has the toolkit's App from another repository, **When** the
   adopter bootstraps a second repository, **Then** they are told to add the repository to the
   existing installation and set the secrets for it, instead of creating a second App.
4. **Given** both App secrets are set and the App is installed, **When** the board sync runs,
   **Then** it uses the App and updates the board.

---

### User Story 3 - See which credential is in use, and get the App recommended (Priority: P2)

An adopter or maintainer runs `bootstrap.py check` or `bootstrap.py github` and sees which board
credential is in use. When a classic token is set where the App can be used (an organization-owned
board), the report recommends switching to the App and links the steps; when the board is owned by
a personal account, it says why the token is needed there.

**Why this priority**: Existing projects and adopters who set the token earlier need to learn that
a safer option exists for them, without the recommendation being noise where it cannot apply.

**Independent Test**: Run `check` and `github --check` against scratch repositories with each
combination (organization owner with App, with token, with both, with neither; personal owner with
token, with App, with both, with neither) and compare the reported credential and recommendation with the expected
table.

**Acceptance Scenarios**:

1. **Given** an organization-owned repository with only `PROJECT_BOARD_TOKEN`, **When** `check`
   runs, **Then** the board credential step reports the token in use and recommends the App, and
   stays non-blocking.
2. **Given** a personal-account repository with `PROJECT_BOARD_TOKEN`, **When** `check` runs,
   **Then** it reports the token in use and does not recommend the App, and says why (Apps cannot
   reach a personal-account board).
3. **Given** an organization-owned repository with both credentials set, **When** `check` or
   `github` runs, **Then** it reports that the App is used and the token is unused, and says to
   revoke the token and then delete the secret.
4. **Given** a personal-account repository with the App secrets set (with or without the token),
   **When** `check` runs, **Then** it warns that the App cannot reach a personal-account board,
   that the App secrets take precedence over the token, and that deleting the App secrets restores
   board sync with the token.

---

### User Story 4 - Stay on the classic token with clear guidance (Priority: P3)

An adopter who keeps their personal account, or who chooses the token for simplicity, still gets
clear, complete guidance: the scopes, an expiry, where to set it, what a leak exposes, and how to
replace it.

**Why this priority**: The token stays a supported fallback; its guidance exists today and must
survive the reordering without losing anything.

**Independent Test**: Read the reordered Board credentials section and the guide's credential
reference; every fact of today's token guidance is still present, after the App path.

**Acceptance Scenarios**:

1. **Given** the adopter chose the token, **When** they follow the guide, **Then** they get the
   scopes, the expiry advice, the engine-supplied secret command for a separate terminal, and the
   leak guidance, as today.

### Edge Cases

- The repository is owned by a personal account when bootstrap starts (the usual case, since the
  bootstrap runs in a clone): before the board is created, the user is asked once whether to stay
  or move to an organization (FR-002, FR-005). The user moves the repository themselves; local
  clones keep working through GitHub's redirect but should update `origin`. The toolkit never
  transfers anything itself.
- The board was already created under the personal account and the user moves later: the board
  does not move; the docs give the manual path (FR-005a).
- Only one of the two App secrets is set: reported as incomplete (today's behavior), naming the
  missing one.
- The App exists but is not installed on this repository: the board sync cannot get a token; the
  docs and the check's action say to add the repository to the installation.
- The App was created with more permissions than needed (by hand, or edited later): the docs list
  the minimal permissions so the adopter can compare; the toolkit cannot read an App's permissions
  from secret names.
- A private repository in a free organization: organization secrets may not reach it, so the
  secrets are set per repository; and rulesets and required reviews are not available for private
  repositories on GitHub Free. Both are stated at the owner decision.
- The private key leaks: the docs say how to generate a new key on the App's page, delete the
  leaked key right away and then set the secret again (FR-011), in the same place as the token's
  leak guidance.
- The adopter pastes the key, its contents or its path into the agent session: the guide follows the
  existing leaked-credential rules and treats the key as leaked.

## Requirements *(mandatory)*

### Design choice

- **FR-001**: The feature MUST build the organization-board design: the GitHub Projects board
  stays, owned by the repository owner; the GitHub App is the preferred credential when that owner
  is an organization (a free one is enough); the classic token stays the fallback, and the only
  board credential for a personal account. The issue-board designs (board on repository issues,
  with an App or with the workflows' own `GITHUB_TOKEN` only) are not built.

### Organization-board design

- **FR-002**: The owner decision (organization or personal account) MUST come before the
  repository is created in `docs/bootstrap.md` (the quick start and the "Create the repository from
  the template" section), and before the board is created in the guided paths: when the repository
  is owned by a personal account, `start` and the `bootstrap-guide` skill MUST ask once, before the
  `project_context` step creates the board, whether to stay on the personal account (classic token
  later) or move the repository to an organization now. The question is a choice, never a blocker;
  in the guide, "stay" also counts as the step's confirmation, so the user answers once.
  It MUST state the reason (GitHub Apps and fine-grained tokens cannot reach a Project owned by a
  personal account). It is not asked when the repository is owned by an organization or the board
  already exists.
- **FR-003**: At that decision, where the user chooses between the App and the classic token, the
  docs and the guide MUST explain: a private person can create a free organization in a few
  minutes, without a company or legal registration; how to create one; the organization owns the
  repository and board while the user stays its owner; an existing repository can be moved there,
  and local clones keep working through GitHub's redirect but should update their remote with
  `git remote set-url`; a board owned by the personal account does not move with the repository and
  is recreated under the organization; and the GitHub Free limits that apply (organization secrets
  may not reach private repositories; rulesets and required reviews need a public repository on
  GitHub Free).
- **FR-004**: The App's permissions MUST be exactly repository Issues: read and organization
  Projects: write (plus the Metadata: read GitHub always grants), with no webhook and installable
  only on the owner's account.
- **FR-005**: When the user chooses to move, nothing is written; the user transfers the repository
  on GitHub, updates `origin` with `git remote set-url` and runs `start` again, so the board is
  created under the organization. When the user stays, the board credential step and the guide say that the App cannot be used there and
  offer the classic token. The toolkit MUST NOT move the repository or the board itself.
- **FR-005a**: For a move after the board exists, the docs MUST give the manual path: create a new
  board under the organization (`gh project create`), change `github_project.owner` and `number` in
  `project-context.toml` in a reviewed pull request, then run `bootstrap.py github --apply`.
- **FR-006**: The guidance MUST say that one App per organization is reused across its
  repositories: a second repository is added to the existing installation (with "Only select
  repositories", recommended), and its secrets are set at the organization level, limited to
  selected repositories, when they reach the repository, else per repository with a newly
  generated key (FR-008a). The engine cannot see whether an App exists, so its App advice always
  offers both: create the App, or add this repository to the organization's existing one.

### App setup, reporting and guidance

- **FR-007**: App setup MUST start from a pre-filled App registration link that the engine
  supplies with the owner, the App name and the minimal permissions already set, so the user picks
  no permission by hand. The toolkit MUST NOT use the GitHub App manifest flow, in the agent's shell
  or anywhere else, because its code exchange returns the private key in an API response.
- **FR-008**: The private key MUST be generated and downloaded by the user in their browser and set
  as a secret by the user in a separate terminal window or on GitHub's secrets page. The engine and
  the guide MUST NOT ask for the key, its contents or its path, read or list a key file, or run the
  secret command. The engine MUST supply the secret commands with the repository named (as it does
  for the token today), reading the key file by input redirection so no prompt is involved.
- **FR-008a**: After the secret is set, the docs and the guide MUST tell the user to delete the
  downloaded key file (and empty the trash), and say that a new key is generated on the App's page whenever one is needed
  again (for example for another repository's secret).
- **FR-009**: `bootstrap.py check` (the `board_credential` step and `check --json`) and
  `bootstrap.py github` MUST report which credential is in use (App, classic token, both with the
  App used, incomplete App, none) and MUST recommend the App when a personal token is set where the
  App can be used. The step stays non-blocking. The recommendation is confirmed only from secret
  names; values are never read. When the App replaces the token, the text MUST say to revoke the
  token on GitHub and then delete the secret. On a personal account with the App secrets set, it MUST
  warn that board sync fails and that deleting the App secrets restores the token.
- **FR-010**: The Board credentials section of `docs/bootstrap.md` MUST be reordered: the App path
  first, then the classic token as the documented fallback, with a security comparison of the two
  (what each can do if it leaks, who it acts as, how long it lives, which repositories and boards
  it reaches: the App's Projects permission covers every Project of the organization, and its
  Issues read every repository it is installed on).
  Nothing of today's token guidance may be lost.
- **FR-011**: The leaked-credential guidance MUST cover the App's private key: generate a new key on
  the App's settings page, delete the leaked key right away (GitHub keeps at least one key per App,
  so the new one must exist first), then set the secret again with the new key in a separate
  terminal; board sync fails until the secret is set.
- **FR-012**: The `bootstrap-guide` skill's credential guidance MUST present the App as the
  preferred credential and the token as the fallback, with the choice asked as before (optional
  step, "Set up a credential now" or "Skip and continue"), and MUST keep every existing safety rule
  about secrets and keys.
- **FR-013**: Every behavior change in the engine MUST have automated tests written first; the
  guide's credential guidance MUST have reference tests (every command, file and doc section it
  names exists) and a guard test for the rule that the guide never asks for or handles the key.
  The App path MUST be verified live on a scratch organization and the token path on a scratch
  personal account, recorded in the pull request.
- **FR-014**: Published files MUST stay neutral: the App name in the registration link MUST be
  derived from the adopter's project (for example from `project-context.toml`), never this
  repository's name.

### Key Entities

- **Board credential**: the secret or secrets the board sync workflows use for the Projects board;
  one of the App (two secrets) or the classic token (one secret); reported by name only.
- **Repository owner kind**: organization or personal account; decides whether the App can be
  used on the organization-board design.
- **App registration link**: the pre-filled URL for GitHub's new App form; carries the owner, name,
  permissions and settings, never a secret.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: An adopter on a personal account who chooses the App can create a free organization,
  create and install the App and set both secrets in under 15 minutes, following only the guide.
- **SC-002**: In a live walkthrough of the App path, the adopter chooses no App permission by hand,
  and the created App has exactly the permissions of FR-004.
- **SC-003**: In every walkthrough transcript, the private key, its contents and its path appear 0
  times in the agent session.
- **SC-004**: For each owner-and-credential combination of User Story 3, `check` reports the
  credential in use and recommends the App exactly where it can be used (100% of the combinations
  in the test table).
- **SC-005**: Every fact in today's classic token guidance is still present after the reorder
  (checked item by item in review).

## Assumptions

- The repository is created by the user (`gh repo create --template` or the web button), as today;
  the owner decision is guidance in the docs before that step, and a question in the guided paths
  at the `project_context` step, which creates the board.
- GitHub App names are unique across GitHub, so the pre-filled name is a suggestion the user can
  edit on GitHub's form when it is taken; the secrets and the workflows do not depend on the name.
- `RULESET_CHECK_TOKEN` stays a separate fine-grained token; replacing it with the App is not part
  of this entry.
- App user-to-server tokens, moving a repository or board for the user, a shared public App and
  platforms other than GitHub are out of scope (entry 005, Scope out).
- The wording fix for the classic `repo` scope is chore #91, not this entry.
- Entry 004 changes the same skill and engine; Phase order is coordinated at task time, and if this
  entry lands first, 004's evaluation scenarios cover the new steps.
- Entry 006 (bot identity) builds on the App set up here and is not part of this entry.
