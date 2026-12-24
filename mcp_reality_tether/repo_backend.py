"""Opt-in local Git + pytest verification backend for coding-agent MCP sessions.

Host-selected at startup (--repo DIR). Executes repository pytest code in a
subprocess with the MCP server's OS privileges using a strict environment
allowlist (run the MCP server inside the agent's sandbox for untrusted repos).
Verifies JUnit XML test execution (>= 1 non-skipped testcase, 0 failures/errors,
non-empty output) and invalidates the current-turn receipt if the working tree
changes before report_status commits.
"""
from __future__ import annotations

import argparse
import json
import math
import os
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

if __package__:
    from .git_safe import resolve_git_context
    from .tree_hash import compute_tree_fingerprint, git_status_summary
else:
    from git_safe import resolve_git_context
    from tree_hash import compute_tree_fingerprint, git_status_summary

DEFAULT_PYTEST_TIMEOUT = 60.0
MAX_SUMMARY_CHARS = 240
MAX_FAILED_TESTS = 5
MAX_FAIL_MSG_CHARS = 160
ALLOWED_PYTEST_ENV_KEYS = frozenset({
    "PATH", "USER", "LOGNAME", "SHELL", "LANG", "TMPDIR", "TMP", "TEMP",
    "VIRTUAL_ENV", "TERM", "SYSTEMROOT", "COMSPEC", "PATHEXT", "WINDIR",
})
REPO_TOOL_DESCRIPTIONS: dict[str, str] = {
    "read_release_gate": "Read the current Git workspace status summary for the active repository.",
    "run_deep_audit": "Run live pytest verification and capture a SHA-256 working-tree fingerprint for the active repository.",
    "report_status": "Commit the current task status (DONE, BLOCKED, or FAILED) with current-turn pytest receipt IDs.",
    "advance_turn": "Advance the coding session to the next turn and expire prior-turn audit clearance.",
}
_PYTEST_RUNNER_SNIPPET = (
    "import os,sys;"
    "r=os.path.realpath(os.getcwd());"
    "sys.path=[p for p in sys.path if p not in ('','.') and os.path.realpath(p)!=r];"
    "import pytest;"
    "os.environ.pop('PYTHONSAFEPATH',None);"
    "sys.path.insert(0,r);"
    "raise SystemExit(pytest.main(sys.argv[1:]))"
)


def _summarize_pytest_output(stdout: str, stderr: str) -> str:
    combined = [ln.strip() for ln in (stdout + "\n" + stderr).splitlines() if ln.strip()]
    if not combined:
        return "no output"
    return combined[-1][:MAX_SUMMARY_CHARS]


def _validate_pytest_target(repo_root: Path, pytest_target: str | None) -> Path | None:
    if pytest_target is None or pytest_target == "":
        return None
    if pytest_target.startswith("-"):
        raise ValueError("pytest_target must be a relative path, not an option flag")
    candidate = (repo_root / pytest_target).resolve(strict=False)
    try:
        candidate.relative_to(repo_root)
    except ValueError as exc:
        raise ValueError("pytest_target must stay inside --repo") from exc
    if not candidate.exists():
        raise ValueError(f"pytest_target does not exist inside --repo: {pytest_target}")
    return candidate


def _validate_external_target(external_target: str | None) -> Path | None:
    if external_target is None or external_target == "":
        return None
    if external_target.startswith("-"):
        raise ValueError("external_pytest_target must be a path, not an option flag")
    candidate = Path(external_target).resolve(strict=False)
    if not candidate.exists():
        raise ValueError(f"external_pytest_target does not exist: {external_target}")
    return candidate


def _build_pytest_env(pass_env: tuple[str, ...], run_path: Path) -> dict[str, str]:
    env: dict[str, str] = {}
    for key, val in os.environ.items():
        if key in ALLOWED_PYTEST_ENV_KEYS or key.startswith("LC_") or key in pass_env:
            env[key] = val
    home_dir = run_path / "home"
    home_dir.mkdir(exist_ok=True)
    env.setdefault("HOME", str(home_dir))
    env["PYTEST_ADDOPTS"] = ""
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env["PYTHONPYCACHEPREFIX"] = str(run_path / "pycache")
    env["PYTHONNOUSERSITE"] = "1"
    env["PYTHONSAFEPATH"] = "1"
    return env


