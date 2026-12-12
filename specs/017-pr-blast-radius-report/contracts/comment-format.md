# Contract: the report comment

The comment is the only output (FR-011). Its hidden marker line is machine-readable and is the
contract 018 will read; everything above it is for people and may be reworded.

## Shape

```markdown
## Blast radius: <low | normal | high>

<reason sentence>

- Irreversible failures: <none in reach | not configured | one line per failure: name — outcome>
- Review profile: <profile>
- Overlaps: <none | Overlaps not checked: reason | one 003 overlap line per pair, joined by "; ">
- Compared: <p> pull requests, <i> issues and <f> features in progress (<k> name no files; skipped <s> from outside contributors)

<door note, only when the body says two-way and the level is high>

Rated <head short sha> against <base short sha>. The level is worked out by CI from the diff; it never blocks the merge.

<!-- pr-blast-radius: level=<level> profile=<profile> base=<40-hex sha> head=<40-hex sha> -->
```

## Reason sentences

Exactly one, from the first rule that applies (research R4):

| Rule | Sentence |
| --- | --- |
| Incomplete file list | `High: GitHub did not list every changed file, so the whole change counts.` |
| Configuration unreadable | `High: the risk configuration in project-context.toml could not be read.` |
| Level-setting file | ``High: it changes files that set the level: `a`, `b`.`` |
| Failure in reach | ``High: it changes `a`, in reach of <name>.`` (one name or several, joined by "and") |
| Route | ``<Level>: every changed file is in the <route> route.`` or ``<Level>: `a` is in the <route> route.`` |
| No route | ``Normal: `a` is in no route.`` |
| No files | `Low: the pull request changes no files.` |

At most five file names are shown, then `and <n> more`. A name that cannot be shown safely is
counted as `a file whose name cannot be shown`.

## Overlap lines

003's `overlap_line(overlap, me="PR #<n>")`, unchanged: for example
``#12 changes the same lines in `scripts/x.py` (10-12): don't work on both at once``.
Other pull requests appear as `PR #<n>`.

## Door note

`The pull request says two-way; this change is rated high.`

## Marker

- Regex: `^<!-- pr-blast-radius: level=(low|normal|high) profile=[a-z0-9-]+ base=[0-9a-f]{40} head=[0-9a-f]{40} -->$`
- Exactly one line; the comment's author must be `github-actions[bot]` for it to count.
