"""The state of the bootstrap steps done on the local checkout: prerequisites, bootstrap issue,
project context, project brief, constitution and roadmap.
"""

import json
import re
import shlex

import agent_setup
import bootstrap_check
from bootstrap_origin_checks import MISMATCH_ISSUE, origin_stop, stopped_step
from bootstrap_repository_reads import (
    RepositoryContext, board_state, other_changes, read_local_context, read_valid_context,
)
from bootstrap_steps import (
    BOOTSTRAP_MARKER, BRANCH_PATTERN, BRIEF_FILE, CONSTITUTION_DOC, CONTEXT_DOC, ISSUE_DOC,
    PROJECT_BRIEF_DOC, ROADMAP_DOC, make_action, make_step, not_checked_step,
)
import gh_git
import project_context

def project_scope(auth_output):
    """`listed`, `missing` or `not_readable` from the "Token scopes" line of `gh auth status`."""
    line = next((l for l in auth_output.splitlines() if "Token scopes:" in l), "")
    scopes = re.findall(r"'([^']+)'", line)
    if not scopes:
        return "not_readable"
    return "listed" if "project" in scopes else "missing"


def saved_agent_tools(root):
    """The saved `agent-setup.tools` names: known ones in `AGENT_TOOLS` order, then unknown ones in
    saved order, duplicates dropped; None when unset (research D17). A local git read, no GitHub call."""
    saved = agent_setup.configured_names(root)
    if not saved:
        return None
    known = [name for name in agent_setup.AGENT_TOOLS if name in saved]
    unknown = [name for name in dict.fromkeys(saved) if name not in agent_setup.AGENT_TOOLS]
    return known + unknown


def detect_prerequisites(root):
    """`gh` is logged in, has the `project` scope when readable and a board is on (a missing scope
    is only a note without one), and agent files are current (D10)."""
    doc = "docs/bootstrap.md#prerequisites"
    tools = saved_agent_tools(root)
    try:
        output = gh_git.run_gh("auth", "status", "--active", "--hostname", "github.com").stdout
    except gh_git.CommandError as error:
        if bootstrap_check.gh_too_old(error):
            return make_step(
                "prerequisites", "todo",
                f"gh 2.40 or newer is needed: {bootstrap_check.first_line(error)}",
                action=make_action("Upgrade gh to 2.40 or newer.", None, doc),
                details={"agent_tools": tools})
        return make_step(
            "prerequisites", "todo",
            f"gh is not installed or not logged in: {bootstrap_check.first_line(error)}",
            action=make_action("Install gh and log in.", "gh auth login", doc),
            details={"agent_tools": tools})
    scope = project_scope(output)
    details = {"project_scope": scope, "agent_tools": tools}
    scope_note = ""
    if scope == "missing":
        # the scope is for the board only: it blocks when the board is on, and is a note otherwise
        if board_state(root, RepositoryContext(None, False, None)):
            return make_step(
                "prerequisites", "todo", "The gh login lacks the project scope",
                action=make_action("Add the project scope to the gh login.",
                                   "gh auth refresh -s project", doc), details=details)
        scope_note = "; the project scope is missing, needed only for a Projects board"
    try:
        agents = bootstrap_check.check_agents(root)
    except (gh_git.CommandError, ValueError, OSError) as error:
        # `gh` itself answered, so the GitHub steps still run; keep `project_scope` in details
        return not_checked_step("prerequisites", bootstrap_check.first_line(error), doc,
                                details=details)
    if agents.mark != bootstrap_check.OK:
        # sync only fixes missing or outdated files; other problems need a look first
        command = ("python3 scripts/agent_setup.py sync" if agents.fixable_by_sync
                   else "python3 scripts/agent_setup.py check")
        return make_step(
            "prerequisites", "todo", agents.title,
            action=make_action(f"{agents.next_action[:1].upper()}{agents.next_action[1:]}.",
                               command, doc), details=details)
    return make_step("prerequisites", "done",
                     f"gh is logged in and agent files are up to date{scope_note}",
                     details=details)


