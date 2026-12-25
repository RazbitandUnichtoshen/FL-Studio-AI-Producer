# FL Studio AI Producer

An AI-assisted music production agent for FL Studio. The user describes musical changes in plain language; ChatGPT plans the work, and a local executor performs approved operations in the open DAW.

## Current status

**Integration prototype.** The selected ready-made adapter is [Rtur2003/FL-MCP](https://github.com/Rtur2003/FL-MCP). Its upstream README documents 14 MCP tools for project inspection, MIDI, arrangement, plugins, mixer, audio processing, rendering and rollback.

The GitHub bridge is an inspection-only prototype: it can request FL status and list project items. It cannot edit a song yet. The selected upstream package also includes its own Studio desktop app, native Tkinter control panel, draft queue, edit journal, checkpoints and rollback; we will reuse these instead of building duplicate DAW controls. No installation or compatibility test has been performed on the user's PC.

## Architecture

- **FL-MCP:** existing local FL Studio controller and MCP server; we do not reinvent its DAW protocol.
- **Local bridge:** Windows agent polls the task queue and talks to FL-MCP at `127.0.0.1:8765/mcp`.
- **Private queue:** tasks and results live in `RazbitandUnichtoshen/ChatGPT-Archive`.
- **This repository:** public source code, docs and installer.
- **Transport:** outbound GitHub HTTPS polling. GitHub Actions and self-hosted runners are not required.

## Planned capabilities

1. Inspect the active FL Studio project, channels, mixer, plugins and transport.
2. Create and edit MIDI notes, patterns and arrangements.
3. Edit mixer levels, routing and loaded plugin parameters.
4. Arrange, chop and process audio clips; render previews.
5. Build vocal chains and use pitch/formant shifting and effects.
6. Let the user listen, give corrections and request another pass.

## Design constraints

- Windows-first; keep the local computer lightweight.
- No local large language model or GPU required for basic DAW control.
- No paid API or plugin required for the initial prototype.
- The bootstrap uses `uv`-managed Python 3.12; system Python is not required. The MCP client SDK pin matches the upstream FL-MCP dependency range (`mcp>=2.3,<3`).
- Do not upload complete projects/audio by default.
- Never execute arbitrary shell commands or code from GitHub tasks.
- Write operations must have local approval, backups/checkpoints, draft preview and rollback.

## Documentation

- [Architecture](docs/ARCHITECTURE.md)
- [Research: ready-made bridges](docs/RESEARCH.md)
- [Adapter decision](docs/ADAPTER_DECISION.md)
- [Reuse and licensing notes](docs/REUSE_AND_LICENSES.md)
- [Roadmap](docs/ROADMAP.md)
- [Security model](docs/SECURITY.md)
- [GitHub ↔ local bridge](docs/BRIDGE.md)

## Windows setup prototype

The installer downloads `uv`, installs a managed Python 3.12 runtime and upstream `fl-mcp[audio]`. It does not install Python system-wide. See [bridge setup](docs/BRIDGE.md). The installer and bridge have not yet been tested on the user's PC.

## License

Project documentation and original code: MIT unless a file states otherwise. Third-party components retain their own licenses and notices.
