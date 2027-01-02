"""Says which calls post a comment or a review in the person's name, and whether the project wants
an ask before one, for the autonomy hooks (research R12, FR-029).

The modules that read `gh` commands, requests to GitHub and MCP tools ask it about their call. What
it cannot see is a post from a script of the project or from code.

The hook loader runs it from the default branch's Git blob (autonomy.HOOK_MODULES), so it imports
only the standard library and autonomy.
"""

import re
import tomllib
from typing import NamedTuple

import autonomy

COMMENT = "comment"
REVIEW = "review"
# The `gh` commands with a `comment` command of their own.
COMMENTED_ITEMS = ("issue", "pr", "discussion")
# The options of `gh <item> comment` that delete a comment or change one.
DELETING_OPTION = re.compile(r"--delete(?:-last)?(?:=(?:true|1))?")
EDITING_OPTION = re.compile(r"--edit(?:-last)?(?:=(?:true|1))?")
# The option of `gh issue close` and its like that posts a comment; `gh pr close` has `-d` too.
CLOSING_COMMENT_OPTION = re.compile(r"--comment(?:=.*)?|-d?c.*", re.DOTALL)
COMMENTS_PATH = re.compile(r"(?:.*/)?comments(?:/[^/]+(?:/replies)?)?")
REVIEWS_PATH = re.compile(r"(?:.*/)?reviews(?:/[^/]+(?:/events)?)?")
# A path below `repos/<owner>/<name>/` that can hold comments and reviews. Elsewhere, such as in a
# file, a ref or a setting, they are only names, and so they are after a part that a variable
# holds. One variable can hold the owner and the name.
PATH_WITH_POSTS = re.compile(
    r"repos/(?:[^/]+/[^/]+|[^/$]*\$[^/]*)/(?:issues|pulls|commits|comments)(?:/.*)?", re.DOTALL
)
COMMAND_IN_PATH = re.compile(r"\$\([^()]*\)|`[^`]*`")
CHANGING_METHODS = ("PUT", "PATCH")
POSTING_MUTATIONS = frozenset(
    ("addComment", "updateIssueComment", "addDiscussionComment", "updateDiscussionComment",
     "submitPullRequestReview")
)
POSTING_MUTATION_PREFIXES = ("addPullRequestReview", "updatePullRequestReview")
# The words in an MCP tool's name that say what it posts, and those of a tool that posts nothing.
COMMENT_NAME_WORDS = frozenset(("comment", "comments", "reply", "replies"))
REVIEW_NAME_WORDS = frozenset(("review", "reviews"))
NOT_POSTING_NAME_WORDS = frozenset(
    ("get", "list", "read", "search", "find", "view", "show", "delete", "remove", "dismiss",
     "resolve", "unresolve", "request", "requests")
)
PULL_REQUEST_IN_NAME = re.compile(r"(?:pull|merge)_?requests?")
# What to look for in a text the splitter cannot parse.
REPOSITORY_OPTION = r"(?:\s+(?:-R|--repo)(?:\s+|=)\S+)?"
COMMAND_IN_TEXT = re.compile(
    rf"\bgh{REPOSITORY_OPTION}\s+(issue|pr|discussion){REPOSITORY_OPTION}"
    r"\s+(comment|review|close|reopen)(?![\w-])"
)
CLOSING_COMMENT_IN_TEXT = re.compile(r"\s(?:--comment|-d?c)(?![\w-])")


class Post(NamedTuple):
    """What a call posts: a COMMENT or a REVIEW, a new one or a change of one that is there."""

    what: str
    is_change: bool = False


def posting_words(post, way):
    """Returns the words of an ask about a `post` made in the `way` named."""
    return f"{'changes' if post.is_change else 'posts'} a {post.what} in the person's name ({way})"


def shows_help(arguments):
    """True when a `gh` command with these `arguments` only prints its help. After an option the
    word can be that option's value."""
    return any(
        word in ("--help", "-h") and not previous.startswith("-")
        for previous, word in zip(["", *arguments], arguments)
    )


