"""Allow-listed Windows actions for the local bridge.

No command strings or scripts are accepted from GitHub. Each action maps to a
fixed implementation and returns bounded, redacted diagnostic output.
"""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path
from typing import Any

APP_DIR = Path(os.environ.get("APPDATA", str(Path.home()))) / "FLStudioAIProducer"
MAX_OUTPUT = 16_000


def _run(args: list[str], timeout: int = 20) -> dict[str, Any]:
    try:
        p = subprocess.run(
            args, capture_output=True, text=True, errors="replace",
            timeout=timeout, shell=False, cwd=str(APP_DIR),
        )
        output = (p.stdout + ("\n" + p.stderr if p.stderr else "")).strip()
        return {"exit_code": p.returncode, "output": output[-MAX_OUTPUT:]}
    except subprocess.TimeoutExpired:
        return {"exit_code": None, "output": f"Timed out after {timeout} seconds."}
    except OSError as exc:
        return {"exit_code": None, "output": f"{type(exc).__name__}: {exc}"}


def run_windows_action(action: Any) -> dict[str, Any]:
    """Run one fixed, read-only diagnostic action; reject all extra arguments."""
    if not isinstance(action, str):
        raise ValueError("action must be a string.")
    if action == "system_status":
        return _run([
            "powershell.exe", "-NoProfile", "-NonInteractive", "-Command",
            "$os=Get-CimInstance Win32_OperatingSystem; "
            "$cpu=Get-CimInstance Win32_Processor | Select-Object -First 1; "
            "$ram=[math]::Round($os.FreePhysicalMemory/1MB,1); "
            "[pscustomobject]@{Windows=$os.Caption;Version=$os.Version; "
            "FreeRAM_GB=$ram;CPU=$cpu.Name} | ConvertTo-Json -Compress",
        ], 15)
    if action == "flstudio_process":
        return _run([
            "powershell.exe", "-NoProfile", "-NonInteractive", "-Command",
            "Get-Process FL64,FL,FLStudio64 -ErrorAction SilentlyContinue | "
            "Select-Object ProcessName,Id,CPU,StartTime | ConvertTo-Json -Compress",
        ], 15)
    if action == "agent_logs":
        paths = (APP_DIR / "agent-ui.log", APP_DIR / "agent-ui-error.log")
        chunks = []
        for path in paths:
            if path.is_file():
                try:
                    chunks.append(f"--- {path.name} ---\n" + path.read_text(
                        encoding="utf-8", errors="replace"
                    )[-7000:])
                except OSError as exc:
                    chunks.append(f"{path.name}: {exc}")
        return {"exit_code": 0, "output": "\n".join(chunks)[-MAX_OUTPUT:]}
    if action == "python_version":
        return _run([sys.executable, "--version"], 10)
    if action == "agent_directory":
        try:
            entries = sorted(p.name for p in APP_DIR.iterdir())
            return {"exit_code": 0, "output": "\n".join(entries)[:MAX_OUTPUT]}
        except OSError as exc:
            return {"exit_code": None, "output": f"{type(exc).__name__}: {exc}"}
    raise ValueError(
        "Unsupported Windows action. Allowed: system_status, flstudio_process, "
        "agent_logs, python_version, agent_directory."
    )
