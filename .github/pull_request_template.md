<!-- Link the issue on its own line below this comment: "Closes #" and the issue number for an issue branch, or "Part of #" and the Phase issue number for a Phase branch, so a partial merge does not close the Phase. The PR conventions check adds the line when it is missing. -->

## Summary

<!-- Write the whole body in plain language: a reader finds, understands and acts on each part the first time they read it. Start with one or two sentences on what changes and why, without file names. Then, if it helps, the smallest view that shows the change: a short list, a file tree, a call tree, pseudocode or a shaped diff. -->

## Evidence

<!-- Before and after: the test or check that failed and now passes, or the output that changed. "Tests pass" alone is a claim, not evidence. -->

## Merge danger

<!--
Each line starts with its marker, then the answer, then the reason, in plain words. Say what the change does to the reader's world ("the scripts that set up branch protection on GitHub"), not file names or internal labels.
Door: a two-way door is cheap to walk back: a revert undoes it. A one-way door is not (it deletes data, publishes something others copy, writes to a real repository, or changes a contract others depend on). It is one-way when the change touches a path of an irreversible failure in [blast_radius] of project-context.toml, unless you say why that failure is out of reach. Write one-way or two-way, then after a dash whether a revert undoes a mistake, and if not, what someone would have to fix by hand. CI fails the pull request until this line is filled in.
Blast radius: what stops working if the change is wrong, and how someone would notice (an error message, a failed job, or nothing visible).
Where to look: optional. When the door is one-way or one spot carries most of the risk, up to three file and line ranges, each with a few words on why. Write each as a link to those lines at the pull request's head commit: [path:start-end](https://github.com/<owner>/<repo>/blob/<commit>/path#Lstart-Lend); for a Markdown file, put ?plain=1 before the #. Leave the line out otherwise.
Irreversible failures in reach: "none", "none configured" when project-context.toml has no [blast_radius] section, or each failure's outcome from it in plain words. CI fails the pull request when this section uses a failure's name.
Rule change: when the pull request changes AGENTS.md, an agent definition, a skill, docs/rule-map.md, a file the rule map names, a workflow or action under .github/, or a script that a required check starts, write none (no rule or check changes), check - and the enforcer of the new or changed rule, or prose - and why no check can enforce it. CI fails the pull request until this line is filled in; it passes when no such file changed.
Keep security details out of this section. See docs/review-and-approvals.md#merge-danger.
-->

**Door:** one-way | two-way — <can a revert undo a mistake? If not, what must someone fix by hand?>

**Blast radius:** <what stops working if this is wrong, and how someone would notice>

**Where to look:** <optional: a link to the lines — why, at most three>

**Irreversible failures in reach:** <none, none configured, or what each could do, in plain words>

**Rule change:** none | check - <enforcer> | prose - <why no check can enforce it>

## Decisions

<!-- Decided items from the issue's "Open decisions" comment, each with its reason. -->

## Review

<!-- The code-reviewer verdict on the exact final diff and its own door call, and any Critical or Required finding the maintainer rejected, with the reason. No findings that bear on security. -->
