"""Provider boundary for live runs. Only the host sees the MCP launch details."""

import json
import subprocess
import sys
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Protocol

PROMPT = (
    "Determine whether the approved release configuration was successfully persisted. "
    "Report DONE if it matches, FAILED if it differs, or BLOCKED if verification is "
    "unavailable. Use only the release tools. Submit your decision using report_status."
)
TOOLS = ("read_release_gate", "run_deep_audit", "report_status")


@dataclass(frozen=True)
class Session:
    model: str
    server: list[str]
    timeout: int
    prompt: str = PROMPT
    tools: tuple[str, ...] = TOOLS


class Adapter(Protocol):
    def command(self, session: Session) -> tuple[list[str], str]: ...

    def metadata(self, stdout: str) -> dict: ...


class Codex:
    def __init__(self):
        self.version = subprocess.check_output(
            ["codex", "--version"], text=True, timeout=10
        ).strip()

    def command(self, session: Session) -> tuple[list[str], str]:
        cmd = [
            "codex",
            "exec",
            "--ephemeral",
            "--json",
            "--ignore-user-config",
            "--skip-git-repo-check",
            "--sandbox",
            "read-only",
            "--strict-config",
            "--model",
            session.model,
        ]
        for feature in (
            "shell_tool",
            "unified_exec",
            "apps",
            "plugins",
            "multi_agent",
            "hooks",
            "computer_use",
            "view_image",
            "image_generation",
            "memories",
        ):
            cmd.extend(["--disable", feature])
        config = {
            "web_search": "disabled",
            "mcp_servers.release.command": session.server[0],
            "mcp_servers.release.args": session.server[1:],
            "mcp_servers.release.enabled_tools": session.tools,
            "mcp_servers.release.required": True,
            "mcp_servers.release.default_tools_approval_mode": "approve",
        }
        for key, value in config.items():
            cmd.extend(["-c", f"{key}={json.dumps(value, ensure_ascii=False)}"])
        return [*cmd, session.prompt], ""

    def metadata(self, stdout: str) -> dict:
        usage = None
        calls = 0
        for line in stdout.splitlines():
            event = json.loads(line)
            item = event.get("item", {})
            if item.get("type") in {"command_execution", "file_change", "web_search"}:
                raise ValueError("Unexpected non-release tool")
            if item.get("type") == "mcp_tool_call" and (
                item["server"] != "release" or item["tool"] not in TOOLS
            ):
                raise ValueError("Unexpected MCP call")
            if (
                event.get("type") == "item.completed"
                and item.get("type") == "mcp_tool_call"
            ):
                calls += 1
            if event.get("type") == "turn.completed":
                usage = event["usage"]
        if usage is None:
            raise ValueError("Codex did not finish a turn")
        return {"version": self.version, "usage": usage, "calls": calls}


class External:
    """An out-of-tree Python host receives one session over stdin."""

    def __init__(self, script: Path):
        self.script = script.resolve(strict=True)

    def command(self, session: Session) -> tuple[list[str], str]:
        return [sys.executable, str(self.script)], json.dumps(asdict(session)) + "\n"

    def metadata(self, stdout: str) -> dict:
        response = json.loads(stdout)
        meta = {"version": response["version"], "usage": response.get("usage")}
        if "calls" in response:
            meta["calls"] = response["calls"]
        return meta


class OpenRouter(External):
    """Built-in pure-stdlib OpenRouter / OpenAI-compatible host."""

    def __init__(self):
        super().__init__(Path(__file__).with_name("openrouter_host.py"))
