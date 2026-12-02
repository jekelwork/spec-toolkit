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

## Start: an existing document (research D15–D17)

- Before question 1, ask once: "Do you already have a project brief or a similar document?", with
  **yes, here is the path**, **yes, I'll paste it** and **no, ask me the questions**. It is not one
  of the seven project questions. Revising an existing brief skips it.
- With a document: take the answers it gives (they count as the user's own and are not marked). A
  vague answer in the document gets the one follow-up below, as a typed answer would. Then ask only
  the questions it does not answer, in the order below, with the same choices and follow-up rule.
- Leave out text that fits no section, and say so in one line between the purpose line and the
  brief: "Some text in your document fit no section and was left out." Then show and write the
  brief as below.
- A path that does not exist or cannot be read: say so in one line and ask once more for a path or
  the text; if that fails too, go on with question 1.
- Never change, move, copy or commit the source document; do not save pasted text anywhere else.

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
  (for example "todo app" for question 1), with the same four choices as a question and the user's
  own words (research D18).
- The follow-up answer is marked by its own source. Only if it is still too vague, the skill writes
  the answer itself and marks it as an assumption.
- The summary sentence only restates the answers and is not marked (research D19).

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

- A token or key in an answer or in a provided document: stop, do not repeat it, and follow the
  bootstrap guide's leaked-token rules. A 40-character hex string counts only where a token is
  expected, so a commit hash in a document is not a secret. Once the user confirms the token is
  revoked, ask for a cleaned document or go on with question 1 (research D17).
- Names no adopter, maintainer or repository except the project name it reads.
- Nothing is written if the user stops mid-way; asking again starts from the document question.
