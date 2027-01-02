"""The merge check of an agent merge, its review proof and its audit comment (021 contracts).

    python3 -I <copy>/scripts/autonomy_merge.py --root <checkout> --commit <sha> --ref <ref>
        can-merge <pr> [--json] | record-review <pr> | audit [--finished <pr>-<sha>]

`autonomy_merge_gate.py` runs this file from a copy of the default branch, never from the working
copy: `<copy>` holds that branch's `scripts/`, `project-context.toml` and `agent-definitions/`,
and `--root` is where Git reads and `gh` runs. `--commit` is the default branch tip, the base of
the check. `can-merge` exits 0 allowed, 1 ask, 2 could not decide; it changes nothing on GitHub.
`record-review` reads a `code-reviewer` report on standard input and exits 0 posted, 1 refused,
2 Git or GitHub failed. `audit` handles the merge records and exits 0, or 2 when one stays
unhandled. Standard library only.
"""

import argparse
from datetime import datetime
from functools import cached_property
import json
import os
from pathlib import Path
import re
import sys
import tomllib
from typing import NamedTuple

# Last on the path, so the standard library comes first (`python3 -I` does not add this directory).
sys.path.append(str(Path(__file__).resolve().parent))

import autonomy  # noqa: E402
import autonomy_controls  # noqa: E402
import autonomy_merge_gate  # noqa: E402
import blast_radius_report  # noqa: E402
import gh_git  # noqa: E402
import open_decisions_comment  # noqa: E402
import path_globs  # noqa: E402
import pr_blast_radius  # noqa: E402
import pr_conventions  # noqa: E402
from work_command_errors import (  # noqa: E402
    CommandFailed, CommandRefused, command_failure_text)

SOURCE_ROOT = Path(__file__).resolve().parent.parent

# https://host/owner/name, ssh://user@host:port/owner/name and user@host:owner/name.
ORIGIN_URL = re.compile(
    r"(?:(?:https|ssh)://[^/\s]+/|(?:[^/@:\s]+@)?[^/@:\s]+:)"
    r"([A-Za-z0-9._-]+)/([A-Za-z0-9._-]+?)(?:\.git)?/?")
COMMIT_ID = re.compile(r"[0-9a-f]{40}")

PROOF_MARKER = "<!-- autonomy-review-proof v1 -->"
COUNTS_PREFIX = "Review counts:"
COUNTS_LINE = re.compile(
    r"Review counts: head=(?P<head>[0-9a-f]{40}) critical=(?P<critical>[0-9]{1,6}) "
    r"required=(?P<required>[0-9]{1,6}) security=(?P<security>[0-9]{1,6}) "
    r"auditor=(?P<auditor>yes|no) auditor_needed=(?P<auditor_needed>yes|no)")
PROOF_VALUES = re.compile(
    r"`head=(?P<head>[0-9a-f]{40}) critical=(?P<critical>[0-9]{1,6}) "
    r"required=(?P<required>[0-9]{1,6}) auditor=(?P<auditor>yes|no) "
    r"auditor_needed=(?P<auditor_needed>yes|no)`")

MAX_LEVELS = ("low", "normal")
DEFAULT_MAX_LEVEL = "low"
# Changes here need `security-auditor` whatever the routes say.
AUDITED_GLOB = ".github/**"
# No agent merges a spec-and-plan change on its own.
SPEC_GLOB = "specs/**"
BY_HAND_NOTE = "The merge hook checks again; agents without enforced hooks never merge."

AUDIT_MARKER = "<!-- autonomy-merge-audit v1 -->"
MERGE_TIME_WINDOW_SECONDS = 120


class Repository(NamedTuple):
    name: str  # owner/name as GitHub writes it

    @property
    def api(self):
        return f"repos/{self.name}"


class Proof(NamedTuple):
    """The values of a review proof; it never carries the count of security findings."""

    head: str
    critical: int
    required: int
    auditor: str
    auditor_needed: str


def short_id(commit):
    return f"{commit[:4]}…{commit[-3:]}"


