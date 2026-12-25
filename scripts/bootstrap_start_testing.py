"""A helper for the `bootstrap_start` tests (not a test module): a temporary Git repository and the
`gh` fake of `acme/widgets` (spec 022, T030).

`git` in these tests is real and runs through `gh_git.run_git`; every `gh` call is answered from
the state of a `StartGitHub`, which a test installs with `gh_git.using(gh=github)`.
"""

import atexit
import contextlib
import functools
import json
import os
from pathlib import Path
import shutil
import tempfile
from types import SimpleNamespace
from urllib.parse import unquote

import fake_github
import gh_git

REPOSITORY = fake_github.SETTINGS_REPO
SYNC_RUN_URL = f"https://github.com/{REPOSITORY}/actions/runs/4242"
MISSING_COMMIT_SHA = "f" * 40  # a commit no temporary repository holds
# The fields the `--jq` filter of the sync's issue listing keeps, besides `parent`.
_LISTED_ISSUE_FIELDS = ("number", "id", "node_id", "title", "body", "state", "state_reason",
                        "author", "author_association", "assignees", "labels")


class StartGitHub(fake_github.FakeGitHub):
    """The `gh` fake of `acme/widgets` with what the bootstrap reads and writes besides the
    settings: the login, the default branch, branch tips, issues, pull requests, a new board and
    the sync workflow's runs."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.repository_name = REPOSITORY  # what `gh repo view` answers, with the same branches
        self.default_branch = "main"  # `gh repo view --json defaultBranchRef`
        self.repo_view_reply = None  # that call's output instead of the default branch
        # What `gh auth status` prints after "Token scopes:"; None leaves the line out.
        self.token_scopes = "'gist', 'project', 'repo'"
        # The repository's pull requests with the fields `gh pr list/view --json` return.
        self.listed_pull_requests = []
        self.issue_create_reply = None  # `gh issue create`'s output instead of the issue's URL
        self.issue_listing_reply = None  # the REST issue listing's output instead of the issues
        self.next_project_number = 5
        self.project_create_reply = None  # `gh project create`'s output instead of the number
        self.branch_tips = {}  # branch name -> commit SHA on GitHub; a branch not listed is a 404
        self.open_pr_heads = {}  # branch name -> head SHA of its open pull request
        self.next_issue_number = 12
        self.sync_run_ids = []  # the sync workflow's runs, the dispatched one included
        # Answers of `run list` and `run view` given in turn, the last one repeating; each is the
        # output as text, or a value to send as JSON. Empty: `sync_run_ids` and `run_view`.
        self.run_listings = []
        self.run_views = []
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
        return (tuple(args[:2]) in (("project", "create"), ("auth", "status"), ("issue", "list"))
                or tuple(args) == ("api", "user", "--jq", ".login")
                or any(argument.startswith(route) for argument in args)
                or super().serves_settings_call(args))

    def refuse_calls_naming(self, text, stderr_text):
        """From now on, fail every call whose argv, joined with spaces, holds `text`."""
        self.fail_settings_call(lambda argv, body: text in " ".join(argv), stderr_text)

    def answer_settings_call(self, argv, body, cwd):
        """`gh`'s output for the calls of the bootstrap; every other call is the settings
        fake's."""
        args = argv[1:]
        branch_route = f"repos/{self.repository_name}/branches/"
        if args[:2] == ["repo", "view"]:
            return self._repo_view(args[-1])
        if args[:2] == ["auth", "status"]:
            return self._auth_status(args)
        if args == ["api", "user", "--jq", ".login"]:
            return f"{self.login}\n"
        if args[:2] == ["issue", "list"]:
            return self._open_issues()
        if (args[:2] == ["api", "--paginate"]
                and args[2] == f"repos/{self.repository_name}/branches"):
            return "".join(f"{branch}\n" for branch in self.branch_tips)
        if args[:2] == ["pr", "view"]:
            return self._view_pull_request(args)
        if args[:1] == ["api"] and args[1].startswith(branch_route):
            return self._branch_tip(unquote(args[1].removeprefix(branch_route)))
        contents_route = f"repos/{self.repository_name}/contents/"
        if args[:1] == ["api"] and args[-1].startswith(contents_route):
            return self._file_contents(args[-1].removeprefix(contents_route))
        issues_route = f"repos/{self.repository_name}/issues?state=all"
        if args[:2] == ["api", "--paginate"] and args[2].startswith(issues_route):
            return self._listed_issues()
        if args[:2] == ["project", "create"]:
            if self.project_create_reply is not None:
                return self.project_create_reply
            return json.dumps({"number": self.next_project_number})
        if args[:2] == ["pr", "list"] and "--head" not in args:
            return json.dumps([_json_fields(item, args) for item in self.listed_pull_requests])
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
            if self.run_listings:
                return _next_answer(self.run_listings)
            return json.dumps([{"databaseId": number} for number in self.sync_run_ids])
        if args[:2] == ["run", "view"]:
            if self.run_view_errors:
                raise self.run_view_errors.pop(0)
            if self.run_views:
                return _next_answer(self.run_views)
            return json.dumps(self.run_view)
        return super().answer_settings_call(argv, body, cwd)

    def _repo_view(self, field):
        """`gh repo view <repo> --json <field>`."""
        if field == "defaultBranchRef":
            if self.repo_view_reply is not None:
                return self.repo_view_reply
            return json.dumps({"defaultBranchRef": {"name": self.default_branch}})
        if field == "visibility":
            return json.dumps({"visibility": "PRIVATE" if self.private else "PUBLIC"})
        return json.dumps({"nameWithOwner": self.repository_name})

    def _auth_status(self, args):
        """The shape gh 2.x prints to stdout, with the line the scope check reads."""
        assert args[2:] == ["--active", "--hostname", "github.com"], args
        scopes = "" if self.token_scopes is None else f"  - Token scopes: {self.token_scopes}\n"
        return ("github.com\n  \u2713 Logged in to github.com account tester (keyring)\n"
                f"  - Active account: true\n{scopes}")

    def _open_issues(self):
        return json.dumps([
            {"number": issue["number"], "title": issue["title"], "body": issue["body"],
             "author": {"login": issue["author"]}}
            for issue in self.issues.values() if issue["state"] == "open"])

    def _listed_issues(self):
        """The REST issue listing after its `--jq` filter: one JSON object on each line."""
        if self.issue_listing_reply is not None:
            return self.issue_listing_reply
        return "".join(json.dumps(
            {name: issue[name] for name in _LISTED_ISSUE_FIELDS}
            | {"parent": self.parents.get(number)}) + "\n"
            for number, issue in self.issues.items())

    def _view_pull_request(self, args):
        item = next(item for item in self.listed_pull_requests
                    if str(item.get("number")) == args[2])
        return json.dumps(_json_fields(item, args))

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


