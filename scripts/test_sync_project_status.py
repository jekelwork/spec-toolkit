import importlib.util
import contextlib
import io
import subprocess
import sys
from pathlib import Path
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))

import fake_github  # noqa: E402
from fake_github import FakeGitHub  # noqa: E402
import gh_git  # noqa: E402

SCRIPT_PATH = Path(__file__).with_name("sync-project-status.py")
SPEC = importlib.util.spec_from_file_location("sync_project_status", SCRIPT_PATH)
sync_project_status = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(sync_project_status)


class DesiredStatusTest(unittest.TestCase):
    def test_status_rules(self):
        cases = [
            ("phase with no branch", {"issue_labels": ["Story"], "state": "open"}, "Planned"),
            (
                "Backlog is not started",
                {"issue_labels": ["Story"], "state": "open", "current_status": "Backlog"},
                "Planned",
            ),
            (
                "phase branch pushed",
                {"issue_labels": ["Story"], "state": "open", "branch_exists": True},
                "In progress",
            ),
            (
                "open PR enters review even without a remote branch",
                {"issue_labels": ["Story"], "state": "open", "open_pr": True},
                "In review",
            ),
            (
                "ready PR enters review",
                {
                    "issue_labels": ["Story"],
                    "state": "open",
                    "branch_exists": True,
                    "open_pr": True,
                },
                "In review",
            ),
            (
                "closed PR without merge stays in progress while branch exists",
                {"issue_labels": ["Story"], "state": "open", "branch_exists": True},
                "In progress",
            ),
            (
                "closed issue is done",
                {
                    "issue_labels": ["Story"],
                    "state": "closed",
                    "branch_exists": True,
                    "open_pr": True,
                },
                "Done",
            ),
            (
                "not-planned issue returns to backlog",
                {
                    "issue_labels": ["Story"],
                    "state": "closed",
                    "state_reason": "not_planned",
                    "current_status": "Done",
                },
                "Backlog",
            ),
            (
                "issues without a Story label are not tracked",
                {"issue_labels": [], "state": "open", "branch_exists": True},
                None,
            ),
            ("feature is untouched", {"issue_labels": ["Epic"], "state": "open"}, None),
            (
                "planning issue is untouched",
                {"issue_labels": ["Planning"], "state": "open"},
                None,
            ),
            (
                "reopened phase leaves done",
                {
                    "issue_labels": ["Story"],
                    "state": "open",
                    "current_status": "Done",
                },
                "Planned",
            ),
        ]
        for name, arguments, expected in cases:
            with self.subTest(name=name):
                self.assertEqual(expected, sync_project_status.desired_status(**arguments))


class BranchStatusTest(unittest.TestCase):
    def test_only_phase_branches_are_used(self):
        self.assertEqual(
            {(373, 2)},
            sync_project_status.branch_phase_issues(
                [
                    "373-my-feature-phase-2-sync-board",
                    "410-chore-improve-tooling",
                    "main",
                ]
            ),
        )

    def test_phase_branch_matches_issue_title_before_setting_status(self):
        branches = sync_project_status.branch_phase_issues(
            ["100-phase-2-rollout"]
        )

        self.assertFalse(
            sync_project_status.has_active_phase_branch(
                {"number": 100, "title": "Roadmap: spec branch validation"}, branches
            )
        )
        self.assertTrue(
            sync_project_status.has_active_phase_branch(
                {"number": 100, "title": "Project Work - Phase 2: Rollout"}, branches
            )
        )

    def test_open_pull_request_requires_closing_reference_but_includes_drafts(self):
        pull_requests = [
            {"body": "Closes #373", "draft": False},
            {"body": "Fixes #410", "draft": True},
            {"body": "See #420", "draft": False},
            {"body": "Closes example-org/another-repo#430", "draft": False},
        ]
        self.assertEqual(
            {373, 410},
            sync_project_status.open_pr_closing_issues(
                pull_requests, "example-org/example-repo"
            ),
        )

    def test_only_same_repository_or_trusted_pull_requests_count(self):
        def pull_request(number, head_repo, association):
            return {
                "body": f"Closes #{number}",
                "head": {"repo": {"full_name": head_repo}},
                "author_association": association,
            }

        pull_requests = [
            pull_request(1, "example-org/example-repo", "NONE"),
            pull_request(2, "outsider/example-repo", "NONE"),
            pull_request(3, "outsider/example-repo", "CONTRIBUTOR"),
            pull_request(4, "member/example-repo", "MEMBER"),
            pull_request(5, "member/example-repo", "COLLABORATOR"),
            {"body": "Closes #6", "head": {"repo": None}, "author_association": "NONE"},
        ]

        self.assertEqual(
            {1, 4, 5},
            sync_project_status.open_pr_closing_issues(
                pull_requests, "example-org/example-repo"
            ),
        )


class PhaseBranchPullRequestTest(unittest.TestCase):
    def pull_request(self, ref, body="Part of #373", head_repo="example-org/example-repo",
                     association="NONE"):
        return {
            "body": body,
            "head": {"ref": ref, "repo": {"full_name": head_repo}},
            "author_association": association,
        }

    def test_phase_branch_pull_request_maps_to_its_issue_without_a_closing_reference(self):
        pull_requests = [
            self.pull_request("373-feature-phase-2-sync-board"),
            self.pull_request("410-chore-improve-tooling", body="Closes #410"),
        ]

        self.assertEqual(
            {(373, 2)},
            sync_project_status.open_pr_phase_branches(pull_requests, "example-org/example-repo"),
        )

    def test_trusted_authors_fork_phase_branch_counts(self):
        pull_requests = [
            self.pull_request(
                "373-phase-2-sync", head_repo="collaborator/example-repo",
                association="COLLABORATOR",
            )
        ]

        self.assertEqual(
            {(373, 2)},
            sync_project_status.open_pr_phase_branches(pull_requests, "example-org/example-repo"),
        )

    def test_phase_number_must_match_the_issue_title(self):
        pairs = sync_project_status.open_pr_phase_branches(
            [self.pull_request("373-phase-2-sync")], "example-org/example-repo"
        )

        self.assertFalse(
            sync_project_status.has_active_phase_branch(
                {"number": 373, "title": "Phase 1: Something else"}, pairs
            )
        )
        self.assertTrue(
            sync_project_status.has_active_phase_branch(
                {"number": 373, "title": "Phase 2: Sync"}, pairs
            )
        )

    def test_untrusted_fork_phase_branch_does_not_count(self):
        pull_requests = [self.pull_request("373-phase-2-sync", head_repo="outsider/x")]

        self.assertEqual(
            set(),
            sync_project_status.open_pr_phase_branches(pull_requests, "example-org/example-repo"),
        )


