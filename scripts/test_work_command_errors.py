"""Tests for work_command_errors.py, the refusal and failure shared by the work commands (023 FR-008)."""

from pathlib import Path
import sys
from types import SimpleNamespace
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))

import open_decisions  # noqa: E402
import start_work  # noqa: E402
import work_command_errors  # noqa: E402


class WorkCommandErrorTests(unittest.TestCase):
    def test_a_refusal_and_a_failure_are_exceptions_that_keep_their_message(self):
        refused = work_command_errors.CommandRefused("The branch exists.")
        failed = work_command_errors.CommandFailed("git fetch failed: boom")
        self.assertIsInstance(refused, Exception)
        self.assertEqual("The branch exists.", str(refused))
        self.assertIsInstance(failed, Exception)
        self.assertEqual("git fetch failed: boom", str(failed))

    def test_a_failure_carries_copies_of_the_done_and_todo_of_its_progress(self):
        progress = SimpleNamespace(done=["created the branch"], todo=["assign the issue"])
        failed = work_command_errors.CommandFailed("git push failed", progress)
        progress.done.append("later")
        progress.todo.clear()
        self.assertEqual(["created the branch"], failed.done)
        self.assertEqual(["assign the issue"], failed.todo)

    def test_a_failure_without_progress_has_empty_done_and_todo(self):
        failed = work_command_errors.CommandFailed("git push failed")
        self.assertEqual([], failed.done)
        self.assertEqual([], failed.todo)

    def test_open_decisions_and_start_work_raise_the_same_classes(self):
        for command in (open_decisions, start_work):
            with self.subTest(command=command.__name__):
                self.assertIs(work_command_errors.CommandRefused, command.CommandRefused)
                self.assertIs(work_command_errors.CommandFailed, command.CommandFailed)


if __name__ == "__main__":
    unittest.main()
