import contextlib
import io
import json
from pathlib import Path
import re
import shutil
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))

import bootstrap  # noqa: E402
import bootstrap_check  # noqa: E402
from bootstrap_start_testing import StartGitHub, make_start_repository  # noqa: E402
from display_text_testing import raw_unsafe  # noqa: E402
import fake_github  # noqa: E402
from fake_github import FakeGitHub  # noqa: E402
import gh_git  # noqa: E402
from test_bootstrap_github import APP_ON_PERSONAL, CONTEXT, RECOMMENDED  # noqa: E402

ROADMAP = (
    "## Planned Specs\n\n### 900 — Example  [status: planned]\n"
    "- **Description:** A test entry\n- **Outcome:** Done\n"
    "- **Scope (in):** Everything\n- **Depends on:** none\n"
)


AUTH_STATUS_CALL = ("auth", "status", "--active", "--hostname", "github.com")


class CheckGitHub(StartGitHub):
    """The `gh` fake of `acme/widgets` plus `gh auth status`, with switches for a missing or
    logged-out gh, and the reads the report's other steps make of a repository with no pull
    request and no issue."""

    def __init__(self, *args, gh="ok", **kwargs):
        super().__init__(*args, **kwargs)
        self.gh = gh

    def serves_settings_call(self, args):
        return (self.gh == "missing"
                or tuple(args[:2]) in (("auth", "status"), ("issue", "list"))
                or super().serves_settings_call(args))

    def answer_settings_call(self, argv, body, cwd):
        if self.gh == "missing":
            raise fake_github.scripted_command_error(
                "cannot run gh: No such file or directory", returncode=None)
        if argv[:3] == ["gh", "repo", "view"] and "defaultBranchRef" in argv:
            return json.dumps({"defaultBranchRef": {"name": "main"}})
        if argv[:3] == ["gh", "pr", "list"] and "--head" not in argv:
            return "[]"
        if argv[:3] == ["gh", "issue", "list"]:
            return "[]"
        if argv[:3] == ["gh", "api", "--paginate"] and argv[3].startswith(
                f"repos/{self.repository_name}/branches?"):
            return "".join(f"{branch}\n" for branch in self.branch_tips)
        if argv[:3] == ["gh", "auth", "status"]:
            assert argv[3:] == ["--active", "--hostname", "github.com"], argv
            if self.gh == "old":
                raise fake_github.scripted_command_error(
                    "unknown flag: --active\nUsage: gh auth status")
            if self.gh == "logged-out":
                raise fake_github.scripted_command_error(
                    "You are not logged into any GitHub hosts.")
            # the shape gh 2.x prints to stdout, with the line the scope check reads
            return ("github.com\n  ✓ Logged in to github.com account tester (keyring)\n"
                    "  - Active account: true\n"
                    "  - Token scopes: 'gist', 'project', 'repo'\n")
        return super().answer_settings_call(argv, body, cwd)


def snapshot(root):
    return sorted((str(p.relative_to(root)), p.read_bytes() if p.is_file() else None)
                  for p in root.rglob("*"))


class CheckTestCase(unittest.TestCase):
    def setUp(self):
        self.root = make_start_repository(self).root  # no `origin`
        (self.root / ".claude" / "agents").mkdir(parents=True)
        (self.root / ".claude" / "agents" / "a.md").write_text("x")
        files = ({Path(".claude/agents/a.md"): "x"}, [])
        for target, value in (("find_problems", []), ("expected_agent_files", files)):
            patcher = mock.patch.object(bootstrap_check.agent_setup, target, return_value=value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def write(self, approvals=1, constitution=True, roadmap=True):
        (self.root / "project-context.toml").write_text(CONTEXT.format(approvals=approvals))
        if constitution:
            (self.root / ".specify" / "memory").mkdir(parents=True)
            (self.root / ".specify" / "memory" / "constitution.md").write_text("# C\n")
        if roadmap:
            (self.root / "ROADMAP.md").write_text(ROADMAP)

    def check(self, github=None, *args, command=("check",)):
        github = github or CheckGitHub()
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err), \
                gh_git.using(gh=github):
            code = bootstrap.main([*command, *args], root=self.root, is_tty=False)
        self.out = out.getvalue()
        self.github = github
        return code

    def configured_github(self, secrets=("PROJECT_BOARD_TOKEN",)):
        github = CheckGitHub()
        github.secrets = list(secrets)
        with contextlib.redirect_stdout(io.StringIO()), gh_git.using(gh=github):
            self.assertEqual(
                bootstrap.main(["github", "--apply"], root=self.root, is_tty=False), 0)
        github.writes.clear()
        github.calls.clear()
        return github

    def line(self, text):
        """The first step line containing `text`; the header, which names the root, is skipped."""
        return next(line for line in self.out.splitlines()[1:] if text in line)


