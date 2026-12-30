"""Blast radius report: finds work in flight that touches the same files as a piece of work.

The command line of the Blast radius tools, with four commands:

- `collisions`: the overlaps between the open issues and features in progress, or those of one item
  or of a draft text not yet posted.
- `issue-block`: the Blast radius block of a typed issue, printed or, with `--apply`, written to it.
- `recheck`: the overlaps of one item as warnings, read from the working tree or the issue; it never
  blocks.
- `plan-section`: the Blast radius section of a feature's `plan.md`, printed or, with `--apply`,
  written to it.

Standard library only.
"""

import argparse
import json
import os
from pathlib import Path
import re
import shutil
import sys
import tempfile
from typing import NamedTuple

from blast_radius_report import load_blast_config, render_block, render_section
import blast_radius_report
from blast_radius_section import (
    HIDDEN_BLOCK, NOT_WELL_FORMED, PLAN_SECTION_LINES, PLAN_SECTION_OPENINGS, block_bounds,
    classify_block, rendered_hides_block, replace_block, replace_section,
)
import display_text
from file_overlaps import (
    CITATION_TOKEN, WHOLE_FILE_RANGE, WorkItem, extract_citations, find_overlaps, overlap_line,
    plan_citations, sorted_overlaps, tracked_files,
)
import gh_git
from open_work_items import (
    FEATURE_FILES, FEATURE_PATH, NOTHING_COMPARED, NOT_FOUND, PHASE_MARKER, count_items,
    counts_line, with_draft,
)
import open_work_items
import roadmap_issues
from work_command_errors import (
    ReadError, UsageError, WriteError, as_read_error, command_failure_text, error_text,
)

ROOT = Path(__file__).resolve().parent.parent


class BlastRadiusArgumentParser(argparse.ArgumentParser):
    """Argument parser that raises UsageError instead of exiting."""

    def error(self, message):
        raise UsageError(f"Invalid arguments: {message}")


def normalize_id(value):
    """`123` and `#123` name issue 123; `specs/<dir>` names a feature."""
    value = value.strip()
    number = re.fullmatch(r"#?0*(\d{1,9})", value)  # no leading zeros; a bounded length
    if number:
        return f"#{number.group(1)}"
    if value.startswith("specs/") and len(value.rstrip("/")) > len("specs/"):
        return value.rstrip("/")
    raise UsageError("Not an issue number or a feature directory such as specs/001-name: "
                     f"{display_text.quoted_value(value)}")


def repository_api():
    """The REST API path `repos/<owner>/<name>` of the repository `gh` uses."""
    with as_read_error("the repository name"):
        name = gh_git.run_gh("repo", "view", "--json", "nameWithOwner", "--jq", ".nameWithOwner").stdout
    return f"repos/{name.strip()}"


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
    load_blast_config(root)  # stops on a bad section; the collisions need nothing from it
    items, counts = open_work_items.read_items(api or repository_api(), root, tracked)
    if draft:
        items = with_draft(items, draft)
    # The item being checked is out of the counts, whether it is the draft or an open item.
    own = [i for i in items if i.kind == "draft" or (not draft and i.id == item_id)]
    if own:
        counts = count_items([i for i in items if i not in own], counts.skipped_untrusted)
    print("\n".join(report_lines(items, counts, item_id) + [counts_line(counts)]))


def report_lines(items, counts, item_id, prefix=""):
    """The overlap lines (each after `prefix`), or one line saying why there is nothing to report."""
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
        return [prefix + overlap_line(o) for o in overlaps]
    return [NOTHING_COMPARED if counts.nothing_compared else "No overlap."]


# -- the recheck command ------------------------------------------------------------------------


def inside(path, root):
    return path.resolve().is_relative_to(root.resolve())


def feature_folder(feature_id, root):
    """The folder of a feature in the working tree; a usage error when it is not one inside `root`."""
    folder = root / feature_id
    if not FEATURE_PATH.fullmatch(feature_id) or not folder.is_dir() or not inside(folder, root):
        raise UsageError(f"Not a feature folder in this repository: {feature_id}")
    return folder


def feature_draft(feature_id, folder, root, tracked):
    """The working tree's `tasks.md` and `plan.md` of a feature, as a draft of its open item."""
    citations = {}
    for name in FEATURE_FILES:
        path = folder / name
        if not path.is_file():
            continue
        if not inside(path, root):
            raise UsageError(f"Not a file inside this repository: {feature_id}/{name}")
        try:
            text = path.read_text(encoding="utf-8")
        except (UnicodeDecodeError, OSError) as error:
            raise ReadError(f"could not read {feature_id}/{name}: "
                            f"{getattr(error, 'strerror', None) or 'not UTF-8 text'}") from None
        found = plan_citations(text, tracked) if name == "plan.md" else extract_citations(text, tracked)
        citations.update(dict.fromkeys(found))
    return WorkItem(feature_id, "draft", list(citations), "working tree")


