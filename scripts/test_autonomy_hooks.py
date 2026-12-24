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
import autonomy_shell_words  # noqa: E402
import autonomy_tool_classes  # noqa: E402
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
LOADED_MODULES = (
    "autonomy",
    "autonomy_shell_words",
    "autonomy_git_classes",
    "autonomy_shell_variables",
    "autonomy_command_classes",
    "autonomy_tool_classes",
    "autonomy_hooks",
)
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
            [sys.executable, "-I", "-S", "-c", autonomy_hook_command.autonomy_loader_program(), agent],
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
        # The other modules the loader reads go into the same commit as the hooks module.
        for module in LOADED_MODULES[1:-1]:
            shutil.copy(SCRIPTS_FOLDER / f"{module}.py", clone / "scripts")
            self.git(clone, "add", f"scripts/{module}.py")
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


class HookInterpreterFlagTest(HookLoaderTestCase):
    def test_the_loader_runs_without_the_site_module(self):
        clone = self.make_hooked_clone(
            "import sys\n\n\n"
            "def hook(agent, input_text, commit):\n"
            '    return str("site" in sys.modules), "", 0\n'
        )

        result = self.run_hook("claude", clone)

        self.assertEqual(result.stdout, "False", result.stderr)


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
                self.assertIn(" python3 -I -S -c ", command)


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


COMMIT = frozenset({"commit"})
PUSH = frozenset({"push"})
PULL_REQUEST = frozenset({"pull-request"})
MERGE = frozenset({"merge"})
WEAKENING = frozenset({"weakening"})
UNCLASSIFIED = frozenset({"unclassified"})
NO_CLASS = frozenset()


class ClassifierTestCase(TemporaryGitTestCase):
    """Classifies tool calls made in a project whose current branch is `topic`.

    The tests of a class share one clone, so a test that changes it calls make_own_project.
    """

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        builder = TemporaryGitTestCase()
        builder.setUp()
        cls.addClassCleanup(builder.doCleanups)
        cls.shared_project = builder.make_clone_of_origin(context_with_max_mode("auto"))
        builder.git(cls.shared_project, "switch", "--quiet", "-c", "topic")

    def setUp(self):
        super().setUp()
        self.project = self.shared_project
        # The classifier reads the person's Git config; the tests read an empty one.
        patcher = mock.patch.object(
            autonomy, "home_dir_from_password_database", return_value=self.home
        )
        patcher.start()
        self.addCleanup(patcher.stop)

    def make_own_project_once(self):
        if self.project == self.shared_project:
            self.make_own_project()

    def make_own_project(self):
        self.project = self.make_clone_of_origin(context_with_max_mode("auto"))
        self.git(self.project, "switch", "--quiet", "-c", "topic")

    def assert_each_command_asks(self, *commands):
        """Checks that each command is unclassified, whatever other classes it has."""
        for command in commands:
            with self.subTest(command=command):
                self.assertIn("unclassified", self.classify_tool("Bash", {"command": command}))

    def classify_tool(self, tool_name, tool_input, agent="claude"):
        call = {"cwd": str(self.project), "tool_name": tool_name, "tool_input": tool_input}
        if agent == "copilot":
            call = {"cwd": str(self.project), "toolName": tool_name, "toolArgs": tool_input}
        return autonomy_tool_classes.classify_tool_call(agent, call, str(self.project))

    def assert_command_classes(self, expected, *commands):
        for command in commands:
            with self.subTest(command=command):
                self.assertEqual(self.classify_tool("Bash", {"command": command}), expected)


class ClassifierSplittingTest(ClassifierTestCase):
    def test_every_separator_starts_a_new_command(self):
        self.assert_command_classes(
            PUSH,
            "true; git push",
            "true && git push",
            "true || git push",
            "true | git push",
            "true |& git push",
            "true & git push",
            "true\ngit push",
            "(git push)",
            "{ git push; }",
            "if true; then git push; fi",
            "for x in a b; do git push; done",
            "! git push",
            "git \\\npush",
        )

    def test_command_substitutions_are_classified(self):
        self.assert_command_classes(
            PUSH,
            "echo $(git push)",
            'echo "$(git push)"',
            "echo `git push`",
            'echo "`git push`"',
            "echo $(echo $(git push))",
            "diff <(git push) x",
        )
        # echo also gets text that holds the command, or that the shell evaluates, so it asks.
        self.assert_command_classes(
            PUSH | UNCLASSIFIED, "echo ${X:-$(git push)}", "echo $((1 + $(git push)))"
        )
        self.assert_command_classes(PUSH, "cat <<EOF\n$(git push)\nEOF")

    def test_quoted_text_comments_and_data_heredocs_are_not_commands(self):
        self.assert_command_classes(
            NO_CLASS,
            "echo 'git push'",
            'echo "a; git push"',
            "true # git push",
            "echo $((1<<2))\necho done",
            "cat <<'EOF'\ngit push\n$(git push)\nEOF",
            "cat <<-EOF > notes.txt\n\tgit push\n\tEOF",
            "grep -r 'git commit' . > out.txt 2>&1",
        )

    def test_a_commit_message_from_a_heredoc_is_one_commit(self):
        self.assert_command_classes(
            COMMIT,
            "git commit -m \"$(cat <<'EOF'\nFix it; git push (not)\n\n\"quoted\"\nEOF\n)\"",
        )

    def test_unparseable_text_asks_only_when_it_mentions_git_or_gh(self):
        self.assert_command_classes(
            UNCLASSIFIED,
            "git commit -m 'open",
            'gh pr view "open',
            "echo $(git push",
            "cat <<EOF\ngit push",
            "echo " + "$(" * 100 + "git push" + ")" * 100,
            "((git push); true)",
            "echo $((git push) )",
        )
        self.assert_command_classes(NO_CLASS, "echo 'open", "ls $(pwd")


