"""Tests for the risks of calls the hooks cannot read (research R4, risk 6): a local control that
the call names, many files at once, and text that the splitter cannot parse."""

from pathlib import Path
import sys
import time
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))

import autonomy_call_notes  # noqa: E402
import autonomy_controls  # noqa: E402

# Imported as modules, so that their test cases do not run a second time from here.
import test_autonomy_hooks as hook_tests  # noqa: E402
import test_autonomy_named_risks as risk_tests  # noqa: E402

# Code that starts git, which the hooks cannot judge.
RUNS_GIT = "python3 -c 'print(\"git push\")'"


def names_control(path):
    return f"cannot be read by the hook and names a local control ({path})"


def many_files(folder):
    return f"writes, moves or deletes many files in {folder}"


def unparsed(what):
    return f"names {what} in a command the hook cannot parse"


class NamedControlPathTest(unittest.TestCase):
    def assert_path_named(self, expected, *texts):
        for text in texts:
            with self.subTest(text=text):
                self.assertEqual(autonomy_controls.first_control_path_named(text), expected)

    def test_every_local_control_is_found_by_its_path(self):
        for template in autonomy_controls.LOCAL_CONTROL_PATHS:
            path = (
                template.replace("<common>", "/work/.git")
                .replace("<worktree>", "/work")
                .replace("<name>", "side")
            )
            # Everything in a whole folder is a control.
            path += "file" if path.endswith("/") else ""
            with self.subTest(path=path):
                self.assertEqual(
                    autonomy_controls.first_control_path_named(f"frob '{path}' x"), path
                )

    def test_every_folder_variable_is_found_before_its_control(self):
        for variable, control in autonomy_controls.FOLDER_VARIABLE_PATHS:
            path = f"${variable}/{control or 'auth.json'}"
            self.assert_path_named(path, f"frob {path}", f'frob "{path}"')

    def test_a_folder_of_controls_before_a_part_that_cannot_be_read(self):
        for folder in (".git", ".claude", ".codex", ".github", ".config"):
            self.assert_path_named(f"{folder}/$NAME", f"frob {folder}/$NAME")
            self.assert_path_named(f"{folder}/", f"frob {folder}/`cat x`", f'frob {folder}/"*"')

    def test_a_path_built_in_code_is_found(self):
        self.assert_path_named(
            ".git", "os.path.join(root, '.git', 'config')", 'Path(root) / ".git" / name'
        )
        self.assert_path_named("CODEX_HOME", 'os.environ["CODEX_HOME"] + "/config.toml"')

    def test_a_git_setting_or_option_that_leads_to_a_control_is_found(self):
        self.assert_path_named("core.hooksPath", "frob core.hooksPath")
        self.assert_path_named("autonomy.mode", "frob autonomy.mode")
        self.assert_path_named("include.path", "frob include.path")
        self.assert_path_named("--git-path", "frob --git-path hooks")
        self.assert_path_named("--git-dir", 'echo x > "$(git rev-parse --git-dir)/hooks/x"')
        self.assert_path_named("--git-common-dir", "D=$(git rev-parse --git-common-dir); x $D/refs")

    def test_a_name_that_leads_to_no_control_is_not_found(self):
        self.assert_path_named(
            None,
            "ls .git",
            "cat .gitignore .github/workflows/ci.yml",
            "ls .claude/skills/x.md",
            "git rev-parse --git-dir",
            "python3 scripts/autonomy.py status",
            "CODEX_HOME=/work/x codex",
            "ls .config/nvim",
        )

    def test_a_login_before_the_path_is_not_shown(self):
        self.assert_path_named(
            "example.com/r/.git/config", "curl https://me:token-value@example.com/r/.git/config"
        )

    def test_a_long_text_is_searched_quickly(self):
        for part in ("/Users/", ".git/", "a", ".config ", "CODEX_HOME ", "'.git' "):
            text = part * (900_000 // len(part))
            started = time.monotonic()

            autonomy_controls.first_control_path_named(text)

            self.assertLess(time.monotonic() - started, 2, part)


class NamedControlRiskTest(risk_tests.RiskTestCase):
    def test_a_call_that_cannot_be_read_and_names_a_control(self):
        self.assert_risks(
            [names_control(".git/config")],
            "python3 -c 'import os; os.system(\"git status\"); print(\".git/config\")'",
            f"{RUNS_GIT}; cat .git/config",
            'X=$(git push-something); frob "$X" .git/config',
        )

    def test_a_call_that_cannot_be_read_and_names_no_control_notes_nothing(self):
        self.assert_risks([], RUNS_GIT, f"{RUNS_GIT}; ls .git", "git frobnicate")

    def test_a_readable_call_that_names_a_control_notes_nothing(self):
        self.assert_risks(
            [], "cat .git/config", "git -C /no/such/folder log; cat .git/config", "git commit -m .git/config"
        )

    def test_a_command_that_runs_in_a_folder_of_controls(self):
        self.assert_risks([names_control(".git/hooks")], f"cd .git/hooks && {RUNS_GIT}")
        self.assert_risks([names_control(".git")], f"(cd .git; {RUNS_GIT})")
        self.assert_risks([], f"cd scripts && {RUNS_GIT}", f"cd / && {RUNS_GIT}")

    def test_a_git_folder_that_a_write_names_in_an_unknown_folder(self):
        self.assert_risks(
            [names_control("$FOLDER/.git")], 'rm -rf "$FOLDER/.git"', 'mv "$FOLDER/.git" /tmp/x'
        )
        # A variable's value can hold a login, so the words show the variable.
        self.assert_risks(
            [names_control("$FOLDER/.git")], 'cd "$X"; FOLDER=token-value; rm -rf "$FOLDER/.git"'
        )
        self.assert_risks([], 'ls "$FOLDER/.git"')

    def test_a_file_tool_whose_path_cannot_be_read(self):
        self.classify_tool("Write", {"file_path": "$FOLDER/.git/config", "content": "x"})

        self.assertEqual(
            list(autonomy_call_notes.CALL_NOTES.risks), [names_control("$FOLDER/.git/config")]
        )


class ManyFilesRiskTest(risk_tests.RiskTestCase):
    def setUp(self):
        super().setUp()
        self.top = self.project.resolve()

    def test_many_files_in_the_working_copy_or_the_home_folder(self):
        self.assert_risks(
            [many_files(self.top)],
            "cp -r /tmp/x/. .",
            "tar -xf /tmp/x.tar",
            f"rm -rf {self.top}",
            "rsync -a /tmp/x/ ./",
            "git checkout main -- .",
            "git checkout main -- :/",
            "git restore --source=main ':(top)'",
            "git checkout main -- :/.",
        )
        self.assert_risks([many_files(self.home.resolve())], f"cp -r /tmp/x/. {self.home}")

    def test_every_file_that_a_listing_pipes_into_xargs(self):
        self.assert_risks(
            [many_files(self.top)],
            "find . -type f | xargs rm",
            "find . -type f -print0 | xargs -0 rm -f",
            "find . -type f -not -path './build/*' | xargs rm",
            f"find {self.top} ! -name keep | xargs -I{{}} mv {{}} /tmp/x",
            "git ls-files | xargs rm",
            "git ls-files -z | xargs -0 sed -i s/a/b/",
        )

    def test_some_files_that_a_listing_pipes_into_xargs_note_nothing(self):
        self.assert_risks(
            [],
            "find . -name '*.pyc' | xargs rm",
            "find . -path './build/*' | xargs rm",
            "find build -type f | xargs rm",
            "find . -type f | xargs cat",
            "find . -type f | xargs cp -t /tmp/x",
            "find . -type f | xargs -I{} cp {} /tmp/x",
            "git ls-files -z | xargs -0 tar -cf /tmp/x.tar",
            "find . -type f; echo x | xargs rm",
            "git ls-files '*.py' | xargs sed -i s/a/b/",
            "git ls-files --others | xargs rm",
        )

    def test_files_in_a_folder_below_or_elsewhere_note_nothing(self):
        self.assert_risks(
            [],
            "cp -r /tmp/x/. src",
            "rm -rf build",
            "tar -xf /tmp/x.tar -C /tmp/y",
            "git checkout main -- src",
            "git checkout .",
            "git -C /no/such/folder checkout main -- :/",
        )


class UnparsedTextRiskTest(risk_tests.RiskTestCase):
    def test_what_the_text_names_is_noted(self):
        for command, names in (
            ("gh pr merge 5 --merge 'open", "gh pr merge"),
            ("gh api -X PUT repos/o/n/pulls/5/merge 'open", "a pull request's merge path"),
            ("gh api graphql -f query='mutation { mergePullRequest", "mergePullRequest"),
            (
                "gh api graphql -f query='mutation { enablePullRequestAutoMerge",
                "enablePullRequestAutoMerge",
            ),
            ("git commit --no-verify -m 'open", "--no-verify"),
            ("LEFTHOOK=0 git commit -m 'open", "LEFTHOOK"),
            ("LEFTHOOK_EXCLUDE=x git commit -m 'open", "LEFTHOOK"),
            ("HUSKY=0 git commit -m 'open", "HUSKY"),
            ("SKIP=lint git commit -m 'open", "SKIP"),
            ("git push --force 'open", "a forced git push"),
            ("git push -qf 'open", "a forced git push"),
            ("git -C x push origin +main 'open", "a forced git push"),
            ("gh auth token 'open", "gh auth token"),
        ):
            self.assert_risks([unparsed(names)], command)

    def test_each_one_found_is_noted(self):
        self.assert_risks(
            [unparsed("gh pr merge"), unparsed("--admin")], "gh pr merge 5 --admin 'open"
        )

    def test_other_text_that_cannot_be_parsed_notes_nothing(self):
        self.assert_risks(
            [], "git commit -m 'open", "git push origin topic 'open", "LEFTHOOK=1 git push 'open",
            "gh pr view --administrator 'open",
        )

    def test_a_long_text_is_searched_quickly(self):
        for part in ("git push ", "git ", "pulls/"):
            started = time.monotonic()

            self.risks_of(part * (900_000 // len(part)) + "'open")

            self.assertLess(time.monotonic() - started, 5, part)


class UnreadableRiskDecisionTest(hook_tests.HookDecisionTestCase):
    def test_yolo_asks_when_a_call_it_cannot_read_names_a_control(self):
        self.set_mode("yolo")

        answer = self.decision("claude", f"{RUNS_GIT}; cat .git/config")

        self.assertEqual(
            answer,
            (
                "ask",
                "yolo mode: the person's approval is needed, because this call "
                + names_control(".git/config") + risk_tests.STATUS,
            ),
        )
        self.assert_decisions("allow", "claude", RUNS_GIT, "git commit -m 'open")


if __name__ == "__main__":
    unittest.main()
