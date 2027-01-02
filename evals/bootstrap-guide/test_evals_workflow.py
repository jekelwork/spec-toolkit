"""Guards the source-only workflow that runs the evaluation's unit tests (research D1, FR-009)."""

import os
import re
import subprocess
import tempfile
import unittest
from pathlib import Path

EVALS = Path(__file__).resolve().parents[1]
WORKFLOW = EVALS.parent / ".github/workflows/evals.yml"
TOOLKIT_WORKFLOW = WORKFLOW.with_name("toolkit.yml")
SETUP_NODE = re.compile(r"uses:\s*(actions/setup-node@[0-9a-f]{40})")
USES = re.compile(r"^\s*(?:-\s+)?uses:\s*(\S+)([^\n]*)", re.MULTILINE)
PINNED = re.compile(r"^[\w.-]+/[\w.-]+(?:/[\w./-]+)?@[0-9a-f]{40}$")
VERSION_COMMENT = re.compile(r"^\s+# v\d+(\.\d+)*\s*$")
# `-P`: the checkout's own directory is not put first on `sys.path`, so a top-level `unittest`
# package cannot stand in for the standard library.
COMMAND = "python3 -P -m unittest discover -s evals/{name} -p 'test_*.py'"
JOB_NAME = "Evaluation unit tests"
# The only changes that skip the tests: the spec, the roadmap and the docs other than
# `docs/bootstrap.md`. Any other path, including a new one, runs them.
SKIP_PATTERN = r"'^(specs/|ROADMAP\.md$|docs/)'"
CHANGES_STEP = re.compile(
    r"(?ms)^      - id: changes\n.*?^        run: \|\n((?:          [^\n]*\n)+)"
)
GIT_ENV = {"GIT_CONFIG_GLOBAL": "/dev/null", "GIT_CONFIG_NOSYSTEM": "1"}


def git(cwd, *args):
    subprocess.run(
        ["git", "-c", "user.name=t", "-c", "user.email=t@example.invalid",
         "-c", "core.hooksPath=/dev/null", *args],
        cwd=cwd, check=True, capture_output=True, env={**os.environ, **GIT_ENV},
    )


def unpinned(text):
    bad = []
    for ref, rest in USES.findall(text):
        ref = ref.strip("'\"")
        if not PINNED.match(ref) or not VERSION_COMMENT.match(rest):
            bad.append(ref)
    return bad


