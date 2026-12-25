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
- Read-only calls are limited to `fl_status` and `fl_list`; staged edits are limited to `fl_notes`, `fl_steps`, `fl_set` and `fl_param`.
- Pending queue paths are checked against the exact configured pending directory before download.
- `draft_apply` requires a one-time local approval marker and uses FL-MCP's checkpoint. The full approval-to-apply workflow and live FL Studio compatibility remain unverified on the user's PC.

## Next steps

1. Run static bridge tests and verify the installer in a Windows environment.
2. Verify FL-MCP with `fl-mcp doctor` and `fl-mcp selftest` on the user's PC.
3. Build the local approval workflow on top of FL-MCP draft mode/checkpoints.
4. Selectively prototype any genuinely missing vocal pitch/formant or audio-processing feature.
5. Package a standalone Windows EXE only after the integration is stable.
