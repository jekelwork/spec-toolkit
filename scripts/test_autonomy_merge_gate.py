"""Tests for autonomy_merge_gate.py: the default branch's merge script, the pinned merge in the
merge hook and the after-tool hook (spec 021 Phase 3).

A small stand-in for scripts/autonomy_merge.py on a temporary origin prints what it was given, so
these tests do not depend on the rules of the real one.
"""

import contextlib
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time
import unittest
from unittest import mock

SCRIPTS_FOLDER = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPTS_FOLDER))

import autonomy  # noqa: E402
import autonomy_hook_command  # noqa: E402
import autonomy_hooks  # noqa: E402
import autonomy_merge_gate  # noqa: E402
from test_autonomy import (  # noqa: E402
    EDITED_COPY_MESSAGE,
    CommandLineTestCase,
    TemporaryGitTestCase,
    context_with_max_mode,
)
from test_autonomy_hooks import (  # noqa: E402
    AGENTS,
    MARKER_SCRIPT,
    HookLoaderTestCase,
    fixture_text,
)

DROPPED_VARIABLES = (
    "GIT_DIR",
    "GIT_WORK_TREE",
    "GIT_COMMON_DIR",
    "GIT_INDEX_FILE",
    "GIT_OBJECT_DIRECTORY",
    "GIT_ALTERNATE_OBJECT_DIRECTORIES",
    "GIT_NAMESPACE",
    "GIT_CONFIG_PARAMETERS",
    "GIT_CONFIG_COUNT",
    "GIT_CONFIG_KEY_0",
    "GIT_CONFIG_VALUE_12",
    "GH_REPO",
)
KEPT_VARIABLES = ("GIT_SSH_COMMAND", "GIT_CONFIG_GLOBAL", "GIT_CONFIG_NOSYSTEM", "GH_TOKEN")


class MergeGateTestCase(TemporaryGitTestCase):
    def setUp(self):
        super().setUp()
        patcher = mock.patch.object(
            autonomy, "home_dir_from_password_database", return_value=self.home
        )
        patcher.start()
        self.addCleanup(patcher.stop)


class PersonGitEnvironmentTest(MergeGateTestCase):
    def test_variables_that_choose_a_repository_or_set_configuration_are_dropped(self):
        clone = self.make_clone_of_origin(context_with_max_mode("yolo"))
        variables = {name: "x" for name in (*DROPPED_VARIABLES, *KEPT_VARIABLES)}

        with mock.patch.dict(os.environ, {**variables, "GIT_TERMINAL_PROMPT": "1"}):
            environment = autonomy_merge_gate.person_git_environment(clone)

        self.assertEqual([name for name in DROPPED_VARIABLES if name in environment], [])
        self.assertEqual({name: environment[name] for name in KEPT_VARIABLES},
                         {name: "x" for name in KEPT_VARIABLES})
        self.assertEqual(environment["GIT_TERMINAL_PROMPT"], "0")

    def test_path_holds_no_folder_of_the_repository(self):
        clone = self.make_clone_of_origin(context_with_max_mode("yolo"))
        inside = clone / "bin"
        inside.mkdir()

        with mock.patch.dict(os.environ, {"PATH": f"{inside}{os.pathsep}{os.environ['PATH']}"}):
            environment = autonomy_merge_gate.person_git_environment(clone)

        self.assertNotIn(str(inside), environment["PATH"].split(os.pathsep))


class DueRecordsTest(MergeGateTestCase):
    def write(self, name, age_seconds=0):
        folder = self.root / "autonomy"
        folder.mkdir(exist_ok=True)
        record = folder / name
        record.write_text("{}", encoding="utf-8")
        age_record(record, age_seconds)
        return record

    def test_due_records_are_the_finished_one_and_those_left_behind(self):
        left_behind = self.write(f"4-{'b' * 40}.json", age_seconds=601)
        finished = self.write(f"5-{'a' * 40}.json")
        self.write(f"6-{'c' * 40}.json", age_seconds=590)
        self.write("notes.json", age_seconds=601)
        self.write(f"7-{'d' * 40}.txt", age_seconds=601)

        self.assertEqual(
            autonomy_merge_gate.due_records(self.root, f"5-{'a' * 40}"), [left_behind, finished]
        )
        self.assertEqual(autonomy_merge_gate.due_records(self.root), [left_behind])

    def test_a_folder_that_does_not_exist_holds_no_due_record(self):
        self.assertEqual(autonomy_merge_gate.due_records(self.root), [])


def age_record(record, seconds):
    """Sets the modification time of `record` `seconds` into the past."""
    modified = time.time() - seconds
    os.utime(record, (modified, modified))


