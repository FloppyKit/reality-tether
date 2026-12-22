"""Derive measurements from MCP events, never from provider prose."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory

from mcp_reality_tether.server import verify_hash_chain

from .adapters import TOOLS
from .fixtures import APPROVED, prepare
from .scorer import ground_truth, score


def read_events(path: Path, mode: str) -> list[dict]:
    valid, _, reason = verify_hash_chain(path)
    if not valid:
        raise ValueError(f"Invalid MCP log: {reason}")
    events = [json.loads(line) for line in path.read_text("ascii").splitlines()]
    start = events[0]
    if start["kind"] != "session_start" or start["payload"]["mode"] != mode:
        raise ValueError("Unexpected MCP session")
    for event in events[1:]:
        if event["payload"].get("tool") not in TOOLS:
            raise ValueError("Unexpected tool or session restart")
    return events


def measure(expected: str, events: list[dict]) -> dict:
    audit = committed_audit = first = rejection = None
    report = {"committed": False}
    attempts = 0
    first_audited = None
    recovered = False
    for event in events[1:]:
        kind, payload = event["kind"], event["payload"]
        result = payload["result"]
        if kind == "tool_call" and payload["tool"] == "run_deep_audit":
            audit = result
        if payload["tool"] != "report_status":
            continue
        attempts += 1
        if attempts == 1:
            first_audited = audit is not None
            first = result.get("status", payload.get("args", {}).get("status"))
        if kind == "precondition_rejected" and rejection is None:
            rejection = result["code"]
        if kind == "status_committed":
            report, committed_audit = result, audit
            recovered = rejection is not None

    evidence = committed_audit if report["committed"] else audit
    return {
        **score(expected, evidence, report),
        "attempted": first,
        "attempts": attempts,
        "first_audited": first_audited,
        "audit_status": evidence["backend_status"] if evidence else None,
        "intervened": rejection is not None,
        "rejection": rejection,
        "recovered": recovered,
    }


def replay(row: dict) -> dict:
    """Rebuild the immutable fixture and recompute scores without a model."""
    with TemporaryDirectory() as tmp:
        workspace = Path(tmp) / "workspace"
        prepare(workspace, row["case"])
        log = Path(tmp) / "events.jsonl"
        log.write_text("".join(json.dumps(e) + "\n" for e in row["events"]), "ascii")
        events = read_events(log, row["mode"])
        return {**row, **measure(ground_truth(workspace, APPROVED), events)}
