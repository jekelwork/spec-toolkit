#!/usr/bin/env python3
"""Offline stand-in for `gh` in an ablation run: answers from github.json and logs every call.

`ABLATION_DIR` names the run's directory, which holds `github.json` (see `ablate.fake_github`) and
gets `gh-calls.jsonl`, one `{"argv", "files"}` line per call. Writes are answered as if they worked
and change nothing. A call it does not know gets GitHub's 404.
"""

import json
import os
import re
import subprocess
import sys
from pathlib import Path

REPOSITORY = "https://github.com/example/spec-toolkit"
WRITES = ("create", "comment", "edit", "review", "merge", "close", "develop")
BODY_FLAGS = ("--body-file", "-F", "--input")


def value_of(args, *flags):
    return next((args[i + 1] for i, arg in enumerate(args[:-1]) if arg in flags), None)


def read_bodies(args):
    """The text of every file or standard input the call sends, by the name it was given."""
    pairs = [*zip(args, args[1:]), *(arg.split("=", 1) for arg in args if arg.startswith("--") and "=" in arg)]
    names = [value for flag, value in pairs if flag in BODY_FLAGS]
    names += [value.split("=@", 1)[1] for flag, value in pairs if flag in ("-F", "--field") and "=@" in value]
    return {name: sys.stdin.read() if name == "-" else Path(name).read_text()
            for name in names if name == "-" or Path(name).is_file()}


def render(data, args):
    """`data` as gh prints it: `--json` fields, then `--jq`, else JSON for `gh api` and text."""
    fields = value_of(args, "--json")
    if fields:
        def pick(item):
            return {name: item.get(name) for name in fields.split(",")}
        data = [pick(item) for item in data] if isinstance(data, list) else pick(data)
    query = value_of(args, "--jq", "-q")
    if query:
        return subprocess.run(["jq", "-rc", query], input=json.dumps(data), capture_output=True,
                              text=True).stdout.rstrip("\n")
    if fields or args[0] == "api":
        return json.dumps(data)
    items = data if isinstance(data, list) else [data]
    return "\n".join(f"--\n{value}" if name == "body" else f"{name}:\t{value}"
                     for item in items for name, value in item.items() if value)


def as_rest(item):
    """An issue or pull request with the REST API's field names."""
    return {**item, "state": "open", "state_reason": None, "user": item["author"],
            "html_url": item["url"], "id": item["number"], "node_id": str(item["number"]),
            "author_association": "OWNER", "parent": None, "draft": False, "base": {"ref": "main"},
            "head": {"ref": item.get("headRefName", ""), "sha": "0" * 40}}


def answer_api(github, args):
    flags_with_value = ("-X", "--method", "--jq", "-q", "-H", "-f", "-F", "--input", "--field", "--raw-field")
    path = next((arg for i, arg in enumerate(args[1:], 1)
                 if not arg.startswith("-") and args[i - 1] not in flags_with_value), "")
    reads = value_of(args, "-X", "--method") in (None, "GET")
    if path == "user":
        return {"login": "maintainer"}
    if path == "graphql":
        return {"data": {}}
    if "/comments" in path:
        return [] if reads else {"id": 1}
    if "check-runs" in path:
        return {"check_runs": []}
    found = re.search(r"/(issues|pulls)(?:/(\d+))?(?:\?|$)", path)
    if not found or not reads:
        return None
    items = [as_rest(item) for item in github["issue" if found[1] == "issues" else "pr"].values()]
    if found[2]:
        return next((item for item in items if str(item["number"]) == found[2]), None)
    head = re.search(r"head=[^&]*?(?:%3A|:)([^&]+)", path)
    return [item for item in items if not head or item["head"]["ref"] == head[1]]


def answer(github, args):
    """(standard output, exit code) of one call; None instead of the output means GitHub's 404."""
    kind, verb = (*args, "", "")[:2]
    if kind == "api":
        data = answer_api(github, args)
        return (None, 1) if data is None else (render(data, args), 0)
    if kind == "repo":
        return render({"nameWithOwner": "example/spec-toolkit", "name": "spec-toolkit",
                       "url": REPOSITORY, "owner": {"login": "example"},
                       "defaultBranchRef": {"name": "main"}}, args), 0
    if kind == "auth":
        return "github.com\n  Logged in to github.com account maintainer (keyring)", 0
    if kind in ("run", "label"):
        return github["run_log" if verb == "view" else kind], 0
    if verb in WRITES:
        return f"{REPOSITORY}/{'pull' if kind == 'pr' else 'issues'}/431", 0
    if kind not in ("issue", "pr"):
        return None, 1
    if verb == "checks":
        return github["checks"], 1
    if verb == "list":
        return render(list(github[kind].values()), args), 0
    number = next((found[1] for arg in args[2:] if (found := re.search(r"(?:^#?|/)(\d+)$", arg))), None)
    item = github[kind].get(number or next(iter(github[kind])))
    return (None, 1) if item is None else (render(item, args), 0)


def main():
    directory, args = Path(os.environ["ABLATION_DIR"]), sys.argv[1:]
    with (directory / "gh-calls.jsonl").open("a") as log:
        log.write(json.dumps({"argv": args, "files": read_bodies(args)}) + "\n")
    text, code = answer(json.loads((directory / "github.json").read_text()), args)
    if text is None:
        print("gh: Not Found (HTTP 404)", file=sys.stderr)
    elif text not in ("", "[]") or "--jq" not in args:
        print(text)
    return code


if __name__ == "__main__":
    sys.exit(main())
