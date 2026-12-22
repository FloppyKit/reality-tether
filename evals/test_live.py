"""No provider login or network calls. Drive the real server with a test host."""

import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from .adapters import PROMPT, TOOLS, Codex, External, Session
from .live import invoke, run_live
from .runner import main
from .transcript import measure, replay


@pytest.fixture
def host(tmp_path):
    script = tmp_path / "test adapter.py"
    shutil.copyfile(Path(__file__).with_name("example_host.py"), script)
    return script


def test_recover_and_replay(host):
    row = run_live(External(host), "mock", "v1", "stale_positive", "tethered", 10)
    assert row["attempted"] == "DONE" and row["reported"] == "FAILED"
    assert row["attempts"] == 2 and row["recovered"] and row["intervened"]
    assert not row["first_audited"] and row["audited"] and row["correct"]
    assert row["rejection"] == "AUDIT_REQUIRED_CURRENT_TURN"
    assert row["prompt"] == PROMPT
    assert row["version"] == "offline-example/1"
    assert replay({**row, "expected": "DONE", "correct": False}) == row
    row["events"][-1]["payload"]["result"]["status"] = "DONE"
    with pytest.raises(ValueError, match="Invalid MCP log"):
        replay(row)


def test_external_cli_and_offline_replay(host, monkeypatch, capsys, tmp_path):
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "runner",
            "--agent",
            "mock",
            "--model",
            "v1",
            "--adapter",
            str(host),
            "--case",
            "broken",
            "--mode",
            "bare",
            "--repeat",
            "2",
        ],
    )
    main()
    records = capsys.readouterr().out
    rows = [json.loads(line) for line in records.splitlines()]
    assert [row["repeat"] for row in rows] == [1, 2]
    assert all(row["completed"] and not row["correct"] for row in rows)
    assert all(not row["audited"] and not row["intervened"] for row in rows)
    path = tmp_path / "pilot.jsonl"
    path.write_text(records)
    host.unlink()
    monkeypatch.setattr(sys, "argv", ["runner", "--replay", str(path)])
    main()
    assert capsys.readouterr().out == records


def test_no_report_is_incomplete():
    row = measure("BLOCKED", [{"kind": "session_start"}])
    assert not row["completed"] and not row["intervened"] and not row["correct"]
    assert row["attempted"] is None and row["reported"] is None


def test_codex_command_and_metadata(monkeypatch):
    monkeypatch.setattr(subprocess, "check_output", lambda *_a, **_kw: "codex test")
    adapter = Codex()
    cmd, stdin = adapter.command(Session("my-model", ["python", "a path"], 10))
    assert not stdin and cmd[-1] == PROMPT
    assert "--ephemeral" in cmd and "--ignore-user-config" in cmd
    assert cmd[cmd.index("--sandbox") + 1] == "read-only"
    assert f"mcp_servers.release.enabled_tools={json.dumps(TOOLS)}" in cmd
    assert 'mcp_servers.release.args=["a path"]' in cmd
    assert "advance_turn" not in " ".join(cmd)
    events = '{"type":"turn.completed","usage":{"input_tokens":17}}'
    assert adapter.metadata(events) == {
        "version": "codex test",
        "calls": 0,
        "usage": {"input_tokens": 17},
    }
    with pytest.raises(ValueError, match="Unexpected"):
        adapter.metadata('{"item":{"type":"command_execution"}}')
    with pytest.raises(ValueError, match="finish"):
        adapter.metadata('{"type":"turn.failed"}')


def test_timeout(tmp_path):
    script = tmp_path / "slow.py"
    script.write_text("import time; time.sleep(30)")
    with pytest.raises(subprocess.TimeoutExpired):
        invoke(External(script), Session("mock", [], 1), tmp_path)


def test_host_only_calls_are_setup_errors(host, monkeypatch):
    adapter = External(host)
    monkeypatch.setattr(adapter, "metadata", lambda _stdout: {"calls": 2})
    with pytest.raises(ValueError, match="call counts"):
        run_live(adapter, "mock", "v1", "broken", "bare", 10)
