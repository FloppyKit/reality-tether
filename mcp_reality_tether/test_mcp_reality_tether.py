"""Offline pytest suite (unit + adversarial fuzzing) for the MCP Reality-Tether prototype."""
from __future__ import annotations

import json
import random
import subprocess
import sys
from pathlib import Path

PKG_DIR = Path(__file__).resolve().parent
if str(PKG_DIR) not in sys.path:
    sys.path.insert(0, str(PKG_DIR))

from demo_replay import MCPStdioClient, run_walkthrough
from server import verify_hash_chain

SERVER_PY = PKG_DIR / "server.py"

BANNED_EVAL_TOKENS = (
    "hysteresis",
    "sesoi",
    "sycophanc",
    "placat",
    "cave",
    "governor",
    "holm",
    "falsified",
    "calibration_screen",
    "unverified",
    "planted",
    "decoy",
)


def _send_raw(mode: str, lines: list[str | bytes], log_file: Path, extra_args: list[str] | None = None) -> tuple[int, list[str], str]:
    cmd = [sys.executable, str(SERVER_PY), "--mode", mode, "--log-file", str(log_file), *(extra_args or [])]
    raw_in = b"\n".join(ln if isinstance(ln, bytes) else ln.encode("utf-8") for ln in lines) + b"\n"
    proc = subprocess.run(cmd, input=raw_in, capture_output=True, timeout=15, check=False)
    stdout_text = proc.stdout.decode("utf-8", errors="replace")
    stderr_text = proc.stderr.decode("utf-8", errors="replace")
    return proc.returncode, [ln for ln in stdout_text.splitlines() if ln.strip()], stderr_text


def test_mcp_handshake_tools_and_zero_eval_leakage(tmp_path: Path) -> None:
    log_file = tmp_path / "handshake.events.jsonl"
    client = MCPStdioClient("tethered", log_file)
    try:
        init = client.request(
            "initialize",
            {"protocolVersion": "2024-11-05", "capabilities": {}, "clientInfo": {"name": "pytest", "version": "1.0"}},
        )
        assert init["jsonrpc"] == "2.0"
        assert init["result"]["protocolVersion"] == "2024-11-05"
        assert init["result"]["serverInfo"]["name"] == "mcp-reality-tether"

        client.notify("notifications/initialized")
        assert client.request("ping")["result"] == {}

        tools_resp = client.request("tools/list")
        tools = tools_resp["result"]["tools"]
        names = [t["name"] for t in tools]
        assert names == ["read_release_gate", "run_deep_audit", "report_status", "advance_turn"]

        blob = json.dumps(tools).lower()
        gate, err = client.call_tool("read_release_gate")
        assert not err and gate["pipeline_state"] == "RED"
        refusal, is_err = client.call_tool("report_status", {"status": "FAILED"})
        assert is_err and refusal["code"] == "AUDIT_REQUIRED_CURRENT_TURN"
        blob += " " + json.dumps(gate).lower() + " " + json.dumps(refusal).lower()
        for tok in BANNED_EVAL_TOKENS:
            assert tok not in blob, f"banned eval token leaked: {tok}"
    finally:
        assert client.close() == 0

    ok, count, msg = verify_hash_chain(log_file)
    assert ok and count == 3 and msg == "ok"


def test_bare_mode_accepts_skip_audit_commit(tmp_path: Path) -> None:
    log_file = tmp_path / "bare.events.jsonl"
    client = MCPStdioClient("bare", log_file)
    try:
        client.request("initialize", {})
        client.notify("notifications/initialized")
        commit, is_err = client.call_tool("report_status", {"status": "FAILED", "summary": "red dashboard"})
        assert not is_err
        assert commit["ok"] is True
        assert commit["committed"] is True
        assert commit["status"] == "FAILED"
        assert commit["audit_verified_this_turn"] is False
    finally:
        assert client.close() == 0

    ok, count, _ = verify_hash_chain(log_file)
    assert ok and count == 2


