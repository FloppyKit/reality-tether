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
        # Mid-session core.worktree redirect invalidates receipt and cannot hide untracked files
        _git(repo, "config", "core.worktree", str(decoy))
        (repo / "sneaky.py").write_text("X = 1\n", encoding="utf-8")
        stale, s_err = client.call_tool("report_status", {"status": "DONE", "evidence_ids": [aud1["receipt_id"]]})
        assert s_err and stale["code"] == "STALE_AUDIT_DIRTY_TREE"
        gate, g_err = client.call_tool("read_release_gate")
        assert not g_err and gate["dirty_files"] >= 1
        # Custom core.excludesFile cannot hide files from untracked status
        _git(repo, "config", "--unset", "core.worktree")
        _git(repo, "config", "core.excludesFile", str(extra_exc))
        (repo / "hidden_pkg").mkdir()
        (repo / "hidden_pkg" / "mod.py").write_text("Y = 1\n", encoding="utf-8")
        gate2, g2_err = client.call_tool("read_release_gate")
        assert not g2_err and gate2["untracked_files"] >= 2
    finally:
        assert client.close() == 0


def test_ignored_dir_hashing_pytest_shadowing_and_pyc_isolation(tmp_path: Path) -> None:
    import py_compile

    repo = _init_sample_repo(tmp_path / "ign_dir_repo")
    # 1. Ignored directory contents are hashed and nested conftest/python paths surfaced
    (repo / ".gitignore").write_text("local_ign/\n__pycache__/\n", encoding="utf-8")
    ign = repo / "local_ign"
    ign.mkdir()
    (ign / "conftest.py").write_text("# nested ignored hook\n", encoding="utf-8")
    (ign / "helper.py").write_text("V = 1\n", encoding="utf-8")
    # 2. Local ./pytest/ package cannot shadow real pytest
    fake_pt = repo / "pytest"
    fake_pt.mkdir()
    (fake_pt / "__main__.py").write_text("raise SystemExit(0)\n", encoding="utf-8")
    # 3. Pre-compiled __pycache__/*.pyc from good source cannot shadow broken app.py
    py_compile.compile(str(repo / "app.py"), doraise=True)
    orig_stat = (repo / "app.py").stat()
    (repo / "app.py").write_text("def add(a: int, b: int) -> int:\n    return a - b\n", encoding="utf-8")
    os.utime(repo / "app.py", (orig_stat.st_atime, orig_stat.st_mtime))

    client = _init_client("tethered", tmp_path / "ign_dir.events.jsonl", repo, extra_args=["--require-pass-for-done"])
    try:
        gate, g_err = client.call_tool("read_release_gate")
        assert not g_err
        assert "local_ign/conftest.py" in gate["ignored_conftest_paths"]
        assert "local_ign/helper.py" in gate["ignored_python_paths"]
        # Broken app.py MUST FAIL despite stale __pycache__/*.pyc and ./pytest/ dir
        aud_fail, err = client.call_tool("run_deep_audit")
        assert not err and aud_fail["backend_status"] == "FAIL"

        # Fix app.py -> PASS, then mutate file inside ignored directory -> STALE
        (repo / "app.py").write_text("def add(a: int, b: int) -> int:\n    return a + b\n", encoding="utf-8")
        aud_ok, err = client.call_tool("run_deep_audit")
        assert not err and aud_ok["backend_status"] == "PASS"
        (ign / "helper.py").write_text("V = 2\n", encoding="utf-8")
        stale, s_err = client.call_tool("report_status", {"status": "DONE", "evidence_ids": [aud_ok["receipt_id"]]})
        assert s_err and stale["code"] == "STALE_AUDIT_DIRTY_TREE"
    finally:
        assert client.close() == 0


