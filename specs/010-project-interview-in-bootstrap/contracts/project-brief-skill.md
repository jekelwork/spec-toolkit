# Contract: the `project-brief` skill

`.agents/skills/project-brief/SKILL.md`. Rule tests (`scripts/test_project_brief_skill.py`) check
each rule below by a required phrase, with a guard test that fails when the phrase is removed.

## When it runs

- Through the `project_brief` step's skill call, or when the user asks for a project brief.
- If `project-brief.md` already exists and the user asks for a change (for example for a review
  finding), it shows the changed brief and writes it only after a yes. Asked to start over on an
  existing brief, it says the brief exists and asks what to change.
- The title is the project name from `project-context.toml`, or the repository directory's name
  when that file does not exist.

## The questions, one per message, in this order

| # | Question (plain words) | Suggestions |
| --- | --- | --- |
| 1 | What problem does it solve, and for whom? | 2 guesses from the project name |
| 2 | What should the first usable version do? | 2 that fit answer 1 |
| 3 | What is out of scope for now? | 2 that fit answers 1–2 |
| 4 | How will you know it works? | 2 measurable signals |
| 5 | Which language and framework? | 2 common fits for the product |
| 6 | Where will it run? | 2 plain places (for example "online, with a test copy to try changes first"; "on users' phones") |
| 7 | How strict should testing be? | 2 of: tests for every change; tests for the core logic; light testing for now |

Every question also offers **propose something for me** and **not sure yet** (four choices in all),
and accepts the user's own words. In a coding agent with a structured-question tool, the skill uses it.

## Follow-ups

- At most one follow-up per question, only when the answer is too vague to write its section
  (for example "todo app" for question 1), with 2 suggestions. After it, the skill proposes and
  marks that answer as an assumption.

## Showing and writing the brief

1. Shows, in its own message: the one line "The brief says what you build and why; the
   constitution, how you work; the roadmap, in what order.", then the whole brief in the format of
   [data-model.md](../data-model.md), then **Do you approve this brief? Answer yes to write it.**
2. Writes `project-brief.md` only after an explicit yes to the text shown. A change request is not a
   yes: revise and show again.
3. Writes no other file. After writing a new brief, says the next step is the constitution.
4. In the bootstrap review, the review's rules stand in for the yes: a fix that does not change
   what the brief decides is made without asking; a fix that changes an answer is the adopter's
   choice in the review's one question (research D1).

## Safety and neutrality

- A token, key or 40-character hex string in an answer: stop, do not repeat it, and follow the
  bootstrap guide's leaked-token rules.
- Names no adopter, maintainer or repository except the project name it reads.
- Nothing is written if the user stops mid-way; asking again starts from question 1.
