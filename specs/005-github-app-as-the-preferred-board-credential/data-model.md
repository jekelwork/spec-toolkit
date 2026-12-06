# Data model: GitHub App as the preferred board credential

Nothing is stored. These are the values the engine derives per run.

## Owner kind

- **Source**: `gh api users/<owner> --jq .type`, or the board query's owner `__typename` in
  `github`; read at most once per run (`start` keeps it in `env.session`).
- **Values**: `Organization`, `User`, or unknown (the call failed or returned another value).
- **Used by**: the `project_context` preview note (D3), the `board_credential` step and the
  `github` credential lines (D4). Unknown never blocks and never sets `recommended`; with no
  secrets set, the action text only adds a hint that an organization should use the App.

## Board credential (existing, extended)

- **Kind**: `app` (both App secrets), `token` (`PROJECT_BOARD_TOKEN`), `none`; an incomplete App
  (one App secret) as today. Read from secret names only (`classify_credential`, unchanged).
- **Recommendation**: `app` when the owner is an organization; `token` when it is a personal
  account; none when unknown (only the hint above). See research D4 for the table of states and texts.

## App registration link

- **Fields**: base `https://github.com/organizations/<org>/settings/apps/new`; query `name`
  (research D2), `url` (`https://github.com/<owner>/<repo>`), `public=false`,
  `webhook_active=false`, `issues=read`, `organization_projects=write`.
- **Rules**: built only for an organization owner; every value URL-encoded; never carries a secret.

## `board_credential` details (check --json, format version 2)

| Key                    | Type             | Present when                                         |
| ---------------------- | ---------------- | ---------------------------------------------------- |
| `secrets`              | list of names    | always (existing)                                    |
| `owner_type`           | string           | the owner kind was read                              |
| `recommended`          | `app` or `token` | the owner kind was read                              |
| `app_registration_url` | string           | `recommended` is `app` and the App is not configured |

The key command is `action.key_command` (a command, not a detail: never escaped, dropped when
unsafe, listed in `commands.user_only`), present with `app_registration_url`.