def read_repository(root, home_dir):
    """The repository `origin` names, confirmed by GitHub, so no other one is read or written."""
    environment, _top, _common, problem = autonomy.build_git_environment(root, home_dir)
    if problem is not None:
        raise CommandFailed(f"Cannot read origin: {problem}")
    read = autonomy.run_git(root, ["remote", "get-url", "origin"], environment)
    found = ORIGIN_URL.fullmatch(read.stdout.strip())
    if read.returncode != 0 or not found:
        raise CommandFailed("Could not read owner/name from the URL of the origin remote")
    named = f"{found.group(1)}/{found.group(2)}"
    answer = read_json("the repository of origin", "api", f"repos/{named}")
    full_name = answer.get("full_name") if isinstance(answer, dict) else None
    if not isinstance(full_name, str) or full_name.lower() != named.lower():
        raise CommandFailed(f"GitHub does not confirm that origin is {named}")
    return Repository(full_name)


def read_json(what, *args):
    """The JSON of a `gh api` read; a failure names `what`."""
    try:
        return gh_git.run_gh(*args, json=True, what=f"could not read {what}")
    except gh_git.CommandError as error:
        raise CommandFailed(f"Could not read {what}: {command_failure_text(error)}") \
            from None


def read_pull_request(repository, number):
    """The pull request as GitHub answers it, with a head commit that is one."""
    pull = read_json("the pull request", "api", f"{repository.api}/pulls/{number}")
    try:
        head = pull["head"]["sha"]
    except (KeyError, TypeError):
        head = None
    if not isinstance(head, str) or not COMMIT_ID.fullmatch(head):
        raise CommandFailed("Could not read the pull request: unexpected answer")
    return pull


def post_comment(repository, number, body):
    """Posts `body` on the issue or pull request and returns the comment's address."""
    answer = read_json("the answer to the new comment", "api", "-X", "POST",
                       f"{repository.api}/issues/{number}/comments", "-f", f"body={body}")
    return answer.get("html_url") or f"#{number}"


# -- record-review ------------------------------------------------------------------------------


def counts_of(report):
    """(proof, security) from the report's one `Review counts` line, in its exact form."""
    lines = [line.rstrip() for line in report.split("\n") if line.startswith(COUNTS_PREFIX)]
    found = COUNTS_LINE.fullmatch(lines[0]) if len(lines) == 1 else None
    if not found:
        raise CommandRefused(
            f"The report needs exactly one line starting `{COUNTS_PREFIX}`, in the form of "
            "agent-definitions/code-reviewer.md. Nothing was posted.")
    proof = Proof(found["head"], int(found["critical"]), int(found["required"]), found["auditor"],
                  found["auditor_needed"])
    return proof, int(found["security"])


def render_proof(proof):
    """The proof comment of contracts/review-proof.md."""
    return (
        f"{PROOF_MARKER}\n"
        f"**Review proof** for {short_id(proof.head)}: {proof.critical} Critical, "
        f"{proof.required} Required open; security-auditor ran: {proof.auditor}; "
        f"needed: {proof.auditor_needed}.\n"
        f"`head={proof.head} critical={proof.critical} required={proof.required} "
        f"auditor={proof.auditor} auditor_needed={proof.auditor_needed}`")


def own_proof_comments(repository, number, login):
    """The pull request's comments by `login` that hold the proof marker."""
    comments = open_decisions_comment.read_comments(repository.api, number)
    return [comment for comment in comments
            if comment.get("login") == login and PROOF_MARKER in comment["body"]]


def proof_values(comment):
    """The values lines of a proof comment, also of one that was edited or does not match."""
    return list(PROOF_VALUES.finditer(comment["body"]))


def is_removable_proof(comment, head):
    """True for a proof of `head` and nothing more: a longer note that quotes one stays, and so
    does a record of a `security-auditor` run or request, which rule 5 needs."""
    values = proof_values(comment)
    return (comment["body"].startswith(PROOF_MARKER)
            and any(found["head"] == head for found in values)
            and not any("yes" in (found["auditor"], found["auditor_needed"]) for found in values))


