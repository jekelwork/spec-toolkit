"""Tests for the agent hooks: the generated loader command and autonomy_hooks.hook().

The loader tests run the generated command with /bin/sh, as an agent does, on the recorded hook
inputs, against temporary repositories whose origin holds the hook modules under test or small
stand-ins for them.
"""

import ast
import json
import os
from pathlib import Path
import pwd
import shutil
import subprocess
import sys
import tempfile
import time
import types
import unittest
from unittest import mock

SCRIPTS_FOLDER = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPTS_FOLDER))

import autonomy  # noqa: E402
import autonomy_hook_command  # noqa: E402
import autonomy_hooks  # noqa: E402
from test_autonomy import TemporaryGitTestCase, context_with_max_mode  # noqa: E402

FIXTURES_FOLDER = SCRIPTS_FOLDER / "fixtures" / "autonomy_hooks"
CLAUDE_FIXTURES = (
    "claude_agent",
    "claude_bash",
    "claude_edit",
    "claude_monitor",
    "claude_subagent_bash",
    "claude_write",
)
COPILOT_FIXTURES = (
    "copilot_apply_patch_add",
    "copilot_apply_patch_update",
    "copilot_shell",
    "copilot_subagent_shell",
    "copilot_task",
)
AGENTS = ("claude", "codex", "copilot")
DENY_PREFIX = "Autonomy hook could not decide: "
# The modules the loader is to load, in this order: autonomy.py, then what its HOOK_MODULES names.
LOADED_MODULES = ("autonomy", "autonomy_hooks")
LISTS_HOOKS_MODULE = 'HOOK_MODULES = ("autonomy_hooks",)\n'
# A stand-in for the default branch's autonomy_hooks.py: its answer shows that it ran and what it
# was given.
MARKER_SCRIPT = """
import json


def hook(agent, input_text, commit):
    seen = {"agent": agent, "input": input_text, "commit": commit}
    return json.dumps(seen), "", 0
"""
FETCH_FIX = "git remote set-head origin --auto"


def fixture_text(name, cwd):
    """Returns the recorded hook input `name` with its cwd replaced by `cwd`."""
    document = json.loads((FIXTURES_FOLDER / f"{name}.json").read_text(encoding="utf-8"))
    document["cwd"] = str(cwd)
    return json.dumps(document)


class HookLoaderTestCase(TemporaryGitTestCase):
    """Runs the generated hook command against a clone of a temporary origin."""

    def setUp(self):
        super().setUp()
        self.bin_folder = self.root / "bin-with-python"
        self.bin_folder.mkdir()
        (self.bin_folder / "python3").symlink_to(sys.executable)
        self.hook_path = f"{self.bin_folder}{os.pathsep}{os.environ['PATH']}"

    def replace_python3(self, script_text):
        """Puts `script_text` on the hook's PATH as python3."""
        python3 = self.bin_folder / "python3"
        python3.unlink()
        python3.write_text(script_text, encoding="utf-8")
        python3.chmod(0o755)

    def run_loader(self, agent, clone, path, environment=None):
        """Runs the loader program without the shell guard in front of it."""
        return subprocess.run(
            [sys.executable, "-I", "-c", autonomy_hook_command.autonomy_loader_program(), agent],
            input=fixture_text("claude_bash", clone),
            capture_output=True,
            text=True,
            env={"PATH": path, **(environment or {})},
            check=False,
            timeout=60,
        )

    def publish_script(self, clone, script_text, module="autonomy_hooks"):
        """Pushes `script_text` as scripts/<module>.py to the clone's origin; None removes it."""
        script = clone / "scripts" / f"{module}.py"
        if script_text is None:
            self.git(clone, "rm", "--quiet", f"scripts/{module}.py")
        else:
            script.write_text(script_text, encoding="utf-8")
            self.git(clone, "add", f"scripts/{module}.py")
        self.git(clone, "commit", "--quiet", "-m", "Publish script")
        self.git(clone, "push", "--quiet", "origin", "HEAD")

    def make_hooked_clone(self, hooks_text=None, **clone_options):
        """Returns a clone whose origin holds the hook modules under test, or `hooks_text`."""
        clone = self.make_clone_of_origin(context_with_max_mode("auto"), **clone_options)
        if hooks_text is None:
            hooks_text = (SCRIPTS_FOLDER / "autonomy_hooks.py").read_text(encoding="utf-8")
        self.publish_script(clone, hooks_text)
        return clone

    def log_git_calls(self):
        """Puts a git on the hook's PATH that records its arguments and returns the log file."""
        git_log = self.root / "git-calls"
        logging_git = self.bin_folder / "git"
        logging_git.write_text(
            f'#!/bin/sh\necho "$@" >>"{git_log}"\nexec "{shutil.which("git")}" "$@"\n',
            encoding="utf-8",
        )
        logging_git.chmod(0o755)
        git_log.write_text("", encoding="utf-8")
        return git_log

    def run_hook(
        self,
        agent,
        clone,
        input_text=None,
        environment=None,
        hook_cwd=None,
        shell=("/bin/sh", "-c"),
        **command_options,
    ):
        """Returns the finished hook process; `environment` entries of None are removed.

        The hook runs in `hook_cwd`, else in `clone`.
        """
        if input_text is None:
            fixture = "copilot_shell" if agent == "copilot" else "claude_bash"
            input_text = fixture_text(fixture, clone)
        hook_environment = {"PATH": self.hook_path}
        if agent == "claude":
            hook_environment["CLAUDE_PROJECT_DIR"] = str(clone)
        hook_environment.update(environment or {})
        hook_environment = {k: v for k, v in hook_environment.items() if v is not None}
        command = autonomy_hook_command.autonomy_hook_command(agent, **command_options)
        return subprocess.run(
            [*shell, command],
            input=input_text,
            capture_output=True,
            text=True,
            cwd=hook_cwd or clone,
            env=hook_environment,
            check=False,
            timeout=60,
        )

    def assert_denied(self, agent, result, *reason_parts):
        """Checks the agent's deny output and exit code and that the reason holds `reason_parts`."""
        self.assertEqual(result.returncode, 2 if agent == "claude" else 0, result.stderr)
        self.assertNotIn("Traceback", result.stderr)
        document = json.loads(result.stdout)
        if agent != "copilot":
            self.assertEqual(list(document), ["hookSpecificOutput"])
            document = document["hookSpecificOutput"]
            self.assertEqual(document.pop("hookEventName"), "PreToolUse")
        self.assertEqual(document["permissionDecision"], "deny")
        reason = document["permissionDecisionReason"]
        self.assertTrue(reason.startswith(DENY_PREFIX), reason)
        for part in reason_parts:
            self.assertIn(part, reason)
        # Only Claude Code reads the reason from standard error.
        self.assertEqual(result.stderr, reason + "\n" if agent == "claude" else "")

    def assert_default_branch_script_ran(self, result):
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('"commit": "', result.stdout)


