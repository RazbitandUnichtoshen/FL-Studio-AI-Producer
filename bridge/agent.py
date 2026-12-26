"""GitHub task-queue bridge for the local FL-MCP service.

The bridge accepts declarative read-only calls, constrained draft edits, and narrowly
 allow-listed operations that require one-time local approval. It never executes shell
 commands or Python supplied by GitHub.
"""
from __future__ import annotations

import argparse
import asyncio
import base64
import hashlib
import json
import ntpath
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

APP_DIR = Path(os.environ.get("APPDATA", str(Path.home()))) / "FLStudioAIProducer"
CONFIG_PATH = APP_DIR / "config.json"
API = "https://api.github.com"
MAX_TASK_BYTES = 32_000
MAX_RESULT_BYTES = 200_000
# Read tools run immediately. Edit tools are permitted only inside FL-MCP draft mode.
ALLOWED_TOOLS = {"fl_status", "fl_list", "fl_produce"}
DRAFT_TOOLS = {"fl_notes", "fl_steps", "fl_set", "fl_param"}
APPROVED_TOOLS = {"fl_produce", "fl_audio", "fl_ui", "fl_mix"}
APPROVAL_TTL_SECONDS = 30 * 60
APPROVAL_DIR = APP_DIR / "approvals"


def acquire_agent_lock():
    """Keep two local agent processes from executing the same pending task concurrently."""
    APP_DIR.mkdir(parents=True, exist_ok=True)
    handle = (APP_DIR / "agent.lock").open("a+b")
    handle.seek(0, os.SEEK_END)
    if handle.tell() == 0:
        handle.write(b"x")
        handle.flush()
    handle.seek(0)
    try:
        if os.name == "nt":
            import msvcrt

            msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl

            fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    except (OSError, BlockingIOError):
        handle.close()
        raise SystemExit("Another FL Studio AI Producer agent is already running.")
    return handle


def load_config() -> dict[str, Any]:
    if not CONFIG_PATH.exists():
        raise SystemExit(
            f"Missing {CONFIG_PATH}. Copy config.example.json to this location "
            "and add your fine-grained GitHub token."
        )
    cfg = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
    required = ("github_token", "repository", "branch")
    if any(not cfg.get(k) for k in required):
        raise SystemExit("Config must contain github_token, repository and branch.")
    if not isinstance(cfg["repository"], str) or not re.fullmatch(
        r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", cfg["repository"]
    ):
        raise SystemExit("repository must be a valid owner/name.")
    if not isinstance(cfg["branch"], str) or not cfg["branch"] or len(cfg["branch"]) > 255:
        raise SystemExit("branch must be a non-empty Git branch name of at most 255 characters.")
    raw_queue_root = cfg.get("queue_root", "music-agent-queue")
    if not isinstance(raw_queue_root, str):
        raise SystemExit("queue_root must be a string.")
    queue_root = raw_queue_root.strip("/")
    if not re.fullmatch(r"[A-Za-z0-9._/-]{1,120}", queue_root) or ".." in queue_root.split("/"):
        raise SystemExit("queue_root contains an invalid path.")
    cfg["queue_root"] = queue_root
    if "allow_remote_powershell" in cfg and not isinstance(cfg["allow_remote_powershell"], bool):
        raise SystemExit("allow_remote_powershell must be a boolean.")
    cfg["allow_remote_powershell"] = cfg.get("allow_remote_powershell", False)
    return cfg


def github(method: str, path: str, token: str, body: dict | None = None) -> Any:
    data = None if body is None else json.dumps(body).encode("utf-8")
    req = urllib.request.Request(
        API + path,
        data=data,
        method=method,
        headers={
            "Accept": "application/vnd.github+json",
            "Authorization": f"Bearer {token}",
            "X-GitHub-Api-Version": "2022-11-28",
            "User-Agent": "FL-Studio-AI-Producer",
            **({"Content-Type": "application/json"} if data else {}),
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=25) as response:
            raw = response.read()
            return json.loads(raw) if raw else None
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", "replace")[:1000]
        raise RuntimeError(f"GitHub API {exc.code}: {detail}") from exc


def encoded_ref(branch: str) -> str:
    return urllib.parse.quote(branch, safe="")


def encoded_path(path: str) -> str:
    return urllib.parse.quote(path, safe="/")


def safe_task_id(value: Any) -> str:
    if not isinstance(value, str):
        raise ValueError("task_id must be a string.")
    task_id = value
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,79}", task_id):
        raise ValueError("Invalid task_id.")
    return task_id


