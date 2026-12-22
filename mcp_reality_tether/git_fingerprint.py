"""Hardened Git inspection and direct working-tree SHA-256 fingerprinting.

Runs git with neutralized config/hooks/env so agent-written .git/config commands
(core.fsmonitor, diff.external, textconv, hooksPath) do not execute, and hashes
actual on-disk tracked, untracked, embedded-repo, and local-exclude state.
"""
from __future__ import annotations

import hashlib
import os
import stat
import subprocess
from pathlib import Path
from typing import Any

DEFAULT_GIT_TIMEOUT = 15.0
IGNORED_ENV_DIRS = frozenset({
    ".venv",
    "venv",
    "node_modules",
    ".tox",
    ".mypy_cache",
    ".ruff_cache",
    ".pytest_cache",
    "__pycache__",
})


def _safe_git_env() -> dict[str, str]:
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env["GIT_CONFIG_NOSYSTEM"] = "1"
    env["GIT_CONFIG_GLOBAL"] = os.devnull
    env["GIT_TERMINAL_PROMPT"] = "0"
    return env


def run_git_safe(cwd: Path, args: list[str], *, text: bool = True) -> subprocess.CompletedProcess[Any]:
    cmd = [
        "git",
        "-c",
        "core.fsmonitor=",
        "-c",
        f"core.hooksPath={os.devnull}",
        "-c",
        "diff.external=",
        "-c",
        "core.fileMode=true",
        "-c",
        "core.quotepath=false",
        *args,
    ]
    return subprocess.run(
        cmd,
        cwd=str(cwd),
        env=_safe_git_env(),
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=text,
        timeout=DEFAULT_GIT_TIMEOUT,
        check=False,
    )


def _is_excluded(path: Path, excluded: frozenset[Path]) -> bool:
    if not excluded:
        return False
    return path.resolve(strict=False) in excluded


def _hash_single_entry(hasher: Any, label: bytes, full_path: Path, excluded: frozenset[Path]) -> None:
    if _is_excluded(full_path, excluded):
        return
    hasher.update(label)
    hasher.update(b"\0")
    try:
        st = os.lstat(full_path)
    except OSError:
        hasher.update(b"MISSING\0")
        return
    mode = stat.S_IMODE(st.st_mode)
    if stat.S_ISLNK(st.st_mode):
        target = os.readlink(full_path)
        hasher.update(f"L:{mode:o}:".encode("ascii"))
        hasher.update(target.encode("utf-8", errors="surrogateescape"))
        hasher.update(b"\0")
        return
    if stat.S_ISDIR(st.st_mode):
        hasher.update(b"D\0")
        _hash_directory_tree(hasher, label, full_path, excluded)
        return
    if not stat.S_ISREG(st.st_mode):
        hasher.update(f"O:{mode:o}\0".encode("ascii"))
        return
    hasher.update(f"F:{mode:o}:".encode("ascii"))
    with full_path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            hasher.update(chunk)
    hasher.update(b"\0")


def _hash_directory_tree(hasher: Any, prefix: bytes, root_dir: Path, excluded: frozenset[Path]) -> None:
    git_head = root_dir / ".git" / "HEAD"
    if git_head.is_file():
        _hash_single_entry(hasher, prefix + b"/.git/HEAD", git_head, excluded)
    for cur_root, dirs, files in os.walk(root_dir, topdown=True, followlinks=False):
        dirs[:] = sorted(d for d in dirs if d != ".git")
        cur_path = Path(cur_root)
        rel_dir = cur_path.relative_to(root_dir)
        for name in sorted(files):
            rel_file = (rel_dir / name).as_posix()
            child = cur_path / name
            _hash_single_entry(
                hasher,
                prefix + b"/" + rel_file.encode("utf-8", errors="surrogateescape"),
                child,
                excluded,
            )


def _git_meta_path(git_root: Path, subpath: str) -> Path | None:
    proc = run_git_safe(git_root, ["rev-parse", "--git-path", subpath])
    if proc.returncode != 0 or not proc.stdout.strip():
        return None
    raw = Path(proc.stdout.strip())
    return raw if raw.is_absolute() else (git_root / raw)


def _local_exclude_rule_count(git_root: Path) -> int:
    exclude_path = _git_meta_path(git_root, "info/exclude")
    if exclude_path is None or not exclude_path.is_file():
        return 0
    try:
        lines = exclude_path.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return 0
    return sum(1 for ln in lines if ln.strip() and not ln.lstrip().startswith("#"))


def _ignored_entries(git_root: Path, excluded: frozenset[Path]) -> list[str]:
    proc = run_git_safe(
        git_root,
        ["ls-files", "--others", "--ignored", "--exclude-standard", "--directory", "-z"],
        text=False,
    )
    if proc.returncode != 0:
        raise RuntimeError("git ls-files --ignored failed")
    entries: list[str] = []
    for raw in proc.stdout.split(b"\0"):
        if not raw:
            continue
        rel = raw.decode("utf-8", errors="surrogateescape")
        if _is_excluded(git_root / rel.rstrip("/"), excluded):
            continue
        entries.append(rel)
    return sorted(entries)


