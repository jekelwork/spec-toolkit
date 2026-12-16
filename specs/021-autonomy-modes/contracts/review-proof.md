# Contract: review proof and audit comments (Phase 3)

## Reviewer report line

`agent-definitions/code-reviewer.md` asks for one last line in every review report:

```text
Review counts: head=<40-hex sha> critical=<n> required=<n> security=<n> auditor=<yes|no>
```

`security` counts open findings of any severity that bear on security; `auditor` says whether a
`security-auditor` pass ran on this change.

## Proof comment (written by `record-review`)

```markdown
<!-- autonomy-review-proof v1 -->
**Review proof** for 3f2c…e91: 0 Critical, 0 Required, 0 security findings open; security-auditor: no.
`head=3f2c…(40 hex) critical=0 required=0 security=0 auditor=no`
```

No finding text, ever. `can-merge` parses only the backticked line of the newest comment that has
the marker, is authored by the `gh` user, and has `updated_at == created_at`.

## Audit comment (written by `audit` after a merge)

```markdown
<!-- autonomy-merge-audit v1 -->
**Merged by an agent in yolo mode.** Level low (max_level low). Head 3f2c…e91, base 81ad…04c.
Review proof: <comment link>. Rules passed: 1 mode, 2 level, 3 review, 4 door, 5 security,
6 open decisions, 7 control files, 8 origin.
```