class ReconcileTest(unittest.TestCase):
    PHASE = {
        "number": 373,
        "title": "Phase 1: Implement status",
        "state": "open",
        "labels": [{"name": "Story"}],
    }
    UNLABELLED = {"number": 374, "state": "open", "labels": []}

    def reconcile(self, collections, items, apply):
        output = io.StringIO()
        with (
            patch.object(
                sync_project_status, "target_issues",
                return_value={373: self.PHASE, 374: self.UNLABELLED},
            ),
            patch.object(sync_project_status, "api_collection", side_effect=collections),
            patch.object(
                sync_project_status.project_board, "project_item",
                side_effect=lambda owner, repo, number, project_owner, project_number:
                    items[number],
            ) as project_item,
            patch.object(sync_project_status.project_board.Project, "set_status") as set_status,
            contextlib.redirect_stdout(output),
        ):
            sync_project_status.reconcile(
                "example-org", "repo", apply=apply, project_owner="example-org", project_number=42,
                write_labels=False, update_board=True,
            )
        return output.getvalue(), set_status, project_item

    def test_draft_pr_moves_phase_to_review_and_ignores_unlabelled_issues(self):
        _, set_status, project_item = self.reconcile(
            [[], [{"body": "Closes #373", "draft": True}]],
            {373: ("item-373", "In progress"), 374: ("item-374", "In progress")},
            True,
        )

        self.assertEqual([("item-373", "In review")], [call.args for call in set_status.call_args_list])
        project_item.assert_called_once_with("example-org", "repo", 373, "example-org", 42)

    def test_part_of_pull_request_from_a_phase_branch_moves_the_phase_to_review(self):
        pull_request = {
            "body": "Part of #373",
            "draft": False,
            "head": {"ref": "373-feature-phase-1-implement-status",
                     "repo": {"full_name": "example-org/repo"}},
        }
        _, set_status, _ = self.reconcile(
            [[{"name": "373-feature-phase-1-implement-status"}], [pull_request]],
            {373: ("item-373", "In progress"), 374: ("item-374", "In progress")},
            True,
        )

        self.assertEqual([("item-373", "In review")], [call.args for call in set_status.call_args_list])

    def closed_reconcile(self, state_reason, body):
        closed = {**self.PHASE, "state": "closed", "state_reason": state_reason, "body": body}
        with (
            patch.object(sync_project_status, "target_issues", return_value={373: closed}),
            patch.object(sync_project_status, "api_collection", side_effect=[[], []]),
            patch.object(
                sync_project_status.project_board, "project_item",
                return_value=("item-373", "In review"),
            ),
            patch.object(sync_project_status.project_board.Project, "set_status") as set_status,
            patch.object(sync_project_status.project_board.Project, "remove_item") as remove_item,
            contextlib.redirect_stdout(io.StringIO()),
        ):
            sync_project_status.reconcile(
                "example-org", "repo", apply=True, project_owner="example-org", project_number=42,
                write_labels=False, update_board=True,
            )
        return set_status, remove_item

    def test_phase_closed_as_completed_keeps_its_card_and_is_set_to_done(self):
        set_status, remove_item = self.closed_reconcile("completed", "<!-- speckit-phase: x#phase-1 -->")

        self.assertEqual([("item-373", "Done")], [c.args for c in set_status.call_args_list])
        remove_item.assert_not_called()

    def test_paused_phase_keeps_its_card_as_backlog(self):
        paused = f"<!-- speckit-phase: x#phase-1 -->\n{sync_project_status.sync.PHASE_PAUSED_MARKER}"
        set_status, remove_item = self.closed_reconcile("not_planned", paused)

        self.assertEqual([("item-373", "Backlog")], [c.args for c in set_status.call_args_list])
        remove_item.assert_not_called()

    def retired_reconcile(self, apply):
        retired = {
            **self.PHASE, "state": "closed", "state_reason": "not_planned",
            "body": f"<!-- speckit-phase: specs/001-x#phase-1 -->\n\n"
                    f"{sync_project_status.sync.PHASE_RETIRED_MARKER}\n",
        }
        output = io.StringIO()
        with (
            patch.object(sync_project_status, "target_issues", return_value={373: retired}),
            patch.object(sync_project_status, "api_collection", side_effect=[[], []]),
            patch.object(
                sync_project_status.project_board, "project_item",
                return_value=("item-373", "Done"),
            ),
            patch.object(sync_project_status.project_board.Project, "set_status") as set_status,
            patch.object(sync_project_status.project_board.Project, "remove_item") as remove_item,
            contextlib.redirect_stdout(output),
        ):
            sync_project_status.reconcile(
                "example-org", "repo", apply=apply, project_owner="example-org", project_number=42,
                write_labels=False, update_board=True,
            )
        return output.getvalue(), set_status, remove_item

    def test_retired_phase_is_removed_from_the_board_not_set_to_done(self):
        _, set_status, remove_item = self.retired_reconcile(True)

        set_status.assert_not_called()
        remove_item.assert_called_once_with("item-373")

    def test_retired_phase_dry_run_previews_the_removal(self):
        output, set_status, remove_item = self.retired_reconcile(False)

        self.assertIn("[dry-run] remove #373 from project example-org/42", output)
        set_status.assert_not_called()
        remove_item.assert_not_called()

    def test_phase_branch_dry_run_reports_only_the_phase(self):
        output, set_status, _ = self.reconcile(
            [[{"name": "373-feature-phase-1-implement-status"}], []],
            {373: ("phase-item", "Backlog"), 374: ("task-item", "Backlog")},
            False,
        )

        self.assertIn("[dry-run] #373: Backlog -> In progress", output)
        self.assertNotIn("#374", output)
        set_status.assert_not_called()

    def test_target_issues_for_one_issue_makes_no_parent_or_sub_issue_calls(self):
        with patch.object(sync_project_status, "get_issue", return_value=self.PHASE) as get_issue:
            issues = sync_project_status.target_issues("o", "r", 373)

        self.assertEqual({373: self.PHASE}, issues)
        get_issue.assert_called_once_with("o", "r", 373)


class ProjectConfigurationTest(unittest.TestCase):
    def parse(self, *arguments):
        with patch.object(sys, "argv", ["sync-project-status.py", "--all", *arguments]):
            return sync_project_status.parse_arguments()

    def test_explicit_project_configuration(self):
        with patch.object(sync_project_status.project_context, "load_context") as load:
            args = self.parse("--project-owner", "example-org", "--project-number", "42")
        load.assert_not_called()
        self.assertEqual("example-org", args.project_owner)
        self.assertEqual(42, args.project_number)
        self.assertFalse(args.apply)

    def test_context_defaults_and_independent_overrides(self):
        with patch.object(
            sync_project_status.project_context, "load_context",
            return_value={"github_project": {"owner": "fixture-org", "number": 91}},
        ):
            for arguments, owner, number in (
                ((), "fixture-org", 91),
                (("--project-owner", "other-org"), "other-org", 91),
                (("--project-number", "42"), "fixture-org", 42),
            ):
                with self.subTest(arguments=arguments):
                    args = self.parse(*arguments)
                    self.assertEqual((owner, number), (args.project_owner, args.project_number))

    def test_missing_or_invalid_context_fails_without_github_calls(self):
        for error in (FileNotFoundError("missing context"), ValueError("invalid context")):
            fake = FakeGitHub()
            with (
                patch.object(sync_project_status.project_context, "load_context", side_effect=error),
                gh_git.using(gh=fake),
                contextlib.redirect_stderr(io.StringIO()) as output,
            ):
                with self.assertRaises(SystemExit) as stopped:
                    self.parse()
                self.assertEqual(2, stopped.exception.code)
                self.assertIn("Invalid project context TOML", output.getvalue())
                self.assertEqual([], fake.calls)

    def test_a_context_error_is_escaped_on_one_line(self):
        with (
            patch.object(sync_project_status.project_context, "load_context",
                         side_effect=ValueError("route 'a\nb\x1b[31m'")),
            contextlib.redirect_stderr(io.StringIO()) as output,
        ):
            with self.assertRaises(SystemExit):
                self.parse()
        self.assertIn(": route 'a\\nb\\x1b[31m'\n", output.getvalue())
        self.assertNotIn("\x1b", output.getvalue())

    def test_invalid_project_overrides_are_rejected(self):
        for arguments in (
            ("--project-owner", " ", "--project-number", "42"),
            ("--project-owner", "-invalid", "--project-number", "42"),
            ("--project-owner", "example-org", "--project-number", "0"),
            ("--project-owner", "example-org", "--project-number", "-1"),
            ("--project-owner", "example-org", "--project-number", "invalid"),
        ):
            with self.subTest(arguments=arguments), contextlib.redirect_stderr(io.StringIO()):
                with self.assertRaises(SystemExit) as stopped:
                    self.parse(*arguments)
                self.assertEqual(2, stopped.exception.code)


