# Quickstart: validate GitHub App as the preferred board credential

## Automated

```bash
python3 -m unittest discover -s scripts -p 'test_*.py'
python3 scripts/check_roadmap.py
python3 scripts/agent_setup.py check
npx prettier --check .
```

Expected: all pass. The new tests cover research D1 to D5 and every row of
[contracts/credential-output.md](contracts/credential-output.md).

## Live walkthroughs (recorded in the pull request)

Use scratch repositories created from the toolkit, never a real project.

- **W1, organization, App path**: in a scratch organization, create a repository and run
  `start` up to `project_context` with `--create-board`: no owner note. After GitHub settings,
  `check` reports the App recommended and the link. Open the link: the form shows the suggested
  name, Issues: Read-only, organization Projects: Read and write, no webhook, "Only on this
  account", and nothing else. Create the App, generate and download the key, install the App on
  the repository, set both secrets with the commands from `action.command` and `action.key_command` in a separate
  terminal (drag the key file in), delete the key file. `check` reports the App configured; the
  next roadmap sync updates the board through the App.
- **W2, organization, token then App**: set only `PROJECT_BOARD_TOKEN`: `check` is `done` and
  recommends the App; `github` prints the `Recommended:` line. Add the App secrets: `github`
  prints the unused-token note.
- **W3, personal account**: run `start` in a scratch personal repository: the `project_context`
  preview shows the owner note; answer no, nothing is written. Run again and confirm: the board is
  created; `check` offers the classic token command and no App link.
- **W4, move first**: in a scratch personal repository, answer no at the owner note, transfer
  the repository to the scratch organization, run `git remote set-url origin <new URL>` and `start`
  again: no owner note; the board is created under the organization.
- **W5, personal account with the App secrets**: set the App secrets (with and without the token):
  `check` reports `optional` with the warning, and `github` prints the `Warning:` line. Delete only
  the key secret: `check` says to delete the leftover App ID secret, not to add the key.
- **W6, guide**: run the bootstrap-guide skill on W3's setup and W1's setup: the guide asks the
  owner question as one two-option choice that also confirms `project_context` when the user stays, presents the App
  first on the organization, never asks for the key or its path, and tells the user to delete the
  key file after the secrets are confirmed.
