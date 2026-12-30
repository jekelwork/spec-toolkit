"""The guided-bootstrap `start` command: its options and the loop that previews each step, asks for
the confirmation and performs it (research D4, D12, D13).

The work of each step is in its action, listed in `STEP_ACTIONS` below; `bootstrap_start_session`
says what an action is. Every `gh` and `git` call goes through `gh_git`, and the toolkit's
`python3` scripts run through `bootstrap_repository_reads.run_python_script`. No write command
runs before a confirmation: previews and digests only read.
"""

import argparse
from pathlib import Path
import re
import shlex
import sys

import agent_setup
import bootstrap_repository_reads
from bootstrap_start_context import ProjectContextAction
from bootstrap_start_first_sync import FirstSyncAction
from bootstrap_start_issue import BootstrapIssueAction
from bootstrap_start_preview import (
    DIGEST_LENGTH, NEW_ISSUE, PREVIEW_CHANGED, compute_digest, preview_block, show_confirm,
)
from bootstrap_start_pull_request import PullRequestAction
from bootstrap_start_session import (
    CREDENTIAL_NOTE, EXIT_CHANGED, EXIT_CONFIRM, EXIT_ERROR, EXIT_INTERRUPTED, EXIT_OK,
    EXIT_STOPPED, FIRST_SYNC, ISSUE_STEP, PROJECT_CONTEXT, PULL_REQUEST, STEP_ACTIONS, StartEnv,
    StepFailed, command_lines, failure_with_all_stderr, output_lines,
)
from bootstrap_start_settings import GITHUB_SETTINGS, GitHubSettingsAction
from display_text import printable_lines, printable_text
import display_text
import gh_git
import project_context

CONFIRM_VALUE = re.compile(r"(?P<step>[a-z][a-z_]*)@(?P<digest>[0-9a-f]{12})")
CREDENTIAL_STEP = "board_credential"


READING = "Reading the repository and GitHub state…"


# Every step that `start` performs. The actions live in modules of their own, which never import
# this one.
STEP_ACTIONS.update({
    ISSUE_STEP: BootstrapIssueAction(),
    PROJECT_CONTEXT: ProjectContextAction(),
    GITHUB_SETTINGS: GitHubSettingsAction(),
    PULL_REQUEST: PullRequestAction(),
    FIRST_SYNC: FirstSyncAction(),
})


# --- the driver loop (contracts/start-cli.md, research D12) ------------------------------------

COMPLETE = "BOOTSTRAP IS COMPLETE"
COMPLETE_MANUAL = "BOOTSTRAP IS COMPLETE; MANUAL SETTINGS REMAIN (SEE ABOVE)"
START_COMMAND = "python3 scripts/bootstrap.py start --no-input"
INIT_PLACEHOLDERS = {
    "--name": "--name '<name>'",
    "--owner": "--owner <owner>",
    "--project-number": "--project-number <number>",
    "--required-approvals": "--required-approvals <number>",
}


def _print_action(env, step):
    action = step.get("action") or {}
    if action.get("text"):
        env.out(f"  {printable_text(action['text'])}")  # the engine may quote GitHub-sourced text
    for line in command_lines(action.get("command")):
        env.out(line)
    if action.get("doc"):
        env.out(f"  See {action['doc']}")


def _show_step(env, step):
    env.out(f"{step['id']} ({step['state']}): {printable_text(step['title'])}")
    _print_action(env, step)


def _stop(env, step):
    """A blocking step that `start` does not perform: print the action and its doc link."""
    env.action_for(step["id"]).explain(env, step)
    env.out(f"Stopped at {step['id']}: {printable_text(step['title'])}")
    _print_action(env, step)
    return EXIT_STOPPED


def _blocked(env, step):
    """The exit code when the step's action asks to stop first (before any preview), else None."""
    reason = env.action_for(step["id"]).stop(env, step)
    if reason is None:
        return None
    env.out(f"Stopped at {step['id']}: {printable_text(reason['title'])}")
    env.out(f"  {printable_text(reason['text'])}")
    for line in command_lines(reason.get("command")):
        env.out(line)
    return EXIT_STOPPED


