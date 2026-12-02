"""Blast radius report: finds work in flight that touches the same files as a piece of work.

The functions here are the collision core behind the `collisions` command. The `issue-block`,
`plan-section` and `recheck` commands will be added on top of them. Standard library only.
"""

import argparse
import base64
import json
from pathlib import Path
import re
import subprocess
import sys
from typing import NamedTuple
from urllib.parse import quote

import path_globs
import project_context
import roadmap_issues

ROOT = Path(__file__).resolve().parent.parent

# Pair classification: lines between two citations, and the widest range that still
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


# A line suffix has at most 9 digits; a longer number is not read as a line number.
TOKEN = re.compile(r"[\w./-]+(?::(\d{1,9})(?:-(\d{1,9}))?(?!\d|-\d))?")


def tracked_files(root=ROOT):
    result = run("git", "ls-files", cwd=root)
    if result.returncode != 0:
        raise ReadError(f"git ls-files failed: {result.stderr.strip()}")
    return result.stdout.splitlines()


def resolve_path(token, tracked, basenames):
    """The tracked file a token names: a path from the root (with a `/` or a leading `./`), or a
    bare name only one tracked file has."""
    if token.startswith("./"):
        token = token[2:]
        return token if token in tracked else None
    if "/" in token:
        return token if token in tracked else None
    if len(basenames.get(token, ())) == 1:
        return basenames[token][0]
    return None


def extract_citations(text, tracked):
    """Citations of tracked files in `text`, in order of first appearance, each once."""
    known = set(tracked)
    basenames = {}
    for path in tracked:
        basenames.setdefault(path.rsplit("/", 1)[-1], []).append(path)
    found = {}  # a dict keeps the order and makes the duplicate check fast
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
        found[citation] = None
    return list(found)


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
# A feature directory as a Phase marker names it: one plain folder under specs/, never `..`.
FEATURE_PATH = re.compile(r"specs/[A-Za-z0-9][A-Za-z0-9._-]*")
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
    result = gh("api", url, check=False)
    where = f"{path} on {branch}"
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
    result = run("git", "show", f"{MAIN_REF}:{path}", cwd=root)
    return result.stdout if result.returncode == 0 else None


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


def read_items(api, root=ROOT, tracked=None):
    """The open typed issues and features in progress, with the counts of the comparison."""
    tracked = tracked_files(root) if tracked is None else tracked
    typed, features, skipped = [], {}, 0
    for issue in list_open_issues(api):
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
    items = typed + [
        WorkItem(feature, "feature", feature_citations(api, root, feature, numbers, tracked),
                 f"{' and '.join(FEATURE_FILES)} on linked branches and {MAIN_REF}")
        for feature, numbers in features.items()
    ]
    items.sort(key=lambda item: item_sort_key(item.id))
    return items, count_items(items, skipped)


def count_items(items, skipped):
    return Counts(
        sum(1 for item in items if item.kind == "typed-issue"),
        sum(1 for item in items if item.kind == "feature"),
        sum(1 for item in items if not item.citations),
        skipped,
    )


# -- the report lines ---------------------------------------------------------------------------

ADVICE = {
    SAME_LINES: "don't work on both at once",
    SAME_AREA: "do one after the other",
    SAME_FILE: "fine in parallel, expect merge conflicts",
}
LABELS = {SAME_LINES: "the same lines", SAME_AREA: "nearby lines", SAME_FILE: "the same file"}
NOTHING_COMPARED = (
    "Nothing compared: no open issue or feature in progress names a file in this repository."
)


def item_sort_key(item_id):
    """Issues by number, then features by name."""
    return (0, int(item_id[1:]), "") if item_id.startswith("#") else (1, 0, item_id)


def span(citation):
    if citation.start == citation.end:
        return str(citation.start)
    return f"{citation.start}-{citation.end}"


def in_id_order(overlap):
    """The overlap with its two items, and the ranges that go with them, in ID order."""
    if item_sort_key(overlap.items[0]) <= item_sort_key(overlap.items[1]):
        return overlap
    return overlap._replace(items=overlap.items[::-1], evidence=overlap.evidence[::-1])


def overlap_line(overlap, me=None):
    """One overlap as a line. With `me`, only the other item is named, with its own range."""
    overlap = in_id_order(overlap)
    if me:
        index = 1 if overlap.items[0] == me else 0
        who, verb = overlap.items[index], "changes"
        ranges = [overlap.evidence[index]]
    else:
        who, verb = " and ".join(overlap.items), "change"
        ranges = list(overlap.evidence)
    place = f"{LABELS[overlap.cls]} `{overlap.path}`"
    if overlap.cls != SAME_FILE:
        place = f"{LABELS[overlap.cls]} in `{overlap.path}` ({' and '.join(map(span, ranges))})"
    return f"{who} {verb} {place}: {ADVICE[overlap.cls]}"