def post_of_gh_command(command, subcommand, arguments):
    """Returns the Post that `gh <command> <subcommand> <arguments>` makes, else None."""
    if shows_help(arguments):
        return None
    if subcommand == "comment" and command in COMMENTED_ITEMS:
        if any(map(DELETING_OPTION.fullmatch, arguments)):
            return None
        return Post(COMMENT, any(map(EDITING_OPTION.fullmatch, arguments)))
    if (command, subcommand) == ("pr", "review"):
        return Post(REVIEW)
    closes = command in ("issue", "pr") and subcommand in ("close", "reopen")
    if closes and any(map(CLOSING_COMMENT_OPTION.fullmatch, arguments)):
        return Post(COMMENT)
    return None


def post_of_api_request(method, path):
    """Returns the Post that a `gh api` request with the writing `method` makes, else None. `path`
    has no host, query or slash around it."""
    # A command of the shell can hold slashes, and fills in a part like a variable.
    path = COMMAND_IN_PATH.sub("$", path)
    if method == "DELETE" or path.startswith("repos/") and not PATH_WITH_POSTS.fullmatch(path):
        return None
    is_change = method in CHANGING_METHODS
    if COMMENTS_PATH.fullmatch(path):
        return Post(COMMENT, is_change)
    return Post(REVIEW, is_change) if REVIEWS_PATH.fullmatch(path) else None


def post_of_mutation(name):
    """Returns the Post that the GraphQL mutation `name` makes, else None."""
    if name not in POSTING_MUTATIONS and not name.startswith(POSTING_MUTATION_PREFIXES):
        return None
    what = COMMENT if "Comment" in name or "Thread" in name else REVIEW
    return Post(what, name.startswith("update"))


def post_of_mcp_tool(name):
    """Returns the Post that a GitHub or Git-capable MCP server's tool makes, else None. `name` is
    its name in snake case."""
    words = set(re.findall("[a-z]+", PULL_REQUEST_IN_NAME.sub("", name)))
    if words & NOT_POSTING_NAME_WORDS:
        return None
    is_change = name.startswith(("update", "edit"))
    if words & COMMENT_NAME_WORDS:
        return Post(COMMENT, is_change)
    return Post(REVIEW, is_change) if words & REVIEW_NAME_WORDS else None


def posting_commands_in(text):
    """Returns the `gh` commands that post and that `text`, which the splitter cannot parse,
    names, each once."""
    found = {}
    # A command can go on after a `\\` at the end of a line.
    for part in re.split(r"[;&|\n]", text.replace("\\\n", " ")):
        # Worked out once: looking again after every command would take quadratic time.
        options = [match.start() for match in CLOSING_COMMENT_IN_TEXT.finditer(part)]
        last_option = options[-1] if options else -1
        for match in COMMAND_IN_TEXT.finditer(part):
            command, subcommand = match.groups()
            if subcommand in ("close", "reopen"):
                posts = command != "discussion" and last_option >= match.end()
            else:
                # Only a pull request has reviews.
                posts = subcommand == "comment" or command == "pr"
            if posts:
                found[f"gh {command} {subcommand}"] = None
    return list(found)


def asks_before_posting(project_root, commit):
    """True unless `[autonomy] ask_before_posting` is the TOML boolean false.

    It is read from project-context.toml at `commit`, the one the hooks run from, never from the
    working copy. A file the hooks cannot read, and any other value, keeps the ask.
    """
    home_dir = autonomy.home_dir_from_password_database()
    environment, _top, _common, problem = autonomy.build_git_environment(project_root, home_dir)
    if problem is not None:
        return True
    shown = autonomy.run_git(
        project_root, ["cat-file", "blob", f"{commit}:{autonomy.CONTEXT_FILE}"], environment
    )
    if shown.returncode != 0:
        return True
    try:
        section = tomllib.loads(shown.stdout).get("autonomy")
    except tomllib.TOMLDecodeError:
        return True
    # `0` equals false in Python, so only the boolean itself counts.
    return not (isinstance(section, dict) and section.get("ask_before_posting") is False)
