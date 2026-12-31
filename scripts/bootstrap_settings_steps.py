"""The state of the bootstrap steps done on GitHub's settings: the repository settings, the board
credential and the board workflows.
"""

from dataclasses import replace
import json
import shlex

import bootstrap_check
import bootstrap_github
from bootstrap_repository_reads import read_board_context
from bootstrap_steps import CONTEXT_DOC, CONTEXT_FILE, SETTINGS_DOC, make_action, make_step
import gh_git
import project_context

def ruleset_warning(repo):
    """Why rulesets may not work on a private repository, else None (research D14).

    Read-only: the visibility, then the same rulesets GET `github` uses. A refusal goes through
    `denied_hint`; a 404 or any other error is only "could not confirm".
    """
    try:
        visibility = json.loads(
            gh_git.run_gh("repo", "view", repo, "--json", "visibility").stdout)
        private = str(visibility.get("visibility", "")).upper() == "PRIVATE"
    except (gh_git.CommandError, ValueError, AttributeError):
        return None
    if not private:
        return None
    try:
        gh_git.run_gh("api", f"repos/{repo}/rulesets?includes_parents=false&per_page=100")
    except gh_git.CommandError as error:
        if "HTTP 403" in error.stderr:
            return bootstrap_github.denied_hint(error)
        return ("could not confirm that rulesets are available: "
                f"{bootstrap_check.first_line(error)}")
    return None


def detect_github_settings(root, repo, ctx, warning):
    """Labels, board, views, ruleset, fork approval and Actions policy against
    `project-context.toml` (D2, D14).

    The approval count comes from the default branch's file once bootstrap is merged, so an
    outdated checkout cannot change the result. `warning` is the run's one `ruleset_warning`.
    """
    details = {}
    if warning:
        details["ruleset_warning"] = warning
    def not_checked(error, doc):
        return make_step(
            "github_settings", "not_checked",
            f"GitHub settings could not be checked: {bootstrap_check.first_line(error)}",
            details=details,
            action=make_action("Fix the cause, then run the check again.",
                               "python3 scripts/bootstrap.py github --check", doc))

    # A context that will not load points at its own docs; any failure while comparing with
    # GitHub (refused rulesets, a missing repository, unexpected output) points at the settings.
    try:
        if ctx.bootstrap_merged:
            if ctx.context_text is None:
                raise ValueError("Could not read the project context: "
                                 f"{ctx.error or 'project-context.toml is not readable'}")
            context = project_context.parse_context(ctx.context_text)
        else:
            path = root / CONTEXT_FILE
            if not path.is_file():
                raise ValueError("project-context.toml is missing")
            context = project_context.load_context(path)
    except (ValueError, OSError, KeyError) as error:
        return not_checked(error, CONTEXT_DOC)
    try:
        plan, _ = bootstrap_github.plan_settings(repo, context)
    except (gh_git.CommandError, ValueError, OSError, KeyError) as error:
        return not_checked(error, SETTINGS_DOC)
    if plan.lines:
        changes = len(plan.lines) + len(plan.warnings)
        title = f"GitHub settings differ ({changes} change(s))"
        if plan.warnings:
            title = (f"GitHub settings differ ({changes} change(s), "
                     f"{len(plan.warnings)} to decide)")
        return make_step(
            "github_settings", "todo", title,
            performable=True, details=details,
            action=make_action("Preview the changes, then apply them.",
                               "python3 scripts/bootstrap.py github", SETTINGS_DOC))
    if plan.warnings:
        return make_step(
            "github_settings", "todo",
            f"GitHub settings differ ({len(plan.warnings)} to decide)",
            details=details,
            action=make_action("The ruleset is stricter than project-context.toml: preview with "
                               "`python3 scripts/bootstrap.py github --allow-weaken`, then decide "
                               "whether to apply with `--apply --allow-weaken` or raise "
                               "required_approvals.",
                               "python3 scripts/bootstrap.py github --allow-weaken",
                               SETTINGS_DOC))
    checked = ("labels, board, views, ruleset, fork approval, Actions policy"
               if "github_project" in context
               else "labels, ruleset, fork approval, Actions policy")
    return make_step("github_settings", "done", f"GitHub settings match ({checked})",
                     details=details)


