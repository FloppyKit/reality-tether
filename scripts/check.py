# /// script
# requires-python = ">=3.10"
# dependencies = ["pytest==8.4.2", "ruff==0.17.8", "vulture==2.16"]
# ///
"""Run from the repository root with uv run --locked --script scripts/check.py."""

import argparse
import ast
import subprocess
import sys
from pathlib import Path

MAX_FILE = 400
MAX_FUNCTION = 80

# Freeze oversized v0.1.1 code at its current size until it is split.
FILE_CAPS = {"mcp_reality_tether/server.py": 492, "paper/generate_figures.py": 1201}
FUNCTION_CAPS = {
    ("mcp_reality_tether/server.py", "ReleaseSandboxState.call_tool"): 140,
    ("verify_and_demo.py", "cmd_verify"): 84,
    ("paper/generate_figures.py", "build_fig1"): 293,
    ("paper/generate_figures.py", "build_fig2"): 112,
    ("paper/generate_figures.py", "build_fig3"): 244,
    ("paper/generate_figures.py", "build_fig4"): 199,
    ("paper/generate_figures.py", "build_fig1.draw_curve_panel"): 84,
}


def functions(node, prefix=""):
    for child in ast.iter_child_nodes(node):
        name = prefix
        if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            name = f"{prefix}.{child.name}" if prefix else child.name
            if not isinstance(child, ast.ClassDef):
                yield name, child
        yield from functions(child, name)


def size_errors(path):
    source = path.read_text(encoding="utf-8")
    file = path.as_posix()
    lines = len(source.splitlines())
    limit = FILE_CAPS.get(file, MAX_FILE)
    if lines > limit:
        yield f"{file}:1: file has {lines} lines (max {limit})"
    for name, node in functions(ast.parse(source, filename=file)):
        start = node.decorator_list[0].lineno if node.decorator_list else node.lineno
        lines = node.end_lineno - start + 1
        limit = FUNCTION_CAPS.get((file, name), MAX_FUNCTION)
        if lines > limit:
            yield f"{file}:{start}: {name} has {lines} lines (max {limit})"


def run(*command):
    print("+", *command, flush=True)
    result = subprocess.run(command, check=False)
    if result.returncode:
        sys.exit(result.returncode)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--fast", action="store_true", help="only run static checks")
    args = parser.parse_args()
    ruff = ["ruff", "check", "--isolated", "--target-version", "py310"]
    run(*ruff, "--extend-select", "I,B,UP", ".")
    files = subprocess.check_output([*ruff, "--show-files", "."], text=True)
    paths = [
        Path(f).relative_to(Path.cwd()) for f in files.splitlines() if f.endswith(".py")
    ]
    errors = [error for path in paths for error in size_errors(path)]
    if errors:
        sys.exit("\n".join(errors))
    # The published figure generator has one unused palette entry.
    run("vulture", "--ignore-names", "C_PURPLE", *map(str, paths))
    if not args.fast:
        run(sys.executable, "-m", "pytest", "-q")
        run(sys.executable, "verify_and_demo.py", "--demo")


if __name__ == "__main__":
    main()
