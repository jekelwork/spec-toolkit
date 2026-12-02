import base64
import contextlib
import io
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import time
from types import SimpleNamespace
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))

import blast_radius  # noqa: E402
from blast_radius import Citation  # noqa: E402
import fake_github  # noqa: E402,F401
from fake_github import API, FakeGitHub  # noqa: E402
import roadmap_issues  # noqa: E402


def make_repo(files):
    """A temporary Git repository tracking `files` (path -> text); returns its Path."""
    directory = tempfile.TemporaryDirectory()
    root = Path(directory.name)
    git(root, "init", "-q", "-b", "main")
    for name, text in files.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    git(root, "add", "-A")
    return root, directory


def git(root, *args):
    subprocess.run(["git", "-C", str(root), "-c", "user.name=t", "-c", "user.email=t@example.com",
                    "-c", "commit.gpgsign=false", *args], check=True, capture_output=True)


def gh_json(fake, *args):
    return json.loads(fake(*args, check=False).stdout)


class FakeGitHubReadsTest(unittest.TestCase):
    """The reads blast_radius.py makes, as the fake answers them."""

    def test_open_listing_includes_pull_requests_and_skips_closed_issues(self):
        fake = FakeGitHub()
        fake.add_issue(1, "open issue")
        fake.add_issue(2, "closed issue", state="closed")
        fake.add_pull_request(3, "a pull request")
        result = fake("api", "--paginate", f"{API}/issues?state=open&per_page=100")
        numbers = [item["number"] for item in json.loads(result.stdout)]
        self.assertEqual(numbers, [1, 3])

    def test_open_listing_is_paginated(self):
        fake = FakeGitHub()
        fake.page_size = 2
        for number in range(1, 6):
            fake.add_issue(number, "body")
        result = fake("api", "--paginate", "--jq", ".[].number",
                      f"{API}/issues?state=open&per_page=100")
        self.assertEqual(result.stdout.split(), ["1", "2", "3", "4", "5"])

    def test_linked_branches_of_an_issue(self):
        fake = FakeGitHub()
        fake.add_issue(7, "phase")
        fake.linked_branches[7] = ["7-phase-1-x", "7-phase-1-y"]
        query = "query($owner: String!, $name: String!, $number: Int!) { linkedBranches }"
        data = gh_json(fake, "api", "graphql", "-f", f"query={query}", "-f", "owner=o",
                       "-f", "name=r", "-F", "number=7")
        nodes = data["data"]["repository"]["issue"]["linkedBranches"]["nodes"]
        self.assertEqual([node["ref"]["name"] for node in nodes], ["7-phase-1-x", "7-phase-1-y"])

    def test_linked_branches_default_to_none(self):
        fake = FakeGitHub()
        fake.add_issue(7, "phase")
        query = "query($owner: String!, $name: String!, $number: Int!) { linkedBranches }"
        data = gh_json(fake, "api", "graphql", "-f", f"query={query}", "-f", "owner=o",
                       "-f", "name=r", "-F", "number=7")
        self.assertEqual(data["data"]["repository"]["issue"]["linkedBranches"]["nodes"], [])

    def test_contents_api_returns_base64_content(self):
        fake = FakeGitHub()
        fake.files[("topic", "specs/x/tasks.md")] = "- [ ] T001 `a.py`\n"
        data = gh_json(fake, "api", f"{API}/contents/specs/x/tasks.md?ref=topic")
        self.assertEqual(data["encoding"], "base64")
        self.assertEqual(base64.b64decode(data["content"]).decode(), "- [ ] T001 `a.py`\n")

    def test_contents_api_answers_404_for_a_missing_file(self):
        fake = FakeGitHub()
        result = fake("api", f"{API}/contents/specs/x/tasks.md?ref=topic", check=False)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("404", result.stderr)

    def test_unauthenticated_switch_fails_every_read(self):
        fake = FakeGitHub()
        fake.add_issue(1, "body")
        fake.unauthenticated = True
        for args in (
            ("api", "--paginate", f"{API}/issues?state=open&per_page=100"),
            ("api", f"{API}/contents/a.md?ref=topic"),
            ("api", "graphql", "-f", "query=query { linkedBranches }", "-F", "number=1"),
        ):
            result = fake(*args, check=False)
            self.assertNotEqual(result.returncode, 0, args)
            self.assertIn("gh auth login", result.stderr)


