"""Markdown line scan: which lines of a text are inside code fences, HTML comments or HTML blocks,
read the way GitHub renders them (spec 008 research R8).
"""

import re

FENCE_OPEN = re.compile(r" {0,3}(`{3,}|~{3,})(.*)")


def fenced_lines(lines):
    """For each line, whether it is part of a fenced code block (fence lines included).

    A fence opens with three or more backticks or tildes (a backtick fence's info string has no
    backtick) and closes with a line of the same character, at least as long, and nothing else.
    An unclosed fence runs to the end, as in CommonMark. Fences are also found after a lone "\\r",
    which CommonMark treats as a line break; a line is fenced when any part of it is. One exception
    to CommonMark's fences (research R8, see `scan_markdown_lines`): from an HTML-block line up to the next blank
    line, fence-looking lines are not fences, because GitHub reads them as part of the HTML block.
    """
    return fence_state(lines)[0]


def fence_state(lines):
    """`fenced_lines` and the fence marker still open after the last line (None when closed)."""
    flags, _, marker, _ = scan_markdown_lines(lines)
    return flags, marker


BLOCK_TAG_NAMES = (  # the list GitHub uses (cmark-gfm, CommonMark 0.29); only an exact match with
    # GitHub is safe, so a name GitHub does not know, such as `search`, stays out
    "address|article|aside|base|basefont|blockquote|body|caption|center|col|colgroup|dd|details|"
    "dialog|dir|div|dl|dt|fieldset|figcaption|figure|footer|form|frame|frameset|h[1-6]|head|"
    "header|hr|html|iframe|legend|li|link|main|menu|menuitem|nav|noframes|ol|optgroup|option|p|"
    "param|pre|script|section|source|style|summary|table|tbody|td|textarea|tfoot|th|thead|"
    "title|tr|track|ul"
)
BLOCK_TAG_LINE = re.compile(rf" {{0,3}}</?(?:{BLOCK_TAG_NAMES})(?:[ \t>]|/>|$)", re.IGNORECASE)
_TAG_ATTRIBUTE = r"""[ \t]+[A-Za-z_:][A-Za-z0-9_.:-]*(?:[ \t]*=[ \t]*(?:[^\s"'=<>`]+|'[^']*'|"[^"]*"))?"""
_INLINE_TAG = rf"</[A-Za-z][A-Za-z0-9-]*[ \t]*>|<[A-Za-z][A-Za-z0-9-]*(?:{_TAG_ATTRIBUTE})*[ \t]*/?>"
_AUTOLINK = r"<[A-Za-z][A-Za-z0-9+.-]{1,31}:[^\s<>]*>|<[^\s<>@]+@[^\s<>]+>"  # a URI, an email address
INLINE_TAG_OR_AUTOLINK = re.compile(f"{_AUTOLINK}|{_INLINE_TAG}")
TAG_ALONE_LINE = re.compile(rf" {{0,3}}(?:{_INLINE_TAG})[ \t]*")
BACKTICK_RUN = re.compile(r"`+")
LINE_COMMENT = "line"  # a comment opened by a line comment; any other open comment is OTHER_COMMENT
OTHER_COMMENT = "other"


def starts_html_block(text):
    """Whether the line starts an HTML block that runs to the next blank line (research R8, as
    GitHub renders it): it starts with a block tag name, or it is one complete tag and nothing
    else, which always starts a block. Any other line, such as `<span>text`, is a paragraph line.
    Only an exact match with GitHub is safe: a line read as a block that is none for GitHub puts
    the fence pairing out of step."""
    return bool(BLOCK_TAG_LINE.match(text) or TAG_ALONE_LINE.fullmatch(text))


def continues_paragraph(text):
    """Whether a code span may run into this line, or start on it: it is not blank, is indented by
    fewer than four columns (else it is code) and does not start with a character that can start
    another block (so when unsure, a span stops at it)."""
    expanded = text.expandtabs(4)  # a tab goes to the next multiple of 4 columns
    return bool(text.strip(" \t")) and len(expanded) - len(expanded.lstrip(" ")) < 4 \
        and not re.match(r" *[<#>+*_=~|\-0-9]", text) and not FENCE_OPEN.fullmatch(text)


def closes_span(run_length, text):
    """The end index of the first backtick run of `run_length` in `text`, or None."""
    for run in BACKTICK_RUN.finditer(text):
        if len(run.group()) == run_length:
            return run.end()
    return None


def scan_text(text, comment, html_block):
    """Read one line from left to right with the comment state `comment` (None, `LINE_COMMENT` or
    `OTHER_COMMENT`) and return the state at its end (research R8). Fences are not handled here."""
    return read_text(text, comment, html_block)[0]