class HookPassThroughTest(HookLoaderTestCase):
    def assert_no_decision(self, agent, fixtures, expected_output):
        clone = self.make_hooked_clone()
        git_log = self.log_git_calls()
        for name in fixtures:
            with self.subTest(fixture=name):
                git_log.write_text("", encoding="utf-8")

                result = self.run_hook(agent, clone, fixture_text(name, clone))

                self.assertEqual(
                    (result.returncode, result.stdout, result.stderr), (0, expected_output, "")
                )
                self.assertIn("cat-file blob", git_log.read_text(encoding="utf-8"))

    def test_claude_hook_gives_no_decision_on_every_recorded_claude_input(self):
        self.assert_no_decision("claude", CLAUDE_FIXTURES, "")

    def test_codex_hook_answers_an_empty_object_when_it_has_no_decision(self):
        self.assert_no_decision("codex", ("claude_bash",), "{}\n")

    def test_copilot_hook_gives_no_decision_on_every_recorded_copilot_input(self):
        self.assert_no_decision("copilot", COPILOT_FIXTURES, "")


class HookScriptSourceTest(HookLoaderTestCase):
    def test_loader_loads_every_module_from_the_default_branch_not_the_working_copy(self):
        clone = self.make_hooked_clone(
            "import json\n\nimport autonomy\n\n\n"
            "def hook(agent, input_text, commit):\n"
            '    seen = [autonomy.ORIGIN_MARKER, "__file__" in globals(), '
            'hasattr(autonomy, "__file__")]\n'
            '    return json.dumps(seen), "", 0\n'
        )
        autonomy_stub = f'{LISTS_HOOKS_MODULE}ORIGIN_MARKER = "default branch"\n'
        self.publish_script(clone, autonomy_stub, module="autonomy")
        planted = "raise SystemExit(0)\n"
        for planted_file in ("scripts/autonomy.py", "scripts/autonomy_hooks.py", "autonomy.py"):
            (clone / planted_file).write_text(planted, encoding="utf-8")

        result = self.run_hook("claude", clone)

        self.assertEqual(result.stdout, '["default branch", false, false]', result.stderr)

    def test_loader_reads_every_module_from_the_one_commit_it_resolved(self):
        clone = self.make_hooked_clone()
        commit = self.git(clone, "rev-parse", "refs/remotes/origin/main")
        git_log = self.log_git_calls()

        self.run_hook("claude", clone)

        calls = git_log.read_text(encoding="utf-8").splitlines()
        blob_reads = [call.split()[-1] for call in calls if "cat-file blob" in call]
        self.assertEqual(
            blob_reads, [f"{commit}:scripts/{module}.py" for module in LOADED_MODULES]
        )
        self.assertEqual(len([call for call in calls if "show-ref" in call]), 1)

    def test_loader_hands_hook_the_commit_it_read_the_modules_from(self):
        clone = self.make_hooked_clone(MARKER_SCRIPT)

        result = self.run_hook("claude", clone)

        commit = self.git(clone, "rev-parse", "refs/remotes/origin/main")
        self.assertEqual(json.loads(result.stdout)["commit"], commit)

    def test_loader_tells_the_hooks_module_the_root_and_the_default_branch_ref(self):
        clone = self.make_hooked_clone(
            "def hook(agent, input_text, commit):\n"
            '    return f"{PROJECT_ROOT} {DEFAULT_BRANCH_REF}", "", 0\n'
        )

        result = self.run_hook("claude", clone)

        self.assertEqual(result.stdout, f"{clone} refs/remotes/origin/main", result.stderr)

    def test_loader_loads_the_modules_the_default_branch_autonomy_lists(self):
        clone = self.make_hooked_clone(
            "import autonomy_extra\n\n\n"
            "def hook(agent, input_text, commit):\n"
            '    return autonomy_extra.ANSWER, "", 0\n'
        )
        self.publish_script(clone, 'ANSWER = "from the extra module"\n', module="autonomy_extra")
        self.publish_script(
            clone, 'HOOK_MODULES = ("autonomy_extra", "autonomy_hooks")\n', module="autonomy"
        )

        result = self.run_hook("claude", clone)

        self.assertEqual(result.stdout, "from the extra module", result.stderr)

    def test_loader_denies_when_a_listed_module_is_missing_on_the_default_branch(self):
        clone = self.make_hooked_clone(MARKER_SCRIPT)
        self.publish_script(
            clone, 'HOOK_MODULES = ("autonomy_gone", "autonomy_hooks")\n', module="autonomy"
        )

        result = self.run_hook("claude", clone)

        self.assert_denied("claude", result, "cannot read scripts/autonomy_gone.py on")

    def test_loader_registers_a_module_before_running_it(self):
        clone = self.make_hooked_clone(
            "import sys\n\n"
            "REGISTERED_WHILE_RUNNING = __name__ in sys.modules\n\n\n"
            "def hook(agent, input_text, commit):\n"
            '    return str(REGISTERED_WHILE_RUNNING), "", 0\n'
        )

        result = self.run_hook("claude", clone)

        self.assertEqual(result.stdout, "True", result.stderr)

    def test_loader_hands_the_script_the_whole_input_even_when_git_reads_standard_input(self):
        clone = self.make_hooked_clone(MARKER_SCRIPT)
        greedy_git = self.bin_folder / "git"
        greedy_git.write_text(
            f'#!/bin/sh\n/bin/cat >/dev/null\nexec "{shutil.which("git")}" "$@"\n', encoding="utf-8"
        )
        greedy_git.chmod(0o755)
        input_text = fixture_text("claude_bash", clone)

        result = self.run_hook("claude", clone, input_text)

        self.assertEqual(json.loads(result.stdout)["input"], input_text)

    def test_claude_loader_takes_the_root_from_claude_project_dir_not_the_input_cwd(self):
        clone = self.make_hooked_clone(MARKER_SCRIPT)

        result = self.run_hook("claude", clone, fixture_text("claude_bash", self.home))

        self.assert_default_branch_script_ran(result)

    def test_claude_loader_denies_without_claude_project_dir(self):
        clone = self.make_hooked_clone(MARKER_SCRIPT)

        result = self.run_hook("claude", clone, environment={"CLAUDE_PROJECT_DIR": None})

        self.assert_denied("claude", result, "cannot find the project root")

    def test_codex_and_copilot_loaders_find_the_root_from_a_subfolder_cwd(self):
        clone = self.make_hooked_clone(MARKER_SCRIPT)
        for agent in ("codex", "copilot"):
            with self.subTest(agent=agent):
                result = self.run_hook(
                    agent, clone, fixture_text("claude_bash", clone / "scripts")
                )

                self.assert_default_branch_script_ran(result)

    def test_copilot_loader_denies_a_cwd_outside_any_repository(self):
        clone = self.make_hooked_clone(MARKER_SCRIPT)

        result = self.run_hook("copilot", clone, fixture_text("copilot_shell", self.home))

        self.assert_denied("copilot", result, "cannot find the project root")

    def test_codex_loader_denies_a_relative_cwd(self):
        clone = self.make_hooked_clone(MARKER_SCRIPT)

        result = self.run_hook("codex", clone, fixture_text("claude_bash", "."))

        self.assert_denied("codex", result, "cannot find the project root")

    def test_loader_denies_when_git_reports_another_top_folder_than_the_one_holding_dot_git(self):
        clone = self.make_hooked_clone(MARKER_SCRIPT)
        self.git(clone, "config", "core.worktree", str(self.root))
        for agent in AGENTS:
            with self.subTest(agent=agent):
                result = self.run_hook(agent, clone)

                self.assert_denied(agent, result, "git reports another top folder")

    def test_loader_follows_the_default_branch_named_by_origin_head(self):
        clone = self.make_hooked_clone(MARKER_SCRIPT, default_branch="trunk")

        result = self.run_hook("claude", clone)

        self.assert_default_branch_script_ran(result)

    def test_loader_falls_back_to_origin_main_without_origin_head(self):
        clone = self.make_hooked_clone(MARKER_SCRIPT)
        self.git(clone, "remote", "set-head", "origin", "--delete")

        result = self.run_hook("claude", clone)

        self.assert_default_branch_script_ran(result)

    def test_loader_denies_an_origin_head_pointing_outside_origin(self):
        clone = self.make_hooked_clone(MARKER_SCRIPT)
        self.git(clone, "symbolic-ref", "refs/remotes/origin/HEAD", "refs/heads/main")

        result = self.run_hook("claude", clone)

        self.assert_denied("claude", result, "points outside refs/remotes/origin/", FETCH_FIX)

    def test_loader_never_falls_back_to_a_tag_with_the_remote_ref_name(self):
        clone = self.make_hooked_clone(MARKER_SCRIPT)
        self.git(clone, "tag", "refs/remotes/origin/main", "main")
        self.git(clone, "update-ref", "-d", "refs/remotes/origin/main")

        result = self.run_hook("claude", clone)

        self.assert_denied("claude", result, "refs/remotes/origin/main", FETCH_FIX)

    def test_loader_refuses_a_symbolic_default_branch_ref(self):
        clone = self.make_hooked_clone(MARKER_SCRIPT)
        self.git(clone, "remote", "set-head", "origin", "--delete")
        self.git(clone, "update-ref", "-d", "refs/remotes/origin/main")
        self.git(clone, "symbolic-ref", "refs/remotes/origin/main", "refs/heads/main")

        result = self.run_hook("claude", clone)

        self.assert_denied("claude", result, "symbolic ref or a symlink", "git fetch origin")

    def test_loader_refuses_a_symlinked_default_branch_ref_file(self):
        clone = self.make_hooked_clone(MARKER_SCRIPT)
        ref_file = clone / ".git" / "refs" / "remotes" / "origin" / "main"
        forged_file = self.root / "forged-ref"
        forged_file.write_text(self.git(clone, "rev-parse", "HEAD") + "\n", encoding="utf-8")
        ref_file.unlink(missing_ok=True)
        ref_file.symlink_to(forged_file)

        result = self.run_hook("claude", clone)

        self.assert_denied("claude", result, "symbolic ref or a symlink")

    def test_loader_ignores_a_replace_object_for_the_script(self):
        clone = self.make_hooked_clone(MARKER_SCRIPT)
        real_blob = self.git(
            clone, "rev-parse", "refs/remotes/origin/main:scripts/autonomy_hooks.py"
        )
        forged_file = self.root / "forged.py"
        forged_file.write_text("raise RuntimeError('forged')\n", encoding="utf-8")
        forged_blob = self.git(clone, "hash-object", "-w", str(forged_file))
        self.git(clone, "replace", real_blob, forged_blob)

        result = self.run_hook("claude", clone)

        self.assert_default_branch_script_ran(result)

    def test_loader_passes_no_git_variable_of_the_caller_on_to_git(self):
        clone = self.make_hooked_clone(MARKER_SCRIPT)

        result = self.run_hook("claude", clone, environment={"GIT_DIR": str(self.root / "none")})

        self.assert_default_branch_script_ran(result)

    def test_loader_ignores_a_git_in_a_relative_path_entry(self):
        clone = self.make_hooked_clone(MARKER_SCRIPT)
        marker = self.root / "planted-git-ran"
        planted_git = clone / "git"
        planted_git.write_text(f"#!/bin/sh\n: > '{marker}'\nexit 1\n", encoding="utf-8")
        planted_git.chmod(0o755)

        result = self.run_hook("claude", clone, environment={"PATH": f".::{self.hook_path}"})

        self.assertFalse(marker.exists())
        self.assert_default_branch_script_ran(result)


