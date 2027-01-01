"""Tests for run_unit_tests.py, against small test files in a temporary repository root."""

import contextlib
import io
import os
from pathlib import Path
import sys
import tempfile
import textwrap
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))

import run_unit_tests  # noqa: E402

PASSING = """
    import unittest

    class Test(unittest.TestCase):
        def test_one(self):
            pass

        def test_two(self):
            pass
"""
FAILING = """
    import unittest

    class Test(unittest.TestCase):
        def test_one(self):
            self.fail("the marker of the failure")
"""
PROCESS_EXIT = """
    import os

    os._exit(0)
"""
NO_TESTS = """
    import unittest
"""
ALL_SKIPPED = """
    import unittest

    class Test(unittest.TestCase):
        @classmethod
        def setUpClass(cls):
            raise unittest.SkipTest("nothing to do here")

        def test_one(self):
            pass
"""
PRINTS_A_FAKE_SUMMARY = """
    import sys
    import unittest

    class Test(unittest.TestCase):
        def test_one(self):
            print("Ran 5 tests in 0.001s")
            print("Ran 7 tests in 0.001s", file=sys.stderr)
"""
# Each of the two files passes only if the other one runs at the same time.
MEETS_THE_OTHER_FILE = """
    import pathlib
    import time
    import unittest

    class Test(unittest.TestCase):
        def test_meets_the_other_file(self):
            pathlib.Path("{own}").touch()
            deadline = time.monotonic() + 30
            while not pathlib.Path("{other}").exists():
                self.assertLess(time.monotonic(), deadline, "the other file never ran")
                time.sleep(0.01)
"""
COUNTS_THE_RUNNING_FILES = """
    import pathlib
    import time
    import unittest

    class Test(unittest.TestCase):
        def test_at_most_two_files_run(self):
            own = pathlib.Path("{name}.running")
            own.touch()
            time.sleep(1)
            running = len(list(pathlib.Path(".").glob("*.running")))
            own.unlink()
            self.assertLessEqual(running, 2)
"""


class TemporaryRepositoryTest(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name).resolve()
        (self.root / "scripts").mkdir()

    def write_test_file(self, name, source):
        (self.root / "scripts" / name).write_text(textwrap.dedent(source), encoding="utf-8")

    def write_package(self, name):
        (self.root / "scripts" / name).mkdir()
        self.write_test_file(f"{name}/__init__.py", "")

    def run_the_tests(self):
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            code = run_unit_tests.run_unit_tests(self.root)
        return code, output.getvalue()