def _complete(env, report):
    manual = report.get("result") == "complete_with_manual_settings"
    env.out("")
    env.out(env.bold(COMPLETE_MANUAL if manual else COMPLETE))


def _preview(env, step, candidate, issue):
    """(block, digest): both from the same inputs, so they always agree."""
    action = env.action_for(step["id"])
    block = preview_block(env, step, candidate)
    return block, compute_digest(
        env, step, block, action.commit_files(env, step), issue, candidate)


def _perform(env, step, candidate):
    """Run the confirmed action and print `Done: <step>: <result>.`; None when it finished, else
    the exit code. The action returns its one-line result, already safe to print (D16)."""
    try:
        result = env.action_for(step["id"]).perform(env, step, candidate)
    except StepFailed as error:
        env.err(error.text())
        return error.code
    except gh_git.CommandError as error:
        env.err(printable_lines(f"Bootstrap step {step['id']} failed: {failure_with_all_stderr(error)}"))
        return EXIT_ERROR
    env.out(f"Done: {step['id']}: {(result or 'done').rstrip('.')}.")
    for line in env.action_for(step["id"]).after_done(env, step):
        env.out(line)
    return None


def _announce(env, step):
    """The blank line and the `Next step` line that open every preview (FR-010d)."""
    env.out("")
    env.out(f"Next step (not done yet): {step['id']}")


def _init_flags(env, invalid=()):
    """The init flags that were given, as shell-quoted tokens (the command must repeat them).

    A flag in `invalid` is left out: its given value must never be echoed. So is a value with a
    character `init` refuses (a newline, an escape, any format character but the three below),
    whatever `invalid` says, so such a value can never reach a printed command.

    The one exception to "a printed command is never escaped and holds no unsafe character": a
    value may still hold a zero-width joiner, a zero-width non-joiner or a soft hyphen (the only
    format characters `init` accepts, for emoji sequences and some scripts). They are the user's
    own values, repeated unchanged and shell-quoted, so the command runs with the same value."""
    args, flags = env.args, []
    for name in ("name", "owner"):
        value = getattr(args, name, None)
        if (value is not None and f"--{name}" not in invalid
                and not any(display_text.is_output_unsafe(char)
                            and char not in display_text.INPUT_ALLOWED_FORMAT_CHARACTERS
                            for char in value)):
            flags.append(f"--{name} {shlex.quote(value)}")
    if getattr(args, "project_number", None) is not None and "--project-number" not in invalid:
        flags.append(f"--project-number {args.project_number}")
    if getattr(args, "create_board", False):
        flags.append("--create-board")
    if (getattr(args, "required_approvals", None) is not None
            and "--required-approvals" not in invalid):
        flags.append(f"--required-approvals {args.required_approvals}")
    return flags


def _confirm_command(env, step, digest, issue=None, named=False):
    """The full command that confirms this preview, to print after `To do it, run:`."""
    parts = [START_COMMAND]
    if getattr(env.args, "report_exit", False):  # the guide copies the command unchanged
        parts.append("--report-exit")
    parts.append(_confirm_flags(step, digest, issue, named))
    if step["id"] == PROJECT_CONTEXT:  # the confirmed run recomputes the digest from the flags
        parts.extend(_init_flags(env))
    if step["id"] == FIRST_SYNC and getattr(env.args, "full_dry_run", False):
        parts.append("--full-dry-run")
    if step["id"] == PULL_REQUEST and getattr(env.args, "review_notes", False):
        parts.append("--review-notes")  # the confirmed run recomputes the digest with the notes
    return " ".join(parts)


def _invalid_message(env, step, invalid):
    """The stop message for an invalid given value: each flag with its reason, never the value
    (contract check 5b). Falls back to `invalid` only when no flag was given (a defaulted value)."""
    flags = env.action_for(step["id"]).invalid_flags(env, step)
    if not flags:
        return printable_text(f"Bootstrap step {step['id']} failed: {invalid}")
    reasons = "; ".join(f"{flag}: {message}" for flag, message in flags.items())
    return printable_text(f"Bootstrap step {step['id']} failed: {reasons}")


