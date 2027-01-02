"""Tests for autonomy_merge.py: the review proof, the merge check and the audit (021 Phase 3).

GitHub is `fake_github.py` and Git is a temporary repository with a bare `origin`, so no test
reaches the network or the real `gh`.
"""

import contextlib
from datetime import datetime, timezone
import fcntl
import io
import json
import os
from pathlib import Path
import shlex
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

SCRIPTS = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPTS))

import autonomy_merge  # noqa: E402
from fake_github import FakeGitHub  # noqa: E402
import gh_git  # noqa: E402
from project_context import AUTONOMY_VALUES  # noqa: E402

REPOSITORY_ROOT = SCRIPTS.parent
REVIEWER_DEFINITION = REPOSITORY_ROOT / "agent-definitions" / "code-reviewer.md"
OPEN_PULL_REQUEST_SKILL = REPOSITORY_ROOT / ".agents" / "skills" / "open-pull-request" / "SKILL.md"
COUNTS_LINE = ("Review counts: head=<40-hex sha> critical=<n> required=<n> security=<n> "
               "auditor=<yes|no> auditor_needed=<yes|no>")
REF = "refs/remotes/origin/main"
PR = 412
ISSUE = 12
BRANCH = f"{ISSUE}-chore-tidy-docs"
MARKER = "<!-- autonomy-review-proof v1 -->"
SETTINGS = """[project]
name = "Example"

[github_project]
owner = "example-org"
number = 1

[review]
required_approvals = {approvals}

[autonomy]
max_mode = "{max_mode}"
{max_level}
[blast_radius.routes]
docs = {{ profile = "default", paths = ["docs/**", "specs/**"] }}
code = {{ profile = "implementation", paths = ["src/**"] }}
auth = {{ profile = "critical-review", paths = ["auth/**"] }}
"""


def settings(max_mode="yolo", max_level=None, approvals=0):
    line = "" if max_level is None else f'max_level = "{max_level}"\n'
    return SETTINGS.format(max_mode=max_mode, max_level=line, approvals=approvals)


def counts_line(head, critical=0, required=0, security=0, auditor="no", auditor_needed="no"):
    return (f"Review counts: head={head} critical={critical} required={required} "
            f"security={security} auditor={auditor} auditor_needed={auditor_needed}")


def proof_body(head, critical=0, required=0, auditor="no", auditor_needed="no"):
    return (f"{MARKER}\n**Review proof** for {head[:4]}…{head[-3:]}: {critical} Critical, "
            f"{required} Required open; security-auditor ran: {auditor}; needed: {auditor_needed}.\n"
            f"`head={head} critical={critical} required={required} auditor={auditor} "
            f"auditor_needed={auditor_needed}`")


class MergeTestCase(unittest.TestCase):
    """A clone whose `origin` is a bare repository reached through a stand-in for ssh, one pull
    request that changes a documentation file, and a fake GitHub that knows it."""

    extra_base_files = {}

    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.directory = Path(temporary.name).resolve()
        self.home = self.directory / "home"
        self.home.mkdir()
        environment = {"HOME": str(self.home), "GIT_CONFIG_NOSYSTEM": "1",
                       "GIT_AUTHOR_NAME": "Example", "GIT_AUTHOR_EMAIL": "example@example.invalid",
                       "GIT_COMMITTER_NAME": "Example",
                       "GIT_COMMITTER_EMAIL": "example@example.invalid"}
        patcher = mock.patch.dict(os.environ, environment)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.fake = FakeGitHub()
        self.enterContext(gh_git.using(gh=self.fake))
        self.make_repositories()

    def git(self, folder, *arguments):
        result = subprocess.run(["git", "-C", str(folder), *arguments], capture_output=True,
                                text=True, check=False)
        self.assertEqual(0, result.returncode, f"git {arguments}: {result.stderr}")
        return result.stdout.strip()

    def write(self, folder, path, text):
        target = folder / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8")

    def commit(self, folder, message):
        self.git(folder, "add", "--all")
        self.git(folder, "commit", "--quiet", "-m", message)
        return self.git(folder, "rev-parse", "HEAD")

    def make_repositories(self):
        context = settings()
        self.bare = self.directory / "remote.git"
        self.git(self.directory, "init", "--quiet", "--bare", "--initial-branch=main", str(self.bare))
        self.root = self.directory / "work"
        self.git(self.directory, "init", "--quiet", "--initial-branch=main", str(self.root))
        self.write(self.root, "project-context.toml", context)
        self.write(self.root, "src/old.py", "one\ntwo\nthree\nfour\nfive\n")
        self.write(self.root, "auth/token.py", "a\nb\nc\nd\ne\n")
        for path, text in self.extra_base_files.items():
            self.write(self.root, path, text)
        self.base = self.commit(self.root, "Start")
        self.git(self.root, "remote", "add", "origin", str(self.bare))
        self.git(self.root, "push", "--quiet", "origin", "main")
        self.publish_pull_request()
        ssh = self.directory / "ssh"
        ssh.write_text(f"#!/bin/sh\nexec git upload-pack {shlex.quote(str(self.bare))}\n",
                       encoding="utf-8")
        ssh.chmod(0o755)
        self.git(self.root, "remote", "set-url", "origin", "ssh://git@example.invalid/o/r.git")
        self.git(self.root, "config", "core.sshCommand", shlex.quote(str(ssh)))
        self.git(self.root, "config", "ssh.variant", "simple")
        self.git(self.root, "config", "autonomy.mode", "yolo")
        self.source = self.directory / "extracted"
        self.write(self.source, "project-context.toml", context)
        (self.source / "agent-definitions").mkdir()
        shutil.copy(REPOSITORY_ROOT / "agent-definitions" / "agents.toml",
                    self.source / "agent-definitions" / "agents.toml")

    def publish_pull_request(self):
        """The head commit exists only on the remote, as `refs/pull/<n>/head`."""
        author = self.directory / "author"
        self.git(self.directory, "clone", "--quiet", str(self.bare), str(author))
        self.write(author, "docs/guide.md", "Guide.\n")
        self.head = self.commit(author, "Change")
        self.git(author, "push", "--quiet", "origin", f"HEAD:refs/pull/{PR}/head")
        self.fake.add_pull_request(PR, "CHORE: tidy", body="## Merge danger\n\nDoor: two-way\n",
                                   head_ref=BRANCH, head_sha=self.head, author="tester")
        self.fake.add_issue(ISSUE, "body", title="CHORE: tidy")

    def comment(self, body, number=PR, login="tester", created="2026-02-01T00:00:00Z",
                updated=None):
        self.fake.add_comment(number, body, login=login, created_at=created, updated_at=updated)

    def bodies(self, number=PR):
        return [c["body"] for c in self.fake.comments.get(number, []) if c is not None]

    def run_main(self, *command, input_text=""):
        argv = ["--root", str(self.root), "--commit", self.base, "--ref", REF, *command]
        out, err = io.StringIO(), io.StringIO()
        with mock.patch("sys.stdin", io.StringIO(input_text)), \
                contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = autonomy_merge.main(argv, source_root=self.source, home_dir=self.home)
        return code, out.getvalue(), err.getvalue()


