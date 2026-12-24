"""A helper for the `bootstrap_start` tests (not a test module): a temporary Git repository and the
`gh` fake of `acme/widgets` (spec 022, T030).

`git` in these tests is real and runs through `gh_git.run_git`; every `gh` call is answered from
the state of a `StartGitHub`, which a test installs with `gh_git.using(gh=github)`.
"""

import atexit
import functools
import json
import os
from pathlib import Path
import shutil
import tempfile
from urllib.parse import unquote

import fake_github
import gh_git

REPOSITORY = fake_github.SETTINGS_REPO
SYNC_RUN_URL = f"https://github.com/{REPOSITORY}/actions/runs/4242"


class StartGitHub(fake_github.FakeGitHub):
    """The `gh` fake of `acme/widgets` with what `start` reads and writes besides the settings:
    branch tips, open pull requests, the bootstrap issue, a new board and the sync workflow's
    runs."""

    def __init__(self):
        super().__init__()
        self.repository_name = REPOSITORY  # what `gh repo view` answers, with the same branches
        self.issue_create_reply = None  # `gh issue create`'s output instead of the issue's URL
        self.next_project_number = 5
        self.branch_tips = {}  # branch name -> commit SHA on GitHub; a branch not listed is a 404
        self.open_pr_heads = {}  # branch name -> head SHA of its open pull request
        self.next_issue_number = 12
        self.sync_run_ids = []  # the sync workflow's runs, the dispatched one included
        self.run_view = {"status": "completed", "conclusion": "success", "url": SYNC_RUN_URL}
        self.run_view_errors = []  # raised by the next `run view` calls, one each, first first
        self.pr_create_reply = f"https://github.com/{REPOSITORY}/pull/9\n"  # `pr create`'s output

    def gh_calls(self, *prefix):
        """The arguments (without the leading `gh`) of every recorded call that starts with
        `prefix`, in call order, whichever way the call came in."""
        calls = (tuple(call[1:]) if call[0] == "gh" else tuple(call) for call in self.calls)
        return [call for call in calls if call[:len(prefix)] == prefix]

    def serves_settings_call(self, args):
        route = f"repos/{self.repository_name}/"
        return (any(argument.startswith(route) for argument in args)
                or super().serves_settings_call(args))

    def answer_settings_call(self, argv, body, cwd):
        """`gh`'s output for the calls of `start`; every other call is the settings fake's."""
        args = argv[1:]
        branch_route = f"repos/{self.repository_name}/branches/"
        if args[:2] == ["repo", "view"]:
            return json.dumps({"nameWithOwner": self.repository_name})
        if args[:1] == ["api"] and args[1].startswith(branch_route):
            return self._branch_tip(unquote(args[1].removeprefix(branch_route)))
        contents_route = f"repos/{self.repository_name}/contents/"
        if args[:1] == ["api"] and args[-1].startswith(contents_route):
            return self._file_contents(args[-1].removeprefix(contents_route))
        if args[:2] == ["project", "create"]:
            return json.dumps({"number": self.next_project_number})
        if args[:2] == ["pr", "list"]:
            head = self.open_pr_heads.get(args[args.index("--head") + 1])
            return json.dumps([{"headRefOid": head}] if head else [])
        if args[:2] == ["pr", "create"]:
            return self.pr_create_reply
        if args[:2] == ["issue", "create"]:
            return self._create_issue(args)
        if args[:2] == ["issue", "develop"]:
            return self._develop_issue(args, cwd)
        if args[:2] == ["workflow", "run"]:
            self.sync_run_ids.append(4242)
            return ""
        if args[:2] == ["run", "list"]:
            return json.dumps([{"databaseId": number} for number in self.sync_run_ids])
        if args[:2] == ["run", "view"]:
            if self.run_view_errors:
                raise self.run_view_errors.pop(0)
            return json.dumps(self.run_view)
        return super().answer_settings_call(argv, body, cwd)

    def _branch_tip(self, branch):
        if branch not in self.branch_tips:
            raise fake_github.scripted_command_error("gh: Not Found (HTTP 404)")
        return f"{self.branch_tips[branch]}\n"

    def _file_contents(self, path_and_ref):
        """The text of `self.files[(branch, path)]`; a file not listed there is a 404."""
        path, _, ref = path_and_ref.partition("?ref=")
        if (unquote(ref), path) not in self.files:
            raise fake_github.scripted_command_error("gh: Not Found (HTTP 404)")
        return self.files[(unquote(ref), path)]

    def _create_issue(self, args):
        if self.issue_create_reply is not None:
            return self.issue_create_reply
        number = self.next_issue_number
        self.next_issue_number += 1
        self.add_issue(number, args[args.index("--body") + 1],
                       title=args[args.index("--title") + 1])
        return f"https://github.com/{REPOSITORY}/issues/{number}\n"

    def _develop_issue(self, args, cwd):
        """Link the branch to the issue and, with `--checkout`, make and check it out in `cwd`."""
        name = args[args.index("--name") + 1]
        self.linked_branches.setdefault(int(args[2]), []).append(name)
        if "--checkout" in args:
            gh_git.run_git("switch", "-c", name, cwd=cwd)
        return f"github.com/{REPOSITORY}/tree/{name}\n"


