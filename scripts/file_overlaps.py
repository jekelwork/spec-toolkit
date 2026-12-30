"""File overlaps: which files a text cites, and which two pieces of open work touch the same file.

`extract_citations` reads the files and lines a text names, `find_overlaps` compares the citations
of work items, and `overlap_line` writes one overlap with its advice.
"""

from pathlib import Path
import re
from typing import NamedTuple

from blast_radius_section import BLAST_RADIUS_HEADING, block_bounds
import display_text
import gh_git
from markdown_line_scan import fenced_lines
from work_command_errors import ReadError

ROOT = Path(__file__).resolve().parent.parent

# Pair classification: lines between two citations, and the widest range that still
# counts as lines. A wider range is a whole-file citation.
SAME_AREA_GAP = 60
WHOLE_FILE_RANGE = 40


# -- citations ----------------------------------------------------------------------------------


class FileCitation(NamedTuple):
    """A file path cited in a text, with an optional line range."""
    path: str
    start: int | None = None  # both None: the whole file
    end: int | None = None


# A line suffix has at most 9 digits; a longer number is not read as a line number.
CITATION_TOKEN = re.compile(r"[\w./-]+(?::(\d{1,9})(?:-(\d{1,9}))?(?!\d|-\d))?")


def tracked_files(root=ROOT):
    """The paths Git tracks under `root`; one with an unsafe character is left out."""
    # -z keeps a non-ASCII path as it is, not as an escaped, quoted string. A path that is not
    # UTF-8 gets replacement characters ("replace", not "surrogateescape"): paths are printed in
    # reports, and a lone surrogate would crash the printing.
    result = gh_git.run_git("ls-files", "-z", cwd=root, errors="replace", check=False)
    if result.returncode != 0:
        raise ReadError(f"git ls-files failed: {result.stderr.strip()}")
    # A path with an unsafe character is dropped: no citation may resolve to a path that would be
    # printed, or written into an issue body or plan.md, as it is.
    return [path for path in result.stdout.split("\0")
            if path and not display_text.has_unsafe(path)]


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
    for match in CITATION_TOKEN.finditer(text):
        first, last = match.group(1), match.group(2)
        token = match.group(0)
        if first is not None:
            token = token[:token.index(":")]
        path = resolve_path(token.rstrip("."), known, basenames)
        if path is None:
            continue
        citation = FileCitation(path)
        if first is not None:
            start, end = sorted((int(first), int(last or first)))
            if end - start + 1 <= WHOLE_FILE_RANGE:
                citation = FileCitation(path, start, end)
        found[citation] = None
    return list(found)


def blast_radius_files_line(text):
    """The `Files:` bullet (with its indented continuation lines) of a `## Blast radius` section.

    The section is the last one, bounded as in research R8 (`block_bounds`). Without such a pair
    the last `## Blast radius` heading outside code fences starts it and the next `## ` heading
    ends it. Returns None when the text has no such section, and "" when the section has no
    `Files:` line.
    """
    lines = text.split("\n")
    bounds = block_bounds(lines)
    if bounds:
        start, stop = bounds
    else:
        fenced = fenced_lines(lines)
        starts = [i for i, line in enumerate(lines)
                  if not fenced[i] and BLAST_RADIUS_HEADING.fullmatch(line.rstrip("\r"))]
        if not starts:
            return None
        start, stop = starts[-1], len(lines)
    collected = []
    for line in (line.rstrip("\r") for line in lines[start + 1:stop]):
        if re.match(r" {0,3}## ", line):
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
OVERLAP_CLASSES = (SAME_LINES, SAME_AREA, SAME_FILE)  # tightest first


class WorkItem(NamedTuple):
    """An open issue, feature or draft, with the files it cites."""
    id: str  # "#12", a feature directory, or the `--as` value of a draft
    kind: str  # "typed-issue", "feature" or "draft"
    citations: list
    source: str  # where it was read, for the report
    issues: tuple = ()  # the Phase issue numbers of a feature; empty for other kinds


class FileOverlap(NamedTuple):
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
    by_path = {}
    for b in second.citations:
        by_path.setdefault(b.path, []).append(b)  # only same-path pairs can overlap
    best = None
    for a in first.citations:
        for b in by_path.get(a.path, ()):
            cls = classify_citations(a, b)
            if best is None or OVERLAP_CLASSES.index(cls) < OVERLAP_CLASSES.index(best.cls):
                best = FileOverlap((first.id, second.id), cls, a.path, (a, b))
                if cls == SAME_LINES:
                    return best  # no later pair is tighter, and the first of equals wins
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


# -- the report lines ---------------------------------------------------------------------------

OVERLAP_ADVICE = {
    SAME_LINES: "don't work on both at once",
    SAME_AREA: "do one after the other",
    SAME_FILE: "fine in parallel, expect merge conflicts",
}
OVERLAP_LABELS = {SAME_LINES: "the same lines", SAME_AREA: "nearby lines", SAME_FILE: "the same file"}


PULL_REQUEST_ID = "PR #"


def item_sort_key(item_id):
    """Issues by number, then pull requests by number (`PR #9` before `PR #10`), then features by name."""
    if item_id.startswith("#"):
        return (0, int(item_id[1:]), "")
    if item_id.startswith(PULL_REQUEST_ID):
        return (1, int(item_id[len(PULL_REQUEST_ID):]), "")
    return (2, 0, item_id)


def format_line_span(citation):
    """The lines a citation names, as text: `40` for one line, `10-12` for several."""
    if citation.start == citation.end:
        return str(citation.start)
    return f"{citation.start}-{citation.end}"


def in_id_order(overlap):
    """The overlap with its two items, and the ranges that go with them, in ID order."""
    if item_sort_key(overlap.items[0]) <= item_sort_key(overlap.items[1]):
        return overlap
    return overlap._replace(items=overlap.items[::-1], evidence=overlap.evidence[::-1])


def shown_path_text(path):
    """A path as written in a report. A root file gets `./`, because a bare name counts only when
    exactly one tracked file has it (research R6), so it would not read back to the same file."""
    return path if "/" in path else f"./{path}"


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
    if overlap.cls == SAME_FILE:
        place = f"{OVERLAP_LABELS[overlap.cls]} `{shown_path_text(overlap.path)}`"
    else:
        place = (f"{OVERLAP_LABELS[overlap.cls]} in `{shown_path_text(overlap.path)}` "
                 f"({' and '.join(map(format_line_span, ranges))})")
    return f"{who} {verb} {place}: {OVERLAP_ADVICE[overlap.cls]}"


def sorted_overlaps(overlaps):
    """Sort overlaps for output: tightest class first, then by item id."""
    overlaps = [in_id_order(o) for o in overlaps]
    return sorted(overlaps, key=lambda o: (OVERLAP_CLASSES.index(o.cls), *map(item_sort_key, o.items)))