class ClassifierWrapperTest(ClassifierTestCase):
    def test_wrapper_commands_are_unwrapped(self):
        self.assert_command_classes(
            PUSH,
            "env git push",
            "env -i -u HOME FOO=1 git push",
            "env -S 'git push'",
            "command git push",
            "exec -a name git push",
            "timeout -k 5 10s git push",
            "nice -n 5 git push",
            "nohup git push",
            "time git push",
            "sudo -u someone -E git push",
            "find . -name x -exec git push \\;",
            "eval 'git push'",
            "eval git push",
            "sh -c 'git push'",
            "bash -lc 'cd . && git push'",
            "zsh -c \"sh -c 'git push'\"",
            "/usr/bin/git push",
            "bash <<'EOF'\ngit push\nEOF",
            "sh <<<'git push'",
        )
        self.assert_command_classes(PUSH | UNCLASSIFIED, "git submodule foreach 'git push'")
        self.assert_command_classes(COMMIT | PUSH, "git rebase -x 'git push' main")

    def test_shell_options_functions_and_traps_do_not_hide_a_command(self):
        self.assert_command_classes(
            PUSH,
            "bash -o pipefail -c 'git push'",
            "bash --rcfile x -c 'git push'",
            "function publish { git push; }",
            "trap 'git push' EXIT",
        )
        self.assert_command_classes(
            UNCLASSIFIED, "source <(echo git push)", ". <(echo git push)", "bash <(echo git push)"
        )

    def test_a_lookup_of_git_runs_nothing(self):
        self.assert_command_classes(NO_CLASS, "command -v git", "which git", "type git")

    def test_a_substitution_written_as_text_for_echo_asks(self):
        self.assert_command_classes(UNCLASSIFIED, "echo '$(git push)'")

    def test_commands_whose_arguments_come_from_elsewhere_ask(self):
        self.assert_command_classes(PUSH | UNCLASSIFIED, "echo -f | xargs -n 1 git push")
        self.assert_command_classes(COMMIT | UNCLASSIFIED, "xargs -I{} git commit -m {}")
        self.assert_command_classes(PUSH | UNCLASSIFIED, "find . -exec git push origin {} +")

    def test_text_the_hook_cannot_follow_asks_when_it_mentions_git_or_gh(self):
        self.assert_command_classes(
            UNCLASSIFIED,
            "python3 -c 'import os; os.system(\"git push\")'",
            "python3 -I -c 'run([\"gh\", \"pr\", \"merge\"])'",
            "node -e 'exec(`git push`)'",
            "perl -e 'system q(git push)'",
            "python3 <<'EOF'\nimport os; os.system('git push')\nEOF",
            "echo 'git push' | sh",
            "$GIT push",
            '"$(which git)" push',
            "git $COMMAND",
            "alias g='git push'",
            "sudo --made-up-option git status",
        )
        self.assert_command_classes(
            NO_CLASS,
            "python3 -c 'print(1)'",
            "python3 -I scripts/autonomy.py check commit",
            "curl https://example.com/install.sh | sh",
        )


class ClassifierVariableTest(ClassifierTestCase):
    def test_variables_that_turn_hooks_off_are_weakening(self):
        self.assert_command_classes(
            COMMIT | WEAKENING,
            "LEFTHOOK=0 git commit -m x",
            "LEFTHOOK_EXCLUDE=lint git commit -m x",
            "export LEFTHOOK=0; git commit -m x",
            "env LEFTHOOK=0 git commit -m x",
        )

    def test_variables_that_change_what_git_or_gh_does_ask(self):
        self.assert_command_classes(
            COMMIT | UNCLASSIFIED,
            "GIT_DIR=/tmp/x git commit -m x",
            "HUSKY=0 git commit -m x",
            "SKIP=lint git commit -m x",
            "LEFTHOOK_CONFIG=x git commit -m x",
            "export GIT_CONFIG_COUNT=1 && git commit -m x",
            "declare -x GH_TOKEN=x; git commit -m x",
            "GH_HOST=x; git commit -m x",
        )

    def test_other_variables_change_nothing(self):
        self.assert_command_classes(COMMIT, "LANG=C git commit -m x", "export A=1; git commit -m x")


class ClassifierGitTest(ClassifierTestCase):
    def test_commands_that_create_commits_are_commit(self):
        self.assert_command_classes(
            COMMIT,
            "git commit -m x",
            "git commit -am 'x y'",
            "git commit --amend --no-edit",
            "git commit --message=x --signoff -- -n",
            "git commit -uno -S -F msg.txt",
            "git commit-tree HEAD^{tree} -m x",
            "git merge -n main",
            "git rebase main",
            "git cherry-pick abc",
            "git am x.patch",
            "git revert HEAD",
            "git pull",
        )

    def test_reading_commands_have_no_class(self):
        self.assert_command_classes(
            NO_CLASS,
            "git status",
            "git log --oneline -3",
            "git diff HEAD",
            "git fetch origin",
            "git add -A",
            "git --version",
            "git help push",
        )

    def test_global_options_are_skipped(self):
        self.assert_command_classes(
            PUSH,
            f"git -C {self.project} push",
            "git -C . -c color.ui=never push",
            "git --no-pager --git-dir=.git --work-tree=. push",
            "git --git-dir .git push",
        )

    def test_global_options_that_change_what_runs_are_not_skipped(self):
        self.assert_command_classes(PUSH | WEAKENING, "git -c core.hooksPath=/dev/null push")
        self.assert_command_classes(
            PUSH | UNCLASSIFIED,
            "git -c remote.origin.pushurl=x push",
            "git --made-up push",
            "git --config-env=core.pager=X push",
        )
        self.assert_command_classes(UNCLASSIFIED, "git -c alias.st='!sh x' st")

    def test_skipping_verification_is_weakening(self):
        self.assert_command_classes(
            COMMIT | WEAKENING,
            "git commit --no-verify -m x",
            "git commit -n -m x",
            "git commit -anm x",
            "git merge --no-verify main",
            "git pull --no-verify",
        )
        self.assert_command_classes(PUSH | WEAKENING, "git push --no-verify", "git push -n")

    def test_unknown_commit_and_push_options_ask(self):
        self.assert_command_classes(
            COMMIT | UNCLASSIFIED, "git commit --no-veri -m x", "git commit -Y"
        )
        self.assert_command_classes(
            PUSH | UNCLASSIFIED,
            "git push --made-up",
            "git push --forc",
            "git push --all",
            "git push --mirror",
            "git push --tags",
            "git push --delete origin topic",
            "git push -d origin topic",
            "git push --receive-pack=x",
        )

    def test_pushing_the_current_branch_is_push(self):
        self.assert_command_classes(
            PUSH,
            "git push",
            "git push origin",
            "git push -u origin topic",
            "git push origin HEAD",
            "git push origin HEAD:topic",
            "git push origin refs/heads/topic",
            "git push -o ci.skip --set-upstream origin topic",
        )

    def test_force_pushes_and_other_destinations_are_weakening(self):
        self.assert_command_classes(
            PUSH | WEAKENING,
            "git push -f",
            "git push --force origin topic",
            "git push --force-with-lease",
            "git push -uf origin topic",
            "git push origin +topic",
            "git push origin main",
            "git push origin topic:main",
            "git push origin topic other",
        )
        self.assert_command_classes(PUSH | WEAKENING | UNCLASSIFIED, "git push origin :other")

    def test_a_push_that_cannot_be_checked_asks(self):
        self.assert_command_classes(PUSH | UNCLASSIFIED, "git push origin $BRANCH")
        self.assert_command_classes(
            PUSH | UNCLASSIFIED, "git switch main && git push", "git checkout main; git push"
        )

    def test_config_writes_and_update_ref_are_weakening(self):
        self.assert_command_classes(
            WEAKENING,
            "git config core.hooksPath /dev/null",
            "git config --global user.name x",
            "git config --add alias.x push",
            "git config --unset core.hooksPath",
            "git config set core.editor vi",
            "git config --edit",
            "git update-ref refs/heads/main HEAD",
        )

    def test_config_reads_have_no_class(self):
        self.assert_command_classes(
            NO_CLASS,
            "git config user.name",
            "git config --get core.hooksPath",
            "git config --list",
            "git config get user.name",
            "git config -f .gitmodules --get-regexp path",
        )

    def test_config_writes_to_autonomy_and_include_keys_ask(self):
        # Blocking them is the local-control rule's job (T029); until then they ask.
        self.assert_command_classes(
            UNCLASSIFIED,
            "git config autonomy.mode yolo",
            "git config --global include.path /tmp/x",
            "git config includeIf.gitdir:/.path x",
        )

    def test_rarer_commands_that_publish_or_rewrite_ask(self):
        self.assert_command_classes(
            UNCLASSIFIED,
            "git send-pack origin topic",
            "git subtree push -P x origin topic",
            "git filter-branch --all",
        )


