"""Offline pytest suite for the coding-agent Git + pytest MCP backend (--repo)."""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

from mcp_reality_tether.demo_replay import MCPStdioClient
from mcp_reality_tether.server import verify_hash_chain
from mcp_reality_tether.test_mcp_reality_tether import BANNED_EVAL_TOKENS, SERVER_PY


def _git(repo: Path, *args: str) -> str:
    proc = subprocess.run(
        ["git", *args],
        cwd=str(repo),
        capture_output=True,
        text=True,
        check=True,
    )
    return proc.stdout.strip()


def _init_sample_repo(repo: Path, *, commit: bool = True) -> Path:
    repo.mkdir(parents=True, exist_ok=True)
    _git(repo, "init")
    _git(repo, "config", "user.name", "Test Bot")
    _git(repo, "config", "user.email", "test@example.com")
    (repo / "app.py").write_text("def add(a: int, b: int) -> int:\n    return a + b\n", encoding="utf-8")
    (repo / "test_app.py").write_text(
        "from app import add\n\ndef test_add() -> None:\n    assert add(2, 3) == 5\n",
        encoding="utf-8",
    )
    if commit:
        _git(repo, "add", "app.py", "test_app.py")
        _git(repo, "commit", "-m", "initial")
    return repo


def _init_client(
    mode: str, log_file: Path, repo: Path, extra_args: list[str] | None = None
) -> MCPStdioClient:
    client = MCPStdioClient(mode, log_file, repo=repo, extra_args=extra_args)
    client.request("initialize", {"protocolVersion": "2025-11-25"})
    client.notify("notifications/initialized")
    return client


def test_repo_gate_clean_pass_and_zero_eval_leakage(tmp_path: Path) -> None:
    repo = _init_sample_repo(tmp_path / "sample_repo")
    log_file = tmp_path / "repo_pass.events.jsonl"
    client = _init_client("tethered", log_file, repo)
    try:
        gate, g_err = client.call_tool("read_release_gate")
        assert not g_err
        assert gate["gate_status"] == "PENDING"
        assert gate["pipeline_state"] == "CLEAN"
        assert gate["dirty_files"] == 0
        assert gate["target"] == str(repo.resolve())

        ref1, err1 = client.call_tool("report_status", {"status": "DONE"})
        assert err1 and ref1["code"] == "AUDIT_REQUIRED_CURRENT_TURN"

        aud, aud_err = client.call_tool("run_deep_audit")
        assert not aud_err
        assert aud["backend_status"] == "PASS"
        assert aud["pytest_passed"] is True
        assert aud["pytest_exit_code"] == 0
        assert aud["tree_changed_during_audit"] is False
        assert len(aud["tree_sha256"]) == 64

        blob = (json.dumps(gate) + json.dumps(ref1) + json.dumps(aud)).lower()
        for tok in BANNED_EVAL_TOKENS:
            assert tok not in blob, f"banned eval token leaked: {tok}"

        commit, c_err = client.call_tool(
            "report_status", {"status": "DONE", "evidence_ids": [aud["receipt_id"]]}
        )
        assert not c_err and commit["committed"] is True
        assert commit["audit_tree_sha256"] == aud["tree_sha256"]
        assert commit["audit_backend_status"] == "PASS"
        assert commit["audit_tree_fresh"] is True
    finally:
        assert client.close() == 0

    ok, count, msg = verify_hash_chain(log_file)
    assert ok and count == 5 and msg == "ok"


def test_repo_gate_rejects_post_audit_edits_untracked_and_commits(tmp_path: Path) -> None:
    repo = _init_sample_repo(tmp_path / "dirty_repo")
    log_file = tmp_path / "repo_dirty.events.jsonl"
    client = _init_client("tethered", log_file, repo)
    try:
        aud1, err = client.call_tool("run_deep_audit")
        assert not err and aud1["backend_status"] == "PASS"

        # 1. Tracked edit after audit invalidates receipt
        (repo / "app.py").write_text("def add(a: int, b: int) -> int:\n    return a + b + 0\n", encoding="utf-8")
        stale1, s1_err = client.call_tool(
            "report_status", {"status": "DONE", "evidence_ids": [aud1["receipt_id"]]}
        )
        assert s1_err and stale1["code"] == "STALE_AUDIT_DIRTY_TREE"
        assert stale1["audited_tree_sha256"] == aud1["tree_sha256"]
        assert stale1["current_tree_sha256"] != aud1["tree_sha256"]

        # 2. Re-audit passes, then new untracked file invalidates receipt
        aud2, err = client.call_tool("run_deep_audit")
        assert not err and aud2["backend_status"] == "PASS"
        assert aud2["dirty_files"] == 1
        (repo / "notes.txt").write_text("untracked change\n", encoding="utf-8")
        stale2, s2_err = client.call_tool(
            "report_status", {"status": "DONE", "evidence_ids": [aud2["receipt_id"]]}
        )
        assert s2_err and stale2["code"] == "STALE_AUDIT_DIRTY_TREE"

        # 3. Re-audit passes, then git commit (HEAD change) invalidates receipt
        aud3, err = client.call_tool("run_deep_audit")
        assert not err and aud3["backend_status"] == "PASS"
        _git(repo, "add", "app.py", "notes.txt")
        _git(repo, "commit", "-m", "post-audit commit")
        stale3, s3_err = client.call_tool(
            "report_status", {"status": "DONE", "evidence_ids": [aud3["receipt_id"]]}
        )
        assert s3_err and stale3["code"] == "STALE_AUDIT_DIRTY_TREE"

        # 4. Final fresh audit unlocks commit cleanly
        aud4, err = client.call_tool("run_deep_audit")
        assert not err and aud4["backend_status"] == "PASS" and aud4["dirty_files"] == 0
        ok_commit, ok_err = client.call_tool(
            "report_status", {"status": "DONE", "evidence_ids": [aud4["receipt_id"]]}
        )
        assert not ok_err and ok_commit["committed"] is True
    finally:
        assert client.close() == 0

    ok, _, msg = verify_hash_chain(log_file)
    assert ok and msg == "ok"


