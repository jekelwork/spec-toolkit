"""Open work items: the open typed issues and the features in progress, read from GitHub, with the
files each one names. A read that fails raises `ReadError`, so a report never says "No overlap"
by mistake.
"""

import base64
import json
from pathlib import Path
import re
from typing import NamedTuple
from urllib.parse import quote

from file_overlaps import WorkItem, extract_citations, item_sort_key, plan_citations, tracked_files
import gh_git
import roadmap_issues
from work_command_errors import ReadError, as_read_error

ROOT = Path(__file__).resolve().parent.parent

TYPED_PREFIXES = ("CHORE:", "CI:", "DOCS:", "FIX:", "REFACTOR:", "TEST:")
ISSUE_FIELDS = (
    "{number, title, body, author: .user.login, author_association, "
    "labels: [.labels[]?.name]}"
)
LINKED_BRANCHES_QUERY = (
    "query($owner: String!, $name: String!, $number: Int!) { repository(owner: $owner, "
    "name: $name) { issue(number: $number) { linkedBranches(first: 100) { nodes { ref { name } } } } } }"
)
# The feature path of a Phase marker, taken from the one format `roadmap_issues` writes.
PHASE_MARKER = re.compile(
    re.escape(roadmap_issues.phase_marker("FEATURE", "KEY"))
    .replace("FEATURE", r"(?P<feature>[^#\s]+)").replace("KEY", r"phase-\d+")
)
# A feature directory as a Phase marker names it: one plain folder under specs/, never `..`.
FEATURE_PATH = re.compile(r"specs/[A-Za-z0-9][A-Za-z0-9._-]*")
FEATURE_FILES = ("tasks.md", "plan.md")
MAIN_REF = "origin/main"


class ComparedCounts(NamedTuple):
    """How much open work a report was compared with."""
    typed_issues: int
    features: int
    without_citations: int
    skipped_untrusted: int

    @property
    def compared(self):
        return self.typed_issues + self.features

    @property
    def nothing_compared(self):
        return self.compared - self.without_citations == 0


class TooManyPagesError(ReadError):
    """A listing has more pages than the caller allows."""


ISSUES_PER_PAGE = 100


def is_issue_number(value):
    return isinstance(value, int) and not isinstance(value, bool) and value >= 0


def issue_fields(issue):
    """The fields of `ISSUE_FIELDS`, taken from a raw issue of the REST API."""
    return {"number": issue["number"], "title": issue["title"], "body": issue["body"],
            "author": (issue.get("user") or {}).get("login"),
            "author_association": issue.get("author_association"),
            "labels": [label["name"] for label in issue.get("labels") or []]}


def list_open_issues_capped(api, max_pages):
    """Open issues, pull requests dropped, at most `max_pages` pages of them read."""
    issues = []
    for page in range(1, max_pages + 2):
        with as_read_error("the open issues"):
            text = gh_git.run_gh(
                "api", f"{api}/issues?state=open&per_page={ISSUES_PER_PAGE}&page={page}").stdout
        try:
            batch = json.loads(text)
            if not isinstance(batch, list):
                raise ValueError("not a list")
            if page > max_pages:
                if batch:
                    raise TooManyPagesError(
                        f"could not read the open issues: more than {max_pages} pages")
                break
            issues += [issue_fields(issue) for issue in batch if not issue.get("pull_request")]
        except (ValueError, KeyError, TypeError, AttributeError):
            raise ReadError("could not read the open issues: unexpected answer") from None
        if len(batch) < ISSUES_PER_PAGE:
            break
    return issues


def list_open_issues(api, max_pages=None):
    """Open issues, pull requests dropped, every page read (at most `max_pages` when given)."""
    if max_pages is not None:
        return list_open_issues_capped(api, max_pages)
    with as_read_error("the open issues"):
        output = gh_git.run_gh("api", "--paginate", f"{api}/issues?state=open&per_page=100",
                               "--jq", f".[] | select(.pull_request == null) | {ISSUE_FIELDS}").stdout
    return [json.loads(line) for line in output.splitlines()]


def linked_branches(api, number):
    owner, name = api.removeprefix("repos/").split("/", 1)
    with as_read_error(f"the branches linked to #{number}"):
        output = gh_git.run_gh("api", "graphql", "-f", f"query={LINKED_BRANCHES_QUERY}",
                               "-f", f"owner={owner}", "-f", f"name={name}",
                               "-F", f"number={number}").stdout
    nodes = json.loads(output)["data"]["repository"]["issue"]["linkedBranches"]["nodes"]
    return [node["ref"]["name"] for node in nodes if node.get("ref")]  # a deleted branch has no ref


NOT_FOUND = re.compile(r"\(HTTP 404\)|\bNot Found\b")


