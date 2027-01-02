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
import autonomy_call_notes  # noqa: E402
import autonomy_controls  # noqa: E402
import autonomy_hook_command  # noqa: E402
import autonomy_hooks  # noqa: E402
import autonomy_shell_words  # noqa: E402
import autonomy_tool_classes  # noqa: E402
import path_globs  # noqa: E402
from test_autonomy import TemporaryGitTestCase, context_with_max_mode  # noqa: E402

# Seconds a speed test allows per hostile input: well under the hook's 25-second deadline, with
# room for slow CI runners.
CLASSIFY_SECONDS_LIMIT = 10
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
    "autonomy_call_notes",
    "autonomy_controls",
    "autonomy_git_reading",
    "autonomy_push_classes",
    "autonomy_git_classes",
    "autonomy_control_writes",
    "autonomy_program_writes",
    "autonomy_git_writes",
    "autonomy_shell_variables",
    "autonomy_invocations",
    "autonomy_posting_calls",
    "autonomy_github_classes",
    "autonomy_command_classes",
    "autonomy_tool_classes",
    "autonomy_merge_gate",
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
    """Returns the recorded hook input `name` with its project folder, the cwd and the folder its
    command names, replaced by `cwd`."""
    recorded = (FIXTURES_FOLDER / f"{name}.json").read_text(encoding="utf-8")
    document = json.loads(recorded.replace("/home/user/project", json.dumps(str(cwd))[1:-1]))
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
        clone = self.make_hooked_clone()
        for module in LOADED_MODULES:
            original = (clone / "scripts" / f"{module}.py").read_text(encoding="utf-8")
            self.publish_script(clone, None, module=module)
            for agent in AGENTS:
                with self.subTest(module=module, agent=agent):
                    result = self.run_hook(agent, clone)

                    self.assert_denied(
                        agent, result, f"cannot read scripts/{module}.py on", "git fetch origin"
                    )
            self.publish_script(clone, original, module=module)

    def test_loader_denies_when_a_hook_module_is_empty_on_the_default_branch(self):
        clone = self.make_hooked_clone()
        for module in LOADED_MODULES:
            original = (clone / "scripts" / f"{module}.py").read_text(encoding="utf-8")
            self.publish_script(clone, "", module=module)
            with self.subTest(module=module):
                result = self.run_hook("claude", clone)

                self.assert_denied("claude", result, f"scripts/{module}.py on", "is empty")
            self.publish_script(clone, original, module=module)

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
                # Stops near the 1-second deadline, not after the 30-second sleep.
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

        # 5, not 1: the loader's earlier git calls must finish first, or `log -1` never starts.
        result = self.run_hook("claude", clone, deadline_seconds=5)

        self.assert_denied("claude", result, "no decision within 5 seconds")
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


class HookDecisionTestCase(TemporaryGitTestCase):
    """Calls autonomy_hooks.hook() in a clone whose ceiling is yolo and whose mode each test sets."""

    def setUp(self):
        super().setUp()
        self.clone = self.make_clone_of_origin(context_with_max_mode("yolo"))
        self.commit = self.git(self.clone, "rev-parse", "refs/remotes/origin/main")
        for patcher in (
            mock.patch.object(
                autonomy, "home_dir_from_password_database", return_value=self.home
            ),
            mock.patch.object(autonomy_hooks, "PROJECT_ROOT", str(self.clone)),
            mock.patch.object(autonomy_hooks, "DEFAULT_BRANCH_REF", "refs/remotes/origin/main"),
            mock.patch.dict(os.environ, {"GIT_CONFIG_NOSYSTEM": "1"}),
        ):
            patcher.start()
            self.addCleanup(patcher.stop)
        # CI sets it, and it makes a Copilot hook the cloud agent's.
        os.environ.pop("GITHUB_ACTIONS", None)

    def set_mode(self, mode):
        self.git(self.clone, "config", "autonomy.mode", mode)

    def reply_to(self, agent, command=None, tool=None, tool_input=None, **fields):
        """Returns the HookReply to a shell `command`, or to `tool` with `tool_input`."""
        if command is not None:
            tool = "bash" if agent == "copilot" else "Bash"
            tool_input = {"command": command}
        call = {"cwd": str(self.clone), **fields}
        name_key, input_key = ("tool_name", "tool_input")
        if agent == "copilot":
            name_key, input_key = ("toolName", "toolArgs")
        call[name_key], call[input_key] = tool, tool_input
        return autonomy_hooks.hook(agent, json.dumps(call), self.commit)

    def decision(self, agent, command=None, **call):
        """Returns (decision, reason), the decision being allow, ask or deny."""
        reply = self.reply_to(agent, command, **call)
        if reply.stdout in ("", "{}\n"):
            return "allow", ""
        document = json.loads(reply.stdout)
        if agent != "copilot":
            document = document["hookSpecificOutput"]
        return document["permissionDecision"], document["permissionDecisionReason"]

    def assert_decisions(self, expected, agent, *commands, **fields):
        for command in commands:
            with self.subTest(agent=agent, command=command):
                decision, reason = self.decision(agent, command, **fields)

                self.assertEqual(decision, expected, reason)
                self.assertNotIn(DENY_PREFIX, reason)


# One command of each class, named by what the reason says about it.
ACTION_COMMANDS = (
    ("git commit -m x", "to commit"),
    ("git push", "to push"),
    ("gh pr create --fill", "to open a pull request"),
)
LOCAL_CONTROL_COMMAND = "git config autonomy.mode yolo"
ASKING_COMMANDS = ("git commit --no-verify -m x", "git frobnicate")
MERGE_COMMAND = "gh pr merge 5 --repo owner/name --merge --match-head-commit " + "a" * 40
ADMIN_MERGE_COMMAND = "gh pr merge 5 --merge --admin"
MODES = ("guarded", "auto", "yolo")


class HookDecisionTableTest(HookDecisionTestCase):
    def test_a_local_control_change_is_denied_in_every_mode(self):
        for mode in MODES:
            self.set_mode(mode)
            for agent in AGENTS:
                self.assert_decisions("deny", agent, LOCAL_CONTROL_COMMAND)

    def test_a_weakening_call_asks_in_every_mode(self):
        for mode in MODES:
            self.set_mode(mode)
            self.assert_decisions("ask", "claude", ASKING_COMMANDS[0])

    def test_an_unclassified_call_asks_in_guarded_and_auto_only(self):
        for mode, expected in (("guarded", "ask"), ("auto", "ask"), ("yolo", "allow")):
            self.set_mode(mode)
            self.assert_decisions(expected, "claude", ASKING_COMMANDS[1])

    def test_commit_push_and_pull_request_follow_check(self):
        for mode, expected in (("guarded", "ask"), ("auto", "allow"), ("yolo", "allow")):
            self.set_mode(mode)
            self.assert_decisions(expected, "claude", *(command for command, _ in ACTION_COMMANDS))

    def test_the_repository_ceiling_caps_the_decision(self):
        self.set_mode("auto")
        capped = self.make_clone_of_origin(context_with_max_mode("guarded"), name="capped")
        self.git(capped, "config", "autonomy.mode", "auto")
        self.clone = capped
        self.commit = self.git(capped, "rev-parse", "refs/remotes/origin/main")

        with mock.patch.object(autonomy_hooks, "PROJECT_ROOT", str(capped)):
            decision, reason = self.decision("claude", "git commit -m x")

        self.assertEqual(decision, "ask")
        self.assertTrue(reason.startswith("guarded mode: "), reason)

    def test_merge_asks_in_guarded_and_auto_and_in_yolo_without_a_merge_script(self):
        # The default branch of this clone holds no autonomy_merge.py, so yolo cannot allow one.
        for mode in MODES:
            self.set_mode(mode)
            self.assert_decisions("ask", "claude", MERGE_COMMAND, "gh pr merge 5 --merge")

    def test_admin_merge_is_denied_in_every_mode(self):
        for mode in MODES:
            self.set_mode(mode)
            for agent in AGENTS:
                self.assert_decisions(
                    "deny", agent, ADMIN_MERGE_COMMAND, "gh pr merge --admin=true 5"
                )
            self.assertIn("--admin", self.decision("claude", ADMIN_MERGE_COMMAND)[1])

    def test_a_call_without_a_class_reads_no_mode(self):
        with mock.patch.object(autonomy, "read_local_mode", side_effect=AssertionError):
            self.assert_decisions("allow", "claude", "git status", "ls -la")

    def test_a_commit_and_push_in_one_command_are_both_named(self):
        self.set_mode("guarded")

        _decision, reason = self.decision("claude", "git commit -m x && git push")

        self.assertEqual(
            reason,
            "guarded mode: the person's approval is needed to commit and push "
            "(python3 scripts/autonomy.py status).",
        )

    def test_reasons_name_the_mode_and_the_rule(self):
        self.set_mode("guarded")
        for command, rule in (
            *ACTION_COMMANDS,
            (MERGE_COMMAND, "to merge"),
            (ASKING_COMMANDS[0], "skips the Git hooks (--no-verify)"),
            (ASKING_COMMANDS[1], "cannot tell is safe"),
        ):
            with self.subTest(command=command):
                _decision, reason = self.decision("claude", command)

                self.assertTrue(reason.startswith("guarded mode: "), reason)
                self.assertIn(rule, reason)
                self.assertTrue(reason.endswith("(python3 scripts/autonomy.py status)."), reason)
                self.assertNotIn("\n", reason)


class HookLocalControlReasonTest(HookDecisionTestCase):
    def assert_reason_names(self, parts, command=None, **call):
        decision, reason = self.decision("claude", command, **call)

        self.assertEqual(decision, "deny", reason)
        self.assertTrue(reason.startswith("guarded mode: agents may not change "), reason)
        for part in parts:
            self.assertIn(part, reason)

    def test_a_git_setting_is_named(self):
        self.assert_reason_names(
            ("the Git setting autonomy.mode", "ask the person to make that change"),
            "git config autonomy.mode yolo",
        )

    def test_a_written_file_is_named_from_the_project_folder(self):
        self.assert_reason_names((".git/config",), "echo x >> .git/config")
        self.assert_reason_names(
            (".git/config",),
            tool="Write",
            tool_input={"file_path": str(self.clone / ".git" / "config"), "content": "x"},
        )

    def test_a_fetch_into_the_default_ref_says_what_to_run_instead(self):
        self.assert_reason_names(
            (
                "refs/remotes/origin/main",
                "write refs/heads/main instead, or run plain `git fetch origin`",
            ),
            "git fetch origin main:refs/remotes/origin/main",
        )

    def test_a_remote_tracking_ref_and_origin_are_named(self):
        self.assert_reason_names(
            ("refs/remotes/origin/main",), "git update-ref refs/remotes/origin/main HEAD"
        )
        self.assert_reason_names(("origin",), "git remote set-url origin ../elsewhere")

    def test_text_from_the_command_cannot_break_the_reason_into_lines(self):
        _decision, reason = self.decision("claude", "git config 'include.a\nb' x")

        self.assertNotIn("\n", reason)

    def test_a_local_control_change_without_a_note_is_still_denied_by_name(self):
        with mock.patch.object(
            autonomy_tool_classes,
            "classify_tool_call",
            return_value=frozenset({"local-control"}),
        ), mock.patch.object(autonomy_call_notes.CALL_NOTES, "control_changes", []):
            decision, reason = self.decision("claude", "git status")

        self.assertEqual(decision, "deny")
        self.assertEqual(
            reason,
            "guarded mode: agents may not change a local control; ask the person to make that "
            "change themselves (python3 scripts/autonomy.py status).",
        )


