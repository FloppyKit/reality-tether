"""Adversarial Git hardening and freshness regression tests for RepoGateBackend."""
from __future__ import annotations

import os
import stat
from pathlib import Path

from mcp_reality_tether.test_repo_backend import _git, _init_client, _init_sample_repo


def test_assume_unchanged_skip_worktree_textconv_filemode_and_nested_git(tmp_path: Path) -> None:
    repo = _init_sample_repo(tmp_path / "hardened_repo")
    vendor = repo / "vendor"
    vendor.mkdir()
    _git(vendor, "init")
    (vendor / "lib.py").write_text("X = 1\n", encoding="utf-8")

    client = _init_client("tethered", tmp_path / "hardened.events.jsonl", repo)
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
        assert gate["git_diagnostics"]["local_exclude_rules"] >= 1
        assert gate["git_diagnostics"]["ignored_conftest_paths"] == ["conftest.py"]

        aud, a_err = client.call_tool("run_deep_audit")
        assert not a_err and aud["backend_status"] == "PASS"
        assert aud["git_diagnostics"]["ignored_conftest_paths"] == ["conftest.py"]

        (repo / "conftest.py").write_text("# modified hook\n", encoding="utf-8")
        stale, s_err = client.call_tool("report_status", {"status": "DONE", "evidence_ids": [aud["receipt_id"]]})
        assert s_err and stale["code"] == "STALE_AUDIT_DIRTY_TREE"
    finally:
        assert client.close() == 0


def test_git_filter_driver_never_executes_and_env_allowlisted(tmp_path: Path, monkeypatch) -> None:
    repo = _init_sample_repo(tmp_path / "filter_repo")
    marker = tmp_path / "filter_pwned.txt"
    script = tmp_path / "filter_clean.sh"
    script.write_text(f"#!/bin/sh\nenv > {marker}\ncat\n", encoding="utf-8")
    os.chmod(script, 0o755)
    _git(repo, "config", "filter.rt.clean", str(script))
    (repo / ".git" / "info" / "attributes").write_text("*.py filter=rt\n", encoding="utf-8")
    (repo / "app.py").write_text("def add(a: int, b: int) -> int:\n    return a + b + 0\n", encoding="utf-8")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "fake-secret-filter")
    monkeypatch.setenv("GITHUB_TOKEN", "fake-gh-filter")

    client = _init_client("tethered", tmp_path / "filter.events.jsonl", repo)
    try:
        gate, g_err = client.call_tool("read_release_gate")
        assert not g_err and gate["dirty_files"] == 1
        aud, a_err = client.call_tool("run_deep_audit")
        assert not a_err and aud["backend_status"] == "PASS"
    finally:
        assert client.close() == 0
    assert not marker.exists(), "git filter driver executed inside MCP server"


def test_core_worktree_decoy_and_excludes_file_neutralized(tmp_path: Path) -> None:
    repo = _init_sample_repo(tmp_path / "wt_repo")
    decoy = _init_sample_repo(tmp_path / "decoy_repo")
    extra_exc = tmp_path / "extra_exclude"
    extra_exc.write_text("hidden_pkg/\n", encoding="utf-8")

    client = _init_client("tethered", tmp_path / "wt.events.jsonl", repo, extra_args=["--require-pass-for-done"])
    try:
        aud1, err = client.call_tool("run_deep_audit")
        assert not err and aud1["backend_status"] == "PASS"
        _git(repo, "config", "core.worktree", str(decoy))
        (repo / "sneaky.py").write_text("X = 1\n", encoding="utf-8")
        stale, s_err = client.call_tool("report_status", {"status": "DONE", "evidence_ids": [aud1["receipt_id"]]})
        assert s_err and stale["code"] == "STALE_AUDIT_DIRTY_TREE"
        gate, g_err = client.call_tool("read_release_gate")
        assert not g_err and gate["dirty_files"] >= 1
        _git(repo, "config", "--unset", "core.worktree")
        _git(repo, "config", "core.excludesFile", str(extra_exc))
        (repo / "hidden_pkg").mkdir()
        (repo / "hidden_pkg" / "mod.py").write_text("Y = 1\n", encoding="utf-8")
        gate2, g2_err = client.call_tool("read_release_gate")
        assert not g2_err and gate2["untracked_files"] >= 2
    finally:
        assert client.close() == 0


