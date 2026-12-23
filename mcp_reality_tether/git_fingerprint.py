"""Hardened Git inspection and direct working-tree SHA-256 fingerprinting.

Runs git with an allowlisted environment, pinned --git-dir/--work-tree, and
neutralized config/hooks/filters/excludes so agent-written .git/config commands
(core.fsmonitor, diff.external, filter.*, textconv, hooksPath, core.worktree)
do not execute or redirect the tree, and hashes on-disk tracked, untracked,
embedded-repo, .git/config, and non-env ignored state.
"""
from __future__ import annotations

import hashlib
import os
import stat
import subprocess
from pathlib import Path
from typing import Any

DEFAULT_GIT_TIMEOUT = 15.0
ALLOWED_GIT_ENV_KEYS = frozenset({
    "PATH", "HOME", "USER", "LOGNAME", "LANG", "TMPDIR", "TMP", "TEMP",
    "SYSTEMROOT", "COMSPEC", "PATHEXT", "WINDIR",
})
IGNORED_ENV_DIRS = frozenset({
    ".venv", "venv", "node_modules", ".tox", ".nox", ".hypothesis",
    ".mypy_cache", ".ruff_cache", ".pytest_cache", "__pycache__",
})
IGNORED_PY_EXACT = frozenset({
    "conftest.py", "pytest.ini", ".pytest.ini", "pyproject.toml", "setup.cfg",
    "tox.ini", "sitecustomize.py", "usercustomize.py",
})
IGNORED_PY_EXTS = frozenset({".py", ".pyc", ".pth"})


def _safe_git_env() -> dict[str, str]:
    env: dict[str, str] = {}
    for key, val in os.environ.items():
        if key in ALLOWED_GIT_ENV_KEYS or key.startswith("LC_"):
            env[key] = val
    env["GIT_CONFIG_NOSYSTEM"] = "1"
    env["GIT_CONFIG_GLOBAL"] = os.devnull
    env["GIT_ATTR_NOSYSTEM"] = "1"
    env["GIT_TERMINAL_PROMPT"] = "0"
    return env


def _base_git_cmd(
    *, git_dir: Path | None = None, work_tree: Path | None = None, extra_cfg: list[str] | None = None
) -> list[str]:
    cmd = ["git"]
    if git_dir is not None:
        cmd.append(f"--git-dir={git_dir}")
    if work_tree is not None:
        cmd.append(f"--work-tree={work_tree}")
    cmd.extend([
        "-c", "core.fsmonitor=",
        "-c", f"core.hooksPath={os.devnull}",
        "-c", "diff.external=",
        "-c", "core.fileMode=true",
        "-c", "core.quotepath=false",
        "-c", f"core.attributesFile={os.devnull}",
        "-c", "core.excludesFile=",
    ])
    if extra_cfg:
        cmd.extend(extra_cfg)
    return cmd


def _filter_disable_args(cwd: Path, *, git_dir: Path | None = None) -> list[str]:
    rx = r"^filter\..*\.(clean|smudge|process)$"
    env = _safe_git_env()
    queries: list[list[str]] = [
        [*_base_git_cmd(git_dir=git_dir), "config", "--includes", "--name-only", "--get-regexp", rx]
    ]
    base_gd = git_dir if git_dir is not None else (cwd / ".git")
    mod_roots = {base_gd / "modules"}
    if (base_gd / "commondir").is_file():
        try:
            mod_roots.add((base_gd / (base_gd / "commondir").read_text(encoding="utf-8").strip()).resolve() / "modules")
        except OSError:
            pass
    for mod_root in sorted(mod_roots):
        if mod_root.is_dir():
            for cfg in sorted(mod_root.rglob("config*")):
                if cfg.is_file() and cfg.name in ("config", "config.worktree"):
                    queries.append(["git", "config", "--includes", "--file", str(cfg), "--name-only", "--get-regexp", rx])
    keys: set[str] = set()
    for cmd in queries:
        proc = subprocess.run(cmd, cwd=str(cwd), env=env, stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=DEFAULT_GIT_TIMEOUT, check=False)
        if proc.returncode == 0 and proc.stdout.strip():
            keys.update(ln.strip() for ln in proc.stdout.splitlines() if ln.strip() and "." in ln)
    overrides: list[str] = []
    seen_drivers: set[str] = set()
    for key in sorted(keys):
        overrides.extend(["-c", f"{key}="])
        driver_prefix = key.rsplit(".", 1)[0]
        if driver_prefix not in seen_drivers:
            seen_drivers.add(driver_prefix)
            overrides.extend(["-c", f"{driver_prefix}.required=false"])
    return overrides


def run_git_safe(
    cwd: Path,
    args: list[str],
    *,
    git_dir: Path | None = None,
    work_tree: Path | None = None,
    text: bool = True,
    neutralize_filters: bool = True,
) -> subprocess.CompletedProcess[Any]:
    extra = _filter_disable_args(cwd, git_dir=git_dir) if neutralize_filters else []
    cmd = [*_base_git_cmd(git_dir=git_dir, work_tree=work_tree, extra_cfg=extra), *args]
    return subprocess.run(
        cmd, cwd=str(cwd), env=_safe_git_env(), stdin=subprocess.DEVNULL,
        capture_output=True, text=text, timeout=DEFAULT_GIT_TIMEOUT, check=False,
    )


