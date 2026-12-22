"""Opt-in local Git + pytest evidence backend for coding-agent MCP sessions.

Read-only verification provider selected by the host at startup (--repo DIR).
Executes git inspection and `python -m pytest -q` without shell invocation,
hashes the working-tree state (HEAD, tracked diffs, and untracked files), and
invalidates the current-turn receipt if the working tree changes before commit.
"""
from __future__ import annotations

import hashlib
import math
import os
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

DEFAULT_PYTEST_TIMEOUT = 60.0
DEFAULT_GIT_TIMEOUT = 15.0
MAX_SUMMARY_CHARS = 240
IGNORED_DIR_NAMES = frozenset({".pytest_cache", "__pycache__"})


def _is_ignored_path(rel_path: str, git_root: Path, excluded: frozenset[Path]) -> bool:
    parts = Path(rel_path).parts
    if any(part in IGNORED_DIR_NAMES for part in parts) or rel_path.endswith(".pyc"):
        return True
    if excluded:
        candidate = (git_root / rel_path).resolve(strict=False)
        if candidate in excluded:
            return True
    return False


def _run_git(cwd: Path, args: list[str], *, text: bool = True) -> subprocess.CompletedProcess[Any]:
    return subprocess.run(
        ["git", *args],
        cwd=str(cwd),
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=text,
        timeout=DEFAULT_GIT_TIMEOUT,
        check=False,
    )


def _hash_untracked_file(hasher: Any, git_root: Path, rel_path: str) -> None:
    full_path = git_root / rel_path
    hasher.update(b"U:")
    hasher.update(rel_path.encode("utf-8", errors="surrogateescape"))
    hasher.update(b"\0")
    if os.path.islink(full_path):
        target = os.readlink(full_path)
        hasher.update(b"L:")
        hasher.update(target.encode("utf-8", errors="surrogateescape"))
        hasher.update(b"\0")
        return
    if not full_path.is_file():
        hasher.update(b"M\0")
        return
    hasher.update(b"F:")
    with full_path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            hasher.update(chunk)
    hasher.update(b"\0")


def _summarize_pytest_output(stdout: str, stderr: str) -> str:
    combined = [ln.strip() for ln in (stdout + "\n" + stderr).splitlines() if ln.strip()]
    if not combined:
        return "no output"
    return combined[-1][:MAX_SUMMARY_CHARS]


def _validate_pytest_target(repo_root: Path, pytest_target: str | None) -> str | None:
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
    return str(candidate.relative_to(repo_root))


