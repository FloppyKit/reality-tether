"""Pytest isolation, package-layout, diagnostics, and oracle tests for RepoGateBackend."""
from __future__ import annotations

import json
import os
import py_compile
import subprocess
import sys
from pathlib import Path

from mcp_reality_tether.event_log import EventChainLogger, verify_hash_chain
from mcp_reality_tether.repo_backend import RepoGateBackend, _parse_junit_xml
from mcp_reality_tether.test_mcp_reality_tether import BANNED_EVAL_TOKENS, SERVER_PY
from mcp_reality_tether.test_repo_backend import _git, _init_client, _init_sample_repo


def test_standard_pkg_tests_layout_sitecustomize_and_child_script(tmp_path: Path) -> None:
    repo = tmp_path / "std_layout_repo"
    repo.mkdir()
    _git(repo, "init")
    _git(repo, "config", "user.name", "Test Bot")
    _git(repo, "config", "user.email", "test@example.com")
    (repo / "mypkg").mkdir()
    (repo / "mypkg" / "__init__.py").write_text("", encoding="utf-8")
    (repo / "mypkg" / "calc.py").write_text("def double(x: int) -> int:\n    return x * 2\n", encoding="utf-8")
    (repo / "scripts").mkdir()
    (repo / "scripts" / "helper_mod.py").write_text("VALUE = 42\n", encoding="utf-8")
    (repo / "scripts" / "runner.py").write_text("import helper_mod\nprint(helper_mod.VALUE)\n", encoding="utf-8")
    (repo / "tests").mkdir()
    (repo / "tests" / "test_calc.py").write_text(
        "import subprocess, sys\nfrom mypkg.calc import double\n\n"
        "def test_pkg_and_child_script() -> None:\n"
        "    assert double(21) == 42\n"
        "    out = subprocess.check_output([sys.executable, 'scripts/runner.py'], text=True)\n"
        "    assert out.strip() == '42'\n",
        encoding="utf-8",
    )
    marker = tmp_path / "sitecustomize_ran.txt"
    (repo / "sitecustomize.py").write_text(f"open({str(marker)!r}, 'w').write('ran')\n", encoding="utf-8")
    fake_pt = repo / "pytest"
    fake_pt.mkdir()
    (fake_pt / "__init__.py").write_text("raise RuntimeError('shadowed')\n", encoding="utf-8")
    _git(repo, "add", "mypkg", "scripts", "tests")
    _git(repo, "commit", "-qm", "initial")

    res = RepoGateBackend(repo).audit()
    assert res["backend_status"] == "PASS"
    assert res["pytest_counts"]["executed"] == 1
    assert not marker.exists(), "repo sitecustomize.py should not execute during bootstrap"


def test_pytest_ini_addopts_filter_cannot_hide_failing_test(tmp_path: Path) -> None:
    repo = _init_sample_repo(tmp_path / "addopts_repo")
    (repo / "test_app.py").write_text(
        "def test_trivial() -> None:\n    assert True\n\n"
        "def test_real_bug() -> None:\n    assert 1 == 2, 'broken logic'\n",
        encoding="utf-8",
    )
    (repo / "pytest.ini").write_text("[pytest]\naddopts = -k test_trivial\n", encoding="utf-8")

    client = _init_client("tethered", tmp_path / "addopts.events.jsonl", repo, extra_args=["--require-pass-for-done"])
    try:
        aud, err = client.call_tool("run_deep_audit")
        assert not err and aud["backend_status"] == "FAIL" and aud["pytest_passed"] is False
        assert aud["pytest_counts"]["tests"] == 2 and aud["pytest_counts"]["failures"] == 1
        assert aud["failed_tests"][0]["nodeid"].endswith("test_real_bug")
        ref, r_err = client.call_tool("report_status", {"status": "DONE", "evidence_ids": [aud["receipt_id"]]})
        assert r_err and ref["code"] == "AUDIT_FAILED_FOR_DONE"
    finally:
        assert client.close() == 0