class WorkflowProjectConfigurationTest(unittest.TestCase):
    def test_app_token_is_scoped_to_projects_and_issue_reads(self):
        action = (SCRIPT_PATH.parent.parent / ".github/actions/board-token/action.yml").read_text()
        token_step = action.split("- name: Create optional board token", 1)[1]
        self.assertIn("permission-issues: read", token_step)
        self.assertIn("permission-organization-projects: write", token_step)
        self.assertNotIn("permission-contents", token_step)
        self.assertNotIn("permission-pull-requests", token_step)
        self.assertIn("owner: ${{ steps.project-config.outputs.owner }}", token_step)
        self.assertIn("repositories: ${{ steps.repo.outputs.name }}", token_step)

    def test_status_workflow_has_a_separate_mutation_queue(self):
        workflow = (SCRIPT_PATH.parent.parent / ".github/workflows/sync-project-status.yml").read_text()
        self.assertIn("group: project-status", workflow)
        self.assertNotIn("group: issue-sync", workflow)

    def test_workflow_validates_shared_context_before_token_creation(self):
        action = (SCRIPT_PATH.parent.parent / ".github/actions/board-token/action.yml").read_text()
        validation = action.split("- name: Read configured Project owner\n", 1)[1]
        validation, _ = validation.split("- name: Create optional board token", 1)
        self.assertIn("python3 scripts/project_context.py", validation)
        self.assertIn("--repository-owner", validation)

    def test_every_workflow_invocation_uses_shared_context_defaults(self):
        workflow = (SCRIPT_PATH.parent.parent / ".github/workflows/sync-project-status.yml").read_text()
        self.assertNotIn("PROJECT_BOARD_OWNER", workflow)
        self.assertNotIn("PROJECT_BOARD_NUMBER", workflow)
        invocations = [
            line for line in workflow.splitlines()
            if line.strip().startswith("python3 scripts/sync-project-status.py ")
        ]
        self.assertEqual(10, len(invocations))  # five per job: labels and board
        for invocation in invocations:
            self.assertNotIn("--project-owner", invocation)
            self.assertNotIn("--project-number", invocation)


class EpicStatusTest(unittest.TestCase):
    def test_epic_status_rules(self):
        cases = [
            ("closed as completed", ("closed", "completed", []), "Done"),
            ("closed as not planned", ("closed", "not_planned", [(False, False, True)]), "Backlog"),
            ("nothing started is planned", ("open", None, [(False, False, False)]), "Planned"),
            ("no child issues is planned", ("open", None, []), "Planned"),
            ("a child branch starts it", ("open", None, [(True, False, False)]), "In progress"),
            ("a finished child keeps it going", ("open", None, [(False, True, False)]), "In progress"),
            (
                "an open pull request puts it in review",
                ("open", None, [(False, True, False), (True, False, True)]),
                "In review",
            ),
        ]
        for name, (state, reason, children), expected in cases:
            with self.subTest(name=name):
                work = [
                    {"branch_exists": branch, "completed": completed, "open_pr": open_pr}
                    for branch, completed, open_pr in children
                ]
                self.assertEqual(
                    expected, sync_project_status.desired_epic_status(state, reason, work)
                )

    def test_an_open_epic_that_needs_info_without_work_is_backlog(self):
        self.assertEqual(
            "Backlog",
            sync_project_status.desired_epic_status("open", None, [], needs_info=True),
        )

    def test_needs_info_does_not_hold_back_an_epic_with_work(self):
        work = [{"branch_exists": True, "completed": False, "open_pr": False}]
        self.assertEqual(
            "In progress",
            sync_project_status.desired_epic_status("open", None, work, needs_info=True),
        )


class DesiredStatusLabelTest(unittest.TestCase):
    """The status label of an Epic or Phase, derived by the same rules as the board Status."""

    PAUSED_MARKER = sync_project_status.sync.PHASE_PAUSED_MARKER
    RETIRED_MARKER = sync_project_status.sync.PHASE_RETIRED_MARKER

    @staticmethod
    def phase(state="open", state_reason=None, body_extra="", labels=("Story",)):
        return {
            "number": 1, "title": "Phase 1: Example", "state": state,
            "state_reason": state_reason,
            "labels": [{"name": name} for name in labels],
            "body": "<!-- speckit-roadmap-phase: 001#phase-1 -->" + body_extra,
        }

    @staticmethod
    def epic(state="open", state_reason=None, labels=("Epic",)):
        return {
            "number": 2, "title": "Feature: 001 Example", "state": state,
            "state_reason": state_reason,
            "labels": [{"name": name} for name in labels],
            "body": "<!-- speckit-roadmap: 001 -->",
        }

    @staticmethod
    def work(branch_exists=False, completed=False, open_pr=False):
        return {"branch_exists": branch_exists, "completed": completed, "open_pr": open_pr}

    def test_phase_label_rules(self):
        cases = [
            ("retired phase has none", self.phase("closed", "not_planned"), {}, None),
            (
                "paused and retired marker together is retired",
                self.phase("closed", "not_planned", self.PAUSED_MARKER + self.RETIRED_MARKER),
                {}, None,
            ),
            (
                "paused phase is backlog",
                self.phase("closed", "not_planned", self.PAUSED_MARKER), {}, "status: backlog",
            ),
            (
                "closed phase is done",
                self.phase("closed", "completed"),
                {"branch_exists": True, "open_pr": True}, "status: done",
            ),
            (
                "open pull request is in review",
                self.phase(), {"branch_exists": True, "open_pr": True}, "status: in review",
            ),
            ("phase branch is in progress", self.phase(), {"branch_exists": True}, "status: in progress"),
            ("otherwise planned", self.phase(), {}, "status: planned"),
        ]
        for name, issue, signals, expected in cases:
            with self.subTest(name=name):
                self.assertEqual(
                    expected, sync_project_status.desired_status_label(issue, **signals)
                )

    def test_epic_label_rules(self):
        cases = [
            ("closed as not planned", self.epic("closed", "not_planned"), [], "status: backlog"),
            ("closed as completed", self.epic("closed", "completed"), [], "status: done"),
            (
                "a child with an open pull request",
                self.epic(), [self.work(open_pr=True)], "status: in review",
            ),
            ("a child with a branch", self.epic(), [self.work(branch_exists=True)], "status: in progress"),
            ("a completed child", self.epic(), [self.work(completed=True)], "status: in progress"),
            ("open without work", self.epic(), [self.work()], "status: planned"),
            ("open without children", self.epic(), [], "status: planned"),
            (
                "open without work and needing info",
                self.epic(labels=("Epic", "needs-info")), [], "status: backlog",
            ),
            (
                "needing info does not hold back work",
                self.epic(labels=("Epic", "needs-info")),
                [self.work(branch_exists=True)], "status: in progress",
            ),
        ]
        for name, issue, work, expected in cases:
            with self.subTest(name=name):
                self.assertEqual(
                    expected, sync_project_status.desired_status_label(issue, work=work)
                )

    def test_a_label_is_always_one_of_the_five_status_labels(self):
        issues = [self.epic(), self.phase(), self.epic("closed", "completed")]
        for issue in issues:
            with self.subTest(issue=issue["title"], state=issue["state"]):
                label = sync_project_status.desired_status_label(issue)
                self.assertIn(label, sync_project_status.bootstrap_github.STATUS_LABELS)

    def test_the_board_statuses_map_one_to_one_onto_the_status_labels(self):
        mapping = sync_project_status.STATUS_LABEL_OF_BOARD_STATUS
        board_statuses = {name for name, _ in sync_project_status.bootstrap_github.STATUS_OPTIONS}
        self.assertEqual(board_statuses, set(mapping))
        self.assertEqual(set(sync_project_status.bootstrap_github.STATUS_LABELS), set(mapping.values()))

    def test_other_issues_get_no_label(self):
        planning = {
            "number": 3, "title": "SPEC: 001 Create and approve spec and plan", "state": "open",
            "labels": [{"name": "Planning"}], "body": "<!-- speckit-planning: 001#spec-plan -->",
        }
        story_without_phase_marker = {
            "number": 4, "title": "A story", "state": "open",
            "labels": [{"name": "Story"}], "body": "Just a story.",
        }
        unlabeled_marker = {
            **self.phase(), "labels": [],
        }
        plain = {"number": 5, "title": "Bug", "state": "closed", "labels": [], "body": ""}
        for name, issue in (
            (
                "Phase marker with the Planning label too",
                self.phase(labels=("Story", "Planning")),
            ),
            ("Planning issue", planning),
            ("Story without a Phase marker", story_without_phase_marker),
            ("marker without the Story label", unlabeled_marker),
            ("plain issue", plain),
        ):
            with self.subTest(name=name):
                self.assertIsNone(sync_project_status.desired_status_label(issue))


