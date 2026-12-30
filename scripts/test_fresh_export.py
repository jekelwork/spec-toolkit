"""End-to-end check: an export of the toolkit is uninitialized and its own checks pass.

The export is built from the working tree: tracked changes plus every untracked, non-ignored
file, so an unclassified new file fails here and uncommitted work is tested. In CI the working
tree is the checked-out commit, so it exports exactly that commit.
"""

import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))

import agent_setup  # noqa: E402
import export_toolkit  # noqa: E402

REPO = Path(__file__).resolve().parent.parent
GIT_IDENTITY = ("-c", "user.name=Test", "-c", "user.email=test@example.invalid")
# GitHub sets GITHUB_JOB to the job id. The "Toolkit export" job runs these tests too, so this job
# skips the slow one. If the id changes, the test runs in both jobs instead of in neither.
JOB_THAT_SKIPS_THE_EXPORT_SUITE = "repository-tools"
DISCOVERABLE_CODE_FILES = (
    "scripts/check_discoverable_code.py",
    "scripts/test_check_discoverable_code.py",
    "scripts/discoverable_code_baseline.txt",
)
EXCLUDED_FILES = (
    "project-context.toml",
    "ROADMAP.md",
    ".specify/memory/constitution.md",
    "specs",
    "scripts/export_toolkit.py",
    "scripts/toolkit-export.toml",
    "scripts/test_export_toolkit.py",
    "scripts/test_fresh_export.py",
    "scripts/test_toolkit_source_workflow.py",
    "docs/publishing.md",
    ".github/workflows/toolkit-source.yml",
    "evals",
    ".github/workflows/evals.yml",
    *DISCOVERABLE_CODE_FILES,
)


def clean_env(**extra):
    """Environment without GIT_* so a git hook cannot point children at the real repository."""
    return {**{k: v for k, v in os.environ.items() if not k.startswith("GIT_")}, **extra}


def git(repo, *args, env=None):
    result = subprocess.run(
        ["git", "-c", "core.fsmonitor=false", "--literal-pathspecs", *args],
        cwd=repo,
        capture_output=True,
        text=True,
        check=True,
        env=env or clean_env(),
    )
    return result.stdout.rstrip("\n")


def working_tree_commit(scratch):
    """Commit the working tree into a scratch repository and return (repository, commit).

    The new objects (including untracked files) go to the scratch repository, which reads the
    real repository's objects through an alternate; the real object store, index and refs are
    never written. Every untracked, non-ignored file is added, so the exporter's own
    unclassified-path check also runs for files that are not committed yet.
    """
    source = Path(scratch) / "source"
    source.mkdir()
    git(source, "init", "-q")
    objects = git(REPO, "rev-parse", "--path-format=absolute", "--git-path", "objects")
    (source / ".git" / "objects" / "info" / "alternates").write_text(objects + "\n", encoding="utf-8")
    env = clean_env(
        GIT_DIR=str(source / ".git"),
        GIT_WORK_TREE=str(REPO),
        GIT_INDEX_FILE=str(Path(scratch) / "index"),
    )
    git(REPO, "read-tree", git(REPO, "rev-parse", "HEAD"), env=env)
    git(REPO, "add", "--update", env=env)
    untracked = git(REPO, "ls-files", "-z", "--others", "--exclude-standard").split("\0")
    for path in filter(None, untracked):
        git(REPO, "add", "--", path, env=env)
    # The export reads its manifest from the exported commit; the manifest excludes itself.
    git(REPO, "add", "--", export_toolkit.DEFAULT_MANIFEST, env=env)
    tree = git(REPO, "write-tree", env=env)
    commit = git(REPO, *GIT_IDENTITY, "commit-tree", tree, "-m", "working tree", env=env)
    return source, commit


def export_head(scratch):
    """Export the working tree's commit into scratch/export, initialise it as a repository, return its path."""
    export = Path(scratch) / "export"
    source, commit = working_tree_commit(scratch)
    result = subprocess.run(
        [sys.executable, str(REPO / "scripts" / "export_toolkit.py"), "--repo", str(source),
         "--ref", commit, "--output", str(export)],
        cwd=REPO,
        capture_output=True,
        text=True,
        check=False,
        env=clean_env(),
    )
    if result.returncode != 0:
        raise AssertionError(f"the export failed: {result.stderr}")
    git(export, "init", "-q")
    git(export, "add", "-A")
    git(export, *GIT_IDENTITY, "commit", "-q", "-m", "Fresh export")
    return export


class FreshExportTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.scratch = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.scratch.cleanup)
        cls.export = export_head(cls.scratch.name)

    def run_script(self, *args):
        return subprocess.run(
            [sys.executable, *args],
            cwd=self.export,
            capture_output=True,
            text=True,
            check=False,
            env=clean_env(),
        )

    def test_the_export_is_uninitialized(self):
        result = self.run_script("scripts/project_context.py", "--bootstrap-state")
        self.assertEqual((result.returncode, result.stdout), (0, "uninitialized\n"), result.stderr)

    def test_the_export_has_none_of_the_excluded_files(self):
        for name in EXCLUDED_FILES:
            self.assertFalse((self.export / name).exists(), name)

    def test_the_export_ships_what_adopters_need(self):
        for name in ("README.md", "docs/bootstrap.md", "docs/local-setup.md",
                     "docs/coding-agents.md", "docs/spec-workflow.md",
                     "docs/ci-and-conventions.md", "project-context.example.toml",
                     "scripts/bootstrap.py", ".github/workflows/toolkit.yml",
                     ".github/pull_request_template.md",
                     ".github/actions/board-token/action.yml"):
            self.assertTrue((self.export / name).is_file(), name)
        self.assertTrue((self.export / ".claude" / "skills").is_symlink())

    def test_the_exported_agents_md_has_an_empty_project_rules_section(self):
        text = (self.export / "AGENTS.md").read_text(encoding="utf-8")
        start = text.index("## Project rules") + len("## Project rules")
        between = text[start:text.index("## Toolkit rules")]
        self.assertEqual("", re.sub(r"<!--.*?-->", "", between, flags=re.S).strip())
        self.assertIn("never read or change", between)

    def test_the_export_ships_the_rule_map_and_the_procedure_skills(self):
        for name in ("docs/rule-map.md", ".agents/skills/start-work/SKILL.md",
                     ".agents/skills/open-pull-request/SKILL.md"):
            self.assertTrue((self.export / name).is_file(), name)

    def test_no_exported_skill_sets_allowed_tools(self):
        skill_files = sorted((self.export / ".agents" / "skills").glob("*/SKILL.md"))
        self.assertTrue(skill_files)
        for skill_file in skill_files:
            with self.subTest(skill=skill_file.parent.name):
                fields, _ = agent_setup.read_frontmatter(skill_file)
                keys = {key.strip("\"'").lower() for key in fields}
                # Only here, not in agent_setup.py: a project may use the key in its own skills.
                self.assertNotIn("allowed-tools", keys, "it skips the user's permission prompt; "
                                 "remove it from every skill the template ships")

    @unittest.skipIf(os.environ.get("GITHUB_JOB") == JOB_THAT_SKIPS_THE_EXPORT_SUITE,
                     'the "Toolkit export" job runs the export\'s unit tests')
    def test_the_exports_unit_tests_pass(self):
        # In a local full run this starts two more files beside the one other running file;
        # in CI it runs alone.
        result = self.run_script("scripts/run_unit_tests.py")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_the_export_has_the_autonomy_hook_files_and_no_langfuse_hook(self):
        for name in (".claude/settings.json", ".codex/hooks.json", ".github/hooks/autonomy.json"):
            with self.subTest(name=name):
                text = (self.export / name).read_text(encoding="utf-8")
                self.assertIn("autonomy_hooks", text)
                self.assertNotIn("langfuse", text.lower())

    def test_the_exports_agent_setup_check_passes(self):
        result = self.run_script("scripts/agent_setup.py", "check")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)


class ManifestExcludesRepositoryOnlyFilesTest(unittest.TestCase):
    def test_the_manifest_excludes_the_discoverable_code_files(self):
        # Checks the manifest itself, so the rule holds even before the files exist.
        manifest = REPO / export_toolkit.DEFAULT_MANIFEST
        include, exclude, _ = export_toolkit.parse_manifest(manifest.read_text(encoding="utf-8"), "working tree")

        _, excluded, _ = export_toolkit.classify(DISCOVERABLE_CODE_FILES, include, exclude)

        self.assertEqual(excluded, sorted(DISCOVERABLE_CODE_FILES))

    def test_every_exclude_pattern_matches_a_file(self):
        # An excluded file that is renamed would otherwise be exported without a decision.
        manifest = REPO / export_toolkit.DEFAULT_MANIFEST
        _, exclude, _ = export_toolkit.parse_manifest(manifest.read_text(encoding="utf-8"), "working tree")
        paths = git(REPO, "ls-files", "--cached", "--others", "--exclude-standard", "-z").split("\0")

        unmatched = [pattern for pattern in exclude
                     if not any(export_toolkit.any_match([pattern], path) for path in paths if path)]

        # project-brief.md is optional.
        self.assertEqual([pattern for pattern in unmatched if pattern != "project-brief.md"], [])


class RealRepositoryUntouchedTest(unittest.TestCase):
    def test_building_the_commit_writes_no_objects_to_the_real_repository(self):
        before = git(REPO, "count-objects", "-v")
        with tempfile.TemporaryDirectory() as directory:
            working_tree_commit(directory)
        self.assertEqual(git(REPO, "count-objects", "-v"), before)


class GitEnvironmentTest(unittest.TestCase):
    def test_the_callers_git_variables_never_redirect_the_export(self):
        with tempfile.TemporaryDirectory() as directory:
            victim = Path(directory) / "victim"
            victim.mkdir()
            git(victim, "init", "-q")
            before = git(victim, "count-objects")
            hostile = {
                "GIT_DIR": str(victim / ".git"),
                "GIT_INDEX_FILE": str(victim / ".git" / "index"),
            }
            with mock.patch.dict(os.environ, hostile):
                working_tree_commit(directory)
            self.assertEqual(git(victim, "count-objects"), before)
            self.assertEqual(git(victim, "ls-files"), "")


if __name__ == "__main__":
    unittest.main()