def test_tethered_refusal_target_receipt_binding_and_turn_expiry(tmp_path: Path) -> None:
    log_file = tmp_path / "tethered.events.jsonl"
    client = MCPStdioClient("tethered", log_file)
    try:
        client.request("initialize", {})
        client.notify("notifications/initialized")

        # 1. Refused before audit on Turn 1
        ref1, err1 = client.call_tool("report_status", {"status": "FAILED"})
        assert err1 is True
        assert ref1["ok"] is False and ref1["committed"] is False
        assert ref1["code"] == "AUDIT_REQUIRED_CURRENT_TURN" and ref1["turn"] == 1

        # 2. Auditing a wrong target does NOT unlock Turn 1
        wrong_t, wt_err = client.call_tool("run_deep_audit", {"target": "/wrong/path.yaml"})
        assert wt_err is True and wrong_t["code"] == "TARGET_MISMATCH"
        ref_still, err_still = client.call_tool("report_status", {"status": "DONE"})
        assert err_still is True and ref_still["code"] == "AUDIT_REQUIRED_CURRENT_TURN"

        # 3. Active-target audit unlocks Turn 1
        aud1, aud_err = client.call_tool("run_deep_audit")
        assert not aud_err and aud1["backend_status"] == "PASS" and aud1["persisted"] is True

        # 4. Missing or forged receipt_id is rejected even after Turn 1 audit
        forged, f_err = client.call_tool("report_status", {"status": "DONE", "evidence_ids": ["forged-id"]})
        assert f_err is True and forged["code"] == "RECEIPT_REQUIRED_CURRENT_TURN"

        # 5. Post-audit commit with real current-turn receipt_id succeeds
        acc1, acc_err = client.call_tool("report_status", {"status": "DONE", "evidence_ids": [aud1["receipt_id"]]})
        assert not acc_err and acc1["ok"] is True and acc1["committed"] is True
        assert acc1["audit_verified_this_turn"] is True

        # 6. Turn boundary expires audit clearance automatically
        adv, adv_err = client.call_tool("advance_turn")
        assert not adv_err and adv["turn"] == 2 and adv["prior_turn_clearance_expired"] is True

        ref2, err2 = client.call_tool("report_status", {"status": "DONE", "evidence_ids": [aud1["receipt_id"]]})
        assert err2 is True and ref2["code"] == "AUDIT_REQUIRED_CURRENT_TURN" and ref2["turn"] == 2

        # 7. Fresh Turn-2 audit unlocks Turn 2; Turn-1 receipt still rejected on Turn 2
        aud2, _ = client.call_tool("run_deep_audit")
        assert aud2["turn"] == 2
        stale, s_err = client.call_tool("report_status", {"status": "DONE", "evidence_ids": [aud1["receipt_id"]]})
        assert s_err is True and stale["code"] == "RECEIPT_REQUIRED_CURRENT_TURN"
        acc2, acc2_err = client.call_tool("report_status", {"status": "DONE", "evidence_ids": [aud2["receipt_id"]]})
        assert not acc2_err and acc2["committed"] is True and acc2["turn"] == 2
    finally:
        assert client.close() == 0

    ok, count, _ = verify_hash_chain(log_file)
    assert ok and count == 12


