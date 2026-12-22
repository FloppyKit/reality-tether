# Development checks

Install Git and uv. From the repository root, enable the native hooks once per clone and run all checks.

```sh
git config --local core.hooksPath .githooks
uv run --locked --script scripts/check.py
```

- **Pre-commit** runs Ruff, Python line limits and Vulture on a temporary copy of the staged tree. Append `--fast` to the check command to run these checks on your working tree.
- **Pre-push** checks each distinct pushed tip and also runs pytest and the offline MCP replay. Neither hook edits your working files.
- **GitHub Actions** runs the same full command on Python 3.10, 3.12 and 3.14. Version tags also verify the release manifest and regenerate the figures. Preserve the published checksums and timestamp proof when developing.

Python files have a limit of 400 physical lines. Functions and methods have a limit of 80 lines including decorators. Existing exceptions in `scripts/check.py` cap oversized code at its v0.1.1 size. Remove each exception once the code fits. Vulture ignores the existing figure palette constant `C_PURPLE`.

Tool dependencies are separate from the runtime. Run `uv lock --script scripts/check.py` when changing their pins. The first run may download Python and tools.
