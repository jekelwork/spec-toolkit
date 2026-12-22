"""Guards the source-only workflow that tests the export (it is not published)."""

import re
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from test_workflow_action_pins import unpinned  # noqa: E402

WORKFLOW = Path(__file__).resolve().parent.parent / ".github/workflows/toolkit-source.yml"


def job_block(text, job_name):
    """Return the lines of the job whose `name:` is job_name, up to the next job."""
    match = re.search(rf"(?ms)^    name: {re.escape(job_name)}$(.*?)(?=^  \S|\Z)", text)
    if match is None:
        raise AssertionError(f"no job named {job_name}")
    return match.group(0)


class ToolkitSourceWorkflowTest(unittest.TestCase):
    def setUp(self):
        self.text = WORKFLOW.read_text(encoding="utf-8")

    def test_runs_on_pull_requests_with_a_stable_job_name(self):
        self.assertRegex(self.text, r"(?m)^on:\n  pull_request:\n")
        self.assertRegex(self.text, r"(?m)^    name: Toolkit export$")

    def test_is_read_only_and_keeps_no_credentials(self):
        self.assertRegex(self.text, r"(?m)^permissions:\n  contents: read\n")
        self.assertEqual(self.text.count("persist-credentials: false"), self.text.count("actions/checkout@"))
        self.assertNotIn("secrets.", self.text)
        self.assertNotRegex(self.text, r"(?m)^\s+(contents|issues|pull-requests): write")

    def test_pins_every_action(self):
        self.assertEqual(unpinned(self.text), [])

    def test_has_exactly_the_toolkit_export_and_discoverable_code_jobs(self):
        job_names = re.findall(r"(?m)^    name: (.+)$", self.text)
        self.assertEqual(job_names, ["Toolkit export", "Discoverable code"])

    def test_toolkit_export_job_runs_only_the_manifest_check(self):
        # The Repository tools job already runs the export and fresh-export tests.
        job = job_block(self.text, "Toolkit export")
        self.assertIn("python3 scripts/export_toolkit.py --check", job)
        self.assertNotIn("unittest", job)
        self.assertNotIn("setup-node", job)

    def test_discoverable_code_job_checks_out_the_full_history_without_credentials(self):
        job = job_block(self.text, "Discoverable code")
        self.assertIn("actions/checkout@", job)
        self.assertRegex(job, r"(?m)^          fetch-depth: 0$")
        self.assertRegex(job, r"(?m)^          persist-credentials: false$")

    def test_discoverable_code_job_has_a_short_timeout(self):
        # A hung check must not hold a required job for the 6-hour default.
        job = job_block(self.text, "Discoverable code")
        self.assertRegex(job, r"(?m)^    timeout-minutes: 5$")

    def test_discoverable_code_job_passes_the_base_branch_through_env(self):
        job = job_block(self.text, "Discoverable code")
        self.assertRegex(job, r'(?m)^        run: python3 scripts/check_discoverable_code\.py --base-ref "origin/\$BASE_REF"$')
        self.assertRegex(job, r"(?m)^        env:\n          BASE_REF: \$\{\{ github\.base_ref \}\}$")
        run_lines = re.findall(r"(?m)^\s+run: .*$", job)
        self.assertEqual([line for line in run_lines if "${{" in line], [])

    def test_runs_only_on_pull_requests_with_only_contents_read(self):
        self.assertEqual(re.findall(r"(?m)^on:\n((?:  .*\n)+)", self.text), ["  pull_request:\n"])
        self.assertEqual(re.findall(r"(?m)^permissions:\n((?:  .*\n)+)", self.text), ["  contents: read\n"])


if __name__ == "__main__":
    unittest.main()