def recheck_overlaps(args, root, api):
    """Print the overlaps of one item as warnings. Never blocks: a failure to read is exit 2."""
    if args.feature:
        item_id = normalize_id(args.feature)
        if item_id.startswith("#"):
            raise UsageError(
                f"Not a feature directory such as specs/001-name: {display_text.quoted_value(args.feature)}")
    else:
        item_id = normalize_id(args.issue)
        if not item_id.startswith("#"):
            raise UsageError(f"Not an issue number: {display_text.quoted_value(args.issue)}")
    # No load_blast_config: a never-blocking warning must not exit 1 on a broken [blast_radius]
    # section, and recheck uses nothing from it.
    folder = feature_folder(item_id, root) if args.feature else None  # before any gh call
    try:
        tracked = tracked_files(root)
        api = api or repository_api()
        if args.feature:
            draft = feature_draft(item_id, folder, root, tracked)
        else:
            body = read_open_issue(api, item_id[1:]).body
            if PHASE_MARKER.search(body):
                raise UsageError(f"Phase issue {item_id}: use --feature <feature dir> "
                                 "(for example specs/001-name) for it")
            draft = WorkItem(item_id, "draft", extract_citations(body, tracked), "issue body")
        items, counts = open_work_items.read_items(api, root, tracked)
        items = with_draft(items, draft)
        counts = count_items([i for i in items if i.kind != "draft"], counts.skipped_untrusted)
        lines = report_lines(items, counts, item_id, "Warning: ") + [counts_line(counts)]
    except UsageError:
        raise
    except ReadError as error:
        print(error_text(f"Blast radius recheck could not run: {error}"))
        return 2
    except Exception as error:  # nothing may fall through to main's message, which has no such line
        print(error_text(f"Blast radius recheck could not run: something went wrong: {error}"))
        return 2
    print("\n".join(lines))
    return 0


# -- the issue-block command --------------------------------------------------------------------


def parse_files(entries, tracked):
    """The citations of `--files` entries. Each must be exactly one tracked file, optionally with a
    line range, so the block never lists a file the report would ignore. A bare name that is a
    tracked root file names it even when other files share its name; any other bare name must be
    unique."""
    known = set(tracked)
    citations = {}
    for entry in entries:
        token = CITATION_TOKEN.fullmatch(entry)
        path = entry.split(":", 1)[0].rstrip(".")
        exact = "/" not in path and path in known
        found = extract_citations("./" + entry if exact else entry, tracked) if token else []
        if len(found) != 1:
            raise UsageError(f"--files {display_text.quoted_value(entry)}: not exactly one tracked file "
                             "(write PATH, PATH:N or PATH:N-M)")
        if found[0].start is None and token.group(1) is not None:
            print(f"Note: {entry} is wider than {WHOLE_FILE_RANGE} lines, so it is cited as the "
                  "whole file.", file=sys.stderr)
        citations[found[0]] = None
    return list(citations)  # only exact duplicates are dropped, as when an issue body is read


class OpenIssue(NamedTuple):
    body: str
    insider: bool  # opened by a bot or a repository insider; labels do not count (research R4)


def read_open_issue(api, number):
    """The `OpenIssue` `number`. A missing, closed or pull request number is a usage error;
    anything that cannot be read is a `ReadError`."""
    with as_read_error(f"#{number}"):
        result = gh_git.run_gh("api", f"{api}/issues/{number}", check=False)
    if result.returncode != 0:
        if NOT_FOUND.search(result.stderr):
            raise UsageError(f"#{number} is not an issue in this repository")
        raise ReadError(f"could not read #{number}: {result.stderr.strip()}")
    try:
        issue = json.loads(result.stdout)
        state, body = issue["state"], issue.get("body") or ""
    except (ValueError, KeyError, TypeError):
        raise ReadError(f"could not read #{number}: GitHub's answer was not understood") from None
    if "pull_request" in issue:
        raise UsageError(f"#{number} is a pull request, not an issue")
    if state != "open":
        raise UsageError(f"#{number} is not open")
    login = (issue.get("user") or {}).get("login") or ""
    insider = (login.endswith("[bot]")
               or issue.get("author_association") in roadmap_issues.TRUSTED_ASSOCIATIONS)
    return OpenIssue(body if isinstance(body, str) else "", insider)


