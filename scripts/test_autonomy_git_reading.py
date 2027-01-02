"""Tests for the reading commands and forms of Git (research R4, risk 3): what does not count as
a change to another repository."""

from pathlib import Path
import sys
import time
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))

import autonomy_git_reading  # noqa: E402
import autonomy_shell_words  # noqa: E402


class GitReadingTestCase(unittest.TestCase):
    def assert_reading(self, expected, *git_commands):
        """Checks git_reads_only for each `<subcommand> <arguments>`, split as a shell would."""
        for git_command in git_commands:
            with self.subTest(command=git_command):
                words = autonomy_shell_words.split_shell_commands(git_command)[-1].words

                reads = autonomy_git_reading.git_reads_only(words[0], words[1:])

                self.assertIs(reads, expected)


class GitReadingCommandTest(GitReadingTestCase):
    def test_a_reading_command_reads_whatever_its_other_words_are(self):
        self.assert_reading(
            True,
            "annotate f",
            "archive HEAD",
            "blame f",
            "bugreport",
            "cat-file -p HEAD",
            "check-attr -a f",
            "check-ignore f",
            "check-mailmap x",
            "check-ref-format refs/heads/x",
            "cherry",
            "clone url folder",
            "count-objects -v",
            "describe",
            "diagnose",
            "diff HEAD~1",
            "diff-files",
            "diff-index HEAD",
            "diff-tree HEAD",
            "difftool",
            "fast-export --all",
            "fetch origin",
            "for-each-ref",
            "fsck",
            "grep -n x",
            "hash-object f",
            "log $a..$b",
            "ls-files '*.py' *.md",
            "ls-remote origin",
            "ls-tree HEAD",
            "merge-base a b",
            "merge-tree a b",
            "name-rev HEAD",
            "patch-id",
            "range-diff a b",
            "rev-list HEAD",
            "rev-parse HEAD",
            "shortlog",
            "show $(cat rev)",
            "show-branch",
            "show-ref",
            "status",
            "var -l",
            "verify-commit HEAD",
            "verify-pack x",
            "verify-tag v1",
            "whatchanged",
            "log --output=f",
        )

    def test_a_writing_command_does_not_read(self):
        self.assert_reading(
            False,
            "commit -m x",
            "push",
            "reset --hard",
            "checkout .",
            "clean -fd",
            "merge topic",
            "update-ref refs/heads/x HEAD",
        )


class GitReadingFormTest(GitReadingTestCase):
    def test_a_branch_or_tag_that_only_lists_reads(self):
        self.assert_reading(
            True,
            "branch",
            "branch -a -vv",
            "branch --show-current",
            "branch --contains abc",
            "branch --contains $REVISION",
            "branch --list 'topic*'",
            "branch --format='%(refname)' --sort=-committerdate",
            "branch --sort committerdate",
            "tag",
            "tag -n",
            "tag -l 'v*'",
            "tag -l v*",
            "tag --points-at HEAD",
        )

    def test_a_listing_option_reads_in_each_way_to_write_it(self):
        self.assert_reading(
            True,
            "branch -av",
            "branch -avv",
            "branch -lr 'topic*'",
            "branch -iv",
            "branch --all --verbose",
            "branch --remotes",
            "branch -v --abbrev=5",
            "branch --no-abbrev",
            "branch --no-color --no-column",
            "branch --omit-empty",
            "tag -n3",
            "tag -ln",
            "tag -li 'V*'",
            "tag -n v1",
            "tag -n3 v1",
            "tag --no-column",
        )

    def test_a_branch_or_tag_with_a_name_or_a_changing_option_does_not_read(self):
        self.assert_reading(
            False,
            "branch new",
            "branch $X",
            "branch -D x",
            "branch --sort -D x",
            "branch -i new",
            "branch -v new",
            "branch --abbrev new",
            "branch -vD x",
            "branch -",
            "branch -n",
            "branch --unset-upstream",
            "branch --edit-description",
            "tag v1",
            "tag -a v1",
            "tag -nx",
            "tag -ld v1",
            "tag `cat x`",
        )

    def test_the_listed_form_of_another_command_reads(self):
        self.assert_reading(
            True,
            "remote",
            "remote -v",
            "remote --verbose",
            "remote --verbose show origin",
            "remote show origin",
            "remote get-url origin",
            "remote update",
            "stash list",
            "stash show -p",
            "notes list",
            "notes show HEAD",
            "notes",
            "worktree list",
            "sparse-checkout list",
            "submodule status",
            "submodule",
            "reflog",
            "reflog show HEAD",
            "reflog -10",
            "reflog -n 5",
            "reflog --date=iso",
            "symbolic-ref --short HEAD",
            "symbolic-ref -q HEAD",
        )

    def test_another_form_of_these_commands_does_not_read(self):
        self.assert_reading(
            False,
            "remote remove origin",
            "remote add x url",
            "remote $VERB",
            "stash",
            "stash drop",
            "notes add -m x",
            "worktree remove x",
            "sparse-checkout set d",
            "submodule update",
            "reflog expire --all",
            "reflog delete HEAD@{1}",
            "symbolic-ref HEAD refs/heads/x",
            "symbolic-ref -d HEAD",
            "symbolic-ref -qd HEAD",
            "symbolic-ref --del HEAD",
        )

    def test_a_config_read_reads(self):
        self.assert_reading(
            True,
            "config --get user.name",
            "config get user.name",
            "config list",
            "config --list",
            "config --global -l",
            "config --type bool --get core.bare",
            "config -f .gitmodules --get-regexp path",
            "config user.name",
            "config {user,x}.name",
            "config $KEY",
        )

    def test_a_config_command_that_can_write_does_not_read(self):
        self.assert_reading(
            False,
            "config user.name x",
            "config --unset user.name",
            "config edit",
            "config --global user.name",
            "config --lis",
            "config --fil --list user.name x",
            "config user.name --get",
        )


class GitReadingSpeedTest(GitReadingTestCase):
    def test_many_words_are_read_quickly(self):
        for name, subcommand, arguments, expected in (
            ("many listing options", "branch", ["--sort", "x"] * 100_000, True),
            ("many config flags", "config", ["--global"] * 100_000 + ["-l"], True),
        ):
            with self.subTest(name=name):
                started = time.monotonic()

                reads = autonomy_git_reading.git_reads_only(subcommand, arguments)

                self.assertLess(time.monotonic() - started, 1)
                self.assertIs(reads, expected)


if __name__ == "__main__":
    unittest.main()
