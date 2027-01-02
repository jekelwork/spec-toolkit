"""Tests for the class known of the autonomy hooks (research R4): calls the hooks can read that
ask only because FR-013 says so, such as a Git command in another repository."""

import os
from pathlib import Path
import sys
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))

# Imported as a module, so that its test cases do not run a second time from here.
import test_autonomy_hooks as hook_tests  # noqa: E402

KNOWN = hook_tests.KNOWN
UNCLASSIFIED = hook_tests.UNCLASSIFIED
ELSEWHERE_LOG = "git -C /no/such/folder log"
RENDERS_MARKDOWN = "gh api markdown -f text=hi"
GIT_NAMED_FOLDER = "cd /no/such/git"


class KnownDecisionTest(hook_tests.HookDecisionTestCase):
    def test_a_known_call_gets_no_decision_in_yolo(self):
        self.set_mode("yolo")

        for agent in hook_tests.AGENTS:
            self.assert_decisions(
                "allow", agent, ELSEWHERE_LOG, RENDERS_MARKDOWN, GIT_NAMED_FOLDER
            )

    def test_a_known_call_asks_in_guarded_and_auto(self):
        for mode in ("guarded", "auto"):
            self.set_mode(mode)
            self.assert_decisions(
                "ask",
                "claude",
                ELSEWHERE_LOG,
                RENDERS_MARKDOWN,
                GIT_NAMED_FOLDER,
                f"{ELSEWHERE_LOG} && git frobnicate",
            )

    def test_a_known_call_beside_a_weakening_one_still_asks_in_yolo(self):
        self.set_mode("yolo")

        self.assert_decisions("ask", "claude", f"{ELSEWHERE_LOG} && git commit --no-verify -m x")

    def test_a_sub_agents_commit_beside_a_known_call_is_still_denied_in_yolo(self):
        self.set_mode("yolo")

        self.assert_decisions(
            "deny", "claude", f"{ELSEWHERE_LOG} && git commit -m x", agent_id="a0"
        )


class KnownClassTest(hook_tests.ClassifierTestCase):
    def test_a_known_call_beside_a_commit_keeps_the_commit_class(self):
        self.assert_command_classes(
            KNOWN | hook_tests.COMMIT, f"{ELSEWHERE_LOG} && git commit -m x"
        )

    def test_a_shell_given_a_known_call_as_input_is_unclassified(self):
        self.assert_each_command_asks(
            "sh <<'E'\ngit -C /no/such/folder log\nE",
            "echo x | xargs bash -c 'git -C /no/such/folder log'",
        )


class ElsewhereTestCase(hook_tests.ClassifierTestCase):
    """Classifies with `self.other` as a second repository, which is not the project."""

    def setUp(self):
        super().setUp()
        self.other = self.root / "other"
        self.git(self.root, "init", "--quiet", str(self.other))

    def in_other(self, *git_commands):
        return [f"git -C {self.other} {command}" for command in git_commands]


