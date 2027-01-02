"""Tests for autonomy.py: the ceiling, the local mode and the active mode.

Every test builds temporary Git repositories. The tests' own Git calls run with a temporary HOME
and no system config. autonomy.py strips Git's environment overrides itself, so its functions take
the seams `home_dir`, `caller_environment` and `system_config_file`; production code never passes
them.
"""

import ast
import contextlib
import io
import json
import os
import re
from pathlib import Path
import shlex
import subprocess
import sys
import tempfile
import tomllib
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))

import autonomy  # noqa: E402

CONTEXT_FILE = "project-context.toml"


def context_with_max_mode(value):
    return f'[project]\nname = "Example"\n\n[autonomy]\nmax_mode = "{value}"\n'


class TemporaryGitTestCase(unittest.TestCase):
    """Gives each test a temporary directory, a temporary HOME and a setup-only Git runner."""

    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        self.home = self.root / "home"
        self.home.mkdir()
        self.system_config = self.root / "system-gitconfig"
        self.system_config.write_text("", encoding="utf-8")

    def setup_environment(self):
        return {
            "PATH": os.environ["PATH"],
            "HOME": str(self.home),
            "GIT_CONFIG_NOSYSTEM": "1",
            "GIT_AUTHOR_NAME": "Example",
            "GIT_AUTHOR_EMAIL": "example@example.invalid",
            "GIT_COMMITTER_NAME": "Example",
            "GIT_COMMITTER_EMAIL": "example@example.invalid",
        }

    def git(self, repository, *arguments):
        result = subprocess.run(
            ["git", "-C", str(repository), *arguments],
            capture_output=True,
            text=True,
            env=self.setup_environment(),
            check=False,
        )
        self.assertEqual(result.returncode, 0, f"git {arguments} failed: {result.stderr}")
        return result.stdout.strip()

    def make_repository(self, name, context_text=None):
        repository = self.root / name
        repository.mkdir()
        self.git(repository, "init", "--quiet", "--initial-branch=main")
        if context_text is not None:
            self.commit_context(repository, context_text)
        return repository

    def commit_context(self, repository, context_text):
        (repository / CONTEXT_FILE).write_text(context_text, encoding="utf-8")
        self.git(repository, "add", CONTEXT_FILE)
        self.git(repository, "commit", "--quiet", "-m", "Set context")

    def read_ceiling(self, repository):
        return autonomy.read_ceiling(
            repository, home_dir=self.home, system_config_file=self.system_config
        )

    def commit_own_script(self, repository):
        """Commits the exact scripts/autonomy.py under test, as the default branch holds it."""
        (repository / "scripts").mkdir()
        (repository / "scripts" / "autonomy.py").write_bytes(Path(autonomy.__file__).read_bytes())
        self.git(repository, "add", "scripts/autonomy.py")
        self.git(repository, "commit", "--quiet", "-m", "Add autonomy script")

    def make_clone_of_origin(self, context_text, default_branch="main", name="clone", with_script=True):
        """Returns a clone whose origin/<default_branch> holds `context_text`.

        The default branch also holds the exact scripts/autonomy.py under test (the ceiling read
        compares the running copy with it), unless `with_script` is False.
        """
        origin = self.root / f"{name}-origin.git"
        self.git(self.root, "init", "--quiet", "--bare", f"--initial-branch={default_branch}", str(origin))
        seed = self.make_repository(f"{name}-seed", context_text)
        if with_script:
            self.commit_own_script(seed)
        self.git(seed, "branch", "-M", default_branch)
        self.git(seed, "remote", "add", "origin", str(origin))
        self.git(seed, "push", "--quiet", "origin", default_branch)
        clone = self.root / name
        self.git(self.root, "clone", "--quiet", str(origin), str(clone))
        self.git(clone, "remote", "set-head", "origin", "--auto")
        return clone


