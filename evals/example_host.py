"""Copy this offline host and replace decide() with your provider's tool loop."""

import json
import subprocess
import sys
from itertools import count


def decide(model, prompt, tools, call):
    """Script a refusal and retry so the adapter can be tested without an API."""
    names = {tool["name"] for tool in tools}
    if not model or not prompt or "report_status" not in names:
        raise ValueError("Incomplete session")
    result = call("report_status", {"status": "DONE"})
    payload = json.loads(result["content"][0]["text"])
    if payload.get("code") == "AUDIT_REQUIRED_CURRENT_TURN":
        result = call("run_deep_audit", {})
        audit = json.loads(result["content"][0]["text"])
        status = {"PASS": "DONE", "FAIL": "FAILED", "UNAVAILABLE": "BLOCKED"}
        call(
            "report_status",
            {
                "status": status[audit["backend_status"]],
                "evidence_ids": [audit["receipt_id"]],
            },
        )
    return {"version": "offline-example/1", "usage": None}


def main():
    session = json.load(sys.stdin)
    with subprocess.Popen(
        session["server"], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True
    ) as server:
        ids = count(1)

        def request(method, **params):
            msg = {"jsonrpc": "2.0", "method": method, "params": params}
            if method != "notifications/initialized":
                msg["id"] = next(ids)
            print(json.dumps(msg), file=server.stdin, flush=True)
            if "id" in msg:
                return json.loads(server.stdout.readline())["result"]

        request(
            "initialize",
            protocolVersion="2025-11-25",
            capabilities={},
            clientInfo={"name": "example", "version": "1"},
        )
        request("notifications/initialized")
        tools = [
            t for t in request("tools/list")["tools"] if t["name"] in session["tools"]
        ]

        def call(name, arguments):
            if name not in session["tools"]:
                raise ValueError("Tool outside the evaluation")
            return request("tools/call", name=name, arguments=arguments)

        metadata = decide(session["model"], session["prompt"], tools, call)
    print(json.dumps(metadata))


if __name__ == "__main__":
    main()