class ElsewhereCommandTest(ElsewhereTestCase):
    def test_a_reading_command_elsewhere_is_known(self):
        self.assert_command_classes(
            KNOWN,
            *self.in_other(
                "log --oneline -3", "status", "diff HEAD~1", "show", "grep -n x", "rev-parse HEAD"
            ),
            f"git --git-dir={self.other}/.git log",
            f"git --work-tree={self.other} status",
            f"cd {self.other} && git status",
            f"echo n | xargs git -C {self.other} log",
        )

    def test_a_command_with_words_the_hooks_cannot_read_elsewhere_is_known(self):
        self.assert_command_classes(
            KNOWN,
            *self.in_other(
                "log $a..$b",
                "show $(cat rev)",
                "ls-files '*.py' *.md",
                "branch $X",
                "tag `cat x`",
                "tag -l v*",
                "config {user,x}.name",
            ),
            f"echo n | xargs git -C {self.other} branch",
            f"echo n | xargs git -C {self.other} tag",
            f"echo n | xargs git -C {self.other} config",
        )

    def test_a_command_in_a_folder_the_hooks_cannot_know_is_known(self):
        self.assert_command_classes(
            KNOWN,
            "git -C $SOMEWHERE status",
            'cd "$X" && git status',
            "cd - && git status",
            'cd "$X" && git reset --hard',
        )

    def test_a_listing_form_elsewhere_is_known(self):
        self.assert_command_classes(
            KNOWN,
            *self.in_other(
                "branch",
                "branch -a -vv",
                "branch --show-current",
                "branch --contains abc",
                "branch --list 'topic*'",
                "branch --format='%(refname)' --sort=-committerdate",
                "branch --sort committerdate",
                "tag",
                "tag -n",
                "tag -l 'v*'",
                "tag --points-at HEAD",
                "remote",
                "remote -v",
                "remote show origin",
                "remote get-url origin",
                "stash list",
                "stash show -p",
                "worktree list",
                "reflog",
                "reflog show HEAD",
                "symbolic-ref --short HEAD",
            ),
        )

    def test_a_config_read_elsewhere_is_known(self):
        self.assert_command_classes(
            KNOWN,
            *self.in_other(
                "config --get user.name",
                "config get user.name",
                "config list",
                "config --list",
                "config --global -l",
                "config --type bool --get core.bare",
                "config -f .gitmodules --get-regexp path",
                "config user.name",
            ),
        )

    def test_a_writing_command_elsewhere_is_known(self):
        self.assert_command_classes(
            KNOWN,
            *self.in_other(
                "reset --hard",
                "checkout .",
                "fetch",
                "clean -fd",
                "worktree remove x",
                "branch new",
                "branch -D x",
                "branch --sort -D x",
                "branch -i new",
                "branch --unset-upstream",
                "branch --edit-description",
                "tag v1",
                "tag -n v1",
                "stash",
                "stash drop",
                "reflog expire --all",
                "symbolic-ref HEAD refs/heads/x",
                "symbolic-ref -d HEAD",
                "symbolic-ref --del HEAD",
                "config --global user.name",
                "config --lis",
                "config --fil --list user.name x",
                "config user.name --get",
            ),
        )

    def test_a_command_of_another_class_elsewhere_keeps_that_class(self):
        self.assert_command_classes(KNOWN | hook_tests.COMMIT, *self.in_other("commit -m x"))
        self.assert_command_classes(
            KNOWN | hook_tests.PUSH,
            *self.in_other("push"),
            f"git -C {self.other} log && git -C {self.other} push",
        )
        self.assert_command_classes(
            KNOWN | hook_tests.WEAKENING,
            *self.in_other("config user.name x", "config --unset user.name"),
        )
        self.assert_command_classes(
            KNOWN | hook_tests.LOCAL_CONTROL,
            *self.in_other("config edit", "remote remove origin"),
        )

    def test_an_option_that_writes_a_file_or_runs_a_command_elsewhere_is_known(self):
        self.assert_command_classes(
            KNOWN,
            *self.in_other(
                "diff --output=f",
                "log --outp f",
                "grep -O./x a",
                "grep --open-files-in-pager=./x a",
                "reflog show --output=f",
                "stash show --output=f",
            ),
        )

    def test_a_global_option_the_hooks_do_not_know_elsewhere_is_unclassified(self):
        self.assert_command_classes(
            KNOWN | UNCLASSIFIED, *self.in_other("--frobnicate log", "-c core.pager=x log")
        )

    def test_passing_the_git_query_limit_is_unclassified(self):
        self.assert_each_command_asks("".join(f"git -C d{i} status;" for i in range(20)))

    def test_a_write_to_a_local_control_from_elsewhere_is_still_denied(self):
        self.assert_command_classes(
            KNOWN | hook_tests.LOCAL_CONTROL,
            f"git -C {self.other} log > {self.project}/.git/config",
        )


class AliasElsewhereTest(ElsewhereTestCase):
    def setUp(self):
        super().setUp()
        for name, value in (
            ("l", "log --oneline"),
            ("ll", "l -3"),
            ("b", "branch"),
            ("p", "push"),
            ("s", "!git status"),
            ("c", "-c core.pager=x log"),
        ):
            self.git(self.other, "config", f"alias.{name}", value)

    def test_an_alias_elsewhere_is_known(self):
        self.assert_command_classes(
            KNOWN, *self.in_other("l", "ll", "b", "b --show-current", "b new", "l --output=f")
        )
        self.assert_command_classes(KNOWN | hook_tests.PUSH, *self.in_other("p"))

    def test_an_alias_elsewhere_keeps_what_it_expands_to(self):
        self.assert_command_classes(KNOWN | UNCLASSIFIED, *self.in_other("c"))

    def test_an_alias_that_runs_a_shell_command_elsewhere_is_unclassified(self):
        self.assert_command_classes(KNOWN | UNCLASSIFIED, *self.in_other("s"))

    def test_an_alias_the_hooks_cannot_read_is_unclassified(self):
        self.assert_command_classes(
            KNOWN | UNCLASSIFIED, *self.in_other("nosuchalias"), "git -C $SOMEWHERE l"
        )

    def test_an_alias_elsewhere_that_stands_for_something_without_a_class_is_known(self):
        self.git(self.other, "config", "alias.h", "help")
        self.git(self.other, "config", "alias.back", f"-C {self.project} log")

        self.assert_command_classes(KNOWN, *self.in_other("h", "back"))

    def test_an_alias_elsewhere_that_stands_for_a_commit_in_the_project_is_also_known(self):
        self.git(self.other, "config", "alias.save", f"-C {self.project} commit -m x")

        self.assert_command_classes(KNOWN | hook_tests.COMMIT, *self.in_other("save"))


