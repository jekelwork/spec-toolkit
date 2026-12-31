"""The Actions policy of `bootstrap.py github`, which allows `pull_request_target` on a public
repository for the workflows that run only base-branch code, and the two checks that keep the
policy in step with the workflow files."""

import copy
from pathlib import Path
import re
import sys
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))

import bootstrap_github  # noqa: E402
from fake_github import SETTINGS_REPO, FakeGitHub  # noqa: E402
from test_bootstrap_github import GitHubTestCase  # noqa: E402

WORKFLOWS = Path(__file__).resolve().parent.parent / ".github" / "workflows"
POLICIES_PATH = f"repos/{SETTINGS_REPO}/actions/policies"
POLICY_NAME = "Allow pull_request_target for base-only workflows"
# The script's own lists: a project that adds a workflow changes only those. The guard tests
# below compare them with the workflow files.
WANTED_PATHS = list(bootstrap_github.ACTIONS_POLICY_WORKFLOW_PATHS)
WANTED_EVENTS = list(bootstrap_github.ACTIONS_POLICY_ALLOWED_EVENTS)
WANTED_BODY = {
    "name": POLICY_NAME,
    "enforcement": "active",
    "conditions": {"workflow_path": {"include": WANTED_PATHS, "exclude": []}},
    "rules": [{"type": "restrict_action_events",
               "parameters": {"allowed_events": WANTED_EVENTS}}],
}


def fake_with_applied_settings(test):
    """A fake whose labels, board, ruleset and fork approval already match; its policy does too."""
    run = FakeGitHub()
    code, _, err = test.github(run, "--apply")
    test.assertEqual(0, code, err)
    run.writes.clear()
    run.request_bodies.clear()
    run.actions_policy_calls.clear()
    return run


def policy_bodies(run):
    """(method, path, body) of every policy write."""
    return [(argv[argv.index("-X") + 1], argv[argv.index("-X") + 2], body)
            for argv, body in run.request_bodies if "/actions/policies" in " ".join(argv)]