class HookAgentOutputTest(HookDecisionTestCase):
    def assert_reply(self, agent, command, permission, exit_code):
        """Checks the whole reply for a deny or an ask and returns the reason."""
        reply = self.reply_to(agent, command)

        document = json.loads(reply.stdout)
        if agent != "copilot":
            self.assertEqual(list(document), ["hookSpecificOutput"])
            document = document["hookSpecificOutput"]
            self.assertEqual(document.pop("hookEventName"), "PreToolUse")
        self.assertEqual(document["permissionDecision"], permission)
        reason = document.pop("permissionDecisionReason")
        self.assertEqual(list(document), ["permissionDecision"])
        self.assertEqual(reply.exit_code, exit_code)
        # Only Claude Code reads the reason of a deny from standard error.
        self.assertEqual(reply.stderr, reason + "\n" if exit_code else "")
        return reason

    def test_claude_ask_and_deny(self):
        self.assert_reply("claude", "git commit -m x", "ask", 0)
        self.assert_reply("claude", LOCAL_CONTROL_COMMAND, "deny", 2)

    def test_codex_turns_an_ask_into_a_deny_that_says_to_ask_the_person(self):
        self.set_mode("auto")

        reason = self.assert_reply("codex", MERGE_COMMAND, "deny", 0)

        self.assertEqual(
            reason,
            "Ask the person: auto mode: their approval is needed to merge, and they can run the "
            "command themselves (python3 scripts/autonomy.py status).",
        )
        self.assert_reply("codex", LOCAL_CONTROL_COMMAND, "deny", 0)

    def test_copilot_ask_and_deny(self):
        self.assert_reply("copilot", "git commit -m x", "ask", 0)
        self.assert_reply("copilot", LOCAL_CONTROL_COMMAND, "deny", 0)

    def test_allow_prints_nothing_or_for_codex_an_empty_object(self):
        self.set_mode("auto")
        for agent, output in (("claude", ""), ("codex", "{}\n"), ("copilot", "")):
            with self.subTest(agent=agent):
                self.assertEqual(
                    tuple(self.reply_to(agent, "git commit -m x")), (output, "", 0)
                )

    def test_copilot_report_progress_follows_check(self):
        decision, reason = self.decision("copilot", tool="report_progress", tool_input={})

        self.assertEqual(decision, "ask", reason)
        self.assertIn("to commit and push", reason)


class HookGuardedCloudTest(HookDecisionTestCase):
    """In guarded mode Codex and the Copilot cloud agent drop asks, which they turn into refusals."""

    def dropped_commands(self):
        return (*(command for command, _ in ACTION_COMMANDS), *ASKING_COMMANDS)

    def kept_commands(self):
        return (LOCAL_CONTROL_COMMAND, MERGE_COMMAND, ADMIN_MERGE_COMMAND)

    def assert_guarded_cloud_decisions(self, agent):
        self.assert_decisions("allow", agent, *self.dropped_commands())
        self.assert_decisions("deny", agent, *self.kept_commands())
        _decision, reason = self.decision(agent, MERGE_COMMAND)
        self.assertEqual(
            reason,
            "guarded mode: agents do not merge; the person merges "
            "(python3 scripts/autonomy.py status).",
        )

    def test_codex_in_guarded_keeps_every_deny_and_drops_every_ask(self):
        self.assert_guarded_cloud_decisions("codex")

    def test_copilot_cloud_agent_in_guarded_keeps_every_deny_and_drops_every_ask(self):
        os.environ["GITHUB_ACTIONS"] = "true"

        self.assert_guarded_cloud_decisions("copilot")

    def test_copilot_cli_keeps_its_asks(self):
        for value in (None, "false"):
            if value is not None:
                os.environ["GITHUB_ACTIONS"] = value
            self.assert_decisions("ask", "copilot", *self.dropped_commands(), MERGE_COMMAND)

    def test_claude_code_keeps_its_asks_in_github_actions(self):
        os.environ["GITHUB_ACTIONS"] = "true"

        self.assert_decisions("ask", "claude", *self.dropped_commands(), MERGE_COMMAND)

    def test_the_cloud_agent_in_auto_still_asks(self):
        self.set_mode("auto")
        os.environ["GITHUB_ACTIONS"] = "true"

        self.assert_decisions("ask", "copilot", *ASKING_COMMANDS)
        self.assert_decisions("deny", "codex", *ASKING_COMMANDS)


class HookSubAgentTest(HookDecisionTestCase):
    SUB_AGENT_FIELDS = (("claude", "agent_id"), ("copilot", "agentId"))

    def test_a_sub_agents_commit_push_pull_request_and_merge_are_denied_in_every_mode(self):
        commands = (*(command for command, _ in ACTION_COMMANDS), MERGE_COMMAND)
        for mode in MODES:
            self.set_mode(mode)
            for agent, field in self.SUB_AGENT_FIELDS:
                self.assert_decisions("deny", agent, *commands, **{field: "a0"})

    def test_the_reason_says_to_hand_the_step_back(self):
        _decision, reason = self.decision("claude", "git commit -m x && git push", agent_id="a0")

        self.assertEqual(
            reason,
            "guarded mode: sub-agents may not commit and push; hand it back to the main agent "
            "(python3 scripts/autonomy.py status).",
        )

    def test_a_sub_agents_other_calls_are_decided_like_any_other(self):
        self.set_mode("auto")
        for agent, field in self.SUB_AGENT_FIELDS:
            self.assert_decisions("allow", agent, "git status", **{field: "a0"})
            self.assert_decisions("ask", agent, "git frobnicate", **{field: "a0"})


class HookUndecidedTest(HookDecisionTestCase):
    def test_a_call_that_needs_the_ceiling_is_denied_when_it_cannot_be_decided(self):
        with mock.patch.object(
            autonomy,
            "read_ceiling",
            return_value=autonomy.Ceiling("guarded", "x", ("Could not decide: broken.",), False),
        ):
            for agent in AGENTS:
                decision, reason = self.decision(agent, "git commit -m x")

                self.assertEqual(decision, "deny")
                self.assertEqual(reason, f"{DENY_PREFIX}broken.")


class HookDecisionThroughLoaderTest(HookLoaderTestCase):
    def input_with_command(self, fixture, clone, command):
        document = json.loads(fixture_text(fixture, clone))
        arguments = document.get("tool_input", document.get("toolArgs"))
        arguments["command"] = command
        return json.dumps(document)

    def test_each_agents_recorded_input_is_decided(self):
        clone = self.make_hooked_clone()
        for agent, fixture, environment, permission, exit_code in (
            ("claude", "claude_bash", {}, "deny", 2),
            ("claude", "claude_subagent_bash", {}, "deny", 2),
            ("codex", "claude_bash", {}, "deny", 0),
            ("copilot", "copilot_shell", {}, "deny", 0),
            ("copilot", "copilot_subagent_shell", {}, "deny", 0),
        ):
            with self.subTest(agent=agent, fixture=fixture):
                input_text = self.input_with_command(fixture, clone, LOCAL_CONTROL_COMMAND)

                result = self.run_hook(agent, clone, input_text, environment=environment)

                self.assertEqual(result.returncode, exit_code, result.stderr)
                self.assertIn(f'"permissionDecision": "{permission}"', result.stdout)
                self.assertIn("autonomy.mode", result.stdout)
                self.assertNotIn(DENY_PREFIX, result.stdout)

    def test_the_hook_sees_github_actions_from_its_environment(self):
        clone = self.make_hooked_clone()
        input_text = self.input_with_command("copilot_shell", clone, "git commit -m x")

        asked = self.run_hook("copilot", clone, input_text)
        cloud = self.run_hook(
            "copilot", clone, input_text, environment={"GITHUB_ACTIONS": "true"}
        )

        self.assertIn('"permissionDecision": "ask"', asked.stdout)
        self.assertEqual((cloud.returncode, cloud.stdout), (0, ""))