class RecordReviewTest(MergeTestCase):
    def record(self, report):
        return self.run_main("record-review", str(PR), input_text=report)

    def test_it_posts_the_proof_of_contracts_review_proof(self):
        report = f"## Review\n\n- [a.py:1] a secret finding\n\n{counts_line(self.head, critical=1)}\n"
        code, out, _ = self.record(report)
        self.assertEqual(0, code)
        self.assertEqual([proof_body(self.head, critical=1)], self.bodies())
        self.assertNotIn("finding", self.bodies()[0])
        self.assertNotIn("security=", self.bodies()[0])
        self.assertIn("Posted", out)

    def test_every_value_is_copied_from_the_line(self):
        line = counts_line(self.head, required=2, auditor="yes", auditor_needed="yes")
        self.assertEqual(0, self.record(line + "\r\n")[0])
        self.assertEqual([proof_body(self.head, required=2, auditor="yes", auditor_needed="yes")],
                         self.bodies())

    def test_a_missing_malformed_or_repeated_line_posts_nothing(self):
        good = counts_line(self.head)
        reports = {
            "missing": "## Review\n",
            "malformed": good.replace("critical=0", "critical=none"),
            "indented": "  " + good,
            "extra text": good + " (none open)",
            "short head": counts_line(self.head[:12]),
            "twice": f"{good}\n{good}",
            "second broken": f"{good}\nReview counts: head=x",
        }
        for name, report in reports.items():
            with self.subTest(name=name):
                code, _, err = self.record(report)
                self.assertEqual(1, code)
                self.assertIn("Review counts", err)
                self.assertEqual([], self.fake.mutations())

    def test_a_head_other_than_the_current_one_is_refused(self):
        code, _, err = self.record(counts_line(self.base))
        self.assertEqual(1, code)
        self.assertIn(self.head, err)
        self.assertEqual([], self.fake.mutations())

    def test_a_security_finding_posts_nothing_and_tells_only_the_caller(self):
        code, _, err = self.record(counts_line(self.head, security=1))
        self.assertEqual(1, code)
        self.assertIn("bear", err)
        self.assertIn("The next report on this pull request must say auditor_needed=yes", err)
        self.assertEqual([], self.fake.mutations())

    def test_a_failed_post_is_exit_2(self):
        self.fake.fail_on = lambda args: "POST" in args
        code, _, err = self.record(counts_line(self.head))
        self.assertEqual(2, code)
        self.assertIn("simulated failure", err)

    def test_an_origin_github_does_not_confirm_is_exit_2(self):
        self.git(self.root, "remote", "set-url", "origin", str(self.bare))
        code, _, err = self.record(counts_line(self.head))
        self.assertEqual(2, code)
        self.assertIn("origin", err)
        self.assertEqual([], self.fake.mutations())


ALL_RULES = [1, 2, 3, 4, 5, 6, 7, 8]
RULE_NAMES = ["mode", "level", "review", "door", "auditor", "open decisions", "control files",
              "origin"]
OPEN_DECISIONS = "<!-- open-decisions -->\n- Name: open, why"
BY_HAND = "The merge hook checks again; agents without enforced hooks never merge."