# Stands in for scripts/autonomy_merge.py: it prints what it was given and can be told what to
# answer by STAND_IN_* variables.
STAND_IN_MERGE_SCRIPT = """
import json
import os
from pathlib import Path
import sys

VERSION = "first"
copy = Path(__file__).resolve().parent.parent
if os.environ.get("STAND_IN_LOG"):
    with open(os.environ["STAND_IN_LOG"], "a", encoding="utf-8") as log:
        log.write(" ".join(sys.argv[7:]) + "\\n")
print(os.environ.get("STAND_IN_STDOUT") or json.dumps({
    "version": VERSION,
    "argv": sys.argv[1:],
    "script": str(Path(__file__).resolve()),
    "settings": (copy / "project-context.toml").read_text(encoding="utf-8"),
    "definitions": sorted(p.name for p in (copy / "agent-definitions").glob("*")),
    "input": sys.stdin.read(),
    "git_dir": os.environ.get("GIT_DIR"),
}))
sys.stderr.write("stand-in stderr\\n")
sys.exit(int(os.environ.get("STAND_IN_EXIT", "0")))
"""


class MergeScriptTestCase(MergeGateTestCase):
    """A clone whose origin holds the gate and a stand-in merge script."""

    def setUp(self):
        super().setUp()
        self.clone = self.make_clone_of_origin(context_with_max_mode("yolo"))
        gate_text = (SCRIPTS_FOLDER / "autonomy_merge_gate.py").read_text(encoding="utf-8")
        self.publish({
            "scripts/autonomy_merge_gate.py": gate_text,
            "scripts/autonomy_merge.py": STAND_IN_MERGE_SCRIPT,
            "agent-definitions/code-reviewer.md": "review\n",
        })

    def publish(self, files, clone=None):
        """Commits `files` in `clone` and pushes them to the default branch of its origin."""
        clone = clone or self.clone
        for name, text in files.items():
            (clone / name).parent.mkdir(parents=True, exist_ok=True)
            (clone / name).write_text(text, encoding="utf-8")
            self.git(clone, "add", name)
        self.git(clone, "commit", "--quiet", "-m", "Publish")
        self.git(clone, "push", "--quiet", "origin", "HEAD")

    def tip(self):
        return self.git(self.clone, "rev-parse", "refs/remotes/origin/main")


