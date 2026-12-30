"""Tests for bootstrap_start: the preview block and digest, the driver loop and --confirm."""

import contextlib
import dataclasses
import errno
import functools
import hashlib
import importlib
import io
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))

import bootstrap  # noqa: E402
import bootstrap_github  # noqa: E402
from bootstrap_start_testing import (  # noqa: E402
    ScriptStandIn, StartGitHub, direct_git_path, make_start_repository)
import display_text  # noqa: E402
from display_text_testing import raw_unsafe  # noqa: E402
import fake_github  # noqa: E402
import gh_git  # noqa: E402
import project_context  # noqa: E402
import bootstrap_origin_checks  # noqa: E402
import bootstrap_repository_reads  # noqa: E402
import bootstrap_start  # noqa: E402
import bootstrap_start_context  # noqa: E402
import bootstrap_start_first_sync  # noqa: E402
import bootstrap_start_preview  # noqa: E402
import bootstrap_start_pull_request  # noqa: E402
import bootstrap_start_session  # noqa: E402
import bootstrap_first_sync_step  # noqa: E402
import bootstrap_report  # noqa: E402
import bootstrap_settings_steps  # noqa: E402
import bootstrap_setup_steps  # noqa: E402
import bootstrap_steps  # noqa: E402
import sync_task_issues  # noqa: E402
import test_bootstrap_github  # noqa: E402
import test_bootstrap_steps  # noqa: E402

ISSUE_STEP = "bootstrap_issue"
DIGEST = re.compile(r"[0-9a-f]{12}")


def step(step_id="pull_request", state="todo", performable=True, details=None, title="Title",
         action=None):
    """A step as the report holds it (a dict, the shape of `check --json`)."""
    built = bootstrap_steps.make_step(
        step_id, state, title, performable=performable and state == "todo",
        action=action, details=details)
    return dataclasses.asdict(built)


def report(*steps, default_branch="main"):
    """A report over the given steps; `next_step` is the first blocking one that is not done."""
    next_step = next((s["id"] for s in steps if s["blocking"] and s["state"] != "done"), None)
    manual = any(s["state"] == "manual" for s in steps)
    result = "incomplete" if next_step else (
        "complete_with_manual_settings" if manual else "complete")
    return {"format_version": 2, "result": result,
            "next_step": next_step, "bootstrap_merged": False,
            "default_branch": default_branch, "steps": list(steps)}


# The only commands that may run before a confirmation (SC-003). T038-T047 add the reads their
# previews need here, never a write. `gh api` is allowed only without a method or a field.
# No `git` entries: a `git` write shows up in `StartRepository.snapshot()`.
READ_ONLY_PREFIXES = (
    ("gh", "repo", "view"), ("gh", "pr", "list"), ("gh", "pr", "view"), ("gh", "issue", "list"),
    ("gh", "api"),
    # the `github_settings` preview (T042): the existing `github` plan reads these
    ("gh", "label", "list"), ("gh", "secret", "list"), ("gh", "variable", "list"),
    # the `first_sync` preview (T046): the sync's dry run, which test_a_dry_run_needs_no_flag pins
    ("python3", "scripts/sync_roadmap_issues.py"),
)
API_WRITE_FLAGS = ("-X", "--method", "-f", "-F", "--field", "--raw-field", "--input")


def is_graphql_read(call):
    """`gh api graphql --input <body file>`: the plan's board reads send their query that way.

    The argv cannot tell a query from a mutation, so a test that relies on this form must also
    check the bodies (`FakeGitHub.writes`).
    """
    return len(call) == 5 and call[:3] == ("gh", "api", "graphql") and call[3] == "--input"


def is_read_only(call, graphql_bodies_checked=False):
    """Whether `call` may run before a confirmation; the graphql body form only when the test
    also checks the bodies it sends."""
    if graphql_bodies_checked and is_graphql_read(call):
        return True
    if not any(call[:len(prefix)] == prefix for prefix in READ_ONLY_PREFIXES):
        return False
    # only the sync's dry run is a read; argparse accepts abbreviations (`--ap`, `--appl`)
    if call[0] == "python3" and any(argument.startswith("--ap") for argument in call):
        return False
    # prefix match, so the joined forms (`-XPOST`, `--method=POST`, `-fkey=v`) are caught too
    return not (call[:2] == ("gh", "api") and any(
        argument.startswith(flag) for argument in call[2:] for flag in API_WRITE_FLAGS))


class StubAction(bootstrap_start_session.StepAction):
    """The seam the per-step actions (T038-T047) fill: preview lines, files, perform."""

    def __init__(self, lines=("Will do the thing.",), files=(), flags=(), commits_in=None,
                 fail=None):
        self.lines = list(lines)
        self.files = list(files)
        self.flags = list(flags)
        self.performed = []
        self.commits_in = commits_in  # a `StartRepository` that `perform` commits in
        self.fail = fail
        self.result = None

    def missing_flags(self, env, step_dict):
        return list(self.flags)

    def preview(self, env, step_dict, candidate=None):
        return list(self.lines)

    def commit_files(self, env, step_dict):
        return list(self.files)

    def perform(self, env, step_dict, candidate=None):
        self.performed.append(candidate)
        if self.commits_in:
            self.commits_in.git("commit", "--allow-empty", "-m", "x")
        if self.fail:
            raise self.fail
        return self.result


def make_env(*, root=".", actions=None, is_tty=False, prompt=None, reports=None,
             remote_default=lambda: ("acme", "widgets"), init=bootstrap.init,
             validate_context=bootstrap.validate, toml_string=bootstrap.toml_string,
             push_remote_default=None, flush_input=lambda: None):
    out, err = io.StringIO(), io.StringIO()
    queue = list(reports or [])

    progress = []

    def read_report():
        return queue.pop(0) if len(queue) > 1 else queue[0]

    def no_prompt(text):
        raise AssertionError(f"prompt called: {text}")

    env = bootstrap_start_session.StartEnv(
        root=Path(root), remote_default=remote_default,
        push_remote_default=push_remote_default, init=init,
        validate_context=validate_context, toml_string=toml_string,
        is_tty=is_tty, prompt=prompt or no_prompt, flush_input=flush_input,
        out=lambda text="": print(text, file=out), err=lambda text="": print(text, file=err),
        progress=progress.append,
        actions=actions if actions is not None else {}, report=read_report)
    env.default_branch = "main"
    env.bold = lambda text: text  # the real one depends on the terminal running the tests
    env.out_buffer, env.err_buffer, env.progress_lines = out, err, progress
    return env


def arguments(**overrides):
    values = {"no_input": False, "confirm": None, "issue": None, "guided": False, "name": None,
              "owner": None, "project_number": None,
              "create_board": False, "required_approvals": None, "agents": None,
              "full_dry_run": False, "review_notes": False}
    values.update(overrides)
    return SimpleNamespace(**values)


def sha12(*lines):
    return hashlib.sha256("\n".join(lines).encode("utf-8")).hexdigest()[:12]


class NoCommandStartTestCase(unittest.TestCase):
    """A test of `start` code that runs no command: any `gh` or `git` call fails the test."""

    def setUp(self):
        for name in ("run_gh", "run_git"):
            patcher = mock.patch.object(
                gh_git, name, side_effect=AssertionError(f"unexpected gh_git.{name} call"))
            patcher.start()
            self.addCleanup(patcher.stop)

    def env(self, **kwargs):
        return make_env(**kwargs)


class RepositoryStartTestCase(unittest.TestCase):
    """A test over a temporary Git repository (`self.repository`, made on first use, its default
    branch at `tip000` on GitHub) whose `gh` calls `self.github` answers. Make every env with
    `self.env`: `make_env` alone would run `git` in this checkout."""

    WITH_ORIGIN = False
    COMMITTED_FILES = ()  # committed on `main` besides the initial commit, and pushed
    CHECKED_OUT = None  # a branch made and checked out after them

    def setUp(self):
        patched = mock.patch.dict(os.environ, {"PATH": direct_git_path()})
        patched.start()
        self.addCleanup(patched.stop)
        self.python_stand_in = None  # set by `stand_in_python`
        self.install_fresh_github()

    def install_fresh_github(self):
        """Answer `gh` from a new `self.github`, for a test that starts over in one method."""
        self.github = StartGitHub()
        self.github.branch_tips["main"] = "tip000"
        answered = gh_git.using(gh=self.github)
        answered.__enter__()
        self.addCleanup(answered.__exit__, None, None, None)

    @functools.cached_property
    def repository(self):
        return make_start_repository(self, with_origin=self.WITH_ORIGIN,
                                     committed_files=self.COMMITTED_FILES,
                                     branch=self.CHECKED_OUT)

    def env(self, **kwargs):
        kwargs.setdefault("root", self.repository.root)
        return make_env(**kwargs)

    def refuse_gh_calls(self, prefix, stderr_text):
        """Fail every `gh` call whose argv starts with `prefix` (`gh` included)."""
        self.github.fail_settings_call(
            lambda argv, body: tuple(argv[:len(prefix)]) == prefix, stderr_text)

    def assertOnlyReadCalls(self, graphql_bodies_checked=False):
        """Every `gh` call and stand-in `python3` run so far was a read; with
        `graphql_bodies_checked`, GraphQL queries sent as a body file count as reads and the
        bodies are checked for mutations."""
        if graphql_bodies_checked:
            self.assertEqual([], self.github.writes)
        calls = [("gh", *call) for call in self.github.gh_calls()]
        if self.python_stand_in:
            calls += self.python_stand_in.calls
        self.assertEqual([], [call for call in calls
                              if not is_read_only(call, graphql_bodies_checked)])

    def assertNothingWritten(self, before, graphql_bodies_checked=False):
        """The repository is as in the snapshot `before`, and every command was a read."""
        self.assertEqual(before, self.repository.snapshot())
        self.assertOnlyReadCalls(graphql_bodies_checked)

    def stand_in_python(self, *, stdout="", stderr="", returncode=0):
        """Answer the toolkit's own `python3` scripts, which the temporary repository has not;
        the returned stand-in records the runs and its answer can be changed."""
        self.python_stand_in = ScriptStandIn(stdout, stderr, returncode)
        patcher = mock.patch.object(bootstrap_repository_reads, "subprocess", self.python_stand_in)
        patcher.start()
        self.addCleanup(patcher.stop)
        return self.python_stand_in

    @contextlib.contextmanager
    def git_lacking_credentials(self, subcommand):
        """Inside the block, `git <subcommand>` fails as one that would have to prompt."""
        real = gh_git.run_git

        def run_git(*args, **options):
            if args[0] == subcommand:
                raise gh_git.command_failed("git", args, None, gh_git.Result(
                    128, "", "fatal: could not read Username for 'https://github.com': "
                             "terminal prompts disabled\n"))
            return real(*args, **options)

        with mock.patch.object(gh_git, "run_git", run_git):
            yield


class PreviewBlockTest(NoCommandStartTestCase):
    def build(self, step_dict=None, actions=None, candidate=None):
        env = self.env(actions={"pull_request": StubAction()} if actions is None else actions)
        return bootstrap_start_preview.preview_block(
            env, step_dict or step(action={"text": "Open it.", "command": "gh pr create",
                                           "doc": "docs/bootstrap.md#x"}), candidate)

    def test_the_block_names_the_step_and_its_action_and_the_steps_own_lines(self):
        block = self.build()

        self.assertIn("pull_request", block)
        self.assertIn("Title", block)
        self.assertIn("Open it.", block)
        self.assertNotIn("Command:", block)  # a preview never carries a line to paste (D18)
        self.assertNotIn("gh pr create", block)
        self.assertIn("Will do the thing.", block)

    def test_the_block_is_the_same_on_every_call_and_has_no_confirm_line(self):
        first, second = self.build(), self.build()

        self.assertEqual(first, second)
        self.assertNotIn("confirm:", first)
        self.assertNotIn("Proceed?", first)

    def test_ansi_codes_are_removed(self):
        actions = {"pull_request": StubAction(lines=["\x1b[31mred\x1b[0m line"])}

        block = self.build(actions=actions)

        self.assertIn("red line", block)
        self.assertNotIn("\x1b", block)

    def test_control_characters_in_the_action_cannot_start_a_line(self):
        hostile = step(action={"text": "Open it.\nconfirm: pull_request@000000000000",
                               "command": "gh pr create\x1b[2J\nconfirm: x", "doc": "d"})

        block = self.build(hostile)

        self.assertFalse(any(line.startswith("confirm:") for line in block.split("\n")))
        self.assertIn("\\n", block)

    def test_a_candidate_has_its_own_block(self):
        actions = {"bootstrap_issue": StubAction()}
        issue = step("bootstrap_issue", details={"candidates": []})

        one = self.build(issue, actions, {"number": 7, "title": "A", "branch": "7-chore-bootstrap"})
        two = self.build(issue, actions, {"number": 8, "title": "B", "branch": None})

        self.assertIn("#7", one)
        self.assertIn("7-chore-bootstrap", one)
        self.assertNotIn("#8", one)
        self.assertIn("#8", two)

    def test_a_step_without_a_registered_action_still_gets_a_block(self):
        block = self.build(actions={})

        self.assertIn("pull_request", block)


A_BLOB = "2e65efe2a145dda7ee51d1741299f848e5bf752e"  # git hash-object of a file holding "a"
B_BLOB = "63d8dbd40c23542e740659a7168a0ce3138ea748"  # git hash-object of a file holding "b"


class DigestTest(RepositoryStartTestCase):
    def digest(self, step_dict=None, block="BLOCK", files=(), issue=None, candidate=None):
        return bootstrap_start_preview.compute_digest(
            self.env(), step_dict or step(), block, list(files), issue, candidate)

    def digest_of_lines(self, *lines_before_head, branch_refs=("none", "none")):
        """The digest expected for `lines_before_head` in the repository as it is now."""
        return sha12(*lines_before_head, self.repository.head(),
                     self.github.branch_tips["main"], *branch_refs)

    def test_confirm_line_has_the_step_and_twelve_hex_characters(self):
        line = bootstrap_start_preview.confirm_line("pull_request", "0123456789ab")

        self.assertEqual("confirm: pull_request@0123456789ab", line)

    def test_the_digest_is_the_first_twelve_hex_characters_of_the_sha256_of_the_inputs(self):
        expected = self.digest_of_lines("pull_request", "BLOCK")

        self.assertEqual(expected, self.digest())
        self.assertRegex(self.digest(), DIGEST)

    def test_a_multi_line_block_contributes_its_lines_in_order(self):
        expected = self.digest_of_lines("pull_request", "a", "b")

        self.assertEqual(expected, self.digest(block="a\nb"))

    def test_bootstrap_issue_includes_the_chosen_issue_number_after_the_step_id(self):
        issue = step("bootstrap_issue")
        expected = self.digest_of_lines("bootstrap_issue", "7", "BLOCK")

        self.assertEqual(expected, self.digest(issue, issue="7"))
        self.assertNotEqual(self.digest(issue, issue="8"), self.digest(issue, issue="7"))
        self.assertNotEqual(self.digest(issue, issue="new"), self.digest(issue, issue="7"))

    def test_other_steps_ignore_an_issue_number(self):
        self.assertEqual(self.digest(issue="7"), self.digest(issue=None))

    def test_every_file_to_commit_is_hashed_in_path_order_and_a_removal_is_deleted(self):
        self.repository.write("b.txt", "b")
        self.repository.write("a.txt", "a")

        digest = self.digest(files=["b.txt", "gone.txt", "a.txt"])

        self.assertEqual(
            self.digest_of_lines("pull_request", "BLOCK", A_BLOB, B_BLOB, "deleted"), digest)

    def test_a_changed_file_head_or_default_tip_changes_the_digest(self):
        self.repository.write("a.txt", "a")
        base = self.digest(files=["a.txt"])
        self.repository.write("a.txt", "b")
        other_file = self.digest(files=["a.txt"])
        self.repository.write("a.txt", "a")
        self.repository.git("commit", "--allow-empty", "-m", "another")
        other_head = self.digest(files=["a.txt"])
        self.github.branch_tips["main"] = "tip111"
        other_tip = self.digest(files=["a.txt"])

        self.assertNotEqual(base, other_file)
        self.assertNotEqual(base, other_head)
        self.assertNotEqual(other_head, other_tip)

    def test_the_pull_request_head_and_branch_tip_are_read_on_a_bootstrap_branch(self):
        branch = "7-chore-bootstrap"
        self.repository.git("switch", "-c", branch)
        self.github.branch_tips[branch] = "pushed1"
        self.github.open_pr_heads[branch] = "pr0001"

        # the branch is pushed too, but an open PR's head is what counts: tip stays none
        self.assertEqual(self.digest_of_lines("pull_request", "BLOCK",
                                              branch_refs=("pr0001", "none")), self.digest())
        del self.github.open_pr_heads[branch]
        self.assertEqual(self.digest_of_lines("pull_request", "BLOCK",
                                              branch_refs=("none", "pushed1")), self.digest())
        del self.github.branch_tips[branch]
        self.assertEqual(self.digest_of_lines("pull_request", "BLOCK"), self.digest())

    def test_a_dangling_symlink_is_hashed_by_git_not_reported_deleted(self):
        (self.repository.root / "link").symlink_to("missing")

        digest = self.digest(files=["link"])

        # the blob Git stores for a symlink whose target is `missing`
        self.assertEqual(self.digest_of_lines(
            "pull_request", "BLOCK", "6eab79a6ce25b19851f591e3e974e192c6858cf6"), digest)

    def test_a_symlink_to_a_file_is_hashed_as_its_link_target_not_the_file(self):
        self.repository.write("real", "a")
        (self.repository.root / "link").symlink_to("real")

        digest = self.digest(files=["link"])

        # the blob Git stores for a symlink whose target is `real`
        self.assertEqual(self.digest_of_lines(
            "pull_request", "BLOCK", "ac558a3e1bf44424bf2af97380ee201860ba8a58"), digest)

    def test_bootstrap_issue_reads_refs_for_the_candidates_own_branch(self):
        candidate = {"number": 7, "title": "A", "branch": "7-chore-bootstrap"}
        # checked out: main, not the candidate's branch
        self.github.branch_tips["7-chore-bootstrap"] = "pushed1"

        digest = self.digest(step("bootstrap_issue"), issue="7", candidate=candidate)

        self.assertEqual(self.digest_of_lines("bootstrap_issue", "7", "BLOCK",
                                              branch_refs=("none", "pushed1")), digest)

    def test_bootstrap_issue_without_a_branch_has_no_branch_refs(self):
        candidate = {"number": 7, "title": "A", "branch": None}

        digest = self.digest(step("bootstrap_issue"), issue="7", candidate=candidate)

        self.assertEqual(self.digest_of_lines("bootstrap_issue", "7", "BLOCK"), digest)

    def test_the_inputs_are_read_without_any_write_command(self):
        before = self.repository.snapshot()

        self.digest()

        self.assertEqual(before, self.repository.snapshot())
        self.assertOnlyReadCalls()


def output(env):
    return env.out_buffer.getvalue()


def problems(env):
    return env.err_buffer.getvalue()


def progress(env):
    """The progress lines (FR-010c), as `StartEnv.progress` received them."""
    return env.progress_lines


def prompter(*answers):
    asked = []
    queue = list(answers)

    def prompt(text):
        asked.append(text)
        return queue.pop(0)

    prompt.asked = asked
    return prompt


def done(step_id):
    return step(step_id, "done")


OFFER = step("pull_request", action={"text": "Push and open it.", "command": None,
                                     "doc": "docs/bootstrap.md#one-bootstrap-pull-request"})
ALL_DONE = report(done("prerequisites"), done("pull_request"))


class DriverTest(RepositoryStartTestCase):
    def start(self, reports, args=None, stub=None, **kwargs):
        stub = stub or StubAction()
        env = self.env(reports=reports, actions={"pull_request": stub}, **kwargs)
        return bootstrap_start.run_start(env, args or arguments()), env, stub

    def test_a_complete_report_exits_zero(self):
        code, env, _ = self.start([ALL_DONE])

        self.assertEqual(0, code)
        self.assertIn("BOOTSTRAP IS COMPLETE", output(env))

    def test_non_blocking_steps_that_are_not_done_are_printed_and_passed(self):
        credential = step("board_credential", "not_checked", title="Could not be checked: x",
                          action={"text": "Fix the cause.", "command": None, "doc": None})
        workflows = step("board_workflows", "manual", action={
            "text": "Enable the workflow.", "command": None, "doc": "docs/bootstrap.md#settings"})
        first = report(done("prerequisites"), credential, workflows, done("pull_request"))

        code, env, _ = self.start([first])

        self.assertEqual(0, code)
        self.assertNotIn("board_credential", output(env))  # printed once, after github_settings
        self.assertNotIn("Fix the cause.", output(env))
        self.assertIn("Enable the workflow.", output(env))

    def test_a_plain_start_does_not_print_a_credential_that_is_not_done(self):
        for state in ("optional", "not_checked"):
            with self.subTest(state=state):
                credential = step("board_credential", state, title="Board credential: not set",
                                  action={"text": "Add one.", "command": None,
                                          "doc": "docs/bootstrap.md#board-credentials"})

                code, env, _ = self.start([report(done("prerequisites"), credential,
                                                  done("pull_request"))])

                self.assertEqual(0, code)
                self.assertNotIn("Board credential", output(env))
                self.assertNotIn("board-credentials", output(env))

    def test_a_confirmation_step_prompts_in_a_terminal_and_acts_on_y(self):
        prompt = prompter("y")

        code, env, stub = self.start([report(OFFER), report(OFFER), ALL_DONE], is_tty=True,
                                     prompt=prompt)

        self.assertEqual(0, code)
        self.assertEqual(["Proceed? [y/N] "], prompt.asked)
        self.assertEqual([None], stub.performed)
        self.assertIn("Will do the thing.", output(env))
        self.assertRegex(output(env), r"confirm: pull_request@[0-9a-f]{12}")

    def test_confirm_label_is_fixed_per_step_and_ignores_the_detector_title(self):
        label = bootstrap_start_preview.confirm_label(
            step("first_sync", title="No planned roadmap entries: nothing to sync yet"))

        self.assertEqual('Confirm "Run the first sync":', label)
        self.assertFalse(label.startswith("confirm: "))

    def test_every_performable_step_of_the_catalogue_has_a_label(self):
        performable = [entry.id for entry in bootstrap_steps.STEP_CATALOGUE
                       if entry.needs_confirmation]

        self.assertEqual(5, len(performable))
        for step_id in performable:
            with self.subTest(step=step_id):
                self.assertIn(step_id, bootstrap_start_preview.CONFIRM_LABELS)

    def test_a_candidate_label_names_the_issue_number(self):
        issue = step("bootstrap_issue", title="Several bootstrap issues",
                     details={"candidates": CANDIDATES})

        self.assertEqual('Confirm "Use bootstrap issue #12":',
                         bootstrap_start_preview.confirm_label(issue, "12"))
        self.assertEqual('Confirm "Create or use the bootstrap issue":',
                         bootstrap_start_preview.confirm_label(issue))

    def test_the_label_sits_directly_above_the_confirm_line_without_a_terminal(self):
        code, env, _ = self.start([report(OFFER)])

        lines = output(env).rstrip("\n").split("\n")
        self.assertEqual(3, code)
        self.assertRegex(lines[-1], r"^confirm: pull_request@[0-9a-f]{12}$")
        self.assertEqual(bootstrap_start_preview.confirm_label(OFFER), lines[-2])

    def test_the_label_sits_directly_above_the_confirm_line_in_a_terminal(self):
        prompt = prompter("n")

        _, env, _ = self.start([report(OFFER), report(OFFER)], is_tty=True, prompt=prompt)

        lines = output(env).split("\n")
        index = next(i for i, line in enumerate(lines) if line.startswith("confirm: "))
        self.assertEqual(bootstrap_start_preview.confirm_label(OFFER), lines[index - 1])
        self.assertEqual(["Proceed? [y/N] "], prompt.asked)

    def test_pending_input_is_discarded_immediately_before_the_prompt(self):
        events = []
        prompt = prompter("y")

        def asking(text):
            events.append(("prompt", text))
            return prompt(text)

        code, env, _ = self.start([report(OFFER), report(OFFER), ALL_DONE], is_tty=True,
                                  prompt=asking, flush_input=lambda: events.append("flush"))

        self.assertEqual(0, code)
        self.assertEqual(["flush", ("prompt", "Proceed? [y/N] ")], events)
        # the preview was printed before the input was discarded
        self.assertIn("Will do the thing.", output(env))

    def test_the_flush_comes_after_the_preview_is_printed(self):
        seen = []
        outputs = []

        def flush():
            seen.append("flush")
            outputs.append(output(env))

        env = self.env(reports=[report(OFFER), report(OFFER), ALL_DONE], is_tty=True,
                       prompt=prompter("n"), flush_input=flush,
                       actions={"pull_request": StubAction()})
        bootstrap_start.run_start(env, arguments())

        self.assertEqual(["flush"], seen)
        self.assertIn("confirm: pull_request@", outputs[0])

    def test_no_input_and_no_terminal_never_flush(self):
        calls = []
        for kwargs, args in (({"is_tty": True}, arguments(no_input=True)),
                             ({"is_tty": False}, arguments())):
            with self.subTest(kwargs=kwargs):
                env = self.env(reports=[report(OFFER)], flush_input=lambda: calls.append(1),
                               actions={"pull_request": StubAction()}, **kwargs)

                self.assertEqual(3, bootstrap_start.run_start(env, args))

        self.assertEqual([], calls)

    def test_the_real_flush_discards_terminal_input_and_ignores_failures(self):
        termios_error = type("error", (Exception,), {})  # like `termios.error`: not an OSError
        fake = mock.Mock(TCIFLUSH=7, error=termios_error)
        tty = mock.Mock()
        tty.isatty.return_value = True
        tty.fileno.return_value = 3
        with mock.patch.dict(sys.modules, {"termios": fake}), \
                mock.patch.object(sys, "stdin", tty):
            bootstrap_start_session.discard_pending_input()
            fake.tcflush.assert_called_once_with(3, 7)

            fake.tcflush.side_effect = OSError("not a tty")
            bootstrap_start_session.discard_pending_input()  # never fails the run

            fake.tcflush.side_effect = termios_error("bad descriptor")
            bootstrap_start_session.discard_pending_input()

        tty.isatty.return_value = False
        fake.tcflush.reset_mock()
        with mock.patch.dict(sys.modules, {"termios": fake}), \
                mock.patch.object(sys, "stdin", tty):
            bootstrap_start_session.discard_pending_input()
        fake.tcflush.assert_not_called()

    def test_without_termios_the_flush_does_nothing(self):
        with mock.patch.dict(sys.modules, {"termios": None}):
            bootstrap_start_session.discard_pending_input()

    def test_anything_but_y_exits_one_and_changes_nothing(self):
        before = self.repository.snapshot()
        for answer in ("", "n", "yes", "Y", " y"):
            with self.subTest(answer=answer):
                stub = StubAction(commits_in=self.repository)

                code, _, _ = self.start(
                    [report(OFFER)], stub=stub, is_tty=True, prompt=prompter(answer))

                self.assertEqual(1, code)
                self.assertEqual([], stub.performed)
                self.assertEqual(before, self.repository.snapshot())
                self.assertOnlyReadCalls()

    def test_without_a_terminal_the_preview_is_printed_and_start_exits_three(self):
        code, env, stub = self.start([report(OFFER)])

        self.assertEqual(3, code)
        self.assertEqual([], stub.performed)
        last = output(env).rstrip("\n").split("\n")[-1]
        self.assertRegex(last, r"^confirm: pull_request@[0-9a-f]{12}$")
        self.assertIn("--confirm", output(env))

    def test_no_input_behaves_like_no_terminal_and_never_prompts(self):
        code, env, stub = self.start([report(OFFER)], arguments(no_input=True), is_tty=True)

        self.assertEqual(3, code)
        self.assertEqual([], stub.performed)

    def test_the_printed_digest_is_the_one_compute_digest_gives(self):
        _, env, _ = self.start([report(OFFER)])
        block = bootstrap_start_preview.preview_block(env, OFFER)

        expected = bootstrap_start_preview.compute_digest(env, OFFER, block, [])

        self.assertIn(bootstrap_start_preview.confirm_line("pull_request", expected), output(env))

    def test_the_block_is_identical_in_a_terminal_and_before_exit_three(self):
        _, terminal, _ = self.start([report(OFFER)], is_tty=True, prompt=prompter("n"))
        _, piped, _ = self.start([report(OFFER)])

        block = bootstrap_start_preview.preview_block(piped, OFFER)
        self.assertIn(block, output(terminal))
        self.assertIn(block, output(piped))

    def test_a_step_that_stops_being_performable_while_the_prompt_waits_is_not_performed(self):
        blocked = step("pull_request", "todo", False, action={
            "text": "Check out the branch.", "command": None, "doc": "docs/x"})

        code, env, stub = self.start([report(OFFER), report(blocked)], is_tty=True,
                                     prompt=prompter("y"))

        self.assertEqual(1, code)
        self.assertEqual([], stub.performed)
        self.assertIn("Check out the branch.", output(env))

    def test_a_different_next_step_after_the_yes_exits_four_and_changes_nothing(self):
        later = step("first_sync", "todo")

        code, env, stub = self.start(
            [report(OFFER, later), report(done("pull_request"), later)], is_tty=True,
            prompt=prompter("y"))

        self.assertEqual(4, code)
        self.assertEqual([], stub.performed)
        self.assertIn("next step is first_sync, not pull_request", problems(env))

    def test_a_non_blocking_step_is_printed_once_across_reports(self):
        manual = step("board_workflows", "manual", title="Workflow is off")
        first = report(manual, OFFER)
        second = report(manual, done("pull_request"))

        code, env, _ = self.start([first, first, second], is_tty=True, prompt=prompter("y"))

        self.assertEqual(0, code)
        self.assertEqual(1, output(env).count("Workflow is off"))
        self.assertIn("BOOTSTRAP IS COMPLETE; MANUAL SETTINGS REMAIN (SEE ABOVE)", output(env))

    def test_end_of_input_at_the_prompt_declines(self):
        def closed(text):
            raise EOFError

        code, env, stub = self.start([report(OFFER)], is_tty=True, prompt=closed)

        self.assertEqual(1, code)
        self.assertEqual([], stub.performed)
        self.assertIn("Nothing was changed.", output(env))

    def test_an_interrupt_at_the_prompt_exits_130_without_acting(self):
        def interrupted(text):
            raise KeyboardInterrupt

        stub = StubAction()
        env = self.env(reports=[report(OFFER)], actions={"pull_request": stub}, is_tty=True,
                       prompt=interrupted)

        self.assertEqual(130, bootstrap_start.run_cli(env, []))
        self.assertEqual([], stub.performed)

    def test_the_stop_and_step_output_share_the_action_lines(self):
        stopped = step("constitution", "todo", False, action={
            "text": "Run it.", "command": "cmd --x", "doc": "docs/c"})
        listed = step("board_workflows", "manual", action={
            "text": "Run it.", "command": "cmd --x", "doc": "docs/c"})
        _, stop_env, _ = self.start([report(stopped)])
        _, step_env, _ = self.start([report(listed, done("pull_request"))])

        for env in (stop_env, step_env):
            self.assertIn("  Run it.\n  Command: cmd --x\n  See docs/c\n", output(env))

    def test_each_stop_exits_one_with_the_action_and_the_doc_link(self):
        stops = {
            "prerequisites": step("prerequisites", "todo", False, action={
                "text": "Install gh.", "command": None, "doc": "docs/bootstrap.md#prerequisites"}),
            "constitution": step("constitution", "todo", False, action={
                "text": "Run the skill.", "command": None, "doc": "docs/bootstrap.md#constitution"}),
            "roadmap": step("roadmap", "todo", False, action={
                "text": "Write it.", "command": None, "doc": "docs/bootstrap.md#roadmap"}),
            "merge waiting": step("merge", "waiting", False, action={
                "text": "Merge the PR.", "command": None,
                "doc": "docs/bootstrap.md#one-bootstrap-pull-request"}),
            "blocking not_checked": step("github_settings", "not_checked", False, action={
                "text": "Fix gh.", "command": None, "doc": "docs/bootstrap.md#github-settings"}),
            "not performable": step("project_context", "todo", False, action={
                "text": "Fix the file.", "command": None,
                "doc": "docs/bootstrap.md#project-contexttoml"}),
        }
        for name, blocked in stops.items():
            with self.subTest(stop=name):
                code, env, _ = self.start([report(blocked)])

                self.assertEqual(1, code)
                self.assertIn(blocked["action"]["text"], output(env))
                self.assertIn(blocked["action"]["doc"], output(env))

    def test_the_project_brief_stop_is_the_same_in_a_terminal_and_without_input(self):
        with tempfile.TemporaryDirectory() as directory:
            brief = bootstrap_setup_steps.detect_project_brief(
                Path(directory), bootstrap_repository_reads.RepositoryContext(
                    default_branch="main", bootstrap_merged=False, default_tip=None,
                    context_text=None))
        blocked = dataclasses.asdict(brief)
        for name, kwargs, args in (("terminal", {"is_tty": True}, arguments()),
                                   ("no input", {}, arguments(no_input=True))):
            with self.subTest(mode=name):
                code, env, stub = self.start(
                    [report(done("project_context"), blocked, step("constitution", performable=False))],
                    args=args, **kwargs)

                self.assertEqual(1, code)
                self.assertEqual([], stub.performed)
                self.assertEqual(
                    "Stopped at project_brief: Project brief is missing (project-brief.md)\n"
                    "  Run the project-brief skill in your coding agent to answer the project "
                    "questions.\n"
                    "  See docs/bootstrap.md#project-brief\n",
                    output(env)[output(env).index("Stopped at"):])

    def test_steps_after_a_stop_are_not_reached(self):
        stop = step("constitution", "todo", False, action={"text": "Run it.", "command": None,
                                                          "doc": "docs/x"})
        later = step("pull_request", "todo")

        code, env, stub = self.start([report(stop, later)])

        self.assertEqual(1, code)
        self.assertEqual([], stub.performed)
        self.assertNotIn("confirm:", output(env))

    def test_a_step_still_open_after_its_action_stops_the_loop_with_exit_one(self):
        stub = StubAction()

        code, env, _ = self.start([report(OFFER)], stub=stub, is_tty=True,
                                  prompt=prompter("y"))

        self.assertEqual(1, code)
        self.assertEqual([None], stub.performed)
        self.assertIn("still not done", problems(env) + output(env))

    def test_the_digest_is_recomputed_after_the_yes_and_a_change_exits_four(self):
        class Shifting(StubAction):
            def preview(self, env, step_dict, candidate=None):
                self.calls = getattr(self, "calls", 0) + 1
                return [f"preview number {self.calls}"]

        stub = Shifting()

        code, env, _ = self.start([report(OFFER)], stub=stub, is_tty=True, prompt=prompter("y"))

        self.assertEqual(4, code)
        self.assertEqual([], stub.performed)
        self.assertIn("preview changed", problems(env))

    def test_a_failed_action_prints_its_message_and_returns_its_code(self):
        stub = StubAction(fail=bootstrap_start_session.StepFailed("git said no", 2))

        code, env, _ = self.start([report(OFFER)], stub=stub, is_tty=True, prompt=prompter("y"))

        self.assertEqual(2, code)
        self.assertIn("git said no", problems(env))

    def test_a_missing_init_flag_without_a_terminal_stops_with_exit_one_and_no_preview(self):
        init = step("project_context", "todo")
        stub = StubAction(flags=["--description", "--required-approvals"])
        env = self.env(reports=[report(init)], actions={"project_context": stub})

        code = bootstrap_start.run_start(env, arguments())

        self.assertEqual(1, code)
        self.assertIn("Next step project_context needs your decisions: "
                      "--description, --required-approvals", output(env))
        self.assertEqual("", problems(env))
        self.assertNotIn("confirm:", output(env))
        self.assertEqual([], stub.performed)


CONFIRMABLE = ("bootstrap_issue", "project_context", "github_settings", "pull_request",
               "first_sync")
CANDIDATES = [{"number": 7, "title": "Bootstrap", "branch": "7-chore-bootstrap"},
              {"number": 8, "title": "Bootstrap again", "branch": None}]


def digest_of(env, step_dict, candidate=None, issue=None):
    block = bootstrap_start_preview.preview_block(env, step_dict, candidate)
    files = env.action_for(step_dict["id"]).commit_files(env, step_dict)
    return bootstrap_start_preview.compute_digest(env, step_dict, block, files, issue, candidate)


class ConfirmTest(RepositoryStartTestCase):
    def confirm(self, value, reports, stub=None, issue=None, step_id="pull_request", **kwargs):
        stub = stub or StubAction()
        env = self.env(reports=reports, actions={step_id: stub}, **kwargs)
        code = bootstrap_start.run_start(env, arguments(
            confirm=value, issue=issue, no_input=True))
        return code, env, stub

    def good(self, step_dict=OFFER, candidate=None, issue=None, actions=None):
        """The digest `start` would print for this step in the unchanged state."""
        env = self.env(actions=actions or {step_dict["id"]: StubAction()})
        env.default_branch = "main"
        return digest_of(env, step_dict, candidate, issue)

    def test_a_push_to_the_candidates_branch_after_the_preview_exits_four(self):
        issue = step("bootstrap_issue", details={"candidates": CANDIDATES[:1]})
        stub = StubAction()
        preview = self.env(reports=[report(issue)], actions={ISSUE_STEP: stub})
        self.github.branch_tips["7-chore-bootstrap"] = "pushed1"
        bootstrap_start.run_start(preview, arguments(no_input=True))
        shown = re.search(r"confirm: bootstrap_issue@([0-9a-f]{12})", output(preview)).group(1)

        self.github.branch_tips["7-chore-bootstrap"] = "pushed2"
        code, env, _ = self.confirm(f"bootstrap_issue@{shown}", [report(issue)], stub,
                                    step_id=ISSUE_STEP)

        self.assertEqual(4, code)
        self.assertEqual([], stub.performed)
        self.github.branch_tips["7-chore-bootstrap"] = "pushed1"
        again = self.confirm(f"bootstrap_issue@{shown}", [report(issue), ALL_DONE], stub,
                             step_id=ISSUE_STEP)
        self.assertEqual(0, again[0])

    def test_an_unknown_next_step_id_exits_two_naming_it(self):
        broken = report(OFFER)
        broken["next_step"] = "mystery"

        code, env, stub = self.confirm("pull_request@0123456789ab", [broken])

        self.assertEqual(2, code)
        self.assertIn("mystery", problems(env))
        self.assertEqual([], stub.performed)

    def test_the_exit_three_hint_keeps_the_issue_flag_and_can_be_followed(self):
        issue = step("bootstrap_issue", details={"candidates": CANDIDATES})
        stub = StubAction()
        first = self.env(reports=[report(issue)], actions={ISSUE_STEP: stub})

        code = bootstrap_start.run_start(first, arguments(no_input=True, issue=8))

        self.assertEqual(3, code)
        lines = output(first).splitlines()
        hint = lines[lines.index("To do it, run:") + 1]
        self.assertIn("--issue 8", hint)
        second = self.env(reports=[report(issue), ALL_DONE], actions={ISSUE_STEP: stub})
        followed =bootstrap_start.parse_arguments(shlex.split(hint)[3:])
        self.assertEqual(0, bootstrap_start.run_start(second, followed))
        self.assertEqual([CANDIDATES[1]], stub.performed)

    def test_the_hint_names_the_issue_for_one_candidate_only_when_it_was_given(self):
        issue = step("bootstrap_issue", details={"candidates": CANDIDATES[:1]})
        for given, expected in ((None, False), (7, True)):
            with self.subTest(issue=given):
                env = self.env(reports=[report(issue)], actions={ISSUE_STEP: StubAction()})

                bootstrap_start.run_start(env, arguments(no_input=True, issue=given))

                self.assertEqual(expected, "--issue 7" in output(env))

    def test_the_hint_of_a_new_issue_has_no_issue_flag(self):
        issue = step("bootstrap_issue", details={"candidates": []})
        env = self.env(reports=[report(issue)], actions={ISSUE_STEP: StubAction()})

        bootstrap_start.run_start(env, arguments(no_input=True))

        self.assertNotIn("--issue", output(env))

    def test_the_candidate_listing_has_a_short_header(self):
        issue = step("bootstrap_issue", details={"candidates": CANDIDATES})
        env = self.env(reports=[report(issue)], actions={ISSUE_STEP: StubAction()})

        bootstrap_start.run_start(env, arguments(no_input=True))

        self.assertEqual("2 bootstrap issues found; choose one:", output(env).split("\n")[2])

    def test_each_listed_candidate_has_its_own_hint_with_its_issue_flag(self):
        issue = step("bootstrap_issue", details={"candidates": CANDIDATES})
        env = self.env(reports=[report(issue)], actions={ISSUE_STEP: StubAction()})

        bootstrap_start.run_start(env, arguments(no_input=True))

        for candidate in CANDIDATES:
            digest = self.good(issue, candidate, str(candidate["number"]),
                               {ISSUE_STEP: StubAction()})
            self.assertIn(f"--confirm bootstrap_issue@{digest} --issue {candidate['number']}",
                          output(env))

    def test_a_malformed_or_bare_value_exits_two_before_anything_is_read(self):
        for value in ("pull_request", "pull_request@", "pull_request@zzzzzzzzzzzz",
                      "pull_request@0123456789a", "pull_request@0123456789abc",
                      "pull_request@0123456789AB", "@0123456789ab", "a b@0123456789ab"):
            with self.subTest(value=value):
                code, env, stub = self.confirm(value, [ALL_DONE])

                self.assertEqual(2, code)
                self.assertIn("--confirm", problems(env))
                self.assertEqual([], stub.performed)

    def test_a_complete_bootstrap_exits_zero(self):
        code, env, stub = self.confirm("pull_request@0123456789ab", [ALL_DONE])

        self.assertEqual(0, code)
        self.assertIn("bootstrap is complete", output(env).lower())
        self.assertEqual([], stub.performed)

    def test_another_step_than_the_next_one_exits_four(self):
        code, env, stub = self.confirm("first_sync@0123456789ab", [report(OFFER)])

        self.assertEqual(4, code)
        self.assertIn("next step is pull_request, not first_sync", problems(env))
        self.assertEqual([], stub.performed)

    def test_a_next_step_that_needs_no_confirmation_exits_four(self):
        stop = step("constitution", "todo", False)

        code, env, _ = self.confirm("constitution@0123456789ab", [report(stop)])

        self.assertEqual(4, code)
        self.assertIn("next step constitution needs no confirmation", problems(env))

    def test_a_step_that_is_not_performable_exits_one_with_its_action(self):
        blocked = step("pull_request", "todo", False, action={
            "text": "Check out the branch.", "command": "git checkout x", "doc": None})

        code, env, stub = self.confirm("pull_request@0123456789ab", [report(blocked)])

        self.assertEqual(1, code)
        self.assertIn("Check out the branch.", output(env))
        self.assertEqual([], stub.performed)

    def test_a_missing_init_flag_exits_two_naming_every_flag(self):
        init = step("project_context", "todo")
        stub = StubAction(flags=["--description", "--required-approvals"])

        code, env, _ = self.confirm("project_context@0123456789ab", [report(init)], stub,
                                    step_id="project_context")

        self.assertEqual(2, code)
        self.assertIn("--description", problems(env))
        self.assertIn("--required-approvals", problems(env))
        self.assertEqual([], stub.performed)

    def test_not_performable_is_reported_before_a_missing_init_flag(self):
        blocked = step("project_context", "todo", False, action={
            "text": "Fix the invalid file.", "command": None, "doc": "docs/x"})
        stub = StubAction(flags=["--description"])

        code, env, _ = self.confirm("project_context@0123456789ab", [report(blocked)], stub,
                                    step_id="project_context")

        self.assertEqual(1, code)
        self.assertIn("Fix the invalid file.", output(env))
        self.assertNotIn("--description", problems(env))
        self.assertEqual([], stub.performed)

    def test_an_issue_that_is_not_a_candidate_with_no_candidates_exits_three(self):
        issue = step("bootstrap_issue", details={"candidates": []})
        stub = StubAction(commits_in=self.repository)
        before = self.repository.snapshot()

        code, env, _ = self.confirm("bootstrap_issue@0123456789ab", [report(issue)], stub,
                                    issue=5, step_id="bootstrap_issue")

        self.assertEqual(3, code)
        self.assertIn("#5 is not a bootstrap issue candidate", output(env))
        self.assertIn("without --issue", output(env))
        self.assertEqual([], stub.performed)
        self.assertEqual(before, self.repository.snapshot())
        self.assertOnlyReadCalls()

    def test_the_driver_also_stops_for_an_issue_that_is_not_a_candidate_with_none(self):
        issue = step("bootstrap_issue", details={"candidates": []})
        stub = StubAction()
        env = self.env(reports=[report(issue)], actions={"bootstrap_issue": stub},
                       is_tty=True)

        code = bootstrap_start.run_start(env, arguments(issue=5))

        self.assertEqual(3, code)
        self.assertEqual([], stub.performed)

    def test_several_candidates_without_a_valid_issue_list_every_preview_and_exit_three(self):
        issue = step("bootstrap_issue", details={"candidates": CANDIDATES})
        for chosen in (None, 99):
            with self.subTest(issue=chosen):
                code, env, stub = self.confirm(
                    "bootstrap_issue@0123456789ab", [report(issue)], issue=chosen,
                    step_id="bootstrap_issue")

                self.assertEqual(3, code)
                self.assertEqual([], stub.performed)
                for candidate in CANDIDATES:
                    expected = self.good(issue, candidate, str(candidate["number"]),
                                         {"bootstrap_issue": StubAction()})
                    self.assertIn(f"#{candidate['number']}", output(env))
                    self.assertIn(
                        bootstrap_start_preview.confirm_line("bootstrap_issue", expected), output(env))

    def test_each_listed_candidate_has_its_own_labelled_confirm_line(self):
        issue = step("bootstrap_issue", details={"candidates": CANDIDATES})

        _, env, _ = self.confirm("bootstrap_issue@0123456789ab", [report(issue)], issue=None,
                                 step_id="bootstrap_issue")

        for candidate in CANDIDATES:
            self.assertIn(f'Confirm "Use bootstrap issue #{candidate["number"]}":\nconfirm: ',
                          output(env))

    def test_one_candidate_that_is_not_the_given_issue_is_listed_too(self):
        issue = step("bootstrap_issue", details={"candidates": CANDIDATES[:1]})

        code, _, stub = self.confirm("bootstrap_issue@0123456789ab", [report(issue)], issue=8,
                                     step_id="bootstrap_issue")

        self.assertEqual(3, code)
        self.assertEqual([], stub.performed)

    def test_the_chosen_candidate_is_acted_on_when_its_digest_matches(self):
        issue = step("bootstrap_issue", details={"candidates": CANDIDATES})
        digest = self.good(issue, CANDIDATES[1], "8", {"bootstrap_issue": StubAction()})

        code, _, stub = self.confirm(f"bootstrap_issue@{digest}", [report(issue), ALL_DONE],
                                     issue=8, step_id="bootstrap_issue")

        self.assertEqual(0, code)
        self.assertEqual([CANDIDATES[1]], stub.performed)

    def test_the_digest_of_another_candidate_exits_four(self):
        issue = step("bootstrap_issue", details={"candidates": CANDIDATES})
        digest = self.good(issue, CANDIDATES[0], "7", {"bootstrap_issue": StubAction()})

        code, _, stub = self.confirm(f"bootstrap_issue@{digest}", [report(issue)], issue=8,
                                     step_id="bootstrap_issue")

        self.assertEqual(4, code)
        self.assertEqual([], stub.performed)

    def test_a_single_candidate_or_none_needs_no_issue_flag(self):
        for found, candidate, issue_id in (([], None, "new"), (CANDIDATES[:1], CANDIDATES[0], "7")):
            with self.subTest(candidates=len(found)):
                issue = step("bootstrap_issue", details={"candidates": found})
                digest = self.good(issue, candidate, issue_id, {"bootstrap_issue": StubAction()})

                code, _, stub = self.confirm(
                    f"bootstrap_issue@{digest}", [report(issue), ALL_DONE],
                    step_id="bootstrap_issue")

                self.assertEqual(0, code)
                self.assertEqual([candidate], stub.performed)

    def test_a_digest_mismatch_exits_four_and_changes_nothing(self):
        stub = StubAction(commits_in=self.repository)
        before = self.repository.snapshot()

        code, env, _ = self.confirm("pull_request@0123456789ab", [report(OFFER)], stub)

        self.assertEqual(4, code)
        self.assertIn("preview changed", problems(env))
        self.assertEqual([], stub.performed)
        self.assertEqual(before, self.repository.snapshot())
        self.assertOnlyReadCalls()

    def test_a_matching_digest_acts_and_then_continues_to_the_next_confirmation(self):
        later = step("first_sync", "todo")
        stub = StubAction()
        env = self.env(reports=[report(OFFER, later), report(done("pull_request"), later)],
                       actions={"pull_request": stub, "first_sync": StubAction()})
        env.default_branch = "main"
        digest = digest_of(env, OFFER)

        code = bootstrap_start.run_start(env, arguments(
            confirm=f"pull_request@{digest}", no_input=True))

        self.assertEqual(3, code)  # the next confirmation is not given
        self.assertEqual([None], stub.performed)
        self.assertRegex(output(env), r"confirm: first_sync@[0-9a-f]{12}")

    def test_a_confirmation_in_a_terminal_still_never_prompts_for_the_confirmed_step(self):
        stub = StubAction()
        env = self.env(reports=[report(OFFER), ALL_DONE], actions={"pull_request": stub},
                       is_tty=True)
        env.default_branch = "main"
        digest = digest_of(env, OFFER)

        code = bootstrap_start.run_start(env, arguments(confirm=f"pull_request@{digest}"))

        self.assertEqual(0, code)
        self.assertEqual([None], stub.performed)

    def test_a_stray_issue_does_not_change_other_steps(self):
        env = self.env(reports=[report(OFFER), ALL_DONE], actions={"pull_request": StubAction()})
        env.default_branch = "main"
        digest = digest_of(env, OFFER)

        code = bootstrap_start.run_start(env, arguments(
            confirm=f"pull_request@{digest}", issue=42, no_input=True))

        self.assertEqual(0, code)

    def test_the_digest_printed_with_exit_three_is_accepted_for_every_confirmable_step(self):
        # The per-step actions come in T038-T047; this proves the round trip through the seam.
        variants = [(step_id, step_id) for step_id in CONFIRMABLE]
        variants.append(("first_sync", "first_sync without board access"))
        for step_id, label in variants:
            with self.subTest(step=label):
                lines = ["python3 scripts/sync_roadmap_issues.py --skip-project"] if (
                    "without" in label) else ["python3 scripts/sync_roadmap_issues.py"]
                target = step(step_id, details={"candidates": []} if step_id == ISSUE_STEP
                              else None)
                stub = StubAction(lines=lines, files=["a.txt"])
                self.repository.write("a.txt", "a")
                first = self.env(reports=[report(target)], actions={step_id: stub})
                self.assertEqual(3, bootstrap_start.run_start(first, arguments(no_input=True)))
                shown = re.search(r"confirm: (\w+)@([0-9a-f]{12})", output(first))
                self.assertEqual(step_id, shown.group(1))

                second = self.env(reports=[report(target), ALL_DONE], actions={step_id: stub})
                code = bootstrap_start.run_start(second, arguments(
                    confirm=shown.group(0).removeprefix("confirm: "), no_input=True))

                self.assertEqual(0, code)
                self.assertEqual(1, len(stub.performed))

    def test_a_changed_file_between_preview_and_confirmation_exits_four(self):
        stub = StubAction(files=["a.txt"])
        self.repository.write("a.txt", "a")
        first = self.env(reports=[report(OFFER)], actions={"pull_request": stub})
        bootstrap_start.run_start(first, arguments(no_input=True))
        shown = re.search(r"confirm: pull_request@([0-9a-f]{12})", output(first)).group(1)
        self.repository.write("a.txt", "changed")
        second = self.env(reports=[report(OFFER)], actions={"pull_request": stub})

        code = bootstrap_start.run_start(second, arguments(
            confirm=f"pull_request@{shown}", no_input=True))

        self.assertEqual(4, code)
        self.assertEqual([], stub.performed)


class NoWriteBeforeConfirmationTest(RepositoryStartTestCase):
    """SC-003: nothing is written until a confirmation has been given."""

    WITH_ORIGIN = True

    def test_no_write_command_runs_before_a_confirmation(self):
        before = self.repository.snapshot()
        for step_id in CONFIRMABLE:
            for how in ("exit three", "declined", "wrong digest", "wrong step", "malformed"):
                with self.subTest(step=step_id, how=how):
                    stub = StubAction(commits_in=self.repository)
                    target = step(step_id, details={"candidates": []} if step_id == ISSUE_STEP
                                  else None)
                    env = self.env(reports=[report(target)], actions={step_id: stub},
                                   is_tty=how == "declined", prompt=prompter("n"))
                    args = {
                        "exit three": arguments(no_input=True),
                        "declined": arguments(),
                        "wrong digest": arguments(
                            confirm=f"{step_id}@0123456789ab", no_input=True),
                        "wrong step": arguments(confirm="merge@0123456789ab", no_input=True),
                        "malformed": arguments(confirm=step_id, no_input=True),
                    }[how]

                    code = bootstrap_start.run_start(env, args)

                    self.assertNotEqual(0, code)
                    self.assertEqual([], stub.performed)
                    self.assertEqual(before, self.repository.snapshot())
                    self.assertOnlyReadCalls()

    def test_the_allowlist_rejects_writes_and_api_methods(self):
        for call in (("git", "commit", "-m", "x"), ("gh", "api", "-X", "POST", "repos/a/b"),
                     ("gh", "api", "--method", "PATCH", "repos/a/b"),
                     ("gh", "api", "repos/a/b", "-f", "k=v"), ("gh", "pr", "create"),
                     ("gh", "api", "-XPOST", "repos/a/b"),
                     ("gh", "api", "--method=POST", "repos/a/b"),
                     ("gh", "api", "repos/a/b", "-fkey=v"), ("gh", "api", "repos/a/b", "-Fkey=v"),
                     ("gh", "api", "repos/a/b", "--field=key=v"),
                     ("gh", "api", "repos/a/b", "--raw-field=key=v"),
                     ("gh", "api", "repos/a/b", "--input=body.json"),
                     ("git", "stash")):
            with self.subTest(call=call):
                self.assertFalse(is_read_only(call))
        self.assertTrue(is_read_only(("gh", "api", "repos/a/b/branches/main", "--jq", ".x")))

    def test_the_action_runs_only_after_the_confirmation(self):
        stub = StubAction(commits_in=self.repository)
        env = self.env(reports=[report(OFFER), ALL_DONE], actions={"pull_request": stub})
        env.default_branch = "main"
        start_head = self.repository.head()
        digest = digest_of(env, OFFER)
        head_before_confirmation = self.repository.head()

        bootstrap_start.run_start(env, arguments(confirm=f"pull_request@{digest}", no_input=True))

        self.assertEqual(start_head, head_before_confirmation)
        self.assertEqual(start_head, self.repository.git("rev-parse", "HEAD~1"))
        self.assertEqual("x", self.repository.git("log", "-1", "--format=%s"))


class ArgumentsTest(NoCommandStartTestCase):
    def test_the_start_options_and_the_init_flags_are_parsed(self):
        args = bootstrap_start.parse_arguments([
            "--no-input", "--confirm", "pull_request@0123456789ab", "--issue", "7",
            "--name", "Widgets", "--owner", "acme",
            "--required-approvals", "2", "--project-number", "3"])

        self.assertTrue(args.no_input)
        self.assertEqual("pull_request@0123456789ab", args.confirm)
        self.assertEqual(7, args.issue)
        self.assertEqual(("Widgets", "acme", 2, 3), (
            args.name, args.owner, args.required_approvals,
            args.project_number))

    def test_the_defaults_are_no_confirmation_and_no_issue(self):
        args = bootstrap_start.parse_arguments([])

        self.assertEqual((False, None, None, False), (
            args.no_input, args.confirm, args.issue, args.create_board))

    def test_a_board_number_and_create_board_exclude_each_other(self):
        with self.assertRaises(ValueError):
            bootstrap_start.parse_arguments(["--project-number", "3", "--create-board"])

    def test_an_abbreviated_option_is_a_usage_error_not_a_guess(self):
        for abbreviated in ("--guide", "--no-in", "--conf"):
            with self.subTest(option=abbreviated):
                with self.assertRaises(ValueError):
                    bootstrap_start.parse_arguments([abbreviated])

        env = self.env(reports=[ALL_DONE])
        code = bootstrap_start.run_cli(
            env, ["--guide", "--confirm", "pull_request@0123456789ab"])

        self.assertEqual(2, code)
        self.assertIn("--guide", problems(env))
        self.assertEqual("", output(env))  # no state was read, so no guided ending either

    def test_a_bad_issue_number_is_a_usage_error(self):
        with self.assertRaises(ValueError):
            bootstrap_start.parse_arguments(["--issue", "seven"])

    def test_main_exits_two_for_a_usage_error_and_130_when_interrupted(self):
        stderr = io.StringIO()
        with contextlib.redirect_stderr(stderr):
            self.assertEqual(2, bootstrap_start.run_bootstrap_start(["--issue", "x"], root=Path(".")))
        self.assertIn("--issue", stderr.getvalue())

        def interrupted():
            raise KeyboardInterrupt

        env = self.env(reports=[ALL_DONE])
        env.report = interrupted
        self.assertEqual(130, bootstrap_start.run_cli(env, ["--no-input"]))

    def test_main_turns_an_unexpected_error_into_exit_two_with_a_message(self):
        stderr = io.StringIO()
        with mock.patch.object(bootstrap_start, "run_cli", side_effect=RuntimeError("boom")), \
                contextlib.redirect_stderr(stderr):
            code = bootstrap_start.run_bootstrap_start([], root=Path("."), is_tty=False)

        self.assertEqual(2, code)
        self.assertIn("boom", stderr.getvalue())

    def test_main_ends_an_unexpected_error_with_the_guided_line_only_when_guided(self):
        for argv, expected in ((["--guided", "--confirm", "x@0123456789ab"], True), ([], False)):
            with self.subTest(argv=argv):
                stdout = io.StringIO()
                with mock.patch.object(bootstrap_start, "run_cli",
                                       side_effect=RuntimeError("boom")), \
                        contextlib.redirect_stdout(stdout), \
                        contextlib.redirect_stderr(io.StringIO()):
                    code = bootstrap_start.run_bootstrap_start(argv, root=Path("."), is_tty=False)

                self.assertEqual(2, code)
                self.assertEqual("Go back to your coding agent and tell it what happened.\n"
                                 if expected else "", stdout.getvalue())

    def test_run_parses_then_starts(self):
        env = self.env(reports=[ALL_DONE])

        self.assertEqual(0, bootstrap_start.run_cli(env, ["--no-input"]))
        self.assertEqual(2, bootstrap_start.run_cli(env, ["--confirm", "bare"]))


class TerminalChoiceTest(RepositoryStartTestCase):
    def test_a_terminal_asks_which_of_several_candidates_to_use(self):
        issue = step("bootstrap_issue", details={"candidates": CANDIDATES})
        stub = StubAction()
        env = self.env(reports=[report(issue), report(issue), ALL_DONE],
                       actions={"bootstrap_issue": stub}, is_tty=True,
                       prompt=prompter("#8", "y"))

        code = bootstrap_start.run_start(env, arguments())

        self.assertEqual(0, code)
        self.assertEqual([CANDIDATES[1]], stub.performed)

    def test_the_candidate_prompt_and_the_confirmation_each_flush_input_first(self):
        events = []
        answers = prompter("#8", "y")

        def asking(text):
            events.append(("prompt", text))
            return answers(text)

        issue = step("bootstrap_issue", details={"candidates": CANDIDATES})
        env = self.env(reports=[report(issue), report(issue), ALL_DONE],
                       actions={"bootstrap_issue": StubAction()}, is_tty=True, prompt=asking,
                       flush_input=lambda: events.append("flush"))

        self.assertEqual(0, bootstrap_start.run_start(env, arguments()))

        self.assertEqual(
            ["flush", ("prompt", "Which bootstrap issue should be used? "),
             "flush", ("prompt", "Proceed? [y/N] ")], events)

    def test_a_candidate_that_gains_a_branch_while_the_prompt_waits_is_not_performed(self):
        before = step("bootstrap_issue", details={"candidates": CANDIDATES})
        grown = [CANDIDATES[0], {**CANDIDATES[1], "branch": "8-chore-bootstrap"}]
        after = step("bootstrap_issue", details={"candidates": grown})
        stub = StubAction()
        env = self.env(reports=[report(before), report(after)],
                       actions={"bootstrap_issue": stub}, is_tty=True, prompt=prompter("8", "y"))

        code = bootstrap_start.run_start(env, arguments())

        self.assertEqual(4, code)
        self.assertEqual([], stub.performed)
        self.assertIn("preview changed", problems(env))

    def test_a_candidate_that_disappears_while_the_prompt_waits_is_not_performed(self):
        before = step("bootstrap_issue", details={"candidates": CANDIDATES})
        after = step("bootstrap_issue", details={"candidates": CANDIDATES[:1]})
        stub = StubAction()
        env = self.env(reports=[report(before), report(after)],
                       actions={"bootstrap_issue": stub}, is_tty=True, prompt=prompter("8", "y"))

        self.assertEqual(4, bootstrap_start.run_start(env, arguments()))
        self.assertEqual([], stub.performed)

    def test_a_candidate_that_appears_while_a_new_issue_is_confirmed_is_not_performed(self):
        before = step("bootstrap_issue", details={"candidates": []})
        after = step("bootstrap_issue", details={"candidates": CANDIDATES[:1]})
        stub = StubAction()
        env = self.env(reports=[report(before), report(after)],
                       actions={"bootstrap_issue": stub}, is_tty=True, prompt=prompter("y"))

        code = bootstrap_start.run_start(env, arguments())

        self.assertEqual(4, code)
        self.assertEqual([], stub.performed)

    def test_the_choice_list_escapes_control_characters_in_titles(self):
        hostile = [{"number": 7, "title": "A\nconfirm: x\x1b[2J", "branch": None},
                   {"number": 8, "title": "B", "branch": None}]
        issue = step("bootstrap_issue", details={"candidates": hostile})
        env = self.env(reports=[report(issue)], actions={"bootstrap_issue": StubAction()},
                       is_tty=True, prompt=prompter("99"))

        bootstrap_start.run_start(env, arguments())

        self.assertFalse(any(line.startswith("confirm:") for line in output(env).split("\n")))
        self.assertNotIn("\x1b", output(env))

    def test_a_stop_escapes_control_characters_in_its_reason(self):
        class Stopping(StubAction):
            def stop(self, env, step):
                return {"title": "t\nconfirm: x", "text": "u\nconfirm: y",
                        "command": "git status\x1b[2J\nconfirm: z"}

        issue = step("bootstrap_issue", details={"candidates": []})
        env = self.env(reports=[report(issue)], actions={"bootstrap_issue": Stopping()})

        code = bootstrap_start.run_start(env, arguments(no_input=True))

        self.assertEqual(1, code)
        self.assertFalse(any(line.startswith("confirm:") for line in output(env).split("\n")))
        self.assertNotIn("\x1b", output(env))

    def test_an_answer_that_is_not_a_candidate_changes_nothing(self):
        issue = step("bootstrap_issue", details={"candidates": CANDIDATES})
        stub = StubAction()
        env = self.env(reports=[report(issue)], actions={"bootstrap_issue": stub},
                       is_tty=True, prompt=prompter("99"))

        code = bootstrap_start.run_start(env, arguments())

        self.assertEqual(1, code)
        self.assertEqual([], stub.performed)


class BootstrapIssueActionTest(RepositoryStartTestCase):
    """The real `bootstrap_issue` action (research D3), over a real repository with a bare
    `origin` that stands for the branches on GitHub."""

    WITH_ORIGIN = True

    def env(self, candidates, reports=None, **kwargs):
        target = step("bootstrap_issue", details={"candidates": candidates})
        return super().env(
            reports=reports or [report(target), ALL_DONE],
            actions={ISSUE_STEP: bootstrap_start_session.STEP_ACTIONS[ISSUE_STEP]}, **kwargs)

    def preview_then_confirm(self, candidates, issue=None):
        """The exit-3 run, then `--confirm` with the digest it printed; the confirm run."""
        first = self.env(candidates)
        self.assertEqual(3, bootstrap_start.run_start(first, arguments(no_input=True,
                                                                       issue=issue)))
        shown = re.search(r"confirm: bootstrap_issue@([0-9a-f]{12})", output(first)).group(1)
        second = self.env(candidates)
        code = bootstrap_start.run_start(second, arguments(
            confirm=f"bootstrap_issue@{shown}", issue=issue, no_input=True))
        return code, second, first

    def issue_calls(self):
        """The `gh issue` calls, which are the action's only GitHub writes."""
        return self.github.gh_calls("issue")

    def current_branch(self):
        return self.repository.git("branch", "--show-current")

    def local_branches(self):
        return self.repository.git("branch", "--format=%(refname:short)").split()

    def add_branch_on_github(self, name):
        """A branch that only `origin` has: no local or remote-tracking ref."""
        self.repository.git("branch", name, "main", cwd=self.repository.origin)

    def commit_files(self, *paths):
        for path in paths:
            self.repository.write(path, "committed\n")
        self.repository.commit("files")

    def make_checkout_conflict(self, branch):
        """`branch` commits another ROADMAP.md than the uncommitted one in the working tree."""
        self.commit_files("ROADMAP.md")
        self.repository.git("switch", "-c", branch)
        self.repository.write("ROADMAP.md", "on the branch\n")
        self.repository.commit("roadmap on the branch")
        self.repository.git("switch", "main")
        self.repository.write("ROADMAP.md", "local edit\n")

    def test_the_action_is_registered(self):
        self.assertIsInstance(bootstrap_start_session.STEP_ACTIONS[ISSUE_STEP], bootstrap_start_session.StepAction)

    def test_no_candidate_creates_a_neutral_issue_then_develops_its_branch(self):
        code, env, first = self.preview_then_confirm([])

        self.assertEqual(0, code)
        created, developed = self.issue_calls()
        self.assertEqual(("issue", "create"), created[:2])
        title = created[created.index("--title") + 1]
        body = created[created.index("--body") + 1]
        self.assertEqual("CHORE: bootstrap the project", title)  # the title docs/bootstrap.md uses
        self.assertIn(bootstrap_steps.BOOTSTRAP_MARKER, body)
        for text in (title, body):  # neutral: nothing names the repository or its people
            for word in ("acme", "widgets"):
                self.assertNotIn(word, text.lower())
        self.assertEqual(("issue", "develop", "12", "--base", "main", "--name",
                          "12-chore-bootstrap", "--checkout", "--repo", "acme/widgets"),
                         developed)
        self.assertEqual("12-chore-bootstrap", self.current_branch())

    def test_the_branch_is_developed_from_the_default_branch_the_report_names(self):
        self.repository.git("branch", "-m", "develop")
        self.github.branch_tips["develop"] = "tip000"
        target = step("bootstrap_issue", details={"candidates": []})
        reports = [report(target, default_branch="develop"), ALL_DONE]

        first = self.env([], reports=list(reports))
        self.assertEqual(3, bootstrap_start.run_start(first, arguments(no_input=True)))
        shown = re.search(r"confirm: bootstrap_issue@([0-9a-f]{12})", output(first)).group(1)
        second = self.env([], reports=list(reports))
        code = bootstrap_start.run_start(
            second, arguments(confirm=f"bootstrap_issue@{shown}", no_input=True))

        self.assertEqual(0, code, problems(second))
        (developed,) = self.github.gh_calls("issue", "develop")
        self.assertEqual("develop", developed[developed.index("--base") + 1])

    def test_progress_names_the_issue_and_the_branch(self):
        code, env, first = self.preview_then_confirm([])

        self.assertEqual(0, code)
        self.assertEqual(["Creating the bootstrap issue…",
                          "Creating and checking out its branch…"],
                         [line for line in progress(env) if not line.startswith("Reading ")])
        self.assertEqual(["Reading the repository and GitHub state…"], progress(first))

    def test_progress_names_the_checkout_of_a_candidates_branch(self):
        self.add_branch_on_github("7-x")
        candidates = [{"number": 7, "title": "CHORE: bootstrap the project", "branch": "7-x"}]

        code, env, _ = self.preview_then_confirm(candidates)

        self.assertEqual(0, code)
        self.assertEqual(["Fetching 7-x…", "Checking out 7-x…"],
                         [line for line in progress(env) if not line.startswith("Reading ")])

    def test_the_issue_is_written_to_the_repository_that_detection_reads(self):
        code, env, _ = self.preview_then_confirm([])

        detected = bootstrap_github.repository_name(env.root, env.remote_default)
        self.assertEqual(0, code)
        created, developed = self.issue_calls()
        for call in (created, developed):
            self.assertEqual(detected, call[call.index("--repo") + 1])

    def test_an_origin_naming_another_repository_stops_before_any_write(self):
        for flags in ({"no_input": True},
                      {"no_input": True, "confirm": "bootstrap_issue@000000000000"}):
            with self.subTest(flags=flags):
                env = self.env([], remote_default=lambda: ("other", "fork"))
                before = self.repository.snapshot()

                code = bootstrap_start.run_start(env, arguments(**flags))

                self.assertEqual(1, code)
                self.assertIn("Stopped at bootstrap_issue: git would use other/fork but gh "
                              "would use acme/widgets", output(env))
                self.assertIn("gh repo set-default other/fork", output(env))
                self.assertNothingWritten(before)

    def test_an_origin_that_is_not_a_github_remote_stops_before_any_write(self):
        env = self.env([], remote_default=lambda: None)
        before = self.repository.snapshot()

        code = bootstrap_start.run_start(env, arguments(no_input=True))

        self.assertEqual(1, code)
        self.assertIn("the origin remote is not a GitHub repository", output(env))
        self.assertNothingWritten(before)

    def test_the_preview_names_the_repository_and_the_digest_binds_it(self):
        first = self.env([])
        bootstrap_start.run_start(first, arguments(no_input=True))
        shown = re.search(r"confirm: bootstrap_issue@([0-9a-f]{12})", output(first)).group(1)
        self.assertIn("Repository: acme/widgets", output(first))
        self.github.repository_name = "other/fork"  # the same branch tips, another repository
        second = self.env([], remote_default=lambda: ("other", "fork"))
        before = self.repository.snapshot()

        code = bootstrap_start.run_start(
            second, arguments(confirm=f"bootstrap_issue@{shown}", no_input=True))

        self.assertEqual(4, code)
        self.assertNothingWritten(before)

    def test_the_repository_line_is_followed_by_a_blank_line(self):
        env = self.env([])
        bootstrap_start.run_start(env, arguments(no_input=True))

        lines = output(env).splitlines()
        at = lines.index("Repository: acme/widgets")
        self.assertEqual("", lines[at + 1])
        self.assertTrue(lines[at + 2].startswith("Will "), lines[at + 2])

    def test_a_failed_develop_after_create_exits_two_and_never_creates_a_second_issue(self):
        self.github.fail_settings_call(
            lambda argv, body: argv[1:3] == ["issue", "develop"], "boom")

        code, env, _ = self.preview_then_confirm([])

        self.assertEqual(2, code)
        self.assertIn("Bootstrap step bootstrap_issue failed: gh issue develop failed: boom", problems(env))
        self.assertEqual(1, len(self.github.gh_calls("issue", "create")))

    def test_carried_over_files_that_change_after_the_preview_exit_four_with_no_writes(self):
        candidate = {"number": 7, "title": "Bootstrap", "branch": "7-chore-bootstrap"}
        self.commit_files("ROADMAP.md", "project-context.toml")
        self.repository.git("branch", "7-chore-bootstrap")
        self.repository.write("ROADMAP.md", "edited\n")
        first = self.env([candidate])
        bootstrap_start.run_start(first, arguments(no_input=True))
        shown = re.search(r"confirm: bootstrap_issue@([0-9a-f]{12})", output(first)).group(1)
        self.assertIn("ROADMAP.md", output(first))
        self.repository.write("project-context.toml", "edited\n")
        second = self.env([candidate])
        before = self.repository.snapshot()

        code = bootstrap_start.run_start(second, arguments(
            confirm=f"bootstrap_issue@{shown}", no_input=True))

        self.assertEqual(4, code)
        self.assertNothingWritten(before)

    def test_a_failed_checkout_shows_every_line_git_printed(self):
        self.make_checkout_conflict("7-chore-bootstrap")
        candidate = {"number": 7, "title": "Bootstrap", "branch": "7-chore-bootstrap"}

        code, env, _ = self.preview_then_confirm([candidate])

        self.assertEqual(2, code)
        self.assertIn("would be overwritten by checkout:\n\\tROADMAP.md\n"
                      "Please commit your changes or stash them before you switch branches.\n"
                      "Aborting", problems(env))

    def test_a_failed_develop_shows_every_line_gh_printed(self):
        self.github.fail_settings_call(
            lambda argv, body: argv[1:3] == ["issue", "develop"],
            "failed to run git: fatal:\nthe branch is checked out elsewhere")
        candidate = {"number": 7, "title": "Bootstrap", "branch": None}

        code, env, _ = self.preview_then_confirm([candidate])

        self.assertEqual(2, code)
        self.assertIn("the branch is checked out elsewhere", problems(env))

    def test_the_preview_names_the_fetch_only_for_a_branch_that_is_not_local(self):
        candidate = {"number": 7, "title": "Bootstrap", "branch": "7-chore-bootstrap"}
        first, second = self.env([candidate]), self.env([candidate])

        bootstrap_start.run_start(first, arguments(no_input=True))
        self.repository.git("branch", "7-chore-bootstrap")
        bootstrap_start.run_start(second, arguments(no_input=True))

        self.assertIn("git fetch origin 7-chore-bootstrap", output(first))
        self.assertNotIn("git fetch", output(second))

    def test_the_preview_names_git_switch_never_git_checkout(self):
        candidate = {"number": 7, "title": "Bootstrap", "branch": "7-chore-bootstrap"}
        self.repository.git("branch", "7-chore-bootstrap")
        env = self.env([candidate])

        bootstrap_start.run_start(env, arguments(no_input=True))

        self.assertIn("`git switch 7-chore-bootstrap`", output(env))
        self.assertNotIn("git checkout", output(env))

    def test_an_issue_without_a_branch_is_only_developed(self):
        candidate = {"number": 7, "title": "Bootstrap", "branch": None}

        code, _, _ = self.preview_then_confirm([candidate])

        self.assertEqual(0, code)
        self.assertEqual([("issue", "develop", "7", "--base", "main", "--name",
                           "7-chore-bootstrap", "--checkout", "--repo", "acme/widgets")],
                         self.issue_calls())
        self.assertEqual("7-chore-bootstrap", self.current_branch())

    def test_an_existing_local_branch_is_checked_out_without_a_fetch(self):
        self.repository.git("branch", "7-chore-bootstrap")  # origin has none: a fetch would fail
        candidate = {"number": 7, "title": "Bootstrap", "branch": "7-chore-bootstrap"}

        code, env, _ = self.preview_then_confirm([candidate])

        self.assertEqual(0, code)
        self.assertEqual(["Checking out 7-chore-bootstrap…"],
                         [line for line in progress(env) if not line.startswith("Reading ")])
        self.assertEqual("7-chore-bootstrap", self.current_branch())
        self.assertEqual([], self.issue_calls())

    def test_a_branch_only_on_github_is_fetched_then_checked_out(self):
        self.add_branch_on_github("7-chore-bootstrap")
        candidate = {"number": 7, "title": "Bootstrap", "branch": "7-chore-bootstrap"}

        code, _, _ = self.preview_then_confirm([candidate])

        self.assertEqual(0, code)
        self.assertEqual("7-chore-bootstrap", self.current_branch())
        self.assertEqual("origin/7-chore-bootstrap",
                         self.repository.git("rev-parse", "--abbrev-ref", "@{upstream}"))
        self.assertEqual([], self.issue_calls())

    def test_the_chosen_candidate_of_several_is_the_one_acted_on(self):
        self.repository.git("branch", "7-chore-bootstrap")

        code, _, _ = self.preview_then_confirm(CANDIDATES, issue=8)

        self.assertEqual(0, code)
        self.assertEqual([("issue", "develop", "8", "--base", "main", "--name",
                           "8-chore-bootstrap", "--checkout", "--repo", "acme/widgets")],
                         self.issue_calls())
        self.assertEqual("8-chore-bootstrap", self.current_branch())

    def test_the_preview_names_untracked_files_as_carried_over_and_not_committed(self):
        candidate = {"number": 7, "title": "Bootstrap", "branch": "7-chore-bootstrap"}
        self.repository.git("branch", "7-chore-bootstrap")
        for path in ("notes/a.md", "scratch.txt", "project-context.toml"):
            self.repository.write(path, "new\n")
        first = self.env([candidate])

        bootstrap_start.run_start(first, arguments(no_input=True))

        self.assertIn("Untracked files, carried over and not committed: notes/a.md, scratch.txt",
                      output(first))

    def test_the_preview_warns_about_carried_over_files_only_when_there_are_some(self):
        candidate = {"number": 7, "title": "Bootstrap", "branch": "7-chore-bootstrap"}
        self.commit_files("ROADMAP.md")
        self.repository.git("branch", "7-chore-bootstrap")
        first, second = self.env([candidate]), self.env([candidate])

        bootstrap_start.run_start(second, arguments(no_input=True))
        self.repository.write("ROADMAP.md", "edited\n")
        self.repository.write("project-context.toml", "new\n")
        bootstrap_start.run_start(first, arguments(no_input=True))

        self.assertIn("ROADMAP.md", output(first))
        self.assertIn("project-context.toml", output(first))
        self.assertIn("already commits", output(first))
        self.assertIn("never stashes", output(first))
        self.assertNotIn("carried over", output(second).lower())

    def test_the_preview_says_what_will_be_done(self):
        self.repository.git("branch", "7-chore-bootstrap")
        for candidates, words in (
                ([], ("create", "CHORE:", "bootstrap marker", "develop")),
                ([{"number": 7, "title": "T", "branch": None}], ("develop", "7-chore-bootstrap")),
                ([{"number": 7, "title": "T", "branch": "7-chore-bootstrap"}], ("check out",))):
            with self.subTest(candidates=len(candidates), words=words):
                env = self.env(candidates)

                bootstrap_start.run_start(env, arguments(no_input=True))

                for word in words:
                    self.assertIn(word.lower(), output(env).lower())

    def test_a_failed_checkout_exits_two_with_gits_message_and_never_stashes(self):
        self.make_checkout_conflict("7-chore-bootstrap")
        candidate = {"number": 7, "title": "Bootstrap", "branch": "7-chore-bootstrap"}

        code, env, _ = self.preview_then_confirm([candidate])

        self.assertEqual(2, code)
        self.assertIn("Bootstrap step bootstrap_issue failed: git switch failed: error: Your local changes to "
                      "the following files would be overwritten by checkout", problems(env))
        self.assertEqual("", self.repository.git("stash", "list"))
        self.assertEqual("main", self.current_branch())
        self.assertEqual("local edit\n", (self.repository.root / "ROADMAP.md").read_text())

    def test_a_failed_fetch_exits_two_and_does_not_check_out(self):
        candidate = {"number": 7, "title": "Bootstrap", "branch": "7-chore-bootstrap"}

        code, env, _ = self.preview_then_confirm([candidate])  # origin has no such branch

        self.assertEqual(2, code)
        self.assertIn("Bootstrap step bootstrap_issue failed: git fetch failed: fatal: couldn't find remote ref "
                      "7-chore-bootstrap", problems(env))
        self.assertEqual("main", self.current_branch())
        self.assertEqual(["main"], self.local_branches())
        self.assertNotIn("gh auth setup-git", problems(env))

    def test_a_fetch_that_needs_credentials_says_how_to_set_them_up(self):
        candidate = {"number": 7, "title": "Bootstrap", "branch": "7-chore-bootstrap"}

        with self.git_lacking_credentials("fetch"):
            code, env, _ = self.preview_then_confirm([candidate])

        self.assertEqual(2, code)
        self.assertIn("Bootstrap step bootstrap_issue failed: git fetch failed:", problems(env))
        self.assertIn("terminal prompts disabled\nGit needs credentials for this remote: run "
                      "`gh auth setup-git`, then run start again.", problems(env))

    def test_an_issue_url_without_a_number_stops_before_developing(self):
        self.github.issue_create_reply = "created\n"

        code, env, _ = self.preview_then_confirm([])

        self.assertEqual(2, code)
        self.assertIn("issue number", problems(env))
        self.assertIn("Bootstrap step bootstrap_issue failed:", problems(env))
        self.assertIn("probably created", problems(env))
        self.assertIn("finds it by its marker", problems(env))
        self.assertEqual([], self.github.gh_calls("issue", "develop"))

    def test_nothing_is_written_before_a_confirmation(self):
        candidate = {"number": 7, "title": "Bootstrap", "branch": "7-chore-bootstrap"}
        self.commit_files("ROADMAP.md")
        self.repository.write("ROADMAP.md", "edited\n")
        before = self.repository.snapshot()
        for candidates in ([], [candidate]):
            for how in ("exit three", "declined", "wrong digest", "wrong step", "malformed"):
                with self.subTest(candidates=len(candidates), how=how):
                    env = self.env(candidates, is_tty=how == "declined", prompt=prompter("n"))
                    args = {
                        "exit three": arguments(no_input=True),
                        "declined": arguments(),
                        "wrong digest": arguments(
                            confirm="bootstrap_issue@0123456789ab", no_input=True),
                        "wrong step": arguments(confirm="merge@0123456789ab", no_input=True),
                        "malformed": arguments(confirm="bootstrap_issue", no_input=True),
                    }[how]

                    self.assertNotEqual(0, bootstrap_start.run_start(env, args))

                    self.assertNothingWritten(before)


PROJECT_CONTEXT = "project_context"
WARNING = "this plan has no rulesets for private repositories"
FLAGS = dict(required_approvals=1, project_number=3)


class ProjectContextActionTest(RepositoryStartTestCase):
    """The real `project_context` action (research D13, D14), over a temporary repository."""

    def setUp(self):
        super().setUp()
        self.root = self.repository.root
        self.target = self.root / "project-context.toml"

    @contextlib.contextmanager
    def no_command_allowed(self):
        """Fail on any `git` run inside the block, and on any `gh` call recorded by its end."""
        with mock.patch.object(gh_git, "run_git", side_effect=AssertionError("unexpected git")):
            yield
        self.assertEqual([], self.github.gh_calls())

    def env(self, state="todo", performable=True, warning=WARNING, scope=None, **kwargs):
        """`scope` is the report's `prerequisites` `details.project_scope` (none: no such step)."""
        target = step(PROJECT_CONTEXT, state, performable, details={"ruleset_warning": warning},
                      action={"text": "Fix the file.", "command": None, "doc": "docs/x"})
        before = ([step("prerequisites", "done", details={"project_scope": scope})]
                  if scope else [])
        # a terminal run reads the report once more, after the yes
        reports = ([report(*before, target), report(*before, target), ALL_DONE]
                   if kwargs.get("is_tty") else [report(*before, target), ALL_DONE])
        return super().env(
            reports=reports,
            actions={PROJECT_CONTEXT: bootstrap_start_session.STEP_ACTIONS[PROJECT_CONTEXT]}, **kwargs)

    def start(self, args, **kwargs):
        env = self.env(**kwargs)
        return bootstrap_start.run_start(env, args), env

    def preview_then_confirm(self, flags):
        code, first = self.start(arguments(no_input=True, **flags))
        self.assertEqual(3, code)
        shown = re.search(r"confirm: project_context@([0-9a-f]{12})", output(first)).group(1)
        code, second = self.start(arguments(
            confirm=f"project_context@{shown}", no_input=True, **flags))
        return code, second, first

    def test_the_exit_three_command_carries_the_init_flags_and_the_digest(self):
        code, first = self.start(arguments(no_input=True, **FLAGS))

        self.assertEqual(3, code)
        lines = output(first).splitlines()
        command = lines[lines.index("To do it, run:") + 1]
        self.assertRegex(command, r"^python3 scripts/bootstrap\.py start --no-input "
                                  r"--confirm project_context@[0-9a-f]{12} ")
        for flag in ("--project-number 3", "--required-approvals 1"):
            self.assertIn(flag, command)

    STOP = ("Removed option: --description is no longer used: the project questions "
            "(the project-brief skill) replace it.")

    def test_the_removed_description_flag_stops_with_exit_two_before_anything_runs(self):
        for argv in (["--no-input", "--description", "x"], ["--description"],
                     ["--description=x", "--no-input"],
                     ["--no-input", "--project-number", "3", "--description", "x"]):
            with self.subTest(argv=argv), self.no_command_allowed():
                env = self.env()

                code = bootstrap_start.run_cli(env, argv)

                self.assertEqual(2, code)
                self.assertEqual(self.STOP, problems(env).strip())
                self.assertEqual("", output(env))
                self.assertFalse(self.target.exists())

    def test_the_removed_description_flag_ends_a_guided_run_with_the_closing_line(self):
        with self.no_command_allowed():
            env = self.env()

            code = bootstrap_start.run_cli(env, ["--guided", "--description", "x"])

        self.assertEqual(2, code)
        self.assertEqual(self.STOP, problems(env).strip())
        self.assertEqual("Go back to your coding agent and tell it what happened.",
                         output(env).strip())

    def test_start_help_does_not_list_the_removed_description_flag(self):
        self.assertNotIn("--description", bootstrap_start.build_parser().format_help())

    def test_no_description_prompt_preview_line_or_flag_is_offered(self):
        prompt = prompter("y", "3", "1", "y")
        code, env = self.start(arguments(), is_tty=True, prompt=prompt)

        self.assertEqual(0, code)
        self.assertFalse(any("escription" in text for text in prompt.asked), prompt.asked)
        self.assertNotIn("description", output(env).lower())
        self.assertNotIn("description", self.target.read_text(encoding="utf-8"))

    def test_the_preview_and_the_needs_lines_never_mention_the_description(self):
        code, first = self.start(arguments(no_input=True, required_approvals=1,
                                           project_number=3))
        self.assertEqual(3, code)
        self.assertNotIn("description", output(first).lower())

        code, missing = self.start(arguments(no_input=True))
        self.assertEqual(1, code)
        self.assertIn("--required-approvals", output(missing))
        self.assertNotIn("description", output(missing).lower())

    OWNER_NOTE = [
        "Note: acme is a personal account, so the new board will belong to it too. The safer board",
        "credential, a GitHub App, works only with a board owned by an organization (a free one "
        "is enough).",
        "To use it, answer no, move the repository to an organization and run start again (see",
        "docs/bootstrap.md#choose-the-owner). To stay on your personal account, confirm; you "
        "will use a",
        "classic token for the board later.",
    ]
    NEW_BOARD = dict(required_approvals=1, create_board=True)

    def test_a_personal_account_with_a_new_board_gets_the_note_before_the_confirmation(self):
        self.github.owner_type = "User"

        _, env = self.start(arguments(no_input=True, **self.NEW_BOARD))

        lines = output(env).splitlines()
        first = lines.index(self.OWNER_NOTE[0])
        self.assertEqual(self.OWNER_NOTE, lines[first:first + len(self.OWNER_NOTE)])
        self.assertLess(first, next(i for i, line in enumerate(lines)
                                    if line.startswith("confirm: project_context@")))

    def test_no_note_for_an_organization_an_existing_board_or_an_unknown_owner(self):
        cases = {"organization": ("Organization", False, self.NEW_BOARD),
                 "existing board": ("User", False, FLAGS),
                 "unknown owner": ("User", True, self.NEW_BOARD)}
        for name, (kind, unreadable, flags) in cases.items():
            with self.subTest(name):
                self.github.owner_type, self.github.owner_type_error = kind, unreadable

                code, env = self.start(arguments(no_input=True, **flags))

                self.assertEqual(3, code)
                self.assertNotIn("personal account", output(env))

    def test_the_owner_kind_is_not_read_for_an_existing_board(self):
        self.github.owner_type = "User"

        self.start(arguments(no_input=True, **FLAGS))

        self.assertEqual([], self.github.gh_calls("api", "users/acme"))

    def test_the_owner_kind_is_read_once_per_run(self):
        self.github.owner_type = "User"

        self.start(arguments(no_input=True, **self.NEW_BOARD))

        self.assertEqual(1, len(self.github.gh_calls("api", "users/acme")))

    def test_the_owner_kind_cache_ignores_the_case_of_the_owner(self):
        self.github.owner_type = "User"
        env = self.env()

        first = bootstrap_start_session.read_owner_kind(env, "Acme")
        second = bootstrap_start_session.read_owner_kind(env, "acme")

        self.assertEqual(("User", "User"), (first, second))
        self.assertEqual(1, len([call for call in self.github.gh_calls("api")
                                 if call[1].lower() == "users/acme"]))

    def test_the_note_is_not_part_of_the_digest(self):
        self.github.owner_type = "User"
        _, with_note = self.start(arguments(no_input=True, **self.NEW_BOARD))
        self.github.owner_type = "Organization"
        _, without = self.start(arguments(no_input=True, **self.NEW_BOARD))

        def digest(env):
            return re.search(r"confirm: project_context@([0-9a-f]{12})", output(env)).group(1)

        self.assertIn("personal account", output(with_note))
        self.assertEqual(digest(without), digest(with_note))

    def test_a_confirmation_whose_owner_kind_changed_is_not_a_digest_mismatch(self):
        self.github.owner_type = "User"
        _, first = self.start(arguments(no_input=True, **self.NEW_BOARD))
        shown = re.search(r"confirm: project_context@([0-9a-f]{12})", output(first)).group(1)

        for unreadable in (True, False):
            with self.subTest(unreadable=unreadable):
                self.github.owner_type = "Organization"
                self.github.owner_type_error = unreadable
                self.target.unlink(missing_ok=True)
                code, env = self.start(arguments(
                    confirm=f"project_context@{shown}", no_input=True, **self.NEW_BOARD))

                self.assertEqual(0, code, problems(env))

    def test_the_action_is_registered(self):
        self.assertIsInstance(bootstrap_start_session.STEP_ACTIONS[PROJECT_CONTEXT],
                              bootstrap_start_session.StepAction)

    def test_missing_flags_without_a_terminal_stop_with_exit_one_naming_every_one(self):
        cases = (  # (flags given, remote owner known, the flags that must be named)
            ({}, True, {"--required-approvals"}),
            ({"project_number": 3}, False, {"--required-approvals", "--owner"}),
            ({"create_board": True}, False, {"--required-approvals", "--owner"}),
        )
        every_name = {"--required-approvals", "--owner", "--project-number", "--create-board"}
        for given, remote_known, expected in cases:
            with self.subTest(given=given, remote_known=remote_known):
                kwargs = {} if remote_known else {"remote_default": lambda: None}
                code, env = self.start(arguments(no_input=True, **given), **kwargs)

                self.assertEqual(1, code)
                needs = next(line for line in output(env).splitlines()
                             if line.startswith("Next step project_context needs "))
                self.assertEqual(expected, {name for name in every_name if name in needs})
                self.assertEqual("", problems(env))
                self.assertNotIn("confirm:", output(env))
                self.assertFalse(self.target.exists())
                self.assertOnlyReadCalls()

    def test_a_terminal_with_no_input_never_prompts_and_stops_with_exit_one_for_missing_flags(
            self):
        code, env = self.start(arguments(no_input=True), is_tty=True)  # a prompt would raise

        self.assertEqual(1, code)
        self.assertIn("--required-approvals", output(env))
        self.assertFalse(self.target.exists())

    def test_the_preview_shows_every_value_and_the_ruleset_warning_and_writes_nothing(self):
        code, env = self.start(arguments(no_input=True, **FLAGS))

        self.assertEqual(3, code)
        text = output(env)
        for value in ("widgets", "acme", "required_approvals = 1", "#3", WARNING):
            self.assertIn(value, text)
        self.assertFalse(self.target.exists())

    def test_an_owner_that_cannot_be_derived_is_a_missing_flag_without_a_terminal(self):
        code, env = self.start(arguments(no_input=True, **FLAGS), remote_default=lambda: None)

        self.assertEqual(1, code)
        self.assertIn("--owner", output(env))
        self.assertNotIn("confirm:", output(env))
        self.assertFalse(self.target.exists())
        self.assertOnlyReadCalls()

    def test_a_terminal_asks_for_an_owner_it_cannot_derive_and_names_the_project_after_the_folder(
            self):
        prompt = prompter("y", "acme", "3", "1", "y")

        code, _ = self.start(arguments(), is_tty=True, prompt=prompt,
                             remote_default=lambda: None)

        self.assertEqual(0, code)
        self.assertIn("owner", prompt.asked[1].lower())
        context = project_context.load_context(self.target)
        self.assertEqual("acme", context["github_project"]["owner"])
        self.assertEqual(self.root.name, context["project"]["name"])

    def test_a_board_to_create_is_named_in_the_preview(self):
        code, env = self.start(arguments(no_input=True, required_approvals=0,
                                         create_board=True))

        self.assertEqual(3, code)
        self.assertIn("create", output(env).lower())
        self.assertIn("new board", output(env).lower())

    BOARD_QUESTION = "Use a Projects board? [y/N]: "
    NUMBER_QUESTION = "GitHub Project number (empty to create one): "
    SCOPE_STOP = "The gh login lacks the project scope, needed for a Projects board"
    # with a board flag: the way out without a board
    SCOPE_STOP_FLAG_HINT = ("Run the command below, then run start again; or run start without a "
                            "board flag for no board.")
    # after the `y` answer: the command and the way out without a board
    SCOPE_STOP_ANSWER = ("Bootstrap step project_context stopped: The gh login lacks the project scope, needed "
                         "for a Projects board: run gh auth refresh -s project, then run start again, "
                         "or answer no for no board.")

    def test_a_missing_project_scope_stops_a_new_board_before_any_board_call(self):
        code, env = self.start(arguments(no_input=True, required_approvals=0, create_board=True),
                               scope="missing")

        self.assertEqual(1, code)
        self.assertIn(self.SCOPE_STOP, output(env))
        self.assertIn(self.SCOPE_STOP_FLAG_HINT, output(env))
        self.assertIn("gh auth refresh -s project", output(env))
        self.assertEqual([], self.github.gh_calls("project", "create"))
        self.assertFalse(self.target.exists())

    def test_a_missing_project_scope_stops_an_existing_board_and_writes_no_file(self):
        code, env = self.start(arguments(no_input=True, required_approvals=0, project_number=3),
                               scope="missing")

        self.assertEqual(1, code)
        self.assertIn(self.SCOPE_STOP, output(env))
        self.assertIn(self.SCOPE_STOP_FLAG_HINT, output(env))
        self.assertFalse(self.target.exists())

    def test_a_missing_project_scope_stops_the_yes_answer_before_the_owner_and_number(self):
        prompt = prompter("y")

        code, env = self.start(arguments(), is_tty=True, prompt=prompt, scope="missing",
                               remote_default=lambda: None)

        self.assertEqual(1, code)
        self.assertEqual([self.BOARD_QUESTION], prompt.asked)
        self.assertIn(self.SCOPE_STOP_ANSWER, problems(env))
        self.assertFalse(self.target.exists())

    def test_a_missing_project_scope_does_not_stop_a_project_without_a_board(self):
        code, env = self.start(arguments(no_input=True, required_approvals=0), scope="missing")

        self.assertEqual(3, code)
        self.assertNotIn("project scope", output(env))

    def test_a_listed_project_scope_does_not_stop_a_board(self):
        code, env = self.start(arguments(no_input=True, required_approvals=0, project_number=3),
                               scope="listed")

        self.assertEqual(3, code)
        self.assertNotIn("project scope", output(env))

    def test_a_terminal_without_a_board_flag_asks_the_board_question_first_and_nothing_about_a_board_after_no(
            self):
        prompt = prompter("", "", "y")

        code, _ = self.start(arguments(), is_tty=True, prompt=prompt)

        self.assertEqual(0, code)
        self.assertEqual(self.BOARD_QUESTION, prompt.asked[0])
        self.assertEqual(3, len(prompt.asked))  # the board question, the approvals, the yes
        context = project_context.load_context(self.target)
        self.assertNotIn("github_project", context)
        self.assertEqual(0, context["review"]["required_approvals"])

    def test_enter_n_and_no_mean_no_board_and_no_owner_or_number_prompt(self):
        for answer in ("", "n", "no", "N", " No "):
            with self.subTest(answer=answer):
                self.target.unlink(missing_ok=True)
                prompt = prompter(answer, "1", "y")

                code, _ = self.start(
                    arguments(), is_tty=True, prompt=prompt, remote_default=lambda: None)

                self.assertEqual(0, code)
                self.assertEqual(self.BOARD_QUESTION, prompt.asked[0])
                self.assertFalse(any("owner" in text.lower() or "Project number" in text
                                     for text in prompt.asked), prompt.asked)
                self.assertNotIn("github_project", project_context.load_context(self.target))

    def test_y_and_yes_lead_to_the_existing_number_prompt(self):
        for answer in ("y", "yes", "Y", "YES"):
            with self.subTest(answer=answer):
                self.target.unlink(missing_ok=True)
                prompt = prompter(answer, "3", "1", "y")

                code, _ = self.start(arguments(), is_tty=True, prompt=prompt)

                self.assertEqual(0, code)
                self.assertEqual([self.BOARD_QUESTION, self.NUMBER_QUESTION],
                                 prompt.asked[:2])
                self.assertEqual({"owner": "acme", "number": 3}, project_context.load_context(
                    self.target)["github_project"])

    def test_y_without_a_derivable_owner_asks_for_the_owner_before_the_number(self):
        prompt = prompter("y", "acme", "3", "1", "y")

        code, _ = self.start(arguments(), is_tty=True, prompt=prompt, remote_default=lambda: None)

        self.assertEqual(0, code)
        self.assertEqual(self.BOARD_QUESTION, prompt.asked[0])
        self.assertIn("owner", prompt.asked[1].lower())
        self.assertEqual(self.NUMBER_QUESTION, prompt.asked[2])

    def test_any_other_board_answer_asks_the_question_again(self):
        prompt = prompter("maybe", "1", "n", "", "y")

        code, _ = self.start(arguments(), is_tty=True, prompt=prompt)

        self.assertEqual(0, code)
        self.assertEqual([self.BOARD_QUESTION] * 3, prompt.asked[:3])
        self.assertNotIn("github_project", project_context.load_context(self.target))

    def test_a_board_flag_means_the_board_question_is_not_asked(self):
        for flags in (dict(project_number=3), dict(create_board=True)):
            with self.subTest(flags=flags):
                self.target.unlink(missing_ok=True)
                prompt = prompter("1", "y")

                self.start(arguments(**flags), is_tty=True, prompt=prompt)

                self.assertNotIn(self.BOARD_QUESTION, prompt.asked)

    def test_an_invalid_owner_flag_stops_with_exit_two_before_any_question_whatever_the_board(self):
        for label, flags, is_tty in (
                ("terminal", {}, True),
                ("no input", {"no_input": True, "required_approvals": 1}, False)):
            with self.subTest(label):
                prompt = prompter("y", "1", "1", "1", "1")  # never reached; ends the old loop

                code, env = self.start(arguments(owner="bad name", **flags), is_tty=is_tty,
                                       prompt=prompt)

                self.assertEqual(2, code)
                self.assertIn("Bootstrap step project_context failed: --owner: must be a GitHub owner login",
                              problems(env).splitlines())
                self.assertNotIn("bad name", output(env) + problems(env))
                self.assertEqual([], prompt.asked)
                self.assertFalse(self.target.exists())

    def test_an_invalid_owner_flag_with_a_missing_flag_is_one_more_decision_without_its_value(
            self):
        code, env = self.start(arguments(owner="bad name", no_input=True))

        lines = output(env).splitlines()
        self.assertEqual(1, code)
        decisions = lines.index(
            "Next step project_context needs your decisions: --required-approvals, --owner")
        self.assertEqual("--owner: must be a GitHub owner login", lines[decisions + 1])
        self.assertNotIn("bad name", output(env) + problems(env))

    def test_an_invalid_project_number_is_not_hidden_by_a_given_owner(self):
        code, env = self.start(arguments(
            no_input=True, owner="acme", project_number=0, required_approvals=1))

        self.assertEqual(2, code)
        self.assertIn("Bootstrap step project_context failed: --project-number: must be a positive integer",
                      problems(env).splitlines())
        self.assertNotIn("confirm:", output(env))
        self.assertFalse(self.target.exists())

    def test_a_valid_owner_flag_with_the_answer_no_is_ignored_with_one_line(self):
        code, env = self.start(arguments(owner="acme"), is_tty=True,
                               prompt=prompter("n", "1", "y"))

        self.assertEqual(0, code)
        self.assertIn("--owner is ignored without --project-number or --create-board",
                      output(env).splitlines())
        self.assertNotIn("github_project", project_context.load_context(self.target))

    def test_a_valid_owner_flag_with_the_answer_yes_prints_no_ignored_line(self):
        _, env = self.start(arguments(owner="acme"), is_tty=True,
                            prompt=prompter("y", "3", "1", "y"))

        self.assertNotIn("is ignored", output(env))

    def test_end_of_input_at_the_board_question_names_the_ways_out(self):
        def closed(text):
            raise EOFError

        code, env = self.start(arguments(), is_tty=True, prompt=closed)

        self.assertEqual(2, code)
        self.assertIn("Bootstrap step project_context failed: input ended: pass --no-input for no board, "
                      "or a board flag", problems(env))

    def test_the_decisions_list_has_no_placeholder_for_the_removed_board_choice(self):
        self.assertNotIn("--project-number or --create-board", bootstrap_start.INIT_PLACEHOLDERS)

    def test_the_preview_says_project_board_none_and_has_no_owner_line(self):
        code, env = self.start(arguments(no_input=True, required_approvals=1))

        lines = output(env).splitlines()
        self.assertEqual(3, code)
        self.assertIn("  project board = none", lines)
        self.assertFalse([line for line in lines if line.startswith("  owner =")], lines)
        self.assertFalse(self.target.exists())

    def test_confirm_without_a_board_flag_writes_a_file_with_no_board_and_calls_no_board_command(
            self):
        code, env, _ = self.preview_then_confirm(dict(required_approvals=1))

        self.assertEqual(0, code, problems(env))
        context = project_context.load_context(self.target)
        self.assertEqual({"project", "review"}, set(context))
        self.assertEqual([], self.github.gh_calls("project"))

    def test_the_personal_account_note_never_shows_with_the_board_off(self):
        self.github.owner_type = "User"

        _, env = self.start(arguments(no_input=True, required_approvals=1))

        self.assertNotIn("personal account", output(env))
        self.assertEqual([], self.github.gh_calls("api", "users/acme"))

    def test_the_validation_preview_builds_no_github_project_table_with_the_board_off(self):
        contexts = []

        def recording_validate(context):
            contexts.append(context)
            return bootstrap.validate(context)

        code, _ = self.start(arguments(no_input=True, required_approvals=1),
                             validate_context=recording_validate)

        self.assertEqual(3, code)
        self.assertTrue(contexts)
        self.assertFalse([context for context in contexts if "github_project" in context])

    def test_without_a_warning_the_preview_has_none(self):
        _, env = self.start(arguments(no_input=True, **FLAGS), warning=None)

        self.assertNotIn("warning", output(env).lower())

    def test_the_digest_from_exit_three_is_accepted_and_the_file_is_written(self):
        code, env, _ = self.preview_then_confirm(FLAGS)

        self.assertEqual(0, code)
        self.assertEqual(f"Done: project_context: Wrote {self.target}.",
                         output(env).splitlines()[0])
        context = project_context.load_context(self.target)
        self.assertEqual({"name": "widgets"}, context["project"])
        self.assertEqual(1, context["review"]["required_approvals"])
        self.assertEqual(3, context["github_project"]["number"])
        self.assertEqual("acme", context["github_project"]["owner"])

    def test_a_created_board_number_is_written(self):
        flags = dict(required_approvals=0, create_board=True)

        code, _, _ = self.preview_then_confirm(flags)

        self.assertEqual(0, code)
        self.assertEqual(5, project_context.load_context(self.target)["github_project"]["number"])
        self.assertEqual(1, len(self.github.gh_calls("project", "create")))

    def test_changed_flag_values_between_preview_and_confirmation_exit_four(self):
        _, first = self.start(arguments(no_input=True, **FLAGS))
        shown = re.search(r"confirm: project_context@([0-9a-f]{12})", output(first)).group(1)
        changed = dict(FLAGS, required_approvals=2)

        code, _ = self.start(arguments(confirm=f"project_context@{shown}", no_input=True,
                                       **changed))

        self.assertEqual(4, code)
        self.assertFalse(self.target.exists())

    def test_the_action_never_passes_force_and_refuses_an_existing_file(self):
        self.target.write_text("[project]\n")
        env = self.env()
        env.args = arguments(no_input=True, **FLAGS)

        with self.assertRaises(bootstrap_start_session.StepFailed) as raised:
            bootstrap_start_session.STEP_ACTIONS[PROJECT_CONTEXT].perform(env, step(PROJECT_CONTEXT))

        self.assertIn(f"Bootstrap step project_context failed: The file {self.target} already exists",
                      str(raised.exception))
        self.assertEqual("[project]\n", self.target.read_text())

    def test_init_is_the_injected_one_and_is_called_without_force(self):
        calls = []
        env = self.env(init=lambda *args: calls.append(args))
        env.args = arguments(no_input=True, **FLAGS)

        bootstrap_start_session.STEP_ACTIONS[PROJECT_CONTEXT].perform(env, step(PROJECT_CONTEXT))

        (namespace, root, tty, _), = calls
        self.assertFalse(namespace.force)
        self.assertTrue(namespace.yes)
        self.assertEqual((self.root, False), (root, tty))

    def test_only_the_wrote_line_of_inits_output_is_the_result(self):
        def noisy(args, root, is_tty, prompt):
            print("Debug noise")
            print(f"Wrote {root / 'project-context.toml'}")
            print()
            print("Next steps:\n  1. something else")

        env = self.env(init=noisy)
        env.args = arguments(no_input=True, **FLAGS)

        result = bootstrap_start_session.STEP_ACTIONS[PROJECT_CONTEXT].perform(env, step(PROJECT_CONTEXT))

        self.assertEqual(f"Wrote {self.target}", result)
        self.assertEqual("", output(env))

    def test_perform_never_lets_init_fill_in_a_decision_value(self):
        calls = []
        cases = (
            ({}, None, ("--required-approvals",)),
            (dict(project_number=3), None, ("--required-approvals",)),
            (dict(FLAGS), (lambda: None), ("--owner",)),
        )
        for flags, remote, expected in cases:
            with self.subTest(flags=sorted(flags), remote=remote is None):
                kwargs = {} if remote is None else {"remote_default": remote}
                env = self.env(init=lambda *args: calls.append(args), **kwargs)
                env.args = arguments(no_input=True, **flags)

                with self.assertRaises(bootstrap_start_session.StepFailed) as raised:
                    bootstrap_start_session.STEP_ACTIONS[PROJECT_CONTEXT].perform(env, step(PROJECT_CONTEXT))

                self.assertEqual(2, raised.exception.code)
                self.assertIn("Bootstrap step project_context failed:", str(raised.exception))
                for flag in expected:
                    self.assertIn(flag, str(raised.exception))
        self.assertEqual([], calls)

    def test_a_missing_flag_is_reported_before_an_invalid_value(self):
        for args in (arguments(no_input=True, project_number=3, required_approvals=-1),
                     arguments(confirm="project_context@0123456789ab", no_input=True,
                               project_number=3, required_approvals=-1)):
            with self.subTest(confirm=args.confirm):
                code, env = self.start(args, remote_default=lambda: None)

                # a plain run stops on stdout (exit 1); a confirmed one is a usage error (exit 2)
                self.assertEqual(2 if args.confirm else 1, code)
                self.assertIn("--owner", problems(env) + output(env))
                # the decisions list now also gives the reason of a plain run (issue #56)
                self.assertEqual(not args.confirm,
                                 "non-negative" in problems(env) + output(env))

    def test_a_terminal_without_a_remote_asks_again_after_an_empty_owner(self):
        prompt = prompter("y", "", "acme", "3", "1", "y")

        code, env = self.start(arguments(), is_tty=True, prompt=prompt,
                               remote_default=lambda: None)

        self.assertEqual(0, code)
        self.assertEqual(6, len(prompt.asked))
        self.assertEqual(prompt.asked[1], prompt.asked[2])
        self.assertIn("--owner", output(env))
        self.assertEqual("acme", project_context.load_context(
            self.target)["github_project"]["owner"])

    def test_the_repository_remote_is_read_once_per_run(self):
        reads = []

        def remote():
            reads.append(1)
            return ("acme", "widgets")

        code, _ = self.start(arguments(no_input=True, **FLAGS), remote_default=remote)

        self.assertEqual(3, code)
        self.assertEqual(1, len(reads))

    def test_missing_injected_functions_give_a_clear_error(self):
        env = self.env(validate_context=None)
        code = bootstrap_start.run_cli(env, ["--no-input", "--required-approvals", "1",
                                             "--project-number", "3"])
        self.assertEqual(2, code)
        self.assertIn("bootstrap start failed: StartEnv.validate_context was not supplied",
                      problems(env))
        self.assertNotIn("project_context failed:", problems(env))

        env = self.env(init=None)
        env.args = arguments(no_input=True, **FLAGS)
        with self.assertRaises(ValueError) as raised:
            bootstrap_start_session.STEP_ACTIONS[PROJECT_CONTEXT].perform(env, step(PROJECT_CONTEXT))
        self.assertIn("StartEnv.init", str(raised.exception))

    def test_strings_are_previewed_exactly_as_they_are_written_to_the_file(self):
        fake = "confirm: project_context@000000000000"
        name = f'A "q" \\ {fake} ä日'  # single line: control characters are rejected
        flags = dict(FLAGS, name=name)
        code, first = self.start(arguments(no_input=True, **flags))
        self.assertEqual(3, code)
        shown = re.search(r"^confirm: project_context@([0-9a-f]{12})$", output(first),
                          re.MULTILINE).group(1)

        confirmed, _ = self.start(arguments(confirm=f"project_context@{shown}", no_input=True,
                                            **flags))

        self.assertEqual(0, confirmed)
        lines = output(first).split("\n")
        self.assertEqual([f"confirm: project_context@{shown}"],
                         [line for line in lines if line.startswith("confirm: ")])
        self.assertNotIn("\x1b", output(first))
        rendered = f"name = {bootstrap.toml_string(name)}"
        self.assertIn(f"  {rendered}", lines)
        self.assertIn(rendered, self.target.read_text())
        self.assertEqual(name, project_context.load_context(
            self.target)["project"]["name"])

    def test_a_name_with_control_characters_exits_two_before_any_preview(self):
        name = "a\nconfirm: project_context@000000000000\x1b[31m"
        flags = dict(required_approvals=1, create_board=True, name=name)

        code, env = self.start(arguments(no_input=True, **flags))

        self.assertEqual(2, code)
        self.assertIn("--name", problems(env))
        self.assertNotIn("confirm:", output(env))
        self.assertNotIn("\x1b", output(env) + problems(env))

    def test_a_name_with_a_c1_or_separator_character_exits_two_naming_the_flag(self):
        for character in ("\x85", "\u2028", "\u2029", "\x7f", "\t", "\n"):
            for label, extra in (("preview", {}),
                                 ("confirmation", {"confirm": "project_context@0123456789ab"})):
                with self.subTest(character=repr(character), stage=label):
                    flags = dict(FLAGS, name=f"a{character}b")

                    code, env = self.start(arguments(no_input=True, **flags, **extra))

                    self.assertEqual(2, code)
                    self.assertIn("--name", problems(env))
                    self.assertNotIn("confirm:", output(env))
                    self.assertFalse(self.target.exists())
                    self.assertOnlyReadCalls()

    def test_an_invalid_value_with_a_flag_missing_is_one_more_decision_never_echoed(self):
        for flag, key in (("--name", "name"), ("--owner", "owner")):
            for character in ("\n", "\x85"):
                with self.subTest(flag=flag, character=repr(character)):
                    flags = {"project_number": 3, key: f"a{character}b"}

                    code, env = self.start(arguments(no_input=True, **flags))

                    shown = output(env) + problems(env)
                    self.assertEqual(1, code)
                    self.assertIn("needs your decisions:", output(env))
                    self.assertRegex(output(env), rf"decisions: .*{flag}")
                    self.assertIn(bootstrap_start.INIT_PLACEHOLDERS[flag], output(env))
                    self.assertNotIn("$'", shown)
                    self.assertNotIn("confirm:", shown)
                    self.assertNotIn("a" + character + "b", shown)
                    self.assertIsNone(re.search(r"[\x00-\x09\x0b-\x1f\x7f-\x9f\u2028\u2029]", shown))

    INVALID_FLAGS = (
        ("--name", dict(name="a\U0000202eb"), project_context.SINGLE_LINE_MESSAGE),
        ("--owner", dict(owner="a\x85b"), "must be a GitHub owner login"),
        ("--required-approvals", dict(required_approvals=-1), "must be a non-negative integer"),
        ("--project-number", dict(project_number=0), "must be a positive integer"),
    )

    def test_each_invalid_flag_with_a_missing_one_is_listed_with_its_message_and_no_value(self):
        for flag, bad, message in self.INVALID_FLAGS:
            with self.subTest(flag=flag):
                key = next(iter(bad))
                # leave one other decision missing, so the run stops at the decisions list
                flags = {name: value for name, value in dict(FLAGS, owner="acme").items()
                         if name not in (key, "required_approvals" if key != "required_approvals"
                                         else "project_number")}
                missing = "--required-approvals"
                kwargs = {}
                if key == "required_approvals":  # board on, owner not derivable: it is missing
                    flags = {"project_number": 3}
                    missing = "--owner"
                    kwargs = {"remote_default": lambda: None}
                code, env = self.start(arguments(no_input=True, **flags, **bad), **kwargs)

                lines = output(env).splitlines()
                shown = output(env) + problems(env)
                self.assertEqual(1, code, shown)
                decisions = lines.index(
                    f"Next step project_context needs your decisions: {missing}, {flag}")
                self.assertEqual(f"{flag}: {message}", lines[decisions + 1])
                self.assertEqual("To give them, run:", lines[decisions + 2])
                command = lines[decisions + 3]
                self.assertIn(bootstrap_start.INIT_PLACEHOLDERS[flag], command)
                value = str(next(iter(bad.values())))
                self.assertNotIn(value, shown)
                self.assertNotIn("confirm:", shown)
                self.assertEqual("", problems(env))
                self.assertIsNone(re.search(r"[\x00-\x09\x0b-\x1f\x7f-\x9f\u2028\u2029"
                                            r"\u202a-\u202e\u2066-\u2069]", shown))
                self.assertFalse(self.target.exists())
                self.assertOnlyReadCalls()

    def test_reason_uses_the_requirement_the_error_carries(self):
        error = project_context.InvalidValue("Invalid value for --name", "--name", "must be one line")

        self.assertEqual("must be one line",
                         bootstrap_start_context.ProjectContextAction._reason(error, "--name", "a"))

    def test_reason_for_a_plain_value_error_drops_the_leading_key(self):
        reason = bootstrap_start_context.ProjectContextAction._reason
        for message, expected in (("project.name must be one line", "must be one line"),
                                  ("review.required_approvals must be a non-negative integer",
                                   "must be a non-negative integer"),
                                  ("nospaces", "is not valid"), ("", "is not valid")):
            with self.subTest(message=message):
                self.assertEqual(expected, reason(ValueError(message), "--name", "a"))

    def test_reason_for_an_error_with_an_empty_requirement_falls_back(self):
        error = project_context.InvalidValue("Invalid value for --name", "--name", "")

        self.assertEqual("is not valid",
                         bootstrap_start_context.ProjectContextAction._reason(error, "--name", "a"))

    def test_several_invalid_flags_get_one_line_each_in_flag_order(self):
        flags = dict(name="a\U0000202eb", required_approvals=-1, project_number=0)

        code, env = self.start(arguments(no_input=True, **flags),
                               remote_default=lambda: None)  # no owner to derive: a decision

        lines = output(env).splitlines()
        self.assertEqual(1, code)
        decisions = lines.index("Next step project_context needs your decisions: "
                                "--owner, --name, --project-number, --required-approvals")
        self.assertEqual(
            ["--name: " + project_context.SINGLE_LINE_MESSAGE,
             "--project-number: must be a positive integer",
             "--required-approvals: must be a non-negative integer"],
            lines[decisions + 1:decisions + 4])

    def test_a_bidi_control_exits_two_naming_the_flag_when_nothing_is_missing(self):
        for flag, key in (("--name", "name"), ("--owner", "owner")):
            for character in ("\U0000202a", "\U0000202e", "\U00002066", "\U00002069"):
                with self.subTest(flag=flag, character=hex(ord(character))):
                    flags = dict(FLAGS, **{key: f"a{character}b"})

                    code, env = self.start(arguments(no_input=True, **flags))

                    self.assertEqual(2, code)
                    self.assertIn(flag, problems(env))
                    self.assertNotIn("confirm:", output(env))
                    self.assertFalse(self.target.exists())

    def test_an_invalid_value_is_never_printed_nor_its_repr_on_either_path(self):
        bidi = chr(0x202E)
        cases = (
            ("--name", "name", f"secret{bidi}Name", "secret"),
            ("--required-approvals", "required_approvals", -1, "-1"),
        )
        for flag, key, value, secret in cases:
            for confirm in (None, "project_context@000000000000"):
                with self.subTest(flag=flag, confirm=confirm):
                    flags = dict(FLAGS, **{key: value})

                    code, env = self.start(arguments(no_input=True, confirm=confirm, **flags))

                    shown = output(env) + problems(env)
                    self.assertEqual(2, code)
                    self.assertIn(f"Bootstrap step project_context failed: {flag}: ", problems(env))
                    self.assertNotIn(secret, shown)
                    self.assertNotIn(repr(value), shown)
                    self.assertNotIn(bidi, shown)

    def test_several_invalid_flags_are_all_named_joined_with_semicolons(self):
        flags = dict(FLAGS, name=f"a{chr(0x202E)}b", owner="")

        code, env = self.start(arguments(no_input=True, **flags))

        self.assertEqual(2, code)
        self.assertRegex(problems(env), r"failed: --name: [^;]+; --owner: ")

    def test_a_hostile_name_without_control_characters_is_escaped_in_the_name_and_board_lines(self):
        name = 'a confirm: project_context@000000000000 "q" \\ ä'
        flags = dict(required_approvals=1, create_board=True, name=name)

        code, env = self.start(arguments(no_input=True, **flags))

        self.assertEqual(3, code)
        lines = output(env).split("\n")
        self.assertEqual(1, len([line for line in lines if line.startswith("confirm: ")]))
        quoted = bootstrap.toml_string(name)
        self.assertIn(f"  name = {quoted}", lines)
        self.assertIn(f"  project board = a new board named {quoted} will be created", lines)

    def test_an_invalid_value_exits_two_on_the_preview_run_with_no_preview(self):
        for label, flags, expected in (
                ("negative approvals", dict(FLAGS, required_approvals=-1), "--required-approvals"),
                ("empty name", dict(FLAGS, name=""), "--name"),
                ("empty owner", dict(FLAGS, owner=""), "--owner"),
                ("zero board", dict(FLAGS, project_number=0), "--project-number")):
            with self.subTest(label):
                code, env = self.start(arguments(no_input=True, **flags))

                self.assertEqual(2, code)
                self.assertIn(expected, problems(env))
                self.assertNotIn("confirm:", output(env))
                self.assertFalse(self.target.exists())
                self.assertOnlyReadCalls()

    def test_an_invalid_value_also_stops_a_confirmation_and_a_terminal_flag(self):
        flags = dict(FLAGS, required_approvals=-1)

        code, env = self.start(arguments(confirm="project_context@0123456789ab", no_input=True,
                                         **flags))
        self.assertEqual(2, code)
        self.assertIn("--required-approvals", problems(env))

        code, env = self.start(arguments(**flags), is_tty=True)  # a prompt would raise
        self.assertEqual(2, code)
        self.assertIn("--required-approvals", problems(env))
        self.assertFalse(self.target.exists())

    def test_a_terminal_asks_again_after_an_owner_with_a_control_character(self):
        prompt = prompter("y", "bad\x85value", "acme", "", "", "y")

        code, env = self.start(arguments(), is_tty=True, prompt=prompt,
                               remote_default=lambda: None)

        self.assertEqual(0, code)
        self.assertIn("must be a GitHub owner login", output(env))
        self.assertEqual("acme", project_context.load_context(
            self.target)["github_project"]["owner"])

    def test_a_terminal_asks_for_the_missing_values_and_offers_zero_approvals(self):
        prompt = prompter("y", "", "", "y")

        code, env = self.start(arguments(), is_tty=True, prompt=prompt)

        self.assertEqual(0, code)
        self.assertEqual(4, len(prompt.asked))
        self.assertIn("approvals", prompt.asked[2].lower())
        self.assertIn("[0]", prompt.asked[2])
        self.assertEqual("Proceed? [y/N] ", prompt.asked[3])
        context = project_context.load_context(self.target)
        self.assertEqual(0, context["review"]["required_approvals"])
        self.assertEqual(5, context["github_project"]["number"])  # empty answer: create a board

    def test_a_terminal_preview_shows_the_answers_before_the_yes(self):
        prompt = prompter("y", "7", "2", "n")

        code, env = self.start(arguments(), is_tty=True, prompt=prompt)

        self.assertEqual(1, code)
        self.assertIn("required_approvals = 2", output(env))
        self.assertIn("#7", output(env))
        self.assertFalse(self.target.exists())

    def test_each_value_prompt_flushes_input_first(self):
        events = []
        answers = prompter("", "", "y")

        def asking(text):
            events.append("prompt")
            return answers(text)

        code, _ = self.start(arguments(), is_tty=True, prompt=asking,
                             flush_input=lambda: events.append("flush"))

        self.assertEqual(0, code)
        self.assertEqual(["flush", "prompt"] * 3, events)

    def test_a_terminal_does_not_ask_for_values_given_as_flags(self):
        prompt = prompter("1", "y")

        code, _ = self.start(arguments(project_number=3), is_tty=True,
                             prompt=prompt)

        self.assertEqual(0, code)
        self.assertEqual(2, len(prompt.asked))
        self.assertIn("approvals", prompt.asked[0].lower())

    def test_a_terminal_asks_again_after_an_empty_or_invalid_answer(self):
        # use a board: "y"; board: "x", "0", then 3; approvals: "many", "-1", then 2
        prompt = prompter("y", "x", "0", "3", "many", "-1", "2", "y")

        code, env = self.start(arguments(), is_tty=True, prompt=prompt)

        self.assertEqual(0, code)
        self.assertEqual(8, len(prompt.asked))
        self.assertEqual(prompt.asked[1], prompt.asked[2])  # the same question again
        self.assertIn("whole number", output(env))
        self.assertIn("--required-approvals", output(env))
        context = project_context.load_context(self.target)
        self.assertEqual((2, 3), (
            context["review"]["required_approvals"], context["github_project"]["number"]))

    def test_an_empty_approvals_answer_still_accepts_the_offered_zero(self):
        code, env = self.start(arguments(project_number=3), is_tty=True,
                               prompt=prompter("", "y"))

        self.assertEqual(0, code)
        self.assertIn("required_approvals = 0", output(env))  # shown, not left to init's default
        self.assertEqual(0, project_context.load_context(
            self.target)["review"]["required_approvals"])

    def test_end_of_input_at_a_prompt_exits_two_with_the_flag_to_pass(self):
        def closed(text):
            raise EOFError

        code, env = self.start(arguments(project_number=3), is_tty=True, prompt=closed)

        self.assertEqual(2, code)
        self.assertIn("Bootstrap step project_context failed: input ended: pass --required-approvals",
                      problems(env))
        self.assertFalse(self.target.exists())

    def test_an_invalid_existing_file_stops_with_exit_one_before_any_missing_flag(self):
        for args in (arguments(no_input=True), arguments(confirm="project_context@0123456789ab",
                                                        no_input=True)):
            with self.subTest(confirm=args.confirm):
                code, env = self.start(args, performable=False)

                self.assertEqual(1, code)
                self.assertIn("Fix the file.", output(env))
                self.assertEqual("", problems(env))
                self.assertFalse(self.target.exists())

    def test_nothing_is_written_before_a_confirmation(self):
        before = self.repository.snapshot()
        for how in ("exit three", "declined", "wrong digest", "wrong step", "malformed",
                    "missing flags"):
            with self.subTest(how=how):
                args = {
                    "exit three": arguments(no_input=True, **FLAGS),
                    "declined": arguments(**FLAGS),
                    "wrong digest": arguments(confirm="project_context@0123456789ab",
                                              no_input=True, **FLAGS),
                    "wrong step": arguments(confirm="merge@0123456789ab", no_input=True, **FLAGS),
                    "malformed": arguments(confirm="project_context", no_input=True, **FLAGS),
                    "missing flags": arguments(no_input=True),
                }[how]

                code, _ = self.start(args, is_tty=how == "declined", prompt=prompter("n"))

                self.assertNotEqual(0, code)
                self.assertFalse(self.target.exists())
                self.assertNothingWritten(before)


GITHUB_SETTINGS = "github_settings"
DENIED = "gh: Resource not accessible by personal access token (HTTP 403)"
PLAN_DENIED = ("gh: Upgrade to GitHub Pro or make this repository public to enable this "
               "feature. (HTTP 403)")


def is_ruleset_write(argv):
    """Whether a recorded write creates a ruleset (the write the denial tests refuse)."""
    return argv[2:4] == ["-X", "POST"] and "/rulesets" in argv[4]


class GitHubSettingsActionTest(RepositoryStartTestCase):
    """The real `github_settings` action (T042, T043): the `github` plan, then `github --apply`."""

    def setUp(self):
        super().setUp()
        self.root = self.repository.root
        (self.root / "project-context.toml").write_text(
            test_bootstrap_github.CONTEXT.format(approvals=1))

    def ruleset_attempts(self):
        """How many ruleset writes `gh` was asked for."""
        return len([argv for argv in self.github.writes if is_ruleset_write(argv)])

    def refuse_ruleset_writes(self, stderr_text):
        self.github.fail_settings_call(
            lambda argv, body: is_ruleset_write(argv), stderr_text)

    def start(self, args, reports=None, merged=False, **kwargs):
        target = step(GITHUB_SETTINGS, action={
            "text": "Preview the changes, then apply them.",
            "command": "python3 scripts/bootstrap.py github", "doc": "docs/x"})
        reports = reports or [report(target), ALL_DONE]
        if merged is not None:  # None: the reports already say whether bootstrap is merged
            reports = [{**each, "bootstrap_merged": merged} for each in reports]
        env = self.env(
            reports=reports,
            actions={GITHUB_SETTINGS: bootstrap_start_session.STEP_ACTIONS[GITHUB_SETTINGS]}, **kwargs)
        return bootstrap_start.run_start(env, args), env

    def preview(self, **kwargs):
        code, env = self.start(arguments(no_input=True), **kwargs)
        self.assertEqual(3, code)
        digest = re.search(r"confirm: github_settings@([0-9a-f]{12})", output(env)).group(1)
        return digest, env

    def confirm(self, digest, **kwargs):
        return self.start(arguments(confirm=f"github_settings@{digest}", no_input=True), **kwargs)

    def github_output(self):
        """What `bootstrap.py github` prints for the same state, and nothing else."""
        text = io.StringIO()
        with contextlib.redirect_stdout(text):
            bootstrap.main(["github"], root=self.root, is_tty=False)
        return text.getvalue()

    def test_the_action_is_registered(self):
        self.assertIsInstance(bootstrap_start_session.STEP_ACTIONS[GITHUB_SETTINGS],
                              bootstrap_start_session.StepAction)
        self.assertIsNot(bootstrap_start_session.STEP_ACTIONS[GITHUB_SETTINGS], bootstrap_start_session._DEFAULT_ACTION)

    def test_the_preview_is_the_github_plan_without_its_apply_hint(self):
        plan = self.github_output()
        self.assertIn("Labels: create", plan)

        _, env = self.preview()

        # the plan without its apply hint, its board workflow and credential lines (both are
        # left out of the preview: the workflow's to-do is shown after the apply)
        wanted = plan.split("\nBoard workflow")[0].rstrip("\n")
        self.assertNotIn("\nBoard credential:", wanted)
        self.assertIn(wanted, output(env))
        self.assertNotIn("Preview only", output(env))
        self.assertIn("Action: Preview the changes, then apply them.", output(env))

    def test_the_preview_has_no_apply_hint_and_ends_with_no_blank_line(self):
        env = self.env()
        action = bootstrap_start_session.STEP_ACTIONS[GITHUB_SETTINGS]

        lines = action.preview(env, step(GITHUB_SETTINGS))

        self.assertNotEqual("", lines[-1])
        self.assertFalse(any("run with --apply" in line for line in lines))
        self.assertTrue(any(line.startswith("Labels: create") for line in lines))

    def test_the_preview_has_no_manual_step_and_no_command_line(self):
        _, env = self.preview()

        self.assertNotIn("Manual step", output(env))
        self.assertNotIn("Command:", output(env))

    def test_a_preview_with_nothing_to_change_has_no_manual_step_either(self):
        with contextlib.redirect_stdout(io.StringIO()):
            bootstrap.main(["github", "--apply"], root=self.root, is_tty=False)

        _, env = self.preview()

        self.assertIn("Nothing to change", output(env))
        self.assertNotIn("Manual step", output(env))

    def test_a_confirmed_step_prints_the_manual_step_after_done_in_guided_mode_too(self):
        digest, _ = self.preview()

        code, env = self.start(arguments(
            guided=True, confirm=f"github_settings@{digest}", no_input=True))

        self.assertEqual(0, code)
        lines = output(env).splitlines()
        self.assertRegex(lines[0], r"^Done: github_settings: ")
        self.assertEqual("", lines[1])
        self.assertTrue(lines[2].startswith("Manual step (the API cannot read or set it)"))
        self.assertEqual(GUIDED_DONE, lines[-1])

    DRAG = "Note: drag the Epics view to the first tab of the board so the board opens on it."
    MISSING_FIELD = ('Note: the Epics view was created without the "Sub-issues progress" column; '
                     "add it in the view's settings.")

    def with_views(self, *names):
        """Replace the fake board's views with views of these names (no Views change planned
        when both toolkit views are there)."""
        view = fake_github.FakeGitHub.view
        self.github.board["views"] = [view(name, "BOARD_LAYOUT") for name in names]

    def test_the_drag_note_is_not_in_the_preview(self):
        self.with_views("Mine")
        self.assertNotIn("Note: drag", self.github_output())

        _, env = self.preview()

        self.assertNotIn("Note: drag", output(env))

    def test_an_existing_epics_gets_no_drag_note_in_the_preview_or_after_done(self):
        self.with_views("Mine", "Epics", "Phases")
        digest, preview = self.preview()

        code, env = self.confirm(digest)

        self.assertEqual(0, code, problems(env))
        self.assertNotIn("Note: drag", output(preview) + output(env))

    def test_the_drag_note_follows_done_after_a_blank_line_once(self):
        self.with_views("Mine")
        digest, _ = self.preview()

        code, env = self.confirm(digest)

        self.assertEqual(0, code, problems(env))
        lines = output(env).splitlines()
        self.assertEqual(1, lines.count(self.DRAG), lines)
        self.assertEqual(1, output(env).count("Note: drag"))
        self.assertRegex(lines[0], r"^Done: github_settings: ")
        self.assertEqual("", lines[1])
        note = lines.index(self.DRAG)
        self.assertEqual("", lines[note - 1])
        self.assertGreater(note, 0)
        self.assertTrue(any(line.startswith("Manual step") for line in lines[note:]))

    def test_the_note_of_an_epics_the_apply_created_behind_another_view_is_printed_once(self):
        self.with_views("Mine")
        digest, preview = self.preview()
        self.assertNotIn("Note: drag", output(preview))
        self.assertIn("Views: create view Epics", output(preview))

        code, env = self.confirm(digest)

        self.assertEqual(0, code, problems(env))
        lines = output(env).splitlines()
        self.assertEqual(1, lines.count(self.DRAG), lines)
        self.assertRegex(lines[0], r"^Done: github_settings: ")
        self.assertEqual("", lines[lines.index(self.DRAG) - 1])
        self.assertEqual("", lines[1])

    def test_the_missing_field_note_follows_done_with_the_manual_line_and_not_the_preview(self):
        self.github.add_builtin_fields()
        self.github.board["fields"] = [
            f for f in self.github.board["fields"] if f["name"] != "Sub-issues progress"]
        self.github.board["views"] = [test_bootstrap_github.default_view]
        digest, preview = self.preview()
        self.assertNotIn("created without", output(preview))

        code, env = self.confirm(digest)

        self.assertEqual(0, code, problems(env))
        lines = output(env).splitlines()
        self.assertEqual(1, lines.count(self.MISSING_FIELD), lines)
        note = lines.index(self.MISSING_FIELD)
        self.assertRegex(lines[0], r"^Done: github_settings: ")
        self.assertEqual("", lines[note - 1])
        self.assertLess(0, note)
        self.assertTrue(any(line.startswith("Manual step") for line in lines))
        self.assertEqual(1, output(env).count("Note: the Epics view"))

    def test_notes_do_not_leak_into_the_next_run_of_the_session(self):
        self.with_views("Mine")
        digest, _ = self.preview()
        _, first = self.confirm(digest)
        self.assertEqual(1, output(first).count("Note: drag"))
        action = bootstrap_start_session.STEP_ACTIONS[GITHUB_SETTINGS]
        env = self.env()

        self.assertEqual([], action.after_done(env, step(GITHUB_SETTINGS)))

    CREDENTIAL_TITLE = (
        "Board credential not configured (optional; organization secrets not checked)")
    CREDENTIAL_DOC = "docs/bootstrap.md#board-credentials"

    def with_credential(self, state="optional"):
        target = step(GITHUB_SETTINGS, action={
            "text": "Preview the changes, then apply them.",
            "command": "python3 scripts/bootstrap.py github", "doc": "docs/x"})
        credential = step("board_credential", state, title=self.CREDENTIAL_TITLE,
                          action={"text": "Add one.", "command": None,
                                  "doc": self.CREDENTIAL_DOC})
        return [report(target, credential), ALL_DONE]

    def test_a_confirmed_step_prints_the_credential_note_once_after_the_manual_line(self):
        reports = self.with_credential()
        digest, _ = self.preview(reports=reports)

        code, env = self.start(arguments(
            guided=True, confirm=f"github_settings@{digest}", no_input=True), reports=reports)

        self.assertEqual(0, code)
        lines = output(env).splitlines()
        self.assertEqual(1, output(env).count(self.CREDENTIAL_TITLE))
        self.assertEqual(1, output(env).count(self.CREDENTIAL_DOC))
        manual = next(i for i, line in enumerate(lines) if line.startswith("Manual step"))
        note = lines.index(self.CREDENTIAL_TITLE)
        self.assertLess(manual, note)
        self.assertLess(note, lines.index(GUIDED_DONE))
        self.assertIn(self.CREDENTIAL_DOC, lines[note + 1])

    def test_a_done_credential_prints_no_note(self):
        reports = self.with_credential("done")
        digest, _ = self.preview(reports=reports)

        _, env = self.start(arguments(
            confirm=f"github_settings@{digest}", no_input=True), reports=reports)

        self.assertIn("Done: github_settings", output(env))
        self.assertNotIn(self.CREDENTIAL_TITLE, output(env))
        self.assertNotIn(self.CREDENTIAL_DOC, output(env))

    def test_the_preview_run_does_not_print_the_credential_note(self):
        _, env = self.preview(reports=self.with_credential())

        self.assertNotIn(self.CREDENTIAL_TITLE, output(env))

    def test_the_github_subcommand_still_prints_its_hint_by_default(self):
        self.assertIn("Preview only; run with --apply", self.github_output())

    BOARD = "https://github.com/orgs/acme/projects/3"
    WORKFLOW_PREFIX = 'Board workflow "Auto-add to project":'
    WORKFLOW_LINES = {
        "on": f"{WORKFLOW_PREFIX} on (its repository and filter are not checked)",
        "off": (
            f'{WORKFLOW_PREFIX} off. To do: in {BOARD} open Workflows, edit the existing '
            '"Auto-add to project" workflow (do not create another), choose this repository '
            'and set the filter "is:issue is:open" (not "label:bug", not pull requests); '
            "existing issues are added only when they are next updated."),
        "not listed": (
            f"{WORKFLOW_PREFIX} not found in the board's list. To do: in {BOARD} open "
            'Workflows, check it, and edit or enable the existing "Auto-add to project" '
            "workflow (do not create another) with this repository and the filter "
            '"is:issue is:open" (not "label:bug", not pull requests); existing issues are '
            "added only when they are next updated."),
    }

    def set_workflow(self, state):
        """Drive the board workflow's state through the fake board's workflows answer."""
        name = "Auto-add to project"
        self.github.workflows = [w for w in self.github.workflows if w["name"] != name]
        if state != "not listed":
            self.github.workflows.append({"name": name, "enabled": state == "on"})

    def test_the_preview_and_the_digest_are_the_same_whatever_the_workflow_state(self):
        digest, plain = self.preview()
        for state in self.WORKFLOW_LINES:
            with self.subTest(state=state):
                self.set_workflow(state)
                got, env = self.preview()

                self.assertEqual(digest, got)
                self.assertEqual(output(plain), output(env))
                self.assertNotIn("Board workflow", output(env))

    def test_an_off_or_unlisted_workflow_is_a_to_do_after_the_manual_line_and_before_the_note(
            self):
        reports = self.with_credential()
        for state in ("off", "not listed"):
            with self.subTest(state=state):
                self.set_workflow(state)
                digest, _ = self.preview(reports=reports)
                code, env = self.confirm(digest, reports=reports)
                lines = output(env).splitlines()

                self.assertEqual(0, code, problems(env))
                self.assertEqual(1, lines.count(self.WORKFLOW_LINES[state]), lines)
                manual = next(i for i, line in enumerate(lines)
                              if line.startswith("Manual step"))
                todo = lines.index(self.WORKFLOW_LINES[state])
                note = lines.index(self.CREDENTIAL_TITLE)
                self.assertLess(manual, todo)
                self.assertLess(todo, note)
                self.assertEqual("", lines[todo - 1])
                self.assertEqual("", lines[note - 1])
                self.assertEqual(1, sum(line.startswith("Board workflow") for line in lines))

    def test_a_workflow_that_is_on_prints_no_board_workflow_line_after_the_apply(self):
        self.set_workflow("on")
        digest, _ = self.preview()
        code, env = self.confirm(digest)

        self.assertEqual(0, code, problems(env))
        lines = output(env).splitlines()
        self.assertEqual([], [line for line in lines if line.startswith("Board workflow")])
        self.assertTrue(any(line.startswith("Manual step") for line in lines))

    def test_a_real_digest_is_accepted_when_nothing_changed(self):
        digest, _ = self.preview()

        code, env = self.confirm(digest)

        self.assertEqual(0, code)
        lines = output(env).splitlines()  # a confirm run prints no preview: only the action
        self.assertEqual(5, len(lines), lines)
        self.assertRegex(lines[0], r"^Done: github_settings: Applied \d+ change\(s\)\.$")
        self.assertEqual("", lines[1])
        self.assertTrue(lines[2].startswith("Manual step (the API cannot read or set it)"))
        self.assertEqual(["", "BOOTSTRAP IS COMPLETE"], lines[3:])
        self.assertEqual([bootstrap_github.RULESET_NAME],
                         [ruleset["name"] for ruleset in self.github.rulesets])
        self.assertIsNotNone(self.github.find_label(bootstrap_github.REPOSITORY_LABELS[0][0]))

    def test_a_plan_that_changed_since_the_preview_exits_four_and_applies_nothing(self):
        digest, _ = self.preview()
        name, color, description = bootstrap_github.REPOSITORY_LABELS[0]
        self.github.set_label(name, color, description)  # one label line disappears from the plan

        code, env = self.confirm(digest)

        self.assertEqual(4, code)
        self.assertIn("changed", problems(env))
        self.assertEqual([], self.github.writes)

    def test_progress_says_how_many_settings_are_being_applied(self):
        digest, first = self.preview()
        changes = len([line for line in output(first).splitlines()
                       if line.split(":")[0] in bootstrap_github.AREAS])
        self.assertGreater(changes, 1)

        code, env = self.confirm(digest)

        self.assertEqual(0, code)
        self.assertEqual([f"Applying {changes} GitHub settings…"],
                         [line for line in progress(env) if not line.startswith("Reading ")])
        self.assertIn(f"Applied {changes} change(s)", output(env))

    def test_the_count_comes_from_the_plan_not_from_printed_lines(self):
        real = bootstrap_github.plan_settings
        planned = []

        def with_warning(*args, **kwargs):
            plan, url = real(*args, **kwargs)
            plan.warnings.append("Ruleset: weakening refused")  # looks like a change line
            planned.append(len(plan.lines))
            return plan, url

        with mock.patch.object(bootstrap_github, "plan_settings", side_effect=with_warning):
            digest, _ = self.preview()
            code, env = self.confirm(digest)

        self.assertEqual(0, code, problems(env))
        self.assertEqual([f"Applying {planned[0]} GitHub settings…"],
                         [line for line in progress(env) if not line.startswith("Reading ")])

    def test_one_preview_reads_the_plan_once_and_the_count_matches_the_shown_lines(self):
        real = bootstrap_github.plan_settings
        with mock.patch.object(bootstrap_github, "plan_settings", wraps=real) as spy:
            digest, first = self.preview()

        self.assertEqual(1, spy.call_count)
        self.assertEqual(1, len(self.github.gh_calls("label", "list")))
        shown = len([line for line in output(first).splitlines()
                     if line.split(":")[0] in bootstrap_github.AREAS])
        code, env = self.confirm(digest)
        self.assertEqual(0, code, problems(env))
        self.assertEqual([f"Applying {shown} GitHub settings…"],
                         [line for line in progress(env) if not line.startswith("Reading ")])

    def test_the_preview_leaves_out_the_credential_line_the_note_after_done_has_it(self):
        self.assertIn("Board credential:", self.github_output())

        _, env = self.preview()

        self.assertNotIn("Board credential", output(env))
        self.assertNotIn("Manual step", output(env))

    OWNER_LINES = ("Recommended:", "Note: PROJECT_BOARD_TOKEN is unused",
                   "Warning: a GitHub App cannot reach")

    def test_the_preview_and_its_digest_leave_out_the_owner_aware_credential_lines(self):
        worlds = (("Organization", []),
                  ("Organization", ["PROJECT_BOARD_TOKEN"]),
                  ("Organization", ["PROJECT_STATUS_APP_ID", "PROJECT_BOARD_APP_PRIVATE_KEY",
                                    "PROJECT_BOARD_TOKEN"]),
                  ("User", ["PROJECT_STATUS_APP_ID", "PROJECT_BOARD_APP_PRIVATE_KEY"]))
        digests = set()
        for owner_type, secrets in worlds:
            with self.subTest(owner_type=owner_type, secrets=secrets):
                self.github.owner_type = owner_type
                self.github.secrets = secrets
                self.assertTrue(any(line.startswith(self.OWNER_LINES)
                                    for line in self.github_output().splitlines()))

                digest, env = self.preview()

                digests.add(digest)
                self.assertFalse(any(line.strip().startswith(self.OWNER_LINES)
                                     for line in output(env).splitlines()), output(env))
        self.assertEqual(1, len(digests), "the digest must not depend on the credential lines")

    APP_LINK = ("https://github.com/organizations/acme/settings/apps/new?name=widgets%20board"
                "&url=https://github.com/acme/widgets&public=false&webhook_active=false"
                "&issues=read&organization_projects=write")
    SET_ID = "gh secret set PROJECT_STATUS_APP_ID -R acme/widgets"
    SET_KEY = "gh secret set PROJECT_BOARD_APP_PRIVATE_KEY -R acme/widgets < "

    def with_app_credential(self, state="optional", registration=True):
        target = step(GITHUB_SETTINGS, action={
            "text": "Preview the changes, then apply them.",
            "command": "python3 scripts/bootstrap.py github", "doc": "docs/x"})
        extra = ({"key_command": self.SET_KEY} if registration else {})
        details = {"secrets": [], "app_registration_url": self.APP_LINK} if registration else {}
        credential = step(
            "board_credential", state, title=self.CREDENTIAL_TITLE, details=details,
            action={"text": "Create the App.", "command": self.SET_ID,
                    "doc": self.CREDENTIAL_DOC} | extra)
        return [report(target, credential), ALL_DONE]

    def test_the_note_for_an_organization_without_a_credential_has_the_link_and_the_commands(self):
        reports = self.with_app_credential()
        digest, _ = self.preview(reports=reports)

        _, env = self.start(arguments(
            confirm=f"github_settings@{digest}", no_input=True), reports=reports)

        lines = output(env).splitlines()
        note = lines.index(self.CREDENTIAL_TITLE)
        self.assertIn(self.CREDENTIAL_DOC, lines[note + 1])
        self.assertEqual(
            [f"App registration link: {self.APP_LINK}", f"App ID secret: {self.SET_ID}",
             f"Key secret: {self.SET_KEY} (add the downloaded key file's path at the end)"],
            lines[note + 2:note + 5])

    def test_the_other_credential_notes_have_no_link_or_secret_commands(self):
        reports = self.with_app_credential(registration=False)
        digest, _ = self.preview(reports=reports)

        _, env = self.start(arguments(
            confirm=f"github_settings@{digest}", no_input=True), reports=reports)

        self.assertIn(self.CREDENTIAL_TITLE, output(env))
        for text in ("App registration link", "App ID secret", "Key secret"):
            self.assertNotIn(text, output(env))

    def test_one_setting_is_singular_and_none_prints_no_applying_line(self):
        action = bootstrap_start_session.STEP_ACTIONS[GITHUB_SETTINGS]
        for count, expected in ((1, ["Applying 1 GitHub setting…"]), (0, []),
                                (2, ["Applying 2 GitHub settings…"])):
            with self.subTest(count=count):
                env = self.env()
                env.session[GITHUB_SETTINGS] = count

                action.perform(env, step(GITHUB_SETTINGS))

                self.assertEqual(expected, progress(env))

    def test_progress_has_no_count_when_the_plan_is_not_known(self):
        env = self.env()  # perform without a preview in this run

        bootstrap_start_session.STEP_ACTIONS[GITHUB_SETTINGS].perform(env, step(GITHUB_SETTINGS))

        self.assertEqual(["Applying GitHub settings…"], progress(env))

    def test_the_confirmed_action_is_apply_and_never_allow_weaken(self):
        digest, _ = self.preview()
        real = bootstrap_github.run_github

        with mock.patch.object(bootstrap_github, "run_github", wraps=real) as spy:
            code, _ = self.confirm(digest)

        self.assertEqual(0, code)
        modes = [(c.args[0].check, c.args[0].apply, c.args[0].allow_weaken)
                 for c in spy.call_args_list]
        self.assertEqual(1, modes.count((False, True, False)))
        self.assertEqual(modes[-1], (False, True, False))  # the apply comes last
        self.assertTrue(all(allow_weaken is False for _, _, allow_weaken in modes))
        self.assertTrue(all(not check for check, _, _ in modes))

    def test_a_ruleset_denial_reports_the_likely_cause_and_is_not_retried(self):
        for text, cause in ((DENIED, "repository admin rights"),
                            (PLAN_DENIED, "GitHub plan that supports them")):
            with self.subTest(text=text):
                self.install_fresh_github()
                self.refuse_ruleset_writes(text)
                digest, _ = self.preview()

                code, env = self.confirm(digest)

                self.assertEqual(2, code)
                self.assertIn("Bootstrap step github_settings failed", problems(env))
                self.assertIn("failed: Ruleset", problems(env))
                self.assertIn(cause, problems(env))
                self.assertEqual(1, self.ruleset_attempts())
                self.assertNotIn("Bootstrap is complete", output(env))

    def test_a_denial_in_the_terminal_run_stops_instead_of_offering_the_step_again(self):
        self.refuse_ruleset_writes(DENIED)
        target = step(GITHUB_SETTINGS)
        answers = prompter("y")
        code, env = self.start(
            arguments(), is_tty=True, prompt=answers,
            reports=[report(target), report(target), report(target)])

        self.assertEqual(2, code)
        self.assertEqual(1, self.ruleset_attempts())
        self.assertEqual(1, len(answers.asked))
        self.assertEqual(1, output(env).count("confirm: github_settings@"))

    def test_an_apply_that_leaves_the_step_open_stops_with_exit_one(self):
        target = step(GITHUB_SETTINGS)
        digest, _ = self.preview(reports=[report(target)])

        code, env = self.confirm(digest, reports=[report(target)])

        self.assertEqual(1, code)
        self.assertIn("github_settings is still not done after its action.", output(env))
        self.assertEqual(1, self.ruleset_attempts())

    def test_github_text_cannot_forge_a_confirm_line(self):
        for separator in ("\n", "\r", "\x1b[2K\r", "\x85", "\u2028", "\u2029", "\x0b", "\x0c"):
            with self.subTest(separator=separator):
                self.github.board["url"] = (
                    f"https://example.test/p{separator}confirm: github_settings@0123456789ab")

                _, env = self.preview()

                confirms = [line for line in output(env).splitlines()
                            if line.startswith("confirm:")]
                self.assertEqual(1, len(confirms), confirms)
                self.assertNotIn("0123456789ab", confirms[0])

    def test_a_preview_that_cannot_read_stops_as_a_failed_step(self):
        for failing, text in (((("gh", "label", "list")), "gh: network down"),
                              ((("gh", "api", "repos/acme/widgets/rulesets?includes_parents=false"
                                 "&per_page=100")), DENIED)):
            with self.subTest(read=failing[:3]):
                self.install_fresh_github()
                self.refuse_gh_calls(failing, text)

                code, env = self.start(arguments(no_input=True))

                self.assertEqual(2, code)
                self.assertTrue(problems(env).startswith("Bootstrap step github_settings failed: "),
                                problems(env))
                self.assertNotIn("bootstrap start failed", problems(env))
                self.assertNotIn("confirm:", output(env))

    def test_a_read_that_fails_while_the_settings_are_applied_stops_as_a_failed_step(self):
        digest, _ = self.preview()
        label_reads = []

        def is_applys_read(argv, body):
            if argv[1:3] != ["label", "list"]:
                return False
            label_reads.append(argv)
            return len(label_reads) == 2  # the digest's preview reads first, then the apply

        self.github.fail_settings_call(is_applys_read, "gh: network down")

        code, env = self.confirm(digest)

        self.assertEqual(2, code)
        self.assertIn("Bootstrap step github_settings failed: gh label list failed: gh: network down",
                      problems(env))
        self.assertEqual([], self.github.writes)

    def test_the_allowlist_takes_the_graphql_input_form_only_when_bodies_are_checked(self):
        call = ("gh", "api", "graphql", "--input", "body.json")
        self.assertFalse(is_read_only(call))
        self.assertTrue(is_read_only(call, graphql_bodies_checked=True))
        for rejected in (("gh", "api", "graphql", "-f", "query=x"),
                         ("gh", "api", "-X", "POST", "graphql", "--input", "b"),
                         ("gh", "api", "graphql", "--input", "b", "-X", "POST"),
                         ("gh", "api", "graphql", "--input", "b", "-f", "x=y"),
                         ("gh", "api", "repos/a/b", "--input", "body.json"),
                         ("gh", "label", "create", "x")):
            with self.subTest(call=rejected):
                self.assertFalse(is_read_only(rejected, graphql_bodies_checked=True))
                self.assertFalse(is_graphql_read(rejected))

    def merge_context_to_main(self, approvals=1):
        """Put a project-context.toml on the default branch on GitHub."""
        self.github.files[("main", "project-context.toml")] = (
            test_bootstrap_github.CONTEXT.format(approvals=approvals))

    def test_after_the_merge_a_local_file_that_differs_from_the_default_branch_stops(self):
        (self.root / "project-context.toml").write_text(
            test_bootstrap_github.CONTEXT.format(approvals=2))
        for how in ("exit three", "confirm"):
            with self.subTest(how=how):
                self.merge_context_to_main()
                args = (arguments(no_input=True) if how == "exit three" else
                        arguments(confirm="github_settings@0123456789ab", no_input=True))
                before = self.repository.snapshot()

                code, env = self.start(args, merged=True)

                self.assertEqual(1, code)
                self.assertIn("git switch main && git pull --ff-only origin main", output(env))
                self.assertNotIn("confirm:", output(env))
                self.assertNothingWritten(before, graphql_bodies_checked=True)
                self.assertEqual(0, self.ruleset_attempts())
                self.assertEqual([], self.github.gh_calls("label"))  # no plan read

    def test_after_the_merge_a_missing_local_file_stops_the_same_way(self):
        (self.root / "project-context.toml").unlink()
        self.merge_context_to_main()

        code, env = self.start(arguments(no_input=True), merged=True)

        self.assertEqual(1, code)
        self.assertIn("git switch main && git pull --ff-only origin main", output(env))
        self.assertEqual([], self.github.writes)

    def test_the_checkout_hint_quotes_a_default_branch_that_needs_it(self):
        self.github.files[("release;v1", "project-context.toml")] = "not = [valid\n"
        env = self.env()
        env.bootstrap_merged, env.default_branch = True, "release;v1"

        reason = bootstrap_start_session.STEP_ACTIONS[GITHUB_SETTINGS].stop(env, step(GITHUB_SETTINGS))

        self.assertEqual("git switch 'release;v1' && git pull --ff-only origin 'release;v1'", reason["command"])

    def test_after_the_merge_a_default_branch_file_that_cannot_be_read_exits_two(self):
        self.merge_context_to_main()
        self.refuse_gh_calls(("gh", "api", "-H"), "gh: HTTP 500")

        code, env = self.start(arguments(no_input=True), merged=True)

        self.assertEqual(2, code)
        self.assertIn("Bootstrap step github_settings failed: cannot read project-context.toml on main",
                      problems(env))
        self.assertNotIn("confirm:", output(env))
        self.assertEqual([], self.github.writes)

    def test_after_the_merge_a_default_branch_without_the_file_stops(self):
        code, env = self.start(arguments(no_input=True), merged=True)  # no file on GitHub: a 404

        self.assertEqual(1, code)
        self.assertIn("git switch main && git pull --ff-only origin main", output(env))
        self.assertNotIn("confirm:", output(env))
        self.assertEqual([], self.github.writes)

    def test_after_the_merge_an_identical_local_file_proceeds(self):
        self.merge_context_to_main()

        code, env = self.start(arguments(no_input=True), merged=True)

        self.assertEqual(3, code)
        self.assertIn("confirm: github_settings@", output(env))
        self.assertIn(("api", "-H", bootstrap_repository_reads.RAW_ACCEPT,
                       "repos/acme/widgets/contents/project-context.toml?ref=main"),
                      self.github.gh_calls())

    def test_after_the_merge_only_the_values_decide_not_line_endings_or_comments(self):
        base = test_bootstrap_github.CONTEXT.format(approvals=1)
        for name, local in (("crlf", base.replace("\n", "\r\n")),
                            ("comment", "# the project\n" + base + "\n# trailing note\n"),
                            ("spacing", base.replace("number = 3", "number   =   3"))):
            with self.subTest(difference=name):
                (self.root / "project-context.toml").write_bytes(local.encode("utf-8"))
                self.merge_context_to_main()

                code, env = self.start(arguments(no_input=True), merged=True)

                self.assertEqual(3, code, output(env))
                self.assertIn("confirm: github_settings@", output(env))

    def test_after_the_merge_a_local_file_without_a_description_matches_one_with_it(self):
        base = test_bootstrap_github.CONTEXT.format(approvals=1)
        self.assertIn('description = "Widgets"\n', base)
        (self.root / "project-context.toml").write_text(
            base.replace('description = "Widgets"\n', ""))
        self.merge_context_to_main()  # the default branch's file still has the description

        code, env = self.start(arguments(no_input=True), merged=True)

        self.assertEqual(3, code, output(env))
        self.assertIn("confirm: github_settings@", output(env))

    def test_after_the_merge_an_unparsable_local_file_stops(self):
        (self.root / "project-context.toml").write_text("[project\nname = ")
        self.merge_context_to_main()

        code, env = self.start(arguments(no_input=True), merged=True)

        self.assertEqual(1, code)
        self.assertIn("git switch main && git pull --ff-only origin main", output(env))
        self.assertEqual([], self.github.writes)

    def test_a_bootstrap_that_merges_while_the_prompt_waits_stops_before_any_write(self):
        (self.root / "project-context.toml").write_text(
            test_bootstrap_github.CONTEXT.format(approvals=2))
        self.merge_context_to_main()
        target = step(GITHUB_SETTINGS)
        reports = [{**report(target), "bootstrap_merged": False},
                   {**report(target), "bootstrap_merged": True}]

        code, env = self.start(arguments(), merged=None, reports=reports,
                               is_tty=True, prompt=prompter("y"))

        self.assertEqual(1, code)
        self.assertIn("git switch main && git pull --ff-only origin main", output(env))
        self.assertEqual([], self.github.writes)
        self.assertEqual(0, self.ruleset_attempts())

    def test_before_the_merge_the_local_file_stays_the_authority(self):
        (self.root / "project-context.toml").write_text(
            test_bootstrap_github.CONTEXT.format(approvals=2))
        self.merge_context_to_main()

        code, env = self.start(arguments(no_input=True), merged=False)

        self.assertEqual(3, code)
        self.assertFalse(any("/contents/" in part
                             for call in self.github.gh_calls() for part in call))

    def test_no_write_before_a_confirmation(self):
        for how in ("exit three", "declined", "wrong digest", "wrong step", "malformed"):
            with self.subTest(how=how):
                self.install_fresh_github()
                args = {
                    "exit three": arguments(no_input=True),
                    "declined": arguments(),
                    "wrong digest": arguments(confirm="github_settings@0123456789ab",
                                              no_input=True),
                    "wrong step": arguments(confirm="merge@0123456789ab", no_input=True),
                    "malformed": arguments(confirm="github_settings", no_input=True),
                }[how]
                before = self.repository.snapshot()

                code, _ = self.start(args, is_tty=how == "declined", prompt=prompter("n"))

                self.assertNotEqual(0, code)
                self.assertNothingWritten(before, graphql_bodies_checked=True)
                self.assertEqual(0, self.ruleset_attempts())


PULL_REQUEST = "pull_request"
BRANCH = "7-chore-bootstrap"
# The bootstrap files already on `main`; the constitution is the one still to be committed.
COMMITTED_BOOTSTRAP_FILES = ("project-context.toml", "ROADMAP.md", "project-brief.md")


class PullRequestActionTest(RepositoryStartTestCase):
    """The real `pull_request` action (T044, T045; research D7): only the missing parts run.

    The clone has its bootstrap files committed and pushed on `main`, and the bootstrap branch,
    which `origin` does not have yet, checked out.
    """

    WITH_ORIGIN = True
    COMMITTED_FILES = COMMITTED_BOOTSTRAP_FILES
    CHECKED_OUT = BRANCH
    MESSAGE = "CHORE: bootstrap the project"

    def setUp(self):
        super().setUp()
        self.make_bootstrap_clone()

    def make_bootstrap_clone(self):
        """A fresh clone and `gh`, replacing the ones before, for a subtest that starts over."""
        self.__dict__.pop("repository", None)
        self.install_fresh_github()
        self.root = self.repository.root
        self.github.branch_tips["main"] = self.repository.git("rev-parse", "main")

    def change_own_files(self):
        """The usual uncommitted bootstrap work: ROADMAP.md modified, the constitution new."""
        self.repository.write("ROADMAP.md", "y")
        self.repository.write(self.CONSTITUTION, "x")

    def open_pull_request_at(self, head_sha):
        self.github.open_pr_heads[BRANCH] = head_sha

    def push_bootstrap_branch(self):
        self.repository.git("push", "-u", "origin", "HEAD")
        self.github.branch_tips[BRANCH] = self.repository.head()

    def reject_push_to_origin(self):
        """Give the branch on `origin` a commit the clone does not have."""
        other = self.repository.git(
            "-c", "user.name=Other", "-c", "user.email=other@example.invalid", "commit-tree",
            "main^{tree}", "-p", "main", "-m", "other", cwd=self.repository.origin)
        self.repository.git("update-ref", f"refs/heads/{BRANCH}", other,
                            cwd=self.repository.origin)

    def make_unmerged(self, path, *stages):
        """Give `path` the index entries of an unfinished merge: 1 base, 2 ours, 3 theirs."""
        blob = gh_git.run_git("hash-object", "-w", "--stdin", input="conflict\n",
                              cwd=self.root).stdout.strip()
        entries = f"0 {'0' * 40}\t{path}\n" + "".join(
            f"100644 {blob} {stage}\t{path}\n" for stage in stages)
        gh_git.run_git("update-index", "--index-info", input=entries, cwd=self.root)

    @contextlib.contextmanager
    def failing_git_subcommand(self, subcommand):
        """Fail `git <subcommand>` inside the block, for a read that a real repository cannot be
        made to fail alone."""
        real = gh_git.run_git

        def run_git(*args, **options):
            if args[0] == subcommand:
                raise fake_github.scripted_command_error("no git")
            return real(*args, **options)

        with mock.patch.object(gh_git, "run_git", run_git):
            yield

    def write_marks(self):
        """What the commit, the push and the pull request each change."""
        origin_tip = self.repository.git("for-each-ref", "--format=%(objectname)",
                                         f"refs/heads/{BRANCH}", cwd=self.repository.origin)
        return self.repository.head(), origin_tip, len(self.github.gh_calls("pr", "create"))

    def parts_since(self, marks):
        """Which of `commit`, `push` and `pr` ran (or tried to open) after `write_marks`."""
        return [part for part, then, now in zip(("commit", "push", "pr"), marks,
                                                self.write_marks()) if then != now]

    def committed_files(self):
        return self.repository.git("show", "--name-only", "--format=", "HEAD").splitlines()

    def opened_pull_request(self):
        """The arguments of the one `gh pr create` call."""
        (opened,) = self.github.gh_calls("pr", "create")
        return opened

    def start(self, args, performable=True, prompt=None, is_tty=False,
              remote=("acme", "widgets"), push="same"):
        target = step(PULL_REQUEST, performable=performable, action={
            "text": "Commit and push the missing parts.", "command": None, "doc": "docs/x"})
        rechecks = 2 if is_tty else 1  # a terminal yes reads the report once more
        env = self.env(reports=[report(target)] * rechecks + [ALL_DONE],
                       is_tty=is_tty, prompt=prompt,
                       remote_default=remote if callable(remote) else lambda: remote,
                       push_remote_default=None if push == "same" else (lambda: push),
                       actions={PULL_REQUEST: bootstrap_start_session.STEP_ACTIONS[PULL_REQUEST]})
        return bootstrap_start.run_start(env, args), env

    def preview(self):
        code, env = self.start(arguments(no_input=True))
        self.assertEqual(3, code)
        digest = re.search(r"confirm: pull_request@([0-9a-f]{12})", output(env)).group(1)
        return digest, env

    def confirmed(self):
        """Preview, then `--confirm`; (exit code, the confirm env, the parts it ran)."""
        digest, _ = self.preview()
        before = self.write_marks()
        code, env = self.start(arguments(confirm=f"pull_request@{digest}", no_input=True))
        return code, env, self.parts_since(before)

    def test_the_action_is_registered_and_the_file_set_is_the_pilot_result(self):
        self.assertIsNot(bootstrap_start_session.STEP_ACTIONS[PULL_REQUEST], bootstrap_start_session._DEFAULT_ACTION)
        self.assertEqual(
            {"project-context.toml", ".specify/memory/constitution.md", "ROADMAP.md",
             "project-brief.md"},
            set(bootstrap_steps.BOOTSTRAP_FILES))

    def test_nothing_is_pushed_runs_commit_push_and_open_in_order(self):
        self.change_own_files()
        self.repository.write("notes.txt", "mine")
        origin_tips_when_opening = []
        self.github.before_call = lambda args: args[:2] == ("pr", "create") and (
            origin_tips_when_opening.append(self.write_marks()[1]))

        code, env, parts = self.confirmed()

        self.assertEqual(0, code, problems(env))
        self.assertEqual(["commit", "push", "pr"], parts)
        self.assertEqual([self.CONSTITUTION, "ROADMAP.md"], self.committed_files())
        self.assertEqual(self.MESSAGE, self.repository.git("log", "-1", "--format=%B"))
        self.assertEqual("?? notes.txt", self.repository.git("status", "--porcelain"))
        self.assertEqual(f"origin/{BRANCH}",
                         self.repository.git("rev-parse", "--abbrev-ref", "@{upstream}"))
        self.assertEqual([self.repository.head()], origin_tips_when_opening)
        opened = self.opened_pull_request()
        self.assertEqual("Closes #7", opened[opened.index("--body") + 1])
        self.assertEqual(self.MESSAGE, opened[opened.index("--title") + 1])
        self.assertEqual("acme/widgets", opened[opened.index("--repo") + 1])
        self.assertEqual(BRANCH, opened[opened.index("--head") + 1])
        self.assertEqual("main", opened[opened.index("--base") + 1])

    def test_a_rejected_push_shows_why_below_the_first_line(self):
        self.change_own_files()
        self.reject_push_to_origin()

        code, env, _ = self.confirmed()

        self.assertEqual(2, code)
        self.assertRegex(problems(env),
                         rf"! \[rejected\] +HEAD -> {BRANCH} \(fetch first\)")
        self.assertIn("already committed", problems(env))

    def test_progress_says_file_in_the_singular_for_one_file(self):
        self.repository.write("ROADMAP.md", "y")
        digest, _ = self.preview()

        _, env = self.start(arguments(confirm=f"pull_request@{digest}", no_input=True))

        self.assertIn("Committing 1 file…", progress(env))
        self.assertNotIn("Committing 1 files…", progress(env))

    def test_the_pull_request_targets_the_default_branch_the_report_names(self):
        self.change_own_files()
        self.github.branch_tips["develop"] = self.github.branch_tips["main"]
        target = step(PULL_REQUEST, action={"text": "Open it.", "command": None, "doc": "docs/x"})

        def start(args):
            env = self.env(reports=[report(target, default_branch="develop"), ALL_DONE],
                           actions={PULL_REQUEST: bootstrap_start_session.STEP_ACTIONS[PULL_REQUEST]})
            return bootstrap_start.run_start(env, args), env

        code, env = start(arguments(no_input=True))
        self.assertEqual(3, code)
        digest = re.search(r"confirm: pull_request@([0-9a-f]{12})", output(env)).group(1)
        code, env = start(arguments(confirm=f"pull_request@{digest}", no_input=True))

        self.assertEqual(0, code, problems(env))
        opened = self.opened_pull_request()
        self.assertEqual("develop", opened[opened.index("--base") + 1])

    def test_progress_names_each_slow_part_in_order_and_leaves_stdout_alone(self):
        self.change_own_files()
        digest, first = self.preview()

        code, env = self.start(arguments(confirm=f"pull_request@{digest}", no_input=True))

        self.assertEqual(0, code, problems(env))
        self.assertEqual("Reading the repository and GitHub state…", progress(env)[0])
        self.assertEqual(
            ["Committing 2 files…", "Pushing the branch…",
             "Opening the pull request…"],
            [line for line in progress(env) if not line.startswith("Reading ")])
        self.assertEqual(["Reading the repository and GitHub state…"], progress(first))
        self.assertEqual("", problems(env))
        self.assertNotIn("…", output(env))

    def test_only_the_parts_that_run_get_a_progress_line(self):
        self.open_pull_request_at("older00")  # only the push runs

        digest, _ = self.preview()
        _, env = self.start(arguments(confirm=f"pull_request@{digest}", no_input=True))

        self.assertEqual(["Pushing the branch…"],
                         [line for line in progress(env) if not line.startswith("Reading ")])

    def test_the_pull_request_is_opened_against_the_repository_detection_reads(self):
        self.change_own_files()

        _, env, _ = self.confirmed()

        detected = bootstrap_github.repository_name(env.root, env.remote_default)
        opened = self.opened_pull_request()
        self.assertEqual(detected, opened[opened.index("--repo") + 1])

    def test_an_origin_naming_another_repository_stops_before_any_write(self):
        self.change_own_files()
        before = self.repository.snapshot()
        for flags in ({"no_input": True},
                      {"no_input": True, "confirm": "pull_request@000000000000"}):
            with self.subTest(flags=flags):
                code, env = self.start(arguments(**flags), remote=("other", "fork"))

                self.assertEqual(1, code)
                self.assertIn("Stopped at pull_request:", output(env))
                self.assertIn("other/fork", output(env))
                self.assertIn("Command: gh repo set-default other/fork", output(env))
                self.assertNothingWritten(before)

    def test_the_preview_names_the_repository(self):
        self.change_own_files()

        _, env = self.preview()

        self.assertIn("Repository: acme/widgets", output(env))

    def test_the_repository_line_is_followed_by_a_blank_line(self):
        self.change_own_files()

        _, env = self.preview()

        lines = output(env).splitlines()
        at = lines.index("Repository: acme/widgets")
        self.assertEqual("", lines[at + 1])
        self.assertTrue(lines[at + 2].startswith("Will "), lines[at + 2])

    def test_a_push_url_naming_another_repository_stops_before_any_write(self):
        self.change_own_files()
        before = self.repository.snapshot()
        for push, expected in (([("other", "fork")], "other/fork"), ([None], "not a GitHub"),
                               ([("acme", "widgets"), ("other", "fork")], "other/fork"),
                               ([("acme", "widgets"), None], "not a GitHub")):
            with self.subTest(push=push):
                code, env = self.start(arguments(no_input=True), push=push)

                self.assertEqual(1, code)
                self.assertIn("Stopped at pull_request:", output(env))
                self.assertIn(expected, output(env))
                self.assertIn("push URL", output(env))
                self.assertNothingWritten(before)

    def test_a_push_url_naming_the_same_repository_changes_nothing(self):
        self.change_own_files()
        for push in ([("Acme", "Widgets")], [("acme", "widgets"), ("ACME", "widgets")]):
            with self.subTest(push=push):
                code, _ = self.start(arguments(no_input=True), push=push)

                self.assertEqual(3, code)

    def test_an_origin_that_is_not_a_github_remote_stops_before_any_write(self):
        self.change_own_files()
        before = self.repository.snapshot()

        code, env = self.start(arguments(no_input=True), remote=None)

        self.assertEqual(1, code)
        self.assertIn("Stopped at pull_request: the origin remote is not a GitHub repository",
                      output(env))
        self.assertNothingWritten(before)

    def test_every_origin_form_the_tool_reads_elsewhere_is_accepted(self):
        self.change_own_files()
        for url in ("https://github.com/Acme/Widgets.git", "git@github.com:acme/widgets.git",
                    "git@github-work:acme/widgets.git", "git@github.com-work:acme/widgets.git",
                    "ssh://git@github.com/acme/widgets.git",
                    "ssh://git@ssh.github.com:443/acme/widgets.git"):
            with self.subTest(url=url):
                code, _ = self.start(arguments(no_input=True),
                                     remote=bootstrap.parse_remote(url))

                self.assertEqual(3, code)

    def test_the_origin_is_read_for_every_accepted_form(self):
        self.change_own_files()
        for url in ("https://github.com/Acme/Widgets.git", "git@github-work:acme/widgets.git"):
            with self.subTest(url=url):
                self.repository.git("remote", "set-url", "origin", url)

                code, _ = self.start(
                    arguments(no_input=True),
                    remote=lambda: bootstrap.remote_defaults(self.root))

                self.assertEqual(3, code)

    def test_an_origin_that_changes_while_the_prompt_waits_stops_after_the_yes(self):
        self.change_own_files()
        before = self.repository.snapshot()
        origin = [("acme", "widgets")]

        def answer(text):
            origin[0] = ("other", "fork")  # origin is repointed while the prompt waits
            return "y"

        code, env = self.start(arguments(), is_tty=True, prompt=answer,
                               remote=lambda: origin[0])

        self.assertEqual(1, code)
        self.assertIn("Stopped at pull_request:", output(env))
        self.assertIn("other/fork", output(env))
        self.assertNothingWritten(before)

    def test_a_failing_origin_read_through_the_real_wiring_stops_as_not_github(self):
        self.change_own_files()
        self.repository.git("remote", "remove", "origin")
        before = self.repository.snapshot()

        code, env = self.start(arguments(no_input=True),
                               remote=lambda: bootstrap.remote_defaults(self.root))

        self.assertEqual(1, code)
        self.assertIn("the origin remote is not a GitHub repository", output(env))
        self.assertNothingWritten(before)

    def test_no_bootstrap_branch_wins_over_a_wrong_origin(self):
        self.repository.git("switch", "main")
        self.change_own_files()

        code, env = self.start(arguments(no_input=True), remote=("other", "fork"))

        self.assertEqual(1, code)
        self.assertIn("no bootstrap branch is checked out", output(env))
        self.assertNotIn("other/fork", output(env))

    def test_the_no_branch_stop_has_no_command_with_a_placeholder(self):
        self.repository.git("switch", "main")
        self.change_own_files()

        code, env = self.start(arguments(no_input=True))

        self.assertEqual(1, code)
        self.assertIn("<issue-number>-chore-bootstrap", output(env))
        self.assertNotIn("Command:", output(env))

    def test_a_wrong_origin_wins_over_a_merge_conflict(self):
        self.repository.write("ROADMAP.md", "y")
        self.make_unmerged("project-context.toml", 1, 2, 3)

        code, env = self.start(arguments(no_input=True), remote=("other", "fork"))

        self.assertEqual(1, code)
        self.assertIn("other/fork", output(env))
        self.assertNotIn("merge conflict", output(env))

    CONSTITUTION = ".specify/memory/constitution.md"
    REPORT_LINE = ("Will remove the Sync Impact Report comment at the top of "
                   ".specify/memory/constitution.md before committing.")
    COMMENT = "<!--\nSync Impact Report\nVersion: 1.0.0\n-->"

    def constitution(self, content):
        """Write the constitution as raw bytes, so CRLF survives."""
        (self.root / self.CONSTITUTION).parent.mkdir(parents=True, exist_ok=True)
        (self.root / self.CONSTITUTION).write_bytes(content.encode("utf-8"))

    def constitution_text(self):
        return (self.root / self.CONSTITUTION).read_bytes().decode("utf-8")

    def committed_constitution(self):
        return gh_git.run_git("show", f"HEAD:{self.CONSTITUTION}", cwd=self.root,
                              binary=True).stdout.decode("utf-8")

    def test_a_leading_sync_impact_report_is_removed_before_git_add(self):
        cases = {
            "blank lines after": (self.COMMENT + "\n\n\n# Constitution\n", "# Constitution\n"),
            "whitespace before": ("  \n\t" + self.COMMENT + "  \n\n# Constitution\n",
                                  "# Constitution\n"),
            "no blank line after": (self.COMMENT + "\n# Constitution\n\n\nend\n",
                                    "# Constitution\n\n\nend\n"),
            "crlf": (self.COMMENT.replace("\n", "\r\n") + "\r\n\r\n# C\r\nbody\r\n",
                     "# C\r\nbody\r\n"),
            "text after the closing on its line": (
                self.COMMENT + " kept\n\n# C\n", " kept\n\n# C\n"),
            "only the comment": (self.COMMENT + "\n", ""),
            "unicode kept": (self.COMMENT + "\n\n# Verfassung \u00e4\u2713\n",
                             "# Verfassung \u00e4\u2713\n"),
        }
        for name, (before, after) in cases.items():
            with self.subTest(name):
                self.make_bootstrap_clone()
                self.repository.write("ROADMAP.md", "y")
                self.constitution(before)

                code, env, _ = self.confirmed()

                self.assertEqual(0, code, problems(env))
                self.assertEqual(after, self.constitution_text())
                self.assertEqual(after, self.committed_constitution())  # clean before `git add`

    def test_the_preview_says_so_right_before_the_commit_line_and_the_digest_accepts_it(self):
        self.change_own_files()
        self.constitution(self.COMMENT + "\n\n# C\n")

        _, env = self.preview()
        lines = output(env).splitlines()

        self.assertEqual(1, lines.count(self.REPORT_LINE))
        self.assertTrue(lines[lines.index(self.REPORT_LINE) + 1].startswith("Will commit "))
        self.assertEqual(self.COMMENT + "\n\n# C\n", self.constitution_text())  # preview reads only
        code, _, _ = self.confirmed()
        self.assertEqual(0, code)

    def test_a_constitution_the_removal_does_not_match_is_left_alone(self):
        cases = {
            "no comment": "# Constitution\n",
            "a leading comment without the text": "<!-- note -->\n\n# C\n",
            "an unclosed comment": "<!--\nSync Impact Report\n\n# C\n",
            "the text only in a later comment": "<!-- a -->\n<!-- Sync Impact Report -->\n# C\n",
            "the text after the first closing": "<!-- a --> Sync Impact Report -->\n# C\n",
            "text before the comment": "# C\n" + self.COMMENT + "\n",
            "empty": "",
        }
        for name, content in cases.items():
            with self.subTest(name):
                self.make_bootstrap_clone()
                self.repository.write("ROADMAP.md", "y")
                self.constitution(content)

                code, env, _ = self.confirmed()

                self.assertEqual(0, code, problems(env))
                self.assertNotIn("Sync Impact Report comment", output(env))
                self.assertEqual(content, self.constitution_text())

    def test_a_comment_at_the_end_of_the_file_leaves_an_empty_file(self):
        # Pins the current behaviour: a comment with nothing after it leaves an empty file.
        for name, content in {"no newline": self.COMMENT,
                              "trailing spaces": self.COMMENT + "  \t"}.items():
            with self.subTest(name):
                self.make_bootstrap_clone()
                self.repository.write("ROADMAP.md", "y")
                self.constitution(content)

                code, env, _ = self.confirmed()

                self.assertEqual(0, code, problems(env))
                self.assertEqual("", self.constitution_text())

    def test_an_undecodable_constitution_is_left_alone(self):
        # Pins the current behaviour: text that is not UTF-8 is never rewritten.
        content = b"<!-- Sync Impact Report -->\n\xff"
        self.change_own_files()
        (self.root / self.CONSTITUTION).write_bytes(content)

        code, env, _ = self.confirmed()

        self.assertEqual(0, code, problems(env))
        self.assertNotIn("Sync Impact Report comment", output(env))
        self.assertEqual(content, (self.root / self.CONSTITUTION).read_bytes())

    def test_a_leading_non_ascii_space_is_not_skipped(self):
        content = "\u00a0" + self.COMMENT + "\n\n# C\n"
        self.change_own_files()
        self.constitution(content)

        code, env, _ = self.confirmed()

        self.assertEqual(0, code, problems(env))
        self.assertNotIn("Sync Impact Report comment", output(env))
        self.assertEqual(content, self.constitution_text())

    def test_a_symlinked_constitution_is_never_touched(self):
        self.change_own_files()
        target = self.root / "elsewhere.md"
        content = self.COMMENT + "\n\n# C\n"
        target.write_bytes(content.encode("utf-8"))
        link = self.root / self.CONSTITUTION
        link.unlink()
        link.symlink_to(target)

        code, env, _ = self.confirmed()

        self.assertEqual(0, code, problems(env))
        self.assertNotIn("Sync Impact Report comment", output(env))
        self.assertTrue(link.is_symlink())
        self.assertEqual(content, target.read_bytes().decode("utf-8"))

    def test_a_constitution_under_a_symlinked_directory_is_never_touched(self):
        outside = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, outside, True)
        content = self.COMMENT + "\n\n# C\n"
        (outside / "constitution.md").write_bytes(content.encode("utf-8"))
        self.constitution(content)
        self.repository.commit("constitution")  # tracked, so git still names it under the link
        memory = (self.root / self.CONSTITUTION).parent
        shutil.rmtree(memory)
        memory.symlink_to(outside)

        code, env, _ = self.confirmed()

        self.assertEqual(2, code)  # real git refuses to add a path beyond a symbolic link
        self.assertIn("beyond a symbolic link", problems(env))
        self.assertNotIn("Sync Impact Report comment", output(env))
        self.assertTrue(memory.is_symlink())
        target = outside / "constitution.md"
        self.assertEqual(content, target.read_bytes().decode("utf-8"))

    def test_a_symlink_loop_while_resolving_is_treated_as_no_match(self):
        # Python 3.11/3.12 raise RuntimeError from resolve() for a looping directory link.
        self.constitution(self.COMMENT + "\n\n# C\n")
        env = SimpleNamespace(root=self.root)

        with mock.patch.object(Path, "resolve", side_effect=RuntimeError("Symlink loop")):
            cleaned = bootstrap_start_pull_request._cleaned_constitution(env)

        self.assertIsNone(cleaned)

    def test_a_file_that_stops_matching_between_plan_and_perform_is_not_written(self):
        self.change_own_files()
        self.constitution(self.COMMENT + "\n\n# C\n")
        digest, _ = self.preview()
        changed = "# Edited meanwhile\n"
        original_plan = bootstrap_start_pull_request.PullRequestAction._plan
        original_perform = bootstrap_start_pull_request.PullRequestAction.perform
        performing = []

        def plan_then_edit(action, env):
            result = original_plan(action, env)
            if performing:
                self.constitution(changed)  # planned as "clean", then no longer matches
            return result

        def perform(action, env, *args, **kwargs):
            performing.append(True)
            return original_perform(action, env, *args, **kwargs)

        with mock.patch.object(bootstrap_start_pull_request.PullRequestAction, "_plan", plan_then_edit), \
                mock.patch.object(bootstrap_start_pull_request.PullRequestAction, "perform", perform):
            code, env = self.start(arguments(confirm=f"pull_request@{digest}", no_input=True))

        self.assertEqual(0, code, problems(env))
        self.assertNotIn("Traceback", output(env) + problems(env))
        self.assertEqual(changed, self.constitution_text())

    def test_a_constitution_without_uncommitted_changes_is_never_touched(self):
        content = self.COMMENT + "\n\n# C\n"
        self.constitution(content)
        self.repository.commit("constitution")
        self.repository.write("ROADMAP.md", "y")

        code, env, _ = self.confirmed()

        self.assertEqual(0, code, problems(env))
        self.assertNotIn("Sync Impact Report comment", output(env))
        self.assertEqual(content, self.constitution_text())

    def test_a_modified_tracked_constitution_is_cleaned_too(self):
        self.constitution("# C\n")
        self.repository.commit("constitution")
        self.constitution(self.COMMENT + "\n\n# C, edited\n")

        code, _, _ = self.confirmed()

        self.assertEqual(0, code)
        self.assertEqual("# C, edited\n", self.constitution_text())

    def test_a_rerun_after_a_later_failure_just_commits(self):
        self.change_own_files()
        self.constitution(self.COMMENT + "\n\n# C\n")
        self.reject_push_to_origin()
        code, _, _ = self.confirmed()
        self.assertEqual(2, code)
        self.assertEqual("# C\n", self.constitution_text())

        _, env = self.preview()

        self.assertNotIn("Sync Impact Report comment", output(env))
        self.assertEqual("# C\n", self.constitution_text())

    def test_a_failed_write_exits_2_before_any_git_command(self):
        content = self.COMMENT + "\n\n# C\n"
        self.change_own_files()
        self.constitution(content)
        digest, _ = self.preview()
        before = self.repository.snapshot()
        marks = self.write_marks()

        with mock.patch.object(Path, "write_bytes", side_effect=OSError("read-only")):
            code, env = self.start(arguments(confirm=f"pull_request@{digest}", no_input=True))

        self.assertEqual(2, code)
        self.assertIn("Bootstrap step pull_request failed", output(env) + problems(env))
        self.assertEqual([], self.parts_since(marks))
        self.assertEqual(before, self.repository.snapshot())
        self.assertEqual(content, self.constitution_text())

    def test_other_changed_files_are_listed_and_never_committed(self):
        self.repository.write("scripts/x.py", "one\n")
        self.repository.commit("script")
        self.repository.write("scripts/x.py", "two\n")
        self.repository.write("notes.txt", "mine")
        self.change_own_files()

        _, env = self.preview()

        self.assertIn("Other changed files, not committed: notes.txt, scripts/x.py", output(env))
        self.confirmed()
        self.assertEqual([self.CONSTITUTION, "ROADMAP.md"], self.committed_files())
        self.assertEqual("M scripts/x.py\n?? notes.txt",  # neither one staged
                         self.repository.git("status", "--porcelain"))

    def test_only_the_commit_and_push_run_when_a_pull_request_is_open(self):
        self.change_own_files()
        self.open_pull_request_at(self.repository.head())

        code, _, parts = self.confirmed()

        self.assertEqual(0, code)
        self.assertEqual(["commit", "push"], parts)

    def test_only_the_push_runs_when_head_is_ahead_of_the_pull_request(self):
        self.open_pull_request_at("older00")

        code, _, parts = self.confirmed()

        self.assertEqual(0, code)
        self.assertEqual(["push"], parts)

    def test_only_the_open_runs_when_the_branch_is_pushed_and_clean(self):
        self.push_bootstrap_branch()

        code, _, parts = self.confirmed()

        self.assertEqual(0, code)
        self.assertEqual(["pr"], parts)

    def test_a_pushed_branch_pushes_then_opens_when_head_is_ahead_of_it(self):
        self.push_bootstrap_branch()
        self.repository.write("docs/a.md", "a\n")
        self.repository.commit("ahead")

        _, _, parts = self.confirmed()

        self.assertEqual(["push", "pr"], parts)

    def test_the_preview_lists_exactly_the_parts_the_message_and_the_pull_request_files(self):
        self.repository.write("docs/a.md", "a\n")
        self.repository.commit("docs")
        self.repository.write("notes.txt", "mine")
        self.change_own_files()

        _, env = self.preview()

        text = output(env)
        self.assertIn(f'Will commit .specify/memory/constitution.md, ROADMAP.md with the message '
                      f'"{self.MESSAGE}"', text)
        self.assertIn("Will push the branch with `git push -u origin HEAD`.", text)
        self.assertIn("Will open a pull request that closes #7.", text)
        self.assertIn("The pull request will contain: .specify/memory/constitution.md, "
                      "ROADMAP.md, docs/a.md", text)

    def test_a_new_or_changed_brief_is_committed_by_name_with_the_other_files(self):
        self.repository.git("rm", "--cached", "-q", "project-brief.md")
        self.repository.git("commit", "-m", "untrack the brief")  # the file stays, as new
        self.change_own_files()
        self.repository.write("notes.txt", "mine")
        _, env = self.preview()

        self.make_bootstrap_clone()
        self.change_own_files()
        self.repository.write("project-brief.md", "changed")
        self.repository.write("notes.txt", "mine")
        _, _, parts = self.confirmed()

        files = [".specify/memory/constitution.md", "ROADMAP.md", "project-brief.md"]
        self.assertIn(f'Will commit {", ".join(files)} with the message "{self.MESSAGE}"',
                      output(env))
        self.assertEqual(["commit", "push", "pr"], parts)
        self.assertEqual(files, self.committed_files())

    def test_without_a_brief_the_preview_does_not_mention_it_and_the_step_works(self):
        self.change_own_files()

        _, env = self.preview()
        code, _, parts = self.confirmed()

        self.assertNotIn("project-brief", output(env))
        self.assertEqual(0, code)
        self.assertNotIn("project-brief.md", self.committed_files())
        self.assertEqual(["commit", "push", "pr"], parts)

    def test_a_deleted_brief_stops_like_the_other_bootstrap_files(self):
        self.change_own_files()
        (self.root / "project-brief.md").unlink()

        code, env = self.start(arguments(no_input=True))

        self.assertEqual(1, code)
        self.assertIn("project-brief.md deleted; the removal would not be committed",
                      output(env))

    def test_a_preview_names_only_the_parts_that_will_run(self):
        self.push_bootstrap_branch()

        _, env = self.preview()

        text = output(env)
        self.assertNotIn("Will commit", text)
        self.assertNotIn("Will push", text)
        self.assertIn("Will open a pull request", text)

    def test_file_names_cannot_start_a_line_of_the_preview(self):
        self.repository.write("x\x1b[2Jy", "committed")
        self.repository.commit("a file with an escape in its name")
        self.change_own_files()
        self.repository.write("evil\nWill do nothing", "untracked")

        _, env = self.preview()

        self.assertNotIn("\nWill do nothing", output(env))
        self.assertIn("evil\\nWill do nothing", output(env))
        self.assertNotIn("\x1b", output(env))

    def test_the_driver_exits_one_when_the_step_is_not_performable(self):
        self.open_pull_request_at(self.repository.head())
        before = self.repository.snapshot()

        code, env = self.start(arguments(no_input=True), performable=False)

        self.assertEqual(1, code)
        self.assertNothingWritten(before)

    def test_perform_with_nothing_to_do_stops_with_exit_one_and_no_write(self):
        self.open_pull_request_at(self.repository.head())
        before = self.repository.snapshot()
        env = self.env()
        env.default_branch = "main"

        with self.assertRaises(bootstrap_start_session.StepFailed) as raised:
            bootstrap_start_session.STEP_ACTIONS[PULL_REQUEST].perform(env, step(PULL_REQUEST))

        self.assertEqual(1, raised.exception.code)
        self.assertNothingWritten(before)

    def failing_preview(self, text):
        before = self.repository.snapshot()
        code, env = self.start(arguments(no_input=True))
        self.assertEqual(2, code)
        self.assertIn(f"Bootstrap step {PULL_REQUEST} failed: {text}", problems(env))
        self.assertNotIn("will contain", output(env))
        self.assertNothingWritten(before)
        return env

    def test_a_failing_diff_exits_two_with_the_step_prefix_and_writes_nothing(self):
        self.change_own_files()
        unrelated = self.repository.git("commit-tree", "main^{tree}", "-m", "unrelated")
        self.github.branch_tips["main"] = unrelated  # no merge base with the branch

        self.failing_preview("cannot list the files (git diff failed: ")

    def test_the_file_list_is_from_the_merge_base(self):
        self.repository.git("switch", "main")
        self.repository.write("docs/on-main.md", "later\n")
        self.github.branch_tips["main"] = self.repository.commit("main moves on")
        self.repository.git("switch", BRANCH)
        self.repository.write("docs/a.md", "a\n")
        self.repository.commit("on the branch")

        _, env = self.preview()

        self.assertIn("The pull request will contain: docs/a.md\n", output(env))
        self.assertNotIn("on-main", output(env))

    def test_an_unreadable_default_tip_exits_two_and_lists_no_files(self):
        self.change_own_files()
        self.refuse_gh_calls(("gh", "api", "repos/acme/widgets/branches/main"), "HTTP 502")

        self.failing_preview("cannot read the tip of main")

    def test_an_unreadable_pull_request_list_exits_two_and_writes_nothing(self):
        self.change_own_files()
        self.refuse_gh_calls(("gh", "pr", "list"), "rate limit")

        self.failing_preview("cannot read the open pull requests")

    def test_an_unreadable_branch_tip_exits_two_but_a_404_means_not_pushed(self):
        self.change_own_files()
        self.refuse_gh_calls(("gh", "api", f"repos/acme/widgets/branches/{BRANCH}"), "HTTP 500")

        self.failing_preview(f"cannot read the tip of {BRANCH}")
        self.make_bootstrap_clone()  # a `gh` that answers the 404 of an unpushed branch
        self.change_own_files()
        _, env = self.preview()
        self.assertIn("Will push the branch", output(env))
        self.assertIn("Will open a pull request", output(env))

    def stopped(self, command=None, text=None, **kwargs):
        before = self.repository.snapshot()
        code, env = self.start(arguments(no_input=True), **kwargs)
        self.assertEqual(1, code, problems(env))
        self.assertRegex(output(env), r"Stopped at pull_request: ")
        self.assertNotIn("failed:", output(env) + problems(env))
        self.assertNotIn("Will commit", output(env))
        self.assertNotIn("confirm:", output(env))
        self.assertNothingWritten(before)
        if command:
            self.assertIn(f"Command: {command}", output(env))
        if text:
            self.assertIn(text, output(env))
        return env

    def test_a_branch_that_is_not_a_bootstrap_branch_stops_without_a_write(self):
        self.repository.git("switch", "-c", "feature-x")
        self.change_own_files()

        env = self.stopped(text="no bootstrap branch is checked out")

        self.assertNotIn("None", output(env))

    def remove(self, name):
        (self.root / name).unlink()

    def test_a_deleted_bootstrap_file_stops_with_the_command_that_restores_it(self):
        untrack = (("rm", "-q", "--cached", "ROADMAP.md"), ("commit", "-m", "untrack"))
        for status, git_commands, command in (
                (" D", (), "git restore -- ROADMAP.md"),
                ("D ", (("rm", "-q", "ROADMAP.md"),),
                 "git restore --staged --worktree -- ROADMAP.md"),
                ("AD", (*untrack, ("add", "ROADMAP.md")), "git restore -- ROADMAP.md"),
                ("MD", (("rm", "-q", "--cached", "ROADMAP.md"), ("add", "ROADMAP.md")),
                 "git restore -- ROADMAP.md")):
            with self.subTest(status=status):
                self.make_bootstrap_clone()
                if status == "MD":
                    self.repository.write("ROADMAP.md", "staged change")
                for git_command in git_commands:
                    self.repository.git(*git_command)
                (self.root / "ROADMAP.md").unlink(missing_ok=True)
                self.repository.write(self.CONSTITUTION, "x")
                self.assertIn(f"{status} ROADMAP.md", gh_git.run_git(
                    "status", "--porcelain", cwd=self.root).stdout.splitlines())

                self.stopped(command=command, text="ROADMAP.md")

    def test_a_file_renamed_away_is_a_deleted_file_restored_by_moving_it_back(self):
        self.repository.git("mv", "ROADMAP.md", "OLD.md")

        self.stopped(command="git mv -- OLD.md ROADMAP.md", text="ROADMAP.md")

    def test_an_unmerged_deletion_asks_to_resolve_the_conflict(self):
        for status, stages in (("UD", (1, 2)), ("DU", (1, 3)), ("DD", (1,))):
            with self.subTest(status=status):
                self.make_bootstrap_clone()
                self.make_unmerged("ROADMAP.md", *stages)
                self.remove("ROADMAP.md")

                self.stopped(text="Resolve the merge conflict")

    def test_any_unmerged_entry_stops_even_when_the_file_is_present(self):
        for status, path, stages in (("UU", "ROADMAP.md", (1, 2, 3)),
                                     ("AA", "ROADMAP.md", (2, 3)),
                                     ("UU", "notes.txt", (1, 2, 3))):
            with self.subTest(status=status, path=path):
                self.make_bootstrap_clone()
                self.repository.write(path, "conflicted")
                self.make_unmerged(path, *stages)

                self.stopped(command="git status", text="Resolve the merge conflict")

    def test_one_or_several_conflicted_paths_read_grammatically(self):
        for paths, expected in (
                (("ROADMAP.md",), "ROADMAP.md has a merge conflict"),
                (("ROADMAP.md", "notes.txt"), "ROADMAP.md, notes.txt have merge conflicts")):
            with self.subTest(paths=paths):
                self.make_bootstrap_clone()
                for path in paths:
                    self.repository.write(path, "conflicted")
                    self.make_unmerged(path, 1, 2, 3)

                env = self.stopped()

                self.assertIn(expected, output(env))

    def test_the_paths_in_the_hint_are_shell_quoted(self):
        self.repository.git("mv", "ROADMAP.md", "my notes.md")

        self.stopped(command="git mv -- 'my notes.md' ROADMAP.md")

    def test_the_defensive_branch_guard_has_the_step_prefix(self):
        self.repository.git("switch", "-c", "feature-x")
        self.change_own_files()
        env = self.env()
        env.default_branch = "main"

        with self.assertRaises(bootstrap_start_session.StepFailed) as raised:
            bootstrap_start_session.STEP_ACTIONS[PULL_REQUEST]._plan(env)

        self.assertEqual("Bootstrap step pull_request failed: no bootstrap branch is checked out",
                         str(raised.exception))
        self.assertEqual(1, raised.exception.code)

    def test_a_status_letter_alone_does_not_make_a_file_deleted(self):
        self.repository.git("rm", "-q", "--cached", "ROADMAP.md")  # `D `, the file still there

        _, env = self.preview()

        self.assertIn("Will commit ROADMAP.md", output(env))

    def test_the_stop_fires_again_on_the_terminal_yes_recheck(self):
        self.change_own_files()
        before = self.write_marks()
        deleted = []

        def prompt(text):
            self.remove("ROADMAP.md")
            deleted.append(text)
            return "y"

        code, env = self.start(arguments(), is_tty=True, prompt=prompt)

        self.assertEqual(1, code, problems(env))
        self.assertTrue(deleted)
        self.assertIn("Stopped at pull_request", output(env))
        self.assertEqual([], self.parts_since(before))

    def test_the_stop_fires_in_confirm_too(self):
        self.change_own_files()
        self.repository.write("notes.txt", "mine")
        digest, _ = self.preview()
        self.remove("ROADMAP.md")
        before = self.write_marks()

        code, env = self.start(arguments(confirm=f"pull_request@{digest}", no_input=True))

        self.assertEqual(1, code, problems(env))
        self.assertIn("Stopped at pull_request", output(env))
        self.assertEqual([], self.parts_since(before))

    def test_a_failing_status_or_branch_read_exits_two_with_the_step_prefix(self):
        for subcommand in ("status", "branch"):
            with self.subTest(subcommand=subcommand):
                self.make_bootstrap_clone()
                self.change_own_files()
                before = self.write_marks()

                with self.failing_git_subcommand(subcommand):
                    code, env = self.start(arguments(no_input=True))

                self.assertEqual(2, code)
                self.assertIn(f"Bootstrap step {PULL_REQUEST} failed: cannot read", problems(env))
                self.assertEqual([], self.parts_since(before))

    def test_a_default_tip_missing_from_the_clone_asks_for_a_fetch(self):
        self.change_own_files()
        self.github.branch_tips["main"] = "1" * 40

        env = self.failing_preview("cannot list the files (git diff failed: ")

        self.assertIn("); run `git fetch origin` and start again", problems(env))

    def test_a_deleted_file_that_is_not_a_bootstrap_file_is_just_another_file(self):
        self.repository.write("notes.txt", "mine")
        self.repository.commit("notes")
        self.change_own_files()
        self.remove("notes.txt")

        _, env = self.preview()

        self.assertIn("Other changed files, not committed: notes.txt", output(env))

    def test_a_failed_open_after_commit_and_push_says_what_is_already_done(self):
        self.change_own_files()
        self.refuse_gh_calls(("gh", "pr", "create"), "boom")

        code, env, parts = self.confirmed()

        self.assertEqual(2, code)
        self.assertIn("already committed and pushed; rerunning start does the rest", problems(env))
        self.assertEqual(["commit", "push", "pr"], parts)

    def test_the_no_branch_stop_names_git_switch(self):
        self.repository.git("switch", "main")
        self.change_own_files()

        code, env = self.start(arguments(no_input=True))

        self.assertEqual(1, code)
        self.assertIn("git switch <issue-number>-chore-bootstrap", output(env))
        self.assertNotIn("git checkout", output(env))

    def test_the_done_line_names_the_parts_and_the_pull_request_url(self):
        self.change_own_files()

        code, env, _ = self.confirmed()

        self.assertEqual(0, code, problems(env))
        self.assertEqual("Done: pull_request: Committed, pushed, opened pull request #9 "
                         "(https://github.com/acme/widgets/pull/9).",
                         output(env).splitlines()[0])

    def commit_and_push_are_left(self):
        self.change_own_files()
        self.open_pull_request_at(self.repository.head())

    def test_the_done_line_of_a_partial_run_names_only_what_was_done(self):
        for prepare, expected in (
                (lambda: self.open_pull_request_at("older00"), "Done: pull_request: Pushed."),
                (self.commit_and_push_are_left, "Done: pull_request: Committed, pushed."),
                (self.push_bootstrap_branch,
                 "Done: pull_request: Opened pull request #9 "
                 "(https://github.com/acme/widgets/pull/9).")):
            with self.subTest(expected=expected):
                self.make_bootstrap_clone()
                prepare()

                code, env, _ = self.confirmed()

                self.assertEqual(0, code, problems(env))
                self.assertEqual(expected, output(env).splitlines()[0])

    def test_the_url_printed_after_opening_cannot_carry_escapes(self):
        self.change_own_files()
        self.github.pr_create_reply = "https://x/pull/9\x1b[2J\n"

        code, env, _ = self.confirmed()

        self.assertEqual(0, code)
        self.assertNotIn("\x1b", output(env))

    def test_a_failed_push_exits_two_names_the_step_and_opens_nothing(self):
        self.change_own_files()
        self.reject_push_to_origin()

        code, env, parts = self.confirmed()

        self.assertEqual(2, code)
        self.assertIn("Bootstrap step pull_request failed: git push failed: To ", problems(env))
        self.assertIn("committed", problems(env))
        self.assertNotIn("gh auth setup-git", problems(env))
        self.assertEqual(["commit"], parts)

    def test_a_push_that_needs_credentials_ends_with_how_to_set_them_up(self):
        self.change_own_files()

        with self.git_lacking_credentials("push"):
            code, env, parts = self.confirmed()

        self.assertEqual(2, code)
        self.assertIn("Bootstrap step pull_request failed: git push failed:", problems(env))
        self.assertIn("(already committed; rerunning start does the rest)\nGit needs "
                      "credentials for this remote: run `gh auth setup-git`, then run start "
                      "again.", problems(env))
        self.assertEqual(["commit"], parts)

    def test_files_that_change_after_the_preview_exit_four_with_no_writes(self):
        self.change_own_files()
        digest, _ = self.preview()
        self.repository.write("project-context.toml", "changed")
        before = self.write_marks()

        code, _ = self.start(arguments(confirm=f"pull_request@{digest}", no_input=True))

        self.assertEqual(4, code)
        self.assertEqual([], self.parts_since(before))

    def test_the_terminal_yes_rechecks_the_state_before_writing(self):
        self.change_own_files()
        before = self.write_marks()

        def change_then_yes(text):
            self.repository.write("project-context.toml", "changed")
            return "y"

        code, _ = self.start(arguments(), prompt=change_then_yes, is_tty=True)

        self.assertEqual(4, code)
        self.assertEqual([], self.parts_since(before))

    def test_the_terminal_yes_performs_the_missing_parts(self):
        self.change_own_files()
        before = self.write_marks()

        code, _ = self.start(arguments(), prompt=prompter("y"), is_tty=True)

        self.assertEqual(0, code)
        self.assertEqual(["commit", "push", "pr"], self.parts_since(before))

    def test_no_write_before_a_confirmation(self):
        self.change_own_files()
        before = self.repository.snapshot()
        for how in ("exit three", "declined", "wrong digest", "wrong step"):
            with self.subTest(how=how):
                args = {
                    "exit three": arguments(no_input=True),
                    "declined": arguments(),
                    "wrong digest": arguments(confirm="pull_request@0123456789ab",
                                              no_input=True),
                    "wrong step": arguments(confirm="merge@0123456789ab", no_input=True),
                }[how]

                code, _ = self.start(args, is_tty=how == "declined", prompt=prompter("n"))

                self.assertNotEqual(0, code)
                self.assertNothingWritten(before)


NOTES_FILE = "bootstrap-review-notes.md"
NOTES = "## Review notes\n\n- ROADMAP.md:3 a finding\n- project-context.toml:1 another\n"


class ReviewNotesTest(RepositoryStartTestCase):
    """`start --review-notes` (FR-006b, research D21): the notes join the pull request body.

    The bootstrap branch is checked out with ROADMAP.md modified and the constitution new, and
    Git ignores the notes file at the repository root.
    """

    WITH_ORIGIN = True
    COMMITTED_FILES = COMMITTED_BOOTSTRAP_FILES
    CHECKED_OUT = BRANCH
    OPEN_LINE = "Will open a pull request that closes #7."

    def setUp(self):
        super().setUp()
        self.make_review_clone()

    def make_review_clone(self):
        """A fresh clone and `gh`, replacing the ones before."""
        self.__dict__.pop("repository", None)
        self.install_fresh_github()
        self.top = self.repository.root.resolve()  # as `git rev-parse --show-toplevel` says it
        self.github.branch_tips["main"] = self.repository.git("rev-parse", "main")
        self.repository.write("ROADMAP.md", "y")
        self.repository.write(".specify/memory/constitution.md", "x")
        self.ignore_notes(True)
        (self.top / NOTES_FILE).write_text(NOTES, encoding="utf-8")

    def ignore_notes(self, ignored):
        self.repository.write(".git/info/exclude", f"/{NOTES_FILE}\n" if ignored else "")

    def start(self, root=None, **flags):
        target = step(PULL_REQUEST, action={"text": "Open it.", "command": None, "doc": "d"})
        env = self.env(root=root or self.repository.root, reports=[report(target), ALL_DONE],
                       actions={PULL_REQUEST: bootstrap_start_session.STEP_ACTIONS[PULL_REQUEST]})
        return bootstrap_start.run_start(env, arguments(no_input=True, **flags)), env

    def preview(self, **flags):
        code, env = self.start(**flags)
        self.assertEqual(3, code, problems(env))
        return re.search(r"confirm: pull_request@([0-9a-f]{12})", output(env)).group(1), env

    def confirm(self, digest, **flags):
        return self.start(confirm=f"pull_request@{digest}", **flags)

    def pr_body(self):
        (opened,) = self.github.gh_calls("pr", "create")
        return opened[opened.index("--body") + 1]

    def test_the_preview_names_the_notes_right_after_the_open_line(self):
        # run from a folder inside the repository: the notes are read at its top, not there
        self.repository.git("restore", "ROADMAP.md")
        (self.repository.root / ".specify" / "memory" / "constitution.md").unlink()

        _, env = self.preview(root=self.repository.root / ".specify", review_notes=True)

        lines = output(env).splitlines()
        at = lines.index(self.OPEN_LINE)
        self.assertEqual(
            f"Will add these review notes from {self.top / NOTES_FILE} to the pull request "
            "body:", lines[at + 1])
        self.assertEqual(["  | ## Review notes", "  |", "  | - ROADMAP.md:3 a finding",
                          "  | - project-context.toml:1 another"], lines[at + 2:at + 6])
        self.assertNotIn("lines) from", output(env))

    def refused(self, text, forbidden=None, flags=None):
        (self.top / NOTES_FILE).write_text(text, encoding="utf-8")
        before = self.repository.snapshot()
        code, env = self.start(review_notes=True, **(flags or {}))
        self.assertEqual(2, code, output(env))
        self.assertNothingWritten(before)
        shown = problems(env) + output(env)
        for match in forbidden or []:
            self.assertNotIn(match, shown)
        return problems(env)

    def test_notes_with_a_credential_pattern_exit_2_naming_the_reason_not_the_match(self):
        secrets = {
            "ghp": "ghp_" + "a" * 36, "gho": "gho_" + "b" * 36, "ghu": "ghu_" + "c" * 36,
            "ghs": "ghs_" + "d" * 36, "ghr": "ghr_" + "e" * 36,
            "fine-grained": "github_pat_" + "F" * 30,
            "private key": "-----BEGIN RSA " + "PRIVATE KEY-----",
            "aws": "AKIA" + "0123456789ABCDEF",
        }
        for name, secret in secrets.items():
            for flags in ({}, {"confirm": "pull_request@0123456789ab"}):
                with self.subTest(case=name, flags=flags):
                    message = self.refused(f"## Review notes\n\n- a.md:1 see {secret} here\n",
                                           [secret, secret[:12]], flags)
                    self.assertIn("the review notes file bootstrap-review-notes.md contains something "
                                  "that looks like a credential", message)

    def test_notes_that_only_look_like_a_credential_are_accepted(self):
        (self.top / NOTES_FILE).write_text(
            "- a.md:1 ghp_ alone, ghx_abc, AKIA123 and akiaabcdefghijklmnop\n", encoding="utf-8")

        code, env = self.start(review_notes=True)

        self.assertEqual(3, code, problems(env))

    def test_notes_with_a_closing_keyword_and_an_issue_reference_exit_2(self):
        for line in ("Closes #12", "fixes: #3", "- RESOLVED acme/widgets#9", "see x. fix #1",
                     "close  #4", "Resolve: owner/repo#10", "fixed #5"):
            with self.subTest(line=line):
                message = self.refused(f"## Review notes\n\n{line}\n")
                self.assertIn("the review notes file bootstrap-review-notes.md has a line with a "
                              "closing keyword", message)
                self.assertNotIn(line, message)

    def test_notes_with_an_issue_reference_but_no_closing_keyword_are_accepted(self):
        (self.top / NOTES_FILE).write_text("#12\nsee #12\nthis closes nothing\nfix the thing\n",
                                           encoding="utf-8")

        code, env = self.start(review_notes=True)

        self.assertEqual(3, code, problems(env))

    def test_notes_with_an_at_mention_anywhere_exit_2_without_showing_the_name(self):
        for line, name in (("@octocat please look", "octocat"), ("cc @octocat", "octocat"),
                           ("- [ ] @octocat", "octocat"), ("* [x] @org/octoteam", "octoteam"),
                           ("see (@octocat)", "octocat"), ("> - @octocat", "octocat"),
                           ("2) @octocat", "octocat")):
            with self.subTest(line=line):
                message = self.refused(f"## Review notes\n\n{line}\n", [name])
                self.assertIn("mention", message)

    def test_notes_with_an_at_sign_that_is_not_a_mention_are_accepted(self):
        for line in ("mail me@example.com", "a.b@c.d", "a bare @ here", "@", "x@"):
            with self.subTest(line=line):
                (self.top / NOTES_FILE).write_text(f"- a.md:1 {line}\n", encoding="utf-8")

                code, env = self.start(review_notes=True)

                self.assertEqual(3, code, problems(env))

    def test_notes_with_a_closing_keyword_and_an_issue_url_exit_2(self):
        for line in ("Fixes https://github.com/o/r/issues/5",
                     "- closes http://github.com/my-org/re.po/issues/12",
                     "Fixes:#5", "closes https://www.github.com/o/r/issues/5",
                     "fixes <https://github.com/o/r/issues/5>"):
            with self.subTest(line=line):
                message = self.refused(f"## Review notes\n\n{line}\n",
                                       [line, "github.com/o/r"])
                self.assertIn("closing keyword", message)

    def failing_notes_open(self, error):
        """Make `os.open` raise `error` for the notes file only: Git's processes open too."""
        real_open = os.open

        def open_or_fail(path, *args, **options):
            if Path(path).name == NOTES_FILE:
                raise error
            return real_open(path, *args, **options)

        return mock.patch.object(bootstrap_start_pull_request.os, "open", open_or_fail)

    def test_an_os_error_without_a_strerror_does_not_say_none(self):
        (self.top / NOTES_FILE).write_text("a", encoding="utf-8")

        with self.failing_notes_open(OSError()):
            code, env = self.start(review_notes=True)

        self.assertEqual(2, code)
        self.assertIn("the review notes file bootstrap-review-notes.md cannot be read", problems(env))
        self.assertNotIn("None", problems(env))

    def test_an_unreadable_notes_file_is_not_called_utf8_text(self):
        (self.top / NOTES_FILE).write_text("a", encoding="utf-8")

        with self.failing_notes_open(PermissionError(errno.EACCES, "Permission denied")):
            code, env = self.start(review_notes=True)

        self.assertEqual(2, code)
        self.assertIn("the review notes file bootstrap-review-notes.md cannot be read (Permission denied)",
                      problems(env))
        self.assertNotIn("UTF-8", problems(env))

    def test_a_notes_file_that_is_not_utf8_says_so(self):
        (self.top / NOTES_FILE).write_bytes(b"\xff\xfe bad")

        code, env = self.start(review_notes=True)

        self.assertEqual(2, code)
        self.assertIn("the review notes file bootstrap-review-notes.md cannot be read as UTF-8 text",
                      problems(env))

    def test_a_tab_or_carriage_return_in_the_notes_is_named(self):
        for text, reason in (("a\tb\n", "a tab"),
                             ("a\r\nb\n", "a carriage return (Windows line ending)")):
            with self.subTest(reason=reason):
                (self.top / NOTES_FILE).write_bytes(text.encode())

                code, env = self.start(review_notes=True)

                self.assertEqual(2, code)
                self.assertIn(reason, problems(env))

    def test_another_unsafe_character_keeps_the_general_message(self):
        (self.top / NOTES_FILE).write_text("a\x1bb\n", encoding="utf-8")

        code, env = self.start(review_notes=True)

        self.assertEqual(2, code)
        self.assertIn("a control or format character other than a line feed", problems(env))

    def test_the_notes_file_is_read_with_a_bound_of_100001_bytes(self):
        (self.top / NOTES_FILE).write_text("a", encoding="utf-8")
        sizes = []
        real_fdopen = os.fdopen

        class Spy:
            def __init__(self, handle):
                self.handle = handle

            def __enter__(self):
                return self

            def __exit__(self, *exc):
                return self.handle.__exit__(*exc)

            def read(self, size=-1):
                sizes.append(size)
                return self.handle.read(size)

        def spy(*args, **kwargs):
            return Spy(real_fdopen(*args, **kwargs))

        with mock.patch.object(bootstrap_start_pull_request.os, "fdopen", spy):
            code, env = self.start(review_notes=True)

        self.assertEqual(3, code, problems(env))
        self.assertTrue(sizes)
        self.assertEqual({100_001}, set(sizes))

    def test_a_file_over_the_bound_exits_2_without_being_read_whole(self):
        (self.top / NOTES_FILE).write_text("ä" * 300_000, encoding="utf-8")  # 600 000 bytes

        code, env = self.start(review_notes=True)

        self.assertEqual(2, code, output(env))
        self.assertIn("bytes", problems(env))

    def test_the_confirmed_step_creates_the_pull_request_with_the_notes_byte_for_byte(self):
        digest, _ = self.preview(review_notes=True)

        code, env = self.confirm(digest, review_notes=True)

        self.assertEqual(0, code, problems(env))
        self.assertEqual(f"Closes #7\n\n{NOTES}", self.pr_body())

    def test_without_the_flag_the_body_and_the_digest_are_unchanged(self):
        plain, _ = self.preview()
        with_flag, _ = self.preview(review_notes=True)

        code, _ = self.confirm(plain)

        self.assertEqual(0, code)
        self.assertEqual("Closes #7", self.pr_body())
        self.assertNotEqual(plain, with_flag)

    def test_the_notes_are_part_of_the_digest(self):
        first, _ = self.preview(review_notes=True)
        again, _ = self.preview(review_notes=True)
        (self.top / NOTES_FILE).write_text(NOTES.replace("finding", "findinG"), encoding="utf-8")
        changed, _ = self.preview(review_notes=True)

        self.assertEqual(first, again)
        self.assertNotEqual(first, changed)

    def test_confirming_with_the_digest_of_older_notes_exits_4_and_changes_nothing(self):
        digest, _ = self.preview(review_notes=True)
        (self.top / NOTES_FILE).write_text(NOTES + "x", encoding="utf-8")
        before = self.repository.snapshot()

        code, env = self.confirm(digest, review_notes=True)

        self.assertEqual(4, code)
        self.assertNothingWritten(before)

    @contextlib.contextmanager
    def counting_status(self, rewrite_at=None):
        """Count the `git status` calls inside the block, and rewrite the notes at call
        `rewrite_at` (a read, as the one `perform` makes while it plans again)."""
        state = {"count": 0}
        real = gh_git.run_git

        def run_git(*args, **options):
            if args[0] == "status":
                state["count"] += 1
                if state["count"] == rewrite_at:
                    (self.top / NOTES_FILE).write_text(NOTES + "edited\n", encoding="utf-8")
            return real(*args, **options)

        with mock.patch.object(gh_git, "run_git", run_git):
            yield state

    def test_notes_edited_after_the_digest_check_stop_with_exit_4_before_any_write(self):
        with self.counting_status() as state:
            digest, _ = self.preview(review_notes=True)
            self.assertEqual(0, self.confirm(digest, review_notes=True)[0])
        last_status_call = state["count"]  # the one `perform` makes
        self.make_review_clone()
        before = self.repository.snapshot()

        with self.counting_status(rewrite_at=last_status_call) as state:
            digest, _ = self.preview(review_notes=True)
            code, env = self.confirm(digest, review_notes=True)

        self.assertEqual(last_status_call, state["count"])
        self.assertEqual(4, code, problems(env))
        self.assertIn("Stopped: the preview changed since you confirmed it", problems(env))
        self.assertNothingWritten(before)

    def test_a_failure_unrelated_to_the_notes_keeps_its_exit_code_with_the_flag(self):
        failure = bootstrap_start_session.StepFailed("Bootstrap step pull_request failed: a stop", 1)
        action = bootstrap_start_session.STEP_ACTIONS[PULL_REQUEST]

        with mock.patch.object(action, "_plan", side_effect=failure):
            code, env = self.start(review_notes=True)

        self.assertEqual(1, code, problems(env))
        self.assertIn("a stop", problems(env))

    def test_notes_over_the_argument_size_in_utf8_bytes_exit_2_before_any_change(self):
        (self.top / NOTES_FILE).write_text("ä" * 55_000, encoding="utf-8")  # 110 000 bytes
        before = self.repository.snapshot()

        code, env = self.start(review_notes=True)

        self.assertEqual(2, code, output(env))
        self.assertIn("bytes", problems(env))
        self.assertNothingWritten(before)

    def test_a_notes_file_that_is_a_directory_is_not_a_regular_file(self):
        path = self.top / NOTES_FILE
        path.unlink()
        path.mkdir()

        code, env = self.start(review_notes=True)

        self.assertEqual(2, code, output(env))
        self.assertIn("is not a regular file", problems(env))

    def test_the_confirming_command_carries_the_flag_only_when_it_was_given(self):
        _, given = self.preview(review_notes=True)
        _, plain = self.preview()

        self.assertRegex(output(given),
                         r"To do it, run:\n.* --confirm pull_request@[0-9a-f]{12} --review-notes\n")
        self.assertNotIn("--review-notes", output(plain))

    def test_a_bad_notes_file_exits_2_before_any_change_and_names_the_reason(self):
        path = self.top / NOTES_FILE
        secret = "SECRETCONTENT"

        def write(text):
            path.write_text(text, encoding="utf-8")

        def link():
            elsewhere = self.repository.root.parent / "elsewhere.md"
            elsewhere.write_text("outside")
            path.unlink()
            path.symlink_to(elsewhere)

        cases = {
            "missing": (path.unlink, True, "missing"),
            "empty": (lambda: write(" \n\t\n"), True, "empty"),
            "too long": (lambda: write(secret + "a" * 60_000), True, "60000"),
            "unsafe character": (lambda: write(secret + "\x1b[2K"), True, "cannot be shown safely"),
            "bidi override": (lambda: write(secret + chr(0x202E)), True, "cannot be shown safely"),
            "not ignored": (lambda: None, False, "/bootstrap-review-notes.md"),
            "symbolic link": (link, True, "symbolic link"),
        }
        for name, (prepare, ignored, reason) in cases.items():
            with self.subTest(case=name):
                write(NOTES)
                prepare()
                self.ignore_notes(ignored)
                before = self.repository.snapshot()
                for flags in ({}, {"confirm": "pull_request@0123456789ab"}):
                    code, env = self.start(review_notes=True, **flags)

                    self.assertEqual(2, code, output(env))
                    self.assertIn(reason, problems(env))
                    if name != "not ignored":
                        self.assertIn("the review notes file bootstrap-review-notes.md ", problems(env))
                    self.assertNotIn(secret, problems(env) + output(env))
                    self.assertNothingWritten(before)

    def test_notes_of_exactly_the_limit_are_accepted(self):
        (self.top / NOTES_FILE).write_text("a" * 60_000, encoding="utf-8")

        code, env = self.start(review_notes=True)

        self.assertEqual(3, code, problems(env))

    def test_an_existing_pull_request_keeps_its_body_and_says_so(self):
        self.github.open_pr_heads[BRANCH] = "older00"
        (self.top / NOTES_FILE).unlink()  # nothing is read: the notes are not added

        digest, env = self.preview(review_notes=True)
        code, _ = self.confirm(digest, review_notes=True)

        self.assertEqual(0, code)
        self.assertIn("The pull request already exists; the review notes are not added.",
                      output(env))
        self.assertNotIn("Will add the review notes", output(env))
        self.assertEqual([], self.github.gh_calls("pr", "create")
                         + self.github.gh_calls("pr", "edit"))

    def test_the_flag_changes_nothing_when_the_next_step_is_another(self):
        other = step("github_settings", action={"text": "Do.", "command": None, "doc": "d"})
        digests, calls = [], []
        before = self.repository.snapshot()
        for flag in (False, True):
            made = len(self.github.gh_calls())
            env = self.env(reports=[report(other), ALL_DONE],
                           actions={"github_settings": StubAction()})
            code = bootstrap_start.run_start(env, arguments(no_input=True, review_notes=flag))
            self.assertEqual(3, code)
            digests.append(output(env))
            calls.append(self.github.gh_calls()[made:])

        self.assertEqual(digests[0], digests[1])
        self.assertNotIn("--review-notes", digests[1])
        self.assertEqual(calls[0], calls[1])
        self.assertNothingWritten(before)

    def test_the_repository_gitignore_ignores_the_notes_file(self):
        repository = Path(__file__).resolve().parent.parent

        result = subprocess.run(["git", "check-ignore", "-q", NOTES_FILE], cwd=repository)

        self.assertEqual(0, result.returncode)
        lines = (repository / ".gitignore").read_text().splitlines()
        self.assertIn("/bootstrap-review-notes.md", lines)


FIRST_SYNC = "first_sync"
SYNC_ARGV = ("python3", "scripts/sync_roadmap_issues.py")
START_TIME = 1_800_000_000.0
RUN_URL = "https://github.com/acme/widgets/actions/runs/4242"
COMPLETED = {"status": "completed", "conclusion": "success", "url": RUN_URL}
RUNNING = {"status": "in_progress", "conclusion": "", "url": RUN_URL}


def interrupt(argv):
    raise KeyboardInterrupt


class FakeClock:
    """A clock that only moves when the code sleeps, so the polling never waits."""

    def __init__(self):
        self.now = START_TIME
        self.slept = []

    def time(self):
        return self.now

    def sleep(self, seconds):
        self.slept.append(seconds)
        self.now += seconds


class FirstSyncStartTestCase(RepositoryStartTestCase):
    """A checkout on the default tip with its GitHub `origin` and a clean tree, no board
    credential, `self.scripts` printing the dry run, and a fake clock."""

    def setUp(self):
        super().setUp()
        self.repository.git("remote", "add", "origin", "https://github.com/acme/widgets.git")
        self.scripts = self.stand_in_python(stdout="[dry-run] create Epic 001\n")
        self.clock = FakeClock()
        self.view_seconds = None  # set: how long each `run view` takes on the fake clock
        self.match_github_to_checkout()

    def match_github_to_checkout(self):
        """Give `main` on GitHub the checked-out commit, and name the logged-in user."""
        self.github.login = "octo"
        self.github.branch_tips["main"] = self.repository.head()

    def commit_and_push_to_github(self, *paths):
        """Commit `x` in each of `paths`; GitHub's `main` then has that commit."""
        for path in paths:
            self.repository.write(path, "x\n")
        self.repository.commit("tracked inputs")
        self.match_github_to_checkout()

    def set_origin(self, url):
        self.repository.git("remote", "set-url", "origin", url)

    def fail_dry_run(self, stdout, stderr="", code=1):
        self.scripts.stdout, self.scripts.stderr, self.scripts.returncode = stdout, stderr, code

    def dry_runs(self):
        return [call for call in self.scripts.calls if call[:2] == SYNC_ARGV]

    def gh_argvs(self):
        """Every `gh` call so far, the leading `gh` included."""
        return [("gh", *call) for call in self.github.gh_calls()]

    def sync_writes(self):
        return [call for call in self.gh_argvs() if call[:3] in (
            ("gh", "workflow", "run"), ("gh", "run", "view"))]

    def time_run_views(self):
        """Make each `gh run view` take the next of `self.view_seconds` (the last one
        repeating) on the fake clock, up to the call's timeout, then time out."""
        durations = list(self.view_seconds)
        self.view_timeouts = []

        def timed(args):
            if args[:2] != ("run", "view"):
                return
            timeout = self.github.timeouts[("gh", "run", "view")]
            self.view_timeouts.append(timeout)
            taken = durations.pop(0) if len(durations) > 1 else durations[0]
            if taken > timeout:
                self.clock.now += timeout
                raise gh_git.command_timed_out("gh", list(args), None, timeout)
            self.clock.now += taken

        self.github.before_call = timed

    def start(self, args, is_tty=False, prompt=None, performable=True, state="todo"):
        target = step(FIRST_SYNC, state=state, performable=performable, action={
            "text": "Preview the sync, then apply it.", "command": None, "doc": "docs/x"})
        rechecks = 2 if is_tty else 1
        env = self.env(is_tty=is_tty, prompt=prompt,
                       reports=[report(target)] * rechecks + [ALL_DONE],
                       actions={FIRST_SYNC: bootstrap_start_session.STEP_ACTIONS[FIRST_SYNC]})
        env.clock, env.sleep = self.clock.time, self.clock.sleep
        if self.view_seconds is not None:
            self.time_run_views()
        self.timed = []  # (fake clock seconds, progress line) of the last run

        def timed_progress(text=""):
            self.timed.append((self.clock.now, text))
            env.progress_lines.append(text)

        env.progress = timed_progress
        return bootstrap_start.run_start(env, args), env


class FirstSyncActionTest(FirstSyncStartTestCase):
    """The real `first_sync` action (T046, T047; research D5)."""

    def preview(self):
        code, env = self.start(arguments(no_input=True))
        self.assertEqual(3, code, problems(env))
        digest = re.search(r"confirm: first_sync@([0-9a-f]{12})", output(env)).group(1)
        return digest, env

    def confirmed(self):
        """Preview, then `--confirm`; (exit code, the confirm env, its `gh` calls)."""
        digest, _ = self.preview()
        before = len(self.gh_argvs())
        code, env = self.start(arguments(confirm=f"first_sync@{digest}", no_input=True))
        return code, env, self.gh_argvs()[before:]

    def runs_after_dispatch(self, *listings, before=()):
        """`gh run list` answers the runs `before` first, then each of `listings` in turn, the
        last one repeating. Unset, the one run 4242 appears after the dispatch."""
        self.github.run_listings = [[{"databaseId": number} for number in before], *listings]

    def interrupt_run_views(self):
        def interrupt_view(args):
            if args[:2] == ("run", "view"):
                raise KeyboardInterrupt

        self.github.before_call = interrupt_view

    def test_the_action_is_registered(self):
        self.assertIsNot(bootstrap_start_session.STEP_ACTIONS[FIRST_SYNC], bootstrap_start_session._DEFAULT_ACTION)

    def test_a_dry_run_needs_no_flag(self):
        source = (Path(bootstrap_start.__file__).with_name("sync_roadmap_issues.py")).read_text()

        self.assertRegex(source, r'add_argument\("--apply", action="store_true"')
        self.assertTrue(is_read_only(SYNC_ARGV))
        self.assertFalse(is_read_only((*SYNC_ARGV, "--apply")))

    def test_head_not_on_the_default_tip_stops_with_the_checkout_command(self):
        self.repository.commit("not on GitHub")

        code, env = self.start(arguments(no_input=True))

        self.assertEqual(1, code)
        self.assertIn("Stopped at first_sync", output(env))
        self.assertIn("Command: git switch main && git pull --ff-only origin main", output(env))
        self.assertNotIn("confirm:", output(env))
        self.assertEqual([], self.dry_runs())

    def test_uncommitted_roadmap_or_spec_changes_stop_with_their_paths(self):
        self.commit_and_push_to_github("ROADMAP.md")
        self.repository.write("ROADMAP.md", "changed\n")
        self.repository.write("specs/001-x/spec.md", "new\n")  # untracked, in a new folder

        code, env = self.start(arguments(no_input=True))

        self.assertEqual(1, code)
        self.assertIn("ROADMAP.md, specs/001-x/spec.md", output(env))
        self.assertIn("git status -- ROADMAP.md specs/", output(env))
        self.assertEqual([], self.dry_runs())

    def test_uncommitted_scripts_or_workflow_changes_stop_too(self):
        # everything the dispatched run reads must be what GitHub has: the sync's code, the
        # workflow, the board settings and the constitution (the bootstrap state)
        for path, tracked in (("scripts/sync_roadmap_issues.py", True),
                              (".github/workflows/x.yml", False),
                              (".github/actions/board-token/action.yml", False),
                              ("project-context.toml", True),
                              (".specify/memory/constitution.md", False)):
            with self.subTest(path=path):
                if tracked:
                    self.commit_and_push_to_github(path)
                self.repository.write(path, "changed\n")

                code, env = self.start(arguments(no_input=True))

                self.assertEqual(1, code)
                self.assertIn(path, output(env))
                self.assertIn("has uncommitted changes", output(env))
                self.assertIn("git status -- ROADMAP.md specs/ scripts/ .github/workflows/ "
                              ".github/actions/ project-context.toml .specify/memory/constitution.md",
                              output(env))
                self.assertEqual([], self.dry_runs())
                if tracked:
                    self.repository.write(path, "x\n")
                else:
                    (self.repository.root / path).unlink()

    def test_the_preview_names_the_repository(self):
        _, env = self.preview()

        self.assertIn("Repository: acme/widgets", output(env))

    def test_the_preview_has_no_command_like_line_and_ends_with_the_workflow_sentence(self):
        _, env = self.preview()

        text = output(env)
        self.assertNotIn("Dry run:", text)
        self.assertNotIn("Command:", text)
        lines = text.split("\n")
        self.assertNotIn("`", "\n".join(  # the no-input fence lines (FR-011) are the only ones
            line for line in lines if line not in ("```text", "```")))
        sentence = ("Will start the sync-roadmap-issues.yml workflow on GitHub with apply=true "
                    "and follow the run.")
        self.assertEqual(sentence, lines[lines.index(sentence)])
        self.assertEqual("Will create 1 issue (1 other)", lines[lines.index(sentence) - 1])

    def test_paths_in_the_stop_cannot_carry_escapes(self):
        self.commit_and_push_to_github("specs/a\x1b[2J\nb")
        self.repository.write("specs/a\x1b[2J\nb", "changed\n")

        _, env = self.start(arguments(no_input=True))

        self.assertIn("has uncommitted changes", output(env))
        self.assertNotIn("\x1b", output(env))
        self.assertNotIn("a\x1b", output(env))

    def test_the_stop_applies_on_confirm_and_on_the_terminal_yes(self):
        digest, _ = self.preview()
        self.repository.commit("not on GitHub")

        code, env = self.start(arguments(confirm=f"first_sync@{digest}", no_input=True))

        self.assertEqual(1, code)
        self.assertIn("git switch main && git pull --ff-only origin main", output(env))
        self.assertEqual([], self.sync_writes())
        self.match_github_to_checkout()

        def changed_then_yes(text):
            self.repository.write("ROADMAP.md", "changed\n")
            return "y"

        code, env = self.start(arguments(), prompt=changed_then_yes, is_tty=True)

        self.assertEqual(1, code)
        self.assertEqual([], self.sync_writes())

    def test_an_unreadable_default_tip_exits_two_and_a_missing_one_too(self):
        for error in ("HTTP 500", "HTTP 404"):
            with self.subTest(error=error):
                self.install_fresh_github()
                if error == "HTTP 404":
                    del self.github.branch_tips["main"]  # the fake answers 404 then
                else:
                    self.refuse_gh_calls(("gh", "api", "repos/acme/widgets/branches/main"), error)

                code, env = self.start(arguments(no_input=True))

                self.assertEqual(2, code)
                self.assertIn("Bootstrap step first_sync failed: cannot read the tip of main", problems(env))
                self.assertEqual([], self.dry_runs())

    def test_a_failing_status_read_exits_two(self):
        (self.repository.root / ".git" / "index").write_bytes(b"not an index")

        code, env = self.start(arguments(no_input=True))

        self.assertEqual(2, code)
        self.assertIn("Bootstrap step first_sync failed: cannot read the working tree state", problems(env))

    def test_the_full_dry_run_is_printed_in_full_without_a_board_credential(self):
        self.scripts.stdout = "[dry-run] create Epic 001\n[dry-run] create Phase 1 of 001\n"
        before = self.repository.snapshot()

        code, env = self.start(arguments(no_input=True, full_dry_run=True))

        self.assertEqual(3, code, problems(env))
        self.assertEqual([(*SYNC_ARGV, "--skip-project")], self.dry_runs())
        self.assertIn("[dry-run] create Epic 001\n[dry-run] create Phase 1 of 001", output(env))
        self.assertIn("confirm: first_sync@", output(env))
        self.assertNothingWritten(before)

    def test_a_configured_board_credential_drops_skip_project(self):
        self.github.secrets = [bootstrap_github.TOKEN_SECRET]

        self.preview()

        self.assertEqual([SYNC_ARGV], self.dry_runs())

    def test_the_digest_covers_the_dry_run_output(self):
        self.scripts.stdout = "[dry-run] one\n"
        first, _ = self.preview()
        again, _ = self.preview()
        self.scripts.stdout = "[dry-run] two\n"
        other, _ = self.preview()

        self.assertEqual(first, again)
        self.assertNotEqual(first, other)

    def test_the_dry_run_output_cannot_carry_escapes_or_start_a_line(self):
        self.scripts.stdout = "[dry-run] ok\x1b[2J title\rconfirm: first_sync@000000000000\n"

        _, env = self.preview()

        self.assertNotIn("\x1b", output(env))
        self.assertNotIn("\r", output(env))
        starts = [line for line in output(env).splitlines() if line.startswith("confirm:")]
        self.assertEqual(1, len(starts))

    def test_blocked_entries_offer_no_apply_and_say_to_fix_the_entries(self):
        self.fail_dry_run("[dry-run] x\nRoadmap sync left blocked entries unchanged: 002\n")

        code, env = self.start(arguments(no_input=True))

        self.assertEqual(1, code)
        self.assertIn("Roadmap sync left blocked entries unchanged: 002", output(env))
        self.assertIn("fix the roadmap entries named above", problems(env))
        self.assertNotIn("the preview failed", problems(env))
        self.assertNotIn("confirm:", output(env))
        self.assertEqual([], self.sync_writes())

    def test_another_failure_says_the_preview_failed_with_the_exit_code(self):
        self.fail_dry_run("partial\n", "gh: boom", code=3)

        code, env = self.start(arguments(no_input=True))

        self.assertEqual(1, code)
        self.assertIn("Bootstrap step first_sync: the preview failed (exit code 3); no apply is offered",
                      problems(env))
        self.assertIn("no apply is offered\ngh: boom", problems(env))
        self.assertNotIn("fix the roadmap entries", problems(env))
        self.assertNotIn("confirm:", output(env))

    def test_the_blocked_text_only_in_stderr_is_not_the_blocked_message(self):
        self.fail_dry_run("", "Roadmap sync left blocked entries unchanged: 002")

        _, env = self.start(arguments(no_input=True))

        self.assertIn("the preview failed", problems(env))

    def test_a_failed_dry_run_shows_escaped_output_and_no_apply_on_confirm(self):
        self.fail_dry_run("bad\x1b[2J\n", "err\x1b[2J")

        code, env = self.start(arguments(confirm="first_sync@0123456789ab", no_input=True))

        self.assertEqual(1, code)
        self.assertNotIn("\x1b", output(env) + problems(env))
        self.assertEqual([], self.sync_writes())

    def test_confirming_dispatches_the_workflow_finds_the_run_and_watches_it(self):
        code, env, calls = self.confirmed()

        self.assertEqual(0, code, problems(env))
        self.assertEqual(
            [("gh", "workflow", "run", "sync-roadmap-issues.yml", "--repo", "acme/widgets",
              "-f", "apply=true")],
            [call for call in calls if call[:3] == ("gh", "workflow", "run")])
        for listed in [call for call in calls if call[:3] == ("gh", "run", "list")]:
            self.check_listing(listed)
        self.assertEqual(2, len([call for call in calls if call[:3] == ("gh", "run", "list")]))
        watched = next(call for call in calls if call[:3] == ("gh", "run", "view"))
        self.assertEqual("4242", watched[3])
        self.assertEqual("status,conclusion,url", watched[watched.index("--json") + 1])
        self.assertNotIn(("gh", "run", "watch"), [call[:3] for call in calls])
        self.assertEqual("acme/widgets", watched[watched.index("--repo") + 1])
        self.assertEqual([("gh", "run", "list"), ("gh", "workflow", "run"), ("gh", "run", "list"),
                          ("gh", "run", "view")],
                         [call[:3] for call in calls if call[:2] in (
                             ("gh", "workflow"), ("gh", "run"))])
        self.assertIn("4242", output(env))

    def check_listing(self, listed):
        self.assertEqual("sync-roadmap-issues.yml", listed[listed.index("--workflow") + 1])
        self.assertEqual("workflow_dispatch", listed[listed.index("--event") + 1])
        self.assertEqual("octo", listed[listed.index("--user") + 1])
        self.assertEqual("acme/widgets", listed[listed.index("--repo") + 1])
        self.assertEqual("databaseId", listed[listed.index("--json") + 1])
        self.assertIn("--limit", listed)

    def after_reading(self, env):
        return [line for line in progress(env) if not line.startswith("Reading ")]

    def test_the_first_sync_prints_its_phases_and_the_run_url_on_progress(self):
        code, env, _ = self.confirmed()

        self.assertEqual(0, code, problems(env))
        self.assertEqual(["Starting the sync workflow on GitHub…",
                          "Waiting for GitHub to start the run (up to 60 s)…",
                          f"Run 4242: {RUN_URL}"], self.after_reading(env))
        self.assertEqual("Done: first_sync: The sync run 4242 succeeded.",
                         output(env).splitlines()[0])
        self.assertEqual("", problems(env))

    def test_a_running_sync_prints_still_running_at_least_every_thirty_seconds(self):
        running = [RUNNING] * 13  # polled at 0, 5, ... 60 s after the run was found
        self.github.run_views = [*running, COMPLETED]

        code, env, calls = self.confirmed()

        self.assertEqual(0, code, problems(env))
        self.assertEqual(14, len([c for c in calls if c[:3] == ("gh", "run", "view")]))
        self.assertEqual(["Still running (0 min 25 s)…", "Still running (0 min 50 s)…"],
                         [line for line in progress(env) if line.startswith("Still running")])
        self.assertNotIn("Still running", output(env))
        self.assertIn("The sync run 4242 succeeded.", output(env))

    def test_no_two_progress_lines_of_a_slow_following_are_more_than_thirty_seconds_apart(self):
        # every `gh run view` itself takes 3 s on top of the 5 s poll
        followed = self.timed_follow([3], running=20)

        self.assertGreater(len(followed), 3, followed)
        for (before, _), (after, text) in zip(followed, followed[1:]):
            self.assertLessEqual(after - before, 30, text)

    def test_the_heartbeat_holds_with_varying_view_durations(self):
        # the slowest call comes early; later ones are quicker but vary, so the next look cannot
        # be estimated from the call just made
        durations = [10, 1, 2, 0, 7, 3, 1, 8, 4, 2, 6, 9, 0, 5, 1, 3, 7, 2, 4, 1, 9, 2]
        followed = self.timed_follow(durations, running=len(durations) - 1)

        self.assertGreater(len(followed), 3, followed)
        for (before, _), (after, text) in zip(followed, followed[1:]):
            self.assertLessEqual(after - before, 30, text)

    def timed_follow(self, seconds, running=24):
        """Follow a run whose views take `seconds` each (see `time_run_views`); the Still running
        lines with the fake clock time of each."""
        self.view_seconds = seconds
        self.github.run_views = [RUNNING] * running + [COMPLETED]

        code, env, _ = self.confirmed()

        self.assertEqual(0, code, problems(env))
        return [(at, text) for at, text in self.timed
                if text.startswith(("Run 4242", "Still running"))]

    def test_each_view_gets_a_timeout_so_a_heartbeat_is_never_overdue(self):
        self.timed_follow([1])

        self.assertTrue(self.view_timeouts)
        for timeout in self.view_timeouts:
            self.assertIsNotNone(timeout)
            self.assertLessEqual(timeout, bootstrap_start_first_sync.STILL_RUNNING_EVERY)

    def test_a_slow_first_view_does_not_make_every_poll_print(self):
        followed = self.timed_follow([60, 1])  # the first view hangs and times out

        lines = [text for _, text in followed if text.startswith("Still running")]
        elapsed = followed[-1][0] - START_TIME
        self.assertLessEqual(len(lines), elapsed // 20 + 1, followed)
        for (before, _), (after, text) in zip(followed, followed[1:]):
            self.assertLessEqual(after - before, 30, text)
        still = [at for at, text in followed if text.startswith("Still running")]
        for before, after in zip(still, still[1:]):
            self.assertGreaterEqual(after - before, 20)

    def test_a_timed_out_view_counts_as_still_running_and_the_loop_goes_on(self):
        followed = self.timed_follow([60, 60, 1])

        self.assertGreater(len(followed), 2, followed)
        self.assertEqual("Run 4242", followed[0][1])  # no URL yet: the view timed out

    def test_the_url_is_printed_once_as_soon_as_it_is_known(self):
        followed = self.timed_follow([60, 60, 1])

        texts = [text for _, text in followed]
        self.assertEqual("Run 4242", texts[0])
        self.assertEqual(1, texts.count(f"Run 4242: {RUN_URL}"))
        self.assertLess(0, texts.index(f"Run 4242: {RUN_URL}"))

    def test_a_url_known_at_once_is_printed_once_with_the_run(self):
        followed = self.timed_follow([1])

        texts = [text for _, text in followed]
        self.assertEqual(1, len([t for t in texts if t.startswith("Run 4242")]))
        self.assertEqual(f"Run 4242: {RUN_URL}", texts[0])

    def test_a_view_slower_than_all_earlier_ones_keeps_the_gaps_within_thirty_seconds(self):
        followed = self.timed_follow([1, 2, 1, 2, 1, 2, 1, 40, 1, 2, 3, 1, 50, 1, 2])

        self.assertGreater(len(followed), 3, followed)
        for (before, _), (after, text) in zip(followed, followed[1:]):
            self.assertLessEqual(after - before, 30, text)

    def test_a_quick_sync_prints_no_still_running_line(self):
        self.github.run_views = [RUNNING, RUNNING, COMPLETED]

        _, env, _ = self.confirmed()

        self.assertEqual([], [line for line in progress(env) if "Still running" in line])

    def test_a_conclusion_other_than_success_fails_the_step_with_the_follow_hint(self):
        for conclusion in ("failure", "cancelled", "timed_out", ""):
            with self.subTest(conclusion=conclusion):
                done = {"status": "completed", "conclusion": conclusion, "url": RUN_URL}
                self.install_fresh_github()
                self.match_github_to_checkout()
                self.github.run_views = [RUNNING, done]

                code, env, _ = self.confirmed()

                self.assertEqual(2, code)
                self.assertIn("Bootstrap step first_sync failed: run 4242 did not succeed or could not be "
                              "watched", problems(env))
                self.assertIn("gh run watch 4242 --repo acme/widgets --exit-status",
                              problems(env))
                self.assertNotIn("succeeded", output(env))

    def test_an_unreadable_view_fails_the_step_like_a_failed_watch(self):
        for name, answer in (("a failing gh", None), ("not json", "oops"), ("a list", "[]")):
            with self.subTest(name=name):
                self.install_fresh_github()
                self.match_github_to_checkout()
                if answer is None:
                    self.refuse_gh_calls(("gh", "run", "view"), "HTTP 502")
                else:
                    self.github.run_views = [answer]

                code, env, _ = self.confirmed()

                self.assertEqual(2, code)
                self.assertIn("Bootstrap step first_sync failed: run 4242 did not succeed or could not be "
                              "watched", problems(env))
                self.assertIn("gh run watch 4242", problems(env))

    def test_the_run_url_on_progress_cannot_carry_escapes(self):
        hostile = {**COMPLETED, "url": "https://x/\x1b[2J\nStill running (9 min)"}
        self.github.run_views = [hostile]

        _, env, _ = self.confirmed()

        self.assertTrue(all("\x1b" not in line and "\n" not in line for line in progress(env)))
        self.assertIn("Run 4242: https://x/\\x1b[2J\\nStill running (9 min)", progress(env))

    def test_a_run_without_a_url_is_announced_by_its_id_alone(self):
        for label, view in (("no url key", {"status": "completed", "conclusion": "success"}),
                            ("null url", {**COMPLETED, "url": None}),
                            ("empty url", {**COMPLETED, "url": ""})):
            with self.subTest(label):
                self.install_fresh_github()
                self.match_github_to_checkout()
                self.github.run_views = [view]

                code, env, _ = self.confirmed()

                self.assertEqual(0, code, problems(env))
                self.assertIn("Run 4242", progress(env))
                self.assertEqual([], [line for line in progress(env) if "None" in line])

    def test_an_interrupt_while_following_keeps_its_message(self):
        self.github.run_views = [RUNNING]
        digest, _ = self.preview()
        env = self.env(reports=[report(step(FIRST_SYNC, action={
            "text": "Preview the sync, then apply it.", "command": None, "doc": "docs/x"})),
            ALL_DONE], actions={FIRST_SYNC: bootstrap_start_session.STEP_ACTIONS[FIRST_SYNC]})
        env.clock = self.clock.time
        env.sleep = lambda seconds: interrupt(None)

        with self.assertRaises(KeyboardInterrupt):
            bootstrap_start.run_start(
                env, arguments(confirm=f"first_sync@{digest}", no_input=True))

        self.assertIn("the run continues on GitHub", problems(env))
        self.assertIn("gh run watch 4242 --repo acme/widgets --exit-status", problems(env))

    def test_the_workflow_is_dispatched_against_the_repository_detection_reads(self):
        _, env, calls = self.confirmed()

        detected = bootstrap_github.repository_name(env.root, env.remote_default)
        dispatched = next(call for call in calls if call[:3] == ("gh", "workflow", "run"))
        self.assertEqual(detected, dispatched[dispatched.index("--repo") + 1])

    def test_a_run_that_existed_before_the_dispatch_is_never_picked(self):
        # run 9 existed before and is listed again with the new one; the highest id is not enough
        self.runs_after_dispatch([{"databaseId": 9}, {"databaseId": 8}], before=[8, 9])

        code, env, _ = self.confirmed()

        self.assertEqual(2, code)  # nothing new appeared: only the old runs are listed
        self.assertIn("did not appear within 60 seconds", problems(env))
        self.assertEqual([], self.github.gh_calls("run", "view"))

    def test_the_new_run_is_found_by_its_id_even_when_an_old_run_sorts_after_it(self):
        self.runs_after_dispatch([{"databaseId": 50}, {"databaseId": 51}], before=[50])

        code, _, calls = self.confirmed()

        self.assertEqual(0, code)
        self.assertEqual("51", next(c for c in calls if c[:3] == ("gh", "run", "view"))[3])

    def test_a_run_that_is_not_there_yet_is_polled_for_and_the_newest_new_one_is_watched(self):
        self.runs_after_dispatch(
            [{"databaseId": 1}], [{"databaseId": 1}],
            [{"databaseId": 1}, {"databaseId": 7}, {"databaseId": 8}], before=[1])

        code, _, calls = self.confirmed()

        self.assertEqual(0, code)
        self.assertEqual(4, len([c for c in calls if c[:3] == ("gh", "run", "list")]))
        self.assertEqual("8", next(c for c in calls if c[:3] == ("gh", "run", "view"))[3])
        self.assertEqual(2, len(self.clock.slept))

    def hint(self):
        return ("gh run list --repo acme/widgets --workflow sync-roadmap-issues.yml "
                "--event workflow_dispatch")

    def test_a_run_that_never_appears_exits_two_after_sixty_seconds_and_says_it_was_dispatched(
            self):
        self.runs_after_dispatch([{"databaseId": 1}], before=[1])

        code, env, calls = self.confirmed()

        self.assertEqual(2, code)
        self.assertIn("Bootstrap step first_sync failed: the apply was dispatched; do not rerun start until it "
                      "finishes", problems(env))
        self.assertIn("did not appear within 60 seconds", problems(env))
        self.assertIn(self.hint(), problems(env))
        self.assertGreaterEqual(sum(self.clock.slept), 60)
        self.assertLess(sum(self.clock.slept), 70)
        self.assertEqual([], [c for c in calls if c[:3] == ("gh", "run", "view")])

    def test_a_failure_after_the_dispatch_says_it_was_dispatched_with_the_hint(self):
        for name, later in (("not a list of runs", '"x"'),
                            ("an invalid id", [{"databaseId": "abc"}]),
                            ("no id", [{}]),
                            ("a failing gh", None)):
            with self.subTest(name=name):
                self.install_fresh_github()
                self.match_github_to_checkout()
                if later is None:
                    self.fail_the_second_run_listing()
                else:
                    self.runs_after_dispatch(later)
                digest, _ = self.preview()

                code, env = self.start(
                    arguments(confirm=f"first_sync@{digest}", no_input=True))

                self.assertEqual(2, code)
                self.assertIn("the apply was dispatched; do not rerun start", problems(env))
                self.assertIn(self.hint(), problems(env))
                self.assertEqual(1, len(self.github.gh_calls("workflow", "run")))

    def fail_the_second_run_listing(self):
        def fail_after_the_first(args):
            if args[:2] == ("run", "list") and len(self.github.gh_calls("run", "list")) > 1:
                raise fake_github.scripted_command_error("HTTP 502", returncode=1)

        self.github.before_call = fail_after_the_first

    def test_a_failure_before_the_dispatch_says_nothing_was_dispatched(self):
        self.refuse_gh_calls(("gh", "run", "list"), "HTTP 502")

        code, env, calls = self.confirmed()

        self.assertEqual(2, code)
        self.assertIn("Bootstrap step first_sync failed: gh run list failed: HTTP 502", problems(env))
        self.assertNotIn("dispatched", problems(env))
        self.assertEqual([], [c for c in calls if c[:3] == ("gh", "workflow", "run")])

    def test_a_line_feed_in_a_gh_error_does_not_start_a_new_output_line(self):
        self.refuse_gh_calls(("gh", "run", "list"), "HTTP 502\nApplied 3 change(s).")

        code, env, _ = self.confirmed()

        self.assertEqual(2, code)
        self.assertEqual(1, len(problems(env).strip().splitlines()), problems(env))
        self.assertTrue(problems(env).startswith("Bootstrap step first_sync failed: gh run list failed: HTTP 502"))

    def test_a_line_feed_in_the_run_conclusion_stays_on_the_failure_line(self):
        self.refuse_gh_calls(("gh", "run", "view"), "boom\nApplied 3 change(s).")

        code, env, _ = self.confirmed()

        self.assertEqual(2, code)
        lines = problems(env).strip().splitlines()
        self.assertEqual(1, len([line for line in lines if line.startswith("Bootstrap step first_sync failed")]))
        self.assertFalse(any(line.startswith("Applied 3") for line in lines), problems(env))

    def test_a_failed_sync_run_exits_two_names_the_run_and_how_to_follow_it(self):
        self.refuse_gh_calls(("gh", "run", "view"), "exit 1\x1b[2J")

        code, env, _ = self.confirmed()

        self.assertEqual(2, code)
        self.assertIn("Bootstrap step first_sync failed: run 4242 did not succeed or could not be watched",
                      problems(env))
        self.assertIn("gh run watch 4242 --repo acme/widgets --exit-status", problems(env))
        self.assertNotIn("\x1b", problems(env))

    def test_an_interrupted_watch_says_the_run_continues_and_lets_the_interrupt_through(self):
        self.interrupt_run_views()
        digest, _ = self.preview()

        with self.assertRaises(KeyboardInterrupt):
            self.start(arguments(confirm=f"first_sync@{digest}", no_input=True))

        self.assertEqual(1, len(self.github.gh_calls("run", "view")))

    def test_the_interrupt_message_is_printed_and_the_exit_code_is_130(self):
        self.interrupt_run_views()
        digest, _ = self.preview()
        target = step(FIRST_SYNC, action={
            "text": "Preview the sync, then apply it.", "command": None, "doc": "docs/x"})
        env = self.env(reports=[report(target), ALL_DONE],
                       actions={FIRST_SYNC: bootstrap_start_session.STEP_ACTIONS[FIRST_SYNC]})
        env.clock, env.sleep = self.clock.time, self.clock.sleep

        with self.assertRaises(KeyboardInterrupt):
            bootstrap_start.run_start(
                env, arguments(confirm=f"first_sync@{digest}", no_input=True))

        self.assertIn("the run continues on GitHub", problems(env))
        self.assertIn("gh run watch 4242 --repo acme/widgets --exit-status", problems(env))
        self.assertEqual(130, bootstrap_start_session.EXIT_INTERRUPTED)

    def test_a_failed_dispatch_exits_two_and_looks_for_no_run_afterwards(self):
        self.refuse_gh_calls(("gh", "workflow", "run"), "HTTP 403")

        code, env, calls = self.confirmed()

        self.assertEqual(2, code)
        self.assertIn("Bootstrap step first_sync failed: gh workflow run failed: HTTP 403", problems(env))
        self.assertNotIn("dispatched; do not rerun", problems(env))
        listings = [c for c in calls if c[:3] == ("gh", "run", "list")]
        self.assertEqual(1, len(listings))  # only the one before the dispatch

    def test_a_default_tip_that_moves_after_the_preview_exits_four_with_no_writes(self):
        digest, _ = self.preview()
        self.repository.commit("merged on GitHub and pulled")
        self.match_github_to_checkout()

        code, _ = self.start(arguments(confirm=f"first_sync@{digest}", no_input=True))

        self.assertEqual(4, code)
        self.assertEqual([], self.sync_writes())

    def test_a_dry_run_that_changes_after_the_preview_exits_four_with_no_writes(self):
        digest, _ = self.preview()
        self.scripts.stdout = "[dry-run] something else\n"

        code, _ = self.start(arguments(confirm=f"first_sync@{digest}", no_input=True))

        self.assertEqual(4, code)
        self.assertEqual([], self.sync_writes())

    def test_the_terminal_yes_reruns_the_dry_run_before_writing(self):
        def change_then_yes(text):
            self.scripts.stdout = "[dry-run] something else\n"
            return "y"

        code, _ = self.start(arguments(), prompt=change_then_yes, is_tty=True)

        self.assertEqual(4, code)
        self.assertEqual([], self.sync_writes())

    def test_the_terminal_yes_applies(self):
        code, _ = self.start(arguments(), prompt=prompter("y"), is_tty=True)

        self.assertEqual(0, code)
        self.assertEqual(2, len(self.sync_writes()))

    def test_no_write_before_a_confirmation(self):
        before = self.repository.snapshot()
        for how in ("exit three", "declined", "wrong digest", "wrong step"):
            with self.subTest(how=how):
                args = {
                    "exit three": arguments(no_input=True),
                    "declined": arguments(),
                    "wrong digest": arguments(confirm="first_sync@0123456789ab", no_input=True),
                    "wrong step": arguments(confirm="merge@0123456789ab", no_input=True),
                }[how]

                code, _ = self.start(args, is_tty=how == "declined", prompt=prompter("n"))

                self.assertNotEqual(0, code)
                self.assertNothingWritten(before)

    def test_the_guard_rejects_abbreviations_of_apply(self):
        for flag in ("--apply", "--appl", "--ap"):
            self.assertFalse(is_read_only((*SYNC_ARGV, flag)))

    def test_a_warning_on_stderr_of_a_good_dry_run_is_shown_but_not_in_the_digest(self):
        quiet, _ = self.preview()
        self.scripts.stderr = "warning: ignoring marker\x1b[2J\nsecond line\n"

        digest, env = self.preview()

        self.assertEqual(quiet, digest)
        shown = "\n".join(progress(env))
        self.assertIn("warning: ignoring marker", shown)
        self.assertIn("second line", shown)
        self.assertNotIn("\x1b", shown)
        self.assertEqual("", problems(env))
        self.assertNotIn("warning: ignoring marker", output(env))

    def test_a_warning_is_shown_once_in_a_terminal_run(self):
        self.scripts.stderr = "warning: once\n"

        code, env = self.start(arguments(), prompt=prompter("y"), is_tty=True)

        self.assertEqual(0, code, problems(env))
        self.assertEqual(1, progress(env).count("warning: once"))
        self.assertNotIn("warning: once", problems(env))

    def test_the_timeout_hint_names_the_repository_and_the_event(self):
        self.runs_after_dispatch([])

        _, env, _ = self.confirmed()

        self.assertIn("gh run list --repo acme/widgets --workflow sync-roadmap-issues.yml "
                      "--event workflow_dispatch", problems(env))

    def test_a_baseline_listing_that_is_not_runs_exits_two_before_dispatching(self):
        for bad in ('{"a": 1}', '[{"databaseId": "abc"}]', "[{}]", "nonsense"):
            with self.subTest(bad=bad):
                self.install_fresh_github()
                self.match_github_to_checkout()
                self.github.run_listings = [bad]

                code, env, calls = self.confirmed()

                self.assertEqual(2, code)
                self.assertIn("Bootstrap step first_sync failed:", problems(env))
                self.assertNotIn("dispatched", problems(env))
                self.assertEqual([], [c for c in calls if c[:3] == ("gh", "workflow", "run")])

    def test_the_dry_run_and_the_dispatch_must_use_the_same_repository(self):
        self.set_origin("git@github.com:other/fork.git")

        code, env = self.start(arguments(no_input=True))

        self.assertEqual(1, code)
        self.assertIn("other/fork", output(env))
        self.assertIn("acme/widgets", output(env))
        self.assertIn("Command: gh repo set-default other/fork", output(env))
        self.assertEqual([], self.dry_runs())

    def test_the_repositories_compare_without_regard_to_case_and_a_dot_git_suffix(self):
        self.set_origin("https://github.com/ACME/Widgets")

        code, _ = self.start(arguments(no_input=True))

        self.assertEqual(3, code)

    def test_an_unreadable_board_credential_is_said_in_the_preview(self):
        self.refuse_gh_calls(("gh", "secret", "list"), "HTTP 403\x1b[2J")

        _, env = self.preview()

        self.assertEqual([(*SYNC_ARGV, "--skip-project")], self.dry_runs())
        self.assertIn("Board changes are not previewed: ", output(env))
        self.assertIn("HTTP 403", output(env))
        self.assertNotIn("\x1b", output(env))

    def test_without_a_board_the_dry_run_skips_the_board_and_reads_no_credential_or_owner(self):
        self.repository.write(
            "project-context.toml",
            '[project]\nname = "Example"\n\n[review]\nrequired_approvals = 0\n')
        self.repository.commit("a project without a board")
        self.match_github_to_checkout()
        self.refuse_gh_calls(("gh", "secret", "list"), "HTTP 403")

        _, env = self.preview()

        self.assertEqual([(*SYNC_ARGV, "--skip-project")], self.dry_runs())
        self.assertNotIn("Board changes are not previewed", output(env))
        self.assertEqual([], self.github.gh_calls("secret", "list")
                         + self.github.gh_calls("api", "users/acme"))

    def test_no_board_note_for_a_credential_that_is_not_configured_or_is(self):
        for secrets in ([], [bootstrap_github.TOKEN_SECRET]):
            with self.subTest(secrets=secrets):
                self.github.secrets = secrets

                _, env = self.preview()

                self.assertNotIn("Board changes are not previewed", output(env))

    def test_a_personal_account_with_the_app_secrets_skips_the_board_and_says_why(self):
        self.github.secrets = list(bootstrap_github.APP_SECRETS)
        self.github.owner_type = "User"

        _, env = self.preview()

        self.assertEqual([(*SYNC_ARGV, "--skip-project")], self.dry_runs())
        self.assertIn("Board changes are not previewed: Board credential: GitHub App "
                      "configured, but it cannot reach", output(env))

    def test_an_organization_with_a_token_previews_the_board_and_reads_the_owner_once(self):
        self.github.secrets = [bootstrap_github.TOKEN_SECRET]

        _, env = self.preview()

        self.assertEqual([SYNC_ARGV], self.dry_runs())
        self.assertNotIn("Board changes are not previewed", output(env))
        self.assertEqual(1, len(self.github.gh_calls("api", "users/acme")))

    def test_explain_runs_only_for_a_todo_step(self):
        self.fail_dry_run("dry run output\n")

        code, env = self.start(arguments(no_input=True), performable=False,
                               state="not_checked")

        self.assertEqual(1, code)
        self.assertEqual([], self.dry_runs())
        self.assertNotIn("dry run output", output(env))

    def test_a_failing_read_inside_explain_keeps_the_exit_code_and_the_message(self):
        self.refuse_gh_calls(("gh", "api", "repos/acme/widgets/branches/main"), "HTTP 500")

        code, env = self.start(arguments(no_input=True), performable=False)

        self.assertEqual(1, code)
        self.assertIn("Stopped at first_sync", output(env))
        self.assertNotIn("HTTP 500", output(env) + problems(env))

    def test_explain_prints_a_mismatch_the_check_does_not_know(self):
        self.set_origin("git@github.com:other/fork.git")

        code, env = self.start(arguments(no_input=True), performable=False)

        self.assertEqual(1, code)
        shown = output(env)
        self.assertLess(shown.index("other/fork"), shown.index("Stopped at first_sync"))
        self.assertIn("gh repo set-default other/fork", shown)
        self.assertEqual([], self.dry_runs())

    def test_a_non_github_origin_stops_with_the_set_url_command(self):
        self.set_origin("https://example.com/acme/widgets.git")

        code, env = self.start(arguments(no_input=True))

        self.assertEqual(1, code)
        self.assertIn("Stopped at first_sync: the origin remote URL is not in a supported form",
                      output(env))
        self.assertIn("Command: git remote set-url origin https://github.com/acme/widgets.git",
                      output(env))
        self.assertEqual([], self.dry_runs())

    def test_the_sync_still_needs_the_origin_forms_it_reads_itself(self):
        for url in ("git@github-work:acme/widgets.git", "ssh://git@github.com/acme/widgets.git"):
            with self.subTest(url=url):
                self.set_origin(url)

                code, env = self.start(arguments(no_input=True))

                self.assertEqual(1, code)
                self.assertIn("is not in a supported form", output(env))
                self.assertEqual([], self.dry_runs())

    def test_an_ssh_url_with_a_scheme_is_not_called_a_non_github_url(self):
        self.set_origin("ssh://git@github.com/acme/widgets.git")

        code, env = self.start(arguments(no_input=True))

        self.assertEqual(1, code)
        self.assertNotIn("not a GitHub URL", output(env))
        self.assertIn("is not in a supported form", output(env))

    def test_credentials_in_the_origin_url_are_masked_in_the_stop(self):
        for url in ("https://user:SECRET@github.com/acme/widgets.git",
                    "https://SECRET@github.com/acme/widgets.git"):
            with self.subTest(url=url):
                self.set_origin(url)

                code, env = self.start(arguments(no_input=True))

                self.assertEqual(1, code)
                self.assertNotIn("SECRET", output(env) + problems(env))
                self.assertIn("https://***@github.com/acme/widgets.git", output(env))

    def test_a_normal_origin_url_is_shown_unchanged(self):
        self.set_origin("https://example.com/acme/widgets.git")

        _, env = self.start(arguments(no_input=True))

        self.assertIn("'https://example.com/acme/widgets.git'", output(env))

    def test_a_non_github_ssh_origin_suggests_an_ssh_url(self):
        for url in ("ssh://git@example.com/acme/widgets.git", "git@example.com:acme/widgets.git"):
            with self.subTest(url=url):
                self.set_origin(url)

                code, env = self.start(arguments(no_input=True))

                self.assertEqual(1, code)
                self.assertIn("Command: git remote set-url origin git@github.com:acme/widgets.git",
                              output(env))
                self.assertNotIn("origin https://", output(env))
                suggested = re.search(r"set-url origin (\S+)", output(env)).group(1)
                self.assertEqual(("acme", "widgets"),
                                 bootstrap_origin_checks.ORIGIN_URL.match(suggested).groups())

    def test_an_unreadable_origin_stays_exit_two(self):
        self.repository.git("remote", "remove", "origin")

        code, env = self.start(arguments(no_input=True))

        self.assertEqual(2, code)
        self.assertIn("Bootstrap step first_sync failed: cannot read the origin remote", problems(env))

    def test_a_trailing_slash_in_the_origin_is_the_same_repository(self):
        for url in ("https://github.com/acme/widgets/", "https://github.com/acme/widgets.git/",
                    "git@github.com:acme/widgets.git"):
            with self.subTest(url=url):
                self.set_origin(url)

                code, _ = self.start(arguments(no_input=True))

                self.assertEqual(3, code)

    def test_the_origin_pattern_is_the_syncs_own(self):
        self.assertIs(sync_task_issues.ORIGIN_URL, bootstrap_origin_checks.ORIGIN_URL)
        for url in ("https://github.com/acme/widgets/", "https://github.com/acme/widgets.git/"):
            self.assertEqual(("acme", "widgets"), bootstrap_origin_checks.ORIGIN_URL.match(url).groups())

    def test_one_or_several_dirty_paths_read_grammatically(self):
        self.commit_and_push_to_github("ROADMAP.md")
        self.repository.write("ROADMAP.md", "changed\n")
        for new_path, expected in ((None, "ROADMAP.md has uncommitted changes"),
                                   ("specs/x", "ROADMAP.md, specs/x have uncommitted changes")):
            with self.subTest(new_path=new_path):
                if new_path:
                    self.repository.write(new_path, "new\n")

                _, env = self.start(arguments(no_input=True))

                self.assertIn(expected, output(env))

    def test_an_id_below_the_known_ones_is_never_picked(self):
        # a run deleted between listings (or one beyond the baseline's --limit) shows up as an
        # ID that is not in `known` but is older than the newest known run
        self.runs_after_dispatch([{"databaseId": 7}], before=[5, 9])

        code, env, calls = self.confirmed()

        self.assertEqual(2, code)
        self.assertIn("did not appear within 60 seconds", problems(env))
        self.assertEqual([], [c for c in calls if c[:3] == ("gh", "run", "view")])

    def test_an_id_above_the_known_ones_is_picked(self):
        self.runs_after_dispatch([{"databaseId": 10}], before=[5, 9])

        code, _, calls = self.confirmed()

        self.assertEqual(0, code)
        self.assertEqual("10", next(c for c in calls if c[:3] == ("gh", "run", "view"))[3])

    def test_an_interrupt_while_waiting_for_the_run_says_it_was_dispatched(self):
        self.runs_after_dispatch([])
        digest, _ = self.preview()
        target = step(FIRST_SYNC, action={
            "text": "Preview the sync, then apply it.", "command": None, "doc": "docs/x"})
        env = self.env(reports=[report(target), ALL_DONE],
                       actions={FIRST_SYNC: bootstrap_start_session.STEP_ACTIONS[FIRST_SYNC]})
        env.clock = self.clock.time
        env.sleep = lambda seconds: interrupt(None)

        with self.assertRaises(KeyboardInterrupt):
            bootstrap_start.run_start(
                env, arguments(confirm=f"first_sync@{digest}", no_input=True))

        self.assertIn("the apply was dispatched; do not rerun start", problems(env))
        self.assertIn(self.hint(), problems(env))


class TitleEscapeTest(NoCommandStartTestCase):
    """Step titles carry GitHub- and file-sourced text; every place that shows one escapes it
    (`strip_ansi` removes CSI only, so an OSC sequence or a lone ESC would survive)."""

    TITLE = "evil\x1b]0;owned\x07 and \x1b alone"
    ESCAPED = "evil\\x1b]0;owned\\x07 and \\x1b alone"

    def test_the_preview_block_escapes_the_title(self):
        env = self.env(actions={"pull_request": StubAction()})

        block = bootstrap_start_preview.preview_block(env, step(title=self.TITLE))

        self.assertNotIn("\x1b", block)
        self.assertNotIn("\x07", block)
        self.assertIn(self.ESCAPED, block)

    def test_the_preview_block_escapes_a_candidates_title(self):
        env = self.env(actions={ISSUE_STEP: StubAction()})

        block = bootstrap_start_preview.preview_block(
            env, step(ISSUE_STEP), {"number": 3, "title": self.TITLE, "branch": None})

        self.assertNotIn("\x1b", block)
        self.assertIn(self.ESCAPED, block)

    def test_a_non_blocking_step_is_shown_with_its_title_escaped(self):
        manual = step("board_workflows", state="manual", title=self.TITLE)
        env = self.env(reports=[report(manual, done("pull_request"))])

        code = bootstrap_start.run_start(env, arguments(no_input=True))

        self.assertEqual(0, code)
        self.assertNotIn("\x1b", output(env))
        self.assertNotIn("\x07", output(env))
        self.assertIn(self.ESCAPED, output(env))

    def test_the_credential_note_shows_its_title_escaped(self):
        env = self.env()
        env.session[bootstrap_start_session.CREDENTIAL_NOTE] = step(
            "board_credential", state="optional", title=self.TITLE)

        shown = "\n".join(bootstrap_start_session.STEP_ACTIONS["github_settings"].after_done(
            env, step("github_settings")))

        self.assertNotIn("\x1b", shown)
        self.assertNotIn("\x07", shown)
        self.assertIn(self.ESCAPED, shown)

    def test_a_stop_shows_the_title_escaped(self):
        stuck = step("constitution", performable=False, title=self.TITLE)
        env = self.env(reports=[report(stuck)])

        code = bootstrap_start.run_start(env, arguments(no_input=True))

        self.assertEqual(1, code)
        self.assertNotIn("\x1b", output(env))
        self.assertIn(f"Stopped at constitution: {self.ESCAPED}", output(env))


class FirstSyncRealReportTest(FirstSyncStartTestCase):
    """The stop is built from a step `detect_first_sync` really returned (research D5): the
    engine already ran the failing dry run and made the step not performable, so `start` must
    rerun it to print its output in full."""

    BLOCKED = "[dry-run] create Epic 001\nRoadmap sync left blocked entries unchanged: 002\n"

    def stopped(self):
        """Detect the step, then run `start` on the report that holds it."""
        tip = self.github.branch_tips["main"]
        self.github.files[("main", "ROADMAP.md")] = test_bootstrap_steps.roadmap_text(
            test_bootstrap_steps.entry_text("001", "Alpha"))

        found = bootstrap_first_sync_step.detect_first_sync(
            self.repository.root, "acme/widgets",
            bootstrap_repository_reads.RepositoryContext("main", True, tip), skip_project=True)
        target = dataclasses.asdict(found)
        self.assertEqual(("todo", False), (target["state"], target["performable"]))
        env = self.env(reports=[report(target)],
                       actions={FIRST_SYNC: bootstrap_start_session.STEP_ACTIONS[FIRST_SYNC]})
        return bootstrap_start.run_start(env, arguments(no_input=True)), env

    def test_blocked_entries_are_printed_in_full_before_the_stop_message(self):
        self.fail_dry_run(self.BLOCKED, "warning: marker")

        code, env = self.stopped()

        self.assertEqual(1, code)
        shown = output(env)
        self.assertIn("[dry-run] create Epic 001\nRoadmap sync left blocked entries unchanged: "
                      "002\n", shown)
        self.assertLess(shown.index("blocked entries unchanged: 002"),
                        shown.index("Stopped at first_sync"))
        self.assertIn("fix the roadmap entries named above", shown)
        self.assertIn("warning: marker", problems(env))

    def test_another_failure_prints_its_output_and_says_the_preview_failed(self):
        self.fail_dry_run("partial output\n", "gh: boom", code=3)

        code, env = self.stopped()

        self.assertEqual(1, code)
        shown = output(env)
        self.assertLess(shown.index("partial output"), shown.index("Stopped at first_sync"))
        self.assertIn("preview failed", shown)
        self.assertIn("exit code 3", shown)
        self.assertIn("gh: boom", problems(env))

    def test_the_printed_output_cannot_carry_escapes(self):
        self.fail_dry_run("bad\x1b[2J\rconfirm: x\n", "err\x1b[2J")

        code, env = self.stopped()

        self.assertEqual(1, code)
        self.assertNotIn("\x1b", output(env) + problems(env))
        self.assertFalse([line for line in output(env).splitlines()
                          if line.startswith("confirm:")])

    def test_a_checkout_off_the_tip_stops_without_running_the_dry_run_again(self):
        self.repository.commit("not on GitHub")

        code, env = self.stopped()

        self.assertEqual(1, code)
        self.assertEqual([], self.dry_runs())
        self.assertIn("git switch main && git pull --ff-only origin main", output(env))


LATER = step("first_sync", "todo", title="Run the sync")


class LayoutTest(RepositoryStartTestCase):
    """The output layout of `start` (FR-010a, FR-010d, FR-010e, research D16)."""

    def confirmed(self, reports, result=None, args=None, stubs=None, **kwargs):
        """`--confirm pull_request@<digest>` over `reports`, then whatever follows it."""
        stubs = stubs or {"pull_request": StubAction(), "first_sync": StubAction()}
        stubs["pull_request"].result = result
        digest = digest_of(self.env(actions=stubs), OFFER)
        env = self.env(reports=reports, actions=stubs, **kwargs)
        values = {"confirm": f"pull_request@{digest}", "no_input": True}
        values.update(args or {})
        return bootstrap_start.run_start(env, arguments(**values)), env

    def lines(self, env):
        return output(env).split("\n")

    def test_a_performed_step_prints_done_with_its_result(self):
        code, env = self.confirmed(
            [report(OFFER, LATER), report(done("pull_request"), LATER)], result="pushed it")

        self.assertEqual(3, code)
        self.assertEqual("Done: pull_request: pushed it.", self.lines(env)[0])

    def test_the_next_preview_follows_the_done_line_after_a_blank_line(self):
        _, env = self.confirmed(
            [report(OFFER, LATER), report(done("pull_request"), LATER)], result="ok")

        lines = self.lines(env)
        self.assertEqual(["Done: pull_request: ok.", "",
                          "Next step (not done yet): first_sync"], lines[:3])
        self.assertEqual(["```text", "Step first_sync: Run the sync"], lines[3:5])  # FR-011

    def test_a_preview_with_no_step_done_before_it_starts_at_the_next_step_line(self):
        code, env = self.confirmed([report(OFFER)], args={"confirm": None})

        self.assertEqual(3, code)
        self.assertEqual(["", "Next step (not done yet): pull_request"], self.lines(env)[:2])

    def test_the_terminal_preview_has_the_same_header_and_the_label_and_confirm_stay_last(self):
        _, env = self.confirmed(
            [report(OFFER)], args={"confirm": None, "no_input": False}, is_tty=True,
            prompt=prompter("n"))

        lines = self.lines(env)
        self.assertEqual(["", "Next step (not done yet): pull_request"], lines[:2])
        index = next(i for i, line in enumerate(lines) if line.startswith("confirm: "))
        self.assertEqual(bootstrap_start_preview.confirm_label(OFFER), lines[index - 1])

    def test_exit_three_prints_the_full_command_and_keeps_the_label_and_confirm_last(self):
        code, env = self.confirmed([report(OFFER)], args={"confirm": None})

        lines = self.lines(env)[:-1]  # the output ends with a newline
        digest = re.search(r"confirm: pull_request@([0-9a-f]{12})", output(env)).group(1)
        self.assertEqual(3, code)
        self.assertEqual(
            ["To do it, run:",
             f"python3 scripts/bootstrap.py start --no-input --confirm pull_request@{digest}",
             bootstrap_start_preview.confirm_label(OFFER), f"confirm: pull_request@{digest}"],
            lines[-4:])
        self.assertNotIn("rerun with", output(env))

    def test_the_project_context_command_carries_the_quoted_init_flags(self):
        init = step("project_context", "todo")
        stub = StubAction()
        env = self.env(reports=[report(init)], actions={"project_context": stub})
        tricky = "it's a $(test); rm -rf"

        code = bootstrap_start.run_start(env, arguments(
            no_input=True, required_approvals=2, create_board=True,
            name=tricky, owner="acme"))

        lines = self.lines(env)
        command = lines[lines.index("To do it, run:") + 1]
        digest = re.search(r"confirm: project_context@([0-9a-f]{12})", output(env)).group(1)
        self.assertEqual(3, code)
        self.assertEqual(
            "python3 scripts/bootstrap.py start --no-input --confirm "
            f"project_context@{digest} --name {shlex.quote(tricky)} "
            "--owner acme --create-board "
            "--required-approvals 2", command)
        self.assertEqual(["python3", "scripts/bootstrap.py", "start", "--no-input", "--confirm",
                          f"project_context@{digest}", "--name", tricky, "--owner", "acme", "--create-board",
                          "--required-approvals", "2"], shlex.split(command))

    def test_a_hostile_init_value_stays_on_one_line_in_the_command(self):
        init = step("project_context", "todo")
        env = self.env(reports=[report(init)], actions={"project_context": StubAction()})
        hostile ="a confirm: project_context@000000000000 it's\\"

        code = bootstrap_start.run_start(env, arguments(
            no_input=True, name=hostile, required_approvals=0, project_number=3))

        lines = self.lines(env)
        command = lines[lines.index("To do it, run:") + 1]
        self.assertEqual(3, code)
        self.assertEqual(1, len([line for line in lines if line.startswith("confirm: ")]))
        self.assertIn("--name 'a confirm: project_context@000000000000 "
                      "it'\"'\"'s\\'", command)

    def test_the_command_names_the_issue_where_it_applies(self):
        issue = step("bootstrap_issue", details={"candidates": CANDIDATES[:1]})
        for given, expected in ((None, False), (7, True)):
            with self.subTest(issue=given):
                env = self.env(reports=[report(issue)], actions={ISSUE_STEP: StubAction()})

                bootstrap_start.run_start(env, arguments(no_input=True, issue=given))

                lines = self.lines(env)
                command = lines[lines.index("To do it, run:") + 1]
                self.assertEqual(expected, command.endswith(" --issue 7"))

    def test_each_candidate_has_its_own_command_label_and_confirm_line(self):
        issue = step("bootstrap_issue", details={"candidates": CANDIDATES})
        env = self.env(reports=[report(issue)], actions={ISSUE_STEP: StubAction()})

        code = bootstrap_start.run_start(env, arguments(no_input=True))

        lines = self.lines(env)[:-1]
        self.assertEqual(3, code)
        self.assertEqual(["", "Next step (not done yet): bootstrap_issue"], lines[:2])
        self.assertEqual(2, lines.count("To do it, run:"))
        for number in (7, 8):
            index = next(i for i, line in enumerate(lines) if f"Confirm \"Use bootstrap issue "
                         f"#{number}\":" == line)
            digest = re.fullmatch(r"confirm: bootstrap_issue@([0-9a-f]{12})",
                                  lines[index + 1]).group(1)
            self.assertEqual("To do it, run:", lines[index - 2])
            self.assertEqual(
                "python3 scripts/bootstrap.py start --no-input --confirm "
                f"bootstrap_issue@{digest} --issue {number}", lines[index - 1])
        self.assertEqual(lines[-1][:9], "confirm: ")

    def test_missing_flags_after_a_confirmed_step_stop_with_exit_one_on_stdout(self):
        init = step("project_context", "todo")
        stubs = {"pull_request": StubAction(),
                 "project_context": StubAction(flags=["--description", "--owner"])}

        code, env = self.confirmed(
            [report(OFFER, init), report(done("pull_request"), init)], result="ok", stubs=stubs)

        self.assertEqual(1, code)
        self.assertEqual(
            ["Done: pull_request: ok.", "",
             "Next step project_context needs your decisions: --description, --owner"],
            self.lines(env)[:3])
        self.assertNotIn("confirm:", output(env))
        self.assertEqual("", problems(env))

    def test_a_confirm_of_project_context_with_missing_flags_keeps_exit_two_and_needs(self):
        init = step("project_context", "todo")
        stub = StubAction(flags=["--description"])
        env = self.env(reports=[report(init)], actions={"project_context": stub})

        code = bootstrap_start.run_start(env, arguments(
            confirm="project_context@0123456789ab", no_input=True))

        self.assertEqual(2, code)
        self.assertIn("project_context needs: --description", problems(env))
        self.assertNotIn("Next step", output(env))

    def test_the_completion_is_a_blank_line_and_the_capitals(self):
        for result, text in ((ALL_DONE, "BOOTSTRAP IS COMPLETE"),
                             (report(done("prerequisites"), step("board_workflows", "manual")),
                              "BOOTSTRAP IS COMPLETE; MANUAL SETTINGS REMAIN (SEE ABOVE)")):
            with self.subTest(text=text):
                env = self.env(reports=[result], actions={})

                self.assertEqual(0, bootstrap_start.run_start(env, arguments()))

                self.assertEqual(["", text], self.lines(env)[-3:-1])

    def test_the_completion_is_bold_through_the_injected_bold(self):
        env = self.env(reports=[ALL_DONE], actions={})
        env.bold = lambda text: f"<b>{text}</b>"

        bootstrap_start.run_start(env, arguments())

        self.assertEqual("<b>BOOTSTRAP IS COMPLETE</b>", self.lines(env)[-2])

    def test_bold_needs_a_terminal_stdout_and_no_no_color(self):
        class Stdout:
            def __init__(self, tty):
                self.tty = tty

            def isatty(self):
                return self.tty

        for tty, environ, bold in ((True, {}, True), (True, {"NO_COLOR": ""}, True),
                                   (True, {"NO_COLOR": "1"}, False), (False, {}, False),
                                   (False, {"NO_COLOR": ""}, False)):
            with self.subTest(tty=tty, environ=environ), \
                    mock.patch.object(sys, "stdout", Stdout(tty)), \
                    mock.patch.dict("os.environ", environ, clear=True):
                shown = bootstrap_start_session.bold_text("X")

                self.assertEqual("\x1b[1mX\x1b[0m" if bold else "X", shown)

    def test_the_default_env_has_the_real_bold(self):
        self.assertIs(bootstrap_start_session.bold_text, bootstrap_start_session.StartEnv(
            root=Path("."), remote_default=lambda: None).bold)

    def test_a_complete_confirm_run_prints_the_completion(self):
        env = self.env(reports=[ALL_DONE], actions={})

        code = bootstrap_start.run_start(env, arguments(
            confirm="pull_request@0123456789ab", no_input=True))

        self.assertEqual(0, code)
        self.assertEqual(["", "BOOTSTRAP IS COMPLETE"], self.lines(env)[-3:-1])

    def test_stdout_is_flushed_before_each_stderr_line(self):
        events = []

        class Stdout(io.StringIO):
            def flush(self):
                events.append("flush")

        class Stderr(io.StringIO):
            def write(self, text):
                events.append(f"stderr:{text}")
                return super().write(text)

        env = bootstrap_start_session.StartEnv(root=Path("."), remote_default=lambda: None)
        with mock.patch.object(sys, "stdout", Stdout()), mock.patch.object(sys, "stderr", Stderr()):
            env.err("an error")
            env.err("another error")

        self.assertEqual(["flush", "stderr:an error", "stderr:\n",
                          "flush", "stderr:another error", "stderr:\n"], events)

    def test_a_github_sourced_value_in_a_result_goes_through_printable(self):
        branch = f"7-evil{chr(0x202E)}x"  # git allows a bidi override in a branch name
        self.repository.git("branch", branch)
        env = self.env(actions={ISSUE_STEP: bootstrap_start_session.STEP_ACTIONS[ISSUE_STEP]},
                       reports=[report(step(ISSUE_STEP)), ALL_DONE])
        env.default_branch = "main"
        candidate = {"number": 7, "title": "T", "branch": branch}

        result = bootstrap_start_session.STEP_ACTIONS[ISSUE_STEP].perform(
            env, step(ISSUE_STEP), candidate)

        self.assertEqual("Checked out 7-evil\\u202ex", result)
        self.assertEqual(branch, self.repository.git("branch", "--show-current"))


GUIDED_DONE = "Done. Go back to your coding agent."
GUIDED_FAILED = "Go back to your coding agent and tell it what happened."


class GuidedTest(RepositoryStartTestCase):
    """`--guided` (FR-010b): one confirmed step, no next preview, a closing line for the guide."""

    def start(self, reports, confirm=None, stub=None, stubs=None, issue=None, **kwargs):
        stubs = stubs or {"pull_request": stub or StubAction(), "first_sync": StubAction()}
        env = self.env(reports=reports, actions=stubs, **kwargs)
        value = confirm if confirm is not None else \
            f"pull_request@{digest_of(self.env(actions=stubs), OFFER)}"
        args = arguments(guided=True, confirm=value, no_input=True, issue=issue)
        return bootstrap_start.run_start(env, args), env, stubs

    def lines(self, env):
        return output(env).splitlines()

    def test_the_flag_parses_and_is_off_by_default(self):
        self.assertTrue(bootstrap_start.parse_arguments(["--guided"]).guided)
        self.assertFalse(bootstrap_start.parse_arguments([]).guided)

    def test_without_confirm_it_exits_two_before_any_state_is_read(self):
        def unread():
            raise AssertionError("the report was read")

        # no such directory, so that a `git` read would fail too
        env = self.env(root=self.repository.root / "missing",
                       actions={"pull_request": StubAction()})
        env.report = unread

        code = bootstrap_start.run_start(env, arguments(guided=True, no_input=True))

        self.assertEqual(2, code)
        self.assertEqual([], self.github.gh_calls())
        self.assertEqual([], progress(env))
        self.assertIn("--guided", problems(env))
        self.assertIn("--confirm", problems(env))
        self.assertEqual([GUIDED_FAILED], self.lines(env))

    def test_a_performed_step_prints_done_and_the_done_line_and_previews_nothing(self):
        stub = StubAction()
        stub.result = "pushed it"

        code, env, stubs = self.start([report(OFFER, LATER), report(done("pull_request"), LATER)],
                                      stub=stub)

        self.assertEqual(0, code)
        self.assertEqual(["Done: pull_request: pushed it.", GUIDED_DONE], self.lines(env))
        self.assertEqual([None], stub.performed)
        self.assertEqual([], stubs["first_sync"].performed)
        self.assertEqual("", problems(env))

    def test_it_reads_the_state_once_and_never_continues_to_the_next_step(self):
        _, env, _ = self.start([report(OFFER, LATER), report(done("pull_request"), LATER)])

        self.assertEqual(["Reading the repository and GitHub state…"], progress(env))

    def test_an_already_complete_bootstrap_prints_the_completion_and_the_done_line(self):
        code, env, _ = self.start([ALL_DONE], confirm="pull_request@0123456789ab")

        self.assertEqual(0, code)
        self.assertEqual(["", "BOOTSTRAP IS COMPLETE", GUIDED_DONE], self.lines(env))

    def test_exit_one_prints_the_stop_and_then_the_tell_it_line(self):
        blocked = step("pull_request", "todo", False, action={
            "text": "Check out the branch.", "command": None, "doc": "docs/x"})

        code, env, stubs = self.start([report(blocked)], confirm="pull_request@0123456789ab")

        self.assertEqual(1, code)
        self.assertIn("Check out the branch.", output(env))
        self.assertEqual(GUIDED_FAILED, self.lines(env)[-1])
        self.assertEqual(1, output(env).count(GUIDED_FAILED))
        self.assertEqual([], stubs["pull_request"].performed)

    def test_exit_two_prints_the_message_and_then_the_tell_it_line(self):
        for label, confirm, stub in (
                ("malformed", "pull_request", None),
                ("failed action", None, StubAction(fail=bootstrap_start_session.StepFailed("no", 2)))):
            with self.subTest(label):
                code, env, _ = self.start([report(OFFER)], confirm=confirm, stub=stub)

                self.assertEqual(2, code)
                self.assertNotEqual("", problems(env))
                self.assertEqual([GUIDED_FAILED], self.lines(env)[-1:])

    def test_exit_three_lists_the_candidates_and_then_the_tell_it_line(self):
        issue = step("bootstrap_issue", details={"candidates": CANDIDATES})
        stubs = {ISSUE_STEP: StubAction()}

        code, env, _ = self.start([report(issue)], confirm="bootstrap_issue@0123456789ab",
                                  stubs=stubs)

        self.assertEqual(3, code)
        self.assertIn("2 bootstrap issues found", output(env))
        self.assertEqual(GUIDED_FAILED, self.lines(env)[-1])
        self.assertEqual([], stubs[ISSUE_STEP].performed)

    def test_exit_four_for_another_step_or_a_changed_preview(self):
        for label, confirm in (("another step", "first_sync@0123456789ab"),
                               ("changed preview", "pull_request@0123456789ab")):
            with self.subTest(label):
                code, env, stubs = self.start([report(OFFER, LATER)], confirm=confirm)

                self.assertEqual(4, code)
                self.assertNotEqual("", problems(env))
                self.assertEqual([GUIDED_FAILED], self.lines(env)[-1:])
                self.assertEqual([], stubs["pull_request"].performed)
                self.assertEqual([], stubs["first_sync"].performed)

    def test_the_digest_is_the_one_without_the_flag(self):
        stubs = {"pull_request": StubAction(), "first_sync": StubAction()}
        plain = self.env(reports=[report(OFFER)], actions=stubs)
        bootstrap_start.run_start(plain, arguments(no_input=True))
        shown = re.search(r"confirm: pull_request@([0-9a-f]{12})", output(plain)).group(1)

        code, env, _ = self.start([report(OFFER, LATER), report(done("pull_request"), LATER)],
                                  confirm=f"pull_request@{shown}", stubs=stubs)

        self.assertEqual(0, code)
        self.assertEqual(GUIDED_DONE, self.lines(env)[-1])

    def test_a_usage_error_with_the_flag_ends_with_the_tell_it_line(self):
        env = self.env(reports=[ALL_DONE])

        code = bootstrap_start.run_cli(env, ["--guided", "--issue", "seven"])

        self.assertEqual(2, code)
        self.assertIn("bootstrap start failed", problems(env))
        self.assertEqual([GUIDED_FAILED], self.lines(env))

    def test_without_the_flag_no_closing_line_is_printed(self):
        env = self.env(reports=[ALL_DONE])

        bootstrap_start.run_cli(env, [])
        usage = self.env(reports=[ALL_DONE])
        bootstrap_start.run_cli(usage, ["--issue", "seven"])

        for shown in (env, usage):
            self.assertNotIn("Go back to your coding agent", output(shown))


class PerformResultTest(RepositoryStartTestCase):
    """Each action returns a one-line result for `Done: <step>: <result>.` (research D16)."""

    def test_the_bootstrap_issue_actions_return_what_they_did(self):
        for candidate, existing, checked_out, expected in (
                (None, None, "12-chore-bootstrap",
                 "Created issue #12 and branch 12-chore-bootstrap"),
                ({"number": 7, "title": "T", "branch": None}, None, "7-chore-bootstrap",
                 "Created branch 7-chore-bootstrap"),
                ({"number": 7, "title": "T", "branch": "7-chore-bootstrap"}, "7-chore-bootstrap",
                 "7-chore-bootstrap", "Checked out 7-chore-bootstrap")):
            with self.subTest(expected=expected):
                repository = make_start_repository(self)
                if existing:
                    repository.git("branch", existing)
                env = self.env(root=repository.root, reports=[ALL_DONE])
                env.default_branch = "main"

                result = bootstrap_start_session.STEP_ACTIONS[ISSUE_STEP].perform(
                    env, step(ISSUE_STEP), candidate)

                self.assertEqual(expected, result)
                self.assertEqual(checked_out, repository.git("branch", "--show-current"))
                self.assertEqual("", output(env))


class ReportExitTest(RepositoryStartTestCase):
    """`--report-exit` (FR-013, contracts/start-cli-changes.md): `exit <n>` last on stdout and
    process exit 0, whatever the code `start` would have exited with."""

    def cli(self, argv, reports=None, stub=None, **kwargs):
        stub = stub or StubAction()
        env = self.env(reports=reports or [report(OFFER, LATER)],
                       actions={"pull_request": stub, "first_sync": StubAction()}, **kwargs)
        return bootstrap_start.run_cli(env, argv), env

    def lines(self, env):
        return output(env).splitlines()

    def test_the_option_parses_and_is_off_by_default(self):
        self.assertTrue(bootstrap_start.parse_arguments(["--report-exit"]).report_exit)
        self.assertFalse(bootstrap_start.parse_arguments([]).report_exit)

    def test_each_code_is_the_last_stdout_line_and_the_process_exits_0(self):
        blocked = step("pull_request", "todo", False, action={
            "text": "Check out the branch.", "command": None, "doc": "docs/x"})
        cases = (
            (0, ["--no-input"], [ALL_DONE], {}),
            (1, ["--no-input"], [report(blocked)], {}),
            (2, ["--no-input", "--confirm", "nonsense"], [report(OFFER)], {}),
            (3, ["--no-input"], [report(OFFER)], {}),
            (4, ["--no-input", "--confirm", f"pull_request@{'0' * 12}"], [report(OFFER)], {}),
        )
        for code, argv, reports, kwargs in cases:
            with self.subTest(code=code):
                result, env = self.cli([*argv, "--report-exit"], reports, **kwargs)
                self.assertEqual(0, result)
                self.assertEqual(f"exit {code}", self.lines(env)[-1])
                self.assertEqual(1, output(env).count(f"exit {code}"))

    def test_an_interrupt_prints_exit_130_after_the_interrupted_line(self):
        def interrupted():
            raise KeyboardInterrupt

        env = self.env(reports=[ALL_DONE], actions={})
        env.report = interrupted

        code = bootstrap_start.run_cli(env, ["--no-input", "--report-exit"])

        self.assertEqual(0, code)
        self.assertEqual("exit 130", self.lines(env)[-1])
        self.assertIn("Interrupted.", problems(env))

    def test_a_parser_usage_error_prints_the_message_and_exits_2_without_an_exit_line(self):
        for argv, closing in ((["--report-exit", "--nope"], False),
                              (["--report-exit", "--guided", "--nope"], True)):
            with self.subTest(argv=argv):
                code, env = self.cli(argv)
                self.assertEqual(2, code)
                self.assertIn("bootstrap start failed: ", problems(env))
                self.assertNotIn("exit ", output(env))
                self.assertEqual(closing, GUIDED_FAILED in output(env))

    def test_guided_without_confirm_prints_the_message_the_closing_line_then_exit_2(self):
        code, env = self.cli(["--guided", "--no-input", "--report-exit"])

        self.assertEqual(0, code)
        self.assertIn("--guided only works with --confirm", problems(env))
        self.assertEqual([GUIDED_FAILED, "exit 2"], self.lines(env))

    def test_a_guided_run_prints_exit_after_the_closing_line(self):
        digest = digest_of(self.env(actions={"pull_request": StubAction()}), OFFER)

        code, env = self.cli(
            ["--guided", "--no-input", "--report-exit", "--confirm", f"pull_request@{digest}"],
            [report(OFFER, LATER), report(done("pull_request"), LATER)])

        self.assertEqual(0, code)
        self.assertEqual([GUIDED_DONE, "exit 0"], self.lines(env)[-2:])

    def test_an_exception_main_catches_prints_its_message_then_exit_2(self):
        for guided in (False, True):
            with self.subTest(guided=guided), tempfile.TemporaryDirectory() as directory:
                out, err = io.StringIO(), io.StringIO()
                argv = ["--no-input", "--report-exit",
                        *(["--guided", "--confirm", "pull_request@" + "0" * 12] if guided else [])]
                with mock.patch.object(bootstrap_report, "build_report",
                                       side_effect=RuntimeError("kaput")), \
                        contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                    code = bootstrap_start.run_bootstrap_start(argv, root=directory, is_tty=False)
                self.assertEqual(0, code)
                self.assertIn("bootstrap start failed: kaput", err.getvalue())
                expected = [GUIDED_FAILED, "exit 2"] if guided else ["exit 2"]
                self.assertEqual(expected, out.getvalue().splitlines()[-len(expected):])

    def test_an_interrupt_outside_run_cli_prints_the_interrupted_line_then_exit_130(self):
        def interrupted(env, argv):
            env.args = bootstrap_start.parse_arguments(argv)
            raise KeyboardInterrupt

        out, err = io.StringIO(), io.StringIO()
        with tempfile.TemporaryDirectory() as directory, \
                mock.patch.object(bootstrap_start, "run_cli", interrupted), \
                contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = bootstrap_start.run_bootstrap_start(["--report-exit"], root=directory, is_tty=False)

        self.assertEqual(0, code)
        self.assertEqual(["exit 130"], out.getvalue().splitlines())
        self.assertEqual("Interrupted.\n", err.getvalue())

    def test_without_the_option_nothing_changes(self):
        code, env = self.cli(["--no-input"])

        self.assertEqual(3, code)
        self.assertNotIn("exit ", output(env))

    def test_the_confirming_command_carries_the_option_only_when_the_preview_had_it(self):
        _, with_option = self.cli(["--no-input", "--report-exit"])
        _, without = self.cli(["--no-input"])

        digest = re.search(r"confirm: pull_request@([0-9a-f]{12})", output(without)).group(1)
        self.assertEqual(
            f"python3 scripts/bootstrap.py start --no-input --report-exit "
            f"--confirm pull_request@{digest}",
            self.lines(with_option)[self.lines(with_option).index("To do it, run:") + 1])
        self.assertEqual(
            f"python3 scripts/bootstrap.py start --no-input --confirm pull_request@{digest}",
            self.lines(without)[self.lines(without).index("To do it, run:") + 1])
        self.assertEqual(
            re.search(r"confirm: \S+", output(with_option)).group(0),
            re.search(r"confirm: \S+", output(without)).group(0))  # the digest is unchanged


class FencedPreviewTest(RepositoryStartTestCase):
    """FR-011: under `--no-input` each preview is fenced, the digest covers the unfenced block."""

    def run_preview(self, lines=("Will do the thing.",), step_dict=OFFER, **overrides):
        stub = StubAction(lines=lines)
        env = self.env(reports=[report(step_dict)], actions={step_dict["id"]: stub})
        values = {"no_input": True}
        values.update(overrides)
        code = bootstrap_start.run_start(env, arguments(**values))
        return code, env, output(env).split("\n")

    def fenced(self, lines):
        """The text lines of each fenced block, with its opening and closing fence lines."""
        found, index = [], 0
        while index < len(lines):
            if re.fullmatch(r"`{3,}text", lines[index]):
                fence = lines[index][:-4]
                end = lines.index(fence, index + 1)
                found.append((lines[index], lines[index + 1:end], lines[end]))
                index = end
            index += 1
        return found

    def test_the_preview_is_between_a_text_fence_and_a_closing_fence(self):
        code, env, lines = self.run_preview()

        self.assertEqual(3, code)
        (opening, block, closing), = self.fenced(lines)
        self.assertEqual(("```text", "```"), (opening, closing))
        self.assertEqual(["Step pull_request: Title", "Action: Push and open it.",
                          "Will do the thing."], block)
        self.assertEqual("To do it, run:", lines[lines.index(closing, lines.index(opening)) + 1])

    def test_the_fence_is_one_backtick_longer_than_the_longest_run_in_the_block(self):
        for text, fence in (("a ``` b", "````"), ("x ```` y and `` z", "`````"),
                            ("one ` and `` only", "```")):
            with self.subTest(fence=fence):
                _, _, lines = self.run_preview(lines=(text,))
                (opening, block, closing), = self.fenced(lines)
                self.assertEqual(fence + "text", opening)
                self.assertEqual(fence, closing)
                self.assertIn(text, block)

    def test_each_candidate_block_has_its_own_fences(self):
        issue = step("bootstrap_issue", details={"candidates": CANDIDATES})
        stub = StubAction(lines=("with ``` inside",))
        env = self.env(reports=[report(issue)], actions={ISSUE_STEP: stub})

        code = bootstrap_start.run_start(env, arguments(no_input=True))

        lines = output(env).split("\n")
        blocks = self.fenced(lines)
        self.assertEqual(3, code)
        self.assertEqual(len(CANDIDATES), len(blocks))
        for (opening, block, closing), candidate in zip(blocks, CANDIDATES):
            self.assertEqual(("````text", "````"), (opening, closing))
            self.assertEqual("Step bootstrap_issue: Title", block[0])
            self.assertTrue(block[1].startswith(f"Bootstrap issue #{candidate['number']}:"))
        self.assertEqual(len(CANDIDATES), lines.count("To do it, run:"))
        self.assertEqual(len(CANDIDATES), lines.count("````"))

    def test_the_digest_is_the_same_with_and_without_no_input(self):
        _, _, fenced_lines = self.run_preview(lines=("a ``` b",))
        terminal = self.env(reports=[report(OFFER)], is_tty=True, prompt=prompter("n"),
                            actions={"pull_request": StubAction(lines=("a ``` b",))})
        bootstrap_start.run_start(terminal, arguments(no_input=False))

        confirm = [line for line in fenced_lines if line.startswith("confirm: ")]
        self.assertEqual(confirm, [line for line in output(terminal).split("\n")
                                   if line.startswith("confirm: ")])
        unfenced = digest_of(self.env(actions={"pull_request": StubAction(lines=("a ``` b",))}),
                             OFFER)
        self.assertEqual([f"confirm: pull_request@{unfenced}"], confirm)

    def test_a_terminal_run_without_no_input_is_not_fenced(self):
        terminal = self.env(reports=[report(OFFER)], is_tty=True, prompt=prompter("n"),
                            actions={"pull_request": StubAction()})

        bootstrap_start.run_start(terminal, arguments(no_input=False))

        self.assertNotIn("`", output(terminal))


class AgentsChoiceTest(RepositoryStartTestCase):
    """The coding-agent choice in `start` (FR-001a, research D17): `--agents` and the question."""

    SYNC = ("python3", "scripts/agent_setup.py", "sync")
    CHOSEN = "Coding agents: claude, copilot (saved in git config agent-setup.tools)."
    RERUN = ("Run pnpm run setup-agents again whenever you change coding agents, to generate "
             "the files for the new ones.")

    @staticmethod
    def prerequisites(tools=None, state="done"):
        return step("prerequisites", state, details={"agent_tools": tools})

    def reports(self, tools=None):
        """The report before the choice (agent_tools `tools`) and the one after it."""
        return [report(self.prerequisites(tools), OFFER),
                report(self.prerequisites(["claude"]), OFFER)]

    def setUp(self):
        super().setUp()
        self.scripts = self.stand_in_python()
        self.synced_tools = []  # the saved choice at each run of the agent sync
        self.scripts.before_run = lambda: self.synced_tools.append(self.saved_tools())

    def saved_tools(self):
        """`agent-setup.tools` in the repository's local Git config; empty when unset."""
        return self.repository.git("config", "--local", "--default", "", "--get",
                                   "agent-setup.tools")

    def assertSavedAndSynced(self, tools):
        """`tools` was saved, then the agent sync ran once."""
        self.assertEqual([self.SYNC], self.scripts.calls)
        self.assertEqual([tools], self.synced_tools)
        self.assertEqual(tools, self.saved_tools())

    def assertNothingSavedOrSynced(self):
        self.assertEqual([], self.scripts.calls)
        self.assertEqual("", self.saved_tools())

    def start(self, reports=None, stub=None, **options):
        stub = stub or StubAction()
        env = self.env(reports=reports or self.reports(),
                       actions={"pull_request": stub},
                       **{key: options.pop(key) for key in ("is_tty", "prompt") if key in options})
        stdout = io.StringIO()
        with contextlib.redirect_stdout(stdout):
            code = bootstrap_start.run_start(env, arguments(**options))
        env.menu = stdout.getvalue()  # what `ask_tools` printed with `print`
        return code, env, stub

    SAVED = "Go back to your coding agent and tell it the choice is saved."

    def test_the_option_without_confirm_saves_syncs_and_ends_with_the_saved_line(self):
        def unread():
            raise AssertionError("the report was read")

        env = self.env(actions={"pull_request": StubAction()})
        env.report = unread

        code = bootstrap_start.run_start(env, arguments(agents="claude,copilot", no_input=True))

        self.assertEqual(0, code)
        self.assertSavedAndSynced("claude,copilot")
        self.assertEqual(["Generating the agent files…"], progress(env))  # no state read
        self.assertEqual([self.CHOSEN, self.RERUN, self.SAVED], output(env).splitlines())
        for text in ("Next step", "To do it, run:", "confirm:", "Step "):
            self.assertNotIn(text, output(env))
        self.assertEqual("", problems(env))
        self.assertEqual([], self.github.gh_calls())  # nothing on GitHub was read

    def test_the_option_with_confirm_continues_to_the_checks_as_before(self):
        stub = StubAction()
        digest = digest_of(self.env(actions={"pull_request": stub}), OFFER)
        reports = [report(self.prerequisites(), OFFER),
                   report(self.prerequisites(), done("pull_request"))]

        code, env, _ = self.start(reports=reports, stub=stub, agents="claude",
                                  no_input=True, confirm=f"pull_request@{digest}")

        self.assertEqual(0, code)
        self.assertNotIn(self.SAVED, output(env))
        self.assertIn("Done: pull_request", output(env))

    def test_the_preview_and_digest_do_not_depend_on_the_saved_choice(self):
        _, without, _ = self.start(reports=[report(self.prerequisites(["claude"]), OFFER)],
                                   no_input=True)
        _, other, _ = self.start(reports=[report(self.prerequisites(["codex"]), OFFER)],
                                 no_input=True)

        confirm = re.compile(r"confirm: pull_request@[0-9a-f]{12}")
        self.assertEqual(confirm.findall(output(without)), confirm.findall(output(other)))
        self.assertEqual(1, len(confirm.findall(output(other))))

    def test_names_are_saved_in_tool_order_without_duplicates(self):
        _, env, _ = self.start(agents="codex,claude,claude", no_input=True)

        self.assertEqual("claude,codex", self.saved_tools())
        self.assertIn("Coding agents: claude, codex (saved", output(env))

    def test_an_unknown_name_an_empty_value_or_an_empty_item_exits_two_before_any_read(self):
        for value in ("claud", "", "claude,", ",", "claude,,codex", "all", "claude copilot"):
            with self.subTest(value=value):
                def unread():
                    raise AssertionError("the report was read")

                env = self.env(actions={"pull_request": StubAction()})
                env.report = unread

                code = bootstrap_start.run_start(env, arguments(agents=value, no_input=True))

                self.assertEqual(2, code)
                self.assertNothingSavedOrSynced()
                self.assertEqual([], self.github.gh_calls())
                self.assertEqual([], progress(env))
                self.assertEqual("", output(env))
                for name in ("claude", "copilot", "codex"):
                    self.assertIn(name, problems(env))
                self.assertIn("--agents", problems(env))

    def test_the_option_works_in_a_terminal_without_asking(self):
        prompt = prompter("n")  # only the step's own prompt

        code, env, _ = self.start(agents="claude", is_tty=True, prompt=prompt)

        self.assertEqual(1, code)
        self.assertEqual(["Proceed? [y/N] "], prompt.asked)
        self.assertSavedAndSynced("claude")
        self.assertNotIn("Which coding agents", env.menu)

    def test_the_option_runs_before_a_confirmed_step_and_the_run_continues(self):
        stub = StubAction()
        digest = digest_of(self.env(actions={"pull_request": stub}), OFFER)
        reports = [report(self.prerequisites(), OFFER),
                   report(self.prerequisites(), done("pull_request"))]

        code, env, _ = self.start(reports=reports, stub=stub, agents="claude,copilot",
                                  no_input=True, confirm=f"pull_request@{digest}")

        self.assertEqual(0, code)
        self.assertEqual([None], stub.performed)
        self.assertSavedAndSynced("claude,copilot")
        self.assertEqual(self.CHOSEN, output(env).splitlines()[0])
        self.assertIn("Done: pull_request", output(env))

    def test_a_failing_sync_exits_two_with_its_message_and_shows_no_preview(self):
        self.scripts.stderr, self.scripts.returncode = "sync broke", 1

        code, env, _ = self.start(agents="claude", no_input=True)

        self.assertEqual(2, code)
        self.assertIn("sync broke", problems(env))
        self.assertNotIn("Next step", output(env))
        self.assertNotIn("Coding agents:", output(env))

    def test_a_failing_sync_reports_what_it_printed_on_stdout(self):
        self.scripts.stdout = "::error::agent-definitions/x.md is broken\x1b[2J"
        self.scripts.returncode = 1

        code, env, _ = self.start(agents="claude", no_input=True)

        self.assertEqual(2, code)
        self.assertIn("::error::agent-definitions/x.md is broken", problems(env))
        self.assertNotIn("\x1b", problems(env))

    def test_a_malformed_confirm_with_agents_exits_two_before_anything_runs(self):
        def unread():
            raise AssertionError("the report was read")

        env = self.env(actions={"pull_request": StubAction()})
        env.report = unread

        code = bootstrap_start.run_start(
            env, arguments(agents="claude", confirm="garbage", no_input=True))

        self.assertEqual(2, code)
        self.assertNothingSavedOrSynced()
        self.assertEqual([], self.github.gh_calls())
        self.assertEqual([], progress(env))
        self.assertIn("--confirm takes", problems(env))

    def test_a_failing_save_exits_two_and_does_not_sync(self):
        self.repository.write(".git/config.lock", "")  # Git then refuses to change the config

        code, env, _ = self.start(agents="claude", no_input=True)

        self.assertEqual(2, code)
        self.assertIn("could not lock config file", problems(env))
        self.assertNothingSavedOrSynced()

    def test_an_interactive_run_asks_once_and_enter_saves_all_three_then_reads_again(self):
        prompt = prompter("", "n")

        code, env, _ = self.start(is_tty=True, prompt=prompt)

        self.assertEqual(1, code)
        self.assertEqual(["Choice [Enter keeps current]: ", "Proceed? [y/N] "], prompt.asked)
        self.assertIn("Which coding agents do you use?", env.menu)
        self.assertSavedAndSynced("claude,copilot,codex")
        self.assertIn("Coding agents: claude, copilot, codex (saved in git config "
                      "agent-setup.tools).", output(env))
        self.assertIn(self.RERUN, output(env))
        self.assertEqual(["Reading the repository and GitHub state…",
                          "Generating the agent files…",
                          "Reading the repository and GitHub state…"], progress(env))

    def test_an_answer_picks_the_tools_named(self):
        _, env, _ = self.start(is_tty=True, prompt=prompter("2, 1", "n"))

        self.assertEqual("claude,copilot", self.saved_tools())

    def test_it_asks_only_in_the_first_report_of_the_run(self):
        prompt = prompter("", "n")
        later = [report(self.prerequisites(), OFFER)] * 3  # still unset after the save

        code, env, _ = self.start(reports=later, is_tty=True, prompt=prompt)

        self.assertEqual(1, code)
        self.assertEqual(2, len(prompt.asked))
        self.assertSavedAndSynced("claude,copilot,codex")

    def test_it_does_not_ask_when_a_choice_is_saved_or_not_interactive_or_guided(self):
        saved = [report(self.prerequisites(["claude"]), OFFER)]
        cases = {
            "saved": dict(reports=saved, is_tty=True, prompt=prompter("n")),
            "no input": dict(is_tty=True, no_input=True),
            "no terminal": dict(is_tty=False),
        }
        for name, options in cases.items():
            with self.subTest(case=name):
                code, env, _ = self.start(**options)

                self.assertNotIn("Which coding agents", env.menu)
                self.assertNothingSavedOrSynced()

        stub = StubAction()
        digest = digest_of(self.env(actions={"pull_request": stub}), OFFER)
        with self.subTest(case="guided"):
            code, env, _ = self.start(
                reports=[report(self.prerequisites(), OFFER)] * 2, is_tty=True, stub=stub,
                guided=True, confirm=f"pull_request@{digest}")

            self.assertEqual(0, code)
            self.assertNothingSavedOrSynced()

    def test_without_a_choice_key_in_the_report_nothing_is_asked(self):
        no_key = [report(step("prerequisites", "done"), OFFER)]

        code, env, _ = self.start(reports=no_key, is_tty=True, prompt=prompter("n"))

        self.assertNothingSavedOrSynced()
        self.assertNotIn("Which coding agents", env.menu)

    def test_a_terminal_confirm_run_asks_after_the_confirmed_step(self):
        stub = StubAction()
        digest = digest_of(self.env(actions={"pull_request": stub}), OFFER)
        order = []

        def prompt(text):
            order.append(("asked", len(stub.performed)))
            return ""

        reports = [report(self.prerequisites(), OFFER),
                   report(self.prerequisites(), done("pull_request")),
                   report(self.prerequisites(["claude", "copilot", "codex"]),
                          done("pull_request"))]

        code, env, _ = self.start(reports=reports, stub=stub, is_tty=True, prompt=prompt,
                                  confirm=f"pull_request@{digest}")

        self.assertEqual(0, code)
        self.assertEqual([("asked", 1)], order)  # once, and after the step was performed
        self.assertSavedAndSynced("claude,copilot,codex")

    def test_end_of_input_at_the_question_stops_with_nothing_saved(self):
        def eof(text):
            raise EOFError

        code, env, _ = self.start(is_tty=True, prompt=eof)

        self.assertEqual(1, code)
        self.assertIn("Cancelled; nothing changed.", env.menu)
        self.assertNothingSavedOrSynced()
        self.assertNotIn("Next step", output(env))

    def test_an_interrupt_at_the_question_exits_130_with_nothing_saved(self):
        def interrupt_prompt(text):
            raise KeyboardInterrupt

        env = self.env(reports=self.reports(), actions={"pull_request": StubAction()},
                       is_tty=True, prompt=interrupt_prompt)
        stdout = io.StringIO()
        try:
            with contextlib.redirect_stdout(stdout):
                code = bootstrap_start.run_cli(env, [])
        except KeyboardInterrupt:
            self.fail("the interrupt escaped run_cli")

        self.assertEqual(130, code)
        self.assertIn("Interrupted.", env.err_buffer.getvalue())
        self.assertNothingSavedOrSynced()

    def test_a_later_report_without_a_choice_never_asks_mid_run(self):
        stub = StubAction()
        for first in (self.prerequisites(["claude"]), step("prerequisites", "done")):
            with self.subTest(first=first):
                prompt = prompter("y")
                reports = [report(first, OFFER), report(first, OFFER),
                           report(self.prerequisites(None), done("pull_request"))]

                code, env, _ = self.start(reports=reports, stub=StubAction(), is_tty=True,
                                          prompt=prompt)

                self.assertEqual(0, code)
                self.assertNotIn("Which coding agents", env.menu)
                self.assertNothingSavedOrSynced()

    def test_the_option_is_parsed_and_an_abbreviation_is_not_accepted(self):
        self.assertEqual("claude,codex",
                         bootstrap_start.parse_arguments(["--agents", "claude,codex"]).agents)
        self.assertIsNone(bootstrap_start.parse_arguments([]).agents)
        for abbreviated in ("--agent", "--agen"):
            with self.subTest(option=abbreviated):
                with self.assertRaises(ValueError):
                    bootstrap_start.parse_arguments([abbreviated, "claude"])


def real_three_entry_dry_run():
    """The stdout of the real `sync_roadmap_issues.py` dry run (board included) for a three-entry
    roadmap against `fake_github`, so the fixture can never drift from the script's wording."""
    import test_sync_roadmap_issues as sync_tests

    class Driver(sync_tests.RoadmapIssueSyncTest):
        def runTest(self):
            pass

    driver = Driver()
    driver.setUp()
    try:
        driver.write_roadmap(
            sync_tests.roadmap_entry("001", "First")
            + sync_tests.roadmap_entry("002", "Second", depends="001")
            + sync_tests.roadmap_entry("003", "Third"))
        code, text = driver.run_sync(skip_project=False)
    finally:
        driver.doCleanups()
    assert code == 0, code
    return text


@functools.cache
def three_entries():
    """A real dry run, built on first use, plus one `[skip]` line (a blocked entry needs a
    fixture the roadmap check rejects), which the summary must keep."""
    return real_three_entry_dry_run() + "[skip] 004: blocked by 003\n"

SENTENCE = ("Will start the sync-roadmap-issues.yml workflow on GitHub with apply=true and "
            "follow the run.")


class FirstSyncSummaryTest(FirstSyncStartTestCase):
    """The `first_sync` preview is a summary of the dry run (FR-007, research D19)."""

    def preview(self, output=None, **options):
        self.scripts.stdout = three_entries() if output is None else output
        code, env = self.start(arguments(no_input=True, **options))
        self.assertEqual(3, code, problems(env))
        return env

    def digest(self, env):
        return re.search(r"confirm: first_sync@([0-9a-f]{12})", output(env)).group(1)

    def test_the_fixture_is_a_real_dry_run(self):
        for line in ("[dry-run] create Feature: 001 First",
                     "[dry-run] make provisional Phase 1 for 001 a sub-issue of its epic",
                     "[dry-run] add the roadmap Epic for 001 to project example-org/123",
                     "[dry-run] add planning issues for 001 to project example-org/123",
                     "[dry-run] add provisional Phase 1 for 001 to project example-org/123 "
                     "as Planned",
                     "[dry-run] set Roadmap order for 001 roadmap Epic to 1"):
            self.assertIn(line, three_entries().splitlines())

    def test_the_summary_counts_the_dry_run_lines_by_kind(self):
        lines = output(self.preview()).splitlines()

        start = lines.index("Repository: acme/widgets")
        self.assertEqual(
            ["Repository: acme/widgets", "",
             "Will create 9 issues (3 Feature, 3 SPEC, 3 Phase 1)",
             "6 sub-issue links", "9 board items", "12 other changes",
             "Roadmap issue sync (dry run; 3 entries)", "[skip] 004: blocked by 003",
             SENTENCE], lines[start:start + 9])

    def test_a_label_to_create_is_an_other_change_not_an_issue(self):
        summary, _ = bootstrap_start_first_sync.summarize_dry_run([
            "[dry-run] create label status: planned",
            "[dry-run] create Feature: 001 Example",
        ])

        self.assertEqual(["Will create 1 issue (1 Feature)", "1 other change"], summary)

    def test_the_copied_dry_run_is_not_in_the_preview_by_default(self):
        shown = output(self.preview())

        self.assertNotIn("[dry-run]", shown)
        self.assertNotIn("create Feature: 001", shown)

    def test_full_dry_run_adds_the_escaped_dry_run_under_the_summary(self):
        noisy = three_entries() + "[dry-run] odd \x1b[2J title\r\n"

        shown = output(self.preview(noisy, full_dry_run=True))

        self.assertIn("13 other changes", shown)
        self.assertLess(shown.index("6 sub-issue links"),
                        shown.index("[dry-run] create Feature: 001"))
        self.assertIn("[dry-run] add the roadmap Epic for 003 to project example-org/123", shown)
        self.assertLess(shown.index("[dry-run] add the roadmap Epic for 003"),
                        shown.index(SENTENCE))
        self.assertNotIn("\x1b", shown)
        self.assertNotIn("\r", shown)
        self.assertEqual(1, shown.count("[skip] 004: blocked by 003"))

    def test_the_digest_is_the_same_with_and_without_the_flag(self):
        plain = self.digest(self.preview())
        full = self.digest(self.preview(full_dry_run=True))

        self.assertEqual(plain, full)

    def test_the_digest_changes_when_any_dry_run_line_changes(self):
        base = self.digest(self.preview())
        for old, new in (("create Feature: 001 First", "create Feature: 001 Firsts"),
                         ("add planning issues for 002", "add planning issues for 003"),
                         ("[skip] 004: blocked by 003", "[skip] 004: blocked by 002")):
            with self.subTest(line=old):
                self.assertNotEqual(base, self.digest(self.preview(
                    three_entries().replace(old, new))))

    def test_a_line_that_is_neither_created_nor_linked_nor_added_counts_as_other(self):
        shown = output(self.preview("[dry-run] close #3 as not planned (x)\n"))

        self.assertIn("1 other change\n", shown)
        self.assertNotIn("Will create", shown)

    def test_one_of_each_is_singular(self):
        shown = output(self.preview(
            "[dry-run] create Feature: 001 First\n"
            "[dry-run] make provisional Phase 1 for 001 a sub-issue of its epic\n"
            "[dry-run] add the roadmap Epic for 001 to project o/3\n"
            "[dry-run] set Roadmap order for 001 roadmap Epic to 1\n"))

        for line in ("Will create 1 issue (1 Feature)", "1 sub-issue link", "1 board item",
                     "1 other change"):
            self.assertIn(line + "\n", shown)

    def test_a_title_without_a_colon_is_its_own_kind(self):
        shown = output(self.preview("[dry-run] create Epic 001\n"))

        self.assertIn("Will create 1 issue (1 other)", shown)

    def test_the_confirming_command_carries_the_flag_only_when_it_was_given(self):
        without = output(self.preview())
        given = output(self.preview(full_dry_run=True))

        self.assertNotIn("--full-dry-run", without)
        command = re.search(r"To do it, run:\n(.*)\n", given).group(1)
        self.assertRegex(command, r"^python3 scripts/bootstrap\.py start --no-input "
                                  r"--confirm first_sync@[0-9a-f]{12} --full-dry-run$")

    def test_the_flag_is_accepted_with_confirm_and_applies(self):
        digest = self.digest(self.preview())

        code, env = self.start(arguments(
            no_input=True, confirm=f"first_sync@{digest}", full_dry_run=True))

        self.assertEqual(0, code, problems(env))
        self.assertEqual(1, len(self.github.gh_calls("workflow", "run")))

    def test_a_failing_dry_run_prints_in_full_and_offers_no_apply(self):
        self.fail_dry_run(three_entries(), "gh: boom", code=3)

        code, env = self.start(arguments(no_input=True))

        self.assertEqual(1, code)
        self.assertIn("[dry-run] create Feature: 001 First", output(env))
        self.assertNotIn("Will create", output(env))
        self.assertNotIn("confirm:", output(env))
        self.assertNotIn("To do it, run:", output(env))

    def test_the_option_is_parsed(self):
        self.assertTrue(bootstrap_start.parse_arguments(["--full-dry-run"]).full_dry_run)
        self.assertFalse(bootstrap_start.parse_arguments([]).full_dry_run)


class GhTimeoutHelperTest(unittest.TestCase):
    """`is_gh_timeout` tells a `gh` call that ran out of time from every other failure."""

    def test_a_timed_out_call_without_what_is_a_timeout(self):
        error = gh_git.command_timed_out("gh", ("run", "view", "1"), None, 5)

        self.assertTrue(bootstrap_start_first_sync.is_gh_timeout(error))

    def test_a_timed_out_call_with_what_is_a_timeout(self):
        error = gh_git.command_timed_out("gh", ("run", "view", "1"), "the sync run", 5)

        self.assertTrue(bootstrap_start_first_sync.is_gh_timeout(error))

    def test_a_gh_that_cannot_start_is_not_a_timeout(self):
        error = fake_github.scripted_command_error("cannot run gh: not found", returncode=None)

        self.assertFalse(bootstrap_start_first_sync.is_gh_timeout(error))

    def test_a_failed_call_that_mentions_timed_out_is_not_a_timeout(self):
        error = gh_git.command_failed(
            "gh", ("run", "view", "1"), None,
            gh_git.Result(1, "", "gh: connection failed: timed out after 30s"))

        self.assertFalse(bootstrap_start_first_sync.is_gh_timeout(error))


class PythonScriptRunTest(unittest.TestCase):
    """`run_python_script` starts the toolkit's own `python3` scripts and keeps both streams."""

    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.root, True)
        (self.root / "script.py").write_text(
            "import os, sys\nprint(os.getcwd())\nsys.stderr.write('warned')\n"
            "sys.exit(int(sys.argv[1]))\n")

    def test_a_script_runs_in_the_given_directory_and_keeps_both_streams(self):
        done = bootstrap_repository_reads.run_python_script(["python3", "script.py", "0"], self.root)

        self.assertEqual(0, done.returncode)
        self.assertEqual(os.path.realpath(self.root), os.path.realpath(done.stdout.strip()))
        self.assertEqual("warned", done.stderr)

    def test_a_failing_script_returns_its_exit_code_without_check(self):
        done = bootstrap_repository_reads.run_python_script(["python3", "script.py", "3"], self.root)

        self.assertEqual(3, done.returncode)
        self.assertEqual("warned", done.stderr)

    def test_an_unchecked_run_masks_tokens_in_both_returned_streams(self):
        (self.root / "token.py").write_text(
            "import sys\nvalue = 'ghp_' + 'a' * 36\n"
            "sys.stdout.write('out ' + value)\nsys.stderr.write('err ' + value)\n")

        done = bootstrap_repository_reads.run_python_script(["python3", "token.py"], self.root)

        self.assertEqual("out ***", done.stdout)
        self.assertEqual("err ***", done.stderr)

    def test_a_failing_script_raises_with_its_stderr_and_stdout_when_checked(self):
        with self.assertRaises(gh_git.CommandError) as raised:
            bootstrap_repository_reads.run_python_script(
                ["python3", "script.py", "3"], self.root, check=True)

        self.assertEqual("python3 script.py 3 failed: warned", str(raised.exception))
        self.assertEqual(3, raised.exception.returncode)
        self.assertIn(os.path.basename(self.root), raised.exception.stdout)

    def test_a_failing_silent_script_is_named_in_the_error(self):
        (self.root / "silent.py").write_text("raise SystemExit(1)\n")

        with self.assertRaises(gh_git.CommandError) as raised:
            bootstrap_repository_reads.run_python_script(["python3", "silent.py"], self.root, check=True)

        self.assertEqual("python3 silent.py failed: exit 1", str(raised.exception))

    def test_a_program_that_cannot_start_raises_a_cannot_run_error(self):
        with self.assertRaises(gh_git.CommandError) as raised:
            bootstrap_repository_reads.run_python_script(["not-a-program-xyz", "a.py"], self.root)

        self.assertIn("cannot run not-a-program-xyz", str(raised.exception))
        self.assertIsNone(raised.exception.returncode)


class GhCallOptionsTest(RepositoryStartTestCase):
    """The options `start` gives its `gh` calls (FR-003, FR-016; clarify Q5)."""

    def follow(self):
        """Perform the first sync and follow its run; (env, its result)."""
        clock = FakeClock()
        env = self.env()
        env.clock, env.sleep = clock.time, clock.sleep
        action = bootstrap_start_session.STEP_ACTIONS[FIRST_SYNC]
        return env, action.perform(env, step(FIRST_SYNC))

    def test_every_run_view_gets_a_timeout(self):
        self.follow()

        self.assertGreaterEqual(self.github.timeouts[("gh", "run", "view")], 1)

    def test_a_run_view_that_times_out_means_still_running(self):
        self.github.run_view_errors.append(
            gh_git.command_timed_out("gh", ("run", "view"), None, 1))

        _, result = self.follow()

        self.assertEqual("The sync run 4242 succeeded", result)
        self.assertEqual(2, len(self.github.gh_calls("run", "view")))

    def test_a_run_view_that_cannot_start_gh_stays_an_error(self):
        self.github.run_view_errors.append(fake_github.scripted_command_error(
            "cannot run gh: not found", returncode=None))

        with self.assertRaises(bootstrap_start_session.StepFailed) as raised:
            self.follow()

        self.assertIn("cannot run gh", str(raised.exception))

    def test_a_rate_limited_gh_call_says_so_on_stderr_and_retries(self):
        env = self.env()
        env.repo()  # read first, so the limit hits the branch tip read
        self.github.answer_rate_limit(1)
        err = io.StringIO()

        with contextlib.redirect_stderr(err):
            tip = bootstrap_start_preview.read_branch_tip(env, "main")

        self.assertEqual("tip000", tip)
        self.assertEqual("GitHub rate limit; waiting 60s before retry 1/5\n", err.getvalue())

    def test_issue_develop_is_not_retried_and_runs_in_the_repository_root(self):
        env = self.env()
        env.default_branch = "main"
        env.repo()  # read first, so the limit hits the develop call
        self.github.answer_rate_limit(1)

        with self.assertRaises(gh_git.CommandError):
            bootstrap_start_session.STEP_ACTIONS[ISSUE_STEP].perform(
                env, step(ISSUE_STEP), {"number": 7, "branch": None})

        self.assertEqual(1, len(self.github.gh_calls("issue", "develop")))
        self.assertEqual([], self.github.waits)
        self.assertEqual(self.repository.root, self.github.cwds[("gh", "issue", "develop")])


class NoWriteInARealRepositoryTest(RepositoryStartTestCase):
    """SC-003 over a repository with the bootstrap's files and its `origin`: both are the same
    before and after a preview or an unconfirmed run."""

    BRANCH = "7-chore-bootstrap"
    WITH_ORIGIN = True

    def setUp(self):
        super().setUp()
        for name in bootstrap_steps.BOOTSTRAP_FILES:
            self.repository.write(name, "x\n")
        self.github.branch_tips["main"] = self.repository.commit("the bootstrap files")
        self.repository.git("push", "origin", "main")

    def start(self, step_id, args, details=None, prompt=None, is_tty=False):
        target = step(step_id, details=details, action={
            "text": "Do it.", "command": None, "doc": "docs/x"})
        env = self.env(reports=[report(target)], actions=bootstrap_start_session.STEP_ACTIONS,
                       is_tty=is_tty, prompt=prompt)
        code = bootstrap_start.run_start(env, args)
        return code, "\n".join([output(env), problems(env)])

    def assert_nothing_written_before_confirmation(self, step_id, details=None):
        """Every unconfirmed run leaves the repository alone; the digest the preview printed."""
        before = self.repository.snapshot()

        code, shown = self.start(step_id, arguments(no_input=True), details)
        self.assertEqual(3, code, shown)
        digest = re.search(rf"confirm: {step_id}@([0-9a-f]{{12}})", shown).group(1)
        declined, _ = self.start(step_id, arguments(), details, prompt=prompter("n"),
                                 is_tty=True)
        wrong, _ = self.start(step_id, arguments(
            confirm=f"{step_id}@0123456789ab", no_input=True), details)

        self.assertEqual((1, 4), (declined, wrong))
        self.assertEqual(before, self.repository.snapshot())
        self.assertOnlyReadCalls()
        return digest

    def test_the_pull_request_step_writes_nothing_until_it_is_confirmed(self):
        self.repository.git("switch", "-c", self.BRANCH)
        self.repository.write("ROADMAP.md", "changed\n")

        digest = self.assert_nothing_written_before_confirmation(PULL_REQUEST)
        code, shown = self.start(PULL_REQUEST, arguments(
            confirm=f"{PULL_REQUEST}@{digest}", no_input=True))

        self.assertNotIn("failed", shown)
        self.assertEqual("CHORE: bootstrap the project", self.repository.git(
            "log", "-1", "--format=%s", self.BRANCH, cwd=self.repository.origin))
        self.assertEqual(1, len(self.github.gh_calls("pr", "create")))

    def test_the_bootstrap_issue_step_writes_nothing_until_it_is_confirmed(self):
        self.repository.git("push", "origin", f"main:{self.BRANCH}")
        details = {"candidates": [{"number": 7, "title": "A", "branch": self.BRANCH}]}

        digest = self.assert_nothing_written_before_confirmation(ISSUE_STEP, details)
        code, shown = self.start(ISSUE_STEP, arguments(
            confirm=f"{ISSUE_STEP}@{digest}", no_input=True), details)

        self.assertEqual(self.BRANCH, self.repository.git("branch", "--show-current"), shown)


class StreamsTest(RepositoryStartTestCase):
    """Progress goes to stdout, only errors to stderr (FR-010c, research D19)."""

    def default_env(self):
        return bootstrap_start_session.StartEnv(root=Path("."), remote_default=lambda: None)

    def test_the_default_progress_writes_a_plain_line_to_stdout_and_nothing_to_stderr(self):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            self.default_env().progress("Pushing the branch…")

        self.assertEqual("Pushing the branch…\n", out.getvalue())
        self.assertEqual("", err.getvalue())

    def test_the_default_error_line_flushes_stdout_first_and_goes_to_stderr(self):
        events = []

        class Stream(io.StringIO):
            def __init__(self, name):
                super().__init__()
                self.name = name

            def flush(self):
                events.append(f"flush {self.name}")

            def write(self, text):
                if text.strip():
                    events.append(f"write {self.name}")
                return super().write(text)

        out, err = Stream("stdout"), Stream("stderr")
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            self.default_env().err("it failed")

        self.assertEqual("it failed\n", err.getvalue())
        self.assertEqual("", out.getvalue())
        self.assertLess(events.index("flush stdout"), events.index("write stderr"))

    def sync_start(self, *, stderr):
        """The unconfirmed `first_sync` run on the default tip, the dry run warning `stderr`."""
        self.repository.git("remote", "add", "origin", "https://github.com/acme/widgets.git")
        self.github.branch_tips["main"] = self.repository.head()
        self.stand_in_python(stdout="[dry-run] create Epic 001\n", stderr=stderr)
        env = self.env(reports=[report(step(FIRST_SYNC))],
                       actions={FIRST_SYNC: bootstrap_start_session.STEP_ACTIONS[FIRST_SYNC]})
        return bootstrap_start.run_start(env, arguments(no_input=True)), env

    def test_the_first_syncs_warnings_are_progress_lines_not_errors(self):
        code, env = self.sync_start(stderr="warning: one\nwarning: two\n")

        self.assertEqual(3, code)
        self.assertEqual(["warning: one", "warning: two"],
                         [line for line in progress(env) if line.startswith("warning")])
        self.assertEqual("", problems(env))

    def test_the_progress_lines_keep_their_order_around_the_warnings(self):
        _, env = self.sync_start(stderr="warning: one\n")

        self.assertEqual([bootstrap_start.READING, "warning: one"], progress(env))

    def test_a_failed_step_still_goes_to_stderr(self):
        stub = StubAction(fail=bootstrap_start_session.StepFailed("Bootstrap step pull_request failed: boom"))
        digest = digest_of(self.env(actions={"pull_request": stub}), OFFER)
        env = self.env(reports=[report(OFFER)], actions={"pull_request": stub})

        code = bootstrap_start.run_start(
            env, arguments(no_input=True, confirm=f"pull_request@{digest}"))

        self.assertEqual(2, code)
        self.assertIn("Bootstrap step pull_request failed: boom", problems(env))
        self.assertNotIn("boom", output(env) + "".join(progress(env)))

    def test_a_usage_error_goes_to_stderr_not_stdout(self):
        env = self.env(reports=[ALL_DONE])

        self.assertEqual(2, bootstrap_start.run_cli(env, ["--confirm", "bare"]))
        self.assertIn("--confirm", problems(env))
        self.assertEqual("", output(env))


BIDI, LRM, ZWSP, BOM = chr(0x202E), chr(0x200E), chr(0x200B), chr(0xFEFF)
UNSAFE = (f"a{BIDI}b", f"a{LRM}b", f"a{ZWSP}b", f"a{BOM}b", "a\x1b[2Kb", "a\x85b", "a" + chr(0x2028) + "b")
UNSAFE_SHOWN = ("a\\u202eb", "a\\u200eb", "a\\u200bb", "a\\ufeffb", "a\\x1b[2Kb", "a\\x85b",
                "a\\u2028b")


class SharedEscapingTest(RepositoryStartTestCase):
    """Every printed text `start` does not control goes through `display_text.printable_text`, once."""

    def assertSafe(self, text, shown):
        self.assertFalse(raw_unsafe(text), repr(text))
        self.assertIn(shown, text)

    def test_start_reads_the_unescaped_report_and_escapes_once_where_it_prints(self):
        # `escape_report` belongs to `check --json` alone: the report `start` works from holds the
        # raw text, so printing it escapes it once (an escaped report would be escaped twice).
        raw = {"title": f"a{BIDI}b\\", "text": f"x{LRM}"}
        hostile = report(step("constitution", performable=False,
                              title=raw["title"], action={"text": raw["text"], "command": None,
                                                          "doc": None}))
        env = self.env(reports=[hostile])
        # the reader `StartEnv` installs when none is given: it goes through `build_report`
        env.report = lambda: bootstrap_report.build_report(
            env.root, env.remote_default, env.push_remote_default)

        with mock.patch.object(bootstrap_report, "build_report", lambda *args: hostile):
            self.assertEqual(raw["title"], env.report()["steps"][0]["title"])
            bootstrap_start.run_start(env, arguments(no_input=True))

        shown = output(env)
        self.assertEqual(1, shown.count("a\\u202eb\\\\"))
        self.assertIn("x\\u200e", shown)
        self.assertFalse(raw_unsafe(shown), repr(shown))
        self.assertEqual(raw["title"], hostile["steps"][0]["title"])

    def test_confirm_and_agents_usage_errors_are_escaped_exactly_once(self):
        for option, value, expected in (
                ("--confirm", f"a{BIDI}b\\", f"(got 'a\\u202eb\\\\')"),
                ("--agents", f"a{BIDI}b\\", f"(got 'a\\u202eb\\\\')")):
            with self.subTest(option=option):
                env = self.env()

                code = bootstrap_start.run_cli(env, [option, value])

                self.assertEqual(2, code)
                self.assertTrue(problems(env).strip().endswith(expected), problems(env))

    def test_an_init_flag_with_a_lone_surrogate_is_left_out_of_a_command(self):
        env = self.env()
        env.args = arguments(name="a" + chr(0xDC80), owner="plain")

        flags = bootstrap_start._init_flags(env)

        self.assertEqual(["--owner plain"], flags)

    def test_every_start_module_escapes_with_the_shared_functions(self):
        checked = set()
        for path in sorted(Path(bootstrap_start.__file__).parent.glob("bootstrap_start*.py")):
            module = importlib.import_module(path.stem)
            for name in ("printable_text", "printable_lines"):
                if hasattr(module, name):
                    with self.subTest(module=path.stem, name=name):
                        self.assertIs(getattr(display_text, name), getattr(module, name))
                    checked.add(name)
        self.assertEqual({"printable_text", "printable_lines"}, checked)

    def test_a_line_feed_in_a_usage_error_gives_one_line_escaped_once(self):
        for argv, expected in (
                (["--issue", "a\nb\\"],
                 "bootstrap start failed: Invalid arguments: argument --issue: invalid int value: "
                 "'a\\nb\\\\'\n"),
                (["--bogus\nApplied 3 change(s)."],
                 "bootstrap start failed: Invalid arguments: unrecognized arguments: "
                 "--bogus\\nApplied 3 change(s).\n")):
            with self.subTest(argv=argv):
                env = self.env()

                code = bootstrap_start.run_cli(env, argv)

                self.assertEqual(2, code)
                self.assertEqual(expected, problems(env))

    def test_the_title_and_a_candidate_title_are_escaped_for_every_unsafe_character(self):
        env = self.env(actions={ISSUE_STEP: StubAction()})
        for raw, shown in zip(UNSAFE, UNSAFE_SHOWN):
            with self.subTest(raw=raw):
                block = bootstrap_start_preview.preview_block(
                    env, step(ISSUE_STEP, title=raw), {"number": 3, "title": raw, "branch": raw})

                self.assertEqual(3, block.count(shown))
                self.assertSafe(block, shown)

    def test_a_backslash_is_doubled_so_an_escape_cannot_be_faked(self):
        env = self.env(actions={"pull_request": StubAction()})

        block = bootstrap_start_preview.preview_block(env, step(title="a\\u202eb"))

        self.assertIn("Step pull_request: a\\\\u202eb", block)

    def test_a_failed_command_is_shown_escaped_once(self):
        for raw, shown in zip(UNSAFE, UNSAFE_SHOWN):
            with self.subTest(raw=raw):
                stub = StubAction(fail=fake_github.scripted_command_error(f"gh said {raw}", returncode=1))
                env = self.env(actions={"pull_request": stub})

                code = bootstrap_start._perform(env, step(), None)

                self.assertEqual(2, code)
                self.assertSafe(problems(env), f"Bootstrap step pull_request failed: gh said {shown}")

    def test_a_step_failure_message_is_shown_escaped_once(self):
        for raw, shown in zip(UNSAFE, UNSAFE_SHOWN):
            with self.subTest(raw=raw):
                stub = StubAction(fail=bootstrap_start_session.StepFailed(f"x failed: {raw}"))
                env = self.env(actions={"pull_request": stub})

                code = bootstrap_start._perform(env, step(), None)

                self.assertEqual(2, code)
                self.assertSafe(problems(env), f"x failed: {shown}")

    def test_a_multi_line_failure_keeps_its_line_breaks(self):
        stub = StubAction(fail=bootstrap_start_session.StepFailed(f"one {BIDI}\ntwo"))
        env = self.env(actions={"pull_request": stub})

        bootstrap_start._perform(env, step(), None)

        self.assertEqual("one \\u202e\ntwo\n", problems(env))

    def test_a_usage_error_and_an_unexpected_error_are_escaped(self):
        env = self.env()

        code = bootstrap_start.run_cli(env, ["--issue", BIDI])

        self.assertEqual(2, code)
        self.assertEqual("bootstrap start failed: Invalid arguments: argument --issue: invalid int "
                         "value: '\\u202e'\n", problems(env))
        env = self.env()
        with mock.patch.object(bootstrap_start, "run_cli", side_effect=RuntimeError(f"x{BIDI}")):
            with mock.patch.object(bootstrap_start, "StartEnv", return_value=env):
                bootstrap_start.run_bootstrap_start([], root=".")
        self.assertSafe(problems(env), "bootstrap start failed: x\\u202e")

    def test_a_stop_reason_is_escaped_once_and_an_unsafe_command_is_left_out(self):
        for raw, shown in zip(UNSAFE, UNSAFE_SHOWN):
            with self.subTest(raw=raw):
                class Stopping(StubAction):
                    def stop(self, env, step_dict):
                        return {"title": f"t {raw} \\", "text": f"x {raw}",
                                "command": f"git mv -- {shlex.quote(raw)} y"}

                env = self.env(actions={"pull_request": Stopping()})

                self.assertEqual(1, bootstrap_start._blocked(env, step()))

                self.assertSafe(output(env), f"Stopped at pull_request: t {shown} \\\\")
                self.assertIn(f"x {shown}", output(env))
                self.assertNotIn("Command:", output(env))
                self.assertIn("cannot be shown safely", output(env))

    def test_a_safe_command_is_shown_exactly_as_it_is(self):
        class Stopping(StubAction):
            def stop(self, env, step_dict):
                return {"title": "t", "text": "x", "command": "git mv -- 'a\\b' y"}

        env = self.env(actions={"pull_request": Stopping()})

        bootstrap_start._blocked(env, step())

        self.assertIn("  Command: git mv -- 'a\\b' y", output(env))

    def test_an_action_command_with_an_unsafe_character_is_left_out(self):
        unsafe = step("constitution", performable=False,
                      action={"text": f"do {BIDI}", "command": f"gh x {BIDI}", "doc": None})
        env = self.env(reports=[report(unsafe)])

        bootstrap_start.run_start(env, arguments(no_input=True))

        self.assertNotIn("Command:", output(env))
        self.assertIn("do \\u202e", output(env))
        self.assertFalse(raw_unsafe(output(env)))

    def test_the_repository_mismatch_printed_by_explain_is_escaped(self):
        action = bootstrap_start_session.STEP_ACTIONS["first_sync"]
        other = {"title": f"origin {BIDI} differs", "text": f"fix {LRM}",
                 "command": f"gh repo set-default {BIDI}x"}
        env = self.env()

        with mock.patch.object(type(action), "_other_repository", return_value=other):
            action.explain(env, step("first_sync"))

        self.assertFalse(raw_unsafe(output(env)))
        self.assertIn("origin \\u202e differs", output(env))
        self.assertIn("  fix \\u200e", output(env))
        self.assertNotIn("gh repo set-default", output(env))

    def test_the_ruleset_warning_line_is_escaped(self):
        action = bootstrap_start_session.STEP_ACTIONS[PROJECT_CONTEXT]
        env = self.env()
        env.session[PROJECT_CONTEXT] = {"name": "N", "owner": "acme",
                                        "project_number": 1, "create_board": False,
                                        "required_approvals": 1, "agents": None}
        warned = step(PROJECT_CONTEXT, details={"ruleset_warning": f"weak {BIDI} \\"})

        lines = action.preview(env, warned)

        self.assertIn("Ruleset warning: weak \\u202e \\\\", lines)

    def test_the_dry_run_lines_are_escaped_once(self):
        action = bootstrap_start_session.STEP_ACTIONS["first_sync"]
        self.stand_in_python(stdout=f"line {BIDI} a\\b\n", stderr=f"warn {BOM}\n")
        env = self.env()
        with mock.patch.object(bootstrap_settings_steps, "detect_board_credential",
                               return_value=SimpleNamespace(state="done", title="")):
            lines = action.preview(env, step("first_sync"))

        self.assertIn("line \\u202e a\\\\b", lines)
        # the sync's warnings are progress lines on stdout (D19), escaped once
        self.assertIn("warn \\ufeff", progress(env))
        self.assertEqual("", problems(env))

    def test_a_failed_dry_run_is_shown_escaped_once(self):
        action = bootstrap_start_session.STEP_ACTIONS["first_sync"]
        self.stand_in_python(returncode=1, stdout=f"out {BIDI}\n", stderr=f"err {BOM} a\\b\n")
        env = self.env()
        with mock.patch.object(bootstrap_settings_steps, "detect_board_credential",
                               return_value=SimpleNamespace(state="done", title="")):
            with self.assertRaises(bootstrap_start_session.StepFailed) as raised:
                action.preview(env, step("first_sync"))

        self.assertEqual("out \\u202e\n", output(env))
        self.assertIn("err \ufeff a\\b", str(raised.exception))
        shown = display_text.printable_lines(str(raised.exception))
        self.assertIn("err \\ufeff a\\\\b", shown)

    def test_the_init_command_leaves_out_a_value_with_a_forbidden_character(self):
        env = self.env()
        env.args = arguments(name=f"a{BIDI}b", owner="acme")

        flags = bootstrap_start._init_flags(env)

        self.assertEqual(["--owner acme"], flags)

    def test_the_init_command_quotes_the_real_value(self):
        env = self.env()
        env.args = arguments(name='it\'s "$(x)"', owner="co\u00adop")

        flags = bootstrap_start._init_flags(env)

        self.assertEqual(["--name " + shlex.quote('it\'s "$(x)"'),
                          "--owner " + shlex.quote("co\u00adop")], flags)

    def test_there_is_no_dollar_quote_form_left(self):
        self.assertFalse(hasattr(bootstrap_start, "_shell_quote"))
        self.assertFalse(hasattr(bootstrap_start, "CONTROL_CHARACTERS"))


if __name__ == "__main__":
    unittest.main()
