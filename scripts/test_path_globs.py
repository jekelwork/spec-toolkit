"""The shared glob module. The full glob rules are tested in test_export_toolkit.py."""

from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))

import path_globs  # noqa: E402


class PathGlobsTest(unittest.TestCase):
    def test_matches_follows_the_manifest_rules(self):
        self.assertTrue(path_globs.glob_matches_path("migrations/**", "migrations/a/b.sql"))
        self.assertFalse(path_globs.glob_matches_path("migrations/**", "migrations"))
        self.assertTrue(path_globs.glob_matches_path("**/x.py", "x.py"))

    def test_glob_error_is_a_value_error(self):
        self.assertTrue(issubclass(path_globs.GlobError, ValueError))

    def test_a_bad_pattern_raises_glob_error_with_the_same_messages(self):
        with self.assertRaisesRegex(path_globs.GlobError, r"unterminated '\[' in pattern"):
            path_globs.glob_matches_path("a[b", "ab")
        with self.assertRaisesRegex(path_globs.GlobError, "empty path segment"):
            path_globs.glob_matches_path("a//b", "a/b")


if __name__ == "__main__":
    unittest.main()