def write_issue_body(api, number, body):
    """Write `body` through the API path the reads use (`gh issue edit` follows `GH_REPO`, while
    the repository name comes from `gh repo view`). `-F body=@-` sends the text on standard input
    as a string, never as a number, `true` or `null`."""
    try:
        result = gh_git.run_gh("api", "-X", "PATCH", f"{api}/issues/{number}", "-F", "body=@-",
                               input=body, check=False)
    except gh_git.CommandError as error:
        raise WriteError(f"Could not write the Blast radius block to #{number}: "
                         f"{command_failure_text(error)}") from error
    if result.returncode != 0:
        raise WriteError(f"Could not write the Blast radius block to #{number}: "
                         f"{result.stderr.strip()}")


def left_in_place_note(noun, where, reason, outcome, rendered=False):
    """Tell on stderr why an existing block or section was left in place (`classify_block`).
    `rendered` is True for an issue body, whose `HIDDEN` answer comes from GitHub's renderer, so
    the note does not name a cause; a `plan.md` is read locally and names the open comment."""
    if reason == NOT_WELL_FORMED:
        print(f"The existing Blast radius {noun} in {where} has lines the command did not "
              f"write, so it was left in place and a new {noun} {outcome}.", file=sys.stderr)
    elif reason == HIDDEN_BLOCK and rendered:
        print(f"GitHub does not show the existing Blast radius {noun} in {where}, so it was "
              f"left in place and a new {noun} {outcome}.", file=sys.stderr)
    elif reason == HIDDEN_BLOCK:
        print(f"The existing Blast radius {noun} in {where} may be hidden under an HTML comment "
              f"left open above it, so it was left in place and a new {noun} {outcome}.",
              file=sys.stderr)


def issue_block(args, root, api):
    item_id = normalize_id(args.number)
    if not item_id.startswith("#"):
        raise UsageError(f"Not an issue number: {display_text.quoted_value(args.number)}")
    config = load_blast_config(root)
    tracked = tracked_files(root)
    files = parse_files(args.files, tracked)
    # Check the options before anything is read from GitHub.
    blast_radius_report.build_report(item_id, files, [], 0, config, args.route, args.in_reach, args.contract_change)
    api = api or repository_api()
    items, counts = open_work_items.read_items(api, root, tracked)
    issue = read_open_issue(api, item_id[1:])  # last, so the read-modify-write window is short
    body = issue.body
    if args.apply and not issue.insider:
        raise UsageError(f"Issue {item_id} was opened by someone outside the project, so its body was "
                         f"not changed. File a typed issue owned by the project that links to "
                         f"{item_id}, and write the block there.")
    report = blast_radius_report.build_report(item_id, files, items, counts.skipped_untrusted, config, args.route,
                                              args.in_reach, args.contract_change)
    block = render_block(report)
    # one render of the old body per run; an outsider's dry run never uses the answer
    reason = (classify_block(body.split("\n"), hides_block=rendered_hides_block)[1]
              if issue.insider else None)

    def notes(outcome):
        left_in_place_note("block", item_id, reason, outcome, rendered=True)

    if args.apply:
        # Read again just before writing, so an edit made since the first read is not lost; only
        # the moment between this read and the write is left open.
        if read_open_issue(api, item_id[1:]).body != body:
            raise WriteError(f"Issue {item_id} changed after it was read, so nothing was written. "
                             "Run the command again.")
        new_body = replace_block(body, block, hides_block=lambda lines, bounds: reason == HIDDEN_BLOCK)
        new_lines = new_body.split("\n")
        if rendered_hides_block(new_lines, block_bounds(new_lines)):
            raise UsageError(f"GitHub would not show the new Blast radius block in {item_id}, so "
                             "the body was not changed. Fix the body by hand, then run the "
                             "command again.")
        write_issue_body(api, item_id[1:], new_body)
        print(block)  # only after the write succeeded
        notes("was added")
        print(f"Wrote the Blast radius block to {item_id}.")
    else:
        print(block)
        if issue.insider:
            notes("would be added")
        else:  # --apply would write nothing, so no note about what it would add
            print(f"Issue {item_id} was opened by someone outside the project, so --apply would not "
                  "change it.", file=sys.stderr)


def read_plan(path, name, root):
    """The text of `plan.md` exactly as stored (no line-end translation); a usage error when the
    file is not one inside `root`, a `ReadError` when it cannot be read."""
    if not path.is_file() or not inside(path, root):
        raise UsageError(f"Not a file inside this repository: {name}")
    try:
        return path.read_bytes().decode("utf-8")
    except (UnicodeDecodeError, OSError) as error:
        raise ReadError(f"could not read {name}: "
                        f"{getattr(error, 'strerror', None) or 'not UTF-8 text'}") from None


