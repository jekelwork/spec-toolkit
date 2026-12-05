# Review, approvals and decision records

Reference detail for the pull request rules in [`AGENTS.md`](../AGENTS.md). The hard rules stay there.

## Approvals

- **Approvals are enforced by the branch ruleset** with the count from `[review] required_approvals` in `project-context.toml` (required, with no implicit default; 0 is valid only where the constitution allows a solo project). The constitution sets the count; `required_approvals` mirrors it, and the constitution wins if they differ. GitHub records each review (reviewer, state, reviewed commit, time) on the pull request; nothing is written into spec, plan or task documents.
- **To see who approved a change,** find its pull request (the merge commit names it) and run `gh pr view <n> --json reviews --jq '.reviews[] | "\(.author.login) \(.state) \(.commit.oid[0:7]) \(.submittedAt)"'`. Count only reviews whose state is `APPROVED` and whose author is not the PR author.

## Bootstrap review exception

`AGENTS.md` says that every review finding is relayed to the user. There is an exception for the
bootstrap pull request only (the one the `pull_request` step of `bootstrap.py start` opens, see
[One bootstrap pull request](bootstrap.md#one-bootstrap-pull-request)), so that the user is not
handed a list of findings to decide on a first project brief, constitution and roadmap:

- The agent fixes the review's Critical and Required findings itself through the skills
  (`project-brief` for the brief, `speckit-constitution` for the constitution, `roadmap-write` for
  the roadmap), and in the first
  round also its Optional and Nit findings where feasible, without asking, and reports them in one
  line.
- A second round fixes only Critical and Required findings and drops the rest.
- A finding whose fix would change what the brief, the constitution or the roadmap decides is still
  asked of the user, together in one multi-select question: those decisions stay with the user.
- No other finding is handed to the user to decide (a finding that bears on security goes to the
  user): dropped and FYI findings are counted in the chat and listed in the pull request body. The
  agent writes them, one line each under
  `## Review notes`, to
  `bootstrap-review-notes.md` at the repository root (the only file it writes outside the skills;
  Git ignores it) and passes `--review-notes` to the `pull_request` step. With none of them, there
  is no notes file and no flag.
- `security-auditor` findings are not covered by this exception: Critical and High findings are
  fixed and the others relayed as usual.
- A finding that bears on security is never listed in the review notes or the pull request body: it
  goes only to the user (see "Keeping Track Across Sessions" in `AGENTS.md`).
- The rule that every finding is relayed to the user applies again after the bootstrap, for every
  other pull request.

## Delegated review fixes

When the user explicitly tells the agent to fix review findings without asking (for a change or for
the session), the agent fixes `code-reviewer` findings, within these limits
(fixing work still goes to `tdd-implementer` whenever possible):

- **Critical and Required:** always fixed; re-review until none remain.
- **Optional:** fixed in review rounds 1–3; from round 4 on, left to the user.
- **Nit:** fixed only when clearly useful, and only in rounds 1–2; from round 3 on, left to the
  user.
- An Optional or Nit finding the agent does not fix goes to the issue's
  ["Open decisions" comment](#keeping-the-open-decisions-comment) with a one-line reason, and to
  the pull request body when it opens; nothing is dismissed silently. A finding that bears on
  security goes only to the user, and stays out of issues and pull requests until its fix is merged
  on `main` (see "Keeping Track Across Sessions" in `AGENTS.md`); when unsure whether a finding
  bears on security, treat it as one. A security finding that the constitution's Merge Gates
  require fixed and the maintainer rejects is recorded in the pull request only as rejected, with
  the reason held by the maintainer (see the exception in "Keeping Track Across Sessions" in
  `AGENTS.md`). FYI findings are relayed as usual.
- A finding the agent believes is wrong is shown to the user with its reasoning; a Critical or
  Required one blocks the pull request until the user decides.
- A round is one review of the diff: the first review, then each scoped re-review ("Re-reviewing
  a revised diff" in the `code-review-and-quality` skill), which opens no new Optional or Nit items
  on code it already approved.
- Delegating fixes does not approve commits, pushes or pull requests; they still need the user's
  approval.
- `security-auditor` findings and the bootstrap pull request
  ([Bootstrap review exception](#bootstrap-review-exception)) are not covered.

## Linking the issue in a pull request

For a non-Phase issue branch, the body includes `Closes #<github-issue>`. For a Phase branch it uses `Part of #<phase issue>` instead, because a Phase PR is often partial and a closing keyword would close the Phase on merge. The Phase sync closes a Phase when all its tasks are checked and reopens it when unchecked tasks remain. The PR conventions workflow derives the issue from the validated branch name and adds the right line when it is missing (it leaves a closing keyword the author wrote on a Phase PR alone, because the Phase sync reopens an incomplete Phase).

## Keeping the "Open decisions" comment

- Edit the comment in place. Find its ID and use `gh api -X PATCH repos/{owner}/{repo}/issues/comments/<id> -f body=...`; `gh issue comment --edit-last` works only while it is still your last comment.
- Write one line per item: a label that says what it is (not only "O2" or "items a–i"), its state (open or decided), and a one-line reason or context.
- When a pull request is created, move the decided items into its body; with several PRs per Phase, move only the items decided since the previous one. Then cut the comment down to the items still open; when none are left, delete it.
- A decision that changes the spec or design also goes through the Spec Kit skills when it is decided, before the final review (`speckit-clarify` for the spec, `speckit-plan` for the plan; rerun `speckit-analyze` if `tasks.md` is affected). The PR body still records it with its reason.
- Findings that bear on security never go in the comment or the PR body, and stay out of every issue and pull request until their fix is merged on `main`; see "Keeping Track Across Sessions" in `AGENTS.md`.