def validate_pending_path(path: Any, queue_root: str, filename: str) -> str:
    """Accept only the exact pending-queue path returned for this task filename."""
    if not isinstance(path, str) or not isinstance(filename, str):
        raise ValueError("Pending entry must contain a path and filename.")
    if filename in ("", ".", "..") or "/" in filename or "\\" in filename:
        raise ValueError("Invalid pending task filename.")
    expected = f"{queue_root}/tasks/pending/{filename}"
    if path != expected:
        raise ValueError("Pending task path is outside the configured queue.")
    if not filename.endswith(".json") or filename.startswith("."):
        raise ValueError("Pending task filename must be a visible .json file.")
    safe_task_id(Path(filename).stem)
    return expected


def validate_draft_call(tool: Any, args: Any) -> dict[str, Any]:
    """Restrict remote edits to known FL-MCP tools and actual edit-shaped arguments."""
    if tool not in DRAFT_TOOLS:
        raise ValueError(f"Tool is not permitted in draft mode: {tool!r}.")
    if not isinstance(args, dict):
        raise ValueError("arguments must be a JSON object.")

    schemas = {
        "fl_notes": {"notes", "chords", "delete", "transform", "clear", "replace", "channel", "pattern", "read", "apply", "preview"},
        "fl_steps": {"channel", "on", "off", "clear", "pattern", "velocity", "pitch", "length", "grid", "swing"},
        "fl_set": {"kind", "index", "name", "color", "volume", "pan", "mute", "solo", "fx", "send", "level", "stereo", "arm", "select"},
        "fl_param": {"target", "index", "slot", "view", "find", "param", "value", "real", "settings", "preset", "start", "limit"},
    }
    unknown = set(args) - schemas[tool]
    if unknown:
        raise ValueError(f"{tool} received unsupported arguments: {', '.join(sorted(unknown))}.")

    if tool == "fl_notes":
        if args.get("apply") is True or args.get("clear") == "queue" or args.get("preview") is True:
            raise ValueError("fl_notes apply, queue clearing and live preview are not allowed from remote tasks.")
        if not any(k in args for k in ("notes", "chords", "delete", "transform")):
            raise ValueError("fl_notes draft call must contain notes, chords, delete or transform.")
        if "notes" in args and (not isinstance(args["notes"], list) or len(args["notes"]) > 5000):
            raise ValueError("notes must be a list of at most 5000 entries.")
    elif tool == "fl_steps":
        if "channel" not in args or not any(k in args for k in ("on", "off", "clear", "grid")):
            raise ValueError("fl_steps needs channel and at least one edit field.")
    elif tool == "fl_set":
        if not {"kind", "index"} <= set(args) or not any(
            k in args for k in ("name", "color", "volume", "pan", "mute", "solo", "fx", "send", "level", "stereo", "arm", "select")
        ):
            raise ValueError("fl_set needs kind, index and at least one property to change.")
    elif tool == "fl_param":
        if not {"target", "index"} <= set(args):
            raise ValueError("fl_param needs target and index.")
        writes = ("settings", "preset", "value", "real")
        if not any(k in args and args[k] is not None for k in writes):
            raise ValueError("fl_param draft call must set a parameter, settings or preset.")
    return args


def get_tool_input_schema(tool_info: Any) -> dict[str, Any]:
    """Read the tool schema across MCP SDK v1 (camelCase) and v2 (snake_case)."""
    schema = getattr(tool_info, "input_schema", None)
    if schema is None:
        schema = getattr(tool_info, "inputSchema", {})
    return schema if isinstance(schema, dict) else {}


def get_result_is_error(result: Any) -> bool:
    """Read the tool error flag across MCP SDK v1 and v2."""
    value = getattr(result, "is_error", None)
    if value is None:
        value = getattr(result, "isError", False)
    return bool(value)


def approval_path(task_id: str) -> Path:
    return APPROVAL_DIR / f"{safe_task_id(task_id)}.json"


