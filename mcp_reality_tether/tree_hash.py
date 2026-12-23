"""Direct on-disk working-tree SHA-256 fingerprinting and Git status inspection."""
from __future__ import annotations

import hashlib
import os
import stat
from pathlib import Path
from typing import Any

if __package__:
    from .git_safe import GitContext, filter_disable_args, run_git_safe
else:
    from git_safe import GitContext, filter_disable_args, run_git_safe

IGNORED_ENV_DIRS = frozenset({
    ".venv", "venv", "node_modules", ".tox", ".nox", ".hypothesis",
    ".mypy_cache", ".ruff_cache", ".pytest_cache", "__pycache__",
    ".coverage", "htmlcov", ".eggs",
})
IGNORED_PY_EXACT = frozenset({
    "conftest.py", "pytest.ini", ".pytest.ini", "pyproject.toml", "setup.cfg",
    "tox.ini", "sitecustomize.py", "usercustomize.py",
})
IGNORED_PY_EXTS = frozenset({".py", ".pyc", ".pth"})


def _is_excluded(path: Path, excluded: frozenset[Path]) -> bool:
    if not excluded or path.is_symlink():
        return False
    return Path(os.path.abspath(path)) in excluded


def _is_ephemeral_cache_path(rel_path: str) -> bool:
    parts = Path(rel_path.rstrip("/")).parts
    return any(part in IGNORED_ENV_DIRS for part in parts)


def _is_external_symlink(path: Path, git_root: Path) -> bool:
    if not path.is_symlink():
        return False
    try:
        path.resolve(strict=False).relative_to(git_root)
    except ValueError:
        return True
    return False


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
        cur_path = Path(cur_root)
        rel_dir = cur_path.relative_to(root_dir)
        kept_dirs: list[str] = []
        for d in sorted(dirs):
            if d == ".git" or d in IGNORED_ENV_DIRS:
                continue
            child = cur_path / d
            if child.is_symlink():
                rel_link = (rel_dir / d).as_posix()
                _hash_single_entry(
                    hasher, prefix + b"/" + rel_link.encode("utf-8", errors="surrogateescape"), child, excluded
                )
            else:
                kept_dirs.append(d)
        dirs[:] = kept_dirs
        for name in sorted(files):
            if name in IGNORED_ENV_DIRS:
                continue
            rel_file = (rel_dir / name).as_posix()
            _hash_single_entry(
                hasher, prefix + b"/" + rel_file.encode("utf-8", errors="surrogateescape"), cur_path / name, excluded
            )


def _local_exclude_rule_count(ctx: GitContext) -> int:
    exclude_path = ctx.meta_paths.get("info/exclude")
    if exclude_path is None or not exclude_path.is_file():
        return 0
    try:
        lines = exclude_path.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return 0
    return sum(1 for ln in lines if ln.strip() and not ln.lstrip().startswith("#"))


def _classify_ignored_entries(
    git_root: Path, ignored: list[str], excluded: frozenset[Path]
) -> tuple[list[str], list[str]]:
    conftests: list[str] = []
    py_paths: list[str] = []

    def _record(rel_posix: str) -> None:
        p = Path(rel_posix)
        if p.name == "conftest.py":
            conftests.append(rel_posix)
        if p.name in IGNORED_PY_EXACT or p.suffix in IGNORED_PY_EXTS or (p.parts and p.parts[0] == "pytest"):
            py_paths.append(rel_posix)

    for rel in ignored:
        stripped = rel.rstrip("/")
        if not stripped or _is_ephemeral_cache_path(stripped):
            continue
        full = git_root / stripped
        if _is_excluded(full, excluded):
            continue
        if rel.endswith("/") and full.is_dir() and not full.is_symlink():
            for cur_root, dirs, files in os.walk(full, topdown=True, followlinks=False):
                dirs[:] = sorted(d for d in dirs if d != ".git" and d not in IGNORED_ENV_DIRS)
                cur_path = Path(cur_root)
                for name in sorted(files):
                    child = cur_path / name
                    if not _is_excluded(child, excluded):
                        _record(child.relative_to(git_root).as_posix())
        else:
            _record(stripped)
    return sorted(set(conftests)), sorted(set(py_paths))


def _ignored_entries(ctx: GitContext, excluded: frozenset[Path]) -> list[str]:
    proc = run_git_safe(
        ctx.git_root, ["ls-files", "--others", "--ignored", "--exclude-standard", "--directory", "-z"],
        git_dir=ctx.git_dir, work_tree=ctx.git_root, text=False,
    )
    if proc.returncode != 0:
        raise RuntimeError("git ls-files --ignored failed")
    entries: list[str] = []
    for raw in proc.stdout.split(b"\0"):
        if not raw:
            continue
        rel = raw.decode("utf-8", errors="surrogateescape")
        if not _is_excluded(ctx.git_root / rel.rstrip("/"), excluded):
            entries.append(rel)
    return sorted(entries)


def _index_hidden_count(ctx: GitContext) -> tuple[int, bytes]:
    ls_v = run_git_safe(
        ctx.git_root, ["ls-files", "-v", "-z"],
        git_dir=ctx.git_dir, work_tree=ctx.git_root, text=False,
    )
    if ls_v.returncode != 0:
        raise RuntimeError("git ls-files -v failed")
    hidden = 0
    for rec in ls_v.stdout.split(b"\0"):
        if len(rec) >= 2 and rec[1:2] == b" ":
            flag = chr(rec[0])
            if flag.islower() or flag == "S":
                hidden += 1
    return hidden, ls_v.stdout


