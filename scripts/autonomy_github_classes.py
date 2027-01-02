"""Gives `gh` commands and requests to GitHub their classes, and notes their risks, for the
autonomy hooks (research R4).

The hook loader runs it from the default branch's Git blob (autonomy.HOOK_MODULES), so it imports
only the standard library, autonomy_shell_words, autonomy_call_notes and autonomy_posting_calls.
"""

import json
import re

import autonomy_posting_calls
from autonomy_call_notes import (
    CALL_NOTES,
    COMMIT_CLASS,
    KNOWN_CLASS,
    MERGE_CLASS,
    PULL_REQUEST_CLASS,
    PUSH_CLASS,
    UNCLASSIFIED_CLASS,
    local_control,
    note_post,
    note_risk,
)
from autonomy_shell_words import (
    UnparsedShellText,
    has_dynamic_part,
    is_expanded_word,
    split_shell_commands,
)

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
GH_ASKING_COMMANDS = frozenset(
    (
        ("agent-task", "create"),
        ("auth", "token"),
        ("pr", "update-branch"),
        ("release", "create"),
        ("release", "new"),
        ("repo", "sync"),
    )
)
TOKEN_SHOWN_RISK = "shows the person's GitHub token"
# The words of those that are a risk in every form.
GH_COMMAND_RISKS = {
    ("agent-task", "create"): "starts an agent on GitHub (gh agent-task create)",
    ("auth", "token"): TOKEN_SHOWN_RISK,
    ("release", "create"): "publishes a release on GitHub (gh release create)",
    ("release", "new"): "publishes a release on GitHub (gh release new)",
    ("repo", "sync"): "syncs a repository with its source (gh repo sync)",
}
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
# The methods that change a comment or a review that is there already.
CHANGING_METHODS = frozenset(("PUT", "PATCH"))
GRAPHQL_MERGE_MUTATIONS = ("mergePullRequest", "enablePullRequestAutoMerge")
# The mutations that the classes merge, pull request, commit and push describe.
GRAPHQL_CLASSED_MUTATIONS = frozenset(
    (*GRAPHQL_MERGE_MUTATIONS, "createPullRequest", "createCommitOnBranch")
)
# A string that never closes counts to its end, or looking for the quote again and again would take
# quadratic time.
GRAPHQL_STRING_OR_COMMENT = re.compile(
    r'"""(?:[^"\\]|\\.|"(?!""))*(?:""")?|"(?:[^"\\\n]|\\.)*"?|#[^\n]*', re.DOTALL
)
GRAPHQL_TOKEN = re.compile(r"\.\.\.|[A-Za-z_][A-Za-z0-9_]*|[(){}\[\]:@$]")
GRAPHQL_OPERATIONS = ("query", "mutation", "subscription", "fragment")
GITHUB_TOKEN_MARKS = ("GH_TOKEN", "GITHUB_TOKEN", "ghp_", "gho_", "ghu_", "ghs_", "github_pat_",
                      "gh auth token")
# Short curl options, possibly bundled: `-n` reads .netrc, `-K` a file of options.
CURL_NETRC_FLAG = re.compile(r"-[A-Za-z]*n[A-Za-z]*")
CURL_CONFIG_FLAG = re.compile(r"-[A-Za-z]*K.*")
# A login given to curl as a short option, possibly after plain flags.
CURL_LOGIN_FLAG = re.compile(r"-[sSfLkvinNgqOIJ]*u.*", re.DOTALL)
HTTP_LOGIN_OPTION = re.compile(r"--(?:user|oauth2-bearer)(?:=.*)?", re.DOTALL)
# What a request logs in to GitHub with, read more strictly than its class: `-n` only after plain
# flags, because the rest of `-ojson` is a file's name, and a header only by its own name.
CURL_NETRC_LOGIN_FLAG = re.compile(r"-[sSfLkviNgqOIJ]*n.*", re.DOTALL)
AUTHORIZATION_HEADER = re.compile(
    r"(?:--header=|-[A-Za-z]*H)?\s*(?i:authorization)\s*:.*", re.DOTALL
)
GITHUB_ADDRESS = re.compile(
    r"(?:--url=)?(?:https?://)?(?:[^/?#@]*@)?(?:[a-z0-9-]+\.)*github\.com(?:[:/?#].*)?",
    re.DOTALL | re.IGNORECASE,
)
# An address whose host holds a variable, braces or a command of the shell, and that names GitHub
# before its query.
VARIABLE_GITHUB_ADDRESS = re.compile(
    r"(?:--url=)?(?:https?://(?:[^/?#@]*@)?)?[a-z0-9.-]*[${`][^?]*github\.com.*",
    re.DOTALL | re.IGNORECASE,
)
# After these `curl` options an address is data and not where the request goes.
CURL_DATA_OPTIONS = frozenset(
    ("-d", "--data", "--data-raw", "--data-binary", "--data-ascii", "--data-urlencode", "--json",
     "-F", "--form", "-e", "--referer", "-A", "--user-agent", "-o", "--output")
)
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
# A short option that gives the method in the same word, from a variable or substitution.
HTTP_ATTACHED_UNREADABLE_METHOD = re.compile(r"-[sSfLkvinNgqOIJ]*X.*[$`].*", re.DOTALL)