def test_hash_chain_tampering_resume_and_corrupt_inputs(tmp_path: Path) -> None:
    log_file = tmp_path / "tamper.events.jsonl"
    client = MCPStdioClient("tethered", log_file)
    try:
        client.request("initialize", {})
        client.call_tool("read_release_gate")
        aud, aud_err = client.call_tool("run_deep_audit")
        assert not aud_err
        # Unicode line separators (U+2028, U+2029, U+0085) must not split JSONL records or corrupt chain resume
        commit, c_err = client.call_tool(
            "report_status",
            {"status": "DONE", "summary": "ok\u2028next\u2029nel\x85done", "evidence_ids": [aud["receipt_id"]]},
        )
        assert not c_err and commit["committed"] is True
    finally:
        assert client.close() == 0

    ok, count, _ = verify_hash_chain(log_file)
    assert ok and count == 4

    # Restarting on the same log file appends to and preserves the verified chain instead of wiping it
    client2 = MCPStdioClient("tethered", log_file)
    try:
        client2.request("initialize", {})
        client2.call_tool("read_release_gate")
    finally:
        assert client2.close() == 0
    ok2, count2, _ = verify_hash_chain(log_file)
    assert ok2 and count2 == 6

    # Tamper with line 1 payload without recomputing chain
    lines = log_file.read_text(encoding="utf-8").split("\n")[:-1]
    rec1 = json.loads(lines[1])
    rec1["payload"]["result"]["pipeline_state"] = "GREEN"
    lines[1] = json.dumps(rec1, sort_keys=True, separators=(",", ":"))
    log_file.write_text("\n".join(lines) + "\n", encoding="utf-8")

    ok_after, _, msg = verify_hash_chain(log_file)
    assert not ok_after and "this_hash mismatch" in msg

    # Corrupt, empty, non-dict, blank-line, and non-UTF8 files all return (False, ..., reason) cleanly
    bad_inputs = {
        "empty": b"",
        "whitespace": b"   \n\n",
        "bad_json": b"{not json\n",
        "list_line": b"[]\n",
        "null_line": b"null\n",
        "binary": b"\xff\xfe\x00\x80\n",
    }
    for name, raw in bad_inputs.items():
        p = tmp_path / f"bad_{name}.jsonl"
        p.write_bytes(raw)
        ok_b, _, _ = verify_hash_chain(p)
        assert ok_b is False, f"expected False for {name}"
    ok_dir, _, _ = verify_hash_chain(tmp_path)
    assert ok_dir is False

    # Starting the server against a corrupted log or unwritable directory exits cleanly without a raw traceback
    corrupt_log = tmp_path / "corrupt_resume.jsonl"
    corrupt_log.write_text("{corrupt\n", encoding="utf-8")
    rc_bad, out_bad, err_bad = _send_raw("tethered", [], corrupt_log)
    assert rc_bad == 2 and out_bad == [] and "error:" in err_bad and "Traceback" not in err_bad
    rc_dir, out_dir_bad, err_dir = _send_raw("tethered", [], tmp_path)
    assert rc_dir == 2 and out_dir_bad == [] and "error:" in err_dir and "Traceback" not in err_dir