class HookTrustedPathTest(HookLoaderTestCase):
    def plant_program(self, folder, program="git"):
        """Puts a `program` in `folder` that records that it ran; returns the record file."""
        folder.mkdir(exist_ok=True)
        ran_file = self.root / f"planted-{program}-ran"
        planted = folder / program
        planted.write_text(f"#!/bin/sh\n: > '{ran_file}'\nexit 1\n", encoding="utf-8")
        planted.chmod(0o755)
        return ran_file

    def run_hook_with_first_path_entry(
        self, agent, project, path_entry, input_cwd=None, hook_cwd=None
    ):
        return self.run_hook(
            agent,
            project,
            fixture_text("claude_bash", input_cwd or project),
            environment={"PATH": f"{path_entry}{os.pathsep}{self.hook_path}"},
            hook_cwd=hook_cwd,
        )

    def assert_planted_git_never_runs(self, agent, project, path_entry, ran_file, **folders):
        result = self.run_hook_with_first_path_entry(agent, project, path_entry, **folders)

        self.assertFalse(ran_file.exists(), f"{agent} ran the git in {path_entry}")
        self.assert_default_branch_script_ran(result)

    def assert_planted_programs_never_run(self, agent, project, path_entry, **folders):
        ran_files = [self.plant_program(path_entry, name) for name in ("git", "python3")]

        result = self.run_hook_with_first_path_entry(agent, project, path_entry, **folders)

        self.assertEqual([file.name for file in ran_files if file.exists()], [], result.stdout)
        self.assert_default_branch_script_ran(result)

    def test_hook_never_runs_a_git_or_python3_from_a_path_entry_inside_the_project(self):
        clone = self.make_hooked_clone(MARKER_SCRIPT)
        for agent in AGENTS:
            with self.subTest(agent=agent):
                self.assert_planted_programs_never_run(agent, clone, clone / "tools")

    def test_shell_guard_finds_the_project_from_a_subfolder_working_directory(self):
        clone = self.make_hooked_clone(MARKER_SCRIPT)
        for agent in AGENTS:
            with self.subTest(agent=agent):
                self.assert_planted_programs_never_run(
                    agent, clone, clone / "tools", hook_cwd=clone / "scripts"
                )

    def test_claude_shell_guard_protects_the_project_after_a_change_of_directory(self):
        clone = self.make_hooked_clone(MARKER_SCRIPT)

        self.assert_planted_programs_never_run(
            "claude", clone, clone / "tools", hook_cwd=self.home
        )

    def test_hook_never_runs_a_git_or_python3_inside_a_linked_worktree(self):
        clone = self.make_hooked_clone(MARKER_SCRIPT)
        worktree = self.root / "linked"
        self.git(clone, "worktree", "add", "--quiet", "--detach", str(worktree))
        for agent in AGENTS:
            with self.subTest(agent=agent):
                self.assert_planted_programs_never_run(agent, worktree, worktree / "tools")

    def test_hook_never_runs_a_python3_reached_through_a_symlinked_path_entry(self):
        clone = self.make_hooked_clone(MARKER_SCRIPT)
        ran_file = self.plant_program(clone / "tools", "python3")
        link = self.root / "link-into-project"
        link.symlink_to(clone / "tools")

        result = self.run_hook_with_first_path_entry("claude", clone, link)

        self.assertFalse(ran_file.exists())
        self.assert_default_branch_script_ran(result)

    def test_hook_filters_a_symlinked_spelling_of_the_project_folder(self):
        clone = self.make_hooked_clone(MARKER_SCRIPT)
        link = self.root / "link-to-project"
        link.symlink_to(clone)

        for agent in AGENTS:
            with self.subTest(agent=agent):
                self.assert_planted_programs_never_run(agent, clone, link / "tools")

    def test_hook_filters_another_letter_case_of_the_project_folder(self):
        clone = self.make_hooked_clone(MARKER_SCRIPT)
        other_case = self.root / "CLONE"
        if not other_case.exists():
            self.skipTest("this file system is case-sensitive")

        self.assert_planted_programs_never_run("claude", clone, other_case / "tools")

    def test_codex_shell_guard_ignores_claude_project_dir(self):
        clone = self.make_hooked_clone(MARKER_SCRIPT)
        ran_file = self.plant_program(clone / "tools", "python3")

        result = self.run_hook(
            "codex",
            clone,
            environment={
                "CLAUDE_PROJECT_DIR": str(self.home),
                "PATH": f"{clone / 'tools'}{os.pathsep}{self.hook_path}",
            },
        )

        self.assertFalse(ran_file.exists())
        self.assert_default_branch_script_ran(result)

    def test_shell_guard_keeps_only_absolute_entries_outside_any_project(self):
        clone = self.make_hooked_clone(MARKER_SCRIPT)
        outside = self.root / "outside"
        outside.mkdir()
        ran_file = self.plant_program(outside, "python3")

        result = self.run_hook(
            "codex",
            clone,
            fixture_text("claude_bash", outside),
            environment={"PATH": f".{os.pathsep}{self.hook_path}"},
            hook_cwd=outside,
        )

        self.assertFalse(ran_file.exists())
        self.assert_denied("codex", result, "cannot find the project root")

    def make_entries_that_cannot_be_entered(self):
        """Returns PATH entries that are missing, a file, or a folder without all permissions."""
        a_file = self.root / "a-file"
        a_file.write_text("", encoding="utf-8")
        no_access, no_read = self.root / "no-access", self.root / "no-read"
        for folder, mode in ((no_access, 0o000), (no_read, 0o111)):
            folder.mkdir()
            folder.chmod(mode)
            self.addCleanup(folder.chmod, 0o755)
        # These can be entered, but they are relative; the second leads out of a clone beside it.
        (self.root / "beside-the-clone").mkdir()
        relative = [".", "../beside-the-clone"]
        return [*relative, str(self.root / "missing"), str(a_file), str(no_access), str(no_read)]

    def test_shell_guard_drops_a_path_entry_that_cannot_be_entered(self):
        clone = self.make_hooked_clone(
            "import os\n\n\n"
            "def hook(agent, input_text, commit):\n"
            '    return os.environ["PATH"], "", 0\n'
        )
        dropped = self.make_entries_that_cannot_be_entered()

        result = self.run_hook(
            "claude", clone, environment={"PATH": os.pathsep.join([*dropped, self.hook_path])}
        )

        entries = result.stdout.split(os.pathsep)
        self.assertIn(str(self.bin_folder), entries, result.stderr)
        self.assertEqual([entry for entry in dropped if entry in entries], [])

    def test_loader_drops_a_path_entry_that_cannot_be_entered_from_the_git_path(self):
        clone = self.make_hooked_clone(MARKER_SCRIPT)
        dropped = self.make_entries_that_cannot_be_entered()
        path_log = self.root / "git-path"
        logging_git = self.bin_folder / "git"
        logging_git.write_text(
            f'#!/bin/sh\nprintf "%s" "$PATH" >"{path_log}"\nexec "{shutil.which("git")}" "$@"\n',
            encoding="utf-8",
        )
        logging_git.chmod(0o755)

        # Without the shell guard, which would have dropped the entries already.
        result = self.run_loader("codex", clone, os.pathsep.join([*dropped, self.hook_path]))

        self.assert_default_branch_script_ran(result)
        entries = path_log.read_text(encoding="utf-8").split(os.pathsep)
        self.assertIn(str(self.bin_folder), entries)
        self.assertEqual([entry for entry in dropped if entry in entries], [])

    def test_shell_guard_never_searches_the_working_directory_when_no_path_entry_is_left(self):
        clone = self.make_hooked_clone(MARKER_SCRIPT)
        ran_file = self.plant_program(clone, "python3")

        result = self.run_hook("claude", clone, environment={"PATH": str(clone)})

        self.assertFalse(ran_file.exists())
        # The system's python3 ran the loader, from the fallback PATH.
        self.assertNotIn("python3 failed", result.stdout)
        self.assertNotIn("python3 was not found", result.stdout)

    def test_hook_protects_a_common_git_folder_that_is_not_named_dot_git(self):
        clone = self.make_hooked_clone(MARKER_SCRIPT)
        store = self.root / "separate-store"
        self.git(clone, "init", "--quiet", "--separate-git-dir", str(store))
        worktree = self.root / "linked"
        self.git(clone, "worktree", "add", "--quiet", "--detach", str(worktree))

        for agent in AGENTS:
            with self.subTest(agent=agent):
                self.assert_planted_programs_never_run(agent, worktree, store / "tools")
        ran_file = self.plant_program(store / "tools")
        result = self.run_loader(
            "claude",
            worktree,
            f"{store / 'tools'}{os.pathsep}{self.hook_path}",
            {"CLAUDE_PROJECT_DIR": str(worktree)},
        )
        self.assertFalse(ran_file.exists())
        self.assert_default_branch_script_ran(result)

    def test_loader_protects_the_project_of_the_input_cwd_wherever_the_hook_runs(self):
        clone = self.make_hooked_clone(MARKER_SCRIPT)
        ran_file = self.plant_program(clone / "tools")
        for agent in ("codex", "copilot"):
            with self.subTest(agent=agent):
                self.assert_planted_git_never_runs(
                    agent,
                    clone,
                    clone / "tools",
                    ran_file,
                    input_cwd=clone / "scripts",
                    hook_cwd=self.home,
                )

    def test_loader_never_runs_a_git_reached_through_a_symlinked_path_entry(self):
        clone = self.make_hooked_clone(MARKER_SCRIPT)
        ran_file = self.plant_program(clone / "tools")
        link = self.root / "link-into-project"
        link.symlink_to(clone / "tools")

        self.assert_planted_git_never_runs("codex", clone, link, ran_file, hook_cwd=self.home)

    def test_hook_module_git_calls_use_the_path_the_loader_filtered(self):
        clone = self.make_hooked_clone(
            "import json\n\nimport autonomy\n\n\n"
            "def hook(agent, input_text, commit):\n"
            "    environment = autonomy.clean_git_environment(None)\n"
            '    autonomy.run_git(".", ["--version"], environment)\n'
            '    return json.dumps({"commit": commit}), "", 0\n'
        )
        ran_file = self.plant_program(clone / "tools")
        # The shell guard starts outside the project, so only the loader knows to drop the entry.
        for agent in ("codex", "copilot"):
            with self.subTest(agent=agent):
                ran_file.unlink(missing_ok=True)
                self.assert_planted_git_never_runs(
                    agent, clone, clone / "tools", ran_file, hook_cwd=self.home
                )

    def make_worktrees_and_their_folders(self):
        """Returns a linked worktree and the folders outside it that belong to the project."""
        clone = self.make_hooked_clone(MARKER_SCRIPT)
        worktree, other_worktree = self.root / "linked", self.root / "other-linked"
        for folder in (worktree, other_worktree):
            self.git(clone, "worktree", "add", "--quiet", "--detach", str(folder))
        return worktree, {
            "main checkout": clone / "tools",
            "common Git folder": clone / ".git" / "tools",
            "worktree Git folder": clone / ".git" / "worktrees" / "linked" / "tools",
            "other linked worktree": other_worktree / "tools",
        }

    def test_hook_never_runs_a_git_or_python3_from_elsewhere_in_the_project_of_a_worktree(self):
        worktree, folders = self.make_worktrees_and_their_folders()
        for place, folder in folders.items():
            for agent in AGENTS:
                with self.subTest(place=place, agent=agent):
                    self.assert_planted_programs_never_run(agent, worktree, folder)

    def test_loader_never_runs_a_git_from_elsewhere_in_the_project_of_a_worktree(self):
        worktree, folders = self.make_worktrees_and_their_folders()
        for place, folder in folders.items():
            with self.subTest(place=place):
                ran_file = self.plant_program(folder)

                result = self.run_loader(
                    "claude",
                    worktree,
                    f"{folder}{os.pathsep}{self.hook_path}",
                    {"CLAUDE_PROJECT_DIR": str(worktree)},
                )

                self.assertFalse(ran_file.exists())
                self.assert_default_branch_script_ran(result)

    def test_an_empty_dot_git_in_a_subfolder_does_not_hide_the_project(self):
        clone = self.make_hooked_clone(MARKER_SCRIPT)
        subfolder = clone / "sub"
        (subfolder / ".git").mkdir(parents=True)
        ran_file = self.plant_program(clone / "tools", "python3")
        for agent in AGENTS:
            with self.subTest(agent=agent):
                self.run_hook(
                    agent,
                    clone,
                    fixture_text("claude_bash", subfolder),
                    environment={
                        "PATH": f"{clone / 'tools'}{os.pathsep}{self.hook_path}",
                        "CLAUDE_PROJECT_DIR": str(subfolder) if agent == "claude" else None,
                    },
                    hook_cwd=subfolder,
                )

                self.assertFalse(ran_file.exists())

    def test_hook_keeps_its_path_rules_when_the_agent_runs_the_command_in_zsh(self):
        if not Path("/bin/zsh").exists():
            self.skipTest("zsh is not installed")
        clone = self.make_hooked_clone(MARKER_SCRIPT)
        ran_file = self.plant_program(clone / "tools", "python3")

        result = self.run_hook(
            "claude",
            clone,
            environment={"PATH": f"{clone / 'tools'}{os.pathsep}{self.hook_path}"},
            shell=("/bin/zsh", "-f", "-c"),
        )

        self.assertFalse(ran_file.exists())
        self.assert_default_branch_script_ran(result)

    def test_loader_runs_git_with_only_path_home_and_lc_all(self):
        clone = self.make_hooked_clone(MARKER_SCRIPT)
        environment_log = self.root / "git-environments"
        real_git = shutil.which("git")
        logging_git = self.bin_folder / "git"
        logging_git.write_text(
            f"#!{sys.executable} -I\n"
            "import json, os, sys\n"
            f"with open({str(environment_log)!r}, 'a') as log:\n"
            "    log.write(json.dumps(dict(os.environ)) + '\\n')\n"
            f"os.execv({real_git!r}, [{real_git!r}, *sys.argv[1:]])\n",
            encoding="utf-8",
        )
        logging_git.chmod(0o755)
        path = f"{self.bin_folder}{os.pathsep}{os.path.dirname(real_git)}"

        self.run_hook(
            "claude",
            clone,
            environment={"PATH": path, "HOME": str(self.home), "GIT_DIR": str(self.home)},
        )

        seen = [json.loads(line) for line in environment_log.read_text().splitlines()]
        expected = {"PATH": path, "HOME": pwd.getpwuid(os.getuid()).pw_dir, "LC_ALL": "C"}
        self.assertGreater(len(seen), 0)
        for environment in seen:
            # Names starting "__" are added by the logging interpreter itself on macOS.
            given = {k: v for k, v in environment.items() if not k.startswith("__")}
            self.assertEqual(given, expected)