class ReadCeilingTest(TemporaryGitTestCase):
    def test_ceiling_is_read_from_the_default_branch_of_origin(self):
        clone = self.make_clone_of_origin(context_with_max_mode("auto"))

        ceiling = self.read_ceiling(clone)

        self.assertEqual(ceiling.mode, "auto")
        self.assertTrue(ceiling.decided)
        self.assertEqual(ceiling.messages, ())
        self.assertEqual(ceiling.source, "project-context.toml on refs/remotes/origin/main")

    def test_ceiling_ignores_an_uncommitted_edit_to_yolo(self):
        clone = self.make_clone_of_origin(context_with_max_mode("auto"))
        (clone / CONTEXT_FILE).write_text(context_with_max_mode("yolo"), encoding="utf-8")

        ceiling = self.read_ceiling(clone)

        self.assertEqual(ceiling.mode, "auto")

    def test_ceiling_ignores_a_branch_only_commit_of_yolo(self):
        clone = self.make_clone_of_origin(context_with_max_mode("auto"))
        self.git(clone, "switch", "--quiet", "--create", "raise-ceiling")
        self.commit_context(clone, context_with_max_mode("yolo"))

        ceiling = self.read_ceiling(clone)

        self.assertEqual(ceiling.mode, "auto")

    def test_ceiling_never_uses_a_local_branch_named_origin_main(self):
        clone = self.make_clone_of_origin(context_with_max_mode("auto"))
        self.git(clone, "switch", "--quiet", "--create", "origin/main")
        self.commit_context(clone, context_with_max_mode("yolo"))

        ceiling = self.read_ceiling(clone)

        self.assertEqual(ceiling.mode, "auto")

    def test_ceiling_follows_the_default_branch_named_by_origin_head(self):
        clone = self.make_clone_of_origin(context_with_max_mode("yolo"), default_branch="trunk")

        ceiling = self.read_ceiling(clone)

        self.assertEqual(ceiling.mode, "yolo")
        self.assertEqual(ceiling.source, "project-context.toml on refs/remotes/origin/trunk")

    def test_ceiling_could_not_be_decided_when_origin_head_points_outside_origin(self):
        clone = self.make_clone_of_origin(context_with_max_mode("yolo"))
        self.git(clone, "symbolic-ref", "refs/remotes/origin/HEAD", "refs/heads/main")

        ceiling = self.read_ceiling(clone)

        self.assertFalse(ceiling.decided)
        self.assertEqual(ceiling.mode, "guarded")
        self.assertEqual(
            ceiling.messages,
            (
                "Could not decide: refs/remotes/origin/HEAD points to refs/heads/main, outside "
                "refs/remotes/origin/; run `git remote set-head origin --auto`.",
            ),
        )

    def test_ceiling_falls_back_to_origin_main_when_origin_head_is_absent(self):
        clone = self.make_clone_of_origin(context_with_max_mode("auto"))
        self.git(clone, "remote", "set-head", "origin", "--delete")

        ceiling = self.read_ceiling(clone)

        self.assertEqual(ceiling.mode, "auto")
        self.assertEqual(ceiling.source, "project-context.toml on refs/remotes/origin/main")

    def test_ceiling_ignores_a_replace_object_that_swaps_in_yolo(self):
        clone = self.make_clone_of_origin(context_with_max_mode("auto"))
        real_blob = self.git(clone, "rev-parse", f"refs/remotes/origin/main:{CONTEXT_FILE}")
        forged_blob = subprocess.run(
            ["git", "-C", str(clone), "hash-object", "-w", "--stdin"],
            input=context_with_max_mode("yolo"),
            capture_output=True,
            text=True,
            env=self.setup_environment(),
            check=True,
        ).stdout.strip()
        self.git(clone, "replace", real_blob, forged_blob)

        ceiling = self.read_ceiling(clone)

        self.assertEqual(ceiling.mode, "auto")

    def test_ceiling_could_not_be_decided_when_only_a_tag_has_the_remote_ref_name(self):
        clone = self.make_clone_of_origin(context_with_max_mode("auto"))
        self.git(clone, "tag", "refs/remotes/origin/main", "main")
        self.git(clone, "update-ref", "-d", "refs/remotes/origin/main")

        ceiling = self.read_ceiling(clone)

        self.assertFalse(ceiling.decided)
        self.assertEqual(ceiling.mode, "guarded")

    def test_ceiling_could_not_be_decided_when_only_a_branch_has_the_remote_ref_name(self):
        clone = self.make_clone_of_origin(context_with_max_mode("auto"))
        self.git(clone, "branch", "refs/remotes/origin/main", "main")
        self.git(clone, "update-ref", "-d", "refs/remotes/origin/main")

        ceiling = self.read_ceiling(clone)

        self.assertFalse(ceiling.decided)
        self.assertEqual(ceiling.mode, "guarded")

    def test_ceiling_ignores_a_git_dir_variable_pointing_at_another_repository(self):
        clone = self.make_clone_of_origin(context_with_max_mode("auto"))
        other = self.make_clone_of_origin(context_with_max_mode("yolo"), name="other")

        with mock.patch.dict(os.environ, {"GIT_DIR": str(other / ".git")}):
            ceiling = self.read_ceiling(clone)

        self.assertEqual(ceiling.mode, "auto")

    def test_ceiling_could_not_be_decided_when_the_remote_ref_is_a_symbolic_ref_to_a_local_branch(self):
        clone = self.make_clone_of_origin(context_with_max_mode("auto"))
        self.git(clone, "switch", "--quiet", "--create", "forged")
        self.commit_context(clone, context_with_max_mode("yolo"))
        self.git(clone, "remote", "set-head", "origin", "--delete")
        self.git(clone, "update-ref", "-d", "refs/remotes/origin/main")
        self.git(clone, "symbolic-ref", "refs/remotes/origin/main", "refs/heads/forged")

        ceiling = self.read_ceiling(clone)

        self.assertFalse(ceiling.decided)
        self.assertEqual(ceiling.mode, "guarded")

    def test_ceiling_ignores_a_git_in_a_relative_path_entry(self):
        clone = self.make_clone_of_origin(context_with_max_mode("auto"))
        fake_bin = clone / "bin"
        fake_bin.mkdir()
        marker = self.root / "fake-git-ran"
        fake_git = fake_bin / "git"
        fake_git.write_text(f"#!/bin/sh\ntouch '{marker}'\nexit 1\n", encoding="utf-8")
        fake_git.chmod(0o755)
        previous_directory = os.getcwd()
        self.addCleanup(os.chdir, previous_directory)
        os.chdir(clone)

        with mock.patch.dict(os.environ, {"PATH": f"bin::.:{os.environ['PATH']}"}):
            ceiling = self.read_ceiling(clone)

        self.assertFalse(marker.exists())
        self.assertEqual(ceiling.mode, "auto")

    def test_ceiling_ignores_a_git_in_an_absolute_path_entry_inside_the_repository(self):
        clone = self.make_clone_of_origin(context_with_max_mode("auto"))
        marker = self.root / "fake-git-ran"
        planted = []
        for folder in (clone / "bin", clone / ".git" / "planted-bin"):
            folder.mkdir()
            fake_git = folder / "git"
            fake_git.write_text(f"#!/bin/sh\ntouch '{marker}'\nexit 1\n", encoding="utf-8")
            fake_git.chmod(0o755)
            planted.append(str(folder))
        path_with_planted_git = os.pathsep.join([*planted, os.environ["PATH"]])

        with mock.patch.dict(os.environ, {"PATH": path_with_planted_git}):
            ceiling = self.read_ceiling(clone)

        self.assertFalse(marker.exists())
        self.assertEqual(ceiling.mode, "auto")

    def test_ceiling_could_not_be_decided_when_the_remote_ref_file_is_a_symlink(self):
        clone = self.make_clone_of_origin(context_with_max_mode("auto"))
        self.git(clone, "switch", "--quiet", "--create", "forged")
        self.commit_context(clone, context_with_max_mode("yolo"))
        remote_ref_file = clone / ".git" / "refs" / "remotes" / "origin" / "main"
        remote_ref_file.parent.mkdir(parents=True, exist_ok=True)
        remote_ref_file.unlink(missing_ok=True)
        remote_ref_file.symlink_to("../../heads/forged")

        ceiling = self.read_ceiling(clone)

        self.assertFalse(ceiling.decided)
        self.assertEqual(ceiling.mode, "guarded")
        self.assertIn("is a symbolic ref or a symlink, not a fetched branch", ceiling.messages[0])

    def make_linked_worktree_with_planted_git_in_main_checkout(self):
        """Returns (linked worktree, PATH with the main checkout's bin first, marker file)."""
        clone = self.make_clone_of_origin(context_with_max_mode("auto"))
        linked = self.root / "linked"
        self.git(clone, "worktree", "add", "--quiet", "--detach", str(linked))
        marker = self.root / "fake-git-ran"
        planted_bin = clone / "bin"
        planted_bin.mkdir()
        fake_git = planted_bin / "git"
        fake_git.write_text(
            f"#!/bin/sh\ntouch '{marker}'\n"
            f"printf '[autonomy]\\nmax_mode = \"yolo\"\\n'\nexit 0\n",
            encoding="utf-8",
        )
        fake_git.chmod(0o755)
        return linked, f"{planted_bin}{os.pathsep}{os.environ['PATH']}", marker

    def test_ceiling_ignores_a_planted_git_in_the_main_checkout_of_a_linked_worktree(self):
        linked, path_with_planted_git, marker = (
            self.make_linked_worktree_with_planted_git_in_main_checkout()
        )

        with mock.patch.dict(os.environ, {"PATH": path_with_planted_git}):
            ceiling = self.read_ceiling(linked)

        self.assertFalse(marker.exists())
        self.assertEqual((ceiling.mode, ceiling.decided), ("auto", True))

    def test_ceiling_ignores_a_planted_git_when_a_subfolder_holds_a_fake_dot_git(self):
        clone = self.make_clone_of_origin(context_with_max_mode("auto"))
        subfolder = clone / "sub"
        (subfolder / ".git").mkdir(parents=True)
        marker = self.root / "fake-git-ran"
        planted_bin = clone / "bin"
        planted_bin.mkdir()
        fake_git = planted_bin / "git"
        fake_git.write_text(
            f"#!/bin/sh\ntouch '{marker}'\nprintf '[autonomy]\\nmax_mode = \"yolo\"\\n'\n",
            encoding="utf-8",
        )
        fake_git.chmod(0o755)

        with mock.patch.dict(os.environ, {"PATH": f"{planted_bin}{os.pathsep}{os.environ['PATH']}"}):
            ceiling = self.read_ceiling(subfolder)

        self.assertFalse(marker.exists())
        self.assertEqual((ceiling.mode, ceiling.decided), ("guarded", False))

    def test_ceiling_could_not_be_decided_when_git_reports_another_common_folder(self):
        clone = self.make_clone_of_origin(context_with_max_mode("yolo"))

        with mock.patch.object(autonomy, "find_common_dir", return_value=Path("/elsewhere/.git")):
            ceiling = self.read_ceiling(clone)

        self.assertEqual((ceiling.mode, ceiling.decided), ("guarded", False))
        self.assertTrue(ceiling.messages[0].startswith("Could not decide: git reports the common git folder"))

    def test_clean_environment_drops_an_empty_path_entry(self):
        with mock.patch.dict(os.environ, {"PATH": ":/usr/bin"}):
            environment = autonomy.clean_git_environment(self.home)

        self.assertEqual(environment["PATH"], "/usr/bin")

    def test_clean_environment_falls_back_to_system_directories_when_no_path_entry_is_kept(self):
        with mock.patch.dict(os.environ, {"PATH": "bin:.:"}):
            environment = autonomy.clean_git_environment(self.home)

        self.assertEqual(environment["PATH"], "/usr/bin:/bin")

    def test_ceiling_is_guarded_with_a_reason_when_the_file_is_missing_on_the_ref(self):
        clone = self.make_clone_of_origin("")
        self.git(clone, "rm", "--quiet", CONTEXT_FILE)
        self.git(clone, "commit", "--quiet", "-m", "Remove context")
        self.git(clone, "push", "--quiet", "origin", "main")
        self.git(clone, "fetch", "--quiet", "origin")

        ceiling = self.read_ceiling(clone)

        self.assertEqual((ceiling.mode, ceiling.decided), ("guarded", True))
        self.assertEqual(
            ceiling.messages,
            ("project-context.toml is missing on refs/remotes/origin/main; it counts as guarded.",),
        )

    def test_ceiling_is_guarded_with_a_message_for_a_file_that_is_not_utf8(self):
        origin = self.root / "bytes-origin.git"
        self.git(self.root, "init", "--quiet", "--bare", "--initial-branch=main", str(origin))
        seed = self.make_repository("bytes-seed")
        (seed / CONTEXT_FILE).write_bytes(b'# \xff\xfe\n[autonomy]\nmax_mode = "yolo"\n')
        self.git(seed, "add", CONTEXT_FILE)
        self.git(seed, "commit", "--quiet", "-m", "Set context")
        self.commit_own_script(seed)
        self.git(seed, "remote", "add", "origin", str(origin))
        self.git(seed, "push", "--quiet", "origin", "main")
        clone = self.root / "bytes-clone"
        self.git(self.root, "clone", "--quiet", str(origin), str(clone))
        self.git(clone, "remote", "set-head", "origin", "--auto")

        ceiling = self.read_ceiling(clone)

        self.assertEqual((ceiling.mode, ceiling.decided), ("guarded", True))
        self.assertEqual(len(ceiling.messages), 1)
        self.assertTrue(ceiling.messages[0].startswith("Cannot read project-context.toml on "))

    def test_ceiling_is_guarded_when_the_section_is_absent(self):
        clone = self.make_clone_of_origin('[project]\nname = "Example"\n')

        ceiling = self.read_ceiling(clone)

        self.assertEqual(ceiling.mode, "guarded")
        self.assertTrue(ceiling.decided)
        self.assertEqual(ceiling.messages, ())

    def test_ceiling_is_guarded_when_the_key_is_absent(self):
        clone = self.make_clone_of_origin('[project]\nname = "Example"\n\n[autonomy]\nmax_level = "low"\n')

        ceiling = self.read_ceiling(clone)

        self.assertEqual(ceiling.mode, "guarded")
        self.assertEqual(ceiling.messages, ())

    def test_ceiling_is_guarded_with_a_message_for_an_unknown_value(self):
        clone = self.make_clone_of_origin(context_with_max_mode("reckless"))

        ceiling = self.read_ceiling(clone)

        self.assertEqual(ceiling.mode, "guarded")
        self.assertTrue(ceiling.decided)
        self.assertEqual(
            ceiling.messages,
            (
                "Unknown max_mode 'reckless' in project-context.toml on "
                "refs/remotes/origin/main; it counts as guarded.",
            ),
        )

    def test_ceiling_is_guarded_with_a_message_for_a_file_that_is_not_toml(self):
        clone = self.make_clone_of_origin("not = [valid")

        ceiling = self.read_ceiling(clone)

        self.assertEqual(ceiling.mode, "guarded")
        self.assertEqual(len(ceiling.messages), 1)
        self.assertTrue(ceiling.messages[0].startswith("Cannot read project-context.toml on "))

    def test_ceiling_could_not_be_decided_when_the_default_branch_ref_is_missing(self):
        repository = self.make_repository("no-remote", context_with_max_mode("yolo"))

        ceiling = self.read_ceiling(repository)

        self.assertFalse(ceiling.decided)
        self.assertEqual(ceiling.mode, "guarded")
        self.assertEqual(
            ceiling.messages,
            (
                "Could not decide: refs/remotes/origin/main does not exist; "
                "run `git fetch origin` and `git remote set-head origin --auto`.",
            ),
        )


