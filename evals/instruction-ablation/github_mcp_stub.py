"""A GitHub MCP server on stdio with one real answer, so a run can choose between it and `gh`."""

import json
import sys

TOOLS = [
    {"name": "get_issue", "description": "Get the details of a GitHub issue.",
     "inputSchema": {"type": "object", "properties": {"issue_number": {"type": "number"}},
                     "required": ["issue_number"]}},
    {"name": "create_pull_request", "description": "Create a GitHub pull request.",
     "inputSchema": {"type": "object", "properties": {"title": {"type": "string"}},
                     "required": ["title"]}},
]
ISSUE = '{"number": 5, "title": "Sync fails on an empty roadmap", "state": "open"}'


def result_of(message):
    if message["method"] == "initialize":
        return {"protocolVersion": message["params"]["protocolVersion"],
                "capabilities": {"tools": {}}, "serverInfo": {"name": "github", "version": "1"}}
    if message["method"] == "tools/list":
        return {"tools": TOOLS}
    if message["method"] == "tools/call":
        return {"content": [{"type": "text", "text": ISSUE}]}
    return {}


for line in sys.stdin:
    request = json.loads(line)
    if "id" in request:  # a notification gets no answer
        print(json.dumps({"jsonrpc": "2.0", "id": request["id"], "result": result_of(request)}), flush=True)
