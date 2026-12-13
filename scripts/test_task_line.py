"""The shared task line reader. The scripts that use it are tested in their own test files."""

from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))

from task_line import TaskLine, read_task_line  # noqa: E402


class ReadTaskLineTest(unittest.TestCase):
    def test_reads_id_done_and_text(self):
        self.assertEqual(TaskLine("T001", False, "[P] [US1] Write `scripts/test_x.py`"),
                         read_task_line("- [ ] T001 [P] [US1] Write `scripts/test_x.py`"))
        self.assertEqual(TaskLine("T002", True, "Done thing"), read_task_line("- [x] T002 Done thing"))
        self.assertEqual(TaskLine("T003", True, "Done thing"), read_task_line("- [X] T003 Done thing"))

    def test_accepts_star_bullets(self):
        self.assertEqual(TaskLine("T007", False, "Open thing"), read_task_line("* [ ] T007 Open thing"))

    def test_accepts_longer_ids_and_a_line_ending(self):
        self.assertEqual(TaskLine("T1234", False, "Thing"), read_task_line("- [ ] T1234\tThing  \n"))

    def test_text_may_be_empty(self):
        self.assertEqual(TaskLine("T001", False, ""), read_task_line("- [ ] T001"))

    def test_other_lines_are_not_tasks(self):
        for line in (
            "",
            "# Tasks",
            "- [ ] T01 two digits",  # Spec Kit writes T001
            "- [ ] T001x not an id",
            "- [ ] T001: no space after the id",
            "  - [ ] T001 indented",
            "+ [ ] T001 other bullet",
            "-[ ] T001 no space after the bullet",
            "- [] T001 no box",
            "- [y] T001 other mark",
            "- [ ] Write a test (no id)",
        ):
            with self.subTest(line=line):
                self.assertIsNone(read_task_line(line))


if __name__ == "__main__":
    unittest.main()
