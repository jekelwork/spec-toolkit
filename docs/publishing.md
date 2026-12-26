# Publishing the toolkit to the template

Maintainer notes for this repository only. This page is not part of the export, and no published
file links to it.

The toolkit is published to the public template repository, `jekelwork/spec-toolkit-template`, by
exporting the toolkit files from a reviewed commit on `main` and opening a pull request there (see
the constitution's "Publishing to the Template" section).

## Export

1. Update `main`, and make sure the commit you publish has been reviewed and merged:
   `git fetch origin && git checkout main && git pull --ff-only origin main`.
2. Check that the manifest classifies every file tracked at the ref:
   `python3 scripts/export_toolkit.py --check`. A new file that matches neither `include` nor
   `exclude` in `scripts/toolkit-export.toml` fails here, so add it to the right list first.
   `--check` does not see untracked or uncommitted files.
3. Export the commit into an empty directory outside the repository:
   `python3 scripts/export_toolkit.py --ref HEAD --output ../toolkit-export`
   (`--list` prints the paths, `--tarball FILE.tar.gz` writes an archive instead).
4. In a clone of the template repository, create a branch, replace its files with the export
   (delete files the export no longer has), and review the diff. Then open a pull request in the
   template repository, filling its pull request template (the PR conventions check fails until
   the `Door:` line says one-way or two-way). Do not push to its `main`.

The export reads git objects at the ref, never the working tree, so uncommitted changes are not
exported (the script warns about them).

## What is excluded, and why

`scripts/toolkit-export.toml` is the single list. In short:

- `project-context.toml`, `ROADMAP.md`, `.specify/memory/**` (the constitution) and `specs/**`
  are this repository's own governance and plan. The template must stay uninitialized: each adopting
  project creates its own through `docs/bootstrap.md`.
- The export tooling (`export_toolkit.py`, the manifest and their tests), the `Toolkit source`
  workflow and this page exist only here.
- The discoverable-code check (`scripts/check_discoverable_code.py`, its tests and
  `scripts/discoverable_code_baseline.txt`) is this repository's working style, not a toolkit
  rule; see [Discoverable code check](#discoverable-code-check).
- `evals/` and `.github/workflows/evals.yml` are never exported: the evaluations test this
  repository's working tree and are not part of the template. How to run them and read their
  results: [the bootstrap-guide evaluation](../evals/bootstrap-guide/README.md) and
  [the instruction ablation](../evals/instruction-ablation/README.md), which measures which agent
  instructions change what an agent does. A new rule in `AGENTS.md` needs a probe there.
- Langfuse agent tracing (`scripts/langfuse_tracing.py`, `scripts/langfuse_tracing_lib/`,
  `.claude/settings.json`, `.github/hooks/langfuse.json`, `.langfuse.example.env`), copied from
  `knowit/langfuse-tracing`, is for this repository only. Its ignore rules (`/.langfuse.env`,
  `/.langfuse.env.*.tmp`, `/.langfuse/`) go in each clone's `.git/info/exclude`, not in the
  exported `.gitignore`; then run `python3 scripts/langfuse_tracing.py setup`. Without keys the
  hooks do nothing. `.claude/settings.json` holds the tracing hook and the generated autonomy hook
  and is committed here rather than kept personal (see [Coding agents](coding-agents.md)). The
  committed tracing hooks run the checked-out branch's scripts on every agent turn: do not run a
  coding agent in a checkout of an untrusted branch.
- The autonomy hooks are published: `.codex/hooks.json` and `.github/hooks/autonomy.json` as they
  are, and a `.claude/settings.json` cut down from the exported ref's own file to its autonomy
  hooks.

Everything else is exported. The `Toolkit source` workflow's `Toolkit export` job runs
`export_toolkit.py --check` and `scripts/test_fresh_export.py`. The `Repository tools` job runs the
export tests (`scripts/test_export_toolkit.py`) and the fresh-export tests too, except the slow one
that runs the export's own unit tests: that one is skipped when `GITHUB_JOB` is `repository-tools`,
so it runs only in `Toolkit export` (and in local runs). The fresh-export tests export the
repository and check that the export is uninitialized (`python3 scripts/project_context.py
--bootstrap-state` prints `uninitialized`), has none of the excluded files, has the files adopters
need (with `.claude/skills` as a symlink), passes its own unit tests and passes
`scripts/agent_setup.py check`.

The `Toolkit export` and `Evaluation unit tests` jobs are required status checks in the `main`
ruleset of this repository. The `Evaluation unit tests` job (workflow `Evals`, file
`.github/workflows/evals.yml`) runs the bootstrap-guide evaluation's unit tests, with read-only
permissions, no secrets and no coding agent. It is skipped, which counts as passed, only when a
pull request changes nothing but `specs/`, `ROADMAP.md` or the docs other than `docs/bootstrap.md`;
any other change, including a new path, runs it, and so does a failed change check. It can
therefore stay a required check. The maintainer added them; the template has neither workflow.

## Discoverable code check

The `Discoverable code` job of the `Toolkit source` workflow checks the Python scripts in
`scripts/` (not tests, `evals/` or `scripts/langfuse_tracing_lib/`) for code that is hard to find
by plain-text search: bare-role file names such as `utils.py`, function bodies copied across
modules, error messages that do not start with literal text, one-word or undocumented names that
another module imports, and modules over 800 lines. Run it locally with:

```bash
python3 scripts/check_discoverable_code.py
```

It compares with `origin/main` (`--base-ref <ref>` names another base, as CI does with the pull
request's base) and prints the same lines as CI; run `git fetch origin main` first, so the base is
current.

Problems that were already there are listed in `scripts/discoverable_code_baseline.txt`, which
only shrinks:

- Fix a listed problem, then run `python3 scripts/check_discoverable_code.py --prune-baseline` to
  drop its entry and follow files Git reports as renamed. The check fails while a fixed entry is
  still listed.
- A pull request cannot add an entry: the check compares the baseline with the base branch's copy.
  A pull request that rewords a listed message, renames a listed name or moves it to another file
  fixes that problem instead.
- `--init-baseline` writes the first baseline and refuses when the file exists.

`Discoverable code` is meant to be a required status check of this repository's `main` ruleset;
the maintainer adds it by hand once the check is on `main`. A bootstrap rerun keeps it.

## Fixes made in the template

A fix contributed directly to the template must be brought back here, or the next publish undoes it.
Apply the same change in a pull request on an issue-backed branch in this repository, merge it,
then publish as above. Compare before publishing:
`diff -rq -x .git <template clone> <export directory>`.

## If the template repository moves

After moving the repository (for example to an organisation), open its settings and tick
**Template repository** again. Then confirm that the Toolkit workflow's "Keep the template
uninitialized" step runs on a pull request there. The step has the condition
`github.event.repository.is_template`, so it is skipped silently while the repository is not marked
as a template, and nothing then stops an initialized state from reaching the template. Also update
the template name in the documentation that links to it.
