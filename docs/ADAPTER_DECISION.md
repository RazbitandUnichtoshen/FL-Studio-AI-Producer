# Adapter decision — FL-MCP selected

Date: 2026-12-25

## Selected dependency

**[Rtur2003/FL-MCP](https://github.com/Rtur2003/FL-MCP)** remains the first adapter. It is installed as an upstream dependency; we do not duplicate its controller, project editor, audio engine or desktop UI.

The upstream `pyproject.toml` was fetched and checked:
- Package requires Python `>=3.10,<3.13`.
- Runtime dependency is `mcp>=2.3,<3`; the bridge launcher's SDK constraint matches it.
- `audio` is an optional extra; `listen`, `service` and `app` are separate extras.
- Entry points include `fl-mcp` and `fl-mcp-studio`.
- MIT licence.

The upstream README documents `fl-mcp app`, `fl-mcp app --native`, the local HTTP service, MIDI onboarding, and draft/journal/checkpoint/rollback workflows. This is upstream documentation, not a successful installation on the user's PC.

## Alternatives and licensing

- **[rosasynthesiz/flstudio-mcp](https://github.com/rosasynthesiz/flstudio-mcp)** — MIT. Strong candidate for selective feature research: melody/chord/drum helpers, audio analysis and focused mixer/plugin tools.
- **[ItsKaranJot/Fl-Studio-MCP](https://github.com/ItsKaranJot/Fl-Studio-MCP)** — MIT. Strong candidate for API coverage, REC automation parameters, Edison scripts and FL-internal Python exploration.
- Both licenses require preserving copyright and permission notices in copies or substantial portions. No source has been copied into this repository yet.

## Integration decision

1. Keep FL-MCP as the single active FL Studio controller. Do not install competing MIDI controller scripts side-by-side.
2. Keep our own code limited to the ChatGPT ↔ private GitHub queue ↔ local MCP gateway, safety/approval logic and producer-specific planning.
3. Reuse FL-MCP's existing desktop app and native app; do not build a second DAW control panel.
4. Evaluate alternative tools feature-by-feature. Prefer porting a small independent helper or adapting its logic only when FL-MCP has a real gap.
5. Preserve original licenses, copyright headers and a third-party NOTICE file for any reused code. Do not merge code until dependencies and controller conflicts are understood.

## Current implementation state

- Private queue: `RazbitandUnichtoshen/ChatGPT-Archive`; source repo can remain public.
- No GitHub Actions runner or inbound router port is required.
- Windows bootstrap uses uv-managed Python 3.12 and upstream `fl-mcp[audio]`.
- Read-only calls include `fl_status`, `fl_list` and `fl_produce action=edit` without a plan (Playlist clip listing only).
- Staged edits are limited to `fl_notes`, `fl_steps`, `fl_set` and `fl_param`.
- Separate `approved_call` operations are limited to validated `fl_produce action=edit` clip plans and `fl_audio action=chop`; arbitrary MCP tools remain blocked.
- Pending queue paths are checked against the exact configured pending directory before download.
- `draft_apply` uses FL-MCP's checkpoint; Playlist edits use FL-MCP's backup, verification and reload path. Both require a one-time local approval marker. Bridge unit tests pass in GitHub Actions; live operation and API-30 compatibility still require verification in the user's FL Studio 21.2.2 session.

## FL Studio 21 / API 30 compatibility

The bundled controller is adapted to the user's FL Studio 21.2.2 build (MIDI scripting API 30):

- Channel Rack operations use group-relative indexes and omit the channel API's `useGlobalIndex` argument, which was added in API v33.
- Plugin parameter APIs retain their own grouped-index support; channel plugin lookups use group-relative indexes.
- Step Sequencer reads/writes use the API 30 signatures.
- MIDI note triggering converts the group-relative channel index to the global index required by `channels.midiNoteOn`.
- Built-in mixer EQ operations are feature-detected. If this FL build does not expose the required EQ methods, the controller returns a clear unsupported message instead of raising an AttributeError; use an EQ plugin via `fl_param`.
- The controller and bridge still require an in-FL Studio round-trip test. Static CI cannot prove every host API call or plugin-specific operation works on the user's installation.

## Next steps

1. Run static bridge tests and verify the installer in a Windows environment.
2. Verify FL-MCP with `fl-mcp doctor` and `fl-mcp selftest` on the user's PC.
3. Build the local approval workflow on top of FL-MCP draft mode/checkpoints.
4. Selectively prototype any genuinely missing vocal pitch/formant or audio-processing feature.
5. Package a standalone Windows EXE only after the integration is stable.
