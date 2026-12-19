# Quickstart: Discoverable code checks and refactor

Validation scenarios that show the feature works. Run them from the repository root.

## Phase 1 — the check

1. **Clean run on `main`.** `python3 scripts/check_discoverable_code.py` prints
   `Discoverable code: ok (<k> known in the baseline)` and exits 0; it compares with
   `origin/main` by default.
2. **Each rule fails on a new problem.** On a scratch branch, add one of each and run the check;
   each prints its label line ([CLI contract](contracts/check-discoverable-code-cli.md)) and the
   run exits 1:
   - a file `scripts/utils.py`;
   - a copy of a three-statement function from one module into another;
   - `raise ValueError(f"{name}: broken")` and `sys.exit(str(error))` in any checked module, while
     `sys.exit(main())` passes;
   - a one-word function in one module, imported by another;
   - 801 lines in a new module.
3. **Stale entries.** Fix one baseline entry's cause and run the check: it reports a stale entry
   and exits 1. Run `--prune-baseline`, then the check: it exits 0, and the baseline diff removes
   exactly that line. Shorten a listed module to 800 lines and see the same for its size entry.
4. **No adding.** Run `--init-baseline` with the baseline present: it exits 2 with
   `Baseline already exists`. Add a line to the baseline by hand and run the check with
   no options: it reports `Baseline entry added` and exits 1. Rename a listed module and add a new
   entry for its new path: that fails too.
5. **Renames pass.** On a scratch branch, `git mv` a listed module to a new name, commit, and run
   `--prune-baseline`. The entry's path changes, and the check exits 0.
6. **Not exported.** `python3 scripts/export_toolkit.py --check` passes, and
   `python3 -m unittest scripts.test_fresh_export` passes with the three files in its list of
   excluded files.
7. **CI.** On the pull request, the `Discoverable code` job in the `Toolkit source` workflow runs
   and passes; it fails on the scratch branch from step 2.

## Phases 2 to 4 — the refactor

After each Phase:

- `python3 -m unittest discover -s scripts -p 'test_*.py'` passes, with no test skipped or
  removed.
- `python3 scripts/check_discoverable_code.py` exits 0, and the baseline
  diff only removes lines or follows renames.
- For each moved or renamed name, `grep -rn "def <name>\|class <name>" scripts --include='*.py'`
  outside `test_*.py` finds one definition.
- `python3 scripts/pr_ready.py` passes.

Phase 2 also: `python3 scripts/agent_setup.py sync` leaves today's generated agent files
byte-for-byte unchanged.

Phase 3 also: `grep -rn "sync-project-status\|sync-roadmap-issues\|sync-task-issues"` finds no
active reference (docs, skills, workflows, `project-context.toml`, `importlib` loaders), only
historical records, and the constitution amendment that rewords principle III's reference has
merged first.

Phase 4 also: every module the split produces, and what is left of each original, is 800 lines or
shorter.