class HookFailureTest(HookLoaderTestCase):
    def test_shell_guard_denies_when_python3_is_missing(self):
        clone = self.make_hooked_clone(MARKER_SCRIPT)
        empty_folder = self.root / "empty"
        empty_folder.mkdir()
        for agent in AGENTS:
            with self.subTest(agent=agent):
                result = self.run_hook(agent, clone, environment={"PATH": str(empty_folder)})

                self.assert_denied(agent, result, "python3 was not found")

    def test_shell_guard_denies_when_python3_cannot_run_the_loader(self):
        clone = self.make_hooked_clone(MARKER_SCRIPT)
        (self.bin_folder / "python3").unlink()
        (self.bin_folder / "python3").write_text("#!/bin/sh\nexit 1\n", encoding="utf-8")
        (self.bin_folder / "python3").chmod(0o755)
        for agent in AGENTS:
            with self.subTest(agent=agent):
                result = self.run_hook(agent, clone)

                self.assert_denied(agent, result, "python3 failed")

    def test_codex_and_copilot_shell_guard_denies_when_python3_exits_2(self):
        clone = self.make_hooked_clone(MARKER_SCRIPT)
        self.replace_python3("#!/bin/sh\nexit 2\n")
        for agent in ("codex", "copilot"):
            with self.subTest(agent=agent):
                result = self.run_hook(agent, clone)

                self.assert_denied(agent, result, "python3 failed")

    def test_claude_shell_guard_keeps_exit_code_2_which_blocks(self):
        clone = self.make_hooked_clone(MARKER_SCRIPT)
        self.replace_python3("#!/bin/sh\nexit 2\n")

        result = self.run_hook("claude", clone)

        self.assertEqual(result.returncode, 2)

    def test_python3_runs_from_the_file_system_root(self):
        clone = self.make_hooked_clone(MARKER_SCRIPT)
        cwd_log = self.root / "python-cwd"
        self.replace_python3(
            f'#!/bin/sh\npwd -P >"{cwd_log}"\nexec "{sys.executable}" "$@"\n'
        )

        result = self.run_hook("claude", clone)

        self.assert_default_branch_script_ran(result)
        self.assertEqual(cwd_log.read_text(encoding="utf-8"), "/\n")

    def test_loader_denies_and_says_to_install_git_when_no_git_is_on_the_trusted_path(self):
        clone = self.make_hooked_clone(MARKER_SCRIPT)
        for agent in AGENTS:
            with self.subTest(agent=agent):
                result = self.run_hook(agent, clone, environment={"PATH": str(self.bin_folder)})

                self.assert_denied(agent, result, "No git on PATH outside the project; install Git")

    def test_loader_denies_when_the_default_branch_ref_is_missing(self):
        clone = self.make_hooked_clone(MARKER_SCRIPT)
        self.git(clone, "remote", "set-head", "origin", "--delete")
        self.git(clone, "update-ref", "-d", "refs/remotes/origin/main")
        for agent in AGENTS:
            with self.subTest(agent=agent):
                result = self.run_hook(agent, clone)

                self.assert_denied(agent, result, "refs/remotes/origin/main", FETCH_FIX)

    def test_loader_denies_when_the_default_branch_lacks_a_hook_module(self):
        for module in LOADED_MODULES:
            clone = self.make_hooked_clone(name=f"without-{module}")
            self.publish_script(clone, None, module=module)
            for agent in AGENTS:
                with self.subTest(module=module, agent=agent):
                    result = self.run_hook(agent, clone)

                    self.assert_denied(
                        agent, result, f"cannot read scripts/{module}.py on", "git fetch origin"
                    )

    def test_loader_denies_when_a_hook_module_is_empty_on_the_default_branch(self):
        for module in LOADED_MODULES:
            with self.subTest(module=module):
                clone = self.make_hooked_clone(name=f"empty-{module}")
                self.publish_script(clone, "", module=module)

                result = self.run_hook("claude", clone)

                self.assert_denied("claude", result, f"scripts/{module}.py on", "is empty")

    def test_loader_denies_when_the_script_raises(self):
        clone = self.make_hooked_clone(
            "def hook(agent, input_text, commit):\n"
            "    raise ValueError('broken \\x1b[2J script')\n"
        )
        for agent in AGENTS:
            with self.subTest(agent=agent):
                result = self.run_hook(agent, clone)

                self.assert_denied(agent, result, "broken \\x1b[2J script")

    def test_loader_denies_when_the_script_exits_instead_of_answering(self):
        clone = self.make_hooked_clone("raise SystemExit(0)\n")

        result = self.run_hook("codex", clone)

        self.assert_denied("codex", result, "SystemExit")

    def test_loader_denies_a_malformed_answer_from_the_script(self):
        clone = self.make_hooked_clone(
            "def hook(agent, input_text, commit):\n    return None\n"
        )

        result = self.run_hook("codex", clone)

        self.assert_denied("codex", result, "TypeError")

    def test_loader_denies_input_that_is_not_json(self):
        clone = self.make_hooked_clone()
        for agent in AGENTS:
            with self.subTest(agent=agent):
                result = self.run_hook(agent, clone, "not json")

                self.assert_denied(agent, result, "the hook input")

    def test_loader_denies_when_the_deadline_passes_inside_the_script(self):
        clone = self.make_hooked_clone(
            "import time\n\n\ndef hook(agent, input_text, commit):\n"
            "    time.sleep(30)\n"
        )
        for agent in AGENTS:
            with self.subTest(agent=agent):
                started = time.monotonic()

                result = self.run_hook(agent, clone, deadline_seconds=1)

                self.assert_denied(agent, result, "no decision within 1 seconds")
                self.assertLess(time.monotonic() - started, 10)

    def hang_git_on(self, argument_pattern):
        """Makes git calls matching `argument_pattern` hang; returns the file with their PID."""
        pid_file = self.root / "hanging-git-pid"
        hanging_git = self.bin_folder / "git"
        hanging_git.write_text(
            f'#!/bin/sh\ncase "$*" in {argument_pattern}) echo $$ >"{pid_file}"; '
            f'exec /bin/sleep 30;; esac\nexec "{shutil.which("git")}" "$@"\n',
            encoding="utf-8",
        )
        hanging_git.chmod(0o755)
        return pid_file

    def assert_process_ended(self, pid_file):
        with self.assertRaises(ProcessLookupError):
            os.kill(int(pid_file.read_text(encoding="utf-8")), 0)

    def test_loader_denies_and_kills_git_when_the_deadline_passes_during_its_own_call(self):
        clone = self.make_hooked_clone(MARKER_SCRIPT)
        pid_file = self.hang_git_on("*show-ref*")

        result = self.run_hook("claude", clone, deadline_seconds=1)

        self.assert_denied("claude", result, "no decision within 1 seconds")
        self.assert_process_ended(pid_file)

    def test_loader_deadline_also_ends_a_git_call_of_a_hook_module(self):
        clone = self.make_hooked_clone(
            "import autonomy\n\n\n"
            "def hook(agent, input_text, commit):\n"
            "    environment = autonomy.clean_git_environment(None)\n"
            '    autonomy.run_git(".", ["log", "-1"], environment)\n'
            '    return "", "", 0\n'
        )
        pid_file = self.hang_git_on('*"log -1"*')

        result = self.run_hook("claude", clone, deadline_seconds=1)

        self.assert_denied("claude", result, "no decision within 1 seconds")
        self.assert_process_ended(pid_file)


