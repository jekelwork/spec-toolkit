"""Guards for the status labels: no workflow reads them, and the status sync keeps them safe.

A status label is a view, never an input (FR-020): no workflow trigger, condition or step may
depend on one, so a person who sets a label cannot start or steer automation. The status sync
workflow also writes labels with `GITHUB_TOKEN` in a job that never holds the board secrets.
The checks read the workflow text; the standard library has no YAML parser.
"""

import ast
from pathlib import Path
import re
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))

import bootstrap_github  # noqa: E402

SCRIPTS = Path(__file__).resolve().parent
GITHUB = SCRIPTS.parent / ".github"
STATUS_SYNC_WORKFLOW = GITHUB / "workflows" / "sync-project-status.yml"

# The role-label conditions of the status sync: they test the Epic, Story and Planning labels,
# never a status label. They are the only allowed reads of an issue's labels.
ROLE_LABEL_CONDITIONS = tuple(
    f"contains(github.event.issue.labels.*.name, '{role}')"
    for role in ("Epic", "Story", "Planning")
)
# A pull request counts only when it targets the default branch, as the roadmap preview does.
DEFAULT_BRANCH_GATE = "github.event.pull_request.base.ref == github.event.repository.default_branch"
# Forms that read a label name or label list from the triggering event (case-insensitive).
FORBIDDEN_LABEL_READS = (
    "github.event.label",
    "github.event.issue.labels",
    "GITHUB_EVENT_PATH",
    "toJSON(github.event",
    "['labels']",
    "['label']",
    "--json labels",
    "/labels",
    "'status:",
    '"status:',
    *bootstrap_github.STATUS_LABELS,
)
# The shared names that hold the status labels; using one counts as naming a status label.
SHARED_STATUS_LABEL_NAMES = ("STATUS_LABELS", "STATUS_LABEL_OF_BOARD_STATUS")
# The scripts that may name a status label (FR-020).
STATUS_LABEL_SCRIPTS = (
    "bootstrap_github.py",
    "sync-project-status.py",
    "sync-roadmap-issues.py",
    "sync-task-issues.py",
    "roadmap_status.py",
)


def workflow_files():
    """Every workflow and local action file, the text the label scan covers."""
    patterns = ("workflows/*.yml", "workflows/*.yaml", "actions/**/action.yml",
                "actions/**/action.yaml")
    return sorted({path for pattern in patterns for path in GITHUB.glob(pattern)})


def status_label_reads(text):
    """The forbidden label reads in the whole workflow text, ignoring the role-label conditions."""
    for condition in ROLE_LABEL_CONDITIONS:
        text = text.replace(condition, "")
    lowered = text.lower()
    return [form for form in FORBIDDEN_LABEL_READS if form.lower() in lowered]


def job_block(text, job):
    """The indented lines of one top-level job of a workflow, or None."""
    match = re.search(rf"^  {re.escape(job)}:\n((?:    .*\n|\n)*)", text, re.MULTILINE)
    return match.group(1) if match else None


def job_condition(block):
    """The `if:` text of a job, or None."""
    match = re.search(r"^    if: >-\n((?:      .*\n)+)", block, re.MULTILINE)
    return match.group(1) if match else None


def job_permissions(block):
    """The permission lines of a job, such as {'contents: read', 'issues: write'}."""
    match = re.search(r"^    permissions:\n((?:      .*\n)+)", block, re.MULTILINE)
    return {line.strip() for line in match.group(1).splitlines()} if match else set()


