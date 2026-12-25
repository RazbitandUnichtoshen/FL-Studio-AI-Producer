# GitHub ↔ local FL-MCP bridge

## Why this exists

The project uses the existing [Rtur2003/FL-MCP](https://github.com/Rtur2003/FL-MCP) project to control FL Studio. FL-MCP exposes a local Streamable HTTP MCP endpoint at `http://127.0.0.1:8765/mcp`. Its service binds to loopback; the GitHub bridge does not open router ports.

The local agent polls a task queue in the private `RazbitandUnichtoshen/ChatGPT-Archive` repository over outbound HTTPS. It calls only the local FL-MCP endpoint. GitHub Actions are not part of this transport.

Audio and project files remain on the PC unless a future feature is explicitly enabled.

## No system Python required

`install-windows.ps1` installs `uv` and uses its managed Python 3.12 runtime. It does not require the user to install Python or configure PATH. It installs the upstream `fl-mcp[audio]` tool from its GitHub source. The `audio` extra enables CPU-based audio analysis and processing dependencies; no local language model or GPU is installed.

The bridge agent runs in its own uv-managed environment with the MCP client SDK. A future release can ship a signed standalone Windows executable; that packaging work is not complete yet.

## Setup

1. Download and extract this repository.
2. Open PowerShell in its root folder.
3. Run `Set-ExecutionPolicy -Scope Process Bypass`, then `./install-windows.ps1`.
4. Create a GitHub fine-grained personal access token limited to the private `RazbitandUnichtoshen/ChatGPT-Archive` repository with Contents read/write access.
5. Put the token in `%APPDATA%\FLStudioAIProducer\config.json`. Never commit this file or send the token in chat.
6. Close FL Studio and run the installed `fl-mcp.exe onboard --install-midi` command (the installer prints its exact path). Follow the prompts. Upstream onboarding installs the FL controller and piano-roll scripts, configures the MIDI connection and starts the local HTTP MCP service.
7. Start FL Studio. Check the connection with `fl-mcp doctor` and `fl-mcp selftest`.
8. Launch `%APPDATA%\FLStudioAIProducer\Start-Agent.cmd`.

The upstream quick setup and requirements are documented in the [FL-MCP README](https://github.com/Rtur2003/FL-MCP#setup). The upstream desktop interface can be launched with `fl-mcp app` or `fl-mcp app --native`; this project will reuse it rather than ship a duplicate control panel. FL-MCP currently documents Windows 11 / FL Studio 2025 live verification and supports FL Studio 2024+ with Python 3.10–3.12. The user's exact Windows and FL Studio versions have not yet been checked.

## Task format

Place a JSON file in `music-agent-queue/tasks/pending/` inside the private archive.

Read the current project/transport status:

```json
{
  "schema_version": 1,
  "task_id": "status-check-001",
  "operation": "mcp_call",
  "tool": "fl_status",
  "arguments": {
    "include": "summary"
  }
}
```

List the project's channels:

```json
{
  "schema_version": 1,
  "task_id": "list-channels-001",
  "operation": "mcp_call",
  "tool": "fl_list",
  "arguments": {
    "kind": "channels",
    "start": 0,
    "count": 50
  }
}
```

The agent writes results to `music-agent-queue/results/<task_id>.json` and removes the pending task only after the result has been published.

## Current safety boundary

Bridge prototype 0.2 is inspection-only. It permits:
- `fl_status` — project/transport status, with optional summary, probe and log fields;
- `fl_list` — read-only listing of channels, mixer tracks, patterns, playlist tracks or plugins.

Arguments are validated locally and bounded. Pending entries must match the exact `<queue_root>/tasks/pending/<task_id>.json` path. Unknown tools, extra arguments, malformed task IDs, oversized task files and non-private queue repositories are rejected. No shell, PowerShell, Python, file-system or arbitrary MCP tool execution is accepted from GitHub.

**Editing is not enabled yet.** Before allowing changes, the next version must implement a local approval step, project backup/checkpoint, draft preview, explicit apply, result verification and rollback. This is especially important because some FL-MCP operations use project-file editing or UI automation rather than the FL scripting API.

## Credentials and privacy

The GitHub token is stored locally in the user's AppData folder, not in this repository. Use a fine-grained token scoped only to the private archive with Contents read/write access. Revoke it if the PC is shared or compromised. Do not upload complete projects or audio by default.
