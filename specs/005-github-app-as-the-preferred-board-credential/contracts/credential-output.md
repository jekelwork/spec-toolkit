# Contract: credential output

Exact user-facing texts. `<repo>` is `owner/name`, `<link>` the App registration link (research
D1), `<doc>` is `docs/bootstrap.md#board-credentials`. Tests assert these strings.

## `project_context` preview note (start, research D3)

Printed in the preview, before the confirmation line, only when the owner is a personal account
and the step creates a board:

```text
Note: <owner> is a personal account, so the new board will belong to it too. The safer board
credential, a GitHub App, works only with a board owned by an organization (a free one is enough).
To use it, answer no, move the repository to an organization and run start again (see
docs/bootstrap.md#choose-the-owner). To stay on your personal account, confirm; you will use a
classic token for the board later.
```

The note is not part of the preview digest, so an owner-kind read that differs between the preview
and the confirmation never causes exit 4.

## `board_credential` step (check --json)

Shared texts:

- `APP_TEXT`: `Create the board's GitHub App from the link in details, or, if your organization
  already has it, add this repository to its installation. Then set its two secrets in a separate
  terminal: the App ID command below, and the key command with the downloaded key file's path added
  at the end.`
- `REVOKE`: `revoke the token on GitHub (Settings, Developer settings, Personal access tokens),
  then delete the PROJECT_BOARD_TOKEN secret` (revoking first, so the reminder is still on screen
  while the token is revoked)

| Case                     | `state`    | `title`                                                                                                     | `action.text`                                                                                                                                       | `action.command`                                |
| ------------------------ | ---------- | ----------------------------------------------------------------------------------------------------------- | --------------------------------------------------------------------------------------------------------------------------------------------------- | ----------------------------------------------- |
| Organization, none       | `optional` | `Board credential not configured (optional; a GitHub App is recommended)`                                   | `APP_TEXT`                                                                                                                                          | `gh secret set PROJECT_STATUS_APP_ID -R <repo>` |
| Organization, token only | `done`     | `Board credential: PROJECT_BOARD_TOKEN configured; a GitHub App is recommended`                             | `Optional: switch to a GitHub App (short-lived tokens, not tied to your personal account). ` + `APP_TEXT` + ` Then ` + `REVOKE` + `.`              | `gh secret set PROJECT_STATUS_APP_ID -R <repo>` |
| Organization, App        | `done`     | `Board credential: GitHub App configured`                                                                   | `null`                                                                                                                                              | `null`                                          |
| Organization, both       | `done`     | `Board credential: GitHub App configured; PROJECT_BOARD_TOKEN is unused`                                    | `The GitHub App is used. ` + capitalized `REVOKE` + `.`                                                                                             | `gh secret delete PROJECT_BOARD_TOKEN -R <repo>` |
| User, none               | `optional` | `Board credential not configured (optional)`                                                                | `Add a classic token to sync the board; it is skipped until then. A GitHub App cannot reach a board owned by a personal account.`                  | `gh secret set PROJECT_BOARD_TOKEN -R <repo>`   |
| User, token              | `done`     | `Board credential: PROJECT_BOARD_TOKEN configured`                                                          | `null`                                                                                                                                              | `null`                                          |
| User, App or both | `optional` | `Board credential: GitHub App configured, but it cannot reach a board owned by a personal account` | `Board sync fails while the App secrets are set, because they take precedence over a token. Delete both: the command below, then the same for PROJECT_STATUS_APP_ID. Then use a classic token, or move the repository and board to an organization.` | `gh secret delete PROJECT_BOARD_APP_PRIVATE_KEY -R <repo>` |
| Unknown owner            | as today   | as today                                                                                                    | as today; with no secrets set, followed by `On an organization, a GitHub App is the safer choice (see the doc link); the classic token is for a personal account.` | as today                                        |
| One App secret, organization or unknown owner           | as today   | as today                                                                                                    | as today                                                                                                                                            | as today                                        |
| User, one App secret | `optional` | `Board credential: only <name> is set, and a GitHub App cannot reach a board owned by a personal account` | `Delete it; use a classic token for this board.` | `gh secret delete <name> -R <repo>` |

- `not_checked` (secret names unreadable) is unchanged. `doc` is `<doc>` in every case.
- When organization secrets were not checked, the organization and unknown-owner `optional` titles
  keep today's qualifier, for example `Board credential not configured (optional; a GitHub App is
  recommended; organization secrets not checked)`. The personal-account rows never carry it: a
  personal account has no organization secrets.
- `details.secrets` lists every board secret found: the token too when both are set, and a lone App
  secret next to the token.
- On a personal account, "User, one App secret" applies whether or not the token is set (the lone
  App secret is a leftover to delete).
- In the "Organization, none" and "Organization, token only" rows, `details.app_registration_url`
  is `<link>` and `action.key_command` is
  `gh secret set PROJECT_BOARD_APP_PRIVATE_KEY -R <repo> < `. It ends with `< ` on purpose: the user
  adds the key file's path, for example by dragging the file into the terminal. It needs a POSIX
  shell; the docs give GitHub's secrets page as the alternative. It is never escaped, is dropped
  when unsafe like `action.command`, and is listed in `commands.user_only`; a coding agent never
  runs or completes it.

## Plain-text `check`

The credential line comes from the `github --check` lines (`bootstrap_check._credential_step`); it
shows the step title, and the `Recommended:`, `Warning:` or unused-token `Note:` line below when
there is one.

## `bootstrap.py github` credential lines

The existing `Board credential:` line keeps its form; one line is added after it:

- Organization, none or token only: `Recommended: a GitHub App for this organization board: <link> (see <doc>)`
- Organization, both: `Note: PROJECT_BOARD_TOKEN is unused (the GitHub App is used); revoke the token, then delete the secret`
- User, App or both: `Warning: a GitHub App cannot reach a board owned by a personal account, and its secrets take precedence over PROJECT_BOARD_TOKEN, so board sync fails; delete the App secrets (see <doc>)`
- Otherwise: no extra line.

`github --check` exit codes are unchanged: these lines are information, never changes. `start`'s
`github_settings` preview leaves these lines out of the preview and its digest, like the
`Board credential:` line.

## `start` credential note after `Done: github_settings: …`

As today it prints the step's title and doc link, only while the step is not `done`; for the
"Organization, none" row it also prints `App registration link: <link>`, `App ID secret: <action.command>` and
`Key secret: <action.key_command>` followed by ` (add the downloaded key file's path at the end)`.