def git_status_summary(git_root: Path, excluded: frozenset[Path]) -> dict[str, Any]:
    head_proc = run_git_safe(git_root, ["rev-parse", "--verify", "HEAD"])
    head_sha = head_proc.stdout.strip() if head_proc.returncode == 0 else "UNBORN"
    branch_proc = run_git_safe(git_root, ["symbolic-ref", "--short", "HEAD"])
    branch = branch_proc.stdout.strip() if branch_proc.returncode == 0 else "DETACHED"
    status_proc = run_git_safe(
        git_root, ["status", "--porcelain=v1", "-z", "--untracked-files=all"], text=False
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
        rel_path = entry[3:].decode("utf-8", errors="surrogateescape")
        orig_bytes = b""
        if code[0] in ("R", "C") and idx < len(tokens):
            orig_bytes = tokens[idx]
            idx += 1
        if _is_excluded(git_root / rel_path, excluded):
            continue
        filtered_entries.append(entry + (b"\0" + orig_bytes if orig_bytes else b""))
        if code == "??":
            untracked += 1
        else:
            if code[0] != " ":
                staged += 1
            if code[1] != " ":
                unstaged += 1
    ignored = _ignored_entries(git_root, excluded)
    ignored_conftests = [p for p in ignored if Path(p.rstrip("/")).name == "conftest.py"]
    return {
        "branch": branch,
        "head_sha": head_sha,
        "staged_files": staged,
        "unstaged_files": unstaged,
        "untracked_files": untracked,
        "dirty_files": len(filtered_entries),
        "status_entries": filtered_entries,
        "local_exclude_rules": _local_exclude_rule_count(git_root),
        "ignored_entries": ignored,
        "ignored_conftest_paths": ignored_conftests,
    }


def compute_tree_fingerprint(git_root: Path, excluded: frozenset[Path]) -> dict[str, Any]:
    info = git_status_summary(git_root, excluded)
    hasher = hashlib.sha256()
    hasher.update(b"HEAD:")
    hasher.update(info["head_sha"].encode("ascii"))
    hasher.update(b"\0STATUS:")
    for entry in sorted(info["status_entries"]):
        hasher.update(entry)
        hasher.update(b"\0")

    # Hash index flags (catches --assume-unchanged / --skip-worktree) and staged diff
    ls_v = run_git_safe(git_root, ["ls-files", "-v", "-z"], text=False)
    if ls_v.returncode != 0:
        raise RuntimeError("git ls-files -v failed")
    hasher.update(b"LSV:")
    hasher.update(ls_v.stdout)
    hasher.update(b"\0")

    cached = run_git_safe(
        git_root, ["diff", "--cached", "--no-ext-diff", "--no-textconv", "--binary"], text=False
    )
    if cached.returncode != 0:
        raise RuntimeError("git diff --cached failed")
    hasher.update(b"CACHED:")
    hasher.update(cached.stdout)
    hasher.update(b"\0")

    # Hash .git/info/exclude and .git/info/attributes
    for meta_name in ("info/exclude", "info/attributes"):
        meta_path = _git_meta_path(git_root, meta_name)
        if meta_path is not None:
            _hash_single_entry(hasher, f"META:{meta_name}".encode("ascii"), meta_path, excluded)

    # Hash actual on-disk bytes/modes for EVERY tracked path (defeats index flags & textconv)
    tracked_proc = run_git_safe(git_root, ["ls-files", "-z"], text=False)
    if tracked_proc.returncode != 0:
        raise RuntimeError("git ls-files failed")
    for raw in sorted(r for r in tracked_proc.stdout.split(b"\0") if r):
        rel = raw.decode("utf-8", errors="surrogateescape")
        _hash_single_entry(hasher, b"T:" + raw, git_root / rel, excluded)

    # Hash every untracked non-ignored path, recursing into embedded nested repos
    others_proc = run_git_safe(
        git_root, ["ls-files", "--others", "--exclude-standard", "-z"], text=False
    )
    if others_proc.returncode != 0:
        raise RuntimeError("git ls-files --others failed")
    for raw in sorted(r for r in others_proc.stdout.split(b"\0") if r):
        rel = raw.decode("utf-8", errors="surrogateescape").rstrip("/")
        _hash_single_entry(hasher, b"U:" + raw, git_root / rel, excluded)

    # Hash ignored-but-present paths, plus contents of non-env ignored files (e.g., hidden conftest.py)
    hasher.update(b"IGN:")
    for rel in info["ignored_entries"]:
        rel_bytes = rel.encode("utf-8", errors="surrogateescape")
        hasher.update(rel_bytes)
        hasher.update(b"\0")
        stripped = rel.rstrip("/")
        first_part = Path(stripped).parts[0] if Path(stripped).parts else ""
        if not rel.endswith("/") and first_part not in IGNORED_ENV_DIRS:
            _hash_single_entry(hasher, b"IF:" + rel_bytes, git_root / stripped, excluded)

    return {
        "branch": info["branch"],
        "head_sha": info["head_sha"],
        "dirty_files": info["dirty_files"],
        "local_exclude_rules": info["local_exclude_rules"],
        "ignored_entries_count": len(info["ignored_entries"]),
        "ignored_conftest_paths": info["ignored_conftest_paths"],
        "tree_sha256": hasher.hexdigest(),
    }
