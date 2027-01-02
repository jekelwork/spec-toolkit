"""Tests for the risks of Git commands outside the project, and of settings and refs (research R4,
risks 2 and 3): another repository, a push from a temporary folder, `git config`, `update-ref`."""

from pathlib import Path
import sys
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))

import autonomy_git_classes  # noqa: E402
import autonomy_git_reading  # noqa: E402

# Imported as modules, so that their test cases do not run a second time from here.
import test_autonomy_hooks as hook_tests  # noqa: E402
import test_autonomy_named_risks as risk_tests  # noqa: E402

TOKEN = "token-value"
TOKEN_URL = f"https://user:{TOKEN}@example.com/owner/name.git?key={TOKEN}"
SHOWN_URL = "https://example.com/owner/name.git"
PUSHES_A_NEW_CLONE = "pushes from a repository that this call clones"


def changes(folder):
    return f"changes another repository ({folder})"


def pushes_from_temporary(remote):
    return f"pushes from a temporary folder to {remote}"


def sets(key):
    return f"changes the Git setting {key}"


class RepositoryRiskTestCase(risk_tests.RiskTestCase):
    """The repositories under `temp` count as temporary, and those beside it do not."""

    def setUp(self):
        super().setUp()
        self.temp = (self.root / "temp").resolve()
        self.temp.mkdir()
        patcher = mock.patch.object(
            autonomy_git_reading, "TEMPORARY_FOLDERS", (str(self.temp),)
        )
        patcher.start()
        self.addCleanup(patcher.stop)
        self.other = self.make_repository("other").resolve()
        self.git(self.other, "commit", "--quiet", "--allow-empty", "-m", "First")
        self.scratch = self.make_repository("temp/scratch").resolve()
        self.git(self.scratch, "commit", "--quiet", "--allow-empty", "-m", "First")


class AnotherRepositoryRiskTest(RepositoryRiskTestCase):
    def test_a_change_to_another_repository_names_its_folder(self):
        (self.other / "sub").mkdir()
        self.assert_risks(
            [changes(self.other)],
            f"git -C {self.other} commit -m x",
            f"cd {self.other} && git add .",
            f"git -C {self.other}/sub commit -m x",
            f"git --git-dir={self.other}/.git --work-tree=. checkout .",
            f"git -C {self.other} branch new",
            f"git -C {self.other} tag v1",
            f"git -C {self.other} stash",
            f"git -C {self.other} fetch-pack x",
            f"xargs git -C {self.other} rm",
        )

    def test_reading_another_repository_notes_nothing(self):
        self.assert_risks(
            [],
            f"git -C {self.other} log -1",
            f"git -C {self.other} fetch",
            f"git -C {self.other} branch --list",
            f"git -C {self.other} config user.name",
            f"git -C {self.other} archive --output=x.tar HEAD",
        )

    def test_a_push_that_is_only_tried_out_changes_no_other_repository(self):
        self.assert_risks(
            [], f"git -C {self.other} push -n", f"git -C {self.other} push --dry-run --force"
        )

    def test_the_project_its_worktrees_and_a_temporary_repository_note_nothing(self):
        self.make_own_project()
        worktree = self.root / "worktree"
        self.git(self.project, "worktree", "add", "--quiet", str(worktree))

        self.assert_risks(
            [],
            "git commit -m x",
            f"git -C {worktree} commit -m x",
            f"git -C {self.scratch} commit -m x",
            f"git -C {self.scratch} config user.name x",
        )

    def test_a_link_to_another_repository_is_followed(self):
        link = self.temp / "link"
        link.symlink_to(self.other)

        self.assert_risks([changes(self.other)], f"git -C {link} commit -m x")

    def test_a_bare_repository_is_named_by_its_own_folder(self):
        bare = (self.root / "bare.git").resolve()
        self.git(self.root, "init", "--quiet", "--bare", str(bare))

        self.assert_risks([changes(bare)], f"git -C {bare} tag v1")

    def test_a_repository_the_hooks_cannot_find_notes_nothing(self):
        self.assert_risks(
            [],
            'git -C "$FOLDER" commit -m x',
            "git -C /no/such/folder commit -m x",
            'git --git-dir="$FOLDER" commit -m x',
        )

    def test_an_alias_counts_as_what_it_expands_to(self):
        self.git(self.other, "config", "alias.last", "log -1")
        self.git(self.other, "config", "alias.save", "commit -m x")
        self.git(self.other, "config", "alias.shell", "!git commit -m x")
        self.git(self.other, "config", "alias.build", "!make")

        self.assert_risks([], f"git -C {self.other} last", f"git -C {self.other} build")
        self.assert_risks(
            [changes(self.other)], f"git -C {self.other} save", f"git -C {self.other} shell"
        )

    def test_an_unlisted_command_counts_as_a_change(self):
        self.assert_risks([changes(self.other)], f"git -C {self.other} frobnicate")

    def test_a_force_push_from_another_repository_names_both_risks(self):
        self.assert_risks(
            [risk_tests.FORCE_PUSHES, changes(self.other)], f"git -C {self.other} push --force"
        )

    def test_a_call_past_the_query_limit_still_names_the_repository(self):
        many = " && ".join(
            f"git -C /no/folder{number} log"
            for number in range(autonomy_git_classes.MAX_GIT_QUERIES + 4)
        )

        self.assert_risks([changes(self.other)], f"{many}; git -C {self.other} commit -m x")


