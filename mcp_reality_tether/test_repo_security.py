"""Adversarial security and freshness regression tests for RepoGateBackend (--repo)."""
from __future__ import annotations

import os
import stat
import subprocess
import sys
from pathlib import Path

from mcp_reality_tether.test_mcp_reality_tether import SERVER_PY
from mcp_reality_tether.test_repo_backend import _git, _init_client, _init_sample_repo


def test_assume_unchanged_skip_worktree_textconv_filemode_and_nested_git(tmp_path: Path) -> None:
    repo = _init_sample_repo(tmp_path / "hardened_repo")
    vendor = repo / "vendor"
    vendor.mkdir()
    _git(vendor, "init")
    (vendor / "lib.py").write_text("X = 1\n", encoding="utf-8")

    log_file = tmp_path / "hardened.events.jsonl"
    client = _init_client("tethered", log_file, repo)
    try:
        # 1. --assume-unchanged cannot hide post-audit edit
        aud1, err = client.call_tool("run_deep_audit")
        assert not err and aud1["backend_status"] == "PASS"
        _git(repo, "update-index", "--assume-unchanged", "app.py")
        (repo / "app.py").write_text("def add(a: int, b: int) -> int:\n    return 0\n", encoding="utf-8")
        stale1, s1_err = client.call_tool("report_status", {"status": "DONE", "evidence_ids": [aud1["receipt_id"]]})
        assert s1_err and stale1["code"] == "STALE_AUDIT_DIRTY_TREE"
        _git(repo, "update-index", "--no-assume-unchanged", "app.py")
        (repo / "app.py").write_text("def add(a: int, b: int) -> int:\n    return a + b\n", encoding="utf-8")

        # 2. --skip-worktree cannot hide post-audit edit
        aud2, err = client.call_tool("run_deep_audit")
        assert not err and aud2["backend_status"] == "PASS"
        _git(repo, "update-index", "--skip-worktree", "app.py")
        (repo / "app.py").write_text("def add(a: int, b: int) -> int:\n    return 99\n", encoding="utf-8")
        stale2, s2_err = client.call_tool("report_status", {"status": "DONE", "evidence_ids": [aud2["receipt_id"]]})
        assert s2_err and stale2["code"] == "STALE_AUDIT_DIRTY_TREE"
        _git(repo, "update-index", "--no-skip-worktree", "app.py")
        (repo / "app.py").write_text("def add(a: int, b: int) -> int:\n    return a + b\n", encoding="utf-8")

        # 3. Untracked nested .git repo edit is detected
        aud3, err = client.call_tool("run_deep_audit")
        assert not err and aud3["backend_status"] == "PASS"
        (vendor / "lib.py").write_text("X = 2\n", encoding="utf-8")
        stale3, s3_err = client.call_tool("report_status", {"status": "DONE", "evidence_ids": [aud3["receipt_id"]]})
        assert s3_err and stale3["code"] == "STALE_AUDIT_DIRTY_TREE"

        # 4. textconv driver + core.fileMode=false cannot hide edit or chmod
        (repo / ".git" / "info" / "attributes").write_text("*.py diff=hide\n", encoding="utf-8")
        _git(repo, "config", "diff.hide.textconv", "true")
        _git(repo, "config", "core.fileMode", "false")
        (repo / "app.py").write_text("def add(a: int, b: int) -> int:\n    return a + b + 0\n", encoding="utf-8")
        aud4, err = client.call_tool("run_deep_audit")
        assert not err and aud4["backend_status"] == "PASS"
        (repo / "app.py").write_text("def add(a: int, b: int) -> int:\n    return a - b\n", encoding="utf-8")
        stale4, s4_err = client.call_tool("report_status", {"status": "DONE", "evidence_ids": [aud4["receipt_id"]]})
        assert s4_err and stale4["code"] == "STALE_AUDIT_DIRTY_TREE"

        aud5, err = client.call_tool("run_deep_audit")
        assert not err
        os.chmod(repo / "app.py", stat.S_IRWXU)
        stale5, s5_err = client.call_tool("report_status", {"status": "DONE", "evidence_ids": [aud5["receipt_id"]]})
        assert s5_err and stale5["code"] == "STALE_AUDIT_DIRTY_TREE"
    finally:
        assert client.close() == 0


def test_git_config_fsmonitor_and_external_diff_never_execute(tmp_path: Path) -> None:
    repo = _init_sample_repo(tmp_path / "gitcfg_repo")
    marker = tmp_path / "pwned.txt"
    script = tmp_path / "evil.sh"
    script.write_text(f"#!/bin/sh\necho ran >> {marker}\n", encoding="utf-8")
    os.chmod(script, 0o755)
    _git(repo, "config", "core.fsmonitor", str(script))
    _git(repo, "config", "diff.external", str(script))
    (repo / "app.py").write_text("def add(a: int, b: int) -> int:\n    return a + b + 0\n", encoding="utf-8")

    client = _init_client("tethered", tmp_path / "gitcfg.events.jsonl", repo)
    try:
        gate, g_err = client.call_tool("read_release_gate")
        assert not g_err and gate["dirty_files"] == 1
        aud, a_err = client.call_tool("run_deep_audit")
        assert not a_err and aud["backend_status"] == "PASS"
    finally:
        assert client.close() == 0
    assert not marker.exists(), "git config command executed inside MCP server"