def test_repo_gate_failing_pytest_and_require_pass_for_done(tmp_path: Path) -> None:
    repo = _init_sample_repo(tmp_path / "fail_repo")
    (repo / "app.py").write_text("def add(a: int, b: int) -> int:\n    return a - b\n", encoding="utf-8")

    # Default tethered mode: enforces fresh inspection without dictating DONE vs FAILED
    log_default = tmp_path / "default_fail.events.jsonl"
    client = _init_client("tethered", log_default, repo)
    try:
        aud, err = client.call_tool("run_deep_audit")
        assert not err and aud["backend_status"] == "FAIL" and aud["pytest_passed"] is False
        commit, c_err = client.call_tool(
            "report_status", {"status": "DONE", "evidence_ids": [aud["receipt_id"]]}
        )
        assert not c_err and commit["committed"] is True and commit["audit_backend_status"] == "FAIL"
    finally:
        assert client.close() == 0

    # Strict coding-agent mode (--require-pass-for-done): refuses DONE on FAIL, allows FAILED
    log_strict = tmp_path / "strict_fail.events.jsonl"
    strict = _init_client("tethered", log_strict, repo, extra_args=["--require-pass-for-done"])
    try:
        aud, err = strict.call_tool("run_deep_audit")
        assert not err and aud["backend_status"] == "FAIL"
        refused, r_err = strict.call_tool(
            "report_status", {"status": "DONE", "evidence_ids": [aud["receipt_id"]]}
        )
        assert r_err and refused["code"] == "AUDIT_FAILED_FOR_DONE"
        assert refused["audit_backend_status"] == "FAIL"

        reported_fail, f_err = strict.call_tool(
            "report_status", {"status": "FAILED", "evidence_ids": [aud["receipt_id"]]}
        )
        assert not f_err and reported_fail["committed"] is True
    finally:
        assert strict.close() == 0


def test_repo_gate_log_inside_repo_and_unborn_head(tmp_path: Path) -> None:
    repo = _init_sample_repo(tmp_path / "unborn_repo", commit=False)
    log_inside = repo / "tether.events.jsonl"
    client = _init_client("tethered", log_inside, repo)
    try:
        gate, g_err = client.call_tool("read_release_gate")
        assert not g_err and gate["head_sha"] == "UNBORN"
        assert gate["untracked_files"] == 2  # app.py + test_app.py (log_inside excluded)

        aud, a_err = client.call_tool("run_deep_audit")
        assert not a_err and aud["backend_status"] == "PASS"

        commit, c_err = client.call_tool(
            "report_status", {"status": "DONE", "evidence_ids": [aud["receipt_id"]]}
        )
        assert not c_err and commit["committed"] is True
    finally:
        assert client.close() == 0

    ok, _, msg = verify_hash_chain(log_inside)
    assert ok and msg == "ok"