def remove_proofs_of(repository, number, head):
    """Deletes this person's proof comments of `head`, so none of an earlier review stands; True
    when one was deleted."""
    try:
        login = open_decisions_comment.current_login()
        comments = own_proof_comments(repository, number, login)
    except CommandFailed as error:
        raise CommandFailed(
            f"Nothing was posted, but an earlier proof for this commit may still be there; "
            f"check the comments of #{number} and delete it by hand. {error}") from None
    stale = [comment for comment in comments if is_removable_proof(comment, head)]
    for comment in stale:
        try:
            gh_git.run_gh("api", "-X", "DELETE",
                          f"{repository.api}/issues/comments/{comment['id']}")
        except gh_git.CommandError as error:
            raise CommandFailed(
                f"Nothing was posted, but an earlier proof for this commit is still there; "
                f"delete it by hand: {comment['html_url']}. "
                f"{command_failure_text(error)}") from None
    return bool(stale)


def record_review(arguments, repository):
    proof, security = counts_of(sys.stdin.read())
    head = read_pull_request(repository, arguments.pr)["head"]["sha"]
    if proof.head != head:
        raise CommandRefused(
            f"The report reviewed {proof.head}, but the head of #{arguments.pr} is {head}. "
            "Review that commit first. Nothing was posted.")
    if security:
        removed = remove_proofs_of(repository, arguments.pr, head)
        raise CommandRefused(
            "Nothing was posted: the report has findings that bear on security."
            f"{' The earlier proof for this commit was removed.' if removed else ''} "
            "Tell only the person, not GitHub. The next report on this pull request must say "
            "auditor_needed=yes, so that the person decides about the merge.")
    address = post_comment(repository, arguments.pr, render_proof(proof))
    print(f"Posted the review proof on #{arguments.pr} for {head}: {address}")
    return 0


# -- can-merge ----------------------------------------------------------------------------------


def changed_files_of(name_status):
    """The `ChangedFile`s of `git diff --name-status -z`; a rename keeps both of its paths."""
    fields = name_status.split("\0")[:-1]
    files, index = [], 0
    while index < len(fields):
        letter = fields[index][0]
        if letter == "R":
            files.append(pr_blast_radius.ChangedFile(fields[index + 2], fields[index + 1], (),
                                                     "renamed"))
            index += 3
        elif letter == "C":
            files.append(pr_blast_radius.ChangedFile(fields[index + 2], None, (), "copied"))
            index += 3
        else:
            status = {"A": "added", "D": "removed"}.get(letter, "modified")
            files.append(pr_blast_radius.ChangedFile(fields[index + 1], None, (), status))
            index += 2
    return files


