"""The `start` action of the first_sync step: summarize the dry run, start the sync workflow on
GitHub and follow its run (research D5, D19).
"""

import json
import re
import shlex
from types import SimpleNamespace

import bootstrap_first_sync_step
import bootstrap_github
import bootstrap_origin_checks
from bootstrap_repository_reads import update_default_branch_command
import bootstrap_repository_reads
import bootstrap_settings_steps
from bootstrap_start_preview import (
    NO_REF, RefUnreadable, read_branch_tip, read_git_text, repository_head,
)
from bootstrap_start_session import (
    EXIT_ERROR, EXIT_STOPPED, FIRST_SYNC, PreviewLines, StepAction, StepFailed, command_lines,
    output_lines, read_owner_kind,
)
from display_text import printable_text
import display_text
import gh_git
import roadmap_issues

SYNC_WORKFLOW = "sync-roadmap-issues.yml"
SYNC_COMMAND = ["python3", bootstrap_first_sync_step.SYNC_SCRIPT]  # a dry run: `--apply` is never passed
RUN_WAIT = 60  # seconds to wait for the dispatched run to appear
RUN_POLL = 2
FOLLOW_POLL = 5  # seconds between `gh run view` calls while the run is followed
STILL_RUNNING_EVERY = 30  # seconds between the "Still running" progress lines
RUN_LIMIT = "100"  # earlier dispatched runs to remember; far more than one user makes


def origin_mismatch(env, step_id, mismatch):
    """The same check for the first sync, whose dry run reads `remote.origin.url` itself with
    the sync's narrower `ORIGIN_URL`: a stop reason when origin is not in a form that pattern
    reads, or names another repository than `gh` uses; None when they agree. `mismatch` is the
    title for the second case, with `{origin}` and `{target}`."""
    try:
        reason = bootstrap_origin_checks.origin_url_stop(env.root, env.repo(), mismatch)
    except gh_git.CommandError as error:
        raise StepFailed(f"Bootstrap step {step_id} failed: cannot read the origin remote ({error})",
                         EXIT_ERROR) from error
    return reason  # the title is escaped where it is printed


def is_gh_timeout(error):
    """Whether the `gh_git.CommandError` `error` means a `gh` call timed out (`timeout=`), not
    that it failed or that `gh` could not start."""
    return error.returncode is None and " failed: timed out after " in str(error)


def _runs_hint(repo):
    return (f"gh run list --repo {shlex.quote(repo)} --workflow {SYNC_WORKFLOW} "
            "--event workflow_dispatch")


def _follow_hint(repo, run_id):
    return f"gh run watch {run_id} --repo {shlex.quote(repo)} --exit-status"


DRY_RUN_PREFIX = "[dry-run] "
SUB_ISSUE_LINK = re.compile(r"sub-issue of |^(?:parent|move): .* <- ")
# the sync's board lines: `add #5 to project o/3`, `add the roadmap Epic for 001 to project o/3`,
# `add planning issues for 001 to project o/3`, `add provisional Phase 1 for 001 to project o/3
# as Planned`; its `set … Roadmap order …` lines are other changes
BOARD_ITEM = re.compile(r"^add .+ to project \S+/\d+")


def summarize_dry_run(lines):
    """(summary lines, kept lines) of the sync's escaped dry run (research D19): counts of the
    issues to create by kind (the title's prefix up to its first `:`, after dropping a leading
    roadmap ID such as `001 · `), sub-issue links, board items and other changes, from the
    `[dry-run]` lines; and every other line in full, because `[skip]` lines and the like explain
    a block."""
    kinds, links, items, other, kept = {}, 0, 0, 0, []
    for line in lines:
        if not line.startswith(DRY_RUN_PREFIX):
            kept.append(line)
            continue
        message = line[len(DRY_RUN_PREFIX):]
        if message.startswith("create ") and not message.startswith("create label "):
            title = message[len("create "):]
            title = roadmap_issues.strip_phase_title_id(title)
            kind = title.split(":", 1)[0] if ":" in title else "other"
            kinds[kind] = kinds.get(kind, 0) + 1
        elif SUB_ISSUE_LINK.search(message):
            links += 1
        elif BOARD_ITEM.search(message):
            items += 1
        else:
            other += 1
    summary = []
    if kinds:
        by_kind = ", ".join(f"{count} {kind}" for kind, count in kinds.items())
        total = sum(kinds.values())
        summary.append(f"Will create {total} {'issue' if total == 1 else 'issues'} ({by_kind})")
    summary.extend(f"{count} {name if count == 1 else name + 's'}" for count, name in (
        (links, "sub-issue link"), (items, "board item"), (other, "other change")) if count)
    return summary, kept