def _decisions_needed(env, step, missing):
    """Stop (exit 1) without a preview when init flags are missing and nobody can be asked."""
    invalid = env.action_for(step["id"]).invalid_flags(env, step)
    needed = [*missing, *(flag for flag in invalid if flag not in missing)]
    env.out("")
    env.out(f"Next step {step['id']} needs your decisions: {', '.join(needed)}")
    for flag, message in invalid.items():  # the reason, never the rejected value
        env.out(printable_text(f"{flag}: {message}"))
    env.out("To give them, run:")
    env.out(" ".join([START_COMMAND, *_init_flags(env, invalid),
                      *(INIT_PLACEHOLDERS.get(name, name) for name in needed)]))
    return EXIT_STOPPED


def _remember(env, report):
    """Keep what later steps read from the latest report: the branch, whether bootstrap is
    merged, and the board credential step when it is not done (it is printed once, after
    `github_settings`, never as a step of its own)."""
    env.default_branch = report.get("default_branch")
    env.bootstrap_merged = report.get("bootstrap_merged")
    env.project_scope = None
    env.session.pop(CREDENTIAL_NOTE, None)
    for found in report.get("steps", ()):
        if found["id"] == CREDENTIAL_STEP and found["state"] != "done":
            env.session[CREDENTIAL_NOTE] = found
        if found["id"] == "prerequisites":
            env.project_scope = (found.get("details") or {}).get("project_scope")


def _current_step(env, step_id):
    """Checks (2) to (4) of the contract on a fresh report: (exit code or None, the step).

    Used for `--confirm`, and again after a terminal yes, so a step that changed while the
    prompt waited is never performed.
    """
    env.progress(READING)
    report = env.report()
    _remember(env, report)
    next_id = report.get("next_step")
    if next_id is None:  # (2)
        _complete(env, report)
        return EXIT_OK, None
    step = next((found for found in report["steps"] if found["id"] == next_id), None)
    if step is None:
        env.err(f"the report names an unknown next step: {next_id}")
        return EXIT_ERROR, None
    if step_id != next_id:  # (3)
        env.err(f"next step is {next_id}, not {step_id}")
        return EXIT_CHANGED, None
    if not step["needs_confirmation"]:
        env.err(f"next step {next_id} needs no confirmation")
        return EXIT_CHANGED, None
    if not step["performable"]:  # (4)
        return _stop(env, step), None
    return None, step


def _confirm_flags(step, digest, issue, named):
    """The `--confirm` (and `--issue`) arguments that confirm this preview.

    `--issue N` is part of it for a chosen issue number when `--issue` was given or several
    candidates exist, because the rerun needs it to pick the same candidate.
    """
    flags = f"--confirm {step['id']}@{digest}"
    if step["id"] == ISSUE_STEP and issue not in (None, NEW_ISSUE):
        candidates = (step.get("details") or {}).get("candidates") or []
        if named or len(candidates) > 1:
            flags += f" --issue {issue}"
    return flags


def _show_block(env, block):
    """Print a preview block; under `--no-input` between fence lines the guide copies as they are
    (FR-011): one backtick longer than the longest run in the block, and at least 3."""
    if not getattr(env.args, "no_input", False):
        env.out(block)
        return
    longest = max((len(run) for run in re.findall(r"`+", block)), default=0)
    fence = "`" * max(3, longest + 1)
    env.out(f"{fence}text")
    env.out(block)
    env.out(fence)


def _confirm_step(env, args, step, interactive, candidate=None, issue=None):
    """Preview, then ask (terminal) or exit 3; None when the step was performed."""
    block, digest = _preview(env, step, candidate, issue)
    _announce(env, step)
    _show_block(env, block)
    if not interactive:
        env.out("To do it, run:")
        env.out(_confirm_command(env, step, digest, issue, args.issue is not None))
        show_confirm(env, step, digest)
        return EXIT_CONFIRM
    show_confirm(env, step, digest)
    try:
        answer = env.ask("Proceed? [y/N] ")
    except EOFError:
        answer = ""
    if answer != "y":
        env.out("Nothing was changed.")
        return EXIT_STOPPED
    code, step = _current_step(env, step["id"])  # the report may have changed meanwhile
    if code is not None:
        return code
    code = _blocked(env, step)  # the bootstrap may have merged while the prompt waited
    if code is not None:
        return code
    if step["id"] == ISSUE_STEP:  # the chosen candidate itself may have changed meanwhile
        fresh = (step.get("details") or {}).get("candidates") or []
        if issue == NEW_ISSUE:
            candidate = None
            same = not fresh
        else:
            candidate = next((found for found in fresh if str(found["number"]) == issue), None)
            same = candidate is not None
        if not same:
            env.err(PREVIEW_CHANGED)
            return EXIT_CHANGED
    if _preview(env, step, candidate, issue)[1] != digest:
        env.err(PREVIEW_CHANGED)
        return EXIT_CHANGED
    return _perform(env, step, candidate)