class ActionsPolicyPlanTest(GitHubTestCase):
    def test_apply_creates_the_policy_on_a_public_repository_without_one(self):
        run = fake_with_applied_settings(self)
        run.actions_policies = []

        code, out, err = self.github(run, "--apply")

        self.assertEqual(0, code, err)
        self.assertIn(f'Actions: create policy "{POLICY_NAME}"', out)
        self.assertEqual([("POST", POLICIES_PATH, WANTED_BODY)], policy_bodies(run))

    def test_every_policy_call_sends_the_documented_api_version(self):
        run = fake_with_applied_settings(self)
        run.actions_policies[0]["enforcement"] = "disabled"

        self.github(run, "--apply")

        self.assertEqual(3, len(run.actions_policy_calls))  # list, read, write
        for argv in run.actions_policy_calls:
            self.assertEqual("X-GitHub-Api-Version: 2026-03-10", argv[argv.index("-H") + 1])

    def test_check_reports_a_missing_policy_and_writes_nothing(self):
        run = fake_with_applied_settings(self)
        run.actions_policies = []

        code, out, _ = self.github(run, "--check")

        self.assertEqual(1, code)
        self.assertIn(f'Actions: create policy "{POLICY_NAME}"', out)
        self.assertEqual([], run.writes)

    def test_a_matching_policy_is_nothing_to_change(self):
        run = fake_with_applied_settings(self)

        code, out, _ = self.github(run, "--check")

        self.assertEqual(0, code, out)
        self.assertIn("Nothing to change: labels, board, views, ruleset, fork PR approval and "
                      "Actions policy match.", out)
        self.assertEqual([POLICIES_PATH + "?has_parents=false&per_page=100",
                          POLICIES_PATH + "/20"],
                         [argv[-1] for argv in run.actions_policy_calls])

    def test_the_order_of_paths_and_events_is_not_a_difference(self):
        run = fake_with_applied_settings(self)
        policy = run.actions_policies[0]
        policy["conditions"]["workflow_path"]["include"].reverse()
        policy["rules"][0]["parameters"]["allowed_events"].reverse()

        code, out, _ = self.github(run, "--check")

        self.assertEqual(0, code, out)

    def test_an_update_says_in_plain_words_what_differs(self):
        run = fake_with_applied_settings(self)
        policy = run.actions_policies[0]
        policy["enforcement"] = "disabled"
        missing_path, *kept_paths = WANTED_PATHS
        missing_event, *kept_events = WANTED_EVENTS
        policy["conditions"]["workflow_path"] = {
            "include": [*kept_paths, ".github/workflows/sample-unwanted.yml"],
            "exclude": [".github/workflows/sample-excluded.yml"]}
        policy["rules"][0]["parameters"]["allowed_events"] = [*kept_events, "sample_event"]

        code, out, _ = self.github(run, "--check")

        self.assertEqual(1, code)
        self.assertIn(
            f'Actions: update policy "{POLICY_NAME}": enforcement disabled → active; '
            f"add workflow {missing_path}; "
            "remove workflow .github/workflows/sample-unwanted.yml; "
            "stop excluding .github/workflows/sample-excluded.yml; "
            f"allow event {missing_event}; stop allowing event sample_event", out)

    def test_an_update_puts_the_wanted_values_to_the_policy_by_id(self):
        run = fake_with_applied_settings(self)
        run.actions_policies[0]["conditions"]["workflow_path"]["include"] = []

        code, _, err = self.github(run, "--apply")

        self.assertEqual(0, code, err)
        self.assertEqual([("PUT", POLICIES_PATH + "/20", WANTED_BODY)], policy_bodies(run))

    def test_an_update_keeps_the_other_rules_of_the_policy(self):
        run = fake_with_applied_settings(self)
        run.actions_policies[0]["rules"] = [{"type": "require_lockfile"}]

        self.github(run, "--apply")

        self.assertEqual([{"type": "require_lockfile"}, *WANTED_BODY["rules"]],
                         run.actions_policies[0]["rules"])

    def test_other_policies_are_left_alone(self):
        run = fake_with_applied_settings(self)
        other = {**FakeGitHub.matching_actions_policy(), "id": 7, "name": "Someone else's",
                 "enforcement": "disabled"}
        run.actions_policies = [copy.deepcopy(other)]

        self.github(run, "--apply")

        self.assertEqual(other, run.actions_policies[0])
        self.assertEqual(["POST"], [method for method, _, _ in policy_bodies(run)])

    def test_a_private_repository_gets_no_policy_call_and_no_note(self):
        for arguments in (("--check",), ("--apply",), ("--check", "--no-board")):
            with self.subTest(arguments=arguments):
                run = FakeGitHub()
                run.private = True

                _, out, err = self.github(run, *arguments)

                self.assertEqual([], run.actions_policy_calls)
                self.assertNotIn("Actions policy not checked", out + err)

    def test_check_no_board_makes_no_policy_call_and_still_reports_a_changed_ruleset(self):
        run = fake_with_applied_settings(self)
        run.actions_policies = []
        self.managed(run)["enforcement"] = "disabled"

        code, out, _ = self.github(run, "--check", "--no-board")

        self.assertEqual(1, code)
        self.assertIn("Ruleset: enforcement disabled → active", out)
        self.assertIn("Note: Actions policy not checked with --no-board: run "
                      "`bootstrap.py github --check` as a repository admin", out)
        self.assertEqual([], run.actions_policy_calls)

    def test_check_no_board_does_not_claim_the_policy_matches(self):
        run = fake_with_applied_settings(self)

        code, out, _ = self.github(run, "--check", "--no-board")

        self.assertEqual(0, code, out)
        self.assertIn("Nothing to change: labels, ruleset and fork PR approval match.", out)

    def test_a_project_without_a_board_still_gets_the_policy(self):
        (self.root / "project-context.toml").write_text(
            '[project]\nname = "widgets"\n\n[review]\nrequired_approvals = 1\n')
        run = FakeGitHub()
        run.actions_policies = []

        self.github(run, "--apply")
        code, out, _ = self.github(run, "--check")

        self.assertEqual([("POST", POLICIES_PATH, WANTED_BODY)], policy_bodies(run))
        self.assertEqual(0, code, out)
        self.assertIn("Nothing to change: labels, ruleset, fork PR approval and Actions policy "
                      "match.", out)