def status_sync_problems(text):
    """The rules of the status sync workflow that `text` breaks (FR-007, FR-008, FR-012, FR-021, FR-022)."""
    problems = []
    if not re.search(r"^permissions:\n  contents: read\n(?!  )", text, re.MULTILINE):
        problems.append("workflow-level permissions are not exactly contents: read")
    if not re.search(r"^  issues:\n    types: \[[^\]]*\bunlabeled\b", text, re.MULTILINE):
        problems.append("the issues trigger lacks unlabeled")
    labels, board = job_block(text, "labels"), job_block(text, "board")
    if labels is None or board is None:
        return problems + ["the labels job or the board job is missing"]
    if job_permissions(labels) != {"contents: read", "issues: write", "pull-requests: read"}:
        problems.append("the labels job permissions are not contents read, issues write, pull-requests read")
    if job_permissions(board) != {"contents: read", "issues: read", "pull-requests: read"}:
        problems.append("the board job permissions are not contents read, issues read, pull-requests read")
    if re.search(r"\bsecrets\b", labels):
        problems.append("the labels job uses a secret")
    used_by_labels = re.findall(r"^\s*(?:- )?uses: (\S+)", labels, re.MULTILINE)
    if any(not action.startswith("actions/checkout@") for action in used_by_labels):
        problems.append("the labels job uses an action other than actions/checkout")
    if "--labels-only" not in labels or "--board-only" in labels:
        problems.append("the labels job does not run the status sync with --labels-only only")
    if "--board-only" not in board or "--labels-only" in board:
        problems.append("the board job does not run the status sync with --board-only only")
    if "uses: ./.github/actions/board-token" not in board:
        problems.append("the board job does not use the board-token action")
    if job_condition(labels) != job_condition(board):
        problems.append("the labels job and the board job have different conditions")
    for name, block in (("labels", labels), ("board", board)):
        if DEFAULT_BRANCH_GATE not in block:
            problems.append(f"the {name} job lacks the default-branch gate for pull requests")
        if re.search(r"^    needs:", block, re.MULTILINE) or "needs.board" in block:
            problems.append(f"the {name} job depends on another job")
        if f"group: project-status-{name}\n      cancel-in-progress: false" not in block:
            problems.append(f"the {name} job lacks its concurrency group without cancel")
        for trusted in ("github.event.pull_request.head.repo.full_name == github.repository",
                        "OWNER", "MEMBER", "COLLABORATOR"):
            if trusted not in block:
                problems.append(f"the {name} job lacks the fork trust condition ({trusted})")
        for condition in ROLE_LABEL_CONDITIONS:
            if condition not in block:
                problems.append(f"the {name} job lacks the role-label condition {condition}")
        if "persist-credentials: false" not in block:
            problems.append(f"the {name} job checks out with credentials")
        if "github.event.pull_request.base.sha" not in block or "default_branch" not in block:
            problems.append(f"the {name} job does not check out the default branch or the base commit")
        if "pull_request.head" in block.replace("github.event.pull_request.head.repo.full_name", ""):
            for line in block.splitlines():
                if "pull_request.head" in line and "head.repo.full_name" not in line \
                        and not re.match(r"^\s+PR_HEAD_REF: \$\{\{", line):
                    problems.append(f"the {name} job uses the head ref outside env: {line.strip()}")
    return problems


class StatusLabelReadScanTest(unittest.TestCase):
    """No workflow or action reads a label from the event (FR-007)."""

    def test_no_current_workflow_or_action_reads_a_status_label(self):
        self.assertTrue(workflow_files())
        for path in workflow_files():
            with self.subTest(path=path.name):
                text = path.read_text(encoding="utf-8")
                self.assertEqual([], status_label_reads(text))

    def test_each_forbidden_form_is_found(self):
        fixtures = {
            "a status label name": "if: github.event.issue.title == 'x' && 'Status: Done' != ''",
            "a status prefix in single quotes": "if: startsWith(x, 'status: ')",
            "a status prefix in double quotes": 'if: startsWith(x, "status:")',
            "the event label": "run: echo ${{ github.event.label.name }}",
            "the event label list": "if: contains(github.event.issue.labels.*.name, 'bug')",
            "the event file": "run: jq '.label.name' \"$GITHUB_EVENT_PATH\"",
            "a whole-event check": "if: contains(toJSON(github.event.issue), 'status: done')",
            "a run block comparing a label list": (
                "run: |\n  labels='${{ join(github.event.issue.labels.*.name) }}'\n"
                "  [[ \"$labels\" == *'status: done'* ]]"
            ),
            "an upper-case read": "run: echo ${{ GITHUB.EVENT.LABEL.NAME }}",
            "the whole event as JSON": "run: echo '${{ toJSON(github.event) }}' | jq .issue",
            "an index read of the label list": "if: github.event.issue['labels'] != ''",
            "an index read of the label": "if: github.event['label'].name == 'x'",
            "a label list from the CLI": "run: gh issue view 1 --json labels",
            "a label list from the API": "run: gh api repos/o/r/issues/1/labels",
        }
        for name, text in fixtures.items():
            with self.subTest(name=name):
                self.assertNotEqual([], status_label_reads(text))

    def test_the_three_role_label_conditions_are_allowed(self):
        text = "if: " + " || ".join(ROLE_LABEL_CONDITIONS)

        self.assertEqual([], status_label_reads(text))

    def test_a_role_label_condition_with_another_label_is_not_allowed(self):
        self.assertNotEqual(
            [], status_label_reads("if: contains(github.event.issue.labels.*.name, 'bug')")
        )

    def test_a_pull_request_label_read_is_not_a_status_label_read(self):
        text = "if: contains(github.event.pull_request.labels.*.name, 'approved')"

        self.assertEqual([], status_label_reads(text))

    def test_the_scan_reads_the_whole_text_not_single_lines(self):
        text = "run: |\n  labels=${{ github.event.\n  issue.labels }}\n  echo status: done"

        self.assertNotEqual([], status_label_reads(text))

    def test_comments_are_scanned_too(self):
        self.assertNotEqual([], status_label_reads("# remember status: done\non: push"))


