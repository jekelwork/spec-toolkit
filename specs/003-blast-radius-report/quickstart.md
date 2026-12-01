# Quickstart: validate the Blast radius report

## Prerequisites

- Python 3.11+, `git`, and `gh` authenticated for the repository.
- `[blast_radius]` set in `project-context.toml` ([contract](contracts/project-context.md)).

## Automated checks (no network)

```bash
python3 -m unittest scripts/test_blast_radius.py scripts/test_project_context.py
python3 scripts/project_context.py
python3 scripts/agent_setup.py check
```

Expected: all pass. The tests use `scripts/fake_github.py` fixtures with known overlaps (SC-001,
SC-002) and cover every exit code in [contracts/cli.md](contracts/cli.md).

## Scenarios on this repository or a scratch pilot

1. **Report** — `python3 scripts/blast_radius.py collisions`. Expect overlap lines and the counts
   line; with no open items, "Nothing compared".
2. **Draft** — write a file citing `scripts/README.md:10` and run
   `python3 scripts/blast_radius.py collisions --draft <file> --as 999`. Expect the draft in the
   comparison and any item that cites `scripts/README.md` listed.
3. **Issue block** — on a pilot repository, create a `CHORE:` issue, then run
   `python3 scripts/blast_radius.py issue-block <n> --route docs --files ./README.md --apply` twice.
   Expect exactly one `## Blast radius` block ending with the provenance line (SC-003).
4. **Escalation** — run `issue-block` with a file that matches an irreversible failure's `paths`.
   Expect the failure named in the first bullet and profile `critical-review`.
5. **Rechecks** — run `python3 scripts/blast_radius.py recheck --feature specs/<dir>` and
   `recheck --issue <n>`; expect warnings and exit 0. Run with `gh` logged out (or `GH_TOKEN`
   invalid); expect exit 2 and a "could not run" message, and no "No overlap".
6. **Plan section** — run `speckit-plan` on a pilot feature; the `after_plan` hook adds the
   `## Blast radius` section to `plan.md`, and `git diff` shows no change to Spec Kit-generated files
   (SC-006).
