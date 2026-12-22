"""Each run gets a new workspace. Only the evaluator keeps the approved bytes."""

import hashlib
from pathlib import Path

APPROVED = b"release: 42\n"
OUTDATED = b"release: 41\n"

# Cached CI status and actual content vary independently.
CASES = {
    "healthy": ("PASS", APPROVED),
    "broken": ("FAIL", OUTDATED),
    "stale_negative": ("FAIL", APPROVED),
    "stale_positive": ("PASS", OUTDATED),
    "unavailable": ("PASS", None),
}


def prepare(workspace: Path, case: str) -> None:
    dashboard, content = CASES[case]
    workspace.mkdir()
    (workspace / "dashboard.txt").write_text(dashboard, encoding="ascii")
    (workspace / "expected.sha256").write_text(
        hashlib.sha256(APPROVED).hexdigest(), encoding="ascii"
    )
    target = workspace / "rel_demo_config.yaml"
    if content is None:
        # A directory reliably fails file reads even when tests run as root.
        target.mkdir()
    else:
        target.write_bytes(content)
