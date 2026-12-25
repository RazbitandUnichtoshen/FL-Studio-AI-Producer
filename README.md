# FL Studio AI Producer

An AI-assisted music production agent for FL Studio. The goal is to let the user describe musical changes in plain language while a local, inspectable executor performs safe edits in the open DAW.

## Current status

**Research / architecture stage.** No local FL Studio connection has been installed or tested yet.

## Direction

- Windows-first; keep the local computer lightweight.
- Use an existing FL Studio control bridge rather than reinventing the DAW protocol.
- Keep execution local. Audio, projects and plugins stay on the user's PC.
- Use GitHub as an optional task queue and history channel between ChatGPT and the local agent.
- Every edit should be reviewable, logged and reversible where possible.
- No paid services, API keys or local large language model required for the initial prototype.

## Planned capabilities

1. Inspect the active FL Studio project.
2. Create and edit MIDI notes, patterns and arrangements.
3. Edit mixer levels, routing and loaded plugin parameters.
4. Arrange and process audio clips; use offline audio tools where the FL scripting API is insufficient.
5. Build vocal chains and automate pitch, formant and effects using plugins already installed.
6. Render a preview and report what changed.

## Safety

The agent must not execute arbitrary commands from GitHub Actions or untrusted repositories. A local executor should accept only validated, allow-listed operations, require confirmation for destructive actions, create backups before project edits, and keep a local audit log.

## Documentation

- [Architecture](docs/ARCHITECTURE.md)
- [Research: existing bridges](docs/RESEARCH.md)
- [Adapter decision](docs/ADAPTER_DECISION.md)
- [Roadmap](docs/ROADMAP.md)
- [Security model](docs/SECURITY.md)
- [GitHub ↔ local bridge](docs/BRIDGE.md)

## Windows setup prototype

The initial bootstrap uses `uv` to manage an isolated Python 3.12 runtime, so Python does not need to be installed system-wide. The first bridge prototype is deliberately read-only. Source code may remain public; the task queue is stored separately in the private ChatGPT-Archive repository. See [bridge setup](docs/BRIDGE.md).

## License

Project documentation and original code: MIT unless a file states otherwise. Third-party components retain their own licenses and notices.
