# Contract: AGENTS.md layout

```markdown
# Agent Instructions

## Project rules

<!-- Your project's own rules. The toolkit's tests, checks and updates never read or change this
section. -->

## Toolkit rules

<one paragraph: the constitution wins; what this file holds; the rule map>

- **<lead sentence>** <one or two sentences, a pointer to the check, skill or doc>
- ...

## Where to find what

| Question | Where to look |
| --- | --- |
| ... | ... |
```

- Everything between the title and `## Toolkit rules` is the adopter's "Project rules", whatever
  headings they use inside it. The toolkit never reads or changes it.
- The toolkit part runs from `## Toolkit rules` to the end of the file. Its rules, up to the
  `## Where to find what` heading, are at most 800 words (whitespace-separated, HTML comments
  excluded), checked by `scripts/test_agents_md_budget.py`; the table is not counted.
- Every top-level bullet of the toolkit part starts with a bold lead sentence, and every lead has a
  row in `docs/rule-map.md`.
- Moment-specific procedures are named by skill and path, for example "Before creating a branch,
  follow the `start-work` skill (`.agents/skills/start-work/SKILL.md`)".
- The "Where to find what" table keeps 6 to 16 rows (`scripts/test_agents_index.py`).
- This repository keeps its own "Project rules" section empty apart from the comment, so the
  exported template carries an empty one (checked by a fresh-export test).