def create_local_approval(task_id: str, task_hash: str) -> None:
    task_id = safe_task_id(task_id)
    APPROVAL_DIR.mkdir(parents=True, exist_ok=True)
    path = approval_path(task_id)
    # An expired marker must not permanently prevent a fresh approval.
    if path.exists():
        if local_approval_is_valid(task_id, task_hash):
            raise SystemExit("A valid approval marker already exists; start the agent to consume it first.")
        path.unlink(missing_ok=True)
    payload = json.dumps({"task_id": task_id, "task_hash": task_hash, "created_at": time.time()})
    try:
        with path.open("x", encoding="utf-8") as handle:
            handle.write(payload)
    except FileExistsError:
        raise SystemExit("An approval marker already exists; start the agent to consume it first.")
    print(f"Local approval created for task {task_id}. It expires in 30 minutes.")


def local_approval_is_valid(task_id: str, task_hash: str) -> bool:
    path = approval_path(task_id)
    if not path.is_file():
        return False
    try:
        marker = json.loads(path.read_text(encoding="utf-8"))
        return (
            marker.get("task_id") == task_id
            and marker.get("task_hash") == task_hash
            and isinstance(marker.get("created_at"), (int, float))
            and 0 <= time.time() - marker["created_at"] <= APPROVAL_TTL_SECONDS
        )
    except (OSError, ValueError, AttributeError):
        return False


def consume_local_approval(task_id: str, task_hash: str) -> None:
    if not local_approval_is_valid(task_id, task_hash):
        raise PermissionError("Local approval is invalid or expired; approve again on this PC.")
    approval_path(task_id).unlink(missing_ok=True)


def validate_project_template(value: Any) -> str:
    """Accept only an explicit absolute .flp path; never a relative path or a search expression."""
    if (
        not isinstance(value, str)
        or not value.strip()
        or len(value) > 2048
        or "\x00" in value
        or not (Path(value).is_absolute() or ntpath.isabs(value))
        or Path(value).suffix.lower() != ".flp"
    ):
        raise ValueError("template must be an absolute path to an existing .flp project.")
    return value


def validate_readonly_call(tool: Any, args: Any) -> dict[str, Any]:
    if tool not in ALLOWED_TOOLS:
        raise ValueError(f"Tool is not allow-listed: {tool!r}.")
    if not isinstance(args, dict):
        raise ValueError("arguments must be a JSON object.")

    if tool == "fl_status":
        allowed = {"probe", "log", "include"}
        if set(args) - allowed:
            raise ValueError("fl_status accepts only probe, log and include.")
        for key in ("probe", "log"):
            if key in args and not isinstance(args[key], bool):
                raise ValueError(f"{key} must be a boolean.")
        if "include" in args and (
            not isinstance(args["include"], str) or len(args["include"]) > 80
        ):
            raise ValueError("include must be a short string.")
        return args

    if tool == "fl_list":
        allowed = {"kind", "start", "count", "include_unused"}
        if set(args) - allowed:
            raise ValueError("fl_list received an unsupported argument.")
        if args.get("kind") not in {"channels", "mixer", "patterns", "playlist", "plugins"}:
            raise ValueError("fl_list kind must be channels, mixer, patterns, playlist or plugins.")
        for key, low, high in (("start", 0, 100_000), ("count", 1, 200)):
            if key in args and (
                isinstance(args[key], bool) or not isinstance(args[key], int)
                or not low <= args[key] <= high
            ):
                raise ValueError(f"{key} must be an integer from {low} to {high}.")
        if "include_unused" in args and not isinstance(args["include_unused"], bool):
            raise ValueError("include_unused must be a boolean.")
        return args

    if tool == "fl_produce":
        # Listing Playlist clips is read-only only when no edit plan is supplied.
        if set(args) - {"action", "template"} or args.get("action") != "edit":
            raise ValueError("Read-only fl_produce calls may only use action=edit, optionally with an explicit template path.")
        if "template" in args:
            args["template"] = validate_project_template(args["template"])
        return args

    raise ValueError("Unsupported read-only tool.")


