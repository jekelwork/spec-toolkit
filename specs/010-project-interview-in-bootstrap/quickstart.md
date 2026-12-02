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

## QS-3: constitution and roadmap from the brief (Phase 1; Dev environment from Phase 4)

Send the constitution and roadmap calls unchanged. The constitution's Technology baseline and
Quality gate match the brief's Starting choices; its Dev environment matches "Where it runs" or is
listed as its assumption; the roadmap's entry matches the first usable version.

## QS-4: older repositories (Phase 1–2)

- With the constitution present and no brief, `check --json` reports `project_brief` as done.
- With a merged bootstrap whose default branch has no brief, the bootstrap still counts as merged.
- `python3 scripts/project_context.py` accepts a file with and without `project.description`.

## QS-5: the description is gone (Phase 2)

`python3 scripts/bootstrap.py init --description x …` and `start --description x` stop with exit 2
and the one line in [contracts/cli-changes.md](contracts/cli-changes.md); `start` in a terminal never
asks for a description.

## QS-6: start from an existing document (Phase 4)

1. Put a short brief in another format at `docs/idea.md` (problem, first version and language, but
   not testing). Send the `project_brief` call and answer **yes, here is the path** with that path.
   Expected: the skill asks only the questions the document does not answer (here at least testing);
   the shown brief uses the standard headings; answers from the document are not under Assumptions;
   `docs/idea.md` is unchanged and not staged. Text that fit no section is reported in one line
   between the purpose line and the brief.
2. Start again and give a path that does not exist: one line says so and asks once more; a second
   wrong path leads to question 1.
3. Paste text that contains a fake token (`ghp_` and 36 letters): the skill stops, does not repeat
   it and writes nothing; after you confirm the token is revoked, it asks for a cleaned document or
   goes on with question 1. A document with a 40-character commit hash does not stop it.
4. After a "todo app" answer, the follow-up offers two suggestions plus **propose something for
   me** and **not sure yet**; picking "not sure yet" puts the question under Open questions.
5. Send the constitution call unchanged with a brief whose "Where it runs" names no try-out place:
   the constitution's Dev environment is listed as its assumption.

6. Stop mid-way and ask again: it starts with the document question. Ask to change the written
   brief: it skips the document question.