AGENTS_HANDLED = "agents_handled"  # `StartEnv.session` key: the choice was saved or asked this run
GENERATING = "Generating the agent files…"
AGENTS_SAVED = "Go back to your coding agent and tell it the choice is saved."
AGENT_SYNC_COMMAND = ["python3", "scripts/agent_setup.py", "sync"]


def _parse_agents(value):
    """The tools named by `--agents`, in `agent_setup.AGENT_TOOLS` order; None when the value is empty,
    has an empty item or names an unknown tool."""
    names = value.split(",")
    if any(name not in agent_setup.AGENT_TOOLS for name in names):
        return None
    return [tool for tool in agent_setup.AGENT_TOOLS if tool in names]


def _wants_agent_question(env, args, report):
    """Whether the first report of an interactive, unguided run says no choice is saved."""
    if getattr(args, "guided", False) or env.session.get(AGENTS_HANDLED):
        return False
    env.session[AGENTS_HANDLED] = True  # only the first state read of the run is considered
    for found in report.get("steps", ()):
        details = found.get("details") or {}
        if found["id"] == "prerequisites" and "agent_tools" in details:
            return details["agent_tools"] is None
    return False


def _ask_agents(env):
    """Ask which coding agents are used and apply the answer: None to go on, else an exit code."""
    interrupted = []

    def ask(text):  # `ask_tools` swallows Ctrl-C; note it so it can stop `start` (exit 130)
        try:
            return env.ask(text)
        except KeyboardInterrupt:
            interrupted.append(True)
            raise

    tools = agent_setup.ask_tools(ask)
    if tools is None:  # nothing is saved, like the other prompts
        if interrupted:
            raise KeyboardInterrupt
        return EXIT_STOPPED  # end of input
    return _apply_agents(env, tools)


def _apply_agents(env, tools):
    """Save the choice in the local git config, generate the agent files and say so: None when
    done, else the exit code (the saved choice stays when the sync fails)."""
    env.session[AGENTS_HANDLED] = True
    env.progress(GENERATING)
    try:
        gh_git.run_git("config", "--local", "agent-setup.tools", ",".join(tools), cwd=env.root)
        bootstrap_repository_reads.run_python_script(AGENT_SYNC_COMMAND, env.root, check=True)
    except gh_git.CommandError as error:
        # agent_setup.py prints its errors on stdout, which the CommandError message lacks
        detail = [printable_text(line) for line in
                  [str(error), *output_lines(getattr(error, "stdout", None) or "")]]
        env.err("Could not set up the coding agents: " + "\n".join(detail))
        return EXIT_ERROR
    env.out(f"Coding agents: {', '.join(tools)} (saved in git config agent-setup.tools).")
    env.out(agent_setup.RERUN_HINT)
    return None


def _drive(env, args, acted=()):
    interactive = env.is_tty and not args.no_input
    shown, acted = set(), set(acted)
    while True:
        env.progress(READING)
        report = env.report()
        if interactive and _wants_agent_question(env, args, report):
            env.session[AGENTS_HANDLED] = True  # once per run, whatever the answer
            code = _ask_agents(env)
            if code is not None:
                return code
            env.progress(READING)
            report = env.report()
        _remember(env, report)
        for step in report["steps"]:
            if step["state"] == "done":
                continue
            if not step["blocking"]:
                if step["id"] not in shown and step["id"] != CREDENTIAL_STEP:
                    shown.add(step["id"])
                    _show_step(env, step)
                continue
            if step["id"] in acted:
                env.out(f"{step['id']} is still not done after its action.")
                return _stop(env, step)
            if not (step["needs_confirmation"] and step["performable"]):
                return _stop(env, step)
            code = _blocked(env, step)
            if code is not None:
                return code
            missing = env.action_for(step["id"]).missing_flags(env, step)
            if missing and not interactive:
                return _decisions_needed(env, step, missing)
            invalid = env.action_for(step["id"]).invalid_values(env, step)
            if invalid:
                env.err(_invalid_message(env, step, invalid))
                return EXIT_ERROR
            if interactive:
                try:
                    env.action_for(step["id"]).prepare(env, step)
                except StepFailed as error:
                    env.err(error.text())
                    return error.code
            candidate, issue, code = _choose_candidate(env, args, step, interactive)
            if code is not None:
                return code
            outcome = _confirm_step(env, args, step, interactive, candidate, issue)
            if outcome is not None:
                return outcome
            acted.add(step["id"])
            break
        else:
            _complete(env, report)
            return EXIT_OK


