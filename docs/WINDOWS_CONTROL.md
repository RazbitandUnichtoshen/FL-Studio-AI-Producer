# Kitan AI Studio — Windows control

## Current remote actions

The local bridge accepts a dedicated `windows_action` task. It does **not**
accept PowerShell text, shell commands, executable paths, arguments, or Python
code from GitHub. Each request selects one fixed action implemented in
`bridge/windows_control.py`.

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

## Security boundaries

- No arbitrary command execution and no `shell=True`.
- No command, executable, path, or argument values are accepted from the task.
- Each action has a fixed implementation and a timeout.
- Output is capped at 16 KB per action.
- Existing private-repository enforcement remains mandatory.
- These initial actions are diagnostic and read-only. They do not install
  software, edit user files, change Windows settings, or control the desktop.

## Planned next stage

The desktop UI will expose the allow-listed actions and show their results.
Lifecycle actions (start/stop/restart) will be added separately with explicit
local safeguards. Any future write-capable operation must have its own narrow
allow-list and a local confirmation step. A generic PowerShell console is
intentionally out of scope.