class MergeCheck:
    """The eight rules for one pull request. Each rule returns why it fails, or nothing; a rule
    whose input cannot be read raises, and fails with that cause."""

    def __init__(self, arguments, repository, home_dir, source_root):
        self.root, self.number = arguments.root, arguments.pr
        self.base, self.ref = arguments.commit, arguments.ref
        self.repository, self.home_dir, self.source_root = repository, home_dir, source_root
        self.pull = read_pull_request(repository, self.number)
        self.head = self.pull["head"]["sha"]
        self.mode = None
        self.level = None
        self.max_level = DEFAULT_MAX_LEVEL
        self.proof_address = None

    # -- inputs ---------------------------------------------------------------------------------

    @cached_property
    def login(self):
        return open_decisions_comment.current_login()

    @cached_property
    def settings(self):
        """`project-context.toml` of the default branch."""
        return tomllib.loads((self.source_root / autonomy.CONTEXT_FILE).read_bytes().decode())

    @cached_property
    def blast_config(self):
        return blast_radius_report.load_blast_config(self.source_root)

    @cached_property
    def files(self):
        """What the head commit changes since it left the default branch, read from Git."""
        environment, _top, _common, problem = autonomy.build_git_environment(self.root,
                                                                             self.home_dir)
        if problem is not None:
            raise CommandFailed(f"Cannot read the changed files: {problem}")
        present = autonomy.run_git(self.root, ["cat-file", "-e", f"{self.head}^{{commit}}"],
                                   environment)
        if present.returncode != 0:
            fetch = ["fetch", "--quiet", "--no-tags", "--no-recurse-submodules", "origin",
                     f"refs/pull/{self.number}/head"]
            fetched = autonomy.run_git(self.root, fetch,
                                       autonomy_merge_gate.person_git_environment(self.root))
            if fetched.returncode != 0:
                raise CommandFailed(f"Could not fetch the head commit: {fetched.stderr.strip()}")
        # The options beat the person's diff settings.
        diff = ["diff", "--name-status", "-z", "-M", "--no-ext-diff", "--no-relative",
                "--ignore-submodules=none", f"{self.base}...{self.head}", "--"]
        changed = autonomy.run_git(self.root, diff, environment)
        if changed.returncode != 0:
            raise CommandFailed(f"Could not read the changed files: {changed.stderr.strip()}")
        return changed_files_of(changed.stdout)

    @property
    def paths(self):
        return [path for changed in self.files for path in changed.paths]

    @cached_property
    def own_proofs(self):
        return own_proof_comments(self.repository, self.number, self.login)

    @cached_property
    def newest_proof(self):
        """(proof, address) of the person's newest marked comment. An older one never stands in
        for a newest one that was edited or does not match the template."""
        if not self.own_proofs:
            raise CommandRefused(f"no review proof by {self.login}; run record-review")
        newest = max(self.own_proofs, key=lambda comment: (comment["created_at"], comment["id"]))
        if newest["updated_at"] != newest["created_at"]:
            raise CommandRefused("the newest review proof was edited")
        body = newest["body"].replace("\r\n", "\n").rstrip("\n")
        found = PROOF_VALUES.search(body)
        if found:
            proof = Proof(found["head"], int(found["critical"]), int(found["required"]),
                          found["auditor"], found["auditor_needed"])
            if render_proof(proof) == body:
                return proof, newest["html_url"]
        raise CommandRefused("the newest review proof does not match the template")

    # -- rules ----------------------------------------------------------------------------------

    def check_mode(self):
        local = autonomy.read_local_mode(self.root, self.home_dir)
        ceiling = autonomy.read_ceiling(self.root, self.home_dir, compare_own_copy=False,
                                        commit=self.base, commit_ref=self.ref)
        self.mode = autonomy.work_out_active_mode(local, ceiling)
        if self.mode.decided and self.mode.mode == autonomy.YOLO_MODE:
            return None
        return " ".join([f"the active mode is {self.mode.mode}, not yolo.", *self.mode.reasons])

    def check_level(self):
        self.max_level = self.settings.get("autonomy", {}).get("max_level", DEFAULT_MAX_LEVEL)
        if self.max_level not in MAX_LEVELS:
            return f"max_level '{self.max_level}' is not low or normal"
        rating = pr_blast_radius.rate_changed_files(self.files, self.blast_config)
        self.level = rating.level
        # MAX_LEVELS is in order, so the allowed levels are the ones up to max_level.
        if rating.level in MAX_LEVELS[:MAX_LEVELS.index(self.max_level) + 1]:
            return None
        return f"{rating.level} is above max_level {self.max_level}. {rating.reason}"

    def check_review(self):
        proof, self.proof_address = self.newest_proof
        if proof.head != self.head:
            return f"the newest review proof is for {proof.head}, not the head {self.head}"
        if proof.critical or proof.required:
            return f"the review has {proof.critical} Critical and {proof.required} Required open"
        return None

    def check_door(self):
        doors = [found.group(1).lower()
                 for line in pr_conventions.visible_pr_body_lines(self.pull["body"] or "")
                 if (found := pr_conventions.MERGE_DANGER_DOOR_LINE.match(line))]
        if doors and set(doors) == {"two-way"}:
            return None
        return "the pull request body does not say `Door: two-way`, and only that"

    def check_auditor(self):
        critical = [pattern for route, profile in self.blast_config.routes.items()
                    if profile == blast_radius_report.ESCALATED_PROFILE
                    for pattern in self.blast_config.route_paths.get(route, ())]
        audited = matching(self.paths, [AUDITED_GLOB, *critical])
        if audited:
            return f"{pr_blast_radius.names_text(audited)} needs security-auditor"
        # Any of the person's proofs records a run or a request; an older one can only block.
        recorded = [values for comment in self.own_proofs for values in proof_values(comment)]
        if any(values["auditor"] == "yes" for values in recorded):
            return "a review proof on the pull request says security-auditor ran"
        if any(values["auditor_needed"] == "yes" for values in recorded):
            return "a review proof on the pull request says the change needs security-auditor"
        # A missing, edited or malformed newest proof could hide a request: reading it raises.
        _proof, _address = self.newest_proof
        return None

    def check_open_decisions(self):
        branch = pr_conventions.parse_branch(self.pull["head"]["ref"])
        issue = getattr(branch, "issue_number", None)
        if issue is None:
            return "the head branch names no issue, so its open decisions cannot be read"
        comments = open_decisions_comment.read_comments(self.repository.api, issue)
        comment = open_decisions_comment.one_comment(comments, issue, self.login)
        items = open_decisions_comment.items_of(comment) if comment else []
        return f"#{issue} has open decisions" if items else None

    def check_control_files(self):
        found = matching(self.paths, [*autonomy_controls.CONTROL_GLOBS, SPEC_GLOB],
                         autonomy_controls.CONTROL_FILES)
        if found:
            return f"{pr_blast_radius.names_text(found)} is merged only by a person"
        return None

    def check_origin(self):
        problems = []
        if self.pull.get("merged") is True:
            problems.append("it is already merged")
        elif self.pull["state"] != "open":
            problems.append("it is closed")
        default_branch = self.ref.removeprefix(autonomy.REMOTE_REFS_PREFIX)
        if self.pull["base"]["ref"] != default_branch:
            problems.append(f"its base is {self.pull['base']['ref']}, not {default_branch}")
        head_repository = (self.pull["head"].get("repo") or {}).get("full_name") or ""
        if head_repository.lower() != self.repository.name.lower():
            problems.append("its head branch is in another repository")
        if self.pull["user"]["login"].lower() != self.login.lower():
            problems.append(f"it was not opened by {self.login}")
        return "; ".join(problems) or None

    # -- the verdict ----------------------------------------------------------------------------

    def results(self):
        rules = (("mode", self.check_mode), ("level", self.check_level),
                 ("review", self.check_review), ("door", self.check_door),
                 ("auditor", self.check_auditor), ("open decisions", self.check_open_decisions),
                 ("control files", self.check_control_files), ("origin", self.check_origin))
        for number, (name, rule) in enumerate(rules, start=1):
            try:
                reason = rule()
            except Exception as error:  # an input that cannot be read fails its rule
                reason = str(error) or type(error).__name__
            yield {"number": number, "name": name, "passed": reason is None,
                   "reason": autonomy.escape_untrusted_text(reason or "")}

    def approval_note(self):
        try:
            approvals = self.settings["review"]["required_approvals"]
        except (OSError, ValueError, KeyError, TypeError):
            return None
        if not approvals:
            return None
        return (f"The merge still waits for the ruleset's {approvals} approval(s); can-merge "
                "never approves or bypasses them.")

    def verdict(self):
        rules = list(self.results())
        reasons = [f"{rule['number']} {rule['name']}: {rule['reason']}"
                   for rule in rules if not rule["passed"]]
        answer = "ask" if reasons else "allowed"
        if not reasons and (note := self.approval_note()):
            reasons = [note]
        return {
            "answer": answer, "action": autonomy.MERGE_ACTION,
            "mode": self.mode and autonomy.describe_active_mode_as_json(self.mode),
            "reasons": reasons, "pr": self.number, "repository": self.repository.name,
            "head_sha": self.head, "base_sha": self.base, "level": self.level,
            "max_level": self.max_level, "review_proof": self.proof_address, "rules": rules,
        }


