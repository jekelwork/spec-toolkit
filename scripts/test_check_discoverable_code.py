"""Tests for check_discoverable_code.py (023 research D3 to D8, data-model.md).

Each test writes fixture modules into a temporary directory that stands in for a repository root
with a `scripts/` folder; nothing is imported or run and no network is used.
"""

import contextlib
import io
import os
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))

import check_discoverable_code  # noqa: E402
import gh_git  # noqa: E402

CLEAN_SOURCE = '"""A module."""\n'


def write_fixture_repo(files):
    """Write `files` (relative path to source text) into a new temporary repository root."""
    directory = tempfile.TemporaryDirectory()
    root = Path(directory.name)
    for relative_path, source in files.items():
        path = root / relative_path
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(source, encoding="utf-8")
    return directory, root


class FixtureRepoTestCase(unittest.TestCase):
    """Base class: `self.repo(files)` builds a fixture repository removed after the test."""

    def repo(self, files):
        """Write the fixture files and return the repository root."""
        directory, root = write_fixture_repo(files)
        self.addCleanup(directory.cleanup)
        return root

    def violations_of(self, rule, files):
        """Return the `(file, name)` pairs the rule reports for the fixture files."""
        root = self.repo(files)
        found = check_discoverable_code.collect_violations(root)
        return [(item.file, item.name) for item in found if item.rule == rule]


class CheckedFilesTest(FixtureRepoTestCase):
    """Which files the walk reads (research D3, FR-007)."""

    def test_reads_scripts_files_and_subfolders_but_not_tests_or_excluded_folders(self):
        root = self.repo({
            "scripts/alpha_tool.py": CLEAN_SOURCE,
            "scripts/sub/beta_tool.py": CLEAN_SOURCE,
            "scripts/test_alpha_tool.py": CLEAN_SOURCE,
            "scripts/sub/test_beta_tool.py": CLEAN_SOURCE,
            "scripts/langfuse_tracing_lib/gamma_tool.py": CLEAN_SOURCE,
            "scripts/__pycache__/delta_tool.py": CLEAN_SOURCE,
            "scripts/notes.txt": "not python",
        })

        found = check_discoverable_code.find_checked_files(root)

        self.assertEqual(found, ["scripts/alpha_tool.py", "scripts/sub/beta_tool.py"])

    def test_reads_nothing_outside_scripts(self):
        broken = "def broken(:\n"
        root = self.repo({
            "scripts/alpha_tool.py": CLEAN_SOURCE,
            "evals/broken_eval.py": broken,
            ".specify/broken_hook.py": broken,
            "scripts/test_broken_test.py": broken,
            "scripts/langfuse_tracing_lib/broken_lib.py": broken,
            "broken_root.py": broken,
        })

        found = check_discoverable_code.collect_violations(root)

        self.assertEqual(found, [])

    def test_three_test_helpers_are_checked_for_file_name_and_size(self):
        root = self.repo({
            "scripts/fake_github.py": CLEAN_SOURCE,
            "scripts/display_text_testing.py": CLEAN_SOURCE,
            "scripts/skill_text_helpers.py": CLEAN_SOURCE,
        })

        found = check_discoverable_code.find_checked_files(root)

        self.assertEqual(found, [
            "scripts/display_text_testing.py",
            "scripts/fake_github.py",
            "scripts/skill_text_helpers.py",
        ])

    def test_unparsable_file_is_a_usage_error_naming_the_file(self):
        root = self.repo({"scripts/broken_tool.py": "def broken(:\n"})

        with self.assertRaises(check_discoverable_code.UsageError) as caught:
            check_discoverable_code.collect_violations(root)

        message = str(caught.exception)
        self.assertTrue(message.startswith("Cannot parse scripts/broken_tool.py"), message)


class BareRoleFileTest(FixtureRepoTestCase):
    """The `bare-role-file` rule (research D4)."""

    def test_each_role_stem_fails_with_and_without_leading_underscores(self):
        stems = [
            "utils", "util", "helpers", "helper", "types", "config", "common", "misc",
            "handlers", "constants", "lib", "core", "base",
        ]
        files = {}
        for stem in stems:
            files[f"scripts/{stem}.py"] = CLEAN_SOURCE
            files[f"scripts/_{stem}.py"] = CLEAN_SOURCE
            files[f"scripts/sub/__{stem}.py"] = CLEAN_SOURCE

        failing = self.violations_of("bare-role-file", files)

        self.assertEqual(len(failing), 39)
        self.assertIn(("scripts/utils.py", "-"), failing)
        self.assertIn(("scripts/_base.py", "-"), failing)
        self.assertIn(("scripts/sub/__config.py", "-"), failing)

    def test_package_entry_points_and_domain_prefixed_stems_pass(self):
        files = {
            "scripts/__init__.py": CLEAN_SOURCE,
            "scripts/sub/__init__.py": CLEAN_SOURCE,
            "scripts/__main__.py": CLEAN_SOURCE,
            "scripts/skill_text_helpers.py": CLEAN_SOURCE,
            "scripts/billing_config.py": CLEAN_SOURCE,
        }

        failing = self.violations_of("bare-role-file", files)

        self.assertEqual(failing, [])

    def test_violation_carries_rule_file_dash_name_and_line_one(self):
        root = self.repo({"scripts/utils.py": CLEAN_SOURCE})

        found = check_discoverable_code.collect_violations(root)

        self.assertEqual(found, [
            check_discoverable_code.Violation(
                rule="bare-role-file", file="scripts/utils.py", name="-", line=1, detail=""),
        ])


COPIED_BODY = '''
def read_comments(path):
    """Read the comments."""
    lines = path.read_text().splitlines()
    comments = [line for line in lines if line.startswith("#")]
    return comments
'''


