# Contract: docs/rule-map.md

```markdown
# Rule map

Each rule of `AGENTS.md` and the toolkit's own skills, and what enforces it (constitution
principle VIII).

| Rule | Where | Kind | Enforcer | Notes |
| --- | --- | --- | --- | --- |
| Branch names follow the issue conventions | AGENTS.md | check | lefthook: pre-push/branch-name.sh; CI: Validate branch and link issue | |
| Ask before every commit and push | AGENTS.md | judgment | | A commit looks the same whoever asked for it |
| Accept blockers only with the person's say-so | .agents/skills/start-work/SKILL.md | partly | scripts/start_work.py | The command checks the exact blocker set; the say-so is judgment |
| YAML and JSON are formatted | AGENTS.md | check | lefthook: pre-commit/prettier; CI: YAML and JSON format | |
```

- **Rule**: the bold lead sentence, as written (the test matches it to the source).
- **Where**: `AGENTS.md`, `.agents/skills/<name>/SKILL.md`, an agent definition, or a doc in
  `docs/` that states a rule.
- **Kind**: `check`, `partly` or `judgment`.
- **Enforcer**: `;`-separated, each one of `scripts/<file>[ <subcommand>]`, `CI: <job name>`,
  `lefthook: <hook>/<command>`, `ruleset: <rule>`. Empty only for `judgment`.
- **Notes**: required for `partly` (what is checked) and `judgment` (why not).

`scripts/test_rule_map.py` fails when a top-level bullet of the toolkit part of `AGENTS.md` (or of a
toolkit skill listed in the map) has no bold lead, a lead has no row, a row names a rule that no
longer exists, an enforcer does not exist, or a `partly` or `judgment` row has no note.
