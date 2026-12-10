"""Budget and layout test for AGENTS.md (spec 019 FR-001, FR-002, research R2).

The toolkit part runs from the `## Toolkit rules` heading to the end of the file and holds at most
800 words (whitespace-separated, HTML comments excluded). Everything between the title and that
heading is the adopter's "Project rules": the toolkit never reads it, so subsections an adopter adds
there do not count. The first `##` heading after the title is `## Project rules`.
"""

import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
AGENTS = ROOT / "AGENTS.md"
BUDGET = 800
PROJECT_HEADING = "## Project rules"
TOOLKIT_HEADING = "## Toolkit rules"
COMMENT = re.compile(r"<!--.*?-->", re.S)


def heading_lines(text, heading):
    return [m for m in re.finditer(rf"^{re.escape(heading)}[ \t]*$", text, re.M)]


def toolkit_part(text):
    """The text from the `## Toolkit rules` heading to the end of the file, or None."""
    found = heading_lines(text, TOOLKIT_HEADING)
    return text[found[0].start():] if len(found) == 1 else None


def word_count(text):
    return len(COMMENT.sub("", text).split())


def layout_errors(text):
    errors = []
    headings = [m.group(0).strip() for m in re.finditer(r"^## .*$", COMMENT.sub("", text), re.M)]
    if not headings or headings[0] != PROJECT_HEADING:
        errors.append(f"the first `##` heading after the title must be `{PROJECT_HEADING}`")
    if len(heading_lines(text, PROJECT_HEADING)) != 1:
        errors.append(f"`{PROJECT_HEADING}` must appear exactly once")
    if len(heading_lines(text, TOOLKIT_HEADING)) != 1:
        errors.append(f"`{TOOLKIT_HEADING}` must appear exactly once")
    else:
        part = toolkit_part(text)
        if word_count(part) > BUDGET:
            errors.append(f"the toolkit part has {word_count(part)} words; the limit is {BUDGET}")
    return errors


def fixture(project="", toolkit_words=10):
    body = " ".join(["word"] * toolkit_words)
    return (f"# Agent Instructions\n\n{PROJECT_HEADING}\n\n<!-- mine -->\n{project}\n"
            f"{TOOLKIT_HEADING}\n\n{body}\n")


class AgentsMdBudgetTest(unittest.TestCase):
    def setUp(self):
        self.text = AGENTS.read_text(encoding="utf-8")

    def test_the_real_file_is_within_budget_and_laid_out(self):
        self.assertEqual([], layout_errors(self.text))

    def test_the_project_rules_section_is_empty_apart_from_its_comment(self):
        start = self.text.index(PROJECT_HEADING) + len(PROJECT_HEADING)
        between = self.text[start:self.text.index(TOOLKIT_HEADING)]
        self.assertEqual("", COMMENT.sub("", between).strip())
        self.assertIn("never read or change", between)

    def test_a_file_within_budget_passes(self):
        self.assertEqual([], layout_errors(fixture(toolkit_words=BUDGET - 10)))

    def test_a_toolkit_part_over_budget_fails(self):
        self.assertTrue(layout_errors(fixture(toolkit_words=BUDGET + 20)))

    def test_the_budget_counts_the_heading_itself(self):
        # "## Toolkit rules" is 3 words; the body of BUDGET - 2 makes BUDGET + 1
        self.assertTrue(layout_errors(fixture(toolkit_words=BUDGET - 2)))
        self.assertEqual([], layout_errors(fixture(toolkit_words=BUDGET - 3)))

    def test_html_comments_do_not_count(self):
        text = fixture(toolkit_words=BUDGET - 10) + "<!-- " + "extra " * 500 + "-->\n"
        self.assertEqual([], layout_errors(text))

    def test_adopter_subsections_above_the_toolkit_heading_do_not_count(self):
        project = "\n### Our rules\n\n" + "rule " * 3000 + "\n\n## Another section\n\n" + "more " * 500
        # an adopter's own `##` heading after "Project rules" is theirs; the budget ignores it
        self.assertEqual([], layout_errors(fixture(project=project, toolkit_words=100)))

    def test_the_toolkit_part_starts_at_its_heading(self):
        part = toolkit_part(fixture(project="outside " * 50, toolkit_words=5))
        self.assertTrue(part.startswith(TOOLKIT_HEADING))
        self.assertNotIn("outside", part)

    def test_project_rules_must_come_first(self):
        text = f"# Agent Instructions\n\n## Overview\n\nx\n\n{PROJECT_HEADING}\n\n{TOOLKIT_HEADING}\n\nx\n"
        self.assertTrue(any("first" in e for e in layout_errors(text)))

    def test_a_missing_project_heading_fails(self):
        text = f"# Agent Instructions\n\n{TOOLKIT_HEADING}\n\nx\n"
        self.assertTrue(layout_errors(text))

    def test_a_missing_toolkit_heading_fails(self):
        text = f"# Agent Instructions\n\n{PROJECT_HEADING}\n\nx\n"
        self.assertTrue(any("exactly once" in e for e in layout_errors(text)))

    def test_a_duplicated_toolkit_heading_fails(self):
        text = fixture() + f"\n{TOOLKIT_HEADING}\n\nmore\n"
        self.assertTrue(any("exactly once" in e for e in layout_errors(text)))


if __name__ == "__main__":
    unittest.main()