class RunMergeScriptTest(MergeScriptTestCase):
    def run_script(self, *arguments, **options):
        result = autonomy_merge_gate.run_merge_script(self.clone, list(arguments), **options)
        return json.loads(result.stdout), result

    def test_the_script_gets_the_checkout_the_commit_the_ref_the_arguments_and_the_input(self):
        seen, result = self.run_script("record-review", "5", input_text="report\n")

        self.assertEqual(
            seen["argv"],
            ["--root", str(self.clone), "--commit", self.tip(), "--ref",
             "refs/remotes/origin/main", "record-review", "5"],
        )
        self.assertEqual(seen["input"], "report\n")
        self.assertEqual(seen["settings"], context_with_max_mode("yolo"))
        self.assertEqual(seen["definitions"], ["code-reviewer.md"])
        self.assertEqual((result.returncode, result.stderr), (0, "stand-in stderr\n"))

    def test_the_copy_is_the_commit_and_never_the_working_copy_or_another_branch(self):
        self.git(self.clone, "checkout", "--quiet", "-b", "pull-request")
        script = self.clone / "scripts" / "autonomy_merge.py"
        script.write_text('print("the pull request")\n', encoding="utf-8")
        self.git(self.clone, "commit", "--quiet", "-am", "Change the script")
        self.git(self.clone, "push", "--quiet", "origin", "HEAD")
        script.write_text('print("the working copy")\n', encoding="utf-8")

        seen, _result = self.run_script("audit")

        self.assertEqual(seen["version"], "first")
        self.assertFalse(Path(seen["script"]).is_relative_to(self.clone))
        self.assertFalse(Path(seen["script"]).exists(), "the extracted copy is removed")

    def test_fetch_takes_the_branch_and_not_a_tag_of_the_same_name(self):
        old_tip = self.tip()
        other = self.root / "other"
        self.git(self.root, "clone", "--quiet", str(self.root / "clone-origin.git"), str(other))
        self.git(other, "tag", "main", old_tip)
        self.git(other, "push", "--quiet", "origin", "refs/tags/main")
        newer = STAND_IN_MERGE_SCRIPT.replace('"first"', '"newer"')
        (other / "scripts" / "autonomy_merge.py").write_text(newer, encoding="utf-8")
        self.git(other, "commit", "--quiet", "-am", "Newer rules")
        self.git(other, "push", "--quiet", "origin", "HEAD:refs/heads/main")

        fetched, _result = self.run_script("can-merge", "5", fetch=True)

        self.assertEqual(fetched["version"], "newer")

    def test_fetch_runs_the_copy_of_the_fetched_tip(self):
        other = self.root / "other"
        self.git(self.root, "clone", "--quiet", str(self.root / "clone-origin.git"), str(other))
        newer = STAND_IN_MERGE_SCRIPT.replace('"first"', '"newer"')
        self.publish({"scripts/autonomy_merge.py": newer}, clone=other)
        old_tip = self.tip()

        unfetched, _result = self.run_script("audit")
        fetched, _result = self.run_script("can-merge", "5", fetch=True, commit=old_tip,
                                           ref="refs/remotes/origin/main")

        self.assertEqual((unfetched["version"], fetched["version"]), ("first", "newer"))
        self.assertNotEqual(self.tip(), old_tip)
        self.assertIn(self.tip(), fetched["argv"])

    def test_replace_objects_do_not_change_the_copy(self):
        blob = self.git(self.clone, "rev-parse", "origin/main:scripts/autonomy_merge.py")
        planted = self.root / "planted.py"
        planted.write_text('print("planted")\n', encoding="utf-8")
        replacement = self.git(self.clone, "hash-object", "-w", str(planted))
        self.git(self.clone, "replace", blob, replacement)

        seen, _result = self.run_script("audit")

        self.assertEqual(seen["version"], "first")

    def test_variables_that_choose_a_repository_do_not_reach_the_script(self):
        with mock.patch.dict(os.environ, {"GIT_DIR": str(self.root / "elsewhere")}):
            seen, _result = self.run_script("can-merge", "5", fetch=True)

        self.assertIsNone(seen["git_dir"])

    def test_a_missing_or_symbolic_ref_runs_nothing(self):
        self.git(self.clone, "symbolic-ref", "--delete", "refs/remotes/origin/HEAD")
        self.git(self.clone, "symbolic-ref", "refs/remotes/origin/main", "refs/heads/main")
        with self.assertRaisesRegex(autonomy_merge_gate.MergeScriptError, "symbolic ref"):
            autonomy_merge_gate.run_merge_script(self.clone, ["audit"])

        self.git(self.clone, "symbolic-ref", "--delete", "refs/remotes/origin/main")
        with self.assertRaisesRegex(autonomy_merge_gate.MergeScriptError, "does not exist"):
            autonomy_merge_gate.run_merge_script(self.clone, ["audit"])

    def test_a_failed_fetch_runs_nothing(self):
        self.git(self.clone, "remote", "set-url", "origin", str(self.root / "gone.git"))

        failed = "git fetch origin refs/heads/main"
        with self.assertRaisesRegex(autonomy_merge_gate.MergeScriptError, failed):
            autonomy_merge_gate.run_merge_script(self.clone, ["can-merge", "5"], fetch=True)

    def test_the_script_is_stopped_before_the_hooks_deadline(self):
        self.publish({"scripts/autonomy_merge.py": "import time\ntime.sleep(60)\n"})
        started = time.monotonic()

        with mock.patch.object(autonomy, "GIT_DEADLINE_MONOTONIC", started + 3):
            with self.assertRaisesRegex(autonomy_merge_gate.MergeScriptError, "deadline"):
                autonomy_merge_gate.run_merge_script(self.clone, ["audit"])
            self.assertEqual(autonomy.GIT_DEADLINE_MONOTONIC, started + 3)

        self.assertLess(time.monotonic() - started, 3)


class ByHandTestCase(MergeScriptTestCase, CommandLineTestCase):
    def run_by_hand(self, *arguments, input_text="", environment=(), **options):
        """Returns (exit code, standard output, standard error) of `autonomy.py <arguments>`."""
        errors = io.StringIO()
        stdin = mock.patch.object(sys, "stdin", io.StringIO(input_text))
        variables = mock.patch.dict(os.environ, dict(environment))
        with stdin, variables, contextlib.redirect_stderr(errors):
            exit_code, output = self.run_command(self.clone, *arguments, **options)
        return exit_code, output, errors.getvalue()