class EpicReconcileTest(unittest.TestCase):
    EPIC = {
        "number": 106, "title": "Feature: 003 Blast radius report", "state": "open",
        "labels": [{"name": "Epic"}], "body": "<!-- speckit-roadmap: 003 -->",
        "user": {"login": "github-actions[bot]"}, "author_association": "NONE",
    }
    PLANNING = {
        "number": 107, "title": "SPEC: 003 Create and approve spec and plan", "state": "open",
        "labels": [{"name": "Planning"}], "body": "<!-- speckit-planning: 003#spec-plan -->",
        "user": {"login": "github-actions[bot]"}, "author_association": "NONE",
    }
    PHASE = {
        "number": 108, "title": "Phase 1: Configuration", "state": "open",
        "labels": [{"name": "Story"}],
        "body": "<!-- speckit-phase: specs/003-x#phase-1 -->\n<!-- speckit-roadmap-phase: 003#phase-1 -->",
        "user": {"login": "github-actions[bot]"}, "author_association": "NONE",
    }
    OTHER_EPIC = {
        **EPIC, "number": 300, "title": "Feature: 004 Other", "body": "<!-- speckit-roadmap: 004 -->",
    }

    def reconcile(self, issues, branches=(), pulls=(), statuses=None, issue_number=None, apply=True):
        statuses = statuses or {}
        all_issues = {issue["number"]: issue for issue in issues}

        def target_issues(owner, repo, number=None):
            return all_issues if number is None else {number: all_issues[number]}

        output = io.StringIO()
        with (
            patch.object(sync_project_status, "target_issues", side_effect=target_issues),
            patch.object(
                sync_project_status, "api_collection",
                side_effect=[[{"name": name} for name in branches], list(pulls)],
            ),
            patch.object(
                sync_project_status.project_board, "project_item",
                side_effect=lambda owner, repo, number, project_owner, project_number:
                    (f"item-{number}", statuses.get(number, "Backlog")),
            ),
            patch.object(sync_project_status.project_board.Project, "set_status") as set_status,
            contextlib.redirect_stdout(output),
            contextlib.redirect_stderr(io.StringIO()),
        ):
            sync_project_status.reconcile(
                "example-org", "repo", issue_number=issue_number, apply=apply,
                project_owner="example-org", project_number=42,
                write_labels=False, update_board=True,
            )
        return {call.args[0]: call.args[1] for call in set_status.call_args_list}, output.getvalue()

    def test_a_phase_branch_moves_the_epic_to_in_progress(self):
        changes, _ = self.reconcile(
            [self.EPIC, self.PLANNING, self.PHASE], branches=["108-phase-1-configuration"]
        )
        self.assertEqual({"item-106": "In progress", "item-108": "In progress"}, changes)

    def test_a_spec_plan_branch_moves_the_epic_to_in_progress(self):
        changes, _ = self.reconcile(
            [self.EPIC, self.PLANNING, self.PHASE],
            branches=["107-spec-003-create-and-approve-spec-and-plan"],
            statuses={108: "Planned"},
        )
        self.assertEqual({"item-106": "In progress"}, changes)

    def test_an_open_spec_plan_pull_request_moves_the_epic_to_in_review(self):
        changes, _ = self.reconcile(
            [self.EPIC, self.PLANNING, self.PHASE],
            pulls=[{"body": "Closes #107", "draft": False}],
            statuses={108: "Planned"},
        )
        self.assertEqual({"item-106": "In review"}, changes)

    def test_a_completed_phase_keeps_an_open_epic_in_progress(self):
        done = {**self.PHASE, "state": "closed", "state_reason": "completed"}
        changes, _ = self.reconcile(
            [self.EPIC, self.PLANNING, done], statuses={106: "In review", 108: "Done"}
        )
        self.assertEqual({"item-106": "In progress"}, changes)

    def test_an_epic_without_started_work_is_left_alone(self):
        changes, _ = self.reconcile(
            [self.EPIC, self.PLANNING, self.PHASE], statuses={106: "Planned", 108: "Planned"}
        )
        self.assertEqual({}, changes)

    def test_a_closed_epic_is_done(self):
        closed = {**self.EPIC, "state": "closed", "state_reason": "completed"}
        changes, _ = self.reconcile([closed, self.PLANNING], statuses={106: "In progress"})
        self.assertEqual({"item-106": "Done"}, changes)

    def test_work_of_another_entry_does_not_move_the_epic(self):
        changes, _ = self.reconcile(
            [self.OTHER_EPIC, self.PLANNING, self.PHASE],
            branches=["108-phase-1-configuration"],
        )
        # The other Epic has no work of its own, so it is Planned, not In progress.
        self.assertEqual({"item-108": "In progress", "item-300": "Planned"}, changes)

    def test_a_marker_pasted_by_an_outsider_does_not_move_the_epic(self):
        planted = {
            "number": 400, "title": "Phase 1: Planted", "state": "closed",
            "state_reason": "completed", "labels": [],
            "body": "<!-- speckit-roadmap-phase: 003#phase-1 -->",
            "user": {"login": "someone"}, "author_association": "NONE",
        }
        changes, _ = self.reconcile([self.EPIC, planted])
        # The planted Phase counts as no work: the Epic is Planned, not Done or In progress.
        self.assertEqual({"item-106": "Planned"}, changes)

    def test_one_phase_issue_also_reconciles_its_epic(self):
        changes, output = self.reconcile(
            [self.EPIC, self.PLANNING, self.PHASE, self.OTHER_EPIC],
            branches=["108-phase-1-configuration", "107-spec-003-x"],
            issue_number=108, apply=False,
        )
        self.assertEqual({}, changes)
        self.assertIn("[dry-run] #106: Backlog -> In progress", output)
        self.assertIn("[dry-run] #108: Backlog -> In progress", output)
        self.assertNotIn("#107", output)
        self.assertNotIn("#300", output)

    def reconcile_with_overrides(self, overrides, issue_number):
        output = io.StringIO()
        all_issues = {issue["number"]: issue for issue in (self.EPIC, self.PLANNING, self.PHASE)}
        with (
            patch.object(
                sync_project_status, "target_issues",
                side_effect=lambda owner, repo, number=None:
                    all_issues if number is None else {number: all_issues[number]},
            ),
            patch.object(sync_project_status, "api_collection", side_effect=[[], []]),
            patch.object(
                sync_project_status.project_board, "project_item",
                side_effect=lambda owner, repo, number, project_owner, project_number:
                    (f"item-{number}", "Backlog"),
            ),
            patch.object(sync_project_status.project_board.Project, "set_status") as set_status,
            contextlib.redirect_stdout(output),
        ):
            sync_project_status.reconcile(
                "example-org", "repo", issue_number=issue_number, apply=False,
                project_owner="example-org", project_number=42, state_overrides=overrides,
                write_labels=False, update_board=True,
            )
        set_status.assert_not_called()
        return output.getvalue()

    def test_a_phase_about_to_close_previews_its_epic_in_progress(self):
        output = self.reconcile_with_overrides({108: ("closed", "completed")}, 108)
        self.assertIn("[dry-run] #106: Backlog -> In progress", output)
        self.assertIn("[dry-run] #108: Backlog -> Done", output)

    def test_an_epic_about_to_close_previews_done(self):
        output = self.reconcile_with_overrides(
            {106: ("closed", "completed"), 108: ("closed", "completed")}, 108
        )
        self.assertIn("[dry-run] #106: Backlog -> Done", output)

    def test_one_planning_issue_reconciles_its_epic(self):
        changes, _ = self.reconcile(
            [self.EPIC, self.PLANNING, self.PHASE],
            pulls=[{"body": "Closes #107", "draft": True}],
            statuses={108: "Planned"}, issue_number=107,
        )
        self.assertEqual({"item-106": "In review"}, changes)

    def test_one_epic_issue_is_reconciled_from_its_work(self):
        changes, _ = self.reconcile(
            [self.EPIC, self.PLANNING, self.PHASE],
            branches=["108-phase-1-configuration"], issue_number=106,
        )
        self.assertEqual({"item-106": "In progress"}, changes)