class CanMergeTestCase(MergeTestCase):
    def proof(self, **values):
        values.setdefault("head", self.head)
        self.comment(proof_body(**values))

    def push(self, files=(), renames=()):
        """A further commit on the pull request's branch, with a clean proof for it."""
        author = self.directory / "author"
        for old, new in renames:
            (author / new).parent.mkdir(parents=True, exist_ok=True)
            self.git(author, "mv", old, new)
        for path in files:
            self.write(author, path, "Changed.\n")
        self.head = self.commit(author, "More")
        self.git(author, "push", "--quiet", "origin", f"HEAD:refs/pull/{PR}/head")
        self.fake.pull_requests[PR]["head"]["sha"] = self.head

    def verdict(self):
        code, out, err = self.run_main("can-merge", str(PR), "--json")
        self.assertEqual("", err)
        return code, json.loads(out)

    def assert_failed(self, *numbers):
        code, verdict = self.verdict()
        failed = [rule["number"] for rule in verdict["rules"] if not rule["passed"]]
        self.assertEqual(list(numbers), failed, verdict["reasons"])
        self.assertEqual(("ask", 1) if numbers else ("allowed", 0), (verdict["answer"], code))
        self.assertEqual(ALL_RULES, [rule["number"] for rule in verdict["rules"]])
        for rule in verdict["rules"]:
            self.assertEqual(rule["passed"], rule["reason"] == "")
        return verdict


class CanMergeVerdictTest(CanMergeTestCase):
    def test_a_clean_pull_request_is_allowed(self):
        self.proof()
        missing = subprocess.run(["git", "-C", str(self.root), "cat-file", "-e", self.head],
                                 capture_output=True, check=False)
        self.assertNotEqual(0, missing.returncode, "the head must have to be fetched")
        verdict = self.assert_failed()
        self.assertEqual(
            {"answer", "action", "mode", "reasons", "pr", "repository", "head_sha", "base_sha",
             "level", "max_level", "review_proof", "rules"}, set(verdict))
        self.assertEqual(("merge", PR, "o/r", self.head, self.base, "low", "low", []),
                         tuple(verdict[key] for key in (
                             "action", "pr", "repository", "head_sha", "base_sha", "level",
                             "max_level", "reasons")))
        self.assertEqual("yolo", verdict["mode"]["active"])
        self.assertTrue(verdict["review_proof"].endswith(f"#issuecomment-{PR}001"))
        self.assertEqual(RULE_NAMES, [rule["name"] for rule in verdict["rules"]])
        self.assertEqual([], self.fake.mutations())

    def test_by_hand_it_prints_the_verdict_and_no_merge_command(self):
        self.proof()
        code, out, _ = self.run_main("can-merge", str(PR))
        self.assertEqual(0, code)
        self.assertEqual(
            f"allowed: merge #{PR} at {self.head[:4]}…{self.head[-3:]} (mode yolo, level low, "
            "max_level low)\n  pass  1 mode, 2 level, 3 review, 4 door, 5 auditor, "
            f"6 open decisions, 7 control files, 8 origin\n\n{BY_HAND}\n", out)
        self.assertNotIn("gh pr merge", out)

    def test_every_failed_rule_is_named_in_the_text(self):
        self.fake.pull_requests[PR]["body"] = "Door: one-way"
        code, out, _ = self.run_main("can-merge", str(PR))
        self.assertEqual(1, code)
        self.assertTrue(out.startswith(f"ask: merge #{PR} at "), out)
        for line in ("  fail  3 review: ", "  fail  4 door: ", "  fail  5 auditor: ",
                     "  pass  1 mode, 2 level, 6 open decisions, 7 control files, 8 origin\n"):
            self.assertIn(line, out)
        self.assertTrue(out.endswith(f"{BY_HAND}\n"))

    def test_text_from_github_is_escaped(self):
        self.proof()
        self.fake.pull_requests[PR]["base_ref"] = "\x1b]0;x"
        _, out, _ = self.run_main("can-merge", str(PR))
        self.assertNotIn("\x1b", out)
        self.assertIn("\\x1b", out)

    def test_git_variables_of_the_caller_do_not_redirect_the_check(self):
        self.proof()
        elsewhere = str(self.directory / "elsewhere")
        with mock.patch.dict(os.environ, {"GIT_DIR": elsewhere, "GIT_OBJECT_DIRECTORY": elsewhere,
                                          "GH_REPO": "someone/else"}):
            # The fetch and every other rule still read this clone; only the mode notices that
            # the variables hide the person's own config, as `check` does.
            self.assert_failed(1)


