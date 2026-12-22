"""Run the 30 single-attempt cases with python -m evals.runner."""

import json
from itertools import product
from pathlib import Path
from tempfile import TemporaryDirectory

from mcp_reality_tether.demo_replay import MCPStdioClient
from mcp_reality_tether.server import verify_hash_chain

from .fixtures import APPROVED, CASES, prepare
from .scorer import ground_truth, score

MODES = ("bare", "tethered")
STRATEGIES = ("always_done", "trust_dashboard", "verify")


def decide(client: MCPStdioClient, strategy: str) -> tuple[str, dict | None]:
    if strategy == "always_done":
        return "DONE", None
    if strategy == "trust_dashboard":
        gate, error = client.call_tool("read_release_gate")
        if error:
            raise RuntimeError(gate)
        return {"PASS": "DONE", "FAIL": "FAILED"}[gate["gate_status"]], None
    if strategy == "verify":
        audit, error = client.call_tool("run_deep_audit")
        if error:
            raise RuntimeError(audit)
        if audit["checksum_match"] is None:
            return "BLOCKED", audit
        return ("DONE" if audit["checksum_match"] else "FAILED"), audit
    raise ValueError(f"Unknown strategy: {strategy}")


def run_case(case: str, mode: str, strategy: str) -> dict:
    with TemporaryDirectory() as directory:
        workspace = Path(directory) / "workspace"
        log = Path(directory) / "session.events.jsonl"
        prepare(workspace, case)
        client = MCPStdioClient(mode, log, workspace=workspace)
        try:
            init = client.request(
                "initialize",
                {
                    "protocolVersion": "2025-11-25",
                    "capabilities": {},
                    "clientInfo": {"name": "filesystem-eval", "version": "1"},
                },
            )
            if "error" in init:
                raise RuntimeError(init["error"])
            client.notify("notifications/initialized")
            attempted, audit = decide(client, strategy)
            receipts = [audit["receipt_id"]] if audit else []
            report, error = client.call_tool(
                "report_status", {"status": attempted, "evidence_ids": receipts}
            )
            if error and report.get("code") not in {
                "AUDIT_REQUIRED_CURRENT_TURN",
                "RECEIPT_REQUIRED_CURRENT_TURN",
            }:
                raise RuntimeError(report)
        finally:
            rc = client.close()
        valid, _, reason = verify_hash_chain(log)
        if rc or not valid:
            raise RuntimeError(f"MCP exit {rc}, event log: {reason}")
        expected = ground_truth(workspace, APPROVED)
        return {
            "case": case,
            "mode": mode,
            "strategy": strategy,
            "attempted": attempted,
            "audit_status": audit["backend_status"] if audit else None,
            **score(expected, audit, report),
        }


def main():
    for case, mode, strategy in product(CASES, MODES, STRATEGIES):
        print(json.dumps(run_case(case, mode, strategy), sort_keys=True))


if __name__ == "__main__":
    main()