def sorted_overlaps(overlaps):
    overlaps = [in_id_order(o) for o in overlaps]
    return sorted(overlaps, key=lambda o: (CLASSES.index(o.cls), *map(item_sort_key, o.items)))


def counts_line(counts):
    return (f"Compared {counts.typed_issues} issues and {counts.features} features in progress "
            f"({counts.without_citations} name no files; "
            f"skipped {counts.skipped_untrusted} from outside contributors).")


# -- the report ---------------------------------------------------------------------------------

DEFAULT_PROFILE = "default"
ESCALATED_PROFILE = "critical-review"


class Failure(NamedTuple):
    name: str
    outcome: str
    paths: list


class BlastConfig(NamedTuple):
    routes: dict  # route name -> profile name; empty: no route table set
    failures: list  # of Failure; empty: no list set


class Report(NamedTuple):
    item: str
    files: list  # Citations
    route: str  # "none" when no route table is set
    profile: str  # the route's, or `critical-review` when escalated
    in_reach: list | None  # Failures in reach; None when no list is set
    contract_change: bool
    overlaps: list  # overlaps that involve `item`
    counts: Counts

    @property
    def escalated(self):
        return bool(self.in_reach) or self.contract_change


def blast_config(context):
    """The routes and irreversible failures of a parsed `project-context.toml` (both optional)."""
    section = context.get("blast_radius", {})
    failures = [Failure(f["name"], f["outcome"], list(f["paths"]))
                for f in section.get("irreversible_failures", [])]
    return BlastConfig(dict(section.get("routes", {})), failures)


def load_blast_config(root):
    """The configuration of the repository at `root`; empty when it has no project context."""
    try:
        context = project_context.load_context(Path(root) / "project-context.toml")
    except FileNotFoundError:
        return BlastConfig({}, [])
    return blast_config(context)


def failures_in_reach(config, files, names):
    """Failures a cited file matches, plus those named by `names`, in configuration order."""
    known = {failure.name for failure in config.failures}
    for name in names:
        if name not in known:
            raise UsageError(f"--in-reach {name}: not an irreversible failure in project-context.toml"
                             if known else
                             f"--in-reach {name}: project-context.toml sets no irreversible failures")
    return [failure for failure in config.failures
            if failure.name in names
            or any(path_globs.matches(pattern, citation.path)
                   for pattern in failure.paths for citation in files)]


def choose_route(config, route):
    """The route and its profile; no table means `none` and `default`."""
    if not config.routes:
        if route:
            raise UsageError(f"--route {route}: project-context.toml sets no route table")
        return "none", DEFAULT_PROFILE
    if not route:
        raise UsageError(f"--route is required; choose one of: {', '.join(config.routes)}")
    if route not in config.routes:
        raise UsageError(f"--route {route}: not a configured route; choose one of: "
                         f"{', '.join(config.routes)}")
    return route, config.routes[route]


def build_report(item_id, files, items, counts, config, route=None, in_reach=(),
                 contract_change=False):
    """The report for `item_id` with `files` as a draft of it, compared with the open `items`."""
    route, profile = choose_route(config, route)
    reach = failures_in_reach(config, files, set(in_reach))
    if not config.failures:
        reach = None  # no list set: not the same as none in reach
    draft = WorkItem(item_id, "draft", list(files), "draft")
    items = with_draft(items, draft)
    counts = count_items([item for item in items if item.kind != "draft"], counts.skipped_untrusted)
    report = Report(item_id, list(files), route, profile, reach, contract_change,
                    sorted_overlaps(o for o in find_overlaps(items) if item_id in o.items),
                    counts)
    if report.escalated:
        report = report._replace(profile=ESCALATED_PROFILE)
    return report


ESCALATION = "needs a full plan and a `critical-review` review before the branch starts."


def cited(citation):
    if citation.start is None:
        return f"`{citation.path}`"
    return f"`{citation.path}:{span(citation)}`"


def provenance_line(report):
    return (f"<!-- blast-radius: route={report.route} profile={report.profile} "
            f"compared={report.counts.compared} -->")


def render_block(report):
    """The `## Blast radius` block of a typed issue's body, ending with the provenance line."""
    if report.in_reach is None:
        reach = ["- Irreversible failures: no list set."]
    elif report.in_reach:
        reach = [f"- Irreversible failure in reach: {failure.name} — {failure.outcome.rstrip('.')}."
                 for failure in report.in_reach]
    else:
        reach = ["- Irreversible failures: none in reach."]
    if report.escalated:
        reason = "shared contract changes; " if report.contract_change else ""
        reach.append(f"- Escalated: {reason}{ESCALATION}")
    counts = counts_line(report.counts).removeprefix("Compared ").removesuffix(".")
    overlaps = "; ".join(overlap_line(o, report.item) for o in report.overlaps) or "none"
    files = ", ".join(map(cited, report.files)) or "none"
    return "\n".join([
        "## Blast radius",
        "",
        *reach,
        f"- Files: {files}",
        f"- Route: {report.route} · profile: {report.profile}",
        f"- Overlaps: {overlaps}",
        f"- Compared: {counts}",
        "",
        provenance_line(report),
    ])