class ActionsPolicyRefusedTest(GitHubTestCase):
    def assert_manual_steps(self, err):
        for text in ("Settings → Actions → Policies", POLICY_NAME, "enforcement Active",
                     *WANTED_PATHS, *WANTED_EVENTS):
            self.assertIn(text, err)

    def test_a_refused_read_is_an_error_with_the_manual_steps(self):
        for refusal in ("gh: Forbidden (HTTP 403)", "gh: Not Found (HTTP 404)"):
            with self.subTest(refusal=refusal):
                run = FakeGitHub()
                run.actions_policy_error = (refusal, True)

                code, _, err = self.github(run, "--check")

                self.assertEqual(2, code)
                self.assertIn("cannot read the Actions policies", err)
                self.assert_manual_steps(err)

    def test_a_refused_write_is_an_error_with_the_manual_steps(self):
        run = fake_with_applied_settings(self)
        run.actions_policies = []
        run.actions_policy_error = ("gh: Forbidden (HTTP 403)", False)

        code, _, err = self.github(run, "--apply")

        self.assertEqual(2, code)
        self.assertIn("failed: Actions: Could not write the Actions policy", err)
        self.assert_manual_steps(err)

    def test_another_failure_is_not_reported_as_missing_rights(self):
        run = FakeGitHub()
        run.actions_policy_error = ("gh: Server Error (HTTP 500)", True)

        code, _, err = self.github(run, "--check")

        self.assertEqual(2, code)
        self.assertIn("HTTP 500", err)
        self.assertNotIn("Settings → Actions", err)


ADD_TO_CONSTANTS_HELP = (
    "The Actions policy trusts the pull_request_target workflows by path, and the files no longer "
    "match it. Check that the workflow runs only base-branch code, add its path and events to "
    "ACTIONS_POLICY_WORKFLOW_PATHS and ACTIONS_POLICY_ALLOWED_EVENTS in "
    "scripts/bootstrap_github.py, then have an admin run "
    "`python3 scripts/bootstrap.py github --apply`.")
BASE_ONLY_REFS = (
    "${{ github.sha }}",
    "${{ github.event_name == 'pull_request_target' && github.event.pull_request.base.sha "
    "|| github.event.repository.default_branch }}",
)
# One value of a command line or URL: an expression, a quoted string or a plain word.
SHELL_WORD = r"""(?:\$\{\{[^}]*\}\}|"[^"]*"|'[^']*'|\S+)"""
OTHER_CODE_SOURCES = (
    # `git`, then any options (`-C <dir>`, `-c <name=value>`, `--no-pager`), then the command.
    rf"\bgit(?:\s+-[Cc]\s+{SHELL_WORD}|\s+-\S+)*\s+(?:fetch|checkout|pull|switch|clone|apply)\b",
    r"\bgh\s+pr\s+(?:checkout|diff)\b",
    r"refs/pull",
    rf"\bpull/{SHELL_WORD}/(?:head|merge)\b",
    # The branch name and the head repository's name are read as data; nothing else of the head is.
    r"pull_request\.head\b(?!\.ref\b|\.repo\.full_name\b)",
)


def lines_without_comments(text):
    """The workflow's lines with YAML and shell comments removed."""
    return [re.sub(r"(^|\s)#.*$", "", line).rstrip() for line in text.splitlines()]


