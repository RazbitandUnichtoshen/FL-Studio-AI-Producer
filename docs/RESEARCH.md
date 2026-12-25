# Research: existing FL Studio control bridges

Research checked 2026-12-25. This is a shortlist, not a claim that any project has been tested on the user's PC.

## Candidates

### 1. Rtur2003/FL-MCP
https://github.com/Rtur2003/FL-MCP

- Describes itself as a local MCP server and desktop studio for FL Studio.
- README reports 14 core tools, with optional desktop/screen control.
- Uses several routes where the FL scripting API has limits: MIDI, FL's UI, generated FLP projects and command-line rendering.
- MIT licensed according to its README.
- Promising candidate for a Windows-first integration; verify current Windows setup, requirements and supported operations before adopting.

### 2. ItsKaranJot/Fl-Studio-MCP (fl-bridge-mcp)
https://github.com/ItsKaranJot/Fl-Studio-MCP

- README reports 57 focused tools and a controller-script / virtual-MIDI approach.
- Claims Windows support through loopMIDI and the built-in winmm API.
- Promising for broad DAW control with a compact tool surface.
- Verify license, maintenance, Windows setup and exact editing limitations before adoption.

### 3. rosasynthesiz/flstudio-mcp
https://github.com/rosasynthesiz/flstudio-mcp

- README reports a large feature set for mixer, plugins, piano roll, playlist, routing and transport.
- Documents Windows installation using loopMIDI; macOS setup is simpler.
- Has a safety layer with snapshots, readback and rollback described in its README.
- Potentially strong option, but more extensive and should be tested for resource use and compatibility.

### 4. jagdeepsinghdev/fl-studio-mcp
https://github.com/jagdeepsinghdev/fl-studio-mcp

- README says the project is tested on macOS; Windows support is described as limited/untested.
- Not the first choice for this Windows-first project.

### 5. DylanCop/fl-studio-mcp
https://github.com/DylanCop/fl-studio-mcp

- Documents Windows support, Python 3.10+ and loopMIDI.
- Covers transport, mixer, channels, plugins, patterns and staged piano-roll notes.
- README explicitly notes limitations around loading plugins and writing notes.

## Initial recommendation

Do not copy an entire bridge into this repository yet. First compare the Windows setup and licenses of candidates 1–3, then select one as an external dependency or optional adapter. Keep our task queue, safety layer, logging and user workflow independent from the chosen bridge.

## Important distinction

MCP is a protocol for connecting an AI client to tools. The presence of an MCP server does not automatically make it callable from this ChatGPT conversation. Our local agent / GitHub queue is intended to provide that missing connection.