class DuplicateBodyTest(FixtureRepoTestCase):
    """The `duplicate-body` rule (research D5)."""

    def test_same_body_in_two_files_is_one_violation_per_site_naming_the_others(self):
        root = self.repo({
            "scripts/alpha_tool.py": COPIED_BODY,
            "scripts/beta_tool.py": COPIED_BODY,
        })

        found = check_discoverable_code.collect_violations(root)

        duplicates = [item for item in found if item.rule == "duplicate-body"]
        self.assertEqual([(item.file, item.name) for item in duplicates], [
            ("scripts/alpha_tool.py", "read_comments"),
            ("scripts/beta_tool.py", "read_comments"),
        ])
        self.assertEqual(duplicates[0].detail, "(also in scripts/beta_tool.py read_comments)")
        self.assertEqual(duplicates[1].detail, "(also in scripts/alpha_tool.py read_comments)")
        self.assertEqual(duplicates[0].line, 2)

    def test_renamed_function_with_a_different_docstring_still_counts_as_a_copy(self):
        renamed = COPIED_BODY.replace("read_comments", "load_comment_lines").replace(
            "Read the comments.", "Another description.")

        failing = self.violations_of("duplicate-body", {
            "scripts/alpha_tool.py": COPIED_BODY,
            "scripts/beta_tool.py": renamed,
        })

        self.assertEqual(failing, [
            ("scripts/alpha_tool.py", "read_comments"),
            ("scripts/beta_tool.py", "load_comment_lines"),
        ])

    def test_copied_methods_are_named_with_their_class(self):
        method_source = (
            "class Reader:\n"
            "    def read_comments(self, path):\n"
            "        lines = path.read_text().splitlines()\n"
            "        comments = [line for line in lines if line.startswith('#')]\n"
            "        return comments\n"
        )

        failing = self.violations_of("duplicate-body", {
            "scripts/alpha_tool.py": method_source,
            "scripts/beta_tool.py": method_source,
        })

        self.assertEqual(failing, [
            ("scripts/alpha_tool.py", "Reader.read_comments"),
            ("scripts/beta_tool.py", "Reader.read_comments"),
        ])

    def test_bodies_of_fewer_than_three_statements_pass(self):
        short_body = "def read_first(path):\n    lines = path.read_text()\n    return lines\n"

        failing = self.violations_of("duplicate-body", {
            "scripts/alpha_tool.py": short_body,
            "scripts/beta_tool.py": short_body,
        })

        self.assertEqual(failing, [])

    def test_a_docstring_does_not_count_toward_the_three_statements(self):
        two_statements = (
            'def read_first(path):\n    """Read."""\n    lines = path.read_text()\n'
            "    return lines\n"
        )

        failing = self.violations_of("duplicate-body", {
            "scripts/alpha_tool.py": two_statements,
            "scripts/beta_tool.py": two_statements,
        })

        self.assertEqual(failing, [])

    def test_equal_bodies_within_one_file_pass(self):
        second_copy = COPIED_BODY.replace("read_comments", "read_comments_again")

        failing = self.violations_of("duplicate-body", {
            "scripts/alpha_tool.py": COPIED_BODY + second_copy,
        })

        self.assertEqual(failing, [])

    def test_same_name_with_a_different_body_passes(self):
        different = COPIED_BODY.replace('startswith("#")', 'startswith(";")')

        failing = self.violations_of("duplicate-body", {
            "scripts/alpha_tool.py": COPIED_BODY,
            "scripts/beta_tool.py": different,
        })

        self.assertEqual(failing, [])

    def test_same_name_and_body_with_different_arguments_passes(self):
        different = COPIED_BODY.replace("(path)", "(path, extra)")

        failing = self.violations_of("duplicate-body", {
            "scripts/alpha_tool.py": COPIED_BODY,
            "scripts/beta_tool.py": different,
        })

        self.assertEqual(failing, [])

    def test_a_copy_in_a_test_helper_is_not_reported(self):
        failing = self.violations_of("duplicate-body", {
            "scripts/alpha_tool.py": COPIED_BODY,
            "scripts/fake_github.py": COPIED_BODY,
        })

        self.assertEqual(failing, [])


class MessageOpeningTest(FixtureRepoTestCase):
    """The `message-opening` rule (research D6, spec Edge Cases)."""

    def failing_messages(self, statement, context="def run(value, error):\n    {}\n"):
        """Return the `name` of each message-opening violation for one statement in a function."""
        source = context.format(statement)
        failing = self.violations_of("message-opening", {"scripts/alpha_tool.py": source})
        return [name for _, name in failing]

    def test_raise_with_a_string_literal_passes(self):
        self.assertEqual(self.failing_messages('raise ValueError("Bad value")'), [])

    def test_raise_with_an_f_string_opening_with_text_passes(self):
        self.assertEqual(self.failing_messages('raise ValueError(f"Bad value {value}")'), [])

    def test_raise_with_a_plus_chain_starting_with_a_literal_passes(self):
        self.assertEqual(self.failing_messages('raise ValueError("Bad value: " + value)'), [])

    def test_raise_with_an_f_string_opening_with_a_value_fails(self):
        failing = self.failing_messages('raise ValueError(f"{value}: broken")')

        self.assertEqual(failing, ["run: f'{value}: broken'"])

    def test_raise_with_an_f_string_opening_with_only_spaces_fails(self):
        failing = self.failing_messages('raise ValueError(f"  {value}")')

        self.assertEqual(failing, ["run: f'  {value}'"])

    def test_raise_with_str_of_an_error_fails(self):
        self.assertEqual(self.failing_messages("raise ValueError(str(error))"),
                         ["run: str(error)"])

    def test_raise_with_a_name_fails(self):
        self.assertEqual(self.failing_messages("raise ValueError(value)"), ["run: value"])

    def test_raise_with_an_attribute_fails(self):
        self.assertEqual(self.failing_messages("raise ValueError(error.args)"),
                         ["run: error.args"])

    def test_raise_with_a_call_fails(self):
        self.assertEqual(self.failing_messages("raise ValueError(describe(value))"),
                         ["run: describe(value)"])

    def test_raise_with_a_subscript_fails(self):
        self.assertEqual(self.failing_messages("raise ValueError(value[0])"), ["run: value[0]"])

    def test_raise_with_a_plus_chain_starting_with_a_value_fails(self):
        failing = self.failing_messages('raise ValueError(value + ": broken")')

        self.assertEqual(failing, ["run: value + ': broken'"])

    def test_raise_reads_the_message_keyword_when_there_is_no_positional_argument(self):
        failing = self.failing_messages("raise ValueError(message=value)")

        self.assertEqual(failing, ["run: value"])

    def test_a_plus_of_two_non_text_values_in_sys_exit_is_an_exit_code(self):
        context = "import sys\n\n\ndef run(code, value):\n    {}\n"

        self.assertEqual(self.failing_messages("sys.exit(code + 1)", context), [])
        self.assertEqual(self.failing_messages("sys.exit(code + value)", context), [])

    def test_a_plus_with_one_text_operand_in_sys_exit_is_a_message(self):
        context = "import sys\n\n\ndef run(value):\n    {}\n"

        self.assertEqual(self.failing_messages("sys.exit(value + ' failed')", context),
                         ["run: value + ' failed'"])

    def test_a_private_exception_class_is_checked_like_any_class(self):
        failing = self.failing_messages('raise _Refused(f"{value} broke")')

        self.assertEqual(failing, ["run: f'{value} broke'"])

    def test_a_private_factory_function_is_still_skipped(self):
        self.assertEqual(self.failing_messages("raise _make_error(value)"), [])

    def test_percent_formatting_of_a_literal_opening_passes(self):
        self.assertEqual(self.failing_messages('raise ValueError("Bad value %s" % value)'), [])

    def test_percent_formatting_that_opens_with_a_placeholder_fails(self):
        self.assertEqual(self.failing_messages('raise ValueError("%s is bad" % value)'),
                         ["run: '%s is bad' % value"])

    def test_format_call_on_a_literal_opening_passes(self):
        self.assertEqual(self.failing_messages('raise ValueError("Bad value {}".format(value))'),
                         [])

    def test_format_call_that_opens_with_a_placeholder_fails(self):
        self.assertEqual(self.failing_messages('raise ValueError("{} is bad".format(value))'),
                         ["run: '{} is bad'.format(value)"])

    def test_a_later_non_text_argument_is_ignored(self):
        self.assertEqual(self.failing_messages('raise ValueError("Bad value", value)'), [])

    def test_raise_without_a_message_is_skipped(self):
        context = (
            "def run(error):\n    try:\n        pass\n    except OSError as error:\n        {}\n")
        self.assertEqual(self.failing_messages("raise", context), [])
        self.assertEqual(self.failing_messages("raise error", context), [])
        self.assertEqual(self.failing_messages("raise ValueError() from error", context), [])
        self.assertEqual(self.failing_messages("raise ValueError", context), [])

    def test_sys_exit_with_text_that_does_not_open_with_a_literal_fails(self):
        context = "import sys\n\n\ndef run(value, error):\n    {}\n"

        self.assertEqual(self.failing_messages("sys.exit(str(error))", context),
                         ["run: str(error)"])
        self.assertEqual(self.failing_messages('sys.exit(f"{value} failed")', context),
                         ["run: f'{value} failed'"])
        self.assertEqual(self.failing_messages('sys.exit(value + " failed")', context),
                         ["run: value + ' failed'"])

    def test_sys_exit_with_a_literal_opening_passes(self):
        context = "import sys\n\n\ndef run(value):\n    {}\n"

        self.assertEqual(self.failing_messages('sys.exit("Stopped")', context), [])
        self.assertEqual(self.failing_messages('sys.exit(f"Stopped {value}")', context), [])
        self.assertEqual(self.failing_messages('sys.exit("Stopped: " + str(value))', context), [])

    def test_sys_exit_with_a_code_is_skipped(self):
        context = "import sys\n\n\ndef run(code):\n    {}\n"

        self.assertEqual(self.failing_messages("sys.exit(main())", context), [])
        self.assertEqual(self.failing_messages("sys.exit(1)", context), [])
        self.assertEqual(self.failing_messages("sys.exit(code)", context), [])
        self.assertEqual(self.failing_messages("sys.exit()", context), [])

    def test_raise_system_exit_follows_the_sys_exit_rule(self):
        context = "def run(code, error):\n    {}\n"

        self.assertEqual(self.failing_messages("raise SystemExit(str(error))", context),
                         ["run: str(error)"])
        self.assertEqual(self.failing_messages("raise SystemExit(code)", context), [])
        self.assertEqual(self.failing_messages('raise SystemExit("Stopped")', context), [])

    def test_key_is_the_qualified_function_name_and_survives_moved_lines(self):
        source = (
            "class Runner:\n"
            "    def run(self, value):\n"
            "        raise ValueError(value)\n"
        )
        moved = "# a new comment\n# and another\n" + source

        before = self.violations_of("message-opening", {"scripts/alpha_tool.py": source})
        after = self.violations_of("message-opening", {"scripts/alpha_tool.py": moved})

        self.assertEqual(before, [("scripts/alpha_tool.py", "Runner.run: value")])
        self.assertEqual(after, before)

    def test_violation_line_is_the_line_of_the_raise(self):
        source = "def run(value):\n    raise ValueError(value)\n"
        root = self.repo({"scripts/alpha_tool.py": source})

        found = check_discoverable_code.collect_violations(root)

        self.assertEqual([item.line for item in found], [2])

    def test_raise_outside_a_function_is_named_module(self):
        failing = self.violations_of(
            "message-opening", {"scripts/alpha_tool.py": "raise ValueError(VALUE)\n"})

        self.assertEqual(failing, [("scripts/alpha_tool.py", "<module>: VALUE")])

    def test_message_source_is_cut_to_eighty_characters(self):
        long_name = "value_" + "x" * 100

        failing = self.failing_messages(f"raise ValueError({long_name})")

        self.assertEqual(failing, ["run: " + long_name[:80]])

    def test_the_cut_source_never_ends_in_whitespace(self):
        spaced = "x" * 79 + " + 'tail'"

        failing = self.failing_messages(f"raise ValueError({spaced})")

        self.assertEqual(failing, ["run: " + "x" * 79])

    def test_raise_of_a_factory_function_call_is_skipped(self):
        self.assertEqual(self.failing_messages("raise make_error(value)"), [])
        self.assertEqual(self.failing_messages("raise errors.make_error(value)"), [])

    def test_raise_of_a_class_in_a_module_still_fails(self):
        self.assertEqual(self.failing_messages("raise errors.MakeError(value)"),
                         ["run: value"])

    def test_a_conditional_message_passes_when_both_branches_pass(self):
        statement = 'raise ValueError("Bad value" if value else f"Missing {error}")'

        self.assertEqual(self.failing_messages(statement), [])

    def test_a_conditional_message_fails_when_one_branch_fails(self):
        statement = 'raise ValueError("Bad value" if value else error)'

        self.assertEqual(self.failing_messages(statement),
                         ["run: 'Bad value' if value else error"])

    def test_the_message_is_the_first_plainly_text_positional_argument(self):
        statement = 'raise ArgumentError(value, f"invalid choice {error}")'

        self.assertEqual(self.failing_messages(statement), [])

    def test_a_str_call_or_a_join_on_a_literal_is_plainly_text_when_picking_the_argument(self):
        self.assertEqual(self.failing_messages("raise StepFailed(value, str(error))"),
                         ["run: str(error)"])
        self.assertEqual(self.failing_messages("raise StepFailed(value, '\\n'.join(error))"),
                         ["run: '\\n'.join(error)"])

    def test_without_a_plainly_text_argument_the_first_positional_argument_is_the_message(self):
        self.assertEqual(self.failing_messages("raise StepFailed(CHANGED, EXIT_CHANGED)"),
                         ["run: CHANGED"])

    def test_a_test_helper_is_not_checked_for_messages(self):
        failing = self.violations_of("message-opening", {
            "scripts/fake_github.py": "def run(value):\n    raise ValueError(value)\n",
        })

        self.assertEqual(failing, [])