def validate_approved_call(tool: Any, args: Any) -> dict[str, Any]:
    """Allow backed-up Playlist edits, offline chops, and narrowly scoped vocal FX setup."""
    if tool not in APPROVED_TOOLS:
        raise ValueError(f"Tool is not permitted for locally approved calls: {tool!r}.")
    if not isinstance(args, dict):
        raise ValueError("arguments must be a JSON object.")

    if tool == "fl_produce":
        if set(args) - {"action", "plan", "template"} or not {"action", "plan"} <= set(args) or args.get("action") != "edit":
            raise ValueError("Approved fl_produce calls may only edit Playlist clips with action=edit, a JSON plan and optional explicit template path.")
        if "template" in args:
            args["template"] = validate_project_template(args["template"])
        raw = args.get("plan")
        if not isinstance(raw, str) or len(raw) > 16_000 or raw.lstrip()[:1] not in ("[", "{"):
            raise ValueError("Playlist edit plan must be an inline JSON list of clip operations.")
        try:
            ops = json.loads(raw)
        except json.JSONDecodeError as exc:
            raise ValueError(f"Invalid Playlist edit JSON: {exc.msg}.") from None
        if isinstance(ops, dict):
            ops = [ops]
        if not isinstance(ops, list) or not ops or len(ops) > 100:
            raise ValueError("Playlist edit plan must contain 1 to 100 operations.")
        fields = {
            "move": {"clip", "at", "track"},
            "trim": {"clip", "start", "length"},
            "split": {"clip", "at"},
            "mute": {"clip", "on"},
            "remove": {"clip"},
            "copy": {"clip", "at", "track"},
            "place": {"pattern", "at", "length", "track"},
        }
        for number, op in enumerate(ops, 1):
            if not isinstance(op, dict) or not isinstance(op.get("op"), str) or op.get("op") not in fields:
                raise ValueError(f"Playlist operation {number} must be one of: {', '.join(fields)}.")
            if set(op) - (fields[op["op"]] | {"op"}):
                raise ValueError(f"Playlist operation {number} has unsupported fields.")
            if op["op"] in {"move", "trim", "split", "mute", "remove", "copy"}:
                clip = op.get("clip")
                if isinstance(clip, bool) or not isinstance(clip, int) or not 1 <= clip <= 1_000_000:
                    raise ValueError(f"Playlist operation {number} needs a positive clip number.")
            if op["op"] == "place":
                pattern = op.get("pattern")
                if isinstance(pattern, bool) or not isinstance(pattern, int) or not 0 <= pattern <= 999:
                    raise ValueError(f"Playlist operation {number} needs a valid pattern index.")
            if "track" in op and (
                isinstance(op["track"], bool) or not isinstance(op["track"], int) or not 1 <= op["track"] <= 500
            ):
                raise ValueError(f"Playlist operation {number} track must be 1 to 500.")
            if "on" in op and not isinstance(op["on"], bool):
                raise ValueError(f"Playlist operation {number} mute.on must be boolean.")
            for key in ("at", "start", "length"):
                if key in op:
                    value = op[key]
                    if isinstance(value, bool) or not isinstance(value, (int, float)) or not abs(value) <= 100_000:
                        raise ValueError(f"Playlist operation {number} {key} must be a finite number within 100000 beats.")
                    if key == "length" and value <= 0:
                        raise ValueError(f"Playlist operation {number} length must be positive.")
            if op["op"] == "trim" and "length" not in op:
                raise ValueError(f"Playlist operation {number} trim needs length.")
            if op["op"] in {"move", "split", "copy"} and "at" not in op:
                raise ValueError(f"Playlist operation {number} {op['op']} needs at.")
            if op["op"] == "place" and not {"at", "length", "track"} <= set(op):
                raise ValueError(f"Playlist operation {number} place needs at, length and track.")
        args["plan"] = json.dumps(ops, ensure_ascii=False, separators=(",", ":"))
        return args

    if tool == "fl_ui":
        if set(args) - {"action", "query", "index"} or args.get("action") != "load":
            raise ValueError("Approved fl_ui calls may only load one allow-listed stock effect.")
        allowed_plugins = {"Pitcher", "MAutoPitch", "Fruity Parametric EQ 2", "Fruity Limiter", "Fruity Reeverb 2", "Fruity Delay 3"}
        query = args.get("query")
        if not isinstance(query, str) or query not in allowed_plugins:
            raise ValueError("Only Pitcher, MAutoPitch, Fruity Parametric EQ 2, Fruity Limiter, Fruity Reeverb 2 and Fruity Delay 3 may be loaded remotely.")
        index = args.get("index")
        if isinstance(index, bool) or not isinstance(index, int) or index != 1:
            raise ValueError("Vocal effects may only be loaded onto mixer Insert 1.")
        return args

    if tool == "fl_mix":
        if set(args) - {"action", "track", "role", "apply"}:
            raise ValueError("Approved fl_mix calls accept only action, track, role and apply.")
        track = args.get("track")
        if args.get("action") != "chain" or isinstance(track, bool) or track != 1 or args.get("role") != "lead" or args.get("apply") is not True:
            raise ValueError("Approved fl_mix calls may only apply the lead chain to mixer Insert 1.")
        return args

    allowed = {"action", "path", "ops", "bpm"}
    if set(args) - allowed or args.get("action") != "chop":
        raise ValueError("Approved fl_audio calls may only use action=chop with path, ops and optional bpm.")
    path = args.get("path")
    if not isinstance(path, str) or not path.strip() or len(path) > 2048:
        raise ValueError("fl_audio chop needs a local audio file path.")
    source = Path(path).expanduser()
    if not (source.is_absolute() or ntpath.isabs(path)) or source.suffix.lower() not in {".wav", ".mp3", ".flac", ".ogg", ".aiff", ".aif"}:
        raise ValueError("Audio chop path must be an absolute path to a supported audio file.")
    recipe = args.get("ops")
    if not isinstance(recipe, str) or not recipe.strip() or len(recipe) > 4000:
        raise ValueError("Audio chop needs a recipe of at most 4000 characters.")
    if "bpm" in args:
        bpm = args["bpm"]
        if isinstance(bpm, bool) or not isinstance(bpm, (int, float)) or not 40 <= bpm <= 220:
            raise ValueError("Audio chop BPM must be between 40 and 220.")
    return args


