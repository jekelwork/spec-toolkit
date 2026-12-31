"""The merge gate of the autonomy hooks (spec 021 Phase 3, research R2 and R10).

It starts the merge script, scripts/autonomy_merge.py, from a copy of the default branch, and
decides the pinned merge: the only `gh pr merge` the merge hook lets through in yolo.

The hook loader runs it from the default branch's Git blob (autonomy.HOOK_MODULES), so it imports
only the standard library and autonomy, and starts git only through autonomy.run_git.
"""

import contextlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tarfile
import tempfile
import time

import autonomy

MERGE_SCRIPT_PATH = "scripts/autonomy_merge.py"
# What the copy of the default branch holds: the code, its settings and the reviewer's definition.
COPIED_PATHS = ("scripts", autonomy.CONTEXT_FILE, "agent-definitions")
# The merge records: `<git common dir>/autonomy/<pr>-<head>.json`, shared by every worktree.
RECORD_FOLDER = "autonomy"
RECORD_NAME = re.compile(r"[0-9]{1,9}-[0-9a-f]{40}")
# A younger record may belong to a merge another session is still running.
LEFT_BEHIND_SECONDS = 10 * 60
# The whole command text of the one merge the hook can let through (research R10).
PINNED_MERGE = re.compile(
    r"gh pr merge ([1-9][0-9]*) --repo ([A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+) --merge "
    r"--match-head-commit ([0-9a-f]{40})"
)
PINNED_MERGE_FORM = (
    "`gh pr merge <number> --repo <owner>/<name> --merge --match-head-commit <40-hex head>`"
)

# Variables that choose a repository or its objects, or set configuration (research R2), and
# GH_REPO, which would point gh at another repository.
DROPPED_VARIABLES = frozenset(
    ("GIT_DIR", "GIT_WORK_TREE", "GIT_COMMON_DIR", "GIT_INDEX_FILE", "GIT_OBJECT_DIRECTORY",
     "GIT_ALTERNATE_OBJECT_DIRECTORIES", "GIT_NAMESPACE", "GIT_CONFIG_PARAMETERS",
     "GIT_CONFIG_COUNT", "GH_REPO")
)
DROPPED_PREFIXES = ("GIT_CONFIG_KEY_", "GIT_CONFIG_VALUE_")


def clean_environment(root):
    """Returns the environment of autonomy's own Git reads in `root`."""
    return autonomy.build_git_environment(root, autonomy.home_dir_from_password_database())[0]


def person_git_environment(root):
    """Returns the person's environment for what talks to the network: the fetch and gh.

    SSH keys, proxies and credential helpers keep working; what would choose another repository
    or set configuration is dropped, and PATH holds nothing from the project.
    """
    environment = {
        name: value
        for name, value in os.environ.items()
        if name not in DROPPED_VARIABLES and not name.startswith(DROPPED_PREFIXES)
    }
    environment["PATH"] = clean_environment(root)["PATH"]
    environment["GIT_TERMINAL_PROMPT"] = "0"
    return environment


class MergeScriptError(Exception):
    """The default branch's merge script could not be run or did not answer."""


def git_output(root, arguments, environment):
    """Returns the output of a git command in `root`; a failure raises MergeScriptError."""
    result = autonomy.run_git(root, arguments, environment)
    if result.returncode != 0:
        command = " ".join(arguments[:3])
        raise MergeScriptError(f"git {command} failed: {result.stderr.strip()}")
    return result.stdout


def resolve_default_branch(root, environment):
    """Returns (ref, commit) of the fetched default branch, as the ceiling is read."""
    common_dir = autonomy.find_common_dir(root, environment)
    ref, commit, undecided = autonomy.resolve_ceiling_commit(root, environment, common_dir)
    if undecided is not None:
        cause = undecided.messages[0].removeprefix("Could not decide: ")
        raise MergeScriptError(f"No default branch to run: {cause}")
    return ref, commit


def fetch_default_branch(root, environment, person_environment):
    ref, outside_target = autonomy.default_branch_ref(root, environment)
    if ref is None:
        raise MergeScriptError(f"refs/remotes/origin/HEAD points outside origin: {outside_target}")
    branch = ref.removeprefix(autonomy.REMOTE_REFS_PREFIX)
    # The full ref: a bare name would take a tag of that name first and leave the branch as it was.
    arguments = ["fetch", "origin", f"refs/heads/{branch}", "--no-recurse-submodules"]
    git_output(root, arguments, person_environment)


def extract_default_branch(root, commit, environment, folder):
    """Unpacks the regular files of COPIED_PATHS at `commit` into `folder`/copy and returns it."""
    listed = git_output(root, ["ls-tree", "--name-only", commit, "--", *COPIED_PATHS], environment)
    archive_file = Path(folder) / "default-branch.tar"
    arguments = ["archive", "--format=tar", f"--output={archive_file}", commit, "--"]
    git_output(root, [*arguments, *listed.splitlines()], environment)
    copy = Path(folder) / "copy"
    with tarfile.open(archive_file) as archive:
        for member in archive:
            if member.isfile():
                file = copy / member.name
                file.parent.mkdir(parents=True, exist_ok=True)
                file.write_bytes(archive.extractfile(member).read())
    return copy


@contextlib.contextmanager
def stopping_one_second_early():
    """Moves the hook's deadline, when set, one second earlier, which leaves time to answer."""
    deadline = autonomy.GIT_DEADLINE_MONOTONIC
    if deadline is not None:
        autonomy.GIT_DEADLINE_MONOTONIC = deadline - 1
    try:
        yield
    finally:
        autonomy.GIT_DEADLINE_MONOTONIC = deadline


