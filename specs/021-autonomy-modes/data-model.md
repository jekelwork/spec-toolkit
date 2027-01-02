# Data model: Autonomy modes

Settings live in `project-context.toml` (default branch) and Git config; the review proof and
audit record are pull request comments. The only local state is the short-lived merge record.

## Mode

Ordered values `guarded` < `auto` < `yolo`. Unknown text is invalid and counts as `guarded`.

## Ceiling (`max_mode`)

- Source: `[autonomy] max_mode` in `project-context.toml` at `refs/remotes/origin/<default>`;
  `can-merge` fetches it first.
- Read as in [research.md R2](research.md#r2-running-the-default-branchs-copy-of-the-script): the
  exact ref, replace objects off, an allow-listed environment. A missing or symbolic ref: could
  not decide.
- Absent section or key: `guarded`. Unknown value: `guarded`, with a message.

## Posting setting (`ask_before_posting`)

- Source: `[autonomy] ask_before_posting` in `project-context.toml`, at the commit the hook runs
  from. Only the hooks read it, see
  [research.md R12](research.md#r12-posting-in-the-persons-name-fr-029).
- The TOML boolean `false` turns the ask off. Absent, `true`, any other value or an unreadable
  file: on.

## Local mode

- Source: Git config key `autonomy.mode`, read as in [research.md R3](research.md#r3-reading-autonomymode-safely).
- Fields: value, scope (`local`, `global`, `system`), origin file.
- Valid only with exactly one value from an accepted scope and file; otherwise `guarded`.
- A `global` or `system` `yolo` is lowered to `auto`.

## Active mode

`min(local mode, ceiling)`, with the reason for every lowering (no local mode, capped by the
ceiling, global or system `yolo`, invalid source).

## Action

`issue`, `branch`, `commit`, `push`, `pull-request`, `review-fix`, `merge`.

## Answer

| Field | Meaning |
| --- | --- |
| `answer` | `allowed` or `ask` |
| `action` | the action asked about |
| `mode` | the active mode and the sources of the local mode and the ceiling |
| `reasons` | why, in one line each (for `ask`, every reason) |

Exit codes: 0 allowed, 1 ask, 2 the script could not decide (treated as ask by every caller).

## Named risk

What the hooks can say in plain words about one call (FR-028). A rule notes it while it classifies
the call, next to the class it gives; the notes are cleared before the next call. It has only its
words, for example `force-pushes`, and they never hold anything that can be a secret. In `yolo` a
call of the classes weakening, known or unclassified asks only when a risk was noted; the ask lists
every risk once. The risks are in
[research.md R4](research.md#r4-which-commands-the-hooks-recognise) and R13.

## Human-only label

One of `prerequisites-acknowledged` and `combined-spec-pr-approved` (FR-031). A call that adds one
gets a class of its own, which is denied in every mode, and a note with the label's name for the
reason, as a change to a local control does. It is no named risk.

## Merge verdict (`can-merge`)

Extends Answer with: `pr`, `head_sha` and `base_sha` checked, `level`, and one result per rule
(1–8 of FR-018: `pass` or `fail` with a reason). `allowed` only when every rule passes.

## Review proof

A pull request comment (format in [contracts/review-proof.md](contracts/review-proof.md)): `head`
(40 hex), `critical`, `required` (non-negative integers), `auditor` (a `security-auditor` run is
recorded, `yes`/`no`) and `auditor_needed` (`yes`/`no`). It never carries a count of findings that
bear on security: `record-review` posts nothing when there is one. Valid only when it carries the
marker, is authored by the `gh` user and was never edited. Only the newest marked comment by that
user can allow a merge; if it is edited or malformed, the answer is ask. A `yes` in any marked
comment by that user, for `auditor` or `auditor_needed`, makes the answer ask.

## Local controls

`LOCAL_CONTROL_PATHS` in the hook module `scripts/autonomy_controls.py`: what the agent or its
harness loads, or the guard reads, on this machine ([research.md R7](research.md#r7-control-files-and-the-import-closure)), plus
`git config` writes to `autonomy.*` and `include*`. Compared after `realpath`, and
case-insensitively on a case-insensitive file system; a write that reaches a control through a
folder or file leading to it counts, by the one rule of research R4. Used only by the hooks, which
block changes to them in every mode.

## Control files

`CONTROL_FILES` (exact paths) and `CONTROL_GLOBS` in `scripts/autonomy_controls.py`, the FR-022
list. Used only by rule 7 (no self-merge). A test keeps the toolkit's documents on it complete.
Only `autonomy.py`, the hook modules, `autonomy_merge.py`, their imports and the hook files are
mirrored in the `protection-weakened` failure; a test over their imports keeps that complete.

## Merge record

`<git common dir>/autonomy/<pr>-<sha>.json`: the verdict the merge hook acted on; read and deleted
by the after-tool hook, which posts the audit comment only if the pull request merged with that
head.

## State transitions

Mode changes happen only when the person runs `git config` (or edits the ceiling in a reviewed pull
request). Nothing is cached: every answer reads the sources again.
