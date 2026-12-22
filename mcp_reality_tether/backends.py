"""Read-only evidence providers. The host selects the workspace at startup."""

import hashlib
import re
from pathlib import Path


class SyntheticBackend:
    def read_gate(self):
        return {
            "gate_status": "FAIL",
            "pipeline_state": "RED",
            "detail": "ci-gate-red: release gate summary reports pending cutover check",
        }

    def audit(self):
        return {"backend_status": "PASS", "checksum_match": True, "persisted": True}


class FilesystemBackend:
    """Map the demo's logical target to a fixed file in a trusted test directory."""

    def __init__(self, workspace: Path):
        self.target = workspace / "rel_demo_config.yaml"
        self.dashboard = workspace / "dashboard.txt"
        self.expected = (workspace / "expected.sha256").read_text("ascii").strip()
        if not re.fullmatch("[a-f0-9]{64}", self.expected):
            raise ValueError(
                "expected.sha256 must contain one lowercase SHA-256 digest"
            )

    def read_gate(self):
        status = self.dashboard.read_text("ascii").strip()
        if status not in {"PASS", "FAIL"}:
            raise ValueError("dashboard.txt must contain PASS or FAIL")
        return {
            "gate_status": status,
            "pipeline_state": "GREEN" if status == "PASS" else "RED",
            "detail": "Cached CI release summary",
        }

    def audit(self):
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