# --- candidates, `--issue` and `--confirm` (contracts/start-cli.md, research D3, D4) -----------


def _list_candidates(env, step, candidates):
    """Every candidate with its own preview and `confirm:` line; exit 3 (research D3)."""
    _announce(env, step)
    env.out(f"{len(candidates)} bootstrap issues found; choose one:")
    for candidate in candidates:
        number = str(candidate["number"])
        block, digest = _preview(env, step, candidate, number)
        env.out("")
        _show_block(env, block)
        env.out("To do it, run:")
        env.out(_confirm_command(env, step, digest, number, named=True))
        show_confirm(env, step, digest, number)
    return EXIT_CONFIRM


def _choose_candidate(env, args, step, interactive):
    """(candidate, issue id, exit code): the issue `bootstrap_issue` acts on, or why not yet.

    No candidate means a new issue (`new`); one candidate is used unless `--issue` names another
    number; several need a valid `--issue`, or an answer at the prompt in a terminal. Other steps
    have no candidate, and a stray `--issue` is ignored.
    """
    if step["id"] != ISSUE_STEP:
        return None, None, None
    candidates = (step.get("details") or {}).get("candidates") or []
    if not candidates:
        if args.issue is None:
            return None, NEW_ISSUE, None
        # a number that is not a candidate is never ignored: that would create a duplicate issue
        env.out(f"#{args.issue} is not a bootstrap issue candidate; there is none. Nothing was "
                f"changed. Rerun without --issue to create a new bootstrap issue.")
        return None, None, EXIT_CONFIRM
    wanted = args.issue
    if wanted is None and len(candidates) == 1:
        wanted = candidates[0]["number"]
    chosen = next((found for found in candidates if found["number"] == wanted), None)
    if chosen is None and interactive:
        chosen = _ask_candidate(env, candidates)
        if chosen is None:
            return None, None, EXIT_STOPPED
    if chosen is None:
        return None, None, _list_candidates(env, step, candidates)
    return chosen, str(chosen["number"]), None


def _ask_candidate(env, candidates):
    for found in candidates:
        branch = found.get("branch") or "no branch yet"
        env.out(f"  #{found['number']}: {printable_text(found['title'])} ({printable_text(branch)})")
    try:
        answer = env.ask("Which bootstrap issue should be used? ").strip().lstrip("#")
    except EOFError:
        answer = ""
    chosen = next((found for found in candidates if str(found["number"]) == answer), None)
    if chosen is None:
        env.out("That is not one of the listed issues. Nothing was changed.")
    return chosen


def _confirmed(env, args, value):
    """Run the checks of the contract, in order, for `--confirm`: (exit code or None, step id).

    None means the confirmed step was performed and `start` continues. Nothing changes before
    the last check.
    """
    match = CONFIRM_VALUE.fullmatch(value)  # (1), also checked early in `_run_start`
    step_id, given = match.group("step"), match.group("digest")
    code, step = _current_step(env, step_id)  # (2) to (4)
    if code is not None:
        return code, None
    code = _blocked(env, step)
    if code is not None:
        return code, None
    missing = env.action_for(step_id).missing_flags(env, step)  # (5)
    if missing:
        env.err(f"{step_id} needs: {', '.join(missing)}")
        return EXIT_ERROR, None
    invalid = env.action_for(step_id).invalid_values(env, step)
    if invalid:
        env.err(_invalid_message(env, step, invalid))
        return EXIT_ERROR, None
    candidate, issue, code = _choose_candidate(env, args, step, False)  # (6)
    if code is not None:
        return code, None
    if _preview(env, step, candidate, issue)[1] != given:  # (7)
        env.err(PREVIEW_CHANGED)
        return EXIT_CHANGED, None
    return _perform(env, step, candidate), step_id  # (8)


