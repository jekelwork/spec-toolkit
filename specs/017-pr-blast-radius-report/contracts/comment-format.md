# Contract: the report comment

The comment is the only output (FR-013). It is advice for people. Its hidden marker line is a
hint for tools: nothing may treat it as proof of the level (FR-014), because anyone with write
access, or any workflow, can write as its author. A tool that needs the level (018) re-rates the
pull request itself.

The text is written for a person reading the pull request, in plain language (ISO 24495-1), like
the pull request body: the answer first, then the reason, then what to do. Every sentence is a
fixed template in `scripts/pr_blast_radius.py`; no AI writes it. The heading says "Review level",
because "Blast radius" in the pull request body is something else: the author's own words on what
stops working if the change is wrong.

## Rated

```markdown
## Review level: <low | normal | high>

**<advice for the level>** <reason>

- **Damage a revert can't undo:** <one of the forms below>
- **Other open work on <the same lines | nearby lines | the same file>:** <003's advice>
  - `<file>`: <item>, <item>
- and <n> more overlaps

<door note, only when the body says two-way and the level is high>

This is advice: it never blocks the merge.

<details>
<summary>How CI worked this out</summary>

- A script compares the changed files with the project's rules. No AI is involved.
- Review profile: <profile>
- Compared: <p> pull requests, <i> issues and <f> features in progress (<k> name no files; <x> pull requests not compared[; older open pull requests may not be compared]; skipped <s> from outside contributors)
- Rated commit <head short sha> with the rules at <rules short sha>[ in [this run](<run url>)].

</details>

<!-- pr-blast-radius: level=<level> profile=<profile> rules=<40-hex sha> head=<40-hex sha> -->
```

The advice for each level:

| Level | Advice |
| --- | --- |
| high | `Review this closely before you merge.` |
| normal | `Give this a normal review.` |
| low | `A quick review should be enough, unless the description says the door is one-way.` |

## Not rated

Written, best effort, when a run fails, is cancelled or times out (FR-017). It replaces the whole
body:

```markdown
## Review level: not rated

CI could not rate the latest commit (<head short sha>). [The workflow run](<run url>) shows why. The next push rates it again.

<!-- pr-blast-radius: level=none profile=none rules=<40-hex sha> head=<40-hex sha> -->
```

In the `Compared` line a count of one takes the singular: `1 pull request`, `1 issue`,
`1 feature`, `1 names no files`.

The run link is `<server>/<owner>/<repo>/actions/runs/<run id>` from `GITHUB_SERVER_URL`,
`GITHUB_REPOSITORY` and `GITHUB_RUN_ID`. It is shown only when all three are set and well formed
(an `https://` host name, `owner/repo` in `[A-Za-z0-9._-]`, a run id of digits); otherwise the
rated comment has no link and the not-rated text says `The workflow run shows why.` without one. A
run outside GitHub Actions, which only prints, has no link.

## Reasons

Exactly one, from the first rule that applies (research R4):

| Rule | Reason |
| --- | --- |
| API budget low | `CI could not read the changed files because the API budget is low (few GitHub requests are left this hour), so it assumes the highest level.` |
| Incomplete file list | `GitHub did not list every changed file, so CI assumes the highest level.` |
| Configuration unreadable | `CI could not read the risk configuration in project-context.toml, so it assumes the highest level.` |
| Level-setting file | ``It changes files that set the review level: `a`, `b`. That is always high, so that no pull request can lower its own level.`` |
| Failure in reach | ``It changes `a`. A mistake there can cause damage that a revert can't undo.`` |
| Route | ``The project rates changes to `a` as <level> (the <route> route in project-context.toml).`` |
| No route | ``The project has no rating for `a` (it is in no route), so the level is normal.`` |
| No files | `The pull request changes no files.` |

At most five file names are shown, then `and <n> more`.

## Damage a revert can't undo

| Case | Text |
| --- | --- |
| Failures in reach | `a mistake in the changed files can cause this:`, then one line per failure: `<outcome> (<name>)` |
| None in reach | `none in reach, judging by the list in project-context.toml.` |
| No list in the configuration | `none configured: project-context.toml lists none.` |
| The API budget, file list or configuration row decided | `not checked, because CI could not read everything it needs.` |

## File names

A path is shown, in backticks, only when it fullmatches `[A-Za-z0-9._/+-]+`; any other path is
shown as `a file whose name cannot be shown` (FR-016). This applies to the reason, the failure
lines and the overlap lines.

## Overlaps

003's classes, labels and advice, one bullet per class that has any, the tightest first. Under it,
one line per file with the other items that touch it. Same-line and nearby-line items give their
own lines: ``- `scripts/x.py`: #12 (lines 10-12), PR #9 (line 40)``. Other pull requests appear as
`PR #<n>`. At most 20 overlaps are shown, then the bullet `and <n> more overlaps` (`overlap` for
one).

| Case | Bullet |
| --- | --- |
| No overlap | `- **Other open work on the same files:** none found among the <n> items compared (details below).` |
| Not checked | `- **Other open work on the same files:** not checked, because <cause>.` |

`<n>` counts the compared items that name at least one file; one is `the 1 item compared`.

The causes: `GitHub could not be read`, `the API budget is low (few GitHub requests are left this
hour)` and `there are too many open issues`. A comment without checked overlaps has no Compared
line.

## Door note

`**Check the door:** the description says a revert undoes this change (two-way). Make sure you agree.`

## Which comment is the report

A comment is the report only when all hold: its author is `github-actions[bot]`, its body starts
with `## Review level:`, and its last line fullmatches the marker regex. The newest such comment is
updated; any others are deleted. Comments are read on page 1, then from the last page
backwards, at most 10 pages in all (research R7).

## Marker

- Regex: `<!-- pr-blast-radius: level=(low|normal|high|none) profile=([a-z0-9-]+|none) rules=[0-9a-f]{40} head=[0-9a-f]{40} -->`
- A hint for people and tools, valid at most for its `(rules, head)` pair.