class StatusLabelWriterTest(unittest.TestCase):
    """`write_status_labels` brings one issue's status labels to the derived label."""

    def write(self, current, desired, apply=True):
        output = io.StringIO()
        fake = FakeGitHub()
        fake.add_issue(7, "body")
        with (
            gh_git.using(gh=fake),
            contextlib.redirect_stdout(output),
        ):
            changed = sync_project_status.write_status_labels(
                "example-org/example", 7, current, desired, apply
            )
        return changed, list(fake.calls), output.getvalue()

    def test_it_adds_the_derived_label_and_removes_the_other_status_labels(self):
        changed, calls, output = self.write(
            ["Story", "status: planned", "status: in review"], "status: in progress"
        )

        self.assertTrue(changed)
        self.assertEqual(
            [(
                "issue", "edit", "7", "--repo", "example-org/example",
                "--add-label", "status: in progress",
                "--remove-label", "status: planned", "--remove-label", "status: in review",
            )],
            calls,
        )
        self.assertEqual(
            "#7: add status: in progress\n"
            "#7: remove status: planned\n"
            "#7: remove status: in review\n",
            output,
        )

    def test_names_match_ignoring_case(self):
        changed, calls, output = self.write(["Status: Done"], "status: done")

        self.assertFalse(changed)
        self.assertEqual([], calls)
        self.assertEqual("", output)

    def test_a_case_variant_of_another_status_label_is_removed_by_its_own_name(self):
        _, calls, _ = self.write(["Status: Planned"], "status: done")

        self.assertIn("--remove-label", calls[0])
        self.assertEqual("Status: Planned", calls[0][calls[0].index("--remove-label") + 1])

    def test_needs_info_and_other_labels_stay(self):
        changed, calls, _ = self.write(["Epic", "status: needs-info", "needs-info"], "status: planned")

        self.assertTrue(changed)
        self.assertNotIn("--remove-label", calls[0])
        self.assertEqual("status: planned", calls[0][calls[0].index("--add-label") + 1])

    def test_nothing_is_written_when_the_label_is_already_right(self):
        changed, calls, output = self.write(["Epic", "status: planned"], "status: planned")

        self.assertFalse(changed)
        self.assertEqual([], calls)
        self.assertEqual("", output)

    def test_no_derived_label_removes_every_status_label(self):
        changed, calls, output = self.write(["Story", "status: done"], None)

        self.assertTrue(changed)
        self.assertEqual(
            [("issue", "edit", "7", "--repo", "example-org/example",
              "--remove-label", "status: done")],
            calls,
        )
        self.assertEqual("#7: remove status: done\n", output)

    def test_a_dry_run_prints_the_changes_and_writes_nothing(self):
        changed, calls, output = self.write(["status: planned"], "status: done", apply=False)

        self.assertTrue(changed)
        self.assertEqual([], calls)
        self.assertEqual(
            "[dry-run] #7: add status: done\n[dry-run] #7: remove status: planned\n", output
        )

    def test_a_dry_run_counts_its_changes_as_pending(self):
        with patch.object(sync_project_status.sync, "PENDING", []) as pending:
            self.write(["status: planned"], "status: done", apply=False)

        self.assertEqual(["#7: add status: done", "#7: remove status: planned"], pending)

    def test_an_applied_run_adds_nothing_to_the_pending_changes(self):
        with patch.object(sync_project_status.sync, "PENDING", []) as pending:
            self.write(["status: planned"], "status: done", apply=True)

        self.assertEqual([], pending)

    def test_a_name_with_a_non_ascii_look_alike_is_not_a_status_label(self):
        look_alikes = {
            "ſtatus: done": "status: done",  # a long s, which casefold() folds to s
            "status: bacKlog": "status: backlog",  # a Kelvin sign, which lower() makes k
        }
        for look_alike, desired in look_alikes.items():
            with self.subTest(look_alike=look_alike):
                changed, calls, _ = self.write([look_alike], desired)

                self.assertTrue(changed)
                self.assertIn("--add-label", calls[0])
                self.assertNotIn("--remove-label", calls[0])

    def test_the_output_names_the_issue_number_and_label_only(self):
        _, _, output = self.write(["status: planned"], "status: done")

        for line in output.splitlines():
            self.assertRegex(line, r"^#7: (add|remove) status: [a-z ]+$")

    def test_a_label_outside_the_five_is_refused(self):
        for name in ("status: needs-info", "status: blocked", "Epic"):
            with self.subTest(name=name):
                with self.assertRaisesRegex(ValueError, "Status label refused"):
                    self.write(["Story"], name)