def issue_candidates(root, repo):
    """Open bootstrap issues as `{number, title, branch}` (research D3), and the current branch."""
    login = gh_git.run_gh("api", "user", "--jq", ".login").stdout.strip()
    issues = json.loads(gh_git.run_gh(
        "issue", "list", "--repo", repo, "--state", "open", "--limit", "1000",
        "--json", "number,title,body,author").stdout)
    current = gh_git.run_git("branch", "--show-current", cwd=root).stdout.strip()
    local = gh_git.run_git("branch", "--format=%(refname:short)", cwd=root).stdout.split()
    remote = gh_git.run_gh("api", "--paginate", f"repos/{repo}/branches",
                           "--jq", ".[].name").stdout.split()
    branches = {}
    for name in [current, *local, *remote]:
        match = BRANCH_PATTERN.match(name)
        if match:
            branches.setdefault(int(match.group(1)), []).append(name)
    candidates = []
    for item in sorted(issues, key=lambda entry: entry["number"]):
        number = item["number"]
        own_marker = (BOOTSTRAP_MARKER in (item.get("body") or "")
                      and (item.get("author") or {}).get("login") == login)
        if not own_marker and number not in branches:
            continue
        names = branches.get(number, [])
        branch = current if current in names else (names[0] if names else None)
        candidates.append({"number": number, "title": item["title"], "branch": branch})
    return candidates, current, set(local)


def detect_bootstrap_issue(root, repo, ctx, origin=None):
    """Which bootstrap issue the engine would use, and whether its branch is checked out (D3)."""
    if ctx.bootstrap_merged:
        return make_step("bootstrap_issue", "done",
                         f"Bootstrap is on {ctx.default_branch}; the issue no longer matters")
    try:
        candidates, current, local = issue_candidates(root, repo)
        tracked, untracked = other_changes(root)
    except (gh_git.CommandError, ValueError, KeyError, TypeError) as error:
        return make_step("bootstrap_issue", "not_checked",
                         f"Bootstrap issue could not be checked: {bootstrap_check.first_line(error)}",
                         action=make_action("Fix the cause, then run the check again.",
                                            "python3 scripts/bootstrap.py check", ISSUE_DOC))
    details = {"candidates": candidates}
    checked_out = [found for found in candidates if found["branch"] == current]
    if len(checked_out) == 1:  # the checked-out branch is the choice, whatever else is open
        return make_step("bootstrap_issue", "done",
                         f"Bootstrap issue #{checked_out[0]['number']} is checked out",
                         details=details)
    # without a default branch there is nothing to cut the new branch from
    performable = not tracked and ctx.default_branch is not None
    if len(candidates) > 1:
        title = f"{len(candidates)} bootstrap issues found; choose one"
        step_action = make_action("Choose the issue to use: start --confirm bootstrap_issue@<digest> "
                                  "--issue <number>.", doc=ISSUE_DOC)
    elif not candidates:
        title = "No bootstrap issue yet"
        step_action = make_action("Create the bootstrap issue and its branch.", doc=ISSUE_DOC)
    else:
        found = candidates[0]
        number, branch = found["number"], found["branch"]
        title = f"Bootstrap issue #{number} found"
        if branch is None:
            name = f"{number}-chore-bootstrap"
            base = shlex.quote(ctx.default_branch) if ctx.default_branch is not None else None
            command = (f"gh issue develop {number} --base {base} --name {name} "
                       "--checkout" if base is not None else None)
            step_action = make_action(f"Create the branch for issue #{number}.", command, ISSUE_DOC)
        elif branch in local:
            step_action = make_action(f"Check out {branch}.",
                                      f"git switch {shlex.quote(branch)}", ISSUE_DOC)
        else:
            quoted = shlex.quote(branch)
            step_action = make_action(f"Fetch and check out {branch}.",
                                      f"git fetch origin {quoted} && git switch {quoted}", ISSUE_DOC)
    if tracked:
        title = f"{title}; changed tracked files: {', '.join(tracked)}"
        step_action = make_action(f"Commit, stash or revert the changes to {', '.join(tracked)}, "
                                  "then run start again.", doc=ISSUE_DOC)
    if untracked:
        title = (f"{title}; untracked files, carried over and not committed: "
                 f"{', '.join(untracked)}")
    reason = origin_stop(origin, repo, MISMATCH_ISSUE) if performable else None
    if reason:  # `start --confirm` stops here too
        return stopped_step("bootstrap_issue", title, reason, ISSUE_DOC, details)
    return make_step("bootstrap_issue", "todo", title, performable=performable,
                     action=step_action, details=details)


