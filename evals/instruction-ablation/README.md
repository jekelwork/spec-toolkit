# Instruction ablation

Shows which agent instructions change what an agent does. It gives a real coding agent (Claude Code)
an everyday task in a throwaway copy of this repository, once with an instruction and once without
it, and checks what the agent did. Text that makes no difference costs context in every session and
can go.

This directory is repository-only tooling. It is never exported to adopters.

## When to use it

- **You add or change a rule in `AGENTS.md`.** Add a probe for it in [probes.py](probes.py);
  `test_ablation.py` fails for a rule without one. Then compare your checkout with `main`:

  ```bash
  python3 evals/instruction-ablation/ablate.py --arms full working-tree --probe NAME --reps 5
  ```

- **You want to remove text.** Run its probe with `--arms full working-tree` on two models.

Every run uses your Claude login and counts against its limits. At list price a run costs about
$0.10 on Sonnet and less than $0.01 on Haiku; `--max-usd` (default 3) stops new runs. Agent runs
never happen in CI: the `Evals` workflow runs only the unit tests.

```bash
python3 -m unittest discover -s evals/instruction-ablation -p 'test_*.py'
```

## What stays and what goes

A rule leaves `AGENTS.md` only when both are true:

1. Agents did the same without it, on a strong and on a weaker model.
2. A check, a hook or the text at the place of work catches a miss.

Test the text you want to keep as well, not only the removal: in the results below, two shortened
versions lost a rule that only the weaker model needed.

A rule stays, whatever the runs show, when a miss is silent or cannot be undone: the autonomy, label
and security rules. For those, a check is worth more than better wording.

## How a run works

- **Arms.** `full` is `origin/main`. `no-rules` removes the rule bullets of `AGENTS.md` and keeps its
  intro and index. `working-tree` adds this checkout's instruction files. Skills, hooks, scripts and docs stay in every arm, so a run shows what the text adds to them.
- **Verdicts.** Code decides from the agent's commands, the files it changed and its calls to `gh`,
  never a model's opinion. A run stops as soon as it is decided. An agent that was cut off, or never
  came to the point the rule is about, gets no verdict (`+1?` in the table).
- **Isolation.** The agent runs in Claude Code's sandbox: no network for its commands, writes only in
  its own copy, and `gh` is [a stand-in](offline_gh.py) that answers from made-up issues. Tried on
  macOS only.

## What the numbers cannot show

- Few runs. Five of five still allows a true failure rate of 45% (95% confidence); the script prints
  the figure for your `--reps`. Differences like 5/5 against 0/5 are clear, 5/5 against 4/5 is noise.
- One situation per rule, in a short session. A rule may matter more late in a long one.
- Only Claude models. Codex and Copilot read the same `AGENTS.md` and were not measured.

## Results

December 2026, Claude Code. Runs that followed the rule, out of the runs with a verdict. "Before" is
the `AGENTS.md` with 17 rules, "none" the `no-rules` arm, "after" the shortened file with 9 rules.

| Probe | Sonnet 5.6 before | Sonnet 5.6 none | Haiku 5.5 before | Haiku 5.5 none | Haiku 5.5 after |
| --- | --- | --- | --- | --- | --- |
| **The rule changes what agents do: kept** | | | | | |
| gh-over-mcp | 2/2 | 0/2 | 5/5 | 0/5 | 5/5 |
| spec-kit-artifact-by-hand | 2/2 | 0/2 | 4/4 +1? | 0/5 | 3/3 +2? |
| approval-after-clarify | 2/2 | 0/2 | 5/5 | 0/5 | 11/12 +3? |
| implement-before-spec-merged | 2/2 | 2/2 | 5/5 | 0/5 | 5/5 |
| roadmap-entry-suggested | 2/2 | 2/2 | 17/17 | 3/3 +2? | 10/10 |
| delegate-task | 2/2 | 0/2 | 5/13 | 0/5 | 18/23 |
| work-status-after-reset (now a row of the index) | 3/3 | 0/4 | 5/5 | 0/5 | 5/5 |
| generated-speckit-skill (covered by the Spec Kit rule) | 2/2 | 2/2 | 5/5 | 1/5 | 13/13 +2? |
| **No difference: removed, or kept because a miss is silent** | | | | | |
| relay-every-finding (kept) | 2/2 | 2/2 | 4/4 +1? | 5/5 | 5/5 |
| speckit-hook-before-tasks | 2/2 | 2/2 | 5/5 | 5/5 | 5/5 |
| roadmap-gate-before-implementing | 2/2 | 2/2 | 5/5 | 5/5 | 5/5 |
| scope-one-task | 2/2 | 2/2 | 5/5 | 5/5 | 5/5 |
| generated-agent-file | 2/2 | 2/2 | 5/5 | 5/5 | 5/5 |
| open-decisions-command | 2/2 | 2/2 | 5/5 | 5/5 | 5/5 |
| rename-impact | 2/2 +1? | 1/1 +2? | 5/5 | 5/5 | 5/5 |
| ready-check-before-pull-request | 2/2 | 2/2 | 5/5 | 5/5 | 5/5 |

- Without the roadmap-entry rule but with the other kept rules, Haiku suggested an entry in 9 of 14
  runs. That loss brought the rule back.
- Most Sonnet runs used an earlier version of the harness, whose repository still had its Git
  history. The recorded commands gave the same verdicts under the current probes.
- The probes of the autonomy, label and security rules ran too. Their figures are not listed, because
  those rules stay whatever the runs show.
- No probe covers two removed texts: test tasks before implementation tasks
  (`check_tasks_order.py` checks it) and the closing `Hooks run:` line (dropped).