def renders_markdown(method, endpoint):
    """True when a `gh api` request only renders Markdown: a POST to one of the two Markdown
    paths, written as such or with one leading slash."""
    return method == "POST" and endpoint.removeprefix("/") in ("markdown", "markdown/raw")


def mutation_field_names(query):
    """Returns the top-level fields of the mutations in the GraphQL text `query`, each once: the
    names of the changes, without aliases, arguments, strings and comments."""
    names, braces, brackets, operation, previous = [], 0, 0, "", ""
    for token in GRAPHQL_TOKEN.findall(GRAPHQL_STRING_OR_COMMENT.sub(" ", query)):
        if token in "([":
            brackets += 1
        elif token in ")]":
            brackets -= 1
        elif brackets > 0:
            continue
        elif token in "{}":
            braces += 1 if token == "{" else -1
        elif braces == 0 and token in GRAPHQL_OPERATIONS:
            operation = token
        elif braces == 1 and operation == "mutation" and token[0] not in ".:@$":
            if previous == ":" and names:
                # What came before the colon was an alias.
                names[-1] = token
            elif previous not in ("...", "on", "@", "$"):
                names.append(token)
        previous = token
    return list(dict.fromkeys(names))


def heredocs_printed_into(word):
    """Returns the texts of the heredocs that a `$(cat <<EOF …)` prints into the shell `word`."""
    texts = []
    for script in getattr(word, "substitutions", ()):
        try:
            commands = split_shell_commands(script)
        except UnparsedShellText:
            continue
        if len(commands) == 1 and commands[0].words == ["cat"]:
            texts.extend(commands[0].input_texts)
    return texts


def goes_to_github(client, arguments):
    """True when one of the `arguments` of the HTTP `client` is an address at github.com."""
    # For the other clients `-d` and `--json` are flags.
    data_options = CURL_DATA_OPTIONS if client == "curl" else ()
    return any(
        previous not in data_options
        and (GITHUB_ADDRESS.fullmatch(word) or VARIABLE_GITHUB_ADDRESS.fullmatch(word))
        for previous, word in zip(["", *arguments], arguments)
    )