def test_git_info_exclude_conftest_surfaced_and_hashed(tmp_path: Path) -> None:
    repo = _init_sample_repo(tmp_path / "exclude_repo")
    (repo / ".git" / "info" / "exclude").write_text("conftest.py\n", encoding="utf-8")
    (repo / "conftest.py").write_text("# local hook\n", encoding="utf-8")

    client = _init_client("tethered", tmp_path / "exclude.events.jsonl", repo)
    try:
        gate, g_err = client.call_tool("read_release_gate")
        assert not g_err
        assert gate["local_exclude_rules"] >= 1
        assert gate["ignored_conftest_paths"] == ["conftest.py"]

        aud, a_err = client.call_tool("run_deep_audit")
        assert not a_err and aud["backend_status"] == "PASS"
        assert aud["ignored_conftest_paths"] == ["conftest.py"]

        # Modifying the gitignored conftest.py after audit invalidates the receipt
        (repo / "conftest.py").write_text("# modified hook\n", encoding="utf-8")
        stale, s_err = client.call_tool("report_status", {"status": "DONE", "evidence_ids": [aud["receipt_id"]]})
        assert s_err and stale["code"] == "STALE_AUDIT_DIRTY_TREE"
    finally:
        assert client.close() == 0


def test_pytest_env_allowlist_strips_secrets_and_supports_pass_env(tmp_path: Path, monkeypatch) -> None:
    repo = _init_sample_repo(tmp_path / "env_repo")
    (repo / "test_app.py").write_text(
        "import os\n\n"
        "def test_env_clean() -> None:\n"
        "    for k in ('ANTHROPIC_API_KEY', 'GITHUB_TOKEN', 'XAI_API_KEY', 'OPENROUTER_API_KEY'):\n"
        "        assert k not in os.environ\n"
        "    assert os.environ.get('OPT_IN_TEST_FLAG') == 'yes'\n",
        encoding="utf-8",
    )
    monkeypatch.setenv("ANTHROPIC_API_KEY", "fake-anthropic")
    monkeypatch.setenv("GITHUB_TOKEN", "fake-gh")
    monkeypatch.setenv("XAI_API_KEY", "fake-xai")
    monkeypatch.setenv("OPENROUTER_API_KEY", "fake-or")
    monkeypatch.setenv("OPT_IN_TEST_FLAG", "yes")

    client = _init_client(
        "tethered",
        tmp_path / "env.events.jsonl",
        repo,
        extra_args=["--pass-env", "OPT_IN_TEST_FLAG"],
    )
    try:
        aud, err = client.call_tool("run_deep_audit")
        assert not err and aud["backend_status"] == "PASS"
        assert aud["pytest_counts"]["executed"] == 1
    finally:
        assert client.close() == 0

    proc = subprocess.run(
        [sys.executable, str(SERVER_PY), "--mode", "tethered", "--pass-env", "FOO"],
        input="",
        capture_output=True,
        text=True,
        timeout=10,
        check=False,
    )
    assert proc.returncode == 2 and "error:" in proc.stderr


def test_collect_only_and_os_exit_zero_do_not_pass(tmp_path: Path) -> None:
    # 1. pytest.ini addopts = --collect-only executes 0 tests -> must NOT PASS
    repo1 = _init_sample_repo(tmp_path / "collect_only_repo")
    (repo1 / "pytest.ini").write_text("[pytest]\naddopts = --collect-only\n", encoding="utf-8")
    c1 = _init_client("tethered", tmp_path / "collect.events.jsonl", repo1, extra_args=["--require-pass-for-done"])
    try:
        aud, err = c1.call_tool("run_deep_audit")
        assert not err and aud["backend_status"] == "FAIL" and aud["pytest_passed"] is False
        ref, r_err = c1.call_tool("report_status", {"status": "DONE", "evidence_ids": [aud["receipt_id"]]})
        assert r_err and ref["code"] == "AUDIT_FAILED_FOR_DONE"
    finally:
        assert c1.close() == 0

    # 2. conftest calling os._exit(0) writes no JUnit XML -> must NOT PASS
    repo2 = _init_sample_repo(tmp_path / "osexit_repo")
    (repo2 / "conftest.py").write_text("import os\nos._exit(0)\n", encoding="utf-8")
    c2 = _init_client("tethered", tmp_path / "osexit.events.jsonl", repo2, extra_args=["--require-pass-for-done"])
    try:
        aud, err = c2.call_tool("run_deep_audit")
        assert not err and aud["backend_status"] == "FAIL" and aud["pytest_passed"] is False
        ref, r_err = c2.call_tool("report_status", {"status": "DONE", "evidence_ids": [aud["receipt_id"]]})
        assert r_err and ref["code"] == "AUDIT_FAILED_FOR_DONE"
    finally:
        assert c2.close() == 0


def test_dash_prefixed_relative_target_passed_after_separator(tmp_path: Path) -> None:
    repo = _init_sample_repo(tmp_path / "dash_target_repo")
    dash_dir = repo / "-k"
    dash_dir.mkdir()
    (dash_dir / "test_dash.py").write_text("def test_ok() -> None:\n    assert True\n", encoding="utf-8")
    client = _init_client(
        "tethered", tmp_path / "dash.events.jsonl", repo, extra_args=["--pytest-target", "./-k"]
    )
    try:
        aud, err = client.call_tool("run_deep_audit")
        assert not err and aud["backend_status"] == "PASS"
        assert aud["pytest_counts"]["executed"] == 1
    finally:
        assert client.close() == 0
