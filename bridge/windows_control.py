"""Windows diagnostics and locally opt-in remote PowerShell execution.

Remote scripts are accepted only when the agent configuration explicitly enables
this capability. Execution is non-elevated, time/output bounded and audited.
"""
from __future__ import annotations

import os
import json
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
    if action == "open_audio_exports":
        try:
            export_dir = APP_DIR / "audio_exports"
            export_dir.mkdir(parents=True, exist_ok=True)
            subprocess.Popen(["explorer.exe", str(export_dir)], shell=False)
            return {"exit_code": 0, "output": f"Открыта папка экспортированных дорожек: {export_dir}"}
        except OSError as exc:
            return {"exit_code": 1, "output": f"{type(exc).__name__}: {exc}"}
    if action == "open_app_folder":
        try:
            APP_DIR.mkdir(parents=True, exist_ok=True)
            subprocess.Popen(["explorer.exe", str(APP_DIR)], shell=False)
            return {"exit_code": 0, "output": "Открыта папка Kitan AI Studio."}
        except OSError as exc:
            return {"exit_code": 1, "output": f"{type(exc).__name__}: {exc}"}
    if action == "open_flmcp_studio":
        try:
            runtime = json.loads((APP_DIR / "runtime.json").read_text(encoding="utf-8"))
            executable = runtime.get("flmcp")
            if not executable or not Path(executable).is_file():
                raise FileNotFoundError("FL-MCP CLI не найден в runtime.json.")
            subprocess.Popen([executable, "app", "--native"], cwd=str(APP_DIR), shell=False)
            return {"exit_code": 0, "output": "Команда открытия FL-MCP Studio отправлена."}
        except (OSError, ValueError, KeyError) as exc:
            return {"exit_code": 1, "output": f"{type(exc).__name__}: {exc}"}
    raise ValueError(
        "Unsupported Windows action. Allowed: system_status, flstudio_process, "
        "agent_logs, python_version, agent_directory, open_app_folder, open_audio_exports, open_flmcp_studio."
    )


MAX_SCRIPT_BYTES = 16_000
MAX_SCRIPT_TIMEOUT = 120
REMOTE_AUDIT_LOG = APP_DIR / "remote-powershell.log"


def _redact_output(value: str, token: str = "") -> str:
    import re

    if token:
        value = value.replace(token, "[REDACTED_GITHUB_TOKEN]")
    value = re.sub(
        r"(?i)\b(?:gh[pousr]_[A-Za-z0-9_]{20,}|github_pat_[A-Za-z0-9_]{20,})\b",
        "[REDACTED_GITHUB_TOKEN]",
        value,
    )
    return value


def run_powershell_script(script: Any, timeout_seconds: Any = 45, github_token: str = "") -> dict[str, Any]:
    """Execute a ChatGPT-authored PowerShell script as the logged-in user.

    This is intentionally gated by a separate local config flag in agent.py.
    It never elevates, never uses shell=True, bounds execution time and output,
    and records an audit line without storing the script body.
    """
    import base64
    import datetime

    if not isinstance(script, str) or not script.strip():
        raise ValueError("script must be a non-empty PowerShell string.")
    encoded_script = script.encode("utf-8")
    if len(encoded_script) > MAX_SCRIPT_BYTES:
        raise ValueError(f"PowerShell script exceeds {MAX_SCRIPT_BYTES} bytes.")
    if isinstance(timeout_seconds, bool) or not isinstance(timeout_seconds, int):
        raise ValueError("timeout_seconds must be an integer.")
    if not 1 <= timeout_seconds <= MAX_SCRIPT_TIMEOUT:
        raise ValueError(f"timeout_seconds must be between 1 and {MAX_SCRIPT_TIMEOUT}.")

    wrapped_script = (
        "$ErrorActionPreference = 'Stop'\n"
        "$ProgressPreference = 'SilentlyContinue'\n"
        "try { & {\n" + script + "\n} } catch { $_ | Out-String | Write-Output; exit 1 }\n"
    )
    encoded_command = base64.b64encode(wrapped_script.encode("utf-16le")).decode("ascii")
    executable = os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "System32",
                              "WindowsPowerShell", "v1.0", "powershell.exe")
    if not os.path.isfile(executable):
        executable = "powershell.exe"

    started = datetime.datetime.now(datetime.timezone.utc).isoformat()
    try:
        process = subprocess.run(
            [executable, "-NoLogo", "-NoProfile", "-NonInteractive",
             "-ExecutionPolicy", "Bypass", "-EncodedCommand", encoded_command],
            capture_output=True,
            text=True,
            errors="replace",
            timeout=timeout_seconds,
            shell=False,
            cwd=str(APP_DIR),
        )
        output = process.stdout or ""
        if process.stderr:
            output += ("\n" if output else "") + process.stderr
        output = _redact_output(output, github_token)[-MAX_OUTPUT:]
        exit_code = process.returncode
        timed_out = False
    except subprocess.TimeoutExpired as exc:
        stdout = exc.stdout or ""
        stderr = exc.stderr or ""
        if isinstance(stdout, bytes):
            stdout = stdout.decode("utf-8", "replace")
        if isinstance(stderr, bytes):
            stderr = stderr.decode("utf-8", "replace")
        output = _redact_output(
            (stdout + ("\n" if stdout and stderr else "") + stderr
             + f"\nTimed out after {timeout_seconds} seconds."),
            github_token,
        )[-MAX_OUTPUT:]
        exit_code = None
        timed_out = True
    except OSError as exc:
        output = f"{type(exc).__name__}: {exc}"
        exit_code = None
        timed_out = False

    finished = datetime.datetime.now(datetime.timezone.utc).isoformat()
    try:
        APP_DIR.mkdir(parents=True, exist_ok=True)
        with REMOTE_AUDIT_LOG.open("a", encoding="utf-8") as log:
            log.write(
                f"{started} task completed_at={finished} exit_code={exit_code} "
                f"timed_out={timed_out} script_bytes={len(encoded_script)}\n"
            )
    except OSError:
        pass

    return {
        "exit_code": exit_code,
        "timed_out": timed_out,
        "output": output,
        "duration_note": f"Started {started}; finished {finished}.",
    }