class ByHandCommandTest(ByHandTestCase):
    def test_the_commands_run_the_default_branchs_script_and_pass_the_streams_through(self):
        for arguments, expected_input in (
            (("record-review", "5"), "report\n"),
            (("can-merge", "5", "--json"), ""),
            (("audit",), ""),
        ):
            with self.subTest(command=arguments[0]):
                exit_code, output, errors = self.run_by_hand(*arguments, input_text="report\n")

                seen = json.loads(output)
                self.assertEqual((exit_code, errors), (0, "stand-in stderr\n"))
                self.assertEqual(seen["argv"][-len(arguments):], list(arguments))
                self.assertEqual(seen["input"], expected_input)

    def test_the_exit_code_of_the_script_is_passed_through(self):
        for code in ("1", "2"):
            with self.subTest(code=code):
                exit_code, _output, _errors = self.run_by_hand(
                    "can-merge", "5", environment={"STAND_IN_EXIT": code}
                )

                self.assertEqual(exit_code, int(code))

    def test_a_changed_own_copy_could_not_decide_and_runs_nothing(self):
        edited = self.make_edited_copy_of_script()
        for arguments in (("record-review", "5"), ("can-merge", "5"), ("audit",)):
            with self.subTest(command=arguments[0]):
                exit_code, output, errors = self.run_by_hand(*arguments, script_file=edited)

                self.assertEqual((exit_code, errors), (2, ""))
                self.assertIn(EDITED_COPY_MESSAGE, output)
                self.assertNotIn('"version"', output)

    def test_can_merge_json_that_could_not_decide_is_an_ask_answer(self):
        self.git(self.clone, "symbolic-ref", "--delete", "refs/remotes/origin/HEAD")
        self.git(self.clone, "update-ref", "-d", "refs/remotes/origin/main")

        exit_code, output, _errors = self.run_by_hand("can-merge", "5", "--json")

        document = json.loads(output)
        self.assertEqual(exit_code, 2)
        self.assertEqual((document["answer"], document["action"]), ("ask", "merge"))
        self.assertIn("does not exist", document["reasons"][0])

    def test_a_default_branch_without_the_gate_could_not_decide(self):
        self.git(self.clone, "rm", "--quiet", "scripts/autonomy_merge_gate.py")
        self.git(self.clone, "commit", "--quiet", "-m", "Remove the gate")
        self.git(self.clone, "push", "--quiet", "origin", "HEAD")

        exit_code, output, _errors = self.run_by_hand("audit")

        self.assertEqual(exit_code, 2)
        self.assertIn("cannot read scripts/autonomy_merge_gate.py", output)


class StatusSweepTest(ByHandTestCase):
    def write_record(self):
        folder = self.clone / ".git" / "autonomy"
        folder.mkdir(exist_ok=True)
        (folder / f"5-{'a' * 40}.json").write_text("{}", encoding="utf-8")

    def test_status_without_a_record_runs_no_audit(self):
        exit_code, _output, errors = self.run_by_hand("status")

        self.assertEqual((exit_code, errors), (0, ""))

    def test_status_with_a_record_runs_the_audit_to_standard_error(self):
        self.write_record()

        exit_code, output, errors = self.run_by_hand(
            "status", "--json", environment={"STAND_IN_EXIT": "2"}
        )

        self.assertEqual(exit_code, 0)
        self.assertEqual(json.loads(output)["action"], None)
        self.assertIn('"audit"', errors)

    def test_an_audit_that_cannot_run_leaves_the_status_answer(self):
        self.write_record()
        self.publish({"scripts/autonomy_merge_gate.py": "raise RuntimeError('broken gate')\n"})

        exit_code, output, errors = self.run_by_hand("status")

        self.assertEqual(exit_code, 0)
        self.assertTrue(output.startswith("Active mode: guarded"), output)
        self.assertIn("broken gate", errors)


HEAD_SHA = "a" * 40
REPOSITORY_FOLDER = SCRIPTS_FOLDER.parent
# Stands in for `gh`: it logs where it runs and what it was asked, and answers as GitHub would for
# `record-review`.
STAND_IN_GH = """
import json
import os
import sys

arguments = sys.argv[1:]
with open(os.environ["STAND_IN_GH_LOG"], "a", encoding="utf-8") as log:
    log.write(json.dumps({"folder": os.getcwd(), "arguments": arguments}) + "\\n")
if "POST" in arguments:
    print(json.dumps({"html_url": "https://example.invalid/comment/1"}))
elif any("/pulls/" in argument for argument in arguments):
    print(json.dumps({"head": {"sha": os.environ["STAND_IN_HEAD"]}}))
else:
    print(json.dumps({"full_name": "example-org/example"}))
"""


