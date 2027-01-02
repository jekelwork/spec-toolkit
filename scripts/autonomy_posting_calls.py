"""Says which calls post a comment or a review in the person's name, and whether the project wants
an ask before one, for the autonomy hooks (research R12, FR-029).

The modules that read `gh` commands, requests to GitHub and MCP tools ask it about their call. What
it cannot see is a post from a script of the project or from code.

The hook loader runs it from the default branch's Git blob (autonomy.HOOK_MODULES), so it imports
only the standard library and autonomy.
"""

import re
import tomllib

import autonomy

COMMENT = "comment"
REVIEW = "review"
# The `gh` commands with a `comment` command of their own.
COMMENTED_ITEMS = ("issue", "pr", "discussion")
DELETES_A_COMMENT = re.compile(r"--delete(?:-last)?(?:=\S*)?")
# The option of `gh issue close` and its like that posts a comment; `gh pr close` has `-d` too.
CLOSING_COMMENT_OPTION = re.compile(r"--comment(?:=.*)?|-d?c.*", re.DOTALL)
COMMENTS_PATH = re.compile(r"(?:.*/)?comments(?:/[^/]+(?:/replies)?)?")
REVIEWS_PATH = re.compile(r"(?:.*/)?reviews(?:/[^/]+(?:/events)?)?")
# After `repos/<owner>/<name>/`: a file or a ref, which can have any name.
PATHS_WITH_FREE_NAMES = ("contents", "git")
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
POSTING_COMMAND_IN_TEXT = re.compile(
    r"\bgh\s+((?:issue|pr|discussion)\s+comment|pr\s+review)(?![\w-])"
)
CLOSING_COMMAND_IN_TEXT = re.compile(r"\bgh\s+((?:issue|pr)\s+(?:close|reopen))(?![\w-])")
CLOSING_COMMENT_IN_TEXT = re.compile(r"\s(?:--comment|-d?c)(?![\w-])")


def posting_words(what, way, changes=False):
    """Returns the words of an ask about a post of `what`, a comment or a review, made in the
    `way` named."""
    return f"{'changes' if changes else 'posts'} a {what} in the person's name ({way})"


def post_of_gh_command(command, subcommand, arguments):
    """Returns what `gh <command> <subcommand> <arguments>` posts, COMMENT or REVIEW, else None."""
    if arguments in (["--help"], ["-h"]):
        return None
    if subcommand == "comment" and command in COMMENTED_ITEMS:
        deletes = any(map(DELETES_A_COMMENT.fullmatch, arguments))
        return None if deletes else COMMENT
    if (command, subcommand) == ("pr", "review"):
        return REVIEW
    closes = command in ("issue", "pr") and subcommand in ("close", "reopen")
    if closes and any(map(CLOSING_COMMENT_OPTION.fullmatch, arguments)):
        return COMMENT
    return None


def post_of_api_request(method, path):
    """Returns what a `gh api` request with the writing `method` posts, COMMENT or REVIEW, else
    None. `path` has no host, query or slash around it."""
    segments = path.split("/")
    names_a_file_or_ref = segments[0] == "repos" and segments[3:4] and (
        segments[3] in PATHS_WITH_FREE_NAMES
    )
    if method == "DELETE" or names_a_file_or_ref:
        return None
    if COMMENTS_PATH.fullmatch(path):
        return COMMENT
    return REVIEW if REVIEWS_PATH.fullmatch(path) else None


def post_of_mutation(name):
    """Returns what the GraphQL mutation `name` posts, COMMENT or REVIEW, else None."""
    if name not in POSTING_MUTATIONS and not name.startswith(POSTING_MUTATION_PREFIXES):
        return None
    return COMMENT if "Comment" in name or "Thread" in name else REVIEW


def post_of_mcp_tool(name):
    """Returns what a GitHub or Git-capable MCP server's tool posts, COMMENT or REVIEW, else None.
    `name` is its name in snake case."""
    words = set(re.findall("[a-z]+", PULL_REQUEST_IN_NAME.sub("", name)))
    if words & NOT_POSTING_NAME_WORDS:
        return None
    if words & COMMENT_NAME_WORDS:
        return COMMENT
    return REVIEW if words & REVIEW_NAME_WORDS else None


def posting_commands_in(text):
    """Returns the `gh` commands that post and that `text`, which the splitter cannot parse,
    names, each once."""
    found = [match[1] for match in POSTING_COMMAND_IN_TEXT.finditer(text)]
    for part in re.split(r"[;&|\n]", text):
        closing = CLOSING_COMMAND_IN_TEXT.search(part)
        if closing and CLOSING_COMMENT_IN_TEXT.search(part, closing.end()):
            found.append(closing[1])
    return list(dict.fromkeys(f"gh {' '.join(command.split())}" for command in found))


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
