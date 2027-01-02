"""Guards the source-only workflow that tests the export (it is not published)."""

import re
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from test_fresh_export import JOB_THAT_SKIPS_THE_EXPORT_SUITE  # noqa: E402
from test_workflow_action_pins import unpinned  # noqa: E402

WORKFLOW = Path(__file__).resolve().parent.parent / ".github/workflows/toolkit-source.yml"
TOOLKIT_WORKFLOW = WORKFLOW.parent / "toolkit.yml"


def job_block(text, job_name):
    """Return the lines of the job whose `name:` is job_name, up to the next job."""
    match = re.search(rf"(?ms)^    name: {re.escape(job_name)}$(.*?)(?=^  \S|\Z)", text)
    if match is None:
        raise AssertionError(f"no job named {job_name}")
    return match.group(0)


def job_id(text, job_name):
    """Return the id of the job whose `name:` is job_name; GitHub sets GITHUB_JOB to it."""
    before_name = text[:text.index(job_block(text, job_name))]
    return re.findall(r"(?m)^  ([\w-]+):$", before_name)[-1]


def setup_node_step(job):
    """Return the `actions/setup-node` step of a job: the pinned `uses:` line and its `with:`."""
    match = re.search(r"(?m)^      - uses: actions/setup-node@.*\n(?:        .*\n)*", job)
    if match is None:
        raise AssertionError("no setup-node step")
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

    def test_toolkit_export_job_runs_the_manifest_check_and_the_fresh_export_tests(self):
        job = job_block(self.text, "Toolkit export")
        self.assertRegex(job, r"(?m)^        run: python3 scripts/export_toolkit\.py --check$")
        self.assertRegex(
            job, r"(?m)^        run: python3 -m unittest discover -s scripts -p test_fresh_export\.py$")

    def test_toolkit_export_job_runs_its_steps_unconditionally(self):
        job = job_block(self.text, "Toolkit export")
        self.assertNotRegex(job, r"(?m)^[ -]*(if|needs|continue-on-error):")

    def test_toolkit_export_job_has_a_timeout(self):
        job = job_block(self.text, "Toolkit export")
        self.assertRegex(job, r"(?m)^    timeout-minutes: 10$")

    def test_toolkit_export_job_sets_up_node_like_the_repository_tools_job(self):
        # Some exported tests are skipped without Node.
        toolkit_job = job_block(TOOLKIT_WORKFLOW.read_text(encoding="utf-8"), "Repository tools")

        job = job_block(self.text, "Toolkit export")

        self.assertEqual(setup_node_step(job), setup_node_step(toolkit_job))

    def test_toolkit_export_job_is_not_the_job_that_skips_the_export_suite(self):
        self.assertEqual(job_id(self.text, "Toolkit export"), "toolkit-export")
        self.assertNotEqual(job_id(self.text, "Toolkit export"), JOB_THAT_SKIPS_THE_EXPORT_SUITE)

    def test_the_job_that_skips_the_export_suite_is_the_repository_tools_job(self):
        text = TOOLKIT_WORKFLOW.read_text(encoding="utf-8")

        self.assertEqual(job_id(text, "Repository tools"), JOB_THAT_SKIPS_THE_EXPORT_SUITE)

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
        # GitHub sends `edited` when a pull request gets another target branch.
        triggers = re.findall(r"(?m)^on:\n((?:  .*\n)+)", self.text)
        self.assertEqual(len(triggers), 1)
        self.assertEqual(
            [line for line in triggers[0].splitlines() if not line.lstrip().startswith("#")],
            ["  pull_request:", "    types: [opened, reopened, synchronize, edited]"],
        )
        self.assertEqual(re.findall(r"(?m)^permissions:\n((?:  .*\n)+)", self.text), ["  contents: read\n"])


if __name__ == "__main__":
    unittest.main()