class CitationTest(unittest.TestCase):
    def setUp(self):
        root, self.directory = make_repo({
            "scripts/tool.py": "",
            "docs/README.md": "",
            "scripts/README.md": "",
            "config/settings.json": "",
            "LICENSE": "",
            "Makefile": "",
        })
        self.addCleanup(self.directory.cleanup)
        self.tracked = blast_radius.tracked_files(root)

    def cite(self, text):
        return blast_radius.extract_citations(text, self.tracked)

    def test_tracked_files_come_from_git(self):
        self.assertIn("scripts/tool.py", self.tracked)
        self.assertNotIn("scripts/other.py", self.tracked)

    def test_path_forms_in_backticks_links_and_plain_text(self):
        self.assertEqual(self.cite("Change `scripts/tool.py`."), [Citation("scripts/tool.py", None, None)])
        self.assertEqual(self.cite("See [the tool](scripts/tool.py:10)"),
                         [Citation("scripts/tool.py", 10, 10)])
        self.assertEqual(self.cite("edit scripts/tool.py:10-20, then"),
                         [Citation("scripts/tool.py", 10, 20)])

    def test_a_single_line_has_equal_start_and_end(self):
        [citation] = self.cite("scripts/tool.py:7")
        self.assertEqual((citation.start, citation.end), (7, 7))

    def test_a_range_wider_than_forty_lines_is_a_whole_file_citation(self):
        self.assertEqual(self.cite("scripts/tool.py:1-40"), [Citation("scripts/tool.py", 1, 40)])
        self.assertEqual(self.cite("scripts/tool.py:1-41"), [Citation("scripts/tool.py", None, None)])

    def test_bare_basename_counts_only_when_one_tracked_file_has_it(self):
        self.assertEqual(self.cite("fix tool.py"), [Citation("scripts/tool.py", None, None)])
        self.assertEqual(self.cite("update README.md"), [])

    def test_a_token_without_a_slash_is_a_basename_even_when_a_root_file_has_the_name(self):
        root, directory = make_repo({"README.md": "", "docs/README.md": "", "scripts/tool.py": ""})
        self.addCleanup(directory.cleanup)
        tracked = blast_radius.tracked_files(root)
        self.assertEqual(blast_radius.extract_citations("update README.md", tracked), [])
        self.assertEqual(blast_radius.extract_citations("update docs/README.md", tracked),
                         [Citation("docs/README.md")])
        self.assertEqual(blast_radius.extract_citations("`README.md`", ["README.md"]),
                         [Citation("README.md")])

    def test_a_leading_dot_slash_is_removed(self):
        self.assertEqual(self.cite("./scripts/tool.py:3"), [Citation("scripts/tool.py", 3, 3)])

    def test_dot_slash_names_a_file_from_the_repository_root(self):
        root, directory = make_repo({"README.md": "", "docs/README.md": "", "docs/guide.md": ""})
        self.addCleanup(directory.cleanup)
        tracked = blast_radius.tracked_files(root)
        self.assertEqual(blast_radius.extract_citations("see ./README.md", tracked),
                         [Citation("README.md")])
        self.assertEqual(blast_radius.extract_citations("see ./guide.md", tracked), [])
        self.assertEqual(blast_radius.extract_citations("see guide.md", tracked),
                         [Citation("docs/guide.md")])  # a bare name is unique, so it counts

    def test_huge_line_numbers_do_not_crash(self):
        self.assertEqual(self.cite("scripts/tool.py:" + "9" * 5000), [Citation("scripts/tool.py")])
        self.assertEqual(self.cite("scripts/tool.py:1-" + "9" * 5000),
                         [Citation("scripts/tool.py")])

    def test_untracked_path_typo_and_url_are_ignored(self):
        self.assertEqual(self.cite("scripts/other.py scripts/tol.py"), [])
        self.assertEqual(self.cite("https://example.com/scripts/tool.py"), [])

    def test_any_extension_or_none_counts(self):
        paths = [citation.path for citation in self.cite("`config/settings.json` and LICENSE, Makefile")]
        self.assertEqual(sorted(paths), ["LICENSE", "Makefile", "config/settings.json"])

    def test_the_same_citation_is_listed_once(self):
        self.assertEqual(len(self.cite("scripts/tool.py:3 and again scripts/tool.py:3")), 1)

    def test_plan_with_a_blast_radius_section_reads_only_its_files_line(self):
        plan = (
            "## Technical Context\n\nUses `scripts/tool.py:1-5`.\n\n"
            "## Blast radius\n\n- Route: code\n"
            "- Files: `config/settings.json`,\n  `LICENSE`\n- Overlaps: none `Makefile`\n\n"
            "## Complexity Tracking\n\n`docs/README.md`\n"
        )
        paths = [c.path for c in blast_radius.plan_citations(plan, self.tracked)]
        self.assertEqual(sorted(paths), ["LICENSE", "config/settings.json"])

    def test_plan_without_a_blast_radius_section_is_read_whole(self):
        plan = "## Technical Context\n\nUses `scripts/tool.py:1-5` and LICENSE.\n"
        paths = [c.path for c in blast_radius.plan_citations(plan, self.tracked)]
        self.assertEqual(sorted(paths), ["LICENSE", "scripts/tool.py"])


def item(item_id, *citations, kind="typed-issue"):
    return blast_radius.WorkItem(item_id, kind, list(citations), "test")


def lines(path, start, end=None):
    return Citation(path, start, start if end is None else end)


WHOLE = "scripts/a.py"


class ClassificationTest(unittest.TestCase):
    def overlap(self, a, b):
        return blast_radius.find_overlaps([item("#1", *a), item("#2", *b)])

    def only(self, a, b):
        [overlap] = self.overlap(a, b)
        return overlap

    def test_thresholds_are_module_constants(self):
        self.assertEqual(blast_radius.SAME_AREA_GAP, 60)
        self.assertEqual(blast_radius.WHOLE_FILE_RANGE, 40)

    def test_intersecting_ranges_are_same_lines(self):
        self.assertEqual(self.only([lines(WHOLE, 10, 20)], [lines(WHOLE, 20, 30)]).cls, "same-lines")
        self.assertEqual(self.only([lines(WHOLE, 5)], [lines(WHOLE, 5)]).cls, "same-lines")

    def test_a_gap_of_at_most_60_lines_is_same_area(self):
        # Lines 11..70 lie between line 10 and line 71: a gap of 60.
        self.assertEqual(self.only([lines(WHOLE, 10)], [lines(WHOLE, 71)]).cls, "same-area")
        self.assertEqual(self.only([lines(WHOLE, 71)], [lines(WHOLE, 10)]).cls, "same-area")
        self.assertEqual(self.only([lines(WHOLE, 10)], [lines(WHOLE, 72)]).cls, "same-file")

    def test_a_whole_file_citation_gives_same_file(self):
        self.assertEqual(self.only([Citation(WHOLE)], [lines(WHOLE, 5)]).cls, "same-file")
        self.assertEqual(self.only([Citation(WHOLE)], [Citation(WHOLE)]).cls, "same-file")

    def test_different_files_do_not_overlap(self):
        self.assertEqual(self.overlap([Citation("a.py")], [Citation("b.py")]), [])

    def test_a_pair_is_reported_once_with_its_tightest_class_and_evidence(self):
        a = [Citation("x.py"), lines("y.py", 10, 20), lines("z.py", 1, 2)]
        b = [Citation("x.py"), lines("y.py", 15, 25), lines("z.py", 90, 95)]
        [overlap] = self.overlap(a, b)
        self.assertEqual(overlap.items, ("#1", "#2"))
        self.assertEqual(overlap.cls, "same-lines")
        self.assertEqual(overlap.path, "y.py")
        self.assertEqual(overlap.evidence, (lines("y.py", 10, 20), lines("y.py", 15, 25)))

    def test_lines_name_items_in_id_order_with_their_own_ranges(self):
        [overlap] = blast_radius.find_overlaps([
            item("specs/011-x", lines("a.py", 420, 431)), item("#90", lines("a.py", 380, 388))])
        self.assertEqual(
            blast_radius.overlap_line(overlap),
            "#90 and specs/011-x change nearby lines in `a.py` (380-388 and 420-431): "
            "do one after the other")
        [overlap] = blast_radius.find_overlaps([
            item("#71", lines("a.py", 385, 390)), item("#63", lines("a.py", 380, 388))])
        self.assertEqual(
            blast_radius.overlap_line(overlap),
            "#63 and #71 change the same lines in `a.py` (380-388 and 385-390): "
            "don't work on both at once")
        [overlap] = blast_radius.find_overlaps([item("#9", Citation("a.py")), item("#10", Citation("a.py"))])
        self.assertEqual(
            blast_radius.overlap_line(overlap),
            "#9 and #10 change the same file `a.py`: fine in parallel, expect merge conflicts")

    def test_the_single_item_form_names_only_the_other_item(self):
        [overlap] = blast_radius.find_overlaps([
            item("#63", lines("a.py", 380, 388)), item("#71", lines("a.py", 420, 431))])
        self.assertEqual(
            blast_radius.overlap_line(overlap, me="#63"),
            "#71 changes nearby lines in `a.py` (420-431): do one after the other")
        self.assertEqual(
            blast_radius.overlap_line(overlap, me="#71"),
            "#63 changes nearby lines in `a.py` (380-388): do one after the other")
        [overlap] = blast_radius.find_overlaps([item("#1", lines("a.py", 5)), item("#2", lines("a.py", 5))])
        self.assertEqual(blast_radius.overlap_line(overlap, me="#1"),
                         "#2 changes the same lines in `a.py` (5): don't work on both at once")
        [overlap] = blast_radius.find_overlaps([item("#1", Citation("a.py")), item("#2", Citation("a.py"))])
        self.assertEqual(blast_radius.overlap_line(overlap, me="#2"),
                         "#1 changes the same file `a.py`: fine in parallel, expect merge conflicts")

    def test_the_closest_pair_of_citations_in_a_file_decides(self):
        a = [lines(WHOLE, 10), lines(WHOLE, 500)]
        b = [lines(WHOLE, 505)]
        overlap = self.only(a, b)
        self.assertEqual(overlap.cls, "same-area")
        self.assertEqual(overlap.evidence, (lines(WHOLE, 500), lines(WHOLE, 505)))

    def test_an_item_is_never_paired_with_itself(self):
        one = item("#1", Citation("a.py"))
        self.assertEqual(blast_radius.find_overlaps([one, one]), [])
        self.assertEqual(blast_radius.find_overlaps([one]), [])

    def test_every_pair_of_three_items_is_considered(self):
        items = [item(f"#{n}", Citation("a.py")) for n in (1, 2, 3)]
        pairs = [overlap.items for overlap in blast_radius.find_overlaps(items)]
        self.assertEqual(pairs, [("#1", "#2"), ("#1", "#3"), ("#2", "#3")])


