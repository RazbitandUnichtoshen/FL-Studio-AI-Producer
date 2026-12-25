# Roadmap

## Phase 0 — Research and requirements
- [x] Create project repository.
- [x] Establish Windows-first, local-execution architecture.
- [x] Identify existing FL Studio MCP bridge candidates.
- [ ] Confirm Windows version and FL Studio edition/version.
- [ ] Compare the leading bridge candidates and select one.

## Phase 1 — Safe local connection
- [ ] Install the selected bridge on the user's PC.
- [ ] Add a read-only diagnostic command.
- [ ] Verify connection to a running FL Studio instance.
- [ ] Inspect project, tempo, channels, playlist and mixer without editing.

## Phase 2 — First edits
- [ ] Create a new project copy for experiments.
- [ ] Add/edit MIDI notes and patterns.
- [ ] Adjust mixer and existing plugin parameters.
- [ ] Save an audit log and provide undo/recovery instructions.

## Phase 3 — Audio and vocals
- [ ] Test audio clip placement, slicing and trimming.
- [ ] Add pitch/formant and vocal effect workflows using installed/free plugins.
- [ ] Automate mixer and plugin parameters.
- [ ] Render short previews for listening.

## Phase 4 — ChatGPT ↔ PC task queue
- [ ] Define and validate task/result JSON schemas.
- [ ] Implement local GitHub polling with a narrowly scoped token.
- [ ] Add allow-listed operations only; never execute task-supplied shell code.
- [ ] Add confirmations, backups, audit log and task status handling.

## Phase 5 — Producer workflow
- [ ] Turn plain-language requests into a proposed edit plan.
- [ ] Preview the plan before execution.
- [ ] Iterate from user feedback and rendered previews.
- [ ] Package a simple Windows launcher.

## Current next action

Confirm the user's Windows version and FL Studio edition/version, then choose the best compatible bridge. Do not install or run anything on the user's PC remotely.