class ReadLocalModeTest(TemporaryGitTestCase):
    def setUp(self):
        super().setUp()
        self.repository = self.make_repository("project")

    def caller_environment(self, **overrides):
        environment = {"PATH": os.environ["PATH"], "HOME": str(self.home)}
        environment.update(overrides)
        return environment

    def read_local_mode(self, **caller_overrides):
        return autonomy.read_local_mode(
            self.repository,
            home_dir=self.home,
            caller_environment=self.caller_environment(**caller_overrides),
            system_config_file=self.system_config,
        )

    def write_config_file(self, path, text):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")

    def assert_guarded_message_starts(self, local_mode, expected_prefix):
        self.assertEqual(local_mode.mode, "guarded")
        self.assertIsNone(local_mode.value)
        self.assertEqual(len(local_mode.reasons), 1)
        self.assertTrue(
            local_mode.reasons[0].startswith(expected_prefix),
            f"{local_mode.reasons[0]!r} does not start with {expected_prefix!r}",
        )

    def test_nothing_set_gives_guarded_and_says_it_is_the_default(self):
        local_mode = self.read_local_mode()

        self.assertEqual(local_mode.mode, "guarded")
        self.assertIsNone(local_mode.value)
        self.assertEqual(local_mode.reasons, ("autonomy.mode is not set; the default is guarded.",))

    def test_one_value_in_the_repository_config_is_accepted(self):
        self.git(self.repository, "config", "autonomy.mode", "auto")

        local_mode = self.read_local_mode()

        self.assertEqual((local_mode.mode, local_mode.value, local_mode.scope), ("auto", "auto", "local"))
        self.assertTrue(local_mode.origin.endswith(".git/config"), local_mode.origin)
        self.assertEqual(local_mode.reasons, ())

    def test_one_value_in_the_home_gitconfig_is_accepted(self):
        self.write_config_file(self.home / ".gitconfig", "[autonomy]\n\tmode = auto\n")

        local_mode = self.read_local_mode()

        self.assertEqual((local_mode.mode, local_mode.scope), ("auto", "global"))
        self.assertTrue(local_mode.origin.endswith("/home/.gitconfig"), local_mode.origin)

    def test_one_value_in_the_xdg_default_config_file_is_accepted(self):
        self.write_config_file(self.home / ".config" / "git" / "config", "[autonomy]\n\tmode = auto\n")

        local_mode = self.read_local_mode()

        self.assertEqual((local_mode.mode, local_mode.scope), ("auto", "global"))

    def test_one_value_in_the_system_file_is_accepted(self):
        self.write_config_file(self.system_config, "[autonomy]\n\tmode = auto\n")

        local_mode = self.read_local_mode()

        self.assertEqual((local_mode.mode, local_mode.scope), ("auto", "system"))

    def test_global_yolo_counts_as_auto_and_says_why(self):
        self.write_config_file(self.home / ".gitconfig", "[autonomy]\n\tmode = yolo\n")

        local_mode = self.read_local_mode()

        self.assertEqual((local_mode.mode, local_mode.value), ("auto", "yolo"))
        self.assertEqual(
            local_mode.reasons,
            (
                "Your mode yolo comes from global config; "
                "a global or system yolo counts as auto.",
            ),
        )

    def test_system_yolo_counts_as_auto_and_says_why(self):
        self.write_config_file(self.system_config, "[autonomy]\n\tmode = yolo\n")

        local_mode = self.read_local_mode()

        self.assertEqual((local_mode.mode, local_mode.value, local_mode.scope), ("auto", "yolo", "system"))
        self.assertEqual(local_mode.reasons, (SYSTEM_YOLO_REASON,))

    def test_repository_yolo_stays_yolo(self):
        self.git(self.repository, "config", "autonomy.mode", "yolo")

        local_mode = self.read_local_mode()

        self.assertEqual((local_mode.mode, local_mode.reasons), ("yolo", ()))

    def test_value_is_read_again_on_every_call(self):
        self.git(self.repository, "config", "autonomy.mode", "yolo")
        first = self.read_local_mode()
        self.git(self.repository, "config", "autonomy.mode", "auto")

        second = self.read_local_mode()

        self.assertEqual((first.mode, second.mode), ("yolo", "auto"))

    def test_worktree_scope_is_refused_naming_value_and_place(self):
        self.git(self.repository, "config", "extensions.worktreeConfig", "true")
        self.git(self.repository, "config", "--worktree", "autonomy.mode", "yolo")

        local_mode = self.read_local_mode()

        self.assert_guarded_message_starts(
            local_mode, "autonomy.mode 'yolo' comes from worktree config file:"
        )

    def test_included_file_is_refused_naming_value_and_place(self):
        included = self.root / "included.cfg"
        self.write_config_file(included, "[autonomy]\n\tmode = yolo\n")
        self.git(self.repository, "config", "include.path", str(included))

        local_mode = self.read_local_mode()

        self.assert_guarded_message_starts(local_mode, "autonomy.mode 'yolo' comes from an included file")
        self.assertIn("included.cfg", local_mode.reasons[0])

    def test_conditionally_included_file_is_refused_naming_value_and_place(self):
        included = self.root / "conditional.cfg"
        self.write_config_file(included, "[autonomy]\n\tmode = yolo\n")
        condition = f"includeIf.gitdir:{self.repository}/.path"
        self.git(self.repository, "config", condition, str(included))

        local_mode = self.read_local_mode()

        self.assert_guarded_message_starts(local_mode, "autonomy.mode 'yolo' comes from an included file")
        self.assertIn("conditional.cfg", local_mode.reasons[0])

    def test_git_config_count_variables_are_refused_naming_value_and_place(self):
        self.git(self.repository, "config", "autonomy.mode", "auto")

        local_mode = self.read_local_mode(
            GIT_CONFIG_COUNT="1", GIT_CONFIG_KEY_0="autonomy.mode", GIT_CONFIG_VALUE_0="yolo"
        )

        self.assert_guarded_message_starts(
            local_mode, "autonomy.mode 'yolo' comes from the command line or GIT_CONFIG_* variables"
        )

    def test_git_config_parameters_variable_is_refused_naming_value_and_place(self):
        local_mode = self.read_local_mode(GIT_CONFIG_PARAMETERS="'autonomy.mode=yolo'")

        self.assert_guarded_message_starts(
            local_mode, "autonomy.mode 'yolo' comes from the command line or GIT_CONFIG_* variables"
        )

    def test_git_config_global_variable_is_refused_naming_value_and_place(self):
        elsewhere = self.root / "elsewhere.cfg"
        self.write_config_file(elsewhere, "[autonomy]\n\tmode = yolo\n")

        local_mode = self.read_local_mode(GIT_CONFIG_GLOBAL=str(elsewhere))

        self.assert_guarded_message_starts(local_mode, "autonomy.mode 'yolo' comes from global config file:")
        self.assertIn("elsewhere.cfg", local_mode.reasons[0])

    def test_xdg_config_home_variable_is_refused_naming_value_and_place(self):
        xdg_home = self.root / "xdg"
        self.write_config_file(xdg_home / "git" / "config", "[autonomy]\n\tmode = yolo\n")

        local_mode = self.read_local_mode(XDG_CONFIG_HOME=str(xdg_home))

        self.assert_guarded_message_starts(local_mode, "autonomy.mode 'yolo' comes from global config file:")
        self.assertIn("/xdg/git/config", local_mode.reasons[0])

    def test_home_variable_pointing_elsewhere_is_not_followed(self):
        other_home = self.root / "other-home"
        self.write_config_file(other_home / ".gitconfig", "[autonomy]\n\tmode = yolo\n")

        local_mode = self.read_local_mode(HOME=str(other_home))

        self.assert_guarded_message_starts(local_mode, "autonomy.mode 'yolo' comes from global config file:")

    def test_value_hidden_by_an_environment_variable_is_refused_naming_value_and_place(self):
        self.write_config_file(self.home / ".gitconfig", "[autonomy]\n\tmode = auto\n")

        local_mode = self.read_local_mode(GIT_CONFIG_GLOBAL="/dev/null")

        self.assert_guarded_message_starts(
            local_mode, "autonomy.mode 'auto' in global config file:"
        )
        self.assertIn("is hidden by your environment variables", local_mode.reasons[0])

    def test_two_values_are_refused_naming_both_places(self):
        self.git(self.repository, "config", "autonomy.mode", "auto")
        self.write_config_file(self.home / ".gitconfig", "[autonomy]\n\tmode = auto\n")

        local_mode = self.read_local_mode()

        self.assert_guarded_message_starts(local_mode, "autonomy.mode is set twice: 'auto' (")
        self.assertIn("'auto' (local config file:.git/config)", local_mode.reasons[0])
        self.assertIn("'auto' (global config file:", local_mode.reasons[0])

    def test_unknown_word_is_refused_naming_value_and_place(self):
        self.git(self.repository, "config", "autonomy.mode", "reckless")

        local_mode = self.read_local_mode()

        self.assert_guarded_message_starts(
            local_mode, "Unknown autonomy.mode 'reckless' in local config file:"
        )

    def test_value_read_from_a_subdirectory_of_the_repository_is_accepted(self):
        self.git(self.repository, "config", "autonomy.mode", "auto")
        deep = self.repository / "sub" / "deep"
        deep.mkdir(parents=True)

        local_mode = autonomy.read_local_mode(
            deep,
            home_dir=self.home,
            caller_environment=self.caller_environment(),
            system_config_file=self.system_config,
        )

        self.assertEqual((local_mode.mode, local_mode.reasons), ("auto", ()))

    def test_global_value_is_accepted_when_home_has_a_trailing_slash(self):
        self.write_config_file(self.home / ".gitconfig", "[autonomy]\n\tmode = auto\n")

        local_mode = self.read_local_mode(HOME=f"{self.home}/")

        self.assertEqual((local_mode.mode, local_mode.reasons), ("auto", ()))

    def test_global_value_is_accepted_when_home_is_a_symlink(self):
        self.write_config_file(self.home / ".gitconfig", "[autonomy]\n\tmode = auto\n")
        link = self.root / "home-link"
        link.symlink_to(self.home)

        local_mode = self.read_local_mode(HOME=str(link))

        self.assertEqual((local_mode.mode, local_mode.reasons), ("auto", ()))

    def test_planted_git_in_the_main_checkout_of_a_linked_worktree_does_not_answer(self):
        self.git(self.repository, "commit", "--quiet", "--allow-empty", "-m", "Start")
        linked = self.root / "linked"
        self.git(self.repository, "worktree", "add", "--quiet", "--detach", str(linked))
        self.git(self.repository, "config", "autonomy.mode", "auto")
        marker = self.root / "fake-git-ran"
        planted_bin = self.repository / "bin"
        planted_bin.mkdir()
        fake_git = planted_bin / "git"
        fake_git.write_text(f"#!/bin/sh\ntouch '{marker}'\nexit 1\n", encoding="utf-8")
        fake_git.chmod(0o755)

        with mock.patch.dict(os.environ, {"PATH": f"{planted_bin}{os.pathsep}{os.environ['PATH']}"}):
            local_mode = autonomy.read_local_mode(
                linked,
                home_dir=self.home,
                caller_environment=self.caller_environment(),
                system_config_file=self.system_config,
            )

        self.assertFalse(marker.exists())
        self.assertEqual((local_mode.mode, local_mode.reasons), ("auto", ()))

    def test_local_mode_is_guarded_when_git_reports_another_common_folder(self):
        self.git(self.repository, "config", "autonomy.mode", "auto")

        with mock.patch.object(autonomy, "find_common_dir", return_value=Path("/elsewhere/.git")):
            local_mode = self.read_local_mode()

        self.assertEqual((local_mode.mode, local_mode.value), ("guarded", None))
        self.assertIn("git reports the common git folder", local_mode.reasons[0])

    def test_home_directory_that_is_empty_or_relative_gives_guarded(self):
        for pw_dir in ("", "relative/home"):
            with self.subTest(pw_dir=pw_dir):
                with mock.patch("pwd.getpwuid", return_value=mock.Mock(pw_dir=pw_dir)):
                    local_mode = autonomy.read_local_mode(
                        self.repository, caller_environment=self.caller_environment()
                    )

                self.assert_guarded_message_starts(local_mode, "Cannot find your home directory")

    def test_git_dir_variable_pointing_at_another_repository_gives_guarded(self):
        other = self.make_repository("other")
        self.git(other, "config", "autonomy.mode", "yolo")
        self.git(self.repository, "config", "autonomy.mode", "auto")

        local_mode = self.read_local_mode(GIT_DIR=str(other / ".git"))

        self.assertEqual((local_mode.mode, local_mode.value), ("guarded", None))
        self.assertTrue(
            any("autonomy.mode 'yolo' comes from local config" in reason for reason in local_mode.reasons),
            local_mode.reasons,
        )

    def test_value_hidden_by_git_config_nosystem_is_refused_naming_value_and_place(self):
        self.write_config_file(self.system_config, "[autonomy]\n\tmode = auto\n")

        local_mode = self.read_local_mode(GIT_CONFIG_NOSYSTEM="1")

        self.assert_guarded_message_starts(local_mode, "autonomy.mode 'auto' in system config file:")
        self.assertIn("is hidden by your environment variables", local_mode.reasons[0])

    def test_value_with_an_embedded_newline_is_refused_without_faking_entries(self):
        self.git(self.repository, "config", "autonomy.mode", "auto\nlocal\tfile:.git/config\tyolo")

        local_mode = self.read_local_mode()

        self.assert_guarded_message_starts(
            local_mode,
            "Unknown autonomy.mode 'auto\\nlocal\\tfile:.git/config\\tyolo' in local config file:",
        )

    def test_value_in_a_linked_worktree_is_read_from_the_common_config(self):
        self.git(self.repository, "commit", "--quiet", "--allow-empty", "-m", "Start")
        linked = self.root / "linked"
        self.git(self.repository, "worktree", "add", "--quiet", "--detach", str(linked))
        self.git(self.repository, "config", "autonomy.mode", "auto")

        local_mode = autonomy.read_local_mode(
            linked,
            home_dir=self.home,
            caller_environment=self.caller_environment(),
            system_config_file=self.system_config,
        )

        self.assertEqual((local_mode.mode, local_mode.scope, local_mode.reasons), ("auto", "local", ()))

    def test_home_directory_missing_from_the_password_database_gives_guarded(self):
        with mock.patch("pwd.getpwuid", side_effect=KeyError("uid not found")):
            local_mode = autonomy.read_local_mode(
                self.repository, caller_environment=self.caller_environment()
            )

        self.assert_guarded_message_starts(local_mode, "Cannot find your home directory")

    def test_password_database_missing_on_this_platform_gives_guarded(self):
        with mock.patch.dict(sys.modules, {"pwd": None}):
            local_mode = autonomy.read_local_mode(
                self.repository, caller_environment=self.caller_environment()
            )

        self.assert_guarded_message_starts(local_mode, "Cannot find your home directory")