CREDENTIALS_DOC = bootstrap_github.CREDENTIALS_GUIDE
WORKFLOW_PR_LINKED = "Pull request linked to issue"


APP_SETUP = ("Create the board's GitHub App from the link in details, or, if your organization "
             "already has it, add this repository to its installation. Then set its two secrets "
             "in a separate terminal: the App ID command below, and the key command with the "
             "downloaded key file's path added at the end.")
REVOKE_TOKEN = ("revoke the token on GitHub (Settings, Developer settings, Personal access "
                f"tokens), then delete the {bootstrap_github.TOKEN_SECRET} secret")
UNKNOWN_OWNER_HINT = ("On an organization, a GitHub App is the safer choice (see the doc link); "
                      "the classic token is for a personal account.")
APP_ON_PERSONAL = "a GitHub App cannot reach a board owned by a personal account"


def detect_board_credential(repo, owner_type=None, project_name=""):
    """Which board credential is configured, from secret names only (FR-008, research D6).

    Non-blocking: not configured is `optional`. Values are never read, and `details.secrets`
    lists only the names of the toolkit's own credential secrets. `owner_type` (`Organization`,
    `User`, or None when unread) makes it recommend the GitHub App where one can work (research
    D4, contracts/credential-output.md); unread keeps today's text.
    """
    found = bootstrap_github.read_credential_secrets(repo)
    if found.error:
        return make_step(
            "board_credential", "not_checked",
            "Board credential could not be checked: cannot read secret names "
            f"({bootstrap_check.first_line(found.error)})",
            action=make_action("Fix the cause, then run the check again.",
                               "python3 scripts/bootstrap.py check", CREDENTIALS_DOC))
    # a personal account has no organization secrets, so it never carries this qualifier
    unchecked = ("" if found.organization_checked or owner_type == "User"
                 else "organization secrets not checked")
    note = f" ({unchecked})" if unchecked else ""
    kind, apps = bootstrap_github.classify_credential(found.names)
    token = bootstrap_github.TOKEN_SECRET
    quoted = shlex.quote(repo)
    owner_details = ({"owner_type": owner_type, "recommended": "app" if owner_type ==
                      "Organization" else "token"} if owner_type else {})

    def delete(name):
        return f"gh secret delete {name} -R {quoted}"

    if kind == "app":
        details = {"secrets": list(found.names), **owner_details}
        if owner_type == "User":
            return make_step(
                "board_credential", "optional",
                f"Board credential: GitHub App configured, but it cannot reach a board owned by "
                f"a personal account{note}",
                action=make_action(
                    "Board sync fails while the App secrets are set, because they take "
                    "precedence over a token. Delete both: the command below, then the same for "
                    f"{bootstrap_github.APP_SECRETS[0]}. Then use a classic token, or move the "
                    "repository and board to an organization.",
                    delete(bootstrap_github.APP_SECRETS[1]), CREDENTIALS_DOC),
                details=details)
        if owner_type == "Organization" and token in found.names:
            return make_step(
                "board_credential", "done",
                f"Board credential: GitHub App configured; {token} is unused",
                action=make_action(f"The GitHub App is used. {REVOKE_TOKEN[0].upper()}{REVOKE_TOKEN[1:]}.",
                                   delete(token), CREDENTIALS_DOC),
                details=details)
        return make_step("board_credential", "done", "Board credential: GitHub App configured",
                         details=details)
    app_setup = owner_type == "Organization" and not apps
    if app_setup:
        details = {"secrets": list(found.names), **owner_details,
                   "app_registration_url": bootstrap_github.app_registration_url(
                       repo.split("/", 1)[0], project_name, repo)}
        app_action = make_action(
            APP_SETUP if kind == "none" else
            "Optional: switch to a GitHub App (short-lived tokens, not tied to your personal "
            f"account). {APP_SETUP} Then {REVOKE_TOKEN}.",
            f"gh secret set {bootstrap_github.APP_SECRETS[0]} -R {quoted}", CREDENTIALS_DOC,
            key_command=f"gh secret set {bootstrap_github.APP_SECRETS[1]} -R {quoted} < ")
        if kind == "token":
            return make_step(
                "board_credential", "done",
                f"Board credential: {token} configured; a GitHub App is recommended",
                action=app_action, details=details)
        qualifier = "optional; a GitHub App is recommended"
        qualifier += f"; {unchecked}" if unchecked else ""
        return make_step(
            "board_credential", "optional", f"Board credential not configured ({qualifier})",
            action=app_action, details=details)
    if apps and owner_type == "User":  # a leftover App secret, whether or not the token is set
        present = apps[0]
        return make_step(
            "board_credential", "optional",
            f"Board credential: only {present} is set, and {APP_ON_PERSONAL}{note}",
            action=make_action("Delete it; use a classic token for this board.",
                               delete(present), CREDENTIALS_DOC),
            details={"secrets": list(found.names), **owner_details})
    if kind == "token":
        return make_step(
            "board_credential", "done", f"Board credential: {token} configured",
            details={"secrets": list(found.names), **owner_details})
    if apps:
        present = apps[0]
        missing = next(name for name in bootstrap_github.APP_SECRETS if name != present)
        return make_step(
            "board_credential", "optional",
            f"Board credential incomplete: only {present} is set{note}",
            action=make_action(f"Add {missing}, or remove {present}; board sync is skipped until the "
                               "credential is complete.", None, CREDENTIALS_DOC),
            details={"secrets": list(found.names), **owner_details})
    qualifier = f"optional; {unchecked}" if unchecked else "optional"
    text = ("Add a classic token to sync the board; it is skipped until then. "
            "A GitHub App cannot reach a board owned by a personal account."
            if owner_type == "User" else
            "Add a board credential to sync the board; it is skipped until then."
            + (f" {UNKNOWN_OWNER_HINT}" if owner_type is None else ""))
    return make_step(
        "board_credential", "optional", f"Board credential not configured ({qualifier})",
        action=make_action(text, f"gh secret set {token} -R {quoted}", CREDENTIALS_DOC),
        details={"secrets": list(found.names), **owner_details})


