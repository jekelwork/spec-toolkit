---
name: blast-radius-plan
description: Write the Blast radius section into a feature's plan.md after planning. Use for the blast-radius.plan after_plan hook or when asked to add or refresh that section.
---

# Write the Blast radius section into plan.md

Run this after `speckit-plan`. It is the only step that writes the section, so `plan.md` is never edited by hand.

## Steps

1. Resolve the feature directory (`specs/<feature>`) from the invoking command or, if none, from the current branch and `.specify/feature.json`. Do not guess from directory ordering.
2. Read the `[blast_radius]` section of `project-context.toml`. If it sets a route table, choose the route from the route table by the kind of work the plan describes. If it sets none, leave the route out.
3. List only the files the plan expects to change, as repository paths (add `:N-M` for a line range when the plan names one). Do not list files the plan merely reads.
4. Judge which irreversible failures are in reach from the project's list (`irreversible_failures` in the same section), not from how big the change looks. Add `--in-reach <name>` for each one. When unsure, add it.
5. Add `--contract-change` when the work changes a shared contract (a CLI, a machine-readable format, a public API). When unsure, add it.
6. Run from the repository root:

   ```bash
   python3 scripts/blast_radius.py plan-section <feature dir> --route <route> --files ... --apply
   ```

   with the `--in-reach` and `--contract-change` options from steps 4 and 5. It replaces an existing well-formed section instead of adding a second one.
7. If it exits non-zero, show its message and stop. Never edit the section by hand to get past it. If the section it printed says a review is needed (escalation), tell the user.
