# Data model: Project interview in bootstrap

## Project brief (`project-brief.md`, repository root)

```markdown
# <project name from project-context.toml>

<One sentence: what is built, for whom, and why.>

## Problem and users

## First usable version

## Out of scope for now

## How we know it works

## Starting choices

- Language and framework: …
- Where it runs: …
- Testing: …

## Assumptions

- <Item>: <the proposal> (proposed by the agent).

## Open questions

- <The question, in plain words.>
```

Rules:

- Headings exactly as above, in this order. The Assumptions and Open questions sections are always
  present; each holds `- None.` when empty.
- A section whose answer the adopter gave or picked holds that answer, in their words.
- Marking is per answer. An answer the agent filled ("propose something for me" picked in a
  question or its follow-up, or written by the agent because the answer was still too vague after
  the follow-up) stays in its place, and Assumptions gets a line naming the item (a section, or one
  Starting choices line) and the proposal. An answer given or picked in the follow-up is not marked.
- The summary sentence only restates the answers: it is never marked and adds no other fact.
- A "not sure yet" answer's place (a section or one Starting choices line) holds `Not decided yet.`,
  and Open questions holds the question.
- The title is the project name from `project-context.toml`, or the repository directory's name
  when that file does not exist.
- No secrets, no names of other projects; the summary sentence replaces the old project description.
- Written from an existing document (research D15): the same headings and rules; an answer taken
  from the document counts as `own`; text that fits no section is left out, and the shown brief
  (not the written file) says so in one line between the purpose line and the brief.

## Interview answer (in the conversation only, never stored separately)

| Field | Values |
| --- | --- |
| question | 1–7, fixed order (see [contracts/project-brief-skill.md](contracts/project-brief-skill.md)) |
| source | `own` (typed, or taken from the adopter's document), `picked` (a suggestion), `proposed` (agent), `open` ("not sure yet") |
| text | the answer as it goes into the brief |

`proposed` → Assumptions; `open` → Open questions; `own` and `picked` are not marked. A follow-up
answer has its own source; it replaces the vague answer.

## Step `project_brief` (in `check --json`)

| Field | Value |
| --- | --- |
| id | `project_brief` |
| blocking / actor | `true` / `user` |
| needs_decision / needs_confirmation / bypasses_review | `true` / `false` / `false` |
| state | `done` (bootstrap merged, `project-brief.md` exists, or constitution exists) or `todo` |
| title | todo: "Project brief is missing (project-brief.md)"; done: "Project brief exists", or "Project brief not needed: the constitution exists", or, once merged, "Project brief exists or is not needed (bootstrap is merged)" |
| action (todo) | text "Run the project-brief skill in your coding agent to answer the project questions.", doc `docs/bootstrap.md#project-brief`, command `null` |
| skill_call | `{"slash": "/project-brief Ask me the project questions and write project-brief.md.", "dollar": "$project-brief …"}`; `null` while `project-context.toml` is invalid, like the other calls |

## File sets (`scripts/bootstrap_steps.py`)

| Name | Members | Used for |
| --- | --- | --- |
| `MERGE_MARKERS` | `project-context.toml`, `.specify/memory/constitution.md`, `ROADMAP.md` | deciding whether the bootstrap merged (unchanged meaning) |
| `BOOTSTRAP_FILES` | `MERGE_MARKERS` + `project-brief.md` | what the `pull_request` step commits and the working-tree checks treat as bootstrap files |

## `project-context.toml`

- `[project] name` required; `[project] description` accepted and ignored (not validated, dropped
  from `parse_context`'s result, not written by `init`). All other keys unchanged.