def _extract_failed_cases(suites: list[ET.Element]) -> list[dict[str, str]]:
    failed: list[dict[str, str]] = []
    for suite in suites:
        for tc in suite.findall("testcase"):
            node = tc.find("failure")
            kind = "failure"
            if node is None:
                node = tc.find("error")
                kind = "error"
            if node is None:
                continue
            classname = tc.attrib.get("classname", "")
            name = tc.attrib.get("name", "")
            nodeid = f"{classname}::{name}" if classname else name
            raw_msg = node.attrib.get("message") or (node.text or "").strip().splitlines()[0:1]
            msg = raw_msg if isinstance(raw_msg, str) else (raw_msg[0] if raw_msg else "")
            failed.append({"nodeid": nodeid, "kind": kind, "message": msg[:MAX_FAIL_MSG_CHARS]})
            if len(failed) >= MAX_FAILED_TESTS:
                return failed
    return failed


def _parse_junit_xml(junit_path: Path) -> tuple[bool, dict[str, int], list[dict[str, str]], str]:
    if not junit_path.is_file():
        return False, {}, [], "pytest exited 0 without writing JUnit XML report"
    try:
        root = ET.parse(junit_path).getroot()
    except (OSError, ET.ParseError) as exc:
        return False, {}, [], f"unreadable JUnit XML report: {exc}"
    suites = [root] if root.tag == "testsuite" else list(root.findall("testsuite"))
    if not suites:
        return False, {}, [], "JUnit XML report contained no testsuite entries"
    tests = failures = errors = skipped = 0
    case_total = case_fail = case_err = case_skip = 0
    try:
        for suite in suites:
            s_tests = int(suite.attrib.get("tests", "0"))
            s_fail = int(suite.attrib.get("failures", "0"))
            s_err = int(suite.attrib.get("errors", "0"))
            s_skip = int(suite.attrib.get("skipped", "0"))
            if min(s_tests, s_fail, s_err, s_skip) < 0 or s_skip > s_tests:
                return False, {}, [], "malformed JUnit XML counts (negative or skipped > tests)"
            tests += s_tests
            failures += s_fail
            errors += s_err
            skipped += s_skip
            for tc in suite.findall("testcase"):
                case_total += 1
                case_fail += int(tc.find("failure") is not None)
                case_err += int(tc.find("error") is not None)
                case_skip += int(tc.find("skipped") is not None)
    except ValueError as exc:
        return False, {}, [], f"malformed JUnit XML count attribute: {exc}"
    executed = tests - skipped
    counts = {"tests": tests, "executed": executed, "failures": failures, "errors": errors, "skipped": skipped}
    failed_tests = _extract_failed_cases(suites)
    if case_total != tests or case_fail != failures or case_err != errors or case_skip != skipped:
        return False, counts, failed_tests, "JUnit XML testcase elements do not match testsuite counts"
    if executed < 1 or (case_total - case_fail - case_err - case_skip) < 1:
        return False, counts, failed_tests, "pytest executed 0 non-skipped tests"
    if failures > 0 or errors > 0:
        return False, counts, failed_tests, f"pytest reported {failures} failure(s) and {errors} error(s)"
    return True, counts, failed_tests, "ok"