def write_plan(path, name, text):
    """Replace `path` with `text` in one step, so a failed write leaves `plan.md` as it was."""
    temporary = None
    try:
        with tempfile.NamedTemporaryFile("wb", dir=path.parent, prefix=".plan-", suffix=".tmp",
                                         delete=False) as handle:
            temporary = Path(handle.name)
            handle.write(text.encode("utf-8"))
        shutil.copymode(path, temporary)
        os.replace(temporary, path)
    except OSError as error:
        if temporary:
            temporary.unlink(missing_ok=True)
        raise WriteError(f"Could not write the Blast radius section to {name}: "
                         f"{error.strerror or error}") from None


def plan_section(args, root, api):
    item_id = normalize_id(args.feature_dir)
    folder = feature_folder(item_id, root)  # a usage error when it is not a feature folder
    name = f"{item_id}/plan.md"
    config = load_blast_config(root)
    tracked = tracked_files(root)
    files = parse_files(args.files, tracked)
    # Check the options and the file before anything is read from GitHub.
    blast_radius_report.build_report(item_id, files, [], 0, config, args.route, args.in_reach, args.contract_change)
    read_plan(folder / "plan.md", name, root)
    api = api or repository_api()
    items, counts = open_work_items.read_items(api, root, tracked)
    report = blast_radius_report.build_report(item_id, files, items, counts.skipped_untrusted, config, args.route,
                                              args.in_reach, args.contract_change)
    section = render_section(report)
    # Read again after the GitHub reads, so an edit made meanwhile is kept; only the moment
    # between this read and the write is left open.
    text = read_plan(folder / "plan.md", name, root)
    reason = classify_block(text.split("\n"), PLAN_SECTION_OPENINGS, PLAN_SECTION_LINES)[1]
    if args.apply:
        write_plan(folder / "plan.md", name, replace_section(text, section))
        print(section)  # only after the write succeeded
        left_in_place_note("section", name, reason, "was added")
        print(f"Wrote the Blast radius section to {name}.")
    else:
        print(section)
        left_in_place_note("section", name, reason, "would be added")


def add_report_options(sub, owner, writes):
    sub.add_argument("--route", metavar="ROUTE", help="a route of the route table")
    sub.add_argument("--files", metavar="PATH[:N[-M]]", nargs="+", required=True,
                     help=f"the files the {owner} expects to change")
    sub.add_argument("--in-reach", metavar="NAME", nargs="+", action="extend", default=[],
                     help="irreversible failures that are in reach, by name")
    sub.add_argument("--contract-change", action="store_true",
                     help="the work changes a shared contract")
    sub.add_argument("--apply", action="store_true", help=f"write the {writes}")


def build_parser():
    parser = BlastRadiusArgumentParser(description="Blast radius report.")
    commands = parser.add_subparsers(dest="command", parser_class=BlastRadiusArgumentParser)
    sub = commands.add_parser("collisions", help="show open work that touches the same files")
    sub.add_argument("--draft", metavar="FILE", help="a text that names the files you plan to change")
    sub.add_argument("--as", dest="as_id", metavar="ID",
                     help="what the draft is: an issue number or a feature directory")
    sub.add_argument("--item", metavar="ID", help="show only overlaps that involve this item")
    block = commands.add_parser("issue-block", help="write the Blast radius block into an issue")
    block.add_argument("number", metavar="NUMBER", help="the issue number")
    add_report_options(block, "issue", "block into the issue")
    plan = commands.add_parser("plan-section",
                               help="write the Blast radius section into a feature's plan.md")
    plan.add_argument("feature_dir", metavar="FEATURE_DIR",
                      help="a feature directory such as specs/001-name")
    add_report_options(plan, "plan", "section into FEATURE_DIR/plan.md")
    check = commands.add_parser("recheck", help="warn about open work that touches the same files")
    which = check.add_mutually_exclusive_group(required=True)
    which.add_argument("--feature", metavar="FEATURE_DIR", help="a feature directory such as specs/001-name")
    which.add_argument("--issue", metavar="NUMBER", help="an issue number")
    return parser


def main(argv=None, root=ROOT, api=None):
    parser = build_parser()
    try:
        args = parser.parse_args(argv)
        if args.command is None:
            print("Error: name a command, for example: collisions", file=sys.stderr)
            print(parser.format_usage(), file=sys.stderr, end="")
            return 1
        if args.command == "issue-block":
            issue_block(args, root, api)
        elif args.command == "plan-section":
            plan_section(args, root, api)
        elif args.command == "recheck":
            return recheck_overlaps(args, root, api)
        else:
            if bool(args.draft) != bool(args.as_id):
                raise UsageError("--draft and --as must be used together")
            collisions(args, root, api)
    except UsageError as error:
        print(error_text(f"Error: {error}"), file=sys.stderr)
        return 1
    except (ReadError, WriteError) as error:
        print(error_text(f"Error: {error}"), file=sys.stderr)
        return 2
    except Exception as error:  # never show a traceback to the user
        print(error_text(f"Error: something went wrong: {error}"), file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