def matching(paths, patterns, exact=()):
    """The paths that are one of `exact` or match one of `patterns`."""
    return [path for path in paths
            if path in exact or any(path_globs.glob_matches_path(p, path) for p in patterns)]


def rule_names(rules):
    return ", ".join(f"{rule['number']} {rule['name']}" for rule in rules)


def verdict_lines(verdict):
    """The text of contracts/cli.md."""
    mode = (verdict["mode"] or {}).get("active", "unknown")
    lines = [f"{verdict['answer']}: merge #{verdict['pr']} at {short_id(verdict['head_sha'])} "
             f"(mode {mode}, level {verdict['level'] or 'unknown'}, "
             f"max_level {verdict['max_level']})"]
    lines += [f"  fail  {rule['number']} {rule['name']}: {rule['reason']}"
              for rule in verdict["rules"] if not rule["passed"]]
    passed = [rule for rule in verdict["rules"] if rule["passed"]]
    if passed:
        lines.append(f"  pass  {rule_names(passed)}")
    if verdict["answer"] == "allowed":
        lines += [f"  {reason}" for reason in verdict["reasons"]]
    return [*lines, "", BY_HAND_NOTE]


def can_merge(arguments, repository, home_dir, source_root):
    verdict = MergeCheck(arguments, repository, home_dir, source_root).verdict()
    if arguments.json:
        print(json.dumps(verdict, indent=2))
    else:
        autonomy.print_text_lines(verdict_lines(verdict))
    return 0 if verdict["answer"] == "allowed" else 1