def read_text(text, comment, html_block, following=(), span_run=0):
    """`(comment, span_run)` after one line (research R8). `span_run` is the length of a backtick
    run whose code span is still open: it started on an earlier line, which `following` showed
    has a closing run of that length in the same paragraph. `following` holds the next lines of
    the text while they continue the paragraph (see `continues_paragraph`).

    A code span starts at a backtick run that is not escaped (`\\``) and not inside a tag or an
    autolink, and ends at the next run of the same length, in this line or a later one of its
    paragraph. A backtick run with no such run opens no span."""
    i, plain_less_than = 0, -1  # `plain_less_than`: the index of a `<` after a backslash
    if span_run:
        end = closes_span(span_run, text)
        if end is None:
            return comment, span_run
        i, span_run = end, 0
    while i < len(text):
        if comment == LINE_COMMENT:
            end = text.find("-->", i)
            if end < 0:
                return comment, 0
            comment, i = None, end + 3
            continue
        if text[i] == "\\" and text[i + 1:i + 2] in ("`", "\\"):  # an escaped backtick or backslash
            i += 2
            continue
        if text[i] == "\\" and text[i + 1:i + 2] == "<":  # GitHub reads this `<` as plain text
            plain_less_than = i + 1
            i += 1
            continue
        if text[i] == "`":
            run = BACKTICK_RUN.match(text, i).group()
            i += len(run)
            end = closes_span(len(run), text[i:])
            if end is not None:  # a code span: its text opens nothing
                i += end
            elif any(closes_span(len(run), line) is not None for line in following):
                return comment, len(run)
            continue
        if text.startswith("<!--", i):
            is_line_comment = i == 0 and not html_block
            if comment == OTHER_COMMENT and not is_line_comment:
                i += 4
                continue
            end = text.find("-->", i + 2)  # so `<!-->` and `<!--->` close on their own line
            if end >= 0:  # closed on its own line: it opens nothing, and a line comment closes
                comment, i = None, end + 3
            else:
                return (LINE_COMMENT if is_line_comment else OTHER_COMMENT), 0
            continue
        tag = text[i] == "<" and i != plain_less_than and INLINE_TAG_OR_AUTOLINK.match(text, i)
        i = tag.end() if tag else i + 1  # a backtick inside a tag or an autolink is not a span
    return comment, 0


def paragraph_lines_after(texts, index):
    """The lines of `texts` after `index`, up to the first that cannot continue a paragraph."""
    for text in texts[index + 1:]:
        if not continues_paragraph(text):
            return
        yield text


def scan_markdown_lines(lines):
    """`(fenced, hidden, marker, comment)` for the lines: whether each line is part of a fenced code
    block, whether an HTML comment was open when each line began, the fence marker still open after
    the last line (None when closed), and whether a comment is still open there. The rule is
    research R8: one comment state, no nesting, each line read left to right. Outside code fences
    and code spans, a `<!--` not followed by `-->` later on its line opens a comment. Code spans
    are paired as `read_text` describes. A line comment (a `<!--` in column 0 when no line since
    the last blank line starts an HTML block, see `starts_html_block`, not counting lines in a
    fence or starting inside an open line comment) closes at the first `-->`, and while it is open
    a `<!--`, fence lines and backticks do not count. From an HTML-block line up to the next blank
    line, fence lines do not count either (GitHub reads them as part of the HTML block), so a
    `<!--` there opens the other kind. Only an exact match with GitHub is safe: a line read as an
    HTML block, or a fence, that GitHub does not see puts the fence pairing out of step, and a
    real `<!--` is then read as fenced code. Any other open comment stays open through later `-->`
    lines, fences and code spans still count, and only a line comment that closes closes it."""
    flags, hidden, marker, comment = [], [], None, None
    html_block, span_run = False, 0
    # A lone carriage return is a line break too (CommonMark), so each part is a line.
    parts = [line.rstrip("\r").split("\r") for line in lines]
    texts = [text for line_parts in parts for text in line_parts]
    index = -1
    for line_parts in parts:
        fenced = False
        hidden.append(comment is not None)
        for text in line_parts:
            index += 1
            in_line_comment, in_fence = comment == LINE_COMMENT, False
            if comment != LINE_COMMENT and marker is not None:
                fenced = in_fence = True
                if re.fullmatch(rf" {{0,3}}{re.escape(marker[0])}{{{len(marker)},}}[ \t]*", text):
                    marker = None
            else:
                # fence lines do not count in an HTML block, nor in a line comment
                skip = comment == LINE_COMMENT or html_block
                opened = None if skip else FENCE_OPEN.fullmatch(text)
                if opened and not (opened.group(1)[0] == "`" and "`" in opened.group(2)):
                    marker = opened.group(1)
                    fenced = in_fence = True
                else:
                    # a code span runs into later lines only from a paragraph line
                    paragraph_line = not html_block and continues_paragraph(text)
                    following = paragraph_lines_after(texts, index) if paragraph_line else ()
                    comment, span_run = read_text(text, comment, html_block, following, span_run)
            if not text.strip(" \t"):  # only spaces and tabs make a line blank (CommonMark)
                html_block = False
            elif not (in_fence or in_line_comment) and starts_html_block(text):
                html_block = True
        flags.append(fenced)
    return flags, hidden, marker, comment is not None


def comment_is_open(lines):
    """Whether the lines end inside an HTML comment (`scan_markdown_lines`)."""
    return scan_markdown_lines(lines)[3]