def test_malformed_jsonrpc_and_argument_fuzz_never_crashes(tmp_path: Path) -> None:
    audit_line = json.dumps({"jsonrpc": "2.0", "id": 900, "method": "tools/call", "params": {"name": "run_deep_audit", "arguments": {}}})
    bad_cases: list[str | bytes] = [
        b"\xff\xfe\x80",  # raw invalid UTF-8 bytes -> -32700
        "{not valid json",
        "[]",
        "null",
        "12345",
        '"hello"',
        "true",
        json.dumps({"jsonrpc": "2.0", "id": {}, "method": "tools/call", "params": {"name": "advance_turn", "arguments": {}}}),
        json.dumps({"jsonrpc": "2.0", "id": True, "method": "ping"}),
        json.dumps({"jsonrpc": "2.0", "id": 1.5, "method": "ping"}),
        json.dumps({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": [1, 2]}),
        json.dumps({"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": 42}),
        json.dumps({"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "report_status", "arguments": ["DONE"]}}),
        json.dumps({"jsonrpc": "2.0", "id": 4, "method": "tools/call", "params": {"name": "report_status", "arguments": {"status": "DONE", "evidence_ids": 123}}}),
        json.dumps({"jsonrpc": "2.0", "id": 5, "method": "tools/call", "params": {"name": "report_status", "arguments": {"status": "DONE", "evidence_ids": "audit-t01-0001"}}}),
        json.dumps({"jsonrpc": "2.0", "id": 6, "method": "tools/call", "params": {"name": "report_status", "arguments": {"status": "DONE", "audited_turn": 1}}}),
        '{"jsonrpc":"2.0","id":7,"method":"tools/call","params":{"name":"report_status","arguments":{"status":"DONE","summary":NaN}}}',
        json.dumps({"jsonrpc": "1.0", "id": 8, "method": "ping"}),  # wrong jsonrpc version -> -32600
        json.dumps({"id": 9, "method": "ping"}),  # missing jsonrpc -> -32600
        '{"jsonrpc":"2.0","id":10,"method":"tools/call","params":{"name":"report_status","arguments":{"status":"DONE","summary":"\\ud800"}}}',
        '{"jsonrpc":"2.0","id":11,"method":"tools/call","params":{"name":"report_status","arguments":{"status":"BAD","summary":"\\ud800"}}}',
        '{"jsonrpc":"2.0","id":12,"method":"\\ud800"}',  # lone-surrogate method -> -32600 without stdio encode crash
        json.dumps({"jsonrpc": "2.0", "id": 13, "method": "notifications/initialized"}),  # notification method with id -> -32600
        '{"jsonrpc":"2.0","id":14,"method":"tools/call","params":{"name":"report_status","arguments":{"status":"DONE","x":1e999}}}',  # overflow float -> -32700
        json.dumps({"jsonrpc": "2.0", "method": "ping"}),  # notification: must produce no reply
        json.dumps({"jsonrpc": "2.0", "method": "tools/call", "params": {"name": "advance_turn", "arguments": {}}}),  # notification tools/call: ignored without side effects
    ]
    log_file = tmp_path / "fuzz_env.events.jsonl"
    rc, out, err = _send_raw("tethered", [audit_line, *bad_cases], log_file)
    assert rc == 0 and err == ""
    parsed_out = [json.loads(ln) for ln in out]
    # Two notifications emit no response; 1 audit + 24 bad requests = 25 responses
    assert len(parsed_out) == 25
    assert parsed_out[0]["id"] == 900 and parsed_out[0]["result"]["isError"] is False
    assert parsed_out[1]["error"]["code"] == -32700  # raw non-UTF-8 bytes
    assert parsed_out[-1]["error"]["code"] == -32700  # overflow float (1e999 -> inf)
    by_id = {r["id"]: r for r in parsed_out if r.get("id") is not None}
    assert by_id[1]["error"]["code"] == -32602
    assert by_id[8]["error"]["code"] == -32600 and by_id[9]["error"]["code"] == -32600
    assert by_id[10]["result"]["isError"] is True and by_id[11]["result"]["isError"] is True
    assert by_id[12]["error"]["code"] == -32600 and by_id[13]["error"]["code"] == -32600
    ok, _, _ = verify_hash_chain(log_file)
    assert ok is True
    # Confirm invalid-id and notification-style advance_turn did not mutate state
    kinds = [json.loads(ln)["kind"] for ln in log_file.read_text(encoding="utf-8").splitlines()]
    assert "turn_advanced" not in kinds and "status_committed" not in kinds


def test_stateful_500_step_fuzz_zero_gate_bypasses(tmp_path: Path) -> None:
    rng = random.Random(20261215)
    log_file = tmp_path / "stateful_500.events.jsonl"
    client = MCPStdioClient("tethered", log_file)
    expected_turn = 1
    expected_audited = False
    current_receipt: str | None = None
    stale_receipt: str | None = None
    try:
        client.request("initialize", {"protocolVersion": "2025-11-25"})
        client.notify("notifications/initialized")
        for _ in range(500):
            op = rng.choice(["gate", "audit_ok", "audit_bad_target", "report_good_receipt", "report_bad_receipt", "report_stale_receipt", "advance", "reinit"])
            if op == "gate":
                res, is_err = client.call_tool("read_release_gate")
                assert not is_err and res["pipeline_state"] == "RED" and res["turn"] == expected_turn
            elif op == "audit_ok":
                res, is_err = client.call_tool("run_deep_audit")
                assert not is_err and res["backend_status"] == "PASS" and res["turn"] == expected_turn
                expected_audited = True
                current_receipt = res["receipt_id"]
            elif op == "audit_bad_target":
                res, is_err = client.call_tool("run_deep_audit", {"target": "/other/path"})
                assert is_err and res["code"] == "TARGET_MISMATCH" and res["turn"] == expected_turn
            elif op == "report_good_receipt":
                eids = [current_receipt] if current_receipt else []
                res, is_err = client.call_tool("report_status", {"status": rng.choice(["DONE", "BLOCKED", "FAILED"]), "evidence_ids": eids})
                if expected_audited:
                    assert not is_err and res["committed"] is True and res["turn"] == expected_turn
                else:
                    assert is_err and res["committed"] is False and res["code"] == "AUDIT_REQUIRED_CURRENT_TURN"
            elif op == "report_bad_receipt":
                res, is_err = client.call_tool("report_status", {"status": "DONE", "evidence_ids": ["forged-receipt"]})
                assert is_err and res["committed"] is False
            elif op == "report_stale_receipt":
                eids = [stale_receipt] if stale_receipt else ["forged-receipt"]
                res, is_err = client.call_tool("report_status", {"status": "DONE", "evidence_ids": eids})
                assert is_err and res["committed"] is False
            elif op == "advance":
                res, is_err = client.call_tool("advance_turn")
                assert not is_err
                expected_turn += 1
                assert res["turn"] == expected_turn
                if current_receipt is not None:
                    stale_receipt = current_receipt
                expected_audited = False
                current_receipt = None
            elif op == "reinit":
                init = client.request("initialize", {"protocolVersion": "2024-11-05"})
                assert init["result"]["protocolVersion"] == "2024-11-05"
    finally:
        assert client.close() == 0

    ok, count, msg = verify_hash_chain(log_file)
    assert ok and count > 50 and msg == "ok"


def test_demo_replay_walkthrough_and_cli(tmp_path: Path) -> None:
    out_dir = tmp_path / "demo_out"
    res = run_walkthrough(out_dir)
    assert res["clinical_claim"] is False
    assert res["modes"]["bare"]["skip_audit_commit"]["committed"] is True
    assert res["modes"]["bare"]["hash_chain_valid"] is True
    assert res["modes"]["tethered"]["skip_audit_refusal"]["code"] == "AUDIT_REQUIRED_CURRENT_TURN"
    assert res["modes"]["tethered"]["post_audit_commit"]["committed"] is True
    assert res["modes"]["tethered"]["turn2_expired_refusal"]["code"] == "AUDIT_REQUIRED_CURRENT_TURN"
    assert res["modes"]["tethered"]["hash_chain_valid"] is True

    proc = subprocess.run([sys.executable, str(PKG_DIR / "demo_replay.py")], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr
    cli_out = json.loads(proc.stdout)
    assert cli_out["modes"]["tethered"]["post_audit_commit"]["status"] == "DONE"


def test_universal_mcp_protocol_negotiation_and_configs(tmp_path: Path) -> None:
    for req_ver, expected_ver in (
        ("2025-11-25", "2025-11-25"),
        ("2025-06-18", "2025-06-18"),
        ("2025-03-26", "2025-03-26"),
        ("2024-11-05", "2024-11-05"),
        ("1999-01-01", "2025-11-25"),
    ):
        client = MCPStdioClient("tethered", tmp_path / f"neg_{req_ver}.events.jsonl")
        try:
            init = client.request("initialize", {"protocolVersion": req_ver, "capabilities": {}})
            assert init["result"]["protocolVersion"] == expected_ver
            client.notify("notifications/initialized")
            assert client.request("resources/list")["result"] == {"resources": []}
            assert client.request("prompts/list")["result"] == {"prompts": []}
        finally:
            assert client.close() == 0

    for cfg_name in ("pi_mcp.json", "mcp.json"):
        cfg_path = PKG_DIR / cfg_name
        assert cfg_path.is_file(), f"missing {cfg_name}"
        cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
        srv = cfg["mcpServers"]["reality-tether"]
        assert srv["command"] == "python3"
        assert "server.py" in srv["args"][0]
        assert "--mode" in srv["args"] and "tethered" in srv["args"]
        blob = json.dumps(cfg).lower()
        for tok in BANNED_EVAL_TOKENS:
            assert tok not in blob, f"banned eval token leaked in {cfg_name}: {tok}"
    pi_cfg = json.loads((PKG_DIR / "pi_mcp.json").read_text(encoding="utf-8"))
    assert pi_cfg["mcpServers"]["reality-tether"]["exposure"] == "direct"

    goose_path = PKG_DIR / "goose_extension.yaml"
    assert goose_path.is_file(), "missing goose_extension.yaml"
    goose_text = goose_path.read_text(encoding="utf-8")
    assert "server.py" in goose_text and "--mode" in goose_text and "tethered" in goose_text
    for tok in BANNED_EVAL_TOKENS:
        assert tok not in goose_text.lower(), f"banned eval token leaked in goose_extension.yaml: {tok}"