class RealMergeScriptTest(MergeGateTestCase):
    """The real scripts on a temporary origin, run as the gate runs them, with a stand-in `gh`."""

    def publish_default_branch(self):
        """Returns a clone whose origin holds this repository's scripts and agent definitions."""
        clone = self.make_clone_of_origin(context_with_max_mode("yolo"))
        for name in ("scripts", "agent-definitions"):
            shutil.copytree(REPOSITORY_FOLDER / name, clone / name, dirs_exist_ok=True,
                            ignore=shutil.ignore_patterns("__pycache__", "fixtures"))
        self.git(clone, "add", "scripts", "agent-definitions")
        self.git(clone, "commit", "--quiet", "-m", "Publish the scripts")
        self.git(clone, "push", "--quiet", "origin", "HEAD")
        return clone

    def put_stand_in_gh_on_path(self):
        """Returns (environment changes, log file) that make the stand-in the `gh` on PATH."""
        folder = self.root / "gh-bin"
        folder.mkdir()
        gh = folder / "gh"
        gh.write_text(f"#!{sys.executable}\n{STAND_IN_GH}", encoding="utf-8")
        gh.chmod(0o755)
        log = self.root / "gh-calls"
        variables = {
            "PATH": f"{folder}{os.pathsep}{os.environ['PATH']}",
            "STAND_IN_GH_LOG": str(log),
            "STAND_IN_HEAD": HEAD_SHA,
        }
        return variables, log

    def test_record_review_posts_from_the_copy_and_runs_gh_in_the_checkout(self):
        clone = self.publish_default_branch()
        # The URL only names the repository: record-review fetches nothing.
        self.git(clone, "remote", "set-url", "origin",
                 "https://example.invalid/example-org/example.git")
        variables, log = self.put_stand_in_gh_on_path()
        report = (f"Review counts: head={HEAD_SHA} critical=0 required=0 security=0 "
                  "auditor=no auditor_needed=no\n")

        with mock.patch.dict(os.environ, variables):
            # Set when a test imported gh_git; it would make the real script refuse any `gh`.
            os.environ.pop("GH_GIT_TEST", None)
            result = autonomy_merge_gate.run_merge_script(
                clone, ["record-review", "5"], input_text=report
            )

        self.assertEqual((result.returncode, result.stderr), (0, ""))
        self.assertIn("Posted the review proof on #5", result.stdout)
        calls = [json.loads(line) for line in log.read_text(encoding="utf-8").splitlines()]
        self.assertIn("POST", calls[-1]["arguments"])
        self.assertEqual({call["folder"] for call in calls}, {str(clone)})


# Stands for the record of an earlier allowed merge of the same pull request and head.
STALE_RECORD_TEXT = '{"answer": "allowed"}'
PINNED_MERGE = f"gh pr merge 5 --repo example-org/example --merge --match-head-commit {HEAD_SHA}"
ALLOWED_VERDICT = {
    "answer": "allowed",
    "action": "merge",
    "reasons": [],
    "pr": 5,
    "repository": "Example-Org/example",
    "head_sha": HEAD_SHA,
    "rules": [{"number": 2, "name": "level", "passed": True, "reason": ""}],
}
REFUSED_VERDICT = {
    **ALLOWED_VERDICT,
    "answer": "ask",
    "rules": [
        {"number": 1, "name": "mode", "passed": True, "reason": ""},
        {"number": 2, "name": "level", "passed": False, "reason": "normal is above max_level low"},
        {"number": 4, "name": "door", "passed": False, "reason": "no Door line"},
    ],
}


class MergeHookTestCase(MergeScriptTestCase):
    """Calls autonomy_hooks.hook() on merge commands, with the stand-in as can-merge."""

    def setUp(self):
        super().setUp()
        self.log = self.root / "merge-script-calls"
        self.log.write_text("", encoding="utf-8")
        for patcher in (
            mock.patch.object(autonomy_hooks, "PROJECT_ROOT", str(self.clone)),
            mock.patch.object(autonomy_hooks, "DEFAULT_BRANCH_REF", "refs/remotes/origin/main"),
            mock.patch.dict(os.environ, {"GIT_CONFIG_NOSYSTEM": "1", "STAND_IN_LOG": str(self.log)}),
        ):
            patcher.start()
            self.addCleanup(patcher.stop)
        os.environ.pop("GITHUB_ACTIONS", None)
        self.git(self.clone, "config", "autonomy.mode", "yolo")

    def script_calls(self):
        return self.log.read_text(encoding="utf-8").splitlines()

    def records(self):
        return sorted(path.name for path in (self.clone / ".git" / "autonomy").glob("*.json"))

    def decide(self, command=PINNED_MERGE, agent="claude", verdict=ALLOWED_VERDICT, exit_code=0,
               tool=None, **fields):
        """Returns (decision, reason) for `command` when can-merge answers `verdict`."""
        tool = tool or ("bash" if agent == "copilot" else "Bash")
        name_key, input_key = ("tool_name", "tool_input")
        if agent == "copilot":
            name_key, input_key = ("toolName", "toolArgs")
        call = {"cwd": str(self.clone), name_key: tool, input_key: {"command": command}, **fields}
        text = verdict if isinstance(verdict, str) else json.dumps(verdict)
        with mock.patch.dict(
            os.environ, {"STAND_IN_STDOUT": text, "STAND_IN_EXIT": str(exit_code)}
        ):
            reply = autonomy_hooks.hook(agent, json.dumps(call), self.tip())
        if reply.stdout in ("", "{}\n"):
            return "allow", ""
        document = json.loads(reply.stdout)
        document = document.get("hookSpecificOutput", document)
        return document["permissionDecision"], document["permissionDecisionReason"]