class EvalsWorkflowTest(unittest.TestCase):
    def setUp(self):
        self.text = WORKFLOW.read_text(encoding="utf-8")
        self.code = "\n".join(re.sub(r"\s#.*$", "", line) for line in self.text.splitlines())

    def test_triggers_on_pull_requests_only_without_path_filters(self):
        # GitHub sends `edited` when a pull request gets another target branch.
        triggers = re.findall(r"(?m)^on:\n((?:  .*\n)+)", self.code)
        self.assertEqual(len(triggers), 1)
        self.assertEqual(
            [line for line in triggers[0].splitlines() if line.strip()],
            ["  pull_request:", "    types: [opened, reopened, synchronize, edited]"],
        )
        self.assertNotRegex(self.code, r"(?m)^\s*push:")
        self.assertNotRegex(self.code, r"\bpaths(-ignore)?:")

    def test_permissions_are_contents_read_only(self):
        self.assertRegex(self.text, r"(?m)^permissions:\n  contents: read\n(?!  )")
        self.assertEqual(len(re.findall(r"(?m)^\s*permissions:", self.text)), 1)
        self.assertNotRegex(self.code, r"(?m)^\s+[\w-]+: write\b")

    def test_references_no_secrets(self):
        self.assertNotIn("secrets.", self.text)

    def test_pins_every_action_and_keeps_no_credentials(self):
        self.assertTrue(USES.search(self.text))
        self.assertEqual(unpinned(self.text), [])
        self.assertEqual(
            self.text.count("persist-credentials: false"),
            self.text.count("actions/checkout@"),
        )

    def test_has_a_change_check_and_the_test_job_with_a_stable_name(self):
        jobs = self.text.split("\njobs:\n", 1)[1]
        self.assertEqual(
            re.findall(r"(?m)^  ([\w-]+):\s*$", jobs), ["changes", "evaluation-unit-tests"]
        )
        self.assertEqual(re.findall(r"(?m)^    name: (.+)$", jobs), ["Changed files", JOB_NAME])

    def test_the_test_job_is_skipped_not_filtered_when_nothing_relevant_changed(self):
        # A required check whose workflow never starts blocks the pull request; a skipped job
        # counts as passed, so the skip happens in the job, not through `paths:`.
        tests = self.text.split("\n  evaluation-unit-tests:\n", 1)[1]
        self.assertRegex(tests, r"(?m)^    needs: changes$")
        # Fails closed: only an explicit `false` skips, so a failed or timed-out `changes` job
        # (no output) runs the tests instead of reporting the required check as passed.
        self.assertRegex(
            tests,
            r"(?m)^    if: \$\{\{ !cancelled\(\) && "
            r"needs\.changes\.outputs\.evals != 'false' \}\}$",
        )

    def test_the_change_check_diffs_the_merge_commit_against_its_first_parent(self):
        changes = self.text.split("\n  changes:\n", 1)[1].split("\n  evaluation-unit-tests:\n")[0]
        self.assertRegex(changes, r"(?m)^          fetch-depth: 2$")
        self.assertIn(
            "git diff --no-renames --name-only HEAD^1 HEAD", CHANGES_STEP.search(self.text).group(1)
        )

    def test_every_job_has_a_timeout_of_at_most_15_minutes(self):
        found = re.findall(r"(?m)^    timeout-minutes: (\d+)$", self.text)
        self.assertEqual(len(found), 2)
        self.assertTrue(all(int(n) <= 15 for n in found), found)

    def test_the_change_check_skips_only_the_listed_paths(self):
        script = CHANGES_STEP.search(self.text)
        self.assertIsNotNone(script)
        self.assertIn(SKIP_PATTERN, script.group(1))
        self.assertIn("grep -qFx 'docs/bootstrap.md'", script.group(1))
        self.assertIn("--no-renames", script.group(1))

    def test_no_job_or_step_changes_the_shell(self):
        # The change check is also tested under pipefail below, but the workflow keeps GitHub's
        # default `bash -e {0}` so a change of shell is a reviewed, deliberate edit.
        self.assertNotRegex(self.text, r"(?m)^\s*(shell|defaults):")

    def test_the_change_check_uses_no_pipe(self):
        # Under pipefail a pipe into `grep -q` can end on SIGPIPE and skip the tests; `||` and the
        # `|` inside a quoted pattern are fine.
        code = re.sub(r"(?m)^\s*#.*$", "", CHANGES_STEP.search(self.text).group(1))
        script = re.sub(r"'[^']*'", "''", code)
        self.assertNotRegex(script, r"(?<!\|)\|(?!\|)")
        # Positive control: the same check sees the pipe the review warned about.
        self.assertRegex(
            re.sub(r"'[^']*'", "''", "echo \"$changed\" | grep -qFx 'docs/bootstrap.md'"),
            r"(?<!\|)\|(?!\|)",
        )

    def change_check(self, tmp, changed=None, base=("README.md",), moves=(), shell="-e"):
        """Runs the workflow's change check in a scratch repository under `bash <shell>`: a base
        commit with `base`, then (unless `changed` is None) one commit that writes `changed` and
        `git mv`s each (old, new) pair in `moves`. Returns what it wrote to the output."""
        script = "\n".join(
            line[10:] for line in CHANGES_STEP.search(self.text).group(1).splitlines()
        )
        repo = Path(tmp) / "repo"
        repo.mkdir()
        git(repo, "init", "-q")
        for name in base:
            (repo / name).parent.mkdir(parents=True, exist_ok=True)
            (repo / name).write_text(f"base content of {name}, long enough to be a rename\n")
        git(repo, "add", "-A")
        git(repo, "commit", "-qm", "base")
        if changed is not None:
            for name in changed:
                (repo / name).parent.mkdir(parents=True, exist_ok=True)
                (repo / name).write_text("change\n")
            for old, new in moves:
                (repo / new).parent.mkdir(parents=True, exist_ok=True)
                git(repo, "mv", old, new)
            git(repo, "add", "-A")
            git(repo, "commit", "-qm", "change", "--allow-empty")
        output = Path(tmp) / "output"
        env = {"PATH": os.environ["PATH"], "GITHUB_OUTPUT": str(output), **GIT_ENV}
        subprocess.run(
            ["bash", *shell.split(), "-c", script], cwd=repo, env=env, check=True,
            stderr=subprocess.DEVNULL,
        )
        return output.read_text()

    def check_both_shells(self, expected, **kwargs):
        for shell in ("-e", "-eo pipefail"):
            case = repr(kwargs)[:100]
            with self.subTest(shell=shell, case=case), tempfile.TemporaryDirectory() as tmp:
                self.assertEqual(self.change_check(tmp, shell=shell, **kwargs), expected)

    def test_the_change_check_runs_the_tests_for_any_other_change(self):
        for names in (["scripts/bootstrap.py"], ["evals/bootstrap-guide/run.py"], [".nvmrc"],
                      [".claude/skills"], [".gitignore"], ["AGENTS.md"], ["new-top-level.txt"],
                      ["docs/bootstrap.md"], ["docs/roadmap-format.md", "scripts/x.py"],
                      # git quotes a non-ASCII path (`"docs/\303\244.md"`), so it does not match
                      # `^docs/` and runs the tests: fail closed, not a docs-only skip.
                      ["docs/ä.md"]):
            self.check_both_shells("evals=true\n", changed=names)

    def test_a_move_out_of_a_tested_path_runs_the_tests(self):
        # Rename detection would list only the new path, `docs/x.py`, and skip the tests.
        for new in ("docs/x.py", "specs/x.py"):
            self.check_both_shells(
                "evals=true\n", changed=[], base=("scripts/x.py",), moves=(("scripts/x.py", new),)
            )

    def test_many_changed_files_run_the_tests_under_pipefail_too(self):
        # A pipe into `grep -q` could end early on SIGPIPE and fail open under pipefail.
        self.check_both_shells("evals=true\n", changed=[f"s/{n}" for n in range(3000)])

    def test_the_change_check_skips_the_tests_for_spec_roadmap_and_docs_changes(self):
        for names in (["docs/roadmap-format.md", "ROADMAP.md"], ["specs/004-x/plan.md"],
                      ["docs/publishing.md"]):
            self.check_both_shells("evals=false\n", changed=names)

    def test_an_empty_change_skips_the_tests(self):
        # The merge result equals the base: nothing the tests read has changed.
        self.check_both_shells("evals=false\n", changed=[])

    def test_the_change_check_runs_the_tests_when_the_diff_fails(self):
        # One commit and no parent: `git diff HEAD^1` fails, which must run the tests.
        self.check_both_shells("evals=true\n")

    def test_requires_python_3_11_or_newer(self):
        self.assertRegex(self.code, r"sys\.version_info\s*>=\s*\(3,\s*11\)")

    def test_runs_the_unit_tests_of_every_evaluation(self):
        evaluations = {path.parent.name for path in EVALS.glob("*/test_*.py")}
        self.assertLessEqual({"bootstrap-guide", "instruction-ablation"}, evaluations)
        for name in evaluations:
            with self.subTest(name):
                self.assertRegex(self.text, rf"(?m)^          {re.escape(COMMAND.format(name=name))}$")

    def test_sets_up_node_from_nvmrc_with_the_pin_toolkit_uses(self):
        # The export tests run the secret scan (`scripts/check-secrets.mjs`), which needs node.
        toolkit = SETUP_NODE.search(TOOLKIT_WORKFLOW.read_text(encoding="utf-8"))
        ours = SETUP_NODE.search(self.text)
        self.assertIsNotNone(toolkit)
        self.assertIsNotNone(ours)
        self.assertEqual(ours.group(1), toolkit.group(1))
        self.assertRegex(self.code, r"node-version-file: \.nvmrc")
        self.assertIn("package-manager-cache: false", self.code)

    def test_never_installs_or_starts_a_coding_agent(self):
        for word in ("claude", "codex", "copilot", "gemini", "npm ", "npx ", "pip "):
            with self.subTest(word=word):
                self.assertNotIn(word, self.code.lower())


if __name__ == "__main__":
    unittest.main()
