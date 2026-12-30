"""The `## Blast radius` section inside an issue body or a `plan.md`: finding it, checking that
GitHub shows it, and replacing it without touching the rest of the text.
"""

import re
import secrets

import gh_git
from markdown_line_scan import comment_is_open, fence_state, fenced_lines, scan_markdown_lines
from work_command_errors import ReadError

BLAST_RADIUS_HEADING = re.compile(r" {0,3}## Blast radius[ \t]*")
PROVENANCE_COMMENT = re.compile(
    r" {0,3}<!-- blast-radius: route=\S+ profile=\S+ compared=\d+ -->[ \t]*"
)


ISSUE_BLOCK_OPENINGS = (
    "- Irreversible failure in reach: ", "- Irreversible failures: ", "- Escalated: ",
    "- Files: ", "- Route: ", "- Overlaps: ", "- Compared: ",
)  # contracts/report-format.md "Line openings", issue-body block
PLAN_SECTION_OPENINGS = ISSUE_BLOCK_OPENINGS + ("Irreversible failure in reach: ",)
PLAN_SECTION_LINES = ("No irreversible failure is in reach.", "No irreversible-failure list is set.")  # the whole lines (not prefixes) the `plan.md` section adds
COMPLEXITY_HEADING = re.compile(r" {0,3}## Complexity Tracking[ \t]*")


def block_bounds(lines):
    """The (first, last) line numbers of the heading and provenance line that bound the block:
    the last provenance line outside code fences and the nearest `## Blast radius` heading outside
    code fences before it. None when there is no such pair. The region may not be well formed."""
    fenced = fenced_lines(lines)
    outside = [i for i, line in enumerate(lines) if not fenced[i]]
    ends = [i for i in outside if PROVENANCE_COMMENT.fullmatch(lines[i].rstrip("\r"))]
    if not ends:
        return None
    end = ends[-1]
    starts = [i for i in outside if i < end and BLAST_RADIUS_HEADING.fullmatch(lines[i].rstrip("\r"))]
    return (starts[-1], end) if starts else None


def well_formed(lines, bounds, openings=ISSUE_BLOCK_OPENINGS, whole=()):
    """Whether every line between the heading and the provenance line is blank, opens like a line
    the script writes or (for `whole`) is exactly a line it writes. A lone carriage return inside a
    line is a line break, so such a line holds text the script did not write."""
    first, last = bounds
    return all("\r" not in line.rstrip("\r")
               and (not line.strip() or line.startswith(openings) or line.rstrip("\r") in whole)
               for line in lines[first + 1:last])


NOT_WELL_FORMED = "not well formed"
HIDDEN_BLOCK = "hidden"


class RenderError(ReadError):
    """GitHub's renderer could not be reached, so whether a body shows a section is not known.
    A caller must refuse or exit 2, never guess."""


# The arguments of `gh`; the text to render goes in on standard input (`text=@-`).
RENDER_COMMAND = ("api", "-X", "POST", "/markdown", "-F", "mode=gfm", "-F", "text=@-")


def render_markdown(text):
    """The HTML that GitHub renders for `text` in GFM mode (`gh api -X POST /markdown`). Needs
    `gh` signed in and a network; the text goes on standard input, never on the command line.
    Raises `RenderError` naming the cause and the fix. Tests replace this with
    `fake_markdown.render_markdown_offline`."""
    try:
        result = gh_git.run_gh(*RENDER_COMMAND, input=text, check=False)
    except gh_git.CommandError as error:
        advice = ("Install gh, run `gh auth login`, then try again."
                  if str(error).startswith("cannot run gh") else "Try again.")
        raise RenderError(f"Could not render the body with GitHub's renderer: {error}. "
                          f"{advice}") from None
    if result.returncode != 0:
        raise RenderError(f"Could not render the body with GitHub's renderer: "
                          f"{result.stderr.strip() or 'no answer from gh'}. If you are not signed in, run "
                          "`gh auth login`; otherwise check the network and try again.")
    return result.stdout


def rendered_visible(lines, first, last):
    """Whether GitHub shows the section that runs from the heading at index `first` to the line at
    index `last`: the heading must come back as an `<h2>`, and the last non-blank line between
    them as visible text (a comment is dropped from the HTML). A copy of the body is rendered in
    which the heading and that line each carry a random marker of letters and digits, so the
    answer is GitHub's, not a local reading. A section with no line between is judged by its
    heading. Needs `render_markdown`; its `RenderError` is not caught."""
    token = secrets.token_hex(8)
    heading_marker, line_marker = f"markone{token}", f"marktwo{token}"
    marked = list(lines)
    marked[first] = f"{lines[first].rstrip()} {heading_marker}"
    content = [i for i in range(first + 1, last) if lines[i].strip()]
    if content:
        # after a list bullet, so the marker does not change how the line is read
        marked[content[-1]] = re.sub(r"^[ \t]*(?:[-*+][ \t]+)?",
                                     lambda opening: f"{opening.group()}{line_marker} ",
                                     lines[content[-1]], count=1)
    # defensive: the API already removes comments from the HTML
    html = re.sub(r"<!--.*?-->", "", render_markdown("\n".join(marked)), flags=re.DOTALL)
    return (re.search(rf"<h2[^>]*>[^<]*{heading_marker}\s*</h2>", html) is not None
            and (not content or line_marker in html))


