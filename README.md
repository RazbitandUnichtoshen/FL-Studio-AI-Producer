# FL Studio AI Producer

An AI-assisted music production agent for FL Studio. The user describes musical changes in plain language; ChatGPT plans the work, and a local executor performs approved operations in the open DAW.

## Current status

**Integration prototype.** The selected ready-made adapter is [Rtur2003/FL-MCP](https://github.com/Rtur2003/FL-MCP). Its upstream README documents 14 MCP tools for project inspection, MIDI, arrangement, plugins, mixer, audio processing, rendering and rollback.

The bridge supports read-only project and Playlist-clip inspection, staged MIDI/mixer/plugin edits, and a separate locally approved path for Playlist clip editing. Approved Playlist operations include move, trim, split, mute, remove, copy and pattern placement; FL-MCP creates a project backup and verifies/reloads the edited file. Offline audio chopping is also available through a constrained recipe that writes a new WAV without overwriting its source. Approved operations require a one-time local approval bound to the exact task contents and expiring after 30 minutes. The new bridge tests pass in GitHub Actions; live Playlist editing and audio processing still need verification on the user's FL Studio 21.2.2 / API 30 session.

## Architecture

- **FL-MCP:** existing local FL Studio controller and MCP server; we do not reinvent its DAW protocol.
- **Local bridge:** Windows agent polls the task queue, talks to FL-MCP at `127.0.0.1:8765/mcp`, and exposes a strict allow-list of assistant-operated desktop actions (status checks, logs, opening the app folder and FL-MCP Studio).
- **Private queue:** tasks and results live in `RazbitandUnichtoshen/ChatGPT-Archive`.
- **This repository:** public source code, docs and installer.
- **Transport:** outbound GitHub HTTPS polling. GitHub Actions and self-hosted runners are not required.

## Audio handoff (first implementation)

Kitan AI Studio now has a one-click **Export mixer stems for analysis** task. It asks the pinned FL-MCP adapter to render the last saved FL Studio project as WAV stems (one per mixer insert), then packages the stems into a ZIP under `%APPDATA%\FLStudioAIProducer\audio_exports`. The app can open that folder. This is non-destructive and does not alter the FLP.

This first handoff requires the project to have been saved in FL Studio. It exports mixer inserts, not each Playlist lane independently. FL Studio 21's MIDI scripting API does not expose raw audio clip samples. The ZIP is prepared locally; it is not silently uploaded to ChatGPT. To let ChatGPT listen to the audio, attach that ZIP in the chat. Automatic audio transfer into the conversation is not available through the current GitHub queue.

## Planned capabilities

1. Inspect the active FL Studio project, channels, mixer, plugins and transport.
2. Create and edit MIDI notes, patterns and arrangements.
3. Edit mixer levels, routing and loaded plugin parameters.
4. Move, trim, split and copy Playlist clips; chop audio offline into new WAVs; render previews.
5. Build vocal chains and use pitch/formant shifting and effects.
6. Let the user listen, give corrections and request another pass.

## Design constraints

- Windows-first; keep the local computer lightweight.
- No local large language model or GPU required for basic DAW control.
- No paid API or plugin required for the initial prototype.
- The bootstrap uses `uv`-managed Python 3.12 stored under `%LOCALAPPDATA%` (outside roaming/OneDrive AppData where possible); system Python is not required. The MCP client SDK pin matches the upstream FL-MCP dependency range (`mcp>=2.3,<3`).
- Do not upload complete projects/audio by default.
- Never execute arbitrary shell commands or code from GitHub tasks. Desktop actions are named and allow-listed; project writes still require local approval.
- MIDI/mixer/plugin writes are staged in FL-MCP draft mode; Apply requires local approval. Playlist clip edits use FL-MCP's own backup/verify/reload workflow and require separate local approval. Offline chops never overwrite the source file.

## Documentation

- [Architecture](docs/ARCHITECTURE.md)
- [Research: ready-made bridges](docs/RESEARCH.md)
- [Adapter decision](docs/ADAPTER_DECISION.md)
- [Reuse and licensing notes](docs/REUSE_AND_LICENSES.md)
- [Roadmap](docs/ROADMAP.md)
- [Security model](docs/SECURITY.md)
- [GitHub ↔ local bridge](docs/BRIDGE.md)

## Windows setup prototype

The installer downloads `uv`, installs a managed Python 3.12 runtime and upstream `fl-mcp[audio]`, and adds a **Kitan AI Studio** desktop shortcut. To update only the local bridge later, stop the agent and run [`update-agent.ps1`](update-agent.ps1) from an extracted copy of the repository; it preserves the local token and FL-MCP installation. The WPF shell controls the local agent, checks the FL-MCP endpoint, displays the GitHub pending-queue count and latest result filename, and tails local logs. FL-MCP's own Studio remains responsible for DAW-specific controls. It does not install Python system-wide. See [bridge setup](docs/BRIDGE.md). The shell and installer have not yet been tested on the user's PC.

## License

Project documentation and original code: MIT unless a file states otherwise. Third-party components retain their own licenses and notices.