def start_copy(copy, arguments, input_text, environment):
    deadline = autonomy.GIT_DEADLINE_MONOTONIC
    result = subprocess.run(
        [sys.executable, "-I", "-X", "utf8", str(copy / MERGE_SCRIPT_PATH), *arguments],
        input=input_text.encode(),
        capture_output=True,
        env=environment,
        cwd=copy,
        check=False,
        timeout=None if deadline is None else max(deadline - time.monotonic(), 0.01),
    )
    output, errors = (stream.decode(errors="replace") for stream in (result.stdout, result.stderr))
    return subprocess.CompletedProcess(result.args, result.returncode, output, errors)


def run_merge_script(root, arguments, input_text="", fetch=False, commit=None, ref=None):
    """Runs autonomy_merge.py with `arguments` from a copy of the default branch.

    `root` is the top folder of the person's checkout. With `fetch` the default branch is fetched
    first and its new tip is run; else `commit` of `ref`, resolved here when not given. Returns
    the finished process; raises MergeScriptError when it could not be run.
    """
    try:
        with stopping_one_second_early():
            environment = clean_environment(root)
            person_environment = person_git_environment(root)
            if fetch:
                fetch_default_branch(root, environment, person_environment)
            if fetch or commit is None:
                ref, commit = resolve_default_branch(root, environment)
            with tempfile.TemporaryDirectory() as folder:
                copy = extract_default_branch(root, commit, environment, folder)
                command_line = ["--root", str(root), "--commit", commit, "--ref", ref, *arguments]
                return start_copy(copy, command_line, input_text, person_environment)
    except subprocess.TimeoutExpired:
        raise MergeScriptError("no answer before the hook's deadline") from None


def find_record_common_dir(root):
    common_dir = autonomy.find_common_dir(root, clean_environment(root))
    if common_dir is None:
        raise MergeScriptError("cannot find the common Git folder")
    return common_dir


def merge_record_path(root, number, head):
    """Returns the path of the merge record of pull request `number` at `head`."""
    return find_record_common_dir(root) / RECORD_FOLDER / f"{number}-{head}.json"


def due_records(common_dir, finished=None):
    """Returns the sorted merge records `audit` handles now: the `finished` one, `<pr>-<head>`,
    and those left behind."""
    now = time.time()
    return sorted(
        record
        for record in (common_dir / RECORD_FOLDER).glob("*.json")
        if RECORD_NAME.fullmatch(record.stem)
        and (record.stem == finished or now - record.stat().st_mtime > LEFT_BEHIND_SECONDS)
    )


def is_verdict_for(verdict, number, repository, head):
    """True when `verdict` is about this pull request, repository and head commit."""
    return (
        verdict["pr"] == int(number)
        and verdict["repository"].lower() == repository.lower()
        and verdict["head_sha"] == head
    )


def describe_refusal(verdict):
    """Returns the failed rules of a verdict, or its reasons when it has no rules."""
    failed = [
        f"{rule['number']} {rule['name']}: {rule['reason']}"
        for rule in verdict.get("rules", [])
        if not rule["passed"]
    ]
    return "; ".join(failed or verdict["reasons"])


def merge_refusal(root, command):
    """Returns why the merge `command` asks, or None when it may run.

    It may run only as the pinned merge, when `can-merge`, run here and now, allows exactly this
    pull request, repository and head; the verdict is then written as the merge record. Never
    raises: a timeout or a verdict that cannot be read asks.
    """
    pinned = PINNED_MERGE.fullmatch(command or "")
    if pinned is None:
        return f"only {PINNED_MERGE_FORM}, alone in the command, can merge in yolo"
    number, repository, head = pinned.groups()
    result = None
    try:
        # An earlier allowed merge that GitHub refused must not count for this one.
        record = merge_record_path(root, number, head)
        record.unlink(missing_ok=True)
        result = run_merge_script(root, ["can-merge", number, "--json"], fetch=True)
        verdict = json.loads(result.stdout)
        if result.returncode != 0 or verdict["answer"] != "allowed":
            cause = describe_refusal(verdict)
        elif not is_verdict_for(verdict, number, repository, head):
            cause = "it allowed another merge than this command"
        else:
            record.parent.mkdir(exist_ok=True)
            record.write_text(json.dumps(verdict), encoding="utf-8")
            return None
        return f"can-merge refused: {cause}"
    except Exception as error:
        printed = result.stderr.strip().splitlines()[-1:] if result else []
        return " ".join([f"can-merge gave no usable verdict: {error}", *printed])


def run_audit(root, command, commit, ref):
    """Runs `audit` after a tool call when a record is due, finishing the record of `command`
    when it was the pinned merge; any other record is only swept."""
    pinned = PINNED_MERGE.fullmatch(command or "")
    finished = f"{pinned[1]}-{pinned[3]}" if pinned else None
    due = due_records(find_record_common_dir(root), finished)
    if not due:
        return
    finishes = any(record.stem == finished for record in due)
    arguments = ["audit", "--finished", finished] if finishes else ["audit"]
    run_merge_script(root, arguments, commit=commit, ref=ref)


def run_by_hand(root, arguments, commit, ref):
    """Runs `record-review`, `can-merge` or `audit` for autonomy.py and passes the streams
    through; returns the exit code."""
    input_text = sys.stdin.read() if arguments[0] == "record-review" else ""
    fetch = arguments[0] == "can-merge"
    result = run_merge_script(root, arguments, input_text, fetch, commit, ref)
    sys.stdout.write(result.stdout)
    sys.stderr.write(result.stderr)
    return result.returncode if result.returncode >= 0 else 2
