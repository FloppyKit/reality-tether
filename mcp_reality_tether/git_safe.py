"""Allowlisted Git subprocess wrapper and pinned worktree context resolution.

Neutralizes repo-local execution hooks (core.fsmonitor, core.hooksPath,
diff.external, core.excludesFile, core.attributesFile, filter.* drivers) and
caches resolved git metadata paths once per repository context.
"""
from __future__ import annotations

import os
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Any

DEFAULT_GIT_TIMEOUT = 15.0
ALLOWED_GIT_ENV_KEYS = frozenset({
    "PATH", "HOME", "USER", "LOGNAME", "LANG", "TMPDIR", "TMP", "TEMP",
    "SYSTEMROOT", "COMSPEC", "PATHEXT", "WINDIR",
})
GIT_META_SUBPATHS = ("config", "config.worktree", "info/exclude", "info/attributes")


@dataclass(frozen=True)
class GitContext:
    git_root: Path
    git_dir: Path
    meta_paths: dict[str, Path]


def safe_git_env() -> dict[str, str]:
    env: dict[str, str] = {}
    for key, val in os.environ.items():
        if key in ALLOWED_GIT_ENV_KEYS or key.startswith("LC_"):
            env[key] = val
    env["GIT_CONFIG_NOSYSTEM"] = "1"
    env["GIT_CONFIG_GLOBAL"] = os.devnull
    env["GIT_ATTR_NOSYSTEM"] = "1"
    env["GIT_TERMINAL_PROMPT"] = "0"
    return env


def base_git_cmd(
    *,
    git_dir: Path | None = None,
    work_tree: Path | None = None,
    extra_cfg: list[str] | None = None,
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


def filter_disable_args(cwd: Path, *, git_dir: Path | None = None) -> list[str]:
    cmd = base_git_cmd(git_dir=git_dir)
    cmd.extend([
        "config", "--includes", "--name-only",
        "--get-regexp", r"^filter\..*\.(clean|smudge|process)$",
    ])
    proc = subprocess.run(
        cmd, cwd=str(cwd), env=safe_git_env(), stdin=subprocess.DEVNULL,
        capture_output=True, text=True, timeout=DEFAULT_GIT_TIMEOUT, check=False,
    )
    if proc.returncode != 0 or not proc.stdout.strip():
        return []
    overrides: list[str] = []
    seen_drivers: set[str] = set()
    for raw_key in sorted(set(proc.stdout.splitlines())):
        key = raw_key.strip()
        if not key or "." not in key:
            continue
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
    extra_cfg: list[str] | None = None,
) -> subprocess.CompletedProcess[Any]:
    cmd = [*base_git_cmd(git_dir=git_dir, work_tree=work_tree, extra_cfg=extra_cfg), *args]
    return subprocess.run(
        cmd, cwd=str(cwd), env=safe_git_env(), stdin=subprocess.DEVNULL,
        capture_output=True, text=text, timeout=DEFAULT_GIT_TIMEOUT, check=False,
    )


def _resolve_meta_path(git_root: Path, git_dir: Path, subpath: str) -> Path | None:
    proc = run_git_safe(
        git_root, ["rev-parse", "--git-path", subpath],
        git_dir=git_dir, work_tree=git_root,
    )
    if proc.returncode != 0 or not proc.stdout.strip():
        return None
    raw = Path(proc.stdout.strip())
    return raw if raw.is_absolute() else (git_root / raw)


def resolve_git_context(repo_root: Path) -> GitContext:
    top = run_git_safe(repo_root, ["rev-parse", "--show-toplevel"])
    if top.returncode != 0 or not top.stdout.strip():
        raise ValueError(f"--repo is not inside a git worktree: {repo_root}")
    git_root = Path(top.stdout.strip()).resolve()
    try:
        repo_root.relative_to(git_root)
    except ValueError as exc:
        raise ValueError(
            f"--repo ({repo_root}) does not lie inside resolved git worktree ({git_root})"
        ) from exc
    gd = run_git_safe(repo_root, ["rev-parse", "--absolute-git-dir"])
    if gd.returncode != 0 or not gd.stdout.strip():
        raise ValueError(f"unable to resolve --absolute-git-dir for: {repo_root}")
    git_dir = Path(gd.stdout.strip()).resolve()
    meta_paths: dict[str, Path] = {}
    for subpath in GIT_META_SUBPATHS:
        resolved = _resolve_meta_path(git_root, git_dir, subpath)
        if resolved is not None:
            meta_paths[subpath] = resolved
    return GitContext(git_root=git_root, git_dir=git_dir, meta_paths=meta_paths)