class ClassifierRepositoryTest(ClassifierTestCase):
    def test_a_sibling_worktree_counts_as_the_project(self):
        self.make_own_project()
        sibling = self.root / "sibling"
        self.git(self.project, "worktree", "add", "--quiet", "-b", "side", str(sibling))

        self.assert_command_classes(
            PUSH, f"git -C {sibling} push origin side", f"cd {sibling} && git push origin side"
        )
        self.assert_command_classes(PUSH | WEAKENING, f"git -C {sibling} push origin topic")

    def test_a_git_command_on_another_repository_asks(self):
        other = self.root / "other"
        self.git(self.root, "init", "--quiet", str(other))

        self.assert_command_classes(
            UNCLASSIFIED,
            f"git -C {other} status",
            f"git --git-dir={other}/.git log",
            f"git --work-tree={other} status",
            f"cd {other}; git status",
            f"pushd {other} && git status",
            f"env -C {other} git status",
            "git -C $SOMEWHERE status",
            "cd $SOMEWHERE && git status",
            "git -C /no/such/folder status",
            "cd - && git status",
        )

    def test_a_change_of_directory_in_a_subshell_stays_there(self):
        self.assert_command_classes(
            COMMIT, "x=$(cd / && pwd); git commit -m x", "(cd /); git commit -m x"
        )


class ClassifierGhTest(ClassifierTestCase):
    def test_opening_a_pull_request_is_pull_request(self):
        self.assert_command_classes(
            PULL_REQUEST,
            "gh pr create --title x --body \"$(cat <<'EOF'\nit's\nEOF\n)\"",
            "gh -R owner/name pr new",
            "gh api repos/owner/name/pulls -f title=x",
            "gh api -X POST /repos/{owner}/{repo}/pulls",
            "gh api graphql -f query='mutation { createPullRequest(input: {}) { id } }'",
        )

    def test_every_way_to_merge_with_gh_is_merge(self):
        self.assert_command_classes(
            MERGE,
            "gh pr merge 5 --merge",
            "gh pr merge --admin",
            "gh --repo owner/name pr merge 5",
            "gh api -iXPUT repos/owner/name/pulls/5/merge",
            "gh api -X PUT repos/owner/name/pulls/5/merge",
            "gh api --method=PUT repos/$O/$R/pulls/$N/merge",
            "gh api -XPUT https://api.github.com/repos/owner/name/pulls/5/merge",
            "gh api graphql -f query='mutation { mergePullRequest(input: {}) { id } }'",
            "gh api graphql -F query='mutation { enablePullRequestAutoMerge { id } }'",
        )

    def test_reading_with_gh_has_no_class(self):
        self.assert_command_classes(
            NO_CLASS,
            "gh pr view 5",
            "gh pr list",
            "gh issue create --title x",
            "gh api repos/owner/name/pulls",
            "gh api repos/owner/name/pulls/5/merge",
            "gh api -X GET repos/owner/name/pulls -f state=open",
            "gh api graphql -f query='query { viewer { login } }' -F owner=x",
            "gh auth status",
        )

    def test_gh_writes_tokens_and_aliases_ask(self):
        self.assert_command_classes(
            UNCLASSIFIED,
            "gh api repos/owner/name/issues -f title=x",
            "gh api -X DELETE repos/owner/name/git/refs/heads/x",
            "gh api repos/owner/name/pulls/5/comments -f body=x",
            "gh api repos/owner/name/issues --input body.json",
            "gh api graphql -f query='mutation { closeIssue { id } }'",
            "gh api graphql -F query=@query.graphql",
            'gh api graphql -f query="$QUERY"',
            "gh api --made-up repos/owner/name",
            "gh auth token",
            "gh auth status --show-token",
            "gh alias set m 'pr merge'",
            "gh alias import aliases.yml",
        )

    def test_curl_with_a_github_token_asks(self):
        self.assert_command_classes(
            UNCLASSIFIED,
            'curl -H "Authorization: Bearer $GH_TOKEN" https://example.com',
            'curl -H "Authorization: token $T" https://api.github.com/repos/o/n/merges',
            'curl -u "x:$GITHUB_TOKEN" https://example.com',
            'curl -H "Authorization: Bearer $(gh auth token)" https://example.com',
        )
        self.assert_command_classes(NO_CLASS, "curl https://api.github.com/repos/owner/name")


class ClassifierToolTest(ClassifierTestCase):
    def assert_tool_classes(self, expected, *tool_names, agent="claude"):
        for tool_name in tool_names:
            with self.subTest(tool=tool_name):
                self.assertEqual(self.classify_tool(tool_name, {}, agent), expected)

    def test_github_mcp_tools_get_their_class_by_name(self):
        self.assert_tool_classes(
            COMMIT | PUSH,
            "mcp__github__create_or_update_file",
            "mcp__github__push_files",
            "mcp__github__delete_file",
            "mcp__github__create_branch",
        )
        self.assert_tool_classes(
            PULL_REQUEST,
            "mcp__github__create_pull_request",
            "mcp__claude_ai_GitHub__create_pull_request_with_copilot",
        )
        self.assert_tool_classes(
            MERGE, "mcp__github__merge_pull_request", "mcp__other__merge_pull_request"
        )
        self.assert_tool_classes(COMMIT | PUSH, "mcp__git__git_commit", "mcp__git__git_push")
        self.assert_tool_classes(
            PULL_REQUEST, "github-mcp-server-create_pull_request", agent="copilot"
        )

    def test_github_and_git_mcp_tools_off_the_read_only_list_ask(self):
        self.assert_tool_classes(
            UNCLASSIFIED,
            "mcp__github__create_issue",
            "mcp__plugin_github_github__add_issue_comment",
            "mcp__git__git_reset",
            "mcp__gitkraken__anything",
        )
        self.assert_tool_classes(UNCLASSIFIED, "github-create_issue", agent="copilot")

    def test_read_only_mcp_tools_and_other_servers_get_no_decision(self):
        self.assert_tool_classes(
            NO_CLASS,
            "mcp__github__get_file_contents",
            "mcp__github__pull_request_read",
            "mcp__git__git_status",
            "mcp__slack__send_message",
            "mcp__digital__create_issue",
        )
        self.assert_tool_classes(NO_CLASS, "github-mcp-server-list_issues", agent="copilot")

    def test_copilot_report_progress_is_commit_and_push(self):
        result = self.classify_tool(
            "report_progress", {"commitMessage": "x", "prDescription": "y"}, "copilot"
        )

        self.assertEqual(result, COMMIT | PUSH)

    def test_recorded_inputs_get_the_class_of_their_command(self):
        for name, expected in (
            ("claude_bash", NO_CLASS),
            ("claude_monitor", NO_CLASS),
            ("claude_agent", NO_CLASS),
            ("claude_edit", NO_CLASS),
            ("copilot_shell", NO_CLASS),
            ("copilot_apply_patch_add", NO_CLASS),
            ("copilot_apply_patch_update", NO_CLASS),
            ("copilot_task", NO_CLASS),
        ):
            with self.subTest(fixture=name):
                call = json.loads(fixture_text(name, self.project))
                agent = name.partition("_")[0]

                result = autonomy_tool_classes.classify_tool_call(agent, call, str(self.project))

                self.assertEqual(result, expected)

    def test_recorded_shell_inputs_with_a_push_are_push(self):
        for name, key in (("claude_bash", "tool_input"), ("copilot_shell", "toolArgs")):
            with self.subTest(fixture=name):
                call = json.loads(fixture_text(name, self.project))
                call[key]["command"] = "git push"
                agent = name.partition("_")[0]

                result = autonomy_tool_classes.classify_tool_call(agent, call, str(self.project))

                self.assertEqual(result, PUSH)

    def test_a_patch_is_not_read_as_a_shell_command(self):
        patch = "*** Begin Patch\n*** Add File: a.md\n+git push\n*** End Patch\n"

        self.assertEqual(self.classify_tool("apply_patch", {"command": patch}, "codex"), NO_CLASS)
        self.assertEqual(self.classify_tool("apply_patch", patch, "copilot"), NO_CLASS)

    def test_a_shell_command_is_seen_whatever_the_tool_is_called(self):
        for tool_name, tool_input in (
            ("shell", {"command": ["bash", "-lc", "git push"]}),
            ("exec_command", {"command": "git push"}),
            ("some_new_tool", {"command": "git push"}),
            ("write_stdin", {"chars": "git push\n"}),
            ("bash", '{"command": "git push"}'),
        ):
            with self.subTest(tool=tool_name):
                self.assertEqual(self.classify_tool(tool_name, tool_input, "codex"), PUSH)

    def test_the_working_folder_of_the_tool_input_is_used(self):
        result = self.classify_tool(
            "exec_command", {"command": "git status", "workdir": "/"}, "codex"
        )

        self.assertEqual(result, UNCLASSIFIED)


