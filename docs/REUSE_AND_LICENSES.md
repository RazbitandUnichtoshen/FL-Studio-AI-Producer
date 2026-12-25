# Reuse and third-party licenses

The project is intentionally built by combining existing tools rather than reimplementing FL Studio control.

## Active upstream dependency

- [Rtur2003/FL-MCP](https://github.com/Rtur2003/FL-MCP) — MIT.
- Installed as an upstream package; its source is not copied into this repository.
- We reuse its MIDI controller, MCP server, editing tools, audio workflows, draft mode, journal, checkpoints, rollback and desktop/native UI.
- Its upstream `LICENSE` and `NOTICE` remain authoritative for that dependency.

## Evaluated feature donors

- [rosasynthesiz/flstudio-mcp](https://github.com/rosasynthesiz/flstudio-mcp) — MIT. Candidate features: audio analysis and melody/chord/drum extraction.
- [ItsKaranJot/Fl-Studio-MCP](https://github.com/ItsKaranJot/Fl-Studio-MCP) — MIT. Candidate features: REC automation, Edison audio scripts and FL-internal Python helpers.

No code from these candidate projects has been copied into this repository as of 2026-12-25.

## Rules before copying code

1. Confirm the exact license at the source revision being reused.
2. Preserve copyright and permission notices in source files or accompanying notices.
3. Record the upstream repository, source path, revision and local modifications.
4. Avoid bringing in a second FL Studio MIDI controller or overlapping runtime.
5. Prefer a small adapter or independent helper over merging an entire competing server.
6. Re-run the relevant tests and document any platform-specific limitations.

## UI decision

Use FL-MCP's existing `fl-mcp app` or `fl-mcp app --native` interface. A separate custom desktop UI is deferred unless a demonstrated workflow gap remains after the local bridge and approval flow work.
