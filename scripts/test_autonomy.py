"""Tests for autonomy.py: the ceiling, the local mode and the active mode.

Every test builds temporary Git repositories. The tests' own Git calls run with a temporary HOME
and no system config. autonomy.py strips Git's environment overrides itself, so its functions take
the seams `home_dir`, `caller_environment` and `system_config_file`; production code never passes
them.
"""

import os
from pathlib import Path
import subprocess
import sys
import tempfile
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

    def make_clone_of_origin(self, context_text, default_branch="main", name="clone"):
        """Returns a clone whose origin/<default_branch> holds `context_text`."""
        origin = self.root / f"{name}-origin.git"
        self.git(self.root, "init", "--quiet", "--bare", f"--initial-branch={default_branch}", str(origin))
        seed = self.make_repository(f"{name}-seed", context_text)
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


if __name__ == "__main__":
    unittest.main()
