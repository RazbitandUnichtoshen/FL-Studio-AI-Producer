import base64
import json
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from bridge.agent import (
    create_local_approval,
    get_result_is_error,
    get_tool_input_schema,
    local_approval_is_valid,
    safe_task_id,
    validate_approved_call,
    validate_draft_call,
    validate_pending_path,
    validate_readonly_call,
)


class TaskValidationTests(unittest.TestCase):
    def test_mcp_sdk_schema_field_names(self):
        schema = {"type": "object", "properties": {"notes": {"type": "array"}}}
        self.assertEqual(get_tool_input_schema(SimpleNamespace(input_schema=schema)), schema)
        self.assertEqual(get_tool_input_schema(SimpleNamespace(inputSchema=schema)), schema)

    def test_mcp_sdk_error_field_names(self):
        self.assertTrue(get_result_is_error(SimpleNamespace(is_error=True)))
        self.assertTrue(get_result_is_error(SimpleNamespace(isError=True)))
        self.assertFalse(get_result_is_error(SimpleNamespace(is_error=False)))
        self.assertFalse(get_result_is_error(SimpleNamespace()))

    def test_task_ids_must_be_strings(self):
        for value in (None, 1, True, ["job-01"]):
            with self.subTest(value=value):
                with self.assertRaises(ValueError):
                    safe_task_id(value)

    def test_installer_uses_valid_icacls_permissions_and_fails_closed(self):
        installer = Path(__file__).parents[1] / "install-windows.ps1"
        source = installer.read_text(encoding="utf-8")
        self.assertIn('"$($Identity):F"', source)
        self.assertIn('"$($Identity):(OI)(CI)F"', source)
        self.assertNotIn('"$($Identity):(F)"', source)
        self.assertIn("if ($LASTEXITCODE -ne 0)", source)
        self.assertIn("The GitHub token may be exposed", source)

    def test_agent_checks_private_repository_before_approval_or_polling(self):
        from bridge.agent import main
        source = Path(__import__("bridge.agent", fromlist=["main"]).__file__).read_text(encoding="utf-8")
        metadata_check = source.index('metadata = github("GET", f"/repos/{repo}", token)')
        approval_branch = source.index("if args.approve:")
        self.assertLess(metadata_check, approval_branch)
        self.assertIn('if not metadata.get("private", False):', source)

    def test_all_github_content_refs_use_encoded_branch(self):
        source = Path(__import__("bridge.agent", fromlist=["main"]).__file__).read_text(encoding="utf-8")
        self.assertNotIn("?ref={branch}", source)
        self.assertGreaterEqual(source.count("?ref={encoded_ref(branch)}"), 5)

    def test_branch_names_are_url_encoded(self):
        from bridge.agent import encoded_ref

        self.assertEqual(encoded_ref("main"), "main")
        self.assertEqual(encoded_ref("feature/music-agent"), "feature%2Fmusic-agent")
        self.assertEqual(encoded_ref("branch&other=1"), "branch%26other%3D1")

    def test_accepts_safe_task_id(self):
        self.assertEqual(safe_task_id("list-channels_01"), "list-channels_01")

    def test_rejects_path_traversal_and_invalid_ids(self):
        for value in ("../secret", "a/b", "", ".hidden", "a" * 81):
            with self.subTest(value=value):
                with self.assertRaises(ValueError):
                    safe_task_id(value)

    def test_pending_path_must_match_exact_queue_location(self):
        self.assertEqual(
            validate_pending_path(
                "music-agent-queue/tasks/pending/job-01.json",
                "music-agent-queue",
                "job-01.json",
            ),
            "music-agent-queue/tasks/pending/job-01.json",
        )
        for path in (
            "music-agent-queue/tasks/pending/../job-01.json",
            "music-agent-queue/tasks/other/job-01.json",
            "another-repo/job-01.json",
        ):
            with self.subTest(path=path):
                with self.assertRaises(ValueError):
                    validate_pending_path(path, "music-agent-queue", "job-01.json")

    def test_status_accepts_only_read_arguments(self):
        self.assertEqual(
            validate_readonly_call("fl_status", {"include": "summary", "log": True}),
            {"include": "summary", "log": True},
        )
        with self.assertRaises(ValueError):
            validate_readonly_call("fl_status", {"command": "anything"})

    def test_list_requires_a_supported_kind(self):
        self.assertEqual(
            validate_readonly_call("fl_list", {"kind": "channels", "count": 20}),
            {"kind": "channels", "count": 20},
        )
        with self.assertRaises(ValueError):
            validate_readonly_call("fl_list", {"kind": "unknown"})

    def test_list_bounds_numeric_arguments(self):
        for args in (
            {"kind": "channels", "start": -1},
            {"kind": "channels", "count": 201},
            {"kind": "channels", "count": True},
        ):
            with self.subTest(args=args):
                with self.assertRaises(ValueError):
                    validate_readonly_call("fl_list", args)

    def test_draft_notes_requires_actual_edits(self):
        self.assertEqual(
            validate_draft_call("fl_notes", {"notes": [[60, 0, 1, 100]]}),
            {"notes": [[60, 0, 1, 100]]},
        )
        with self.assertRaises(ValueError):
            validate_draft_call("fl_notes", {"read": True})
        with self.assertRaises(ValueError):
            validate_draft_call("fl_notes", {"notes": [[60, 0, 1, 100]], "apply": True})
        with self.assertRaises(ValueError):
            validate_draft_call("fl_notes", {"notes": [], "clear": "queue"})

    def test_draft_tools_are_narrowly_allowlisted(self):
        self.assertEqual(
            validate_draft_call("fl_set", {"kind": "mixer", "index": 2, "volume": 0.5}),
            {"kind": "mixer", "index": 2, "volume": 0.5},
        )
        with self.assertRaises(ValueError):
            validate_draft_call("fl_transport", {"action": "play"})
        with self.assertRaises(ValueError):
            validate_draft_call("fl_set", {"kind": "mixer", "index": 2, "shell": "no"})

    def test_mutating_tools_are_not_allowlisted(self):
        for tool in ("fl_set", "fl_notes", "fl_transport", "fl_call", "fl_desk"):
            with self.subTest(tool=tool):
                with self.assertRaises(ValueError):
                    validate_readonly_call(tool, {})

    def test_expired_approval_marker_can_be_renewed_and_is_content_bound(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            approval_dir = Path(temp_dir)
            marker = approval_dir / "task-01.json"
            marker.write_text(
                json.dumps({"task_id": "task-01", "created_at": time.time() - 7200}),
                encoding="utf-8",
            )
            with patch("bridge.agent.APPROVAL_DIR", approval_dir):
                create_local_approval("task-01", "abc123")
                self.assertTrue(local_approval_is_valid("task-01", "abc123"))
                self.assertFalse(local_approval_is_valid("task-01", "changed-payload"))

class DraftExecutionTests(unittest.IsolatedAsyncioTestCase):
    async def test_draft_call_stops_if_draft_mode_cannot_be_enabled(self):
        from unittest.mock import AsyncMock, patch
        from bridge.agent import run_task

        failed_begin = {"isError": True, "content": [{"type": "text", "text": "draft mode unavailable"}]}
        with patch("bridge.agent.call_local_tool", new=AsyncMock(return_value=failed_begin)) as call:
            with self.assertRaisesRegex(RuntimeError, "edit command was not sent"):
                await run_task(
                    {
                        "task_id": "draft-01",
                        "schema_version": 1,
                        "operation": "draft_call",
                        "tool": "fl_notes",
                        "arguments": {"notes": [[60, 0, 1, 100]]},
                    },
                    "http://127.0.0.1:8765/mcp",
                )
        self.assertEqual(call.await_count, 1)
        self.assertEqual(call.await_args.args[1], "fl_transport")

    async def test_draft_call_sends_edit_only_after_successful_draft_mode(self):
        from unittest.mock import AsyncMock, patch
        from bridge.agent import run_task

        begin = {"isError": False, "content": []}
        edit = {"isError": False, "content": [{"type": "text", "text": "draft created"}]}
        with patch("bridge.agent.call_local_tool", new=AsyncMock(side_effect=[begin, edit])) as invoke:
            result = await run_task(
                {
                    "task_id": "draft-02",
                    "schema_version": 1,
                    "operation": "draft_call",
                    "tool": "fl_notes",
                    "arguments": {"notes": [[60, 0, 1, 100]]},
                },
                "http://127.0.0.1:8765/mcp",
            )
        self.assertEqual(result["status"], "completed")
        self.assertEqual(invoke.await_count, 2)
        self.assertEqual(invoke.await_args_list[1].args[1], "fl_notes")
class AudioExportTests(unittest.IsolatedAsyncioTestCase):
    async def test_audio_export_uses_fixed_split_mixer_wav_arguments(self):
        from unittest.mock import AsyncMock, patch
        from bridge.agent import run_task

        with tempfile.TemporaryDirectory() as temp_dir:
            with patch("bridge.agent.APP_DIR", Path(temp_dir)):
                async def fake_render(endpoint, tool, arguments):
                    output = Path(arguments["out_dir"])
                    (output / "Insert 1.wav").write_bytes(b"fake wav")
                    return {"isError": False, "content": [{"type": "text", "text": "render complete"}]}

                with patch("bridge.agent.call_local_tool", new=AsyncMock(side_effect=fake_render)) as call:
                    result = await run_task({
                        "task_id": "audio-job-01",
                        "schema_version": 1,
                        "operation": "audio_export",
                    }, "http://127.0.0.1:8765/mcp")
                self.assertEqual(result["status"], "completed")
                self.assertEqual(call.await_args.args[1], "fl_audio")
                self.assertEqual(call.await_args.args[2]["action"], "render")
                self.assertEqual(call.await_args.args[2]["fmt"], "wav")
                self.assertIs(call.await_args.args[2]["split_mixer"], True)
                self.assertEqual(Path(call.await_args.args[2]["out_dir"]).parts[-2:], ("audio_exports", "audio-job-01"))
                archive = Path(temp_dir) / "audio_exports" / "audio-job-01.zip"
                self.assertTrue(archive.is_file())
                import zipfile
                with zipfile.ZipFile(archive) as bundle:
                    self.assertEqual(bundle.namelist(), ["Insert 1.wav"])

    async def test_audio_export_folder_ui_button_is_allowlisted(self):
        from unittest.mock import patch
        from bridge.agent import run_task

        with patch("bridge.windows_control.run_windows_action", return_value={
            "exit_code": 0, "output": "folder opened",
        }) as action:
            result = await run_task({
                "task_id": "ui-audio-folder",
                "schema_version": 1,
                "operation": "ui_action",
                "button": "open_audio_exports",
            }, "http://127.0.0.1:8765/mcp")
        self.assertEqual(result["status"], "completed")
        action.assert_called_once_with("open_audio_exports")

    async def test_audio_export_rejects_user_supplied_paths_or_options(self):
        from bridge.agent import run_task

        with self.assertRaisesRegex(ValueError, "audio_export accepts only"):
            await run_task({
                "task_id": "audio-job-02",
                "schema_version": 1,
                "operation": "audio_export",
                "out_dir": "C:\\",
            }, "http://127.0.0.1:8765/mcp")


class PublishedResultIdempotencyTests(unittest.TestCase):
    def test_matching_task_hash_prevents_replaying_published_task(self):
        from unittest.mock import patch
        from bridge.agent import existing_result_matches

        payload = base64.b64encode(json.dumps({"task_hash": "same-hash"}).encode()).decode()
        with patch("bridge.agent.github", return_value={"content": payload}) as request:
            self.assertTrue(existing_result_matches("owner/repo", "main", "token", "queue/results/job.json", "same-hash"))
        self.assertEqual(request.call_count, 1)

    def test_different_or_missing_task_hash_does_not_skip_task(self):
        from unittest.mock import patch
        from bridge.agent import existing_result_matches

        payload = base64.b64encode(json.dumps({"task_hash": "older-hash"}).encode()).decode()
        with patch("bridge.agent.github", return_value={"content": payload}):
            self.assertFalse(existing_result_matches("owner/repo", "main", "token", "queue/results/job.json", "new-hash"))

class QueueRetrySafetyTests(unittest.TestCase):
    def test_transient_result_lookup_failure_keeps_task_pending(self):
        from unittest.mock import patch
        from bridge.agent import process_one

        task = {
            "task_id": "job-01",
            "schema_version": 1,
            "operation": "mcp_call",
            "tool": "fl_status",
            "arguments": {},
        }
        raw = {
            "content": base64.b64encode(json.dumps(task).encode("utf-8")).decode("ascii"),
            "sha": "pending-sha",
        }
        cfg = {
            "github_token": "test-token",
            "repository": "owner/private-queue",
            "branch": "main",
            "queue_root": "music-agent-queue",
        }
        entry = {
            "name": "job-01.json",
            "path": "music-agent-queue/tasks/pending/job-01.json",
            "size": len(json.dumps(task).encode("utf-8")),
        }
        with patch("bridge.agent.github", side_effect=[raw, RuntimeError("GitHub API 502: temporary outage")]) as request:
            with patch("bridge.agent.run_task") as run_task:
                with patch("bridge.agent.publish_result") as publish:
                    with self.assertRaisesRegex(RuntimeError, "502"):
                        process_one(cfg, entry)
                    run_task.assert_not_called()
                    publish.assert_not_called()
        self.assertEqual(request.call_count, 2)

class AgentSingletonTests(unittest.TestCase):
    def test_only_one_local_agent_can_hold_the_queue_lock(self):
        from unittest.mock import patch
        from bridge.agent import acquire_agent_lock

        with tempfile.TemporaryDirectory() as temp_dir:
            with patch("bridge.agent.APP_DIR", Path(temp_dir)):
                first = acquire_agent_lock()
                try:
                    with self.assertRaisesRegex(SystemExit, "already running"):
                        acquire_agent_lock()
                finally:
                    first.close()
                second = acquire_agent_lock()
                second.close()


    def test_approved_vocal_effect_loading_is_narrowly_allowlisted(self):
        self.assertEqual(validate_approved_call("fl_ui", {"action": "load", "query": "Pitcher", "index": 1}),
                         {"action": "load", "query": "Pitcher", "index": 1})
        with self.assertRaises(ValueError):
            validate_approved_call("fl_ui", {"action": "load", "query": "unknown plugin", "index": 1})
        with self.assertRaises(ValueError):
            validate_approved_call("fl_ui", {"action": "key", "keys": "ENTER"})
        with self.assertRaises(ValueError):
            validate_approved_call("fl_ui", {"action": "load", "query": "Pitcher", "index": 0})
        with self.assertRaises(ValueError):
            validate_approved_call("fl_ui", {"action": "load", "query": ["Pitcher"], "index": 1})

    def test_approved_vocal_chain_is_fixed_to_insert_one(self):
        args = {"action": "chain", "track": 1, "role": "lead", "apply": True}
        self.assertEqual(validate_approved_call("fl_mix", args), args)
        with self.assertRaises(ValueError):
            validate_approved_call("fl_mix", {"action": "fix", "apply": True})
        with self.assertRaises(ValueError):
            validate_approved_call("fl_mix", {"action": "chain", "track": 0, "role": "lead", "apply": True})
        with self.assertRaises(ValueError):
            validate_approved_call("fl_mix", {"action": "chain", "track": True, "role": "lead", "apply": True})

if __name__ == "__main__":
    unittest.main()


class WindowsActionTests(unittest.TestCase):
    def test_windows_actions_are_allowlisted(self):
        from bridge.windows_control import run_windows_action

        with self.assertRaises(ValueError):
            run_windows_action("powershell -Command Remove-Item")
        with self.assertRaises(ValueError):
            run_windows_action({"action": "system_status"})

    def test_fixed_actions_never_use_shell(self):
        from bridge.windows_control import _run

        with patch("bridge.windows_control.subprocess.run") as run:
            run.return_value = SimpleNamespace(returncode=0, stdout="ok", stderr="")
            result = _run(["powershell.exe", "-NoProfile"], 5)
        self.assertEqual(result, {"exit_code": 0, "output": "ok"})
        self.assertIs(run.call_args.kwargs["shell"], False)
        self.assertEqual(run.call_args.kwargs["timeout"], 5)

    def test_action_output_is_bounded(self):
        from bridge.windows_control import _run

        with patch("bridge.windows_control.subprocess.run") as run:
            run.return_value = SimpleNamespace(returncode=0, stdout="x" * 30000, stderr="")
            result = _run(["fixed-tool"])
        self.assertLessEqual(len(result["output"]), 16000)


class RemotePowerShellTests(unittest.IsolatedAsyncioTestCase):
    async def test_remote_powershell_is_disabled_by_default(self):
        from bridge.agent import run_task

        task = {
            "task_id": "ps-disabled",
            "schema_version": 1,
            "operation": "powershell",
            "script": "Get-Date",
        }
        with self.assertRaises(PermissionError):
            await run_task(task, "http://127.0.0.1:8765/mcp")

    async def test_remote_powershell_requires_explicit_opt_in(self):
        from unittest.mock import patch
        from bridge.agent import run_task

        task = {
            "task_id": "ps-enabled",
            "schema_version": 1,
            "operation": "powershell",
            "script": "Get-Date",
            "timeout_seconds": 10,
        }
        expected = {"exit_code": 0, "timed_out": False, "output": "ok"}
        with patch("bridge.windows_control.run_powershell_script", return_value=expected) as run:
            result = await run_task(
                task, "http://127.0.0.1:8765/mcp",
                remote_powershell_enabled=True, github_token="test-token",
            )
        self.assertEqual(result["status"], "completed")
        run.assert_called_once_with("Get-Date", 10, "test-token")

    async def test_remote_powershell_rejects_unexpected_task_fields(self):
        from bridge.agent import run_task

        task = {
            "task_id": "ps-extra",
            "schema_version": 1,
            "operation": "powershell",
            "script": "Get-Date",
            "apply": True,
        }
        with self.assertRaisesRegex(ValueError, "only task_id"):
            await run_task(
                task, "http://127.0.0.1:8765/mcp",
                remote_powershell_enabled=True,
            )

    async def test_remote_powershell_reports_nonzero_exit_as_error(self):
        from unittest.mock import patch
        from bridge.agent import run_task

        task = {
            "task_id": "ps-error",
            "schema_version": 1,
            "operation": "powershell",
            "script": "throw 'test'",
        }
        with patch("bridge.windows_control.run_powershell_script", return_value={
            "exit_code": 1, "timed_out": False, "output": "test",
        }):
            result = await run_task(
                task, "http://127.0.0.1:8765/mcp",
                remote_powershell_enabled=True,
            )
        self.assertEqual(result["status"], "error")
        self.assertEqual(result["result"]["exit_code"], 1)



class RemoteUIButtonTests(unittest.IsolatedAsyncioTestCase):
    async def test_ui_button_actions_are_allowlisted_and_mapped(self):
        from unittest.mock import patch
        from bridge.agent import run_task

        task = {
            "task_id": "ui-button-01",
            "schema_version": 1,
            "operation": "ui_action",
            "button": "check_flstudio",
        }
        with patch("bridge.windows_control.run_windows_action", return_value={
            "exit_code": 0, "output": "FL64 running",
        }) as action:
            result = await run_task(task, "http://127.0.0.1:8765/mcp")
        self.assertEqual(result["status"], "completed")
        self.assertEqual(result["tool"], "ui_button:check_flstudio")
        action.assert_called_once_with("flstudio_process")

    async def test_ui_button_rejects_unknown_button_and_extra_fields(self):
        from bridge.agent import run_task

        for task in (
            {"task_id": "ui-button-02", "schema_version": 1, "operation": "ui_action", "button": "delete_project"},
            {"task_id": "ui-button-03", "schema_version": 1, "operation": "ui_action", "button": "check_flstudio", "script": "unsafe"},
        ):
            with self.subTest(task=task):
                with self.assertRaises(ValueError):
                    await run_task(task, "http://127.0.0.1:8765/mcp")



class ApprovedAudioAndPlaylistTests(unittest.IsolatedAsyncioTestCase):
    def test_read_only_playlist_clip_listing_is_allowed(self):
        self.assertEqual(validate_readonly_call("fl_produce", {"action": "edit"}), {"action": "edit"})
        with self.assertRaises(ValueError):
            validate_readonly_call("fl_produce", {"action": "edit", "plan": "[]"})

    def test_playlist_listing_accepts_only_explicit_absolute_flp_template(self):
        path = r"D:\OneDrive\Desktop\fl bot\fllll\Project_1\Project_1.flp"
        self.assertEqual(
            validate_readonly_call("fl_produce", {"action": "edit", "template": path})["template"],
            path,
        )
        for invalid in ("Project_1.flp", r"C:\\temp\\song.wav", ""):
            with self.subTest(template=invalid), self.assertRaises(ValueError):
                validate_readonly_call("fl_produce", {"action": "edit", "template": invalid})

    def test_approved_playlist_edit_accepts_explicit_project_path(self):
        path = r"D:\OneDrive\Desktop\fl bot\fllll\Project_1\Project_1.flp"
        args = {
            "action": "edit",
            "template": path,
            "plan": '[{"op":"move","clip":1,"at":8,"track":2}]',
        }
        self.assertEqual(validate_approved_call("fl_produce", args)["template"], path)
        with self.assertRaises(ValueError):
            validate_approved_call("fl_produce", {**args, "template": "relative.flp"})

    def test_playlist_clip_move_split_and_trim_are_validated(self):
        args = {
            "action": "edit",
            "plan": json.dumps([
                {"op": "split", "clip": 1, "at": 8},
                {"op": "move", "clip": 2, "at": 12, "track": 4},
                {"op": "trim", "clip": 3, "start": 0, "length": 2},
            ]),
        }
        validated = validate_approved_call("fl_produce", args)
        self.assertEqual(len(json.loads(validated["plan"])), 3)

    def test_playlist_clip_edits_reject_unknown_ops_and_fields(self):
        for plan in (
            [{"op": "shell", "command": "no"}],
            [{"op": "move", "clip": 1, "at": 4, "python": "no"}],
            [{"op": "remove", "clip": -1}],
            [{"op": "place", "pattern": 1, "at": 0, "length": 4}],
        ):
            with self.subTest(plan=plan), self.assertRaises(ValueError):
                validate_approved_call("fl_produce", {"action": "edit", "plan": json.dumps(plan)})

    def test_audio_chop_is_non_destructive_and_bounded(self):
        args = {
            "action": "chop",
            "path": "C:\\\\Users\\\\Test\\\\Recording.wav",
            "ops": "slice grid=1/8; order 0 0 3 2r",
            "bpm": 89,
        }
        self.assertEqual(validate_approved_call("fl_audio", args), args)
        with self.assertRaises(ValueError):
            validate_approved_call("fl_audio", {**args, "out_dir": "C:\\\\"})
        with self.assertRaises(ValueError):
            validate_approved_call("fl_audio", {**args, "action": "render"})

    async def test_approved_call_consumes_local_approval_before_edit(self):
        from unittest.mock import AsyncMock, patch
        from bridge.agent import run_task

        success = {"isError": False, "content": [{"type": "text", "text": "edited"}]}
        task = {
            "task_id": "approved-playlist-edit",
            "schema_version": 1,
            "operation": "approved_call",
            "tool": "fl_produce",
            "arguments": {
                "action": "edit",
                "plan": '[{"op":"split","clip":1,"at":8}]',
            },
        }
        with patch("bridge.agent.consume_local_approval") as approval, patch(
            "bridge.agent.call_local_tool", new=AsyncMock(return_value=success)
        ) as call:
            result = await run_task(task, "http://127.0.0.1:8765/mcp", approval_required=True, approval_hash="hash")
        approval.assert_called_once_with("approved-playlist-edit", "hash")
        self.assertEqual(result["status"], "completed")
        self.assertEqual(call.await_args.args[1], "fl_produce")


class DraftEndTests(unittest.IsolatedAsyncioTestCase):
    async def test_draft_end_sends_only_fixed_disable_command(self):
        from unittest.mock import AsyncMock, patch
        from bridge.agent import run_task

        success = {"isError": False, "content": [{"type": "text", "text": "draft disabled"}]}
        with patch("bridge.agent.call_local_tool", new=AsyncMock(return_value=success)) as call:
            result = await run_task({
                "task_id": "draft-end-01",
                "schema_version": 1,
                "operation": "draft_end",
            }, "http://127.0.0.1:8765/mcp")
        self.assertEqual(result["status"], "completed")
        call.assert_awaited_once_with(
            "http://127.0.0.1:8765/mcp",
            "fl_transport",
            {"action": "draft", "value": 0},
        )

class VocalFxApprovalTests(unittest.TestCase):
    def test_approved_vocal_effect_loading_is_narrowly_allowlisted(self):
        args = {"action": "load", "query": "Pitcher", "index": 1}
        self.assertEqual(validate_approved_call("fl_ui", args), args)
        with self.assertRaises(ValueError):
            validate_approved_call("fl_ui", {"action": "load", "query": "unknown plugin", "index": 1})
        with self.assertRaises(ValueError):
            validate_approved_call("fl_ui", {"action": "key", "keys": "ENTER"})
        with self.assertRaises(ValueError):
            validate_approved_call("fl_ui", {"action": "load", "query": "Pitcher", "index": 0})

    def test_approved_vocal_chain_is_fixed_to_insert_one(self):
        args = {"action": "chain", "track": 1, "role": "lead", "apply": True}
        self.assertEqual(validate_approved_call("fl_mix", args), args)
        with self.assertRaises(ValueError):
            validate_approved_call("fl_mix", {"action": "fix", "apply": True})
        with self.assertRaises(ValueError):
            validate_approved_call("fl_mix", {"action": "chain", "track": 0, "role": "lead", "apply": True})