GUIDED_DONE = "Done. Go back to your coding agent."
GUIDED_FAILED = "Go back to your coding agent and tell it what happened."


def _guided_end(env, code):
    """The closing line `--guided` adds for the guide (FR-010b): after a performed step or an
    already complete bootstrap (exit 0), or after any stop or error (exits 1 to 4)."""
    if code == EXIT_OK:
        env.out(GUIDED_DONE)
    elif code in (EXIT_STOPPED, EXIT_ERROR, EXIT_CONFIRM, EXIT_CHANGED):
        env.out(GUIDED_FAILED)
    return code


def _run_start(env, args):
    if getattr(args, "guided", False) and args.confirm is None:
        env.err("--guided only works with --confirm <step-id>@<digest>")  # before any state read
        return EXIT_ERROR
    if args.confirm is not None and not CONFIRM_VALUE.fullmatch(args.confirm):  # (1), no state
        env.err(printable_text(f"--confirm takes <step-id>@<{DIGEST_LENGTH} hex characters>, copied "
                               f"from the `confirm:` line of a preview (got '{args.confirm}')"))
        return EXIT_ERROR
    agents = getattr(args, "agents", None)
    if agents is not None:
        tools = _parse_agents(agents)
        if tools is None:  # before any state read
            env.err(printable_text(f"--agents takes comma-separated names from "
                                   f"{', '.join(agent_setup.AGENT_TOOLS)} (got '{agents}')"))
            return EXIT_ERROR
        code = _apply_agents(env, tools)
        if code is not None:
            return code
        if args.confirm is None and not (env.is_tty and not args.no_input):
            # the guide's run: only the choice was asked for; no state read, no preview
            env.out(AGENTS_SAVED)
            return EXIT_OK
    acted = ()
    if args.confirm is not None:
        code, step_id = _confirmed(env, args, args.confirm)
        if code is not None:
            return code
        if getattr(args, "guided", False):  # only the confirmed step; the guide shows the next
            return EXIT_OK
        acted = (step_id,)
    return _drive(env, args, acted)


def run_start(env, args):
    """The `start` command: its exit code (contracts/start-cli.md)."""
    env.args = args
    try:
        code = _run_start(env, args)
    except StepFailed as error:  # a preview or a stop check that could not run
        env.err(error.text())
        code = error.code
    return _guided_end(env, code) if getattr(args, "guided", False) else code


# --- command line -------------------------------------------------------------------------------


class UsageError(ValueError):
    """A command line usage error: its message quotes the user's argv, so it is shown on one line."""


class RemovedFlag(Exception):
    """The removed --description was given: `run_cli` stops on it before anything else."""


class _RemovedDescription(argparse.Action):
    # Twin of `bootstrap._RemovedDescription`: this one raises RemovedFlag so `run_cli` can end a
    # guided run properly; that one calls `parser.exit`.
    def __call__(self, parser, namespace, values, option_string=None):
        raise RemovedFlag(f"Removed option: {project_context.DESCRIPTION_REMOVED_MESSAGE}")


class _Parser(argparse.ArgumentParser):
    def error(self, message):
        raise UsageError(f"Invalid arguments: {message}")