class HookCommandTextTest(unittest.TestCase):
    def test_generated_hook_command_names_no_machine_path(self):
        for agent in AGENTS:
            with self.subTest(agent=agent):
                command = autonomy_hook_command.autonomy_hook_command(agent)

                for machine_path in (str(SCRIPTS_FOLDER.parent), str(Path.home()), sys.executable):
                    self.assertNotIn(machine_path, command)
                self.assertLess(
                    command.index("export PATH"), command.index("command -v python3 >/dev/null || ")
                )
                self.assertIn(" python3 -I -c ", command)


class CommandLineScriptTest(unittest.TestCase):
    def test_the_command_line_script_still_runs_isolated_without_its_folder_on_sys_path(self):
        with tempfile.TemporaryDirectory() as folder:
            result = subprocess.run(
                [sys.executable, "-I", str(SCRIPTS_FOLDER / "autonomy.py"), "status"],
                cwd=folder,
                capture_output=True,
                text=True,
                check=False,
            )

        self.assertEqual((result.returncode, result.stderr), (2, ""))
        self.assertIn("Active mode: guarded (could not decide)", result.stdout)


def find_imports_outside(source, allowed_modules):
    """Returns the imported module names that are neither standard library nor allowed."""
    imported = []
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Import):
            imported += [alias.name for alias in node.names]
        elif isinstance(node, ast.ImportFrom):
            imported.append("." * node.level + (node.module or ""))
    return [
        name
        for name in imported
        if name.split(".")[0] not in sys.stdlib_module_names and name not in allowed_modules
    ]