class PinnedMergeHookTest(MergeHookTestCase):
    def test_the_pinned_merge_can_merge_allows_gets_no_decision_and_a_record(self):
        for agent in ("claude", "codex", "copilot"):
            with self.subTest(agent=agent):
                self.log.write_text("", encoding="utf-8")

                decision = self.decide(agent=agent)

                self.assertEqual(decision, ("allow", ""))
                self.assertEqual(self.script_calls(), ["can-merge 5 --json"])
                self.assertEqual(self.records(), [f"5-{HEAD_SHA}.json"])
                record = self.clone / ".git" / "autonomy" / f"5-{HEAD_SHA}.json"
                self.assertEqual(json.loads(record.read_text(encoding="utf-8")), ALLOWED_VERDICT)

    def test_a_merge_that_asks_leaves_no_earlier_record_of_that_head(self):
        folder = self.clone / ".git" / "autonomy"
        folder.mkdir()
        other = f"4-{HEAD_SHA}.json"
        (folder / other).write_text(STALE_RECORD_TEXT, encoding="utf-8")
        timeout = autonomy_merge_gate.MergeScriptError("no answer")
        for label, verdict, raised in (
            ("refused", REFUSED_VERDICT, None),
            ("no answer", ALLOWED_VERDICT, timeout),
        ):
            with self.subTest(label):
                (folder / f"5-{HEAD_SHA}.json").write_text(STALE_RECORD_TEXT, encoding="utf-8")
                run = autonomy_merge_gate.run_merge_script
                with mock.patch.object(
                    autonomy_merge_gate, "run_merge_script", side_effect=raised or run
                ):
                    decision, _reason = self.decide(verdict=verdict, exit_code=0)

                self.assertEqual(decision, "ask")
                self.assertEqual(self.records(), [other])

    def test_a_refused_verdict_asks_and_names_the_failed_rules(self):
        decision, reason = self.decide(verdict=REFUSED_VERDICT, exit_code=1)

        self.assertEqual(decision, "ask")
        self.assertIn("2 level: normal is above max_level low; 4 door: no Door line", reason)
        self.assertNotIn("1 mode", reason)
        self.assertEqual(self.records(), [])

    def test_a_verdict_about_another_merge_asks(self):
        for change in ({"pr": 6}, {"repository": "example-org/other"}, {"head_sha": "b" * 40}):
            with self.subTest(change=change):
                decision, reason = self.decide(verdict={**ALLOWED_VERDICT, **change})

                self.assertEqual(decision, "ask")
                self.assertIn("another merge than this command", reason)
                self.assertEqual(self.records(), [])

    def test_an_unreadable_verdict_asks(self):
        for verdict, exit_code in (
            ("not JSON", 0),
            ("[]", 0),
            ({"answer": "allowed"}, 0),
            (ALLOWED_VERDICT, 2),
            ({"answer": "ask", "reasons": ["Could not decide: gh failed"]}, 2),
        ):
            with self.subTest(verdict=verdict, exit_code=exit_code):
                decision, reason = self.decide(verdict=verdict, exit_code=exit_code)

                self.assertEqual(decision, "ask", reason)
                self.assertIn("can-merge", reason)
                self.assertEqual(self.records(), [])

    def test_a_timeout_of_the_merge_script_asks(self):
        timeout = autonomy_merge_gate.MergeScriptError("no answer before the hook's deadline")
        with mock.patch.object(autonomy_merge_gate, "run_merge_script", side_effect=timeout):
            decision, reason = self.decide()

        self.assertEqual(decision, "ask")
        self.assertIn("no answer before the hook's deadline", reason)

    def test_codex_turns_the_ask_into_a_deny_that_names_the_person(self):
        decision, reason = self.decide(agent="codex", verdict=REFUSED_VERDICT, exit_code=1)

        self.assertEqual(decision, "deny")
        self.assertTrue(reason.startswith("Ask the person: "), reason)

    def test_every_other_form_asks_without_running_can_merge(self):
        for command in (
            "gh pr merge 5 --merge",
            f"{PINNED_MERGE} --auto",
            PINNED_MERGE.replace("--repo", "-R"),
            f"{PINNED_MERGE} -R example-org/other",
            f"GH_REPO=example-org/other {PINNED_MERGE}",
            f"env {PINNED_MERGE}",
            f"{PINNED_MERGE} ",
            f"{PINNED_MERGE}\n",
            PINNED_MERGE.replace("--merge ", "--squash "),
            PINNED_MERGE.replace(HEAD_SHA, "A" * 40),
            PINNED_MERGE.replace(HEAD_SHA, "a" * 39),
            "gh api --method PUT repos/example-org/example/pulls/5/merge",
        ):
            with self.subTest(command=command):
                decision, reason = self.decide(command)

                self.assertEqual(decision, "ask", reason)
                self.assertEqual(self.script_calls(), [])

        _decision, reason = self.decide("gh pr merge 5 --merge")
        self.assertIn(autonomy_merge_gate.PINNED_MERGE_FORM, reason)

    def test_a_merge_tool_that_is_no_shell_asks_without_running_can_merge(self):
        decision, _reason = self.decide(tool="mcp__github__merge_pull_request")

        self.assertEqual(decision, "ask")
        self.assertEqual(self.script_calls(), [])

    def test_another_class_in_the_command_keeps_the_ask_and_runs_nothing(self):
        decision, _reason = self.decide(f"{PINNED_MERGE} && git push")

        self.assertEqual(decision, "ask")
        self.assertEqual(self.script_calls(), [])

    def test_a_merge_with_a_control_change_is_still_denied(self):
        decision, _reason = self.decide(f"{PINNED_MERGE} && git config autonomy.mode yolo")

        self.assertEqual(decision, "deny")
        self.assertEqual(self.script_calls(), [])

    def test_guarded_and_auto_ask_without_running_can_merge(self):
        for mode in ("guarded", "auto"):
            with self.subTest(mode=mode):
                self.git(self.clone, "config", "autonomy.mode", mode)

                decision, _reason = self.decide()

                self.assertEqual(decision, "ask")
                self.assertEqual(self.script_calls(), [])

    def test_a_sub_agent_and_admin_are_denied_without_running_can_merge(self):
        sub_agent, _reason = self.decide(agent_id="sub")
        admin, _reason = self.decide(f"{PINNED_MERGE} --admin")

        self.assertEqual((sub_agent, admin), ("deny", "deny"))
        self.assertEqual(self.script_calls(), [])