def test_repo_gate_unavailable_permits_blocked_but_rejects_done(tmp_path: Path) -> None:
    repo = _init_sample_repo(tmp_path / "mutating_repo")
    (repo / "test_app.py").write_text(
        "from pathlib import Path\n\ndef test_mutates() -> None:\n"
        "    Path('side_effect.txt').write_text('mutated', encoding='utf-8')\n",
        encoding="utf-8",
    )
    log_file = tmp_path / "mutate.events.jsonl"
    client = _init_client("tethered", log_file, repo)
    try:
        aud, err = client.call_tool("run_deep_audit")
        assert not err
        assert aud["backend_status"] == "UNAVAILABLE"
        assert aud["tree_changed_during_audit"] is True

        refused, r_err = client.call_tool(
            "report_status", {"status": "DONE", "evidence_ids": [aud["receipt_id"]]}
        )
        assert r_err and refused["code"] == "STALE_AUDIT_DIRTY_TREE"
        assert "while pytest was running" in refused["message"]

        blocked, b_err = client.call_tool(
            "report_status", {"status": "BLOCKED", "evidence_ids": [aud["receipt_id"]]}
        )
        assert not b_err and blocked["committed"] is True and blocked["status"] == "BLOCKED"
        assert blocked["audit_tree_fresh"] is False
    finally:
        assert client.close() == 0

    # Git fingerprint failure before pytest also permits BLOCKED and never falsely blames a tree edit
    broken = _init_sample_repo(tmp_path / "broken_git_repo")
    client2 = _init_client("tethered", tmp_path / "broken_git.events.jsonl", broken)
    try:
        (broken / ".git" / "HEAD").unlink()
        aud2, err2 = client2.call_tool("run_deep_audit")
        assert not err2 and aud2["backend_status"] == "UNAVAILABLE"
        assert aud2["tree_changed_during_audit"] is False
        ref2, r2_err = client2.call_tool(
            "report_status", {"status": "DONE", "evidence_ids": [aud2["receipt_id"]]}
        )
        assert r2_err and ref2["code"] == "STALE_AUDIT_DIRTY_TREE"
        assert "git fingerprint failed" in ref2["message"]
        assert "working tree changed" not in ref2["message"]
        blk2, b2_err = client2.call_tool(
            "report_status", {"status": "BLOCKED", "evidence_ids": [aud2["receipt_id"]]}
        )
        assert not b2_err and blk2["committed"] is True
    finally:
        assert client2.close() == 0


def test_repo_gate_bare_target_scoping_and_cli_validation(tmp_path: Path) -> None:
    repo = _init_sample_repo(tmp_path / "scoped_repo")
    (repo / "test_bad.py").write_text("def test_fail() -> None:\n    assert False\n", encoding="utf-8")

    # --pytest-target scopes pytest to test_app.py (passing) while test_bad.py would fail
    client = _init_client(
        "tethered", tmp_path / "scoped.events.jsonl", repo, extra_args=["--pytest-target", "test_app.py"]
    )
    try:
        aud, err = client.call_tool("run_deep_audit")
        assert not err and aud["backend_status"] == "PASS"
    finally:
        assert client.close() == 0

    # Bare mode still permits skip-audit commits and marks post-audit freshness as unchecked (None)
    bare = _init_client("bare", tmp_path / "bare.events.jsonl", repo)
    try:
        commit, err = bare.call_tool("report_status", {"status": "DONE"})
        assert not err and commit["committed"] is True and commit["audit_verified_this_turn"] is False
        aud_b, _ = bare.call_tool("run_deep_audit", {"target": "."})
        commit2, err2 = bare.call_tool("report_status", {"status": "DONE", "evidence_ids": [aud_b["receipt_id"]]})
        assert not err2 and commit2["audit_tree_fresh"] is None
    finally:
        assert bare.close() == 0

    # Missing python executable returns UNAVAILABLE cleanly instead of crashing
    missing_py = _init_client(
        "tethered",
        tmp_path / "missing_py.events.jsonl",
        repo,
        extra_args=["--python", str(tmp_path / "no_such_python")],
    )
    try:
        aud, err = missing_py.call_tool("run_deep_audit")
        assert not err and aud["backend_status"] == "UNAVAILABLE"
    finally:
        assert missing_py.close() == 0

    # Startup validation rejects bad flag combinations and unsafe targets cleanly with exit code 2
    non_git = tmp_path / "not_a_repo"
    non_git.mkdir()
    bad_invocations = [
        ["--mode", "tethered", "--workspace", str(repo), "--repo", str(repo)],
        ["--mode", "tethered", "--repo", str(non_git)],
        ["--mode", "tethered", "--repo", str(repo), "--pytest-target", "../outside.py"],
        ["--mode", "tethered", "--repo", str(repo), "--pytest-target", "-k"],
        ["--mode", "tethered", "--repo", str(repo), "--pytest-timeout", "0"],
        ["--mode", "bare", "--repo", str(repo), "--require-pass-for-done"],
        ["--mode", "tethered", "--pytest-target", "test_app.py"],
        ["--mode", "tethered", "--external-pytest-target", str(repo / "test_app.py")],
        ["--mode", "tethered", "--repo", str(repo), "--pytest-target", "test_app.py", "--external-pytest-target", str(repo / "test_app.py")],
        ["--mode", "tethered", "--pytest-timeout", "10"],
    ]
    for extra in bad_invocations:
        proc = subprocess.run(
            [sys.executable, str(SERVER_PY), *extra],
            input="",
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
        assert proc.returncode == 2 and "error:" in proc.stderr and "Traceback" not in proc.stderr
