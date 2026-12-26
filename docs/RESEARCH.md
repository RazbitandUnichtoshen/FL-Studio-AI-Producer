# Research: ready-made FL Studio control bridges

Research checked 2026-12-25. These are existing projects we can reuse rather than recreating FL Studio's control protocol.

## 1. Selected: Rtur2003/FL-MCP

Repository: https://github.com/Rtur2003/FL-MCP

The upstream README and `pyproject.toml` were inspected directly.

- MIT licensed, according to upstream.
- Windows, macOS and Linux; FL Studio 2024+; Python 3.10–3.12.
- 14 core MCP tools, plus opt-in desktop/screen control.
- Tools cover project inspection, piano-roll notes, playlist and automation edits, mixer, plugin parameters, audio processing, rendering, transport, checkpoints and rollback.
- Uses a local virtual-MIDI controller and exposes a local Streamable HTTP MCP service at `http://127.0.0.1:8765/mcp`.
- Upstream documents live verification on Windows 11 with FL Studio 2025 Producer Edition.
- Upstream quick install uses uv-managed Python 3.12 and `fl-mcp[audio]`; onboarding command is `fl-mcp onboard --install-midi`.

**Decision:** selected as our first adapter. It remains an external dependency; we do not copy its source into this repository.

## 2. Feature donor candidate: ItsKaranJot/Fl-Studio-MCP

Repository: https://github.com/ItsKaranJot/Fl-Studio-MCP

- README reports 57 focused tools and a controller-script / virtual-MIDI approach.
- Claims Windows support through loopMIDI and the built-in winmm API.
- MIT license verified from its LICENSE file.
- Unique ideas worth evaluating: REC automation parameters, Edison audio scripts, and FL-internal Python discovery.
- Prefer selective adaptation over running a second controller; its MIT notice must be retained for copied portions.
- Potential fallback if FL-MCP proves incompatible with the user's FL Studio version or PC.
- Not selected as first adapter because the inspected FL-MCP workflow documents more complete audio editing, rollback and self-test facilities.

## 3. Feature donor candidate: rosasynthesiz/flstudio-mcp

Repository: https://github.com/rosasynthesiz/flstudio-mcp

- README reports a broad feature set for mixer, plugins, piano roll, playlist, routing and transport.
- Describes snapshots, readback and rollback.
- MIT license verified from its LICENSE file.
- Unique ideas worth evaluating: audio analysis, melody/chord/drum extraction and additional mixing helpers.
- Prefer selective adaptation over running a second controller; its MIT notice must be retained for copied portions.
- Potential fallback; its Windows setup and compatibility need a hands-on test before adoption.
- Unique audio helpers confirmed in the current README: `fl_analyze_audio`, `fl_extract_melody`, `fl_extract_chords`, `fl_extract_drums`. These are useful as optional offline analysis helpers; they do not justify running a second FL controller.

## Vocal processing findings

- FL-MCP's audio workflow documents offline pitch/stretch operations and sample chopping; it does not document a dedicated formant-preserving voice transformation tool.
- Its plugin library includes role-based discovery examples for tools such as Little AlterBoy, Melodyne, Auto-Tune and MAutoPitch. These are plugin candidates, not proof that they are installed or free on the user's PC.
- Therefore, the vocal chain should be built around FL-MCP's existing plugin-parameter control when a suitable plugin is already available. If no suitable formant tool is installed, evaluate a free plugin separately before promising formant shifting.

## Other candidates

### jagdeepsinghdev/fl-studio-mcp
https://github.com/jagdeepsinghdev/fl-studio-mcp

README describes macOS as tested and Windows support as limited/untested. Not preferred for this Windows-first project.

### DylanCop/fl-studio-mcp
https://github.com/DylanCop/fl-studio-mcp

Documents Windows support, Python 3.10+ and loopMIDI. Covers transport, mixer, channels, plugins, patterns and staged piano-roll notes. README notes limitations around loading plugins and writing notes.

## Integration principle

MCP is a protocol for connecting an AI client to tools. The presence of an MCP server does not automatically make it callable from this ChatGPT conversation. Our local task bridge provides that missing connection.