def _json_fields(item, args):
    """The fields of `item` that the `--json` option of `args` asks for, like `gh`."""
    fields = args[args.index("--json") + 1].split(",")
    return {name: item[name] for name in fields if name in item}


def _next_answer(answers):
    """The first of `answers` as output text, consumed unless it is the last one."""
    answer = answers.pop(0) if len(answers) > 1 else answers[0]
    return answer if isinstance(answer, str) else json.dumps(answer)


class ScriptStandIn:
    """Stands in for `bootstrap_steps.subprocess`, which starts only the toolkit's `python3`
    scripts: every run gives the same streams and exit code, and `calls` records each argv."""

    def __init__(self, stdout="", stderr="", returncode=0):
        self.stdout, self.stderr, self.returncode = stdout, stderr, returncode
        self.calls = []
        self.before_run = None  # when set, called before each run is answered

    def run(self, argv, **_options):
        self.calls.append(tuple(argv))
        if self.before_run:
            self.before_run()
        return SimpleNamespace(returncode=self.returncode, stdout=self.stdout,
                               stderr=self.stderr)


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

    def side_commit(self):
        """A commit that the checked-out branch does not contain: made on a detached HEAD, after
        which the branch is checked out again. Its SHA."""
        branch = self.git("branch", "--show-current")
        self.git("switch", "--detach")
        sha = self.commit("someone else's work")
        self.git("switch", branch)
        return sha

    def commit_files(self, *paths):
        """Write `x` to each of `paths` and commit, so that a test can change tracked files."""
        for path in paths:
            self.write(path, "x")
        self.commit("tracked files")

    def snapshot(self):
        """The refs, HEAD, the index, the working tree, the local config and the refs of
        `origin`: equal before and after whatever wrote nothing."""
        origin_refs = self.git("for-each-ref", cwd=self.origin) if self.origin.exists() else None
        return (self.git("for-each-ref"), self.head(), self.git("symbolic-ref", "HEAD"),
                self.git("ls-files", "--stage"), self.git("status", "--porcelain"),
                self.git("config", "--local", "--list"), origin_refs)


