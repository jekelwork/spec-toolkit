---
name: tdd-code-quality
description: Code-quality rules for each step of a red-green-refactor loop, in any language - names that grep to one place, tests that read as specifications, a REFACTOR pass that simplifies without changing behavior, and a check to run before reporting. Read it before the first RED of a TDD task. Use for the tdd-code-quality after_implement hook.
---

# TDD code quality

Readers of this code, human or agent, find it by plain-text search and read a small window
around each hit. They have no hover text, no jump-to-definition and no memory between sessions.
Every name is a search query, every test is a specification, and every refactor must leave the
tests exactly as green as before.

**The project wins.** Its agent instructions (`AGENTS.md`, `CLAUDE.md`), constitution, linter
and formatter configuration, and the style of neighboring code override every default here.
Where this skill and the project disagree, follow the project and name the conflict in your
report. Adapt each rule to the language: the table at the end maps the concepts.

**When run as the `after_implement` hook,** do only the "Before reporting: check" step below and
report its result.

## Before RED: learn the vocabulary

1. Search the area for the domain words the task uses (`grep -rn`/`git grep`). Reuse the
   spelling already there: `organizationId` or `orgId`, never both. Every synonym halves every
   future search.
2. Search for each name you plan to add. If it already exists, reuse that definition or pick a
   name that greps uniquely. Never add a second definition of the same concept.
3. Note the project's test layout, file naming and doc-comment style from two neighboring
   files. Match them.

## RED: the test is the specification

- **Name the test as a behavior sentence with domain words**: `rejects a refund larger than the
  captured amount`, `test_refund_rejected_when_amount_exceeds_capture`. A grep for the behavior
  must land on the test. Avoid `test1`, `works`, `handles edge case`.
- **One behavior per test.** Arrange, act, assert, in that order, visibly separated. No loops,
  branches or computed expected values in a test: write the expected value as a literal.
- **Assert on outcomes a caller can observe** (return values, state, emitted events, errors),
  not on private calls. Mock only at boundaries you do not own (network, clock, filesystem,
  third-party services).
- **Fail for the right reason.** The RED failure must be the assertion, not an import error,
  typo or missing fixture. If it fails for another reason, fix that and run it again.
- **Assert error behavior by type or by the message's literal prefix**, so the test also pins
  the searchable string (see GREEN).
- **Test file names follow the module**: `refund-policy.test.ts` beside `refund-policy.ts`, or
  `tests/billing/test_refund_policy.py` mirroring `billing/refund_policy.py`, whichever layout
  the project uses. One search for the concept then finds code and specification together.

## GREEN: minimum code, final names

Minimum code means no extra features and no speculative abstraction. It does not mean
placeholder names: the names you write here are the ones that ship. Name it right now; REFACTOR
is for structure.

**Names**

- Public or exported symbols get 2–4 word names, at least one a domain word: `diffUserObjects`,
  not `diff`; `queueEventForDispatch`, not `queue`. One-word names collide with every other use
  of the word. Use the shortest name that greps uniquely.
- Give generic verbs their object: `sanitizeEmailHtml`, not `sanitize`; `validateSmtpConfig`,
  not `validateConfig`.
- Put the context in the symbol, not the folder: `formatDurationMs`, not `format` in
  `duration/`. The import that disambiguates sits far from the search hit. Exception: a rigid
  project-wide convention where the path carries the meaning.
- Encode units and kinds in names where types cannot: `timeoutMs`, `priceCents`, `createdAtUtc`.
- Never use bare-role file names (`utils`, `helpers`, `types`, `config`, `handlers`, `common`,
  `misc`, `constants`). Prefix the domain: `billing-plan-config.ts`, `refund_types.py`. A
  thin re-export entry point (`index.ts`, `__init__.py`, `mod.rs`) is fine.

**Types** (in languages that have them; see the table)

- Give primitive IDs their own type, so swapping `transferOwnership(userId, orgId)` arguments
  fails the build instead of corrupting data.
- Model state as a tagged union, not as nullable fields with implicit rules.
- Require a capability type for privileged operations (`OrgScopedDb`, not a raw connection). A
  comment is a request; a required type is enforced.
- Give public functions explicit parameter and return types. No escape hatches (`any`,
  `Object`, `interface{}`, untyped dicts) unless the project allows them; each one is a place
  the compiler stops helping.
- Name types as they will be quoted in compiler errors: `OrgScopedDb`, never `Ctx2`.

**Strings**

- Error messages start with a unique literal prefix, so a log line greps straight back to the
  throw site: `Webhook signature mismatch for {id}`, never `{prefix}: mismatch`.
- Keep event names, flags, metric names and error codes whole in the source. Never build them
  by interpolation (`github.{entity}.{action}`), even when a loop looks tidier.

