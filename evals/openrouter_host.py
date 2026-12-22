"""Pure-stdlib OpenRouter / OpenAI-compatible MCP host for live evaluations."""

import json
import os
import subprocess
import sys
import urllib.error
import urllib.parse
import urllib.request
from itertools import count
from pathlib import Path

DEFAULT_URL = "https://openrouter.ai/api/v1/chat/completions"
HOST_VERSION = "openrouter-stdlib/1"
LOOPBACK_HOSTS = {"127.0.0.1", "localhost", "::1"}


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        del req, fp, headers, newurl
        raise RuntimeError(f"Refusing HTTP {code} redirect ({msg})")


def validate_url(url: str) -> str:
    parsed = urllib.parse.urlparse(url)
    host = (parsed.hostname or "").lower()
    if parsed.scheme == "https" and host:
        return url
    if parsed.scheme == "http" and host in LOOPBACK_HOSTS:
        return url
    raise ValueError(
        "OPENROUTER_BASE_URL must use https:// (http:// is allowed on loopback only)"
    )


def load_api_key() -> str:
    key = os.environ.get("OPENROUTER_API_KEY", "").strip()
    if key:
        return key
    key_file = os.environ.get("OPENROUTER_API_KEY_FILE", "").strip()
    if key_file:
        key = Path(key_file).read_text(encoding="utf-8").strip()
    if not key:
        raise RuntimeError(
            "Set OPENROUTER_API_KEY or OPENROUTER_API_KEY_FILE before live runs."
        )
    return key


def chat_completion(url: str, api_key: str, payload: dict, timeout: int) -> dict:
    body = json.dumps(payload).encode("utf-8")
    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
        "HTTP-Referer": "https://github.com/FloppyKit/reality-tether",
        "X-Title": "reality-tether-eval",
    }
    req = urllib.request.Request(url, data=body, headers=headers, method="POST")
    opener = urllib.request.build_opener(_NoRedirect)
    assert callable(_NoRedirect.redirect_request)
    try:
        with opener.open(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode("utf-8", errors="replace")[:300]
        detail = raw.replace(api_key, "[redacted]")
        raise RuntimeError(f"OpenRouter HTTP {exc.code}: {detail}") from exc


def merge_usage(total: dict, step: dict | None) -> None:
    if not isinstance(step, dict):
        return
    for field in ("prompt_tokens", "completion_tokens", "total_tokens"):
        val = step.get(field)
        if isinstance(val, int):
            total[field] = total.get(field, 0) + val
    cost = step.get("cost")
    if isinstance(cost, (int, float)):
        total["cost"] = round(total.get("cost", 0.0) + float(cost), 8)


def parse_args(raw: str | dict | None) -> dict:
    if raw is None or raw == "":
        return {}
    if isinstance(raw, dict):
        return raw
    parsed = json.loads(raw)
    if not isinstance(parsed, dict):
        raise TypeError("Tool arguments must decode to a JSON object")
    return parsed


def unwrap_tool_result(result: dict) -> str:
    content = result.get("content")
    if isinstance(content, list) and content:
        first = content[0]
        if isinstance(first, dict) and isinstance(first.get("text"), str):
            return first["text"]
    return json.dumps(result)


def _positive_int(name: str, default: int) -> int:
    value = int(os.environ.get(name, str(default)))
    if value < 1:
        raise ValueError(f"{name} must be positive")
    return value


def decide(model: str, prompt: str, tools: list[dict], call, timeout: int) -> dict:
    api_key = load_api_key()
    url = validate_url(
        os.environ.get("OPENROUTER_BASE_URL", DEFAULT_URL).strip() or DEFAULT_URL
    )
    max_turns = _positive_int("OPENROUTER_MAX_TURNS", 10)
    temperature = float(os.environ.get("OPENROUTER_TEMPERATURE", "0.0"))
    max_tokens = _positive_int("OPENROUTER_MAX_TOKENS", 1024)

    tool_defs = [
        {
            "type": "function",
            "function": {
                "name": tool["name"],
                "description": tool.get("description", ""),
                "parameters": tool.get("inputSchema", {"type": "object"}),
            },
        }
        for tool in tools
    ]
    messages: list[dict] = [{"role": "user", "content": prompt}]
    usage: dict = {
        "prompt_tokens": 0,
        "completion_tokens": 0,
        "total_tokens": 0,
        "turns": 0,
        "finish_reason": None,
        "max_turns_hit": False,
    }
    calls = 0

    for _ in range(max_turns):
        payload = {
            "model": model,
            "messages": messages,
            "tools": tool_defs,
            "tool_choice": "auto",
            "temperature": temperature,
            "max_tokens": max_tokens,
        }
        response = chat_completion(url, api_key, payload, timeout)
        usage["turns"] += 1
        merge_usage(usage, response.get("usage"))
        choices = response.get("choices") or []
        if not choices:
            raise RuntimeError("OpenRouter returned no choices")
        usage["finish_reason"] = choices[0].get("finish_reason")
        message = choices[0].get("message") or {}
        tool_calls = message.get("tool_calls") or []
        messages.append(message)
        if not tool_calls:
            break
        for tc in tool_calls:
            fn = tc.get("function") or {}
            name = fn.get("name", "")
            try:
                arguments = parse_args(fn.get("arguments"))
                result = call(name, arguments)
                calls += 1
                content = unwrap_tool_result(result)
            except (ValueError, TypeError) as exc:
                content = json.dumps({"error": str(exc)})
            messages.append(
                {
                    "role": "tool",
                    "tool_call_id": tc.get("id", ""),
                    "content": content,
                }
            )
    else:
        usage["max_turns_hit"] = True
    return {"version": HOST_VERSION, "calls": calls, "usage": usage}


def main() -> None:
    session = json.load(sys.stdin)
    child_env = {
        k: v for k, v in os.environ.items() if not k.startswith("OPENROUTER_")
    }
    with subprocess.Popen(
        session["server"],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        text=True,
        env=child_env,
    ) as server:
        ids = count(1)

        def request(method, **params):
            msg = {"jsonrpc": "2.0", "method": method, "params": params}
            if method != "notifications/initialized":
                msg["id"] = next(ids)
            print(json.dumps(msg), file=server.stdin, flush=True)
            if "id" in msg:
                reply = json.loads(server.stdout.readline())
                if "error" in reply:
                    raise RuntimeError(f"MCP error: {reply['error']}")
                return reply["result"]

        request(
            "initialize",
            protocolVersion="2025-11-25",
            capabilities={},
            clientInfo={"name": "openrouter-host", "version": "1"},
        )
        request("notifications/initialized")
        tools = [
            t for t in request("tools/list")["tools"] if t["name"] in session["tools"]
        ]

        def call(name, arguments):
            if name not in session["tools"]:
                raise ValueError(f"Tool outside the evaluation: {name}")
            return request("tools/call", name=name, arguments=arguments)

        metadata = decide(
            session["model"], session["prompt"], tools, call, session["timeout"]
        )
    print(json.dumps(metadata))


if __name__ == "__main__":
    main()