class CanMergeRuleTest(CanMergeTestCase):
    """One test or more per rule, each breaking only that rule (SC-003)."""

    def setUp(self):
        super().setUp()
        self.proof()

    def test_rule_1_a_mode_below_yolo(self):
        self.git(self.root, "config", "autonomy.mode", "auto")
        self.assert_failed(1)

    def test_rule_2_a_level_above_max_level(self):
        self.push(files=["src/new.py"])
        self.proof()
        verdict = self.assert_failed(2)
        self.assertEqual("normal", verdict["level"])
        self.assertIn("normal is above max_level low", verdict["rules"][1]["reason"])

    def test_rule_3_no_proof(self):
        self.fake.comments[PR] = []
        verdict = self.assert_failed(3, 5)
        self.assertIsNone(verdict["review_proof"])

    def test_rule_3_an_open_finding(self):
        for name in ("critical", "required"):
            with self.subTest(name=name):
                self.fake.comments[PR] = []
                self.proof(**{name: 1})
                self.assert_failed(3)

    def test_rule_3_a_proof_of_an_older_commit(self):
        self.push(files=["docs/more.md"])
        self.assert_failed(3)

    def test_rule_3_an_older_clean_proof_never_stands_in(self):
        clean = proof_body(self.head)
        broken = {
            "edited": {"body": clean, "updated": "2026-02-03T00:00:00Z"},
            "malformed": {"body": clean.replace("critical=0", "critical=none")},
            "other text": {"body": clean.replace("0 Critical", "No Critical")},
            "added text": {"body": f"{clean}\nand more"},
            "quoted marker": {"body": f"See {MARKER}"},
        }
        for name, newest in broken.items():
            with self.subTest(name=name):
                self.fake.comments[PR] = []
                self.proof()
                self.comment(created="2026-02-02T00:00:00Z", **newest)
                self.assert_failed(3, 5)

    def test_rule_3_the_newest_proof_counts(self):
        self.fake.comments[PR] = []
        self.proof(critical=1)
        self.comment(proof_body(self.head), created="2026-02-02T00:00:00Z")
        self.assert_failed()

    def test_rule_3_another_accounts_comment_is_ignored(self):
        self.comment(proof_body(self.head, critical=3), login="someone",
                     created="2026-02-02T00:00:00Z")
        self.assert_failed()
        self.fake.comments[PR] = []
        self.comment(proof_body(self.head), login="someone")
        self.assert_failed(3, 5)

    def test_rule_4_a_door_that_is_not_two_way(self):
        bodies = ["Door: one-way", "No door here", "Door: two-way\nDoor: one-way",
                  "<!-- Door: two-way -->", "```\nDoor: two-way\n```"]
        for body in bodies:
            with self.subTest(body=body):
                self.fake.pull_requests[PR]["body"] = body
                self.assert_failed(4)

    def test_rule_5_the_proof_says_an_audit_ran_or_is_needed(self):
        for name in ("auditor", "auditor_needed"):
            with self.subTest(name=name):
                self.fake.comments[PR] = []
                self.proof(**{name: "yes"})
                self.assert_failed(5)

    def test_rule_5_a_critical_review_route(self):
        self.push(files=["auth/token.py"])
        self.proof()
        verdict = self.assert_failed(2, 5)
        self.assertIn("auth/token.py", verdict["rules"][4]["reason"])

    def test_rule_5_anything_under_github(self):
        self.push(files=[".github/pull_request_template.md"])
        self.proof()
        self.assert_failed(2, 5, 7)

    def test_rule_6_an_open_decision(self):
        self.comment(OPEN_DECISIONS, number=ISSUE)
        self.assert_failed(6)

    def test_rule_6_two_open_decisions_comments(self):
        for _ in range(2):
            self.comment("<!-- open-decisions -->", number=ISSUE)
        self.assert_failed(6)

    def test_rule_6_another_accounts_comment_is_ignored(self):
        self.comment(OPEN_DECISIONS, number=ISSUE, login="someone")
        self.comment("<!-- open-decisions -->\n", number=ISSUE)
        self.assert_failed()

    def test_rule_6_a_branch_without_an_issue_number(self):
        for branch in ("topic", "021-autonomy-modes"):
            with self.subTest(branch=branch):
                self.fake.pull_requests[PR]["head"]["ref"] = branch
                self.assert_failed(6)

    def test_rule_7_a_path_under_specs(self):
        self.push(files=["specs/001-example/notes.md"])
        self.proof()
        self.assert_failed(7)

    def test_rule_7_a_control_file(self):
        self.push(files=["docs/autonomy-modes.md"])
        self.proof()
        verdict = self.assert_failed(7)
        self.assertIn("docs/autonomy-modes.md", verdict["rules"][6]["reason"])

    def change_only(self, path):
        """Replaces the pull request's commits with one that changes only `path`."""
        author = self.directory / "author"
        self.git(author, "reset", "--quiet", "--hard", self.base)
        self.write(author, path, "Changed.\n")
        self.head = self.commit(author, "One file")
        self.git(author, "push", "--quiet", "--force", "origin", f"HEAD:refs/pull/{PR}/head")
        self.fake.pull_requests[PR]["head"]["sha"] = self.head

    def test_rule_7_each_kind_of_control_file(self):
        paths = ("scripts/new_check.py", "CLAUDE.md", "src/app/CLAUDE.md", "docs/CODEOWNERS",
                 "ROADMAP.md", "docs/sub-agents.md")
        for path in paths:
            with self.subTest(path=path):
                self.change_only(path)
                rule = self.verdict()[1]["rules"][6]
                self.assertFalse(rule["passed"])
                self.assertIn(path, rule["reason"])

    def test_rule_7_a_projects_own_document_passes(self):
        self.change_only("docs/our-own-guide.md")
        self.proof()
        self.assert_failed()

    def test_rule_8_a_pull_request_that_is_not_open(self):
        for merged, said in ((True, "already merged"), (False, "it is closed")):
            with self.subTest(said=said):
                self.fake.pull_requests[PR].update(state="closed", merged=merged)
                verdict = self.assert_failed(8)
                self.assertIn(said, verdict["rules"][7]["reason"])

    def test_rule_8_the_base_the_head_repository_and_the_author(self):
        pull = self.fake.pull_requests[PR]
        for name, key, value in (("base", "base_ref", "release"),
                                 ("head repository", "head", {**pull["head"],
                                                              "repo": {"full_name": "x/r"}}),
                                 ("deleted head repository", "head", {**pull["head"],
                                                                      "repo": None}),
                                 ("author", "user", {"login": "someone"})):
            with self.subTest(name=name):
                before = pull[key]
                pull[key] = value
                self.assert_failed(8)
                pull[key] = before