async def call_local_tool(
    endpoint: str, tool_name: str, arguments: dict[str, Any], *, draft_only: bool = False
) -> dict[str, Any]:
    # Import the MCP SDK only when a task is actually run.
    from mcp import ClientSession
    try:
        from mcp.client.streamable_http import streamable_http_client
    except ImportError:
        # Compatibility with older MCP Python SDK releases.
        from mcp.client.streamable_http import streamablehttp_client as streamable_http_client

    async with streamable_http_client(url=endpoint) as (read_stream, write_stream):
        async with ClientSession(read_stream, write_stream) as session:
            await session.initialize()
            tools = await session.list_tools()
            available = {tool.name: tool for tool in tools.tools}
            if tool_name not in available:
                raise RuntimeError(
                    f"FL-MCP server does not expose {tool_name}; available tools: "
                    + ", ".join(sorted(available))
                )
            if draft_only:
                schema = get_tool_input_schema(available[tool_name])
                properties = schema.get("properties", {})
                required = schema.get("required", [])
                if set(arguments) - set(properties):
                    raise ValueError("Arguments do not match the local FL-MCP tool schema.")
                if set(required) - set(arguments):
                    raise ValueError("Required FL-MCP tool arguments are missing.")
            result = await session.call_tool(tool_name, arguments=arguments)
            content = []
            for item in result.content:
                if getattr(item, "type", None) == "text":
                    content.append({"type": "text", "text": getattr(item, "text", "")})
                else:
                    content.append({"type": getattr(item, "type", "unknown")})
            return {"isError": get_result_is_error(result), "content": content}


