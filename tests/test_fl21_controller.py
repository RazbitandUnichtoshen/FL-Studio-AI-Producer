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
        v33_flag_methods = {
            "getChannelName", "setChannelName", "getChannelColor", "setChannelColor",
            "getChannelVolume", "setChannelVolume", "getChannelPan", "setChannelPan",
            "getChannelType", "isChannelMuted", "muteChannel", "isChannelSolo",
            "soloChannel", "selectOneChannel", "getTargetFxTrack", "setTargetFxTrack",
            "getChannelMidiInPort", "getActivityLevel", "getGridBit", "setGridBit",
            "setStepParameterByIndex",
        }
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call) or not isinstance(node.func, ast.Attribute):
                continue
            if not isinstance(node.func.value, ast.Name) or node.func.value.id != "channels":
                continue
            if node.func.attr in v33_flag_methods and node.args:
                last = node.args[-1]
                self.assertFalse(
                    isinstance(last, ast.Constant) and last.value is True,
                    msg=f"{node.func.attr} still passes API-v33 useGlobalIndex=True",
                )

    def test_builtin_eq_is_feature_detected(self):
        self.assertIn('missing = [name for name in required if not callable(getattr(mixer, name, None))]', self.source)
        self.assertIn('Use an EQ plugin through fl_param instead.', self.source)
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
