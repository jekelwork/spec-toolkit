# Contract: CLI changes

## `bootstrap.py init` and `bootstrap.py start`

- No `--description` in help, prompts, previews, `needs:` lines or "To give them, run:" commands.
- Passing `--description` (with or without a value) stops before anything is read or written:
  exit 2, stderr line
  `--description is no longer used: the project questions (the project-brief skill) replace it.`
- `init` writes `project-context.toml` without `description`.
- `start` in a terminal no longer asks "Project description:"; the `project_context` preview has no
  `description =` line.

## `bootstrap.py start` at the new step

```text
Stopped at project_brief: Project brief is missing (project-brief.md)
  Run the project-brief skill in your coding agent to answer the project questions.
  See docs/bootstrap.md#project-brief
```

Exit 1 (`EXIT_STOPPED`), the same in a terminal and with `--no-input`.

## `bootstrap.py start` at `pull_request`

- `project-brief.md` is committed with the other bootstrap files when it is new or changed, and is
  listed in the preview's "Will commit" line. Absent, it is not mentioned.

## `project_context.py`

- `project.description` present: valid, ignored (no length or character checks).
- `project.description` absent: valid.