def workflow_trigger_events(text):
    """The events of a workflow's `on:`, written as a string, list or mapping. A shape this does
    not read fails the test rather than counting as no events."""
    lines = lines_without_comments(text)
    for index, line in enumerate(lines):
        header = re.match(r"""(?:on|"on"|'on')\s*:\s*(.*)$""", line)
        if header:
            break
    else:
        raise AssertionError("no `on:` found in the workflow")
    value = header.group(1).strip()
    if value.startswith("["):
        flow = " ".join([value, *lines[index + 1:]]).partition("]")[0].lstrip("[")
        return {item.strip().strip("\"'") for item in flow.split(",") if item.strip()}
    if value:
        if not re.fullmatch(r"""["']?[a-z_]+["']?""", value):
            raise AssertionError(f"cannot read `on: {value}`")
        return {value.strip("\"'")}
    events, child_indent = set(), None
    for line in lines[index + 1:]:
        if not line:
            continue
        indent = len(line) - len(line.lstrip())
        if indent == 0 and not line.startswith("-"):
            break
        child_indent = indent if child_indent is None else child_indent
        if indent != child_indent:
            continue
        child = re.match(r"""(?:-\s+)?["']?([a-z_]+)["']?\s*(?::.*)?$""", line.strip())
        if not child:
            raise AssertionError(f"cannot read the trigger line {line.strip()!r}")
        events.add(child.group(1))
    return events


def pull_request_target_triggers(texts):
    """(paths that trigger on pull_request_target, every event those trigger on) of `texts`."""
    paths, events = set(), set()
    for path, text in texts.items():
        found = workflow_trigger_events(text)
        if "pull_request_target" in found:
            paths.add(path)
            events |= found
    return paths, events


def policy_drift_errors(texts):
    """[] when the policy constants name exactly what `texts` (path -> workflow text) declare."""
    paths, events = pull_request_target_triggers(texts)
    errors = []
    if paths != set(bootstrap_github.ACTIONS_POLICY_WORKFLOW_PATHS):
        errors.append(f"pull_request_target workflows are {sorted(paths)}. {ADD_TO_CONSTANTS_HELP}")
    if events != set(bootstrap_github.ACTIONS_POLICY_ALLOWED_EVENTS):
        errors.append(f"their events are {sorted(events)}. {ADD_TO_CONSTANTS_HELP}")
    return errors


def checkout_steps(lines):
    """The lines of every step that uses actions/checkout."""
    for index, line in enumerate(lines):
        found = re.match(r"(\s*(?:-\s+)?)uses:\s*[\"']?actions/checkout@", line)
        if not found:
            continue
        dash_indent = len(found.group(1)) - 2
        start = index
        while start > 0 and not lines[start].startswith(" " * dash_indent + "- "):
            start -= 1
        end = index + 1
        while end < len(lines) and (
                not lines[end] or len(lines[end]) - len(lines[end].lstrip()) > dash_indent):
            end += 1
        yield lines[start:end]


def run_commands(lines):
    """The text of every `run:` of the workflow, inline or block."""
    for index, line in enumerate(lines):
        found = re.match(r"(\s*(?:-\s+)?)run:(.*)$", line)
        if not found:
            continue
        end = index + 1
        while end < len(lines) and (
                not lines[end] or len(lines[end]) - len(lines[end].lstrip()) > len(found.group(1))):
            end += 1
        yield "\n".join([found.group(2), *lines[index + 1:end]])


