# Agent Instructions

## Project rules

<!-- Your project's own rules. The toolkit's tests, checks and updates never read or change this section. -->

## Toolkit rules

The constitution (`.specify/memory/constitution.md`) wins over everything here. This part holds rules that need judgment; [docs/rule-map.md](docs/rule-map.md) maps every rule to its enforcer. Before a branch or issue, follow the `start-work` skill (`.agents/skills/start-work/SKILL.md`); before a pull request, the `open-pull-request` skill (`.agents/skills/open-pull-request/SKILL.md`).

- **Ask the user before every commit and push.** Show the summary and proposed message, and ask for commit and push together; approval of only the commit means no push. Sub-agents never commit, push or open pull requests.
- **Prefer the `gh` CLI over a GitHub MCP.**
- **Run Spec Kit steps only through the `speckit-*` skills, and run their hooks.** Never hand-edit Spec Kit artifacts (`tasks.md` excepted). Before each step re-read `.specify/extensions.yml` and run every enabled `before_<step>` and `after_<step>` hook, in order. Mandatory (`optional: false`) hooks run without asking and are never skipped; ask about optional ones. A failing hook stops the work: show it and wait; never edit `extensions.yml` to get past it. End each step with `Hooks run: <hook>: <ran|skipped|failed>, ...`.
- **Follow the step order: specify, clarify, plan, tasks, analyze, implement.** Skip clarify only when the user says the work is a spike (`speckit.clarify: skipped (spike, per user)`). After clarify, stop for the user to approve the spec. Then propose the next step, not a commit.
- **Spec and plan merge before tasks.** The `plan-merged.check` hook enforces it; if it fails, stop. Never add the `combined-spec-pr-approved` label; `prerequisites-acknowledged` is human-only.
- **Write a test task before every implementation task, and gate implementation.** Resolve CRITICAL analyze findings; implement only after the spec-and-plan pull request merges and the user approves. `T###` tasks never become issues: never run `speckit-taskstoissues`.
- **Check roadmap dependencies before implementing or resuming.** Use the [roadmap-dependency-check skill](.agents/skills/roadmap-dependency-check/SKILL.md) before implementing, creating a Phase branch, moving a Phase issue to In Progress or launching agents; stop on blockers unless the user acknowledges them.- **Suggest a roadmap entry for cross-cutting work.** Work spanning several Phases, changing a shared contract or needing its own spec should be a roadmap entry (via `roadmap-write`, the only editor of `ROADMAP.md`), not a typed issue; the user decides.
- **Never recreate or repair roadmap issues by hand.** CI syncs them; if one is missing, inspect the latest run, never create a duplicate.
- **Never go beyond the requested task or phase.** Mark only the finished task done in `tasks.md`; never invent a task ID.
- **Delegate by trigger, one writer per file.** Use the sub-agent whose trigger in [docs/sub-agents.md](docs/sub-agents.md) applies, one agent per task ID; the caller owns `tasks.md`. Without `speckit-implement`, run its hooks yourself, `after_implement` after each phase.
- **Never edit generated files by hand.** Skills live only in `.agents/skills/`, sub-agents in `agent-definitions/` (then run `python3 scripts/agent_setup.py sync`); the per-tool agent folders are generated. Change Spec Kit files only with `scripts/specify.sh`, in their own pull request.
- **Review every diff.** `code-reviewer` reviews each task and the final diff; `security-auditor` reviews security-sensitive changes.
- **Relay every review finding to the user.** Fix Critical and Required findings (Critical and High from other agents); show a finding you think wrong with your reasoning. Show every other finding with file:line; never fix or dismiss it silently.
- **Keep findings that bear on security out of issues and pull requests.** They go only to the user until their fix is merged on `main`; when unsure, treat it as one. A security finding the maintainer rejects despite the Merge Gates is recorded only as rejected.
- **GitHub is the worklog.** The issue holds the goal, the pull request body the decisions, unchecked tasks the unfinished work; keep no worklog file. Keep pending user decisions in one "Open decisions" comment, edited in place ([format](docs/review-and-approvals.md#keeping-the-open-decisions-comment)).
- **After a context reset, read the issue, its pull request and `git status` first.** Re-read `.specify/extensions.yml` and recheck roadmap dependencies when resuming implementation.
- **Check the impact of renames, semantic changes and governance text.** Search code, scripts, specs, docs, tests and CI for affected names, update active references, check every consumer of a changed environment variable, validate untrusted inputs, check new governance text for contradictions, and run the area's tests.

## Where to find what

| Question | Where to look |
| --- | --- |
| Bootstrap, progress, resume | [docs/bootstrap.md](docs/bootstrap.md) |
| Project settings, blast radius | [project-context.example.toml](project-context.example.toml) |
| Roadmap, dependencies, progress | [docs/roadmap-format.md](docs/roadmap-format.md) |
| Branches, pull requests, approvals | [docs/ci-and-conventions.md](docs/ci-and-conventions.md#branch-and-pull-request-conventions); [docs/review-and-approvals.md](docs/review-and-approvals.md) |
| Sub-agents, skills, hooks | [docs/sub-agents.md](docs/sub-agents.md); `.agents/skills/`; `.specify/extensions.yml` |
| CI checks and rulesets | [GitHub workflows](docs/ci-and-conventions.md#github-workflows) |
