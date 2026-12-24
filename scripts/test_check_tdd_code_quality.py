"""Tests for check_tdd_code_quality.py, each run against a temporary Git repository.

Text that the check would flag as a skipped or focused test is built from parts, so that this
file stays clean under the check itself.
"""

import contextlib
import io
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))

import check_tdd_code_quality as quality  # noqa: E402
import gh_git  # noqa: E402

SCRIPT = Path(__file__).resolve().parent / "check_tdd_code_quality.py"
CLEAN = "tdd-code-quality check: clean"
VALUE_FIRST = 'raise ValueError(f"{name} is unknown")\n'
SKIPPED_JS = "it" + ".skip('adds', () => {})\n"


class GitRepositoryTest(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.base = Path(directory.name).resolve()
        environment = {name: value for name, value in os.environ.items()
                       if not name.startswith("GIT_") and name != "BASE_REF"}
        environment.update(GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1",
                           GIT_AUTHOR_NAME="Test", GIT_AUTHOR_EMAIL="test@example.com",
                           GIT_COMMITTER_NAME="Test", GIT_COMMITTER_EMAIL="test@example.com")
        patcher = patch.dict(os.environ, environment, clear=True)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.root = self.base / "repository"
        self.root.mkdir()
        self.git("init", "-q", "-b", "main")
        self.write("README.txt", "start\n")
        self.commit()

    def git(self, *args, cwd=None):
        return gh_git.run_git(*args, cwd=cwd or self.root).stdout.strip()

    def write(self, path, text):
        file = self.root / path
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(text, encoding="utf-8")

    def commit(self):
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "change")

    def clone(self):
        """Replace the repository under test with a clone, which has `origin/HEAD`."""
        clone = self.base / "clone"
        self.git("clone", "-q", str(self.root), str(clone), cwd=self.base)
        self.root = clone

    def check(self, *argv, cwd=None):
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            code = quality.main(list(argv), cwd=cwd or self.root)
        return code, output.getvalue().splitlines()

    def findings(self, *argv):
        code, lines = self.check(*argv)
        found = [line[2:] for line in lines if line.startswith("- ")]
        self.assertEqual(1 if found else 0, code, lines)
        return found


class BareRoleFileNameTest(GitRepositoryTest):
    def test_untracked_bare_role_file_is_reported(self):
        self.write("src/utils.py", "")
        self.assertEqual(
            ["Bare-role file name: src/utils.py (prefix the domain, for example billing_utils)"],
            self.findings())

    def test_bare_role_name_of_a_test_file_is_reported(self):
        self.write("src/_helpers.test.ts", "")
        self.assertEqual(1, len(self.findings()))

    def test_file_renamed_to_a_bare_role_name_is_reported(self):
        self.write("billing_dates.py", "DUE_DAYS = 14\nLATE_FEE = 5\n")
        self.commit()
        self.git("mv", "billing_dates.py", "common.py")
        found = self.findings()
        self.assertEqual(1, len(found), found)
        self.assertIn("common.py", found[0])

    def test_domain_prefixed_and_already_committed_names_pass(self):
        self.write("types.py", "")
        self.commit()
        self.write("types.py", "DUE_DAYS = 14\n")
        self.write("billing_utils.py", "")
        self.write("latest.py", "")
        self.assertEqual([], self.findings())

    def test_documentation_data_and_config_files_may_have_bare_role_names(self):
        for path in ("types.md", ".github/ISSUE_TEMPLATE/config.yml", "config.TOML",
                     "a/config.json", "b/config.jsonc", "c/config.yaml", "config.ini",
                     "config.cfg", "config.conf", "config.env", "config.xml", "shared.lock"):
            self.write(path, "")
        self.assertEqual([], self.findings())

    def test_non_ascii_folder_is_reported_readably(self):
        self.write("päivä/utils.py", "")
        self.git("add", "-A")
        found = self.findings()
        self.assertEqual(1, len(found), found)
        self.assertIn("päivä/utils.py", found[0])


class FindingOutputTest(GitRepositoryTest):
    def test_control_characters_in_a_path_are_replaced(self):
        self.write("bill\x1b[31ming\n/utils.py", "it" + ".only('a')\n")
        self.assertEqual(
            ["Bare-role file name: bill?[31ming?/utils.py "
             "(prefix the domain, for example billing_utils)",
             "Skipped or focused test added: bill?[31ming?/utils.py:1"],
            self.findings())