def pull_request_code_errors(text):
    """What in a `pull_request_target` workflow could run the pull request's own code."""
    lines = lines_without_comments(text)
    errors = []
    steps = list(checkout_steps(lines))
    if len(steps) != sum("actions/checkout@" in line for line in lines):
        errors.append("a checkout is written in a way this check cannot read")
    # In `env:` the head branch's name is data; inside a command it is not.
    errors += ["a `run:` command uses github.head_ref"
               for command in run_commands(lines) if "github.head_ref" in command]
    for step in steps:
        body = "\n".join(step)
        refs = re.findall(r"^\s+ref:\s*(.+)$", body, re.M)
        if len(refs) != 1 or refs[0] not in BASE_ONLY_REFS:
            errors.append(f"a checkout must have a base-only `ref`, found {refs}")
        if re.search(r"\brepository:", body):
            errors.append("a checkout must not set `repository:`")
    joined = "\n".join(lines)
    errors += [f"gets pull request code: {found.group(0)}"
               for pattern in OTHER_CODE_SOURCES for found in re.finditer(pattern, joined)]
    return errors


def base_only_errors(texts):
    """path -> errors, for each workflow of the policy that could run pull request code."""
    found = {path: pull_request_code_errors(texts[path])
             for path in bootstrap_github.ACTIONS_POLICY_WORKFLOW_PATHS}
    return {path: errors for path, errors in found.items() if errors}


def read_workflow_texts():
    return {f".github/workflows/{path.name}": path.read_text(encoding="utf-8")
            for pattern in ("*.yml", "*.yaml") for path in sorted(WORKFLOWS.glob(pattern))}


# The workflows the toolkit ships, each with a checkout the base-only check must find.
TOOLKIT_WORKFLOWS_WITH_CHECKOUT = (
    ".github/workflows/pr-blast-radius.yml",
    ".github/workflows/pr-conventions.yml",
    ".github/workflows/roadmap-gate.yml",
    ".github/workflows/sync-project-status.yml",
)


SAFE_STEP = """\
on:
  pull_request_target:
jobs:
  a:
    steps:
      - name: Get the code
        uses: actions/checkout@abc # v7
        with:
          ref: ${{ github.sha }}
      - run: echo done
"""