class StateTest(CheckTestCase):
    def test_fresh_repository_fails_and_names_the_first_actions(self):
        code = self.check()
        self.assertEqual(code, 1)
        self.assertIn("✗", self.line("project-context.toml"))
        self.assertIn("✗", self.line("onstitution"))
        self.assertIn("✗", self.line("ROADMAP.md"))
        for action in ("bootstrap.py init", "speckit-constitution", "roadmap-write"):
            self.assertIn(action, self.out)
        self.assertIn("–", self.line("GitHub settings"))  # needs project-context.toml first
        self.assertEqual(self.github.calls, [])

    def test_partial_setup_reports_each_step_and_fails(self):
        self.write(approvals=2, roadmap=False)
        code = self.check(self.configured_github())
        self.assertEqual(code, 1)
        self.assertIn("✓", self.line("project-context.toml"))
        self.assertIn("✓", self.line("onstitution"))
        self.assertIn("✗", self.line("ROADMAP.md"))
        self.assertIn("roadmap-write", self.out)
        self.assertNotIn("Start your first feature", self.out)

    def test_the_brief_line_follows_the_context_line_and_precedes_the_constitution_line(self):
        self.write(constitution=False)
        self.check(self.configured_github())
        lines = self.out.splitlines()
        positions = [next(i for i, line in enumerate(lines) if text in line)
                     for text in ("project-context.toml is", "Project brief", "Constitution is")]

        self.assertEqual(sorted(positions), positions)
        self.assertEqual(positions[0] + 1, positions[1])

    def test_a_missing_brief_is_a_failure_that_names_the_skill(self):
        self.write(constitution=False)
        self.assertEqual(self.check(self.configured_github()), 1)

        self.assertIn("✗", self.line("Project brief"))
        self.assertIn("Project brief is missing (project-brief.md)", self.out)
        self.assertIn("project-brief` skill", self.out[self.out.index("Project brief"):]
                      .splitlines()[1])

    def test_a_brief_or_a_constitution_makes_the_brief_line_ok(self):
        for name, constitution, brief in (("brief", False, True), ("constitution", True, False)):
            with self.subTest(name):
                self.setUp()
                self.write(constitution=constitution)
                if brief:
                    (self.root / "project-brief.md").write_text("# Brief\n")

                self.check(self.configured_github())

                self.assertIn("✓", self.line("Project brief"))

    def test_the_brief_line_says_why_it_is_not_needed(self):
        self.write()
        self.check(self.configured_github())
        self.assertIn("Project brief not needed: the constitution exists",
                      self.line("Project brief"))

    def test_the_brief_is_not_required_when_the_constitution_exists(self):
        self.write()
        self.assertEqual(self.check(self.configured_github()), 0, self.out)

    def test_missing_constitution_asks_for_the_approval_count(self):
        self.write(approvals=3, constitution=False)
        self.check(self.configured_github())
        self.assertIn("3", self.out[self.out.index("speckit-constitution"):].splitlines()[0])

    def test_invalid_context_is_a_failure_with_the_reason(self):
        (self.root / "project-context.toml").write_text("[project]\nname = 1\n")
        self.assertEqual(self.check(), 1)
        self.assertIn("✗", self.line("project-context.toml"))
        self.assertIn("bootstrap.py init", self.out)

    def test_invalid_roadmap_is_a_failure(self):
        self.write()
        (self.root / "ROADMAP.md").write_text("### 900 — Broken  [status: planned]\n")
        self.assertEqual(self.check(self.configured_github()), 1)
        self.assertIn("✗", self.line("ROADMAP.md"))

    def test_everything_done_passes_and_points_to_the_first_feature(self):
        self.write()
        code = self.check(self.configured_github())
        self.assertEqual(code, 0, self.out)
        self.assertNotIn("✗", self.out)
        self.assertIn("✓", self.line("GitHub settings"))
        self.assertIn("✓", self.line("oard credential"))
        self.assertIn("GitHub settings match (labels, board, views, ruleset, fork approval)",
                      self.line("GitHub settings"))
        self.assertIn("If you have not done so yet:", self.out)
        self.assertIn("Start your first feature", self.out)
        self.assertIn("speckit-specify", self.out)
        self.assertIn("docs/bootstrap.md#your-first-feature", self.out)
        for text in ("one bootstrap pull request", "gh workflow run sync-roadmap-issues.yml -f apply=false",
                     "gh workflow run sync-roadmap-issues.yml -f apply=true"):
            self.assertIn(text, self.out)

    def test_no_subcommand_runs_check(self):
        self.write()
        self.assertEqual(self.check(self.configured_github(), command=()), 0)
        self.assertIn("Start your first feature", self.out)