def print_undecided(error, as_json):
    reason = f"Could not decide: {autonomy.escape_untrusted_text(error)}"
    if as_json:
        autonomy.print_answer_as_json("ask", autonomy.MERGE_ACTION, None, [reason])
    else:
        print(reason)


# -- audit --------------------------------------------------------------------------------------


def render_audit(verdict):
    """The audit comment of contracts/review-proof.md."""
    passed = [rule for rule in verdict["rules"] if rule["passed"]]
    return (
        f"{AUDIT_MARKER}\n"
        f"**Merged by an agent in yolo mode.** Level {verdict['level']} "
        f"(max_level {verdict['max_level']}). Head {short_id(verdict['head_sha'])}, "
        f"base {short_id(verdict['base_sha'])}.\n"
        f"Review proof: {verdict['review_proof']}. Rules passed: {rule_names(passed)}.")


def merged_when_written(pull, written):
    """True when GitHub merged the pull request around the time its record was written. A later
    merge of a record that was left behind is somebody else's: the agent's merge was refused."""
    merged = datetime.fromisoformat(pull["merged_at"]).timestamp()
    return abs(merged - written) <= MERGE_TIME_WINDOW_SECONDS


def post_audit(repository, login, record, held, just_ran):
    """Comments on the pull request when the recorded merge happened, then drops the record; any
    other record is only dropped. Raises with the record still there; 2 when the record of a
    merge is no verdict, which is dropped too because it can never be handled."""
    number, head = record.stem.split("-")
    pull = read_pull_request(repository, number)
    if pull.get("merged") is not True or pull["head"]["sha"] != head:
        print(f"#{number} is not merged at {head}; removed its record.")
    elif not just_ran and not merged_when_written(pull, os.fstat(held.fileno()).st_mtime):
        print(f"#{number} was merged at another time than its record says, so not by that agent "
              "merge; removed its record.")
    else:
        comments = open_decisions_comment.read_comments(repository.api, number)
        if not open_decisions_comment.marked_comments(comments, login, AUDIT_MARKER):
            text = held.read()
            try:
                body = render_audit(json.loads(text.decode()))
            except (ValueError, KeyError, TypeError, AttributeError):
                record.unlink(missing_ok=True)
                report(f"Error: the merge record of #{number} is not readable as a verdict; "
                       "removed it, so this merge has no audit comment.")
                return 2
            print(f"Posted the audit comment on #{number}: "
                  f"{post_comment(repository, number, body)}")
    record.unlink(missing_ok=True)
    return 0