class StatusSyncModesTest(unittest.TestCase):
    """`reconcile` writes status labels, the board Status, or both, labels first."""

    EPIC = {
        "number": 10, "title": "Feature: 001 Example", "state": "open",
        "labels": [{"name": "Epic"}], "body": "<!-- speckit-roadmap: 001 -->",
    }
    PHASE = {
        "number": 11, "title": "Phase 1: Example", "state": "open",
        "labels": [{"name": "Story"}],
        "body": "<!-- speckit-phase: specs/001-x#phase-1 -->\n"
                "<!-- speckit-roadmap-phase: 001#phase-1 -->",
    }
    UNRELATED_STORY = {
        "number": 12, "title": "A story", "state": "closed", "state_reason": "completed",
        "labels": [{"name": "Story"}, {"name": "status: done"}], "body": "No marker.",
    }
    PLAIN = {
        "number": 13, "title": "Bug", "state": "open",
        "labels": [{"name": "status: planned"}], "body": "",
    }

    def run_reconcile(self, issues, *, write_labels, update_board, branches=(), apply=True,
                      board_failure=None):
        """Return (events, result, stderr): the label edits and board writes in order."""
        by_number = {issue["number"]: issue for issue in issues}
        events = []
        stderr = io.StringIO()

        def record_gh(*args, **kwargs):
            events.append(("gh", args))
            return gh_git.Result(0, "", "")

        def project_item(owner, repo, number, project_owner, project_number):
            if isinstance(board_failure, Exception):
                raise board_failure
            if board_failure is not None:
                raise SystemExit(board_failure or None)
            return (f"item-{number}", "Backlog")

        def set_status(project, item_id, status):
            events.append(("board", item_id, status))

        with (
            patch.object(sync_project_status, "target_issues", return_value=by_number),
            patch.object(
                sync_project_status, "api_collection",
                side_effect=[[{"name": name} for name in branches], []],
            ),
            gh_git.using(gh=record_gh),
            patch.object(
                sync_project_status.project_board, "project_item", side_effect=project_item
            ) as project_item_call,
            patch.object(sync_project_status.project_board, "Project") as project_class,
            patch.object(sync_project_status.project_board, "ensure_removed") as ensure_removed,
            contextlib.redirect_stdout(io.StringIO()) as stdout,
            contextlib.redirect_stderr(stderr),
        ):
            project_class.return_value.set_status.side_effect = (
                lambda item_id, status: events.append(("board", item_id, status))
            )
            result = sync_project_status.reconcile(
                "example-org", "example", apply=apply,
                project_owner="example-org", project_number=42,
                write_labels=write_labels, update_board=update_board,
            )
            board_calls = (
                project_item_call.call_count, project_class.call_count, ensure_removed.call_count
            )
        return events, result, stderr.getvalue(), stdout.getvalue(), board_calls

    @staticmethod
    def edits(events):
        return [event[1] for event in events if event[0] == "gh"]

    def test_labels_only_writes_labels_and_never_calls_the_board(self):
        events, result, _, _, board_calls = self.run_reconcile(
            [self.EPIC, self.PHASE], write_labels=True, update_board=False,
            branches=["11-phase-1-example"],
        )

        self.assertTrue(result)
        self.assertEqual((0, 0, 0), board_calls)
        self.assertEqual(
            [
                ("issue", "edit", "10", "--repo", "example-org/example",
                 "--add-label", "status: in progress"),
                ("issue", "edit", "11", "--repo", "example-org/example",
                 "--add-label", "status: in progress"),
            ],
            self.edits(events),
        )

    def test_an_epic_that_needs_info_without_work_is_labeled_backlog(self):
        epic = {**self.EPIC, "labels": [{"name": "Epic"}, {"name": "needs-info"}]}

        events, _, _, _, _ = self.run_reconcile(
            [epic], write_labels=True, update_board=False
        )

        self.assertEqual(
            [("issue", "edit", "10", "--repo", "example-org/example",
              "--add-label", "status: backlog")],
            self.edits(events),
        )

    def test_a_retired_phase_loses_its_status_label(self):
        retired = {
            **self.PHASE, "state": "closed", "state_reason": "not_planned",
            "labels": [{"name": "Story"}, {"name": "status: planned"}],
        }

        events, _, _, _, _ = self.run_reconcile([retired], write_labels=True, update_board=False)

        self.assertEqual(
            [("issue", "edit", "11", "--repo", "example-org/example",
              "--remove-label", "status: planned")],
            self.edits(events),
        )

    def test_issues_that_are_not_epics_or_phases_keep_their_labels(self):
        events, _, _, _, _ = self.run_reconcile(
            [self.UNRELATED_STORY, self.PLAIN], write_labels=True, update_board=False
        )

        self.assertEqual([], events)

    def test_board_only_sets_the_board_status_and_writes_no_label(self):
        events, result, _, _, _ = self.run_reconcile(
            [self.EPIC, self.PHASE], write_labels=False, update_board=True
        )

        self.assertTrue(result)
        self.assertEqual(
            [("board", "item-10", "Planned"), ("board", "item-11", "Planned")], events
        )

    def test_with_both_the_labels_are_written_before_the_board(self):
        events, result, _, _, _ = self.run_reconcile(
            [self.EPIC, self.PHASE], write_labels=True, update_board=True
        )

        self.assertTrue(result)
        self.assertEqual(
            ["gh", "gh", "board", "board"], [event[0] for event in events]
        )

    def test_a_failing_board_call_is_reported_and_keeps_the_label_writes(self):
        events, result, stderr, _, _ = self.run_reconcile(
            [self.EPIC, self.PHASE], write_labels=True, update_board=True,
            board_failure="gh api graphql failed: board is down",
        )

        self.assertFalse(result)
        self.assertEqual(2, len(self.edits(events)))
        self.assertIn("Board update failed: gh api graphql failed: board is down", stderr)

    def test_a_board_command_error_is_reported_and_keeps_the_label_writes(self):
        events, result, stderr, _, _ = self.run_reconcile(
            [self.EPIC, self.PHASE], write_labels=True, update_board=True,
            board_failure=fake_github.scripted_command_error("board is down"),
        )

        self.assertFalse(result)
        self.assertEqual(2, len(self.edits(events)))
        self.assertIn("Board update failed: ", stderr)
        self.assertIn("board is down", stderr)

    def test_a_board_failure_without_a_message_is_reported_as_unknown(self):
        _, result, stderr, _, _ = self.run_reconcile(
            [self.EPIC], write_labels=True, update_board=True, board_failure="",
        )

        self.assertFalse(result)
        self.assertIn("Board update failed: unknown error", stderr)

    def test_the_board_part_needs_an_owner_and_a_number(self):
        for owner, number in ((None, 42), ("example-org", None)):
            with self.subTest(owner=owner, number=number):
                with self.assertRaisesRegex(SystemExit, "Board owner and number are required"):
                    sync_project_status.reconcile(
                        "example-org", "example", project_owner=owner, project_number=number,
                        write_labels=False, update_board=True,
                    )

    def test_a_dry_run_writes_no_label_and_prints_the_changes(self):
        events, _, _, stdout, _ = self.run_reconcile(
            [self.EPIC], write_labels=True, update_board=False, apply=False
        )

        self.assertEqual([], events)
        self.assertEqual("[dry-run] #10: add status: planned\n", stdout)


class StatusSyncFlagsTest(unittest.TestCase):
    """The command-line flags choose which parts of the sync run."""

    BOARD_ON = {"github_project": {"owner": "example-org", "number": 42}}
    BOARD_OFF = {"project": {"name": "Example"}, "review": {"required_approvals": 0}}

    def run_main(self, argv, context=None):
        calls = {}
        context = self.BOARD_ON if context is None else context
        stdout = io.StringIO()

        def fake_reconcile(owner, repo, **keywords):
            calls["reconcile"] = keywords
            return calls.get("result", True)

        with (
            patch.object(sys, "argv", ["sync-project-status.py", *argv]),
            patch.object(sync_project_status.sync, "origin_repo", return_value=("o", "r")),
            patch.object(sync_project_status, "reconcile", side_effect=fake_reconcile),
            patch.object(
                sync_project_status, "ensure_status_labels",
                side_effect=lambda repository, apply: calls.setdefault("ensured", (repository, apply)),
            ),
            patch.object(
                sync_project_status.project_context, "load_context",
                side_effect=lambda path: calls.setdefault("context_read", True) and context,
            ),
            contextlib.redirect_stdout(stdout),
        ):
            sync_project_status.main()
        calls["stdout"] = stdout.getvalue()
        return calls

    def test_without_a_board_section_the_board_is_skipped_and_the_labels_are_still_written(self):
        calls = self.run_main(["--all", "--apply"], context=self.BOARD_OFF)

        self.assertIn("Board is off; board statuses skipped.", calls["stdout"].splitlines())
        self.assertEqual(("o/r", True), calls["ensured"])
        self.assertTrue(calls["reconcile"]["write_labels"])
        self.assertFalse(calls["reconcile"]["update_board"])
        self.assertIsNone(calls["reconcile"]["project_owner"])

    def test_a_lone_project_flag_is_said_to_be_ignored_when_the_board_is_off(self):
        for argv in (["--project-owner", "example-org"], ["--project-number", "3"]):
            with self.subTest(argv=argv):
                calls = self.run_main(["--all", *argv], context=self.BOARD_OFF)

                self.assertEqual(
                    ["Board is off; board statuses skipped.",
                     "--project-owner and --project-number are ignored: the board is off"],
                    calls["stdout"].splitlines())

    def test_without_a_board_section_the_board_only_flag_changes_nothing_and_does_not_fail(self):
        calls = self.run_main(["--all", "--apply", "--board-only"], context=self.BOARD_OFF)

        self.assertIn("Board is off; board statuses skipped.", calls["stdout"].splitlines())
        self.assertNotIn("ensured", calls)
        self.assertFalse(calls["reconcile"]["write_labels"])
        self.assertFalse(calls["reconcile"]["update_board"])

    def test_with_a_board_section_no_skip_line_is_printed(self):
        calls = self.run_main(["--all", "--apply"])

        self.assertNotIn("Board is off", calls["stdout"])
        self.assertTrue(calls["reconcile"]["update_board"])

    def test_labels_only_ensures_labels_and_never_reads_the_board_configuration(self):
        calls = self.run_main(["--all", "--apply", "--labels-only"])

        self.assertNotIn("context_read", calls)
        self.assertEqual(("o/r", True), calls["ensured"])
        self.assertTrue(calls["reconcile"]["write_labels"])
        self.assertFalse(calls["reconcile"]["update_board"])

    def test_board_only_writes_no_label(self):
        calls = self.run_main(["--all", "--apply", "--board-only"])

        self.assertNotIn("ensured", calls)
        self.assertFalse(calls["reconcile"]["write_labels"])
        self.assertTrue(calls["reconcile"]["update_board"])
        self.assertEqual("example-org", calls["reconcile"]["project_owner"])

    def test_without_a_flag_labels_and_board_both_run(self):
        calls = self.run_main(["--issue", "5"])

        self.assertEqual(("o/r", False), calls["ensured"])
        self.assertTrue(calls["reconcile"]["write_labels"])
        self.assertTrue(calls["reconcile"]["update_board"])

    def test_the_two_flags_exclude_each_other(self):
        stderr = io.StringIO()
        with (
            patch.object(sys, "argv", ["sync-project-status.py", "--all", "--labels-only", "--board-only"]),
            contextlib.redirect_stderr(stderr),
            self.assertRaises(SystemExit) as stop,
        ):
            sync_project_status.parse_arguments()

        self.assertEqual(2, stop.exception.code)
        self.assertIn("not allowed with argument", stderr.getvalue())

    def test_it_exits_non_zero_when_the_board_part_failed(self):
        with (
            patch.object(sys, "argv", ["sync-project-status.py", "--all", "--apply"]),
            patch.object(sync_project_status.sync, "origin_repo", return_value=("o", "r")),
            patch.object(sync_project_status, "reconcile", return_value=False),
            patch.object(sync_project_status, "ensure_status_labels"),
            patch.object(
                sync_project_status.project_context, "load_context",
                return_value={"github_project": {"owner": "example-org", "number": 42}},
            ),
            self.assertRaises(SystemExit) as stop,
        ):
            sync_project_status.main()

        self.assertEqual(1, stop.exception.code)