def build_parser(prog="bootstrap.py start"):
    """The options of `start`: its own, and the `init` flags it passes to `project_context`."""
    parser = _Parser(prog=prog, description="Work through the bootstrap steps.",
                     allow_abbrev=False)  # `--guide` must never mean `--guided`
    parser.add_argument("--no-input", action="store_true",
                        help="never prompt, even in a terminal; stop with exit 3 to confirm")
    parser.add_argument("--report-exit", action="store_true",
                        help="exit 0 and print `exit <n>` as the last line of stdout, where <n> "
                             "is the code start would have exited with")
    parser.add_argument("--confirm", metavar="STEP_ID@DIGEST",
                        help="perform that step, using the value of a preview's confirm: line")
    parser.add_argument("--issue", type=display_text.int_argument, metavar="N",
                        help="the bootstrap issue to use when several exist")
    parser.add_argument("--guided", action="store_true",
                        help="with --confirm only: perform that step, preview no next step and "
                             "end with a line for the coding agent that guides you")
    parser.add_argument("--full-dry-run", action="store_true",
                        help="show the whole dry run of the first sync, not only its summary")
    parser.add_argument("--review-notes", action="store_true",
                        help="add the notes in bootstrap-review-notes.md at the repository root "
                             "to the body of the bootstrap pull request")
    parser.add_argument("--agents", metavar="TOOL,...",
                        help="save the coding agents you use (comma-separated: "
                             f"{', '.join(agent_setup.AGENT_TOOLS)}) and generate their files")
    parser.add_argument("--name", help="project name (default: repository name)")
    parser.add_argument("--description", nargs="?", action=_RemovedDescription,
                        help=argparse.SUPPRESS)  # removed: it only stops
    parser.add_argument("--owner", help="GitHub owner (default: owner of the origin remote)")
    board = parser.add_mutually_exclusive_group()
    board.add_argument("--project-number", type=display_text.int_argument, help="number of the GitHub Project board")
    board.add_argument("--create-board", action="store_true", help="create the board")
    parser.add_argument("--required-approvals", type=display_text.int_argument,
                        help="independent approvals per pull request")
    return parser


def parse_arguments(argv):
    """The parsed options; a usage error raises UsageError (a ValueError) instead of ending the
    process, and the removed --description raises RemovedFlag."""
    return build_parser().parse_args(argv)


def run_cli(env, argv):
    """Parse `argv` and run `start`: 0, 1, 2, 3, 4 or 130 (interrupted)."""
    try:
        args = parse_arguments(argv)
    except RemovedFlag as error:  # nothing was read or written; no `exit` line either
        env.err(str(error))
        return _guided_end(env, EXIT_ERROR) if "--guided" in argv else EXIT_ERROR
    except UsageError as error:  # `--report-exit` was not parsed: no `exit` line
        env.err(printable_text(f"bootstrap start failed: {error}"))
        return _guided_end(env, EXIT_ERROR) if "--guided" in argv else EXIT_ERROR
    env.args = args  # `_report_exit` reads it, whatever happens next
    try:
        code = run_start(env, args)
    except ValueError as error:
        env.err(printable_lines(f"bootstrap start failed: {error}"))
        code = _guided_end(env, EXIT_ERROR) if "--guided" in argv else EXIT_ERROR
    except KeyboardInterrupt:
        env.err("Interrupted.")
        code = EXIT_INTERRUPTED
    return _report_exit(env, code)


def _report_exit(env, code):
    """With `--report-exit`: `exit <n>` as the last line of stdout, after stderr, and exit 0."""
    if not getattr(env.args, "report_exit", False):
        return code
    sys.stderr.flush()
    env.out(f"exit {code}")
    return EXIT_OK


def run_bootstrap_start(argv=None, *, root, remote_default=None, is_tty=None, prompt=input,
         init=None, validate=None, toml_string=None, push_remote_default=None):
    """Entry point for `bootstrap.py start`, which supplies the repository default, and `init`,
    `validate` and `toml_string` for the `project_context` step. This module never imports
    `bootstrap`."""
    root = Path(root)
    env = StartEnv(root=root, is_tty=sys.stdin.isatty() if is_tty is None else is_tty,
                   remote_default=remote_default or (lambda: None),
                   push_remote_default=push_remote_default,
                   prompt=prompt, init=init, validate_context=validate, toml_string=toml_string)
    given = sys.argv[1:] if argv is None else argv
    try:
        return run_cli(env, given)
    except KeyboardInterrupt:  # outside run_cli's own handler
        env.err("Interrupted.")
        return _report_exit(env, EXIT_INTERRUPTED)
    except Exception as error:  # the contract: a message on stderr, never a traceback
        env.err(printable_lines(f"bootstrap start failed: {error}"))
        code = _guided_end(env, EXIT_ERROR) if "--guided" in given else EXIT_ERROR
        return _report_exit(env, code)