def audit_record(repository, login, record, just_ran):
    """Handles one record under an exclusive lock, so that two hooks never post twice. A record
    another process holds or has handled is left to it; the kernel frees the lock of a killed one."""
    import fcntl  # not on Windows, where this module must still load

    try:
        held = record.open("rb")
    except FileNotFoundError:
        return 0
    with held:
        try:
            fcntl.flock(held, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return 0
        if not record.exists():
            return 0
        return post_audit(repository, login, record, held, just_ran)


def audit(arguments, home_dir):
    """Handles every due record; 2 when one could not be handled."""
    _environment, _top, common_dir, problem = autonomy.build_git_environment(arguments.root,
                                                                             home_dir)
    if problem is not None or common_dir is None:
        raise CommandFailed(f"Cannot find the repository's Git folder: {problem or 'none'}")
    due = autonomy_merge_gate.due_records(common_dir, arguments.finished)
    if not due:
        return 0
    repository = read_repository(arguments.root, home_dir)
    login = open_decisions_comment.current_login()
    code = 0
    for record in due:
        try:
            just_ran = record.stem == arguments.finished
            code = audit_record(repository, login, record, just_ran) or code
        except Exception as error:  # one bad record must not stop the others
            report(f"Error: the merge record of #{record.stem.split('-')[0]} stays: {error}")
            code = 2
    return code


# -- the command line ---------------------------------------------------------------------------


def build_parser():
    parser = argparse.ArgumentParser(prog="autonomy_merge.py", description=__doc__.split("\n")[0])
    parser.add_argument("--root", required=True, type=Path, help="the top folder of the checkout")
    parser.add_argument("--commit", required=True, help="the default branch commit")
    parser.add_argument("--ref", required=True, help="the default branch as a full ref")
    commands = parser.add_subparsers(dest="command", required=True)
    check = commands.add_parser("can-merge", help="answer whether an agent may merge")
    check.add_argument("pr", type=int)
    check.add_argument("--json", action="store_true", help="print the verdict as JSON")
    record = commands.add_parser("record-review", help="post the proof of a review")
    record.add_argument("pr", type=int)
    sweep = commands.add_parser("audit", help="post the audit comment of merges that ran")
    sweep.add_argument("--finished", metavar="<pr>-<sha>", help="the merge that just ran")
    return parser


def main(argv=None, source_root=SOURCE_ROOT, home_dir=None):
    """Runs one command and returns its exit code. Test seams (the command line passes none):
    `source_root`, the default branch's copy, and `home_dir`."""
    arguments = build_parser().parse_args(argv)
    home_dir = home_dir or autonomy.home_dir_from_password_database()
    # In the person's checkout, not in this copy: people choose their gh account by folder.
    with gh_git.running_gh_in(arguments.root):
        return run_command(arguments, source_root, home_dir)


def run_command(arguments, source_root, home_dir):
    """Runs the parsed command; every failure becomes its exit code."""
    try:
        if arguments.command == "audit":
            return audit(arguments, home_dir)
        repository = read_repository(arguments.root, home_dir)
        if arguments.command == "can-merge":
            return can_merge(arguments, repository, home_dir, source_root)
        return record_review(arguments, repository)
    except CommandRefused as error:
        report(f"Refused: {error}")
        return 1
    except Exception as error:  # every failure is "could not decide", never a traceback
        if arguments.command == "can-merge":
            print_undecided(error, arguments.json)
        else:
            report(f"Error: {error}")
        return 2


def report(message):
    print(autonomy.escape_untrusted_text(message), file=sys.stderr)


if __name__ == "__main__":
    sys.exit(main())
