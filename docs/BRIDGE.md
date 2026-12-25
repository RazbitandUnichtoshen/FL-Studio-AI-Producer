# GitHub ↔ local FL-MCP bridge (prototype)

## Why this exists

FL-MCP already exposes a local MCP service at `http://127.0.0.1:8765/mcp`. This project does not reimplement FL Studio's MIDI/controller protocol. The local agent polls a GitHub task queue over outbound HTTPS and calls the local FL-MCP MCP endpoint.

No inbound router ports are opened. Audio and project files remain on the PC unless a future feature is explicitly enabled.

## No system Python required

`install-windows.ps1` installs `uv` and uses its managed Python 3.12 runtime. It does not require the user to install Python or configure PATH. FL-MCP is installed as a separate tool. The bridge agent is launched with the MCP SDK supplied by `uv run`.

A future release can ship a signed single-file Windows executable. That is a packaging step, not a prerequisite for using the managed-runtime installer.

## Setup

1. Download and extract this repository.
2. Open PowerShell in its root folder.
3. Run `Set-ExecutionPolicy -Scope Process Bypass` and then `.install-windows.ps1`.
4. Create a GitHub fine-grained personal access token limited to the private `RazbitandUnichtoshen/ChatGPT-Archive` repository with Contents read/write access.
5. Put the token in `%APPDATA%\FLStudioAIProducer\config.json`. Never commit this file.
6. Run `fl-mcp onboard --install-midi` from a terminal where the FL-MCP command is available, then follow its FL Studio MIDI setup instructions.
7. Start FL Studio and its FL-MCP service; then launch `%APPDATA%\FLStudioAIProducer\Start-Agent.cmd`.

## Task format

Place a JSON file in `music-agent-queue/tasks/pending/` inside the private `ChatGPT-Archive` repository:

```json
{
  "schema_version": 1,
  "task_id": "status-check-001",
  "operation": "mcp_call",
  "tool": "fl_status",
  "arguments": {}
}
```

The agent writes `music-agent-queue/results/<task_id>.json` in the private archive and removes the pending task only after publishing the result.

## Current safety boundary

Prototype 0.1 is intentionally read-only. It permits only `fl_status`, with empty arguments. Unknown operations, tool names, malformed task IDs and oversized task files are rejected. No shell, PowerShell, Python, file-system or arbitrary MCP tool execution is accepted from GitHub.

Write operations will be added only after the read-only round trip is verified on the user's machine. They will use a preview/draft step, explicit confirmation and FL-MCP checkpoints.

## Credential handling

The GitHub token is stored locally in the user's AppData folder, not in this repository. For a public repository this token is still required to publish results. The source-code repository is public by design. The agent is configured to poll the separate private `ChatGPT-Archive` repository and checks that the queue repository is private before it starts. Use a fine-grained token scoped only to this repository; revoke it if the PC is shared or compromised.
