"""The state of the first roadmap sync: whether every planned roadmap entry has its issues."""

import bootstrap_check
from bootstrap_origin_checks import MISMATCH_SYNC, origin_url_stop
from bootstrap_repository_reads import (
    changed_paths, read_file, run_python_script, update_default_branch_command,
)
from bootstrap_steps import (
    CHECK_COMMAND, CONTEXT_FILE, SYNC_DOC, make_action, make_step, not_checked_step,
)
import gh_git
import roadmap_issues
import sync_roadmap_issues
import sync_task_issues

SYNC_SCRIPT = "scripts/sync_roadmap_issues.py"
# What the dispatched workflow reads from GitHub: the roadmap, the specs, the sync's code, the
# workflow itself and the local actions its credential steps use, the board settings
# (`project-context.toml`) and the constitution (the bootstrap state,
# `project_context.bootstrap_state`). A local dry run only equals it when these are committed. Nothing else in `.specify/` or the repository root is read by the run.
SYNC_INPUT_PATHS = ("ROADMAP.md", "specs/", "scripts/", ".github/workflows/",
                    ".github/actions/", CONTEXT_FILE, ".specify/memory/constitution.md")
BLOCKED_OUTPUT = "Roadmap sync left blocked entries unchanged"


NO_PENDING = {"pending_changes": None}  # the dry run did not run: nothing is known to be pending


def detect_first_sync(root, repo, ctx, skip_project=False, check_origin=False):
    """Every `planned` roadmap entry has its Epic, planning issue and Phase 1 issue (research D5).

    The lookups reuse the sync's own code, which ends the process on bad input; that is caught
    here and becomes `not_checked`. `skip_project` mirrors a missing board credential in the dry
    run behind `details.pending_changes`, which is information only. With `check_origin`, a step
    that would be performable is not when `start` would stop on the `origin` URL (`origin_url_stop`);
    a step that is done also skips the informational dry run when `start` would stop on origin
    (an unreadable origin then leaves it done with `pending_changes` None).
    """
    if ctx.bootstrap_merged is None:
        return not_checked_step("first_sync", "the default branch could not be read", SYNC_DOC,
                                details=dict(NO_PENDING))
    if not ctx.bootstrap_merged:
        return make_step(
            "first_sync", "todo", "The first sync waits for the bootstrap to be merged",
            action=make_action("Merge the bootstrap pull request first (the merge step).", None,
                               SYNC_DOC), details=dict(NO_PENDING))
    try:
        return _first_sync_step(root, repo, ctx, skip_project, check_origin)
    except SystemExit as error:
        message = error.code if isinstance(error.code, str) else f"exit code {error.code}"
        return not_checked_step("first_sync", bootstrap_check.first_line(message), SYNC_DOC,
                                details=dict(NO_PENDING))
    except (gh_git.CommandError, ValueError) as error:  # incl. JSONDecodeError
        return not_checked_step("first_sync", bootstrap_check.first_line(error), SYNC_DOC,
                                details=dict(NO_PENDING))


def _missing_issues(repo, text):
    """{roadmap ID: [what is missing]} for every planned entry, by the sync's own lookups."""
    entries = roadmap_issues.parse_roadmap(text)
    planned = [entry for entry in entries.values() if entry["status"] == "planned"]
    if not planned:
        return {}, 0
    issues = sync_task_issues.load_issues(f"repos/{repo}")
    missing = {}
    for entry in planned:
        epic, planning = roadmap_issues.index_roadmap_issues(issues, entry["id"])
        phase1 = sync_roadmap_issues.find_phase1(issues, roadmap_issues.feature_path(entry))
        lacking = [name for name, found in (
            ("Epic", epic), ("planning issue", planning.get("spec-plan")),
            ("Phase 1", phase1)) if not found]
        if lacking:
            missing[entry["id"]] = lacking
    return missing, len(planned)