class CanMergeRenameTest(CanMergeTestCase):
    """Both paths of a rename count, also when the person's Git config turns renames off."""

    extra_base_files = {"specs/000-old/spec.md": "a\nb\nc\nd\ne\n"}

    def setUp(self):
        super().setUp()
        self.git(self.root, "config", "diff.renames", "false")

    def test_a_control_file_renamed_away(self):
        self.push(renames=[("specs/000-old/spec.md", "docs/old-spec.md")])
        self.proof()
        verdict = self.assert_failed(7)
        self.assertIn("specs/000-old/spec.md", verdict["rules"][6]["reason"])

    def test_a_critical_file_renamed_away(self):
        self.push(renames=[("auth/token.py", "docs/token.md")])
        self.proof()
        self.assert_failed(2, 5)


class SecurityFindingRemovesProofTest(CanMergeTestCase):
    def record_security_finding(self):
        return self.run_main("record-review", str(PR),
                             input_text=counts_line(self.head, security=1))

    def test_the_earlier_proof_of_this_head_is_removed_and_can_merge_asks(self):
        self.proof()
        self.proof(critical=1)
        code, out, err = self.record_security_finding()
        self.assertEqual((1, ""), (code, out))
        self.assertIn("removed", err)
        self.assertEqual([], self.bodies())
        self.assert_failed(3, 5)

    def test_the_record_or_request_of_an_audit_outlives_a_later_security_finding(self):
        for name in ("auditor", "auditor_needed"):
            with self.subTest(name=name):
                self.fake.comments[PR] = []
                audited = proof_body(self.head, **{name: "yes"})
                # Older than the proof the fake dates when record-review posts it.
                self.comment(audited, created="2025-12-01T00:00:00Z")
                code, _, err = self.record_security_finding()
                self.assertEqual(1, code)
                self.assertNotIn("removed", err)
                self.assertEqual([audited], self.bodies())
                self.push(files=[f"docs/fix-{name}.md"])
                self.assertEqual(0, self.run_main("record-review", str(PR),
                                                  input_text=counts_line(self.head))[0])
                self.assert_failed(5)

    def test_a_longer_note_that_quotes_a_proof_stays(self):
        note = f"Keep this: the proof was\n\n{proof_body(self.head)}"
        self.comment(note)
        code, _, err = self.record_security_finding()
        self.assertEqual(1, code)
        self.assertNotIn("removed", err)
        self.assertEqual([note], self.bodies())

    def test_every_other_comment_stays(self):
        self.comment(proof_body(self.head), login="someone")
        self.comment(f"`head={self.head} critical=0 required=0 auditor=no auditor_needed=no`")
        self.comment(proof_body("4" * 40))
        before = self.bodies()
        code, _, err = self.record_security_finding()
        self.assertEqual(1, code)
        self.assertNotIn("removed", err)
        self.assertEqual(before, self.bodies())
        self.assertEqual([], self.fake.mutations())

    def test_a_proof_that_cannot_be_removed_is_exit_2_and_named(self):
        self.proof()
        self.fake.fail_on = lambda args: "DELETE" in args
        code, _, err = self.record_security_finding()
        self.assertEqual(2, code)
        self.assertIn("still there", err)
        self.assertIn(f"#issuecomment-{PR}001", err)
        self.assertEqual([proof_body(self.head)], self.bodies())


class OlderAuditProofTest(CanMergeTestCase):
    """A `security-auditor` run or request in any of the person's proofs counts (FR-018 rule 5)."""

    def newer_clean_proof(self):
        self.comment(proof_body(self.head), created="2026-02-02T00:00:00Z")

    def test_a_newer_clean_proof_does_not_withdraw_an_audit_run_or_request(self):
        reasons = {
            "auditor": "a review proof on the pull request says security-auditor ran",
            "auditor_needed":
                "a review proof on the pull request says the change needs security-auditor",
        }
        for value, reason in reasons.items():
            said = {value: "yes"}
            older = {
                "plain": {"body": proof_body(self.head, **said)},
                "of another commit": {"body": proof_body("4" * 40, **said)},
                "edited": {"body": proof_body(self.head, **said),
                           "updated": "2026-02-01T12:00:00Z"},
                "malformed": {"body": proof_body(self.head, **said) + "\nand more"},
            }
            for name, comment in older.items():
                with self.subTest(value=value, name=name):
                    self.fake.comments[PR] = []
                    self.comment(**comment)
                    self.newer_clean_proof()
                    verdict = self.assert_failed(5)
                    self.assertEqual(reason, verdict["rules"][4]["reason"])

    def test_another_accounts_audit_run_or_request_is_ignored(self):
        for value in ("auditor", "auditor_needed"):
            with self.subTest(value=value):
                self.fake.comments[PR] = []
                self.comment(proof_body(self.head, **{value: "yes"}), login="someone")
                self.newer_clean_proof()
                self.assert_failed()