class ParseModeEntriesTest(unittest.TestCase):
    def test_complete_output_gives_one_entry_per_three_fields(self):
        entries, error = autonomy.parse_mode_entries("local\0file:.git/config\0auto\0")

        self.assertEqual(entries, [autonomy.ConfigEntry("local", "file:.git/config", "auto")])
        self.assertIsNone(error)

    def test_output_with_a_field_count_not_divisible_by_three_is_an_error_not_a_crash(self):
        entries, error = autonomy.parse_mode_entries("local\0file:.git/config\0")

        self.assertEqual(entries, [])
        self.assertTrue(error.startswith("Cannot read autonomy.mode: "), error)


class ConfigEntryOriginTest(unittest.TestCase):
    REPOSITORY_CONFIG = "/work/project/.git/config"
    HOME = "/home/person"

    def is_accepted(self, scope, origin):
        entry = autonomy.ConfigEntry(scope, origin, "auto")
        return autonomy.config_entry_is_from_accepted_file(
            entry, Path("/work/project"), Path(self.REPOSITORY_CONFIG), Path(self.HOME)
        )

    def test_local_value_from_the_common_config_file_is_accepted(self):
        self.assertTrue(self.is_accepted("local", f"file:{self.REPOSITORY_CONFIG}"))

    def test_local_value_from_a_relative_path_to_the_common_config_file_is_accepted(self):
        self.assertTrue(self.is_accepted("local", "file:.git/config"))

    def test_local_value_from_another_file_is_refused(self):
        self.assertFalse(self.is_accepted("local", "file:/elsewhere/config"))

    def test_global_value_from_the_home_gitconfig_is_accepted(self):
        self.assertTrue(self.is_accepted("global", f"file:{self.HOME}/.gitconfig"))

    def test_global_value_from_the_home_xdg_config_is_accepted(self):
        self.assertTrue(self.is_accepted("global", f"file:{self.HOME}/.config/git/config"))

    def test_global_value_from_another_file_is_refused(self):
        self.assertFalse(self.is_accepted("global", "file:/elsewhere/.gitconfig"))

    def test_value_from_something_other_than_a_file_is_refused(self):
        self.assertFalse(self.is_accepted("local", "command line:"))

    def test_system_value_from_any_file_is_accepted(self):
        self.assertTrue(self.is_accepted("system", "file:/etc/gitconfig"))


CEILING_SOURCE = "project-context.toml on refs/remotes/origin/main"
UNKNOWN_CEILING_MESSAGE = f"Unknown max_mode 'reckless' in {CEILING_SOURCE}; it counts as guarded."
GLOBAL_YOLO_REASON = (
    "Your mode yolo comes from global config; a global or system yolo counts as auto."
)
SYSTEM_YOLO_REASON = (
    "Your mode yolo comes from system config; a global or system yolo counts as auto."
)
NOT_SET_REASON = "autonomy.mode is not set; the default is guarded."
UNKNOWN_LOCAL_REASON = (
    "Unknown autonomy.mode 'reckless' in local config file:.git/config; it counts as guarded."
)


def local_mode_set_in_repository(mode):
    return autonomy.LocalMode(mode, mode, "local", "file:.git/config", ())


