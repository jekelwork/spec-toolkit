"""Offline stand-in for `blast_radius_section.render_markdown`, used by the unit tests.

It turns a body into the small part of HTML the visibility checks read: `<h2>` for a `## `
heading, `<li>` for a `- ` line, `<pre>` for fenced lines and `<p>` for any other line, and it
leaves out HTML comments. It reads comments and fences with `markdown_line_scan.scan_markdown_lines`, so it is only as
exact as that model; `test_blast_radius.LiveRenderTest` (set `BLAST_RADIUS_LIVE_RENDER=1`) shows
what GitHub's own renderer returns for the same kind of body.
"""

import html
import re

import markdown_line_scan

HEADING_LINE = re.compile(r" {0,3}## (.*)")
LIST_LINE = re.compile(r"[-*+] (.*)")


def render_nothing(text):
    """A renderer that shows no part of the body, as when GitHub hides all of it."""
    return ""


def render_markdown_offline(text):
    """The HTML the visibility checks read for `text`, as described in the module docstring."""
    lines = text.split("\n")
    fenced, hidden, _, _ = markdown_line_scan.scan_markdown_lines(lines)
    out = []
    for line, in_fence, in_comment in zip(lines, fenced, hidden):
        if in_comment:
            continue
        line = line.rstrip("\r")
        if in_fence:
            out.append(f"<pre><code>{html.escape(line)}</code></pre>")
            continue
        visible = re.sub(r"<!--.*$", "", re.sub(r"<!--.*?-->", "", line)).rstrip()
        if not visible.strip():
            continue
        heading, item = HEADING_LINE.fullmatch(visible), LIST_LINE.fullmatch(visible)
        if heading:
            out.append(f"<h2>{html.escape(heading.group(1))}</h2>")
        elif item:
            out.append(f"<ul><li>{html.escape(item.group(1))}</li></ul>")
        else:
            out.append(f"<p>{html.escape(visible.strip())}</p>")
    return "\n".join(out)