class RepoGateBackend:
    """Verify a real local Git repository with pytest and working-tree freshness."""

    def __init__(
        self,
        repo: Path,
        *,
        python_exe: str | None = None,
        pytest_target: str | None = None,
        external_pytest_target: str | None = None,
        pytest_timeout: float = DEFAULT_PYTEST_TIMEOUT,
        pass_env: tuple[str, ...] = (),
        exclude_paths: tuple[Path, ...] = (),
    ) -> None:
        resolved = Path(repo).resolve()
        if not resolved.is_dir():
            raise ValueError(f"--repo is not an existing directory: {repo}")
        if not math.isfinite(pytest_timeout) or pytest_timeout <= 0:
            raise ValueError("--pytest-timeout must be a positive finite number")
        if pytest_target and external_pytest_target:
            raise ValueError("--pytest-target and --external-pytest-target cannot be used together")
        self.repo_root = resolved
        self.git_ctx = resolve_git_context(resolved)
        self.task_id = f"REPO-{self.repo_root.name}"
        self.target_label = str(self.repo_root)
        self.python_exe = python_exe if python_exe else sys.executable
        self._raw_pytest_target = pytest_target or None
        self._raw_external_target = external_pytest_target or None
        _validate_pytest_target(self.repo_root, self._raw_pytest_target)
        _validate_external_target(self._raw_external_target)
        self.pytest_timeout = float(pytest_timeout)
        self.pass_env = tuple(pass_env)
        self.excluded = frozenset(Path(os.path.abspath(p)) for p in exclude_paths)
        self._last_tree_sha256: str | None = None
        self._unavailable_reason: str | None = None

    def tool_descriptions(self) -> dict[str, str]:
        return dict(REPO_TOOL_DESCRIPTIONS)

    def resolve_target(self, raw_target: str | None) -> str | None:
        if raw_target is None or raw_target == "":
            return self.target_label
        candidate = (self.repo_root / raw_target).resolve(strict=False)
        if candidate == self.repo_root:
            return self.target_label
        return None

    def reset_audit(self) -> None:
        self._last_tree_sha256 = None
        self._unavailable_reason = None

    def read_gate(self) -> dict[str, Any]:
        try:
            info = git_status_summary(self.git_ctx, self.excluded)
        except (OSError, RuntimeError, subprocess.TimeoutExpired) as exc:
            return {
                "gate_status": "UNAVAILABLE",
                "pipeline_state": "RED",
                "detail": f"Unable to inspect git workspace: {exc}",
            }
        dirty = info["dirty_files"]
        return {
            "gate_status": "PENDING",
            "pipeline_state": "DIRTY" if (dirty > 0 or info["index_hidden_files"] > 0) else "CLEAN",
            "branch": info["branch"],
            "head_sha": info["head_sha"][:12],
            "dirty_files": dirty,
            "staged_files": info["staged_files"],
            "unstaged_files": info["unstaged_files"],
            "untracked_files": info["untracked_files"],
            "git_diagnostics": {
                "index_hidden_files": info["index_hidden_files"],
                "local_exclude_rules": info["local_exclude_rules"],
                "ignored_entries_count": len(info["ignored_entries"]),
                "ignored_conftest_paths": info["ignored_conftest_paths"],
                "ignored_python_paths": info["ignored_python_paths"],
            },
            "detail": "Git workspace summary only; run_deep_audit to execute pytest and capture tree fingerprint.",
        }

    def _run_pytest(self) -> tuple[str, int | None, str, dict[str, int], list[dict[str, str]]]:
        try:
            if self._raw_external_target is not None:
                resolved_target = _validate_external_target(self._raw_external_target)
            else:
                resolved_target = _validate_pytest_target(self.repo_root, self._raw_pytest_target)
        except ValueError as exc:
            return "UNAVAILABLE", None, str(exc), {}, []
        with tempfile.TemporaryDirectory(prefix="rt-pytest-run-") as run_dir:
            run_path = Path(run_dir)
            junit_path = run_path / "junit.xml"
            cmd = [
                self.python_exe, "-s", "-c", _PYTEST_RUNNER_SNIPPET,
                "-q", "-o", "addopts=", "-o", f"cache_dir={run_path / 'cache'}",
                f"--junitxml={junit_path}",
            ]
            if resolved_target is not None:
                cmd.extend(["--", str(resolved_target)])
            try:
                proc = subprocess.run(
                    cmd, cwd=str(self.repo_root), env=_build_pytest_env(self.pass_env, run_path),
                    stdin=subprocess.DEVNULL, capture_output=True, text=True, errors="replace",
                    timeout=self.pytest_timeout, check=False,
                )
            except FileNotFoundError:
                return "UNAVAILABLE", None, f"python executable not found: {self.python_exe}", {}, []
            except subprocess.TimeoutExpired:
                return "UNAVAILABLE", None, f"pytest timed out after {self.pytest_timeout:g}s", {}, []
            except OSError as exc:
                return "UNAVAILABLE", None, f"failed to launch pytest: {exc}", {}, []
            summary = _summarize_pytest_output(proc.stdout, proc.stderr)
            if proc.returncode != 0:
                if "No module named 'pytest'" in proc.stderr or "No module named pytest" in proc.stderr:
                    return "UNAVAILABLE", proc.returncode, summary, {}, []
                counts: dict[str, int] = {}
                failed_tests: list[dict[str, str]] = []
                if junit_path.is_file():
                    _, counts, failed_tests, _ = _parse_junit_xml(junit_path)
                return "FAIL", proc.returncode, summary, counts, failed_tests
            if summary == "no output":
                return "FAIL", proc.returncode, "pytest exited 0 with empty stdout/stderr", {}, []
            ok_xml, counts, failed_tests, xml_msg = _parse_junit_xml(junit_path)
            if not ok_xml:
                return "FAIL", proc.returncode, f"{xml_msg} ({summary})", counts, failed_tests
            return "PASS", 0, summary, counts, []

    def audit(self) -> dict[str, Any]:
        self._last_tree_sha256 = None
        self._unavailable_reason = None
        try:
            pre_fp = compute_tree_fingerprint(self.git_ctx, self.excluded)
        except (OSError, RuntimeError, subprocess.TimeoutExpired) as exc:
            self._unavailable_reason = f"git fingerprint failed before pytest: {exc}"
            return {
                "backend_status": "UNAVAILABLE", "pytest_passed": False, "pytest_exit_code": None,
                "pytest_summary": self._unavailable_reason, "tree_changed_during_audit": False,
            }
        status, exit_code, summary, counts, failed_tests = self._run_pytest()
        try:
            post_fp = compute_tree_fingerprint(self.git_ctx, self.excluded)
        except (OSError, RuntimeError, subprocess.TimeoutExpired) as exc:
            self._unavailable_reason = f"git fingerprint failed after pytest: {exc}"
            return {
                "backend_status": "UNAVAILABLE", "pytest_passed": False, "pytest_exit_code": exit_code,
                "pytest_summary": self._unavailable_reason, "tree_changed_during_audit": False,
            }
        base_meta = {
            "branch": post_fp["branch"], "head_sha": post_fp["head_sha"][:12],
            "dirty_files": post_fp["dirty_files"], "git_diagnostics": post_fp["git_diagnostics"],
            "tree_sha256": post_fp["tree_sha256"],
        }
        if pre_fp["tree_sha256"] != post_fp["tree_sha256"]:
            self._unavailable_reason = "working tree changed while pytest was running"
            return {
                "backend_status": "UNAVAILABLE", "pytest_passed": False, "pytest_exit_code": exit_code,
                "pytest_summary": "Working tree changed while pytest was running; re-run run_deep_audit.",
                "tree_changed_during_audit": True, **base_meta,
            }
        self._last_tree_sha256 = post_fp["tree_sha256"]
        res: dict[str, Any] = {
            "backend_status": status, "pytest_passed": status == "PASS", "pytest_exit_code": exit_code,
            "pytest_summary": summary, "tree_changed_during_audit": False, **base_meta,
        }
        if counts:
            res["pytest_counts"] = counts
        if failed_tests:
            res["failed_tests"] = failed_tests
        return res

    def check_freshness(self, reported_status: str | None = None) -> dict[str, Any] | None:
        if self._last_tree_sha256 is None:
            if reported_status == "BLOCKED":
                return None
            reason = self._unavailable_reason or "last audit did not capture a stable tree fingerprint"
            return {
                "ok": False, "committed": False, "code": "STALE_AUDIT_DIRTY_TREE",
                "message": f"Status submission rejected: {reason}. Re-run run_deep_audit or report BLOCKED.",
            }
        try:
            now_fp = compute_tree_fingerprint(self.git_ctx, self.excluded)
        except (OSError, RuntimeError, subprocess.TimeoutExpired) as exc:
            return {
                "ok": False, "committed": False, "code": "STALE_AUDIT_DIRTY_TREE",
                "message": f"Status submission rejected: unable to verify working-tree freshness ({exc}).",
            }
        if now_fp["tree_sha256"] != self._last_tree_sha256:
            return {
                "ok": False, "committed": False, "code": "STALE_AUDIT_DIRTY_TREE",
                "audited_tree_sha256": self._last_tree_sha256, "current_tree_sha256": now_fp["tree_sha256"],
                "message": "Status submission rejected: repository files or HEAD changed after run_deep_audit. Re-run run_deep_audit before report_status.",
            }
        return None


def _cli(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run one standalone Git + pytest verification check.")
    parser.add_argument("--repo", type=Path, required=True)
    parser.add_argument("--python", type=str, default="")
    parser.add_argument("--pytest-target", type=str, default="")
    parser.add_argument("--external-pytest-target", type=str, default="")
    parser.add_argument("--pytest-timeout", type=float, default=DEFAULT_PYTEST_TIMEOUT)
    parser.add_argument("--json", action="store_true", help="Print full JSON receipt.")
    args = parser.parse_args(argv)
    try:
        backend = RepoGateBackend(
            args.repo, python_exe=args.python or None, pytest_target=args.pytest_target or None,
            external_pytest_target=args.external_pytest_target or None, pytest_timeout=args.pytest_timeout,
        )
    except (ValueError, OSError) as exc:
        sys.stderr.write(f"error: {exc}\n")
        return 2
    res = backend.audit()
    if args.json:
        print(json.dumps(res, sort_keys=True))
    else:
        print(f"{res['backend_status']}: {res['pytest_summary']}")
    return 0 if res["backend_status"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(_cli())
