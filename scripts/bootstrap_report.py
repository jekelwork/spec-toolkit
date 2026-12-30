"""The `check --json` report: every bootstrap step's state, the skill calls and the commands an agent
may run. `build_report` calls each step's `detect_*` function and writes nothing.
"""

from dataclasses import asdict
import re
import shlex

import agent_setup
import bootstrap_check
from bootstrap_first_sync_step import NO_PENDING
import bootstrap_first_sync_step
import bootstrap_github
from bootstrap_origin_checks import OriginReads
from bootstrap_pull_request_steps import PullRequests
import bootstrap_pull_request_steps
from bootstrap_repository_reads import (
    RepositoryContext, board_state, read_project_name, read_valid_context,
)
import bootstrap_repository_reads
from bootstrap_settings_steps import (
    CREDENTIALS_DOC, board_workflows_details, no_board_step, with_board_flag,
)
import bootstrap_settings_steps
import bootstrap_setup_steps
from bootstrap_steps import (
    CONSTITUTION_DOC, CONTEXT_DOC, ISSUE_DOC, NOT_CHECKED_PREFIX, PROJECT_BRIEF_DOC, PR_DOC,
    ROADMAP_DOC, SETTINGS_DOC, STEP_CATALOGUE, SYNC_DOC, StepError, not_checked_step,
)
import display_text
import gh_git
import project_context

