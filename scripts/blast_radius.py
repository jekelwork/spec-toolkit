"""Blast radius report: finds work in flight that touches the same files as a piece of work.

The functions here are the collision core. The `collisions`, `issue-block`, `plan-section` and
`recheck` subcommands are built on top of them. Standard library only.
"""

import base64
import json
from pathlib import Path
import re
import subprocess
from typing import NamedTuple
from urllib.parse import quote

import roadmap_issues

ROOT = Path(__file__).resolve().parent.parent

# Pair classification (research R7): lines between two citations, and the widest range that still
# counts as lines. A wider range is a whole-file citation.
SAME_AREA_GAP = 60
WHOLE_FILE_RANGE = 40


class ReadError(Exception):
    """Something could not be read; the report must not say "No overlap"."""


def run(*command, cwd=ROOT):
    """Run a command and return the result without raising. The one place git is called."""
    return subprocess.run(command, cwd=cwd, capture_output=True, text=True,
                          stdin=subprocess.DEVNULL, check=False)


def gh(*args, check=True):
    """Run `gh`. Tests replace this with the fake in `fake_github.py`."""
    result = run("gh", *args)
    if check and result.returncode != 0:
        raise ReadError(result.stderr.strip())
    return result


# -- citations ----------------------------------------------------------------------------------


class Citation(NamedTuple):
    path: str
    start: int | None = None  # both None: the whole file
    end: int | None = None


TOKEN = re.compile(r"[\w./-]+(?::(\d+)(?:-(\d+))?)?")


def tracked_files(root=ROOT):
    result = run("git", "ls-files", cwd=root)
    if result.returncode != 0:
        raise ReadError(f"git ls-files failed: {result.stderr.strip()}")
    return result.stdout.splitlines()


def resolve_path(token, tracked, basenames):
    """The tracked file a token names: a full path, or a basename only one file has."""
    token = token.removeprefix("./")
    if token in tracked:
        return token
    if "/" not in token and len(basenames.get(token, ())) == 1:
        return basenames[token][0]
    return None


def extract_citations(text, tracked):
    """Citations of tracked files in `text`, in order of first appearance, each once."""
    known = set(tracked)
    basenames = {}
    for path in tracked:
        basenames.setdefault(path.rsplit("/", 1)[-1], []).append(path)
    found = []
    for match in TOKEN.finditer(text):
        first, last = match.group(1), match.group(2)
        token = match.group(0)
        if first is not None:
            token = token[:token.index(":")]
        path = resolve_path(token.rstrip("."), known, basenames)
        if path is None:
            continue
        citation = Citation(path)
        if first is not None:
            start, end = sorted((int(first), int(last or first)))
            if end - start + 1 <= WHOLE_FILE_RANGE:
                citation = Citation(path, start, end)
        if citation not in found:
            found.append(citation)
    return found


def blast_radius_files_line(text):
    """The `Files:` bullet (with its indented continuation lines) of a `## Blast radius` section.

    Returns None when the text has no such section, and "" when the section has no `Files:` line.
    """
    lines = text.splitlines()
    start = next((i for i, line in enumerate(lines) if line.strip() == "## Blast radius"), None)
    if start is None:
        return None
    collected = []
    for line in lines[start + 1:]:
        if line.startswith("## "):
            break
        if collected and line.startswith((" ", "\t")) and line.strip():
            collected.append(line)
        elif re.match(r"\s*[-*]?\s*\**Files:", line):
            collected = [line]
        elif collected:
            break
    return "\n".join(collected)


def plan_citations(text, tracked):
    """Citations of a `plan.md`: only the Blast radius `Files:` line when the section exists."""
    files_line = blast_radius_files_line(text)
    return extract_citations(text if files_line is None else files_line, tracked)


# -- overlaps -----------------------------------------------------------------------------------

SAME_LINES, SAME_AREA, SAME_FILE = "same-lines", "same-area", "same-file"
CLASSES = (SAME_LINES, SAME_AREA, SAME_FILE)  # tightest first


class WorkItem(NamedTuple):
    id: str  # "#12", a feature directory, or the `--as` value of a draft
    kind: str  # "typed-issue", "feature" or "draft"
    citations: list
    source: str  # where it was read, for the report


class Overlap(NamedTuple):
    items: tuple  # the two item ids
    cls: str
    path: str
    evidence: tuple  # the two citations that gave the class


def classify_citations(a, b):
    """The class two citations of the same file give."""
    if a.start is None or b.start is None:
        return SAME_FILE
    gap = max(a.start, b.start) - min(a.end, b.end) - 1  # lines between the two ranges
    if gap < 0:
        return SAME_LINES
    return SAME_AREA if gap <= SAME_AREA_GAP else SAME_FILE


