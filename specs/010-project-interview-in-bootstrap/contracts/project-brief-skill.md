# Contract: the `project-brief` skill

`.agents/skills/project-brief/SKILL.md`. Rule tests (`scripts/test_project_brief_skill.py`) check
each rule below by a required phrase, with a guard test that fails when the phrase is removed.

## When it runs

- Through the `project_brief` step's skill call, or when the user asks for a project brief.
- If `project-brief.md` already exists, it says so and stops (amending a brief is out of scope).

## The questions, one per message, in this order

| # | Question (plain words) | Suggestions |
| --- | --- | --- |
| 1 | What problem does it solve, and for whom? | 2–3 guesses from the project name |
| 2 | What should the first usable version do? | 2–3 that fit answer 1 |
| 3 | What is out of scope for now? | 2–3 that fit answers 1–2 |
| 4 | How will you know it works? | 2–3 measurable signals |
| 5 | Which language and framework? | 2–3 common fits for the product |
| 6 | Where does it run, and where do you try changes before release? | 2–3 (for example a cloud service with a staging copy; users' devices with a test build) |
| 7 | How strict should testing be? | tests for every change; tests for the core logic; light testing for now |

Every question also offers **propose something for me** and **not sure yet**, and accepts the
user's own words. In a coding agent with a structured-question tool, the skill uses it.

## Follow-ups

- At most one follow-up per question, only when the answer is too vague to write its section
  (for example "todo app" for question 1), with 2–3 suggestions. After it, the skill proposes and
  marks the section as an assumption.

## Showing and writing the brief

1. Shows, in its own message: the one line "The brief says what you build and why; the
   constitution, how you work; the roadmap, in what order.", then the whole brief in the format of
   [data-model.md](../data-model.md), then **Do you approve this brief? Answer yes to write it.**
2. Writes `project-brief.md` only after an explicit yes to the text shown. A change request is not a
   yes: revise and show again.
3. Writes no other file. After writing, says the next step is the constitution.

## Safety and neutrality

- A token, key or 40-character hex string in an answer: stop, do not repeat it, and follow the
  bootstrap guide's leaked-token rules.
- Names no adopter, maintainer or repository except the project name it reads.
- Nothing is written if the user stops mid-way; asking again starts from question 1.