def _approvals(root, ctx):
    """The approval count: the default branch's file once merged, else the local one."""
    config = read_valid_context(root, ctx)
    return None if config is None else project_context.required_approvals(config)


def detect_project_context(root, ctx, warning):
    """project-context.toml, plus the ruleset warning for a private repository (D2, D14).

    `warning` is the run's one `ruleset_warning`, shared with `github_settings`.
    """
    step = _project_context_step(root, ctx)
    if warning:
        step.details["ruleset_warning"] = warning
    return step


def _project_context_step(root, ctx):
    """project-context.toml: the default branch's file once merged, else the local one (D2)."""
    if ctx.bootstrap_merged:
        if ctx.context_text is None:
            return make_step("project_context", "not_checked",
                             "project-context.toml could not be read on "
                             f"{ctx.default_branch}: {ctx.error or 'no content'}",
                             action=make_action("Fix the cause, then run the check again.",
                                                "python3 scripts/bootstrap.py check", CONTEXT_DOC))
        try:
            project_context.parse_context(ctx.context_text)
        except ValueError as error:
            return make_step(
                "project_context", "todo",
                f"project-context.toml on {ctx.default_branch} is invalid: "
                f"{bootstrap_check.first_line(error)}",
                action=make_action("Fix project-context.toml in a pull request.", doc=CONTEXT_DOC))
        return make_step("project_context", "done", "project-context.toml is valid")
    local, problem = read_local_context(root)
    if local is not None:
        return make_step("project_context", "done", "project-context.toml is valid")
    if problem is None:
        return make_step(
            "project_context", "todo", "project-context.toml is missing", performable=True,
            action=make_action("Create project-context.toml.", doc=CONTEXT_DOC))
    return make_step(
        "project_context", "todo", f"project-context.toml is invalid: {problem}",
        action=make_action("Fix project-context.toml; start never overwrites it.", doc=CONTEXT_DOC))


def detect_project_brief(root, ctx):
    """The project brief; done once bootstrap is merged, or when the constitution already exists
    (a bootstrap that got past this point before the brief existed; research D2)."""
    if ctx.bootstrap_merged:
        return make_step("project_brief", "done",
                         "Project brief exists or is not needed (bootstrap is merged)")
    if (root / BRIEF_FILE).is_file():
        return make_step("project_brief", "done", "Project brief exists")
    if (root / bootstrap_check.CONSTITUTION_PATH).is_file():
        return make_step("project_brief", "done",
                         "Project brief not needed: the constitution exists")
    return make_step(
        "project_brief", "todo", f"Project brief is missing ({BRIEF_FILE})",
        action=make_action("Run the project-brief skill in your coding agent to answer the project "
                           "questions.", doc=PROJECT_BRIEF_DOC))


def detect_constitution(root, ctx):
    """The constitution file; done once bootstrap is merged (D2)."""
    count = _approvals(root, ctx)
    details = {"required_approvals": count}
    if ctx.bootstrap_merged or (root / bootstrap_check.CONSTITUTION_PATH).is_file():
        return make_step("constitution", "done", "Constitution exists", details=details)
    given = f", giving it the approval count ({count})" if count is not None else ""
    return make_step(
        "constitution", "todo", f"Constitution is missing ({bootstrap_check.CONSTITUTION_PATH})",
        action=make_action(f"Run the speckit-constitution skill{given}.", doc=CONSTITUTION_DOC),
        details=details)


def detect_roadmap(root, ctx):
    """ROADMAP.md; done once bootstrap is merged (D2)."""
    if ctx.bootstrap_merged:
        return make_step("roadmap", "done", "ROADMAP.md is on the default branch")
    local = bootstrap_check.check_roadmap_step(root)
    if local.mark == bootstrap_check.OK:
        return make_step("roadmap", "done", local.title)
    return make_step("roadmap", "todo", local.title,
                     action=make_action("Run the roadmap-write skill.", doc=ROADMAP_DOC))