ONE_WORD_FUNCTION = 'def run():\n    """Run the tool."""\n'


class ImportedNameTest(FixtureRepoTestCase):
    """The module index and the `imported-name` rule (research D7, FR-005a)."""

    def imported_findings(self, files):
        """Return `(file, name, detail)` for each imported-name violation in the fixture."""
        root = self.repo(files)
        found = check_discoverable_code.collect_violations(root)
        return [(item.file, item.name, item.detail) for item in found
                if item.rule == "imported-name"]

    def test_one_word_name_imported_with_from_import_fails_naming_one_importer(self):
        findings = self.imported_findings({
            "scripts/alpha_tool.py": ONE_WORD_FUNCTION,
            "scripts/beta_tool.py": "from alpha_tool import run\n",
            "scripts/gamma_tool.py": "from alpha_tool import run\n",
        })

        self.assertEqual(findings, [
            ("scripts/alpha_tool.py", "run", "(imported by scripts/beta_tool.py): one word"),
        ])

    def test_one_word_name_used_as_module_attribute_after_import_fails(self):
        findings = self.imported_findings({
            "scripts/alpha_tool.py": ONE_WORD_FUNCTION,
            "scripts/beta_tool.py": "import alpha_tool\n\nalpha_tool.run()\n",
        })

        self.assertEqual([name for _, name, _ in findings], ["run"])

    def test_import_alias_is_followed_to_the_module(self):
        findings = self.imported_findings({
            "scripts/alpha_tool.py": ONE_WORD_FUNCTION,
            "scripts/beta_tool.py": "import alpha_tool as alpha\n\nalpha.run()\n",
        })

        self.assertEqual([name for _, name, _ in findings], ["run"])

    def test_a_module_attribute_used_without_importing_the_module_does_not_count(self):
        findings = self.imported_findings({
            "scripts/alpha_tool.py": ONE_WORD_FUNCTION,
            "scripts/beta_tool.py": "alpha_tool.run()\n",
        })

        self.assertEqual(findings, [])

    def test_a_module_level_module_from_spec_binding_counts_as_an_import(self):
        findings = self.imported_findings({
            "scripts/alpha_tool.py": ONE_WORD_FUNCTION,
            "scripts/beta_tool.py": (
                "import importlib.util\n\n"
                'spec = importlib.util.spec_from_file_location("alpha_tool", "alpha_tool.py")\n'
                "alpha = importlib.util.module_from_spec(spec)\n"
                "alpha.run()\n"
            ),
        })

        self.assertEqual([name for _, name, _ in findings], ["run"])

    def test_an_in_function_import_module_binding_counts_as_an_import(self):
        findings = self.imported_findings({
            "scripts/alpha_tool.py": ONE_WORD_FUNCTION,
            "scripts/beta_tool.py": (
                "import importlib\n\n\n"
                "def use_alpha():\n"
                '    alpha = importlib.import_module("alpha_tool")\n'
                "    return alpha.run()\n"
            ),
        })

        self.assertEqual([name for _, name, _ in findings], ["run"])

    def test_an_in_function_binding_does_not_leak_to_other_functions(self):
        findings = self.imported_findings({
            "scripts/alpha_tool.py": ONE_WORD_FUNCTION,
            "scripts/beta_tool.py": (
                "import importlib\n\n\n"
                "def bind_alpha():\n"
                '    alpha = importlib.import_module("alpha_tool")\n'
                "    return alpha\n\n\n"
                "def use_other(alpha):\n"
                "    return alpha.run()\n"
            ),
        })

        self.assertEqual(findings, [])

    def test_a_same_file_loader_function_with_a_literal_file_name_binds_its_module(self):
        findings = self.imported_findings({
            "scripts/alpha_tool.py": ONE_WORD_FUNCTION,
            "scripts/beta_tool.py": (
                "import importlib.util\nfrom pathlib import Path\n\n\n"
                "def load_alpha():\n"
                '    """Load the alpha tool."""\n'
                "    spec = importlib.util.spec_from_file_location(\n"
                '        "alpha_tool", Path(__file__).with_name("alpha_tool.py"))\n'
                "    module = importlib.util.module_from_spec(spec)\n"
                "    spec.loader.exec_module(module)\n"
                "    return module\n\n\n"
                "alpha = load_alpha()\n"
                "alpha.run()\n"
            ),
        })

        self.assertEqual([name for _, name, _ in findings], ["run"])

    def test_a_hyphenated_file_is_found_by_its_stem(self):
        findings = self.imported_findings({
            "scripts/alpha-tool.py": ONE_WORD_FUNCTION,
            "scripts/beta_tool.py": (
                "import importlib.util\n\n"
                'spec = importlib.util.spec_from_file_location("alpha_tool", "alpha-tool.py")\n'
                "alpha = importlib.util.module_from_spec(spec)\n"
                "alpha.run()\n"
            ),
        })

        self.assertEqual([file for file, _, _ in findings], ["scripts/alpha-tool.py"])

    def loader_module_source(self):
        """Return a module that loads `alpha_tool` into the module-level binding `sync`."""
        return (
            "import importlib.util\n\n\n"
            "def load_sync():\n"
            "    spec = importlib.util.spec_from_file_location(\n"
            '        "alpha_tool", "alpha_tool.py")\n'
            "    return importlib.util.module_from_spec(spec)\n\n\n"
            "sync = load_sync()\n"
        )

    def test_another_modules_binding_bound_locally_counts_as_an_import(self):
        findings = self.imported_findings({
            "scripts/alpha_tool.py": ONE_WORD_FUNCTION,
            "scripts/board_tool.py": self.loader_module_source(),
            "scripts/beta_tool.py": (
                "import board_tool\n\nsync = board_tool.sync\nsync.run()\n"),
        })

        self.assertEqual([(file, name) for file, name, _ in findings],
                         [("scripts/alpha_tool.py", "run")])

    def test_another_modules_binding_used_in_a_chain_counts_as_an_import(self):
        findings = self.imported_findings({
            "scripts/alpha_tool.py": ONE_WORD_FUNCTION,
            "scripts/board_tool.py": self.loader_module_source(),
            "scripts/beta_tool.py": "import board_tool\n\nboard_tool.sync.run()\n",
        })

        self.assertEqual([(file, name) for file, name, _ in findings],
                         [("scripts/alpha_tool.py", "run")])

    def test_a_function_without_a_docstring_fails_even_with_two_words(self):
        findings = self.imported_findings({
            "scripts/alpha_tool.py": "def run_tool():\n    return 1\n",
            "scripts/beta_tool.py": "from alpha_tool import run_tool\n",
        })

        self.assertEqual(findings, [
            ("scripts/alpha_tool.py", "run_tool",
             "(imported by scripts/beta_tool.py): no docstring"),
        ])

    def test_a_class_without_a_docstring_fails_and_one_with_a_docstring_passes(self):
        findings = self.imported_findings({
            "scripts/alpha_tool.py": (
                "class BareThing:\n    pass\n\n\n"
                'class DocumentedThing:\n    """A documented thing."""\n'),
            "scripts/beta_tool.py": "from alpha_tool import BareThing, DocumentedThing\n",
        })

        self.assertEqual([name for _, name, _ in findings], ["BareThing"])

    def test_a_one_word_class_fails_for_its_name(self):
        findings = self.imported_findings({
            "scripts/alpha_tool.py": 'class Refused:\n    """Raised when refused."""\n',
            "scripts/beta_tool.py": "from alpha_tool import Refused\n",
        })

        self.assertEqual([detail for _, _, detail in findings],
                         ["(imported by scripts/beta_tool.py): one word"])

    def test_a_name_with_a_missing_docstring_and_one_word_reports_both(self):
        findings = self.imported_findings({
            "scripts/alpha_tool.py": "def run():\n    return 1\n",
            "scripts/beta_tool.py": "from alpha_tool import run\n",
        })

        self.assertEqual([detail for _, _, detail in findings],
                         ["(imported by scripts/beta_tool.py): one word, no docstring"])

    def test_one_name_bound_to_two_modules_in_one_scope_still_finishes(self):
        files = {
            "scripts/alpha_tool.py": ONE_WORD_FUNCTION,
            "scripts/beta_tool.py": ONE_WORD_FUNCTION,
            "scripts/gamma_tool.py": (
                "import importlib\n\n"
                "if FLAG:\n"
                '    impl = importlib.import_module("alpha_tool")\n'
                "else:\n"
                '    impl = importlib.import_module("beta_tool")\n'
                "impl.run()\n\n\n"
                "def use(flag):\n"
                "    if flag:\n"
                '        local = importlib.import_module("alpha_tool")\n'
                "    else:\n"
                '        local = importlib.import_module("beta_tool")\n'
                "    return local.run()\n"
            ),
        }
        root = self.repo(files)
        finished = []
        worker = threading.Thread(
            target=lambda: finished.append(check_discoverable_code.collect_violations(root)),
            daemon=True)

        worker.start()
        worker.join(timeout=5)

        self.assertFalse(worker.is_alive(), "collect_violations did not finish within 5 seconds")

    def test_an_acronym_followed_by_a_word_is_two_words(self):
        findings = self.imported_findings({
            "scripts/alpha_tool.py": 'class HTTPError:\n    """An error."""\n',
            "scripts/beta_tool.py": "from alpha_tool import HTTPError\n",
        })

        self.assertEqual(findings, [])

    def test_a_two_word_documented_function_passes(self):
        findings = self.imported_findings({
            "scripts/alpha_tool.py": 'def run_tool():\n    """Run the tool."""\n',
            "scripts/beta_tool.py": "from alpha_tool import run_tool\n",
        })

        self.assertEqual(findings, [])

    def test_words_split_on_underscores_and_case_changes_and_leading_underscores_are_ignored(self):
        findings = self.imported_findings({
            "scripts/alpha_tool.py": (
                'def _hidden():\n    """Doc."""\n\n\n'
                'def _hidden_tool():\n    """Doc."""\n\n\n'
                'class RunTool:\n    """Doc."""\n'),
            "scripts/beta_tool.py": (
                "from alpha_tool import _hidden, _hidden_tool, RunTool\n"),
        })

        self.assertEqual([name for _, name, _ in findings], ["_hidden"])

    def test_dunder_names_are_skipped(self):
        findings = self.imported_findings({
            "scripts/alpha_tool.py": "__all__ = []\n\n\ndef __getattr__(name):\n    return name\n",
            "scripts/beta_tool.py": "from alpha_tool import __all__, __getattr__\n",
        })

        self.assertEqual(findings, [])

    def test_a_one_word_constant_fails_and_a_two_word_constant_needs_no_docstring(self):
        findings = self.imported_findings({
            "scripts/alpha_tool.py": "OK = 0\nHEADING_TEXT = 'Heading'\nlower = 1\n",
            "scripts/beta_tool.py": "from alpha_tool import OK, HEADING_TEXT, lower\n",
        })

        self.assertEqual(findings, [
            ("scripts/alpha_tool.py", "OK", "(imported by scripts/beta_tool.py): one word"),
        ])

    def test_an_annotated_constant_is_a_constant(self):
        findings = self.imported_findings({
            "scripts/alpha_tool.py": "OK: int = 0\n",
            "scripts/beta_tool.py": "from alpha_tool import OK\n",
        })

        self.assertEqual([name for _, name, _ in findings], ["OK"])

    def test_a_name_imported_only_by_a_test_passes(self):
        findings = self.imported_findings({
            "scripts/alpha_tool.py": ONE_WORD_FUNCTION,
            "scripts/test_alpha_tool.py": "from alpha_tool import run\n",
        })

        self.assertEqual(findings, [])

    def test_a_name_imported_only_by_a_test_helper_passes(self):
        findings = self.imported_findings({
            "scripts/alpha_tool.py": ONE_WORD_FUNCTION,
            "scripts/fake_github.py": "from alpha_tool import run\n",
            "scripts/display_text_testing.py": "from alpha_tool import run\n",
            "scripts/skill_text_helpers.py": "from alpha_tool import run\n",
        })

        self.assertEqual(findings, [])

    def test_names_defined_in_a_test_helper_are_not_reported(self):
        findings = self.imported_findings({
            "scripts/fake_github.py": ONE_WORD_FUNCTION,
            "scripts/beta_tool.py": "from fake_github import run\n",
        })

        self.assertEqual(findings, [])

    def test_a_name_nobody_imports_passes(self):
        findings = self.imported_findings({"scripts/alpha_tool.py": ONE_WORD_FUNCTION})

        self.assertEqual(findings, [])

    def test_importing_a_name_from_a_module_outside_scripts_passes(self):
        findings = self.imported_findings({
            "scripts/alpha_tool.py": "from pathlib import Path\n",
            "scripts/beta_tool.py": "import json\n\njson.dumps({})\n",
        })

        self.assertEqual(findings, [])

    def test_violation_line_is_the_definition_line(self):
        root = self.repo({
            "scripts/alpha_tool.py": "X_VALUE = 1\n\n\n" + ONE_WORD_FUNCTION,
            "scripts/beta_tool.py": "from alpha_tool import run\n",
        })

        found = check_discoverable_code.collect_violations(root)

        self.assertEqual([item.line for item in found], [4])


