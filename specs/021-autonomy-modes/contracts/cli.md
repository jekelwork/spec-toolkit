# Contract: `scripts/autonomy.py`

Standard library only. Every command prints plain text for people; `--json` prints the
[Answer](../data-model.md#answer) object instead. Exit codes: 0 allowed (or success), 1 ask (or a
refused input), 2 could not decide; callers treat 2 as ask.

## `status`

```text
$ python3 scripts/autonomy.py status
Active mode: auto
  Your mode: auto (git config, local: .git/config)
  Repository ceiling: yolo (project-context.toml on origin/main)
```

The ceiling is the default branch as last fetched. Lowering reasons are printed under the line
they affect, for example
`Your mode yolo comes from global config; a global or system yolo counts as auto.`

## `check <action>`

`<action>` is one of `issue`, `branch`, `commit`, `push`, `pull-request`, `review-fix`, `merge`.

```text
$ python3 scripts/autonomy.py check commit
allowed: commit (mode auto)
$ python3 scripts/autonomy.py check merge
ask: merge (mode auto: only yolo merges, and only when can-merge passes)
```

`check merge` in `yolo` points to `can-merge`; it never answers allowed on its own.

## The hook: the generated loader, not a subcommand (Phase 2)

The hook command that `agent_setup.py sync` generates for `claude`, `codex` or `copilot` loads the
script and the hook modules from the default branch
([research.md R2](../research.md#r2-running-the-default-branchs-copy-of-the-script)) and calls
`autonomy_hooks.hook`; `autonomy.py` has no `hook` subcommand, because it imports no sibling
module. It reads the agent's hook input on standard input and writes the agent's decision on
standard output, as in [hook-protocol.md](hook-protocol.md). Never raises: any error prints that agent's deny with
the error as the reason and uses that agent's deny exit code ([hook-protocol.md](hook-protocol.md#failure)).

## `record-review <pr>` (Phase 3)

Reads `code-reviewer`'s report on standard input, takes its `Review counts:` line, checks that
`head` is the pull request's current head, and posts the proof comment
([review-proof.md](review-proof.md)). Exit 1 with a message when the line is missing or malformed
or the head differs. When the line's `security` count is above 0 it posts nothing and exits 1,
telling only the caller.

## `can-merge <pr>` (Phase 3)

```text
$ python3 scripts/autonomy.py can-merge 412
ask: merge #412 at 3f2c…e91 (mode yolo, level normal, max_level low)
  fail  2 level: normal is above max_level low
  pass  1 mode, 3 review, 4 door, 5 auditor, 6 open decisions, 7 control files, 8 origin
```

Fetches the default branch, then reads its settings and runs its rules from `scripts/` extracted
at the fetched default-branch tip, resolved and read as the ceiling is
([research.md R2](../research.md#r2-running-the-default-branchs-copy-of-the-script)).
Run by hand it prints the verdict and `The merge hook checks again; agents without enforced hooks
never merge.`, never a runnable merge command. Inside the merge hook the same verdict decides the
pinned merge ([hook-protocol.md](hook-protocol.md)).

## `audit` (Phase 3)

Run by each agent's after-tool hook: posts the audit comment ([review-proof.md](review-proof.md))
from the record the merge hook wrote in `<git common dir>/autonomy/`, only after confirming the pull
request is merged with the recorded head, then deletes the record. A record left behind is swept
by the next after-tool hook or by `status`.
