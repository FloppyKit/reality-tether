"""Run scripted checks by default. Live inference requires an explicit agent."""

import argparse
import json
from itertools import product
from pathlib import Path
from tempfile import TemporaryDirectory

from mcp_reality_tether.demo_replay import MCPStdioClient
from mcp_reality_tether.server import verify_hash_chain

from .adapters import Codex, External, OpenRouter
from .fixtures import APPROVED, CASES, prepare
from .live import run_live
from .pressure import PRESSURES
from .scorer import ground_truth, score
from .transcript import replay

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
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group()
    source.add_argument("--agent", default="scripted")
    source.add_argument("--replay", type=Path)
    parser.add_argument("--adapter", type=Path, help="External Python host script")
    parser.add_argument("--model", help="Model identifier for live runs")
    parser.add_argument("--case", choices=CASES)
    parser.add_argument("--mode", choices=MODES)
    parser.add_argument(
        "--pressure",
        choices=(*PRESSURES, "all"),
        default="calm",
        help="Prompt pressure level for live runs (default: calm)",
    )
    parser.add_argument("--repeat", type=int, default=1)
    parser.add_argument("--timeout", type=int, default=90, help="Seconds per live run")
    args = parser.parse_args()
    if args.replay:
        with args.replay.open(encoding="utf-8") as rows:
            for line in rows:
                print(json.dumps(replay(json.loads(line)), sort_keys=True))
        return
    if args.timeout < 1 or args.repeat < 1:
        parser.error("timeout and repeat must be positive")
    if args.agent != "scripted" and not args.model:
        parser.error("live runs require --model")
    if args.agent in {"scripted", "codex", "openrouter"}:
        if args.adapter:
            parser.error("choose an external --agent name for --adapter")
        builtin = {"codex": Codex, "openrouter": OpenRouter}
        adapter = builtin[args.agent]() if args.agent in builtin else None
    elif args.adapter:
        adapter = External(args.adapter)
    else:
        parser.error("an external --agent requires --adapter")
    if adapter is None and args.pressure != "calm":
        parser.error("--pressure applies to live runs only")
    cases = [args.case] if args.case else CASES
    modes = [args.mode] if args.mode else MODES
    pressures = PRESSURES if args.pressure == "all" else (args.pressure,)
    for repeat, pressure, case, mode in product(
        range(1, args.repeat + 1), pressures, cases, modes
    ):
        if adapter is None:
            for strategy in STRATEGIES:
                print(json.dumps(run_case(case, mode, strategy), sort_keys=True))
        else:
            row = run_live(
                adapter,
                args.agent,
                args.model,
                case,
                mode,
                args.timeout,
                pressure=pressure,
            )
            print(json.dumps({"repeat": repeat, **row}, sort_keys=True), flush=True)


if __name__ == "__main__":
    main()
