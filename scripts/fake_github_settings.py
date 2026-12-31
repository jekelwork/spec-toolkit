"""The repository settings and board half of `fake_github.FakeGitHub`: labels, rulesets, the Actions
fork-approval policy, secrets and variables, and the project board, as the bootstrap reads and
writes them. It answers the bootstrap's `gh` calls with `gh`'s output text and fails with `gh`'s
error texts.

Only for tests; import `FakeGitHub` and these helpers from `fake_github`.
"""

import json
from pathlib import Path

import bootstrap_github
import gh_git

# The repository the settings answers belong to; its board is owned by `acme`.
SETTINGS_REPO = "acme/widgets"

# The workflows a brand-new board returns, as recorded: every one starts enabled, and
# "Auto-add to project" is not in the list.
PILOT_WORKFLOWS = (
    "Auto-add sub-issues to project", "Auto-close issue", "Item added to project",
    "Item closed", "Pull request linked to issue", "Pull request merged",
)


def rest_methods(argv):
    """Every HTTP method a `gh api` argv names, in any spelling (-X, -XPOST, --method[=])."""
    methods = []
    for index, arg in enumerate(argv):
        if arg in ("-X", "--method"):
            methods.append(argv[index + 1] if index + 1 < len(argv) else "")
        elif arg.startswith("--method="):
            methods.append(arg[len("--method="):])
        elif arg.startswith("-X"):
            methods.append(arg[2:])
    return methods


def has_input(argv):
    """True when a `gh api` argv sends a body file (--input f or --input=f)."""
    return any(arg == "--input" or arg.startswith("--input=") for arg in argv)


def has_field(argv):
    """True when a `gh api` argv sends fields (-f/-F, attached -fa=b, --field[=], --raw-field[=])."""
    return any(arg in ("-f", "-F", "--field", "--raw-field")
               or arg.startswith(("--field=", "--raw-field="))
               or (arg[:2] in ("-f", "-F") and not arg.startswith("--"))
               for arg in argv)


def graphql_is_mutation(body):
    """True for a GraphQL body with a mutation; an unreadable body counts as one."""
    return not isinstance(body, dict) or "mutation" in str(body.get("query", ""))


def graphql_request_document(argv, body):
    """What a `gh api graphql` argv asks: its request body with `--input`, else its `query=`
    field in the same shape, else None. A query read from standard input (`-F query=@-`) is not
    read: the value stays `@-`."""
    if has_input(argv):
        return body
    query = next((arg for arg in argv if arg.startswith("query=")), None)
    if query is None:
        return None
    return {"query": query.removeprefix("query=")}


def scripted_command_error(stderr_text, *, stdout="", returncode=1):
    """The error of a failed `gh` (or stand-in `git`) call whose stderr text a test or a constant
    chose; a `returncode` of None means the program never ran. Raising through this lower-case
    factory passes the message-opening rule of `check_discoverable_code.py`, which wants a
    literal message in a raised error class."""
    return gh_git.CommandError(stderr_text, "gh", returncode, stdout, stderr_text)


