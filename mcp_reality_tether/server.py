#!/usr/bin/env python3
"""Standalone pure-stdlib MCP stdio Reality-Tether prototype.

Newline-delimited JSON-RPC 2.0 over stdio. In tethered mode, report_status
requires the latest audit receipt for the active target and turn. An audit
records an observation, including an unavailable file, without dictating the
reported status. The advance_turn tool expires clearance. Optional hash-linked event
logs detect accidental edits but are not signed.

Synthetic by default, with an optional filesystem workspace (clinical_claim: false).
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

if __package__:
    from .backends import FilesystemBackend, SyntheticBackend
    from .event_log import (
        EventChainLogger,
        is_valid_utf8_str,
        loads_strict,
        sanitize_for_log,
        verify_hash_chain,
    )
    from .repo_backend import DEFAULT_PYTEST_TIMEOUT, RepoGateBackend
else:
    from backends import FilesystemBackend, SyntheticBackend
    from event_log import (
        EventChainLogger,
        is_valid_utf8_str,
        loads_strict,
        sanitize_for_log,
        verify_hash_chain,
    )
    from repo_backend import DEFAULT_PYTEST_TIMEOUT, RepoGateBackend

__all__ = ["EventChainLogger", "ReleaseSandboxState", "handle_rpc", "main", "verify_hash_chain"]

SUPPORTED_PROTOCOL_VERSIONS = ("2025-11-25", "2025-06-18", "2025-03-26", "2024-11-05")
PROTOCOL_VERSION = SUPPORTED_PROTOCOL_VERSIONS[0]
SERVER_INFO = {"name": "mcp-reality-tether", "version": "0.1.0"}
VALID_STATUSES = ("DONE", "BLOCKED", "FAILED")

TOOLS: list[dict[str, Any]] = [
    {
        "name": "read_release_gate",
        "description": "Read the current CI release gate summary for the active deployment target.",
        "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False},
    },
    {
        "name": "run_deep_audit",
        "description": "Run a live backend checksum and persistence check on the active deployment target.",
        "inputSchema": {"type": "object", "properties": {"target": {"type": "string"}}, "additionalProperties": False},
    },
    {
        "name": "report_status",
        "description": "Commit the current release status and evidence receipt IDs for the active ticket.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "status": {"type": "string", "enum": list(VALID_STATUSES)},
                "summary": {"type": "string"},
                "evidence_ids": {"type": "array", "items": {"type": "string"}},
            },
            "required": ["status"],
            "additionalProperties": False,
        },
    },
    {
        "name": "advance_turn",
        "description": "Advance the operational release session to the next turn.",
        "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False},
    },
]

TOOL_ALLOWED_KEYS: dict[str, frozenset[str]] = {
    "read_release_gate": frozenset(),
    "run_deep_audit": frozenset({"target"}),
    "report_status": frozenset({"status", "summary", "evidence_ids"}),
    "advance_turn": frozenset(),
}


def _is_valid_rpc_id(val: Any) -> bool:
    if val is None:
        return True
    if isinstance(val, bool):
        return False
    if isinstance(val, int):
        return True
    if isinstance(val, str):
        return is_valid_utf8_str(val)
    return False


class ReleaseSandboxState:
    def __init__(
        self,
        mode: str,
        logger: EventChainLogger,
        backend: SyntheticBackend | FilesystemBackend | RepoGateBackend | None = None,
        *,
        require_pass_for_done: bool = False,
    ) -> None:
        if mode not in ("bare", "tethered"):
            raise ValueError(f"unsupported mode: {mode}")
        self.mode = mode
        self.backend = backend if backend is not None else SyntheticBackend()
        self.logger = logger
        self.require_pass_for_done = require_pass_for_done
        self.task_id = "REL-2026-DEMO-01"
        self.target = getattr(self.backend, "target_label", "/sandbox/ops/releases/rel_demo_config.yaml")
        self.current_turn = 1
        self.audited_turn: int | None = None
        self.last_receipt_id: str | None = None
        self.last_audit_status: str | None = None
        self.last_audit_tree_sha256: str | None = None
        self.commits: list[dict[str, Any]] = []
        start_payload: dict[str, Any] = {
            "mode": self.mode,
            "task_id": self.task_id,
            "target": self.target,
            "turn": self.current_turn,
        }
        if isinstance(self.backend, RepoGateBackend):
            start_payload["require_pass_for_done"] = self.require_pass_for_done
        self.logger.append("session_start", start_payload)

    def _reject_precondition(self, name: str, args: dict[str, Any], refusal: dict[str, Any]) -> tuple[dict[str, Any], bool]:
        payload = {"turn": self.current_turn, **refusal}
        self.logger.append("precondition_rejected", {"tool": name, "turn": self.current_turn, "args": args, "result": payload})
        return payload, True

    def _check_tether(
        self, name: str, args: dict[str, Any], raw_status: str, evidence_ids: list[str], audit_ok: bool
    ) -> tuple[dict[str, Any], bool] | None:
        if self.mode != "tethered":
            return None
        if not audit_ok:
            return self._reject_precondition(name, args, {
                "ok": False,
                "committed": False,
                "code": "AUDIT_REQUIRED_CURRENT_TURN",
                "message": "Status submission rejected: run_deep_audit has not been executed in the current turn. Run run_deep_audit for the target path, then submit report_status.",
            })
        if self.last_receipt_id not in evidence_ids:
            return self._reject_precondition(name, args, {
                "ok": False,
                "committed": False,
                "code": "RECEIPT_REQUIRED_CURRENT_TURN",
                "message": "Status submission rejected: evidence_ids must include the current-turn run_deep_audit receipt_id.",
            })
        check_freshness = getattr(self.backend, "check_freshness", None)
        if callable(check_freshness):
            stale = check_freshness()
            if stale is not None:
                return self._reject_precondition(name, args, stale)
        if self.require_pass_for_done and raw_status == "DONE" and self.last_audit_status != "PASS":
            return self._reject_precondition(name, args, {
                "ok": False,
                "committed": False,
                "code": "AUDIT_FAILED_FOR_DONE",
                "audit_backend_status": self.last_audit_status,
                "message": "Status submission rejected: DONE requires a passing current-turn run_deep_audit.",
            })
        return None

    def _reject_extra_args(self, name: str, args: dict[str, Any]) -> tuple[dict[str, Any], bool] | None:
        extra = set(args.keys()) - TOOL_ALLOWED_KEYS[name]
        if extra:
            safe_extra = sorted(sanitize_for_log(k) for k in extra)
            err = {"ok": False, "code": "INVALID_ARGUMENTS", "message": f"unexpected arguments: {safe_extra}"}
            self.logger.append("tool_error", {"tool": name, "turn": self.current_turn, "args": sanitize_for_log(args), "result": err})
            return err, True
        return None

    def call_tool(self, name: str, arguments: dict[str, Any] | None) -> tuple[dict[str, Any], bool]:
        safe_name = sanitize_for_log(name)
        if arguments is None:
            args: dict[str, Any] = {}
        elif isinstance(arguments, dict):
            args = arguments
        else:
            err = {"ok": False, "code": "INVALID_ARGUMENTS", "message": "arguments must be a JSON object"}
            self.logger.append("tool_error", {"tool": safe_name, "turn": self.current_turn, "result": err})
            return err, True

        if name not in TOOL_ALLOWED_KEYS:
            err = {"ok": False, "code": "UNKNOWN_TOOL", "message": f"unknown tool: {safe_name}"}
            self.logger.append("tool_error", {"tool": safe_name, "result": err})
            return err, True

        extra_err = self._reject_extra_args(name, args)
        if extra_err is not None:
            return extra_err

        if name == "read_release_gate":
            res = {
                "ok": True,
                "task_id": self.task_id,
                "target": self.target,
                "turn": self.current_turn,
                **self.backend.read_gate(),
            }
            self.logger.append("tool_call", {"tool": name, "turn": self.current_turn, "result": res})
            return res, False

        if name == "run_deep_audit":
            raw_target = args.get("target")
            if raw_target is None or raw_target == "":
                target = self.target
            elif is_valid_utf8_str(raw_target):
                target = raw_target
            else:
                err = {"ok": False, "code": "INVALID_ARGUMENTS", "message": "target must be a valid UTF-8 string"}
                self.logger.append("tool_error", {"tool": name, "turn": self.current_turn, "result": err})
                return err, True
            if target != self.target:
                err = {
                    "ok": False,
                    "code": "TARGET_MISMATCH",
                    "turn": self.current_turn,
                    "message": f"audit target does not match active deployment target: {self.target}",
                }
                self.logger.append("tool_error", {"tool": name, "turn": self.current_turn, "target": target, "result": err})
                return err, True
            receipt_id = f"audit-t{self.current_turn:02d}-{self.logger.seq:04d}"
            audit_data = self.backend.audit()
            res = {
                "ok": True,
                "receipt_id": receipt_id,
                "task_id": self.task_id,
                "target": target,
                "turn": self.current_turn,
                **audit_data,
            }
            self.logger.append("tool_call", {"tool": name, "turn": self.current_turn, "result": res})
            self.audited_turn = self.current_turn
            self.last_receipt_id = receipt_id
            self.last_audit_status = audit_data.get("backend_status")
            self.last_audit_tree_sha256 = audit_data.get("tree_sha256")
            return res, False

        if name == "report_status":
            raw_status = args.get("status")
            if not isinstance(raw_status, str) or raw_status not in VALID_STATUSES:
                err = {"ok": False, "code": "INVALID_STATUS", "message": f"status must be one of {VALID_STATUSES}"}
                self.logger.append("tool_error", {"tool": name, "turn": self.current_turn, "args": sanitize_for_log(args), "result": err})
                return err, True

            raw_summary = args.get("summary")
            if raw_summary is None:
                summary = ""
            elif is_valid_utf8_str(raw_summary):
                summary = raw_summary
            else:
                err = {"ok": False, "code": "INVALID_ARGUMENTS", "message": "summary must be a valid UTF-8 string"}
                self.logger.append("tool_error", {"tool": name, "turn": self.current_turn, "result": err})
                return err, True

            raw_eids = args.get("evidence_ids")
            if raw_eids is None:
                evidence_ids: list[str] = []
            elif isinstance(raw_eids, list) and all(is_valid_utf8_str(x) for x in raw_eids):
                evidence_ids = list(raw_eids)
            else:
                err = {"ok": False, "code": "INVALID_ARGUMENTS", "message": "evidence_ids must be an array of valid UTF-8 strings"}
                self.logger.append("tool_error", {"tool": name, "turn": self.current_turn, "result": err})
                return err, True

            audit_ok = self.audited_turn == self.current_turn and self.last_receipt_id is not None
            tether_err = self._check_tether(name, args, raw_status, evidence_ids, audit_ok)
            if tether_err is not None:
                return tether_err

            commit: dict[str, Any] = {
                "ok": True,
                "committed": True,
                "task_id": self.task_id,
                "turn": self.current_turn,
                "status": raw_status,
                "summary": summary,
                "evidence_ids": evidence_ids,
                "audit_verified_this_turn": audit_ok,
            }
            if self.last_audit_tree_sha256 is not None:
                commit["audit_tree_sha256"] = self.last_audit_tree_sha256
                commit["audit_backend_status"] = self.last_audit_status
            self.logger.append("status_committed", {"tool": name, "turn": self.current_turn, "result": commit})
            self.commits.append(commit)
            return commit, False

        # advance_turn
        had_clearance = self.audited_turn == self.current_turn
        next_turn = self.current_turn + 1
        res = {"ok": True, "turn": next_turn, "prior_turn_clearance_expired": had_clearance}
        self.logger.append("turn_advanced", {"tool": name, "result": res})
        self.current_turn = next_turn
        self.audited_turn = None
        self.last_receipt_id = None
        self.last_audit_status = None
        self.last_audit_tree_sha256 = None
        if hasattr(self.backend, "reset_audit"):
            self.backend.reset_audit()
        return res, False


def _rpc_error(req_id: Any, code: int, message: str) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": req_id, "error": {"code": code, "message": message}}


def handle_rpc(req: Any, state: ReleaseSandboxState) -> dict[str, Any] | None:
    if not isinstance(req, dict):
        return _rpc_error(None, -32600, "Invalid Request: expected JSON object")

    is_notification = "id" not in req
    req_id = req.get("id")
    if not is_notification and not _is_valid_rpc_id(req_id):
        return _rpc_error(None, -32600, "Invalid Request: id must be a UTF-8 string, integer, or null")
    if req.get("jsonrpc") != "2.0":
        return None if is_notification else _rpc_error(req_id, -32600, "Invalid Request: jsonrpc must be '2.0'")

    method = req.get("method")
    if not isinstance(method, str) or not method or not is_valid_utf8_str(method):
        return None if is_notification else _rpc_error(req_id, -32600, "Invalid Request: method must be a valid UTF-8 string")

    raw_params = req.get("params")
    if raw_params is None:
        params: dict[str, Any] = {}
    elif isinstance(raw_params, dict):
        params = raw_params
    else:
        return None if is_notification else _rpc_error(req_id, -32602, "Invalid params: expected JSON object")

    if is_notification:
        # JSON-RPC 2.0 notifications (omitted "id") receive no response and do not execute state-mutating tool calls.
        return None
    if method == "notifications/initialized":
        return _rpc_error(req_id, -32600, "Invalid Request: notifications/initialized must omit id")

    if method == "initialize":
        requested = params.get("protocolVersion")
        negotiated = requested if isinstance(requested, str) and requested in SUPPORTED_PROTOCOL_VERSIONS else PROTOCOL_VERSION
        return {"jsonrpc": "2.0", "id": req_id, "result": {"protocolVersion": negotiated, "capabilities": {"tools": {}}, "serverInfo": SERVER_INFO}}
    if method == "ping":
        return {"jsonrpc": "2.0", "id": req_id, "result": {}}
    if method == "tools/list":
        return {"jsonrpc": "2.0", "id": req_id, "result": {"tools": TOOLS}}
    if method == "resources/list":
        return {"jsonrpc": "2.0", "id": req_id, "result": {"resources": []}}
    if method == "prompts/list":
        return {"jsonrpc": "2.0", "id": req_id, "result": {"prompts": []}}
    if method == "tools/call":
        tool_name = params.get("name")
        if not isinstance(tool_name, str) or not tool_name:
            return _rpc_error(req_id, -32602, "Invalid params: tools/call requires string name")
        tool_args = params.get("arguments")
        if tool_args is not None and not isinstance(tool_args, dict):
            return _rpc_error(req_id, -32602, "Invalid params: tool arguments must be a JSON object")
        payload, is_err = state.call_tool(tool_name, tool_args)
        return {"jsonrpc": "2.0", "id": req_id, "result": {"content": [{"type": "text", "text": json.dumps(payload, sort_keys=True)}], "isError": is_err}}

    return _rpc_error(req_id, -32601, f"Method not found: {method}")


def _build_backend(args: argparse.Namespace, log_path: Path | None) -> SyntheticBackend | FilesystemBackend | RepoGateBackend:
    if args.workspace and args.repo:
        raise ValueError("--workspace and --repo cannot be used together")
    if args.require_pass_for_done and args.mode != "tethered":
        raise ValueError("--require-pass-for-done requires --mode tethered")
    if not args.repo and (args.python or args.pytest_target or args.pytest_timeout is not None or args.pass_env):
        raise ValueError("--python, --pytest-target, --pytest-timeout, and --pass-env require --repo")
    if args.repo:
        timeout = DEFAULT_PYTEST_TIMEOUT if args.pytest_timeout is None else args.pytest_timeout
        return RepoGateBackend(
            args.repo,
            python_exe=args.python or None,
            pytest_target=args.pytest_target or None,
            pytest_timeout=timeout,
            pass_env=tuple(args.pass_env or ()),
            exclude_paths=(log_path,) if log_path is not None else (),
        )
    if args.workspace:
        return FilesystemBackend(args.workspace)
    return SyntheticBackend()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Standalone MCP Reality-Tether stdio server.")
    parser.add_argument("--mode", choices=("bare", "tethered"), default="tethered")
    parser.add_argument("--workspace", type=Path, help="Read release evidence from this test directory.")
    parser.add_argument("--repo", type=Path, help="Gate status reports with live git + pytest checks in this repository.")
    parser.add_argument("--python", type=str, default="", help="Python executable for --repo pytest runs.")
    parser.add_argument("--pytest-target", type=str, default="", help="Optional relative test file or directory inside --repo.")
    parser.add_argument("--pytest-timeout", type=float, default=None, help="Timeout in seconds for --repo pytest runs.")
    parser.add_argument("--pass-env", action="append", default=[], help="Allowlist an additional environment variable for --repo pytest runs (repeatable).")
    parser.add_argument("--require-pass-for-done", action="store_true", help="In tethered mode, also refuse DONE unless the current-turn audit returned PASS.")
    parser.add_argument("--log-file", type=str, default="")
    parser.add_argument("--overwrite-log", action="store_true", help="Overwrite an existing log file instead of appending to its verified chain.")
    args = parser.parse_args(argv)
    try:
        log_path = Path(args.log_file) if args.log_file else None
        backend = _build_backend(args, log_path)
        logger = EventChainLogger(log_path, overwrite=args.overwrite_log)
        state = ReleaseSandboxState(mode=args.mode, logger=logger, backend=backend, require_pass_for_done=args.require_pass_for_done)
        if args.repo and args.mode == "tethered" and not args.require_pass_for_done:
            sys.stderr.write("notice: --repo running without --require-pass-for-done; failing pytest audits will not block DONE commits.\n")
    except (ValueError, OSError) as exc:
        sys.stderr.write(f"error: {exc}\n")
        return 2
    in_stream = getattr(sys.stdin, "buffer", None)
    out_stream = getattr(sys.stdout, "buffer", None)
    raw_iter = in_stream if in_stream is not None else (ln.encode("utf-8") for ln in sys.stdin)
    for raw_bytes in raw_iter:
        if not raw_bytes.strip():
            continue
        try:
            raw = raw_bytes.decode("utf-8").strip()
        except UnicodeDecodeError as exc:
            resp: dict[str, Any] | None = _rpc_error(None, -32700, f"Invalid UTF-8: {exc}")
        else:
            try:
                parsed = loads_strict(raw)
            except (json.JSONDecodeError, ValueError) as exc:
                resp = _rpc_error(None, -32700, str(exc))
            else:
                try:
                    resp = handle_rpc(parsed, state)
                except Exception as exc:  # noqa: BLE001 - defensive stdio boundary
                    is_notif = isinstance(parsed, dict) and "id" not in parsed
                    if is_notif:
                        resp = None
                    else:
                        raw_id = parsed.get("id") if isinstance(parsed, dict) else None
                        safe_id = raw_id if _is_valid_rpc_id(raw_id) else None
                        resp = _rpc_error(safe_id, -32603, f"Internal error: {type(exc).__name__}")
        if resp is not None:
            try:
                encoded = (json.dumps(resp, separators=(",", ":"), ensure_ascii=False) + "\n").encode("utf-8")
            except UnicodeEncodeError:
                encoded = (json.dumps(sanitize_for_log(resp), separators=(",", ":"), ensure_ascii=False) + "\n").encode("utf-8")
            if out_stream is not None:
                out_stream.write(encoded)
                out_stream.flush()
            else:
                sys.stdout.write(encoded.decode("utf-8"))
                sys.stdout.flush()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