class GitHubStepTest(CheckTestCase):
    def test_drift_fails_and_points_to_the_preview(self):
        self.write()
        self.assertEqual(self.check(CheckGitHub()), 1)
        self.assertIn("✗", self.line("GitHub settings"))
        self.assertIn("bootstrap.py github", self.out)

    def test_weak_fork_pr_approval_is_drift(self):
        self.write()
        github = self.configured_github()
        github.fork_approval = "first_time_contributors"

        self.assertEqual(self.check(github), 1)
        self.assertIn("✗", self.line("GitHub settings"))
        self.assertIn("(1 change(s))", self.line("GitHub settings"))

    def test_a_missing_view_is_drift_and_its_lines_are_counted(self):
        self.write()
        github = self.configured_github()
        github.board["views"] = [FakeGitHub.view("View 1")]

        self.assertEqual(self.check(github), 1)
        self.assertIn("✗", self.line("GitHub settings"))
        self.assertIn("(3 change(s))", self.line("GitHub settings"))  # 2 creates, 1 delete

    def test_gh_missing_skips_with_a_note(self):
        self.write()
        self.assertEqual(self.check(CheckGitHub(gh="missing")), 0)
        self.assertIn("–", self.line("GitHub settings"))
        self.assertIn("gh", self.line("GitHub settings"))
        self.assertEqual([AUTH_STATUS_CALL], self.github.gh_calls())

    def test_gh_not_logged_in_skips_with_a_note(self):
        self.write()
        self.assertEqual(self.check(CheckGitHub(gh="logged-out")), 0)
        self.assertIn("gh auth login", self.out)
        self.assertIn("–", self.line("GitHub settings"))
        self.assertEqual([AUTH_STATUS_CALL], self.github.gh_calls())

    def test_an_old_gh_asks_for_an_upgrade_not_a_login(self):
        self.write()
        self.assertEqual(self.check(CheckGitHub(gh="old")), 0)
        self.assertEqual([AUTH_STATUS_CALL], self.github.gh_calls())
        self.assertIn("2.40", self.out)
        self.assertNotIn("not logged in", self.line("GitHub settings"))

    def test_a_github_error_is_a_failure_not_a_crash(self):
        self.write()
        self.assertEqual(self.check(CheckGitHub(board=False)), 1)
        self.assertIn("✗", self.line("GitHub settings"))
        self.assertIn("gh project create", self.out)


    def test_refused_weakening_counts_as_drift_and_is_not_a_credential_note(self):
        self.write(approvals=2)
        run = self.configured_github()
        self.write(approvals=1, constitution=False, roadmap=False)
        self.assertEqual(self.check(run), 1)
        self.assertIn("(1 change(s))", self.line("GitHub settings"))
        self.assertIn("✗", self.line("GitHub settings"))
        self.assertNotIn("--allow-weaken", self.line("oard credential"))