def comment_hides_heading(lines, bounds):
    """Whether the local reading (`scan_markdown_lines`) has an HTML comment open at the heading of `bounds`."""
    return scan_markdown_lines(lines)[1][bounds[0]]


def rendered_hides_block(lines, bounds):
    """Whether GitHub's renderer does not show the block of `bounds` (`rendered_visible`)."""
    return not rendered_visible(lines, *bounds)


def classify_block(lines, openings=ISSUE_BLOCK_OPENINGS, whole=(), hides_block=comment_hides_heading):
    """`(bounds, reason)`: the heading and provenance line that bound the block (None when there
    is no such pair) and why the region between them is left in place: `None` when the script may
    replace it, `NOT_WELL_FORMED` when it has lines the script did not write, or `HIDDEN` when it
    is well formed but `hides_block(lines, bounds)` says GitHub does not show it (a visible new
    block is added, and the next run replaces that one). By default `hides_block` is the local
    reading, an HTML comment still open at the heading (`plan.md` files, which CI reads without a
    token); an issue body passes `rendered_hides_block`. A block that is both is
    `NOT_WELL_FORMED`. Both `replace_block` and the note of `issue_block` read this, so they
    cannot disagree."""
    bounds = block_bounds(lines)
    if not bounds:
        return None, None
    if not well_formed(lines, bounds, openings, whole):
        return bounds, NOT_WELL_FORMED
    return bounds, HIDDEN_BLOCK if hides_block(lines, bounds) else None


def replace_block(body, block, openings=ISSUE_BLOCK_OPENINGS, whole=(), before=None,
                  hides_block=comment_hides_heading):
    """`body` with its Blast radius block replaced by `block`, or `block` added. `hides_block` is
    read as in `classify_block`.

    A new block goes at the end, or, when `before` (a pattern) is given, before its first match
    that is outside code fences and HTML comments and after any block left in place.

    Only the lines from the heading to the provenance line are replaced, and only when they are
    well formed; everything else is kept byte for byte, and a region that is not well formed is
    left in place with the new block appended. Lines are split on "\\n" only, so the kept text
    is exact; a lone "\\r", which a renderer also treats as a line break, makes a line fenced or
    not well formed (`fence_state`, `well_formed`) and so is never replaced.
    """
    lines = body.split("\n")
    bounds, reason = classify_block(lines, openings, whole, hides_block)
    if bounds and reason is None:
        first, last = bounds
        carriage_return = "\r" if lines[last].endswith("\r") else ""  # the line end is not the block's
        return "\n".join(lines[:first] + [block + carriage_return] + lines[last + 1:])
    if not body:
        return block
    if before:
        fenced, hidden, _, _ = scan_markdown_lines(lines)
        for i in range(bounds[1] + 1 if bounds else 0, len(lines)):
            if not fenced[i] and not hidden[i] and before.fullmatch(lines[i].rstrip("\r")):
                head = "\n".join(lines[:i]) + "\n" if i else ""
                gap = "" if not head or re.search(r"\n\r?\n\Z", head) else "\n"
                return f"{head}{gap}{block}\n\n" + "\n".join(lines[i:])
    marker = fence_state(lines)[1]
    if marker:  # the body ends inside a code fence: close it, so the block is not part of it
        body += ("" if body.endswith("\n") else "\n") + marker + "\n"
    if comment_is_open(body.split("\n")):  # likewise an open HTML comment, which would hide it
        # the closing form of research R8: a blank line, then a `<!-- -->` line
        body += ("" if body.endswith("\n") else "\n") + "\n<!-- -->\n"
    blank_line = re.search(r"\n\r?\n\Z", body)
    separator = "" if blank_line else "\n" if body.endswith("\n") else "\n\n"
    return f"{body}{separator}{block}"


def replace_section(body, section):
    """`replace_block` for a `plan.md`: its line openings, and a new section goes before a
    `## Complexity Tracking` heading."""
    return replace_block(body, section, PLAN_SECTION_OPENINGS, PLAN_SECTION_LINES, COMPLEXITY_HEADING)