def source_of_lines(count):
    """Return Python source of exactly `count` lines (comment lines)."""
    return "# line\n" * count


class ModuleSizeTest(FixtureRepoTestCase):
    """The `module-size` rule (research D8)."""

    def size_findings(self, files):
        """Return `(file, name, detail)` for each module-size violation in the fixture."""
        root = self.repo(files)
        found = check_discoverable_code.collect_violations(root)
        return [(item.file, item.name, item.detail) for item in found
                if item.rule == "module-size"]

    def test_a_file_of_801_lines_fails_with_its_size_and_the_limit(self):
        findings = self.size_findings({"scripts/alpha_tool.py": source_of_lines(801)})

        self.assertEqual(findings, [("scripts/alpha_tool.py", "-", "has 801 lines (limit 800)")])

    def test_a_file_of_800_lines_passes(self):
        findings = self.size_findings({"scripts/alpha_tool.py": source_of_lines(800)})

        self.assertEqual(findings, [])

    def test_lines_are_counted_with_splitlines_so_a_missing_final_newline_does_not_add_one(self):
        source = source_of_lines(799) + "# last line without a newline"

        findings = self.size_findings({"scripts/alpha_tool.py": source})

        self.assertEqual(findings, [])

    def test_the_three_test_helpers_are_checked_for_size(self):
        findings = self.size_findings({
            "scripts/fake_github.py": source_of_lines(801),
            "scripts/display_text_testing.py": source_of_lines(801),
            "scripts/skill_text_helpers.py": source_of_lines(801),
        })

        self.assertEqual([file for file, _, _ in findings], [
            "scripts/display_text_testing.py",
            "scripts/fake_github.py",
            "scripts/skill_text_helpers.py",
        ])

    def test_a_long_test_module_is_not_checked(self):
        findings = self.size_findings({"scripts/test_alpha_tool.py": source_of_lines(900)})

        self.assertEqual(findings, [])


