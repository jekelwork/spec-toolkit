# Contract: bootstrap and overview commands

## `bootstrap.py init`

| Flags                              | Board  | Written                                                    |
| ---------------------------------- | ------ | ---------------------------------------------------------- |
| none of the board flags            | off    | no `[github_project]` section; `--owner` not needed        |
| `--create-board`                   | on     | `[github_project]` with the owner and the new board number |
| `--project-number N`               | on     | `[github_project]` with the owner and `N`                  |

On an existing valid `project-context.toml` without `[github_project]`, `--create-board` or
`--project-number N` adds only that section and prints `Added the board to project-context.toml.`;
every other change to an existing file still needs `--force`.

## `bootstrap.py start`, step `project_context`

When neither board flag is given (interactive):

```text
Use a Projects board? [y/N]:
```

Enter, `n` or `no` → no board, and no owner or board number prompt. `y` or `yes` → the existing
`GitHub owner: ` (when not known from `origin`) and
`GitHub Project number (empty to create one): ` prompts. Anything else asks again. The preview
line is `  project board = none` for no board. With `--confirm` and no board flag, the board is
off.

## `bootstrap.py github`

With the board off: checks or applies labels (now including the five status labels), the ruleset
and fork approval, and prints `Board: off` in place of the board URL. `--no-board` keeps its
meaning for `--check`.

## `roadmap_status.py`

Table column `Status label` replaces `Board Status`; JSON key `status_label` replaces
`board_status`; `--skip-project` is removed; no Project call is made.