class TemporaryPushRiskTest(RepositoryRiskTestCase):
    def add_remote(self, name, url, **settings):
        self.git(self.scratch, "remote", "add", name, str(url))
        for setting, value in settings.items():
            self.git(self.scratch, "config", f"remote.{name}.{setting}", str(value))

    def test_a_push_names_the_remote_without_login_and_query(self):
        self.add_remote("origin", TOKEN_URL)

        self.assert_risks(
            [pushes_from_temporary(SHOWN_URL)],
            f"git -C {self.scratch} push",
            f"git -C {self.scratch} push origin main",
            f"git -C {self.scratch} push '{TOKEN_URL}' main",
            f"git -C {self.scratch} push --repo={TOKEN_URL}",
            f"git -C {self.scratch} push --repo origin",
        )

    def test_no_part_of_a_login_is_shown_from_an_unusual_address(self):
        for address, shown in (
            (f"https://user:{TOKEN}@example.com/a/https/b.git", "https://example.com/a/https/b.git"),
            (f"https://user:{TOKEN}@example.com/https://x.test/b", "https://example.com/https://x.test/b"),
            (f"https://example.com/https://user:{TOKEN}@x.test/b", "another repository"),
            (f"https://user:{TOKEN}?rest@example.com/b", "another repository"),
            (f"https://user:{TOKEN}#rest@example.com/b", "another repository"),
            (f"https://user:{TOKEN}/rest@example.com/b", "another repository"),
            ("https://example.com/b?user=me@example.com", "another repository"),
        ):
            self.assert_risks(
                [pushes_from_temporary(shown)], f"git -C {self.scratch} push '{address}' main"
            )

    def test_an_ssh_address_is_shown_without_its_user(self):
        self.add_remote("origin", "git@example.com:owner/name.git")

        self.assert_risks(
            [pushes_from_temporary("example.com:owner/name.git")], f"git -C {self.scratch} push"
        )

    def test_a_push_to_a_folder_outside_the_temporary_ones_counts(self):
        self.add_remote("origin", self.other)

        self.assert_risks([pushes_from_temporary(self.other)], f"git -C {self.scratch} push")

    def test_a_push_to_a_temporary_folder_notes_nothing(self):
        target = self.temp / "target.git"
        self.git(self.root, "init", "--quiet", "--bare", str(target))
        self.add_remote("origin", target)
        self.add_remote("near", "../target.git")
        self.add_remote("written", f"file://{target}")

        self.assert_risks(
            [],
            f"git -C {self.scratch} push",
            f"git -C {self.scratch} push near main",
            f"git -C {self.scratch} push written main",
            f"git -C {self.scratch} push {target} main",
            f"git -C {self.scratch} push ../target.git main",
        )

    def test_the_push_address_wins_over_the_fetch_address(self):
        self.add_remote("origin", self.temp, pushurl=TOKEN_URL)
        self.add_remote("safe", TOKEN_URL, pushurl=self.temp)

        self.assert_risks(
            [pushes_from_temporary(SHOWN_URL)], f"git -C {self.scratch} push origin main"
        )
        self.assert_risks([], f"git -C {self.scratch} push safe main")

    def test_without_a_named_remote_each_configured_one_counts(self):
        self.add_remote("origin", self.temp)
        self.add_remote("backup", self.other)

        self.assert_risks([pushes_from_temporary(self.other)], f"git -C {self.scratch} push")

    def test_a_remote_that_cannot_be_read_counts(self):
        self.assert_risks(
            [pushes_from_temporary("another repository")],
            f'git -C {self.scratch} push "$REMOTE" main',
            f"git -C {self.scratch} push {{a,b}} main",
            f"git -C {self.scratch} push not-added-yet main",
            f"git -C {self.scratch} push 'ext::sh -c x' main",
        )

    def test_a_push_that_is_only_tried_out_notes_nothing(self):
        self.add_remote("origin", TOKEN_URL)

        self.assert_risks([], f"git -C {self.scratch} push --dry-run")


