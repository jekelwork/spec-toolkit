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
- Where it runs: … (where changes are tried before release: …)
- Testing: …

## Assumptions

- <Section>: proposed by the agent.

## Open questions

- <The question, in plain words.>
```

Rules:

- Headings exactly as above, in this order. The Assumptions and Open questions sections are always
  present; each holds `- None.` when empty.
- A section whose answer the adopter gave or picked holds that answer, in their words.
- A section the agent filled ("propose something for me", or after a vague answer and its one
  follow-up) holds the proposal, and Assumptions names that section.
- A "not sure yet" section holds `Not decided yet.`, and Open questions holds the question.
- No secrets, no names of other projects; the summary sentence replaces the old project description.

## Interview answer (in the conversation only, never stored separately)

| Field | Values |
| --- | --- |
| question | 1–7, fixed order (see [contracts/project-brief-skill.md](contracts/project-brief-skill.md)) |
| source | `own` (typed), `picked` (a suggestion), `proposed` (agent), `open` ("not sure yet") |
| text | the answer as it goes into the brief |

`proposed` → Assumptions; `open` → Open questions; `own` and `picked` are not marked.

## Step `project_brief` (in `check --json`)

| Field | Value |
| --- | --- |
| id | `project_brief` |
| blocking / actor | `true` / `user` |
| needs_decision / needs_confirmation / bypasses_review | `true` / `false` / `false` |
| state | `done` (bootstrap merged, `project-brief.md` exists, or constitution exists) or `todo` |
| action (todo) | text "Run the project-brief skill in your coding agent to answer the project questions.", doc `docs/bootstrap.md#project-brief`, command `null` |
| skill_call | `{"slash": "/project-brief Ask me the project questions and write project-brief.md.", "dollar": "$project-brief …"}`; `null` while `project-context.toml` is invalid, like the other calls |

## File sets (`scripts/bootstrap_steps.py`)

| Name | Members | Used for |
| --- | --- | --- |
| `MERGE_MARKERS` | `project-context.toml`, `.specify/memory/constitution.md`, `ROADMAP.md` | deciding whether the bootstrap merged (unchanged meaning) |
| `BOOTSTRAP_FILES` | `MERGE_MARKERS` + `project-brief.md` | what the `pull_request` step commits and the working-tree checks treat as bootstrap files |

## `project-context.toml`

- `[project] name` required; `[project] description` accepted and ignored (not validated, not
  written by `init`). All other keys unchanged.
