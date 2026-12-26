# GitHub ↔ local FL-MCP bridge

## Why this exists

The project uses the existing [Rtur2003/FL-MCP](https://github.com/Rtur2003/FL-MCP) project to control FL Studio. FL-MCP exposes a local Streamable HTTP MCP endpoint at `http://127.0.0.1:8765/mcp`. Its service binds to loopback; the GitHub bridge does not open router ports.

The local agent polls a task queue in the private `RazbitandUnichtoshen/ChatGPT-Archive` repository over outbound HTTPS. It calls only the local FL-MCP endpoint. GitHub Actions are not part of this transport.

Audio and project files remain on the PC unless a future feature is explicitly enabled.

## No system Python required

`install-windows.ps1` installs `uv` and uses its managed Python 3.12 runtime. It does not require the user to install Python or configure PATH. It installs the upstream `fl-mcp[audio]` tool from a reviewed, pinned FL-MCP commit (`fc76f5b6bb1c9c0f4cc1833585c585b909c1489a`, release 0.7.1) rather than the moving `main` branch. This makes fresh installs reproducible until we deliberately review and update the pin. The `audio` extra enables CPU-based audio analysis and processing dependencies; no local language model or GPU is installed.

The bridge agent runs in its own uv-managed environment with the MCP client SDK. The installer disables Inno Setup RedirectionGuard for its own per-user bootstrap process because uv must create Python junctions in the user profile; it does not elevate or write to protected system locations. A future release can ship a signed standalone Windows executable; that packaging work is not complete yet.

## Setup

1. Download and extract this repository.
2. Open PowerShell in its root folder.
3. Run `Set-ExecutionPolicy -Scope Process Bypass`, then `./install-windows.ps1`.
4. Create a GitHub fine-grained personal access token limited to the private `RazbitandUnichtoshen/ChatGPT-Archive` repository with Contents read/write access.
5. Put the token in `%APPDATA%\FLStudioAIProducer\config.json`. Never commit this file or send the token in chat.
6. Close FL Studio and run the installed `fl-mcp.exe onboard --install-midi` command (the installer prints its exact path). Follow the prompts. Upstream onboarding installs the FL controller and piano-roll scripts, configures the MIDI connection and starts the local HTTP MCP service.
7. Start FL Studio. Check the connection with `fl-mcp doctor` and `fl-mcp selftest`.
8. Launch `%APPDATA%\FLStudioAIProducer\Start-Agent.cmd`.

The upstream quick setup and requirements are documented in the [FL-MCP README](https://github.com/Rtur2003/FL-MCP#setup). The separate **Kitan AI Studio** Windows shell manages the local agent, shows connection/queue status and local logs, and launches the upstream FL-MCP interface with `fl-mcp app --native`. It does not duplicate FL-MCP's DAW-specific controls. Important distinction: the upstream installer can copy a controller script into older FL folders, but the current upstream README states FL Studio 2024+ / scripting API 33+ and documents live verification on FL Studio 2025. This does **not** establish compatibility with FL Studio 21.2.2 / API 30. Our bundled controller is an FL 21 compatibility fork: it removes the unavailable `json`/`os` imports, uses an embedded JSON codec and disables file transport so the bridge stays on MIDI. It also avoids API-v33 `useGlobalIndex` arguments in channel calls. The MCP server's broader API surface is still not verified on API 30. Until live checks confirm otherwise, use only `fl_status` and `fl_list`; treat edits and `selftest` as unverified.

## Updating the local agent

The bridge code runs from `%APPDATA%\\FLStudioAIProducer\\agent.py`; a GitHub commit alone does not update the installed copy. To install a reviewed bridge update without reinstalling FL-MCP or changing the GitHub token:

1. Stop the agent in Kitan AI Studio.
2. Download the current repository ZIP and extract it.
3. Run `update-agent.ps1` from the extracted repository folder.
4. Start the agent again in Kitan AI Studio.

The updater downloads only `bridge/agent.py`, checks that the expected approved-call functions are present, compiles it with the managed Python 3.12 interpreter, and makes a timestamped backup before replacing the installed file. It does not touch `config.json`, the FL-MCP package, the MIDI controller or the open FL project.

## Task format

Place a JSON file in `music-agent-queue/tasks/pending/` inside the private archive.

Read the current project/transport status:

```json
{
  "schema_version": 1,
  "task_id": "status-check-001",
  "operation": "mcp_call",
  "tool": "fl_status",
  "arguments": {
    "include": "summary"
  }
}
```

List the project's channels:

```json
{
  "schema_version": 1,
  "task_id": "list-channels-001",
  "operation": "mcp_call",
  "tool": "fl_list",
  "arguments": {
    "kind": "channels",
    "start": 0,
    "count": 50
  }
}
```

The agent writes results to `music-agent-queue/results/<task_id>.json` and removes the pending task only after the result has been published. A transient GitHub error while checking for a prior result leaves the pending task untouched for the next poll. The agent also takes a per-user process lock so launching the agent twice cannot make two local pollers execute the same task concurrently.

## Draft editing workflow

Remote edits are limited to FL-MCP's staged draft queue. The bridge currently permits these task operations:

- `draft_begin` — enable FL-MCP draft mode.
- `draft_review` — return FL-MCP's staged draft summary.
- `draft_call` — stage one constrained edit using only `fl_notes`, `fl_steps`, `fl_set` or `fl_param`.
- `draft_discard` — discard staged changes.
- `draft_end` — turn off FL-MCP draft mode using the fixed `fl_transport action=draft value=0` command; it does not apply or discard edits.
- `draft_apply` — apply the staged queue, but only after a one-time approval marker has been created locally on the Windows PC.

Example: stage a mixer level change (no project edit is applied yet):

```json
{
  "schema_version": 1,
  "task_id": "draft-mixer-01",
  "operation": "draft_call",
  "tool": "fl_set",
  "arguments": {
    "kind": "mixer",
    "index": 2,
    "volume": 0.65
  }
}
```

Then queue a review task:

```json
{
  "schema_version": 1,
  "task_id": "review-draft-01",
  "operation": "draft_review"
}
```

Review the returned staged summary in the result file and FL-MCP Studio. When you are satisfied, queue a separate `draft_apply` task with a unique ID, for example `apply-draft-01`. The bridge deliberately leaves this task in the pending folder until the local approval command is run:

```bat
%APPDATA%\\FLStudioAIProducer\\Approve-Draft.cmd apply-draft-01
```

The approval is one-use and expires after 30 minutes. The approval command fetches the exact pending `draft_apply` task and stores its SHA-256 hash locally; if the task contents change after approval, the approval no longer matches and Apply is blocked. FL-MCP applies the staged queue under its own undo checkpoint; its result reports the applied count and whether a rollback checkpoint was created. To discard instead, queue `draft_discard`.

The local approval command must be run on the Windows PC after reviewing the draft. It requires the local GitHub config/token so it can hash the exact pending task. A GitHub task alone cannot authorize Apply.

## Locally approved Playlist and audio operations

FL-MCP normally infers the project file from the FL window title, which contains only the filename, then searches FL's configured project folders. If two copies share a name or the intended copy is outside those folders, that can select the wrong file. The bridge therefore also accepts an explicit absolute `.flp` path for read-only inspection and locally approved Playlist edits. The path is validated as an absolute FL Studio project path; it is never interpreted as a command. For edits, FL-MCP still requires the matching project name in the open FL window and waits for the specified file to be saved before changing it, so a different same-named copy will fail its save check rather than being edited.

The bridge can inspect Playlist clips with a read-only call:

```json
{
  "schema_version": 1,
  "task_id": "list-playlist-clips-01",
  "operation": "mcp_call",
  "tool": "fl_produce",
  "arguments": {
    "action": "edit",
    "template": "D:\\\\OneDrive\\\\Desktop\\\\fl bot\\\\fllll\\\\Project_1\\\\Project_1.flp"
  }
}
```

To change the open project's audio or pattern clips, queue an `approved_call` using `fl_produce action=edit`. The plan is inline JSON and supports only `move`, `trim`, `split`, `mute`, `remove`, `copy` and `place`. Example (clip numbers must come from the latest listing):

```json
{
  "schema_version": 1,
  "task_id": "split-vocal-clip-01",
  "operation": "approved_call",
  "tool": "fl_produce",
  "arguments": {
    "action": "edit",
    "template": "D:\\\\OneDrive\\\\Desktop\\\\fl bot\\\\fllll\\\\Project_1\\\\Project_1.flp",
    "plan": "[{\\"op\\":\\"split\\",\\"clip\\":1,\\"at\\":8},{\\"op\\":\\"move\\",\\"clip\\":2,\\"at\\":12,\\"track\\":4}]"
  }
}
```

Before the task runs, approve its exact contents locally:

```bat
%APPDATA%\\FLStudioAIProducer\\Approve-Draft.cmd split-vocal-clip-01
```

The one-time approval expires after 30 minutes and is bound to the task hash. FL-MCP's Playlist editor creates a project backup, verifies the changed clips, then reloads the project; its result includes the backup and an undo/restore command. This operation cannot be staged in FL-MCP draft mode because the editor saves and reloads the project.

For offline vocal/sample chopping, `approved_call` also permits only `fl_audio action=chop`. It accepts an absolute local audio-file path and a bounded recipe; it writes a new WAV in FL-MCP's local chops export folder and does not overwrite the source. It does not upload audio to GitHub. The generated WAV can then be imported into FL Studio and arranged with Playlist clip edits.

The agent deliberately does not expose arbitrary `fl_call`, shell, PowerShell, filesystem operations, arbitrary plugin loading, or unrestricted FL-MCP tools.

## Safety boundary

- Read-only `mcp_call` tasks permit `fl_status`, `fl_list` and `fl_produce action=edit` without a plan (clip listing only).
- Draft edits are limited to `fl_notes`, `fl_steps`, `fl_set` and `fl_param`. The separate `draft_end` queue operation can only send the fixed command to turn draft mode off; it cannot apply or discard changes. Separate locally approved calls are limited to the validated Playlist clip editor, offline audio chop, and a narrow vocal-effects workflow: `fl_ui action=load` may load only Pitcher, Fruity Parametric EQ 2, Fruity Limiter, Fruity Reeverb 2 or Fruity Delay 3, only onto mixer Insert 1; `fl_mix action=chain` may apply only the `lead` chain on Insert 1. No general UI control, arbitrary plugin loading, arbitrary MCP calls, shell, PowerShell, Python or file-system commands are exposed. Plugin loading through the browser on FL Studio 21/API 30 remains a live-session compatibility check.
- `fl_notes` cannot remotely trigger immediate apply, clear the whole note queue or play a live preview.
- FL-MCP draft mode holds supported edits until Apply. Its apply operation creates one undo checkpoint and stops on the first failure, leaving remaining edits staged.
- Pending entries must match the exact `<queue_root>/tasks/pending/<task_id>.json` path. Task IDs, argument keys, list sizes and task/result byte sizes are bounded.
- The private GitHub queue is transport only; it is not an approval channel.
- FL-MCP's own draft/checkpoint/rollback behavior is relied upon; this bridge does not replace it.

## Credentials and privacy

The GitHub token is stored locally in the user's AppData folder, not in this repository. Use a fine-grained token scoped only to the private archive with Contents read/write access. The installer restricts the AppData folder ACL to the current Windows account and stops if that ACL cannot be applied. Revoke the token if the PC is shared or compromised. Do not upload complete projects or audio by default.

### FL Studio 21 mixer routing limits

On FL Studio 21 (MIDI controller API v30), mixer sends can be switched on/off, but send levels cannot be set or read with the controller API: `setRouteToLevel` and `getRouteToLevel` require API v36. The bridge rejects level writes on older versions before changing the route and reports unreadable levels as `null`. Routing uses the API-30 three-argument `setRouteTo` call followed by `afterRoutingChanged()`.

Draft edits are sent only after FL Studio confirms that draft mode was entered successfully. If draft-mode entry returns an MCP error, the edit call is not sent.

### Queue retry behavior

Every published task result includes the SHA-256 hash of the exact pending JSON. If publishing succeeded but deleting the pending file failed, the next poll recognizes the matching result and acknowledges the pending entry without repeating the FL Studio operation. A changed task body produces a different hash and is not mistaken for a completed task.

This closes the retry window after result publication. The controller also compares exact MIDI request bytes, not just short frame checksums, before treating a frame as a retry. It cannot provide exactly-once execution if the agent or PC crashes after FL Studio performs an edit but before the result is published; that gap is inherent because FL Studio edits and GitHub publication are not one transaction.

### FL Studio 21 transport compatibility findings

The selected upstream dependency is pinned to commit `fc76f5b6bb1c9c0f4cc1833585c585b909c1489a` (0.7.1). Its server-side `src/fl_mcp/bridge.py` and this repository's bundled controller use the same wire contract:

- Protocol `1`, controller revision `11`.
- Request/response channels `14/15` (MIDI channels 15/16 in FL's UI).
- CC framing `102/103/104/105` with the same modulo-127 Fletcher-style checksum.
- The server's maximum request is 16,384 bytes; the FL21 controller accepts up to 20,000 incoming bytes and caps a MIDI response at 8,192 bytes.

The controller fork deliberately disables file transport because FL Studio 21's embedded Python may not provide `json` or `os`, and some builds deny file reads as well as writes. Large reads must therefore be paginated; a response over the controller's 8 KiB limit is rejected rather than silently truncated.

A SysEx-only bridge (such as the separate Zierax implementation) is not wire-compatible with this CC server. Replacing only the controller would break the connection. A SysEx migration would require porting and testing both ends, including framing, request IDs, retries, checksums, and MIDI port behavior. It is not justified for the current setup unless CC transport proves insufficient in a live FL21 session.

**Do not update the upstream FL-MCP controller in isolation.** Re-running `fl-mcp onboard --install-midi`, `fl-mcp install`, or reinstalling/upgrading the pinned package can overwrite the FL21 compatibility fork with the upstream controller. After any such operation, rerun this repository's `bridge/Install-FLController.ps1` and reload the controller in FL Studio.

The API-30 static audit now includes a guard for `ui.toggleBrowserNode` (introduced in API v34). Browser navigation and focused-node caption lookup are available before API 30. The current controller test suite passes in CI, but this is still not a substitute for a live round-trip and operation-by-operation test on FL Studio 21.2.2.

### API 30 method-floor audit

The API 30 pass was checked against the FL Studio API stub signatures and the current Image-Line MIDI scripting manual, not just against whether a function name exists in newer examples.

Methods used by the bridge that were introduced after the early API baseline but are still available on API 30 include:

- `device.linkToLastTweaked`: API 21.
- Browser navigation and tab navigation: API 22.
- `patterns.isPatternDefault`: API 23.
- `channels.getChannelType`: API 19; channel plugin lookups use grouped indexes.
- `plugins.getPadInfo`: API 19; the API-26 global-index option is passed as `False`.

Other later additions such as `mixer.focusEditor` (API 25) and `ui.getStepEditMode` (API 28) are available on API 30 but are not required by the current core bridge operations. The following are deliberately unavailable on API 30 and must stay feature-detected or rejected before any mutation:

- `ui.toggleBrowserNode`: API 34.
- Built-in mixer EQ accessors/setters: API 35.
- Mixer send-level accessors/setters: API 36.
- `arrangement.selectionSet`: API 38; it is not used by the built-in bridge operations.

The new unit tests execute the API-34 Browser and API-35 EQ guards with minimal API-30-like module objects. They verify that the bridge returns a clear unsupported-version error rather than leaking an `AttributeError`. This remains a static/unit-test audit: only a live FL Studio 21.2.2 session can verify the embedded module surface and real host behavior.

References:
- Image-Line MIDI scripting manual: https://www.image-line.com/fl-studio-learning-content/fl-studio-online-manual/html/midi_scripting.htm
- FL Studio API stubs: https://github.com/IL-Group/FL-Studio-API-Stubs


### API 30 argument-signature audit

The follow-up call-site pass checked optional-argument positions as well as API introduction versions:

- Channel Rack operations use grouped channel indexes. Calls to `getGridBit`, `setGridBit`, `getCurrentStepParam`, and `setStepParameterByIndex` omit the API-v33 `useGlobalIndex` argument. `selectedChannel(..., indexGlobal=True)` is a separate, older option (API 5), and `channelCount(globalCount=True)` dates to API 3.
- `channels.getChannelVolume(index, mode)` accepts its second `mode` argument on API 30 (API 14); `False` returns normalized volume and `True` returns dB. The controller's two-argument reads are valid and do not pass the API-v33 `useGlobalIndex` option.
- Playlist mute uses `playlist.muteTrack(index, value)`. Its optional third `inGroup` argument was added in API 33, and the controller does not pass it.
- Plugin operations pass grouped indexes and `useGlobalIndex=False`. The optional plugin flag was introduced in API 26, so the four-/five-/six-argument plugin calls used here are valid on API 30. `getPadInfo` and `getName` are also old enough (API 19 and 13 respectively).
- `device.linkToLastTweaked(control, channel, globalLink, eventId)` is available since API 21. The follow-up `findEventID(controlId, flags)` call uses its documented two-argument form.
- Mixer polarity, channel-swap, and effect-slot enable operations use their explicit value argument; these methods are available since API 19. Mixer volume/pan setters use their API-1 signatures.
- `transport.setSongPos(position, SONGLENGTH_ABSTICKS)` uses the API-4 mode argument. `mixer.setCurrentTempo` is API 38 and is only called after a callable-feature check; API 30 falls back to `general.processRECEvent(REC_Tempo, ...)`.

No unsupported optional-argument position was found in these call sites. CI run 118 passed after the import allowlist change. The remaining uncertainty is host-specific behavior, which requires the user's FL Studio 21.2.2 session; a static signature match cannot establish that the MIDI controller is loaded or that a particular plugin behaves correctly.


### MIDI controller coexistence and retry handling

The FL21 controller consumes only its four reserved framing CC numbers (102–105) on the configured request/response channels. Other CC messages on those channels are left unhandled so FL Studio's normal MIDI mappings can receive them. A transient exception while settling a delayed mixer-mute write no longer clears the pending repair queue; the controller retries it on the next idle tick. The embedded JSON parser also rejects unescaped control characters inside strings, matching strict JSON syntax.


### Additional API 30 signature checks

The step-sequencer rollback path uses the API 1 signatures still valid in FL Studio 21: `channels.getCurrentStepParam(channel, step, parameter)` and `channels.setStepParameterByIndex(channel, pattern, step, parameter, value)`. It deliberately does not pass the `useGlobalIndex` argument introduced for several channel APIs in API 33. MIDI CC forwarding uses `device.forwardMIDICC(message, mode)`, available since API 7. Mixer peak reads pass the required channel mode (0 = left, 1 = right, 2 = maximum). These signatures are covered by static regression checks where practical.