class NewClonePushRiskTest(RepositoryRiskTestCase):
    def test_a_push_from_a_repository_the_call_clones(self):
        clone = self.temp / "clone"
        self.assert_risks(
            [PUSHES_A_NEW_CLONE],
            f"git clone {SHOWN_URL} {clone} && cd {clone} && git push",
            f"git clone -q --depth 1 -b main {SHOWN_URL} {clone} && git -C {clone} push",
            f"git clone {self.other} {clone} && git -C {clone} push",
            f"gh repo clone owner/name {clone} && git -C {clone} push",
        )

    def test_a_clone_from_a_temporary_folder_or_no_push_notes_nothing(self):
        clone = self.temp / "clone"
        self.assert_risks(
            [],
            f"git clone -b main {self.scratch} {clone} && git -C {clone} push",
            f"S={self.temp}; git clone $S/scratch $S/clone && git -C {clone} push",
            f"git clone {SHOWN_URL} {clone} && git -C {clone} commit -m x",
            f'git clone "$SOURCE" {clone} && git -C {clone} push',
            f'git clone {SHOWN_URL} "$NEW" && git -C "$NEW" push',
            f"git -C {clone} push",
        )


class SettingAndRefRiskTest(RepositoryRiskTestCase):
    def test_a_changed_setting_is_named_without_its_value(self):
        for command, key in (
            (f"git config user.name {TOKEN}", "user.name"),
            (f"git config --add core.hooksPath {TOKEN}", "core.hooksPath"),
            ("git config set --all user.name x", "user.name"),
            ("git config --unset user.name", "user.name"),
            ("git config --type=bool core.bare false", "core.bare"),
            (f"git config url.https://x:{TOKEN}@example.com/.insteadOf y", "url.….insteadOf"),
            ("git config branch.main.remote origin", "branch.….remote"),
            ("git config --rename-section branch.old branch.new", "branch.…"),
            ("git config remove-section branch.old", "branch.…"),
        ):
            self.assert_risks([sets(key)], command)

    def test_a_key_that_cannot_be_read_is_not_shown(self):
        self.assert_risks(
            ["changes a Git setting"],
            'git config "$KEY" x',
            f"git config {TOKEN} x",
            f"git config set --value {TOKEN} user.name x",
            f"git config --frob {TOKEN}.key user.name x",
        )

    def test_reading_a_setting_notes_nothing(self):
        self.assert_risks([], "git config user.name", "git config --get user.name")

    def test_a_setting_of_another_repository_notes_both_risks(self):
        self.assert_risks(
            [sets("user.name"), changes(self.other)], f"git -C {self.other} config user.name x"
        )

    def test_a_setting_of_the_person_counts_in_every_folder(self):
        self.assert_risks(
            [sets("user.name")],
            f"git -C {self.scratch} config --global user.name x",
            f"git -C {self.scratch} config --glob user.name x",
            "cd /no/such/folder && git config --system user.name x",
        )

    def test_a_rewritten_ref_is_named(self):
        self.assert_risks(
            ["rewrites a Git ref (refs/heads/main)"],
            "git update-ref refs/heads/main HEAD",
            "git update-ref -m reason -d refs/heads/main",
        )
        self.assert_risks(
            ["rewrites a Git ref"], "git update-ref --stdin", 'git update-ref "$REF" HEAD'
        )
        self.assert_risks([], f"git -C {self.scratch} update-ref refs/heads/main HEAD")

    def test_a_write_into_a_tracked_hooks_folder_names_the_hook(self):
        self.make_own_project()
        hooks = self.project / ".githooks"
        hooks.mkdir()
        (hooks / "pre-push").write_text("#!/bin/sh\n", encoding="utf-8")
        self.git(self.project, "add", ".githooks")
        self.git(self.project, "config", "core.hooksPath", ".githooks")

        self.assert_risks(
            ["changes a Git hook (.githooks/pre-push)"], "echo x >> .githooks/pre-push"
        )
        self.assert_risks(["changes a Git hook (.githooks)"], "rm -rf .githooks")


class CheckedOutPullRequestRiskTest(risk_tests.RiskTestCase):
    def test_after_gh_pr_checkout_the_branch_is_unknown(self):
        self.assert_risks([], "gh pr checkout 5 && git push origin feature")


class RepositoryRiskDecisionTest(hook_tests.HookDecisionTestCase):
    def test_yolo_asks_about_a_commit_to_another_repository_and_names_it(self):
        self.set_mode("yolo")
        other = self.make_repository("other").resolve()

        with mock.patch.object(autonomy_git_reading, "TEMPORARY_FOLDERS", ()):
            self.assert_decisions("allow", "claude", f"git -C {other} log -1")
            answer = self.decision("claude", f"git -C {other} commit -m x")

        self.assertEqual(
            answer,
            (
                "ask",
                f"yolo mode: the person's approval is needed, because this call {changes(other)}"
                + risk_tests.STATUS,
            ),
        )


if __name__ == "__main__":
    unittest.main()