async def run_task(
    task: dict[str, Any], endpoint: str, *, approval_required: bool = True, approval_hash: str = "",
    remote_powershell_enabled: bool = False, github_token: str = ""
) -> dict[str, Any]:
    task_id = safe_task_id(task.get("task_id"))
    version = task.get("schema_version")
    if isinstance(version, bool) or version != 1:
        raise ValueError("Unsupported schema_version.")
    operation = task.get("operation")

    if operation == "powershell":
        if not remote_powershell_enabled:
            raise PermissionError(
                "Remote PowerShell is disabled on this PC. Enable it in Kitan AI Studio first."
            )
        if set(task) - {"schema_version", "task_id", "operation", "script", "timeout_seconds"}:
            raise ValueError("powershell accepts only task_id, schema_version, operation, script and timeout_seconds.")
        try:
            from .windows_control import run_powershell_script
        except ImportError:
            from windows_control import run_powershell_script

        ps_result = run_powershell_script(
            task.get("script"), task.get("timeout_seconds", 45), github_token
        )
        tool = "powershell"
        result = {
            "isError": ps_result.get("exit_code") not in (0,) or ps_result.get("timed_out", False),
            "exit_code": ps_result.get("exit_code"),
            "timed_out": ps_result.get("timed_out", False),
            "content": [{"type": "text", "text": ps_result.get("output", "")}],
        }
    elif operation == "windows_action":
        try:
            from .windows_control import run_windows_action
        except ImportError:
            from windows_control import run_windows_action

        if set(task) - {"schema_version", "task_id", "operation", "action"}:
            raise ValueError("windows_action accepts only task_id, schema_version, operation and action.")
        result = run_windows_action(task.get("action"))
        tool = "windows_action"
        result = {"isError": result.get("exit_code") not in (0, None), "content": [
            {"type": "text", "text": result.get("output", "")}
        ], "exit_code": result.get("exit_code")}
    elif operation == "ui_action":
        try:
            from .windows_control import run_windows_action
        except ImportError:
            from windows_control import run_windows_action

        if set(task) - {"schema_version", "task_id", "operation", "button"}:
            raise ValueError("ui_action accepts only task_id, schema_version, operation and button.")
        buttons = {
            "check_windows": "system_status",
            "check_flstudio": "flstudio_process",
            "get_agent_logs": "agent_logs",
            "python_version": "python_version",
            "open_app_folder": "open_app_folder",
            "open_audio_exports": "open_audio_exports",
            "open_flmcp_studio": "open_flmcp_studio",
        }
        button = task.get("button")
        if button not in buttons:
            raise ValueError("Unsupported UI button. Allowed: " + ", ".join(sorted(buttons)))
        action_result = run_windows_action(buttons[button])
        tool = f"ui_button:{button}"
        result = {
            "isError": action_result.get("exit_code") not in (0, None),
            "content": [{"type": "text", "text": action_result.get("output", "")}],
            "exit_code": action_result.get("exit_code"),
        }
    elif operation == "mcp_call":
        tool = task.get("tool")
        arguments = validate_readonly_call(tool, task.get("arguments", {}))
        result = await call_local_tool(endpoint, tool, arguments)
    elif operation == "audio_export":
        if set(task) - {"schema_version", "task_id", "operation"}:
            raise ValueError("audio_export accepts only task_id, schema_version and operation.")
        # Render the last saved FLP into a task-specific folder. No project edits are made.
        export_dir = APP_DIR / "audio_exports" / task_id
        export_dir.mkdir(parents=True, exist_ok=True)
        tool = "fl_audio"
        result = await call_local_tool(
            endpoint,
            tool,
            {
                "action": "render",
                "fmt": "wav",
                "split_mixer": True,
                "out_dir": str(export_dir),
            },
        )
        export_notes = [f"Export folder: {export_dir}"]
        if not result.get("isError"):
            import zipfile

            audio_files = sorted(export_dir.rglob("*.wav"))
            if audio_files:
                archive = export_dir.parent / f"{task_id}.zip"
                with zipfile.ZipFile(archive, "w", compression=zipfile.ZIP_DEFLATED) as bundle:
                    for audio_file in audio_files:
                        bundle.write(audio_file, audio_file.relative_to(export_dir))
                export_notes.extend([
                    f"Prepared archive: {archive}",
                    f"Exported WAV stems: {len(audio_files)}",
                ])
            else:
                export_notes.append("No WAV stems were found; inspect the FL-MCP render result.")
        result["content"] = list(result.get("content", [])) + [
            {"type": "text", "text": note} for note in export_notes
        ]
    elif operation in {"draft_begin", "draft_review", "draft_discard", "draft_end"}:
        action = {
            "draft_begin": {"action": "draft", "value": 1},
            "draft_review": {"action": "draft"},
            "draft_discard": {"action": "discard"},
            "draft_end": {"action": "draft", "value": 0},
        }[operation]
        result = await call_local_tool(endpoint, "fl_transport", action)
        tool = "fl_transport"
    elif operation == "draft_call":
        tool = task.get("tool")
        arguments = validate_draft_call(tool, task.get("arguments", {}))
        draft_result = await call_local_tool(endpoint, "fl_transport", {"action": "draft", "value": 1})
        if draft_result.get("isError"):
            raise RuntimeError("FL Studio refused draft mode; the edit command was not sent.")
        result = await call_local_tool(endpoint, tool, arguments, draft_only=True)
    elif operation == "draft_apply":
        if approval_required:
            consume_local_approval(task_id, approval_hash)
        result = await call_local_tool(endpoint, "fl_transport", {"action": "apply"})
        tool = "fl_transport"
    elif operation == "approved_call":
        if set(task) - {"schema_version", "task_id", "operation", "tool", "arguments"}:
            raise ValueError("approved_call accepts only task_id, schema_version, operation, tool and arguments.")
        tool = task.get("tool")
        arguments = validate_approved_call(tool, task.get("arguments", {}))
        if approval_required:
            consume_local_approval(task_id, approval_hash)
        result = await call_local_tool(endpoint, tool, arguments)
    else:
        raise ValueError("Unsupported operation. Use ui_action, windows_action, mcp_call, approved_call, draft_begin, draft_review, draft_call, draft_discard, draft_end or draft_apply.")

    return {
        "schema_version": 1,
        "task_id": task_id,
        "status": "error" if result["isError"] else "completed",
        "operation": operation,
        "tool": tool,
        "result": result,
    }