class ErrorMessageOpeningTest(GitRepositoryTest):
    def test_message_starting_with_a_value_is_reported_in_each_language(self):
        lines = (
            'raise ValueError(f"{name} is unknown")',
            "throw new Error(`${name} is unknown`);",
            'return Err(MyError("{} is unknown", name));',
            'return fmt.Errorf("%s is unknown", name)',
            'throw new Exception(name + " is unknown");',
            'bail!("{name} is unknown");',
        )
        # Only the last suffix decides, so `.txt.py` is checked, not skipped as documentation.
        self.write("billing_rules.txt.py", "".join(f"{line}\n" for line in lines))
        self.assertEqual(
            [f"Error message starts with a value: billing_rules.txt.py:{number} "
             "(start it with fixed text that greps back to this line)"
             for number in range(1, len(lines) + 1)],
            self.findings())

    def test_message_with_a_literal_opening_passes(self):
        self.write("billing.py", 'raise ValueError(f"Unknown name: {name}")\n')
        self.assertEqual([], self.findings())

    def test_calls_whose_name_only_ends_in_error_pass(self):
        self.write("billing.ts", "if (isError(count + 1)) {}\n"
                                 "logError(retries + 1);\n"
                                 "this._isException(total + 1);\n")
        self.assertEqual([], self.findings())

    def test_type_named_errors_and_constructors_are_reported(self):
        self.write("billing.ts", "throw Error(name + ' is unknown');\n"
                                 "throw new Error(name + ' is unknown');\n"
                                 "throw new errors.RefundError(name + ' is unknown');\n"
                                 "raise _RefundException(name + ' is unknown')\n")
        self.assertEqual(4, len(self.findings()))

    def test_docs_are_skipped(self):
        for path in ("guide.md", "notes.txt", "guide.rst", "guide.ADOC", "page.mdx"):
            self.write(path, VALUE_FIRST + SKIPPED_JS)
        self.assertEqual([], self.findings())

    def test_test_files_are_skipped(self):
        for path in ("test_billing.py", "billing_test.go", "billing.test.ts", "billing.spec.ts",
                     "test/fixture.py", "src/tests/fixture.py", "billing_spec.rb",
                     "spec/fixture.rb", "src/__tests__/fixture.js", "Tests/Fixture.cs",
                     "MyApp.Tests/Fixture.cs", "MyApp.Test/Fixture.cs"):
            self.write(path, VALUE_FIRST)
        self.assertEqual([], self.findings())

    def test_names_that_only_resemble_test_files_are_checked(self):
        for path in ("latest.py", "contest/billing.py", "testing_tools.py", "specs/billing.py",
                     "MyApp.Testing/billing.py", "openapi_specification.py"):
            self.write(path, VALUE_FIRST)
        self.assertEqual(6, len(self.findings()))

    def test_added_line_in_a_tracked_file_has_its_line_number(self):
        self.write("billing rules.py", "one = 1\ntwo = 2\n")
        self.commit()
        self.write("billing rules.py", "one = 1\n++ two\ntwo = 2\n" + VALUE_FIRST)
        self.assertEqual(
            ["Error message starts with a value: billing rules.py:4 "
             "(start it with fixed text that greps back to this line)"],
            self.findings())

    def test_unchanged_and_removed_lines_are_not_reported(self):
        self.write("billing.py", VALUE_FIRST + "one = 1\n" + VALUE_FIRST)
        self.commit()
        self.write("billing.py", VALUE_FIRST + "one = 2\n")
        self.assertEqual([], self.findings())


