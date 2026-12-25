# Architecture

## Target design

```text
ChatGPT
  | creates a small, declarative task in the private GitHub repository
  v
GitHub task queue (tasks/pending/)
  ^
  | local PC polls over outbound HTTPS; no router ports
  |
Local Agent (Python)
  | validates schema, project identity, allowed operations and limits
  v
FL Studio Bridge (MCP / FL MIDI controller scripting)
  |
  v
FL Studio

Local Agent -> results/, audit log, optional rendered preview
ChatGPT <- reads result and proposes the next iteration
```

GitHub is a message queue and durable history, not the audio engine. The local machine performs all DAW work.

## Components

### 1. FL Studio adapter

First evaluate existing MCP bridges. The adapter should expose a small stable internal interface:

- inspect project / transport / tempo
- list channels, playlist tracks and mixer tracks
- create or edit patterns and piano-roll notes
- change mixer and loaded plugin parameters
- export MIDI / render audio when supported

Do not assume every bridge supports every feature. In particular, audio clip slicing, plugin loading and some playlist operations may need a separate FL Python script or UI-assisted workflow.

### 2. Local task executor

- Poll only the configured repository and branch.
- Read JSON task files with a strict schema.
- Accept allow-listed actions only; never run shell commands from a task.
- Check project identity and expected state before edits.
- Save a recovery copy before destructive changes.
- Execute one task at a time; write a structured result and audit entry.
- Stop and ask the user when an operation is ambiguous or risky.

### 3. GitHub transport

Initial prototype can use GitHub Contents API over HTTPS with a narrowly scoped fine-grained token stored locally (not in the repository). Never put tokens, passwords, API keys or private audio in commits. A private repository is recommended before enabling the queue.

GitHub Actions self-hosted runners are deliberately not the default: a workflow can execute code on the user's PC, which creates an unnecessary remote-code-execution risk.

### 4. ChatGPT workflow

ChatGPT can read and write repository files through the connected GitHub integration. It cannot directly reach the user's local FL Studio process from a normal chat. The local agent is the bridge.

## Task format

Tasks are declarative JSON, not scripts. Example:

```json
{
  "schema_version": 1,
  "task_id": "example-001",
  "project": "current",
  "operations": [
    {"op": "set_tempo", "bpm": 128},
    {"op": "create_pattern", "name": "Drums"}
  ],
  "requires_confirmation": true
}
```

The executor must reject unknown operations, extra executable fields, invalid numeric ranges and oversized tasks.

## Non-goals for prototype 1

- Autonomous internet downloads or plugin installation.
- Running arbitrary Python, PowerShell, batch files or shell commands received from GitHub.
- Uploading complete project/audio files by default.
- Unattended destructive editing.
