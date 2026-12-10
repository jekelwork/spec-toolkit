# Contract: start_work.py

```bash
python3 scripts/start_work.py ISSUE [--here] [--acknowledge ID[,ID...]]
```

- `ISSUE`: an open issue of this repository: a Phase issue (`Story` label), a spec-and-plan
  planning issue (`Planning` label and the roadmap sync's marker), or a typed issue (`CHORE:`,
  `CI:`, `DOCS:`, `FIX:`, `REFACTOR:`, `SPEC:`, `TEST:`).
- Default: run from the checkout that has `main` checked out; creates the branch, then a sibling
  worktree `../<repository>-<ISSUE>` on it, runs `npm ci` there when `package.json` exists, and
  prints the worktree path. `--here`: checks the branch out in the current checkout instead.
- `--acknowledge`: the exact current blocker IDs of a Phase issue's roadmap entry, passed only
  after the person agreed (judgment, in the `start-work` skill).

Refusals (exit 1, nothing changed), each message naming the rule and the fix:

| Condition | Message names |
| --- | --- |
| Default mode run outside the checkout that has `main` | where to run it, or `--here` |
| Uncommitted changes in the checkout | commit or stash first |
| Issue closed, missing, or not one of the three kinds | the expected kinds |
| Issue opened by someone outside the project | file a project-owned issue that links to it |
| Typed issue without a Blast radius block | the `blast_radius.py issue-block` command |
| Block lists a failure in reach or a contract change, and no `## Plan` section or no critical-review comment | which one is missing |
| Phase issue with blockers, and `--acknowledge` missing or not the exact current set | the current blockers and the exact option |
| Spec-and-plan issue whose roadmap entry check fails | the entry check's message |
| Branch or worktree folder already exists | how to continue on it |

**Critical-review comment**: a comment whose first line is `**Critical review:** approve` or
`**Critical review:** request changes`, written by an `OWNER`, `MEMBER` or `COLLABORATOR`. The
latest such comment decides; only `approve` passes.

**Classification order**: spec-and-plan planning issue (label and marker) first, then Phase issue,
then typed issue, so a `SPEC:` planning issue is never treated as a typed issue.

Order: checks (after `git fetch origin`; the roadmap is read from `origin/main`), then fast-forward
`main`, `gh issue develop ISSUE --base main --name <branch>`, worktree or checkout,
`blast_radius.py recheck --issue ISSUE` (overlaps printed as warnings; its own failure reported and
ignored), assign the current user. Exit 2 when Git or GitHub fails after the checks; the message
lists what was already done.