def no_board_step(step_id):
    """The `done` "No board" step that replaces a board step when the project has no board."""
    if step_id == "board_credential":
        return make_step(step_id, "done", "No board: no board credential needed",
                         details={"board": False})
    return make_step(
        step_id, "done", "No board: no board workflows to set",
        details={"board": False,
                 **board_workflows_details(dict.fromkeys(bootstrap_github.BOARD_WORKFLOWS))})


def with_board_flag(step, board):
    """`step` with `details.board` set to `board`; unchanged when the board state is unknown."""
    if board is None:
        return step
    return replace(step, details={**step.details, "board": board})


WORKFLOW_AUTO_ADD = bootstrap_github.AUTO_ADD_WORKFLOW
NOT_LISTED = bootstrap_github.WORKFLOW_NOT_LISTED  # compare with `is`, never by truthiness
STATUS_REMINDER = (f'Also check that "{WORKFLOW_PR_LINKED}" sets Status to In review '
                   "(the API cannot read it).")
EXISTING_ISSUES_NOTE = "Existing issues are added only when they are next updated."
AUTO_ADD_FILTER = ('with this repository and the filter "is:issue is:open" (not "label:bug", '
                   "not pull requests)")


def board_workflows_details(workflows):
    """`details` of the board_workflows step: the read as JSON shows it, never the marker.

    A not-listed workflow is `null` in `workflows` and named in `not_listed` (check-json
    contract); the internal marker must not leave this module.
    """
    return {"workflows": {name: None if state is NOT_LISTED else state
                          for name, state in workflows.items()},
            "not_listed": [name for name, state in workflows.items() if state is NOT_LISTED]}


def _sentence(lead, rest):
    """`rest` after `lead, `, or capitalised as a sentence of its own when there is no lead."""
    return f"{lead}, {rest}" if lead else rest[0].upper() + rest[1:]


def _auto_add_sentence(auto, page):
    """The auto-add part of the action; `page` is the Workflows page sentence, or None."""
    if auto is NOT_LISTED:
        return (f'The board\'s list of workflows does not contain "{WORKFLOW_AUTO_ADD}". '
                + _sentence(page, "check it, and edit or enable the existing workflow (do not "
                                  f"create another) {AUTO_ADD_FILTER}. {EXISTING_ISSUES_NOTE}"))
    return _sentence(page, f'edit the existing "{WORKFLOW_AUTO_ADD}" workflow (do not create '
                           "another), choose this repository, set the filter to "
                           '"is:issue is:open" (not "label:bug", not pull requests) and save. '
                           f"{EXISTING_ISSUES_NOTE}")