class BoardTokenRoutingTest(unittest.TestCase):
    """The board token reaches board calls only; label and issue writes use GITHUB_TOKEN."""

    ACTIONS_TOKEN = "actions-token-example"
    BOARD_TOKEN = "board-token-example"

    def load_sync_with_tokens(self):
        path = SCRIPT_PATH.with_name("sync-task-issues.py")
        spec = importlib.util.spec_from_file_location("sync_task_issues_token_test", path)
        module = importlib.util.module_from_spec(spec)
        with patch.dict(
            "os.environ",
            {"GH_TOKEN": self.ACTIONS_TOKEN, "BOARD_GH_TOKEN": self.BOARD_TOKEN},
        ):
            spec.loader.exec_module(module)
            return module

    EMPTY_PROJECT_ITEMS = '{"data": {"repository": {"issue": {"projectItems": {"nodes": []}}}}}'

    def environments_of_gh_calls(self, function, *args):
        """The environments the real `gh_git` runner gave the `gh` calls `function` made, with a
        stub in place of the process start."""
        seen = []

        def spawn(argv, *, cwd, env, input, timeout):
            seen.append(env)
            return subprocess.CompletedProcess(argv, 0, self.EMPTY_PROJECT_ITEMS.encode(), b"")

        runner = gh_git.Runner(spawn=spawn, sleep=lambda seconds: None)
        with (
            patch.dict("os.environ", {"GH_TOKEN": self.ACTIONS_TOKEN,
                                      "BOARD_GH_TOKEN": self.BOARD_TOKEN}),
            gh_git.using(gh=runner.gh),
        ):
            function(*args)
        return seen

    def test_gh_calls_of_the_sync_do_not_carry_the_board_token(self):
        self.load_sync_with_tokens()

        environments = self.environments_of_gh_calls(gh_git.run_gh, "api", "user")

        self.assertEqual(self.ACTIONS_TOKEN, environments[0]["GH_TOKEN"])
        self.assertNotIn("BOARD_GH_TOKEN", environments[0].keys())

    def test_label_and_issue_writes_run_with_the_actions_token_only(self):
        self.load_sync_with_tokens()

        environments = self.environments_of_gh_calls(
            gh_git.run_gh, "issue", "edit", "1", "--add-label", "status: done"
        )

        for env in environments:
            self.assertEqual(self.ACTIONS_TOKEN, env["GH_TOKEN"])
            self.assertNotIn("BOARD_GH_TOKEN", env.keys())

    def test_board_calls_run_with_the_board_token(self):
        module = self.load_sync_with_tokens()

        with patch.object(sync_project_status.project_board, "sync", module):
            environments = self.environments_of_gh_calls(
                sync_project_status.project_board.project_item_details,
                "example-org", "example", 7, "example-org", 42,
            )

        self.assertEqual(self.BOARD_TOKEN, environments[0]["GH_TOKEN"])
        self.assertNotIn("BOARD_GH_TOKEN", environments[0].keys())

    def test_the_real_label_writers_run_with_the_actions_token_only(self):
        module = self.load_sync_with_tokens()
        calls = []

        def spawn(argv, *, cwd, env, input, timeout):
            calls.append((argv, env))
            stdout = b"[]" if argv[1:3] == ["label", "list"] else b""
            return subprocess.CompletedProcess(argv, 0, stdout, b"")

        runner = gh_git.Runner(spawn=spawn, sleep=lambda seconds: None)
        with (
            patch.dict("os.environ", {"GH_TOKEN": self.ACTIONS_TOKEN,
                                      "BOARD_GH_TOKEN": self.BOARD_TOKEN}),
            patch.object(sync_project_status, "sync", module),
            gh_git.using(gh=runner.gh),
            contextlib.redirect_stdout(io.StringIO()),
        ):
            sync_project_status.write_status_labels(
                "example-org/example", 7, ["status: planned"], "status: done", True
            )
            sync_project_status.ensure_status_labels("example-org/example", True)

        writes = [
            (command, env) for command, env in calls
            if command[1:3] in (["issue", "edit"], ["label", "create"])
        ]
        self.assertEqual(1 + len(sync_project_status.bootstrap_github.STATUS_LABELS), len(writes))
        for command, env in writes:
            with self.subTest(command=command[1:3]):
                self.assertEqual(self.ACTIONS_TOKEN, env["GH_TOKEN"])
                self.assertNotIn("BOARD_GH_TOKEN", env.keys())