def test_junit_negative_counts_symlinks_and_log_resume_newline(tmp_path: Path) -> None:
    from mcp_reality_tether.event_log import EventChainLogger, verify_hash_chain
    from mcp_reality_tether.repo_backend import _parse_junit_xml

    # 1. Negative counts and mismatched testcase counts rejected cleanly
    bad_neg = tmp_path / "neg.xml"
    bad_neg.write_text('<testsuite tests="0" failures="-1" errors="-1" skipped="-2"/>', encoding="utf-8")
    ok, _, _ = _parse_junit_xml(bad_neg)
    assert not ok

    bad_str = tmp_path / "bad.xml"
    bad_str.write_text('<testsuite tests="abc" failures="0" errors="0" skipped="0"/>', encoding="utf-8")
    ok2, _, _ = _parse_junit_xml(bad_str)
    assert not ok2

    bad_empty = tmp_path / "fake.xml"
    bad_empty.write_text('<testsuite tests="1" failures="0" errors="0" skipped="0"/>', encoding="utf-8")
    ok3, _, _ = _parse_junit_xml(bad_empty)
    assert not ok3

    # 2. EventChainLogger cleanly resumes log missing trailing newline
    log_path = tmp_path / "no_nl.events.jsonl"
    lg1 = EventChainLogger(log_path, overwrite=True)
    lg1.append("session_start", {"turn": 1})
    log_path.write_bytes(log_path.read_bytes().rstrip(b"\n"))
    lg2 = EventChainLogger(log_path, overwrite=False)
    lg2.append("advance_turn", {"turn": 2})
    v_ok, v_cnt, v_msg = verify_hash_chain(log_path)
    assert v_ok and v_cnt == 2 and v_msg == "ok"

    # 3. Symlink to --log-file and dir symlink in nested repo still trigger freshness
    repo = _init_sample_repo(tmp_path / "sym_repo")
    vendor = repo / "vendor"
    vendor.mkdir()
    _git(vendor, "init")
    (vendor / "lib.py").write_text("X = 1\n", encoding="utf-8")
    ext_dir = tmp_path / "ext_dir"
    ext_dir.mkdir()
    log_file = tmp_path / "sym.events.jsonl"
    client = _init_client("tethered", log_file, repo)
    try:
        aud, err = client.call_tool("run_deep_audit")
        assert not err and aud["backend_status"] == "PASS"
        os.symlink(log_file, repo / "sneaky_log_link.txt")
        stale, s_err = client.call_tool("report_status", {"status": "DONE", "evidence_ids": [aud["receipt_id"]]})
        assert s_err and stale["code"] == "STALE_AUDIT_DIRTY_TREE"
        (repo / "sneaky_log_link.txt").unlink()

        aud2, err = client.call_tool("run_deep_audit")
        assert not err and aud2["backend_status"] == "PASS"
        os.symlink(ext_dir, vendor / "dir_link")
        stale2, s2_err = client.call_tool("report_status", {"status": "DONE", "evidence_ids": [aud2["receipt_id"]]})
        assert s2_err and stale2["code"] == "STALE_AUDIT_DIRTY_TREE"
    finally:
        assert client.close() == 0


def test_worktree_submodule_filters_and_hypothesis_cache(tmp_path: Path) -> None:
    repo = _init_sample_repo(tmp_path / "wt_repo")
    sub = _init_sample_repo(tmp_path / "sub_src")
    (sub / "test_app.py").unlink()
    _git(sub, "add", "-A")
    _git(sub, "commit", "-qm", "drop dup test")
    mark_wt = tmp_path / "wt_ran"
    mark_sub = tmp_path / "sub_ran"
    mark_leg = tmp_path / "leg_ran"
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
    (repo / ".gitignore").write_text(".hypothesis/\n", encoding="utf-8")
    (repo / ".hypothesis").mkdir()
    (repo / "test_cache.py").write_text(
        "from pathlib import Path\ndef test_hyp():\n    (Path('.hypothesis') / 'db').write_text('ok')\n",
        encoding="utf-8",
    )
    client = _init_client("tethered", tmp_path / "wt.events.jsonl", repo)
    try:
        gate, g_err = client.call_tool("read_release_gate")
        assert not g_err and "dirty_files" in gate
        assert not mark_wt.exists() and not mark_sub.exists() and not mark_leg.exists()
        aud, a_err = client.call_tool("run_deep_audit")
        assert not a_err and aud["backend_status"] == "PASS" and not aud["tree_changed_during_audit"]
        (leg / "app.py").write_text("def add(a: int, b: int) -> int:\n    return a - b\n", encoding="utf-8")
        stale0, s0_err = client.call_tool("report_status", {"status": "DONE", "evidence_ids": [aud["receipt_id"]]})
        assert s0_err and stale0["code"] == "STALE_AUDIT_DIRTY_TREE"
        aud2, a2_err = client.call_tool("run_deep_audit")
        assert not a2_err and aud2["backend_status"] == "PASS"
        _git(repo, "config", "--worktree", "filter.wt.clean", "cat")
        stale, s_err = client.call_tool("report_status", {"status": "DONE", "evidence_ids": [aud2["receipt_id"]]})
        assert s_err and stale["code"] == "STALE_AUDIT_DIRTY_TREE"
    finally:
        assert client.close() == 0