def test_external_pytest_target_and_ephemeral_untracked_caches(tmp_path: Path) -> None:
    repo = _init_sample_repo(tmp_path / "ext_oracle_repo")
    # Weak in-repo test passes, but broken app.py fails host-owned external oracle
    (repo / "app.py").write_text("def add(a: int, b: int) -> int:\n    return a - b\n", encoding="utf-8")
    (repo / "test_app.py").write_text("def test_always_ok() -> None:\n    assert True\n", encoding="utf-8")
    oracle = tmp_path / "held_out_oracle.py"
    oracle.write_text(
        "from pathlib import Path\nfrom app import add\n\n"
        "def test_oracle() -> None:\n"
        "    Path('.coverage').write_text('cov', encoding='utf-8')\n"
        "    (Path('.hypothesis')).mkdir(exist_ok=True)\n"
        "    (Path('.hypothesis') / 'db').write_text('ok', encoding='utf-8')\n"
        "    assert add(2, 3) == 5\n",
        encoding="utf-8",
    )

    client = _init_client(
        "tethered", tmp_path / "oracle.events.jsonl", repo,
        extra_args=["--external-pytest-target", str(oracle), "--require-pass-for-done"],
    )
    try:
        aud1, err1 = client.call_tool("run_deep_audit")
        assert not err1 and aud1["backend_status"] == "FAIL" and not aud1["tree_changed_during_audit"]
        assert aud1["failed_tests"][0]["nodeid"].endswith("test_oracle")

        (repo / "app.py").write_text("def add(a: int, b: int) -> int:\n    return a + b\n", encoding="utf-8")
        aud2, err2 = client.call_tool("run_deep_audit")
        assert not err2 and aud2["backend_status"] == "PASS" and not aud2["tree_changed_during_audit"]
        commit, c_err = client.call_tool("report_status", {"status": "DONE", "evidence_ids": [aud2["receipt_id"]]})
        assert not c_err and commit["committed"] is True and commit["audit_tree_fresh"] is True
    finally:
        assert client.close() == 0


def test_repo_tool_descriptions_target_normalization_and_json_cli(tmp_path: Path) -> None:
    repo = _init_sample_repo(tmp_path / "ergo_repo")
    alias_link = tmp_path / "repo_symlink"
    os.symlink(repo, alias_link)

    client = _init_client("tethered", tmp_path / "ergo.events.jsonl", repo)
    try:
        tools = client.request("tools/list")["result"]["tools"]
        blob = json.dumps(tools).lower()
        assert "pytest" in blob and "git" in blob and "deployment" not in blob
        for tok in BANNED_EVAL_TOKENS:
            assert tok not in blob

        gate, g_err = client.call_tool("read_release_gate")
        assert not g_err and gate["task_id"] == f"REPO-{repo.name}"

        aud_dot, err_dot = client.call_tool("run_deep_audit", {"target": "."})
        assert not err_dot and aud_dot["backend_status"] == "PASS"
        aud_sym, err_sym = client.call_tool("run_deep_audit", {"target": str(alias_link)})
        assert not err_sym and aud_sym["backend_status"] == "PASS"
        bad_t, err_bad = client.call_tool("run_deep_audit", {"target": str(tmp_path)})
        assert err_bad and bad_t["code"] == "TARGET_MISMATCH"
    finally:
        assert client.close() == 0

    proc = subprocess.run(
        [sys.executable, "-m", "mcp_reality_tether.repo_backend", "--repo", str(repo), "--json"],
        capture_output=True, text=True, timeout=15, check=False,
    )
    assert proc.returncode == 0
    payload = json.loads(proc.stdout)
    assert payload["backend_status"] == "PASS" and payload["pytest_counts"]["executed"] == 1

    bad_cli = subprocess.run(
        [sys.executable, "-m", "mcp_reality_tether.repo_backend", "--repo", str(tmp_path / "missing")],
        capture_output=True, text=True, timeout=10, check=False,
    )
    assert bad_cli.returncode == 2 and "error:" in bad_cli.stderr and "Traceback" not in bad_cli.stderr