def existing_result_matches(repo: str, branch: str, token: str, result_path: str, task_hash: str) -> bool:
    """Return true only when a published result proves this exact task already ran."""
    try:
        existing = github(
            "GET", f"/repos/{repo}/contents/{encoded_path(result_path)}?ref={encoded_ref(branch)}", token
        )
    except RuntimeError as exc:
        if " 404:" in str(exc):
            return False
        raise
    try:
        content = base64.b64decode(existing["content"], validate=False)
        result = json.loads(content.decode("utf-8"))
    except (KeyError, ValueError, UnicodeDecodeError, TypeError):
        return False
    return isinstance(result, dict) and result.get("task_hash") == task_hash

def publish_result(repo: str, branch: str, token: str, result_path: str, content: str) -> None:
    try:
        existing = github(
            "GET", f"/repos/{repo}/contents/{encoded_path(result_path)}?ref={encoded_ref(branch)}", token
        )
        result_sha = existing["sha"]
    except RuntimeError as exc:
        if " 404:" not in str(exc):
            raise
        result_sha = None

    payload = {
        "message": f"bridge: result for {Path(result_path).stem}",
        "content": base64.b64encode(content.encode("utf-8")).decode("ascii"),
        "branch": branch,
    }
    if result_sha:
        payload["sha"] = result_sha
    github("PUT", f"/repos/{repo}/contents/{encoded_path(result_path)}", token, payload)


def explain_error(error: BaseException, depth: int = 0) -> str:
    prefix = "  " * depth
    lines = [f"{prefix}{type(error).__name__}: {error}"]
    nested = getattr(error, "exceptions", None)
    if nested:
        for child in nested:
            lines.append(explain_error(child, depth + 1))
    cause = getattr(error, "__cause__", None)
    if cause and not nested:
        lines.append(explain_error(cause, depth + 1))
    return "\\n".join(lines)


def error_result_content(task_id: str, task_hash: str, exc: BaseException) -> str:
    return json.dumps(
        {
            "schema_version": 1,
            "task_id": task_id,
            "task_hash": task_hash,
            "status": "error",
            "error": explain_error(exc)[:5000],
        },
        ensure_ascii=False,
        indent=2,
    )


def acknowledge_pending(repo: str, branch: str, token: str, path: str, sha: str, task_id: str) -> None:
    github(
        "DELETE",
        f"/repos/{repo}/contents/{encoded_path(path)}",
        token,
        {
            "message": f"bridge: acknowledge {task_id}",
            "sha": sha,
            "branch": branch,
        },
    )


