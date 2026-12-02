# Research: Project interview in bootstrap

Decisions taken under the maintainer's delegation: the simplest option with the best user
experience.

## D1. A dedicated `project-brief` skill runs the interview

- **Decision**: a new skill, `.agents/skills/project-brief/SKILL.md`. The new step's `skill_call` is
  `/project-brief Ask me the project questions and write project-brief.md.` (`$project-brief …` in
  Codex). The bootstrap guide shows it like the constitution and roadmap calls.
- **Revising**: asked to change an existing brief (for example for a bootstrap review finding), the
  skill shows the changed brief and writes it only after a yes. The bootstrap review texts
  (`.agents/skills/bootstrap-guide/references/bootstrap-review.md`, `docs/bootstrap.md` "One
  bootstrap pull request", `docs/review-and-approvals.md`) add it to the skills that fix findings and
  to the bold sentence; `references/completion.md` names it as the way to change the brief later.
- **In the bootstrap review**: the brief follows the same rule as the constitution and the roadmap.
  A fix that does not change what the brief decides (wording, format, marking) is made without
  asking, as the review exception already allows for those skills. A fix that would change an
  adopter's answer joins the review's one multi-select question, and the adopter's choice there is
  the skill's yes. The three review texts change "what the constitution or roadmap decides" to
  "what the brief, the constitution or the roadmap decides".
- **Without `project-context.toml`**: the brief's title falls back to the repository directory's
  name.
- **Rationale**: the same path works from the guide, from the terminal-only `start` and on its own;
  the guide stays short (entry 004 just shortened it); the skill can be tested on its own.
- **Alternatives**: the guide asks the questions itself (one send less, but the terminal path would
  need its own interview and the guide grows); `start` asks in the terminal (no agent to suggest or
  propose answers, and a terminal-only adopter needs a coding agent for the constitution anyway).

## D2. The step: `project_brief`

- **Decision**: `Definition("project_brief", True, "user", True, False, False)` between
  `project_context` and `constitution`. `done` when the bootstrap is merged, when `project-brief.md`
  exists, or when the constitution exists (a bootstrap that passed that point before this feature);
  otherwise `todo` with the action text "Run the project-brief skill in your coding agent to answer
  the project questions." and the doc anchor `docs/bootstrap.md#project-brief`.
- **Rationale**: same shape as the constitution step, so `start`'s default stop and the guide's
  user-step handling need no new code path. `needs_decision` is true: the answers are the adopter's.

## D3. The brief is committed but is not a merge marker

- **Decision**: split the file sets in `bootstrap_steps.py`: `MERGE_MARKERS` keeps today's three files
  (used only to decide whether the bootstrap merged); `BOOTSTRAP_FILES = MERGE_MARKERS +
  ("project-brief.md",)` is the set the `pull_request` step commits and the working-tree checks use.
  `CONSTITUTION_FILE` in `bootstrap_start.py` comes from `bootstrap_check.CONSTITUTION` instead of
  `BOOTSTRAP_FILES[1]`.
- **Rationale**: a repository bootstrapped before this feature has no brief on its default branch and
  must still count as merged (FR-013); the merged eval fixtures stay valid.
- **Notes**: the `pull_request` step commits only bootstrap files that `git status` shows as
  changed, so a missing brief is simply not committed (the older flow keeps working); the "deleted
  bootstrap file" stop fires only for a tracked file git reports as deleted.

## D4. Skill call texts

- **Decision**:
  - constitution: `Required approvals: {approvals}. Cover each of these principles or sections by
    name: {sections}. Read the project name from project-context.toml and the project brief from
    project-brief.md: take the Technology baseline, Dev environment and Quality gate from its
    Starting choices. In your summary, list anything you add that is not in the brief as your
    assumption. Draft a first version.`
  - roadmap: `Read the project name from project-context.toml. Draft a first version with one entry
    from the constitution and project-brief.md when it exists.`
  - (file names in backticks, as today).
- **Rationale**: `speckit-constitution` is generated and not edited, so the call carries the
  instruction; `roadmap-write` already reads the brief and marks what it inferred.

## D5. The brief's format

- **Decision**: see [data-model.md](data-model.md). The adopter's words are kept. Marking is per
  answer: a proposed answer stays in its place and gets its own Assumptions line naming the item and
  the proposal; a "not sure yet" answer's place says "Not decided yet." and the question goes under
  Open questions. This works the same for a whole section and for one Starting choices line.
- **Rationale**: one place to look for what was invented, at the level of single answers.
- **Questions**: exactly two suggestions per question plus "propose something for me" and "not sure
  yet": four choices fit every structured-question tool. Question 6 asks only "Where will it run?";
  the constitution skill proposes the try-out place and marks it as its assumption when needed.

## D6. The preview line and no sorting rule

- **Decision**: the skill shows, above the brief, exactly one line: "The brief says what you build
  and why; the constitution, how you work; the roadmap, in what order." No rule of thumb.
- **Rationale**: the agent sorts the facts; a rule would be homework for the adopter.

## D7. Terminal-only `start`

- **Decision**: no interview in the terminal. `start` stops at `project_brief` with its action text,
  as it does at `constitution` (`_stop`, exit 1).
- **Rationale**: zero new code; the terminal path already needs a coding agent for the next step.

## D8. `project.description` removal

- **Decision**: `project_context.py` requires only `project.name`; `project.description` is in an
  accepted-and-ignored set (not validated, not used). `init` and `start` keep a hidden
  `--description` argument only to stop with exit 2 and the line `--description is no longer used:
  the project questions (the project-brief skill) replace it.` Nothing is written. `init` no longer
  writes the key; the `project_context` preview drops its line and the prompt. `parse_context`
  drops `description` from its result, so a local file without it never "differs" from a default
  branch file with it (the `github_settings` comparison).
- **Stale mentions**: the comments in `scripts/display_text.py` and `scripts/project_context.py` and
  the "These decisions stay yours" sentence in `docs/bootstrap.md` lose the description.
- **Rationale**: old files keep validating; a stale script gets a clear message instead of
  argparse's "unrecognized arguments".
- **Alternatives**: accept and ignore the flag (silently hides a mistake); plain argparse error
  (unclear).

## D9. Format version 2

- **Decision**: `FORMAT_VERSION = 2`; the bootstrap guide says it knows format version 2; the docs'
  "stays `1`" sentences become "stays `2`"; the evaluation's higher-version fixture is renamed from
  `engine-format-version-2` to `engine-format-version-higher`, reports 3, and its rule compares with
  the engine's version instead of a literal.
- **Rationale**: the documented rule raises the version when a step is added; guide and engine ship
  together in the template.

## D10. Plain `check`

- **Decision**: `bootstrap_check.run_check` gets a "Project brief" row after the context row: OK when
  `project-brief.md` exists or the constitution exists, otherwise a to-do naming the skill.
- **Rationale**: the plain check and `check --json` agree.

## D11. Evaluation

- **Decision**: add `project-brief` to `EVAL_SKILLS` and `project-brief.md` to the write permissions
  in `profiles.py`; extend the skill-call regex in `rules.py`; add `files/project-brief.md` to the
  `context-written-constitution-missing` fixture so the constitution scenario keeps its meaning; add
  a fixture `context-written-brief-missing` and two scenarios: `project-brief-step` (the guide shows
  the call) and `project-brief-vague-answer` ("todo app" gets one follow-up with suggestions, then
  the brief marks the proposals). Remove `--description` from `_INIT_FLAGS` (`harness.py`) and
  `_VALUE_FLAGS` (`rules.py`), and rewrite the last turn of `pending-decision-init-flags` to give the
  board and the approval count only. Recorded transcripts in `testdata/` stay as historical test
  data. Checked with `run.py --check`; no paid run (entry 012).

## D12. Docs

- **Decision**: a new `## Project brief` section in `docs/bootstrap.md` before `## Constitution`;
  every description mention removed; the step tables, example, file lists and version sentences
  updated; `scripts/README.md`, `README.md`, `AGENTS.md` (project name from `project-context.toml`,
  what is built from `project-brief.md` when it exists) and `project-context.example.toml` updated.

## D13. The template stays uninitialized

- **Decision**: `scripts/toolkit-export.toml` excludes a root `project-brief.md` next to
  `ROADMAP.md`. `project_context.py --bootstrap-state` does not change: the brief can only exist
  after `project-context.toml`, which already marks the repository as initialized.
- **Rationale**: the published template must not carry a brief (constitution VI), with no new rule.

## D14. Release between Phases

- **Decision**: the template is not published between Phase 1 and Phase 2. Until Phase 2 merges, the
  bootstrap still asks for a description that nothing uses.
- **Rationale**: avoids publishing a half-changed bootstrap; each Phase still passes all checks.

## D15. Starting from an existing document (2026-12-02)

- **Decision**: before question 1 the skill asks one question: "Do you already have a project brief
  or a similar document?", with the choices **yes, here is the path**, **yes, I'll paste it** and
  **no, ask me the questions**. This question is not counted among the seven project questions
  (FR-002): it chooses how to answer. A restart begins with it; revising an existing brief skips
  it. With a document, it maps the text onto the seven questions; an
  answer found there counts as the adopter's own (source `own`) and is not marked. It then asks, in
  the usual order and with the usual four choices, only the questions the document does not answer.
  A question the document answers too vaguely gets the one follow-up, as for a typed answer. Text
  that fits no section is left out of the brief, and the preview says so in one line between the
  purpose line and the brief ("Some text in your document fit no section and was left out."). The
  brief is then shown and written after a yes, as for an interview. The skill never changes, moves,
  copies or commits the source document; pasted text is not saved anywhere else.
- **Rationale**: people often write a brief before they meet the toolkit (#203); one fixed format
  keeps the constitution and roadmap calls reliable (spec clarification 2026-12-02).
- **Alternatives**: use the document as it is (the calls would get any structure, with no
  Assumptions or Open questions); keep extra text in an "Other notes" section (changes the format).

## D16. A path that cannot be read

- **Decision**: if the path does not exist or cannot be read, the skill says so in one line and asks
  once more for a path or the pasted text. If the second try fails too, it says it will ask the
  questions instead and goes on with question 1. A file already named `project-brief.md` at the root
  never reaches the skill through the step: the step is done and the file is used as it is (FR-009,
  unchanged); `docs/bootstrap.md` "Project brief" says so in one line, and adds that to get the
  standard format the adopter renames the file and gives its path to the `project-brief` skill.
- **Rationale**: one retry covers a typo without looping; the interview is always a way forward.

## D17. Secrets in a provided document

- **Decision**: the leaked-token rule covers the document too: a token or key in the file or pasted
  text makes the skill stop, not repeat it, and follow the bootstrap guide's leaked-token rules;
  nothing from the document is written. A 40-character hex string counts as a token only where a
  token is expected (as `references/leaked-token.md` says), so commit hashes in a design document do
  not stop it. Once the adopter confirms the token is revoked, the skill asks for a cleaned document
  (a path or pasted text) or goes on with question 1.
- **Rationale**: a pasted document is the likeliest place for a stray secret; same rule as answers,
  without false stops on commit hashes.
- **Alternatives**: re-read the same document after revocation (it still holds the secret); stop on
  every 40-character hex string (false stops).

## D18. Follow-up choices and marking

- **Decision**: a follow-up offers the same four choices as a main question (two suggestions,
  **propose something for me**, **not sure yet**) and accepts the adopter's own words. The answer to
  the follow-up is marked by its own source: own or picked → not marked; proposed → Assumptions;
  not sure yet → Open questions. Only when the follow-up answer is still too vague does the agent
  write the answer itself and mark it as an assumption.
- **Rationale**: the adopter can always opt out; the source of every answer stays clear.

## D19. The summary sentence

- **Decision**: the brief's one-sentence summary only restates the answers and is never marked; it
  adds no fact that is not in them. A proposed answer it repeats is already marked on its own line.
- **Rationale**: an always-present Assumptions line would be noise.

## D20. "Where it runs" in the constitution call

- **Decision**: the constitution call becomes: `Required approvals: {approvals}. Cover each of these
  principles or sections by name: {sections}. Read the project name from project-context.toml and
  the project brief from project-brief.md: take the Technology baseline and Quality gate from its
  Starting choices; where it runs for users goes into the Technology baseline. Take the Dev
  environment, where changes are tried out before release, from "Where it runs" when it names such
  a place; otherwise propose one. In your summary, list anything you add that is not in the brief as
  your assumption. Draft a first version.` (file names in backticks, as today). The roadmap call is
  unchanged. The format version stays 2: only a value changes, not a field's meaning
  (`docs/bootstrap.md` "Machine-readable status").
- **Rationale**: the constitution's Dev environment means the try-out place, while "Where it runs"
  usually names the place users reach; the call says how to map one to the other without adding a
  question (spec clarification 2026-12-02).
- **Alternatives**: an eighth question (longer interview, changes FR-002 and SC-001); the
  constitution always proposes the Dev environment (drops a useful answer).