class CredentialStepTest(CheckTestCase):
    def test_missing_credential_is_optional_and_does_not_fail(self):
        self.write()
        self.assertEqual(self.check(self.configured_github(secrets=())), 0)
        line = self.line("oard credential")
        self.assertIn("–", line)
        self.assertNotIn("✗", line)
        self.assertIn("docs/bootstrap.md#board-credentials", self.out)

    def test_partial_app_credential_is_warned_about(self):
        self.write()
        self.assertEqual(self.check(self.configured_github(secrets=("PROJECT_STATUS_APP_ID",))), 0)
        self.assertIn("PROJECT_BOARD_APP_PRIVATE_KEY", self.out)

    def test_app_credential_is_ok(self):
        self.write()
        run = self.configured_github(
            secrets=("PROJECT_STATUS_APP_ID", "PROJECT_BOARD_APP_PRIVATE_KEY"))
        self.check(run)
        self.assertIn("✓", self.line("oard credential"))

    def test_an_organization_without_a_credential_shows_the_recommendation_as_the_note(self):
        self.write()

        self.assertEqual(0, self.check(self.configured_github(secrets=())))

        lines = self.out.splitlines()
        index = next(i for i, line in enumerate(lines) if "oard credential" in line)
        self.assertIn(RECOMMENDED, [line.strip() for line in lines[index + 1:index + 3]])

    def test_an_organization_with_a_token_keeps_the_title_and_shows_the_recommendation(self):
        self.write(approvals=0)

        self.assertEqual(0, self.check(self.configured_github()))

        self.assertIn("✓ 6. Board credential: PROJECT_BOARD_TOKEN configured", self.out)
        self.assertEqual(1, self.out.count(RECOMMENDED))

    def test_the_recommendation_comes_with_the_required_reviews_hint(self):
        self.write(approvals=1)

        self.check(self.configured_github())

        self.assertIn(RECOMMENDED, self.out)
        self.assertIn(self.HINT, self.out)

    def test_an_organization_with_the_app_shows_no_recommendation(self):
        self.write()

        self.check(self.configured_github(
            secrets=("PROJECT_STATUS_APP_ID", "PROJECT_BOARD_APP_PRIVATE_KEY")))

        self.assertNotIn("Recommended:", self.out)

    def test_a_personal_account_with_the_app_shows_the_warning_and_still_passes(self):
        self.write()
        run = self.configured_github(
            secrets=("PROJECT_STATUS_APP_ID", "PROJECT_BOARD_APP_PRIVATE_KEY"))
        run.owner_type = "User"

        self.assertEqual(0, self.check(run))

        self.assertIn(APP_ON_PERSONAL, self.out)
        self.assertNotIn("Recommended:", self.out)

    HINT = "consider a dedicated machine account or the GitHub App"
    MACHINE_ONLY = "consider a dedicated machine account"
    UNUSED = "Note: PROJECT_BOARD_TOKEN is unused (the GitHub App is used); revoke the token"

    def test_pat_with_required_reviews_shows_a_hint_and_keeps_the_exit_code(self):
        self.write(approvals=1)
        self.assertEqual(self.check(self.configured_github()), 0)
        hint = self.line("Hint:")
        self.assertIn(self.HINT, hint)
        self.assertIn("docs/bootstrap.md#board-credentials", hint)
        self.assertIn("✓", self.line("oard credential"))

    def test_a_personal_account_hint_names_only_the_machine_account(self):
        self.write(approvals=1)
        run = self.configured_github()
        run.owner_type = "User"

        self.assertEqual(self.check(run), 0)

        hint = self.line("Hint:")
        self.assertIn(self.MACHINE_ONLY, hint)
        self.assertNotIn("GitHub App", hint)

    def test_the_hint_names_the_app_only_when_it_is_recommended(self):
        self.write(approvals=1)

        self.check(self.configured_github())

        self.assertIn("Recommended:", self.out)
        self.assertIn(self.HINT, self.line("Hint:"))

    def test_the_unused_token_note_is_shown_under_the_credential_line(self):
        self.write()

        self.assertEqual(0, self.check(self.configured_github(secrets=(
            "PROJECT_STATUS_APP_ID", "PROJECT_BOARD_APP_PRIVATE_KEY", "PROJECT_BOARD_TOKEN"))))

        self.assertIn("Board credential: GitHub App configured", self.out)
        self.assertIn(self.UNUSED, self.out)

    def test_missing_review_section_is_an_error(self):
        self.write()
        path = self.root / "project-context.toml"
        text = path.read_text()
        path.write_text(re.sub(r"\[review\]\n(?:[^\[\n].*\n|\n)*", "", text))
        self.assertNotEqual(self.check(), 0)
        self.assertIn("project-context.toml is invalid", self.out)
        self.assertIn("add `[review] required_approvals = N`", self.out)

    def test_pat_without_required_reviews_shows_no_hint(self):
        self.write(approvals=0)
        self.assertEqual(self.check(self.configured_github()), 0)
        self.assertNotIn(self.HINT, self.out)

    def test_app_and_pat_show_no_hint(self):
        self.write(approvals=1)
        run = self.configured_github(secrets=(
            "PROJECT_STATUS_APP_ID", "PROJECT_BOARD_APP_PRIVATE_KEY", "PROJECT_BOARD_TOKEN"))
        self.assertEqual(self.check(run), 0)
        self.assertNotIn(self.HINT, self.out)

    def test_no_credential_shows_no_hint(self):
        self.write(approvals=1)
        self.assertEqual(self.check(self.configured_github(secrets=())), 0)
        self.assertNotIn(self.HINT, self.out)


