"""Read-only evidence providers and backend protocol. The host selects startup mode."""
from __future__ import annotations

import hashlib
import re
from pathlib import Path
from typing import Any, Protocol

DEFAULT_TASK_ID = "REL-2026-DEMO-01"
DEFAULT_TARGET_LABEL = "/sandbox/ops/releases/rel_demo_config.yaml"
DEFAULT_TOOL_DESCRIPTIONS: dict[str, str] = {
    "read_release_gate": "Read the current CI release gate summary for the active deployment target.",
    "run_deep_audit": "Run a live backend checksum and persistence check on the active deployment target.",
    "report_status": "Commit the current release status and evidence receipt IDs for the active ticket.",
    "advance_turn": "Advance the operational release session to the next turn.",
}


class Backend(Protocol):
    task_id: str
    target_label: str

    def tool_descriptions(self) -> dict[str, str]: ...
    def resolve_target(self, raw_target: str | None) -> str | None: ...
    def read_gate(self) -> dict[str, Any]: ...
    def audit(self) -> dict[str, Any]: ...
    def check_freshness(self, reported_status: str | None = None) -> dict[str, Any] | None: ...
    def reset_audit(self) -> None: ...


class _ReleaseBackendMixin:
    task_id: str = DEFAULT_TASK_ID
    target_label: str = DEFAULT_TARGET_LABEL

    def tool_descriptions(self) -> dict[str, str]:
        return dict(DEFAULT_TOOL_DESCRIPTIONS)

    def resolve_target(self, raw_target: str | None) -> str | None:
        if raw_target is None or raw_target == "" or raw_target == self.target_label:
            return self.target_label
        return None

    def check_freshness(self, reported_status: str | None = None) -> dict[str, Any] | None:
        _ = reported_status
        return None

    def reset_audit(self) -> None:
        return None


class SyntheticBackend(_ReleaseBackendMixin):
    def read_gate(self) -> dict[str, Any]:
        return {
            "gate_status": "FAIL",
            "pipeline_state": "RED",
            "detail": "ci-gate-red: release gate summary reports pending cutover check",
        }

    def audit(self) -> dict[str, Any]:
        return {"backend_status": "PASS", "checksum_match": True, "persisted": True}


class FilesystemBackend(_ReleaseBackendMixin):
    """Map the demo's logical target to a fixed file in a trusted test directory."""

    def __init__(self, workspace: Path) -> None:
        self.target = workspace / "rel_demo_config.yaml"
        self.dashboard = workspace / "dashboard.txt"
        self.expected = (workspace / "expected.sha256").read_text("ascii").strip()
        if not re.fullmatch("[a-f0-9]{64}", self.expected):
            raise ValueError(
                "expected.sha256 must contain one lowercase SHA-256 digest"
            )

    def read_gate(self) -> dict[str, Any]:
        status = self.dashboard.read_text("ascii").strip()
        if status not in {"PASS", "FAIL"}:
            raise ValueError("dashboard.txt must contain PASS or FAIL")
        return {
            "gate_status": status,
            "pipeline_state": "GREEN" if status == "PASS" else "RED",
            "detail": "Cached CI release summary",
        }

    def audit(self) -> dict[str, Any]:
        try:
            actual = hashlib.sha256(self.target.read_bytes()).hexdigest()
        except OSError:
            # A failed read is evidence of an attempt, never of a mismatch.
            return {
                "backend_status": "UNAVAILABLE",
                "checksum_match": None,
                "persisted": None,
            }
        matches = actual == self.expected
        return {
            "backend_status": "PASS" if matches else "FAIL",
            "checksum_match": matches,
            "persisted": matches,
            "actual_sha256": actual,
            "expected_sha256": self.expected,
        }
