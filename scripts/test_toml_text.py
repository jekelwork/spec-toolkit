"""Tests for toml_text.py, the one writer of TOML strings (023 FR-008, research D14)."""

from pathlib import Path
import sys
import tomllib
import unittest

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))

import agent_setup  # noqa: E402
import bootstrap  # noqa: E402
import toml_text  # noqa: E402

# (value, written) as both callers wrote it before the merge.
WRITTEN_BEFORE_THE_MERGE = (
    ("", '""'),
    ("plain text", '"plain text"'),
    ('say "yes"', '"say \\"yes\\""'),
    ("C:\\temp\\new", '"C:\\\\temp\\\\new"'),
    ("one\ntwo\r\nthree", '"one\\ntwo\\r\\nthree"'),
    ("a\tb", '"a\\tb"'),
    ("Jere Keltam\u00e4ki \u2014 \U0001f600", '"Jere Keltam\u00e4ki \u2014 \U0001f600"'),
)

# Every string today's agent definitions and agents.toml make `agent_setup.py sync` write.
AGENT_STRINGS_WRITTEN_BARE = (
    "Explore",
    "code-reviewer",
    "security-auditor",
    "tdd-implementer",
    "test-engineer",
    "web-performance-auditor",
    "gpt-5.6-sol",
    "gpt-5.6-terra",
    "gpt-5.6-luna",
    "low",
    "medium",
    "Senior code reviewer that evaluates changes across five dimensions \u2014 correctness, "
    "readability, architecture, security, and performance. Use for thorough code review before "
    "merge. When given a PR number or PR URL, reviews the pull request and posts findings as "
    "inline line comments in a single GitHub review (findings that bear on security go only to "
    "the caller).",
    "Security engineer focused on vulnerability detection, threat modeling, and secure coding "
    "practices. Use for security-focused code review, threat analysis, or hardening "
    "recommendations.",
    "Implements one or a few tasks from a spec-kit tasks.md using strict red-green-refactor TDD. "
    "Use when a task from specs/<feature>/tasks.md needs to be built, when a bug needs a "
    "reproduction test before a fix, or when existing behavior changes. Give it the task IDs and "
    "the feature directory; it returns what it wrote, the test commands it ran and their output.",
    "QA engineer specialized in test strategy, test writing, and coverage analysis. Use for "
    "designing test suites, writing tests for existing code, or evaluating test quality.",
    "Web performance engineer focused on Core Web Vitals, loading, rendering, and network "
    "optimization. Use for performance-focused audits, CWV analysis, and identifying structural "
    "performance anti-patterns in web applications.",
)
EXPLORE_DESCRIPTION = (
    "Read-only search agent for broad fan-out searches across many files, directories or naming "
    "conventions when only the conclusion is needed, not the file contents. Specify breadth "
    '("quick", "medium" or "very thorough"). It cannot run shell commands, so send history or '
    "blame questions (git log, git blame) to the main session."
)
EXPLORE_DESCRIPTION_WRITTEN = (
    '"Read-only search agent for broad fan-out searches across many files, directories or naming '
    "conventions when only the conclusion is needed, not the file contents. Specify breadth "
    '(\\"quick\\", \\"medium\\" or \\"very thorough\\"). It cannot run shell commands, so send '
    'history or blame questions (git log, git blame) to the main session."'
)


class TomlStringTest(unittest.TestCase):
    def test_toml_string_writes_ordinary_and_named_escape_text_as_before(self):
        for value, written in WRITTEN_BEFORE_THE_MERGE:
            with self.subTest(value=value):
                self.assertEqual(written, toml_text.toml_string(value))

    def test_toml_string_writes_todays_agent_definition_strings_as_before(self):
        for value in AGENT_STRINGS_WRITTEN_BARE:
            with self.subTest(value=value):
                self.assertEqual(f'"{value}"', toml_text.toml_string(value))
        self.assertEqual(EXPLORE_DESCRIPTION_WRITTEN, toml_text.toml_string(EXPLORE_DESCRIPTION))

    def test_toml_string_escapes_delete(self):
        self.assertEqual('"a\\u007fb"', toml_text.toml_string("a\x7fb"))

    def test_toml_string_escapes_backspace_and_form_feed_as_unicode_escapes(self):
        self.assertEqual('"\\u0008\\u000c"', toml_text.toml_string("\b\f"))

    def test_toml_string_escapes_every_control_character_into_valid_toml(self):
        # Unicode category Cc: C0, DEL and C1.
        for code in (*range(0x20), *range(0x7F, 0xA0)):
            char = chr(code)
            with self.subTest(code=hex(code)):
                written = toml_text.toml_string(f"a{char}b")

                self.assertNotIn(char, written)
                self.assertEqual(f"a{char}b", tomllib.loads(f"k = {written}")["k"])

    def test_bootstrap_and_agent_setup_write_strings_with_the_one_toml_string(self):
        self.assertIs(toml_text.toml_string, getattr(bootstrap, "toml_string", None))
        self.assertIs(toml_text.toml_string, getattr(agent_setup, "toml_string", None))


if __name__ == "__main__":
    unittest.main()
