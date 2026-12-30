"""The Blast radius report of one piece of work: its route, the irreversible failures in reach and
its overlaps, and the `## Blast radius` text written from them.
"""

from pathlib import Path
from types import MappingProxyType
from typing import NamedTuple

from file_overlaps import (
    WorkItem, find_overlaps, format_line_span, overlap_line, shown_path_text, sorted_overlaps,
)
from open_work_items import ComparedCounts, count_items, counts_text, with_draft
import path_globs
import project_context
from work_command_errors import UsageError

DEFAULT_PROFILE = "default"
ESCALATED_PROFILE = "critical-review"


class IrreversibleFailure(NamedTuple):
    name: str
    outcome: str
    paths: list


class BlastConfig(NamedTuple):
    """The `[blast_radius]` settings: routes, route paths and failures."""
    routes: dict  # route name -> profile name; empty: no route table set
    failures: list  # of IrreversibleFailure; empty: no list set
    # route name -> path patterns; empty list for a route without paths. The default is read-only,
    # so no two configurations share a mutable dict.
    route_paths: dict = MappingProxyType({})


class BlastRadiusReport(NamedTuple):
    item: str
    files: list  # Citations
    route: str  # "none" when no route table is set
    profile: str  # the route's, or `critical-review` when escalated
    in_reach: list | None  # Failures in reach; None when no list is set
    contract_change: bool
    overlaps: list  # overlaps that involve `item`
    counts: ComparedCounts

    @property
    def escalated(self):
        return bool(self.in_reach) or self.contract_change


def blast_config(context):
    """The routes and irreversible failures of a parsed `project-context.toml` (both optional)."""
    section = context.get("blast_radius", {})
    failures = [IrreversibleFailure(f["name"], f["outcome"], list(f["paths"]))
                for f in section.get("irreversible_failures", [])]
    routes = section.get("routes", {})
    return BlastConfig(
        {name: project_context.route_profile(value) for name, value in routes.items()},
        failures,
        {name: list(value.get("paths", [])) if isinstance(value, dict) else []
         for name, value in routes.items()},
    )


def load_blast_config(root):
    """The validated configuration of the repository at `root`, read once.

    A repository without a project context has nothing set. A file that cannot be read, a bad
    `[blast_radius]` section or a route whose profile `agents.toml` does not define is a
    `UsageError` (exit 1) naming the problem.
    """
    try:
        context = project_context.load_context(Path(root) / "project-context.toml")
    except FileNotFoundError:
        return BlastConfig({}, [])
    except (OSError, ValueError) as error:  # ValueError includes TOML errors
        reason = error.strerror if isinstance(error, OSError) and error.strerror else error
        raise UsageError(f"project-context.toml: {reason}") from None
    try:
        project_context.check_route_profiles(context, root)
    except project_context.AgentsFileError as error:
        raise UsageError(f"Cannot check the routes: {error}") from None
    except ValueError as error:
        raise UsageError(f"project-context.toml: {error}") from None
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
            or any(path_globs.glob_matches_path(pattern, citation.path)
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


def build_report(item_id, files, items, skipped, config, route=None, in_reach=(),
                 contract_change=False):
    """The report for `item_id` with `files` as a draft of it, compared with the open `items`."""
    route, profile = choose_route(config, route)
    # Look the names up even when no list is set, so `--in-reach` is an error then, not ignored.
    reach = failures_in_reach(config, files, set(in_reach))
    if not config.failures:
        reach = None  # no list set: not the same as none in reach
    draft = WorkItem(item_id, "draft", list(files), "draft")
    items = with_draft(items, draft)
    counts = count_items([item for item in items if item.kind != "draft"], skipped)
    report = BlastRadiusReport(item_id, list(files), route, profile, reach, contract_change,
                               sorted_overlaps(o for o in find_overlaps(items) if item_id in o.items),
                               counts)
    if report.escalated:
        report = report._replace(profile=ESCALATED_PROFILE)
    return report


ESCALATION = ("needs a `## Plan` section in this issue and a `critical-review` review "
              "before the branch starts.")
PLAN_ESCALATION = "needs a `critical-review` review of this plan before the branch starts."


def cited(citation):
    if citation.start is None:
        return f"`{shown_path_text(citation.path)}`"
    return f"`{shown_path_text(citation.path)}:{format_line_span(citation)}`"


def provenance_line(report):
    return (f"<!-- blast-radius: route={report.route} profile={report.profile} "
            f"compared={report.counts.compared} -->")


def sentence(text):
    """The text as a sentence: a full stop unless it already ends in one, `!` or `?`."""
    return text if text.endswith((".", "!", "?")) else f"{text}."


def render_block(report, plan=False):
    """The `## Blast radius` block of a typed issue's body, ending with the provenance line.

    With `plan`, the section of a `plan.md`: the same lines, except that the lines about
    irreversible failures are sentences, not bullets, and the escalation line names the plan.
    """
    if report.in_reach is None:
        reach = ["No irreversible-failure list is set." if plan else
                 "- Irreversible failures: no list set."]
    elif report.in_reach:
        reach = [f"{'' if plan else '- '}Irreversible failure in reach: {failure.name} — "
                 f"{sentence(failure.outcome)}" for failure in report.in_reach]
        if plan:  # sentences on consecutive lines would render as one paragraph
            reach = [part for line in reach for part in (line, "")][:-1]
    else:
        reach = ["No irreversible failure is in reach." if plan else
                 "- Irreversible failures: none in reach."]
    if report.escalated:
        reason = "shared contract changes; " if report.contract_change else ""
        reach.append(f"- Escalated: {reason}{PLAN_ESCALATION if plan else ESCALATION}")
    overlaps = "; ".join(overlap_line(o, report.item) for o in report.overlaps) or "none"
    files = ", ".join(map(cited, report.files)) or "none"
    return "\n".join([
        "## Blast radius",
        "",
        *reach,
        f"- Files: {files}",
        f"- Route: {report.route} · profile: {report.profile}",
        f"- Overlaps: {overlaps}",
        f"- Compared: {counts_text(report.counts)}",
        "",
        provenance_line(report),
    ])


def render_section(report):
    """The `## Blast radius` section of a `plan.md` (`render_block` with `plan`)."""
    return render_block(report, plan=True)