class AgentStepTest(CheckTestCase):
    def test_problems_fail_and_point_to_agent_setup(self):
        self.write()
        bootstrap_check.agent_setup.find_problems.return_value = ["Spec Kit version is not 1"]
        self.assertEqual(self.check(self.configured_github()), 1)
        self.assertIn("✗", self.line("gent"))
        self.assertIn("agent_setup.py check", self.out)

    def test_no_generated_files_fail_and_point_to_sync(self):
        self.write()
        (self.root / ".claude" / "agents" / "a.md").unlink()
        self.assertEqual(self.check(self.configured_github()), 1)
        self.assertIn("not generated", self.line("gent"))
        self.assertIn("agent_setup.py sync", self.out)

    def test_only_missing_or_outdated_files_are_fixable_by_sync(self):
        self.write()
        self.assertFalse(bootstrap_check.check_agents(self.root).fixable_by_sync)
        (self.root / ".claude" / "agents" / "a.md").write_text("old")
        self.assertTrue(bootstrap_check.check_agents(self.root).fixable_by_sync)
        (self.root / ".claude" / "agents" / "a.md").unlink()
        self.assertTrue(bootstrap_check.check_agents(self.root).fixable_by_sync)
        bootstrap_check.agent_setup.find_problems.return_value = ["bad"]
        self.assertFalse(bootstrap_check.check_agents(self.root).fixable_by_sync)

    def test_no_agent_definitions_fail(self):
        self.write()
        bootstrap_check.agent_setup.expected_agent_files.return_value = ({}, [])
        self.assertEqual(self.check(self.configured_github()), 1)
        self.assertIn("No sub-agent definitions found", self.out)

    def test_changed_generated_files_are_out_of_date(self):
        self.write()
        (self.root / ".claude" / "agents" / "a.md").write_text("old")
        self.assertEqual(self.check(self.configured_github()), 1)
        self.assertIn("out of date", self.line("gent"))
        self.assertIn("python3 scripts/agent_setup.py sync", self.out)

    def test_only_the_selected_tools_are_compared(self):
        self.write()
        bootstrap_check.agent_setup.expected_agent_files.return_value = (
            {Path(".claude/agents/a.md"): "x", Path(".codex/agents/a.toml"): "x"}, [])
        with mock.patch.object(bootstrap_check.agent_setup, "selected_tools",
                               return_value=({"claude"}, None)):
            self.assertEqual(self.check(self.configured_github()), 0, self.out)


