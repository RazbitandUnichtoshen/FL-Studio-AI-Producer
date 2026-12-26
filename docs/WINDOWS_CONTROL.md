# Kitan AI Studio — Windows control

## Current remote actions

The local bridge accepts fixed `windows_action` diagnostics and, when explicitly enabled in Kitan AI Studio, `powershell` tasks. PowerShell scripts are authored by ChatGPT and transported through the existing private GitHub queue; the local agent executes them as the logged-in user.

Example task document:

```json
{
  "schema_version": 1,
  "task_id": "pc-status-001",
  "operation": "windows_action",
  "action": "system_status"
}
```

Allowed actions:

- `system_status` — Windows version, free RAM and CPU model.
- `flstudio_process` — whether FL Studio processes are running.
- `agent_logs` — bounded tail of the local agent UI logs.
- `python_version` — local Python version.
- `agent_directory` — names of files in the agent application directory.

Results use the existing private GitHub task queue and result publication
mechanism. The agent acknowledges a task only after publishing its result.

## Assistant-operated desktop buttons

ChatGPT can request a small set of named desktop actions through the same private
queue using an `ui_action` task. This is the programmatic equivalent of pressing
the corresponding safe button; it does not use coordinate-based mouse automation.

Example:

```json
{
  "schema_version": 1,
  "task_id": "ui-open-studio-001",
  "operation": "ui_action",
  "button": "open_flmcp_studio"
}
```

Allow-listed button IDs:

- `check_windows` — same fixed Windows diagnostic as **Проверить Windows**.
- `check_flstudio` — same FL Studio process check as **Проверить FL Studio**.
- `get_agent_logs` — same bounded log retrieval as **Получить логи агента**.
- `python_version` — same Python version check as **Версия Python**.
- `open_app_folder` — opens the app's own folder in Explorer.
- `open_flmcp_studio` — launches FL-MCP Studio using the installed runtime path.

The agent rejects unknown button IDs and extra task fields. These actions do not
enable arbitrary shell/PowerShell execution and cannot approve MIDI drafts,
delete files, overwrite projects, or stop the agent itself. Project-changing
operations continue to require their separate local confirmation.

## Security boundaries

- Remote PowerShell is disabled by default; the user must explicitly enable it in the desktop app.
- Scripts run as the current Windows user, never elevated, with `shell=False`.
- Script size is capped at 16 KB; execution timeout at 120 seconds; returned output at 16 KB.
- The agent writes a local audit record without storing the script body.
- The queue repository must remain private; the agent refuses public queue repositories.
- PowerShell is a general-purpose execution capability. Enabling it allows scripts to modify files and settings accessible to the current user; enable it only for a trusted private queue.

## Task format

```json
{
  "schema_version": 1,
  "task_id": "inspect-agent-001",
  "operation": "powershell",
  "script": "Get-Process FL64 -ErrorAction SilentlyContinue | Select-Object ProcessName,Id",
  "timeout_seconds": 30
}
```

The result returns stdout/stderr, exit code and timeout status. ChatGPT can use the result to create the next diagnostic or repair task.