BASELINE_PATH = "scripts/discoverable_code_baseline.txt"
BASELINE_HEADER = (
    "# Known discoverable-code violations. Only shrinks: fix an entry, then run --prune-baseline.")
FIX_COMMAND = "python3 scripts/check_discoverable_code.py"


def run_main(root, *argv):
    """Run the command line on `root` and return `(exit code, stdout, stderr)`."""
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = check_discoverable_code.main(list(argv), root=root)
    return code, out.getvalue(), err.getvalue()


def baseline_text(*entries):
    """Return a baseline file body: the header and each `(rule, file, name)` as a tab line."""
    return "\n".join([BASELINE_HEADER, *("\t".join(entry) for entry in entries)]) + "\n"


class BaselineTestCase(FixtureRepoTestCase):
    """Base class with `check(files, *entries)` for runs without the base comparison."""

    def check(self, files, *entries, baseline=None):
        """Write the fixture and a baseline of `entries`; return `(exit code, output lines)`."""
        text = baseline if baseline is not None else baseline_text(*entries)
        root = self.repo({**files, BASELINE_PATH: text})
        return check_discoverable_code.run_check(root, compare_base=False)


class CheckOutputTest(BaselineTestCase):
    """Matching, problem lines and the summary (contract "Check", data-model.md)."""

    def test_a_violation_in_the_baseline_is_known_and_the_run_is_ok(self):
        code, lines = self.check(
            {"scripts/utils.py": CLEAN_SOURCE}, ("bare-role-file", "scripts/utils.py", "-"))

        self.assertEqual(code, 0)
        self.assertEqual(lines, ["Discoverable code: ok (1 known in the baseline)"])

    def test_comments_and_blank_lines_in_the_baseline_are_ignored(self):
        text = BASELINE_HEADER + "\n# another comment\n\nbare-role-file\tscripts/utils.py\t-\n"

        code, lines = self.check({"scripts/utils.py": CLEAN_SOURCE}, baseline=text)

        self.assertEqual((code, lines), (0, ["Discoverable code: ok (1 known in the baseline)"]))

    def test_an_entry_matches_on_rule_file_and_name_never_on_the_line(self):
        source = "\n" * 40 + "def run(value):\n    raise ValueError(value)\n"

        code, lines = self.check(
            {"scripts/alpha_tool.py": source},
            ("message-opening", "scripts/alpha_tool.py", "run: value"))

        self.assertEqual((code, lines), (0, ["Discoverable code: ok (1 known in the baseline)"]))

    def test_two_raises_with_the_same_key_are_one_violation(self):
        source = ("def run(value):\n    if value:\n        raise ValueError(value)\n"
                  "    raise ValueError(value)\n")

        code, lines = self.check(
            {"scripts/alpha_tool.py": source},
            ("message-opening", "scripts/alpha_tool.py", "run: value"))

        self.assertEqual((code, lines), (0, ["Discoverable code: ok (1 known in the baseline)"]))

    def test_a_bare_role_file_without_an_entry_is_new(self):
        code, lines = self.check({"scripts/utils.py": CLEAN_SOURCE})

        self.assertEqual(code, 1)
        self.assertEqual(lines, [
            "Bare-role file name: scripts/utils.py; Prefix the file name with its domain, "
            "for example `billing_config.py`",
            "Discoverable code: 1 new, 0 stale, 0 added",
        ])

    def test_a_duplicate_body_prints_the_other_copies(self):
        _, lines = self.check({
            "scripts/alpha_tool.py": COPIED_BODY, "scripts/beta_tool.py": COPIED_BODY})

        self.assertEqual(lines[0],
                         "Duplicate function body: scripts/alpha_tool.py read_comments "
                         "(also in scripts/beta_tool.py read_comments); "
                         "Keep one definition in one module and import it from the others")

    def test_a_message_without_literal_opening_prints_file_line_function_and_source(self):
        _, lines = self.check(
            {"scripts/alpha_tool.py": "def run(value):\n    raise ValueError(value)\n"})

        self.assertEqual(lines[0],
                         "Error message without literal opening: scripts/alpha_tool.py:2 "
                         "in run: value; "
                         "Start the message with fixed text that greps back to this line")

    def test_a_generic_imported_name_prints_the_importer_and_the_reason(self):
        _, lines = self.check({
            "scripts/alpha_tool.py": ONE_WORD_FUNCTION,
            "scripts/beta_tool.py": "from alpha_tool import run\n"})

        self.assertEqual(lines[0],
                         "Imported name too generic: scripts/alpha_tool.py run "
                         "(imported by scripts/beta_tool.py): one word; "
                         "Use at least two words; give a function or class a one-line docstring")

    def test_a_long_module_prints_its_size_and_the_limit(self):
        _, lines = self.check({"scripts/alpha_tool.py": source_of_lines(801)})

        self.assertEqual(lines[0],
                         "Module too long: scripts/alpha_tool.py has 801 lines (limit 800); "
                         "Split the module by concept until each part is 800 lines or shorter")

    def test_an_entry_without_a_violation_is_stale(self):
        code, lines = self.check(
            {"scripts/alpha_tool.py": CLEAN_SOURCE},
            ("imported-name", "scripts/alpha_tool.py", "run"))

        self.assertEqual(code, 1)
        self.assertEqual(lines, [
            f"Stale baseline entry: imported-name scripts/alpha_tool.py run; "
            f"run {FIX_COMMAND} --prune-baseline",
            "Discoverable code: 0 new, 1 stale, 0 added",
        ])

    def test_a_module_size_entry_is_stale_once_the_module_is_800_lines_or_shorter(self):
        code, lines = self.check(
            {"scripts/alpha_tool.py": source_of_lines(800)},
            ("module-size", "scripts/alpha_tool.py", "-"))

        self.assertEqual(code, 1)
        self.assertTrue(
            lines[0].startswith("Stale baseline entry: module-size scripts/alpha_tool.py -;"))

    def test_a_listed_module_may_change_size_while_it_stays_over_the_limit(self):
        code, _ = self.check(
            {"scripts/alpha_tool.py": source_of_lines(900)},
            ("module-size", "scripts/alpha_tool.py", "-"))

        self.assertEqual(code, 0)

    def test_new_and_stale_problems_are_counted_in_one_summary(self):
        _, lines = self.check(
            {"scripts/utils.py": CLEAN_SOURCE},
            ("module-size", "scripts/alpha_tool.py", "-"))

        self.assertEqual(lines[-1], "Discoverable code: 1 new, 1 stale, 0 added")

    def test_a_missing_baseline_is_a_usage_error_with_a_hint_to_init(self):
        root = self.repo({"scripts/alpha_tool.py": CLEAN_SOURCE})

        with self.assertRaises(check_discoverable_code.UsageError) as caught:
            check_discoverable_code.run_check(root, compare_base=False)

        self.assertEqual(
            str(caught.exception),
            f"Baseline not found: {BASELINE_PATH}; run {FIX_COMMAND} --init-baseline")

    def test_a_baseline_line_without_three_fields_is_a_usage_error_naming_the_line(self):
        root = self.repo({BASELINE_PATH: BASELINE_HEADER + "\nbare-role-file\tscripts/utils.py\n"})

        with self.assertRaises(check_discoverable_code.UsageError) as caught:
            check_discoverable_code.run_check(root, compare_base=False)

        self.assertTrue(
            str(caught.exception).startswith(f"Cannot read baseline {BASELINE_PATH}: line 2"))

    def test_the_check_writes_nothing(self):
        root = self.repo({
            "scripts/utils.py": CLEAN_SOURCE,
            BASELINE_PATH: baseline_text(("module-size", "scripts/gone_tool.py", "-")),
        })
        before = sorted((path.as_posix(), path.read_bytes())
                        for path in root.rglob("*") if path.is_file())

        check_discoverable_code.run_check(root, compare_base=False)

        after = sorted((path.as_posix(), path.read_bytes())
                       for path in root.rglob("*") if path.is_file())
        self.assertEqual(before, after)


