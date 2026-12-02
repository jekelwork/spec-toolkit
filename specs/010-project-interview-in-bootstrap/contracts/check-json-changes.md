# Contract: `check --json` changes

- `format_version`: `1` → `2` (a step is added). Callers that know only 1 stop and ask for updated
  toolkit files, as documented.
- `steps`: twelve steps; `project_brief` follows `project_context` and precedes `constitution`. Its
  fields are in [data-model.md](../data-model.md#step-project_brief-in-check---json).
- `steps[].skill_call`:
  - `project_brief`: `/project-brief Ask me the project questions and write project-brief.md.`
  - `constitution`: `/speckit-constitution Required approvals: N. Cover each of these principles or
    sections by name: <sections>. Read the project name from `project-context.toml` and the project
    brief from `project-brief.md`: take the Technology baseline and Quality gate from its Starting
    choices; where it runs for users goes into the Technology baseline. Take the Dev environment,
    where changes are tried out before release, from "Where it runs" when it names such a place;
    otherwise propose one. In your summary, list anything you add that is not in the brief as your
    assumption. Draft a first version.` (research D20; replaces the Phase 1 text)
  - `roadmap`: `/roadmap-write Read the project name from `project-context.toml`. Draft a first
    version with one entry from the constitution and `project-brief.md` when it exists.`
  - `dollar` forms are the same with `$`.
- `next_step` is `project_brief` after `project_context` while neither the brief nor the
  constitution exists.
- `project_context` `needs` no longer lists `--description`.
- The merge check (`bootstrap_merged`) reads the same three files as before; the brief is not
  required on the default branch.
- Plain `bootstrap.py check` gains a "Project brief" line with the same meaning.