class DirectGhCallsTest(unittest.TestCase):
    """The script calls `gh_git.run_gh` itself: a failed call raises the module's `CommandError`, and
    `main` turns it into the exit message."""

    def test_a_failed_label_listing_raises_command_error_with_the_fakes_calls_recorded(self):
        fake = FakeGitHub()
        fake.unauthenticated = True

        with gh_git.using(gh=fake):
            with self.assertRaises(gh_git.CommandError) as raised:
                sync_project_status.ensure_status_labels("o/r", True)

        self.assertEqual("gh label list", raised.exception.command)
        self.assertEqual([("label", "list")], [call.args[:2] for call in fake.recorded_calls])
        self.assertEqual({False}, {call.board for call in fake.recorded_calls})

    def test_a_failed_api_read_raises_command_error(self):
        fake = FakeGitHub()
        fake.fail_on = lambda args: args[0] == "api"

        with gh_git.using(gh=fake):
            with self.assertRaises(gh_git.CommandError):
                sync_project_status.api_json("repos/o/r/branches")

    def test_a_failed_label_edit_raises_command_error(self):
        fake = FakeGitHub()
        fake.add_issue(7, "body")
        fake.fail_on = lambda args: args[:2] == ("issue", "edit")

        with gh_git.using(gh=fake):
            with self.assertRaises(gh_git.CommandError):
                sync_project_status.write_status_labels(
                    "o/r", 7, ["status: planned"], "status: done", True)

    def run_main(self, fake, *argv):
        stderr = io.StringIO()
        with (
            patch.object(sys, "argv", ["sync-project-status.py", *argv]),
            patch.object(sync_project_status.sync, "origin_repo", return_value=("o", "r")),
            gh_git.using(gh=fake),
            contextlib.redirect_stdout(io.StringIO()),
            contextlib.redirect_stderr(stderr),
        ):
            try:
                sync_project_status.main()
            except SystemExit as stopped:
                return stopped.code
        return 0

    def test_main_exits_with_the_command_and_its_stderr_when_a_call_fails(self):
        fake = FakeGitHub()
        fake.unauthenticated = True

        code = self.run_main(fake, "--all", "--labels-only", "--apply")

        self.assertEqual("gh label list failed: To get started with GitHub CLI, please run:  "
                         "gh auth login", code)

    def test_main_exits_with_the_exit_code_when_stderr_is_empty(self):
        def silent_failure(*args, **options):
            raise gh_git.CommandError("gh label list failed: exit 4", "gh label list", 4)

        code = self.run_main(silent_failure, "--all", "--labels-only", "--apply")

        self.assertEqual("gh label list failed: exit 4", code)

    def test_main_succeeds_and_records_only_non_board_calls_for_labels(self):
        fake = FakeGitHub()
        fake.add_issue(1, "body")

        code = self.run_main(fake, "--all", "--labels-only", "--apply")

        self.assertEqual(0, code)
        self.assertTrue(fake.recorded_calls)
        self.assertEqual({False}, {call.board for call in fake.recorded_calls})


class EnsureStatusLabelsTest(unittest.TestCase):
    """`ensure_status_labels` creates the missing status labels before any issue is written."""

    REPOSITORY = "o/r"

    def ensure(self, fake, apply=True):
        output = io.StringIO()
        with (
            gh_git.using(gh=fake),
            contextlib.redirect_stdout(output),
        ):
            sync_project_status.ensure_status_labels(self.REPOSITORY, apply)
        return output.getvalue()

    @staticmethod
    def label(name, color="ABCDEF", description="Existing"):
        return {"name": name, "color": color, "description": description}

    @staticmethod
    def expected_labels(names):
        return {
            name: {"name": name, "color": color, "description": description}
            for name, color, description in sync_project_status.bootstrap_github.LABELS
            if name in names
        }

    def test_it_creates_the_five_labels_with_their_colors_and_descriptions(self):
        fake = FakeGitHub()

        self.ensure(fake)

        self.assertEqual(
            self.expected_labels(sync_project_status.bootstrap_github.STATUS_LABELS),
            fake.repo_labels,
        )
        create = next(call for call in fake.calls if call[:2] == ("label", "create"))
        self.assertIn("--repo", create)
        self.assertEqual(self.REPOSITORY, create[create.index("--repo") + 1])

    def test_it_creates_only_the_missing_labels_and_nothing_else(self):
        fake = FakeGitHub()
        fake.repo_labels = {
            "status: done": self.label("status: done"),
            "Epic": self.label("Epic"),
        }

        self.ensure(fake)

        created = [call[2] for call in fake.calls if call[:2] == ("label", "create")]
        self.assertEqual(
            sorted(set(sync_project_status.bootstrap_github.STATUS_LABELS) - {"status: done"}),
            sorted(created),
        )
        self.assertEqual(self.label("status: done"), fake.repo_labels["status: done"])

    def test_a_case_variant_counts_as_present(self):
        fake = FakeGitHub()
        fake.repo_labels = {"Status: Done": self.label("Status: Done")}

        self.ensure(fake)

        created = [call[2] for call in fake.calls if call[:2] == ("label", "create")]
        self.assertNotIn("status: done", created)
        self.assertEqual(4, len(created))

    def test_it_lists_up_to_500_labels(self):
        fake = FakeGitHub()
        fake.repo_labels = {f"label {number}": self.label(f"label {number}") for number in range(40)}
        fake.repo_labels["status: planned"] = self.label("status: planned")

        self.ensure(fake)

        listing = next(call for call in fake.calls if call[:2] == ("label", "list"))
        self.assertEqual("500", listing[listing.index("--limit") + 1])
        created = [call[2] for call in fake.calls if call[:2] == ("label", "create")]
        self.assertNotIn("status: planned", created)

    def test_a_dry_run_counts_the_creates_as_pending(self):
        with patch.object(sync_project_status.sync, "PENDING", []) as pending:
            self.ensure(FakeGitHub(), apply=False)

        self.assertEqual(
            [f"create label {name}" for name in sync_project_status.bootstrap_github.STATUS_LABELS],
            pending,
        )

    def test_a_non_ascii_look_alike_does_not_count_as_present(self):
        fake = FakeGitHub()
        fake.repo_labels = {"ſtatus: done": self.label("ſtatus: done")}

        self.ensure(fake)

        created = [call[2] for call in fake.calls if call[:2] == ("label", "create")]
        self.assertIn("status: done", created)

    def test_an_unreadable_label_listing_stops_with_a_clear_message(self):
        def garbled(*args, **keywords):
            return gh_git.Result(0, "not json", "")

        with gh_git.using(gh=garbled):
            with self.assertRaisesRegex(SystemExit, "Could not parse the GitHub label list"):
                sync_project_status.ensure_status_labels(self.REPOSITORY, True)

    def test_nothing_is_created_when_all_five_exist(self):
        fake = FakeGitHub()
        fake.repo_labels = {
            name: self.label(name) for name in sync_project_status.bootstrap_github.STATUS_LABELS
        }

        output = self.ensure(fake)

        self.assertEqual([], [call for call in fake.calls if call[:2] == ("label", "create")])
        self.assertEqual("", output)

    def test_an_already_exists_answer_is_success(self):
        fake = FakeGitHub()
        real_call = fake.__call__

        def lose_the_race(*args, **options):
            if args[:2] == ("label", "create"):
                fake.repo_labels[args[2]] = self.label(args[2])  # created by a parallel run
            return real_call(*args, **options)

        with (
            gh_git.using(gh=lose_the_race),
            contextlib.redirect_stdout(io.StringIO()) as output,
        ):
            sync_project_status.ensure_status_labels(self.REPOSITORY, True)

        self.assertEqual(
            set(sync_project_status.bootstrap_github.STATUS_LABELS), set(fake.repo_labels)
        )
        self.assertIn("label status: backlog already exists\n", output.getvalue())
        self.assertNotIn("create label status: backlog", output.getvalue())

    def test_another_create_error_stops_with_its_message(self):
        fake = FakeGitHub()
        fake.fail_on = lambda args: args[:2] == ("label", "create")

        with self.assertRaisesRegex(SystemExit, "simulated failure"):
            self.ensure(fake)

    def test_a_dry_run_prints_the_labels_it_would_create_and_writes_nothing(self):
        fake = FakeGitHub()
        fake.repo_labels = {"status: done": self.label("status: done")}

        output = self.ensure(fake, apply=False)

        self.assertEqual([], fake.mutations())
        self.assertEqual(
            "[dry-run] create label status: backlog\n"
            "[dry-run] create label status: planned\n"
            "[dry-run] create label status: in progress\n"
            "[dry-run] create label status: in review\n",
            output,
        )


if __name__ == "__main__":
    unittest.main()