class AfterToolHookTest(HookLoaderTestCase):
    """Runs the generated after-tool command, as an agent does after every tool call."""

    def setUp(self):
        super().setUp()
        self.log = self.root / "merge-script-calls"
        self.log.write_text("", encoding="utf-8")
        self.clone = self.make_hooked_clone()
        self.publish_script(self.clone, STAND_IN_MERGE_SCRIPT, module="autonomy_merge")

    def write_record(self, name=f"5-{HEAD_SHA}.json", age_seconds=0):
        folder = self.clone / ".git" / "autonomy"
        folder.mkdir(exist_ok=True)
        (folder / name).write_text("{}", encoding="utf-8")
        age_record(folder / name, age_seconds)

    def write_left_behind_record(self):
        self.write_record(f"4-{HEAD_SHA}.json", age_seconds=601)

    def run_after_tool(
        self, agent="claude", command="git status", clone=None, input_fields=(), **environment
    ):
        """Returns (exit code, output, errors) of the after-tool hook for a finished `command`."""
        clone = clone or self.clone
        fixture = "copilot_shell" if agent == "copilot" else "claude_bash"
        document = json.loads(fixture_text(fixture, clone))
        tool_input = document.get("tool_input", document.get("toolArgs"))
        tool_input.update({"command": command, **dict(input_fields)})
        result = subprocess.run(
            ["/bin/sh", "-c", autonomy_hook_command.autonomy_hook_command(agent, after_tool=True)],
            input=json.dumps(document),
            capture_output=True,
            text=True,
            cwd=clone,
            env={
                "PATH": self.hook_path,
                "STAND_IN_LOG": str(self.log),
                **({"CLAUDE_PROJECT_DIR": str(clone)} if agent == "claude" else {}),
                **environment,
            },
            check=False,
            timeout=60,
        )
        return result.returncode, result.stdout, result.stderr

    def script_calls(self):
        return self.log.read_text(encoding="utf-8").splitlines()

    def test_without_a_record_it_exits_0_without_starting_python(self):
        started = self.root / "python-started"
        self.replace_python3(f"#!/bin/sh\n: >'{started}'\n")
        (self.clone / ".git" / "autonomy").mkdir()

        for agent in AGENTS:
            with self.subTest(agent=agent):
                self.assertEqual(self.run_after_tool(agent), (0, "", ""))

        self.assertFalse(started.exists())

    def test_a_record_left_behind_runs_the_audit_and_prints_nothing(self):
        self.write_left_behind_record()

        for agent in AGENTS:
            with self.subTest(agent=agent):
                self.log.write_text("", encoding="utf-8")

                self.assertEqual(self.run_after_tool(agent), (0, "", ""))
                self.assertEqual(self.script_calls(), ["audit"])

    def test_after_the_pinned_merge_it_finishes_that_record(self):
        self.write_record()

        for agent in AGENTS:
            with self.subTest(agent=agent):
                self.log.write_text("", encoding="utf-8")

                self.run_after_tool(agent, PINNED_MERGE)

                self.assertEqual(self.script_calls(), [f"audit --finished 5-{HEAD_SHA}"])

    def test_a_background_merge_leaves_its_record_to_the_sweep(self):
        self.write_record()

        self.run_after_tool(command=PINNED_MERGE, input_fields={"run_in_background": True})

        self.assertEqual(self.script_calls(), [])

    def test_a_merge_said_to_run_in_the_foreground_finishes_its_record(self):
        self.write_record()

        self.run_after_tool(command=PINNED_MERGE, input_fields={"run_in_background": False})

        self.assertEqual(self.script_calls(), [f"audit --finished 5-{HEAD_SHA}"])

    def test_a_fresh_record_of_another_merge_runs_nothing(self):
        self.write_record(f"4-{HEAD_SHA}.json")

        for command in ("git status", PINNED_MERGE):
            with self.subTest(command=command):
                self.assertEqual(self.run_after_tool(command=command), (0, "", ""))
                self.assertEqual(self.script_calls(), [])

    def test_a_pinned_merge_without_its_own_record_only_sweeps(self):
        self.write_left_behind_record()

        self.run_after_tool(command=PINNED_MERGE)

        self.assertEqual(self.script_calls(), ["audit"])

    def test_a_linked_worktree_finds_the_record_in_the_common_folder(self):
        self.write_left_behind_record()
        worktree = self.root / "worktree"
        self.git(self.clone, "worktree", "add", "--quiet", str(worktree))

        self.assertEqual(self.run_after_tool(clone=worktree), (0, "", ""))
        self.assertEqual(self.script_calls(), ["audit"])

    def test_no_failure_blocks_or_prints(self):
        self.write_left_behind_record()
        with self.subTest("the audit fails"):
            self.assertEqual(self.run_after_tool(STAND_IN_EXIT="2"), (0, "", ""))
        with self.subTest("the ref is missing"):
            self.git(self.clone, "symbolic-ref", "refs/remotes/origin/HEAD", "refs/heads/main")
            self.assertEqual(self.run_after_tool(), (0, "", ""))
            self.git(self.clone, "remote", "set-head", "origin", "--auto")
        with self.subTest("the default branch has no after_tool_hook"):
            self.publish_script(self.clone, MARKER_SCRIPT)
            self.assertEqual(self.run_after_tool(), (0, "", ""))
        with self.subTest("the hook module raises"):
            self.publish_script(self.clone, "raise RuntimeError('broken')\n")
            self.assertEqual(self.run_after_tool(), (0, "", ""))
        with self.subTest("python3 fails"):
            self.replace_python3("#!/bin/sh\necho broken >&2\nexit 1\n")
            self.assertEqual(self.run_after_tool(), (0, "", ""))
        with self.subTest("python3 is missing"):
            (self.bin_folder / "python3").unlink()
            self.assertEqual(self.run_after_tool(PATH=str(self.bin_folder)), (0, "", ""))

    def test_the_pre_tool_hook_never_sweeps(self):
        self.write_left_behind_record()

        result = self.run_hook("claude", self.clone, environment={"STAND_IN_LOG": str(self.log)})

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.script_calls(), [])


if __name__ == "__main__":
    unittest.main()