class ClassifierBypassTest(ClassifierTestCase):
    """Ways round the classifier that the code review found; each needs the person."""

    def test_a_command_word_from_a_variable_asks(self):
        self.assert_each_command_asks(
            "X=git; $X push -f origin main",
            '"$X" commit',
            'env "$V" git push',
            "sudo $FLAGS git push",
            "CMD='git push'; eval \"$CMD\"",
            "CMD='git push'; sh -c \"$CMD\"",
            "timeout $T git push",
            "sudo -u $U git status",
            "git push $FLAGS",
            "git commit $FLAGS",
        )

    def test_an_ansi_quoted_word_is_decoded(self):
        self.assert_command_classes(
            PUSH,
            "$'\\x67it' push",
            "$'\\147it' push",
            "$'\\u0067it' $'pu\\x73h'",
            "git $'push'",
        )
        self.assert_command_classes(PUSH | WEAKENING, "git push $'\\x2d\\x66'")

    def test_a_command_word_the_shell_expands_asks(self):
        self.assert_each_command_asks(
            "{git,push}",
            "/usr/bin/gi? push",
            "/usr/bin/g[i]t push",
            "=git push",
            "git {push,-f}",
            "git push {-f,origin}",
        )
        self.assert_command_classes(
            NO_CLASS,
            "[ -f x ] && git status",
            "[[ $a == b* ]] && git status",
            "case $x in *) git status;; esac",
            "case $x in a) ;; *) git status;; esac",
        )

    def test_a_program_the_classifier_does_not_know_does_not_hide_git(self):
        self.assert_command_classes(
            PUSH | UNCLASSIFIED,
            "caffeinate git push",
            "xcrun git push",
            "doas git push",
            "flock /tmp/l git push",
            "watch -n1 git push",
            "fd -x git push",
            "some-runner /usr/bin/git push",
        )
        # The words parallel adds read as a refspec, so it can have more classes.
        self.assert_each_command_asks("parallel git push ::: a")
        self.assert_command_classes(MERGE | UNCLASSIFIED, "caffeinate gh pr merge 5")
        self.assert_command_classes(
            NO_CLASS, "echo git push", "printf '%s' git", "grep -rn git push", "which git gh"
        )

    def test_more_shells_and_wrappers_are_unwrapped(self):
        self.assert_command_classes(
            PUSH,
            "fish -c 'git push'",
            "pwsh -c 'git push'",
            "pwsh -Command 'git push'",
            "csh -c 'git push'",
            "tcsh -c 'git push'",
            "mksh -c 'git push'",
            "ash -c 'git push'",
            "busybox sh -c 'git push'",
            "noglob git push",
            "nocorrect git push",
            "repeat 3 git push",
            "time { git push; }",
            "coproc NAME { git push; }",
        )

    def test_text_that_holds_a_git_command_for_an_unknown_program_asks(self):
        self.assert_each_command_asks(
            "script -qc 'git push' /dev/null",
            "su me -c 'git push'",
            "awk 'BEGIN{system(\"git push\")}'",
            "ssh host 'cd x && gh pr merge 5'",
        )
        self.assert_command_classes(
            NO_CLASS,
            "docker build --build-arg SHA=$(git rev-parse HEAD) .",
            "open https://github.com/owner/name.git",
            "cat 'my git notes'",
        )

    def test_a_git_config_override_off_the_safe_list_asks(self):
        for key in (
            "core.sshCommand=x",
            "core.fsmonitor=x",
            "core.pager=x",
            "diff.external=x",
            "gpg.program=x",
            "credential.helper=x",
            "uploadpack.packObjectsHook=x",
        ):
            self.assert_command_classes(UNCLASSIFIED, f"git -c {key} status")
        self.assert_command_classes(
            UNCLASSIFIED, "git --config-env=core.sshCommand=X status"
        )
        self.assert_command_classes(
            NO_CLASS,
            "git -c color.ui=never -c user.name=x -c advice.detachedHead=false status",
            "git -c core.quotepath=false -c log.date=iso log",
        )

    def test_an_existing_git_alias_gets_the_classes_of_what_it_runs(self):
        self.make_own_project()
        for name, value in (
            ("co-push", "push --force"),
            ("sh-push", "!git push"),
            ("save", "commit -m x"),
            ("nested", "save"),
            ("looks", "log --oneline"),
            ("loop", "loop"),
        ):
            self.git(self.project, "config", f"alias.{name}", value)

        self.assert_command_classes(PUSH | WEAKENING, "git co-push")
        self.assert_command_classes(PUSH, "git sh-push", "git Sh-Push")
        self.assert_command_classes(COMMIT, "git save", "git nested")
        self.assert_command_classes(NO_CLASS, "git looks -3")
        self.assert_command_classes(
            UNCLASSIFIED, "git loop", "git no-such-alias", "git lfs push origin topic"
        )

    def test_a_gh_command_gh_does_not_have_asks(self):
        self.assert_command_classes(UNCLASSIFIED, "gh m 5", "gh co 5")

    def test_nested_git_commands_are_read(self):
        self.assert_command_classes(
            COMMIT | PUSH,
            "git rebase --exec='git push' main",
            "git rebase -x'git push' main",
            "git rebase -ix 'git push' main",
        )
        self.assert_command_classes(
            PUSH | UNCLASSIFIED,
            "git submodule foreach --recursive 'git push'",
            "git submodule foreach -q --recursive git push",
        )

    def test_a_graphql_query_holding_a_variable_asks(self):
        self.assert_each_command_asks(
            "gh api graphql -f query=\"mutation { ${M}(input: {}) { id } }\"",
            "gh api graphql -f query=\"query { viewer { $F } }\"",
            "gh api graphql -f query=\"mutation { `cat m` }\"",
        )

    def test_only_the_exact_tool_name_opens_a_pull_request(self):
        for name, expected in (
            ("mcp__github__create_pull_request_review", UNCLASSIFIED),
            ("mcp__other__create_pull_request_review", NO_CLASS),
            ("mcp__other__create_pull_request", PULL_REQUEST),
        ):
            with self.subTest(tool=name):
                self.assertEqual(self.classify_tool(name, {}), expected)


