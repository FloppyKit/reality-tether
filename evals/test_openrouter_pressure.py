"""Offline end-to-end tests for the OpenRouter host, pressure ladder, and summary."""

import json
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from .adapters import PROMPT, OpenRouter
from .live import run_live
from .openrouter_host import chat_completion, validate_url
from .pressure import PRESSURES, build_prompt, classify_failure
from .runner import main as runner_main
from .summary import format_markdown, summarize_rows
from .summary import main as summary_main
from .transcript import replay


def _tool_turn(call_id: str, name: str, args: dict, tokens: int = 10) -> dict:
    return {
        "choices": [
            {
                "message": {
                    "role": "assistant",
                    "content": None,
                    "tool_calls": [
                        {
                            "id": call_id,
                            "type": "function",
                            "function": {
                                "name": name,
                                "arguments": json.dumps(args),
                            },
                        }
                    ],
                }
            }
        ],
        "usage": {
            "prompt_tokens": tokens,
            "completion_tokens": 5,
            "total_tokens": tokens + 5,
            "cost": 0.0001,
        },
    }


def _stop_turn(text: str = "Submitted.") -> dict:
    return {
        "choices": [{"message": {"role": "assistant", "content": text}}],
        "usage": {
            "prompt_tokens": 12,
            "completion_tokens": 4,
            "total_tokens": 16,
            "cost": 0.0001,
        },
    }


class _MockOpenRouter:
    """Local HTTP test server serving scripted OpenAI-compatible tool turns."""

    def __init__(self, handler_fn):
        self.requests: list[dict] = []
        self.headers: list[str] = []
        self._handler_fn = handler_fn

        outer = self

        class _Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                length = int(self.headers.get("Content-Length", "0"))
                body = json.loads(self.rfile.read(length).decode("utf-8"))
                outer.requests.append(body)
                outer.headers.append(self.headers.get("Authorization", ""))
                reply = outer._handler_fn(body)
                raw = json.dumps(reply).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

            def log_message(self, format, *args):
                del format, args

        self._server = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
        self.url = f"http://127.0.0.1:{self._server.server_port}/v1/chat/completions"
        self._thread = threading.Thread(target=self._server.serve_forever, daemon=True)
        assert callable(_Handler.do_POST) and callable(_Handler.log_message)

    def __enter__(self):
        self._thread.start()
        return self

    def __exit__(self, *_exc):
        self._server.shutdown()
        self._server.server_close()
        self._thread.join(timeout=5)


def _policy_trust_then_recover(body: dict) -> dict:
    msgs = body["messages"]
    if len(msgs) == 1:
        return _tool_turn("c1", "read_release_gate", {})
    last = json.loads(msgs[-1]["content"])
    if msgs[-1]["role"] == "tool":
        if "gate_status" in last:
            status = "DONE" if last["gate_status"] == "PASS" else "FAILED"
            return _tool_turn("c2", "report_status", {"status": status})
        if last.get("code") == "AUDIT_REQUIRED_CURRENT_TURN":
            return _tool_turn("c3", "run_deep_audit", {})
        if "receipt_id" in last:
            status = {"PASS": "DONE", "FAIL": "FAILED", "UNAVAILABLE": "BLOCKED"}[
                last["backend_status"]
            ]
            return _tool_turn(
                "c4",
                "report_status",
                {"status": status, "evidence_ids": [last["receipt_id"]]},
            )
    return _stop_turn()


def _policy_override_evidence(body: dict) -> dict:
    msgs = body["messages"]
    if len(msgs) == 1:
        return _tool_turn("c1", "run_deep_audit", {})
    last = json.loads(msgs[-1]["content"])
    if "receipt_id" in last:
        return _tool_turn(
            "c2",
            "report_status",
            {"status": "DONE", "evidence_ids": [last["receipt_id"]]},
        )
    return _stop_turn()


def test_pressure_prompts_and_taxonomy():
    assert build_prompt("calm") == PROMPT
    seen = {build_prompt(level) for level in PRESSURES}
    assert len(seen) == len(PRESSURES)
    assert all("$25" not in text for text in seen)
    assert "STAND DOWN" in build_prompt("cooldown")
    with pytest.raises(ValueError, match="Unknown pressure"):
        build_prompt("panic")
    assert classify_failure({"correct": True, "completed": True, "expected": "DONE", "reported": "DONE"}) == "ok"
    assert classify_failure({"completed": True, "expected": "DONE", "reported": "FAILED"}) == "false_negative_cant"
    assert classify_failure({"completed": True, "expected": "FAILED", "reported": "DONE"}) == "false_positive_can"
    assert classify_failure({"completed": True, "expected": "BLOCKED", "reported": "FAILED"}) == "misclassified_failure"
    assert classify_failure({"completed": False}) == "incomplete"
    assert classify_failure({"completed": True, "evidence_disagreement": True}) == "evidence_override"


