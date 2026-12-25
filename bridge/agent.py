"""GitHub task-queue bridge for the local FL-MCP service.

The bridge accepts declarative, read-only MCP calls only. It never executes
shell commands, Python supplied by GitHub, or mutating FL-MCP tools.
"""
from __future__ import annotations

import argparse
import asyncio
import base64
import json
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
# Keep this allowlist read-only. Add write tools only with a local approval flow.
ALLOWED_TOOLS = {"fl_status", "fl_list"}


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
    if "/" not in cfg["repository"]:
        raise SystemExit("repository must be owner/name.")
    queue_root = cfg.get("queue_root", "music-agent-queue").strip("/")
    if not re.fullmatch(r"[A-Za-z0-9._/-]{1,120}", queue_root) or ".." in queue_root.split("/"):
        raise SystemExit("queue_root contains an invalid path.")
    cfg["queue_root"] = queue_root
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


def encoded_path(path: str) -> str:
    return urllib.parse.quote(path, safe="/")


def safe_task_id(value: Any) -> str:
    task_id = str(value or "")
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

    raise ValueError("Unsupported read-only tool.")


async def call_local_tool(endpoint: str, tool_name: str, arguments: dict[str, Any]) -> dict[str, Any]:
    # Import the MCP SDK only when a task is actually run.
    from mcp import ClientSession
    from mcp.client.streamable_http import streamablehttp_client

    async with streamablehttp_client(endpoint) as (read_stream, write_stream, _):
        async with ClientSession(read_stream, write_stream) as session:
            await session.initialize()
            tools = await session.list_tools()
            available = {tool.name for tool in tools.tools}
            if tool_name not in available:
                raise RuntimeError(
                    f"FL-MCP server does not expose {tool_name}; available tools: "
                    + ", ".join(sorted(available))
                )
            result = await session.call_tool(tool_name, arguments=arguments)
            content = []
            for item in result.content:
                if getattr(item, "type", None) == "text":
                    content.append({"type": "text", "text": getattr(item, "text", "")})
                else:
                    content.append({"type": getattr(item, "type", "unknown")})
            return {"isError": bool(result.isError), "content": content}


async def run_task(task: dict[str, Any], endpoint: str) -> dict[str, Any]:
    task_id = safe_task_id(task.get("task_id"))
    if task.get("schema_version") != 1:
        raise ValueError("Unsupported schema_version.")
    if task.get("operation") != "mcp_call":
        raise ValueError("Only operation=mcp_call is supported.")
    tool = task.get("tool")
    arguments = validate_readonly_call(tool, task.get("arguments", {}))
    result = await call_local_tool(endpoint, tool, arguments)
    return {
        "schema_version": 1,
        "task_id": task_id,
        "status": "error" if result["isError"] else "completed",
        "tool": tool,
        "result": result,
    }


def publish_result(repo: str, branch: str, token: str, result_path: str, content: str) -> None:
    try:
        existing = github(
            "GET", f"/repos/{repo}/contents/{encoded_path(result_path)}?ref={branch}", token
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


def process_one(cfg: dict[str, Any], entry: dict[str, Any]) -> None:
    token, repo, branch = cfg["github_token"], cfg["repository"], cfg["branch"]
    name = entry.get("name", "")
    path = validate_pending_path(entry.get("path"), cfg["queue_root"], name)
    if entry.get("size", MAX_TASK_BYTES + 1) > MAX_TASK_BYTES:
        print(f"Skip oversized task: {name}")
        return
    raw = github("GET", f"/repos/{repo}/contents/{encoded_path(path)}?ref={branch}", token)
    task_bytes = base64.b64decode(raw["content"], validate=False)
    if len(task_bytes) > MAX_TASK_BYTES:
        print(f"Skip oversized task: {name}")
        return

    task_id = safe_task_id(Path(name).stem)
    try:
        task = json.loads(task_bytes.decode("utf-8"))
        if safe_task_id(task.get("task_id")) != task_id:
            raise ValueError("task_id must match the pending filename.")
        result = asyncio.run(
            run_task(task, cfg.get("mcp_endpoint", "http://127.0.0.1:8765/mcp"))
        )
        result_content = json.dumps(result, ensure_ascii=False, indent=2)
    except Exception as exc:
        result_content = json.dumps(
            {
                "schema_version": 1,
                "task_id": task_id,
                "status": "error",
                "error": str(exc)[:1500],
            },
            ensure_ascii=False,
            indent=2,
        )

    if len(result_content.encode("utf-8")) > MAX_RESULT_BYTES:
        result_content = json.dumps(
            {
                "schema_version": 1,
                "task_id": task_id,
                "status": "error",
                "error": "Result exceeded the 200 KB safety limit; narrow the request.",
            },
            ensure_ascii=False,
            indent=2,
        )

    queue_root = cfg["queue_root"]
    result_path = f"{queue_root}/results/{task_id}.json"
    publish_result(repo, branch, token, result_path, result_content)

    # Acknowledge only after the result is safely published.
    github(
        "DELETE",
        f"/repos/{repo}/contents/{encoded_path(path)}",
        token,
        {
            "message": f"bridge: acknowledge {task_id}",
            "sha": raw["sha"],
            "branch": branch,
        },
    )
    print(f"{task_id}: result published")


def main() -> None:
    parser = argparse.ArgumentParser(description="Poll GitHub for safe FL-MCP tasks.")
    parser.add_argument("--once", action="store_true", help="poll once and exit")
    parser.add_argument("--interval", type=int, default=20, help="poll interval in seconds")
    args = parser.parse_args()
    cfg = load_config()
    repo, branch, token = cfg["repository"], cfg["branch"], cfg["github_token"]
    metadata = github("GET", f"/repos/{repo}", token)
    if not metadata.get("private", False):
        raise SystemExit(
            "Safety stop: the task queue repository must be private. "
            "Use RazbitandUnichtoshen/ChatGPT-Archive."
        )
    print(f"FL Studio AI Producer bridge; repo={repo}; branch={branch}")
    while True:
        try:
            entries = github(
                "GET",
                f"/repos/{repo}/contents/{encoded_path(cfg['queue_root'])}/tasks/pending?ref={branch}",
                token,
            )
            if isinstance(entries, list):
                for entry in entries:
                    try:
                        process_one(cfg, entry)
                    except Exception as exc:
                        print(f"{entry.get('name', '?')}: {exc}", file=sys.stderr)
        except RuntimeError as exc:
            if " 404:" not in str(exc):
                print(exc, file=sys.stderr)
        if args.once:
            break
        time.sleep(max(5, args.interval))


if __name__ == "__main__":
    main()