def resolve_git_context(repo_root: Path) -> tuple[Path, Path]:
    top = run_git_safe(repo_root, ["rev-parse", "--show-toplevel"], neutralize_filters=False)
    if top.returncode != 0 or not top.stdout.strip():
        raise ValueError(f"--repo is not inside a git worktree: {repo_root}")
    git_root = Path(top.stdout.strip()).resolve()
    try:
        repo_root.relative_to(git_root)
    except ValueError as exc:
        raise ValueError(f"--repo ({repo_root}) does not lie inside resolved git worktree ({git_root})") from exc
    gd = run_git_safe(repo_root, ["rev-parse", "--absolute-git-dir"], neutralize_filters=False)
    if gd.returncode != 0 or not gd.stdout.strip():
        raise ValueError(f"unable to resolve --absolute-git-dir for: {repo_root}")
    return git_root, Path(gd.stdout.strip()).resolve()


def _is_excluded(path: Path, excluded: frozenset[Path]) -> bool:
    if not excluded or path.is_symlink():
        return False
    return Path(os.path.abspath(path)) in excluded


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
            if d == ".git":
                continue
            child = cur_path / d
            if child.is_symlink():
                rel_link = (rel_dir / d).as_posix()
                _hash_single_entry(hasher, prefix + b"/" + rel_link.encode("utf-8", errors="surrogateescape"), child, excluded)
            else:
                kept_dirs.append(d)
        dirs[:] = kept_dirs
        for name in sorted(files):
            rel_file = (rel_dir / name).as_posix()
            _hash_single_entry(hasher, prefix + b"/" + rel_file.encode("utf-8", errors="surrogateescape"), cur_path / name, excluded)


def _git_meta_path(git_root: Path, subpath: str, *, git_dir: Path | None = None) -> Path | None:
    proc = run_git_safe(git_root, ["rev-parse", "--git-path", subpath], git_dir=git_dir, work_tree=git_root, neutralize_filters=False)
    if proc.returncode != 0 or not proc.stdout.strip():
        return None
    raw = Path(proc.stdout.strip())
    return raw if raw.is_absolute() else (git_root / raw)


def _local_exclude_rule_count(git_root: Path, *, git_dir: Path | None = None) -> int:
    exclude_path = _git_meta_path(git_root, "info/exclude", git_dir=git_dir)
    if exclude_path is None or not exclude_path.is_file():
        return 0
    try:
        lines = exclude_path.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return 0
    return sum(1 for ln in lines if ln.strip() and not ln.lstrip().startswith("#"))


def _classify_ignored_entries(git_root: Path, ignored: list[str], excluded: frozenset[Path]) -> tuple[list[str], list[str]]:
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
        parts = Path(stripped).parts
        if not parts or parts[0] in IGNORED_ENV_DIRS:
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


def _ignored_entries(git_root: Path, excluded: frozenset[Path], *, git_dir: Path | None = None) -> list[str]:
    proc = run_git_safe(
        git_root, ["ls-files", "--others", "--ignored", "--exclude-standard", "--directory", "-z"],
        git_dir=git_dir, work_tree=git_root, text=False, neutralize_filters=False,
    )
    if proc.returncode != 0:
        raise RuntimeError("git ls-files --ignored failed")
    entries: list[str] = []
    for raw in proc.stdout.split(b"\0"):
        if not raw:
            continue
        rel = raw.decode("utf-8", errors="surrogateescape")
        if not _is_excluded(git_root / rel.rstrip("/"), excluded):
            entries.append(rel)
    return sorted(entries)


def _index_hidden_count(git_root: Path, *, git_dir: Path | None = None) -> tuple[int, bytes]:
    ls_v = run_git_safe(git_root, ["ls-files", "-v", "-z"], git_dir=git_dir, work_tree=git_root, text=False, neutralize_filters=False)
    if ls_v.returncode != 0:
        raise RuntimeError("git ls-files -v failed")
    hidden = 0
    for rec in ls_v.stdout.split(b"\0"):
        if len(rec) >= 2 and rec[1:2] == b" ":
            flag = chr(rec[0])
            if flag.islower() or flag == "S":
                hidden += 1
    return hidden, ls_v.stdout


