"""GitHub task-queue bridge for the local FL-MCP service.

Tasks are declarative JSON. This first prototype deliberately permits only
read-only fl_status calls. It never executes shell commands or repository code.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

from mcp import ClientSession
from mcp.client.streamable_http import streamablehttp_client

APP_DIR = Path(os.environ.get("APPDATA", str(Path.home()))) / "FLStudioAIProducer"
CONFIG_PATH = APP_DIR / "config.json"
API = "https://api.github.com"
MAX_TASK_BYTES = 32_000
ALLOWED_TOOLS = {"fl_status"}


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
    from urllib.parse import quote
    return quote(path, safe="/")


def safe_task_id(value: Any) -> str:
    task_id = str(value or "")
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,79}", task_id):
        raise ValueError("Invalid task_id.")
    return task_id


async def call_local_fl_status(endpoint: str) -> dict[str, Any]:
    async with streamablehttp_client(endpoint) as (read_stream, write_stream, _):
        async with ClientSession(read_stream, write_stream) as session:
            await session.initialize()
            tools = await session.list_tools()
            names = {tool.name for tool in tools.tools}
            if "fl_status" not in names:
                raise RuntimeError("The connected FL-MCP server does not expose fl_status.")
            result = await session.call_tool("fl_status", arguments={})
            return {
                "isError": bool(result.isError),
                "content": [
                    {"type": item.type, "text": getattr(item, "text", None)}
                    for item in result.content
                ],
            }


async def run_task(task: dict[str, Any], endpoint: str) -> dict[str, Any]:
    task_id = safe_task_id(task.get("task_id"))
    if task.get("schema_version") != 1:
        raise ValueError("Unsupported schema_version.")
    if task.get("operation") != "mcp_call":
        raise ValueError("Only operation=mcp_call is supported in this prototype.")
    tool = task.get("tool")
    if tool not in ALLOWED_TOOLS:
        raise ValueError(f"Tool is not allow-listed: {tool!r}.")
    if task.get("arguments", {}) != {}:
        raise ValueError("This read-only prototype accepts no tool arguments.")
    result = await call_local_fl_status(endpoint)
    return {
        "schema_version": 1,
        "task_id": task_id,
        "status": "completed",
        "tool": tool,
        "result": result,
    }


def process_one(cfg: dict[str, Any], entry: dict[str, Any]) -> None:
    token = cfg["github_token"]
    repo = cfg["repository"]
    branch = cfg["branch"]
    name = entry["name"]
    if not name.endswith(".json") or name.startswith("."):
        return
    if entry.get("size", MAX_TASK_BYTES + 1) > MAX_TASK_BYTES:
        print(f"Skip oversized task: {name}")
        return
    raw = github("GET", f"/repos/{repo}/contents/{encoded_path(entry['path'])}?ref={branch}", token)
    import base64
    task_bytes = base64.b64decode(raw["content"])
    if len(task_bytes) > MAX_TASK_BYTES:
        print(f"Skip oversized task: {name}")
        return
    task = json.loads(task_bytes.decode("utf-8"))
    task_id = safe_task_id(task.get("task_id"))
    queue_root = cfg.get("queue_root", "music-agent-queue")
    result_path = f"{queue_root}/results/{task_id}.json"
    try:
        result = asyncio.run(run_task(task, cfg.get("mcp_endpoint", "http://127.0.0.1:8765/mcp")))
        result_content = json.dumps(result, ensure_ascii=False, indent=2)
    except Exception as exc:
        result_content = json.dumps({
            "schema_version": 1, "task_id": task_id, "status": "error",
            "error": str(exc)[:1500],
        }, ensure_ascii=False, indent=2)

    # Publish result first. Delete the pending task only after the result exists.
    try:
        existing = github("GET", f"/repos/{repo}/contents/{encoded_path(result_path)}?ref={branch}", token)
        result_sha = existing["sha"]
    except RuntimeError as exc:
        if " 404:" not in str(exc):
            raise
        result_sha = None

    import base64
    payload = {
        "message": f"bridge: result for {task_id}",
        "content": base64.b64encode(result_content.encode("utf-8")).decode("ascii"),
        "branch": branch,
    }
    if result_sha:
        payload["sha"] = result_sha
    github("PUT", f"/repos/{repo}/contents/{encoded_path(result_path)}", token, payload)
    github("DELETE", f"/repos/{repo}/contents/{encoded_path(entry['path'])}", token, {
        "message": f"bridge: acknowledge {task_id}",
        "sha": raw["sha"],
        "branch": branch,
    })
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
            "Safety stop: this GitHub repository is public. Make it private before "
            "enabling the task bridge, so task descriptions and results are not exposed."
        )
    print(f"FL Studio AI Producer bridge; repo={repo}; branch={branch}")
    while True:
        try:
            entries = github(
                "GET", f"/repos/{repo}/contents/{cfg.get('queue_root', 'music-agent-queue')}/tasks/pending?ref={branch}", token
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