@contextlib.contextmanager
def traced_git_commands():
    """Yield a list that, after the block, holds the arguments of every `git` command the block
    ran, as Git itself traced them (nothing is patched)."""
    commands = []
    with tempfile.TemporaryDirectory() as directory:
        trace = Path(directory) / "trace.json"
        previous = os.environ.get("GIT_TRACE2_EVENT")
        os.environ["GIT_TRACE2_EVENT"] = str(trace)
        try:
            yield commands
        finally:
            if previous is None:
                del os.environ["GIT_TRACE2_EVENT"]
            else:
                os.environ["GIT_TRACE2_EVENT"] = previous
        lines = trace.read_text().splitlines() if trace.exists() else []
        events = (json.loads(line) for line in lines)
        commands.extend(tuple(event["argv"][1:]) for event in events if event["event"] == "start")


@functools.cache
def direct_git_path():
    """`PATH` with the real `git` first. On macOS `/usr/bin/git` is a shim that looks the real
    program up on every call, which more than doubles the time of a `git` command; Git's own
    exec path holds the real one."""
    path = os.environ.get("PATH", os.defpath)
    exec_path = gh_git.run_git("--exec-path", cwd=tempfile.gettempdir()).stdout.strip()
    return f"{exec_path}{os.pathsep}{path}"


# No automatic maintenance: it starts one more process after every commit and push.
_QUIET_CONFIG = (("gc.auto", "0"), ("maintenance.auto", "false"))


@functools.cache
def _template_directory(with_origin, committed_files, branch):
    """A repository built once per test process for each set of arguments (see
    `make_start_repository`, which copies it)."""
    directory = Path(tempfile.mkdtemp())
    atexit.register(shutil.rmtree, directory, True)
    repository = StartRepository(directory)
    repository.git("init", "--template=", "--initial-branch=main", str(repository.root),
                   cwd=directory)
    for key, value in (("user.name", "Test"), ("user.email", "test@example.invalid"),
                       ("commit.gpgsign", "false"), ("core.hooksPath", os.devnull),
                       *_QUIET_CONFIG):
        repository.git("config", key, value)
    (repository.root / ".git" / "info").mkdir(exist_ok=True)  # `--template=` leaves it out
    repository.write("README.md", "widgets\n")
    repository.commit("initial")
    if with_origin:
        repository.git("init", "--template=", "--bare", "--initial-branch=main",
                       str(repository.origin), cwd=directory)
        for key, value in (*_QUIET_CONFIG, ("receive.autogc", "false")):
            repository.git("config", key, value, cwd=repository.origin)
        # relative, so that a copy of the directory pushes to its own origin
        repository.git("remote", "add", "origin", "../origin.git")
        repository.git("push", "-u", "origin", "main")
        repository.git("remote", "set-head", "origin", "--auto")
    if committed_files:
        for name in committed_files:
            repository.write(name, "x")
        repository.commit("bootstrap files")
        if with_origin:
            repository.git("push", "origin", "main")
    if branch:
        repository.git("switch", "-c", branch)
    return directory


def make_start_repository(test, *, with_origin=False, committed_files=(), branch=None):
    """A fresh `StartRepository`, removed when `test` ends. `committed_files` (a tuple of paths,
    each holding `x`) are committed on `main`, and pushed when there is an `origin`; then
    `branch` is made and checked out."""
    directory = Path(tempfile.mkdtemp())
    test.addCleanup(shutil.rmtree, directory, True)
    shutil.copytree(_template_directory(with_origin, committed_files, branch), directory,
                    symlinks=True, dirs_exist_ok=True)
    return StartRepository(directory)