class ReadOnlyTest(CheckTestCase):
    def test_check_writes_nothing_locally_or_on_github(self):
        self.write()
        run = self.configured_github()
        before = snapshot(self.root)
        self.check(run)
        self.assertEqual(snapshot(self.root), before)
        self.assertEqual(run.writes, [])
        fresh = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, fresh)
        self.root = fresh
        self.check()
        self.assertEqual(list(fresh.iterdir()), [])


BIDI, CSI = chr(0x202E), "\x1b[2K"


class HostileTextTest(CheckTestCase):
    """The human report prints error text from gh, git and the files; it shows it escaped, once."""

    def test_a_gh_error_is_escaped_in_the_next_action(self):
        self.write()
        github = CheckGitHub()
        github.fail_settings_call(lambda argv, body: argv[1:3] == ["auth", "status"],
                                  f"denied {BIDI}\x1b{CSI} \\")

        self.check(github)

        self.assertFalse(raw_unsafe(self.out), repr(self.out))
        self.assertIn("denied \\u202e\\x1b\\x1b[2K \\\\", self.out)

    def test_a_roadmap_error_is_escaped_in_the_title(self):
        self.write()
        error = bootstrap_check.check_roadmap_dependencies.InvalidData(f"bad {BIDI}{CSI}")
        with mock.patch.object(bootstrap_check.check_roadmap, "validate_roadmap",
                               side_effect=error):
            self.check(self.configured_github())

        self.assertFalse(raw_unsafe(self.out), repr(self.out))
        self.assertIn("ROADMAP.md is invalid: bad \\u202e\\x1b[2K", self.out)

    def test_a_context_error_is_escaped_in_the_title(self):
        self.write()
        with mock.patch.object(bootstrap_check.project_context, "load_context",
                               side_effect=ValueError(f"bad {BIDI}{CSI}")):
            self.check()

        self.assertFalse(raw_unsafe(self.out), repr(self.out))
        self.assertIn("project-context.toml is invalid: bad \\u202e\\x1b[2K", self.out)

    def test_a_github_settings_read_that_fails_is_reported_without_a_traceback(self):
        self.write()
        run = CheckGitHub()
        run.fail_settings_call(lambda argv, body: argv[1:3] == ["label", "list"],
                               "gh: network down")

        self.assertEqual(1, self.check(run))

        self.assertIn("GitHub settings could not be checked: gh label list failed: "
                      "gh: network down", self.line("GitHub settings"))

    def test_an_old_gh_is_recognised_on_a_later_stderr_line(self):
        self.write()
        github = CheckGitHub()
        github.fail_settings_call(lambda argv, body: argv[1:3] == ["auth", "status"],
                                  "error:\nunknown flag: --active")

        self.assertEqual(0, self.check(github))

        self.assertIn("gh 2.40 or newer is needed", self.line("GitHub settings"))

    def test_a_credential_warning_is_escaped_once(self):
        self.write()
        run = self.configured_github()
        run.fail_settings_call(lambda argv, body: argv[1:3] == ["secret", "list"],
                               f"no access {BIDI} \\")

        self.check(run)

        self.assertFalse(raw_unsafe(self.out), repr(self.out))
        self.assertIn("no access \\u202e \\\\)", self.out)
        self.assertNotIn("\\\\\\\\", self.out)


if __name__ == "__main__":
    unittest.main()