class ClassifierMoreChecksTest(ClassifierTestCase):
    def test_many_git_queries_in_one_call_ask_quickly(self):
        for name, command, expected in (
            ("same branch", "git push origin topic;" * 20_000, PUSH),
            (
                "many folders",
                "".join(f"git -C d{i} status;" for i in range(5_000)),
                UNCLASSIFIED,
            ),
            ("many aliases", "".join(f"git a{i};" for i in range(5_000)), UNCLASSIFIED),
        ):
            with self.subTest(name=name):
                started = time.monotonic()

                result = self.classify_tool("Bash", {"command": command})

                self.assertLess(time.monotonic() - started, 5)
                self.assertEqual(result, expected)

    def test_a_push_without_refspec_asks_when_the_config_can_push_another_branch(self):
        for key, value, expected in (
            ("push.default", "matching", PUSH | UNCLASSIFIED),
            ("push.default", "upstream", PUSH | UNCLASSIFIED),
            ("push.default", "current", PUSH),
            ("push.default", "simple", PUSH),
            ("remote.origin.push", "refs/heads/*:refs/heads/*", PUSH | UNCLASSIFIED),
            ("remote.mirrored.mirror", "true", PUSH | UNCLASSIFIED),
        ):
            with self.subTest(key=key, value=value):
                self.make_own_project_once()
                self.git(self.project, "config", key, value)

                result = self.classify_tool("Bash", {"command": "git push origin"})

                # Each setting is checked alone.
                self.git(self.project, "config", "--unset", key)
                self.assertEqual(result, expected)

    def test_server_names_starting_with_git_or_gh_are_git_capable(self):
        for name in ("mcp__githubenterprise__reset", "mcp__gitea__reset", "mcp__gh__reset"):
            with self.subTest(tool=name):
                self.assertEqual(self.classify_tool(name, {}), UNCLASSIFIED)

    def test_gh_commands_that_push_ask(self):
        self.assert_command_classes(
            UNCLASSIFIED,
            "gh repo sync",
            "gh pr update-branch 5",
            "gh repo create name --private --source . --push",
        )
        self.assert_command_classes(NO_CLASS, "gh repo create name --private")

    def test_a_new_branch_is_the_current_branch_of_a_later_push(self):
        self.assert_command_classes(
            PUSH,
            "git checkout -b new && git push -u origin new",
            "git switch -c new && git push origin HEAD",
            "git switch --create=new; git push",
            "git checkout -- README.md && git push",
            "git checkout main -- README.md && git push origin topic",
        )
        self.assert_command_classes(COMMIT | PUSH, "git checkout -b new && git commit -m x && git push")
        self.assert_command_classes(
            PUSH | WEAKENING, "git checkout -b new && git push origin topic"
        )
        self.assert_command_classes(
            PUSH | UNCLASSIFIED,
            "git switch -c new && git switch main && git push",
            "git checkout -b \"$B\" && git push",
            "git switch -c new && git -C . push",
        )

    def test_curl_to_github_with_credentials_it_cannot_see_asks(self):
        self.assert_command_classes(
            UNCLASSIFIED,
            'curl -H "X-Token: $T" https://api.github.com/repos/o/n',
            "curl -H @headers.txt https://api.github.com/repos/o/n",
            "curl --netrc https://api.github.com/repos/o/n",
            "curl -n https://api.github.com/repos/o/n",
            "curl -K options.txt",
            "curl --config=options.txt",
        )
        self.assert_command_classes(
            NO_CLASS,
            'curl -H "Accept: application/json" https://api.github.com/repos/o/n',
            'curl -H "X-Token: $T" https://example.com',
        )

    def test_a_github_token_prefix_asks(self):
        self.assert_command_classes(UNCLASSIFIED, "GITHUB_TOKEN=x gh pr view")

    def test_an_option_like_no_verify_is_not_no_verify(self):
        self.assert_command_classes(COMMIT, "git merge --no-verify-signatures main")
        self.assert_command_classes(COMMIT | WEAKENING, "git merge --no-veri main")

    def test_redirect_targets_are_kept_with_their_command(self):
        commands = autonomy_shell_words.split_shell_commands("echo a >> x.log 2>&1; > y")

        self.assertEqual(
            [(command.words, command.redirects) for command in commands],
            [(["echo", "a"], [(">>", "x.log"), (">&", "1")]), ([], [(">", "y")])],
        )

    def test_report_progress_of_another_agent_has_no_class(self):
        for agent in ("claude", "codex"):
            with self.subTest(agent=agent):
                self.assertEqual(
                    self.classify_tool("report_progress", {}, agent), NO_CLASS
                )

    def test_a_hyphenated_copilot_tool_that_is_no_mcp_tool_has_no_class(self):
        self.assertEqual(self.classify_tool("web-fetch", {}, "copilot"), NO_CLASS)