def _escaped(value):
    """`value` with every string in it escaped (`display_text.printable_text`), through lists, tuples
    and dicts; other values are kept."""
    if isinstance(value, str):
        return display_text.printable_text(value)
    if isinstance(value, dict):
        return {key: _escaped(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_escaped(item) for item in value]
    return value


def escape_report(report):
    """A copy of the `check --json` report with the text a guide agent would echo escaped once:
    each step's `title`, its action's `text`, every string in its `details` and in its
    `skill_call`, and `default_branch`. Commands (an action's `command`, and the top-level
    `commands`, which `_listed` already keeps to safe entries), an action's `key_command`,
    documentation links, ids and states
    are left alone; the format version does not change (only unsafe characters, and backslashes, are
    shown differently). The report `start` reads is not escaped: it escapes where it prints."""
    escaped = dict(report)
    if isinstance(escaped.get("default_branch"), str):
        escaped["default_branch"] = display_text.printable_text(escaped["default_branch"])
    steps = []
    for step in report.get("steps", ()):
        step = dict(step, title=display_text.printable_text(step["title"]),
                    details=_escaped(step.get("details") or {}))
        if step.get("action"):
            step["action"] = dict(step["action"], text=display_text.printable_text(step["action"]["text"]))
        if step.get("skill_call"):
            step["skill_call"] = _escaped(step["skill_call"])
        steps.append(step)
    if "steps" in report:
        escaped["steps"] = steps
    return escaped


FORMAT_VERSION = 2


def _unchecked_details(step_id):
    """first_sync always reports `pending_changes`, board_workflows its three workflows as null."""
    if step_id == "first_sync":
        return dict(NO_PENDING)
    if step_id == "board_workflows":
        return board_workflows_details(dict.fromkeys(bootstrap_github.BOARD_WORKFLOWS))
    return None


def _guarded(step_id, detect, doc):
    """The step `detect()` returns; an error that escapes it makes the step `not_checked`."""
    try:
        return detect()
    except StepError:
        raise
    except (gh_git.CommandError, ValueError, OSError) as error:
        return not_checked_step(step_id, bootstrap_check.first_line(error), doc,
                                details=_unchecked_details(step_id))


def _result(steps):
    """data-model.md "Status report": blocking `todo`, `waiting` or `not_checked` is incomplete."""
    if any(step.blocking and step.state in ("todo", "waiting", "not_checked") for step in steps):
        return "incomplete"
    if any(step.state == "manual" for step in steps):
        return "complete_with_manual_settings"
    return "complete"


# The sections the constitution call names, as docs/bootstrap.md "Constitution" lists them; a test
# keeps the two equal.
CONSTITUTION_SECTIONS = (
    "Scope boundaries", "Spec-driven development", "Traceable work tracking", "Git workflow",
    "Merge gates", "Team-decision rules", "Security principle", "Quality gate",
    "Automated enforcement", "Technology baseline", "Dev environment")
CONSTITUTION_CALL = ('Required approvals: {approvals}. Cover each of these principles or '
                     'sections by name: {sections}. Read the project name from '
                     '`project-context.toml` and the project brief from `project-brief.md`: take '
                     'the Technology baseline, Dev environment and Quality gate from its Starting '
                     'choices. In your summary, list anything you add that is not in the brief as '
                     'your assumption. Draft a first version.')
ROADMAP_CALL = ('Read the project name from `project-context.toml`. Draft a first version with '
                'one entry from the constitution and `project-brief.md` when it exists.')
BRIEF_CALL = "Ask me the project questions and write project-brief.md."
SKILL_CALLS = {"project_brief": ("project-brief", BRIEF_CALL),
               "constitution": ("speckit-constitution", CONSTITUTION_CALL),
               "roadmap": ("roadmap-write", ROADMAP_CALL)}


def skill_calls(root, ctx):
    """Step id to the `slash` and `dollar` forms of its skill call, with the facts filled in;
    empty while project-context.toml is not valid (the approval count comes from it). The calls
    hold no project text: the skills read the name from project-context.toml and the brief from
    project-brief.md themselves."""
    config = read_valid_context(root, ctx)
    if config is None:
        return {}
    facts = {"approvals": project_context.required_approvals(config),
             "sections": ", ".join(CONSTITUTION_SECTIONS)}
    return {step_id: {"slash": f"/{skill} {template.format(**facts)}",
                      "dollar": f"${skill} {template.format(**facts)}"}
            for step_id, (skill, template) in SKILL_CALLS.items()}


REPORT_EXIT = "--report-exit"
ENGINE_COMMAND_PREFIX = "python3 scripts/bootstrap.py "
READ_ONLY_COMMANDS = (
    f"{ENGINE_COMMAND_PREFIX}check --json {REPORT_EXIT}",
    f"{ENGINE_COMMAND_PREFIX}start --no-input {REPORT_EXIT}",
    "git status --porcelain")
AGENTS_PREFIX = f"{ENGINE_COMMAND_PREFIX}start --no-input {REPORT_EXIT} --agents"
PREVIEW_FLAGS = {"first_sync": "--full-dry-run", "pull_request": "--review-notes"}
SAFE_BRANCH = re.compile(r"[A-Za-z0-9._/][A-Za-z0-9._/-]*\Z")
ANY = None  # in an allowed shape: one argument that does not start with `-`


def _shape(text):
    """The words of an allowed command; `*` stands for `ANY`.

    It exists because the guard (`test_gh_git_guard`) reads a tuple literal starting with "git" as
    a process start; so it must never be used to build the argv of a process."""
    return tuple(ANY if word == "*" else word for word in text.split())


# The only `action.command` shapes (as shlex words) the guide may run after a yes: the shapes of
# the ones the engine emits that the skill does not reserve for the user. Everything else is the
# user's, so a new command is the user's until it is added here.
AGENT_COMMANDS = (
    _shape("python3 scripts/agent_setup.py sync"),  # detect_prerequisites
    _shape("python3 scripts/agent_setup.py check"),  # detect_prerequisites
    _shape("python3 scripts/bootstrap.py check"),  # the "run the check again" actions
    _shape("python3 scripts/bootstrap.py github"),  # github_settings: the preview
    _shape("python3 scripts/bootstrap.py github --check"),  # github_settings
    _shape("gh repo set-default *"),  # repository_mismatch
    _shape("git remote -v"),  # OriginReads.stop
    _shape("git remote get-url --push --all origin"),  # OriginReads.stop
    _shape("git remote set-url origin *"),  # origin_url_stop
    _shape("gh issue develop * --base * --name * --checkout"),  # bootstrap_issue
    _shape("git switch *"),  # bootstrap_issue, pull_request
    _shape("git fetch origin * && git switch *"),  # bootstrap_issue
)


def _matches(shape, words):
    return len(shape) == len(words) and all(
        (not word.startswith("-")) if want is ANY else want == word
        for want, word in zip(shape, words))


def _agent_may_run(command, default_branch):
    """True when `command` (an `action.command`) is one the guide may run after a yes: one of
    `AGENT_COMMANDS`, or the default branch's switch-and-pull pair when its name is plain."""
    if (isinstance(default_branch, str) and SAFE_BRANCH.match(default_branch)
            and command == f"git switch {default_branch} && git pull --ff-only origin "
                           f"{default_branch}"):
        return True
    # `shlex.split` is no shell parser: each ` && ` part must come back from `shlex.join`
    # unchanged, so it holds no unquoted operator, substitution or redirect
    words = []
    for part in command.split(" && "):
        try:
            part_words = shlex.split(part)
        except ValueError:
            return False
        if shlex.join(part_words) != part or "&&" in part_words:
            return False
        words += (["&&"] if words else []) + part_words
    return any(_matches(shape, words) for shape in AGENT_COMMANDS)


def _listed(command):
    """`command` as the report lists it: an engine command ends with `--report-exit`; None for one
    that holds an escaped or output-unsafe character."""
    if display_text.printable_text(command) != command:
        return None
    if command.startswith(ENGINE_COMMAND_PREFIX) and not command.endswith(f" {REPORT_EXIT}"):
        return f"{command} {REPORT_EXIT}"
    return command


def commands_report(steps, next_step, default_branch):
    """The report's `commands`: what the guide runs unasked, after a yes, and what stays the
    user's (research D10); every listed `action.command` of the steps is in `agent_after_yes` or
    `user_only`, once, in step order (a command left out as unsafe is in neither)."""
    agent, user = [], []
    for step in steps:
        command = (step.action or {}).get("command")
        listed = _listed(command) if command else None
        if listed is not None:
            target = agent if _agent_may_run(command, default_branch) else user
            if listed not in target:
                target.append(listed)
        # the key command is completed by the user with a file path: never the agent's
        key_command = (step.action or {}).get("key_command")
        listed_key = _listed(key_command) if key_command else None
        if listed_key is not None and listed_key not in user:
            user.append(listed_key)
    flag = PREVIEW_FLAGS.get(next_step)
    return {
        "read_only": list(READ_ONLY_COMMANDS),
        "agent_after_yes": agent,
        "agents_prefix": AGENTS_PREFIX,
        "agents_values": list(agent_setup.AGENT_TOOLS),
        "preview_flags": [flag] if flag else [],
        "user_only": user,
    }


def build_report(root, remote_default, push_remote_default=None):
    """The `check --json` document: every step recomputed, nothing written (contract check-json).

    Reads the repository context and the pull requests once, and the ruleset warning once for
    `project_context` and `github_settings`. A failing `gh` or `git` makes the steps that need
    it `not_checked`, and a missing `project-context.toml` is that step's own state, so only an
    error outside the steps (for example an unreadable `root`) propagates.
    """
    prerequisites = _guarded(
        "prerequisites", lambda: bootstrap_setup_steps.detect_prerequisites(root), "docs/bootstrap.md#prerequisites")
    # `project_scope` is only set once `gh auth status` succeeded; without a usable gh every
    # GitHub step is not_checked for that reason and no further gh call is made
    gh_usable = "project_scope" in (prerequisites.details or {})
    if not gh_usable:
        repo, reason = None, prerequisites.title.removeprefix(NOT_CHECKED_PREFIX)
    else:
        try:
            repo = bootstrap_github.repository_name(root, remote_default)
            reason = None
        except ValueError as error:
            repo, reason = None, bootstrap_check.first_line(error)
    if repo is None:
        ctx = RepositoryContext(None, None, None, error=reason)
        warning, prs = None, PullRequests(error=reason)
    else:
        ctx = bootstrap_repository_reads.read_repository_context(repo)
        warning, prs = bootstrap_settings_steps.ruleset_warning(repo), bootstrap_pull_request_steps.read_pull_requests(root, repo)

    # an unusable gh is fixed by the prerequisites step's action; other causes keep the generic one
    fix = None if gh_usable else prerequisites.action
    # the same reads and the same check `start` makes before it acts on `origin`
    origin = OriginReads(remote_default, push_remote_default)

    def needing_repo(step_id, doc, detect):
        if repo is None:
            return not_checked_step(step_id, reason, doc, fix, _unchecked_details(step_id))
        return _guarded(step_id, detect, doc)

    # the owner kind is read once per report (research D4); an unreadable one is None
    board = board_state(root, ctx)
    if board is False:  # no board: no board read of any kind
        owner_type = None
        credential = no_board_step("board_credential")
        workflows = no_board_step("board_workflows")
    else:
        owner_type = (bootstrap_github.read_owner_type(repo.split("/", 1)[0])
                      if repo else None)
        credential = with_board_flag(needing_repo(
            "board_credential", CREDENTIALS_DOC,
            lambda: bootstrap_settings_steps.detect_board_credential(repo, owner_type=owner_type,
                                                                     project_name=read_project_name(root, ctx))), board)
        # needs only the owner and number from the context, not the repository
        workflows = with_board_flag(
            _guarded("board_workflows", lambda: bootstrap_settings_steps.detect_board_workflows(root, ctx),
                     SETTINGS_DOC) if gh_usable
            else not_checked_step("board_workflows", reason, SETTINGS_DOC, fix,
                                  _unchecked_details("board_workflows")), board)
    found = {
        "prerequisites": prerequisites,
        "bootstrap_issue": needing_repo(
            "bootstrap_issue", ISSUE_DOC,
            lambda: bootstrap_setup_steps.detect_bootstrap_issue(root, repo, ctx, origin=origin)),
        "project_context": _guarded(
            "project_context", lambda: bootstrap_setup_steps.detect_project_context(root, ctx, warning), CONTEXT_DOC),
        "project_brief": _guarded(
            "project_brief", lambda: bootstrap_setup_steps.detect_project_brief(root, ctx), PROJECT_BRIEF_DOC),
        "constitution": _guarded(
            "constitution", lambda: bootstrap_setup_steps.detect_constitution(root, ctx), CONSTITUTION_DOC),
        "roadmap": _guarded("roadmap", lambda: bootstrap_setup_steps.detect_roadmap(root, ctx), ROADMAP_DOC),
        "github_settings": needing_repo(
            "github_settings", SETTINGS_DOC,
            lambda: bootstrap_settings_steps.detect_github_settings(root, repo, ctx, warning)),
        "board_credential": credential,
        "board_workflows": workflows,
        "pull_request": needing_repo(
            "pull_request", PR_DOC,
            lambda: bootstrap_pull_request_steps.detect_pull_request(root, repo, ctx, prs, origin=origin)),
        "merge": needing_repo("merge", PR_DOC, lambda: bootstrap_pull_request_steps.detect_merge(ctx, prs)),
        # without a board or a configured board credential the sync runs with --skip-project
        "first_sync": needing_repo(
            "first_sync", SYNC_DOC, lambda: bootstrap_first_sync_step.detect_first_sync(
                root, repo, ctx, skip_project=board is False or credential.state != "done",
                check_origin=True)),
    }
    steps = [found[entry.id] for entry in STEP_CATALOGUE]
    next_step = next((step.id for step in steps if step.blocking and step.state != "done"), None)
    calls = skill_calls(root, ctx)
    return {
        "format_version": FORMAT_VERSION,
        "board": board,
        "result": _result(steps),
        "next_step": next_step,
        "bootstrap_merged": ctx.bootstrap_merged,
        "default_branch": ctx.default_branch,
        "steps": [dict(asdict(step), skill_call=calls.get(step.id)) for step in steps],
        "commands": commands_report(steps, next_step, ctx.default_branch),
    }
