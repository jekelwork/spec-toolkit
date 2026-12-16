import importlib.util
import io
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch


sys.path.insert(0, str(Path(__file__).resolve().parent))

SCRIPT_PATH = Path(__file__).with_name("check_tool_neutral_text.py")
SPEC = importlib.util.spec_from_file_location("check_tool_neutral_text", SCRIPT_PATH)
neutral = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(neutral)

PREFIX = "Claude Code tool name without a Codex alternative:"


class FindClaudeOnlyToolNamesTest(unittest.TestCase):
    def test_flags_a_claude_tool_name_followed_by_tool(self):
        findings = neutral.find_claude_only_tool_names("Use the Edit tool for changes.\n")

        self.assertEqual([1], [number for number, _ in findings])
        self.assertTrue(findings[0][1].startswith(PREFIX))

    def test_flags_a_list_of_tool_names_followed_by_tools(self):
        text = "ok\nOnly with the Edit and Write tools.\n"

        self.assertEqual([2], [number for number, _ in neutral.find_claude_only_tool_names(text)])

    def test_flags_a_backticked_tool_name(self):
        self.assertTrue(neutral.find_claude_only_tool_names("Run it with the `Bash` tool.\n"))

    def test_flags_a_claude_only_name_anywhere(self):
        self.assertTrue(neutral.find_claude_only_tool_names("Call AskUserQuestion first.\n"))
        self.assertTrue(neutral.find_claude_only_tool_names("Track steps in TodoWrite.\n"))

    def test_passes_a_line_that_names_codex_too(self):
        text = "Edit with your editing tool (the Edit tool in Claude Code, `apply_patch` in Codex).\n"

        self.assertEqual([], neutral.find_claude_only_tool_names(text))

    def test_passes_a_line_that_names_apply_patch_only(self):
        self.assertEqual([], neutral.find_claude_only_tool_names("Edit tool or `apply_patch`.\n"))

    def test_passes_generic_phrases(self):
        text = "Agent tools show a non-zero exit.\nRead the file. Write it down. Edit it.\n"

        self.assertEqual([], neutral.find_claude_only_tool_names(text))

    def test_skips_yaml_frontmatter(self):
        text = "---\nname: x\ntools: Read, Edit, Write tools\n---\nBody without tool names.\n"

        self.assertEqual([], neutral.find_claude_only_tool_names(text))

    def test_flags_a_claude_only_tool_in_a_frontmatter_description(self):
        text = "---\nname: x\ndescription: Use TodoWrite to track steps\n---\nBody.\n"

        self.assertEqual([3], [number for number, _ in neutral.find_claude_only_tool_names(text)])

    def test_skips_a_bracketed_tools_list_in_frontmatter(self):
        text = "---\nname: x\ntools: [Read, Edit, TodoWrite]\ndescription: Fine.\n---\n"

        self.assertEqual([], neutral.find_claude_only_tool_names(text))

    def test_skips_a_multi_line_tools_list_but_checks_the_key_after_it(self):
        text = ("---\ntools:\n  - Read\n  - TodoWrite\n- MultiEdit\n"
                "description: Call AskUserQuestion\n---\n")

        self.assertEqual([6], [number for number, _ in neutral.find_claude_only_tool_names(text)])

    def test_a_longer_name_containing_codex_is_not_an_alternative(self):
        self.assertTrue(neutral.find_claude_only_tool_names("Track steps in TodoWrite, see CodexConfig.\n"))

    def test_codex_as_a_whole_word_is_an_alternative(self):
        self.assertEqual([], neutral.find_claude_only_tool_names("TodoWrite in Claude Code, a plan in Codex.\n"))

    def test_checks_the_body_after_frontmatter_with_real_line_numbers(self):
        text = "---\nname: x\n---\nUse the Write tool.\n"

        self.assertEqual([4], [number for number, _ in neutral.find_claude_only_tool_names(text)])

    def test_dashes_later_in_a_file_are_not_frontmatter(self):
        text = "Intro\n---\nUse the Write tool.\n---\n"

        self.assertEqual([3], [number for number, _ in neutral.find_claude_only_tool_names(text)])


class ExportedProseFilesTest(unittest.TestCase):
    def make_repository(self, files, manifest=None):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        root = Path(directory.name)
        for name, text in files.items():
            path = root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text)
        if manifest is not None:
            (root / "scripts").mkdir(exist_ok=True)
            (root / "scripts" / "toolkit-export.toml").write_text(manifest)
        return root

    def names(self, root):
        return sorted(str(path.relative_to(root)) for path in neutral.exported_prose_files(root))

    def test_lists_rules_agents_skills_and_included_docs_only(self):
        root = self.make_repository(
            {
                "AGENTS.md": "x", "README.md": "x", "notes.md": "x",
                "agent-definitions/a.md": "x", "agent-definitions/agents.toml": "x",
                ".agents/skills/s/SKILL.md": "x", ".agents/skills/s/deep/more.md": "x",
                "docs/kept.md": "x", "docs/private.md": "x", "docs/other.md": "x",
            },
            manifest='include = ["docs/kept.md", "docs/private.md"]\nexclude = ["docs/private.md"]\n',
        )

        self.assertEqual(
            [".agents/skills/s/SKILL.md", ".agents/skills/s/deep/more.md", "AGENTS.md",
             "README.md", "agent-definitions/a.md", "docs/kept.md"],
            self.names(root),
        )

    def test_manifest_patterns_use_the_export_glob_rules(self):
        root = self.make_repository({"docs/a.md": "x"}, manifest='include = ["docs/[z-a].md"]\n')

        with self.assertRaises(neutral.path_globs.GlobError):
            neutral.exported_prose_files(root)

    def test_a_star_pattern_in_the_manifest_includes_the_docs_it_names(self):
        root = self.make_repository({"docs/a.md": "x", "docs/b.txt": "x"}, manifest='include = ["docs/*.md"]\n')

        self.assertEqual(["docs/a.md"], self.names(root))

    def test_without_a_manifest_every_doc_is_checked(self):
        root = self.make_repository({"docs/a.md": "x", "docs/b.md": "x"})

        self.assertEqual(["docs/a.md", "docs/b.md"], self.names(root))


class MainTest(unittest.TestCase):
    def run_main(self, files):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for name, text in files.items():
                path = root / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(text)
            out, err = io.StringIO(), io.StringIO()
            with patch("sys.stdout", out), patch("sys.stderr", err):
                code = neutral.main([str(root)])
        return code, out.getvalue(), err.getvalue()

    def test_exits_1_and_prints_path_line_and_fix_for_a_finding(self):
        code, out, _ = self.run_main({"AGENTS.md": "ok\nUse the Edit tool.\n"})

        self.assertEqual(1, code)
        self.assertTrue(out.startswith(f"AGENTS.md:2: {PREFIX}"), out)
        self.assertIn("apply_patch", out)

    def test_exits_0_when_clean(self):
        code, out, _ = self.run_main({"AGENTS.md": "Edit with your agent's file-editing tool.\n"})

        self.assertEqual((0, ""), (code, out))


class RepositoryTest(unittest.TestCase):
    def test_the_repository_prose_is_tool_neutral(self):
        root = SCRIPT_PATH.parent.parent
        findings = [
            f"{path.relative_to(root)}:{number}: {message}"
            for path in neutral.exported_prose_files(root)
            for number, message in neutral.find_claude_only_tool_names(
                path.read_text(encoding="utf-8"))
        ]

        self.assertEqual([], findings)


if __name__ == "__main__":
    unittest.main()