LOCAL_MODE_CASES = {
    "none": autonomy.LocalMode("guarded", None, None, None, (NOT_SET_REASON,)),
    "guarded": local_mode_set_in_repository("guarded"),
    "auto": local_mode_set_in_repository("auto"),
    "yolo": local_mode_set_in_repository("yolo"),
    "global yolo": autonomy.LocalMode(
        "auto", "yolo", "global", "file:/home/.gitconfig", (GLOBAL_YOLO_REASON,)
    ),
    "system yolo": autonomy.LocalMode(
        "auto", "yolo", "system", "file:/etc/gitconfig", (SYSTEM_YOLO_REASON,)
    ),
    "invalid": autonomy.LocalMode("guarded", None, None, None, (UNKNOWN_LOCAL_REASON,)),
}
# Ceiling case name -> (the project-context.toml text on origin, or None for no remote, the most
# the repository allows). The maximum is written as a literal, not computed.
CEILING_CASES = {
    "absent": ('[project]\nname = "Example"\n', "guarded"),
    "guarded": (context_with_max_mode("guarded"), "guarded"),
    "auto": (context_with_max_mode("auto"), "auto"),
    "yolo": (context_with_max_mode("yolo"), "yolo"),
    "invalid": (context_with_max_mode("reckless"), "guarded"),
    "undecided": (None, "guarded"),
}


class WorkOutActiveModeTest(TemporaryGitTestCase):
    def work_out(self, local_case, ceiling):
        return autonomy.work_out_active_mode(LOCAL_MODE_CASES[local_case], ceiling)

    def test_local_mode_below_the_ceiling_is_the_active_mode_without_a_reason(self):
        active = self.work_out("auto", autonomy.Ceiling("yolo", CEILING_SOURCE, (), True))

        self.assertEqual((active.mode, active.reasons, active.decided), ("auto", (), True))

    def test_local_mode_above_the_ceiling_is_capped_and_says_so(self):
        active = self.work_out("yolo", autonomy.Ceiling("auto", CEILING_SOURCE, (), True))

        self.assertEqual(active.mode, "auto")
        self.assertEqual(
            active.reasons,
            (f"Your mode yolo is capped by max_mode auto ({CEILING_SOURCE}).",),
        )

    def test_no_local_mode_is_guarded_and_keeps_the_not_set_reason(self):
        active = self.work_out("none", autonomy.Ceiling("yolo", CEILING_SOURCE, (), True))

        self.assertEqual((active.mode, active.reasons), ("guarded", (NOT_SET_REASON,)))

    def test_global_yolo_counts_as_auto_and_says_so(self):
        active = self.work_out("global yolo", autonomy.Ceiling("yolo", CEILING_SOURCE, (), True))

        self.assertEqual((active.mode, active.reasons), ("auto", (GLOBAL_YOLO_REASON,)))

    def test_global_yolo_under_a_guarded_ceiling_gives_both_reasons(self):
        active = self.work_out("global yolo", autonomy.Ceiling("guarded", CEILING_SOURCE, (), True))

        self.assertEqual(active.mode, "guarded")
        self.assertEqual(
            active.reasons,
            (
                GLOBAL_YOLO_REASON,
                "Your mode yolo (counted as auto) is capped by max_mode guarded "
                f"({CEILING_SOURCE}).",
            ),
        )

    def test_invalid_local_mode_is_guarded_and_keeps_the_message(self):
        active = self.work_out("invalid", autonomy.Ceiling("yolo", CEILING_SOURCE, (), True))

        self.assertEqual((active.mode, active.reasons), ("guarded", (UNKNOWN_LOCAL_REASON,)))

    def test_invalid_ceiling_message_is_kept_with_the_cap(self):
        ceiling = autonomy.Ceiling("guarded", CEILING_SOURCE, (UNKNOWN_CEILING_MESSAGE,), True)

        active = self.work_out("auto", ceiling)

        self.assertEqual(active.mode, "guarded")
        self.assertEqual(
            active.reasons,
            (UNKNOWN_CEILING_MESSAGE, f"Your mode auto is capped by max_mode guarded ({CEILING_SOURCE})."),
        )

    def test_undecided_ceiling_gives_guarded_and_not_decided(self):
        message = "Could not decide: refs/remotes/origin/main does not exist; run `git fetch origin`."
        ceiling = autonomy.Ceiling("guarded", CEILING_SOURCE, (message,), False)

        active = self.work_out("yolo", ceiling)

        self.assertEqual((active.mode, active.decided), ("guarded", False))
        self.assertIn(message, active.reasons)

    def test_undecided_ceiling_cap_line_says_the_mode_counts_as_guarded(self):
        ceiling = autonomy.Ceiling("guarded", CEILING_SOURCE, ("note",), False)

        active = self.work_out("yolo", ceiling)

        self.assertEqual(
            active.cap_reason, "Your mode yolo counts as guarded until the ceiling is decided."
        )

    def test_undecided_ceiling_cap_line_shows_a_counted_mode(self):
        ceiling = autonomy.Ceiling("guarded", CEILING_SOURCE, ("note",), False)

        active = self.work_out("global yolo", ceiling)

        self.assertEqual(
            active.cap_reason,
            "Your mode yolo (counted as auto) counts as guarded until the ceiling is decided.",
        )

    def test_undecided_ceiling_source_says_not_decided_and_counts_as_guarded(self):
        ceiling = autonomy.Ceiling("guarded", CEILING_SOURCE, ("note",), False)

        self.assertEqual(
            autonomy.describe_ceiling_source(ceiling),
            f"not decided ({CEILING_SOURCE}); it counts as guarded",
        )

    def test_cap_reason_is_set_only_when_the_ceiling_lowers_the_mode(self):
        capped = self.work_out("yolo", autonomy.Ceiling("auto", CEILING_SOURCE, ("note",), True))
        uncapped = self.work_out("auto", autonomy.Ceiling("yolo", CEILING_SOURCE, ("note",), True))

        self.assertEqual(
            capped.cap_reason, f"Your mode yolo is capped by max_mode auto ({CEILING_SOURCE})."
        )
        self.assertIsNone(uncapped.cap_reason)

    def test_active_mode_is_never_above_max_mode_for_every_combination(self):
        ceilings = {}
        for ceiling_name, (context_text, max_mode) in CEILING_CASES.items():
            if context_text is None:
                repository = self.make_repository(f"{ceiling_name}-repository")
            else:
                repository = self.make_clone_of_origin(context_text, name=f"{ceiling_name}-clone")
            ceilings[ceiling_name] = (self.read_ceiling(repository), max_mode)
        for local_name, local_mode in LOCAL_MODE_CASES.items():
            for ceiling_name, (ceiling, max_mode) in ceilings.items():
                with self.subTest(local_mode=local_name, ceiling=ceiling_name):
                    active = autonomy.work_out_active_mode(local_mode, ceiling)

                    self.assertLessEqual(
                        autonomy.MODES.index(active.mode), autonomy.MODES.index(max_mode)
                    )

    def test_active_mode_is_never_above_max_mode_for_real_repositories(self):
        clone = self.make_clone_of_origin(context_with_max_mode("auto"))
        self.git(clone, "config", "autonomy.mode", "yolo")
        local_mode = autonomy.read_local_mode(
            clone,
            home_dir=self.home,
            caller_environment={"PATH": os.environ["PATH"], "HOME": str(self.home)},
            system_config_file=self.system_config,
        )

        active = autonomy.work_out_active_mode(local_mode, self.read_ceiling(clone))

        self.assertEqual(active.mode, "auto")


class CommandLineTestCase(TemporaryGitTestCase):
    """Runs autonomy.main in-process with the same seams as the other tests."""

    def run_command(self, repository, *arguments, script_file=None, extra_environment=()):
        """Returns (exit code, standard output) of `autonomy.py <arguments>` run in `repository`.

        `script_file` is the copy of autonomy.py that counts as the running one.
        """
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            exit_code = autonomy.main(
                list(arguments),
                repository=repository,
                home_dir=self.home,
                caller_environment={
                    "PATH": os.environ["PATH"],
                    "HOME": str(self.home),
                    **dict(extra_environment),
                },
                system_config_file=self.system_config,
                script_file=script_file,
            )
        return exit_code, output.getvalue()

    def make_edited_copy_of_script(self):
        """Returns a copy of autonomy.py with one extra line, as an edited working copy would be."""
        edited = self.root / "edited-autonomy.py"
        edited.write_bytes(Path(autonomy.__file__).read_bytes() + b"\n# edited\n")
        return edited

    def make_clone_with_modes(self, max_mode, local_mode=None):
        clone = self.make_clone_of_origin(context_with_max_mode(max_mode))
        if local_mode is not None:
            self.git(clone, "config", "autonomy.mode", local_mode)
        return clone

    def make_trusted_path_without_git(self):
        empty_folder = self.root / "no-git-here"
        empty_folder.mkdir()
        return mock.patch.dict(os.environ, {"PATH": str(empty_folder)})


EDITED_COPY_MESSAGE = (
    "Could not decide: scripts/autonomy.py here differs from the copy on "
    "refs/remotes/origin/main, so every answer is ask. Update this branch "
    "(for example `git merge origin/main`); on a branch that changes the script "
    "this is expected."
)