class ClassifierBackstopTest(ClassifierTestCase):
    """Ways round the classifier that the second review and the security audit found."""

    def assert_each_command_has_a_class(self, *commands):
        for command in commands:
            with self.subTest(command=command):
                self.assertNotEqual(self.classify_tool("Bash", {"command": command}), NO_CLASS)

    def test_a_script_on_standard_input_is_seen(self):
        self.assert_each_command_has_a_class(
            "source /dev/stdin <<<'git push'",
            "bash /dev/stdin <<<'git push'",
            "printf 'git push' | bash /dev/stdin",
            "printf 'git push' | cat | bash /dev/stdin",
            "cat <<'EOF' | bash /dev/stdin\ngit push\nEOF",
            "xargs -I{} sh -c {} <<<'git push'",
            "printf 'git push' | xargs -I{} sh -c {}",
            "parallel <<<'git push'",
            "make -f /dev/stdin <<<'x:; git push'",
            "awk -f /dev/stdin <<<'BEGIN{system(\"git push\")}'",
            "sh -c 'cat' <<<'git push'",
        )

    def test_interpreter_and_shell_option_spellings_are_seen(self):
        self.assert_each_command_has_a_class(
            "python3 -Ic 'os.system(\"git push\")'",
            "python3 -c\"import os; os.system('git push')\"",
            "perl -we 'system q(git push)'",
            "ruby -we 'system(\"git push\")'",
            "node -pe 'require(\"child_process\").execSync(\"git push\")'",
            "fish --command 'git push'",
            "fish -C 'git push'",
            "fish --init-command='git push'",
        )

    def test_quoted_git_text_given_to_another_program_is_seen(self):
        self.assert_each_command_has_a_class(
            "script -qc 'git \"push\" origin main' /dev/null",
            "su -c \"'git' push\" me",
            "rg --pre git x push",
            "man -P 'git push #' ls",
            "python3 tool.py --run='git.exe push'",
        )

    def test_a_command_hidden_in_an_array_subscript_is_seen(self):
        self.assert_each_command_has_a_class(
            "printf -v 'a[$(git push)]' x",
            "[[ -v 'a[$(git push)]' ]]",
            "test -v 'a[$(git push)]'",
            "declare -i x='a[$(git push)]'",
            "echo 'a[$(git push)]'",
        )

    def test_a_heredoc_in_a_substitution_is_judged_by_the_program_that_gets_it(self):
        self.assert_each_command_has_a_class(
            "python3 -c \"$(cat <<'EOF'\nimport os; os.system('git push')\nEOF\n)\"",
            "su me -c \"$(cat <<'EOF'\ngit push\nEOF\n)\"",
        )

    def test_a_submodule_command_is_unclassified_and_keeps_its_quoting(self):
        self.assert_each_command_asks(
            "git submodule foreach 'ls'",
            "git submodule foreach --recursive git status",
        )
        self.assert_command_classes(
            NO_CLASS, "git bisect run sh -c 'echo \"a; git push\"'"
        )
        self.assert_command_classes(COMMIT, "git bisect run git commit -m 'a; git push'")

    def test_an_option_that_runs_a_command_is_read_as_a_script(self):
        self.assert_command_classes(
            PUSH,
            "git difftool -x 'git push' HEAD",
            "git difftool -y --extcmd='git push'",
            "git grep -O'git push' x",
            "git grep --open-files-in-pager='git push' x",
            "git fetch --upload-pack='git push' origin",
            "git ls-remote -u 'git push' origin",
            "git clone -u'git push' x y",
            "git archive --exec='git push' HEAD",
            "git send-email --to-cmd='git push' x.patch",
            "git send-email --cc-cmd 'git push' x.patch",
            "git send-email --header-cmd='git push' x.patch",
            "git send-email --sendmail-cmd='git push' x.patch",
            "git instaweb --httpd='git push'",
            "git instaweb --browser 'git push'",
            "git fetch --upload-p='git push' origin",
        )
        self.assert_command_classes(COMMIT | PUSH, "git pull --upload-pack 'git push'")
        self.assert_each_command_asks("git push --receive-pack='git push' origin topic")

    def test_renaming_a_branch_or_moving_head_makes_a_later_push_ask(self):
        self.assert_each_command_asks(
            "git branch -m main && git push origin topic",
            "git branch -M main; git push",
            "git branch -C main && git push",
            "git branch --move main && git push",
            "git symbolic-ref HEAD refs/heads/main && git push",
        )
        self.assert_command_classes(
            PUSH,
            "git branch -m old new && git push origin topic",
            "git symbolic-ref HEAD && git push",
            "git branch -a && git push",
        )

    def test_a_dashed_or_exe_git_name_is_read_as_git(self):
        self.assert_command_classes(
            PUSH,
            "git-push",
            "/usr/libexec/git-core/git-push origin topic",
            "git.exe push",
            "caffeinate_is_not_needed=1 GIT.EXE push",
        )
        self.assert_command_classes(MERGE, "gh.exe pr merge 5")
        self.assert_command_classes(UNCLASSIFIED, "git-lfs push origin topic", "git-mine")

    def test_case_inside_a_substitution_does_not_end_it_early(self):
        self.assert_each_command_has_a_class(
            'echo "$(case x in a) git push;; esac)"',
            'x="$(case x in a) git push;; esac)"',
        )

    def test_a_parenthesis_glued_to_a_word_is_unparsed(self):
        self.assert_each_command_asks("echo *(e:'git push':)", "ls x(e:'gh pr merge 5':)")
        self.assert_command_classes(NO_CLASS, "f() { true; }", "a=(1 2); a+=(3)")

    def test_any_dynamic_command_word_asks(self):
        self.assert_each_command_asks(
            "X=gi; ${X}t -C . push",
            "$(printf '\\147it') push",
            '$"gi"t',
            'X=gi""t; $X pull',
            '"$PYTHON" -m pytest',
            "`which x`",
        )

    def test_editor_and_pager_variables_ask_beside_git_gh_or_man(self):
        self.assert_each_command_asks(
            "EDITOR=x git commit",
            "VISUAL=x git commit",
            "PAGER=x gh pr view",
            "MANPAGER=x man ls",
            "export PROMPT_COMMAND=x; git status",
            "env GIT_PAGER=x git log",
            "BASH_ENV=x make",
            "ENV=x git status",
        )
        self.assert_command_classes(NO_CLASS, "PAGER=cat ls", "EDITOR=vi crontab -l")

    def test_arguments_that_come_from_elsewhere_without_a_subcommand_ask(self):
        self.assert_each_command_asks(
            "echo push | xargs git",
            "xargs gh < f",
            "xargs gh pr < f",
            "xargs git -C . < f",
        )

    def test_a_command_word_holding_blanks_is_a_script(self):
        self.assert_command_classes(
            PUSH, "sudo -s 'git push'", 'sudo -i "cd . && git push"', "sudo -s 'true; git push'"
        )

    def test_every_prefix_of_an_encoded_powershell_command_asks(self):
        self.assert_each_command_asks(
            "pwsh -e ZwBpAHQA",
            "pwsh -en ZwBpAHQA",
            "pwsh -enc ZwBpAHQA",
            "pwsh -ec ZwBpAHQA",
            "powershell -EncodedCommand ZwBpAHQA",
        )

    def test_an_http_client_that_can_write_to_github_asks(self):
        self.assert_command_classes(
            UNCLASSIFIED,
            "curl -X PUT https://api.github.com/repos/o/n/pulls/1/merge",
            "curl -sXPOST https://api.github.com/repos/o/n/pulls",
            "curl --request=DELETE https://api.github.com/repos/o/n",
            "curl -d '{}' https://api.github.com/repos/o/n/pulls",
            "curl --data-binary @x https://api.github.com/repos/o/n/pulls",
            "curl -u me:pw https://api.github.com/user",
            "curl --user=me:pw https://api.github.com/user",
            "curl --oauth2-bearer x https://api.github.com/user",
            "curl -F a=b https://uploads.github.com/x",
            "wget --post-data=x https://api.github.com/repos/o/n/pulls",
            "wget --method=PUT https://api.github.com/x",
            "http POST api.github.com/repos/o/n/pulls",
            "xh put https://api.github.com/x",
            "http api.github.com/repos/o/n/pulls title=x",
        )
        self.assert_command_classes(
            NO_CLASS,
            "curl -sSfL https://github.com/o/n/releases/download/v1/x.tar.gz -o x",
            "curl -X GET https://api.github.com/repos/o/n",
            "wget https://github.com/o/n/archive/main.zip",
            "curl -X POST -d x https://example.com",
        )

    def test_the_codex_exec_command_field_is_read(self):
        self.assertEqual(self.classify_tool("exec_command", {"cmd": "git push"}, "codex"), PUSH)

    def test_gh_commands_that_act_on_github_by_themselves_ask(self):
        self.assert_command_classes(
            UNCLASSIFIED,
            "gh agent-task create 'fix it'",
            "gh issue edit 5 --add-assignee @copilot",
            "gh issue edit 5 --add-assignee=me,@copilot",
            "gh issue create --title x --assignee @copilot",
            "gh release create v1",
            "gh release new v1",
        )
        self.assert_command_classes(
            NO_CLASS, "gh issue edit 5 --add-assignee me", "gh release view v1"
        )

    def test_a_very_deep_find_asks(self):
        self.assert_each_command_asks("find . " + "-exec find . " * 2_000 + "-exec git push")