class SkippedTestRuleTest(GitRepositoryTest):
    def test_each_skip_or_focus_form_is_reported_in_a_test_file(self):
        lines = (
            "it" + ".skip('a')",
            "describe" + ".only('a')",
            "x" + "it('a')",
            "f" + "describe('a')",
            "@pytest.mark." + "skip",
            "@unittest." + "skip('later')",
            "t." + "Skip()",
            "#[" + "ignore]",
            "@" + "Disabled",
            "[" + "Ignore]",
        )
        self.write("tests/test_billing.py", "".join(f"{line}\n" for line in lines))
        self.assertEqual(
            [f"Skipped or focused test added: tests/test_billing.py:{number}"
             for number in range(1, len(lines) + 1)],
            self.findings())

    def test_method_calls_and_definitions_that_end_like_a_focused_test_pass(self):
        fit = "f" + "it("
        self.write("billing_model.py", f"model.{fit}features, totals)\n"
                                       f"    def {fit}self, features):\n"
                                       "self." + "f" + "test(totals)\n"
                                       f"${fit}totals)\n"
                                       f"profit_{fit}totals)\n"
                                       f"function {fit}totals) {{}}\n"
                                       f"fun {fit}totals: List<Int>) {{}}\n"
                                       f"func {fit}totals []int) {{}}\n"
                                       f"fn {fit}totals: &[i32]) {{}}\n")
        self.assertEqual([], self.findings())

    def test_the_check_reports_nothing_in_its_own_source(self):
        self.write("billing_check.py", SCRIPT.read_text(encoding="utf-8"))
        self.write("test_billing_check.py", Path(__file__).read_text(encoding="utf-8"))
        self.assertEqual([], self.findings())


class BaseTest(GitRepositoryTest):
    def commit_on_a_branch(self):
        self.git("switch", "-q", "-c", "feature")
        self.write("utils.py", "")
        self.commit()

    def test_default_base_is_the_merge_base_with_origin_head(self):
        self.clone()
        start = self.git("rev-parse", "--short", "HEAD")
        self.commit_on_a_branch()
        code, lines = self.check()
        self.assertEqual(f"Compared with: {start} (merge base with origin/HEAD)", lines[0])
        self.assertEqual(1, code, lines)

    def test_default_base_without_origin_head_is_head_and_says_so(self):
        self.commit_on_a_branch()
        code, lines = self.check()
        self.assertEqual(["Compared with: HEAD (HEAD; origin/HEAD not found)", CLEAN], lines)
        self.assertEqual(0, code)

    def test_default_base_without_a_merge_base_is_head_and_says_so(self):
        self.clone()
        self.git("switch", "-q", "--orphan", "unrelated")
        self.write("billing.py", "")
        self.commit()
        code, lines = self.check()
        self.assertEqual("Compared with: HEAD (HEAD; no merge base with origin/HEAD)", lines[0])
        self.assertEqual(0, code, lines)

    def test_no_ref_is_written(self):
        self.commit_on_a_branch()
        before = self.git("for-each-ref")
        self.check()
        self.assertEqual(before, self.git("for-each-ref"))

    def test_given_base_is_used_and_printed(self):
        self.commit_on_a_branch()
        code, lines = self.check("main")
        self.assertEqual("Compared with: main (given base)", lines[0])
        self.assertEqual(1, code, lines)

    def test_a_run_from_a_subfolder_checks_the_whole_repository(self):
        self.write("billing/invoice.py", "")
        self.write("utils.py", "")
        code, lines = self.check(cwd=self.root / "billing")
        self.assertEqual(1, code, lines)


class GitErrorTest(GitRepositoryTest):
    def assert_git_error(self, result):
        code, lines = result
        self.assertEqual(2, code, lines)
        self.assertTrue(lines[-1].startswith("Git failed: "), lines)

    def test_unknown_base_exits_2(self):
        self.assert_git_error(self.check("no-such-ref"))

    def test_base_that_looks_like_an_option_exits_2_and_writes_nothing(self):
        self.assert_git_error(self.check("--output=planted.txt"))
        self.assertFalse((self.root / "planted.txt").exists())

    def test_folder_outside_a_repository_exits_2(self):
        outside = self.base / "outside"
        outside.mkdir()
        with patch.dict(os.environ, GIT_CEILING_DIRECTORIES=str(self.base)):
            self.assert_git_error(self.check(cwd=outside))

    def test_more_than_one_argument_exits_2_with_the_usage(self):
        code, lines = self.check("main", "HEAD")
        self.assertEqual(2, code)
        self.assertTrue(lines[0].startswith("Usage: "), lines)

    def test_command_line_run_exits_with_the_code_of_the_check(self):
        self.write("utils.py", "")
        result = subprocess.run([sys.executable, str(SCRIPT)], cwd=self.root,
                                capture_output=True, text=True, check=False)
        self.assertEqual(1, result.returncode, result.stdout + result.stderr)


if __name__ == "__main__":
    unittest.main()
