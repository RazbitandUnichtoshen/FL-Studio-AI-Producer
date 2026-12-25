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
        self.assertNotIn("json", imports)
        self.assertNotIn("os", imports)
        compile(tree, "device_FLMCP.py", "exec")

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
                r"^" + re.escape(assignment) + r"\\s*=\\s*(.+)$",
                self.source,
                re.MULTILINE,
            )
            self.assertIsNotNone(match, msg=f"Missing protocol assignment: {assignment}")
            self.assertEqual(ast.literal_eval(match.group(1)), value)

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


if __name__ == "__main__":
    unittest.main()