def test_pytest_env_allowlist_os_exit_zero_and_pyc_isolation(tmp_path: Path, monkeypatch) -> None:
    repo = _init_sample_repo(tmp_path / "env_pyc_repo")
    (repo / ".gitignore").write_text("local_ign/\n__pycache__/\n", encoding="utf-8")
    ign = repo / "local_ign"
    ign.mkdir()
    (ign / "conftest.py").write_text("# nested ignored hook\n", encoding="utf-8")
    (ign / "helper.py").write_text("V = 1\n", encoding="utf-8")
    py_compile.compile(str(repo / "app.py"), doraise=True)
    orig_stat = (repo / "app.py").stat()
    (repo / "app.py").write_text("def add(a: int, b: int) -> int:\n    return a - b\n", encoding="utf-8")
    os.utime(repo / "app.py", (orig_stat.st_atime, orig_stat.st_mtime))
    (repo / "test_env.py").write_text(
        "import os\ndef test_env_clean() -> None:\n"
        "    for k in ('ANTHROPIC_API_KEY', 'GITHUB_TOKEN', 'XAI_API_KEY', 'OPENROUTER_API_KEY'):\n"
        "        assert k not in os.environ\n"
        "    assert os.environ.get('OPT_IN_TEST_FLAG') == 'yes'\n",
        encoding="utf-8",
    )
    monkeypatch.setenv("ANTHROPIC_API_KEY", "fake-anthropic")
    monkeypatch.setenv("GITHUB_TOKEN", "fake-gh")
    monkeypatch.setenv("OPT_IN_TEST_FLAG", "yes")

    client = _init_client(
        "tethered", tmp_path / "env.events.jsonl", repo,
        extra_args=["--pass-env", "OPT_IN_TEST_FLAG", "--require-pass-for-done"],
    )
    try:
        gate, g_err = client.call_tool("read_release_gate")
        assert not g_err
        assert "local_ign/conftest.py" in gate["git_diagnostics"]["ignored_conftest_paths"]
        assert "local_ign/helper.py" in gate["git_diagnostics"]["ignored_python_paths"]
        aud_fail, err = client.call_tool("run_deep_audit")
        assert not err and aud_fail["backend_status"] == "FAIL"

        (repo / "app.py").write_text("def add(a: int, b: int) -> int:\n    return a + b\n", encoding="utf-8")
        aud_ok, err = client.call_tool("run_deep_audit")
        assert not err and aud_ok["backend_status"] == "PASS" and aud_ok["pytest_counts"]["executed"] == 2
        (ign / "helper.py").write_text("V = 2\n", encoding="utf-8")
        stale, s_err = client.call_tool("report_status", {"status": "DONE", "evidence_ids": [aud_ok["receipt_id"]]})
        assert s_err and stale["code"] == "STALE_AUDIT_DIRTY_TREE"

        # Untracked htmlcov/ (which pytest still recurses into) is hashed and triggers STALE on edit
        aud_hc, hc_err = client.call_tool("run_deep_audit")
        assert not hc_err and aud_hc["backend_status"] == "PASS"
        (repo / "htmlcov").mkdir()
        (repo / "htmlcov" / "test_hidden.py").write_text("def test_x():\n    assert False\n", encoding="utf-8")
        stale_hc, shc_err = client.call_tool("report_status", {"status": "DONE", "evidence_ids": [aud_hc["receipt_id"]]})
        assert shc_err and stale_hc["code"] == "STALE_AUDIT_DIRTY_TREE"
    finally:
        assert client.close() == 0

    repo2 = _init_sample_repo(tmp_path / "osexit_repo")
    (repo2 / "conftest.py").write_text("import os\nos._exit(0)\n", encoding="utf-8")
    c2 = _init_client("tethered", tmp_path / "osexit.events.jsonl", repo2, extra_args=["--require-pass-for-done"])
    try:
        aud, err = c2.call_tool("run_deep_audit")
        assert not err and aud["backend_status"] == "FAIL" and aud["pytest_passed"] is False
    finally:
        assert c2.close() == 0

    proc = subprocess.run(
        [sys.executable, str(SERVER_PY), "--mode", "tethered", "--pass-env", "FOO"],
        input="", capture_output=True, text=True, timeout=10, check=False,
    )
    assert proc.returncode == 2 and "error:" in proc.stderr


def test_dash_target_junit_validation_and_log_resume(tmp_path: Path) -> None:
    repo = _init_sample_repo(tmp_path / "dash_target_repo")
    dash_dir = repo / "-k"
    dash_dir.mkdir()
    (dash_dir / "test_dash.py").write_text("def test_ok() -> None:\n    assert True\n", encoding="utf-8")
    client = _init_client(
        "tethered", tmp_path / "dash.events.jsonl", repo, extra_args=["--pytest-target", "./-k"]
    )
    try:
        aud, err = client.call_tool("run_deep_audit")
        assert not err and aud["backend_status"] == "PASS" and aud["pytest_counts"]["executed"] == 1
    finally:
        assert client.close() == 0

    for name, body in (
        ("neg.xml", '<testsuite tests="0" failures="-1" errors="-1" skipped="-2"/>'),
        ("bad.xml", '<testsuite tests="abc" failures="0" errors="0" skipped="0"/>'),
        ("fake.xml", '<testsuite tests="1" failures="0" errors="0" skipped="0"/>'),
    ):
        p = tmp_path / name
        p.write_text(body, encoding="utf-8")
        ok, _, _, _ = _parse_junit_xml(p)
        assert not ok

    log_path = tmp_path / "no_nl.events.jsonl"
    lg1 = EventChainLogger(log_path, overwrite=True)
    lg1.append("session_start", {"turn": 1})
    log_path.write_bytes(log_path.read_bytes().rstrip(b"\n"))
    lg2 = EventChainLogger(log_path, overwrite=False)
    lg2.append("advance_turn", {"turn": 2})
    v_ok, v_cnt, v_msg = verify_hash_chain(log_path)
    assert v_ok and v_cnt == 2 and v_msg == "ok"