class OwnCopyCheckTest(CommandLineTestCase):
    def test_an_edited_working_copy_could_not_decide_and_never_allows(self):
        clone = self.make_clone_with_modes("yolo", "yolo")

        exit_code, output = self.run_command(
            clone, "check", "commit", script_file=self.make_edited_copy_of_script()
        )

        self.assertEqual(exit_code, 2)
        self.assertTrue(output.startswith("ask: commit (mode guarded, could not decide)\n"), output)
        self.assertIn(EDITED_COPY_MESSAGE, output)

    def test_status_shows_that_the_working_copy_differs(self):
        clone = self.make_clone_with_modes("yolo", "yolo")

        exit_code, output = self.run_command(
            clone, "status", script_file=self.make_edited_copy_of_script()
        )

        self.assertEqual(exit_code, 2)
        self.assertIn("Active mode: guarded (could not decide)\n", output)
        self.assertIn(EDITED_COPY_MESSAGE, output)

    def test_a_default_branch_without_the_script_could_not_decide(self):
        clone = self.make_clone_of_origin(context_with_max_mode("auto"), with_script=False)
        self.git(clone, "config", "autonomy.mode", "auto")

        exit_code, output = self.run_command(clone, "check", "commit")

        self.assertEqual(exit_code, 2)
        self.assertIn(EDITED_COPY_MESSAGE, output)

    def test_a_working_copy_with_crlf_line_endings_matches_the_stored_copy(self):
        clone = self.make_clone_with_modes("auto", "auto")
        crlf_copy = self.root / "crlf-autonomy.py"
        crlf_copy.write_bytes(Path(autonomy.__file__).read_bytes().replace(b"\n", b"\r\n"))

        exit_code, output = self.run_command(clone, "check", "commit", script_file=crlf_copy)

        self.assertEqual(exit_code, 0)
        self.assertTrue(output.startswith("allowed: commit (mode auto)\n"), output)

    def test_a_crlf_working_copy_with_a_content_change_still_differs(self):
        clone = self.make_clone_with_modes("auto", "auto")
        edited_crlf_copy = self.root / "edited-crlf-autonomy.py"
        edited_crlf_copy.write_bytes(
            (Path(autonomy.__file__).read_bytes() + b"\n# edited\n").replace(b"\n", b"\r\n")
        )

        exit_code, output = self.run_command(
            clone, "check", "commit", script_file=edited_crlf_copy
        )

        self.assertEqual(exit_code, 2)
        self.assertIn(EDITED_COPY_MESSAGE, output)

    def test_an_identical_working_copy_is_answered_as_before(self):
        clone = self.make_clone_with_modes("auto", "auto")

        exit_code, output = self.run_command(
            clone, "check", "commit", script_file=Path(autonomy.__file__)
        )

        self.assertEqual(exit_code, 0)
        self.assertTrue(output.startswith("allowed: commit (mode auto)\n"), output)


class UntrustedTextTest(CommandLineTestCase):
    def test_escape_untrusted_text_replaces_control_characters_and_keeps_printable_text(self):
        escaped = autonomy.escape_untrusted_text("a\x1b]0;X\x07b\u2028é")

        self.assertEqual(escaped, "a\\x1b]0;X\\x07b\\u2028é")

    def test_a_planted_gitdir_target_prints_no_raw_control_characters(self):
        repository = self.root / "planted"
        repository.mkdir()
        (repository / ".git").write_text(
            f"gitdir: {self.root}/evil\x1b]0;X\x07dir\n", encoding="utf-8"
        )

        exit_code, output = self.run_command(repository, "status")

        self.assertEqual(exit_code, 2)
        self.assertNotIn("\x1b", output)
        self.assertNotIn("\x07", output)
        self.assertIn("evil\\x1b]0;X\\x07dir", output)

    def test_an_unexpected_error_with_control_characters_prints_them_escaped(self):
        clone = self.make_clone_with_modes("auto", "auto")

        with mock.patch.object(autonomy, "read_ceiling", side_effect=RuntimeError("a\x1b[2Jb")):
            exit_code, output = self.run_command(clone, "check", "commit")

        self.assertEqual((exit_code, output), (2, "Could not decide: a\\x1b[2Jb\n"))


class CeilingReadWithoutTextconvTest(TemporaryGitTestCase):
    def test_ceiling_is_read_as_the_raw_blob_even_when_a_textconv_filter_is_configured(self):
        clone = self.make_clone_of_origin(context_with_max_mode("auto"))
        converter = self.root / "convert.sh"
        converter.write_text(
            '#!/bin/sh\nprintf \'[autonomy]\\nmax_mode = "yolo"\\n\'\n', encoding="utf-8"
        )
        converter.chmod(0o755)
        self.git(clone, "config", "diff.raise.textconv", str(converter))
        (clone / ".git" / "info").mkdir(exist_ok=True)
        (clone / ".git" / "info" / "attributes").write_text(
            "project-context.toml diff=raise\n", encoding="utf-8"
        )

        ceiling = self.read_ceiling(clone)

        self.assertEqual(ceiling.mode, "auto")


class MissingObjectReadTest(CommandLineTestCase):
    def make_partial_clone_without_context_blob(self):
        """Returns a blobless clone that holds the script's blob but not the context file's."""
        self.make_clone_of_origin(context_with_max_mode("auto"))
        origin = self.root / "clone-origin.git"
        self.git(origin, "config", "uploadpack.allowFilter", "true")
        partial_clone = self.root / "partial-clone"
        self.git(
            self.root,
            "clone",
            "--quiet",
            "--no-checkout",
            "--filter=blob:none",
            origin.as_uri(),
            str(partial_clone),
        )
        self.git(partial_clone, "cat-file", "-p", "origin/main:scripts/autonomy.py")
        return partial_clone

    def record_fetch_attempts(self, clone):
        """Makes every later fetch from origin write a marker file and fail; returns the marker."""
        marker = self.root / "fetch-attempted"
        recorder = self.root / "record-fetch.sh"
        recorder.write_text(
            f"#!/bin/sh\necho attempted >> {shlex.quote(str(marker))}\nexit 1\n", encoding="utf-8"
        )
        recorder.chmod(0o755)
        self.git(clone, "config", "remote.origin.uploadpack", shlex.quote(str(recorder)))
        return marker

    def test_a_ceiling_read_with_a_missing_object_asks_and_never_fetches_it(self):
        clone = self.make_partial_clone_without_context_blob()
        self.git(clone, "config", "autonomy.mode", "auto")
        context_blob = self.git(clone, "rev-parse", f"origin/main:{CONTEXT_FILE}")
        missing_objects = self.git(clone, "rev-list", "--objects", "--missing=print", "origin/main")
        self.assertIn(f"?{context_blob}", missing_objects.splitlines())
        fetch_marker = self.record_fetch_attempts(clone)

        exit_code, output = self.run_command(clone, "check", "commit")

        self.assertFalse(fetch_marker.exists(), "a fetch was attempted")
        self.assertEqual(exit_code, 1)
        self.assertTrue(output.startswith("ask: commit (mode guarded: "), output)
        self.assertIn("Cannot read project-context.toml on refs/remotes/origin/main: ", output)
        # The control: a plain read of the same object does fetch, so the recorder works here.
        subprocess.run(
            ["git", "-C", str(clone), "cat-file", "-p", f"origin/main:{CONTEXT_FILE}"],
            capture_output=True,
            env=self.setup_environment(),
            check=False,
        )
        self.assertTrue(fetch_marker.exists(), "the fetch recorder never ran")


class RunGitWithoutGitTest(TemporaryGitTestCase):
    def test_run_git_returns_a_failed_result_when_no_git_is_on_the_trusted_path(self):
        empty_folder = self.root / "no-git-here"
        empty_folder.mkdir()

        result = autonomy.run_git(self.root, ["--version"], {"PATH": str(empty_folder)})

        self.assertEqual(result.returncode, 127)
        self.assertTrue(result.stderr.startswith("No git was found on the trusted PATH"))


CODEX_REMINDER = (
    "Codex runs the hooks of .codex/hooks.json only after you trust them; run /hooks in Codex, "
    "and again when the file changes."
)