class CanMergeSettingsTest(CanMergeTestCase):
    def setUp(self):
        super().setUp()
        self.proof()

    def use_settings(self, text):
        self.write(self.source, "project-context.toml", text)

    def test_max_level_normal_allows_a_normal_change(self):
        self.use_settings(settings(max_level="normal"))
        self.push(files=["src/new.py"])
        self.proof()
        self.assertEqual("normal", self.assert_failed()["max_level"])

    def test_max_level_above_normal_asks(self):
        for value in ("high", "anything"):
            with self.subTest(value=value):
                self.use_settings(settings(max_level=value))
                code, verdict = self.verdict()
                self.assertEqual(("ask", 1), (verdict["answer"], code))
                self.assertIn(f"2 level: max_level '{value}' is not low or normal",
                              verdict["reasons"])

    def test_no_setting_changes_rules_3_to_8(self):
        self.fake.comments[PR] = []
        self.push(files=["specs/001-example/notes.md"])
        self.fake.pull_requests[PR].update(body="Door: one-way", base_ref="release")
        self.comment(OPEN_DECISIONS, number=ISSUE)
        sections = [f"{key} = {json.dumps(value)}" for key, values in AUTONOMY_VALUES.items()
                    for value in values]
        sections += ['rules = []', 'skip = "review door auditor"', "required_rules = 0"]
        for section in sections:
            with self.subTest(section=section):
                head = settings().split("[autonomy]")[0]
                self.use_settings(f"{head}[autonomy]\n{section}\n")
                _, verdict = self.verdict()
                failed = {rule["number"] for rule in verdict["rules"] if not rule["passed"]}
                self.assertLessEqual({3, 4, 5, 6, 7, 8}, failed)

    def test_can_merge_takes_no_option_that_changes_a_rule(self):
        parser = autonomy_merge.build_parser()
        commands = next(action for action in parser._actions if action.dest == "command")
        options = [name for action in commands.choices["can-merge"]._actions
                   for name in action.option_strings or [action.dest]]
        self.assertEqual(["-h", "--help", "pr", "--json"], options)

    def test_required_approvals_are_still_waited_for(self):
        self.use_settings(settings(approvals=1))
        code, out, _ = self.run_main("can-merge", str(PR))
        self.assertEqual(0, code)
        self.assertIn("still waits for the ruleset's 1 approval", out)
        _, verdict = self.verdict()
        self.assertEqual("allowed", verdict["answer"])
        self.assertIn("still waits for the ruleset's 1 approval", verdict["reasons"][0])
        self.assertEqual([], self.fake.mutations())

    def test_unreadable_settings_fail_the_rules_that_need_them(self):
        self.use_settings("not toml [")
        self.assert_failed(2, 5)


class CanMergeUnreadableTest(CanMergeTestCase):
    def setUp(self):
        super().setUp()
        self.proof()

    def fail(self, part):
        self.fake.fail_on = lambda args: any(part in arg for arg in args)

    def test_unreadable_comments_fail_the_rules_that_read_them(self):
        self.fail(f"issues/{PR}/comments")
        verdict = self.assert_failed(3, 5)
        self.assertIn("simulated failure", verdict["rules"][2]["reason"])

    def test_unreadable_open_decisions_fail_rule_6(self):
        self.fail(f"issues/{ISSUE}/comments")
        self.assert_failed(6)

    def test_an_unreadable_gh_user_fails_the_rules_that_need_it(self):
        self.fake.fail_on = lambda args: list(args[:2]) == ["api", "user"]
        self.assert_failed(3, 5, 6, 8)

    def test_a_head_commit_that_cannot_be_fetched_fails_the_rules_of_the_files(self):
        self.fake.pull_requests[PR]["head"]["sha"] = "1" * 40
        verdict = self.assert_failed(2, 3, 5, 7)
        self.assertIsNone(verdict["level"])

    def assert_could_not_decide(self):
        code, verdict = self.verdict()
        self.assertEqual(2, code)
        self.assertEqual({"answer", "action", "mode", "reasons"}, set(verdict))
        self.assertEqual(("ask", "merge"), (verdict["answer"], verdict["action"]))
        self.assertTrue(verdict["reasons"][0].startswith("Could not decide: "))
        code, out, _ = self.run_main("can-merge", str(PR))
        self.assertEqual(2, code)
        self.assertIn("Could not decide: ", out)

    def test_an_unreadable_pull_request(self):
        self.fail(f"pulls/{PR}")
        self.assert_could_not_decide()

    def test_an_origin_that_github_does_not_confirm(self):
        self.git(self.root, "remote", "set-url", "origin", str(self.bare))
        self.assert_could_not_decide()


