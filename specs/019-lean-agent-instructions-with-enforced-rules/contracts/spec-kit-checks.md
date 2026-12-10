# Contract: Spec Kit checks

## clarify_record.py (after_clarify hook)

```bash
python3 scripts/clarify_record.py specs/<feature> [--spike] --apply
```

Adds, when `spec.md` has no `## Clarifications` section, right after the header block:

```markdown
## Clarifications

- None (no questions, YYYY-MM-DD)
```

or, with `--spike`, `- Skipped (spike, per user, YYYY-MM-DD)`.

Leaves an existing section unchanged. Without `--apply` prints what it would do. Registered in
`.specify/extensions.yml` as `after_clarify`, command `clarify-record.ensure`, `optional: false`,
backed by the `clarify-record` skill.

## check_spec_pr_phases.py clarify-recorded (Spec PR phases workflow)

Reads `<status>\t<path>` lines on stdin. Fails when a pull request adds `specs/<feature>/plan.md`
and that feature's `spec.md` (at the pull request head) has no `## Clarifications` section. The
message names `clarify_record.py`.

## check_tasks_order.py (Toolkit workflow)

```bash
python3 scripts/check_tasks_order.py specs/<feature>/tasks.md ...
```

Runs in the "Spec and plan merge before tasks" job, on the `tasks.md` files the pull request
changes.

Fails (exit 1) when, in a user-story Phase, the first certain implementation task comes before the
first certain test task, printing both task IDs; warns (exit 0) for tasks it cannot classify.

## agent_setup.py check additions

- Every toolkit-mandatory hook (`roadmap-entry.check`, `speckit.clarify`, `clarify-record.ensure`,
  `blast-radius.plan`, `plan-merged.check`, `speckit.analyze`, `roadmap-dependency.check`,
  `code-review-and-quality`) is present, enabled and `optional: false`.
- No skill or Spec Kit extension with `taskstoissues` in its name is installed
  (`.agents/skills/`, `.specify/extensions/`, the `installed:` list).
- Both read `.specify/extensions.yml` with `scripts/spec_kit_hooks.py`, the one reader.