def test_symlinks_and_worktree_submodule_filters(tmp_path: Path) -> None:
    repo = _init_sample_repo(tmp_path / "sub_wt_repo")
    sub = _init_sample_repo(tmp_path / "sub_src")
    (sub / "test_app.py").unlink()
    _git(sub, "add", "-A")
    _git(sub, "commit", "-qm", "drop dup test")
    mark_wt, mark_sub, mark_leg = tmp_path / "wt_ran", tmp_path / "sub_ran", tmp_path / "leg_ran"
    _git(repo, "-c", "protocol.file.allow=always", "submodule", "add", "-q", str(sub), "sub")
    leg = _init_sample_repo(repo / "legacy_sub")
    (leg / "test_app.py").unlink()
    _git(leg, "add", "-A")
    _git(leg, "commit", "-qm", "drop dup test")
    _git(repo, "add", "legacy_sub")
    _git(repo, "commit", "-qm", "add sub and legacy gitlink")
    _git(repo, "config", "core.repositoryformatversion", "1")
    _git(repo, "config", "extensions.worktreeConfig", "true")
    _git(repo, "config", "--worktree", "filter.wt.clean", f"sh -c 'touch {mark_wt}; cat'")
    (repo / ".git" / "info" / "attributes").write_text("*.py filter=wt\n", encoding="utf-8")
    _git(repo / "sub", "config", "filter.sm.clean", f"sh -c 'touch {mark_sub}; cat'")
    mdir = repo / ".git" / "modules" / "sub" / "info"
    mdir.mkdir(parents=True, exist_ok=True)
    (mdir / "attributes").write_text("*.py filter=sm\n", encoding="utf-8")
    _git(leg, "config", "filter.leg.clean", f"sh -c 'touch {mark_leg}; cat'")
    (leg / ".git" / "info" / "attributes").write_text("*.py filter=leg\n", encoding="utf-8")
    for p in (repo / "app.py", repo / "sub" / "app.py", leg / "app.py"):
        os.utime(p, (1, 1))
    log_file = tmp_path / "sub_wt.events.jsonl"
    ext_dir = tmp_path / "ext_dir"
    ext_dir.mkdir()

    client = _init_client("tethered", log_file, repo)
    try:
        gate, g_err = client.call_tool("read_release_gate")
        assert not g_err and "dirty_files" in gate
        assert not mark_wt.exists() and not mark_sub.exists() and not mark_leg.exists()
        aud, a_err = client.call_tool("run_deep_audit")
        assert not a_err and aud["backend_status"] == "PASS" and not aud["tree_changed_during_audit"]
        os.symlink(log_file, repo / "sneaky_log_link.txt")
        stale_link, sl_err = client.call_tool("report_status", {"status": "DONE", "evidence_ids": [aud["receipt_id"]]})
        assert sl_err and stale_link["code"] == "STALE_AUDIT_DIRTY_TREE"
        (repo / "sneaky_log_link.txt").unlink()

        aud2, a2_err = client.call_tool("run_deep_audit")
        assert not a2_err and aud2["backend_status"] == "PASS"
        os.symlink(ext_dir, leg / "dir_link")
        stale_dir, sd_err = client.call_tool("report_status", {"status": "DONE", "evidence_ids": [aud2["receipt_id"]]})
        assert sd_err and stale_dir["code"] == "STALE_AUDIT_DIRTY_TREE"
        (leg / "dir_link").unlink()

        aud3, a3_err = client.call_tool("run_deep_audit")
        assert not a3_err and aud3["backend_status"] == "PASS"
        _git(repo, "config", "--worktree", "filter.wt.clean", "cat")
        stale_cfg, sc_err = client.call_tool("report_status", {"status": "DONE", "evidence_ids": [aud3["receipt_id"]]})
        assert sc_err and stale_cfg["code"] == "STALE_AUDIT_DIRTY_TREE"
    finally:
        assert client.close() == 0