class StatusSyncWorkflowTest(unittest.TestCase):
    """The status sync writes labels without the board secrets and never waits for the board."""

    @classmethod
    def setUpClass(cls):
        cls.text = STATUS_SYNC_WORKFLOW.read_text(encoding="utf-8")

    def test_the_workflow_follows_every_rule(self):
        self.assertEqual([], status_sync_problems(self.text))

    def test_each_rule_is_found_when_it_is_removed(self):
        breakages = {
            "workflow-level write permission": ("permissions:\n  contents: read\n",
                                                "permissions:\n  contents: read\n  issues: write\n"),
            "labels job without issue write": ("      issues: write\n", "      issues: read\n"),
            "the board job with issue write": ("      issues: read\n      pull-requests: read\n"
                                               "    concurrency:\n      group: project-status-board",
                                               "      issues: write\n      pull-requests: read\n"
                                               "    concurrency:\n      group: project-status-board"),
            "the unlabeled trigger": ("unlabeled", "labeled"),
            "labels-only flag": ("--labels-only", "--apply"),
            "board-only flag": ("--board-only", "--apply"),
            "the board-token action": ("uses: ./.github/actions/board-token", "uses: ./x"),
            "the labels concurrency group": ("project-status-labels", "project-status"),
            "the board concurrency group": ("project-status-board", "project-status"),
            "the fork trust condition": ("github.event.pull_request.head.repo.full_name == github.repository",
                                         "true"),
            "the default-branch gate": (DEFAULT_BRANCH_GATE, "true"),
            "the association condition": ("COLLABORATOR", "NOBODY"),
            "the Epic role-label condition": (ROLE_LABEL_CONDITIONS[0], "true"),
            "persist-credentials false": ("persist-credentials: false", "persist-credentials: true"),
            "the base commit checkout": ("github.event.pull_request.base.sha", "github.sha"),
        }
        for name, (old, new) in breakages.items():
            with self.subTest(name=name):
                self.assertIn(old, self.text)
                self.assertNotEqual([], status_sync_problems(self.text.replace(old, new)))

    def test_a_secret_or_a_foreign_action_in_the_labels_job_is_found(self):
        labels = job_block(self.text, "labels")
        for name, addition in (
            ("a secret", "      - run: echo ${{ secrets.EXAMPLE }}\n"),
            ("all secrets as JSON", "      - run: echo '${{ toJSON(secrets) }}'\n"),
            ("a secret by index", "      - run: echo '${{ secrets['EXAMPLE'] }}'\n"),
            ("a foreign action", "      - uses: example/other-action@v1\n"),
        ):
            with self.subTest(name=name):
                changed = self.text.replace(labels, labels + addition)
                self.assertNotEqual([], status_sync_problems(changed))

    def test_the_two_jobs_have_the_same_condition(self):
        self.assertIsNotNone(job_condition(job_block(self.text, "labels")))
        self.assertEqual(
            job_condition(job_block(self.text, "labels")),
            job_condition(job_block(self.text, "board")),
        )
        changed = self.text.replace("'Planning'))\n    runs-on", "'Planning') || true)\n    runs-on", 1)
        self.assertNotEqual([], status_sync_problems(changed))

    def test_a_dependency_between_the_jobs_is_found(self):
        changed = self.text.replace("  board:\n", "  board:\n    needs: labels\n")
        self.assertNotEqual([], status_sync_problems(changed))
        changed = self.text.replace("  labels:\n", "  labels:\n    needs: board\n")
        self.assertNotEqual([], status_sync_problems(changed))

    def test_the_head_ref_outside_env_is_found(self):
        changed = self.text.replace("PR_HEAD_REF: ${{ github.event.pull_request.head.ref }}",
                                    "PR_HEAD_REF: ok\n        X: ${{ github.event.pull_request.head.ref }}")
        self.assertNotEqual([], status_sync_problems(changed))


