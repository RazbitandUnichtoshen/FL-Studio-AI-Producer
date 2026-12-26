import ast
import unittest
from pathlib import Path


class FLStudio21ControllerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source = (Path(__file__).parents[1] / "bridge" / "device_FLMCP.py").read_text(encoding="utf-8")

    def test_controller_compiles_without_missing_stdlib_imports(self):
        tree = ast.parse(self.source)
        imports = []
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                imports.extend(alias.name.split(".")[0] for alias in node.names)
            elif isinstance(node, ast.ImportFrom) and node.module:
                imports.append(node.module.split(".")[0])
        allowed = {
            "sys", "math", "zlib", "time",
            "arrangement", "channels", "device", "general", "midi",
            "mixer", "patterns", "playlist", "plugins", "transport", "ui",
        }
        self.assertLessEqual(
            set(imports),
            allowed,
            msg="FL Studio 21's embedded interpreter does not provide a full standard library",
        )
        compile(tree, "device_FLMCP.py", "exec")

    def test_controller_syntax_is_compatible_with_fl21_python39(self):
        try:
            ast.parse(self.source, feature_version=(3, 9))
        except SyntaxError as exc:
            self.fail(f"Controller uses syntax newer than FL Studio 21's Python 3.9: {exc}")

    def test_channel_listing_uses_fl21_grouped_api(self):
        tree = ast.parse(self.source)
        functions = {node.name: node for node in tree.body if isinstance(node, ast.FunctionDef)}

        row = functions["_ch_row"]
        channel_calls = [
            node for node in ast.walk(row)
            if isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and isinstance(node.func.value, ast.Name)
            and node.func.value.id == "channels"
        ]
        self.assertTrue(channel_calls)
        for call in channel_calls:
            self.assertFalse(
                any(isinstance(arg, ast.Constant) and arg.value is True for arg in call.args),
                msg="FL Studio 21 channel functions do not accept the API-v33 useGlobalIndex flag",
            )

        maker = functions["_mk_channels"]
        count_calls = [
            node for node in ast.walk(maker)
            if isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and isinstance(node.func.value, ast.Name)
            and node.func.value.id == "channels"
            and node.func.attr == "channelCount"
        ]
        self.assertEqual(len(count_calls), 1)
        self.assertEqual(len(count_calls[0].args), 0)
    def test_api30_step_parameter_calls_use_supported_signatures(self):
        tree = ast.parse(self.source)
        references = [
            node for node in ast.walk(tree)
            if isinstance(node, ast.Attribute)
            and isinstance(node.value, ast.Name)
            and node.value.id == "channels"
            and node.attr == "getCurrentStepParam"
        ]
        self.assertEqual(len(references), 1)
        reader = next(
            node for node in ast.walk(tree)
            if isinstance(node, ast.Call)
            and isinstance(node.func, ast.Name) and node.func.id == "_try"
            and node.args and node.args[0] is references[0]
        )
        self.assertEqual(len(reader.args), 4,
                         "_try passes the function plus three API 30 arguments")
        writes = [
            node for node in ast.walk(tree)
            if isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and isinstance(node.func.value, ast.Name)
            and node.func.value.id == "channels"
            and node.func.attr == "setStepParameterByIndex"
        ]
        self.assertEqual(len(writes), 4)
        self.assertTrue(all(len(node.args) == 5 for node in writes),
                         "API 30 setStepParameterByIndex uses five arguments; no global-index flag")

    def test_api30_mixer_peaks_and_midi_cc_forwarding_signatures(self):
        tree = ast.parse(self.source)
        peaks = [
            node for node in ast.walk(tree)
            if isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and isinstance(node.func.value, ast.Name)
            and node.func.value.id == "mixer"
            and node.func.attr == "getTrackPeaks"
        ]
        self.assertTrue(peaks)
        self.assertTrue(all(len(node.args) == 2 for node in peaks),
                        "API 30 getTrackPeaks requires track index and mode")
        modes = {
            node.args[1].value for node in peaks
            if isinstance(node.args[1], ast.Constant)
        }
        self.assertEqual(modes, {2},
                         "The combined peak read uses mode 2; L/R reads use loop modes 0 and 1")

        forwarding = [
            node for node in ast.walk(tree)
            if isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and isinstance(node.func.value, ast.Name)
            and node.func.value.id == "device"
            and node.func.attr == "forwardMIDICC"
        ]
        self.assertEqual(len(forwarding), 1)
        self.assertEqual(len(forwarding[0].args), 2,
                         "API 30 forwardMIDICC accepts message and mode")

    def test_no_api_v33_global_channel_flags_remain(self):
        tree = ast.parse(self.source)
        global_flag_positions = {
            "getChannelName": 2, "setChannelName": 3, "getChannelColor": 2, "setChannelColor": 3,
            "getChannelVolume": 3, "setChannelVolume": 4, "getChannelPan": 2, "setChannelPan": 4,
            "getChannelType": 2, "isChannelMuted": 2, "muteChannel": 3, "isChannelSolo": 2,
            "soloChannel": 2, "selectOneChannel": 2, "getTargetFxTrack": 2, "setTargetFxTrack": 3,
            "getChannelMidiInPort": 2, "getActivityLevel": 2, "getGridBit": 3, "setGridBit": 4,
            "setStepParameterByIndex": 6,
        }
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call) or not isinstance(node.func, ast.Attribute):
                continue
            if not isinstance(node.func.value, ast.Name) or node.func.value.id != "channels":
                continue
            required_count = global_flag_positions.get(node.func.attr)
            if required_count and len(node.args) >= required_count:
                last = node.args[required_count - 1]
                self.assertFalse(
                    isinstance(last, ast.Constant) and last.value is True,
                    msg=f"{node.func.attr} still passes API-v33 useGlobalIndex=True",
                )
    def test_channel_note_and_plugin_indexes_are_group_compatible(self):
        tree = ast.parse(self.source)
        functions = {node.name: node for node in tree.body if isinstance(node, ast.FunctionDef)}
        note_source = ast.get_source_segment(self.source, functions["_op_note"])
        self.assertIn("channels.getChannelIndex(c)", note_source)
        plug_source = ast.get_source_segment(self.source, functions["_plug_ref"])
        self.assertIn("slot, glob = -1, False", plug_source)
    def test_builtin_eq_is_feature_detected(self):
        self.assertIn('missing = [name for name in required if not callable(getattr(mixer, name, None))]', self.source)
        self.assertIn('Use an EQ plugin through fl_param instead.', self.source)
    def test_midi_protocol_matches_fl_mcp_server_contract(self):
        import re

        expected = {
            "VERSION": 11,
            "PROTO": 1,
            "_IN, _OUT": (14, 15),
            "_BEGIN, _DATA, _SUM_A, _SUM_B": (102, 103, 104, 105),
        }
        for assignment, value in expected.items():
            match = re.search(
                r"^" + re.escape(assignment) + r"\s*=\s*(.+)$",
                self.source,
                re.MULTILINE,
            )
            self.assertIsNotNone(match, msg=f"Missing protocol assignment: {assignment}")
            self.assertEqual(ast.literal_eval(match.group(1)), value)



    def test_channel_solo_uses_api30_toggle_signature(self):
        tree = ast.parse(self.source)
        setters = next(
            node for node in tree.body
            if isinstance(node, ast.Assign)
            and any(isinstance(target, ast.Name) and target.id == "_SETTERS" for target in node.targets)
        )
        solo_calls = [
            node for node in ast.walk(setters)
            if isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and isinstance(node.func.value, ast.Name)
            and node.func.value.id == "channels"
            and node.func.attr == "soloChannel"
        ]
        self.assertEqual(len(solo_calls), 1)
        self.assertEqual(len(solo_calls[0].args), 1)
        solo_lambda = next(
            node for node in ast.walk(setters)
            if isinstance(node, ast.Lambda)
            and isinstance(node.body, ast.Call)
            and isinstance(node.body.func, ast.Name)
            and node.body.func.id == "_flip"
            and any(isinstance(arg, ast.Call) and isinstance(arg.func, ast.Attribute)
                    and arg.func.attr == "isChannelSolo" for arg in node.body.args)
        )
        self.assertIsNotNone(solo_lambda)

    def test_api30_status_uses_pre33_group_aware_functions(self):
        tree = ast.parse(self.source)
        functions = {node.name: node for node in tree.body if isinstance(node, ast.FunctionDef)}
        status = functions["_op_status"]
        calls = [
            node for node in ast.walk(status)
            if isinstance(node, ast.Call)
            and isinstance(node.func, ast.Name)
            and node.func.id == "_try"
            and node.args
            and isinstance(node.args[0], ast.Attribute)
            and isinstance(node.args[0].value, ast.Name)
            and node.args[0].value.id == "channels"
        ]
        selected = next(node for node in calls if node.args[0].attr == "selectedChannel")
        count = next(node for node in calls if node.args[0].attr == "channelCount")
        # These flags predate API 30: selectedChannel.indexGlobal since API 5,
        # channelCount.globalCount since API 3. They are NOT the API-v33 flags.
        self.assertEqual(len(selected.args[1:]), 3)
        self.assertIsInstance(selected.args[1], ast.Constant)
        self.assertIs(selected.args[1].value, True,
                      "canBeNone must report -1 when no channel is selected")
        self.assertIsInstance(selected.args[3], ast.Constant)
        self.assertIs(selected.args[3].value, True)
        self.assertEqual(len(count.args[1:]), 1)
        self.assertIsInstance(count.args[1], ast.Constant)
        self.assertIs(count.args[1].value, True)

    def test_api35_builtin_eq_is_guarded_before_any_eq_call(self):
        tree = ast.parse(self.source)
        function = next(
            node for node in tree.body
            if isinstance(node, ast.FunctionDef) and node.name == "_op_eq"
        )
        calls = [
            node for node in ast.walk(function)
            if isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and isinstance(node.func.value, ast.Name)
            and node.func.value.id == "mixer"
            and node.func.attr.startswith(("getEq", "setEq"))
        ]
        guard = next(
            node for node in function.body
            if isinstance(node, ast.Assign)
            and any(isinstance(target, ast.Name) and target.id == "missing" for target in node.targets)
        )
        self.assertTrue(calls)
        self.assertIn("callable(getattr(mixer, name, None))", ast.get_source_segment(self.source, guard))
        guard_index = function.body.index(guard)
        eq_call_indexes = [
            i for i, stmt in enumerate(function.body)
            if any(call in calls for call in ast.walk(stmt))
        ]
        self.assertTrue(eq_call_indexes)
        self.assertLess(guard_index, min(eq_call_indexes))
        self.assertTrue(any(
            isinstance(stmt, ast.If)
            and isinstance(stmt.test, ast.Name)
            and stmt.test.id == "missing"
            for stmt in function.body[guard_index + 1:]
        ))

    def test_api38_playlist_selection_is_guarded(self):
        tree = ast.parse(self.source)
        function = next(
            node for node in tree.body
            if isinstance(node, ast.FunctionDef) and node.name == "_op_clip"
        )
        source = ast.get_source_segment(self.source, function)
        self.assertIn('if source_bars is not None and sel_set is None:', source)
        self.assertIn('requires FL Studio 24.2+ (API v38+)', source)
        self.assertLess(source.index('if source_bars is not None and sel_set is None:'), source.index('sel_set('))

    def test_embedded_json_codec_round_trip(self):
        start = self.source.index("_JSON_ESCAPE_MAP = {")
        end = self.source.index("\nimport arrangement", start)
        namespace = {}
        exec(compile(self.source[start:end], "fl_mcp_json_codec.py", "exec"), namespace)
        original = {
            "ascii": "FL MCP",
            "unicode": "Сломанный Сказ 🎧",
            "values": [None, True, False, 42, 3.5],
            "nested": {"quote": 'a"b', "slash": "\\\\"},
        }
        encoded = namespace["_json_dumps"](original, indent=0)
        decoded = namespace["_json_loads"](encoded)
        self.assertEqual(decoded, original)

    def test_step_rollback_uses_api30_grouped_get_grid_bit_signature(self):
        tree = ast.parse(self.source)
        restore = next(
            node for node in tree.body
            if isinstance(node, ast.FunctionDef) and node.name == "_put_steps"
        )
        calls = [
            node for node in ast.walk(restore)
            if isinstance(node, ast.Call)
            and isinstance(node.func, ast.Name)
            and node.func.id == "_try"
            and node.args
            and isinstance(node.args[0], ast.Attribute)
            and isinstance(node.args[0].value, ast.Name)
            and node.args[0].value.id == "channels"
            and node.args[0].attr == "getGridBit"
        ]
        self.assertEqual(len(calls), 1)
        self.assertEqual(len(calls[0].args), 3,
                         "FL Studio 21 getGridBit accepts grouped channel index and step only")

    def test_newer_api_tempo_setter_does_not_fall_through_on_none_return(self):
        tree = ast.parse(self.source)
        function = next(
            node for node in tree.body
            if isinstance(node, ast.FunctionDef) and node.name == "_op_tr"
        )
        source = ast.get_source_segment(self.source, function)
        self.assertIn("if callable(fn):", source)
        self.assertIn("fn(float(bpm))", source)
        self.assertNotIn("used_setter", source)
        self.assertNotIn("_try(fn, float(bpm))", source)

    def test_playlist_select_is_idempotent_instead_of_blind_toggle(self):
        tree = ast.parse(self.source)
        setters = next(
            node for node in tree.body
            if isinstance(node, ast.Assign)
            and any(isinstance(target, ast.Name) and target.id == "_SETTERS" for target in node.targets)
        )
        playlist_select = [
            node for node in ast.walk(setters)
            if isinstance(node, ast.Lambda)
            and isinstance(node.body, ast.Call)
            and isinstance(node.body.func, ast.Name)
            and node.body.func.id == "_flip"
            and any(
                isinstance(arg, ast.Call)
                and isinstance(arg.func, ast.Attribute)
                and isinstance(arg.func.value, ast.Name)
                and arg.func.value.id == "playlist"
                and arg.func.attr == "isTrackSelected"
                for arg in node.body.args
            )
        ]
        self.assertEqual(len(playlist_select), 1)

    def test_plugin_mix_setter_none_return_does_not_trigger_fallback_write(self):
        tree = ast.parse(self.source)
        function = next(
            node for node in tree.body
            if isinstance(node, ast.FunctionDef) and node.name == "_slot_mix_set"
        )
        source = ast.get_source_segment(self.source, function)
        self.assertIn("if callable(fn):", source)
        self.assertIn("fn(i, slot, float(val), midi.PIM_None)", source)
        self.assertNotIn("_try(fn, i, slot, float(val), midi.PIM_None)", source)

    def test_midi_retry_deduplication_compares_exact_request_bytes(self):
        tree = ast.parse(self.source)
        function = next(
            node for node in tree.body
            if isinstance(node, ast.FunctionDef) and node.name == "_is_retry"
        )
        namespace = {"_last": {"request": (7, b'{"o":"status"}')}}
        exec(compile(ast.Module(body=[function], type_ignores=[]), "retry_guard.py", "exec"), namespace)
        is_retry = namespace["_is_retry"]
        self.assertTrue(is_retry(7, b'{"o":"status"}'))
        # A checksum collision must not cause a different operation to be dropped.
        self.assertFalse(is_retry(7, b'{"o":"stop"}'))
        self.assertFalse(is_retry(8, b'{"o":"status"}'))

    def test_unreadable_plugin_slot_values_are_reported_as_unknown(self):
        tree = ast.parse(self.source)
        functions = {
            node.name: node for node in tree.body
            if isinstance(node, ast.FunctionDef)
        }
        mix_source = ast.get_source_segment(self.source, functions["_slot_mix_get"])
        mute_source = ast.get_source_segment(self.source, functions["_slot_mute_get"])
        slots_source = ast.get_source_segment(self.source, functions["_track_slots_io"])
        self.assertIn("return None", mix_source)
        self.assertIn("if raw is None or raw < 0:", mix_source)
        self.assertNotIn("return 1.0", mix_source)
        self.assertIn("return None", mute_source)
        self.assertIn("return None if raw is None or raw < 0", mute_source)
        self.assertIn("None if muted is None else int(muted)", slots_source)
        self.assertIn("None if mix is None else _r(mix)", slots_source)

    def test_newer_api_setter_errors_are_not_followed_by_fallback_writes(self):
        tree = ast.parse(self.source)
        functions = {
            node.name: node for node in tree.body
            if isinstance(node, ast.FunctionDef)
        }
        tempo = ast.get_source_segment(self.source, functions["_op_tr"])
        plugin_mix = ast.get_source_segment(self.source, functions["_slot_mix_set"])
        self.assertNotIn("except Exception", tempo)
        self.assertNotIn("except Exception", plugin_mix)
        self.assertIn("fn(float(bpm))", tempo)
        self.assertIn("fn(i, slot, float(val), midi.PIM_None)", plugin_mix)

    def test_plugin_wrapper_preserves_unknown_readback_without_crashing(self):
        tree = ast.parse(self.source)
        functions = {
            node.name: node for node in tree.body
            if isinstance(node, ast.FunctionDef)
        }
        source = ast.get_source_segment(self.source, functions["_set_wrapper"])
        self.assertIn('None if got is None else _r(got)', source)
        self.assertIn('"Unknown" if got is None', source)
        self.assertIn('None if got is None else (1.0 if got else 0.0)', source)

    def test_parameter_search_restores_original_value_on_late_failure(self):
        tree = ast.parse(self.source)
        function = next(
            node for node in tree.body
            if isinstance(node, ast.FunctionDef) and node.name == "_solve_param"
        )
        source = ast.get_source_segment(self.source, function)
        self.assertIn("except Exception:", source)
        self.assertIn("_try(plugins.setParamValue, start, p, i, slot, midi.PIM_None, glob)", source)
        self.assertLess(source.rindex("except Exception:"), source.rindex("return abs(v_best - want)"))

    def test_plugin_parameter_unit_aliases_normalize_to_same_dimension(self):
        tree = ast.parse(self.source)
        functions = {
            node.name: node for node in tree.body
            if isinstance(node, ast.FunctionDef)
        }
        units = {
            "khz": ("hz", 1000.0),
            "hz": ("hz", 1.0),
            "sec": ("ms", 1000.0),
            "s": ("ms", 1000.0),
            "ms": ("ms", 1.0),
            "semitones": ("st", 1.0),
            "st": ("st", 1.0),
        }
        namespace = {
            "_UNITS": units,
            "_UNIT_KEYS": sorted(units, key=len, reverse=True),
        }
        selected = [functions[name] for name in ("_scan_number", "_infinite", "_parse_text", "_target")]
        exec(compile(ast.Module(body=selected, type_ignores=[]), "target_units.py", "exec"), namespace)
        target = namespace["_target"]
        self.assertEqual(target(2, "khz"), (2000.0, "hz"))
        self.assertEqual(target("2 kHz", "khz"), (2000.0, "hz"))
        self.assertEqual(target(2, "sec"), (2000.0, "ms"))
        self.assertEqual(target(2, "semitones"), (2.0, "st"))
        with self.assertRaisesRegex(ValueError, "not"):
            target("2 ms", "khz")

    def test_clip_validates_all_source_and_destination_bars_before_ui_or_edits(self):
        tree = ast.parse(self.source)
        function = next(
            node for node in tree.body
            if isinstance(node, ast.FunctionDef) and node.name == "_op_clip"
        )
        source = ast.get_source_segment(self.source, function)
        self.assertLess(source.index("dest_bars = [_num"), source.index("ui.showWindow"))
        self.assertLess(source.index("source_bars = (s_bar, e_bar)"), source.index("ui.showWindow"))
        self.assertIn("if not 1 <= len(dests) <= 64:", source)
        self.assertNotIn("dests[:64]", source)

    def test_markers_are_fully_validated_before_first_marker_is_added(self):
        tree = ast.parse(self.source)
        function = next(
            node for node in tree.body
            if isinstance(node, ast.FunctionDef) and node.name == "_op_markers"
        )
        source = ast.get_source_segment(self.source, function)
        self.assertLess(source.index("prepared.append"), source.index("for ticks, name in prepared:"))
        self.assertLess(source.index("for ticks, name in prepared:"), source.index("arrangement.addAutoTimeMarker"))
        self.assertIn("len(markers) > 64", source)

    def test_integer_index_helper_rejects_fractional_and_boolean_values(self):
        tree = ast.parse(self.source)
        function = next(
            node for node in tree.body
            if isinstance(node, ast.FunctionDef) and node.name == "_idx"
        )
        namespace = {}
        exec(compile(ast.Module(body=[function], type_ignores=[]), "index_guard.py", "exec"), namespace)
        idx = namespace["_idx"]
        self.assertEqual(idx(2, 0, 10, "index"), 2)
        self.assertEqual(idx(2.0, 0, 10, "index"), 2)
        for value in (True, False, 1.5, -0.5):
            with self.subTest(value=value):
                with self.assertRaises(ValueError):
                    idx(value, 0, 10, "index")

    def test_piano_roll_compares_grouped_channel_indexes(self):
        tree = ast.parse(self.source)
        function = next(
            node for node in tree.body
            if isinstance(node, ast.FunctionDef) and node.name == "_op_roll"
        )
        calls = [
            node for node in ast.walk(function)
            if isinstance(node, ast.Call)
            and isinstance(node.func, ast.Name)
            and node.func.id == "_try"
            and node.args
            and isinstance(node.args[0], ast.Attribute)
            and isinstance(node.args[0].value, ast.Name)
            and node.args[0].value.id == "channels"
            and node.args[0].attr == "selectedChannel"
        ]
        self.assertEqual(len(calls), 1)
        self.assertEqual(len(calls[0].args), 3)
        self.assertIsInstance(calls[0].args[1], ast.Constant)
        self.assertIs(calls[0].args[1].value, True,
                      "A missing selection must return -1 so channel zero can be selected.")
        self.assertFalse(
            isinstance(calls[0].args[-1], ast.Constant) and calls[0].args[-1].value is True,
            "The previous selection must be returned in the same grouped index space as target.",
        )

    def test_plugin_enum_is_treated_as_a_write_not_a_read(self):
        tree = ast.parse(self.source)
        function = next(
            node for node in tree.body
            if isinstance(node, ast.FunctionDef) and node.name == "_is_read"
        )
        namespace = {"_READS": ("ping", "status", "summary", "list", "peaks", "probe", "diag", "api", "again", "changes")}
        exec(compile(ast.Module(body=[function], type_ignores=[]), "read_classification.py", "exec"), namespace)
        is_read = namespace["_is_read"]
        self.assertTrue(is_read({"o": "param", "a": "list"}))
        self.assertTrue(is_read({"o": "param", "a": "info"}))
        self.assertFalse(is_read({"o": "param", "a": "enum"}))
        self.assertFalse(is_read({"o": "param", "a": "set"}))

    def test_plugin_enum_creates_undo_checkpoint_before_temporary_sweep(self):
        tree = ast.parse(self.source)
        function = next(
            node for node in tree.body
            if isinstance(node, ast.FunctionDef) and node.name == "_op_param"
        )
        source = ast.get_source_segment(self.source, function)
        enum_at = source.index('elif act == "enum":')
        checkpoint_at = source.index('_save_undo("FL MCP: param enum")', enum_at)
        first_write_at = source.index("plugins.setParamValue(", enum_at)
        self.assertLess(checkpoint_at, first_write_at)

    def test_project_summary_includes_playlist_tracks(self):
        tree = ast.parse(self.source)
        function = next(
            node for node in tree.body
            if isinstance(node, ast.FunctionDef) and node.name == "_op_summary"
        )
        source = ast.get_source_segment(self.source, function)
        self.assertIn('for kind in ("channels", "mixer", "patterns", "playlist", "plugins"):', source)

    def test_summary_truncated_flag_requires_an_extra_row(self):
        tree = ast.parse(self.source)
        function = next(
            node for node in tree.body
            if isinstance(node, ast.FunctionDef) and node.name == "_op_summary"
        )
        source = ast.get_source_segment(self.source, function)
        self.assertIn("rows, truncated = [], False", source)
        self.assertLess(source.index("if len(rows) >= limit:"), source.index("rows.append(row)"))
        self.assertIn('"truncated": truncated', source)
        self.assertNotIn('"truncated": len(rows) >= limit', source)

    def test_steps_and_piano_roll_reject_fractional_pattern_or_channel_indexes(self):
        tree = ast.parse(self.source)
        functions = {
            node.name: node for node in tree.body
            if isinstance(node, ast.FunctionDef)
        }
        steps = ast.get_source_segment(self.source, functions["_op_steps"])
        roll = ast.get_source_segment(self.source, functions["_op_roll"])
        self.assertIn('_idx(r.get("p") or 0, 0, patterns.patternMax(), "pattern")', steps)
        self.assertIn('_idx(r.get("c", -1), -1, channels.channelCount() - 1, "channel")', roll)
        self.assertIn('_idx(r.get("p") or 0, 0, patterns.patternMax(), "pattern")', roll)
        self.assertNotIn('int(r.get("p") or 0)', steps)
        self.assertNotIn('int(r.get("c", -1))', roll)

    def test_plugin_parameter_and_preset_pagination_uses_strict_indexes(self):
        tree = ast.parse(self.source)
        functions = {
            node.name: node for node in tree.body
            if isinstance(node, ast.FunctionDef)
        }
        preset_names = ast.get_source_segment(self.source, functions["_preset_names"])
        preset = ast.get_source_segment(self.source, functions["_op_preset"])
        param = ast.get_source_segment(self.source, functions["_op_param"])
        self.assertIn('_idx(start, 0, total, "start")', preset_names)
        self.assertIn('_idx(steps or 0, -total, total, "steps")', preset)
        self.assertIn('_idx(r.get("st") or 0, 0, count, "start")', param)
        self.assertNotIn('int(r.get("st") or 0)', param)

    def test_batch_preflights_all_operation_shapes_before_first_write(self):
        tree = ast.parse(self.source)
        function = next(
            node for node in tree.body
            if isinstance(node, ast.FunctionDef) and node.name == "_op_batch"
        )
        source = ast.get_source_segment(self.source, function)
        self.assertIn("if not isinstance(steps, (list, tuple)):", source)
        self.assertIn("if not isinstance(sub, dict):", source)
        self.assertIn('if op in ("batch", "ping"):', source)
        self.assertIn("if op not in _OPS:", source)
        self.assertLess(source.index("if op not in _OPS:"), source.index("_in_batch[0] = True"))

    def test_project_list_pagination_rejects_fractional_start(self):
        tree = ast.parse(self.source)
        function = next(
            node for node in tree.body
            if isinstance(node, ast.FunctionDef) and node.name == "_op_list"
        )
        source = ast.get_source_segment(self.source, function)
        self.assertIn('_idx(r.get("s") or 0, 0, 100000, "start")', source)
        self.assertNotIn('int(r.get("s") or 0)', source)

    def test_last_tweaked_event_id_uses_strict_integer_validation(self):
        tree = ast.parse(self.source)
        function = next(
            node for node in tree.body
            if isinstance(node, ast.FunctionDef) and node.name == "_op_link"
        )
        source = ast.get_source_segment(self.source, function)
        self.assertIn('_idx(r.get("eid") if r.get("eid") is not None else 2147483647, 0, 2147483647, "event_id")', source)
        self.assertNotIn('int(r.get("eid"))', source)

    def test_ui_form_uses_no_selection_sentinel(self):
        tree = ast.parse(self.source)
        function = next(
            node for node in tree.body
            if isinstance(node, ast.FunctionDef) and node.name == "_op_ui"
        )
        source = ast.get_source_segment(self.source, function)
        self.assertIn('"ch": _try(channels.selectedChannel, True, 0, True)', source)

    def test_project_load_clears_cached_midi_retry_response(self):
        tree = ast.parse(self.source)
        function = next(
            node for node in tree.body
            if isinstance(node, ast.FunctionDef) and node.name == "_project_loaded"
        )
        source = ast.get_source_segment(self.source, function)
        self.assertIn('_last["request"] = None', source)
        self.assertIn('_last["body"] = b""', source)
        self.assertIn('_last["full"] = b""', source)

    def test_eq_prevalidates_all_values_before_undo_or_any_write(self):
        tree = ast.parse(self.source)
        function = next(
            node for node in tree.body
            if isinstance(node, ast.FunctionDef) and node.name == "_op_eq"
        )
        source = ast.get_source_segment(self.source, function)
        undo_at = source.index('_save_undo("FL MCP: eq %d" % i)')
        self.assertLess(source.index('_num(r["f"], 20, 20000, "frequency")'), undo_at)
        self.assertLess(source.index('_num(r["g"], -24, 24, "gain")'), undo_at)
        self.assertLess(source.index('_num(r["w"], 0, 1, "bandwidth")'), undo_at)
        self.assertLess(source.index("width = None if r.get"), undo_at)

    def test_ui_key_sequences_are_fully_validated_before_pressing(self):
        tree = ast.parse(self.source)
        functions = {
            node.name: node for node in tree.body
            if isinstance(node, ast.FunctionDef)
        }
        ui_source = ast.get_source_segment(self.source, functions["_op_ui"])
        valid_source = ast.get_source_segment(self.source, functions["_valid_key"])
        self.assertIn("keys = [_valid_key(k) for k in keys]", ui_source)
        self.assertLess(ui_source.index("keys = [_valid_key(k) for k in keys]"), ui_source.index("_press(k)"))
        self.assertIn("if not isinstance(keys, (list, tuple)):", ui_source)
        self.assertIn("1 <= int(name[1:]) <= 12", valid_source)

    def test_browser_folder_toggle_is_guarded_on_api34(self):
        tree = ast.parse(self.source)
        function = next(
            node for node in tree.body
            if isinstance(node, ast.FunctionDef) and node.name == "_op_browser"
        )
        source = ast.get_source_segment(self.source, function)
        self.assertIn('getattr(ui, "toggleBrowserNode", None)', source)
        self.assertIn("if not callable(toggle_node):", source)
        self.assertIn("Browser folder toggling requires FL Studio API v34+", source)
        self.assertLess(source.index("if not callable(toggle_node):"), source.index("toggle_node("))

    def test_api30_route_calls_do_not_pass_api36_update_ui_argument(self):
        tree = ast.parse(self.source)
        functions = {node.name: node for node in tree.body if isinstance(node, ast.FunctionDef)}
        route = functions["_route"]
        calls = [
            node for node in ast.walk(route)
            if isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and isinstance(node.func.value, ast.Name)
            and node.func.value.id == "mixer"
            and node.func.attr == "setRouteTo"
        ]
        self.assertEqual(len(calls), 2)
        self.assertTrue(all(len(call.args) == 3 for call in calls))

    def test_send_level_write_is_rejected_before_route_mutation_when_api_missing(self):
        tree = ast.parse(self.source)
        functions = {node.name: node for node in tree.body if isinstance(node, ast.FunctionDef)}
        check = functions["_check_route"]
        source = ast.get_source_segment(self.source, check)
        self.assertIn('callable(getattr(mixer, "setRouteToLevel", None))', source)
        self.assertIn('send-level control requires FL Studio API v36+', source)

    def test_send_level_reads_report_unknown_instead_of_inventing_full_level(self):
        tree = ast.parse(self.source)
        functions = {node.name: node for node in tree.body if isinstance(node, ast.FunctionDef)}
        for name in ("_track_sends", "_plug_io"):
            source = ast.get_source_segment(self.source, functions[name])
            self.assertIn('getattr(mixer, "getRouteToLevel", None)', source)
            self.assertIn('None if lvl is None else _r(lvl)', source)
            self.assertNotIn('1.0 if lvl is None else lvl', source)

    def test_api34_browser_toggle_fails_cleanly_on_api30(self):
        tree = ast.parse(self.source)
        function = next(
            node for node in tree.body
            if isinstance(node, ast.FunctionDef) and node.name == "_op_browser"
        )
        namespace = {"ui": object()}
        exec(compile(ast.Module(body=[function], type_ignores=[]), "browser_guard.py", "exec"), namespace)
        with self.assertRaisesRegex(ValueError, "API v34"):
            namespace["_op_browser"]({"b": "toggle"})

    def test_api35_builtin_eq_fails_cleanly_on_api30(self):
        tree = ast.parse(self.source)
        function = next(
            node for node in tree.body
            if isinstance(node, ast.FunctionDef) and node.name == "_op_eq"
        )
        namespace = {"mixer": object()}
        exec(compile(ast.Module(body=[function], type_ignores=[]), "eq_guard.py", "exec"), namespace)
        with self.assertRaisesRegex(ValueError, "Built-in mixer EQ is not exposed"):
            namespace["_op_eq"]({"i": 0})


    def test_api30_plugin_calls_use_grouped_indexes_not_api26_global_mode(self):
        tree = ast.parse(self.source)
        global_flag_positions = {
            "isValid": 2,
            "getPluginName": 3,
            "getParamCount": 2,
            "getParamName": 3,
            "getParamValue": 3,
            "setParamValue": 5,
            "getParamValueString": 3,
            "getPadInfo": 4,
            "getPresetCount": 2,
            "nextPreset": 2,
            "prevPreset": 2,
            "getName": 4,
        }
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call) or not isinstance(node.func, ast.Attribute):
                continue
            if not isinstance(node.func.value, ast.Name) or node.func.value.id != "plugins":
                continue
            position = global_flag_positions.get(node.func.attr)
            if position is None or len(node.args) <= position:
                continue  # omitted flag defaults to False on API 30
            flag = node.args[position]
            self.assertFalse(
                isinstance(flag, ast.Constant) and flag.value is True,
                msg=f"plugins.{node.func.attr} must not use API-26 global channel indexes on FL Studio 21",
            )

        plug_ref = next(
            node for node in tree.body
            if isinstance(node, ast.FunctionDef) and node.name == "_plug_ref"
        )
        source = ast.get_source_segment(self.source, plug_ref)
        self.assertIn("slot, glob = -1, False", source)
        self.assertIn('slot, glob = _idx(r["s"], 0, slots - 1, "slot"), False', source)


    def test_api30_channel_volume_uses_mode_argument_not_global_index(self):
        tree = ast.parse(self.source)
        calls = [
            node for node in ast.walk(tree)
            if isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and isinstance(node.func.value, ast.Name)
            and node.func.value.id == "channels"
            and node.func.attr == "getChannelVolume"
        ]
        self.assertTrue(calls)
        # API 30 has (index, mode); useGlobalIndex was only added in API 33.
        # Both normalized reads (False) and dB reads (True) are valid.
        self.assertTrue(all(1 <= len(call.args) <= 2 for call in calls))
        self.assertTrue(all(
            len(call.args) == 1
            or (isinstance(call.args[1], ast.Constant) and isinstance(call.args[1].value, bool))
            for call in calls
        ))

    def test_controller_docstring_matches_midi_only_transport(self):
        self.assertIn("uses MIDI-only transport", self.source[:800])
        self.assertNotIn("A long request or answer travels as a file", self.source[:800])


    def test_api30_playlist_mute_does_not_pass_api33_group_argument(self):
        tree = ast.parse(self.source)
        setters = next(
            node for node in tree.body
            if isinstance(node, ast.Assign)
            and any(isinstance(target, ast.Name) and target.id == "_SETTERS" for target in node.targets)
        )
        calls = [
            node for node in ast.walk(setters)
            if isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and isinstance(node.func.value, ast.Name)
            and node.func.value.id == "playlist"
            and node.func.attr == "muteTrack"
        ]
        self.assertEqual(len(calls), 1)
        # API 30 supports (index, value); the optional inGroup arg is API 33.
        self.assertEqual(len(calls[0].args), 2)

    def test_midi_handler_does_not_swallow_unrelated_cc_messages(self):
        tree = ast.parse(self.source)
        function = next(
            node for node in tree.body
            if isinstance(node, ast.FunctionDef) and node.name == "_on_midi"
        )
        namespace = {
            "_OUT": 15, "_IN": 14,
            "_BEGIN": 102, "_DATA": 103, "_SUM_A": 104, "_SUM_B": 105,
            "_rx": {"fid": -1, "buf": bytearray(), "sa": -1},
        }
        exec(compile(ast.Module(body=[function], type_ignores=[]), "midi_handler.py", "exec"), namespace)

        class Event(object):
            status = 0xBE
            midiChan = 14
            data1 = 7
            data2 = 99
            handled = False

        event = Event()
        namespace["_on_midi"](event)
        self.assertFalse(event.handled, "unrelated CCs must remain available to FL MIDI mapping")

        event = Event()
        event.data1 = 102
        namespace["_on_midi"](event)
        self.assertTrue(event.handled, "our protocol CCs must still be consumed")

        event = Event()
        event.status = 0xB0
        event.midiChan = 0
        event.data1 = 102
        namespace["_on_midi"](event)
        self.assertFalse(event.handled, "reserved CC numbers on unrelated channels must pass through")

        event = Event()
        event.status = 0xBF
        event.midiChan = 15
        event.data1 = 102
        namespace["_on_midi"](event)
        self.assertTrue(event.handled, "protocol response-channel echoes must be consumed")

    def test_on_idle_keeps_pending_mute_repairs_after_transient_error(self):
        tree = ast.parse(self.source)
        function = next(
            node for node in tree.body
            if isinstance(node, ast.FunctionDef) and node.name == "OnIdle"
        )
        pending = {3: [1, 0.0, 1]}
        def fail_settle():
            raise RuntimeError("temporary host API error")
        namespace = {
            "_pending_notes": [],
            "_mutes": pending,
            "_mutes_settle": fail_settle,
            "_notes_settle": lambda: None,
        }
        exec(compile(ast.Module(body=[function], type_ignores=[]), "idle.py", "exec"), namespace)
        namespace["OnIdle"]()
        self.assertEqual(pending, {3: [1, 0.0, 1]}, "a transient failure must not discard repair state")

    def test_json_parser_rejects_unescaped_control_characters(self):
        tree = ast.parse(self.source)
        parser = next(
            node for node in tree.body
            if isinstance(node, ast.ClassDef) and node.name == "_JsonParser"
        )
        error = next(
            node for node in tree.body
            if isinstance(node, ast.ClassDef) and node.name == "_JsonError"
        )
        namespace = {
            "ValueError": ValueError, "int": int, "float": float, "chr": chr,
            "_JSON_UNESCAPE_MAP": {
    '"': '"',
    "\\": "\\",
    "/": "/",
    "b": "\b",
    "f": "\f",
    "n": "\n",
    "r": "\r",
    "t": "\t",
},
        }
        exec(compile(ast.Module(body=[error, parser], type_ignores=[]), "json_parser.py", "exec"), namespace)
        with self.assertRaisesRegex(ValueError, "Invalid control character"):
            namespace["_JsonParser"]('"bad\\nline"'.replace("\\n", "\n")).parse()
        self.assertEqual(namespace["_JsonParser"]('"good\\nline"').parse(), "good\nline")


if __name__ == "__main__":
    unittest.main()