def tightest_overlap(first, second):
    """The tightest overlap between two items, or None."""
    best = None
    for a in first.citations:
        for b in second.citations:
            if a.path != b.path:
                continue
            cls = classify_citations(a, b)
            if best is None or CLASSES.index(cls) < CLASSES.index(best.cls):
                best = Overlap((first.id, second.id), cls, a.path, (a, b))
    return best


def find_overlaps(items):
    """One overlap per pair of items that share a file, in input order."""
    overlaps = []
    for index, first in enumerate(items):
        for second in items[index + 1:]:
            if first.id == second.id:
                continue
            overlap = tightest_overlap(first, second)
            if overlap:
                overlaps.append(overlap)
    return overlaps


# -- reading work items -------------------------------------------------------------------------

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
FEATURE_FILES = ("tasks.md", "plan.md")
MAIN_REF = "origin/main"


class Counts(NamedTuple):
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


def gh_read(what, *args):
    """A `gh` read that raises `ReadError` naming `what` when it fails."""
    result = gh(*args, check=False)
    if result.returncode != 0:
        raise ReadError(f"could not read {what}: {result.stderr.strip()}")
    return result.stdout


def list_open_issues(api):
    """Open issues, pull requests dropped, every page read."""
    output = gh_read("the open issues", "api", "--paginate", f"{api}/issues?state=open&per_page=100",
                     "--jq", f".[] | select(.pull_request == null) | {ISSUE_FIELDS}")
    return [json.loads(line) for line in output.splitlines()]


def linked_branches(api, number):
    owner, name = api.removeprefix("repos/").split("/", 1)
    output = gh_read(f"the branches linked to #{number}", "api", "graphql", "-f",
                     f"query={LINKED_BRANCHES_QUERY}", "-f", f"owner={owner}", "-f", f"name={name}",
                     "-F", f"number={number}")
    nodes = json.loads(output)["data"]["repository"]["issue"]["linkedBranches"]["nodes"]
    return [node["ref"]["name"] for node in nodes]


def read_branch_file(api, branch, path):
    """A file of a branch through the contents API; None when the branch has no such file."""
    result = gh("api", f"{api}/contents/{path}?ref={quote(branch, safe='/')}", check=False)
    if result.returncode != 0:
        if "404" in result.stderr:
            return None
        raise ReadError(f"could not read {path} on {branch}: {result.stderr.strip()}")
    return base64.b64decode(json.loads(result.stdout)["content"]).decode("utf-8", "replace")


def read_main_file(root, path):
    """A file of `origin/main`; None when it is not there."""
    result = run("git", "show", f"{MAIN_REF}:{path}", cwd=root)
    return result.stdout if result.returncode == 0 else None


def feature_citations(api, root, feature, numbers, tracked):
    """Citations of a feature: `tasks.md` and `plan.md` on every linked branch and on main, united."""
    branches = []
    for number in numbers:
        branches += [b for b in linked_branches(api, number) if b not in branches]
    readers = [lambda path, b=b: read_branch_file(api, b, path) for b in branches]
    readers.append(lambda path: read_main_file(root, path))
    citations = []
    for read in readers:
        for name in FEATURE_FILES:
            text = read(f"{feature}/{name}")
            if text is None:
                continue
            found = plan_citations(text, tracked) if name == "plan.md" else extract_citations(text, tracked)
            citations += [c for c in found if c not in citations]
    return citations


def read_items(api, root=ROOT):
    """The open typed issues and features with open Phases, with the counts of the comparison."""
    tracked = tracked_files(root)
    typed, features, skipped = [], {}, 0
    for issue in list_open_issues(api):
        body = issue.get("body") or ""
        marker = PHASE_MARKER.search(body)
        if not (marker or issue["title"].startswith(TYPED_PREFIXES)):
            continue
        if not roadmap_issues.is_trusted_author(issue):
            skipped += 1
        elif marker:
            features.setdefault(marker.group("feature"), []).append(issue["number"])
        else:
            typed.append(WorkItem(f"#{issue['number']}", "typed-issue",
                                  extract_citations(body, tracked), "issue body"))
    items = typed + [
        WorkItem(feature, "feature", feature_citations(api, root, feature, numbers, tracked),
                 f"{' and '.join(FEATURE_FILES)} on linked branches and {MAIN_REF}")
        for feature, numbers in features.items()
    ]
    counts = Counts(len(typed), len(features), sum(1 for i in items if not i.citations), skipped)
    return items, counts
