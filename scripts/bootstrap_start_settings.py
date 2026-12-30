"""The `start` action of the github_settings step: preview and apply the GitHub settings
(research D14).
"""

import argparse
from pathlib import Path

import bootstrap_github
from bootstrap_repository_reads import update_default_branch_command
import bootstrap_repository_reads
from bootstrap_start_session import CREDENTIAL_NOTE, EXIT_ERROR, StepAction, StepFailed
import bootstrap_steps
from display_text import printable_text
import gh_git
import project_context

GITHUB_SETTINGS = "github_settings"


def _same_context(local, remote):
    """Whether both texts parse to the same context: line endings, comments and spacing do not
    matter, a text that does not parse never matches."""
    try:
        return project_context.parse_context(local) == project_context.parse_context(remote)
    except (ValueError, KeyError):  # tomllib's decode error is a ValueError
        return False


MANUAL_STEP = "Manual step"  # the prefix of the `github` line for the board workflow
CREDENTIAL_LINE = "Board credential:"  # the `github` line `start` leaves out of the preview
# the owner-aware credential lines, likewise: the owner kind may differ at the confirmation
OWNER_CREDENTIAL_LINES = ("Recommended:", "Note: PROJECT_BOARD_TOKEN is unused",
                          "Warning: a GitHub App cannot reach")
WORKFLOW_LINE = "Board workflow"  # likewise: its state may change between preview and confirm
MANUAL_LINES = "manual_lines"  # `StartEnv.session` key: view notes and manual lines, for after_done
WORKFLOW_TODO = "board_workflow_todo"  # `StartEnv.session` key: the workflow line, if a to-do


class GitHubSettingsAction(StepAction):
    """The preview is the `github` plan; the confirmed action is `github --apply` (D14).

    `--allow-weaken` is never passed: weakening a ruleset stays a decision made by hand.
    """

    def stop(self, env, step):
        """After the merge, the default branch's file is the authority (research D2): a local
        project-context.toml that differs, or is missing, must be brought up to date first."""
        if not env.bootstrap_merged:
            return None
        default = env.default_branch
        try:
            remote = bootstrap_repository_reads.read_file(
                env.repo(), default, bootstrap_steps.CONTEXT_FILE, raw=True)
        except gh_git.CommandError as error:
            raise StepFailed(f"Bootstrap step {GITHUB_SETTINGS} failed: cannot read "
                             f"{bootstrap_steps.CONTEXT_FILE} on {default}: {error}",
                             EXIT_ERROR) from error
        path = Path(env.root) / bootstrap_steps.CONTEXT_FILE
        local = path.read_bytes().decode("utf-8", "replace") if path.is_file() else None
        if local is not None and remote is not None and _same_context(local, remote):
            return None
        why = ("is missing" if local is None else "differs from the one on the default branch")
        return {"title": f"the local {bootstrap_steps.CONTEXT_FILE} {why}",
                "text": f"Update this checkout first, so {GITHUB_SETTINGS} uses the merged file.",
                "command": update_default_branch_command(default)}

    def _github(self, env, apply):
        """Run the `github` subcommand's own code; (exit code, its printed lines, its plan)."""
        lines, plans = [], []
        arguments = argparse.Namespace(check=False, apply=apply, allow_weaken=False)
        code = bootstrap_github.run_github(
            arguments, env.root, env.remote_default,
            out=lambda text="": lines.append(str(text)), hint=False,  # `run_github` escapes
            plan_out=plans.append)
        return code, lines, plans[0]

    @staticmethod
    def _note_lines(plan):
        """The printed lines of the notes the apply adds (the drag note and missing-field notes)."""
        return {printable_text(f"Note: {note}") for note in plan.after_notes}

    def preview(self, env, step, candidate=None):
        try:
            _, lines, plan = self._github(env, apply=False)
        except (ValueError, gh_git.CommandError) as error:
            raise StepFailed(f"Bootstrap step {GITHUB_SETTINGS} failed: {error}", EXIT_ERROR) from error
        # the number of planned changes, which `perform` announces: from the plan that produced
        # these lines, because a warning or note line can look like a change line
        env.session[GITHUB_SETTINGS] = len(plan.lines)
        # the manual step follows the apply, never the preview (research D18), the board
        # credential is told once, after `Done: github_settings` (research D19), and the auto-add
        # line is left out so the preview and the confirm digest match even if its state changes
        # (the view notes come only from an apply, and are told after `Done: github_settings`)
        shown = [line for line in lines
                 if not line.startswith((MANUAL_STEP, CREDENTIAL_LINE, WORKFLOW_LINE,
                                         *OWNER_CREDENTIAL_LINES))]
        while shown and shown[-1] == "":
            shown.pop()
        return shown

    def perform(self, env, step, candidate=None):
        count = env.session.get(GITHUB_SETTINGS)
        if count is None:
            env.progress("Applying GitHub settings…")
        elif count:
            env.progress(f"Applying {count} GitHub {'setting' if count == 1 else 'settings'}…")
        try:
            _, lines, plan = self._github(env, apply=True)
        except ValueError as error:  # the message names the failed area and, for a ruleset
            raise StepFailed(f"Bootstrap step {GITHUB_SETTINGS} failed: {error}", EXIT_ERROR) from error
        applied = [line.rstrip(".") for line in lines if line.startswith("Applied ")]
        # the view notes come first, each once, then the manual line, as `github` prints them
        notes = self._note_lines(plan)
        note_lines = list(dict.fromkeys(line for line in lines if line in notes))
        env.session[MANUAL_LINES] = note_lines + [
            line for line in lines if line.startswith(MANUAL_STEP)]
        # only an off or unlisted workflow is a to-do; "on" and "could not be read" are not
        env.session[WORKFLOW_TODO] = [line for line in lines if line.startswith(WORKFLOW_LINE)
                                      and bootstrap_github.AUTO_ADD_TODO in line]
        return "; ".join(applied) if applied else "Nothing to change"

    def after_done(self, env, step):
        """The view notes and the manual board line (the notes first), the auto-add to-do, then the
        credential note, each after a blank line: `start` prints the optional credential here, once,
        and not as its own step (research D19)."""
        lines = []
        for manual in env.session.pop(MANUAL_LINES, []):
            lines.extend(["", manual])
        for todo in env.session.pop(WORKFLOW_TODO, []):
            lines.extend(["", todo])
        credential = env.session.pop(CREDENTIAL_NOTE, None)
        if credential:
            lines.extend(["", printable_text(credential["title"])])
            doc = (credential.get("action") or {}).get("doc")
            if doc:
                lines.append(f"  See {printable_text(doc)}")
            lines.extend(self._app_setup_lines(credential))
        return lines

    @staticmethod
    def _app_setup_lines(credential):
        """The registration link and the two secret commands, for an organization without a
        credential only (contracts/credential-output.md); the key command is never completed."""
        link = (credential.get("details") or {}).get("app_registration_url")
        found = credential.get("action") or {}
        if not link or credential["state"] == "done":
            return []
        lines = [f"App registration link: {printable_text(link)}"]
        if found.get("command"):
            lines.append(f"App ID secret: {found['command']}")
        if found.get("key_command"):
            lines.append(f"Key secret: {found['key_command']} "
                         "(add the downloaded key file's path at the end)")
        return lines