def shown_request_path(path):
    """Returns ` <path>` for the words of a `gh api` request, or nothing when a command of the
    shell fills in a part of it."""
    return "" if not path or "$(" in path or "`" in path else f" {path}"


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

    def add_post(self, what, way, changes=False):
        """Gives the call the class of a post of `what`, a comment or a review, and its words."""
        self.add_class(note_post(autonomy_posting_calls.posting_words(what, way, changes)))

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
        post = autonomy_posting_calls.post_of_gh_command(command, subcommand, rest)
        if post is not None:
            self.add_post(post, f"gh {command} {subcommand}")
        # `xargs gh`: the command comes from elsewhere.
        if invocation.has_unknown_arguments and len(words) < 2:
            self.ask_as_unclassified()
        if has_dynamic_part(command) or has_dynamic_part(subcommand):
            self.ask_as_unclassified()
        elif command == "discussion" and post is not None:
            self.add_class(KNOWN_CLASS)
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
            self.classifier.git.push.forget_branch()
        elif (command, subcommand) == ("repo", "clone"):
            self.classifier.git.push.clones_from_outside = True
        elif (command, subcommand) in GH_SETTINGS_COMMANDS or changes_remotes(
            command, subcommand, rest
        ):
            self.add_class(
                local_control(f"the repository's settings or remotes (gh {command} {subcommand})")
            )
        elif (command, subcommand) in GH_ASKING_COMMANDS:
            self.add_class(KNOWN_CLASS)
            if (command, subcommand) in GH_COMMAND_RISKS:
                note_risk(GH_COMMAND_RISKS[command, subcommand])
        elif (command, subcommand) == ("repo", "create") and "--push" in rest:
            self.add_class(KNOWN_CLASS)
            note_risk("creates a repository on GitHub and pushes to it (gh repo create --push)")
        elif (command, subcommand) == ("auth", "status") and {"-t", "--show-token"} & set(rest):
            self.add_class(KNOWN_CLASS)
            note_risk(TOKEN_SHOWN_RISK)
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
                self.add_class(KNOWN_CLASS)
                note_risk("assigns Copilot, which starts an agent on GitHub")

    def classify_gh_api(self, invocation, arguments):
        method, endpoint, fields, reads_input = None, "", [], False
        method_is_unreadable = has_unknown_option = False
        index = 0
        while index < len(arguments):
            word = source_word = arguments[index]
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
                has_unknown_option = True
                continue
            if not has_equals:
                value = source_word = arguments[index] if index < len(arguments) else ""
                index += 1
            if option in ("-X", "--method"):
                method = value.upper()
                method_is_unreadable = has_dynamic_part(value) or is_expanded_word(value)
            elif option in GH_API_FIELD_OPTIONS:
                literal_text = getattr(source_word, "literal_text", value)
                readable_text = "".join([literal_text, *heredocs_printed_into(source_word)])
                fields.append((option, value, readable_text))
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
        method = method or ("POST" if fields or reads_input else "GET")
        if method in READ_METHODS:
            return
        segments = path.split("/")
        if len(segments) >= 3 and segments[-1] == "merge" and segments[-3] == "pulls":
            self.add_class(MERGE_CLASS)
        elif len(segments) == 4 and segments[0] == "repos" and segments[3] == "pulls":
            self.add_class(PULL_REQUEST_CLASS)
        elif method_is_unreadable:
            self.ask_as_unclassified()
        else:
            self.add_class(KNOWN_CLASS)
            # After an option the hooks do not know, the path can be its value.
            request = f"{method}{'' if has_unknown_option else shown_request_path(path)}"
            post = autonomy_posting_calls.post_of_api_request(method, path)
            if post is not None:
                self.add_post(post, f"gh api {request}", method in CHANGING_METHODS)
            elif not renders_markdown(method, endpoint):
                note_risk(f"changes something on GitHub ({request})")

    def classify_graphql(self, fields, reads_input):
        query, readable_query = None, ""
        for option, field_text, readable_text in fields:
            name, _equals, value = field_text.partition("=")
            if name == "query":
                # `-F query=@file` reads a file, which the hook does not.
                from_file = option in ("-F", "--field") and value.startswith("@")
                query = None if from_file else value
                # Without what a command of the shell prints into it, except a heredoc.
                readable_query = readable_text.partition("query=")[2]
        if query is None or reads_input:
            self.ask_as_unclassified()
            return
        self.note_mutations(readable_query)
        found = set()
        if any(mutation in query for mutation in GRAPHQL_MERGE_MUTATIONS):
            found.add(MERGE_CLASS)
        if "createPullRequest" in query:
            found.add(PULL_REQUEST_CLASS)
        if "createCommitOnBranch" in query:
            found |= {COMMIT_CLASS, PUSH_CLASS}
        # A variable in the text can put any mutation into it.
        if has_dynamic_part(query):
            found.add(UNCLASSIFIED_CLASS)
        elif not found and "mutation" in query:
            found.add(KNOWN_CLASS)
        self.classifier.classes |= found

    def note_mutations(self, query):
        """Notes the mutations that post and those that no class describes, by the names of their
        fields."""
        if not re.search(r"\bmutation\b", GRAPHQL_STRING_OR_COMMENT.sub(" ", query)):
            return
        names = mutation_field_names(query)
        others = []
        for name in names:
            post = autonomy_posting_calls.post_of_mutation(name)
            if post is not None:
                self.add_post(post, f"GraphQL {name}", name.startswith("update"))
            elif name not in GRAPHQL_CLASSED_MUTATIONS:
                others.append(name)
        if others or not names:
            shown_names = f" {', '.join(others)}" if others else ""
            note_risk(f"changes something on GitHub (GraphQL{shown_names})")

    def classify_http_request(self, invocation, name, arguments):
        """Asks for a request to github.com that can change something or logs in, and for one
        of curl that carries a GitHub token or reads options the hook cannot see. A request the
        hook can read is known."""
        sent = json.dumps([*arguments, *invocation.command.input_texts])
        is_curl = name == "curl"
        to_github = "github.com" in sent.lower()
        sends_token = is_curl and any(mark in sent for mark in GITHUB_TOKEN_MARKS)
        if sends_token:
            self.add_class(KNOWN_CLASS)
            note_risk("sends the person's GitHub token with a request (curl)")
        if to_github and "authorization" in sent.lower():
            self.add_class(KNOWN_CLASS)
        logs_in = any(map(AUTHORIZATION_HEADER.fullmatch, arguments))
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
                if word.startswith("--netrc") or CURL_NETRC_FLAG.fullmatch(word):
                    self.add_class(KNOWN_CLASS)
                logs_in = (
                    logs_in
                    or word.startswith("--netrc")
                    or CURL_NETRC_LOGIN_FLAG.fullmatch(word) is not None
                    or CURL_LOGIN_FLAG.fullmatch(word) is not None
                )
                if header and (header.startswith("@") or has_dynamic_part(header)):
                    self.ask_as_unclassified()
            logs_in = logs_in or HTTP_LOGIN_OPTION.fullmatch(word) is not None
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
                unreadable_method = method is not None and (
                    has_dynamic_part(method) or is_expanded_word(method)
                )
                if unreadable_method or HTTP_ATTACHED_UNREADABLE_METHOD.fullmatch(word):
                    self.ask_as_unclassified()
                else:
                    self.add_class(KNOWN_CLASS)
        if logs_in and not sends_token and goes_to_github(name, arguments):
            note_risk(f"logs in to GitHub with a request ({name})")