class FirstSyncAction(StepAction):
    """The preview summarizes the local dry run; the confirmed action dispatches the apply
    (D5, D19)."""

    def stop(self, env, step):
        """HEAD must be the default tip and the paths the workflow reads (`SYNC_INPUT_PATHS`:
        the roadmap, the specs, the sync's code, the workflow and its local actions) clean: the
        dispatched workflow reads what is on GitHub, so the preview must read the same."""
        default = env.default_branch
        try:
            tip = read_branch_tip(env, default, strict=True)
            head = read_git_text(env, "rev-parse", "HEAD")
            status = gh_git.run_git("status", "--porcelain", "-z", "--untracked-files=all", "--",
                                    *bootstrap_first_sync_step.SYNC_INPUT_PATHS, cwd=env.root).stdout
        except RefUnreadable as error:
            raise StepFailed(f"Bootstrap step {FIRST_SYNC} failed: {error}", EXIT_ERROR) from error
        except gh_git.CommandError as error:
            raise StepFailed(
                f"Bootstrap step {FIRST_SYNC} failed: cannot read the working tree state ({error})",
                EXIT_ERROR) from error
        if tip == NO_REF:
            raise StepFailed(
                f"Bootstrap step {FIRST_SYNC} failed: cannot read the tip of {default} (not found)",
                EXIT_ERROR)
        reason = self._other_repository(env)
        if reason:
            return reason
        if head != tip:
            return {"title": f"this checkout is not at the tip of {default}",
                    "text": "The sync reads exactly what is on GitHub: update this checkout.",
                    "command": update_default_branch_command(default)}
        dirty = sorted(set(bootstrap_repository_reads.changed_paths(status)))
        if dirty:
            return {"title": f"{', '.join(dirty)} "
                             f"{'have' if len(dirty) > 1 else 'has'} uncommitted changes",
                    "text": "Commit or stash these paths first, then run start again.",
                    "command": "git status -- " + " ".join(bootstrap_first_sync_step.SYNC_INPUT_PATHS)}
        return None

    def _other_repository(self, env):
        """A stop reason when the dry run (which reads `remote.origin.url`, like the sync's
        `origin_repo`) and the dispatch (`env.repo()`) would use different repositories."""
        return origin_mismatch(env, FIRST_SYNC, bootstrap_origin_checks.MISMATCH_SYNC)

    def _dry_run(self, env):
        """(exit code, stdout lines, stderr lines, argv, board note) of the sync's dry run,
        raw (the caller escapes the lines where it prints them); only the note is escaped already. The note says why the board is not covered when its credential is unreadable."""
        # the first sync runs after the merge, on the default tip: the local file is the merged one
        local_context = bootstrap_repository_reads.RepositoryContext(None, False, None)
        if bootstrap_repository_reads.board_state(env.root, local_context) is False:
            skip, note = True, None  # no board: no credential or owner read, no board note
        else:
            credential = bootstrap_settings_steps.detect_board_credential(
                env.repo(), owner_type=read_owner_kind(env, env.repo().split("/", 1)[0]))
            skip = credential.state != "done"
            details = getattr(credential, "details", None) or {}
            app_on_personal = (details.get("owner_type") == "User"
                               and set(bootstrap_github.APP_SECRETS)
                               <= set(details.get("secrets", ())))
            note = (f"Board changes are not previewed: {printable_text(credential.title)}"
                    if credential.state == "not_checked" or app_on_personal else None)
        argv = SYNC_COMMAND + (["--skip-project"] if skip else [])
        try:
            done = bootstrap_repository_reads.run_python_script(argv, env.root)
        except gh_git.CommandError as error:  # the command could not be started
            done = SimpleNamespace(returncode=None, stdout="", stderr=str(error))
        return (done.returncode, output_lines(done.stdout or ""), output_lines(done.stderr or ""), argv, note)

    def explain(self, env, step):
        """The engine's action names a failed dry run in one line; show the output it refers
        to ("named above"), escaped. It prints only and never fails: whatever goes wrong here,
        the check's own message and the exit code stay. A repository mismatch is printed because
        the engine does not know of it; the other stops (off the tip, dirty) it already names,
        and then the dry run is not offered."""
        if step.get("state") != "todo":
            return
        try:
            other = self._other_repository(env)
            if other is not None:
                env.out(printable_text(other["title"]))
                env.out(f"  {printable_text(other['text'])}")
                for line in command_lines(other.get("command")):
                    env.out(line)
                return
            if self.stop(env, step) is not None:
                return
            code, stdout, stderr, _, _ = self._dry_run(env)
        except (StepFailed, gh_git.CommandError, ValueError):
            return
        if code == 0:
            return
        for line in stdout:
            env.out(printable_text(line))
        for line in stderr:
            env.err(printable_text(line))

    def preview(self, env, step, candidate=None):
        code, stdout, stderr, _, note = self._dry_run(env)
        if code != 0:
            for line in stdout:
                env.out(printable_text(line))
            advice = ("fix the roadmap entries named above"
                      if any(bootstrap_first_sync_step.BLOCKED_OUTPUT in line for line in stdout)
                      else "the preview failed" + (
                          f" (exit code {code})" if code is not None else ""))
            raise StepFailed(
                f"Bootstrap step {FIRST_SYNC}: {advice}; no apply is offered"
                + "".join(f"\n{line}" for line in stderr), EXIT_STOPPED)
        shown = env.session.setdefault(FIRST_SYNC, set())
        if tuple(stderr) not in shown:  # a terminal run previews twice; warn once
            shown.add(tuple(stderr))
            for line in stderr:  # the sync's own warnings: shown, never part of the digest
                env.progress(printable_text(line))
        workflow = (f"Will start the {SYNC_WORKFLOW} workflow on GitHub with apply=true and "
                    "follow the run.")
        head = [*repository_head(env), *([note] if note else [])]
        escaped = [printable_text(line) for line in stdout]
        summary, kept = summarize_dry_run(escaped)
        full = getattr(env.args, "full_dry_run", False)
        lines = PreviewLines([*head, *summary, *(escaped if full else kept), workflow])
        # the digest covers the whole dry run, with or without --full-dry-run (D19)
        lines.digest_lines = [*head, *escaped, workflow]
        return lines

    def _run_ids(self, env, repo, login):
        """The IDs of the sync workflow's dispatched runs by `login`; ValueError, KeyError or
        TypeError when the listing is not what `gh run list --json databaseId` prints."""
        runs = json.loads(gh_git.run_gh(
            "run", "list", "--repo", repo, "--workflow", SYNC_WORKFLOW,
            "--event", "workflow_dispatch", "--user", login, "--limit", RUN_LIMIT,
            "--json", "databaseId").stdout)
        return {int(run["databaseId"]) for run in runs}

    def _find_run(self, env, repo, login, known):
        """The newest run that was not in `known` (the IDs before the dispatch): no clock
        comparison with GitHub's timestamps is involved. Waits up to `RUN_WAIT` seconds."""
        # Run IDs only grow, so a new run is above every known one; an older ID that was not in
        # the baseline (a run deleted meanwhile, one past the listing's limit) is not ours.
        newest = max(known, default=0)
        deadline = env.clock() + RUN_WAIT
        while True:
            new = {found for found in self._run_ids(env, repo, login) if found > newest}
            if new:
                return max(new)
            if env.clock() >= deadline:
                raise ValueError(f"the run did not appear within {RUN_WAIT} seconds")
            env.sleep(RUN_POLL)

    def _view(self, env, repo, run_id, timeout=None):
        """The run's `{status, conclusion, url}` from `gh run view`; ValueError, KeyError,
        TypeError or AttributeError when it is not what `--json` prints. A view that does not
        answer within `timeout` seconds counts as still running."""
        try:
            text = gh_git.run_gh("run", "view", str(run_id), "--repo", repo,
                                 "--json", "status,conclusion,url", cwd=env.root,
                                 timeout=timeout).stdout
        except gh_git.CommandError as error:
            if not is_gh_timeout(error):
                raise
            return "in_progress", None, None
        shown = json.loads(text)
        return shown["status"], shown.get("conclusion"), shown.get("url")

    def _follow(self, env, repo, run_id):
        """Poll the run until it completes, with a progress line about every 30 seconds
        (the injected clock, so tests never wait); CommandError or ValueError on a failure."""
        started = last = env.clock()
        announced = linked = False  # the run announced; its URL printed
        while True:
            # a view ends a second before the next heartbeat is due (but gets at least one second)
            status, conclusion, url = self._view(
                env, repo, run_id, max(1, last + STILL_RUNNING_EVERY - 1 - env.clock()))
            if not announced or (url and not linked):
                # the run once it is found, and its URL once, as soon as a view returns it
                env.progress(f"Run {run_id}: {printable_text(str(url))}" if url
                             else f"Run {run_id}")
                announced, linked = True, bool(url)
                last = env.clock()
            if status == "completed":
                if conclusion != "success":
                    raise ValueError(f"its conclusion was {display_text.quoted_line(conclusion)}"
                                     if conclusion else "it finished without a conclusion")
                return
            now = env.clock()
            # print when the next look (one poll plus a view) would pass the limit; a view is cut
            # off at the limit, so one second of slack is enough
            if now - last + FOLLOW_POLL + 1 > STILL_RUNNING_EVERY:
                last = now
                minutes, seconds = divmod(int(now - started), 60)
                env.progress(f"Still running ({minutes} min {seconds} s)…")
            env.sleep(FOLLOW_POLL)

    def perform(self, env, step, candidate=None):
        repo = env.repo()
        try:  # nothing is dispatched yet: a plain failure
            login = gh_git.run_gh("api", "user", "--jq", ".login").stdout.strip()
            known = self._run_ids(env, repo, login)
        except (gh_git.CommandError, ValueError, KeyError, TypeError) as error:
            raise StepFailed(f"Bootstrap step {FIRST_SYNC} failed: {display_text.inline_text(error)}",
                             EXIT_ERROR) from error
        env.progress("Starting the sync workflow on GitHub…")
        try:
            gh_git.run_gh("workflow", "run", SYNC_WORKFLOW, "--repo", repo, "-f", "apply=true",
                          cwd=env.root)
        except gh_git.CommandError as error:
            raise StepFailed(f"Bootstrap step {FIRST_SYNC} failed: {display_text.inline_text(error)}",
                             EXIT_ERROR) from error
        env.progress(f"Waiting for GitHub to start the run (up to {RUN_WAIT} s)…")
        try:  # from here on the apply is running on GitHub
            run_id = self._find_run(env, repo, login, known)
        except KeyboardInterrupt:
            env.err("Interrupted: the apply was dispatched; do not rerun start until it "
                    f"finishes. Find the run with `{_runs_hint(repo)}`.")
            raise
        except (gh_git.CommandError, ValueError, KeyError, TypeError) as error:
            raise StepFailed(
                f"Bootstrap step {FIRST_SYNC} failed: the apply was dispatched; do not rerun start until it "
                f"finishes ({display_text.inline_text(error)}); find the run with `{_runs_hint(repo)}`",
                EXIT_ERROR) from error
        try:
            self._follow(env, repo, run_id)
        except KeyboardInterrupt:
            env.err("Interrupted: the run continues on GitHub. Follow it with "
                    f"`{_follow_hint(repo, run_id)}`.")
            raise
        except (gh_git.CommandError, ValueError, KeyError, TypeError,
                AttributeError) as error:
            raise StepFailed(
                f"Bootstrap step {FIRST_SYNC} failed: run {run_id} did not succeed or could not be watched "
                f"({display_text.inline_text(error)}); follow it with `{_follow_hint(repo, run_id)}`",
                EXIT_ERROR) from error
        return f"The sync run {run_id} succeeded"