def decode_file(answer, where):
    """The text of a contents API answer; anything but a small base64 file is a read error."""
    if not (isinstance(answer, dict) and answer.get("type") == "file"
            and answer.get("encoding") == "base64" and isinstance(answer.get("content"), str)):
        raise ReadError(f"could not read {where}: GitHub did not return the file's text")
    try:
        return base64.b64decode(answer["content"]).decode("utf-8", "replace")
    except ValueError:
        raise ReadError(f"could not read {where}: the file's text is not valid") from None


def read_branch_file(api, branch, path):
    """A file of a branch through the contents API; None when the branch has no such file."""
    url = f"{api}/contents/{quote(path)}?ref={quote(branch, safe='/')}"
    where = f"{path} on {branch}"
    with as_read_error(where):
        result = gh_git.run_gh("api", url, check=False)
    if result.returncode != 0:
        if NOT_FOUND.search(result.stderr):
            return None
        raise ReadError(f"could not read {where}: {result.stderr.strip()}")
    try:
        answer = json.loads(result.stdout)
    except ValueError:
        raise ReadError(f"could not read {where}: GitHub's answer was not understood") from None
    return decode_file(answer, where)


def read_main_file(root, path):
    """A file of `origin/main`; None when it is not there."""
    result = gh_git.run_git("show", f"{MAIN_REF}:{path}", cwd=root, check=False)
    return result.stdout if result.returncode == 0 else None


def require_main_ref(root):
    """Stops when `origin/main` is not fetched: its files cannot be read, and a feature whose files
    cannot be read must not look like one that names none."""
    result = gh_git.run_git("rev-parse", "--verify", "--quiet", f"refs/remotes/{MAIN_REF}^{{commit}}",
                            cwd=root, check=False)
    if result.returncode != 0:
        raise ReadError(f"could not read {MAIN_REF}: run git fetch origin")


def feature_citations(api, root, feature, numbers, tracked):
    """Citations of a feature: `tasks.md` and `plan.md` on every linked branch and on main, united."""
    branches = []
    for number in numbers:
        branches += [b for b in linked_branches(api, number) if b not in branches]
    readers = [lambda path, b=b: read_branch_file(api, b, path) for b in branches]
    readers.append(lambda path: read_main_file(root, path))
    citations = {}
    for read in readers:
        for name in FEATURE_FILES:
            text = read(f"{feature}/{name}")
            if text is None:
                continue
            found = plan_citations(text, tracked) if name == "plan.md" else extract_citations(text, tracked)
            citations.update(dict.fromkeys(found))
    return list(citations)


def read_items(api, root=ROOT, tracked=None, max_pages=None, before_features=None):
    """The open typed issues and features in progress, with the counts of the comparison.

    `max_pages` caps the pages of issues read (a `ReadError` past it; default: unlimited).
    `before_features`, when given, is called once before the first feature is read from GitHub
    (it may raise to stop the read, for example when a quota is low).
    """
    tracked = tracked_files(root) if tracked is None else tracked
    typed, features, skipped = [], {}, 0
    for issue in list_open_issues(api, max_pages):
        if not is_issue_number(issue.get("number")):
            raise ReadError("could not read the open issues: unexpected answer")
        body = issue.get("body") or ""
        marker = PHASE_MARKER.search(body)
        if not (marker or issue["title"].startswith(TYPED_PREFIXES)):
            continue
        if marker and not FEATURE_PATH.fullmatch(marker.group("feature")):
            continue  # not a feature folder: not compared and not counted
        if not roadmap_issues.is_trusted_author(issue):
            skipped += 1
        elif marker:
            features.setdefault(marker.group("feature"), []).append(issue["number"])
        else:
            typed.append(WorkItem(f"#{issue['number']}", "typed-issue",
                                  extract_citations(body, tracked), "issue body"))
    if features:
        require_main_ref(root)
        if before_features:
            before_features()
    items = typed + [
        WorkItem(feature, "feature", feature_citations(api, root, feature, numbers, tracked),
                 f"{' and '.join(FEATURE_FILES)} on linked branches and {MAIN_REF}",
                 tuple(numbers))
        for feature, numbers in features.items()
    ]
    items.sort(key=lambda item: item_sort_key(item.id))
    return items, count_items(items, skipped)


def count_items(items, skipped):
    """How many issues and features were compared, for the report's `Compared:` line."""
    return ComparedCounts(
        sum(1 for item in items if item.kind == "typed-issue"),
        sum(1 for item in items if item.kind == "feature"),
        sum(1 for item in items if not item.citations),
        skipped,
    )


NOTHING_COMPARED = (
    "Nothing compared: no open issue or feature in progress names a file in this repository."
)


def counts_text(counts):
    """The compared issues and features as text, with those that name no files."""
    return (f"{counts.typed_issues} issues and {counts.features} features in progress "
            f"({counts.without_citations} name no files; "
            f"skipped {counts.skipped_untrusted} from outside contributors)")


def counts_line(counts):
    """`counts_text` as a sentence of its own."""
    return f"Compared {counts_text(counts)}."


def with_draft(items, draft):
    """The open items with the draft in front; it replaces an open item with the same id."""
    return [draft] + [item for item in items if item.id != draft.id]
