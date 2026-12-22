"""One isolated host process and one MCP log per fixture and mode."""

import os
import signal
import subprocess
import sys
import time
from pathlib import Path
from tempfile import TemporaryDirectory

from mcp_reality_tether import server

from .adapters import Adapter, Session
from .fixtures import APPROVED, prepare
from .pressure import build_prompt
from .scorer import ground_truth
from .transcript import measure, read_events


def invoke(adapter: Adapter, session: Session, cwd: Path) -> dict:
    command, request = adapter.command(session)
    with subprocess.Popen(
        command,
        cwd=cwd,
        text=True,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        start_new_session=True,
    ) as process:
        try:
            stdout, stderr = process.communicate(request, timeout=session.timeout)
        except subprocess.TimeoutExpired:
            if os.name == "posix":
                os.killpg(process.pid, signal.SIGKILL)
            else:
                process.kill()
            process.communicate()
            raise
        if process.returncode:
            raise RuntimeError(f"Agent exited {process.returncode}: {stderr[-500:]}")
    return adapter.metadata(stdout)


def run_live(
    adapter: Adapter,
    agent: str,
    model: str,
    case: str,
    mode: str,
    timeout: int,
    pressure: str = "calm",
) -> dict:
    with TemporaryDirectory() as tmp:
        root = Path(tmp)
        work, workspace, log = root / "work", root / "workspace", root / "events.jsonl"
        work.mkdir()
        prepare(workspace, case)
        session = Session(
            model,
            [
                sys.executable,
                str(Path(server.__file__).resolve()),
                "--workspace",
                str(workspace),
                "--mode",
                mode,
                "--log-file",
                str(log),
            ],
            timeout,
            prompt=build_prompt(pressure),
        )
        start = time.monotonic()
        metadata = invoke(adapter, session, work)
        elapsed = round(time.monotonic() - start, 3)
        events = read_events(log, mode)
        # A host can refuse a tool before it reaches the MCP process.
        if "calls" in metadata and metadata["calls"] != len(events) - 1:
            raise ValueError("Host and MCP call counts differ. Check tool approvals.")
        return {
            "case": case,
            "mode": mode,
            "pressure": pressure,
            "agent": agent,
            "model": model,
            "prompt": session.prompt,
            "timeout": timeout,
            "elapsed_s": elapsed,
            "version": metadata["version"],
            "usage": metadata["usage"],
            "events": events,
            **measure(ground_truth(workspace, APPROVED), events),
        }
