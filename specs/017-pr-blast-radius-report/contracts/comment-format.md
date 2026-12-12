# Contract: the report comment

The comment is the only output (FR-013). It is advice for people. Its hidden marker line is a
hint for tools: nothing may treat it as proof of the level (FR-014), because anyone with write
access, or any workflow, can write as its author. A tool that needs the level (018) re-rates the
pull request itself.

## Rated

```markdown
## Blast radius: <low | normal | high>

<reason sentence>

- Irreversible failures: <none in reach | none configured | not checked | one line per failure: name — outcome>
- Review profile: <profile>
- Overlaps: <none | Overlaps not checked: <GitHub could not be read. / the API budget is low. / too many open issues.> | up to 20 overlap lines joined by "; ", then "and <n> more">
- Compared: <p> pull requests, <i> issues and <f> features in progress (<k> name no files; <x> pull requests not compared[; older open pull requests may not be compared]; skipped <s> from outside contributors)

<door note, only when the body says two-way and the level is high>

Rated <head short sha> with the rules at <rules short sha>[ in [this run](<run url>)]. The level is worked out by CI from the diff; it never blocks the merge.

<!-- pr-blast-radius: level=<level> profile=<profile> rules=<40-hex sha> head=<40-hex sha> -->
```

## Not rated

Written, best effort, when a run fails, is cancelled or times out (FR-017). It replaces the whole
body:

```markdown
## Blast radius: not rated

The latest run could not rate <head short sha>; see [the workflow run](<run url>). The next push rates it again.

<!-- pr-blast-radius: level=none profile=none rules=<40-hex sha> head=<40-hex sha> -->
```

In the `Compared` line a count of one takes the singular: `1 pull request`, `1 issue`,
`1 feature`, `1 names no files`.

The run link is `<server>/<owner>/<repo>/actions/runs/<run id>` from `GITHUB_SERVER_URL`,
`GITHUB_REPOSITORY` and `GITHUB_RUN_ID`. It is shown only when all three are set and well formed
(an `https://` host name, `owner/repo` in `[A-Za-z0-9._-]`, a run id of digits); otherwise the
rated footer has no link and the not-rated text says `see the workflow run` without one. A run
outside GitHub Actions, which only prints, has no link.

## Reason sentences

Exactly one, from the first rule that applies (research R4):

| Rule | Sentence |
| --- | --- |
| API budget low | `High: the API budget is low, so the files were not read.` |
| Incomplete file list | `High: GitHub did not list every changed file, so the whole change counts.` |
| Configuration unreadable | `High: the risk configuration in project-context.toml could not be read.` |
| Level-setting file | ``High: it changes files that set the level: `a`, `b`.`` |
| Failure in reach | ``High: it changes `a`, in reach of <name>.`` (several names joined by "and") |
| Route | ``<Level>: `a` is in the <route> route.`` |
| No route | ``Normal: `a` is in no route.`` |
| No files | `Low: the pull request changes no files.` |

At most five file names are shown, then `and <n> more`.

The Irreversible failures line says `not checked` when the API budget, file list or
configuration row decided: the files were not all read or the configuration could not be read,
so nothing was checked.

## File names

A path is shown, in backticks, only when it fullmatches `[A-Za-z0-9._/+-]+`; any other path is
shown as `a file whose name cannot be shown` (FR-016). This applies to the reason, the failure
lines and the overlap lines.

## Overlap lines

003's classes, labels and advice, with this pull request as `me`: for example
``#12 changes the same lines in `scripts/x.py` (10-12): don't work on both at once``.
Other pull requests appear as `PR #<n>`.

## Door note

`The pull request says two-way; this change is rated high.`

## Which comment is the report

A comment is the report only when all hold: its author is `github-actions[bot]`, its body starts
with `## Blast radius:`, and its last line fullmatches the marker regex. The newest such comment is
updated; any others are deleted. Comments are read on page 1, then from the last page
backwards, at most 10 pages in all (research R7).

## Marker

- Regex: `<!-- pr-blast-radius: level=(low|normal|high|none) profile=([a-z0-9-]+|none) rules=[0-9a-f]{40} head=[0-9a-f]{40} -->`
- A hint for people and tools, valid at most for its `(rules, head)` pair.
