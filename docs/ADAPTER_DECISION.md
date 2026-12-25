# Adapter decision — FL-MCP selected

Date: 2026-12-25

## Selected dependency

**[Rtur2003/FL-MCP](https://github.com/Rtur2003/FL-MCP)** is the first adapter for this project. We use it as an external dependency; we do not copy or fork its implementation into this repository.

The upstream README and `pyproject.toml` were rechecked on 2026-12-25.

Verified from the upstream project documentation:
- Windows, macOS and Linux support; FL Studio 2024+; Python 3.10–3.12.
- 14 core MCP tools, with optional desktop/screen control.
- Piano-roll notes, project inspection, playlist and automation editing, mixer and plugin parameters, audio chopping/processing, rendering and rollback/checkpoints.
- A local virtual-MIDI controller and a Streamable HTTP MCP service at `http://127.0.0.1:8765/mcp`.
- Windows 11 / FL Studio 2025 Producer Edition live verification is reported by the upstream maintainer.
- MIT licence, as stated by upstream.

This is upstream-reported capability, not a successful installation or compatibility test on the user's PC.

## Other ready-made options reviewed

- **[ItsKaranJot/Fl-Studio-MCP](https://github.com/ItsKaranJot/Fl-Studio-MCP)** — README reports 57 focused tools and Windows support. Kept as a fallback candidate.
- **[rosasynthesiz/flstudio-mcp](https://github.com/rosasynthesiz/flstudio-mcp)** — broad feature set and documented snapshots/readback/rollback. Kept as another fallback.
- **[DylanCop/fl-studio-mcp](https://github.com/DylanCop/fl-studio-mcp)** — Windows-oriented, but documented limitations around loading plugins and writing notes.
- **[jagdeepsinghdev/fl-studio-mcp](https://github.com/jagdeepsinghdev/fl-studio-mcp)** — not preferred for this Windows-first project because its README describes macOS as the tested platform.

## Why FL-MCP first

It combines the broadest documented workflow relevant to this project with explicit Windows live-test claims, built-in draft mode, edit journal, checkpoints, rollback, self-tests and audio tooling. The bridge can remain a thin transport and approval layer instead of recreating FL Studio control.

## Current implementation state

- GitHub queue lives in the existing private `RazbitandUnichtoshen/ChatGPT-Archive`; source code stays in the public `FL-Studio-AI-Producer` repository.
- No GitHub Actions runner is required. The Windows agent polls the private queue over outbound HTTPS.
- The Windows bootstrap uses `uv`-managed Python 3.12, installs upstream `fl-mcp[audio]`, and does not require system Python.
- Bridge v0.2 supports read-only `fl_status` and `fl_list` calls only.
- Editing is deliberately disabled until local approval, backups/checkpoints, draft preview, apply and rollback are implemented and tested.

## Next steps

1. Complete static tests for task validation, GitHub queue handling and MCP response handling.
2. Add a local approval flow and safe, reversible editing operations.
3. Build the Windows installer and later a standalone EXE; do not claim the EXE exists until a release is built and tested.
4. On the user's PC, verify Windows/FL Studio compatibility, run `fl-mcp doctor` and `fl-mcp selftest`, then test on a disposable project.
5. Add vocal pitch/formant workflows using free plugins already installed or selected by the user. Do not silently install third-party plugins.