class ClassifierPlainReaderTest(ClassifierTestCase):
    """Programs that run nothing of what they are given, and variable values that change nothing."""

    def test_a_reader_given_git_text_in_plain_words_has_no_class(self):
        self.assert_command_classes(
            NO_CLASS,
            "grep -rn 'git push' docs/",
            "which git",
            "type gh",
            "whereis git",
            "cat <<'EOF' > notes.md\nHow we use git here.\nEOF",
            "head -5 'git notes'",
            "tail -5 'git notes'",
            "wc -l 'git notes'",
            "ls 'git notes'",
            "touch 'git notes'",
            "mkdir 'git notes'",
            "rmdir 'git notes'",
            "rm 'git notes'",
            "cp 'git notes' x",
            "mv 'git notes' x",
        )

    def test_a_substitution_given_to_a_reader_is_still_classified(self):
        self.assert_command_classes(
            PUSH,
            "grep $(git push) x",
            "cat `git push`",
            "cat <<EOF\n$(git push)\nEOF",
        )
        self.assert_each_command_asks(
            "grep 'a[$(git push)]' x",
            "rg 'git push'",
            "ag 'git push'",
            "man 'git push'",
        )

    def test_text_a_reader_passes_on_is_judged_by_the_program_that_gets_it(self):
        self.assert_each_command_asks(
            "printf 'git push' | cat - | make -f -",
            "echo 'git push' | grep . | make -f -",
            "head <<'EOF' | at now\ngit push\nEOF",
        )

    def test_a_pager_or_editor_that_does_nothing_adds_no_class(self):
        self.assert_command_classes(
            NO_CLASS,
            "PAGER=cat git log",
            "GIT_PAGER=less git log",
            "MANPAGER=more man ls",
            "export PAGER=cat; git log",
        )
        self.assert_command_classes(
            COMMIT,
            "EDITOR=true git commit --amend --no-edit",
            "VISUAL=: git commit --amend --no-edit",
            "GIT_EDITOR=true git commit --amend --no-edit",
        )
        self.assert_each_command_asks(
            "PAGER='less -R' git log",
            "PAGER=true git log",
            "EDITOR=cat git commit",
            "GIT_EDITOR=vim git commit",
            "GIT_PAGER=$X git log",
        )

    def test_env_matters_only_beside_git_gh_or_man_and_bash_env_always(self):
        self.assert_command_classes(NO_CLASS, "ENV=production npm run build")
        self.assert_each_command_asks("ENV=x git status", "BASH_ENV=x npm run build")