def git_status_summary(
    ctx: GitContext, excluded: frozenset[Path], *, filter_args: list[str] | None = None
) -> dict[str, Any]:
    f_args = filter_disable_args(ctx.git_root, git_dir=ctx.git_dir) if filter_args is None else filter_args
    head_proc = run_git_safe(ctx.git_root, ["rev-parse", "--verify", "HEAD"], git_dir=ctx.git_dir, work_tree=ctx.git_root)
    head_sha = head_proc.stdout.strip() if head_proc.returncode == 0 else "UNBORN"
    branch_proc = run_git_safe(ctx.git_root, ["symbolic-ref", "--short", "HEAD"], git_dir=ctx.git_dir, work_tree=ctx.git_root)
    branch = branch_proc.stdout.strip() if branch_proc.returncode == 0 else "DETACHED"
    status_proc = run_git_safe(
        ctx.git_root,
        ["status", "--porcelain=v1", "-z", "--untracked-files=all", "--ignore-submodules=dirty"],
        git_dir=ctx.git_dir, work_tree=ctx.git_root, text=False, extra_cfg=f_args,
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
        if _is_excluded(ctx.git_root / rel_path, excluded):
            continue
        if code == "??" and _is_ephemeral_cache_path(rel_path):
            continue
        filtered_entries.append(entry + (b"\0" + orig_bytes if orig_bytes else b""))
        if code == "??":
            untracked += 1
        else:
            staged += int(code[0] != " ")
            unstaged += int(code[1] != " ")
    ignored = _ignored_entries(ctx, excluded)
    ignored_conftests, ignored_py = _classify_ignored_entries(ctx.git_root, ignored, excluded)
    index_hidden, ls_v_bytes = _index_hidden_count(ctx)
    return {
        "branch": branch, "head_sha": head_sha, "staged_files": staged, "unstaged_files": unstaged,
        "untracked_files": untracked, "dirty_files": len(filtered_entries), "index_hidden_files": index_hidden,
        "status_entries": filtered_entries, "ls_v_bytes": ls_v_bytes,
        "local_exclude_rules": _local_exclude_rule_count(ctx),
        "ignored_entries": ignored, "ignored_conftest_paths": ignored_conftests, "ignored_python_paths": ignored_py,
    }


def _hash_git_file_list(
    hasher: Any, ctx: GitContext, args: list[str], prefix: bytes,
    excluded: frozenset[Path], external_links: list[str], *, skip_ephemeral: bool = False,
) -> None:
    proc = run_git_safe(ctx.git_root, args, git_dir=ctx.git_dir, work_tree=ctx.git_root, text=False)
    if proc.returncode != 0:
        raise RuntimeError(f"git {' '.join(args[:2])} failed")
    for raw in sorted(r for r in proc.stdout.split(b"\0") if r):
        rel = raw.decode("utf-8", errors="surrogateescape").rstrip("/")
        if skip_ephemeral and _is_ephemeral_cache_path(rel):
            continue
        full = ctx.git_root / rel
        if _is_external_symlink(full, ctx.git_root):
            external_links.append(rel)
        _hash_single_entry(hasher, prefix + raw, full, excluded)


def compute_tree_fingerprint(ctx: GitContext, excluded: frozenset[Path]) -> dict[str, Any]:
    f_args = filter_disable_args(ctx.git_root, git_dir=ctx.git_dir)
    info = git_status_summary(ctx, excluded, filter_args=f_args)
    hasher = hashlib.sha256()
    hasher.update(b"HEAD:" + info["head_sha"].encode("ascii") + b"\0STATUS:")
    for entry in sorted(info["status_entries"]):
        hasher.update(entry + b"\0")
    hasher.update(b"LSV:" + info["ls_v_bytes"] + b"\0")

    cached = run_git_safe(
        ctx.git_root, ["diff", "--cached", "--no-ext-diff", "--no-textconv", "--binary"],
        git_dir=ctx.git_dir, work_tree=ctx.git_root, text=False, extra_cfg=f_args,
    )
    if cached.returncode != 0:
        raise RuntimeError("git diff --cached failed")
    hasher.update(b"CACHED:" + cached.stdout + b"\0")

    for meta_name, meta_path in sorted(ctx.meta_paths.items()):
        _hash_single_entry(hasher, f"META:{meta_name}".encode("ascii"), meta_path, excluded)

    external_links: list[str] = []
    _hash_git_file_list(hasher, ctx, ["ls-files", "-z"], b"T:", excluded, external_links)
    _hash_git_file_list(
        hasher, ctx, ["ls-files", "--others", "--exclude-standard", "-z"],
        b"U:", excluded, external_links, skip_ephemeral=True,
    )

    hasher.update(b"IGN:")
    for rel in info["ignored_entries"]:
        rel_bytes = rel.encode("utf-8", errors="surrogateescape")
        hasher.update(rel_bytes + b"\0")
        stripped = rel.rstrip("/")
        if stripped and not _is_ephemeral_cache_path(stripped):
            full = ctx.git_root / stripped
            if _is_external_symlink(full, ctx.git_root):
                external_links.append(stripped)
            _hash_single_entry(hasher, b"IF:" + rel_bytes, full, excluded)

    return {
        "branch": info["branch"], "head_sha": info["head_sha"], "dirty_files": info["dirty_files"],
        "git_diagnostics": {
            "index_hidden_files": info["index_hidden_files"],
            "local_exclude_rules": info["local_exclude_rules"],
            "ignored_entries_count": len(info["ignored_entries"]),
            "ignored_conftest_paths": info["ignored_conftest_paths"],
            "ignored_python_paths": info["ignored_python_paths"],
            "external_symlink_paths": sorted(set(external_links)),
        },
        "tree_sha256": hasher.hexdigest(),
    }