class ResultTest(TemporaryRepositoryTest):
    def test_passing_files_exit_0_with_a_line_per_file_and_a_total(self):
        self.write_test_file("test_a.py", PASSING)

        code, output = self.run_the_tests()

        self.assertEqual(code, 0, output)
        self.assertRegex(output, r"(?m)^ok +test_a\.py: 2 tests, \d+\.\d s$")
        self.assertRegex(output, r"(?m)^Total: 2 tests, 0 skipped, 1 files$")

    def test_a_failing_file_exits_1_shows_its_output_and_is_named_last(self):
        self.write_test_file("test_a.py", FAILING)
        self.write_test_file("test_b.py", PASSING)

        code, output = self.run_the_tests()

        self.assertEqual(code, 1)
        self.assertIn("the marker of the failure", output)
        self.assertEqual(output.splitlines()[-1], "Failed: test_a.py")

    def test_the_output_of_a_passing_file_is_not_shown(self):
        self.write_test_file("test_a.py", PASSING)

        _, output = self.run_the_tests()

        self.assertNotIn("Ran 2 tests", output)

    def test_a_file_that_ends_the_process_with_exit_0_fails(self):
        self.write_test_file("test_a.py", PROCESS_EXIT)

        code, output = self.run_the_tests()

        self.assertEqual(code, 1)
        self.assertEqual(output.splitlines()[-1], "Failed: test_a.py")

    def test_a_file_without_tests_fails(self):
        self.write_test_file("test_a.py", NO_TESTS)

        code, output = self.run_the_tests()

        self.assertEqual(code, 1)
        self.assertEqual(output.splitlines()[-1], "Failed: test_a.py")

    def test_a_file_whose_tests_are_all_skipped_passes(self):
        self.write_test_file("test_a.py", ALL_SKIPPED)

        code, output = self.run_the_tests()

        self.assertEqual(code, 0, output)
        self.assertRegex(output, r"(?m)^Total: 0 tests, 1 skipped, 1 files$")

    def test_a_failing_test_file_in_a_package_fails_the_run(self):
        self.write_test_file("test_a.py", PASSING)
        self.write_package("pkg")
        self.write_test_file("pkg/test_nested.py", FAILING)

        code, output = self.run_the_tests()

        self.assertEqual(code, 1, output)
        self.assertEqual(output.splitlines()[-1], "Failed: test_nested.py")

    def test_one_name_at_the_top_and_in_a_package_runs_each_file_once(self):
        self.write_test_file("test_a.py", PASSING)
        self.write_package("pkg")
        self.write_test_file("pkg/test_a.py", PASSING)

        code, output = self.run_the_tests()

        self.assertEqual(code, 0, output)
        self.assertRegex(output, r"(?m)^Total: 4 tests, 0 skipped, 1 files$")

    def test_a_test_file_in_a_folder_that_is_no_package_fails_the_run(self):
        self.write_test_file("test_a.py", PASSING)
        (self.root / "scripts" / "loose").mkdir()
        self.write_test_file("loose/test_loose.py", PASSING)

        code, output = self.run_the_tests()

        self.assertEqual(code, 1, output)
        self.assertEqual(output.splitlines()[-1], "Failed: test_loose.py")

    def test_skips_are_counted_when_colour_is_forced(self):
        self.write_test_file("test_a.py", ALL_SKIPPED)

        with mock.patch.dict(os.environ, {"FORCE_COLOR": "1"}):
            os.environ.pop("PYTHON_COLORS", None)  # the runner that runs this test sets it
            code, output = self.run_the_tests()

        self.assertEqual(code, 0, output)
        self.assertRegex(output, r"(?m)^Total: 0 tests, 1 skipped, 1 files$")

    def test_a_printed_fake_summary_line_does_not_change_the_count(self):
        self.write_test_file("test_a.py", PRINTS_A_FAKE_SUMMARY)

        code, output = self.run_the_tests()

        self.assertEqual(code, 0, output)
        self.assertRegex(output, r"(?m)^Total: 1 tests, 0 skipped, 1 files$")

    def test_every_file_runs_after_a_failure(self):
        for name in ("test_a.py", "test_b.py", "test_c.py"):
            self.write_test_file(name, FAILING)

        _, output = self.run_the_tests()

        self.assertRegex(output, r"(?m)^Total: 3 tests, 0 skipped, 3 files$")
        self.assertEqual(output.splitlines()[-1], "Failed: test_a.py, test_b.py, test_c.py")

    def test_finding_no_test_file_fails(self):
        code, output = self.run_the_tests()

        self.assertEqual(code, 1)
        self.assertIn("No test file found", output)


class SchedulingTest(TemporaryRepositoryTest):
    def setUp(self):
        super().setUp()
        environment = mock.patch.dict(os.environ)
        environment.start()
        self.addCleanup(environment.stop)
        os.environ.pop("GITHUB_ACTIONS", None)  # CI sets it and then more files run at once

    def test_only_ci_runs_a_test_file_per_cpu_up_to_four(self):
        for github_actions, cpus, workers in (
            ("true", 4, 4), ("true", 16, 4), ("true", 2, 2), ("true", None, 2), ("", 16, 2),
        ):
            with (self.subTest(github_actions=github_actions, cpus=cpus),
                  mock.patch.dict(os.environ, {"GITHUB_ACTIONS": github_actions}),
                  mock.patch.object(os, "cpu_count", return_value=cpus)):
                self.assertEqual(run_unit_tests.test_file_workers(), workers)

    def test_two_test_files_run_at_the_same_time(self):
        self.write_test_file("test_a.py", MEETS_THE_OTHER_FILE.format(own="a.here", other="b.here"))
        self.write_test_file("test_b.py", MEETS_THE_OTHER_FILE.format(own="b.here", other="a.here"))

        code, output = self.run_the_tests()

        self.assertEqual(code, 0, output)

    def test_no_more_than_two_test_files_run_at_the_same_time(self):
        for name in ("a", "b", "c"):
            self.write_test_file(f"test_{name}.py", COUNTS_THE_RUNNING_FILES.format(name=name))

        code, output = self.run_the_tests()

        self.assertEqual(code, 0, output)

    def test_the_largest_test_files_start_first(self):
        self.write_test_file("test_small.py", "#\n")
        self.write_test_file("test_large.py", "#" * 200)
        self.write_test_file("test_medium.py", "#" * 100)

        files = run_unit_tests.unit_test_files_in_start_order(self.root)

        self.assertEqual([path.name for path in files],
                         ["test_large.py", "test_medium.py", "test_small.py"])

    def test_the_fresh_export_test_file_starts_before_larger_test_files(self):
        self.write_test_file("test_large.py", "#" * 200)
        self.write_test_file("test_fresh_export.py", "#\n")
        self.write_test_file("test_medium.py", "#" * 100)

        files = run_unit_tests.unit_test_files_in_start_order(self.root)

        self.assertEqual([path.name for path in files],
                         ["test_fresh_export.py", "test_large.py", "test_medium.py"])


if __name__ == "__main__":
    unittest.main()
