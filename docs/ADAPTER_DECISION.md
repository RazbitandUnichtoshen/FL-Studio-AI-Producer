# Adapter decision — first prototype

Date: 2026-12-25

## Selected candidate: Rtur2003/FL-MCP

Repository: https://github.com/Rtur2003/FL-MCP

Why it is the leading candidate:
- Its README reports a live test on Windows 11 with FL Studio 2025 Producer Edition.
- It explicitly supports Windows, FL Studio 2024+ and Python 3.10–3.12.
- It already covers project inspection, piano-roll writing, mixer and plugin parameters, arrangement edits, audio clip slicing/trimming, automation, rendering and rollback.
- Its controller link is local over virtual MIDI; no cloud service is required to control FL.
- It includes draft mode, checkpoints, a change journal and self-tests.
- The core install can be kept relatively lean. Audio analysis and listening features are optional extras; no GPU or local language model is required for basic DAW control.

## Why not adopt the others first

- fl-bridge-mcp has a broad API and Windows support, but some piano-roll edits require a manual scripting action and its described workflow is less complete for audio clip editing.
- rosasynthesiz/flstudio-mcp has a strong safety model and broad toolset, but its documented Windows setup is more manual and its Windows test coverage is less clearly established in the inspected README.
- macOS-first or untested-on-Windows projects are not a good first target for this PC.

## Important limits

- This is a candidate selection, not a successful installation. The user's exact Windows and FL Studio versions are still unknown.
- The upstream project is independently maintained. We should initially use it as an external dependency, not copy its source into this repository.
- FL Studio scripting/API limits still apply. Some operations use file editing or UI routes, and should be tested on a disposable copy before touching a real song.
- The local MCP server is not automatically callable from this ChatGPT chat. A separate local task bridge is still needed for GitHub-mediated commands.

## Next steps

1. Confirm Windows version and FL Studio edition/version.
2. Install the selected bridge with the lean setup.
3. Run diagnostics and self-test without editing the user's song.
4. Test read-only inspection, then make a disposable project and test one reversible operation.
5. Only after the local connection works, implement the GitHub task queue / local agent.