class InitBaselineTest(FixtureRepoTestCase):
    """`--init-baseline` and the usage errors (contract "`--init-baseline`")."""

    def test_init_writes_every_violation_sorted_under_the_header_and_exits_0(self):
        root = self.repo({
            "scripts/utils.py": CLEAN_SOURCE,
            "scripts/alpha_tool.py": source_of_lines(801),
            "scripts/beta_tool.py": "def run(value):\n    raise ValueError(value)\n",
        })

        code, out, _ = run_main(root, "--init-baseline")

        self.assertEqual(code, 0)
        self.assertEqual((root / BASELINE_PATH).read_text(encoding="utf-8"), (
            BASELINE_HEADER + "\n"
            "bare-role-file\tscripts/utils.py\t-\n"
            "message-opening\tscripts/beta_tool.py\trun: value\n"
            "module-size\tscripts/alpha_tool.py\t-\n"))
        self.assertEqual(out, f"Baseline written: {BASELINE_PATH} (3 entries)\n")

    def test_a_baseline_written_by_init_makes_the_next_check_pass(self):
        root = self.repo({"scripts/utils.py": CLEAN_SOURCE})
        run_main(root, "--init-baseline")

        result = check_discoverable_code.run_check(root, compare_base=False)

        self.assertEqual(result, (0, ["Discoverable code: ok (1 known in the baseline)"]))

    def test_init_refuses_when_the_baseline_exists_and_leaves_it_unchanged(self):
        root = self.repo({"scripts/utils.py": CLEAN_SOURCE, BASELINE_PATH: "# mine\n"})

        code, out, err = run_main(root, "--init-baseline")

        self.assertEqual(code, 2)
        self.assertEqual(err, f"Baseline already exists: {BASELINE_PATH}\n")
        self.assertEqual((root / BASELINE_PATH).read_text(encoding="utf-8"), "# mine\n")

    def test_init_with_prune_is_a_usage_error(self):
        root = self.repo({"scripts/alpha_tool.py": CLEAN_SOURCE})

        code, _, err = run_main(root, "--init-baseline", "--prune-baseline")

        self.assertEqual(code, 2)
        self.assertTrue(err.startswith("Usage error: --init-baseline and --prune-baseline"), err)
        self.assertFalse((root / BASELINE_PATH).exists())

    def test_init_with_a_base_ref_is_a_usage_error(self):
        root = self.repo({"scripts/alpha_tool.py": CLEAN_SOURCE})

        code, _, err = run_main(root, "--init-baseline", "--base-ref", "origin/main")

        self.assertEqual(code, 2)
        self.assertTrue(
            err.startswith("Usage error: --init-baseline and --prune-baseline do not take "
                           "--base-ref"), err)

    def test_an_unknown_argument_is_a_usage_error(self):
        root = self.repo({"scripts/alpha_tool.py": CLEAN_SOURCE})

        code, _, err = run_main(root, "--frobnicate")

        self.assertEqual(code, 2)
        self.assertTrue(err.startswith("Usage error: unknown argument --frobnicate"), err)

    def test_a_usage_error_is_followed_by_the_four_invocations_on_stderr(self):
        root = self.repo({"scripts/alpha_tool.py": CLEAN_SOURCE})

        _, _, err = run_main(root, "--frobnicate")

        lines = err.splitlines()
        self.assertEqual(lines[0], "Usage error: unknown argument --frobnicate")
        self.assertEqual(len(lines), 5)
        self.assertTrue(lines[1].startswith(f"{FIX_COMMAND}  "))
        self.assertIn("--base-ref <ref>", lines[2])
        self.assertIn("--init-baseline", lines[3])
        self.assertIn("--prune-baseline", lines[4])

    def test_help_prints_the_four_invocations_on_stdout_and_exits_0(self):
        root = self.repo({"scripts/alpha_tool.py": CLEAN_SOURCE})

        long_code, long_out, long_err = run_main(root, "--help")
        short_code, short_out, _ = run_main(root, "-h")

        self.assertEqual((long_code, short_code), (0, 0))
        self.assertEqual(long_err, "")
        self.assertEqual(len(long_out.splitlines()), 4)
        self.assertEqual(short_out, long_out)

    def test_a_base_ref_without_a_value_is_a_usage_error(self):
        root = self.repo({"scripts/alpha_tool.py": CLEAN_SOURCE})

        code, _, err = run_main(root, "--base-ref")

        self.assertEqual(code, 2)
        self.assertTrue(err.startswith("Usage error: --base-ref needs a value"), err)

    def test_an_unparsable_file_exits_2_naming_the_file(self):
        root = self.repo({"scripts/broken_tool.py": "def broken(:\n"})

        code, _, err = run_main(root, "--init-baseline")

        self.assertEqual(code, 2)
        self.assertTrue(err.startswith("Cannot parse scripts/broken_tool.py"), err)


