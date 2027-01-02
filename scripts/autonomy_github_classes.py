"""Gives `gh` commands and requests to GitHub their classes for the autonomy hooks (research R4).

The hook loader runs it from the default branch's Git blob (autonomy.HOOK_MODULES), so it imports
only the standard library, autonomy_shell_words, autonomy_call_notes and autonomy_harmless_calls.
"""

import json
import re

from autonomy_call_notes import (
    CALL_NOTES,
    COMMIT_CLASS,
    MERGE_CLASS,
    PULL_REQUEST_CLASS,
    PUSH_CLASS,
    UNCLASSIFIED_CLASS,
    local_control,
)
from autonomy_harmless_calls import HARMLESS_CLASS, renders_markdown
from autonomy_shell_words import has_dynamic_part

GH_COMMANDS = frozenset(
    """agent-task alias api attestation auth browse cache codespace completion config copilot
    extension gist gpg-key help issue label org pr preview project release repo ruleset run
    search secret ssh-key status variable version workflow""".split()
)
# `gh` commands that write its own settings, a local control.
GH_SETTINGS_COMMANDS = frozenset(
    (
        ("alias", "delete"),
        ("alias", "import"),
        ("alias", "set"),
        ("auth", "login"),
        ("auth", "logout"),
        ("auth", "refresh"),
        ("auth", "setup-git"),
        ("auth", "switch"),
        ("config", "set"),
    )
)
# `gh` commands that change something on GitHub in a way no class describes, or show a secret.
GH_UNCLASSIFIED_COMMANDS = frozenset(
    (
        ("agent-task", "create"),
        ("auth", "token"),
        ("pr", "update-branch"),
        ("release", "create"),
        ("release", "new"),
        ("repo", "sync"),
    )
)
GH_ASSIGNEE_OPTIONS = ("-a", "--assignee", "--add-assignee")
GH_API_OPTIONS_WITH_VALUE = frozenset(
    ("-X", "--method", "-f", "--raw-field", "-F", "--field", "--input", "-H", "--header", "-q",
     "--jq", "-t", "--template", "--hostname", "-p", "--preview", "--cache")
)
GH_API_FLAGS = frozenset(
    ("-i", "--include", "--paginate", "--silent", "--slurp", "--verbose")
)
GH_API_FIELD_OPTIONS = frozenset(("-f", "--raw-field", "-F", "--field"))
READ_METHODS = frozenset(("GET", "HEAD"))
WRITE_METHODS = frozenset(("POST", "PUT", "PATCH", "DELETE"))
GRAPHQL_MERGE_MUTATIONS = ("mergePullRequest", "enablePullRequestAutoMerge")
GITHUB_TOKEN_MARKS = ("GH_TOKEN", "GITHUB_TOKEN", "ghp_", "gho_", "ghu_", "ghs_", "github_pat_",
                      "gh auth token")
# Short curl options, possibly bundled: `-n` reads .netrc, `-K` a file of options.
CURL_NETRC_FLAG = re.compile(r"-[A-Za-z]*n[A-Za-z]*")
CURL_CONFIG_FLAG = re.compile(r"-[A-Za-z]*K.*")
# `http` and `xh` send a `name=value` argument in the body of a POST.
ITEM_HTTP_CLIENTS = frozenset(("http", "https", "xh"))
HTTP_CLIENTS = frozenset(("curl", "wget")) | ITEM_HTTP_CLIENTS
HTTP_BODY_ITEM = re.compile(r"[A-Za-z_][A-Za-z0-9_.-]*:?=.*", re.DOTALL)
# Options that send a body or a login, short ones also bundled after plain flags.
HTTP_WRITE_OPTION = re.compile(
    r"--(?:data|json|form|upload-file|post-data|post-file|body-data|body-file|oauth2-bearer).*"
    r"|--user(?:=.*)?"
    r"|-[sSfLkvinNgqOIJ]*(?:X(?!GET|HEAD).+|[duFT].*)",
    re.DOTALL,
)