def _unreadable_workflows(linked, auto):
    """The names of the two required workflows whose state is unknown (None)."""
    return [name for name, state in ((WORKFLOW_PR_LINKED, linked), (WORKFLOW_AUTO_ADD, auto))
            if state is None]


def _board_title_and_action(owner, number, linked, auto):
    """Title and action text of a `manual` board_workflows step (data-model.md decision table).

    The linked sentence comes first and the auto-add one does not repeat the page; the Status
    reminder follows when linked is on; each unreadable workflow is named last.
    """
    linked_off, auto_needs = linked is False, auto is False or auto is NOT_LISTED
    auto_title = (f'"{WORKFLOW_AUTO_ADD}" was not found in the board\'s list'
                  if auto is NOT_LISTED else f'"{WORKFLOW_AUTO_ADD}" is off')
    if linked_off and auto is False:
        title = f'Board workflows "{WORKFLOW_PR_LINKED}" and "{WORKFLOW_AUTO_ADD}" are off'
    elif linked_off and auto_needs:
        title = f'Board workflow "{WORKFLOW_PR_LINKED}" is off and {auto_title}'
    elif linked_off:
        title = f'Board workflow "{WORKFLOW_PR_LINKED}" is off'
    else:
        title = f"Board workflow {auto_title}"
    page = f"Open the board's Workflows page (project #{number} of {owner})"
    parts = []
    if linked_off:
        parts.append(f'{page}, enable "{WORKFLOW_PR_LINKED}" and set Status to In review.')
    if auto_needs:
        parts.append(_auto_add_sentence(auto, None if linked_off else page))
        if linked is True:
            parts.append(STATUS_REMINDER)
    parts += [f'"{name}" could not be read.' for name in _unreadable_workflows(linked, auto)]
    return title, " ".join(parts)


def detect_board_workflows(root, ctx):
    """The board's built-in workflows (FR-009, research D6); never blocks.

    "Pull request linked to issue" off and "Auto-add to project" off or not listed are `manual`;
    the sub-issues workflow is reported in `details.workflows` only. Unreadable workflows are
    `not_checked` unless the other one already needs action.
    """
    def not_checked(reason, workflows=None):
        return make_step(
            "board_workflows", "not_checked", f"Board workflows could not be checked: {reason}",
            action=make_action("Fix the cause, then run the check again.",
                               "python3 scripts/bootstrap.py check", SETTINGS_DOC),
            details=board_workflows_details(
                workflows or dict.fromkeys(bootstrap_github.BOARD_WORKFLOWS)))

    try:
        context = read_board_context(root, ctx)
        if "github_project" not in context:
            return no_board_step("board_workflows")
        board = context["github_project"]
        owner, number = board["owner"], board["number"]
    except (ValueError, OSError, KeyError, TypeError) as error:
        return not_checked(bootstrap_check.first_line(error))
    workflows = bootstrap_github.load_board_workflows(owner, number)
    linked, auto = workflows.get(WORKFLOW_PR_LINKED), workflows.get(WORKFLOW_AUTO_ADD)
    details = board_workflows_details(workflows)
    if linked is False or auto is False or auto is NOT_LISTED:
        title, text = _board_title_and_action(owner, number, linked, auto)
        return make_step("board_workflows", "manual", title,
                         action=make_action(text, None, SETTINGS_DOC), details=details)
    unreadable = [f'"{name}"' for name in _unreadable_workflows(linked, auto)]
    if unreadable:
        what = (f"the {unreadable[0]} workflow" if len(unreadable) == 1
                else f"the {' and '.join(unreadable)} workflows")
        return not_checked(f"{what} could not be read", workflows)
    return make_step(
        "board_workflows", "done",
        f'Board workflows "{WORKFLOW_PR_LINKED}" and "{WORKFLOW_AUTO_ADD}" are on; check that '
        "the first sets Status to In review (the API cannot read it)", details=details)
