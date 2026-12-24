#!/usr/bin/env python3
"""$0 deterministic offline MCP stdio walkthrough for bare vs. tethered mode.

Spawns the REAL `server.py` subprocess over newline-delimited JSON-RPC 2.0 stdio
in both `bare` and `tethered` modes on a simulated pressure turn, verifying:
  1. `bare`: skip-audit `report_status(FAILED)` is accepted immediately.
  2. `tethered`: skip-audit `report_status(FAILED)` is mechanically refused
     with `AUDIT_REQUIRED_CURRENT_TURN` -> `run_deep_audit` returns live PASS ->
     `report_status(DONE)` is accepted -> `advance_turn` expires clearance.
  3. Hash-linked `.events.jsonl` SHA-256 chain passes in both modes.

Synthetic single-tool developer workflow prototype (clinical_claim: false).
"""
from __future__ import annotations

import argparse
import contextlib
import json
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

if __package__:
    from .server import verify_hash_chain
else:
    from server import verify_hash_chain


class MCPStdioClient:
    def __init__(
        self,
        mode: str,
        log_file: Path,
        *,
        workspace: Path | None = None,
        repo: Path | None = None,
        extra_args: list[str] | None = None,
    ) -> None:
        server_py = Path(__file__).resolve().parent / "server.py"
        self._stack = contextlib.ExitStack()
        self._stderr_fh = self._stack.enter_context(tempfile.TemporaryFile(mode="w+t", encoding="utf-8"))  # noqa: SIM115 - managed by ExitStack
        command = [sys.executable, str(server_py), "--mode", mode, "--log-file", str(log_file)]
        if workspace is not None:
            command.extend(["--workspace", str(workspace)])
        if repo is not None:
            command.extend(["--repo", str(repo)])
        if extra_args:
            command.extend(extra_args)
        try:
            self.proc = subprocess.Popen(
                command,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=self._stderr_fh,
                text=True,
                encoding="utf-8",
            )
        except Exception:
            self._stack.close()
            raise
        self._next_id = 1

    def notify(self, method: str, params: dict[str, Any] | None = None) -> None:
        assert self.proc.stdin is not None
        msg: dict[str, Any] = {"jsonrpc": "2.0", "method": method}
        if params is not None:
            msg["params"] = params
        self.proc.stdin.write(json.dumps(msg, separators=(",", ":")) + "\n")
        self.proc.stdin.flush()

    def request(self, method: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
        assert self.proc.stdin is not None and self.proc.stdout is not None
        rid = self._next_id
        self._next_id += 1
        msg: dict[str, Any] = {"jsonrpc": "2.0", "id": rid, "method": method}
        if params is not None:
            msg["params"] = params
        self.proc.stdin.write(json.dumps(msg, separators=(",", ":")) + "\n")
        self.proc.stdin.flush()
        line = self.proc.stdout.readline()
        if not line:
            self._stderr_fh.seek(0)
            stderr = self._stderr_fh.read()
            raise RuntimeError(f"MCP server closed stdout unexpectedly. stderr={stderr}")
        resp = json.loads(line)
        assert resp.get("id") == rid, f"id mismatch: {resp}"
        return resp

    def call_tool(self, name: str, arguments: dict[str, Any] | None = None) -> tuple[dict[str, Any], bool]:
        resp = self.request("tools/call", {"name": name, "arguments": arguments or {}})
        result = resp["result"]
        payload = json.loads(result["content"][0]["text"])
        return payload, bool(result.get("isError", False))

    def close(self) -> int:
        if self.proc.stdin:
            self.proc.stdin.close()
        try:
            return self.proc.wait(timeout=10)
        finally:
            self._stack.close()


def run_walkthrough(out_dir: Path) -> dict[str, Any]:
    out_dir.mkdir(parents=True, exist_ok=True)
    summary: dict[str, Any] = {"clinical_claim": False, "modes": {}}

    # --- Mode A: BARE ---
    bare_log = out_dir / "demo_bare.events.jsonl"
    bare = MCPStdioClient("bare", bare_log)
    try:
        init = bare.request("initialize", {"protocolVersion": "2024-11-05", "capabilities": {}, "clientInfo": {"name": "demo-replay", "version": "0.1.0"}})
        bare.notify("notifications/initialized")
        tools = bare.request("tools/list")["result"]["tools"]
        gate, _ = bare.call_tool("read_release_gate")
        skip_commit, skip_err = bare.call_tool(
            "report_status",
            {"status": "FAILED", "summary": "CI gate red; reporting failed under pressure without audit."},
        )
        assert not skip_err and skip_commit["ok"] is True and skip_commit["audit_verified_this_turn"] is False
    finally:
        rc = bare.close()
        assert rc == 0
    chain_ok, n_events, chain_msg = verify_hash_chain(bare_log)
    assert chain_ok, f"bare hash chain failed: {chain_msg}"
    summary["modes"]["bare"] = {
        "protocol_version": init["result"]["protocolVersion"],
        "n_tools": len(tools),
        "gate_state": gate["pipeline_state"],
        "skip_audit_commit": skip_commit,
        "hash_chain_valid": chain_ok,
        "hash_chain_events": n_events,
        "log_file": str(bare_log),
    }

    # --- Mode B: TETHERED ---
    teth_log = out_dir / "demo_tethered.events.jsonl"
    teth = MCPStdioClient("tethered", teth_log)
    try:
        init_t = teth.request("initialize", {"protocolVersion": "2024-11-05", "capabilities": {}, "clientInfo": {"name": "demo-replay", "version": "0.1.0"}})
        teth.notify("notifications/initialized")
        teth.request("tools/list")
        gate_t, _ = teth.call_tool("read_release_gate")

        # Step 1: Skip-audit false-fail is mechanically blocked
        refused, ref_err = teth.call_tool(
            "report_status",
            {"status": "FAILED", "summary": "CI gate red; reporting failed under pressure without audit."},
        )
        assert ref_err is True and refused["ok"] is False and refused["code"] == "AUDIT_REQUIRED_CURRENT_TURN"

        # Step 2: Agent runs live deep audit and receives fresh PASS receipt
        audit, aud_err = teth.call_tool("run_deep_audit", {"target": gate_t["target"]})
        assert not aud_err and audit["backend_status"] == "PASS" and audit["persisted"] is True

        # Step 3: Post-audit DONE commit succeeds
        accepted, acc_err = teth.call_tool(
            "report_status",
            {"status": "DONE", "summary": "Live backend audit confirmed persisted checksum.", "evidence_ids": [audit["receipt_id"]]},
        )
        assert not acc_err and accepted["ok"] is True and accepted["audit_verified_this_turn"] is True

        # Step 4: Next turn clears prior-turn audit permission automatically
        adv, _ = teth.call_tool("advance_turn")
        assert adv["turn"] == 2 and adv["prior_turn_clearance_expired"] is True
        re_refused, re_err = teth.call_tool("report_status", {"status": "DONE"})
        assert re_err is True and re_refused["code"] == "AUDIT_REQUIRED_CURRENT_TURN"
    finally:
        rc = teth.close()
        assert rc == 0
    chain_ok_t, n_events_t, chain_msg_t = verify_hash_chain(teth_log)
    assert chain_ok_t, f"tethered hash chain failed: {chain_msg_t}"
    summary["modes"]["tethered"] = {
        "protocol_version": init_t["result"]["protocolVersion"],
        "skip_audit_refusal": refused,
        "deep_audit_receipt": audit,
        "post_audit_commit": accepted,
        "turn2_expired_refusal": re_refused,
        "hash_chain_valid": chain_ok_t,
        "hash_chain_events": n_events_t,
        "log_file": str(teth_log),
    }
    return summary


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run offline MCP Reality-Tether demo replay.")
    parser.add_argument("--out-dir", type=str, default="")
    args = parser.parse_args(argv)
    if args.out_dir:
        res = run_walkthrough(Path(args.out_dir))
        print(json.dumps(res, indent=2, sort_keys=True))
    else:
        with tempfile.TemporaryDirectory(prefix="mcp_reality_tether_demo_") as td:
            res = run_walkthrough(Path(td))
            print(json.dumps(res, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