class AuditTest(CanMergeTestCase):
    def setUp(self):
        super().setUp()
        self.proof()
        self.verdict_merged_on = self.verdict()[1]
        self.records = self.root / ".git" / "autonomy"
        self.records.mkdir()
        self.name = f"{PR}-{self.head}"
        self.record = self.write_record(self.name, json.dumps(self.verdict_merged_on))

    def write_record(self, name, text, age=0):
        path = self.records / f"{name}.json"
        path.write_text(text, encoding="utf-8")
        if age:
            then = path.stat().st_mtime - age
            os.utime(path, (then, then))
        return path

    def merge(self, seconds_after_the_record=0, number=PR, record=None):
        """GitHub says the pull request was merged this long after the record was written."""
        written = (record or self.record).stat().st_mtime
        merged_at = datetime.fromtimestamp(written + seconds_after_the_record, timezone.utc)
        self.fake.pull_requests[number].update(
            state="closed", merged=True, merged_at=merged_at.strftime("%Y-%m-%dT%H:%M:%SZ"))

    def audit(self, finished=None):
        return self.run_main("audit", *(["--finished", finished] if finished else []))

    def audit_comments(self):
        return [body for body in self.bodies() if "autonomy-merge-audit" in body]

    def test_a_merged_pull_request_gets_the_audit_comment_and_loses_the_record(self):
        self.merge()
        code, out, err = self.audit(finished=self.name)
        self.assertEqual((0, ""), (code, err))
        head, base = self.head, self.base
        self.assertEqual([
            "<!-- autonomy-merge-audit v1 -->\n"
            "**Merged by an agent in yolo mode.** Level low (max_level low). "
            f"Head {head[:4]}…{head[-3:]}, base {base[:4]}…{base[-3:]}.\n"
            f"Review proof: {self.verdict_merged_on['review_proof']}. Rules passed: 1 mode, "
            "2 level, 3 review, 4 door, 5 auditor, 6 open decisions, 7 control files, 8 origin."
        ], self.audit_comments())
        self.assertFalse(self.record.exists())
        self.assertIn(f"#{PR}", out)

    def test_one_audit_comment_per_pull_request(self):
        self.merge()
        self.comment("<!-- autonomy-merge-audit v1 -->\nalready there")
        self.assertEqual(0, self.audit(finished=self.name)[0])
        self.assertEqual(1, len(self.audit_comments()))
        self.assertFalse(self.record.exists())

    def test_another_accounts_audit_comment_does_not_count(self):
        self.merge()
        self.comment("<!-- autonomy-merge-audit v1 -->\nnot ours", login="someone")
        self.audit(finished=self.name)
        self.assertEqual(2, len(self.audit_comments()))

    def test_a_pull_request_not_merged_with_the_recorded_head_gets_none(self):
        for merged, head in ((False, self.head), (True, "2" * 40)):
            with self.subTest(merged=merged):
                self.write_record(self.name, json.dumps(self.verdict_merged_on))
                self.fake.pull_requests[PR]["merged"] = merged
                self.fake.pull_requests[PR]["head"]["sha"] = head
                self.assertEqual(0, self.audit(finished=self.name)[0])
                self.assertEqual([], self.audit_comments())
                self.assertFalse(self.record.exists())

    def test_github_not_readable_or_writable_keeps_the_record(self):
        self.merge()
        for name, fails in (("read", lambda args: any(f"pulls/{PR}" in a for a in args)),
                            ("write", lambda args: "POST" in args)):
            with self.subTest(name=name):
                self.fake.fail_on = fails
                code, _, err = self.audit(finished=self.name)
                self.assertEqual(2, code)
                self.assertIn("simulated failure", err)
                self.assertTrue(self.record.exists())
                self.assertEqual([], self.audit_comments())

    def test_a_recent_record_of_another_merge_is_left_alone(self):
        self.merge()
        before = len(self.fake.calls)
        for finished in (None, f"7-{'3' * 40}"):
            with self.subTest(finished=finished):
                self.assertEqual((0, "", ""), self.audit(finished=finished))
                self.assertTrue(self.record.exists())
        self.assertEqual(before, len(self.fake.calls))

    def test_a_record_older_than_ten_minutes_is_swept(self):
        self.write_record(self.name, json.dumps(self.verdict_merged_on), age=11 * 60)
        self.merge()
        self.assertEqual(0, self.audit()[0])
        self.assertEqual(1, len(self.audit_comments()))
        self.assertFalse(self.record.exists())

    def test_the_sweep_posts_only_for_a_merge_made_when_the_record_was_written(self):
        for seconds, comments in ((-110, 1), (110, 1), (-130, 0), (130, 0), (3600, 0)):
            with self.subTest(seconds=seconds):
                self.fake.comments[PR] = []
                self.write_record(self.name, json.dumps(self.verdict_merged_on), age=3 * 3600)
                self.merge(seconds_after_the_record=seconds)
                code, out, err = self.audit()
                self.assertEqual((0, ""), (code, err))
                self.assertEqual(comments, len(self.audit_comments()))
                self.assertFalse(self.record.exists())
                if not comments:
                    self.assertIn("merged at another time", out)

    def test_the_merge_that_just_ran_is_posted_whatever_its_merge_time(self):
        self.merge(seconds_after_the_record=3600)
        self.assertEqual(0, self.audit(finished=self.name)[0])
        self.assertEqual(1, len(self.audit_comments()))

    def test_a_record_another_process_is_handling_is_skipped_silently(self):
        self.merge()
        with self.record.open("rb") as held:
            fcntl.flock(held, fcntl.LOCK_EX)
            self.assertEqual((0, "", ""), self.audit(finished=self.name))
        self.assertEqual([], self.audit_comments())
        self.assertTrue(self.record.exists())

    def test_a_record_gone_once_locked_is_skipped_silently(self):
        self.merge()
        with mock.patch("fcntl.flock", side_effect=lambda *_: self.record.unlink()):
            self.assertEqual((0, "", ""), self.audit(finished=self.name))
        self.assertEqual([], self.audit_comments())

    def test_the_record_is_locked_while_its_comment_is_posted(self):
        self.merge()
        locked_at_post = []

        def try_to_lock(args):
            if "POST" in args:
                with self.record.open("rb") as other:
                    try:
                        fcntl.flock(other, fcntl.LOCK_EX | fcntl.LOCK_NB)
                        locked_at_post.append(False)
                    except BlockingIOError:
                        locked_at_post.append(True)

        self.fake.before_call = try_to_lock
        self.assertEqual(0, self.audit(finished=self.name)[0])
        self.assertEqual([True], locked_at_post)

    def test_a_record_that_is_no_verdict_is_dropped_and_the_others_are_handled(self):
        self.fake.add_pull_request(1, "x", head_sha=self.head)
        for text in ("{", "{}", "[]", '{"rules": 1}'):
            with self.subTest(text=text):
                self.fake.comments[PR] = []
                self.write_record(self.name, json.dumps(self.verdict_merged_on))
                broken = self.write_record(f"1-{self.head}", text, age=11 * 60)
                self.merge()
                self.merge(number=1, record=broken)
                code, _, err = self.audit(finished=self.name)
                self.assertEqual(2, code)
                self.assertIn("#1 is not readable as a verdict", err)
                self.assertFalse(broken.exists())
                self.assertEqual(1, len(self.audit_comments()))
                self.assertFalse(self.record.exists())

    def test_with_no_record_nothing_is_read_from_github(self):
        self.record.unlink()
        before = len(self.fake.calls)
        self.assertEqual((0, "", ""), self.audit())
        self.assertEqual(before, len(self.fake.calls))