FEATURE = "specs/900-example"


def phase_body(feature=FEATURE, key="phase-1"):
    return f"Phase\n\n{roadmap_issues.phase_marker(feature, key)}\n"


class ReadItemsTest(unittest.TestCase):
    def setUp(self):
        self.root, directory = make_repo({
            "scripts/a.py": "", "scripts/b.py": "", "scripts/c.py": "", "docs/d.md": "",
            f"{FEATURE}/plan.md": "main plan: `docs/d.md`\n",
        })
        self.addCleanup(directory.cleanup)
        git(self.root, "commit", "-q", "-m", "init")
        git(self.root, "update-ref", "refs/remotes/origin/main", "HEAD")
        self.fake = FakeGitHub()
        patcher = patch.object(blast_radius, "gh", self.fake)
        patcher.start()
        self.addCleanup(patcher.stop)

    def read(self):
        items, counts = blast_radius.read_items(API, self.root)
        return {item.id: item for item in items}, counts

    def test_typed_issues_are_read_whole_and_spec_issues_are_not(self):
        for number, title in enumerate(("CHORE:", "CI:", "DOCS:", "FIX:", "REFACTOR:", "TEST:", "SPEC:"), 1):
            self.fake.add_issue(number, f"touches `scripts/a.py:{number}`", title=f"{title} thing")
        self.fake.add_issue(8, "not typed `scripts/a.py`", title="Question")
        items, counts = self.read()
        self.assertEqual(sorted(items), ["#1", "#2", "#3", "#4", "#5", "#6"])
        self.assertEqual(items["#4"].kind, "typed-issue")
        self.assertEqual(items["#4"].citations, [Citation("scripts/a.py", 4, 4)])
        self.assertEqual((counts.typed_issues, counts.features), (6, 0))

    def test_pull_requests_and_closed_issues_are_dropped(self):
        self.fake.add_pull_request(1, "FIX: from a pull request", body="`scripts/a.py`")
        self.fake.add_issue(2, "`scripts/a.py`", title="FIX: closed", state="closed")
        items, counts = self.read()
        self.assertEqual(items, {})
        self.assertEqual(counts.compared, 0)

    def test_a_listing_longer_than_one_page_is_read_in_full(self):
        self.fake.page_size = 2
        for number in range(1, 6):
            self.fake.add_issue(number, "`scripts/a.py`", title="FIX: thing")
        items, _ = self.read()
        self.assertEqual(len(items), 5)

    def test_a_feature_comes_from_its_open_phase_issues_and_is_one_item(self):
        self.fake.add_issue(10, phase_body(key="phase-1"), title="Phase 1: x")
        self.fake.add_issue(11, phase_body(key="phase-2"), title="Phase 2: y")
        self.fake.add_issue(12, phase_body(key="phase-3"), title="Phase 3: z", state="closed")
        self.fake.add_issue(13, phase_body(feature="specs/901-other"), title="Phase 1: o")
        items, counts = self.read()
        self.assertEqual(sorted(items), [FEATURE, "specs/901-other"])
        self.assertEqual(items[FEATURE].kind, "feature")
        self.assertEqual((counts.typed_issues, counts.features), (0, 2))

    def test_files_are_united_from_every_linked_branch_and_origin_main(self):
        self.fake.add_issue(10, phase_body(key="phase-1"), title="Phase 1: x")
        self.fake.add_issue(11, phase_body(key="phase-2"), title="Phase 2: y")
        self.fake.linked_branches[10] = ["10-phase-1"]
        self.fake.linked_branches[11] = ["11-phase-2", "11-phase-2-retry"]
        self.fake.files[("10-phase-1", f"{FEATURE}/tasks.md")] = "- [ ] T001 `scripts/a.py:5-9`\n"
        self.fake.files[("11-phase-2", f"{FEATURE}/plan.md")] = (
            "## Blast radius\n\n- Files: `scripts/b.py`\n\n## Other\n`scripts/c.py`\n")
        self.fake.files[("11-phase-2-retry", f"{FEATURE}/tasks.md")] = "`scripts/a.py:5-9` again\n"
        items, _ = self.read()
        self.assertEqual(items[FEATURE].citations, [
            Citation("scripts/a.py", 5, 9), Citation("scripts/b.py"), Citation("docs/d.md"),
        ])

    def test_a_branch_name_with_a_slash_is_read(self):
        self.fake.add_issue(10, phase_body(), title="Phase 1: x")
        self.fake.linked_branches[10] = ["feature/10-phase-1"]
        self.fake.files[("feature/10-phase-1", f"{FEATURE}/tasks.md")] = "`scripts/c.py`\n"
        items, _ = self.read()
        self.assertIn(Citation("scripts/c.py"), items[FEATURE].citations)

    def test_a_feature_with_no_files_anywhere_has_no_citations(self):
        self.fake.add_issue(10, phase_body(feature="specs/901-other"), title="Phase 1: o")
        self.fake.add_issue(11, "no files here", title="FIX: thing")
        self.fake.add_issue(12, "`scripts/a.py`", title="FIX: other")
        items, counts = self.read()
        self.assertEqual(items["specs/901-other"].citations, [])
        self.assertEqual((counts.compared, counts.without_citations), (3, 2))

    def test_untrusted_authors_are_skipped_and_counted(self):
        self.fake.add_issue(1, "`scripts/a.py`", title="FIX: outsider",
                            author="stranger", author_association="NONE")
        self.fake.add_issue(2, phase_body(), title="Phase 1: planted",
                            author="stranger", author_association="NONE")
        self.fake.add_issue(3, "`scripts/a.py`", title="Question",
                            author="stranger", author_association="NONE")
        self.fake.add_issue(4, "`scripts/a.py`", title="FIX: bot",
                            author="helper[bot]", author_association="NONE")
        items, counts = self.read()
        self.assertEqual(list(items), ["#4"])
        self.assertEqual(counts.skipped_untrusted, 2)
        self.assertEqual(counts.compared, 1)

    def test_nothing_compared_when_no_item_cites_a_file(self):
        self.fake.add_issue(1, "no files", title="FIX: thing")
        _, counts = self.read()
        self.assertTrue(counts.nothing_compared)
        self.fake.add_issue(2, "`scripts/a.py`", title="FIX: other")
        _, counts = self.read()
        self.assertFalse(counts.nothing_compared)

    def test_a_failing_read_raises_instead_of_returning_nothing(self):
        self.fake.unauthenticated = True
        with self.assertRaises(blast_radius.ReadError) as raised:
            blast_radius.read_items(API, self.root)
        self.assertIn("issues", str(raised.exception))

    def test_a_failing_branch_read_raises(self):
        self.fake.add_issue(10, phase_body(), title="Phase 1: x")
        self.fake.linked_branches[10] = ["10-phase-1"]
        self.fake.fail_on = lambda args: any("/contents/" in arg for arg in args)
        with self.assertRaises(blast_radius.ReadError):
            blast_radius.read_items(API, self.root)

    def test_a_contents_answer_that_is_not_a_base64_file_is_a_read_error(self):
        self.fake.add_issue(10, phase_body(), title="Phase 1: x")
        self.fake.linked_branches[10] = ["10-phase-1"]
        path = f"{FEATURE}/tasks.md"
        for payload in (
            {"type": "file", "encoding": "none", "content": ""},  # a file that is too large
            [{"type": "file", "name": "tasks.md"}],  # a directory
            {"type": "symlink", "target": "x"},
            {"type": "file", "encoding": "base64"},
            "text",
        ):
            with self.subTest(payload=payload):
                self.fake.contents_payloads[("10-phase-1", path)] = payload
                with self.assertRaises(blast_radius.ReadError):
                    blast_radius.read_items(API, self.root)

    def test_only_a_real_404_means_no_file(self):
        self.fake.add_issue(10, phase_body(), title="Phase 1: x")
        self.fake.linked_branches[10] = ["10-phase-1"]
        real = self.fake.__call__

        def fail(*args, check=True):
            if any("/contents/" in arg for arg in args):
                return SimpleNamespace(returncode=1, stdout="", stderr="gh: error 4040 (HTTP 502)")
            return real(*args, check=check)

        with patch.object(blast_radius, "gh", fail):
            with self.assertRaises(blast_radius.ReadError):
                blast_radius.read_items(API, self.root)

    def test_a_feature_path_that_is_not_a_plain_spec_folder_is_ignored(self):
        self.fake.add_issue(10, phase_body(feature="specs/../etc"), title="Phase 1: x")
        self.fake.add_issue(11, phase_body(feature="other/x"), title="Phase 1: y")
        self.fake.add_issue(12, phase_body(feature="specs/a$b"), title="Phase 1: z")
        items, counts = self.read()
        self.assertEqual(items, {})
        self.assertEqual(counts.skipped_untrusted, 0)
        self.assertEqual((counts.features, counts.compared), (0, 0))

    def test_feature_paths_are_quoted_in_contents_requests(self):
        self.fake.add_issue(10, phase_body(feature="specs/900-a.b_c"), title="Phase 1: x")
        self.fake.linked_branches[10] = ["10-phase-1"]
        self.read()
        calls = [call for call in self.fake.calls if any("/contents/" in a for a in call)]
        self.assertTrue(calls)
        self.assertTrue(all("specs/900-a.b_c/" in " ".join(call) for call in calls))

    def test_a_linked_branch_without_a_ref_is_skipped(self):
        self.fake.add_issue(10, phase_body(), title="Phase 1: x")
        self.fake.linked_branches[10] = [None, "10-phase-1"]
        self.fake.files[("10-phase-1", f"{FEATURE}/tasks.md")] = "`scripts/a.py`\n"
        items, _ = self.read()
        # The second citation comes from the plan on origin/main.
        self.assertEqual(items[FEATURE].citations, [Citation("scripts/a.py"), Citation("docs/d.md")])

    def test_git_ls_files_runs_once_per_read(self):
        self.fake.add_issue(1, "`scripts/a.py`", title="FIX: x")
        real_run = blast_radius.run
        with patch.object(blast_radius, "run", side_effect=real_run) as spy:
            blast_radius.read_items(API, self.root)
        listings = [c for c in spy.call_args_list if c.args[:2] == ("git", "ls-files")]
        self.assertEqual(len(listings), 1)