def _first_sync_step(root, repo, ctx, skip_project, check_origin=False):
    text = read_file(repo, ctx.default_branch, "ROADMAP.md", raw=True)
    if text is None:
        return not_checked_step("first_sync", f"ROADMAP.md was not found on {ctx.default_branch}",
                                SYNC_DOC, details=dict(NO_PENDING))
    missing, planned = _missing_issues(repo, text)
    # the preview must read what the dispatched workflow will check out (D5)
    head = gh_git.run_git("rev-parse", "HEAD", cwd=root).stdout.strip()
    dirty = changed_paths(gh_git.run_git(
        "status", "--porcelain", "-z", "--", *SYNC_INPUT_PATHS, cwd=root).stdout)
    on_tip = ctx.default_tip is not None and head == ctx.default_tip
    pending, dry_error, origin_reason = None, None, None
    skip_dry_run = False
    if check_origin and on_tip and not dirty:
        # as `start` does: a bad origin never runs the sync, whose own error would show the URL
        try:
            origin_reason = origin_url_stop(root, repo, MISMATCH_SYNC)
        except gh_git.CommandError:
            if missing:
                raise
            skip_dry_run = True  # done: only the informational dry run is skipped
    if on_tip and not dirty and not origin_reason and not skip_dry_run:
        argv = ["python3", SYNC_SCRIPT] + (["--skip-project"] if skip_project else [])
        try:
            output = run_python_script(argv, root, check=True).stdout
            pending = sum(1 for line in output.splitlines() if line.startswith("[dry-run]"))
        except gh_git.CommandError as error:
            # the sync prints its blocked-entry report to stdout, so read both streams
            streams = f"{error.stdout or ''}\n{error}".strip()
            blocked = next((line for line in streams.splitlines() if BLOCKED_OUTPUT in line), None)
            shown = blocked or bootstrap_check.first_line(
                str(error).strip() or streams or "the dry run failed")
            dry_error = (f"{shown} (exit code {error.returncode})"
                         if error.returncode is not None else shown)
    details = {"pending_changes": pending}
    if not missing:
        title = (f"All {planned} planned roadmap entries have their issues" if planned
                 else "No planned roadmap entries: nothing to sync yet")
        return make_step("first_sync", "done", title, details=details)
    count = len(missing)
    title = (f"{count} planned roadmap {'entry lacks' if count == 1 else 'entries lack'} issues: "
             + "; ".join(f"{roadmap_id} ({', '.join(names)})"
                       for roadmap_id, names in missing.items()))
    default = ctx.default_branch
    if ctx.default_tip is None:
        step_action = make_action(
            f"The tip of {default} could not be read: run the check again.", CHECK_COMMAND, SYNC_DOC)
    elif not on_tip:
        step_action = make_action(
            f"Check out the tip of {default}: the sync reads exactly what is on GitHub.",
            update_default_branch_command(default), SYNC_DOC)
    elif dirty:
        step_action = make_action(f"Commit or stash these paths first: {', '.join(dirty)}.", None,
                                  SYNC_DOC)
    elif dry_error and BLOCKED_OUTPUT in dry_error:
        step_action = make_action(
            f"The dry run found blocked entries: fix the roadmap entries named above. "
            f"({bootstrap_check.first_line(dry_error)})", None, SYNC_DOC)
    elif dry_error:
        step_action = make_action(f"The preview failed, so no apply is offered: {dry_error}", None,
                                  SYNC_DOC)
    else:
        step_action = make_action("Preview the sync, then apply it.", None, SYNC_DOC)
    if origin_reason:
        return make_step("first_sync", "todo", f"{title}; {origin_reason['title']}",
                         action=make_action(origin_reason["text"], origin_reason["command"],
                                            SYNC_DOC), details=details)
    performable = on_tip and not dirty and dry_error is None
    return make_step("first_sync", "todo", title, performable=performable,
                     action=step_action, details=details)