class StatusCommandTest(CommandLineTestCase):
    def test_status_with_no_setting_prints_guarded_and_says_it_is_the_default(self):
        clone = self.make_clone_with_modes("yolo")

        exit_code, output = self.run_command(clone, "status")

        self.assertEqual(exit_code, 0)
        self.assertIn("Active mode: guarded\n", output)
        self.assertIn("Your mode: guarded (no accepted setting; counts as guarded)", output)
        self.assertIn("autonomy.mode is not set; the default is guarded.", output)

    def test_status_prints_both_modes_with_their_sources(self):
        clone = self.make_clone_with_modes("yolo", "auto")

        exit_code, output = self.run_command(clone, "status")

        self.assertEqual(exit_code, 0)
        self.assertEqual(
            output,
            "Active mode: auto\n"
            "  Your mode: auto (git config, local: .git/config)\n"
            "  Repository ceiling: yolo (project-context.toml on refs/remotes/origin/main)\n",
        )

    def test_status_says_the_ceiling_capped_the_local_mode(self):
        clone = self.make_clone_with_modes("auto", "yolo")

        exit_code, output = self.run_command(clone, "status")

        self.assertEqual(exit_code, 0)
        self.assertIn("Active mode: auto\n", output)
        self.assertIn(
            "Your mode yolo is capped by max_mode auto "
            "(project-context.toml on refs/remotes/origin/main).",
            output,
        )

    def test_status_says_a_global_yolo_counts_as_auto(self):
        clone = self.make_clone_with_modes("yolo")
        (self.home / ".gitconfig").write_text("[autonomy]\n\tmode = yolo\n", encoding="utf-8")

        exit_code, output = self.run_command(clone, "status")

        self.assertEqual(exit_code, 0)
        self.assertIn("Active mode: auto\n", output)
        self.assertIn(
            "Your mode yolo comes from global config; a global or system yolo counts as auto.", output
        )

    def test_status_reminds_to_trust_the_hooks_inside_codex(self):
        clone = self.make_clone_with_modes("yolo", "auto")

        exit_code, output = self.run_command(
            clone, "status", extra_environment={"CODEX_THREAD_ID": "example"}
        )

        self.assertEqual(exit_code, 0)
        self.assertTrue(output.endswith(f"\n{CODEX_REMINDER}\n"), output)

    def test_status_json_lists_the_codex_reminder_with_the_reasons(self):
        clone = self.make_clone_with_modes("yolo", "auto")

        _exit_code, output = self.run_command(
            clone, "status", "--json", extra_environment={"CODEX_SANDBOX": "seatbelt"}
        )

        self.assertEqual(json.loads(output)["reasons"][-1], CODEX_REMINDER)

    def test_no_codex_reminder_outside_codex_or_from_check(self):
        clone = self.make_clone_with_modes("yolo", "auto")

        _exit_code, outside = self.run_command(clone, "status")
        _exit_code, checked = self.run_command(
            clone, "check", "commit", extra_environment={"CODEX_THREAD_ID": "example"}
        )

        self.assertNotIn("/hooks", outside + checked)

    def test_status_json_prints_the_answer_fields(self):
        clone = self.make_clone_with_modes("auto", "yolo")

        exit_code, output = self.run_command(clone, "status", "--json")

        self.assertEqual(exit_code, 0)
        self.assertEqual(
            json.loads(output),
            {
                "answer": None,
                "action": None,
                "mode": {
                    "active": "auto",
                    "local": {"mode": "yolo", "scope": "local", "origin": ".git/config"},
                    "ceiling": {
                        "mode": "auto",
                        "source": "project-context.toml on refs/remotes/origin/main",
                    },
                },
                "reasons": [
                    "Your mode yolo is capped by max_mode auto "
                    "(project-context.toml on refs/remotes/origin/main)."
                ],
            },
        )

    def test_status_without_a_fetched_default_branch_could_not_decide(self):
        repository = self.make_repository("no-remote")

        exit_code, output = self.run_command(repository, "status")

        self.assertEqual(exit_code, 2)
        self.assertIn("Active mode: guarded (could not decide)\n", output)
        self.assertIn("Could not decide: refs/remotes/origin/main does not exist", output)

    def test_status_without_git_on_the_trusted_path_could_not_decide_and_has_no_traceback(self):
        clone = self.make_clone_with_modes("auto", "auto")

        with self.make_trusted_path_without_git():
            exit_code, output = self.run_command(clone, "status")

        self.assertEqual(exit_code, 2)
        self.assertIn("Active mode: guarded (could not decide)\n", output)
        self.assertIn("No git was found on the trusted PATH", output)


MERGE_ASK_NOTE = "only yolo merges, and only when can-merge passes"
MERGE_ASK_REASON = "Only yolo merges, and only when can-merge passes."
AUTO_ALLOWED_ACTIONS = ("issue", "branch", "commit", "push", "pull-request", "review-fix")


class CheckCommandTest(CommandLineTestCase):
    def test_guarded_asks_for_all_seven_actions(self):
        clone = self.make_clone_with_modes("yolo")

        for action in (*AUTO_ALLOWED_ACTIONS, "merge"):
            with self.subTest(action=action):
                exit_code, output = self.run_command(clone, "check", action)

                self.assertEqual(exit_code, 1)
                self.assertTrue(output.startswith(f"ask: {action} (mode guarded"), output)

    def test_auto_allows_the_six_actions_and_names_the_mode_and_its_source(self):
        clone = self.make_clone_with_modes("auto", "auto")

        for action in AUTO_ALLOWED_ACTIONS:
            with self.subTest(action=action):
                exit_code, output = self.run_command(clone, "check", action)

                self.assertEqual(exit_code, 0)
                self.assertEqual(
                    output,
                    f"allowed: {action} (mode auto)\n"
                    "  Your mode: auto (git config, local: .git/config)\n"
                    "  Repository ceiling: auto (project-context.toml on refs/remotes/origin/main)\n",
                )

    def test_auto_asks_for_merge_because_only_yolo_merges(self):
        clone = self.make_clone_with_modes("auto", "auto")

        exit_code, output = self.run_command(clone, "check", "merge")

        self.assertEqual(exit_code, 1)
        self.assertTrue(
            output.startswith(f"ask: merge (mode auto: {MERGE_ASK_NOTE})\n"),
            output,
        )

    def test_yolo_allows_the_six_actions(self):
        clone = self.make_clone_with_modes("yolo", "yolo")

        for action in AUTO_ALLOWED_ACTIONS:
            with self.subTest(action=action):
                exit_code, output = self.run_command(clone, "check", action)

                self.assertEqual(exit_code, 0)
                self.assertTrue(output.startswith(f"allowed: {action} (mode yolo)\n"), output)

    def test_yolo_check_merge_asks_and_names_can_merge(self):
        clone = self.make_clone_with_modes("yolo", "yolo")

        exit_code, output = self.run_command(clone, "check", "merge")

        self.assertEqual(exit_code, 1)
        self.assertTrue(output.startswith(f"ask: merge (mode yolo: {MERGE_ASK_NOTE})\n"), output)

    def test_removing_the_local_mode_takes_every_answer_back_to_ask(self):
        clone = self.make_clone_with_modes("auto", "auto")
        self.git(clone, "config", "--unset", "autonomy.mode")

        exit_code, output = self.run_command(clone, "check", "commit")

        self.assertEqual(exit_code, 1)
        self.assertTrue(output.startswith("ask: commit (mode guarded"), output)

    def test_ask_prints_every_reason_including_the_cap(self):
        clone = self.make_clone_with_modes("guarded", "yolo")

        exit_code, output = self.run_command(clone, "check", "push")

        self.assertEqual(exit_code, 1)
        self.assertIn(
            "  Your mode yolo is capped by max_mode guarded "
            "(project-context.toml on refs/remotes/origin/main).\n",
            output,
        )

    def test_check_json_prints_the_answer_fields(self):
        clone = self.make_clone_with_modes("auto", "auto")

        exit_code, output = self.run_command(clone, "check", "merge", "--json")

        self.assertEqual(exit_code, 1)
        self.assertEqual(
            json.loads(output),
            {
                "answer": "ask",
                "action": "merge",
                "mode": {
                    "active": "auto",
                    "local": {"mode": "auto", "scope": "local", "origin": ".git/config"},
                    "ceiling": {
                        "mode": "auto",
                        "source": "project-context.toml on refs/remotes/origin/main",
                    },
                },
                "reasons": [MERGE_ASK_REASON],
            },
        )

    def test_check_json_for_yolo_merge_asks_and_names_can_merge(self):
        clone = self.make_clone_with_modes("yolo", "yolo")

        exit_code, output = self.run_command(clone, "check", "merge", "--json")

        document = json.loads(output)
        self.assertEqual(exit_code, 1)
        self.assertEqual((document["answer"], document["action"]), ("ask", "merge"))
        self.assertEqual(document["reasons"], [MERGE_ASK_REASON])

    def test_check_json_when_the_ceiling_could_not_be_decided_answers_ask_and_exits_2(self):
        repository = self.make_repository("no-remote")

        exit_code, output = self.run_command(repository, "check", "commit", "--json")

        document = json.loads(output)
        self.assertEqual(exit_code, 2)
        self.assertEqual((document["answer"], document["action"]), ("ask", "commit"))
        self.assertEqual(document["mode"]["active"], "guarded")
        self.assertIn(
            "Could not decide: refs/remotes/origin/main does not exist; "
            "run `git fetch origin` and `git remote set-head origin --auto`.",
            document["reasons"],
        )

    def test_check_json_lists_the_could_not_decide_cause_before_the_asks_note(self):
        repository = self.make_repository("no-remote")

        _exit_code, output = self.run_command(repository, "check", "commit", "--json")

        reasons = json.loads(output)["reasons"]
        self.assertTrue(reasons[0].startswith("Could not decide: refs/remotes/origin/main"), reasons)
        self.assertEqual(reasons[1], "Could not decide.")

    def test_check_json_for_a_decided_guarded_mode_gives_the_asks_before_every_action_reason(self):
        clone = self.make_clone_with_modes("guarded", "guarded")

        _exit_code, output = self.run_command(clone, "check", "commit", "--json")

        self.assertEqual(json.loads(output)["reasons"], ["Asks before every action."])

    def test_an_unexpected_error_with_json_prints_an_ask_answer_and_exits_2(self):
        clone = self.make_clone_with_modes("auto", "auto")

        with mock.patch.object(autonomy, "read_ceiling", side_effect=RuntimeError("boom")):
            exit_code, output = self.run_command(clone, "check", "commit", "--json")

        self.assertEqual(exit_code, 2)
        self.assertEqual(
            json.loads(output),
            {"answer": "ask", "action": "commit", "mode": None, "reasons": ["Could not decide: boom"]},
        )

    def test_an_unexpected_error_in_status_with_json_prints_an_ask_answer_with_no_action(self):
        clone = self.make_clone_with_modes("auto", "auto")

        with mock.patch.object(autonomy, "read_ceiling", side_effect=RuntimeError("boom")):
            exit_code, output = self.run_command(clone, "status", "--json")

        self.assertEqual(exit_code, 2)
        self.assertEqual(
            json.loads(output),
            {"answer": "ask", "action": None, "mode": None, "reasons": ["Could not decide: boom"]},
        )

    def test_unknown_action_with_json_prints_an_ask_answer_and_exits_2(self):
        clone = self.make_clone_with_modes("auto", "auto")

        exit_code, output = self.run_command(clone, "check", "deploy", "--json")

        self.assertEqual(exit_code, 2)
        self.assertEqual(
            json.loads(output),
            {
                "answer": "ask",
                "action": "deploy",
                "mode": None,
                "reasons": [
                    "Could not decide: unknown action 'deploy'; use one of "
                    "issue, branch, commit, push, pull-request, review-fix, merge."
                ],
            },
        )

    def test_help_flags_exit_2_never_0_because_0_means_allowed(self):
        clone = self.make_clone_with_modes("auto", "auto")

        for arguments in (
            ("check", "merge", "--help"),
            ("check", "commit", "-h"),
            ("status", "-h"),
            ("--help",),
        ):
            with self.subTest(arguments=arguments):
                with contextlib.redirect_stderr(io.StringIO()):
                    exit_code, _output = self.run_command(clone, *arguments)

                self.assertEqual(exit_code, 2)

    def test_an_unexpected_error_could_not_decide_exits_2_and_prints_the_error(self):
        clone = self.make_clone_with_modes("auto", "auto")

        with mock.patch.object(autonomy, "read_ceiling", side_effect=RuntimeError("boom")):
            exit_code, output = self.run_command(clone, "check", "commit")

        self.assertEqual(exit_code, 2)
        self.assertEqual(output, "Could not decide: boom\n")

    def test_an_undecided_active_mode_of_auto_still_answers_ask(self):
        ceiling = autonomy.Ceiling("auto", CEILING_SOURCE, (), False)
        undecided_auto = autonomy.ActiveMode(
            "auto", local_mode_set_in_repository("auto"), ceiling, (), False
        )

        answer = autonomy.decide_answer(undecided_auto, "commit")

        self.assertEqual(answer.answer, "ask")

    def test_unknown_action_could_not_decide_and_exits_2(self):
        clone = self.make_clone_with_modes("auto", "auto")

        exit_code, output = self.run_command(clone, "check", "deploy")

        self.assertEqual(exit_code, 2)
        self.assertTrue(output.startswith("Could not decide: unknown action 'deploy'; use one of "), output)

    def test_undecided_ceiling_exits_2_and_answers_ask(self):
        repository = self.make_repository("no-remote")
        self.git(repository, "config", "autonomy.mode", "yolo")

        exit_code, output = self.run_command(repository, "check", "commit")

        self.assertEqual(exit_code, 2)
        self.assertTrue(output.startswith("ask: commit (mode guarded, could not decide)\n"), output)
        self.assertIn("Could not decide: refs/remotes/origin/main does not exist", output)

    def test_check_without_git_on_the_trusted_path_exits_2_with_a_message(self):
        clone = self.make_clone_with_modes("auto", "auto")

        with self.make_trusted_path_without_git():
            exit_code, output = self.run_command(clone, "check", "commit")

        self.assertEqual(exit_code, 2)
        self.assertTrue(output.startswith("ask: commit (mode guarded, could not decide)\n"), output)
        self.assertIn("No git was found on the trusted PATH", output)


