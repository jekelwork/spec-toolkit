# Data model: Autonomy modes

Settings live in `project-context.toml` (default branch) and Git config; the review proof and
audit record are pull request comments. The only local state is the short-lived merge record.

## Mode

Ordered values `guarded` < `auto` < `yolo`. Unknown text is invalid and counts as `guarded`.

## Ceiling (`max_mode`)

- Source: `[autonomy] max_mode` in `project-context.toml` at `refs/remotes/origin/<default>`;
  `can-merge` fetches it first.
- Absent section or key: `guarded`. Unknown value: `guarded`, with a message.

## Local mode

- Source: Git config key `autonomy.mode`, read as in [research.md R3](research.md#r3-reading-autonomymode-safely).
- Fields: value, scope (`local`, `global`, `system`), origin file.
- Valid only with exactly one value from an accepted scope and file; otherwise `guarded`.
- A `global` `yolo` is lowered to `auto`.

## Active mode

`min(local mode, ceiling)`, with the reason for every lowering (no local mode, capped by the
ceiling, global `yolo`, invalid source).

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

## Merge verdict (`can-merge`)

Extends Answer with: `pr`, `head_sha` and `base_sha` checked, `level`, and one result per rule
(1–8 of FR-018: `pass` or `fail` with a reason). `allowed` only when every rule passes.

## Review proof

A pull request comment (format in [contracts/review-proof.md](contracts/review-proof.md)):
`head` (40 hex), `critical`, `required`, `security` (non-negative integers), `auditor`
(`yes`/`no`). Valid only when it carries the marker, is authored by the `gh` user and was never
edited. Only the newest marked comment by that user counts; if it is edited or malformed, the
answer is ask.

## Control files

`CONTROL_FILES` (exact paths) and `CONTROL_GLOBS` in `scripts/autonomy.py`, kept complete by a test
over the import closure of `autonomy.py` and `pr_blast_radius.py`, plus `LOCAL_CONTROL_PATHS`
outside the repository or ignored by it ([research.md R7](research.md#r7-control-files-and-the-import-closure)),
compared after `realpath`. Used by the hooks (block
changes) and by rule 7 (no self-merge); mirrored in the `protection-weakened` failure.

## Merge record

`<git common dir>/autonomy/<pr>-<sha>.json`: the verdict the merge hook acted on; read and deleted
by the after-tool hook, which posts the audit comment only if the pull request merged with that
head.

## State transitions

Mode changes happen only when the person runs `git config` (or edits the ceiling in a reviewed pull
request). Nothing is cached: every answer reads the sources again.