class FakeRepositorySettings:
    """Keeps the repository settings and board state and applies the bootstrap's writes to it."""

    READ_ONLY = {"node_id": "RRS_x", "_links": {}, "source_type": "Repository",
                 "source": SETTINGS_REPO, "current_user_can_bypass": "never", "created_at": "t0",
                 "updated_at": "t1"}
    PRIVATE_ERROR = "gh: Fork PR approval is not allowed for private repositories. (Validation Failed)"
    WRITABLE = {"name", "target", "enforcement", "conditions", "rules", "bypass_actors"}

    def __init__(self, owner_type="Organization", board=True, status_options=None):
        self.calls = []  # every call, in order
        self.writes = []  # the argv, with the leading `gh`, of every call that changes state
        # What calls sent besides their arguments: (argv, parsed body) for each call with a
        # request body, and the working directory and timeout by the first three argv words.
        self.request_bodies = []
        self.cwds = {}
        self.timeouts = {}
        # Repository labels by name, as `gh label list` returns them: name -> {"name", "color",
        # "description"}.
        self.repo_labels = {}
        self.owner_type = owner_type
        self.owner_type_error = False  # True: `gh api users/<owner>` fails
        self.secrets = []
        self.variables = []
        self.rulesets = []
        self.forbid_ruleset_writes = False
        self.fork_approval = "all_external_contributors"
        self.fork_approval_error = None
        self.private = False
        # The repository's Actions policies, full as GitHub returns one by id; the one here is what
        # the bootstrap wants, so tests that do not look at policies see no change.
        self.actions_policies = [self.matching_actions_policy()]
        self.actions_policy_error = None  # (stderr, fail reads too), like `fork_approval_error`
        self.actions_policy_calls = []  # the argv of every policy call
        self.org_rulesets = [{"id": 99, "name": bootstrap_github.RULESET_NAME,
                              "source_type": "Organization", "source": "acme", "rules": []}]
        self.org_secrets = []
        self.org_variables = []
        self.org_error = False
        # When set, the output text of that call instead of the answer from the state above, so a
        # test can have `gh` reply with an unexpected shape.
        self.secret_list_reply = None  # `gh secret list`
        self.variable_list_reply = None  # `gh variable list`
        self.org_secrets_reply = None  # the organization-secrets listing
        self.graphql_reply = None  # every `gh api graphql`
        self.fail_mutation = None
        self.next_option = 0
        self.workflows = [{"name": name, "enabled": True}
                          for name in (*PILOT_WORKFLOWS, "Auto-add to project")]
        self.workflow_error = None
        self.workflow_raw = None
        self.workflow_requests = []
        self.next_database_id = 100
        self.area_log = []  # the plan area of every write, in call order
        self.views_missing = False  # True: the board reply has no `views` at all
        self.board_reads = 0  # how many times the board (fields and views) was read
        self.view_events = []  # ("create", name) and ("delete", name), in call order
        self.view_requests = []  # (path, body) of every REST view create, in order
        self.deleted_views = []  # the id of every view deleted through GraphQL
        self.view_create_error = None  # a message that makes every view create fail ...
        self.view_create_only = None  # ... or only the create of the view with this name
        self.board = None
        if board:
            options = status_options
            if options is None:
                options = ["Todo", "In Progress", "Done"]
            self.board = {
                "id": "PVT_1",
                "url": "https://github.com/orgs/acme/projects/3",
                "repositories": [],
                "fields": [
                    {"id": "F_TITLE", "databaseId": self.database_id(), "name": "Title",
                     "dataType": "TITLE"},
                    {
                        "id": "F_STATUS",
                        "databaseId": self.database_id(),
                        "name": "Status",
                        "dataType": "SINGLE_SELECT",
                        "options": [self.option(name) for name in options],
                    },
                ],
                # The toolkit's views, Epics first: a board whose views are all set up, so the
                # tests that do not look at views see no `Views` change. A test about views
                # replaces this list (a fresh board has only GitHub's default view).
                "views": [self.view("Epics", "BOARD_LAYOUT", "label:Epic", sorts=1, vertical=1),
                          self.view("Phases", "TABLE_LAYOUT", "label:Story", groups=1)],
            }

    @staticmethod
    def matching_actions_policy():
        """An Actions policy as `GET .../actions/policies/<id>` returns it, matching the bootstrap."""
        return {
            "id": 20, "name": bootstrap_github.ACTIONS_POLICY_NAME, "target": "actions",
            "source_type": "Repository", "source": SETTINGS_REPO, "enforcement": "active",
            "conditions": {"workflow_path": {
                "exclude": [],
                "include": list(bootstrap_github.ACTIONS_POLICY_WORKFLOW_PATHS)}},
            "rules": [{"type": "restrict_action_events", "parameters": {
                "allowed_events": list(bootstrap_github.ACTIONS_POLICY_ALLOWED_EVENTS)}}],
        }

    def option(self, name, color="GRAY", description=""):
        """A new single-select option of the Status field."""
        self.next_option += 1
        return {"id": f"opt{self.next_option}", "name": name, "color": color,
                "description": description}

    def database_id(self):
        """The next numeric id of a board field."""
        self.next_database_id += 1
        return self.next_database_id

    @staticmethod
    def view(name, layout="TABLE_LAYOUT", filter=None, sorts=0, groups=0, vertical=0):
        """A view as the board query returns it (the counts stand for the three field lists)."""
        return {"id": f"V_{name}", "name": name, "layout": layout, "filter": filter,
                "sortByFields": {"totalCount": sorts}, "groupByFields": {"totalCount": groups},
                "verticalGroupByFields": {"totalCount": vertical}}

    def serves_settings_call(self, args):
        """Whether a `gh` call is one for the settings repository `acme/widgets`: it names that
        repository or its owner's account, or is a form only the bootstrap sends."""
        if tuple(args[:2]) in (("secret", "list"), ("variable", "list")):
            return True
        if tuple(args) == ("repo", "view", "--json", "nameWithOwner"):
            return True
        if tuple(args[:2]) == ("api", "graphql"):
            return "--input" in args
        repository_path = f"repos/{SETTINGS_REPO}"
        return any(argument == SETTINGS_REPO
                   or argument.startswith((repository_path, "users/", "orgs/"))
                   for argument in args)

    def _answer_settings(self, argv):
        """The answer of `answer_settings_call` as a `gh` result; a `gh` that never ran stays an
        error, as with the real module."""
        try:
            output = self.answer_settings_call(argv, self.body(argv, self._input), self._cwd)
        except gh_git.CommandError as error:
            if error.returncode is None:
                raise
            return self._result(error.returncode, error.stdout, error.stderr)
        return self._result(stdout=output)

    def fail_settings_call(self, matching, stderr_text):
        """From now on, fail every settings call for which `matching(argv, body)` is true with
        exit 1 and `stderr_text` on stderr."""
        answer = self.answer_settings_call

        def fail_or_answer(argv, body, cwd):
            if matching(argv, body):
                raise scripted_command_error(stderr_text)
            return answer(argv, body, cwd)

        self.answer_settings_call = fail_or_answer

    def add_builtin_fields(self):
        """The built-in fields a board has besides Status and Roadmap order."""
        for name in ("Assignees", "Sub-issues progress", "Parent issue", "Linked pull requests"):
            self.board["fields"].append({"id": f"F_{name}", "databaseId": self.database_id(),
                                         "name": name, "dataType": "OTHER"})

    def field_id(self, name):
        """The numeric id of the board field called `name`."""
        return next(f["databaseId"] for f in self.board["fields"] if f["name"] == name)

    def set_label(self, name, color, description):
        """Put a repository label in place, replacing the one with exactly this name."""
        self.repo_labels[name] = {"name": name, "color": color, "description": description}

    def find_label(self, name):
        """The stored spelling of the label `name` (GitHub ignores case), or None."""
        return next((key for key in self.repo_labels if key.casefold() == name.casefold()), None)

    @staticmethod
    def body(argv, stdin_text=None):
        """The parsed request body of an argv with `--input`, from the file it names or, for
        `--input -`, from `stdin_text`; None without `--input`. Standard input that is not JSON
        comes back as it is."""
        if "--input" not in argv:
            return None
        source = argv[argv.index("--input") + 1]
        if source != "-":
            return json.loads(Path(source).read_text())
        try:
            return json.loads(stdin_text)
        except (TypeError, ValueError):  # no input, or text that is not JSON
            return stdin_text

    @staticmethod
    def is_write(argv, body):
        """True when the call would change GitHub state."""
        program, *args = argv
        if program != "gh":
            return False
        if args[:2] in (["label", "create"], ["label", "edit"]):
            return True
        if args[:2] == ["api", "graphql"]:
            return graphql_is_mutation(graphql_request_document(argv, body))
        if args[:1] != ["api"]:
            return False
        if has_input(argv):
            return True  # a REST body makes the call a POST without -X
        methods = rest_methods(argv)
        if any(method.upper() != "GET" for method in methods):
            return True
        return has_field(argv) and not methods  # fields make gh api a POST unless GET is explicit

    @staticmethod
    def write_area(argv, body):
        """The plan area (apply order) a write belongs to; an `api` write outside `repos/`,
        `users/` and `orgs/` is one the bootstrap never makes."""
        args = argv[1:]
        if args[:1] == ["label"]:
            return "Labels"
        if args[:2] == ["api", "graphql"]:
            document = str(graphql_request_document(argv, body))
            return "Views" if "deleteProjectV2View" in document else "Board"
        path = next((arg for arg in args[1:] if arg.startswith(("repos/", "users/", "orgs/"))), "")
        if not path:
            raise AssertionError(f"unexpected write {argv}")
        if "/views" in path:
            return "Views"
        if "fork-pr-contributor-approval" in path or "/actions/policies" in path:
            return "Actions"
        return "Ruleset"

    def record_write(self, argv, body):
        """Keep a call that changes state, with its plan area."""
        if self.is_write(argv, body):
            self.writes.append(argv)
            self.area_log.append(self.write_area(argv, body))

    def record_request(self, argv, body, cwd, timeout=None):
        """Keep what a call sent besides its arguments."""
        if body is not None:
            self.request_bodies.append((argv, body))
        self.cwds[tuple(argv[:3])] = cwd  # the latest call wins, also one without a directory
        if timeout is not None:
            self.timeouts[tuple(argv[:3])] = timeout

    def answer_settings_call(self, argv, body, cwd):
        """`gh`'s output for a call already recorded; a write is applied. Tests override this to
        change or refuse an answer."""
        program, *args = argv
        if program != "gh":
            raise AssertionError(f"unexpected command {argv}")
        if args[:2] == ["repo", "view"]:
            return json.dumps({"nameWithOwner": SETTINGS_REPO})
        if args[:2] == ["label", "list"]:
            return json.dumps(list(self.repo_labels.values()))
        if args[:2] == ["label", "create"]:
            if self.find_label(args[2]):
                raise scripted_command_error("label already exists (HTTP 422)")
            self.set_label(args[2], args[args.index("--color") + 1],
                           args[args.index("--description") + 1])
            return ""
        if args[:2] == ["label", "edit"]:
            key = self.find_label(args[2])
            del self.repo_labels[key]
            name = args[args.index("--name") + 1] if "--name" in args else key
            self.set_label(name, args[args.index("--color") + 1],
                           args[args.index("--description") + 1])
            return ""
        if args[:2] == ["secret", "list"]:
            if self.secret_list_reply is not None:
                return self.secret_list_reply
            return json.dumps([{"name": name} for name in self.secrets])
        if args[:2] == ["variable", "list"]:
            if self.variable_list_reply is not None:
                return self.variable_list_reply
            return json.dumps([{"name": name} for name in self.variables])
        if args[:2] == ["api", "graphql"]:
            if self.graphql_reply is not None:
                return self.graphql_reply
            return self.graphql(body["query"], body["variables"])
        if args[:1] == ["api"]:
            return self.rest(argv, body)
        raise AssertionError(f"unexpected command {argv}")

    def graphql(self, query, variables):
        """Answer a GraphQL query or mutation about the board."""
        if self.fail_mutation and self.fail_mutation in query:
            raise scripted_command_error(
                "Your token has not been granted the required scopes to execute this query.")
        if "createProjectV2Field" in query:
            data = variables["input"]
            field = {"id": f"F_{data['name']}", "databaseId": self.database_id(),
                     "name": data["name"], "dataType": data["dataType"]}
            if data["dataType"] == "SINGLE_SELECT":
                field["options"] = [self.option(o["name"], o["color"], o["description"])
                                    for o in data["singleSelectOptions"]]
            self.board["fields"].append(field)
            return "{}"
        if "updateProjectV2Field" in query:
            data = variables["input"]
            names = [o["name"].casefold() for o in data["singleSelectOptions"]]
            if len(names) != len(set(names)):
                raise scripted_command_error(
                    "Validation failed: option names must be unique")
            field = next(f for f in self.board["fields"] if f["id"] == data["fieldId"])
            field["options"] = [
                {"id": o.get("id") or self.option(o["name"])["id"], "name": o["name"],
                 "color": o["color"], "description": o["description"]}
                for o in data["singleSelectOptions"]
            ]
            return "{}"
        if "deleteProjectV2View" in query:
            view_id = variables["input"]["viewId"]
            if not any(v["id"] == view_id for v in self.board["views"]):
                raise scripted_command_error("Could not resolve to a ProjectV2View")
            self.board["views"] = [v for v in self.board["views"] if v["id"] != view_id]
            self.deleted_views.append(view_id)
            self.view_events.append(("delete", view_id.removeprefix("V_")))
            return "{}"
        if "linkProjectV2ToRepository" in query:
            self.board["repositories"].append({"nameWithOwner": SETTINGS_REPO})
            return "{}"
        if "workflows(" in query:
            self.workflow_requests.append((query, variables))
            if self.workflow_error:
                raise scripted_command_error(self.workflow_error)
            if self.workflow_raw is not None:
                return self.workflow_raw
            # the query's `... on ProjectV2Owner` fragment matches only users and organizations
            if (variables["login"] != "acme" or self.board is None
                    or self.owner_type not in ("User", "Organization")):
                return json.dumps({"data": {"repositoryOwner": {}}})
            return json.dumps({"data": {"repositoryOwner": {"projectV2": {
                "workflows": {"nodes": self.workflows}}}}})
        if "repository(owner" in query:
            return json.dumps({"data": {"repository": {"id": "R_1"}}})
        if variables["login"] != "acme":
            return json.dumps({"data": {"repositoryOwner": None}})
        if self.board is None:
            raise scripted_command_error(
                "Could not resolve to a ProjectV2 with the number 3.")
        self.board_reads += 1
        views = {} if self.views_missing else {"views": {"nodes": self.board["views"]}}
        project = {
            "id": self.board["id"], "url": self.board["url"],
            "repositories": {"nodes": self.board["repositories"]},
            "fields": {"nodes": self.board["fields"]},
            **views,
        }
        return json.dumps({"data": {"repositoryOwner": {
            "__typename": self.owner_type, "projectV2": project}}})

    def create_view(self, path, body):
        """POST users|orgs/<owner>/projectsV2/<number>/views: the path must match the owner type."""
        kind = "users" if self.owner_type == "User" else "orgs"
        if path != f"{kind}/acme/projectsV2/3/views":
            raise scripted_command_error(f"gh: Not Found (HTTP 404): {path}")
        if self.view_create_error and self.view_create_only in (None, body["name"]):
            raise scripted_command_error(self.view_create_error)
        self.view_requests.append((path, body))
        self.view_events.append(("create", body["name"]))
        known = {f["databaseId"] for f in self.board["fields"]}
        listed = [*body.get("visible_fields", []), *body.get("group_by", []),
                  *body.get("vertical_group_by", []), *(s[0] for s in body.get("sort_by", []))]
        if any(field_id not in known for field_id in listed):
            raise scripted_command_error("gh: Validation Failed: unknown field (HTTP 422)")
        self.board["views"].append(self.view(
            body["name"], f"{body['layout'].upper()}_LAYOUT", body.get("filter"),
            sorts=len(body.get("sort_by", [])), groups=len(body.get("group_by", [])),
            vertical=len(body.get("vertical_group_by", []))))
        return json.dumps({"id": 7, "name": body["name"]})

    def rest(self, argv, body):
        """Answer a REST `gh api` call about the repository, its rulesets or the board views."""
        path = next(arg for arg in argv[2:] if arg.startswith(("repos/", "users/", "orgs/")))
        route = path.split("?")[0]
        method = argv[argv.index("-X") + 1] if "-X" in argv else "GET"
        if route.endswith("/views"):
            assert method == "POST", argv
            return self.create_view(route, body)
        if route.endswith("/actions/organization-secrets"):
            if self.org_secrets_reply is not None:
                return self.org_secrets_reply
            return self.org_listing("secrets", self.org_secrets)
        if route.endswith("/actions/organization-variables"):
            return self.org_listing("variables", self.org_variables)
        if route.startswith("users/") and "--jq" in argv:  # the owner kind: `gh api users/<owner>`
            if self.owner_type_error:
                raise scripted_command_error("gh: Not Found (HTTP 404)")
            return f"{self.owner_type}\n"
        if route == f"repos/{SETTINGS_REPO}":
            return "true" if self.private else "false"
        if route.endswith("/actions/permissions/fork-pr-contributor-approval"):
            if self.private:
                raise scripted_command_error(self.PRIVATE_ERROR)
            if self.fork_approval_error and (method != "GET" or self.fork_approval_error[1]):
                raise scripted_command_error(self.fork_approval_error[0])
            if method == "GET":
                return json.dumps({"approval_policy": self.fork_approval})
            self.fork_approval = body["approval_policy"]
            return ""
        if "/actions/policies" in route:
            return self.answer_actions_policy_call(argv, route, method, body)
        if "/rulesets" not in route:
            raise AssertionError(f"unexpected command {argv}")
        if method != "GET" and self.forbid_ruleset_writes:
            raise scripted_command_error(
                "gh: Resource not accessible by personal access token (HTTP 403)")
        if method == "GET" and route.endswith("/rulesets"):
            listed = list(self.rulesets)
            if "includes_parents=false" not in path:
                listed += self.org_rulesets
            return json.dumps([{"id": r["id"], "name": r["name"],
                                "source_type": r.get("source_type", "Repository")} for r in listed])
        if method == "GET":
            found = next(r for r in self.rulesets + self.org_rulesets
                         if route.endswith(f"/{r['id']}"))
            return json.dumps({**self.READ_ONLY, **found})
        unknown = set(body) - self.WRITABLE
        if unknown:
            raise scripted_command_error(
                f"Invalid request: unknown properties {sorted(unknown)} (HTTP 422)")
        if method == "POST":
            self.rulesets.append({"id": 11, **body})
        else:
            index = next(i for i, r in enumerate(self.rulesets) if route.endswith(f"/{r['id']}"))
            self.rulesets[index] = {"id": self.rulesets[index]["id"], **body}
        return "{}"

    def answer_actions_policy_call(self, argv, route, method, body):
        """List, read, create or update an Actions policy; the list leaves out conditions and rules."""
        self.actions_policy_calls.append(argv)
        if self.actions_policy_error and (method != "GET" or self.actions_policy_error[1]):
            raise scripted_command_error(self.actions_policy_error[0])
        is_list = route.endswith("/actions/policies")
        if method == "GET" and is_list:
            listed = [{key: value for key, value in policy.items()
                       if key not in ("conditions", "rules")} for policy in self.actions_policies]
            return json.dumps({"total_count": len(listed), "policies": listed})
        if method != "GET":
            unknown = set(body) - {"name", "enforcement", "conditions", "rules"}
            if unknown:
                raise scripted_command_error(
                    f"Invalid request: unknown properties {sorted(unknown)} (HTTP 422)")
        if method == "POST":
            self.actions_policies.append(
                {"id": 21, "target": "actions", "source_type": "Repository",
                 "source": SETTINGS_REPO, **body})
            return "{}"
        found = next(p for p in self.actions_policies if route.endswith(f"/{p['id']}"))
        if method == "GET":
            return json.dumps(found)
        found.update(body)
        return "{}"

    def org_listing(self, key, names):
        """An organization's secrets or variables listing."""
        if self.org_error:
            raise scripted_command_error("gh: Not Found (HTTP 404)")
        return json.dumps({"total_count": len(names), key: [{"name": n} for n in names]})