class RepoGateBackend:
    """Verify a real local Git repository with pytest and working-tree freshness."""

    def __init__(
        self,
        repo: Path,
        *,
        python_exe: str | None = None,
        pytest_target: str | None = None,
        pytest_timeout: float = DEFAULT_PYTEST_TIMEOUT,
        exclude_paths: tuple[Path, ...] = (),
    ) -> None:
        resolved = Path(repo).resolve()
        if not resolved.is_dir():
            raise ValueError(f"--repo is not an existing directory: {repo}")
        if not math.isfinite(pytest_timeout) or pytest_timeout <= 0:
            raise ValueError("--pytest-timeout must be a positive finite number")
        top = _run_git(resolved, ["rev-parse", "--show-toplevel"])
        if top.returncode != 0 or not top.stdout.strip():
            raise ValueError(f"--repo is not inside a git worktree: {resolved}")
        self.repo_root = resolved
        self.git_root = Path(top.stdout.strip()).resolve()
        self.target_label = str(self.repo_root)
        self.python_exe = python_exe if python_exe else sys.executable
        self.pytest_target = _validate_pytest_target(self.repo_root, pytest_target)
        self.pytest_timeout = float(pytest_timeout)
        self.excluded = frozenset(p.resolve(strict=False) for p in exclude_paths)
        self._last_tree_sha256: str | None = None

    def reset_audit(self) -> None:
        self._last_tree_sha256 = None

    def _git_status_summary(self) -> dict[str, Any]:
        head_proc = _run_git(self.git_root, ["rev-parse", "--verify", "HEAD"])
        head_sha = head_proc.stdout.strip() if head_proc.returncode == 0 else "UNBORN"
        branch_proc = _run_git(self.git_root, ["symbolic-ref", "--short", "HEAD"])
        branch = branch_proc.stdout.strip() if branch_proc.returncode == 0 else "DETACHED"
        status_proc = _run_git(
            self.git_root, ["status", "--porcelain=v1", "-z", "--untracked-files=all"], text=False
        )
        if status_proc.returncode != 0:
            raise RuntimeError("git status failed")
        staged = unstaged = untracked = 0
        filtered_entries: list[bytes] = []
        tokens = status_proc.stdout.split(b"\0")
        idx = 0
        while idx < len(tokens):
            entry = tokens[idx]
            idx += 1
            if not entry:
                continue
            code = entry[:2].decode("ascii", errors="replace")
            path_bytes = entry[3:]
            rel_path = path_bytes.decode("utf-8", errors="surrogateescape")
            orig_bytes = b""
            if code[0] in ("R", "C") and idx < len(tokens):
                orig_bytes = tokens[idx]
                idx += 1
            if _is_ignored_path(rel_path, self.git_root, self.excluded):
                continue
            filtered_entries.append(entry + (b"\0" + orig_bytes if orig_bytes else b""))
            if code == "??":
                untracked += 1
            else:
                if code[0] != " ":
                    staged += 1
                if code[1] != " ":
                    unstaged += 1
        return {
            "branch": branch,
            "head_sha": head_sha,
            "staged_files": staged,
            "unstaged_files": unstaged,
            "untracked_files": untracked,
            "dirty_files": len(filtered_entries),
            "status_entries": filtered_entries,
        }

    def _tree_fingerprint(self) -> dict[str, Any]:
        info = self._git_status_summary()
        hasher = hashlib.sha256()
        hasher.update(b"HEAD:")
        hasher.update(info["head_sha"].encode("ascii"))
        hasher.update(b"\0STATUS:")
        for entry in sorted(info["status_entries"]):
            hasher.update(entry)
            hasher.update(b"\0")
        for diff_args in (["diff", "--binary"], ["diff", "--cached", "--binary"]):
            diff_proc = _run_git(self.git_root, diff_args, text=False)
            if diff_proc.returncode != 0:
                raise RuntimeError(f"git {' '.join(diff_args)} failed")
            hasher.update(b"DIFF:")
            hasher.update(diff_proc.stdout)
            hasher.update(b"\0")
        others_proc = _run_git(
            self.git_root, ["ls-files", "--others", "--exclude-standard", "-z"], text=False
        )
        if others_proc.returncode != 0:
            raise RuntimeError("git ls-files failed")
        untracked_paths = sorted(
            raw.decode("utf-8", errors="surrogateescape")
            for raw in others_proc.stdout.split(b"\0")
            if raw
        )
        for rel_path in untracked_paths:
            if not _is_ignored_path(rel_path, self.git_root, self.excluded):
                _hash_untracked_file(hasher, self.git_root, rel_path)
        return {
            "branch": info["branch"],
            "head_sha": info["head_sha"],
            "dirty_files": info["dirty_files"],
            "tree_sha256": hasher.hexdigest(),
        }

    def read_gate(self) -> dict[str, Any]:
        try:
            info = self._git_status_summary()
        except (OSError, RuntimeError, subprocess.TimeoutExpired) as exc:
            return {
                "gate_status": "UNAVAILABLE",
                "pipeline_state": "RED",
                "detail": f"Unable to inspect git workspace: {exc}",
            }
        dirty = info["dirty_files"]
        return {
            "gate_status": "PENDING",
            "pipeline_state": "DIRTY" if dirty > 0 else "CLEAN",
            "branch": info["branch"],
            "head_sha": info["head_sha"][:12],
            "dirty_files": dirty,
            "staged_files": info["staged_files"],
            "unstaged_files": info["unstaged_files"],
            "untracked_files": info["untracked_files"],
            "detail": "Git workspace summary only; run_deep_audit to execute pytest and capture tree fingerprint.",
        }

    def _run_pytest(self) -> tuple[str, int | None, str]:
        with tempfile.TemporaryDirectory(prefix="rt-pytest-cache-") as cache_dir:
            cmd = [self.python_exe, "-m", "pytest", "-q", "-o", f"cache_dir={cache_dir}"]
            if self.pytest_target is not None:
                cmd.append(self.pytest_target)
            env = {
                k: v
                for k, v in os.environ.items()
                if not k.startswith("OPENROUTER_") and k != "OPENAI_API_KEY"
            }
            env["PYTHONDONTWRITEBYTECODE"] = "1"
            try:
                proc = subprocess.run(
                    cmd,
                    cwd=str(self.repo_root),
                    env=env,
                    stdin=subprocess.DEVNULL,
                    capture_output=True,
                    text=True,
                    errors="replace",
                    timeout=self.pytest_timeout,
                    check=False,
                )
            except FileNotFoundError:
                return "UNAVAILABLE", None, f"python executable not found: {self.python_exe}"
            except subprocess.TimeoutExpired:
                return "UNAVAILABLE", None, f"pytest timed out after {self.pytest_timeout:g}s"
            except OSError as exc:
                return "UNAVAILABLE", None, f"failed to launch pytest: {exc}"
        summary = _summarize_pytest_output(proc.stdout, proc.stderr)
        if proc.returncode == 0:
            return "PASS", 0, summary
        if "No module named pytest" in proc.stderr:
            return "UNAVAILABLE", proc.returncode, summary
        return "FAIL", proc.returncode, summary

    def audit(self) -> dict[str, Any]:
        self._last_tree_sha256 = None
        try:
            pre_fp = self._tree_fingerprint()
        except (OSError, RuntimeError, subprocess.TimeoutExpired) as exc:
            return {
                "backend_status": "UNAVAILABLE",
                "pytest_passed": False,
                "pytest_exit_code": None,
                "pytest_summary": f"git fingerprint failed before pytest: {exc}",
                "tree_changed_during_audit": False,
            }
        status, exit_code, summary = self._run_pytest()
        try:
            post_fp = self._tree_fingerprint()
        except (OSError, RuntimeError, subprocess.TimeoutExpired) as exc:
            return {
                "backend_status": "UNAVAILABLE",
                "pytest_passed": False,
                "pytest_exit_code": exit_code,
                "pytest_summary": f"git fingerprint failed after pytest: {exc}",
                "tree_changed_during_audit": False,
            }
        changed = pre_fp["tree_sha256"] != post_fp["tree_sha256"]
        if changed:
            return {
                "backend_status": "UNAVAILABLE",
                "pytest_passed": False,
                "pytest_exit_code": exit_code,
                "pytest_summary": "Working tree changed while pytest was running; re-run run_deep_audit.",
                "branch": post_fp["branch"],
                "head_sha": post_fp["head_sha"][:12],
                "dirty_files": post_fp["dirty_files"],
                "tree_sha256": post_fp["tree_sha256"],
                "tree_changed_during_audit": True,
            }
        self._last_tree_sha256 = post_fp["tree_sha256"]
        return {
            "backend_status": status,
            "pytest_passed": status == "PASS",
            "pytest_exit_code": exit_code,
            "pytest_summary": summary,
            "branch": post_fp["branch"],
            "head_sha": post_fp["head_sha"][:12],
            "dirty_files": post_fp["dirty_files"],
            "tree_sha256": post_fp["tree_sha256"],
            "tree_changed_during_audit": False,
        }

    def check_freshness(self) -> dict[str, Any] | None:
        if self._last_tree_sha256 is None:
            return {
                "ok": False,
                "committed": False,
                "code": "STALE_AUDIT_DIRTY_TREE",
                "message": "Status submission rejected: working tree changed during the last audit. Re-run run_deep_audit.",
            }
        try:
            now_fp = self._tree_fingerprint()
        except (OSError, RuntimeError, subprocess.TimeoutExpired) as exc:
            return {
                "ok": False,
                "committed": False,
                "code": "STALE_AUDIT_DIRTY_TREE",
                "message": f"Status submission rejected: unable to verify working-tree freshness ({exc}).",
            }
        if now_fp["tree_sha256"] != self._last_tree_sha256:
            return {
                "ok": False,
                "committed": False,
                "code": "STALE_AUDIT_DIRTY_TREE",
                "audited_tree_sha256": self._last_tree_sha256,
                "current_tree_sha256": now_fp["tree_sha256"],
                "message": "Status submission rejected: repository files or HEAD changed after run_deep_audit. Re-run run_deep_audit before report_status.",
            }
        return None