class HookModuleImportTest(unittest.TestCase):
    def test_hook_modules_import_only_the_standard_library_and_modules_loaded_before_them(self):
        loaded = ("autonomy", *autonomy.HOOK_MODULES)
        for index, module in enumerate(loaded):
            with self.subTest(module=module):
                source = (SCRIPTS_FOLDER / f"{module}.py").read_text(encoding="utf-8")

                self.assertEqual(find_imports_outside(source, loaded[:index]), [])

    def test_the_import_check_reports_repository_and_relative_imports(self):
        source = "import os\nimport agent_setup\nfrom . import autonomy\nimport autonomy\n"

        outside = find_imports_outside(source, ("autonomy",))

        self.assertEqual(outside, ["agent_setup", "."])


class HookEntryTest(TemporaryGitTestCase):
    def test_hook_denies_an_unknown_agent(self):
        reply = autonomy_hooks.hook("unknown", "{}", "0" * 40)

        self.assertEqual(reply.exit_code, 2)
        self.assertIn('"permissionDecision": "deny"', reply.stdout)
        self.assertIn("unknown agent", reply.stderr)

    def test_hook_ceiling_comes_from_the_given_commit_without_a_self_check(self):
        clone = self.make_clone_of_origin(context_with_max_mode("auto"), with_script=False)
        commit = self.git(clone, "rev-parse", "HEAD")
        self.commit_context(clone, context_with_max_mode("yolo"))
        self.git(clone, "push", "--quiet", "origin", "HEAD")

        with mock.patch.object(autonomy_hooks, "DEFAULT_BRANCH_REF", "refs/remotes/origin/main"):
            ceiling = autonomy_hooks.read_hook_ceiling(
                clone, commit, home_dir=self.home, system_config_file=self.system_config
            )

        self.assertEqual(
            (ceiling.mode, ceiling.decided, ceiling.source),
            ("auto", True, "project-context.toml on refs/remotes/origin/main"),
        )

    def test_script_without_a_file_reads_the_ceiling_when_the_self_check_is_off(self):
        clone = self.make_clone_of_origin(context_with_max_mode("auto"))
        pinned = types.ModuleType("autonomy_from_blob")
        source = Path(autonomy.__file__).read_text(encoding="utf-8")
        with mock.patch.dict(sys.modules, {pinned.__name__: pinned}):
            exec(compile(source, "<default branch>", "exec"), pinned.__dict__)

        ceiling = pinned.read_ceiling(
            clone,
            home_dir=self.home,
            system_config_file=self.system_config,
            compare_own_copy=False,
            commit=self.git(clone, "rev-parse", "HEAD"),
        )

        self.assertEqual((ceiling.mode, ceiling.decided), ("auto", True))


if __name__ == "__main__":
    unittest.main()