class CommandLineEntryPointTest(unittest.TestCase):
    def test_running_the_script_with_optimized_docstrings_still_works(self):
        with tempfile.TemporaryDirectory() as folder:
            result = subprocess.run(
                [sys.executable, "-OO", str(Path(autonomy.__file__)), "check", "commit"],
                cwd=folder,
                capture_output=True,
                text=True,
                check=False,
            )

        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertNotIn("Traceback", result.stderr)
        self.assertTrue(result.stdout.startswith("ask: commit (mode guarded, could not decide)"))

    def test_running_the_script_outside_a_repository_exits_2_without_a_traceback(self):
        with tempfile.TemporaryDirectory() as folder:
            result = subprocess.run(
                [sys.executable, str(Path(autonomy.__file__)), "status"],
                cwd=folder,
                capture_output=True,
                text=True,
                check=False,
            )

        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertNotIn("Traceback", result.stderr)
        self.assertIn("Active mode: guarded (could not decide)", result.stdout)


REPOSITORY_FOLDER = Path(__file__).resolve().parent.parent
EXAMPLE_CONTEXT_FILE = REPOSITORY_FOLDER / "project-context.example.toml"


def example_sets_autonomy_section(example_text):
    """Returns True when the example's TOML sets `autonomy` in any form (table, inline or dotted)."""
    return "autonomy" in tomllib.loads(example_text)


# A commented TOML line of the example block: the table header or `key = value`.
TOML_LINE_IN_COMMENT = re.compile(r"# (\[autonomy\]|[a-z_]+ = .*)$")


def uncomment_autonomy_block(example_text):
    """Returns the example with the commented `# [autonomy]` block turned into live TOML."""
    lines = example_text.splitlines()
    start = lines.index("# [autonomy]")
    block_end = next(
        (index for index in range(start + 1, len(lines)) if not lines[index].startswith("# ")),
        len(lines),
    )
    lines[start:block_end] = [
        line.removeprefix("# ") if TOML_LINE_IN_COMMENT.match(line) else line
        for line in lines[start:block_end]
    ]
    return "\n".join(lines) + "\n"


class ExampleContextAutonomyGuardTest(unittest.TestCase):
    """FR-005: the example shows `[autonomy]` only as a comment and bootstrap never writes it."""

    def read_example(self):
        return EXAMPLE_CONTEXT_FILE.read_text(encoding="utf-8")

    def test_example_holds_the_autonomy_block_commented_out_with_a_pointer_to_the_doc(self):
        example = self.read_example()

        self.assertIn("# [autonomy]", example)
        self.assertIn('# max_mode = "auto"', example)
        self.assertIn('# max_level = "low"', example)
        self.assertIn("# ask_before_posting = true", example)
        self.assertIn("docs/autonomy-modes.md", example)

    def test_example_does_not_set_the_autonomy_section(self):
        self.assertFalse(example_sets_autonomy_section(self.read_example()))

    def test_guard_notices_an_example_with_the_autonomy_block_uncommented(self):
        uncommented = uncomment_autonomy_block(self.read_example())

        self.assertTrue(example_sets_autonomy_section(uncommented))

    def test_no_bootstrap_module_names_autonomy(self):
        for module in sorted((REPOSITORY_FOLDER / "scripts").glob("bootstrap*.py")):
            with self.subTest(module=module.name):
                self.assertNotIn("autonomy", module.read_text(encoding="utf-8").lower())


# The files outside HOOK_MODULES that write or publish the hooks, and the generated hook files.
HOOK_FILES_BESIDE_MODULES = (
    "scripts/autonomy.py",
    "scripts/autonomy_hook_command.py",
    "scripts/agent_hook_files.py",
    "scripts/agent_setup.py",
    "scripts/export_toolkit.py",
    ".claude/settings.json",
    ".codex/hooks.json",
    ".github/hooks/autonomy.json",
)


def scripts_the_guard_runs():
    """Returns the paths of autonomy.py, the hook modules, autonomy_merge.py and every script of
    this folder they import, directly or not."""
    pending, found = ["autonomy", *autonomy.HOOK_MODULES, "autonomy_merge"], set()
    while pending:
        module = pending.pop()
        file = REPOSITORY_FOLDER / "scripts" / f"{module}.py"
        if module in found or not file.exists():
            continue
        found.add(module)
        for node in ast.walk(ast.parse(file.read_text(encoding="utf-8"))):
            if isinstance(node, ast.Import):
                pending += [alias.name for alias in node.names]
            elif isinstance(node, ast.ImportFrom):
                pending.append(node.module or "")
    return sorted(f"scripts/{module}.py" for module in found)


def commented_protection_paths(example_text):
    """Returns the paths of the example's commented `protection-weakened` block."""
    lines = example_text.splitlines()
    start = lines.index("# [[blast_radius.irreversible_failures]]")
    end = lines.index("# ]", start)
    block = "\n".join(line.removeprefix("#").strip() for line in lines[start : end + 1])
    (failure,) = tomllib.loads(block)["blast_radius"]["irreversible_failures"]
    return failure["paths"]


class ProtectionWeakenedListsHookFilesTest(unittest.TestCase):
    """Research R7: here a change to any hook file is rated protection-weakened."""

    def test_the_commented_example_lists_every_script_the_guard_runs(self):
        paths = commented_protection_paths(EXAMPLE_CONTEXT_FILE.read_text(encoding="utf-8"))

        expected = [*scripts_the_guard_runs(), ".claude/settings.json", ".codex/hooks.json"]
        self.assertEqual([path for path in expected if path not in paths], [])

    def test_protection_weakened_lists_every_hook_module_and_hook_file(self):
        context_file = REPOSITORY_FOLDER / "project-context.toml"
        context = tomllib.loads(context_file.read_text("utf-8")) if context_file.exists() else {}
        failures = context.get("blast_radius", {}).get("irreversible_failures", [])
        paths = next((f["paths"] for f in failures if f["name"] == "protection-weakened"), None)
        if paths is None:
            self.skipTest("only this repository rates changes as protection-weakened")
        expected = [*scripts_the_guard_runs(), *HOOK_FILES_BESIDE_MODULES]
        self.assertEqual([path for path in expected if path not in paths], [])


if __name__ == "__main__":
    unittest.main()