class StatusLabelNamesInScriptsTest(unittest.TestCase):
    """Only the scripts that write or show status labels name them (FR-020)."""

    @staticmethod
    def names_a_status_label(text):
        """True when the code spells a status label or uses the shared names that hold them."""
        names = {bootstrap_github.ascii_lowercase(name) for name in bootstrap_github.STATUS_LABELS}
        for node in ast.walk(ast.parse(text)):
            if isinstance(node, ast.Constant) and isinstance(node.value, str):
                value = bootstrap_github.ascii_lowercase(node.value)
                if value in names or value.startswith("status:"):
                    return True
            used_name = (
                node.id if isinstance(node, ast.Name)
                else node.attr if isinstance(node, ast.Attribute)
                else node.name if isinstance(node, ast.alias)
                else None
            )
            if used_name in SHARED_STATUS_LABEL_NAMES:
                return True
        return False

    def test_only_the_status_scripts_name_a_status_label(self):
        offenders = [
            path.name for path in sorted(SCRIPTS.glob("*.py"))
            if not path.name.startswith("test_") and path.name not in STATUS_LABEL_SCRIPTS
            and self.names_a_status_label(path.read_text(encoding="utf-8"))
        ]

        self.assertEqual([], offenders)

    def test_the_scan_finds_a_name_and_a_prefix_in_a_string_literal(self):
        self.assertTrue(self.names_a_status_label('LABEL = "status: done"'))
        self.assertTrue(self.names_a_status_label('PREFIX = "Status: "'))
        self.assertFalse(self.names_a_status_label('TEXT = "# Roadmap [status: planned]"'))

    def test_the_scan_finds_a_use_of_the_shared_names_and_a_prefix_without_a_space(self):
        fixtures = {
            "an attribute read": "import bootstrap_github\nDONE = bootstrap_github.STATUS_LABELS[-1]",
            "a name read": "def pick(STATUS_LABELS):\n    return STATUS_LABELS[0]",
            "an import": "from bootstrap_github import STATUS_LABELS",
            "an aliased import": "from bootstrap_github import STATUS_LABELS as NAMES",
            "the board map": "def f(sync):\n    return sync.STATUS_LABEL_OF_BOARD_STATUS['Done']",
            "a prefix without a space": 'PREFIX = "status:"',
            "an upper-case prefix": 'PREFIX = "STATUS:done"',
        }
        for name, text in fixtures.items():
            with self.subTest(name=name):
                self.assertTrue(self.names_a_status_label(text))
        self.assertFalse(self.names_a_status_label('TEXT = "statuses"; OTHER = "x"'))

    def test_the_status_scripts_do_name_status_labels(self):
        named = [
            name for name in STATUS_LABEL_SCRIPTS
            if (SCRIPTS / name).exists()
            and self.names_a_status_label((SCRIPTS / name).read_text(encoding="utf-8"))
        ]

        self.assertEqual(sorted(STATUS_LABEL_SCRIPTS), sorted(named))


if __name__ == "__main__":
    unittest.main()