**Comments**

- Every public symbol gets a one-line doc comment in the language's doc format. It states the
  sharpest constraint the code cannot show (units, timezone, ownership, ordering, "source time,
  not insert time") and contains the plain spaced-out phrase someone would search for:
  `SessionExpiryChecker` says "Checks whether the user session has expired."
- Delete comments that restate the code. Keep comments that say why.

## REFACTOR: simplify under green

Scope is the code this task added or changed, plus code it made redundant. Do not tidy the
rest of the file. Make one change at a time and rerun the focused tests after each; a refactor
that turns a test red is reverted, not debugged forward.

Work down this list:

1. **Duplication.** One definition per concept. When code moves, delete the original in the
   same change. Shared helpers get one concept-named home and are imported everywhere else.
2. **Names.** Recheck every new name against GREEN. If this task changed what a symbol does or
   who uses it, rename it now and update every reference (a `_private` helper other modules now
   import needs a public name). Search for the old name afterwards: zero hits.
3. **Structure.**
   - Early returns instead of nested conditionals.
   - No nested ternaries or conditional expressions; use if/else, a `match`/`switch`, or a
     lookup table.
   - Split dense chains into named intermediate values when the steps mean something:
     `positiveAmounts`, `doubledAmounts`, `total`.
   - Each function does one thing. Each file holds one question-sized concept, named after that
     concept. Orchestrators stay thin: a sequence of calls into well-named modules.
   - Prefer immutable bindings unless the value really changes.
4. **Abstraction balance.** Remove an abstraction that only renames one expression
   (`isNotEmpty(list)` for `len(list) > 0`). Keep one that names a domain concept or hides a
   detail callers should not know. A helper used only inside one concept stays inline there; a
   file per tiny function fragments one answer across several reads.
5. **Comments and docs.** Add missing doc lines from GREEN, delete restating comments, and mark
   superseded paths deprecated with a pointer to the replacement.
6. **Dead code.** Remove what this task made unused: imports, branches, parameters, fixtures.

**Stop when** the next change would favor fewer lines over clarity, combine concerns, need a
new dependency, or touch code outside the task. Clarity beats brevity; explicit beats clever.

Then run the project's formatter and linter on the changed files.

## Before reporting: check

Run the check from the repository root:

```sh
python3 scripts/check_tdd_code_quality.py [BASE_REF]
```

Without `BASE_REF` it compares the working tree with the merge base of `HEAD` and
`origin/HEAD`, so committed and uncommitted work on the branch are both checked, and it prints
the base it used. It flags new bare-role file names, error messages that start with a value
(outside test files), and added skipped or focused tests; documentation files are skipped.

Exit 1 means findings, not a failed run: fix each one, or explain in the Quality pass why it
stays (for example, a message that really must start with a value). Never reshape code only to
get past the check, such as moving the message into a variable. Exit 2 (a Git error) is a
failed run: report it.

Then answer each question with yes, or fix the code:

1. Would one search for each new public name land on its definition?
2. Would swapping two same-typed arguments of a new function fail the build (where the
   language can express that)?
3. Is the one thing a caller must know but the signature cannot say written at the definition?
4. Does every log and error string exist verbatim in the source?
5. Does every symbol whose behavior changed have a name that says so?
6. When code moved, is it gone from where it came from?
7. Does each new test name state the behavior in domain words?

## Report: Quality pass

Add a short **Quality pass** section to your report so the reviewer can check it against the
diff:

- Renames and moves, `old → new`, with the reference search you ran.
- Refactors applied, one line each.
- Rules you deliberately did not follow and why (usually a project convention).
- The check's output (the base it used and its findings, or "clean"), with the reason for each
  finding left in place.

## Language map

| Concept | Examples |
| --- | --- |
| Distinct ID type | TS branded type; Rust/Haskell newtype; Python `NewType`; Go `type UserID string`; Kotlin value class; C# `readonly record struct`; Java record; Swift struct wrapper |
| Tagged union | TS discriminated union; Rust `enum`; Kotlin/Java sealed types; Swift `enum` with payloads; Python dataclasses with `Literal` tag and `match`; C# record hierarchy; Go interface with an unexported marker method |
| Doc comment | JSDoc/TSDoc `/** */`; Python docstring; Rust `///`; Go `// Name ...`; Java/Kotlin KDoc; C# `///`; Swift `///`; shell `#` above the function |
| Escape hatch to avoid | TS `any`; Python missing hints or bare `dict`; Go `interface{}`/`any`; Java raw types or `Object`; C# `dynamic` |
| Skipped test | `it.skip`, `xit`, `it.only`, `@pytest.mark.skip`, `unittest.skip`, `t.Skip`, `#[ignore]`, `@Disabled`, `[Ignore]` |