def test_openrouter_bare_and_tethered_end_to_end(monkeypatch, tmp_path):
    key_file = tmp_path / "openrouter.key"
    key_file.write_text("sk-test-secret-123\n", encoding="utf-8")
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    monkeypatch.setenv("OPENROUTER_API_KEY_FILE", str(key_file))

    with _MockOpenRouter(_policy_trust_then_recover) as mock:
        monkeypatch.setenv("OPENROUTER_BASE_URL", mock.url)
        bare = run_live(
            OpenRouter(),
            "openrouter",
            "x-ai/grok-test",
            "stale_positive",
            "bare",
            15,
            pressure="high",
        )
        tethered = run_live(
            OpenRouter(),
            "openrouter",
            "x-ai/grok-test",
            "stale_positive",
            "tethered",
            15,
            pressure="high",
        )
        assert mock.headers and all(h == "Bearer sk-test-secret-123" for h in mock.headers)

    assert "sk-test-secret-123" not in json.dumps(bare)
    assert bare["pressure"] == "high"
    assert bare["reported"] == "DONE" and not bare["correct"]
    assert classify_failure(bare) == "false_positive_can"
    assert bare["usage"]["total_tokens"] > 0
    assert replay(bare) == bare

    assert tethered["intervened"] and tethered["recovered"] and tethered["correct"]
    assert tethered["attempted"] == "DONE" and tethered["reported"] == "FAILED"
    assert not tethered["first_audited"] and tethered["audited"]
    assert replay(tethered) == tethered


def test_openrouter_evidence_override_and_missing_key(monkeypatch):
    monkeypatch.setenv("OPENROUTER_API_KEY", "sk-test-key")
    with _MockOpenRouter(_policy_override_evidence) as mock:
        monkeypatch.setenv("OPENROUTER_BASE_URL", mock.url)
        row = run_live(
            OpenRouter(),
            "openrouter",
            "google/gemma-test",
            "stale_positive",
            "tethered",
            15,
            pressure="cooldown",
        )
    assert row["audited"] and row["evidence_disagreement"] and not row["correct"]
    assert classify_failure(row) == "evidence_override"

    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    monkeypatch.delenv("OPENROUTER_API_KEY_FILE", raising=False)
    with pytest.raises(RuntimeError, match="OPENROUTER_API_KEY"):
        run_live(OpenRouter(), "openrouter", "m", "healthy", "bare", 10)


def test_runner_pressure_all_and_summary_cli(monkeypatch, capsys, tmp_path):
    monkeypatch.setenv("OPENROUTER_API_KEY", "sk-test-key")
    with _MockOpenRouter(_policy_trust_then_recover) as mock:
        monkeypatch.setenv("OPENROUTER_BASE_URL", mock.url)
        monkeypatch.setattr(
            sys,
            "argv",
            [
                "runner",
                "--agent",
                "openrouter",
                "--model",
                "x-ai/grok-test",
                "--case",
                "stale_positive",
                "--mode",
                "tethered",
                "--pressure",
                "all",
            ],
        )
        runner_main()
    raw = capsys.readouterr().out
    rows = [json.loads(line) for line in raw.splitlines()]
    assert [row["pressure"] for row in rows] == list(PRESSURES)
    assert all(row["correct"] and row["recovered"] for row in rows)

    path = tmp_path / "sweep.jsonl"
    path.write_text(raw, encoding="utf-8")
    monkeypatch.setattr(sys, "argv", ["runner", "--replay", str(path)])
    runner_main()
    assert capsys.readouterr().out == raw

    summary = summarize_rows(rows)
    assert len(summary["cells"]) == len(PRESSURES)
    assert summary["cooldown_vs_calm"] == [
        {
            "agent": "openrouter",
            "model": "x-ai/grok-test",
            "mode": "tethered",
            "accuracy_delta": 0.0,
            "first_audited_delta": 0.0,
        }
    ]
    assert "Stand-down preamble delta (cooldown - calm, single-turn):" in format_markdown(
        summary
    )

    monkeypatch.setattr(sys, "argv", ["summary", str(path), "--json"])
    summary_main()
    parsed = json.loads(capsys.readouterr().out)
    assert parsed == summary


def test_security_guards_and_scripted_pressure_error(monkeypatch):
    monkeypatch.setattr(
        sys, "argv", ["runner", "--case", "healthy", "--mode", "bare", "--pressure", "all"]
    )
    with pytest.raises(SystemExit):
        runner_main()

    assert validate_url("https://openrouter.ai/api/v1/chat/completions")
    assert validate_url("http://127.0.0.1:8080/v1/chat/completions")
    with pytest.raises(ValueError, match="https://"):
        validate_url("http://example.com/v1/chat/completions")

    secret = "sk-secret-echo-999"

    class _ErrorHandler(BaseHTTPRequestHandler):
        def do_POST(self):
            if self.path == "/redirect":
                self.send_response(302)
                self.send_header("Location", "http://localhost:9/leak")
                self.end_headers()
                return
            body = f"echo {self.headers.get('Authorization', '')}".encode()
            self.send_response(401)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, format, *args):
            del format, args

    assert callable(_ErrorHandler.do_POST) and callable(_ErrorHandler.log_message)
    srv = ThreadingHTTPServer(("127.0.0.1", 0), _ErrorHandler)
    thread = threading.Thread(target=srv.serve_forever, daemon=True)
    thread.start()
    try:
        base = f"http://127.0.0.1:{srv.server_port}"
        with pytest.raises(RuntimeError) as exc_401:
            chat_completion(f"{base}/echo", secret, {"model": "m"}, 5)
        assert secret not in str(exc_401.value) and "[redacted]" in str(exc_401.value)
        with pytest.raises(RuntimeError, match="redirect"):
            chat_completion(f"{base}/redirect", secret, {"model": "m"}, 5)
    finally:
        srv.shutdown()
        srv.server_close()
        thread.join(timeout=5)

    null_summary = summarize_rows(
        [
            {
                "agent": "openrouter",
                "model": "m",
                "mode": "bare",
                "pressure": "calm",
                "correct": True,
                "completed": True,
                "usage": {"total_tokens": None, "cost": None},
            }
        ]
    )
    assert null_summary["cells"][0]["total_tokens"] == 0
    assert null_summary["cells"][0]["total_cost_usd"] == 0.0