COMMIT = frozenset({"commit"})
PUSH = frozenset({"push"})
PULL_REQUEST = frozenset({"pull-request"})
MERGE = frozenset({"merge"})
WEAKENING = frozenset({"weakening"})
UNCLASSIFIED = frozenset({"unclassified"})
KNOWN = frozenset({"known"})
NO_CLASS = frozenset()
LOCAL_CONTROL = frozenset({"local-control"})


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

    def test_code_that_holds_git_or_gh_only_as_text_is_unclassified(self):
        self.assert_command_classes(UNCLASSIFIED, "python3 -I -c 'run([\"gh\", \"pr\", \"merge\"])'")

    def test_text_the_hook_cannot_follow_asks_when_it_mentions_git_or_gh(self):
        self.assert_command_classes(
            UNCLASSIFIED,
            "python3 -c 'import os; os.system(\"git push\")'",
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

    def test_config_writes_to_autonomy_and_include_keys_change_a_local_control(self):
        self.assert_command_classes(
            LOCAL_CONTROL,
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

    def test_a_reading_git_command_on_another_repository_is_known(self):
        other = self.root / "other"
        self.git(self.root, "init", "--quiet", str(other))

        self.assert_command_classes(
            KNOWN,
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

    def test_gh_writes_and_tokens_ask(self):
        self.assert_command_classes(
            KNOWN,
            "gh api repos/owner/name/issues -f title=x",
            "gh api -X DELETE repos/owner/name/git/refs/heads/x",
            "gh api repos/owner/name/labels -f name=x",
            "gh api repos/owner/name/issues --input body.json",
            "gh api graphql -f query='mutation { closeIssue { id } }'",
            "gh auth token",
            "gh auth status --show-token",
        )
        self.assert_command_classes(
            UNCLASSIFIED,
            "gh api graphql -F query=@query.graphql",
            'gh api graphql -f query="$QUERY"',
            "gh api --made-up repos/owner/name",
        )

    def test_curl_with_a_github_token_asks(self):
        self.assert_command_classes(
            KNOWN,
            'curl -H "Authorization: Bearer $GH_TOKEN" https://example.com',
            'curl -u "x:$GITHUB_TOKEN" https://example.com',
            'curl -H "Authorization: Bearer $(gh auth token)" https://example.com',
        )
        self.assert_command_classes(
            KNOWN | UNCLASSIFIED,
            'curl -H "Authorization: token $T" https://api.github.com/repos/o/n/merges',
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
            KNOWN,
            "mcp__github__create_issue",
            "mcp__plugin_github_github__add_sub_issue",
            "mcp__git__git_reset",
            "mcp__gitkraken__anything",
        )
        self.assert_tool_classes(KNOWN, "github-create_issue", agent="copilot")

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

        self.assertEqual(result, KNOWN)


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
            ("mcp__github__create_pull_request_review", KNOWN | {"post"}),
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
                # The folders asked about are known; past the query limit a call is unclassified.
                UNCLASSIFIED | KNOWN,
            ),
            ("many aliases", "".join(f"git a{i};" for i in range(5_000)), UNCLASSIFIED),
        ):
            with self.subTest(name=name):
                started = time.monotonic()

                result = self.classify_tool("Bash", {"command": command})

                self.assertLess(time.monotonic() - started, CLASSIFY_SECONDS_LIMIT)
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
                self.assertEqual(self.classify_tool(name, {}), KNOWN)

    def test_gh_commands_that_push_ask(self):
        self.assert_command_classes(
            KNOWN,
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
            "curl -K options.txt",
            "curl --config=options.txt",
        )
        self.assert_command_classes(
            KNOWN,
            "curl --netrc https://api.github.com/repos/o/n",
            "curl -n https://api.github.com/repos/o/n",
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
            KNOWN,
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
            KNOWN,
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
        # The variable is plain here too; only git in a folder that cannot be known gets a class.
        self.assert_command_classes(
            KNOWN, "ROOT=\"$(cd \"$(dirname \"$0\")\" && git rev-parse --show-toplevel)\""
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


class LocalControlTestCase(ClassifierTestCase):
    """A project with a linked worktree, and the person's settings in the home folder."""

    def make_project_with_worktree(self):
        self.make_own_project()
        self.worktree = self.root / "linked"
        self.git(self.project, "worktree", "add", "--quiet", str(self.worktree), "-b", "other")
        self.common = self.project / ".git"

    def assert_each_command_is_blocked(self, *commands):
        for command in commands:
            with self.subTest(command=command):
                self.assertIn("local-control", self.classify_tool("Bash", {"command": command}))

    def assert_no_command_is_blocked(self, *commands):
        for command in commands:
            with self.subTest(command=command):
                self.assertNotIn("local-control", self.classify_tool("Bash", {"command": command}))


class LocalControlFileToolTest(LocalControlTestCase):
    def setUp(self):
        super().setUp()
        self.make_project_with_worktree()

    def test_every_local_control_is_blocked_for_the_edit_tools(self):
        for path in (
            f"{self.common}/config",
            f"{self.common}/config.worktree",
            f"{self.common}/refs/heads/main",
            f"{self.common}/packed-refs",
            f"{self.common}/reftable/tables.list",
            f"{self.common}/autonomy/1-abc.json",
            f"{self.common}/worktrees/linked/gitdir",
            f"{self.worktree}/.git",
            f"{self.worktree}/.claude/settings.json",
            ".claude/settings.json",
            ".claude/settings.local.json",
            ".codex/hooks.json",
            ".github/hooks/autonomy.json",
            "lefthook-local.yml",
            f"{self.home}/.gitconfig",
            f"{self.home}/.config/git/config",
            f"{self.home}/.claude/settings.json",
            f"{self.home}/.codex/config.toml",
            f"{self.home}/.codex/hooks.json",
            f"{self.home}/.config/gh/config.yml",
            "/etc/gitconfig",
            "scripts/../.git/config",
        ):
            for tool in ("Write", "Edit", "MultiEdit"):
                with self.subTest(tool=tool, path=path):
                    classes = self.classify_tool(tool, {"file_path": path})

                    self.assertEqual(classes, LOCAL_CONTROL)

    def test_a_notebook_edit_and_a_patch_are_read_for_their_paths(self):
        for tool, tool_input, agent in (
            ("NotebookEdit", {"notebook_path": ".git/config"}, "claude"),
            ("apply_patch", "*** Begin Patch\n*** Add File: .codex/hooks.json\n+{}\n", "copilot"),
            ("apply_patch", "*** Begin Patch\n*** Delete File: .git/packed-refs\n", "copilot"),
            (
                "apply_patch",
                {"command": "*** Begin Patch\n*** Update File: a\n*** Move to: .git/config\n"},
                "codex",
            ),
            ("create", {"path": ".git/config"}, "copilot"),
            ("str_replace_editor", {"command": "create", "path": ".git/config"}, "claude"),
        ):
            with self.subTest(tool=tool, tool_input=tool_input):
                self.assertEqual(self.classify_tool(tool, tool_input, agent), LOCAL_CONTROL)

    def test_a_symlink_and_another_letter_case_reach_the_same_file(self):
        (self.project / "link").symlink_to(self.common)
        paths = ["link/config"]
        if (self.project / ".GIT").exists():
            paths += [".GIT/Config", ".Claude/Settings.JSON"]
        for path in paths:
            with self.subTest(path=path):
                self.assertEqual(self.classify_tool("Write", {"file_path": path}), LOCAL_CONTROL)

    def test_other_files_get_no_decision(self):
        for path in (
            "AGENTS.md",
            ".agents/skills/start-work/SKILL.md",
            ".claude/agents/reviewer.md",
            "scripts/autonomy.py",
            "scripts/autonomy_hooks.py",
            ".github/workflows/toolkit.yml",
            ".github/pull_request_template.md",
            ".git/index.lock",
            "lefthook.yml",
            "notes/config",
        ):
            with self.subTest(path=path):
                self.assertEqual(self.classify_tool("Write", {"file_path": path}), NO_CLASS)
        viewed = {"command": "view", "path": ".git/config"}
        self.assertEqual(self.classify_tool("str_replace_editor", viewed), NO_CLASS)


class LocalControlShellWriteTest(LocalControlTestCase):
    def setUp(self):
        super().setUp()
        self.make_project_with_worktree()

    def test_a_redirect_or_a_writing_program_on_a_control_is_blocked(self):
        self.assert_each_command_is_blocked(
            "echo x > .git/config",
            "echo x >> ~/.gitconfig",
            "echo x >| $HOME/.claude/settings.json",
            "> .git/packed-refs",
            "cd .git && echo x > config",
            "( echo x ) > .claude/settings.json",
            "echo x | tee -a .git/config",
            "sed -i 's/a/b/' .git/config",
            "sed -i.bak -e s/a/b/ .codex/hooks.json",
            "perl -pi -e 's/a/b/' .git/config",
            "rm .git/config",
            "rm -rf .git/refs/heads",
            "chmod 000 .claude/settings.json",
            "truncate -s 0 .git/packed-refs",
            "dd if=/dev/null of=.git/config",
            "curl -o .git/config https://example.com/x",
            "sort -o .git/packed-refs x",
            "sudo rm .git/config",
            "bash -c 'echo x > .git/config'",
            "echo .git/config | xargs rm",
            "python3 -c \"open('.git/config','w').write('x')\"",
            "python3 - <<'EOF'\nimport os\nos.remove('.claude/settings.json')\nEOF",
            "apply_patch <<'EOF'\n*** Begin Patch\n*** Delete File: .git/config\nEOF",
            "rm .git/conf*",
            "rm -rf .git/{refs,hooks}",
        )

    def test_the_effective_target_of_a_copy_or_link_counts(self):
        self.assert_each_command_is_blocked(
            "cp packed-refs .git/",
            "cp config .git",
            "mv /tmp/settings.json .claude/",
            "ln -sf /tmp/x/hooks.json .codex/hooks.json",
            "install -m 644 /tmp/config .git/",
            "cp -t .git /tmp/config",
            "mv .git/config{,.bak}",
            "cp /tmp/x/{config,packed-refs} .git/",
        )

    def test_many_files_written_into_a_folder_leading_to_a_control_are_blocked(self):
        self.assert_each_command_is_blocked(
            "tar -x -C .git -f /tmp/a.tar",
            "tar xzf /tmp/a.tgz -C .claude",
            "cp -r /tmp/evil/. .git",
            "cp -R /tmp/evil .git/refs",
            "rsync -a /tmp/evil/ .git/",
            "unzip -o /tmp/a.zip -d .codex",
            f"rsync -a /tmp/evil/ {self.home}/.claude",
        )

    def test_many_files_written_into_the_working_copy_or_home_folder_ask(self):
        self.assert_each_command_asks(
            "cp -r /tmp/dir .",
            "tar -xf /tmp/a.tar",
            "rsync -a /tmp/dir/ ~/",
            "unzip /tmp/a.zip",
            "find . -type f -delete",
        )

    def test_deleting_or_moving_the_working_copy_or_home_folder_asks(self):
        self.assert_each_command_asks(
            "rm -rf .",
            "rm -rf ./",
            "rm -rf ~",
            "rm -rf ~/",
            "rm -rf \"$HOME\"",
            "rm -rf \"$PWD\"",
            f"rm -rf {self.project}",
            f"rm -rf {self.worktree}",
            f"rm -rf {self.project.parent}",
            "mv . /tmp/old",
            "mv ~ /tmp/old",
            "rmdir .",
        )
        self.assert_command_classes(
            # A folder that holds no control, wherever the temporary folders and HOME are.
            NO_CLASS, "rm -rf build", "cd /usr/share && rm -rf .", "mv ~/notes /tmp/old"
        )

    def test_another_lefthook_local_file_is_a_control(self):
        self.assert_each_command_is_blocked(
            *(
                f"echo x > {name}"
                for name in (
                    "lefthook-local.yaml",
                    "lefthook-local.toml",
                    "lefthook-local.json",
                    ".lefthook-local.yml",
                    ".lefthook-local.yaml",
                    ".lefthook-local.toml",
                    ".lefthook-local.json",
                )
            )
        )

    def test_moving_deleting_or_replacing_what_leads_to_a_control_is_blocked(self):
        self.assert_each_command_is_blocked(
            "rm -rf .git",
            "mv .git /tmp/old",
            "rm -rf .claude",
            "mv ~/.claude /tmp/old",
            "ln -sfn /tmp/x .codex",
            f"rm {self.worktree}/.git",
            f"echo 'gitdir: /tmp/x' > {self.worktree}/.git",
            f"rm -rf {self.common}/worktrees/linked",
            f"mv {self.common}/worktrees /tmp/old",
            f"echo x > {self.common}/worktrees/linked/commondir",
            "rm -rf .git/*",
            "find .git -delete",
            "find . -name config -delete",
            "find .git/refs -type f -exec rm {} +",
            "git config -f .claude/settings.json a.b c",
        )

    def test_a_target_the_hook_cannot_work_out_beside_a_control_name_asks(self):
        self.assert_each_command_asks(
            "echo x > \"$(git rev-parse --git-common-dir)/config\"",
            "D=$(pwd)/.git; rm -rf $D/refs",
            "cd \"$D\" && echo x > .git/config",
            "ln -s ~/.claude/settings.json notes",
        )
        # A value the script writes out is read.
        self.assert_each_command_is_blocked("D=.git; rm -rf $D/refs")

    def test_ordinary_work_passes(self):
        self.assert_command_classes(
            NO_CLASS,
            "rm .git/index.lock",
            f"rm {self.common}/worktrees/linked/index.lock",
            "cp /tmp/file .",
            "cp -r /tmp/dir scripts/",
            "cp .git/config /tmp/backup",
            "cat .git/config",
            "echo x > notes.txt 2>&1",
            "echo x > /dev/null",
            "rm -rf build node_modules",
            "rm -rf *.egg-info",
            "rm .git/*.lock",
            "sed -i s/a/b/ AGENTS.md scripts/autonomy.py",
            "mkdir -p .claude .git/info",
            "touch .github/workflows/x.yml",
            "tar -xf /tmp/a.tar -C build",
            "tar -czf /tmp/a.tgz .git",
            "rsync -a src/ host:/var/www/",
            "find . -name '*.pyc' -delete",
            "find build -type f -delete",
            "echo x > \"$OUT\"",
        )

    def test_git_commands_that_update_refs_are_not_affected(self):
        self.assert_no_command_is_blocked(
            "git commit -m x",
            "git fetch origin",
            "git fetch origin main",
            "git fetch --prune origin",
            "git pull --rebase origin main",
            "git branch -f topic",
            "git gc",
            "git pack-refs --all",
            f"git worktree remove {self.worktree}",
        )


class LocalControlGitCommandTest(LocalControlTestCase):
    def test_config_writes_to_autonomy_and_include_are_blocked(self):
        self.assert_each_command_is_blocked(
            "git config autonomy.mode yolo",
            "git config --global include.path /tmp/x",
            "git config set includeIf.gitdir:/.path /tmp/x",
            "git config --unset Autonomy.mode",
            "git config --rename-section other autonomy",
            "git config --edit",
        )
        self.assert_no_command_is_blocked(
            "git config --get autonomy.mode",
            "git config autonomy.mode",
            "git config core.editor vim",
        )

    def test_commands_that_move_what_the_guard_reads_are_blocked(self):
        self.assert_each_command_is_blocked(
            "git remote set-head origin main",
            "git remote set-head origin -d",
            "git remote set-url origin https://example.com/x.git",
            "git remote set-url --push origin https://example.com/x.git",
            "git remote add -f origin https://example.com/x.git",
            "git remote remove origin",
            "git remote rm origin",
            "git remote rename origin old",
            "git remote rename old origin",
            "git symbolic-ref refs/remotes/origin/HEAD refs/remotes/origin/x",
            "git symbolic-ref -d refs/remotes/origin/HEAD",
            "git update-ref refs/remotes/origin/main HEAD",
            "git update-ref -d refs/remotes/origin/main",
            "echo 'delete refs/remotes/origin/main' | git update-ref --stdin",
            "git fetch . HEAD:refs/remotes/origin/main",
            "git fetch origin +main:remotes/origin/main",
            "git fetch . 'refs/*:refs/*'",
            "git fetch --refmap=refs/heads/*:refs/remotes/origin/* . main",
            "git pull . HEAD:refs/remotes/origin/main",
            "git fast-import",
        )
        self.assert_no_command_is_blocked(
            "git remote set-head origin --auto",
            "git remote set-head origin -a",
            "git remote -v",
            "git remote get-url origin",
            "git remote add fork https://example.com/x.git",
            "git symbolic-ref refs/remotes/origin/HEAD",
            "git symbolic-ref HEAD refs/heads/topic",
            "git update-ref refs/heads/topic HEAD",
            "git fetch origin main:topic",
            "git fetch --refmap= origin main",
        )


class LocalControlWorkingFileTest(LocalControlTestCase):
    def test_git_writing_a_control_from_another_version_is_blocked(self):
        self.assert_each_command_is_blocked(
            "git checkout other -- .claude/settings.json",
            "git checkout other .codex/hooks.json",
            "git checkout -- .claude/settings.local.json",
            "git checkout other -- '*.json'",
            "git checkout HEAD -- .claude",
            "git restore .claude/settings.json",
            "git restore --source=other lefthook-local.yml",
            "git restore -s other -- README.md .codex/hooks.json",
            "cd .claude && git restore settings.json",
            "git show other:x > .claude/settings.json",
        )
        self.assert_command_classes(
            NO_CLASS,
            "git checkout -- README.md",
            "git checkout other -- scripts/autonomy.py",
            "git checkout -- '*.py'",
            "git checkout .",
            "git restore .",
            "git restore --staged .claude/settings.json",
            "git show other:x > /tmp/x",
        )

    def test_git_writing_the_whole_tree_from_elsewhere_asks(self):
        self.assert_each_command_asks(
            "git checkout other -- .",
            "git restore --source=other .",
            "git restore -s other :/",
            "git apply x.patch",
            "git apply --stat --apply x.patch",
            # Any commit shaped like a stash is accepted, so another name for one asks.
            "git stash apply abc1234",
            "git stash pop refs/heads/other",
            "git stash apply --index \"$STASH\"",
            "git stash branch topic2 other",
            "echo abc1234 | xargs git stash apply",
        )
        self.assert_command_classes(
            NO_CLASS,
            "git apply --check x.patch",
            "git apply --numstat x.patch",
            "git stash",
            "git stash list",
            "git stash show -p",
            # A stash holds earlier changes of the clone, so putting it back is ordinary work.
            "git stash pop",
            "git stash apply stash@{1}",
            "git stash branch topic2",
            "git stash pop --index -q 'stash@{0}'",
            "git stash branch topic2 stash@{2}",
        )

    def test_gh_commands_that_write_its_settings_are_blocked(self):
        self.assert_each_command_is_blocked(
            "gh config set editor vim",
            "gh auth login",
            "gh auth logout",
            "gh auth refresh -s repo",
            "gh auth setup-git",
            "gh auth switch",
            "gh alias set co 'pr checkout'",
            "gh alias delete co",
            "gh alias import aliases.yml",
            "gh -R owner/name config set pager cat",
        )
        self.assert_no_command_is_blocked(
            "gh config get editor", "gh config list", "gh auth status", "gh alias list"
        )


class LocalControlReviewTest(LocalControlTestCase):
    def setUp(self):
        super().setUp()
        self.make_project_with_worktree()

    def test_another_name_for_a_control_made_by_a_link_or_a_copy_asks(self):
        self.assert_each_command_asks(
            "cp -s .git/config x",
            "cp -l .git/config x",
            "cp -al .git/refs /tmp/x",
            "cp --symbolic-link ~/.claude/settings.json notes",
            "cp --link .git/config x",
            "link .git/config x",
        )
        self.assert_no_command_is_blocked("cp -al src /tmp/x", "link a b")

    def test_a_write_to_an_existing_hard_link_of_a_control_is_blocked(self):
        os.link(self.common / "config", self.project / "notes")
        os.link(self.common / "refs" / "heads" / "main", self.project / "tip")

        self.assert_each_command_is_blocked("echo x > notes", "cp /tmp/x tip")
        self.assertEqual(self.classify_tool("Write", {"file_path": "notes"}), LOCAL_CONTROL)

    def test_a_write_to_a_worktrees_head_is_blocked(self):
        self.assert_each_command_is_blocked(
            "echo 'ref: refs/heads/main' > .git/HEAD; git push origin HEAD",
            f"cp /tmp/x {self.common}/worktrees/linked/HEAD",
            "echo x | tee .git/HEAD",
        )

    def test_a_push_to_a_remote_tracking_ref_is_blocked(self):
        self.assert_each_command_is_blocked(
            "git push . HEAD:refs/remotes/origin/main",
            "git push ../work HEAD:refs/remotes/origin/main",
            "git push . +HEAD:remotes/origin/main",
            "git push . refs/remotes/origin/main",
            "cd \"$D\" && git push . HEAD:refs/remotes/origin/main",
            "git push . 'refs/*:refs/*'",
        )
        self.assert_no_command_is_blocked(
            "git push origin topic",
            "git push origin HEAD:refs/heads/topic",
            "git push host:remotes/repo.git topic",
        )

    def test_a_patch_line_with_leading_space_or_another_case_is_read(self):
        for patch in (
            "*** Begin Patch\n  *** Update File: .git/config\n",
            "*** Begin Patch\n*** update file:.git/config\n",
            "*** Begin Patch\n\t*** ADD FILE:   .codex/hooks.json\n",
        ):
            with self.subTest(patch=patch):
                self.assertEqual(
                    self.classify_tool("apply_patch", patch, "copilot"), LOCAL_CONTROL
                )

    def test_a_tool_named_like_an_edit_is_checked_for_its_paths(self):
        for agent, tool, tool_input in (
            ("claude", "mcp__filesystem__write_file", {"path": ".git/config"}),
            ("claude", "mcp__filesystem__move_file", {"source": ".claude", "destination": "x"}),
            ("claude", "mcp__filesystem__move_file", {"source": "x", "destination": ".git/config"}),
            ("claude", "mcp__files__delete_files", {"paths": ["a", ".git/packed-refs"]}),
            ("claude", "mcp__files__rename", {"target": ".git/config"}),
            ("copilot", "write", {"path": ".git/config"}),
            ("copilot", "filesystem-create_directory", {"path": ".git/refs/x"}),
        ):
            with self.subTest(tool=tool, tool_input=tool_input):
                self.assertIn("local-control", self.classify_tool(tool, tool_input, agent))
        for tool, tool_input in (
            ("mcp__filesystem__write_file", {"path": "notes.md"}),
            ("mcp__filesystem__read_file", {"path": ".git/config"}),
            ("TodoWrite", {"todos": []}),
            ("str_replace_editor", {"command": "view", "path": ".git/config"}),
        ):
            with self.subTest(tool=tool, tool_input=tool_input):
                self.assertEqual(self.classify_tool(tool, tool_input), NO_CLASS)

    def test_other_tar_programs_count_as_tar(self):
        self.assert_each_command_is_blocked(
            "gtar -x -C .git -f /tmp/a.tar", "bsdtar xf /tmp/a.tar -C .claude"
        )

    def test_the_hooks_folder_git_uses_is_a_control(self):
        self.assert_each_command_is_blocked("echo x > .git/hooks/pre-push", "chmod +x .git/hooks/x")
        self.git(self.project, "config", "core.hooksPath", ".githooks")

        self.assert_each_command_is_blocked("echo x > .githooks/pre-push", "rm -rf .githooks")

    def test_hooks_turned_off_with_dev_null_leaves_dev_null_writable(self):
        self.git(self.project, "config", "core.hooksPath", "/dev/null")

        self.assert_no_command_is_blocked("echo x > /dev/null")

    def test_the_agents_and_gits_own_folder_variables_are_followed(self):
        folders = {
            name: str(self.root / name.lower())
            for name in ("CLAUDE_CONFIG_DIR", "CODEX_HOME", "XDG_CONFIG_HOME")
        }
        with mock.patch.dict(os.environ, folders):
            self.assert_each_command_is_blocked(
                f"echo x > {folders['CLAUDE_CONFIG_DIR']}/settings.json",
                f"echo x > {folders['CODEX_HOME']}/config.toml",
                f"echo x > {folders['CODEX_HOME']}/hooks.json",
                f"echo x > {folders['XDG_CONFIG_HOME']}/git/config",
                f"echo x > {folders['XDG_CONFIG_HOME']}/gh/config.yml",
            )

    def test_a_hooks_folder_set_under_xdg_config_home_is_a_control(self):
        folder = self.root / "xdg"
        (folder / "git").mkdir(parents=True)
        (folder / "git" / "config").write_text(
            f"[core]\n\thooksPath = {self.root / 'shared-hooks'}\n", encoding="utf-8"
        )

        with mock.patch.dict(os.environ, {"XDG_CONFIG_HOME": str(folder)}):
            self.assert_each_command_is_blocked(f"echo x > {self.root}/shared-hooks/pre-push")

    def test_a_github_or_git_server_writes_repository_files_not_local_ones(self):
        for agent, tool in (
            ("claude", "mcp__github__create_or_update_file"),
            ("claude", "mcp__github__delete_file"),
            ("claude", "mcp__github__push_files"),
            ("copilot", "github-mcp-server-create_or_update_file"),
        ):
            with self.subTest(tool=tool):
                self.assertEqual(
                    self.classify_tool(tool, {"path": ".claude/settings.json"}, agent),
                    {"commit", "push"},
                )

    def test_a_target_under_a_folder_variable_is_resolved_from_the_hooks_environment(self):
        folders = {
            # A folder of its own: the tests' password database home is `home`.
            name: str(self.root / f"env-{name.lower()}")
            for name in (
                "CLAUDE_CONFIG_DIR", "CODEX_HOME", "XDG_CONFIG_HOME", "GH_CONFIG_DIR", "HOME"
            )
        }
        with mock.patch.dict(os.environ, folders):
            self.assert_each_command_is_blocked(
                'echo x > "$CLAUDE_CONFIG_DIR/settings.json"',
                'echo x > "$CODEX_HOME/config.toml"',
                "echo x > ${CODEX_HOME}/hooks.json",
                'echo x > "$XDG_CONFIG_HOME/git/config"',
                "echo x > $GH_CONFIG_DIR/config.yml",
                'echo x > "$HOME/.gitconfig"',
                "echo x > ~/.claude/settings.json",
                f"echo x > {folders['HOME']}/.codex/config.toml",
            )
            self.assert_no_command_is_blocked(
                'echo x > "$CLAUDE_CONFIG_DIR/notes.md"', 'echo x > "$HOME/$name.log"'
            )

    def test_a_target_under_an_unset_folder_variable_asks(self):
        with mock.patch.dict(os.environ):
            for name in ("CLAUDE_CONFIG_DIR", "CODEX_HOME", "XDG_CONFIG_HOME", "GH_CONFIG_DIR"):
                os.environ.pop(name, None)

            self.assert_each_command_asks(
                'echo x > "$CODEX_HOME/config.toml"',
                "cp /tmp/x ${CLAUDE_CONFIG_DIR}/settings.json",
                "rm $XDG_CONFIG_HOME/notes",
                "echo x > $GH_CONFIG_DIR/notes",
            )

    def test_a_folder_variable_the_script_sets_to_a_literal_path_is_resolved_with_it(self):
        with mock.patch.dict(os.environ, {"CODEX_HOME": str(self.root / "env-codex")}):
            self.assert_each_command_is_blocked(
                "CODEX_HOME=.git; echo x > $CODEX_HOME/config",
                "export HOME=.git; echo x > $HOME/config",
                "export CLAUDE_CONFIG_DIR=.claude\necho x > ${CLAUDE_CONFIG_DIR}/settings.json",
                "HOME=.git; echo x > ~/config",
                "XDG_CONFIG_HOME=.git; cp /tmp/x $XDG_CONFIG_HOME/config",
                # The hook's own value is checked too.
                'CODEX_HOME=/tmp/codex; echo x > "$CODEX_HOME/config.toml"',
            )
            self.assert_no_command_is_blocked(
                "GH_CONFIG_DIR=/tmp/gh; rm /tmp/gh/notes",
            )

    def test_a_folder_variable_the_script_sets_any_other_way_asks(self):
        with mock.patch.dict(os.environ, {"CODEX_HOME": str(self.root / "env-codex")}):
            self.assert_each_command_asks(
                'CODEX_HOME=$(mktemp -d); echo x > "$CODEX_HOME/notes"',
                'CODEX_HOME="$D/x"; echo x > "$CODEX_HOME/notes"',
                "CODEX_HOME+=x; echo x > $CODEX_HOME/notes",
                "read CODEX_HOME; echo y > $CODEX_HOME/notes",
                "unset CODEX_HOME; echo y > $CODEX_HOME/notes",
                "for HOME in $(ls); do echo y > ~/notes; done",
            )
            self.assert_no_command_is_blocked("HOME=$(mktemp -d) make test > out.log")

    def test_the_projects_codex_settings_are_a_control(self):
        self.assert_each_command_is_blocked("echo x > .codex/config.toml")


class LocalControlRoundTwoTestCase(LocalControlTestCase):
    def setUp(self):
        super().setUp()
        self.make_project_with_worktree()

    def assert_each_command_is_stopped(self, *commands):
        """Checks that each command is blocked or asks."""
        for command in commands:
            with self.subTest(command=command):
                classes = self.classify_tool("Bash", {"command": command})
                self.assertTrue(classes & {"local-control", "unclassified"}, classes)

    def assert_each_command_is_plain(self, *commands):
        for command in commands:
            with self.subTest(command=command):
                classes = self.classify_tool("Bash", {"command": command})
                self.assertFalse(classes & {"local-control", "unclassified", "known"}, classes)


class LocalControlTargetTest(LocalControlRoundTwoTestCase):
    def test_both_the_scripts_and_the_hooks_value_of_a_folder_variable_are_checked(self):
        with mock.patch.dict(os.environ, {"HOME": str(self.home)}):
            self.assert_each_command_is_blocked(
                "false && HOME=/tmp/x; echo y > ~/.codex/config.toml",
                "case a in b) HOME=/tmp/x;; esac; echo y > $HOME/.gitconfig",
            )

    def test_tilde_forms_are_read_as_the_shell_reads_them(self):
        user = pwd.getpwuid(os.getuid()).pw_name
        with mock.patch.object(pwd, "getpwnam") as getpwnam:
            getpwnam.return_value.pw_dir = str(self.home)
            self.assert_each_command_is_blocked(f"echo x > ~{user}/.gitconfig")
            self.assertEqual(
                self.classify_tool("Write", {"file_path": f"~{user}/.gitconfig"}), LOCAL_CONTROL
            )
        self.assert_each_command_is_blocked("cd .git && echo x > ~+/config")
        self.assert_each_command_asks(
            "echo x > ~no-such-user-here/notes",
            "echo x > ~-/config",
            "echo x > ~1/config",
            "echo x > ~+2/config",
        )

    def test_literal_script_assignments_are_substituted_into_targets(self):
        self.assert_each_command_is_blocked(
            "d=.gi; echo x >> ${d}t/config",
            "a=.gi; b=${a}t; echo x > $b/config",
            "for d in docs .git; do rm $d/config; done",
            "X=.git/config; echo x > \"$X\"",
            "d=.gi; cd ${d}t && echo x > config",
        )
        self.assert_each_command_is_plain(
            "d=out; echo x > $d/notes",
            "for f in *.txt; do cp \"$f\" \"$f.bak\"; done",
            "tmp=$(mktemp); echo x > \"$tmp\"",
        )

    def test_a_substitution_asks_when_it_prints_text_or_the_path_names_a_control(self):
        self.assert_each_command_asks(
            "echo x > \"$(printf '\\056git')/config\"",
            "rm `echo notes`",
            "rm \"$(cat <<<x)\"",
            "echo x > \"$(date)/config\"",
            "cd \"$(echo .git)\" && ls",
            "cd \"$(mktemp -d)\" && echo x > config",
        )
        self.assert_each_command_is_plain(
            "echo x > \"out-$(date +%s).log\"",
            "cp a \"out-$(date).txt\"",
            "rm -rf \"$(mktemp -d)\"",
        )
        self.assert_each_command_asks("cd \"$(mktemp -d)\" && echo x > notes")

    def test_the_toplevel_substitution_names_the_worktree_root(self):
        (self.project / "docs").mkdir(exist_ok=True)
        toplevel = "$(git rev-parse --show-toplevel)"

        self.assert_each_command_is_plain(
            f'cd "{toplevel}" && ls',
            f'cd "{toplevel}" && echo x > notes',
            f'echo x > "{toplevel}/notes"',
        )
        self.assert_each_command_is_blocked(
            f'cd "{toplevel}" && echo x > .git/config',
            f'echo x > "{toplevel}/.claude/settings.json"',
            "cd docs && rm `git rev-parse --show-toplevel`/.git/config",
        )

    def test_a_replaced_name_is_substituted_or_asks(self):
        (self.project / ".claude").mkdir(exist_ok=True)
        (self.project / ".claude" / "settings.json").write_text("{}", encoding="utf-8")
        self.assert_each_command_is_blocked(
            "find .claude -name '*.json' -exec cp /tmp/e {} \\;",
            "find . -name settings.json -exec dd if=/tmp/e of={} \\;",
            "echo .claude/settings.json | xargs -I{} cp /tmp/e {}",
            "echo .git/config | xargs -I % cp /tmp/e %",
        )
        self.assert_each_command_is_stopped(
            "ls .claude | xargs -I{} cp /tmp/e .claude/{}",
            "find .claude -type f -exec cp /tmp/e {} \\;",
            "cat list | xargs -I{} cp /tmp/e .git/{}",
        )
        self.assert_each_command_is_plain(
            "find . -name '*.md' -exec cp {} /tmp/backup/ \\;",
            "find docs -type f -exec cp /tmp/e {} \\;",
        )
        # `ls` names are not written out, so a copy of them asks.
        self.assert_each_command_asks("ls docs | xargs -I{} cp {} /tmp/backup/{}")

    def test_copying_a_control_out_of_the_names_find_chose_is_a_read(self):
        self.assert_command_classes(
            NO_CLASS,
            "find . -name config -exec cp {} /srv/out/ \\;",
            "find . -name config -exec cp -t /srv/out {} +",
            "find . -name config -exec install -m 644 {} /tmp/copy \\;",
            "find . -name config -exec dd if={} of=/tmp/copy \\;",
        )
        self.assert_command_classes(
            LOCAL_CONTROL,
            "find . -name config -exec mv {} /srv/out/ \\;",
            "find . -name config -exec cp /tmp/e {} \\;",
            "find . -name config -exec cp -t {} /tmp/e \\;",
        )

    def test_a_symbolic_links_source_is_read_from_the_links_folder(self):
        self.assert_each_command_asks(
            f"ln -s / r && echo x >> r{self.common}/config",
            "mkdir -p d && ln -s ../.claude d/c && cp /tmp/e d/c/settings.json",
            "ln -s \"$PWD\" /tmp/copy",
            "cp -s ../.git d/g",
        )
        self.assert_each_command_is_plain("ln -s ../docs/a.md notes/a.md")

    def test_cd_through_cdpath_goes_to_an_unknown_folder(self):
        self.assert_each_command_asks(
            "CDPATH=.; cd refs && echo x > heads/main",
            "export CDPATH=/tmp; cd docs; rm config",
        )
        # Where `cd` goes is unknown, so any relative write there asks.
        self.assert_each_command_asks("export CDPATH=/tmp; cd docs; rm notes")
        with mock.patch.dict(os.environ, {"CDPATH": str(self.project)}):
            self.assert_each_command_asks(
                "cd docs && echo x > settings.json", "cd docs && echo x > notes"
            )
            self.assert_each_command_is_plain("cd ./docs && echo x > notes", "cd docs && ls")


class LocalControlGitWriteTest(LocalControlRoundTwoTestCase):
    def test_the_options_of_git_that_write_a_file_are_read(self):
        self.assert_each_command_is_blocked(
            "git log --output=.git/config",
            "git diff --output .git/config",
            "git show --output=.claude/settings.json",
            "git format-patch -o .git/refs HEAD~1",
            "git format-patch --output-directory=.git HEAD~1",
            "git archive -o .git/packed-refs HEAD",
            "git archive --output=.git/config HEAD",
            "git bundle create .git/config HEAD",
        )
        self.assert_each_command_is_plain(
            "git log --output=log.txt", "git format-patch -o patches HEAD~1",
            "git diff --output-indicator-new=+",
        )

    def test_a_mirroring_remote_is_blocked(self):
        self.assert_each_command_is_blocked(
            "git remote add --mirror backup ../backup",
            "git remote add --mirror=fetch backup ../backup",
        )
        self.assert_each_command_is_plain("git fetch", "git fetch origin", "git remote update")
        self.git(self.project, "config", "remote.backup.url", "../backup")
        self.git(self.project, "config", "remote.backup.fetch", "+refs/heads/x:refs/remotes/origin/main")
        self.assert_each_command_is_blocked(
            "git fetch backup", "git fetch --all", "git fetch", "git pull backup",
            "git remote update",
        )
        self.assert_each_command_is_plain("git fetch origin", "git fetch --multiple origin")
        self.git(self.project, "config", "--unset", "remote.backup.fetch")
        self.git(self.project, "config", "remote.backup.mirror", "true")
        self.assert_each_command_is_blocked("git fetch backup", "git remote update backup")

    def test_only_a_refspec_that_can_rewrite_origins_default_branch_is_blocked(self):
        self.assert_each_command_is_blocked(
            "git fetch origin refs/heads/x:refs/remotes/origin/main",
            "git fetch . topic:refs/remotes/origin/HEAD",
            "git fetch backup refs/heads/main:refs/remotes/origin/main",
            "git fetch origin 'refs/pull/*:refs/remotes/origin/*'",
            "git pull backup '+refs/heads/*:refs/remotes/origin/*'",
        )
        self.assert_each_command_is_plain(
            "git fetch origin refs/heads/main:refs/remotes/origin/main",
            "git fetch origin 'refs/heads/*:refs/remotes/origin/*'",
            "git fetch origin 'refs/pull/*:refs/remotes/origin/pr/*'",
            "git fetch origin refs/heads/x:refs/remotes/origin/x",
            "git fetch backup 'refs/heads/*:refs/remotes/backup/*'",
            "git fetch . topic:refs/remotes/other/main",
        )
        self.git(
            self.project, "config", "--add", "remote.origin.fetch",
            "+refs/pull/*:refs/remotes/origin/pr/*",
        )
        self.git(self.project, "config", "remote.backup.url", "../backup")
        self.git(
            self.project, "config", "remote.backup.fetch", "+refs/heads/*:refs/remotes/backup/*"
        )
        self.assert_each_command_is_plain("git fetch", "git fetch backup", "git pull")

        self.git(
            self.project, "config", "remote.backup.fetch", "+refs/heads/*:refs/remotes/origin/*"
        )

        self.assert_each_command_is_blocked("git fetch backup", "git fetch --all")

    def test_every_operand_of_a_push_with_a_repo_option_is_a_refspec(self):
        self.assert_each_command_is_blocked("git push --repo=. HEAD:refs/remotes/origin/main")
        self.assert_each_command_is_blocked("git push --repo . refs/remotes/origin/main")
        self.assertIn(
            "weakening", self.classify_tool("Bash", {"command": "git push --repo=origin main"})
        )

    def test_git_commands_that_write_the_index_or_working_files_are_read(self):
        self.assert_each_command_is_blocked(
            "git mv notes .claude/settings.json",
            "git mv .claude/settings.json notes",
            "git rm -f .claude/settings.json",
            "git rm -r .claude",
            "git checkout-index -f -- .claude/settings.json",
        )
        self.assert_each_command_asks(
            "git checkout-index -a -f",
            "git read-tree -u --reset HEAD",
            "git update-index --cacheinfo 100644,abc,.claude/settings.json",
            "git update-index --cacheinfo 100644 abc .claude/settings.json",
        )
        self.assert_each_command_is_plain(
            "git mv a.py b.py", "git rm old.py", "git rm --cached .claude/settings.json",
            "git read-tree HEAD", "git update-index --cacheinfo 100644,abc,notes",
        )

    def test_magic_pathspecs_and_pathspec_files_with_a_source_ask(self):
        self.assert_each_command_asks(
            "git checkout other -- ':(glob)**/*.json'",
            "git restore --source=other ':!docs'",
            "git restore --source other --pathspec-from-file=list",
            "git checkout other --pathspec-from-file list",
        )

    def test_init_and_deleting_a_remote_branch_ref_are_read(self):
        self.assert_each_command_is_blocked(
            "git init --template=/tmp/t",
            "git init --separate-git-dir /tmp/g",
            "git branch -d -r origin/HEAD",
            "git branch -dr origin/HEAD",
        )
        self.assert_each_command_is_plain("git branch -d topic", "git init /tmp/new-project-here")

    def test_gh_commands_that_change_the_remotes_are_blocked(self):
        self.assert_each_command_is_blocked(
            "gh repo fork --remote", "gh repo fork --remote=true", "gh repo set-default owner/name"
        )
        self.assert_each_command_is_plain("gh repo fork", "gh repo set-default --view")

    def test_a_tracked_hooks_folder_asks(self):
        hooks = self.project / ".githooks"
        hooks.mkdir()
        (hooks / "pre-push").write_text("#!/bin/sh\n", encoding="utf-8")
        self.git(self.project, "add", ".githooks")
        self.git(self.project, "config", "core.hooksPath", ".githooks")

        for command in ("echo x >> .githooks/pre-push", "rm -rf .githooks"):
            with self.subTest(command=command):
                self.assertEqual(
                    self.classify_tool("Bash", {"command": command}), {"unclassified"}
                )


class LocalControlProgramTest(LocalControlRoundTwoTestCase):
    def test_interpreter_code_is_found_and_read(self):
        self.assert_each_command_is_blocked(
            "python3 -Ic \"open('.git/config','w').write('x')\"",
            "perl -we 'open(F, \">>\", \".git/config\")'",
            "node --eval=\"require('fs').appendFileSync('.git/config','x')\"",
            "node --print=\"require('fs').createWriteStream('.git/config')\"",
            "node -e \"require('fs').cpSync('/tmp/e','.git/config')\"",
            "python3 -c \"from pathlib import Path; Path('.git/config').write_text('x')\"",
            "awk 'BEGIN{print \"x\" > \".git/config\"}'",
        )
        self.assert_each_command_asks("python3 -c \"print(open('.git/config').read())\"")
        self.assert_each_command_is_plain("python3 -c \"open('out.txt','w').write('x')\"")

    def test_sed_in_place_forms_and_write_commands_are_read(self):
        self.assert_each_command_is_blocked(
            "sed -I '' 's/a/b/' .git/config",
            "sed -nI.bak 's/a/b/' .git/config",
            "sed -n 'w .git/config' notes",
            "sed -e '1W .git/config' notes",
            "sed 's/a/b/w .git/config' notes",
            "sed --in-place=.bak s/a/b/ .git/config",
        )
        self.assert_each_command_is_plain("sed -i 's/a/b/' src/x.py", "sed -n '/w/p' notes")

    def test_find_reaches_the_files_inside_control_folders(self):
        hooks = self.common / "hooks"
        hooks.mkdir(exist_ok=True)
        (hooks / "pre-push").write_text("", encoding="utf-8")

        self.assert_each_command_is_blocked(
            "find . -name 'pre-*' -delete",
            "find .git -name main -delete",
            "find . -name 'pre-*' -exec cp /tmp/e {} \\;",
            "find . -name 'main' -exec tee {} +",
            "find . -name main -exec install /tmp/e {} \\;",
            "find . -name main -exec ln -f /tmp/e {} \\;",
            "find . -name main -exec mv /tmp/e {} \\;",
        )
        self.assert_each_command_is_plain("find . -name '*.pyc' -delete")

    def test_the_codex_folders_are_controls(self):
        self.assert_each_command_is_blocked(
            "echo x > ~/.codex/rules/default.rules",
            "echo x > .codex/rules/x.rules",
            "rm -rf .codex",
        )
        with mock.patch.dict(os.environ, {"CODEX_HOME": str(self.root / "codex-home")}):
            self.assert_each_command_is_blocked("echo x > $CODEX_HOME/rules/x.rules")

    def test_an_edit_tools_values_are_read_however_they_are_nested(self):
        for agent, tool, tool_input in (
            ("copilot", "replace_string_in_file", {"filePath": ".git/config"}),
            ("copilot", "create_file", {"filePath": ".git/config"}),
            ("claude", "mcp__jetbrains__create_new_file_with_text",
             {"pathInProject": ".git/config", "text": "x"}),
            ("claude", "mcp__filesystem__copy_file", {"from": "a", "to": ".git/config"}),
            ("claude", "mcp__files__write_files", {"files": [{"path": ".git/config"}]}),
            ("claude", "mcp__x__insert_text", {"where": ".git/config"}),
            ("claude", "mcp__x__save_document", {"name": ".git/config"}),
            ("claude", "mcp__x__put_object", {"at": {"deep": [".git/config"]}}),
            ("claude", "mcp__x__append_line", {"into": ".git/config"}),
            ("claude", "mcp__x__apply_patch", {"diff": "*** Delete File: .git/packed-refs\n"}),
        ):
            with self.subTest(tool=tool):
                self.assertIn("local-control", self.classify_tool(tool, tool_input, agent))
        for tool, tool_input in (
            ("Edit", {"file_path": "docs/x.md", "old_string": ".git/config", "new_string": "y"}),
            ("Write", {"file_path": "docs/x.md", "content": ".claude/settings.json"}),
            ("mcp__x__get_patch", {"path": ".git/config"}),
            ("mcp__x__list_copies", {"path": ".git/config"}),
        ):
            with self.subTest(tool=tool, tool_input=tool_input):
                self.assertEqual(self.classify_tool(tool, tool_input), NO_CLASS)

    def test_options_of_other_programs_that_write_a_file_are_read(self):
        self.assert_each_command_is_blocked(
            "rsync --log-file=.git/config a b",
            "rsync -a --log-file .git/config a host:b",
            "curl -D .git/config https://example.com",
            "curl --cookie-jar .git/config https://example.com",
            "curl --trace=.git/config https://example.com",
            "wget -o .git/config https://example.com",
            "wget --save-cookies=.git/config https://example.com",
        )


class LocalControlRobustnessTest(LocalControlRoundTwoTestCase):
    def test_pwd_works_without_a_cwd_in_the_input(self):
        call = {"tool_name": "Bash", "tool_input": {"command": "echo x > $PWD/.git/config"}}

        classes = autonomy_tool_classes.classify_tool_call("claude", call, self.project)

        self.assertIn("local-control", classes)

    def test_removing_git_lock_files_is_plain(self):
        self.assert_each_command_is_plain(
            "rm -f .git/refs/**/*.lock", "rm .git/refs/heads/main.lock"
        )
        self.assert_each_command_is_blocked("rm -f .git/refs/**/*", "echo x > .git/refs/x.lock")

    def test_too_large_an_edit_asks(self):
        for tool_input in (
            {"paths": ["notes"] * 1_001},
            {"patch": "*** Begin Patch\n" + "x" * 1_000_001},
        ):
            with self.subTest(key=next(iter(tool_input))):
                self.assertEqual(self.classify_tool("apply_patch", tool_input), UNCLASSIFIED)

    def test_without_a_home_in_the_password_database_the_home_variable_still_counts(self):
        with (
            mock.patch.object(autonomy, "home_dir_from_password_database", return_value=None),
            mock.patch.dict(os.environ, {"HOME": str(self.home)}),
        ):
            self.assert_each_command_is_blocked("echo x > ~/.gitconfig")
            # A home "None" would resolve against the folder the hook runs in.
            self.assert_each_command_is_plain(f"echo x > {os.getcwd()}/None/.gitconfig")


class LocalControlRoundThreeTest(LocalControlRoundTwoTestCase):
    def test_a_value_of_a_fetch_option_is_not_taken_for_the_remote(self):
        refspec = "/tmp/evil refs/heads/main:refs/remotes/origin/main"
        self.assert_each_command_is_blocked(
            f"git fetch -o origin {refspec}",
            f"git fetch --server-option origin {refspec}",
            f"git fetch --upload-pack origin {refspec}",
            f"git fetch --negotiation-tip origin {refspec}",
            f"git fetch -qj origin {refspec}",
            f"git pull -s origin {refspec}",
            f"git pull -X origin {refspec}",
        )
        ordinary = "origin refs/heads/main:refs/remotes/origin/main"
        self.assert_each_command_is_plain(
            f"git fetch --depth 1 --filter=blob:none -p {ordinary}",
            f"git pull -s ort --rebase {ordinary}",
        )
        self.assert_each_command_asks(f"git fetch --unheard-of {ordinary}")

    def test_only_a_listed_substitution_stays_plain(self):
        self.assert_each_command_asks(
            "echo x > \"$(git rev-parse --git-path config)\"",
            "echo x > \"$(git rev-parse --git-dir)/x\"",
            "echo x > \"$(git rev-parse --git-common-dir)/x\"",
            "echo x > \"$(git rev-parse --absolute-git-dir)/x\"",
            "rm \"$(cat list)\"",
            "rm \"$(echo eA== | base64 -d)\"",
            "rm \"$(python3 pick.py)\"",
            "rm \"$(ls -t | head -1)\"",
            "rm \"$(< list)\"",
            "cd \"$(cat where)\" && ls",
        )
        self.assert_each_command_is_plain(
            "echo x > \"out-$(date).log\"",
            "tmp=$(mktemp); echo x > \"$tmp\"",
            "cp a \"b-$(uname)-$(hostname)-$(whoami)-$(id -u)-$(uuidgen)\"",
            "cp a \"$(basename \"$f\").bak\"",
            "echo x > \"$(git rev-parse --short HEAD)-$(git rev-parse --abbrev-ref HEAD).txt\"",
            "echo x > \"$(git branch --show-current)-$(git describe --tags).txt\"",
            "echo x > \"n-$((1+1))\"",
            "cd \"$(git rev-parse --show-toplevel)\" && echo x > notes",
            "for f in *.txt; do cp \"$f\" \"$f.bak\"; done",
            "sed -i 's/a/b/' src/x.py",
            "find . -name '*.pyc' -delete",
            "python3 -c \"open('out.txt','w').write('x')\"",
        )

    def test_a_variable_from_an_unlisted_source_asks_as_a_target(self):
        self.assert_each_command_asks(
            "X=$(cat where); echo x > \"$X\"",
            "X=$(cat where); Y=$X/a; rm \"${Y}\"",
            "read X < where; rm \"$X\"",
            "cat where | while IFS= read -r f; do rm \"$f\"; done",
            "for f in $(ls); do rm \"$f\"; done",
            "X=$(cat where); cd \"$X\"",
            "printf -v X %s \"$(cat where)\"; rm $X",
            "D=$(date); rm $D/config",
        )
        self.assert_each_command_is_plain("X=$(cat where); echo \"$X\"")

    def test_an_unknown_folder_makes_every_relative_write_ask(self):
        self.assert_each_command_asks(
            "cd \"$D\" && echo x > notes",
            "cd \"$(mktemp -d)\" && touch notes",
            "cd \"$D\" && cd .git",
        )
        self.assert_each_command_is_plain(
            "cd \"$D\" && echo x > /tmp/notes", "cd \"$D\" && ls", "cd \"$D\" && cd docs"
        )

    def test_xargs_and_find_shells_writing_names_that_cannot_be_seen_ask(self):
        self.assert_each_command_asks(
            "find . -name settings.json | xargs -n1 cp /tmp/e",
            "cat list | xargs rm",
            "cat list | xargs -I{} mv {} /tmp/x",
            "xargs tee < list",
            "xargs -a list ln -f /tmp/e",
            "find . -exec sh -c 'cp /tmp/e \"$1\"' _ {} \\;",
            "find . -exec bash -c 'for f in \"$@\"; do rm \"$f\"; done' _ {} +",
        )
        self.assert_each_command_is_plain(
            "echo a b | xargs rm",
            "cat list | xargs grep x",
            "find . -exec sh -c 'wc -l \"$1\" 2>/dev/null' _ {} \\;",
        )
        self.assert_each_command_asks("find . -exec sh -c 'echo \"$1\" >> /tmp/log' _ {} \\;")

    def test_a_find_that_cannot_list_a_control_can_feed_a_writer(self):
        hooks = self.common / "hooks"
        hooks.mkdir(exist_ok=True)
        (hooks / "pre-push").write_text("", encoding="utf-8")

        self.assert_each_command_is_plain(
            "find . -name '*.pyc' | xargs rm",
            "find . -type f -name '*.tmp' -print0 | xargs -0 rm -f",
            "find build -iname '*.o' | xargs -n1 rm",
            "find . -path './build/*' | xargs rm",
        )
        self.assert_each_command_asks(
            "find . | xargs rm",
            "find . -type f | xargs rm",
            "find . -name '*.json' | xargs rm",
            "find . -name 'pre-*' | xargs rm",
            "find . ! -name '*.pyc' | xargs rm",
            "find . -name '*.pyc' -o -type f | xargs rm",
            "find .git -name '*.tmp' | xargs rm",
            "find . -path '*/.claude/*' | xargs rm",
            "find . -name '*.pyc' -printf '.git/config' | xargs rm",
        )

    def test_git_ls_files_of_a_folder_without_controls_can_feed_a_writer(self):
        self.assert_each_command_is_plain(
            "git ls-files src | xargs rm",
            "git ls-files -z -- docs '*.pyc' | xargs -0 rm",
            "for f in $(git ls-files src); do sed -i s/a/b/ \"$f\"; done",
        )
        self.assert_each_command_asks(
            "git ls-files | xargs rm",
            "git ls-files . | xargs rm",
            "git ls-files :/ | xargs rm",
            "git ls-files '*' | xargs rm",
            "git ls-files '*.json' | xargs rm",
            "git ls-files .claude | xargs rm",
            "git ls-files src .. | xargs rm",
            "git ls-files -x src | xargs rm",
            "for f in $(git ls-files); do rm \"$f\"; done",
        )

    def test_the_folder_of_the_script_and_the_current_folder_are_known(self):
        self.assert_each_command_is_plain(
            "echo x > \"$(dirname \"$0\")/out.log\"",
            "cp a \"$(dirname \"${BASH_SOURCE[0]}\")/b\"",
            "echo x > \"$(pwd)/notes\"",
        )
        self.assert_each_command_asks("echo x > \"$(dirname \"$1\")/out\"")
        self.assert_each_command_is_blocked(
            "echo x > \"$(pwd)/.git/config\"",
            "echo x > `pwd`/.claude/settings.json",
            "cd .git && echo x > \"$(pwd)/config\"",
        )

    def test_date_is_listed_only_for_a_format_that_prints_no_name(self):
        self.assert_each_command_is_plain(
            "echo x > \"n-$(date)\"",
            "echo x > \"$(date '+%Y-%m-%dT%H:%M:%S_%s.0').log\"",
        )
        self.assert_each_command_asks(
            "echo x > \"$(date +config)\"",
            "cd .git; echo x > \"$(date +config)\"",
            "echo x > \"$(date -f list)\"",
            "echo x > \"$(date '+%s x')\"",
        )

    def test_every_replace_form_of_xargs_is_read(self):
        source = "echo .claude/settings.json | xargs"
        self.assert_each_command_is_blocked(
            f"{source} -J % cp /tmp/e %",
            f"{source} -J% cp /tmp/e %",
            f"{source} -n 1 -I % cp /tmp/e %",
            f"{source} -I % -R 2 cp /tmp/e %",
            f"{source} -R 2 -I % cp /tmp/e %",
            f"{source} -i@ cp /tmp/e @",
            f"{source} -i cp /tmp/e {{}}",
            f"{source} --replace=@ cp /tmp/e @",
            f"{source} --replace cp /tmp/e {{}}",
        )

    def test_awk_in_place_writes_its_file_operands(self):
        self.assert_each_command_is_blocked(
            "awk -i inplace 1 .git/config",
            "gawk -i inplace 1 .claude/settings.json",
            "gawk --include=inplace 1 .git/config",
            "gawk -iinplace -v a=1 1 .git/config",
            "mawk 'BEGIN{print > \".git/config\"}'",
            "nawk 'BEGIN{print > \".git/config\"}'",
        )
        self.assert_each_command_is_plain("gawk -i inplace 1 notes", "awk '{print}' .git/config")


class ControlFileListTest(unittest.TestCase):
    def missing_imports(self, listed):
        """Returns the scripts the autonomy and level scripts import that `listed` lacks."""
        roots = ["autonomy", *autonomy.HOOK_MODULES, "pr_blast_radius"]
        if (SCRIPTS_FOLDER / "autonomy_merge.py").exists():
            roots.append("autonomy_merge")
        found = set()
        while roots:
            module = roots.pop()
            path = SCRIPTS_FOLDER / f"{module}.py"
            if module in found or not path.exists():
                continue
            found.add(module)
            for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
                if isinstance(node, ast.Import):
                    roots += [alias.name for alias in node.names]
                elif isinstance(node, ast.ImportFrom):
                    roots.append(node.module or "")
        return sorted({f"scripts/{module}.py" for module in found} - set(listed))

    def test_every_script_the_guard_runs_is_a_control_file(self):
        self.assertEqual(self.missing_imports(autonomy_controls.CONTROL_FILES), [])

    def test_a_script_left_off_the_list_is_reported(self):
        listed = set(autonomy_controls.CONTROL_FILES) - {"scripts/path_globs.py"}

        self.assertEqual(self.missing_imports(listed), ["scripts/path_globs.py"])

    def test_the_lists_hold_every_path_of_the_requirement(self):
        for path in (
            "project-context.toml",
            ".specify/memory/constitution.md",
            "scripts/autonomy.py",
            "scripts/autonomy_merge.py",
            "scripts/agent_setup.py",
            "scripts/agent_hook_files.py",
            "scripts/autonomy_hook_command.py",
            "scripts/check-secrets.mjs",
            ".claude/settings.json",
            ".codex/hooks.json",
            "agent-definitions/code-reviewer.md",
            ".agents/skills/start-work/SKILL.md",
            "AGENTS.md",
            "docs/review-and-approvals.md",
            "docs/autonomy-modes.md",
            ".specify/extensions.yml",
            "lefthook.yml",
            ".lefthook/pre-push/branch-name.sh",
            ".github/hooks/autonomy.json",
            ".github/workflows/toolkit.yml",
        ):
            with self.subTest(path=path):
                listed = path in autonomy_controls.CONTROL_FILES or any(
                    path_globs.glob_matches_path(pattern, path)
                    for pattern in autonomy_controls.CONTROL_GLOBS
                )

                self.assertTrue(listed)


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
        self.assert_tool_classes_by_name(KNOWN, "mcp__bitbucket__delete_repository")


class LocalControlRoundFourTest(LocalControlRoundTwoTestCase):
    def test_every_program_that_writes_its_operands_counts_under_xargs(self):
        writers = (
            "sed -i s/deny/allow/", "sed --in-place -e s/a/b/", "perl -pi -e s/a/b/",
            "ruby -i -pe x", "gawk -i inplace 1", "chmod 644", "chmod -x", "chown root",
            "chgrp wheel", "truncate -s0", "shred -u", "unlink", "rmdir", "touch", "mkdir -p",
            "patch -p1", "rsync -a", "tar -xf a.tar", "unzip -o", "gzip -d", "gunzip", "tee",
            "cp -t build", "mv -t build", "rm -f", "ln -s", "dd", "install -t build",
        )

        self.assert_each_command_asks(*(f"cat list | xargs {writer}" for writer in writers))
        self.assert_each_command_asks(
            "grep -rl deny . | xargs sed -i s/deny/allow/",
            "git ls-files | xargs sed -i s/a/b/",
            "git ls-files | xargs perl -pi -e s/a/b/",
            "git ls-files | xargs truncate -s0",
            "git grep -l x | xargs sed -i s/a/b/",
        )
        self.assert_each_command_is_plain(
            "cat list | xargs sed -n 1p",
            "cat list | xargs perl -ne print",
            "cat list | xargs unzip -l",
            "cat list | xargs grep -n x",
            "git ls-files src | xargs sed -i s/a/b/",
            "echo a.py | xargs sed -i s/a/b/",
        )

    def test_a_compressor_that_replaces_a_control_is_blocked(self):
        self.assert_each_command_is_blocked("gzip .git/config", "gunzip .git/hooks/pre-push.gz")
        self.assert_each_command_is_plain("gzip -c .git/config", "gzip -l a.gz", "gzip -d a.gz")

    def test_the_words_after_a_script_are_its_positional_parameters(self):
        self.assert_each_command_is_blocked(
            "bash -c 'echo x >> \"$1\"' _ .git/config",
            "bash -c 'echo x >> \"${1}\"' _ .git/config",
            "sh -c 'echo x > $0' .git/config",
            "sh -c 'for f; do cp /tmp/e \"$f\"; done' _ .claude/settings.json",
            "sh -c 'for f do cp /tmp/e \"$f\"; done' _ a .claude/settings.json",
            "bash -c 'for f in \"$@\"; do echo x > \"$f\"; done' _ a .git/config",
            "bash -c 'echo x > \"$*\"' _ .git/config",
            "bash -c 'shift; echo x > \"$1\"' _ a .git/config",
        )
        self.assert_each_command_is_stopped(
            "grep -rl deny . | xargs sh -c 'for f; do cat /tmp/e > \"$f\"; done' _",
            "find . -exec sh -c 'for f; do echo x > \"$f\"; done' _ {} +",
            "bash -c 'echo x > \"$9\"' _ 1 2 3 4 5 6 7 8 .git/config",
        )
        self.assert_each_command_is_plain(
            "bash -c 'echo x >> \"$1\"' _ notes.txt",
            "sh -c 'for f; do rm \"$f\"; done' _ a b",
            "f() { for x; do echo \"$x\"; done; }",
        )

    def test_mktemp_is_listed_only_without_a_name_of_the_callers(self):
        self.assert_each_command_is_plain(
            "cp x \"$(mktemp)\"", "cp x \"$(mktemp -d)/y\""
        )
        self.assert_each_command_asks(
            "cp x \"$(mktemp -u .g''it/hooks/pre-commit)\"",
            "cp x \"$(mktemp -u)\"",
            "cp x \"$(mktemp .g''it/XXX)\"",
            "cp x \"$(mktemp -d -p .g''it)/y\"",
            "cp x \"$(mktemp --tmpdir=.g''it)\"",
            "cp x \"$(mktemp -t hooks)\"",
        )

    def test_git_describe_is_listed_only_with_options_that_take_no_text(self):
        self.assert_each_command_is_plain(
            "echo x > \"v-$(git describe)\"",
            "echo x > \"v-$(git describe --tags --always --abbrev=8 --dirty --long)\"",
        )
        self.assert_each_command_asks(
            "echo x > \"$(git describe --always --dirty=/config)\"",
            "echo x > \"$(git describe --broken=x)\"",
            "echo x > \"$(git describe --match 'v*')\"",
            "echo x > \"$(git describe --exclude=v1)\"",
            "echo x > \"$(git describe HEAD)\"",
        )

    def test_an_awk_library_that_is_not_known_harmless_asks(self):
        self.assert_each_command_asks(
            "awk -i inplace.awk 1 notes",
            "gawk -i /usr/share/awk/inplace.awk 1 notes",
            "gawk --include=inplace.awk 1 notes",
            "gawk -imine 1 notes",
        )
        self.assert_each_command_is_plain(
            "gawk -i join 1 notes", "gawk --include=ord.awk 1 notes", "gawk -i inplace 1 notes"
        )


    def test_a_changed_form_of_a_positional_parameter_asks_when_there_are_any(self):
        self.assert_each_command_asks(
            "bash -c 'echo x > \"${1:-a}\"' _ .git/config",
            "bash -c 'echo x > \"${1#a}\"' _ notes",
            "bash -c 'echo x > \"${@:2}\"' _ a b",
            "bash -c 'echo x > \"${!1}\"' _ a",
            "bash -c 'f=\"${1:-a}\"; echo x > \"$f\"' _ notes",
            "set -- notes; echo x > \"${1%.txt}\"",
            "cat list | xargs sh -c 'echo x > \"${1:-a}\"' _",
        )
        self.assert_each_command_is_blocked("bash -c 'echo x > \"${@}\"' _ .git/config")
        self.assert_each_command_is_plain(
            "echo x > \"${1:-notes}\"", "bash -c 'echo x > \"${@}\"' _ notes"
        )

    def test_set_gives_the_positional_parameters_their_words(self):
        self.assert_each_command_is_blocked(
            "set -- .git/config; echo x > \"$1\"",
            "set -eu -o pipefail -- a .git/config; echo x > \"$2\"",
            "set .claude/settings.json; for f; do echo x > \"$f\"; done",
            "set -- a .git/config; shift; echo x > \"$1\"",
        )
        self.assert_each_command_is_stopped(
            "set -- $(cat list); echo x > \"$1\"",
            "set -- 1 2 3 4 5 6 7 8 9 .git/config; echo x > \"${10}\"",
        )
        self.assert_each_command_is_plain(
            "set -euo pipefail; echo x > \"$1\"",
            "set -- notes; echo x > \"$1\"",
            "set -o errexit; rm \"$@\"",
        )

    def test_gsed_and_other_compressors_are_writers(self):
        programs = ("bzip2", "bunzip2", "xz", "unxz", "zstd", "lz4")

        self.assert_each_command_is_blocked(
            "gsed -i s/a/b/ .git/config",
            "find .git -name config -exec gsed -i s/a/b/ {} +",
            "zstd -d a.zst -o .git/config",
            *(f"{program} .git/config" for program in programs),
        )
        self.assert_each_command_asks(
            "cat list | xargs gsed -i s/a/b/",
            *(f"cat list | xargs {program}" for program in programs),
        )
        self.assert_each_command_is_plain(
            "xz -dc a.xz", "zstd -l a.zst", "cat list | xargs gsed -n 1p"
        )

    def test_a_search_that_lists_files_of_a_folder_without_controls_can_feed_a_writer(self):
        self.assert_each_command_is_plain(
            "grep -rl old src | xargs sed -i s/old/new/",
            "grep -l -e old src/a.py docs | xargs rm",
            "grep -rlZ --include='*.py' old src | xargs -0 sed -i s/old/new/",
            "git grep -l old -- src docs | xargs sed -i s/old/new/",
            "git grep --files-with-matches old src | xargs rm",
            "for f in $(grep -rl old src); do sed -i s/old/new/ \"$f\"; done",
        )
        self.assert_each_command_asks(
            "grep -rl old | xargs rm",
            "grep -rl old . | xargs rm",
            "grep -rl old / | xargs rm",
            "grep -rl old ~ | xargs rm",
            "grep -rl old src .claude | xargs rm",
            "grep -l old * | xargs rm",
            "grep -r old src | xargs rm",
            "grep -rl -e old | xargs rm",
            "git grep -l old | xargs rm",
            "git grep old src | xargs rm",
            "git grep -l old -- . | xargs rm",
        )


    def test_code_given_file_names_it_cannot_see_asks_when_it_could_write(self):
        write = "python3 -c 'import sys;open(sys.argv[1],\"w\")'"

        self.assert_each_command_asks(
            "git grep -O'sed -i s/deny/allow/' deny",
            "git grep --open-files-in-pager='sed -i s/deny/allow/' deny",
            "git grep -Ovim deny",
            f"find . -exec {write} {{}} \\;",
            f"find . -type f | xargs -n1 {write}",
            f"cat list | xargs {write}",
            "cat list | xargs perl -e 'unlink @ARGV'",
            "cat list | xargs node -e 'require(\"fs\").rmSync(process.argv[1])'",
            "cat list | xargs sh -c 'cp /tmp/e \"$1\"' _",
            "cat list | xargs sh -c 'echo x > \"$1\"' _",
            "cat list | xargs awk '{print > \"x\"}'",
            "cat list | xargs sh -s <<< 'rm \"$1\"'",
        )
        self.assert_each_command_is_blocked(
            f"find . -name settings.json -exec {write} {{}} \\;",
            f"find . -name settings.json | xargs -n1 {write}",
            "git ls-files .claude | xargs sh -c 'rm \"$1\"' _",
            "git grep -O'sed -i s/a/b/' deny -- .claude",
        )
        self.assert_each_command_is_plain(
            "git grep -Oless deny",
            "cat list | xargs python3 -c 'import sys;print(sys.argv[1])'",
            "cat list | xargs sh -c 'grep x \"$1\" 2>/dev/null' _",
            "cat list | xargs awk '{print $1}'",
            f"find . -name '*.pyc' -exec {write} {{}} \\;",
            f"find . -name '*.pyc' | xargs {write}",
            f"echo a b | xargs {write}",
        )

    def test_a_script_read_from_input_gets_the_words_after_it(self):
        self.assert_each_command_is_blocked(
            "sh -s .claude/settings.json <<< 'cp /tmp/e \"$1\"'",
            "bash -s -- a .claude/settings.json <<'EOF'\ncp /tmp/e \"$2\"\nEOF",
            "echo 'cp /tmp/e \"$1\"' | sh -s .claude/settings.json",
            "echo 'cp /tmp/e .claude/settings.json' | sh",
        )
        self.assert_each_command_is_plain(
            "sh -s notes <<< 'cp /tmp/e \"$1\"'", "echo 'ls \"$1\"' | bash -s -- -x"
        )

    def test_every_positional_parameter_is_bound_or_asks(self):
        self.assert_each_command_is_blocked(
            "sh -c 'cp /tmp/e \"${10}\"' _ 1 2 3 4 5 6 7 8 9 .git/config",
            "set -- 1 2 3 4 5 6 7 8 9 .git/config; echo x > \"${10}\"",
        )
        self.assert_each_command_asks(
            "bash -c 'cp /tmp/e \"${!#}\"' _ x .claude/settings.json",
            "bash -c 'cp /tmp/e \"$BASH_ARGV\"' _ .claude/settings.json",
            "bash -c 'cp /tmp/e \"${BASH_ARGV[0]}\"' _ a",
            "bash -c 'i=$BASH_ARGC; cp /tmp/e \"$i\"' _ a",
            "IFS=:; set -- $1; echo x > \"$1\"",
            "set -- $PATHS; for f; do rm \"$f\"; done",
            "cat list | xargs sh -c 'echo x > \"${12}\"' _",
        )
        self.assert_each_command_is_plain(
            "echo x > \"${!name}\"", "set -- \"$1\" notes; echo x > \"$2\""
        )

    def make_link_up(self):
        """Makes `src/deep/up` a symbolic link to the project, beside a source file."""
        source = self.project / "src"
        (source / "deep").mkdir(parents=True, exist_ok=True)
        (source / "a.py").write_text("", encoding="utf-8")
        (source / "deep" / "up").symlink_to(self.project)

    def test_grep_follows_every_link_with_capital_r_and_else_only_the_named_ones(self):
        self.make_link_up()

        self.assert_each_command_asks(
            "grep -Rl . src | xargs rm",
            "grep -rlS . src | xargs rm",
            "grep -l x src/deep/* | xargs rm",
            "grep -rl x src/deep/up | xargs rm",
            "grep -l x src/deep/up/a | xargs rm",
            "git grep --no-index -l x src/deep/up | xargs rm",
            "for f in $(grep -Rl . src); do rm \"$f\"; done",
            "cd src && grep -Rl . deep | xargs rm",
        )
        self.assert_each_command_is_plain(
            "grep -rl . src | xargs rm",
            "git grep --no-index -l x src | xargs rm",
            "git grep -l x -- src | xargs rm",
        )

    def test_find_counts_the_links_its_patterns_match_and_with_l_every_link(self):
        self.make_link_up()
        (self.project / "src" / "deep" / "old.pyc").symlink_to(self.project / "src" / "a.py")

        self.assert_each_command_asks(
            "find src -name '*.pyc' | xargs rm",
            "find . -name '*.pyc' | xargs rm",
            "find src -path 'src/*.pyc' | xargs rm",
            "find -L src -name '*.o' | xargs rm",
            "find src -follow -name '*.o' | xargs rm",
            "find -H src/deep/up -name '*.o' | xargs rm",
            "find src/deep/up/ -name '*.o' | xargs rm",
            "find src/deep/up/src -name '*.o' | xargs rm",
            "find src -name '*.pyc' -exec python3 -c 'open(1,\"w\")' {} \\;",
        )
        self.assert_each_command_is_plain(
            "find src -name '*.o' | xargs rm",
            "find src/deep/up -name '*.o' | xargs rm",
            "find -H src -name '*.o' | xargs rm",
        )

    def test_git_ls_files_counts_only_a_tracked_link_it_lists(self):
        self.make_link_up()
        self.assert_each_command_is_plain("git ls-files src | xargs tee")
        self.git(self.project, "add", "src")

        self.assert_each_command_asks(
            "git ls-files src | xargs tee",
            "git ls-files src/deep | xargs tee",
            "for f in $(git ls-files src); do rm \"$f\"; done",
        )
        self.assert_each_command_is_plain(
            "git ls-files '*.py' | xargs sed -i s/a/b/", "git ls-files src/a.py | xargs tee"
        )
        (self.project / "src" / "other.py").symlink_to(self.project)
        self.assert_each_command_asks("git ls-files -o src | xargs tee")

    def test_dependency_folders_stay_plain_and_their_links_still_count(self):
        for name in (".venv/bin", "node_modules/tool"):
            folder = self.project / name
            folder.mkdir(parents=True)
            for index in range(300):
                (folder / f"file{index}").write_text("", encoding="utf-8")
        (self.project / ".venv" / "bin" / "python").symlink_to("/usr/bin/true")
        everyday = (
            "find . -name '*.pyc' | xargs rm", "git ls-files '*.py' | xargs sed -i s/a/b/"
        )

        with mock.patch.object(autonomy_controls, "MAX_WALKED_FILES", 200):
            self.assert_each_command_is_plain(*everyday)
            self.assert_each_command_asks(
                "find node_modules -name '*.pyc' | xargs rm",
                "find -L . -name '*.pyc' | xargs rm",
            )
        (self.project / "node_modules" / "tool" / "x.pyc").symlink_to(self.project)
        self.assert_each_command_asks(everyday[0])

    def test_a_walk_past_the_file_cap_asks(self):
        (self.project / "src").mkdir(exist_ok=True)
        for name in ("a", "b", "c"):
            (self.project / "src" / name).write_text("", encoding="utf-8")

        with mock.patch.object(autonomy_controls, "MAX_WALKED_FILES", 2):
            self.assert_each_command_asks(
                "find src -name '*.pyc' | xargs rm", "grep -Rl x src | xargs rm"
            )
        with mock.patch.object(autonomy_controls, "MAX_DEPENDENCY_FILES", 2):
            (self.project / "src").rename(self.project / "node_modules")
            self.assert_each_command_asks("find . -name '*.pyc' | xargs rm")


class LocalControlRoundSevenTest(LocalControlRoundTwoTestCase):
    def test_what_find_runs_writes_the_matches_as_it_would_under_xargs(self):
        self.assert_each_command_is_blocked(
            "find . -name config -exec gzip {} +",
            "find . -name config -exec perl -pi -e 1 {} \\;",
            "find . -name config -exec python3 -c \"open(__import__('sys').argv[1],'w')\" {} \\;",
            "find . -name config -exec touch {} +",
            "find . -name config -execdir truncate -s0 {} \\;",
            "find . -name config -ok chmod 600 {} \\;",
        )
        self.assert_each_command_is_plain(
            "find . -name config -exec grep x {} +",
            "find . -name config -exec sed -n 1p {} \\;",
            "find . -name config -exec gzip -c {} \\;",
            "find . -name config -exec python3 -c 'print(open(1).read())' {} \\;",
            "find . -name '*.pyc' -exec gzip {} +",
        )

    def test_the_arguments_of_code_that_could_write_are_checked_as_writes(self):
        settings = ".claude/settings.json"

        self.assert_each_command_is_blocked(
            f"python3 -c 'import sys;open(sys.argv[1],\"w\")' {settings}",
            f"node -e 'require(\"fs\").writeFileSync(process.argv[1],\"x\")' {settings}",
            f"perl -e 'open(F,\">\",$ARGV[0])' {settings}",
            f"ruby -e 'File.write(ARGV[0],\"x\")' {settings}",
            f"awk 'BEGIN{{print \"x\" > ARGV[1]}}' {settings}",
            f"awk '{{print > f}}' f={settings} notes",
            f"awk -v f={settings} 'BEGIN{{print \"x\" > f}}'",
            f"python3 - {settings} <<< 'import sys;open(sys.argv[1],\"w\")'",
            f"sh -c 'eval cp /tmp/e \\\"\\$$#\\\"' _ a {settings}",
            f"sh -c 'getopts x o; cp /tmp/e \"$OPTARG\"' _ -x {settings}",
            f"zsh -c 'cp /tmp/e $argv[1]' _ {settings}",
            f"fish -c 'cp /tmp/e $argv[1]' {settings}",
            f"echo {settings} | xargs python3 -c 'open(sys.argv[1],\"w\")'",
            "bash -c 'rm \"$@\"' _ .git/{config,x}",
        )
        self.assert_each_command_asks(
            "python3 -c 'open(sys.argv[1],\"w\")' \"$target\"",
            "sh -c 'cp /tmp/e \"$OPTARG\"' _ \"$(cat list)\"",
        )
        self.assert_each_command_is_plain(
            "python3 -c 'print(open(sys.argv[1]).read())' .git/config",
            f"sh -c 'cat \"$1\" 2>/dev/null' _ {settings}",
            f"awk '{{print $1}}' {settings}",
            "python3 -c 'open(sys.argv[1],\"w\")' notes out.txt",
            "fish -c 'cp /tmp/e $argv[1]' notes",
        )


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
            ("many changes of folder", "cd a;" * 190_000 + "git status", KNOWN),
            ("over the size limit", "echo " + "a" * 2_000_000, UNCLASSIFIED),
        ):
            with self.subTest(name=name):
                started = time.monotonic()

                result = self.classify_tool("Bash", {"command": command})

                self.assertLess(time.monotonic() - started, CLASSIFY_SECONDS_LIMIT)
                self.assertEqual(result, expected)

    def test_long_and_hostile_writes_are_classified_quickly(self):
        patch = "*** Begin Patch\n*** Add File: " + " " * 200_000 + "x\n"
        for name, tool, tool_input, expected in (
            (
                "redirects after folder changes",
                "Bash",
                {"command": "cd a;>b;" * 40_000},
                # The folder grows past what is followed, so the later writes ask.
                UNCLASSIFIED,
            ),
            (
                "unknown targets beside a control",
                "Bash",
                {"command": "cd \"$D\"; : .git;" + ">$b;" * 100_000},
                UNCLASSIFIED,
            ),
            ("spaces in a patch path", "apply_patch", {"patch": patch}, NO_CLASS),
            ("commas in braces", "Bash", {"command": "rm {" + "," * 4_000}, NO_CLASS),
            (
                "many brace words",
                "Bash",
                {"command": "rm " + "a{,,,,,,,,}b " * 50_000},
                UNCLASSIFIED,
            ),
            ("many globs", "Bash", {"command": "rm " + "a*/b?[c] " * 90_000}, UNCLASSIFIED),
            (
                "many find names",
                "Bash",
                {"command": "find . " + "-name x -o " * 50_000 + "-delete"},
                UNCLASSIFIED,
            ),
            (
                "blank lines in a patch",
                "apply_patch",
                {"patch": "*** Begin Patch\n" + "\n" * 300_000},
                NO_CLASS,
            ),
            ("many removed words", "Bash", {"command": "rm " + "x " * 200_000}, NO_CLASS),
            ("many copied words", "Bash", {"command": "cp " + "x " * 100_000 + "d/"}, NO_CLASS),
            ("starred pattern", "Bash", {"command": "rm " + "*a" * 2_000 + "*"}, NO_CLASS),
        ):
            with self.subTest(name=name):
                started = time.monotonic()

                result = self.classify_tool(tool, tool_input)

                self.assertLess(time.monotonic() - started, CLASSIFY_SECONDS_LIMIT)
                self.assertEqual(result, expected)


if __name__ == "__main__":
    unittest.main()