class StartRepository:
    """A temporary Git repository on `main` with one commit, and `origin` when it has one: a bare
    repository beside it, with `origin/main` and `origin/HEAD` set."""

    def __init__(self, directory):
        self.root = Path(directory) / "clone"
        self.origin = Path(directory) / "origin.git"

    def git(self, *args, cwd=None):
        """The stripped stdout of `git` run in the repository (or in `cwd`)."""
        return gh_git.run_git(*args, cwd=cwd or self.root).stdout.strip()

    def write(self, path, text):
        """Write `text` to `path`, relative to the repository root, making its folders."""
        target = self.root / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text)

    def commit(self, message):
        """Commit everything, also when nothing changed; the new commit's SHA."""
        self.git("add", "-A")
        self.git("commit", "--allow-empty", "-m", message)
        return self.head()

    def head(self):
        """The SHA of the checked-out commit."""
        return self.git("rev-parse", "HEAD")

    def snapshot(self):
        """The refs, HEAD, the index, the working tree and the refs of `origin`: equal before and
        after whatever wrote nothing."""
        origin_refs = self.git("for-each-ref", cwd=self.origin) if self.origin.exists() else None
        return (self.git("for-each-ref"), self.head(), self.git("symbolic-ref", "HEAD"),
                self.git("ls-files", "--stage"), self.git("status", "--porcelain"), origin_refs)

    def command_runner(self, github):
        """An `Env.run` over this repository: real `git`, and `gh` answered by `github`."""
        def run_in_repository(argv, cwd=None):
            program, *args = argv
            if program == "gh":
                return github(argv, cwd=cwd)
            if program == "git":
                return gh_git.run_git(*args, cwd=cwd or self.root).stdout
            raise AssertionError(f"unexpected command {argv}")
        return run_in_repository


@functools.cache
def _template_directory(with_origin):
    """A repository built once per test process; `make_start_repository` copies it."""
    directory = Path(tempfile.mkdtemp())
    atexit.register(shutil.rmtree, directory, True)
    repository = StartRepository(directory)
    repository.git("init", "--initial-branch=main", str(repository.root), cwd=directory)
    for key, value in (("user.name", "Test"), ("user.email", "test@example.invalid"),
                       ("commit.gpgsign", "false"), ("core.hooksPath", os.devnull)):
        repository.git("config", key, value)
    repository.write("README.md", "widgets\n")
    repository.commit("initial")
    if with_origin:
        repository.git("init", "--bare", "--initial-branch=main", str(repository.origin),
                       cwd=directory)
        # relative, so that a copy of the directory pushes to its own origin
        repository.git("remote", "add", "origin", "../origin.git")
        repository.git("push", "-u", "origin", "main")
        repository.git("remote", "set-head", "origin", "--auto")
    return directory


def make_start_repository(test, *, with_origin=False):
    """A fresh `StartRepository`, removed when `test` ends."""
    directory = Path(tempfile.mkdtemp())
    test.addCleanup(shutil.rmtree, directory, True)
    shutil.copytree(_template_directory(with_origin), directory, symlinks=True,
                    dirs_exist_ok=True)
    return StartRepository(directory)