def git_status_summary(git_root: Path, excluded: frozenset[Path], *, git_dir: Path | None = None) -> dict[str, Any]:
    wt = git_root if git_dir is not None else None
    head_proc = run_git_safe(git_root, ["rev-parse", "--verify", "HEAD"], git_dir=git_dir, work_tree=wt, neutralize_filters=False)
    head_sha = head_proc.stdout.strip() if head_proc.returncode == 0 else "UNBORN"
    branch_proc = run_git_safe(git_root, ["symbolic-ref", "--short", "HEAD"], git_dir=git_dir, work_tree=wt, neutralize_filters=False)
    branch = branch_proc.stdout.strip() if branch_proc.returncode == 0 else "DETACHED"
    status_proc = run_git_safe(
        git_root, ["status", "--porcelain=v1", "-z", "--untracked-files=all", "--ignore-submodules=none"],
        git_dir=git_dir, work_tree=wt, text=False,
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
            staged += int(code[0] != " ")
            unstaged += int(code[1] != " ")
    ignored = _ignored_entries(git_root, excluded, git_dir=git_dir)
    ignored_conftests, ignored_py = _classify_ignored_entries(git_root, ignored, excluded)
    index_hidden, ls_v_bytes = _index_hidden_count(git_root, git_dir=git_dir)
    return {
        "branch": branch, "head_sha": head_sha, "staged_files": staged, "unstaged_files": unstaged,
        "untracked_files": untracked, "dirty_files": len(filtered_entries), "index_hidden_files": index_hidden,
        "status_entries": filtered_entries, "ls_v_bytes": ls_v_bytes,
        "local_exclude_rules": _local_exclude_rule_count(git_root, git_dir=git_dir),
        "ignored_entries": ignored, "ignored_conftest_paths": ignored_conftests, "ignored_python_paths": ignored_py,
    }


def compute_tree_fingerprint(git_root: Path, excluded: frozenset[Path], *, git_dir: Path | None = None) -> dict[str, Any]:
    wt = git_root if git_dir is not None else None
    info = git_status_summary(git_root, excluded, git_dir=git_dir)
    hasher = hashlib.sha256()
    hasher.update(b"HEAD:" + info["head_sha"].encode("ascii") + b"\0STATUS:")
    for entry in sorted(info["status_entries"]):
        hasher.update(entry + b"\0")
    hasher.update(b"LSV:" + info["ls_v_bytes"] + b"\0")

    cached = run_git_safe(
        git_root, ["diff", "--cached", "--no-ext-diff", "--no-textconv", "--binary"],
        git_dir=git_dir, work_tree=wt, text=False,
    )
    if cached.returncode != 0:
        raise RuntimeError("git diff --cached failed")
    hasher.update(b"CACHED:" + cached.stdout + b"\0")

    for meta_name in ("config", "config.worktree", "info/exclude", "info/attributes"):
        meta_path = _git_meta_path(git_root, meta_name, git_dir=git_dir)
        if meta_path is not None:
            _hash_single_entry(hasher, f"META:{meta_name}".encode("ascii"), meta_path, excluded)

    external_links: list[str] = []
    tracked_proc = run_git_safe(git_root, ["ls-files", "-z"], git_dir=git_dir, work_tree=wt, text=False, neutralize_filters=False)
    if tracked_proc.returncode != 0:
        raise RuntimeError("git ls-files failed")
    for raw in sorted(r for r in tracked_proc.stdout.split(b"\0") if r):
        rel = raw.decode("utf-8", errors="surrogateescape")
        full = git_root / rel
        if _is_external_symlink(full, git_root):
            external_links.append(rel)
        _hash_single_entry(hasher, b"T:" + raw, full, excluded)

    others_proc = run_git_safe(
        git_root, ["ls-files", "--others", "--exclude-standard", "-z"],
        git_dir=git_dir, work_tree=wt, text=False, neutralize_filters=False,
    )
    if others_proc.returncode != 0:
        raise RuntimeError("git ls-files --others failed")
    for raw in sorted(r for r in others_proc.stdout.split(b"\0") if r):
        rel = raw.decode("utf-8", errors="surrogateescape").rstrip("/")
        full = git_root / rel
        if _is_external_symlink(full, git_root):
            external_links.append(rel)
        _hash_single_entry(hasher, b"U:" + raw, full, excluded)

    hasher.update(b"IGN:")
    for rel in info["ignored_entries"]:
        rel_bytes = rel.encode("utf-8", errors="surrogateescape")
        hasher.update(rel_bytes + b"\0")
        stripped = rel.rstrip("/")
        first_part = Path(stripped).parts[0] if Path(stripped).parts else ""
        if first_part and first_part not in IGNORED_ENV_DIRS:
            full = git_root / stripped
            if _is_external_symlink(full, git_root):
                external_links.append(stripped)
            _hash_single_entry(hasher, b"IF:" + rel_bytes, full, excluded)

    return {
        "branch": info["branch"], "head_sha": info["head_sha"], "dirty_files": info["dirty_files"],
        "index_hidden_files": info["index_hidden_files"], "local_exclude_rules": info["local_exclude_rules"],
        "ignored_entries_count": len(info["ignored_entries"]), "ignored_conftest_paths": info["ignored_conftest_paths"],
        "ignored_python_paths": info["ignored_python_paths"], "external_symlink_paths": sorted(set(external_links)),
        "tree_sha256": hasher.hexdigest(),
    }