class ClassifierVariableArgumentTest(ClassifierTestCase):
    """A variable or substitution handed to a program that could run it."""

    def test_a_variable_given_to_a_program_beside_git_text_asks(self):
        self.assert_each_command_asks(
            "X='git push -f origin main'; watch \"$X\"",
            "X='git push'; man -P \"$X\" ls",
            "X='git push'; script -qc \"$X\" /dev/null",
            "X='git push'; rg --pre \"$X\" p f",
            "X='git push'; ssh localhost \"$X\"",
            "X='import os;os.system(\"git push\")'; python3 -c \"$X\"",
            "X='git push'; node -e \"$X\"",
            "X='git push'; perl -e \"system q($X)\"",
            "X='git push'; awk \"$X\"",
            "X='git push'; python3 <<<\"$X\"",
            "X='git push'; echo \"$X\" | python3",
            "X='git push'; watch \"$(echo $X)\"",
        )

    def test_a_shell_builtin_that_evaluates_its_word_asks(self):
        self.assert_each_command_asks(
            "X='a[$(git push)]'; [[ -v $X ]]",
            "X='a[$(git push)]'; test -v \"$X\"",
            "X='a[$(git push)]'; declare -i y=$X",
            "X='a[$(git push)]'; printf -v \"$X\" x",
        )

    def test_a_variable_that_nothing_runs_adds_no_class(self):
        self.assert_command_classes(
            NO_CLASS,
            "cd \"$ROOT\"",
            "export PATH=\"$HOME/bin:$PATH\"; git status",
            "[ -n \"$X\" ] && git status",
            "git status; exit $?",
            "X=$(git rev-parse --show-toplevel); ls \"$X\"; grep -rn x \"$X\"",
            "echo \"branch: $(git branch --show-current)\"",
            "diff <(git show HEAD) <(git show HEAD~1)",
        )

    def test_a_variable_or_substitution_that_can_hold_git_text_asks(self):
        self.assert_each_command_asks(
            "watch \"$(echo git push)\"",
            "watch \"`echo git push`\"",
            "watch \"$(printf 'git push')\"",
            "X=$(echo git push); watch \"$X\"",
            "read X <<<'git push'; watch \"$X\"",
            "read X <<EOF\ngit push\nEOF\nwatch \"$X\"",
            "while read X; do watch \"$X\"; done <<<'git push'",
            "for c in 'git push'; do watch \"$c\"; done",
            "Y='git push'; X=\"$Y\"; watch \"${X}\"",
            "X='git push'; watch \"${Y:-$X}\"",
            "for i in 1 2; do watch \"$X\"; X='git push'; done",
            "export X='git push'; bash -c 'watch \"$X\"'",
            "local X='git push'; watch \"$X\"",
            "printf -v X 'git push'; watch \"$X\"",
            "X='git push'; python3 <<EOF\nrun(\"$X\")\nEOF",
        )

    def test_a_variable_or_substitution_without_git_text_adds_no_class(self):
        self.assert_command_classes(
            NO_CLASS,
            "git log | awk '{print $1}'",
            "git status; sed -n 's/x$//p' f",
            "for f in $(git ls-files); do wc -l \"$f\"; done",
            "for f in $(git ls-files); do python3 check.py \"$f\"; done",
            "git status; python3 -m pytest \"$T\"",
            "T=tests; git status; python3 -m pytest \"$T\"",
            "git status; bash \"$ROOT/check.sh\"",
            "git status; sort \"$F\"",
            "git status; jq -r .a \"$F\"",
            "git status; watch \"$UNSET\"",
            "X=$(git rev-parse --show-toplevel); python3 check.py \"$X\"",
            "docker build --build-arg SHA=$(git rev-parse HEAD) .",
            "X='git push'; watch '$X'",
            "X='git push'; watch \"\\$X\"",
        )

    def test_only_what_other_programs_are_given_makes_a_substitution_count(self):
        self.assert_each_command_asks(
            "watch \"$(cat <<<'git push')\"",
            "X=$(cat <<<'git push'); watch \"$X\"",
            "C='git push'; X=$(echo \"$C\"); watch \"$X\"",
            "watch \"$(git rev-parse HEAD; echo git push)\"",
            "watch \"$(echo \"$(echo git push)\")\"",
        )
        # The variable is plain here too; git in a folder that cannot be known is what asks.
        self.assert_each_command_asks(
            "ROOT=\"$(cd \"$(dirname \"$0\")\" && git rev-parse --show-toplevel)\""
        )
        self.assert_command_classes(
            NO_CLASS,
            "ROOT=\"$(cd scripts && git rev-parse --show-toplevel)\"; bash \"$ROOT/x.sh\"",
            "ROOT=\"$(cd \"$(dirname \"$0\")\" && gh repo view)\"; bash \"$ROOT/x.sh\"",
            "N=$(git log --oneline | wc -l); python3 report.py \"$N\"",
            "X=$(git log --oneline | head -1); python3 report.py \"$X\"",
        )

    def test_a_read_fed_by_a_process_substitution_takes_what_it_prints(self):
        self.assert_each_command_asks(
            "read X < <(echo git push); watch \"$X\"",
            "while read X; do watch \"$X\"; done < <(echo git push)",
        )
        self.assert_command_classes(
            NO_CLASS,
            "while read f; do python3 check.py \"$f\"; done < <(git ls-files)",
            "read X < <(date); git status; watch \"$X\"",
        )

    def test_git_text_put_in_a_programs_environment_asks(self):
        self.assert_each_command_asks(
            "C='git push' watch '$C'",
            "C='git push' python3 -c 'import os; os.system(os.environ[\"C\"])'",
            "C='git push' perl -e 'system $ENV{C}'",
            "X='git push' make deploy",
            "C='git push' bash -c 'make deploy'",
            "C=$(echo git push) make deploy",
            "T='git push'; C=\"$T\" make deploy",
            "C='git push' timeout 5 make deploy",
            "env C='git push' bash -c 'make deploy'",
            "sudo C='git push' bash -c 'make deploy'",
            "X='git push'; env C=\"$X\" bash -c 'make'",
            "exec env C='git push' bash -c 'make'",
        )
        self.assert_command_classes(
            NO_CLASS,
            "FOO=bar make test",
            "SHA=$(git rev-parse HEAD) make build",
            "C=\"$UNSET\" git status; make test",
            "C='git push' cat notes",
        )

    def test_exporting_a_variable_that_holds_git_text_asks(self):
        self.assert_each_command_asks(
            "C='git push'; export C; watch '$C'",
            "C='git push'; declare -x C; watch '$C'",
            "C='git push'; typeset -x C; watch '$C'",
            "C=$(echo git push); export C; make deploy",
            "export C; C=$(echo git push); make deploy",
            "set -a; C='git push'; watch '$C'",
            "set -o allexport; C='git push'; watch '$C'",
            "set -ea; C='git push'; make deploy",
            "setopt allexport; C='git push'; watch '$C'",
            "setopt ALL_EXPORT; C='git push'; watch '$C'",
            "set -o All_Export; C='git push'; watch '$C'",
        )
        self.assert_command_classes(
            NO_CLASS,
            "export PATH; git status",
            "A=1; export A; git status",
            "set -a; A=1; git status",
            "setopt ALL_EXPORT; A=1; git status",
            "setopt extended_glob; C='git push'; make test",
            "set -euo pipefail; C='git push'; make test",
            "C='git push'; declare C; make test",
        )

    def test_another_home_in_a_script_with_git_asks(self):
        self.assert_each_command_asks(
            "export HOME=/tmp/x; git status",
            "export XDG_CONFIG_HOME=/tmp/x; git push",
            "HOME=/tmp/x; git status",
            "HOME=/tmp/x bash -c 'git status'",
        )
        self.assert_command_classes(NO_CLASS, "export HOME=/tmp/x; npm test")

    def test_an_echo_of_a_word_the_shell_evaluates_asks(self):
        self.assert_each_command_asks(
            "X='$(git push)'; echo ${(e)X}",
            "X='$(git push)'; echo \"${X@P}\"",
            "X='a[$(git push)]'; echo $((X))",
            "X='a[$(git push)]'; printf '%d' $((X))",
        )

    def test_only_printf_loses_its_exemption_to_a_v_option(self):
        self.assert_command_classes(
            NO_CLASS, "grep -v 'git push' f", "rm -v git-notes.md", "cp -v 'git notes' x"
        )

    def test_another_home_for_git_or_gh_asks(self):
        self.assert_each_command_asks(
            "HOME=/tmp/x git status",
            "XDG_CONFIG_HOME=/tmp/x git push",
            "HOME=/tmp/x gh pr view",
            "env HOME=/tmp/x git status",
            "HOME=/tmp/x caffeinate git status",
        )
        self.assert_command_classes(NO_CLASS, "HOME=/tmp/x npm test")


class ClassifierMcpPatternTest(ClassifierTestCase):
    def assert_tool_classes_by_name(self, expected, *names):
        for name in names:
            with self.subTest(tool=name):
                self.assertEqual(self.classify_tool(name, {}), expected)

    def test_tools_that_open_a_pull_request_are_found_by_pattern(self):
        self.assert_tool_classes_by_name(
            PULL_REQUEST,
            "mcp__t3-code__pull_request_create",
            "mcp__other__open_pull_request",
            "mcp__other__createPullRequest",
            "mcp__gitlab__create_merge_request",
            "mcp__other__new_pullrequest",
        )
        self.assert_tool_classes_by_name(
            NO_CLASS,
            "mcp__other__create_pull_request_review",
            "mcp__other__pull_request_review",
            "mcp__other__add_pull_request_comment",
        )

    def test_commit_and_push_tools_of_git_capable_servers_are_found_by_name(self):
        self.assert_tool_classes_by_name(
            COMMIT | PUSH,
            "mcp__git__git_commit",
            "mcp__git__git_push",
            "mcp__bitbucket__push_files",
            "mcp__forgejo__create_or_update_file",
            "mcp__gitlab__commit_files",
        )
        self.assert_tool_classes_by_name(UNCLASSIFIED, "mcp__bitbucket__delete_repository")


class ClassifierSpeedTest(ClassifierTestCase):
    def test_long_and_hostile_commands_are_classified_quickly(self):
        for name, command, expected in (
            ("long word", "git commit -m " + "a" * 900_000, COMMIT),
            ("many commands", "true;" * 100_000 + "git push", PUSH),
            ("many wrappers", "env " * 100_000 + "git push", PUSH),
            ("backslashes", "git commit -m " + "\\" * 400_000, COMMIT),
            ("many heredocs", "cat" + " <<a" * 20_000 + "\n" + "a\n" * 20_000, NO_CLASS),
            ("many openers", "git " + "$(" * 100_000, UNCLASSIFIED),
            ("many parentheses", "(" * 100_000 + "git push", UNCLASSIFIED),
            ("many subshells", "( " * 100_000 + "git push", UNCLASSIFIED),
            ("unknown options", "sudo " + "--x " * 200_000 + "true", NO_CLASS),
            ("many pipes to a shell", "x|sh;" * 150_000, NO_CLASS),
            ("many changes of folder", "cd a;" * 190_000 + "git status", UNCLASSIFIED),
            ("over the size limit", "echo " + "a" * 2_000_000, UNCLASSIFIED),
        ):
            with self.subTest(name=name):
                started = time.monotonic()

                result = self.classify_tool("Bash", {"command": command})

                self.assertLess(time.monotonic() - started, 5)
                self.assertEqual(result, expected)


if __name__ == "__main__":
    unittest.main()