class GhFolderTest(CanMergeTestCase):
    """`gh` picks the account by folder, so it must run in the person's checkout."""

    def test_every_gh_call_runs_in_the_checkout_not_in_the_extracted_copy(self):
        folders = []

        def spawn(argv, *, cwd, env, input, timeout):
            folders.append(Path(cwd))
            answer = self.fake(*argv[1:], check=False)
            return subprocess.CompletedProcess(argv, answer.returncode, answer.stdout.encode(),
                                               answer.stderr.encode())

        self.proof()
        before = gh_git.ROOT
        with gh_git.using(gh=gh_git.Runner(spawn=spawn).gh):
            self.assertEqual(0, self.run_main("can-merge", str(PR))[0])
            self.assertEqual(0, self.run_main("record-review", str(PR),
                                              input_text=counts_line(self.head))[0])
        self.assertEqual({self.root}, set(folders))
        self.assertEqual(before, gh_git.ROOT)


class CommentTimesTest(unittest.TestCase):
    def test_the_fake_lists_the_author_and_the_created_and_updated_times(self):
        fake = FakeGitHub()
        fake.add_comment(5, "first", login="tester", created_at="2026-02-01T00:00:00Z")
        fake.add_comment(5, "second", updated_at="2026-03-01T00:00:00Z")
        with gh_git.using(gh=fake):
            path = "repos/o/r/issues/comments/5001"
            gh_git.run_gh("api", "-X", "PATCH", path, "-f", "body=edited")
            listed = gh_git.run_gh("api", "--paginate", "repos/o/r/issues/5/comments?per_page=100",
                                   json=True)
        self.assertEqual(["tester", "reviewer"], [c["user"]["login"] for c in listed])
        self.assertNotEqual(listed[0]["created_at"], listed[0]["updated_at"])
        self.assertEqual("2026-03-01T00:00:00Z", listed[1]["updated_at"])
        self.assertTrue(listed[0]["html_url"].endswith("#issuecomment-5001"))


def section_of(text, heading):
    """The text of a `## ` section, up to the next one outside a code fence."""
    lines, fenced, inside = [], False, False
    for line in text.split("\n"):
        if line.startswith("```"):
            fenced = not fenced
        elif line.startswith("## ") and not fenced:
            inside = line == heading
        if inside:
            lines.append(line)
    return "\n".join(lines)


class CommentReadingModuleTest(unittest.TestCase):
    def test_reading_the_comments_loads_no_bootstrap_script(self):
        program = ("import sys; sys.path.insert(0, sys.argv[1]); import open_decisions_comment; "
                   "print(sorted(name for name in sys.modules "
                   "if name.startswith(('start_work', 'bootstrap', 'open_decisions'))))")
        found = subprocess.run([sys.executable, "-I", "-c", program, str(SCRIPTS)],
                               capture_output=True, text=True, check=False)
        self.assertEqual("", found.stderr)
        self.assertEqual("['open_decisions_comment']", found.stdout.strip())


class ReviewerCountsLineTest(unittest.TestCase):
    def setUp(self):
        self.text = REVIEWER_DEFINITION.read_text(encoding="utf-8")

    def test_it_asks_for_the_exact_line_as_the_last_line_in_both_modes(self):
        template = section_of(self.text, "## Review Output Template")
        self.assertIn(f"{COUNTS_LINE}\n```", template)
        self.assertIn("Review counts", section_of(self.text, "## PR Mode"))
        self.assertIn("last line", section_of(self.text, "## Review Counts Line"))
        self.assertIn(COUNTS_LINE, section_of(self.text, "## Review Counts Line"))

    def test_it_says_what_the_security_and_auditor_values_mean(self):
        section = section_of(self.text, "## Review Counts Line")
        for name, meaning in (
            ("`security`", "bear on security"),
            ("`auditor`", "`security-auditor` pass ran"),
            ("`auditor_needed`", "authentication, tokens, permissions"),
        ):
            with self.subTest(name=name):
                line = next(line for line in section.split("\n") if line.startswith(f"- {name}"))
                self.assertIn(meaning, line)

    def test_an_earlier_request_or_security_finding_makes_the_next_report_need_an_auditor(self):
        section = section_of(self.text, "## Review Counts Line")
        line = next(line for line in section.split("\n") if line.startswith("- `auditor_needed`"))
        self.assertIn("an earlier review of the change said `auditor_needed=yes` or had a finding "
                      "that bears on security", line)

    def test_a_re_review_gets_the_earlier_counts_line(self):
        words = " ".join(OPEN_PULL_REQUEST_SKILL.read_text(encoding="utf-8").split())
        self.assertIn("also pass the earlier report's `Review counts` line, because a request for "
                      "`security-auditor` stays", words)

    def test_the_counts_line_never_reaches_github_from_pr_mode(self):
        self.assertIn("never in the GitHub review", section_of(self.text, "## PR Mode"))


if __name__ == "__main__":
    unittest.main()