class WorkflowPolicyGuardTest(unittest.TestCase):
    def test_the_policy_names_every_pull_request_target_workflow_and_its_events(self):
        self.assertEqual([], policy_drift_errors(read_workflow_texts()))

    def test_every_way_to_write_on_is_read(self):
        for text, events in (
            ("on: push\n", {"push"}),
            ('"on": pull_request_target # why\n', {"pull_request_target"}),
            ("on: [push, 'issues']\n", {"push", "issues"}),
            ("on: [push,\n  issues]\njobs: {}\n", {"push", "issues"}),
            ("on:\n  - push\n  - issues\njobs:\n", {"push", "issues"}),
            ("on:\n- push\njobs:\n", {"push"}),
            ("'on':\n  push:\n    branches: [main]\n  # note\n  schedule:\n"
             "    - cron: '1 * * * *'\njobs:\n  a:\n", {"push", "schedule"}),
        ):
            with self.subTest(text=text):
                self.assertEqual(events, workflow_trigger_events(text))

    def test_an_unreadable_on_fails_instead_of_passing(self):
        for text in ("on: {push: null}\n", "jobs: {}\n"):
            with self.subTest(text=text):
                with self.assertRaises(AssertionError):
                    workflow_trigger_events(text)

    def test_a_new_pull_request_target_workflow_or_trigger_is_drift(self):
        texts = read_workflow_texts()
        new_workflow = {**texts, ".github/workflows/new.yaml": "on: pull_request_target\n"}
        new_trigger = {**texts, ".github/workflows/roadmap-gate.yml":
                       "on: [pull_request_target, release]\n"}

        for broken in (new_workflow, new_trigger):
            errors = policy_drift_errors(broken)
            self.assertEqual(1, len(errors), errors)
            self.assertIn("then have an admin run `python3 scripts/bootstrap.py github --apply`",
                          errors[0])

    def test_pull_request_target_workflows_run_only_base_branch_code(self):
        self.assertEqual({}, base_only_errors(read_workflow_texts()))

    def test_the_base_only_check_finds_the_checkouts(self):
        texts = {**read_workflow_texts(), "SAFE_STEP": SAFE_STEP}
        for path in (*TOOLKIT_WORKFLOWS_WITH_CHECKOUT, "SAFE_STEP"):
            with self.subTest(path=path):
                self.assertTrue(list(checkout_steps(lines_without_comments(texts[path]))))

    def test_a_checkout_written_in_a_way_the_check_cannot_read_is_reported(self):
        flow_step = "    steps:\n      - {uses: actions/checkout@abc}\n"

        self.assertNotEqual([], pull_request_code_errors(flow_step))

    def test_an_added_workflow_without_a_checkout_passes_once_it_is_listed(self):
        path = ".github/workflows/sample-labeler.yml"
        labeler = ("on: pull_request_target\njobs:\n  a:\n    steps:\n"
                   "      - uses: actions/labeler@abc\n")
        texts = {**read_workflow_texts(), path: labeler}
        listed = (*bootstrap_github.ACTIONS_POLICY_WORKFLOW_PATHS, path)

        with mock.patch.object(bootstrap_github, "ACTIONS_POLICY_WORKFLOW_PATHS", listed):
            self.assertEqual([], policy_drift_errors(texts))
            self.assertEqual({}, base_only_errors(texts))

    def test_each_way_to_get_pull_request_code_is_reported(self):
        self.assertEqual([], pull_request_code_errors(SAFE_STEP))
        ref = "          ref: ${{ github.sha }}\n"
        for name, broken in (
            ("no ref", SAFE_STEP.replace(ref, "          persist-credentials: false\n")),
            ("head ref", SAFE_STEP.replace("github.sha", "github.event.pull_request.head.sha")),
            ("other ref", SAFE_STEP.replace("github.sha", "github.head_ref")),
            ("repository", SAFE_STEP.replace(ref, ref + "          repository: a/fork\n")),
            ("git fetch", SAFE_STEP + "      - run: git fetch origin x\n"),
            ("git checkout", SAFE_STEP + "      - run: git checkout x\n"),
            ("gh pr checkout", SAFE_STEP + "      - run: gh pr checkout 1\n"),
            ("refs/pull", SAFE_STEP + "      - run: curl refs/pull/1/head\n"),
            ("head repository url",
             SAFE_STEP + "      - run: echo ${{ github.event.pull_request.head.repo.clone_url }}\n"),
        ):
            with self.subTest(name=name):
                self.assertNotEqual([], pull_request_code_errors(broken))

    def test_each_command_that_gets_pull_request_code_is_reported(self):
        for command in (
            "git pull origin x",
            "git clone https://example.invalid/a/b",
            "git switch x",
            "git apply change.patch",
            "git -C dir fetch origin x",
            "git -C dir checkout x",
            "git -C ${{ github.workspace }} pull",
            'git -C "$DIR" --no-pager switch x',
            "gh pr diff 1",
            "curl https://example.invalid/pull/1/head",
            "curl https://example.invalid/pull/${{ github.event.number }}/head",
            'curl "https://example.invalid/pull/$PR_NUMBER/head"',
            "echo ${{ github.head_ref }}",
            "|\n          set -e\n          echo ${{ github.head_ref }}",
        ):
            with self.subTest(command=command):
                self.assertNotEqual(
                    [], pull_request_code_errors(SAFE_STEP + f"      - run: {command}\n"))

    def test_reading_the_head_ref_as_data_is_not_reported(self):
        for step in (
            "      - env:\n          HEAD: ${{ github.head_ref }}\n        run: echo \"$HEAD\"\n",
            "      - run: echo done\n        env:\n          HEAD: ${{ github.head_ref }}\n",
            '      - run: git update-ref refs/remotes/origin/main "$GITHUB_SHA"\n',
        ):
            with self.subTest(step=step):
                self.assertEqual([], pull_request_code_errors(SAFE_STEP + step))


if __name__ == "__main__":
    unittest.main()