def changes_remotes(command, subcommand, arguments):
    """True for a `gh repo` command that changes the clone's remotes or which one gh uses."""
    if command != "repo":
        return False
    if subcommand == "set-default":
        return not {"-v", "--view"} & set(arguments)
    return subcommand == "fork" and bool({"--remote", "--remote=true"} & set(arguments))


class GithubClassifier:
    """Classifies the `gh` commands and HTTP requests of one tool call for `classifier`, which
    collects them."""

    def __init__(self, classifier):
        self.classifier = classifier

    def ask_as_unclassified(self):
        self.classifier.ask_as_unclassified()

    def add_class(self, class_name):
        self.classifier.classes.add(class_name)

    def classify_gh(self, invocation, arguments):
        words = []
        index = 0
        # The command words, past `-R owner/name` wherever it stands before them.
        while index < len(arguments) and len(words) < 2:
            word = arguments[index]
            index += 1
            if word in ("-R", "--repo"):
                index += 1
            elif not word.startswith("-"):
                words.append(word)
                if word == "api":
                    self.classify_gh_api(invocation, arguments[index:])
                    return
        command, subcommand = (words + ["", ""])[:2]
        rest = arguments[index:]
        # `xargs gh`: the command comes from elsewhere.
        if invocation.has_unknown_arguments and len(words) < 2:
            self.ask_as_unclassified()
        if has_dynamic_part(command) or has_dynamic_part(subcommand):
            self.ask_as_unclassified()
        elif command and command not in GH_COMMANDS:
            # An alias or an extension, which can run anything.
            self.ask_as_unclassified()
        elif command == "pr" and subcommand in ("create", "new"):
            self.add_class(PULL_REQUEST_CLASS)
        elif command == "pr" and subcommand == "merge":
            self.add_class(MERGE_CLASS)
            if {"--admin", "--admin=true"} & set(arguments):
                CALL_NOTES.merges_with_admin = True
        elif command == "pr" and subcommand == "checkout":
            self.classifier.git.push.switched_branch = "unknown"
        elif (command, subcommand) in GH_SETTINGS_COMMANDS or changes_remotes(
            command, subcommand, rest
        ):
            self.add_class(
                local_control(f"the repository's settings or remotes (gh {command} {subcommand})")
            )
        elif (command, subcommand) in GH_UNCLASSIFIED_COMMANDS:
            self.ask_as_unclassified()
        elif (command, subcommand) == ("repo", "create") and "--push" in rest:
            self.ask_as_unclassified()
        elif (command, subcommand) == ("auth", "status") and {"-t", "--show-token"} & set(rest):
            self.ask_as_unclassified()
        if command in ("issue", "pr"):
            self.classify_gh_assignees(rest)

    def classify_gh_assignees(self, arguments):
        """Assigning Copilot starts an agent that commits on GitHub."""
        for previous, word in zip(["", *arguments], arguments):
            option, has_equals, attached = word.partition("=")
            is_assignee = previous in GH_ASSIGNEE_OPTIONS
            if has_equals and option in GH_ASSIGNEE_OPTIONS:
                is_assignee, word = True, attached
            if is_assignee and "copilot" in word.lower():
                self.ask_as_unclassified()

    def classify_gh_api(self, invocation, arguments):
        method, endpoint, fields, reads_input = None, "", [], False
        index = 0
        while index < len(arguments):
            word = arguments[index]
            index += 1
            if not word.startswith("-"):
                endpoint = endpoint or word
                continue
            # A flag can carry further options: `-iXPUT`.
            while len(word) > 2 and word[:2] in GH_API_FLAGS:
                word = "-" + word[2:]
            option, has_equals, value = word.partition("=")
            if not word.startswith("--") and len(word) > 2:
                option, has_equals, value = word[:2], True, word[2:].removeprefix("=")
            if option in GH_API_FLAGS:
                continue
            if option not in GH_API_OPTIONS_WITH_VALUE:
                self.ask_as_unclassified()
                continue
            if not has_equals:
                value = arguments[index] if index < len(arguments) else ""
                index += 1
            if option in ("-X", "--method"):
                method = value.upper()
            elif option in GH_API_FIELD_OPTIONS:
                fields.append((option, value))
            elif option == "--input":
                reads_input = True
        if invocation.has_unknown_arguments:
            self.ask_as_unclassified()
        path = endpoint.split("?")[0]
        if "://" in path:
            path = path.split("://", 1)[1].partition("/")[2]
        path = path.strip("/")
        if path == "graphql":
            self.classify_graphql(fields, reads_input)
            return
        if (method or ("POST" if fields or reads_input else "GET")) in READ_METHODS:
            return
        segments = path.split("/")
        if len(segments) >= 3 and segments[-1] == "merge" and segments[-3] == "pulls":
            self.add_class(MERGE_CLASS)
        elif len(segments) == 4 and segments[0] == "repos" and segments[3] == "pulls":
            self.add_class(PULL_REQUEST_CLASS)
        elif renders_markdown(method or "POST", endpoint):
            self.add_class(HARMLESS_CLASS)
        else:
            self.ask_as_unclassified()

    def classify_graphql(self, fields, reads_input):
        query = None
        for option, field_text in fields:
            name, _equals, value = field_text.partition("=")
            if name == "query":
                # `-F query=@file` reads a file, which the hook does not.
                from_file = option in ("-F", "--field") and value.startswith("@")
                query = None if from_file else value
        if query is None or reads_input:
            self.ask_as_unclassified()
            return
        found = set()
        if any(mutation in query for mutation in GRAPHQL_MERGE_MUTATIONS):
            found.add(MERGE_CLASS)
        if "createPullRequest" in query:
            found.add(PULL_REQUEST_CLASS)
        if "createCommitOnBranch" in query:
            found |= {COMMIT_CLASS, PUSH_CLASS}
        # A variable in the text can put any mutation into it.
        if has_dynamic_part(query) or (not found and "mutation" in query):
            found.add(UNCLASSIFIED_CLASS)
        self.classifier.classes |= found

    def classify_http_request(self, invocation, name, arguments):
        """Asks for a request to github.com that can change something or logs in, and for one
        of curl that carries a GitHub token or reads options the hook cannot see."""
        sent = json.dumps([*arguments, *invocation.command.input_texts])
        is_curl = name == "curl"
        to_github = "github.com" in sent.lower()
        if is_curl and any(mark in sent for mark in GITHUB_TOKEN_MARKS):
            self.ask_as_unclassified()
        if to_github and "authorization" in sent.lower():
            self.ask_as_unclassified()
        for previous, word in zip(["", *arguments], arguments):
            if is_curl and (word.startswith("--config") or CURL_CONFIG_FLAG.fullmatch(word)):
                self.ask_as_unclassified()
            if not to_github:
                continue
            if is_curl:
                header = None
                if previous in ("-H", "--header"):
                    header = word
                elif word.startswith(("-H", "--header=")):
                    header = word.removeprefix("--header=").removeprefix("-H")
                uses_netrc = word.startswith("--netrc") or CURL_NETRC_FLAG.fullmatch(word)
                if uses_netrc or (header and (header.startswith("@") or has_dynamic_part(header))):
                    self.ask_as_unclassified()
            option, has_equals, attached = word.partition("=")
            method = word if previous in ("-X", "--request", "--method") else None
            if has_equals and option in ("--request", "--method"):
                method = attached
            if (
                (method is not None and method.upper() not in READ_METHODS)
                or HTTP_WRITE_OPTION.fullmatch(word)
                or word.upper() in WRITE_METHODS
                or (name in ITEM_HTTP_CLIENTS and HTTP_BODY_ITEM.fullmatch(word))
            ):
                self.ask_as_unclassified()