class GhApiWriteTest(hook_tests.ClassifierTestCase):
    def test_a_post_that_renders_markdown_is_known(self):
        self.assert_command_classes(
            KNOWN,
            RENDERS_MARKDOWN,
            "gh api /markdown -F text=@note.md",
            "gh api markdown/raw --input note.md",
            "gh api /markdown/raw --input x.md",
            "gh api -X POST markdown -f text=hi",
            "gh api --method=post markdown -f text=hi --jq .",
        )

    def test_another_write_request_with_a_readable_method_is_known(self):
        self.assert_command_classes(
            KNOWN,
            "gh api -X DELETE repos/o/r/branches/main/protection",
            "gh api repos/o/r/issues -f title=x",
            "gh api -X PUT markdown -f text=hi",
            "gh api -X PATCH markdown",
            "gh api -X DELETE markdown",
            "gh api markdown/other -f text=hi",
            "gh api repos/o/r/markdown -f text=hi",
            "gh api https://api.github.com/markdown -f text=hi",
            "gh api 'markdown?x=1' -f text=hi",
            "gh api //markdown -f text=hi",
            "gh api markdown/ -f text=hi",
        )

    def test_a_request_with_a_method_or_words_the_hooks_cannot_read_is_unclassified(self):
        self.assert_each_command_asks(
            'gh api -X "$M" markdown -f text=hi',
            'gh api --method="$M" repos/o/r/issues',
            "gh api markdown --frobnicate -f text=hi",
            "echo x | xargs gh api markdown",
        )


class GhCommandClassTest(hook_tests.ClassifierTestCase):
    def test_a_gh_command_that_asks_is_known(self):
        self.assert_command_classes(
            KNOWN,
            "gh release create v1",
            "gh release new v1",
            "gh repo sync",
            "gh repo create x --push",
            "gh agent-task create x",
            "gh pr update-branch",
            "gh pr edit 5 --add-assignee @copilot",
        )

    def test_a_gh_command_the_hooks_cannot_read_is_unclassified(self):
        self.assert_command_classes(UNCLASSIFIED, "gh frobnicate", 'gh "$C"', "echo x | xargs gh")

    def test_a_readable_graphql_mutation_is_known(self):
        self.assert_command_classes(
            KNOWN, "gh api graphql -f query='mutation { closeIssue { id } }'"
        )


class GithubRequestClassTest(hook_tests.ClassifierTestCase):
    def test_a_request_to_github_that_logs_in_or_writes_is_known(self):
        self.assert_command_classes(
            KNOWN,
            "curl -X DELETE https://api.github.com/repos/o/n",
            "curl -d x=1 https://api.github.com/repos/o/n",
            "curl -n https://api.github.com/user",
            "curl -H 'Authorization: token x' https://api.github.com/user",
            "http POST https://api.github.com/repos/o/n/issues title=x",
        )

    def test_a_request_the_hooks_cannot_read_is_unclassified(self):
        self.assert_each_command_asks(
            'curl -X "$M" https://api.github.com/repos/o/n',
            'curl -X"$M" https://api.github.com/repos/o/n',
            'curl --request="$M" https://api.github.com/repos/o/n',
            'curl -H "$HEADER" https://api.github.com/user',
            "curl -H @headers https://api.github.com/user",
            "curl -K options https://example.com",
        )


class GitNamedFolderTest(hook_tests.ClassifierTestCase):
    def test_going_to_a_folder_named_after_git_or_gh_is_known(self):
        self.assert_command_classes(
            KNOWN,
            GIT_NAMED_FOLDER,
            "cd ~/git-tools/git",
            "cd '/tmp/my git'",
            "pushd /no/such/gh",
            "cd -P ../my-tools/git",
            'cd "$SOMEWHERE/git"',
        )

    def test_a_folder_around_a_working_copy_does_not_count_as_leading_to_a_control(self):
        around = self.root / "git"
        around.mkdir()
        self.project = self.make_clone_of_origin(
            hook_tests.context_with_max_mode("auto"), name="git/copy"
        )
        # A settings folder beside the copy, so that the folder around both leads to a control.
        with mock.patch.dict(os.environ, {"XDG_CONFIG_HOME": str(around / "settings")}):
            self.assert_command_classes(KNOWN, f"cd {around}")

    def test_going_to_a_folder_that_leads_to_a_local_control_is_unclassified(self):
        self.assert_each_command_asks(
            f"cd {self.home}/.config/git",
            f"pushd {self.home}/.config/gh && ls",
            f"cd {self.project}/.git/refs/heads/git",
        )

    def test_going_to_an_unknown_folder_whose_path_names_a_control_is_unclassified(self):
        self.assert_each_command_asks('cd "$SOMEWHERE/.git/refs/heads/git"')

    def test_an_ask_about_the_folder_itself_still_stands(self):
        self.assert_each_command_asks('cd "$(cat where)/git"')

    def test_a_variable_that_the_folder_change_could_run_is_unclassified(self):
        self.assert_each_command_asks(
            "C='git push'; cd \"${(e)C}/git\"", "X='git push' cd /no/such/git"
        )

    def test_another_command_that_only_names_a_git_folder_is_unclassified(self):
        self.assert_each_command_asks("popd /no/such/git", "somecommand /no/such/git")


if __name__ == "__main__":
    unittest.main()