CONTEXT = """\
[project]
name = "Example"
description = "An example project"

[github_project]
owner = "example-org"
number = 123

[review]
required_approvals = 1
"""
AGENTS = "[profiles.default.claude]\nmodel = \"m\"\n"
COUNTS = ("Compared {} issues and {} features in progress "
          "({} name no files; skipped {} from outside contributors).")


class CollisionsTest(unittest.TestCase):
    def setUp(self):
        self.root, directory = make_repo({
            "scripts/a.py": "", "scripts/b.py": "", "docs/d.md": "",
            "project-context.toml": CONTEXT,
            "agent-definitions/agents.toml": AGENTS,
        })
        self.addCleanup(directory.cleanup)
        self.fake = FakeGitHub()
        patcher = patch.object(blast_radius, "gh", self.fake)
        patcher.start()
        self.addCleanup(patcher.stop)

    def issue(self, number, body, title="FIX: thing"):
        self.fake.add_issue(number, body, title=title)

    def collisions(self, *args):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = blast_radius.main(["collisions", *args], root=self.root)
        return code, out.getvalue(), err.getvalue()

    def test_same_lines(self):
        self.issue(1, "`scripts/a.py:10-20`")
        self.issue(2, "`scripts/a.py:15-25`")
        code, out, _ = self.collisions()
        self.assertEqual(code, 0)
        self.assertEqual(out.splitlines(), [
            "#1 and #2 change the same lines in `scripts/a.py` (10-20 and 15-25): don't work on both at once",
            COUNTS.format(2, 0, 0, 0),
        ])

    def test_same_area(self):
        self.issue(1, "`scripts/a.py:10-20`")
        self.issue(2, "`scripts/a.py:50`")
        _, out, _ = self.collisions()
        self.assertIn("#1 and #2 change nearby lines in `scripts/a.py` (10-20 and 50): do one after the other", out)

    def test_same_file(self):
        self.issue(1, "`scripts/a.py`")
        self.issue(2, "`scripts/a.py:5`")
        _, out, _ = self.collisions()
        self.assertIn("#1 and #2 change the same file `scripts/a.py`: fine in parallel, "
                      "expect merge conflicts", out)

    def test_lines_are_sorted_by_class_then_by_item_id(self):
        self.issue(9, "`docs/d.md`")
        self.issue(10, "`docs/d.md` `scripts/b.py:1`")
        self.issue(2, "`scripts/a.py:1`")
        self.issue(3, "`scripts/a.py:300`")
        self.issue(4, "`scripts/b.py:1`")
        self.issue(5, "`scripts/a.py:1`")
        _, out, _ = self.collisions()
        starts = [line.split(" change ")[0] for line in out.splitlines()[:-1]]
        self.assertEqual(starts, ["#2 and #5", "#4 and #10", "#2 and #3", "#3 and #5", "#9 and #10"])

    def test_item_limits_to_pairs_with_that_item(self):
        self.issue(1, "`scripts/a.py`")
        self.issue(2, "`scripts/a.py`")
        self.issue(3, "`scripts/a.py`")
        _, out, _ = self.collisions("--item", "#2")
        self.assertEqual(len(out.splitlines()), 3)
        self.assertNotIn("#1 and #3", out)

    def test_no_overlap_when_items_were_compared(self):
        self.issue(1, "`scripts/a.py`")
        self.issue(2, "`scripts/b.py`")
        code, out, _ = self.collisions()
        self.assertEqual(code, 0)
        self.assertEqual(out.splitlines(), ["No overlap.", COUNTS.format(2, 0, 0, 0)])

    def test_nothing_compared_is_not_no_overlap(self):
        self.issue(1, "no files")
        code, out, _ = self.collisions()
        self.assertEqual(code, 0)
        self.assertEqual(out.splitlines(), [
            "Nothing compared: no open issue or feature in progress names a file in this repository.",
            COUNTS.format(1, 0, 1, 0),
        ])
        self.assertNotIn("No overlap", out)

    def test_counts_name_features_and_skipped_issues(self):
        self.issue(1, "`scripts/a.py`")
        self.fake.add_issue(2, phase_body(), title="Phase 1: x")
        self.fake.add_issue(3, "`scripts/a.py`", title="FIX: x", author="s", author_association="NONE")
        _, out, _ = self.collisions()
        self.assertIn(COUNTS.format(1, 1, 1, 1), out)

    def test_draft_is_compared_with_open_items(self):
        self.issue(1, "`scripts/a.py:10-20`")
        self.issue(2, "`scripts/b.py`")
        draft = self.root / "draft.md"
        draft.write_text("will change `scripts/a.py:12`", encoding="utf-8")
        code, out, _ = self.collisions("--draft", str(draft), "--as", "77")
        self.assertEqual(code, 0)
        self.assertIn("#1 and #77 change the same lines in `scripts/a.py` (10-20 and 12)", out)
        self.assertEqual(len(out.splitlines()), 2)
        self.assertNotIn("#2", out)

    def test_draft_replaces_the_open_item_with_the_same_id(self):
        self.issue(123, "`scripts/a.py`")
        self.issue(1, "`scripts/a.py`")
        self.issue(2, "`scripts/b.py`")
        draft = self.root / "draft.md"
        draft.write_text("now `scripts/b.py`", encoding="utf-8")
        for name in ("123", "#123"):
            _, out, _ = self.collisions("--draft", str(draft), "--as", name)
            self.assertIn("#2 and #123 change the same file `scripts/b.py`", out)
            self.assertNotIn("#1 and", out)
            self.assertNotIn("and #1 ", out)

    def test_draft_can_name_a_feature(self):
        self.fake.add_issue(10, phase_body(), title="Phase 1: x")
        draft = self.root / "draft.md"
        draft.write_text("`scripts/a.py`", encoding="utf-8")
        self.issue(1, "`scripts/a.py`")
        _, out, _ = self.collisions("--draft", str(draft), "--as", FEATURE)
        self.assertIn(f"#1 and {FEATURE} change the same file", out)

    def test_a_draft_that_is_not_utf8_or_not_a_file_exits_1(self):
        bad = self.root / "bad.md"
        bad.write_bytes(b"\xff\xfe\x00bad")
        code, out, err = self.collisions("--draft", str(bad), "--as", "1")
        self.assertEqual(code, 1)
        self.assertEqual(err.splitlines(), [f"Error: cannot read draft file {bad}: not UTF-8 text"])
        self.assertEqual(out, "")
        folder = self.root / "folder.md"
        folder.mkdir()
        code, _, err = self.collisions("--draft", str(folder), "--as", "1")
        self.assertEqual(code, 1)
        self.assertEqual(len(err.splitlines()), 1)

    def test_a_draft_that_cannot_be_opened_gives_the_reason(self):
        draft = self.root / "draft.md"
        draft.write_text("x", encoding="utf-8")
        with patch.object(Path, "read_text", side_effect=PermissionError(13, "Permission denied")):
            code, _, err = self.collisions("--draft", str(draft), "--as", "1")
        self.assertEqual(code, 1)
        self.assertEqual(err.splitlines(), [f"Error: cannot read draft file {draft}: Permission denied"])

    def test_missing_draft_file_exits_1(self):
        code, out, err = self.collisions("--draft", str(self.root / "nope.md"), "--as", "1")
        self.assertEqual(code, 1)
        self.assertIn("nope.md", err)
        self.assertEqual(out, "")

    def test_draft_needs_as_and_as_needs_draft(self):
        self.assertEqual(self.collisions("--draft", "x.md")[0], 1)
        self.assertEqual(self.collisions("--as", "1")[0], 1)
        self.assertEqual(self.collisions("--item", "abc")[0], 1)

    def test_bad_blast_radius_section_exits_1(self):
        (self.root / "project-context.toml").write_text(
            CONTEXT + "\n[blast_radius.routes]\nDocs = \"default\"\n", encoding="utf-8")
        code, out, err = self.collisions()
        self.assertEqual(code, 1)
        self.assertIn("blast_radius.routes", err)
        self.assertEqual(out, "")

    def test_route_with_an_unknown_profile_exits_1(self):
        (self.root / "project-context.toml").write_text(
            CONTEXT + "\n[blast_radius.routes]\ncode = \"missing\"\n", encoding="utf-8")
        code, _, err = self.collisions()
        self.assertEqual(code, 1)
        self.assertIn('profile "missing" is not defined in agent-definitions/agents.toml', err)

    def test_a_valid_route_table_is_accepted(self):
        (self.root / "project-context.toml").write_text(
            CONTEXT + "\n[blast_radius.routes]\ncode = \"default\"\n", encoding="utf-8")
        self.issue(1, "`scripts/a.py`")
        self.assertEqual(self.collisions()[0], 0)

    def test_unreadable_items_exit_2_and_never_say_no_overlap(self):
        self.issue(1, "`scripts/a.py`")
        for switch in ("unauthenticated", "fail_on"):
            if switch == "unauthenticated":
                self.fake.unauthenticated = True
            else:
                self.fake.unauthenticated = False
                self.fake.fail_on = lambda args: "issues?state=open" in " ".join(args)
            code, out, err = self.collisions()
            self.assertEqual(code, 2)
            self.assertIn("could not read", err)
            self.assertNotIn("No overlap", out + err)
            self.assertEqual(out, "")

    def write_draft(self, text):
        draft = self.root / "draft.md"
        draft.write_text(text, encoding="utf-8")
        return str(draft)

    def test_a_draft_that_names_no_file_is_not_no_overlap(self):
        self.issue(1, "`scripts/a.py`")
        self.issue(2, "`scripts/a.py`")
        code, out, _ = self.collisions("--draft", self.write_draft("edit scripts/typo.py"), "--as", "77")
        self.assertEqual(code, 0)
        self.assertEqual(out.splitlines(), [
            "Nothing compared: #77 names no file in this repository.", COUNTS.format(2, 0, 0, 0)])

    def test_an_item_that_names_no_file_is_not_no_overlap(self):
        self.issue(1, "no files here")
        self.issue(2, "`scripts/a.py`")
        code, out, _ = self.collisions("--item", "1")
        self.assertEqual(code, 0)
        self.assertEqual(out.splitlines()[0], "Nothing compared: #1 names no file in this repository.")
        self.assertNotIn("No overlap", out)

    def test_an_item_that_is_not_open_is_said_so(self):
        self.issue(1, "`scripts/a.py`")
        self.issue(2, "`scripts/a.py`")
        for name, shown in (("#99", "#99"), ("99", "#99"), ("specs/999-none", "specs/999-none")):
            code, out, _ = self.collisions("--item", name)
            self.assertEqual(code, 0)
            self.assertEqual(out.splitlines()[0], f"{shown} is not an open issue or feature in progress.")
            self.assertNotIn("No overlap", out)

    def test_an_open_feature_can_be_the_item(self):
        self.fake.add_issue(10, phase_body(), title="Phase 1: x")
        self.issue(1, "`scripts/a.py`")
        _, out, _ = self.collisions("--item", FEATURE)
        self.assertEqual(out.splitlines()[0], f"Nothing compared: {FEATURE} names no file in this repository.")

    def test_a_draft_and_the_item_it_replaces_are_left_out_of_the_counts(self):
        self.issue(123, "no files")
        self.issue(1, "`scripts/a.py`")
        self.issue(2, "`scripts/a.py`")
        _, out, _ = self.collisions("--draft", self.write_draft("`scripts/a.py`"), "--as", "123")
        self.assertEqual(out.splitlines()[-1], COUNTS.format(2, 0, 0, 0))
        _, out, _ = self.collisions("--draft", self.write_draft("`scripts/a.py`"), "--as", "55")
        self.assertEqual(out.splitlines()[-1], COUNTS.format(3, 0, 1, 0))

    def test_git_ls_files_runs_once_with_a_draft(self):
        self.issue(1, "`scripts/a.py`")
        with patch.object(blast_radius, "run", side_effect=blast_radius.run) as spy:
            self.collisions("--draft", self.write_draft("`scripts/a.py`"), "--as", "55")
        self.assertEqual(sum(c.args[:2] == ("git", "ls-files") for c in spy.call_args_list), 1)

    def test_no_command_and_half_a_draft_give_plain_usage_messages(self):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = blast_radius.main([], root=self.root)
        self.assertEqual(code, 1)
        self.assertTrue(err.getvalue().startswith("Error: name a command, for example: collisions"))
        self.assertIn("usage:", err.getvalue())
        _, _, err = self.collisions("--draft", "x.md")
        self.assertIn("Error: --draft and --as must be used together", err)

    def test_an_unexpected_problem_exits_2_with_one_line(self):
        with patch.object(blast_radius, "read_items", side_effect=RuntimeError("boom")):
            code, out, err = self.collisions()
        self.assertEqual(code, 2)
        self.assertEqual(err.splitlines(), ["Error: something went wrong: boom"])
        self.assertEqual(out, "")

    def test_a_missing_project_context_file_is_fine(self):
        (self.root / "project-context.toml").unlink()
        self.issue(1, "`scripts/a.py`")
        self.assertEqual(self.collisions()[0], 0)

    def route_context(self):
        (self.root / "project-context.toml").write_text(
            CONTEXT + "\n[blast_radius.routes]\ncode = \"default\"\n", encoding="utf-8")

    def test_a_missing_agents_toml_is_named(self):
        self.route_context()
        (self.root / "agent-definitions" / "agents.toml").unlink()
        code, out, err = self.collisions()
        self.assertEqual(code, 1)
        self.assertEqual(err.strip(), "Error: agent-definitions/agents.toml not found: "
                                      "it is needed to check the [blast_radius] routes.")
        self.assertEqual(out, "")

    def test_a_broken_agents_toml_is_named_and_not_blamed_on_the_context(self):
        self.route_context()
        (self.root / "agent-definitions" / "agents.toml").write_text("not = [valid", encoding="utf-8")
        code, _, err = self.collisions()
        self.assertEqual(code, 1)
        self.assertIn("agent-definitions/agents.toml is not valid", err)
        self.assertNotIn("project-context.toml", err)

    def test_an_unreadable_context_gives_one_line(self):
        (self.root / "project-context.toml").unlink()
        (self.root / "project-context.toml").mkdir()  # a folder, not a file
        code, _, err = self.collisions()
        self.assertEqual(code, 1)
        self.assertEqual(len(err.splitlines()), 1)

    def test_a_broken_context_names_the_context(self):
        (self.root / "project-context.toml").write_text("not = [valid", encoding="utf-8")
        code, _, err = self.collisions()
        self.assertEqual(code, 1)
        self.assertIn("project-context.toml", err)

    def test_fifty_open_items_are_fast(self):
        for number in range(1, 51):
            self.issue(number, f"`scripts/a.py:{number * 100}` `docs/d.md`")
        started = time.monotonic()
        code, out, _ = self.collisions()
        self.assertEqual(code, 0)
        self.assertLess(time.monotonic() - started, 30)
        self.assertEqual(len(out.splitlines()), 50 * 49 // 2 + 1)


LEAK = blast_radius.Failure("leak-to-template", "a published file names this repository",
                            ["scripts/export_toolkit.py", "templates/**"])
LOSS = blast_radius.Failure("data-loss", "a migration deletes records", ["migrations/**"])
ROUTES = {"docs": "default", "code": "implementation"}
NO_COUNTS = blast_radius.Counts(0, 0, 0, 0)


def config(routes=ROUTES, failures=(LEAK, LOSS)):
    return blast_radius.BlastConfig(dict(routes), list(failures))


def build(files, items=(), counts=NO_COUNTS, cfg=None, **options):
    cfg = config() if cfg is None else cfg
    options.setdefault("route", "code")
    return blast_radius.build_report("#5", [Citation(f) for f in files], list(items), counts, cfg,
                                     **options)


class BuildReportTest(unittest.TestCase):
    def test_a_cited_file_that_matches_a_failures_paths_puts_it_in_reach(self):
        report = build(["templates/deep/x.md", "docs/d.md"])
        self.assertEqual([f.name for f in report.in_reach], ["leak-to-template"])

    def test_a_path_match_is_exact_with_the_export_glob_rules(self):
        self.assertEqual(build(["migrations/x.sql"]).in_reach, [LOSS])
        self.assertEqual(build(["migrationsx/x.sql"]).in_reach, [])

    def test_a_failure_is_listed_once_even_if_several_files_match(self):
        report = build(["templates/a.md", "templates/b.md", "scripts/export_toolkit.py"])
        self.assertEqual(report.in_reach, [LEAK])

    def test_in_reach_adds_a_failure_by_name(self):
        report = build(["docs/d.md"], in_reach=["data-loss"])
        self.assertEqual(report.in_reach, [LOSS])

    def test_in_reach_cannot_remove_a_path_match_and_does_not_duplicate_it(self):
        report = build(["migrations/x.sql"], in_reach=["data-loss", "leak-to-template"])
        self.assertEqual(report.in_reach, [LEAK, LOSS])  # configuration order

    def test_an_unknown_in_reach_name_is_a_usage_error_naming_it(self):
        with self.assertRaisesRegex(blast_radius.UsageError, "no-such-failure"):
            build(["docs/d.md"], in_reach=["no-such-failure"])

    def test_in_reach_with_no_list_set_is_a_usage_error_naming_it(self):
        with self.assertRaisesRegex(blast_radius.UsageError, "data-loss"):
            build(["docs/d.md"], cfg=config(failures=()), in_reach=["data-loss"])

    def test_a_failure_in_reach_sets_critical_review(self):
        report = build(["templates/a.md"])
        self.assertEqual((report.route, report.profile), ("code", "critical-review"))
        self.assertTrue(report.escalated)

    def test_contract_change_sets_critical_review(self):
        report = build(["docs/d.md"], contract_change=True)
        self.assertEqual(report.profile, "critical-review")
        self.assertTrue(report.contract_change)
        self.assertEqual(report.in_reach, [])

    def test_without_either_the_profile_is_the_routes(self):
        report = build(["docs/d.md"], route="docs")
        self.assertEqual((report.route, report.profile), ("docs", "default"))
        self.assertFalse(report.escalated)

    def test_an_unknown_route_is_a_usage_error_naming_it(self):
        with self.assertRaisesRegex(blast_radius.UsageError, "ops"):
            build(["docs/d.md"], route="ops")

    def test_a_route_is_required_when_a_table_is_set(self):
        with self.assertRaisesRegex(blast_radius.UsageError, "--route"):
            build(["docs/d.md"], route=None)

    def test_without_a_route_table_no_route_is_needed(self):
        report = build(["docs/d.md"], route=None, cfg=config(routes={}))
        self.assertEqual((report.route, report.profile), ("none", "default"))

    def test_without_a_route_table_a_given_route_is_still_unknown(self):
        with self.assertRaisesRegex(blast_radius.UsageError, "code"):
            build(["docs/d.md"], route="code", cfg=config(routes={}))

    def test_no_failure_list_is_not_none_in_reach(self):
        report = build(["templates/a.md"], cfg=config(failures=()))
        self.assertIsNone(report.in_reach)
        self.assertFalse(report.escalated)

    def test_none_in_reach_is_an_empty_list(self):
        self.assertEqual(build(["docs/d.md"]).in_reach, [])

    def test_overlaps_are_those_that_involve_the_item_and_the_draft_replaces_the_open_one(self):
        other = blast_radius.WorkItem("#7", "typed-issue", [Citation("scripts/a.py", 10, 20)], "")
        stale = blast_radius.WorkItem("#5", "typed-issue", [Citation("docs/d.md")], "")
        third = blast_radius.WorkItem("#8", "typed-issue", [Citation("scripts/a.py", 12, 14)], "")
        counts = blast_radius.Counts(3, 0, 0, 0)
        draft_files = [Citation("scripts/a.py", 15, 25)]
        report = blast_radius.build_report("#5", draft_files, [other, stale, third], counts,
                                           config(), route="code")
        self.assertEqual([o.items for o in report.overlaps],
                         [("#5", "#7"), ("#5", "#8")])
        self.assertEqual(report.counts, blast_radius.Counts(2, 0, 0, 0))
        self.assertEqual(report.files, draft_files)

    def test_the_item_with_the_same_id_is_not_compared_with_itself(self):
        stale = blast_radius.WorkItem("#5", "typed-issue", [Citation("scripts/a.py")], "")
        report = build(["scripts/a.py"], items=[stale], counts=blast_radius.Counts(1, 0, 0, 0))
        self.assertEqual(report.overlaps, [])


class LoadConfigTest(unittest.TestCase):
    def test_routes_and_failures_are_read_from_the_context(self):
        context = ('[blast_radius.routes]\ndocs = "default"\n\n'
                   '[[blast_radius.irreversible_failures]]\nname = "data-loss"\n'
                   'outcome = "records are lost"\npaths = ["migrations/**"]\n')
        cfg = blast_radius.blast_config(__import__("tomllib").loads(context))
        self.assertEqual(cfg.routes, {"docs": "default"})
        self.assertEqual(cfg.failures, [blast_radius.Failure("data-loss", "records are lost",
                                                             ["migrations/**"])])

    def test_a_context_without_the_section_has_nothing_set(self):
        cfg = blast_radius.blast_config({})
        self.assertEqual((cfg.routes, cfg.failures), ({}, []))


def block(files=("scripts/a.py",), items=(), counts=NO_COUNTS, cfg=None, **options):
    return blast_radius.render_block(build(files, items, counts, cfg, **options)).split("\n")


class RenderBlockTest(unittest.TestCase):
    def test_a_block_with_nothing_in_reach(self):
        other = blast_radius.WorkItem("#7", "typed-issue", [Citation("scripts/a.py", 420, 431)], "")
        draft_cite = [Citation("scripts/a.py", 380, 388), Citation("scripts/test_a.py")]
        issues = [blast_radius.WorkItem(f"#{n}", "typed-issue", [] if n < 13 else [Citation("x")], "")
                  for n in range(10, 18)]
        features = [blast_radius.WorkItem(f"specs/00{n}-x", "feature", [Citation("x")], "")
                    for n in (1, 2)]
        report = blast_radius.build_report("#5", draft_cite, [other, *issues, *features],
                                           NO_COUNTS, config(), route="code")
        self.assertEqual(blast_radius.render_block(report).split("\n"), [
            "## Blast radius",
            "",
            "- Irreversible failures: none in reach.",
            "- Files: `scripts/a.py:380-388`, `scripts/test_a.py`",
            "- Route: code · profile: implementation",
            "- Overlaps: #7 changes nearby lines in `scripts/a.py` (420-431): "
            "do one after the other",
            "- Compared: 9 issues and 2 features in progress "
            "(3 name no files; skipped 0 from outside contributors)",
            "",
            "<!-- blast-radius: route=code profile=implementation compared=11 -->",
        ])

    def test_a_failure_in_reach_is_first_and_the_escalation_line_follows_it(self):
        lines = block(["templates/a.md"])
        self.assertEqual(lines[2], "- Irreversible failure in reach: leak-to-template — "
                                   "a published file names this repository.")
        self.assertEqual(lines[3], "- Escalated: needs a full plan and a `critical-review` review "
                                   "before the branch starts.")
        self.assertEqual(lines[5], "- Route: code · profile: critical-review")
        self.assertTrue(lines[-1].startswith("<!-- blast-radius: route=code profile=critical-review"))

    def test_an_outcome_that_ends_in_a_full_stop_does_not_get_two(self):
        loss = blast_radius.Failure("data-loss", "records are lost.", ["migrations/**"])
        lines = block(["migrations/x.sql"], cfg=config(failures=[loss]))
        self.assertEqual(lines[2], "- Irreversible failure in reach: data-loss — records are lost.")

    def test_several_failures_get_one_bullet_each_before_the_escalation_line(self):
        lines = block(["templates/a.md", "migrations/x.sql"])
        self.assertTrue(lines[2].startswith("- Irreversible failure in reach: leak-to-template"))
        self.assertTrue(lines[3].startswith("- Irreversible failure in reach: data-loss"))
        self.assertTrue(lines[4].startswith("- Escalated:"))

    def test_contract_change_says_so_in_the_escalation_line(self):
        lines = block(["docs/d.md"], contract_change=True)
        self.assertEqual(lines[2], "- Irreversible failures: none in reach.")
        self.assertEqual(lines[3], "- Escalated: shared contract changes; needs a full plan and a "
                                   "`critical-review` review before the branch starts.")

    def test_no_list_set(self):
        lines = block(["docs/d.md"], cfg=config(failures=()))
        self.assertEqual(lines[2], "- Irreversible failures: no list set.")
        self.assertNotIn("none in reach", "\n".join(lines))

    def test_no_route_table_gives_route_none_and_profile_default(self):
        lines = block(["docs/d.md"], route=None, cfg=config(routes={}))
        self.assertIn("- Route: none · profile: default", lines)
        self.assertEqual(lines[-1], "<!-- blast-radius: route=none profile=default compared=0 -->")

    def test_overlaps_are_joined_with_a_semicolon_or_none(self):
        a = blast_radius.WorkItem("#7", "typed-issue", [Citation("scripts/a.py", 1, 5)], "")
        b = blast_radius.WorkItem("#8", "typed-issue", [Citation("scripts/a.py")], "")
        lines = block(items=[a, b], counts=blast_radius.Counts(2, 0, 0, 0))
        overlaps = next(line for line in lines if line.startswith("- Overlaps:"))
        self.assertEqual(overlaps, "- Overlaps: #7 changes the same file `scripts/a.py`: "
                                   "fine in parallel, expect merge conflicts; "
                                   "#8 changes the same file `scripts/a.py`: "
                                   "fine in parallel, expect merge conflicts")
        self.assertIn("- Overlaps: none", block())

    def test_a_single_line_file_is_cited_as_one_number(self):
        report = blast_radius.build_report("#5", [Citation("a.py", 7, 7)], [], NO_COUNTS, config(),
                                           route="code")
        self.assertIn("- Files: `a.py:7`", blast_radius.render_block(report))

    def test_the_provenance_line_is_the_last_line_and_counts_compared(self):
        items = [blast_radius.WorkItem(f"#{n}", "typed-issue", [], "") for n in range(10, 14)]
        items.append(blast_radius.WorkItem("specs/001-x", "feature", [], ""))
        lines = block(items=items, counts=blast_radius.Counts(0, 0, 0, 2))
        self.assertEqual(lines[-1],
                         "<!-- blast-radius: route=code profile=implementation compared=5 -->")


if __name__ == "__main__":
    unittest.main()
