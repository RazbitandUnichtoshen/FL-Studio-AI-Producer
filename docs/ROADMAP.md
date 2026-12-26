# Roadmap

## Phase 0 — Research and adapter selection
- [x] Create project repository and Windows-first architecture.
- [x] Compare ready-made FL Studio MCP projects.
- [x] Select upstream `Rtur2003/FL-MCP` as the first adapter.
- [x] Verify upstream package name, extras, Python requirements, MCP endpoint and onboarding command from its README and project metadata.
- [x] Confirm bridge MCP SDK pin matches upstream `mcp>=2.3,<3`.
- [x] Verify two additional candidate projects use MIT and record unique feature candidates.
- [x] Keep FL-MCP's native UI for DAW controls and add a separate Kitan AI Studio shell for agent lifecycle, connection status, queue summary and logs.
- [ ] Confirm Windows version and FL Studio edition/version when the user is at the PC.

## Phase 1 — Local connection
- [x] Add a Windows WPF control shell branded Kitan AI Studio with agent start/stop, MCP status, GitHub queue summary, latest result filename and local logs. Initial PC-side validation is still pending.
- [x] Prepare a Windows bootstrap using uv-managed Python 3.12 (no system Python).
- [x] Add FL-MCP installation and onboarding instructions.
- [x] Add a local GitHub queue poller and result publisher.
- [x] Keep the queue in private `ChatGPT-Archive`; source repository may remain public.
- [x] Add read-only `fl_status` and `fl_list` calls.
- [x] Add unit tests for task ID and tool-argument validation.
- [x] Validate each pending task path against the exact configured queue directory.
- [x] Add CI unit tests and Python syntax checks (manual workflow dispatch; no automatic installer builds on every push).
- [ ] Run installer checks in a Windows environment after the user authorizes a new build.
- [ ] Verify `fl-mcp doctor` and `fl-mcp selftest` on the user's PC.
- [ ] Verify the complete GitHub → PC → FL-MCP → GitHub round trip.

## Phase 2 — Safe editing
- [x] Add a local one-time approval marker for draft_apply tasks; unapproved tasks remain queued.
- [x] Use FL-MCP draft mode and its built-in apply checkpoint for supported edits.
- [x] Restrict draft editing to fl_notes, fl_steps, fl_set and fl_param with local tool-schema checks.
- [ ] Make a disposable copy of a project before first write test.
- [ ] Enable selected MIDI, arrangement, mixer and plugin operations.
- [ ] Verify each edit by reading the project state back.
- [x] Use FL-MCP apply result and undo checkpoint reporting; document rollback path.
- [ ] Add bridge-side audit logging and rollback handling.

## Phase 3 — Audio and vocals
- [x] Add a non-destructive one-click export of saved-project mixer stems to WAV, with an automatically prepared ZIP in the local audio_exports folder.
- [x] Add an app action to open the exported-audio folder.
- [ ] Verify split-mixer rendering on the user's FL Studio 21.2.2 installation.
- [ ] Add a secure direct audio handoff into the ChatGPT conversation; current GitHub queue cannot deliver playable binary attachments.
- [ ] Test audio clip placement, slicing, trimming and time/pitch processing.
- [ ] Add vocal workflows for pitch and formant shifting using free plugins.
- [ ] Add effect-chain and parameter automation workflows.
- [ ] Render short previews and iterate from the user's listening feedback.

## Phase 4 — Producer workflow
- [ ] Turn plain-language requests into an editable plan.
- [ ] Show the plan and expected changes before execution.
- [ ] Execute approved steps, inspect the result and report changes.
- [ ] Package a standalone Windows EXE/installer after the runtime is stable.

## Current next action

Run the bridge's unit tests and static syntax checks, then prepare the first PC-side installation test. The draft editing path is implemented but not yet tested against a live FL Studio session. Do not run installation or builds on the user's PC remotely.