The GitHub queue is transport only. The local PC performs all DAW work. The queue lives in the existing private `ChatGPT-Archive`; the public source repository does not need to be made private. GitHub Actions and self-hosted runners are not required.

## Current status and caution

FL-MCP's upstream metadata confirms the bridge's `mcp>=2.3,<3` dependency range. Its audio playbook documents pitch/stretch/chop operations and the project atlas lists vocal plugin candidates, but a dedicated formant-shift engine is not documented. Its README also documents an existing desktop app (`fl-mcp app` / `--native`), so we should reuse that rather than create another control panel.

The Windows bootstrap and bridge are prototypes, not yet tested on the user's PC. The bridge permits read-only `fl_status` and `fl_list` calls plus constrained staged edits through FL-MCP draft mode. Apply requires a local one-time approval marker and uses FL-MCP's checkpoint/rollback; the complete workflow remains unverified on the user's PC.


## FL Studio 21 compatibility check (2026-12-26)

The selected adapter is **Rtur2003/FL-MCP**, not the Zierax bridge. Comparing the upstream FL-MCP transport with our bundled `bridge/device_FLMCP.py` confirms that the wire contract matches:

- MIDI Control Change framing: `BEGIN=102`, `DATA=103`, `SUM_A=104`, `SUM_B=105`.
- Request channel 15 / response channel 16 (zero-based channel values 14 and 15).
- Protocol `1`, controller script revision `11`.
- The local fork intentionally removes `json` and `os` from the FL-embedded script, substitutes a built-in JSON codec, and forces MIDI-only transport for FL 21.

This means the bridge's MIDI framing is **not** the current suspected cause of the earlier timeout; the server and controller speak the same protocol. The remaining risk is FL API compatibility: current upstream documents FL Studio 2024+ / API 33+, while the user's FL Studio 21.2.2 reports API 30. The local controller already avoids the API-v33 `useGlobalIndex` argument in channel calls, but that does not prove every server operation works on API 30.

Zierax/fl-studio-mcp is useful research but is **not a drop-in replacement**: it uses a different MIDI wake + file/SysEx transport and expects its own controller/server pair. Do not copy its controller over this FL-MCP controller. Its useful transferable ideas are diagnostics, old-interpreter-safe code, and explicit MIDI input/output assignment checks.

**Next verification gate:** when FL is running, run read-only `fl-mcp doctor` / `fl_status` / `fl_list` first and inspect the returned API version and diagnostics. Do not run project edits or the full self-test until the API-30 surface and draft behavior have been checked.


### API-version cross-check (2026-12-26)

The official Image-Line scripting reference confirms that the grouped channel calls used by this fork are compatible with API 30. The API-v33 change is the optional `useGlobalIndex` argument added to individual channel methods such as `getChannelName`, `getChannelType`, `getGridBit` and `setStepParameterByIndex`. The two `True` arguments in `_op_status` are different, older parameters: `selectedChannel(..., indexGlobal)` exists since API 5 and `channelCount(globalCount)` since API 3. They must not be removed as if they were API-v33 flags.

The built-in mixer EQ methods `getEqBandCount/getEqGain/getEqFrequency/getEqBandwidth` and setters are API 35. The controller's `_op_eq` checks that the required functions exist before calling them; on API 30 it should report that built-in EQ is unavailable and direct the caller to a plugin EQ instead. Playlist range selection via `arrangement.selectionSet` is API 38 and is explicitly feature-checked before use.

