# Quickstart: validate the project interview

## Automated checks (each Phase)

```bash
python3 -m unittest discover -s scripts -p 'test_*.py'
python3 -m unittest discover -s evals/bootstrap-guide -p 'test_*.py'
python3 evals/bootstrap-guide/run.py --check
python3 scripts/check_roadmap.py
python3 scripts/agent_setup.py check
```

## QS-1: the step and the stop (Phase 1)

1. In a scratch clone with `gh` logged in, the bootstrap branch checked out, a valid
   `project-context.toml` and no constitution, run
   `python3 scripts/bootstrap.py check --json --report-exit`: `format_version` is 2 and `next_step`
   is `project_brief` with the `/project-brief …` call.
2. Run `python3 scripts/bootstrap.py start --no-input --report-exit`: it stops at `project_brief`
   with the text in [contracts/cli-changes.md](contracts/cli-changes.md), `exit 1`.
3. Create `project-brief.md`; `check --json` moves on to `constitution`, whose call names the brief.

## QS-2: the interview (Phase 1)

In a coding agent on the scratch clone, send the `project_brief` call. Answer: "todo app",
then pick a suggestion, "propose something for me", "not sure yet", and your own words for the rest.
Expected: one follow-up after "todo app"; the purpose line and the whole brief shown before the
yes; after yes, `project-brief.md` with the proposals named under Assumptions and the "not sure yet"
question under Open questions.

## QS-3: constitution and roadmap from the brief (Phase 1)

Send the constitution and roadmap calls unchanged. The constitution's Technology baseline, Dev
environment and Quality gate match the brief's Starting choices; the roadmap's entry matches the
first usable version.

## QS-4: older repositories (Phase 1–2)

- With the constitution present and no brief, `check --json` reports `project_brief` as done.
- With a merged bootstrap whose default branch has no brief, the bootstrap still counts as merged.
- `python3 scripts/project_context.py` accepts a file with and without `project.description`.

## QS-5: the description is gone (Phase 2)

`python3 scripts/bootstrap.py init --description x …` and `start --description x` stop with exit 2
and the one line in [contracts/cli-changes.md](contracts/cli-changes.md); `start` in a terminal never
asks for a description.