UTILS_ENTRY = ("bare-role-file", "scripts/utils.py", "-")
MISC_ENTRY = ("bare-role-file", "scripts/misc.py", "-")
RENAMABLE_SOURCE = '"""A module with enough text for Git to see a rename."""\n' * 5


def isolated_git_environment():
    """Return `os.environ` without `GIT_*` variables, plus no user or system Git config."""
    environment = {key: value for key, value in os.environ.items() if not key.startswith("GIT_")}
    environment.update({
        "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1",
        "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.com",
        "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.com",
    })
    return environment


class IsolatedGitEnvironmentTest(unittest.TestCase):
    """The Git fixtures must not see the caller's repository or Git configuration."""

    def test_inherited_git_variables_are_removed_and_config_files_are_disabled(self):
        inherited = {"GIT_DIR": "/nonexistent/.git", "GIT_INDEX_FILE": "/nonexistent/index",
                     "GIT_WORK_TREE": "/nonexistent", "GIT_CONFIG_GLOBAL": "/nonexistent/config"}

        with patch.dict(os.environ, inherited):
            environment = isolated_git_environment()

        self.assertNotIn("GIT_DIR", environment)
        self.assertNotIn("GIT_INDEX_FILE", environment)
        self.assertNotIn("GIT_WORK_TREE", environment)
        self.assertEqual(environment["GIT_CONFIG_GLOBAL"], os.devnull)
        self.assertEqual(environment["GIT_CONFIG_NOSYSTEM"], "1")


class GitBaseTestCase(unittest.TestCase):
    """Base class: a temporary Git repository whose `origin/main` is set with `update-ref`."""

    def setUp(self):
        # The module under test inherits `os.environ`, so isolate it for the whole test.
        isolated = patch.dict(os.environ, isolated_git_environment(), clear=True)
        isolated.start()
        self.addCleanup(isolated.stop)
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.git("init", "--quiet", "--initial-branch", "main")

    def git(self, *args):
        """Run Git in the fixture repository and return its output."""
        result = subprocess.run(
            ["git", "-C", str(self.root), "-c", "user.name=t", "-c", "user.email=t@example.com",
             "-c", "commit.gpgsign=false", *args],
            capture_output=True, encoding="utf-8", check=False)
        if result.returncode != 0:
            raise AssertionError(f"git {args} failed: {result.stderr}")
        return result.stdout.strip()

    def write(self, relative_path, text):
        """Write one file of the fixture repository."""
        path = self.root / relative_path
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")

    def commit_all(self, message):
        """Commit every change in the fixture repository."""
        self.git("add", "--all")
        self.git("commit", "--quiet", "-m", message)

    def publish_as_origin_main(self):
        """Make the current commit `origin/main` without a remote."""
        self.git("update-ref", "refs/remotes/origin/main", "HEAD")
        self.git("checkout", "--quiet", "-b", "feature")

    def start_from_base(self, files, *base_entries):
        """Commit `files` and a baseline of `base_entries` as `origin/main`, then branch."""
        for path, source in files.items():
            self.write(path, source)
        self.write(BASELINE_PATH, baseline_text(*base_entries))
        self.commit_all("base")
        self.publish_as_origin_main()

    def baseline_entries(self):
        """Return the entry lines of the working-tree baseline, without comments."""
        text = (self.root / BASELINE_PATH).read_text(encoding="utf-8")
        return [line for line in text.splitlines() if not line.startswith("#")]