def process_one(cfg: dict[str, Any], entry: dict[str, Any]) -> None:
    token, repo, branch = cfg["github_token"], cfg["repository"], cfg["branch"]
    name = entry.get("name", "")
    path = validate_pending_path(entry.get("path"), cfg["queue_root"], name)
    if entry.get("size", MAX_TASK_BYTES + 1) > MAX_TASK_BYTES:
        print(f"Skip oversized task: {name}")
        return
    raw = github("GET", f"/repos/{repo}/contents/{encoded_path(path)}?ref={encoded_ref(branch)}", token)
    task_bytes = base64.b64decode(raw["content"], validate=False)
    if len(task_bytes) > MAX_TASK_BYTES:
        print(f"Skip oversized task: {name}")
        return

    task_id = safe_task_id(Path(name).stem)
    task_hash = hashlib.sha256(task_bytes).hexdigest()
    result_path = f"{cfg['queue_root']}/results/{task_id}.json"

    # Invalid task documents are terminal input errors and get a result for the user.
    try:
        task = json.loads(task_bytes.decode("utf-8"))
        if safe_task_id(task.get("task_id")) != task_id:
            raise ValueError("task_id must match the pending filename.")
    except Exception as exc:
        result_content = error_result_content(task_id, task_hash, exc)
    else:
        # This GitHub read happens before execution. If GitHub is temporarily unavailable,
        # let the exception reach the poll loop and leave the pending task untouched.
        if existing_result_matches(repo, branch, token, result_path, task_hash):
            acknowledge_pending(repo, branch, token, path, raw["sha"], task_id)
            print(f"{task_id}: already completed; pending entry acknowledged without re-running")
            return

        try:
            if task.get("operation") in {"draft_apply", "approved_call"} and not local_approval_is_valid(task_id, task_hash):
                print(f"{task_id}: waiting for local approval; task remains pending")
                return
            result = asyncio.run(
                run_task(
                    task,
                    cfg.get("mcp_endpoint", "http://127.0.0.1:8765/mcp"),
                    approval_required=True,
                    approval_hash=task_hash,
                    remote_powershell_enabled=cfg.get("allow_remote_powershell", False),
                    github_token=token,
                )
            )
            result["task_hash"] = task_hash
            result_content = json.dumps(result, ensure_ascii=False, indent=2)
        except Exception as exc:
            result_content = error_result_content(task_id, task_hash, exc)

    if len(result_content.encode("utf-8")) > MAX_RESULT_BYTES:
        result_content = json.dumps(
            {
                "schema_version": 1,
                "task_id": task_id,
                "task_hash": task_hash,
                "status": "error",
                "error": "Result exceeded the 200 KB safety limit; narrow the request.",
            },
            ensure_ascii=False,
            indent=2,
        )

    publish_result(repo, branch, token, result_path, result_content)

    # Acknowledge only after the result is safely published.
    acknowledge_pending(repo, branch, token, path, raw["sha"], task_id)
    print(f"{task_id}: result published")


def main() -> None:
    parser = argparse.ArgumentParser(description="Poll GitHub for safe FL-MCP tasks.")
    parser.add_argument("--once", action="store_true", help="poll once and exit")
    parser.add_argument("--interval", type=int, default=20, help="poll interval in seconds")
    parser.add_argument("--approve", metavar="TASK_ID", help="create a one-time local approval for a draft_apply or approved_call task")
    args = parser.parse_args()
    cfg = load_config()
    repo, branch, token = cfg["repository"], cfg["branch"], cfg["github_token"]
    metadata = github("GET", f"/repos/{repo}", token)
    if not metadata.get("private", False):
        raise SystemExit(
            "Safety stop: the task queue repository must be private. "
            "Use RazbitandUnichtoshen/ChatGPT-Archive."
        )
    if args.approve:
        task_id = safe_task_id(args.approve)
        pending_path = f"{cfg['queue_root']}/tasks/pending/{task_id}.json"
        raw = github("GET", f"/repos/{repo}/contents/{encoded_path(pending_path)}?ref={encoded_ref(branch)}", token)
        task_bytes = base64.b64decode(raw["content"], validate=False)
        if len(task_bytes) > MAX_TASK_BYTES:
            raise SystemExit("Refusing to approve an oversized task.")
        task = json.loads(task_bytes.decode("utf-8"))
        if task.get("task_id") != task_id or task.get("operation") not in {"draft_apply", "approved_call"}:
            raise SystemExit("The pending task does not match this ID or is not a locally approvable task.")
        if task.get("operation") == "approved_call":
            validate_approved_call(task.get("tool"), task.get("arguments", {}))
        create_local_approval(task_id, hashlib.sha256(task_bytes).hexdigest())
        return
    print(f"FL Studio AI Producer bridge; repo={repo}; branch={branch}")
    agent_lock = acquire_agent_lock()  # keep the handle alive for the lifetime of the poller
    while True:
        try:
            entries = github(
                "GET",
                f"/repos/{repo}/contents/{encoded_path(cfg['queue_root'])}/tasks/pending?ref={encoded_ref(branch)}",
                token,
            )
            if isinstance(entries, list):
                for entry in entries:
                    name = entry.get("name", "")
                    # GitHub contents directories may contain .gitkeep and other
                    # placeholders; they are not task files and should be ignored.
                    if not isinstance(name, str) or name.startswith(".") or not name.endswith(".json"):
                        continue
                    try:
                        process_one(cfg, entry)
                    except Exception as exc:
                        print(f"{name}: {exc}", file=sys.stderr)
        except RuntimeError as exc:
            if " 404:" not in str(exc):
                print(exc, file=sys.stderr)
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            print(f"Temporary network error; will retry: {exc}", file=sys.stderr)
        if args.once:
            break
        time.sleep(max(5, args.interval))


if __name__ == "__main__":
    main()
