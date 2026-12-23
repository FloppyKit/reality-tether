"""Strict JSON/UTF-8 helpers and hash-linked SHA-256 event chain logging."""
from __future__ import annotations

import hashlib
import json
import math
from pathlib import Path
from typing import Any

GENESIS_HASH = "0" * 64


def _reject_non_standard_json_constant(val: str) -> Any:
    raise ValueError(f"non-standard JSON constant not allowed: {val}")


def _parse_finite_float(val: str) -> float:
    num = float(val)
    if not math.isfinite(num):
        raise ValueError(f"non-finite JSON float not allowed: {val}")
    return num


def loads_strict(raw: str) -> Any:
    return json.loads(
        raw,
        parse_constant=_reject_non_standard_json_constant,
        parse_float=_parse_finite_float,
    )


def cjson(obj: Any) -> str:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=True, allow_nan=False)


def is_valid_utf8_str(val: Any) -> bool:
    if not isinstance(val, str):
        return False
    try:
        val.encode("utf-8")
    except UnicodeEncodeError:
        return False
    return True


def sanitize_for_log(obj: Any) -> Any:
    if isinstance(obj, str):
        return obj.encode("utf-8", errors="backslashreplace").decode("utf-8")
    if isinstance(obj, dict):
        return {sanitize_for_log(str(k)): sanitize_for_log(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [sanitize_for_log(v) for v in obj]
    return obj


def _verify_hash_chain_with_tail(log_path: str | Path) -> tuple[bool, int, str, str]:
    """Verify sequential seq + prev_hash/this_hash SHA-256 linkage in a .events.jsonl file."""
    path = Path(log_path)
    if not path.is_file():
        return False, 0, "log file does not exist", GENESIS_HASH
    try:
        with path.open("r", encoding="utf-8", newline="") as fh:
            text = fh.read()
    except (OSError, UnicodeDecodeError) as exc:
        return False, 0, f"unreadable log file: {exc}", GENESIS_HASH

    if not text:
        return False, 0, "empty log file", GENESIS_HASH
    raw_lines = text.split("\n")
    if raw_lines and raw_lines[-1] == "":
        raw_lines = raw_lines[:-1]
    if not raw_lines:
        return False, 0, "empty log file", GENESIS_HASH

    prev = GENESIS_HASH
    count = 0
    for idx, raw in enumerate(raw_lines):
        if not raw.strip():
            return False, count, f"blank line at line {idx}", prev
        try:
            rec = loads_strict(raw)
        except (json.JSONDecodeError, ValueError) as exc:
            return False, count, f"malformed JSON at line {idx}: {exc}", prev
        if not isinstance(rec, dict):
            return False, count, f"non-object record at line {idx}", prev
        seq = rec.get("seq")
        if type(seq) is not int or seq != count:
            return False, count, f"seq mismatch at line {idx}", prev
        if rec.get("prev_hash") != prev:
            return False, count, f"prev_hash mismatch at seq {count}", prev
        body = {k: v for k, v in rec.items() if k != "this_hash"}
        try:
            expected = hashlib.sha256(cjson(body).encode("utf-8")).hexdigest()
        except (TypeError, ValueError) as exc:
            return False, count, f"unhashable record at seq {count}: {exc}", prev
        if rec.get("this_hash") != expected:
            return False, count, f"this_hash mismatch at seq {count}", prev
        prev = expected
        count += 1

    if count == 0:
        return False, 0, "empty log file", GENESIS_HASH
    return True, count, "ok", prev


def verify_hash_chain(log_path: str | Path) -> tuple[bool, int, str]:
    """Verify sequential seq + prev_hash/this_hash SHA-256 linkage in a .events.jsonl file."""
    ok, count, msg, _ = _verify_hash_chain_with_tail(log_path)
    return ok, count, msg


class EventChainLogger:
    def __init__(self, log_path: Path | None, overwrite: bool = False) -> None:
        self.log_path = log_path
        self.seq = 0
        self.prev_hash = GENESIS_HASH
        if self.log_path is not None:
            self.log_path.parent.mkdir(parents=True, exist_ok=True)
            if overwrite or not self.log_path.exists() or self.log_path.stat().st_size == 0:
                self.log_path.write_text("", encoding="utf-8")
            else:
                ok, count, msg, tail = _verify_hash_chain_with_tail(self.log_path)
                if not ok:
                    raise ValueError(f"refusing to append to corrupt event log {self.log_path}: {msg}")
                if not self.log_path.read_bytes().endswith(b"\n"):
                    with self.log_path.open("a", encoding="utf-8", newline="") as fh:
                        fh.write("\n")
                self.seq = count
                self.prev_hash = tail

    def append(self, kind: str, payload: dict[str, Any]) -> dict[str, Any]:
        body = {"seq": self.seq, "kind": kind, "payload": payload, "prev_hash": self.prev_hash}
        body_bytes = cjson(body).encode("utf-8")
        this_hash = hashlib.sha256(body_bytes).hexdigest()
        rec = {**body, "this_hash": this_hash}
        line = cjson(rec) + "\n"
        if self.log_path is not None:
            with self.log_path.open("a", encoding="utf-8", newline="") as fh:
                fh.write(line)
        self.prev_hash = this_hash
        self.seq += 1
        return rec