class BaseComparisonTest(GitBaseTestCase):
    """The base-branch comparison (FR-003a, research D9)."""

    def test_an_entry_the_base_baseline_has_passes_against_origin_main_by_default(self):
        self.start_from_base({"scripts/utils.py": CLEAN_SOURCE}, UTILS_ENTRY)

        code, out, _ = run_main(self.root)

        self.assertEqual((code, out), (0, "Discoverable code: ok (1 known in the baseline)\n"))

    def test_an_entry_missing_from_the_base_baseline_is_added_and_fails(self):
        self.start_from_base({"scripts/utils.py": CLEAN_SOURCE}, UTILS_ENTRY)
        self.write("scripts/misc.py", CLEAN_SOURCE)
        self.write(BASELINE_PATH, baseline_text(MISC_ENTRY, UTILS_ENTRY))
        self.commit_all("add an entry")

        code, out, _ = run_main(self.root)

        self.assertEqual(code, 1)
        self.assertEqual(out, (
            "Baseline entry added: bare-role-file scripts/misc.py - is not in the base "
            "branch's baseline; fix the problem instead\n"
            "Discoverable code: 0 new, 0 stale, 1 added\n"))

    def test_base_ref_names_another_base(self):
        self.start_from_base({"scripts/utils.py": CLEAN_SOURCE}, UTILS_ENTRY)
        self.write("scripts/misc.py", CLEAN_SOURCE)
        self.write(BASELINE_PATH, baseline_text(MISC_ENTRY, UTILS_ENTRY))
        self.commit_all("add an entry")
        self.git("branch", "other-base")
        self.git("checkout", "--quiet", "other-base")
        self.git("checkout", "--quiet", "feature")

        default_code, _, _ = run_main(self.root)
        other_code, out, _ = run_main(self.root, "--base-ref", "other-base")

        self.assertEqual((default_code, other_code), (1, 0))
        self.assertEqual(out, "Discoverable code: ok (2 known in the baseline)\n")

    def test_an_entry_for_a_renamed_file_passes_when_the_base_has_the_old_entry(self):
        self.start_from_base({"scripts/utils.py": RENAMABLE_SOURCE}, UTILS_ENTRY)
        self.git("mv", "scripts/utils.py", "scripts/misc.py")
        self.write(BASELINE_PATH, baseline_text(MISC_ENTRY))
        self.commit_all("rename")

        code, out, _ = run_main(self.root)

        self.assertEqual((code, out), (0, "Discoverable code: ok (1 known in the baseline)\n"))

    def test_a_new_entry_for_a_renamed_file_fails_when_the_base_lacks_the_old_entry(self):
        self.start_from_base({"scripts/utils.py": RENAMABLE_SOURCE})
        self.git("mv", "scripts/utils.py", "scripts/misc.py")
        self.write(BASELINE_PATH, baseline_text(MISC_ENTRY))
        self.commit_all("rename")

        code, out, _ = run_main(self.root)

        self.assertEqual(code, 1)
        self.assertIn("Baseline entry added: bare-role-file scripts/misc.py -", out)

    def test_a_base_without_a_baseline_skips_the_comparison_and_the_summary_says_so(self):
        self.write("scripts/utils.py", CLEAN_SOURCE)
        self.commit_all("base without a baseline")
        self.publish_as_origin_main()
        self.write(BASELINE_PATH, baseline_text(UTILS_ENTRY))
        self.commit_all("add the check")

        code, out, _ = run_main(self.root)

        self.assertEqual((code, out), (0, (
            "Discoverable code: ok (1 known in the baseline; "
            "no baseline on origin/main, comparison skipped)\n")))

    def test_an_unreadable_base_ref_is_a_usage_error(self):
        self.start_from_base({"scripts/utils.py": CLEAN_SOURCE}, UTILS_ENTRY)

        code, _, err = run_main(self.root, "--base-ref", "origin/nonexistent")

        self.assertEqual(code, 2)
        self.assertTrue(err.startswith("Cannot read base ref origin/nonexistent"), err)

    def test_every_git_call_goes_through_the_module_in_the_root_without_raising(self):
        self.start_from_base({"scripts/utils.py": CLEAN_SOURCE}, UTILS_ENTRY)

        with patch.object(gh_git, "run_git", wraps=gh_git.run_git) as run_git:
            code, out, err = run_main(self.root)

        self.assertEqual(code, 0, out + err)
        self.assertEqual(
            [made.kwargs for made in run_git.call_args_list],
            [{"cwd": self.root, "check": False}] * 3)

    def test_a_base_ref_that_looks_like_an_option_is_a_usage_error(self):
        self.start_from_base({"scripts/utils.py": CLEAN_SOURCE}, UTILS_ENTRY)

        code, _, err = run_main(self.root, "--base-ref", "--output=x")

        self.assertEqual(code, 2)
        self.assertTrue(err.startswith("Cannot read base ref --output=x"), err)

    def test_deleting_the_baseline_and_running_init_with_an_added_entry_is_caught(self):
        self.start_from_base({"scripts/utils.py": CLEAN_SOURCE}, UTILS_ENTRY)
        (self.root / BASELINE_PATH).unlink()
        self.write("scripts/misc.py", CLEAN_SOURCE)
        init_code, _, _ = run_main(self.root, "--init-baseline")

        code, out, _ = run_main(self.root)

        self.assertEqual((init_code, code), (0, 1))
        self.assertIn("Baseline entry added: bare-role-file scripts/misc.py -", out)


class PruneBaselineTest(GitBaseTestCase):
    """`--prune-baseline` (contract "`--prune-baseline`")."""

    def test_prune_removes_stale_entries_and_follows_renames_then_the_check_passes(self):
        gone_entry = ("module-size", "scripts/gone_tool.py", "-")
        self.start_from_base({"scripts/utils.py": RENAMABLE_SOURCE}, UTILS_ENTRY, gone_entry)
        self.git("mv", "scripts/utils.py", "scripts/misc.py")
        self.commit_all("rename")

        code, out, _ = run_main(self.root, "--prune-baseline")

        self.assertEqual(code, 0)
        self.assertEqual(out, (
            "Renamed baseline entry: bare-role-file scripts/utils.py - -> scripts/misc.py\n"
            "Removed stale baseline entry: module-size scripts/gone_tool.py -\n"))
        self.assertEqual(self.baseline_entries(), ["bare-role-file\tscripts/misc.py\t-"])
        self.commit_all("prune")
        self.assertEqual(run_main(self.root)[0], 0)

    def test_prune_follows_a_rename_that_is_staged_but_not_committed(self):
        self.start_from_base({"scripts/utils.py": RENAMABLE_SOURCE}, UTILS_ENTRY)
        self.git("mv", "scripts/utils.py", "scripts/misc.py")

        code, out, _ = run_main(self.root, "--prune-baseline")

        self.assertEqual(code, 0)
        self.assertEqual(
            out, "Renamed baseline entry: bare-role-file scripts/utils.py - -> scripts/misc.py\n")
        self.commit_all("rename and prune")
        self.assertEqual(run_main(self.root)[0], 0)

    def test_check_accepts_a_staged_rename_of_a_listed_file(self):
        self.start_from_base({"scripts/utils.py": RENAMABLE_SOURCE}, UTILS_ENTRY)
        self.git("mv", "scripts/utils.py", "scripts/misc.py")
        self.write(BASELINE_PATH, baseline_text(MISC_ENTRY))

        code, out, _ = run_main(self.root)

        self.assertEqual((code, out), (0, "Discoverable code: ok (1 known in the baseline)\n"))

    def test_prune_never_adds_an_entry_and_the_check_still_fails_on_a_new_violation(self):
        self.start_from_base({"scripts/utils.py": CLEAN_SOURCE}, UTILS_ENTRY)
        self.write("scripts/misc.py", CLEAN_SOURCE)

        prune_code, out, _ = run_main(self.root, "--prune-baseline")
        check_code, _, _ = run_main(self.root)

        self.assertEqual((prune_code, check_code), (0, 1))
        self.assertEqual(out, "Baseline unchanged: nothing to prune\n")
        self.assertEqual(self.baseline_entries(), ["bare-role-file\tscripts/utils.py\t-"])

    def test_prune_without_origin_main_is_a_usage_error(self):
        self.write("scripts/utils.py", CLEAN_SOURCE)
        self.write(BASELINE_PATH, baseline_text(UTILS_ENTRY))
        self.commit_all("no origin")

        code, _, err = run_main(self.root, "--prune-baseline")

        self.assertEqual(code, 2)
        self.assertTrue(err.startswith("Cannot read base ref origin/main"), err)


class RepositoryBaselineTest(unittest.TestCase):
    """This repository's own `scripts/` against its committed baseline (SC-002, FR-004)."""

    def test_repository_scripts_match_the_committed_baseline_within_ten_seconds(self):
        repository_root = Path(__file__).resolve().parent.parent
        started = time.monotonic()

        code, lines = check_discoverable_code.run_check(repository_root, compare_base=False)

        self.assertEqual((code, lines[-1].startswith("Discoverable code: ok")), (0, True), lines)
        self.assertLess(time.monotonic() - started, 10)


if __name__ == "__main__":
    unittest.main()