Sources: [Image-Line FL Studio scripting manual](https://www.image-line.com/fl-studio-learning-content/fl-studio-online-manual/html/midi_scripting.htm), [official API stubs: Channels](https://il-group.github.io/FL-Studio-API-Stubs/midi_controller_scripting/channels/properties/), [Mixer EQ](https://il-group.github.io/FL-Studio-API-Stubs/midi_controller_scripting/mixer/eq/), [Mixer Tracks](https://il-group.github.io/FL-Studio-API-Stubs/midi_controller_scripting/mixer/tracks/).


### FL 21 channel-solo correction

A static signature audit found one concrete API-30 defect: `channels.soloChannel` is a toggle function with no state/value parameter. The prior setter passed a second positional value, which is not supported by the FL 21 signature. The setter now reads `channels.isChannelSolo` and calls `soloChannel(index)` only when the requested state differs. A regression test locks the one-argument signature. This is separate from `channels.muteChannel(index, value)`, which does accept a value argument.

## FL Studio 21 / Mixer send compatibility (2026-12-26)

- `mixer.setRouteTo(index, destIndex, value, updateUI=False)` has a three-argument signature on API 30; the optional `updateUI` argument is documented only from API 36. The FL21 controller must call the three-argument form and then `mixer.afterRoutingChanged()`.
- `mixer.setRouteToLevel` and `mixer.getRouteToLevel` were introduced in API 36. On FL Studio 21 / API 30, send routing can be enabled or disabled, but send levels cannot be read or written through these APIs.
- The controller now rejects a requested send-level write before changing routing when `setRouteToLevel` is unavailable. Send listings report `null` for unknown levels instead of inventing `1.0`.
- `draft_call` now stops immediately if the request to enter FL draft mode returns an MCP error; it never sends the edit tool call after a failed draft-mode request.
- Regression tests cover the API 30 route signature, API 36 send-level feature detection, unknown send-level readback, and failed draft-mode entry.

### Follow-up static audit (2026-12-26)

A second pass found and corrected four additional edge cases:

- Step rollback called `channels.getGridBit` with the API-v33 `useGlobalIndex=True` argument. FL Studio 21/API 30 only accepts the grouped channel index and step here; the extra argument was removed.
- Playlist-track selection is a toggle in the FL API. The setter now reads `playlist.isTrackSelected` and toggles only when the requested state differs, so setting `select=true` no longer deselects an already-selected track.
- `mixer.setCurrentTempo` (API 38) and `mixer.setPluginMixLevel` (API 37) return no value on success. The previous fallback logic mistook that normal `None` return for failure and could issue a second write through REC events. Both paths now treat a non-raising call as success and use the fallback only when the newer API is absent; exceptions are surfaced rather than followed by a potentially duplicate write.

Regression tests cover all four cases. These are source-level and CI checks; they do not replace a live test in the user's FL Studio 21.2.2 session.

### Additional static pass (2026-12-26)

The broader controller/queue pass found and fixed these additional issues:

- MIDI retry de-duplication previously trusted only two short checksums plus the frame ID. Different requests can collide, so the controller now compares the exact request bytes before reusing a cached response.
- Plugin effect-slot mix/mute readback previously guessed 100% / Active when the controller could not read the value. Unknown values now remain null/Unknown, including after a successful write whose readback is unavailable.
- Parameter units such as kHz/Hz, sec/ms, and semitones/st are normalized to their canonical dimension before comparing with the plugin's displayed unit.
- Parameter value search now attempts to restore the original value if a later sampling/bisection write fails.
- Plugin enum inspection temporarily writes parameter values; it is no longer classified as read-only and now creates an undo checkpoint before the sweep.
- Clip copy/duplicate/paste validates every destination before opening or editing the Playlist. Marker insertion validates the complete marker list before adding the first marker. Batch operations preflight the list shape and operation names before executing any sub-operation.
- Fractional and boolean values are rejected for integer indexes. Pattern, piano-roll, plugin-parameter and preset pagination indexes now use the same strict validator.
- Piano Roll compares selected channels in grouped-index space, matching the target index used by the Channel Rack.
- Project summaries now include Playlist tracks and only mark a section truncated when an additional row actually exists.
- A temporary GitHub failure while checking for an already-published result now leaves the pending task untouched. A per-user process lock prevents two local pollers from concurrently executing the same queue.
- The Windows installer now pins FL-MCP to reviewed commit fc76f5b6bb1c9c0f4cc1833585c585b909c1489a (0.7.1) instead of installing a moving main branch, and stops if the private AppData ACL cannot be applied.

These fixes have source-level regression coverage. They do not prove live FL Studio behavior; the user's FL Studio 21.2.2 / API 30 session still needs a read-only smoke test before any edit test.
