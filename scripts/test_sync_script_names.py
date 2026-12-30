"""The sync scripts are importable modules: one copy per process, and no old file name is left."""

import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent
ROOT = SCRIPTS.parent

# The hyphenated file names, and the heading anchors made from them. Built so that this file does
# not match itself. The workflows of the same names end in `.yml` and do not match.
OLD_NAMES = re.compile(r"sync-(?:project-status|roadmap-issues|task-issues)\.?py")
# Merged specs and the roadmap notes are history: they name the files as they were.
HISTORY = ("specs/", "ROADMAP.md")
NOT_WALKED = {".git", "node_modules", "__pycache__"}


def project_files(root):
    """The tracked files under `root`; every file when Git tracks none there (a fresh export)."""
    listed = subprocess.run(["git", "ls-files", "-z"], cwd=root, capture_output=True, check=False)
    names = listed.stdout.decode("utf-8", "surrogateescape").split("\0") if not listed.returncode else []
    if any(names):
        return [name for name in names if name]
    return [path.relative_to(root).as_posix() for path in root.rglob("*")
            if path.is_file() and not NOT_WALKED.intersection(path.relative_to(root).parts)]


def old_name_lines(root):
    """`file:line` of every line in an active file that names a hyphenated sync script."""
    found = []
    for name in sorted(project_files(root)):
        path = root / name
        if name.startswith(HISTORY) or not path.is_file():
            continue
        lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
        found += [f"{name}:{number}" for number, line in enumerate(lines, 1) if OLD_NAMES.search(line)]
    return found


class OldScriptNamesTest(unittest.TestCase):
    def test_no_active_file_names_a_hyphenated_sync_script(self):
        self.assertEqual([], old_name_lines(ROOT))

    def test_a_folder_without_git_is_walked_and_history_is_allowed(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for name in ("docs/a.md", "specs/001-x/plan.md", "ROADMAP.md"):
                (root / name).parent.mkdir(parents=True, exist_ok=True)
                (root / name).write_text("run sync-" + "task-issues.py\n", encoding="utf-8")

            self.assertEqual(["docs/a.md:1"], old_name_lines(root))


class SharedSyncModulesTest(unittest.TestCase):
    # A fresh interpreter: the other tests of a run have already filled `sys.modules`.
    PROGRAM = """
import sys
sys.path.insert(0, sys.argv[1])
import bootstrap_first_sync_step
import bootstrap_origin_checks
import roadmap_status
import sync_project_status
import sync_roadmap_issues
import sync_task_issues

status = sync_task_issues.load_status_sync()
for name, module in (("first_sync_step", bootstrap_first_sync_step.sync_task_issues),
                     ("origin_checks", bootstrap_origin_checks.sync_task_issues),
                     ("roadmap_status", roadmap_status.sync),
                     ("sync_roadmap_issues", sync_roadmap_issues.sync),
                     ("sync_project_status", sync_project_status.sync),
                     ("load_status_sync().sync", status.sync)):
    assert module is sync_task_issues, name + " has its own task sync"
assert status is sync_project_status, "load_status_sync loaded its own status sync"
assert sync_task_issues.load_status_sync() is status, "load_status_sync loads on every call"
assert bootstrap_first_sync_step.sync_roadmap_issues is sync_roadmap_issues, "own roadmap sync"
calls = []
status.reconcile_statuses = lambda *args, **kwargs: calls.append(args)
sync_roadmap_issues.STATUS_LABEL_CHANGES[1] = ("closed", "completed")
sync_roadmap_issues.reconcile_status_labels("acme/widgets", False)
assert calls, "reconcile_status_labels has its own status sync"
files = [getattr(module, "__file__", None) or "" for module in list(sys.modules.values())]
for script in ("sync_project_status.py", "sync_roadmap_issues.py", "sync_task_issues.py"):
    assert sum(file.endswith(script) for file in files) == 1, script + " is loaded twice"
"""

    def test_every_importer_shares_one_copy_of_each_sync_module(self):
        result = subprocess.run(
            [sys.executable, "-c", self.PROGRAM, str(SCRIPTS)],
            capture_output=True, text=True, check=False)

        self.assertEqual(0, result.returncode, result.stderr)


if __name__ == "__main__":
    unittest.main()