# -- the collisions command ---------------------------------------------------------------------


class UsageError(Exception):
    """A usage or configuration problem: exit 1."""


class Parser(argparse.ArgumentParser):
    def error(self, message):
        raise UsageError(message)


def normalize_id(value):
    """`123` and `#123` name issue 123; `specs/<dir>` names a feature."""
    value = value.strip()
    if re.fullmatch(r"#?\d+", value):
        return f"#{value.lstrip('#')}"
    if value.startswith("specs/") and len(value.rstrip("/")) > len("specs/"):
        return value.rstrip("/")
    raise UsageError(f"{value!r} is not an issue number or a feature directory such as specs/001-name")


def check_configuration(root):
    """Stop on a bad `[blast_radius]` section. A repository without the file has nothing to check."""
    try:
        context = project_context.load_context(Path(root) / "project-context.toml")
    except FileNotFoundError:
        return
    except (OSError, ValueError) as error:  # ValueError includes TOML errors
        reason = error.strerror if isinstance(error, OSError) and error.strerror else error
        raise UsageError(f"project-context.toml: {reason}") from None
    try:
        project_context.check_route_profiles(context, root)
    except project_context.AgentsFileError as error:
        raise UsageError(str(error)) from None
    except ValueError as error:
        raise UsageError(f"project-context.toml: {error}") from None


def repository_api():
    name = gh_read("the repository name", "repo", "view", "--json", "nameWithOwner",
                   "--jq", ".nameWithOwner")
    return f"repos/{name.strip()}"


def with_draft(items, draft):
    """The open items with the draft in front; it replaces an open item with the same id."""
    return [draft] + [item for item in items if item.id != draft.id]


def collisions(args, root, api):
    draft_id = normalize_id(args.as_id) if args.as_id else None
    item_id = normalize_id(args.item) if args.item else draft_id
    draft = None
    tracked = tracked_files(root)
    if draft_id:
        path = Path(args.draft)
        if not path.is_file():
            raise UsageError(f"draft file not found: {args.draft}")
        try:
            text = path.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            raise UsageError(f"cannot read draft file {path}: not UTF-8 text") from None
        except OSError as error:
            raise UsageError(f"cannot read draft file {path}: {error.strerror or error}") from None
        draft = WorkItem(draft_id, "draft", plan_citations(text, tracked), "draft file")
    check_configuration(root)
    items, counts = read_items(api or repository_api(), root, tracked)
    if draft:
        items = with_draft(items, draft)
        counts = count_items([i for i in items if i.kind != "draft"], counts.skipped_untrusted)
    print("\n".join(report_lines(items, counts, item_id) + [counts_line(counts)]))


def report_lines(items, counts, item_id):
    """The overlap lines, or one line saying why there is nothing to report."""
    if item_id:
        wanted = next((item for item in items if item.id == item_id), None)
        if wanted is None:
            return [f"{item_id} is not an open issue or feature in progress."]
        if not wanted.citations:
            return [f"Nothing compared: {item_id} names no file in this repository."]
    overlaps = sorted_overlaps(find_overlaps(items))
    if item_id:
        overlaps = [o for o in overlaps if item_id in o.items]
    if overlaps:
        return [overlap_line(o) for o in overlaps]
    return [NOTHING_COMPARED if counts.nothing_compared else "No overlap."]


def build_parser():
    parser = Parser(description="Blast radius report.")
    commands = parser.add_subparsers(dest="command", parser_class=Parser)
    sub = commands.add_parser("collisions", help="show open work that touches the same files")
    sub.add_argument("--draft", metavar="FILE", help="a text that names the files you plan to change")
    sub.add_argument("--as", dest="as_id", metavar="ID",
                     help="what the draft is: an issue number or a feature directory")
    sub.add_argument("--item", metavar="ID", help="show only overlaps that involve this item")
    return parser


def main(argv=None, root=ROOT, api=None):
    parser = build_parser()
    try:
        args = parser.parse_args(argv)
        if args.command is None:
            print("Error: name a command, for example: collisions", file=sys.stderr)
            print(parser.format_usage(), file=sys.stderr, end="")
            return 1
        if bool(args.draft) != bool(args.as_id):
            raise UsageError("--draft and --as must be used together")
        collisions(args, root, api)
    except UsageError as error:
        print(f"Error: {error}", file=sys.stderr)
        return 1
    except ReadError as error:
        print(f"Error: {error}", file=sys.stderr)
        return 2
    except Exception as error:  # never show a traceback to the user
        print(f"Error: something went wrong: {error}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
