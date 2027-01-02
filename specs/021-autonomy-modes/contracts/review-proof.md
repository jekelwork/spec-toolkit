# Contract: review proof and audit comments (Phase 3)

## Reviewer report line

`agent-definitions/code-reviewer.md` asks for one last line in every review report:

```text
Review counts: head=<40-hex sha> critical=<n> required=<n> security=<n> auditor=<yes|no> auditor_needed=<yes|no>
```

`security` counts open findings of any severity that bear on security; it goes only to the caller.
`auditor` says whether a `security-auditor` pass ran on this change; `auditor_needed` says whether
the change needs one under principle V (authentication, tokens, permissions, secrets), wherever
the files live.

## Proof comment (written by `record-review`)

```markdown
<!-- autonomy-review-proof v1 -->
**Review proof** for 3f2c…e91: 0 Critical, 0 Required open; security-auditor ran: no; needed: no.
`head=3f2c…(40 hex) critical=0 required=0 auditor=no auditor_needed=no`
```

No finding text and no count of findings that bear on security, ever: when `security` is above 0,
`record-review` posts nothing and tells only the caller, so `can-merge` finds no proof for that
head and answers ask. For rule 3, `can-merge` parses only the backticked line of the newest comment
that has the marker, is authored by the `gh` user, and has `updated_at == created_at`. For rule 5 it
reads that line in every comment of that user with the marker, edited ones too: one `auditor=yes` or
`auditor_needed=yes` is enough to answer ask. `record-review` never deletes such a comment.

## Audit comment (written by `audit` after a merge)

```markdown
<!-- autonomy-merge-audit v1 -->
**Merged by an agent in yolo mode.** Level low (max_level low). Head 3f2c…e91, base 81ad…04c.
Review proof: <comment link>. Rules passed: 1 mode, 2 level, 3 review, 4 door, 5 auditor,
6 open decisions, 7 control files, 8 origin.
```
