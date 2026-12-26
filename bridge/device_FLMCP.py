# name=FL MCP
# supportedDevices=FL MCP
"""FL MCP controller script.

Answers requests from the fl-mcp server. Messages are JSON documents framed as MIDI CCs
(7 bits per message): BEGIN(id) DATA(byte)... SUM_A SUM_B. Requests use MIDI channel 15,
responses channel 16. Only an allowlisted set of FL API modules is reachable.

This FL Studio 21 compatibility fork uses MIDI-only transport. File transfer is deliberately
disabled because the embedded Python runtime may not expose the required file-system modules
or permissions; oversized requests and responses are rejected or must be paginated.
"""

import sys

# FL Studio 21 has a stripped Python runtime without json/os.
os = None
_CWD = ""
try:
    import math
except Exception:  # faders are then set by search alone
    math = None
try:
    from zlib import crc32 as _crc32
except Exception:
    _crc32 = None
try:
    from time import time as _clock
except Exception:  # without a clock the script cannot tell its own edits from the user's
    _clock = None

_JSON_ESCAPE_MAP = {
    '"': '\\"',
    "\\": "\\\\",
    "\b": "\\b",
    "\f": "\\f",
    "\n": "\\n",
    "\r": "\\r",
    "\t": "\\t",
}

_JSON_UNESCAPE_MAP = {
    '"': '"',
    "\\": "\\",
    "/": "/",
    "b": "\b",
    "f": "\f",
    "n": "\n",
    "r": "\r",
    "t": "\t",
}


def _json_escape(value):
    """Return *value* as an ASCII-only JSON string literal."""
    chunks = ['"']
    for char in value:
        escaped = _JSON_ESCAPE_MAP.get(char)
        if escaped is not None:
            chunks.append(escaped)
            continue
        code = ord(char)
        if 0x20 <= code <= 0x7E:
            chunks.append(char)
        elif code > 0xFFFF:
            # Non-BMP code point -> encode as a UTF-16 surrogate pair.
            code -= 0x10000
            chunks.append("\\u%04x\\u%04x" % (0xD800 + (code >> 10), 0xDC00 + (code & 0x3FF)))
        else:
            chunks.append("\\u%04x" % code)
    chunks.append('"')
    return "".join(chunks)


def _json_key(key):
    """Convert a mapping key into its JSON string form."""
    if isinstance(key, str):
        return key
    if key is True:
        return "true"
    if key is False:
        return "false"
    if key is None:
        return "null"
    return str(key)


def _json_number(value):
    """Format a float the way Python's json module does."""
    if value != value:  # NaN
        return "NaN"
    if value == float("inf"):
        return "Infinity"
    if value == float("-inf"):
        return "-Infinity"
    return repr(value)


def _json_write(value, out, indent, level):
    """Append the JSON representation of *value* to the *out* list."""
    if value is None:
        out.append("null")
    elif value is True:
        out.append("true")
    elif value is False:
        out.append("false")
    elif isinstance(value, str):
        out.append(_json_escape(value))
    elif isinstance(value, int):
        out.append(str(value))
    elif isinstance(value, float):
        out.append(_json_number(value))
    elif isinstance(value, dict):
        _json_write_object(value, out, indent, level)
    elif isinstance(value, (list, tuple)):
        _json_write_array(value, out, indent, level)
    else:
        # Not a JSON type: mirror `_serialize()` and use its repr.
        out.append(_json_escape(repr(value)))


def _json_write_object(value, out, indent, level):
    """Append a JSON object to the *out* list."""
    if not value:
        out.append("{}")
        return
    newline = "\n" if indent else ""
    pad = " " * (indent * (level + 1))
    closing = " " * (indent * level)
    out.append("{")
    first = True
    for key, item in value.items():
        if not first:
            out.append(",")
        first = False
        out.append(newline)
        out.append(pad)
        out.append(_json_escape(_json_key(key)))
        out.append(":")
        if indent:
            out.append(" ")
        _json_write(item, out, indent, level + 1)
    out.append(newline)
    out.append(closing)
    out.append("}")


def _json_write_array(value, out, indent, level):
    """Append a JSON array to the *out* list."""
    if not value:
        out.append("[]")
        return
    newline = "\n" if indent else ""
    pad = " " * (indent * (level + 1))
    closing = " " * (indent * level)
    out.append("[")
    first = True
    for item in value:
        if not first:
            out.append(",")
        first = False
        out.append(newline)
        out.append(pad)
        _json_write(item, out, indent, level + 1)
    out.append(newline)
    out.append(closing)
    out.append("]")


def _json_dumps(value, indent=2):
    """Serialise *value* into a JSON document.

    Mirrors ``json.dumps(value, indent=indent)`` but without importing the
    standard library.
    """
    out = []
    _json_write(value, out, indent, 0)
    return "".join(out)


class _JsonError(ValueError):
    """Raised when a JSON document cannot be parsed."""


class _JsonParser(object):
    """A small recursive-descent JSON parser."""

    __slots__ = ("_text", "_index", "_length")

    def __init__(self, text):
        self._text = text
        self._index = 0
        self._length = len(text)

    def error(self, message):
        """Raise a parse error positioned at the current offset."""
        raise _JsonError("%s: char %d" % (message, self._index))

    def parse(self):
        """Parse the whole document and return the resulting value."""
        self._skip_whitespace()
        value = self._parse_value()
        self._skip_whitespace()
        if self._index != self._length:
            self.error("Extra data")
        return value

    def _skip_whitespace(self):
        text = self._text
        index = self._index
        length = self._length
        while index < length and text[index] in " \t\n\r":
            index += 1
        self._index = index

    def _parse_value(self):
        if self._index >= self._length:
            self.error("Expecting value")
        char = self._text[self._index]
        if char == "{":
            return self._parse_object()
        if char == "[":
            return self._parse_array()
        if char == '"':
            return self._parse_string()
        if char == "t":
            return self._parse_literal("true", True)
        if char == "f":
            return self._parse_literal("false", False)
        if char == "n":
            return self._parse_literal("null", None)
        if char == "N":
            return self._parse_literal("NaN", float("nan"))
        if char == "I":
            return self._parse_literal("Infinity", float("inf"))
        if char == "-" and self._text.startswith("-Infinity", self._index):
            self._index += len("-Infinity")
            return float("-inf")
        return self._parse_number()

    def _parse_literal(self, literal, value):
        if self._text.startswith(literal, self._index):
            self._index += len(literal)
            return value
        self.error("Expecting value")

    def _parse_object(self):
        result = {}
        self._index += 1  # consume '{'
        self._skip_whitespace()
        if self._index < self._length and self._text[self._index] == "}":
            self._index += 1
            return result
        while True:
            self._skip_whitespace()
            if self._index >= self._length or self._text[self._index] != '"':
                self.error("Expecting property name enclosed in double quotes")
            key = self._parse_string()
            self._skip_whitespace()
            if self._index >= self._length or self._text[self._index] != ":":
                self.error("Expecting ':' delimiter")
            self._index += 1
            self._skip_whitespace()
            result[key] = self._parse_value()
            self._skip_whitespace()
            if self._index >= self._length:
                self.error("Expecting ',' delimiter")
            char = self._text[self._index]
            self._index += 1
            if char == "}":
                return result
            if char != ",":
                self.error("Expecting ',' delimiter")

    def _parse_array(self):
        result = []
        self._index += 1  # consume '['
        self._skip_whitespace()
        if self._index < self._length and self._text[self._index] == "]":
            self._index += 1
            return result
        while True:
            self._skip_whitespace()
            result.append(self._parse_value())
            self._skip_whitespace()
            if self._index >= self._length:
                self.error("Expecting ',' delimiter")
            char = self._text[self._index]
            self._index += 1
            if char == "]":
                return result
            if char != ",":
                self.error("Expecting ',' delimiter")

    def _parse_string(self):
        text = self._text
        index = self._index + 1  # skip the opening quote
        length = self._length
        chunks = []
        while True:
            if index >= length:
                self._index = index
                self.error("Unterminated string")
            char = text[index]
            if char == '"':
                self._index = index + 1
                return "".join(chunks)
            if char != "\\":
                if ord(char) < 0x20:
                    self._index = index
                    self.error("Invalid control character")
                chunks.append(char)
                index += 1
                continue
            index += 1
            if index >= length:
                self._index = index
                self.error("Unterminated string escape")
            escape = text[index]
            if escape == "u":
                code = self._parse_hex4(index + 1)
                index += 5
                if 0xD800 <= code <= 0xDBFF and text[index:index + 2] == "\\u":
                    low = self._parse_hex4(index + 2)
                    if 0xDC00 <= low <= 0xDFFF:
                        code = 0x10000 + ((code - 0xD800) << 10) + (low - 0xDC00)
                        index += 6
                chunks.append(chr(code))
                continue
            replacement = _JSON_UNESCAPE_MAP.get(escape)
            if replacement is None:
                self._index = index
                self.error("Invalid escape")
            chunks.append(replacement)
            index += 1

    def _parse_hex4(self, start):
        digits = self._text[start:start + 4]
        if len(digits) != 4:
            self._index = start
            self.error("Invalid \\uXXXX escape")
        try:
            return int(digits, 16)
        except ValueError:
            self._index = start
            self.error("Invalid \\uXXXX escape")

    def _parse_number(self):
        text = self._text
        start = self._index
        index = start
        length = self._length
        if index < length and text[index] == "-":
            index += 1
        digits_start = index
        while index < length and "0" <= text[index] <= "9":
            index += 1
        if index == digits_start:
            self._index = start
            self.error("Expecting value")
        is_float = False
        if index < length and text[index] == ".":
            is_float = True
            index += 1
            fraction_start = index
            while index < length and "0" <= text[index] <= "9":
                index += 1
            if index == fraction_start:
                self._index = start
                self.error("Expecting value")
        if index < length and text[index] in "eE":
            is_float = True
            index += 1
            if index < length and text[index] in "+-":
                index += 1
            exponent_start = index
            while index < length and "0" <= text[index] <= "9":
                index += 1
            if index == exponent_start:
                self._index = start
                self.error("Expecting value")
        raw = text[start:index]
        self._index = index
        if is_float:
            return float(raw)
        return int(raw)


def _json_loads(text):
    """Parse a JSON document and return the resulting value.

    Mirrors ``json.loads`` but without importing the standard library.
    """
    return _JsonParser(text).parse()

import arrangement
import channels
import device
import general
import midi
import mixer
import patterns
import playlist
import plugins
import transport
import ui

VERSION = 11
PROTO = 1

_REC_PLUG_MUTE = getattr(midi, "REC_Plug_Mute", 536878848)
_REC_PLUG_MIX = getattr(midi, "REC_Plug_MixLevel", 536878849)

_IN, _OUT = 14, 15
_BEGIN, _DATA, _SUM_A, _SUM_B = 102, 103, 104, 105
_MAX_IN, _MAX_OUT = 20000, 8192

_BOX_OUT, _BOX_IN = "flmcp_out.json", "flmcp_in.json"
_BOX_MIN, _BOX_MAX = 96, 4000000  # shorter answers are quicker as CCs than as a file

_rx = {"fid": -1, "buf": bytearray(), "sa": -1}
_last = {"request": None, "body": b"", "full": b""}
_pending_notes = []  # [global channel, note, release time]
_box = {"dir": None, "tried": False, "why": ""}
_diag = {"n": 0, "failed": 0, "errors": []}  # the last few failures, for fl_status(log=true)


# ---------------------------------------------------------------- framing


def OnInit():
    _rx["fid"] = -1
    _last["request"] = None
    _pending_notes[:] = []
    _box["tried"] = False
    _try(_feed_settle)
    print(
        "FL MCP v%d | input port %s | output linked: %s"
        % (VERSION, device.getPortNumber(), bool(device.isAssigned()))
    )
    if not device.isAssigned():
        print("FL MCP: set the MIDI output port number equal to the input port number")


def OnMidiMsg(event):
    try:
        _on_midi(event)
    except Exception as exc:
        _rx["fid"] = -1
        print("FL MCP error: " + _err(exc))


def OnIdle():
    if _pending_notes:
        try:
            _notes_settle()
        except Exception:
            pass  # keep failed note-offs queued and retry on the next idle tick
    if _mutes:
        try:
            _mutes_settle()
        except Exception:
            pass  # retain pending mute repairs and retry on the next idle tick


def OnDeInit():
    _notes_off()


def OnRefresh(flags):
    try:
        _feed_flags(int(flags))
    except Exception:
        pass


def OnDirtyMixerTrack(index):
    try:
        _feed_mark("mixer", int(index))
    except Exception:
        pass


def OnDirtyChannel(index, flag):
    try:
        if int(flag) != _CE_SELECT:
            _feed_mark("channels", int(index))
    except Exception:
        pass


def OnProjectLoad(status):
    try:
        if int(status) == _PL_OK:
            _project_loaded()
    except Exception:
        pass


def _on_midi(event):
    st = event.status
    if (st & 0xF0) != 0xB0 and getattr(event, "midiId", 0) != 0xB0:
        return
    # the channel is the low nibble of status; some FL builds report it in midiChan instead
    ch = (st & 0x0F) or (getattr(event, "midiChan", 0) & 0x0F)
    cc = event.data1
    # Consume only our four framing CCs. Other controllers on the configured MIDI
    # channel must continue through FL Studio's normal MIDI mapping.
    if cc not in (_BEGIN, _DATA, _SUM_A, _SUM_B):
        return
    if ch == _OUT:
        event.handled = True
        return
    if ch != _IN:
        return
    event.handled = True
    v = event.data2
    if cc == _BEGIN:
        _rx["fid"] = v
        _rx["buf"] = bytearray()
        _rx["sa"] = -1
    elif _rx["fid"] < 0:
        return
    elif cc == _DATA:
        _rx["buf"].append(v)
        if len(_rx["buf"]) > _MAX_IN:
            _rx["fid"] = -1
    elif cc == _SUM_A:
        _rx["sa"] = v
    elif cc == _SUM_B:
        fid, data, sa = _rx["fid"], bytes(_rx["buf"]), _rx["sa"]
        _rx["fid"] = -1
        _finish(fid, data, sa, v)


def _sums(data):
    a = b = 0
    for x in data:
        a = (a + x + 1) % 127
        b = (b + a) % 127
    return a, b


def _dump(obj):
    return _json_dumps(obj, indent=0).replace("\x7f", "\\u007f").encode("ascii")


def _err(exc):
    return ("%s: %s" % (type(exc).__name__, exc))[:240]


def _emit(fid, body):
    if not device.isAssigned():
        print("FL MCP: cannot answer, no MIDI output linked to this script")
        return
    a, b = _sums(body)
    base = 0xB0 | _OUT
    out = device.midiOutMsg
    out(base | (_BEGIN << 8) | (fid << 16))
    for x in body:
        out(base | (_DATA << 8) | (x << 16))
    out(base | (_SUM_A << 8) | (a << 16))
    out(base | (_SUM_B << 8) | (b << 16))


def _script_dir():
    # File exchange is optional; FL Studio 21 uses MIDI-only transport.
    return None


def _box_dir():
    """This script's folder when FL lets the script write there, else None."""
    if _box["tried"]:
        return _box["dir"]
    _box["tried"] = True
    _box["dir"] = None
    if os is None:
        _box["why"] = "no os module"
        return None
    try:
        want = os.environ.get("FL_MCP_BOX")
        if want == "0":
            _box["why"] = "switched off"
            return None
        d = os.path.abspath(want) if want else _script_dir()
        if not d or not os.path.isdir(d):
            _box["why"] = "script folder not found"
            return None
        with open(os.path.join(d, _BOX_OUT), "wb") as fh:
            fh.write(b"{}")
        _box["dir"] = d
        _box["why"] = ""
    except Exception as exc:
        _box["why"] = _err(exc)
    return _box["dir"]


def _digest(data):
    if _crc32 is not None:
        return ["c", _crc32(data) & 0xFFFFFFFF]
    return ["s"] + list(_sums(data))


def _box_read(req):
    d = _box_dir()
    if d is None:
        raise ValueError("file transfer is not available in this FL Studio")
    with open(os.path.join(d, _BOX_IN), "rb") as fh:
        raw = fh.read(_BOX_MAX + 1)
    if len(raw) != req.get("n") or _digest(raw) != list(req.get("d") or ()):
        raise ValueError("bad file frame")
    return _json_loads(raw.decode("ascii"))


def _box_write(body):
    """Put a long answer in the file and return the short frame that points to it."""
    d = _box_dir()
    if d is None or len(body) > _BOX_MAX:
        return body
    try:
        with open(os.path.join(d, _BOX_OUT), "wb") as fh:
            fh.write(body)
    except Exception:
        return body
    return _dump({"ok": 1, "box": [len(body)] + _digest(body)})


def _is_retry(fid, data):
    # The two 7-bit checksums are for frame integrity, not a unique request identity.
    # Different JSON requests can collide; compare the exact bytes before suppressing a retry.
    return _last["request"] == (fid, data)


def _finish(fid, data, sa, sb):
    if (sa, sb) != _sums(data):
        _emit(fid, _dump({"ok": 0, "e": "bad frame"}))
        return
    if _is_retry(fid, data):
        _emit(fid, _last["body"])
        return
    _diag["n"] += 1
    op = None
    fb = False
    try:
        req = _json_loads(data.decode("ascii"))
        if req.get("o") == "box":
            req = _box_read(req)
        op = req.get("o")
        fb = bool(req.get("fb"))
        if op == "again":  # the file answer did not arrive: say it again over MIDI
            body = _last["full"]
            if not body:
                raise ValueError(
                    "no answer to repeat; the request may have run, read before retrying"
                )
            if len(body) > _MAX_OUT:
                raise ValueError(
                    "the answer (%d bytes) is too long for MIDI and its file could not be read; "
                    "the request did run, do not send it again" % len(body)
                )
        else:
            body = _dump({"ok": 1, "r": _journaled(req)})
    except Exception as exc:
        body = _dump({"ok": 0, "e": _err(exc)})
        _diag["failed"] += 1
        _diag["errors"] = (_diag["errors"] + [[_diag["n"], op, _err(exc)]])[-12:]
    _last["full"] = body
    if fb and len(body) > _BOX_MIN:
        body = _box_write(body)
    if len(body) > _MAX_OUT:
        body = _dump({"ok": 0, "e": "result too large, narrow the request"})
    _last["request"] = (fid, data)
    _last["body"] = body
    _emit(fid, body)


def _run(req):
    fn = _OPS.get(req.get("o"))
    if fn is None:
        raise ValueError("unknown op")
    return fn(req)


# ---------------------------------------------------------------- helpers


def _try(fn, *args):
    try:
        return fn(*args)
    except Exception:
        return None


def _r(x):
    return round(float(x), 3)


def _idx(v, lo, hi, what):
    if isinstance(v, bool) or (isinstance(v, float) and not v.is_integer()):
        raise ValueError("%s must be a whole-number index" % what)
    v = int(v)
    if v < lo or v > hi:
        raise ValueError("%s %d out of range %d..%d" % (what, v, lo, hi))
    return v


def _num(v, lo, hi, what):
    v = float(v)
    if not lo <= v <= hi:  # also when it is not a number at all (NaN)
        raise ValueError("%s %s out of range %s..%s" % (what, v, lo, hi))
    return v


def _col(s):
    s = str(s).strip()
    if len(s) == 4 and s.startswith("#"):
        s = s[1] * 2 + s[2] * 2 + s[3] * 2
    else:
        s = s.lstrip("#")
    if len(s) != 6:
        raise ValueError("color must be #RRGGBB")
    try:
        return int(s, 16)  # FL takes 0xRRGGBB: 0xFF0000 is red on FL Studio 2025
    except ValueError:
        raise ValueError("color must be #RRGGBB") from None


def _flip(current, want, toggle):
    if bool(current) != bool(want):
        toggle()


_in_batch = [False]


def _save_undo(label):
    if _in_batch[0]:
        return
    fn = getattr(general, "saveUndo", None)
    if fn is not None:
        _try(fn, str(label), 0)
        _journal["saves"] += 1


# ---------------------------------------------------------------- change feed

# FL tells a script what was touched (OnRefresh, OnDirtyMixerTrack, OnDirtyChannel). What arrives
# while the script is not writing was done by hand in FL: a reader asks for it by epoch, so it
# re-reads only that and never puts back a value the user just changed.
_OWN_S = 0.6  # FL reports the script's own writes a moment after they are made
_OWN_UI_S = 1.5  # ...and later when the write went through its browser or a window (723 ms seen)
_OWN_LOAD_S = 3.0  # a project that was just opened reports names and channels for a while
_BURST_S = 0.25  # reports closer together than this are one edit
_CE_SELECT = getattr(midi, "CE_Select", 4)
_PL_OK = getattr(midi, "PL_LoadOk", 100)
_FEED_AREAS = (
    (
        getattr(midi, "HW_Dirty_Mixer_Display", 2) | getattr(midi, "HW_Dirty_Mixer_Controls", 4),
        "mixer",
    ),
    (getattr(midi, "HW_Dirty_Patterns", 1024), "patterns"),
    (getattr(midi, "HW_Dirty_Tracks", 2048), "playlist"),
    (getattr(midi, "HW_Dirty_Colors", 8192), "colors"),
    (getattr(midi, "HW_Dirty_Names", 16384), "names"),
    (
        getattr(midi, "HW_Dirty_ChannelRackGroup", 32768)
        | getattr(midi, "HW_ChannelEvent", 65536)
        | getattr(midi, "HW_Dirty_ChannelRack", 262144),
        "channels",
    ),
)
_feed = {"e": 0, "own": 0.0, "last": 0.0, "at": {}, "tempo": None, "seen": 0, "n": 0, "mine": 0}
_feed["lag"] = 0.0  # the longest FL took to report one of the script's own writes
_feed["op"] = ""  # the last request that wrote
_feed["late"] = []  # reports taken for hand edits: [what, ms after the last write, that write]
_feed["hold"] = 0.0  # until when the host says it is driving FL's own windows itself
_feed["told"] = False  # a reader has the current epoch: the next hand edit opens a new one
_READS = ("ping", "status", "summary", "list", "peaks", "probe", "diag", "api", "again", "changes")


def _is_read(req):
    op, a = req.get("o"), req.get("a")
    if op in _READS:
        return True
    if op == "undo":
        return a in (None, "list", "mark")
    if op == "steps":  # a read of the open pattern; one of another pattern jumps to it
        return not (req.get("on") or req.get("off") or req.get("clear") or req.get("p"))
    if op == "ui":
        return a == "form" or (a == "win" and req.get("v") == "?")
    if op == "call":  # the same rule as the server: getters, is* and *Count change nothing
        return all(_getter(str(c[0])) for c in req.get("c") or [[""]])
    return op == "param" and a in ("list", "info", "presets", "io")


def _getter(name):
    fn = name.partition(".")[2]
    return (
        (fn[:3] == "get" and fn[3:4].isupper())
        or (fn[:2] == "is" and fn[2:3].isupper())
        or fn.endswith("Count")
    )


def _feed_own(req=None):
    """The script is about to write, or just did: what FL reports next is its own doing."""
    if _clock is not None:
        span = _OWN_UI_S if req is not None and req.get("o") == "ui" else _OWN_S
        _feed["own"] = max(_feed["own"], _clock() + span)
        _feed["wrote"] = _clock()
    if req is not None:
        _feed["op"] = ("%s %s" % (req.get("o"), req.get("a") or req.get("k") or "")).strip()
    _feed["tempo"] = _tempo()


def _feed_mark(area, index=None, hand=False):
    if _clock is None:
        return
    now = _clock()
    _feed["n"] += 1
    wrote = _feed.get("wrote")
    if not hand and now < max(_feed["own"], _feed["hold"]):
        _feed["mine"] += 1
        if wrote is not None:
            _feed["lag"] = max(_feed["lag"], now - wrote)
        return
    # one drag is one epoch, unless a reader already has it: the rest would never reach them
    if _feed["told"] or now - _feed["last"] > _BURST_S or not _feed["e"]:
        _feed["e"] += 1
        _feed["told"] = False
    _feed["last"] = now
    key = area if index is None or index < 0 else "%s:%d" % (area, index)
    _feed["at"][key] = _feed["e"]
    after = -1 if wrote is None or now - wrote > 60 else int(round((now - wrote) * 1000))
    _feed["late"] = (_feed["late"] + [[key, after, _feed["op"]]])[-8:]


def _feed_flags(flags):
    _feed["seen"] |= flags
    for mask, area in _FEED_AREAS:
        if flags & mask:
            _feed_mark(area)


def _feed_tempo():
    """FL has no event for the tempo: compare it with the one the script last saw or set."""
    now, was = _tempo(), _feed["tempo"]
    _feed["tempo"] = now
    if was is None or now is None or abs(now - was) <= 0.0005:
        return
    if _try(transport.isPlaying):  # tempo automation moves it while the song plays
        return
    _feed_mark("tempo", hand=True)


def _feed_epoch():
    """The epoch a reader is told. What is edited by hand after this must not join it."""
    _feed["told"] = True
    return _feed["e"]


def _project_loaded():
    """Another project is open: nothing recorded about the last one applies to it."""
    _journal["rows"] = []
    _journal["seen"] = None
    _last["request"] = None
    _last["body"] = b""
    _last["full"] = b""
    _pending_notes[:] = []
    _mutes.clear()  # a mute still waiting belongs to the project that was closed
    _feed["e"] += 1
    _feed["at"] = {"project": _feed["e"]}
    _feed["tempo"] = _tempo()
    _feed_settle()


def _feed_settle():
    """A project was opened, or FL just started: what it reports next is the load, not a hand."""
    _feed["own"] = 0.0
    if _clock is not None:
        _feed["last"] = _clock()
        _feed["own"] = _clock() + _OWN_LOAD_S
        _feed["wrote"] = _clock()
        _feed["op"] = "load"


def _op_changes(r):
    """What was changed by hand in FL after epoch `since`: indexes where FL gave them."""
    if r.get("hold") is not None and _clock is not None:
        # the host is about to drive FL's own UI, or has finished: what FL reports is its doing.
        # Kept apart from the script's own window, so ending a hold never cuts that one short.
        _feed["hold"] = _clock() + min(max(float(r["hold"]), 0.0), 30.0)
        _feed["wrote"] = _clock()
        _feed["op"] = "host"
    _feed_tempo()
    since = int(r.get("since") or 0)
    idx = {"mixer": [], "channels": []}
    areas = []
    for key, e in _feed["at"].items():
        if e <= since:
            continue
        kind, _, i = key.partition(":")
        if i:
            idx[kind].append(int(i))
        else:
            areas.append(kind)
    out = {"e": _feed_epoch()}
    for kind in ("mixer", "channels"):
        if idx[kind]:
            out[kind] = sorted(idx[kind])
        elif kind in areas:
            out[kind] = "some"
    rest = sorted(a for a in areas if a not in idx)
    if rest:
        out["areas"] = rest
    if r.get("raw"):  # for the self-test: what FL sent, and how late its echo of a write came
        out["flags"] = _feed["seen"]
        out["clock"] = _clock is not None
        out["reports"] = [_feed["n"], _feed["mine"], round(_feed["lag"] * 1000)]
        out["late"] = _feed["late"]
    return out


# ---------------------------------------------------------------- undo journal

_QUIET = ("ping", "status", "summary", "list", "peaks", "probe", "diag", "api", "undo", "again")
# rows: [number, label, undo position before, after, values FL's undo does not keep, undone]
# a value: [kind, index, name, before, after], or ["steps", channel, pattern, before, after]
_journal = {"n": 0, "rows": [], "old": [], "saves": 0, "seen": None}


def _undo_state():
    """FL's undo history as [position, steps taken back, top].

    The position is steps recorded minus steps taken back. Top is a ring index that moves by one
    for each entry added, also when a full history drops its oldest entry to make room."""
    count = _try(general.getUndoHistoryCount)
    back = _try(general.getUndoHistoryLast)
    if count is None or back is None:
        return None
    top = _try(getattr(general, "getUndoHistoryPos", None))
    return [int(count) - int(back), int(back), top if isinstance(top, int) else None]


def _undo_pos():
    state = _undo_state()
    return state[0] if state else None


def _journal_sync(saves=0):
    """Follow FL's history since the last look; return how many entries fell off its far end.

    A full history (100 levels unless the user changed it) drops its oldest entry for each new
    one, and that moves every recorded position down by one."""
    now = _undo_state()
    seen, _journal["seen"] = _journal["seen"], now
    if now is None or seen is None or now[1]:
        return 0
    grew = now[0] - seen[0]
    added = max(saves, grew)
    # after steps back the next entry starts a new branch and the ring index is no guide
    if not seen[1] and now[2] is not None and seen[2] is not None:
        hop = now[2] - seen[2]
        if 0 <= hop <= 400:
            added = max(added, hop)
        elif not saves and grew >= 0:
            _journal["rows"] = []  # the ring wrapped under edits made in FL: positions unknown
            return 0
    lost = added - grew if grew >= 0 else 0
    rows = []
    for x in _journal["rows"]:
        x[2] -= lost
        x[3] -= lost
        if x[2] >= 0 and x[3] <= now[0]:  # still in FL's history
            rows.append(x)
    _journal["rows"] = rows
    return lost


def _label(req):
    op = str(req.get("o"))
    if op == "call":
        calls = req.get("c") or []
        return ("call %s x%d" % (calls[0][0] if calls else "?", len(calls)))[:48]
    for key in ("k", "a"):
        if req.get(key) is not None:
            op += " " + str(req.get(key))
    for key in ("i", "c"):
        if isinstance(req.get(key), (int, float)):
            op += " %d" % req.get(key)
    return op[:48]


def _journal_add(label, before, after, old=()):
    # a change made after stepping back replaces what was ahead of it
    rows = [x for x in _journal["rows"] if x[3] <= before and not x[5]]
    _journal["n"] += 1
    _journal["rows"] = (rows + [[_journal["n"], label, before, after, list(old), 0]])[-64:]
    return _journal["n"]


def _journaled(req):
    """Run a request and note it when it changed the project, so it can be taken back."""
    if _is_read(req):
        return _run(req)
    _feed_tempo()  # a tempo set by hand before this request is still a hand edit
    _feed_own(req)
    try:
        if req.get("o") in _QUIET or req.get("a") in ("undo", "redo"):
            return _run(req)
        _journal_sync()  # what was done in FL itself since the last request
        start = _journal["seen"]
        _journal["old"] = []
        _late.clear()
        _journal["saves"] = 0
        try:
            return _run(req)
        finally:  # a request that failed half way still has its first edits to take back
            _try(_journal_close, req, start)
    finally:
        _feed_own(req)


def _journal_close(req, start):
    old = _journal["old"]
    for item in old:
        item.append(_try(_value_now, item))
    lost = _journal_sync(_journal["saves"])
    now = _journal["seen"]
    if start is None or now is None:
        return
    before = max(0, start[0] - lost)
    if now[0] > before or old:
        _journal_add(_label(req), before, max(now[0], before), old)


_late = {}  # (kind, index, name) -> what this request wrote where FL reads it back late


def _value_now(item):
    k, i, name, was = item[:4]
    if (k, i, name) in _late:
        return _late[(k, i, name)]
    if k == "steps":
        return _read_steps(i, name, was)
    if k == "eq":
        return _try(_EQ_READ[name[0]], i, int(name[1]))
    return _try(_GETTERS[k][name], i)


def _keep_old(k, i, names):
    """Remember what a set is about to overwrite: FL's undo keeps levels, not names or colours."""
    for name in names:
        get = _GETTERS.get(k, {}).get(name)
        was = _try(get, i) if get else None
        if was is not None:
            _journal["old"].append([k, i, name, was])


def _keep_eq(i, b, keys):
    """Remember a band of a mixer track's EQ: FL's undo does not keep it."""
    for key in keys:
        was = _try(_EQ_READ[key], i, b)
        if was is not None:
            _journal["old"].append(["eq", i, "%s%d" % (key, b), was])


def _read_steps(c, pat, steps):
    """The grid of a channel in a pattern as {step: (on, velocity)}."""
    here = patterns.patternNumber()
    if pat != here:
        _try(patterns.jumpToPattern, pat)
    out = {}
    for s in steps:
        if isinstance(s, int) and 0 <= s <= 511 and s not in out:
            on = bool(_try(channels.getGridBit, c, s))
            vel = _try(channels.getCurrentStepParam, c, s, midi.pVelocity) if on else None
            out[s] = (on, vel)
    if pat != here:
        _try(patterns.jumpToPattern, here)
    return out


def _keep_steps(c, steps):
    """Remember the grid of a channel in the current pattern: FL's undo does not keep steps."""
    pat = patterns.patternNumber()
    old = _read_steps(c, pat, steps)
    if old:
        _journal["old"].append(["steps", c, pat, old])


def _put_steps(c, pat, old):
    here = patterns.patternNumber()
    if pat != here:
        _try(patterns.jumpToPattern, pat)
    n = 0
    for s, (on, vel) in old.items():
        if bool(_try(channels.getGridBit, c, s)) != on:
            _try(channels.setGridBit, c, s, on)
            n += 1
        if on and vel is not None:
            _try(channels.setStepParameterByIndex, c, pat, s, midi.pVelocity, vel)
    if pat != here:
        _try(patterns.jumpToPattern, here)
    return n


def _put_value(k, i, name, val):
    """Write one recorded value back; 0 when FL already has it."""
    if val is None:
        return 0
    if k == "steps":
        return _put_steps(i, name, val)
    if k == "eq":
        if _try(_EQ_READ[name[0]], i, int(name[1])) == val:
            return 0
        _try(_EQ_WRITE[name[0]], i, int(name[1]), val)
        return 1
    if _try(_GETTERS[k][name], i) == val:
        return 0
    if name == "color":
        val = "#%06X" % val
    elif name == "name":
        default = _DEFAULT_NAME.get(k)
        if default and val == default % i:
            val = ""  # an empty name gives the item its default label back
    _try(_SETTERS[k][name], i, val)
    return 1


_mutes = {}  # mixer track -> [the mute written, when, times written again]
_MUTE_SHOWS_S = 0.15  # FL shows a mixer mute 20 to 70 ms after the write (measured on 25.2.5)


def _mute_track(i, v):
    """Mute or unmute a mixer track, and remember it until FL shows it.

    Inside the time FL takes to show the change it reads back the old state, and a second
    write is judged against that state and lost. Channel mutes, playlist mutes and solo do
    not behave like this."""
    v = 1 if v else 0
    mixer.muteTrack(i, v)
    if _clock is not None:
        _mutes[i] = [v, _clock(), 0]


def _muted(i):
    held = _mutes.get(i)
    if held and _clock() - held[1] < 2 * _MUTE_SHOWS_S:
        return held[0]  # FL has not caught up with the script's own write yet
    return int(mixer.isTrackMuted(i))


def _mutes_settle():
    """Forget a mute FL has taken; write one it lost again, up to three times."""
    now = _clock()
    for i in list(_mutes):
        want, at, tries = _mutes[i]
        if now - at < _MUTE_SHOWS_S:
            continue
        if int(mixer.isTrackMuted(i)) == want or tries >= 3:
            del _mutes[i]
        else:
            _feed_own()  # FL reports this write too: it is the script's, not the user's
            mixer.muteTrack(i, want)
            _mutes[i] = [want, now, tries + 1]


def _put_once(items):
    """Write each recorded value once, the last one listed for it winning.

    FL answers a read in the same tick with what it held before the tick, and takes a mute
    write as one pending flip against that. Writing the steps in between therefore left a mute
    that was changed twice on the wrong side (measured on FL Studio 25.2.5)."""
    last = {}
    for k, i, name, val in items:
        key = (k, i, name)
        if k == "steps" and key in last:
            merged = dict(last[key])
            merged.update(val)
            val = merged
        last[key] = val
    n = 0
    for key in last:
        n += _put_value(key[0], key[1], key[2], last[key])
    return n


def _put_back(pos):
    """Restore the values FL's undo left in place for every entry at or after this position."""
    items = []
    for row in reversed(_journal["rows"]):
        if row[2] < pos or row[5]:
            continue
        items.extend([item[0], item[1], item[2], item[3]] for item in reversed(row[4]))
        if row[4] or row[3] > pos:
            row[5] = 1
    return _put_once(items)  # newest first, so the oldest entry's value is the one kept


def _put_again(pos):
    """After a redo: write what the entries up to this position had set, and clear their mark."""
    items = []
    for row in _journal["rows"]:
        if row[5] and row[3] <= pos:
            items.extend([item[0], item[1], item[2], item[4]] for item in row[4])
            row[5] = 0
    return _put_once(items)


def _undo_walk(steps, back):
    step = getattr(general, "undoUp" if back else "undoDown")
    done = 0
    for _ in range(steps):
        was = _undo_pos()
        step()
        if _undo_pos() == was:
            break
        done += 1
    return done


def _undo_move(steps, back):
    """Step FL's history and bring along the values it does not keep.

    Returns steps moved, values written, and a note when FL logged a write as a new entry."""
    _journal_sync()
    moved = _undo_walk(steps, back)
    pos = _undo_pos()
    n = _put_back(pos) if back else (_put_again(pos) if moved else 0)
    _journal["seen"] = _undo_state()
    note = ""
    if _journal["seen"][0] != pos:  # a channel's mixer target does this
        note = "FL logged a restored value as a new undo entry, so redo is not available"
    return moved, n, note


def _op_undo(r):
    """List the journal, set a mark, or step FL's undo history back or forward."""
    act = str(r.get("a") or "list")
    _journal_sync()
    pos = _undo_pos()
    if pos is None:
        raise ValueError("this FL Studio does not report its undo history")
    out = {}
    if act == "mark":
        out["mark"] = _journal_add("mark", pos, pos)
    elif act in ("back", "forward"):
        steps = _idx(r.get("n") or 1, 1, 200, "steps")
        out["moved"], out["restored"], note = _undo_move(steps, act == "back")
        if note:
            out["note"] = note
    elif act == "to":
        ref = r.get("n")
        row = None
        for x in _journal["rows"]:
            if not x[5] and ((ref is None and x[1] == "mark") or x[0] == ref):
                row = x
        if row is None:
            raise ValueError("no such journal entry; list them first")
        if row[2] > pos:
            raise ValueError("that entry is ahead of the current undo position")
        want = pos - row[2]
        out["moved"], out["restored"], note = _undo_move(want, True)
        if out["moved"] < want:
            note = "FL's undo history ended %d steps short of that entry" % (want - out["moved"])
        if note:
            out["note"] = note
        out["to"] = row[0]
    elif act != "list":
        raise ValueError("unknown action")
    pos = _undo_pos()
    out["pos"] = pos
    out["count"] = _try(general.getUndoHistoryCount)
    out["cols"] = ["n", "what", "before", "after", "undone"]
    out["rows"] = [x[:4] + [int(x[5] or x[3] > pos)] for x in _journal["rows"][-24:]]
    return out


def _insert_max():
    fn = getattr(mixer, "getTrackCount", None)
    if fn is not None:
        n = _try(fn)
        if isinstance(n, int) and n > 0:
            return n
    return max(1, mixer.trackCount() - 2)


def _slot_max():
    ver = str(_try(ui.getVersion) or "")
    nums, cur = [], []
    for ch in ver:
        if ch.isdigit():
            cur.append(ch)
        elif cur:
            nums.append(int("".join(cur)))
            cur = []
    if cur:
        nums.append(int("".join(cur)))
    if len(nums) >= 2 and (nums[0] > 26 or (nums[0] == 26 and nums[1] >= 2)):
        return 25
    return 10


def _plain(v, places=4):
    if v is None or isinstance(v, (bool, int, str)):
        return v
    if isinstance(v, float):
        return round(v, places)
    if isinstance(v, (list, tuple)):
        return [_plain(x, places) for x in v]
    if isinstance(v, dict):
        return dict((str(k), _plain(x, places)) for k, x in v.items())
    return str(v)


# ---------------------------------------------------------------- rows

_CT = ("sampler", "hybrid", "plugin", "layer", "audio", "auto")
CH_COLS = ["i", "name", "type", "vol", "pan", "mute", "solo", "fx", "plugin"]
MX_COLS = ["i", "name", "vol", "pan", "mute", "solo", "fx", "to"]
PT_COLS = ["i", "name", "beats"]
PL_COLS = ["i", "name", "mute", "solo"]


def _ch_row(i):
    # FL Studio 21 exposes grouped channel indexes only. The useGlobalIndex
    # argument on these channels.* functions was added in API v33.
    t = channels.getChannelType(i)
    plug = plugins.getPluginName(i, -1, False, False) if t in (1, 2) else ""
    return [
        i,
        channels.getChannelName(i),
        _CT[t] if 0 <= t < len(_CT) else t,
        _r(channels.getChannelVolume(i, False)),
        _r(channels.getChannelPan(i)),
        int(channels.isChannelMuted(i)),
        int(channels.isChannelSolo(i)),
        channels.getTargetFxTrack(i),
        plug,
    ]


def _mx_row(i, n=None, slots=None):
    n = n or mixer.trackCount() - 1
    slots = slots or _slot_max()
    fx = [
        plugins.getPluginName(i, s, False, False)
        for s in range(slots)
        if mixer.isTrackPluginValid(i, s)
    ]
    to = [d for d in range(n) if d != i and mixer.getRouteSendActive(i, d)]
    return [
        i,
        mixer.getTrackName(i),
        _r(mixer.getTrackVolume(i)),
        _r(mixer.getTrackPan(i)),
        _muted(i),
        int(mixer.isTrackSolo(i)),
        ",".join(fx),
        to,
    ]


def _mx_used(i, row):
    return (
        i == 0
        or row[1] != "Insert %d" % i
        or row[4]
        or row[5]
        or row[6]
        or abs(row[2] - 0.8) > 0.006
        or abs(row[3]) > 0.006
        or row[7] != [0]
    )


def _pt_row(i):
    return [i, patterns.getPatternName(i), patterns.getPatternLength(i)]


def _pl_row(i):
    return [
        i,
        playlist.getTrackName(i),
        int(playlist.isTrackMuted(i)),
        int(playlist.isTrackSolo(i)),
    ]


def _mk_channels(everything):
    # Match the grouped indexes used by FL Studio 21's pre-v33 channel API.
    return CH_COLS, 0, channels.channelCount() - 1, _ch_row


def _mk_mixer(everything):
    count = mixer.trackCount() - 1
    # an insert still at its defaults is in use all the same when a channel plays into it
    fed = set()
    if not everything:
        for c in range(channels.channelCount()):
            fed.add(_try(channels.getTargetFxTrack, c))

    def make(i):
        row = _mx_row(i, count)
        return row if everything or i in fed or _mx_used(i, row) else None

    return MX_COLS, 0, count - 1, make


def _mk_patterns(everything):
    def make(i):
        return None if not everything and patterns.isPatternDefault(i) else _pt_row(i)

    return PT_COLS, 1, patterns.patternMax(), make


def _mk_playlist(everything):
    def make(i):
        row = _pl_row(i)
        used = row[1] != "Track %d" % i or row[2] or row[3]
        return row if everything or used else None

    return PL_COLS, 1, playlist.trackCount(), make


PG_COLS = ["i", "at", "idx", "slot", "plugin", "name", "params", "presets"]


def _mk_plugins(everything):
    where = []
    for c in range(channels.channelCount()):
        if channels.getChannelType(c) in (1, 2):
            where.append(("c", c, -1))
    slots = _slot_max()
    for t in range(mixer.trackCount() - 1):
        for s in range(slots):
            if mixer.isTrackPluginValid(t, s):
                where.append(("m", t, s))

    def make(i):
        at, idx, slot = where[i]
        glob = False  # FL Studio 21 plugin API accepts grouped channel indexes
        return [
            i,
            at,
            idx,
            slot,
            plugins.getPluginName(idx, slot, False, glob),
            plugins.getPluginName(idx, slot, True, glob),
            _try(plugins.getParamCount, idx, slot, glob) or 0,
            _try(plugins.getPresetCount, idx, slot, glob) or 0,
        ]

    return PG_COLS, 0, len(where) - 1, make


_LISTS = {
    "channels": _mk_channels,
    "mixer": _mk_mixer,
    "patterns": _mk_patterns,
    "playlist": _mk_playlist,
    "plugins": _mk_plugins,
}


def _op_list(r):
    maker = _LISTS.get(r.get("k"))
    if maker is None:
        raise ValueError("kind must be one of " + ", ".join(sorted(_LISTS)))
    cols, lo, hi, make = maker(bool(r.get("a")))
    count = _idx(r.get("n") or 50, 1, 200, "count")
    start = _idx(r.get("s") or 0, 0, 100000, "start")
    rows, nxt = [], None
    for i in range(max(start, lo), hi + 1):
        if len(rows) >= count:
            nxt = i
            break
        row = make(i)
        if row is not None:
            rows.append(row)
    return {"cols": cols, "rows": rows, "next": nxt, "max": hi}


# ---------------------------------------------------------------- set


def _check_route(send, level):
    if send is not None:
        _idx(send, 0, mixer.trackCount() - 2, "send")
    if level is not None:
        if send is None:
            raise ValueError("level needs send")
        if not float(level) < 0:  # below 0 takes the route away
            _num(level, 0, 1, "level")
            if not callable(getattr(mixer, "setRouteToLevel", None)):
                raise ValueError("send-level control requires FL Studio API v36+; this FL version can only enable or disable sends.")


def _route(i, send, level):
    if send is None:
        return
    dest = int(send)
    if level is not None and float(level) < 0:
        mixer.setRouteTo(i, dest, False)
        _try(mixer.afterRoutingChanged)
        return
    mixer.setRouteTo(i, dest, True)
    if level is not None:
        mixer.setRouteToLevel(i, dest, float(level))
    _try(mixer.afterRoutingChanged)


_SETTERS = {
    "channel": {
        "name": lambda i, v: channels.setChannelName(i, str(v)),
        "color": lambda i, v: channels.setChannelColor(i, _col(v)),
        "volume": lambda i, v: channels.setChannelVolume(
            i, _num(v, 0, 1, "volume"), midi.PIM_None
        ),
        "pan": lambda i, v: channels.setChannelPan(i, _num(v, -1, 1, "pan"), midi.PIM_None),
        "mute": lambda i, v: channels.muteChannel(i, 1 if v else 0),
        "solo": lambda i, v: _flip(channels.isChannelSolo(i), v, lambda: channels.soloChannel(i)),
        "fx": lambda i, v: channels.setTargetFxTrack(i, _idx(v, 0, _insert_max(), "fx")),
        "select": lambda i, v: channels.selectOneChannel(i) if v else None,
    },
    "mixer": {
        "name": lambda i, v: mixer.setTrackName(i, str(v)),
        "color": lambda i, v: mixer.setTrackColor(i, _col(v)),
        "volume": lambda i, v: mixer.setTrackVolume(i, _num(v, 0, 1, "volume")),
        "pan": lambda i, v: mixer.setTrackPan(i, _num(v, -1, 1, "pan")),
        "mute": lambda i, v: _mute_track(i, v),
        "solo": lambda i, v: _flip(mixer.isTrackSolo(i), v, lambda: mixer.soloTrack(i)),
        "select": lambda i, v: (
            mixer.setTrackNumber(i, midi.curfxScrollToMakeVisible) if v else None
        ),
        "stereo": lambda i, v: mixer.setTrackStereoSep(i, _num(v, -1, 1, "stereo")),
        "arm": lambda i, v: _flip(mixer.isTrackArmed(i), v, lambda: mixer.armTrack(i)),
        "polarity": lambda i, v: mixer.revTrackPolarity(i, bool(v)),
        "swap": lambda i, v: mixer.swapTrackChannels(i, bool(v)),
    },
    "pattern": {
        "name": lambda i, v: patterns.setPatternName(i, str(v)),
        "color": lambda i, v: patterns.setPatternColor(i, _col(v)),
        "select": lambda i, v: patterns.jumpToPattern(i) if v else None,
    },
    "playlist": {
        "name": lambda i, v: playlist.setTrackName(i, str(v)),
        "color": lambda i, v: playlist.setTrackColor(i, _col(v)),
        "mute": lambda i, v: playlist.muteTrack(i, 1 if v else 0),
        "solo": lambda i, v: _flip(playlist.isTrackSolo(i), v, lambda: playlist.soloTrack(i)),
        "select": lambda i, v: _flip(playlist.isTrackSelected(i), v, lambda: playlist.selectTrack(i)),
    },
}

# what a set can refuse, tried on every value before the first one is written
_CHECKS = {
    "color": _col,
    "volume": lambda v: _num(v, 0, 1, "volume"),
    "pan": lambda v: _num(v, -1, 1, "pan"),
    "stereo": lambda v: _num(v, -1, 1, "stereo"),
    "fx": lambda v: _idx(v, 0, _insert_max(), "fx"),
}

_DEFAULT_NAME = {"mixer": "Insert %d", "pattern": "Pattern %d", "playlist": "Track %d"}

# what a set overwrites and FL's own undo does not bring back
_GETTERS = {
    "channel": {
        "name": lambda i: channels.getChannelName(i),
        "color": lambda i: channels.getChannelColor(i) & 0xFFFFFF,
        "mute": lambda i: int(channels.isChannelMuted(i)),
        "fx": lambda i: channels.getTargetFxTrack(i),
    },
    "mixer": {
        "name": lambda i: mixer.getTrackName(i),
        "color": lambda i: mixer.getTrackColor(i) & 0xFFFFFF,
        "mute": lambda i: _muted(i),
        "arm": lambda i: int(mixer.isTrackArmed(i)),
    },
    "pattern": {
        "name": lambda i: patterns.getPatternName(i),
        "color": lambda i: patterns.getPatternColor(i) & 0xFFFFFF,
    },
    "playlist": {
        "name": lambda i: playlist.getTrackName(i),
        "color": lambda i: playlist.getTrackColor(i) & 0xFFFFFF,
        "mute": lambda i: int(playlist.isTrackMuted(i)),
    },
}

# frequency, gain and width of a band of the mixer's own EQ, as FL stores them (0..1)
_EQ_READ = {
    "f": lambda i, b: mixer.getEqFrequency(i, b, 0),
    "g": lambda i, b: mixer.getEqGain(i, b, 0),
    "w": lambda i, b: mixer.getEqBandwidth(i, b),
}
_EQ_WRITE = {
    "f": lambda i, b, v: mixer.setEqFrequency(i, b, v),
    "g": lambda i, b, v: mixer.setEqGain(i, b, v),
    "w": lambda i, b, v: mixer.setEqBandwidth(i, b, v),
}

_BOUNDS = {
    "channel": lambda: (0, channels.channelCount() - 1),
    "mixer": lambda: (0, mixer.trackCount() - 2),
    "pattern": lambda: (1, patterns.patternMax()),
    "playlist": lambda: (1, playlist.trackCount()),
}

_ROWS = {
    "channel": (CH_COLS, _ch_row),
    "mixer": (MX_COLS, _mx_row),
    "pattern": (PT_COLS, _pt_row),
    "playlist": (PL_COLS, _pl_row),
}


def _op_set(r):
    k = r.get("k")
    spec = _SETTERS.get(k)
    if spec is None:
        raise ValueError("kind must be one of " + ", ".join(sorted(_SETTERS)))
    lo, hi = _BOUNDS[k]()
    i = _idx(r["i"], lo, hi, k)
    props = dict(r.get("p") or {})
    send, level = None, None
    if k == "mixer":
        send, level = props.pop("send", None), props.pop("level", None)
    bad = [x for x in props if x not in spec]
    if bad:
        raise ValueError(
            "not settable on %s: %s (allowed: %s)" % (k, ", ".join(bad), ", ".join(sorted(spec)))
        )
    for name in props:
        if name in _CHECKS:
            _CHECKS[name](props[name])
    _check_route(send, level)
    _save_undo("FL MCP: set %s %d" % (k, i))
    _keep_old(k, i, props)
    _route(i, send, level)
    for name, value in props.items():
        spec[name](i, value)
    cols, row = _ROWS[k]
    out = dict(zip(cols, row(i)))
    if k == "mixer":
        out["stereo"] = _r(_try(mixer.getTrackStereoSep, i))
        out["arm"] = bool(_try(mixer.isTrackArmed, i))
        if i == 0:  # the master reads these back a tick late: answer what was written
            for name, col in (("volume", "vol"), ("pan", "pan"), ("stereo", "stereo")):
                if props.get(name) is not None:
                    out[col] = _r(float(props[name]))
    return out


# ---------------------------------------------------------------- transport / status


def _tempo():
    v = _try(mixer.getCurrentTempo, 1)
    if v is None:
        v = _try(mixer.getCurrentTempo)
    if v is None:
        return None
    return _r(v / 1000.0 if v > 1000 else v)


def _brief():
    return {
        "bpm": _tempo(),
        "play": bool(_try(transport.isPlaying)),
        "rec": bool(_try(transport.isRecording)),
        "mode": "song" if _try(transport.getLoopMode) == 1 else "pattern",
        "pos": _try(transport.getSongPosHint),
    }


def _op_ping(r):
    out = {"proto": PROTO, "ver": VERSION, "api": general.getVersion(), "fl": ui.getVersion()}
    d = _box_dir()
    if d is not None:
        out["box"] = d
        out["sum"] = "c" if _crc32 is not None else "s"
    return out


def _op_status(r):
    _feed_tempo()
    d = _brief()
    d.update(
        {
            "ce": _feed_epoch(),
            "fl": _try(ui.getVersion),
            "api": _try(general.getVersion),
            "ver": VERSION,
            "title": _try(ui.getProgTitle),
            "name": _try(lambda: general.getProjectTitle()),
            "metro": bool(_try(general.getUseMetronome)),
            "pat": _try(patterns.patternNumber),
            "ch": _try(channels.selectedChannel, True, 0, True),
            "trk": _try(mixer.trackNumber),
            "n_ch": _try(channels.channelCount, True),
            "n_pat": _try(patterns.patternCount),
            "ppq": _try(general.getRecPPQ),
            "len_bars": _try(transport.getSongLength, midi.SONGLENGTH_BARS),
            "len_ms": _try(transport.getSongLength, midi.SONGLENGTH_MS),
        }
    )
    return d


def _op_tr(r):
    a, v = r.get("a"), r.get("v")
    if a == "play":
        if not transport.isPlaying():
            transport.start()
    elif a == "pause":
        if transport.isPlaying():
            transport.start()
    elif a == "stop":
        transport.stop()
    elif a == "record":
        if v is None or bool(transport.isRecording()) != bool(v):
            transport.record()
    elif a == "loop":
        if v is None:
            transport.setLoopMode()
        else:
            want = 1 if v in (1, "song") else 0
            if transport.getLoopMode() != want:
                transport.setLoopMode()
    elif a == "metronome":
        if v is None or bool(general.getUseMetronome()) != bool(v):
            transport.globalTransport(midi.FPT_Metronome, 1)
    elif a == "tempo":
        bpm = _num(v, 10, 522, "tempo")
        fn = getattr(mixer, "setCurrentTempo", None)
        if callable(fn):
            fn(float(bpm))
        else:
            general.processRECEvent(
                midi.REC_Tempo, int(round(bpm * 1000)), midi.REC_Control | midi.REC_UpdateControl
            )
    elif a == "position":
        bar = _num(v, 1, 100000, "bar")
        transport.setSongPos(int(round((bar - 1) * general.getRecPPB())), midi.SONGLENGTH_ABSTICKS)
    elif a == "save":
        transport.globalTransport(midi.FPT_Save, 1)
    elif a == "savenew":
        transport.globalTransport(midi.FPT_SaveNew, 1)
    elif a in ("undo", "redo"):
        if _undo_pos() is None:
            general.undo()
        else:
            _undo_move(_idx(v or 1, 1, 200, "steps"), a == "undo")
    else:
        raise ValueError("unknown action")
    return _brief()


# ---------------------------------------------------------------- steps / params / roll


def _op_steps(r):
    c = _idx(r["c"], 0, channels.channelCount() - 1, "channel")
    n = _idx(r.get("n") or 16, 1, 256, "length")
    off = [_idx(s, 0, 511, "step") for s in r.get("off") or ()]
    on = [_idx(s, 0, 511, "step") for s in r.get("on") or ()]
    touched = off + on
    vel, pit = r.get("vel"), r.get("pit")
    vel = None if vel is None else _idx(vel, 0, 127, "velocity")
    pit = None if pit is None else _idx(pit, 0, 127, "pitch")
    p = _idx(r.get("p") or 0, 0, patterns.patternMax(), "pattern")
    if p > 0 and p != patterns.patternNumber():
        patterns.jumpToPattern(p)
    pat = patterns.patternNumber()
    lit = [s for s in range(512) if channels.getGridBit(c, s)] if r.get("clear") else []
    if touched or r.get("clear"):  # a read leaves FL's undo history alone
        _save_undo("FL MCP: steps ch %d" % c)
        _keep_steps(c, lit + touched)
    for s in lit:
        channels.setGridBit(c, s, False)
    for s in off:
        channels.setGridBit(c, s, False)
    for s in on:
        channels.setGridBit(c, s, True)
        if vel is not None:
            channels.setStepParameterByIndex(c, pat, s, midi.pVelocity, vel)
        if pit is not None:
            channels.setStepParameterByIndex(c, pat, s, midi.pPitch, pit)
    return {
        "pat": pat,
        "ch": c,
        "n": n,
        "on": [s for s in range(n) if channels.getGridBit(c, s)],
    }


# ---------------------------------------------------------------- plugin parameters

_UNITS = {
    "db": ("db", 1.0),
    "hz": ("hz", 1.0),
    "khz": ("hz", 1000.0),
    "ms": ("ms", 1.0),
    "sec": ("ms", 1000.0),
    "s": ("ms", 1000.0),
    "%": ("%", 1.0),
    "st": ("st", 1.0),
    "semitones": ("st", 1.0),
    "semitone": ("st", 1.0),
    "ct": ("ct", 1.0),
    "cents": ("ct", 1.0),
    "cent": ("ct", 1.0),
    "x": ("x", 1.0),
    ":1": ("ratio", 1.0),
    "oct": ("oct", 1.0),
    "bpm": ("bpm", 1.0),
}
_UNIT_KEYS = sorted(_UNITS, key=len, reverse=True)
_TOL = {"db": 0.15, "hz": 1.0, "ms": 0.5, "%": 0.6, "st": 0.2, "ct": 1.0, "ratio": 0.1, "x": 0.05}


def _scan_number(s):
    n = len(s)
    for i in range(n):
        c = s[i]
        digit_next = i + 1 < n and (
            s[i + 1].isdigit() or (s[i + 1] == "." and i + 2 < n and s[i + 2].isdigit())
        )
        if (
            c.isdigit()
            or (c == "." and i + 1 < n and s[i + 1].isdigit())
            or (c in "+-" and digit_next)
        ):
            j, dot = i + 1, c == "."
            while j < n and (s[j].isdigit() or (s[j] == "." and not dot)):
                dot = dot or s[j] == "."
                j += 1
            try:
                return float(s[i:j]), s[j:]
            except ValueError:
                return None
    return None


def _infinite(low):
    """Whether a value text says infinity ('-inf dB'), and not 'Info' or 'Infinite'."""
    i = low.find("inf")
    alone = i >= 0 and not low[max(0, i - 1) : i].isalpha() and not low[i + 3 : i + 4].isalpha()
    return alone or "infinity" in low or "\u221e" in low


def _parse_text(text):
    """A plugin's value text as (number, unit): '2.5 kHz' -> (2500.0, 'hz')."""
    s = str(text).strip()
    if not s:
        return None
    low = s.lower()
    if _infinite(low):
        return (-120.0 if "-" in low else 120.0), "db"
    got = _scan_number(s)
    if got is None:
        return None
    value, rest = got
    if s[:1] in "LlRr" and s[1:2] in " 0123456789":  # pan readouts: L 50% / R 30%
        value = -abs(value) if s[0] in "Ll" else abs(value)
    rest = rest.lower().replace(" ", "")
    if value == 1.0 and rest.startswith(":"):
        rhs = _scan_number(rest[1:])
        if rhs is not None and not rhs[1]:
            return rhs[0], "ratio"
    for key in _UNIT_KEYS:
        if rest.startswith(key):
            unit, scale = _UNITS[key]
            return value * scale, unit
    return value, ""


def _key(text):
    return "".join(ch for ch in str(text or "").lower() if ch.isalnum())


def _plug_ref(r):
    t = r.get("t")
    if t == "channel":
        i = _idx(r["i"], 0, channels.channelCount() - 1, "channel")
        slot, glob = -1, False  # grouped Channel Rack index works on API v30
    elif t == "mixer":
        i = _idx(r["i"], 0, mixer.trackCount() - 2, "track")
        slots = _slot_max()
        if r.get("s") is None:
            raise ValueError("mixer needs slot 0-%d" % (slots - 1))
        slot, glob = _idx(r["s"], 0, slots - 1, "slot"), False
    else:
        raise ValueError("target must be channel or mixer")
    if not plugins.isValid(i, slot, glob):
        raise ValueError("no plugin there")
    return i, slot, glob


def _tokens(text):
    out, buf = [], []
    for ch in str(text or "").lower():
        if ch.isalnum():
            buf.append(ch)
        elif buf:
            out.append("".join(buf))
            buf = []
    if buf:
        out.append("".join(buf))
    return out


def _param_index(i, slot, glob):
    count = plugins.getParamCount(i, slot, glob)
    out = []
    for k in range(count):
        name = plugins.getParamName(k, i, slot, glob)
        key = _key(name)
        if key:
            out.append((k, name, key))
    return count, out


def _find_param(i, slot, glob, ref, cache=None):
    """A parameter index from an index or a name (exact, prefix, substring, then tokens)."""
    count = cache[0] if cache is not None else plugins.getParamCount(i, slot, glob)
    if (isinstance(ref, int) and not isinstance(ref, bool)) or str(ref).strip().isdigit():
        return _idx(int(ref), 0, count - 1, "param")
    want = _key(ref)
    toks = _tokens(ref)
    if not want:
        raise ValueError("param needs an index or a name")
    named = cache[1] if cache is not None else _param_index(i, slot, glob)[1]
    exact, starts, within, tok_all = [], [], [], []
    for k, name, key in named:
        if key == want:
            exact.append(k)
        elif key.startswith(want):
            starts.append(k)
        elif want in key:
            within.append(k)
        elif len(toks) > 1 and all(t in key for t in toks):
            tok_all.append(k)
    for group in (exact, starts, within, tok_all):
        if len(group) == 1:
            return group[0]
        if group:
            names = ", ".join(
                "%d %s" % (k, plugins.getParamName(k, i, slot, glob)) for k in group[:8]
            )
            raise ValueError("'%s' matches several parameters: %s" % (ref, names))
    close = ["%d %s" % (k, name) for k, name, key in named if toks and any(t in key for t in toks)][
        :6
    ]
    if not close:
        close = ["%d %s" % (k, name) for k, name, _ in named[:6]]
    if close:
        raise ValueError("no parameter named '%s'; try: %s" % (ref, ", ".join(close)))
    raise ValueError("no parameter named '%s'; list them with find" % ref)


def _shown(i, slot, glob, p):
    return plugins.getParamValueString(p, i, slot, glob)


def _param_row(i, slot, glob, p):
    return [
        p,
        plugins.getParamName(p, i, slot, glob),
        _r(plugins.getParamValue(p, i, slot, glob)),
        _shown(i, slot, glob, p),
    ]


def _target(value, unit):
    """The wanted real value as (number, canonical unit) from a number or a text like '-6 dB'."""
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        got = (float(value), "")
    else:
        got = _parse_text(value)
        if got is None:
            raise ValueError("cannot read '%s' as a value with a unit" % value)
    unit = str(unit or "").lower()
    if unit:
        key = unit if unit in _UNITS else None
        if key is None:
            raise ValueError("unknown unit " + unit)
        canon = _UNITS[key]
        if got[1]:
            if got[1] != canon[0]:
                raise ValueError("value is in %s, not %s" % (got[1], unit))
            return got[0], canon[0]
        return got[0] * canon[1], canon[0]
    return got


def _one_to(text):
    """True for a ratio written 1:4, False for 4:1, 1:1 and anything that is not a ratio."""
    head, sep, tail = str(text).replace(" ", "").partition(":")
    a, b = _scan_number(head), _scan_number(tail)
    return bool(sep and a and b and a[0] == 1.0 and not a[1] and b[0] != 1.0)


def _solve_param(i, slot, glob, p, want, unit, one_to=False):
    """Set parameter p so that its own value text shows `want`: sample, bracket, bisect, verify."""
    start = plugins.getParamValue(p, i, slot, glob)

    def put(x):
        plugins.setParamValue(x, p, i, slot, midi.PIM_None, glob)
        text = _shown(i, slot, glob, p)
        got = _parse_text(text)
        return None if got is None else (got[0], got[1], _one_to(text))

    try:
        text = _shown(i, slot, glob, p)
        first = _parse_text(text)
        if first is None:
            raise ValueError("this plugin does not show the value as text; use value 0-1")
        if unit and first[1] and unit != first[1]:
            raise ValueError("the parameter is in %s, not %s" % (first[1], unit))
        tol = max(abs(want) * 0.02, _TOL.get(unit or first[1], 0.01))
        # 1:4 and 4:1 read as the same number, so only the same form counts as already there
        if abs(first[0] - want) <= tol / 8 and _one_to(text) == one_to:
            return True
        shown = []
        for k in range(17):
            got = put(k / 16.0)
            if got is not None:
                shown.append((k / 16.0, got[0], got[2]))
        if len(shown) < 3:
            raise ValueError("the value text is not numeric")
    except Exception:
        plugins.setParamValue(start, p, i, slot, midi.PIM_None, glob)
        raise
    # a control that shows both 1:4 and 4:1 runs from expansion to compression: 1:4 is a quarter
    both = any(inv for _, _, inv in shown) and any(v != 1.0 and not inv for _, v, inv in shown)

    def real(v, inv):
        return 1.0 / v if both and inv and v else v

    samples = [(x, real(v, inv)) for x, v, inv in shown]
    tol = max(abs(want) * 0.02, _TOL.get(unit or first[1], 0.01))
    if both and one_to and want:
        tol /= want * want  # the same tolerance on the inverted scale
        want = 1.0 / want
    best = min(samples, key=lambda sv: abs(sv[1] - want))
    x_best, v_best = best
    try:
        for (x1, v1), (x2, v2) in zip(samples, samples[1:]):
            if (v1 - want) * (v2 - want) <= 0 and v1 != v2:
                a, b, rising = x1, x2, v2 > v1
                for _ in range(20):
                    mid = (a + b) / 2
                    got = put(mid)
                    if got is None:
                        break
                    got = (real(got[0], got[2]), got[1])
                    if abs(got[0] - want) < abs(v_best - want):
                        x_best, v_best = mid, got[0]
                    if abs(got[0] - want) <= tol / 8:  # as close as the plugin can show
                        break
                    if (got[0] < want) == rising:
                        a = mid
                    else:
                        b = mid
                break
        plugins.setParamValue(x_best, p, i, slot, midi.PIM_None, glob)
    except Exception:
        _try(plugins.setParamValue, start, p, i, slot, midi.PIM_None, glob)
        raise
    return abs(v_best - want) <= tol * 2


def _plug_eid(i, slot, offset):
    pid = _try(mixer.getTrackPluginId, i, slot)
    return None if pid is None or pid < 0 else pid + offset


def _slot_mix_get(i, slot):
    fn = getattr(mixer, "getPluginMixLevel", None)
    if fn is not None:
        v = _try(fn, i, slot)
        if isinstance(v, (int, float)) and 0.0 <= v <= 1.0:
            return float(v)
    eid = _plug_eid(i, slot, _REC_PLUG_MIX)
    if eid is None:
        return None
    v = _try(device.getLinkedValue, eid)
    if v is not None and 0.0 <= v <= 1.0:
        return float(v)
    raw = _try(general.processRECEvent, eid, 0, midi.REC_GetValue)
    if raw is None or raw < 0:
        return None
    if raw > 12800:
        return max(0.0, min(1.0, raw / float(midi.FromMIDI_Max)))
    return max(0.0, min(1.0, raw / 12800.0))


def _slot_mix_set(i, slot, val):
    fn = getattr(mixer, "setPluginMixLevel", None)
    if callable(fn):
        fn(i, slot, float(val), midi.PIM_None)
        return
    eid = _plug_eid(i, slot, _REC_PLUG_MIX)
    if eid is None:
        raise ValueError("cannot address mixer slot mix")
    general.processRECEvent(
        eid,
        int(round(val * midi.FromMIDI_Max)),
        midi.REC_MIDIController | midi.REC_UpdateControl,
    )


def _slot_mute_get(i, slot):
    eid = _plug_eid(i, slot, _REC_PLUG_MUTE)
    if eid is None:
        return None
    v = _try(device.getLinkedValue, eid)
    if v is not None and 0.0 <= v <= 1.0:
        return v < 0.5
    raw = _try(general.processRECEvent, eid, 0, midi.REC_GetValue)
    return None if raw is None or raw < 0 else not bool(raw)


def _slot_mute_set(i, slot, muted):
    eid = _plug_eid(i, slot, _REC_PLUG_MUTE)
    if eid is None:
        raise ValueError("cannot address mixer slot mute")
    general.processRECEvent(eid, 0 if muted else 1, midi.REC_SetAll)


def _parse_toggle(item, on_words, off_words, default=None):
    if item.get("v") is not None:
        return bool(_num(item["v"], 0, 1, "value") >= 0.5)
    if item.get("r") is not None:
        s = str(item["r"]).strip().lower()
        if s in on_words:
            return True
        if s in off_words:
            return False
        raise ValueError("expected one of %s / %s, got '%s'" % (on_words[0], off_words[0], s))
    if default is not None:
        return default
    raise ValueError("give value (0 or 1) or real")


def _set_wrapper(i, slot, glob, key, item):
    if key == "fl:focus":
        on = _parse_toggle(
            item, ("1", "true", "on", "yes", "focus"), ("0", "false", "off", "no"), True
        )
        if on:
            if slot == -1:
                channels.focusEditor(i)
            else:
                mixer.focusEditor(i, slot)
        return [-1, "fl:focus", 1.0 if on else 0.0, "Focused" if on else "Off", 1]
    if slot == -1:
        raise ValueError("%s applies to mixer effect slots only" % key)
    if key == "fl:mix":
        if item.get("r") is not None:
            want, unit = _target(item["r"], item.get("u"))
            if unit not in ("", "%"):
                raise ValueError("fl:mix expects 0-1 or %")
            val = _num(want / 100.0 if unit == "%" else want, 0, 1, "fl:mix")
        elif item.get("v") is not None:
            val = _num(item["v"], 0, 1, "fl:mix")
        else:
            raise ValueError("give value (0-1) or real ('50%%') for fl:mix")
        _slot_mix_set(i, slot, val)
        got = _slot_mix_get(i, slot)
        return [
            -1,
            "fl:mix",
            None if got is None else _r(got),
            "Unknown" if got is None else "%d%%" % round(got * 100),
            1,
        ]
    if key == "fl:mute":
        mute = _parse_toggle(
            item,
            ("1", "true", "on", "yes", "mute", "muted", "bypass"),
            ("0", "false", "off", "no", "unmute", "active"),
        )
        _slot_mute_set(i, slot, mute)
        got = _slot_mute_get(i, slot)
        return [
            -2,
            "fl:mute",
            None if got is None else (1.0 if got else 0.0),
            "Unknown" if got is None else ("Muted" if got else "Active"),
            1,
        ]
    if key == "fl:slots":
        enable = _parse_toggle(
            item,
            ("1", "true", "on", "yes", "enable", "enabled"),
            ("0", "false", "off", "no", "disable", "disabled"),
        )
        mixer.enableTrackSlots(i, enable)
        got = bool(mixer.isTrackSlotsEnabled(i))
        return [-3, "fl:slots", 1.0 if got else 0.0, "On" if got else "Off", 1]
    raise ValueError("unknown wrapper control '%s'; use fl:mix, fl:mute, fl:slots, fl:focus" % key)


def _set_one(i, slot, glob, item, cache=None):
    ref = item.get("p")
    if isinstance(ref, str) and ref.strip().lower().startswith("fl:"):
        return _set_wrapper(i, slot, glob, ref.strip().lower(), item)
    p = _find_param(i, slot, glob, ref, cache=cache)
    ok = True
    if item.get("r") is not None:
        want, unit = _target(item["r"], item.get("u"))
        ok = _solve_param(i, slot, glob, p, want, unit, _one_to(item["r"]))
    elif item.get("v") is not None:
        plugins.setParamValue(_num(item["v"], 0, 1, "value"), p, i, slot, midi.PIM_None, glob)
    else:
        raise ValueError("give value (0-1) or real (a number with a unit)")
    return _param_row(i, slot, glob, p) + [int(ok)]


def _preset_names(i, slot, glob, start, count):
    total = plugins.getPresetCount(i, slot, glob)
    start = _idx(start, 0, total, "start")
    count = _idx(count, 1, 120, "limit")
    return total, [
        [k, plugins.getName(i, slot, midi.FPN_Preset, k, glob)]
        for k in range(start, min(total, start + count))
    ]


def _current_preset(i, slot, glob):
    return plugins.getName(i, slot, midi.FPN_Preset, midi.GPN_GetCurrentPreset, glob)


def _op_preset(i, slot, glob, r):
    total = plugins.getPresetCount(i, slot, glob)
    if total <= 0:
        raise ValueError("this plugin has no internal presets")
    names = [plugins.getName(i, slot, midi.FPN_Preset, k, glob) for k in range(total)]
    here = _current_preset(i, slot, glob)
    at = names.index(here) if here in names else None
    steps = r.get("d")
    if r.get("q"):
        want = _key(r["q"])
        hits = [k for k, n in enumerate(names) if _key(n) == want]
        hits = hits or [k for k, n in enumerate(names) if want in _key(n)]
        if not hits:
            raise ValueError("no preset matches '%s' (list them with a=presets)" % r["q"])
        if at is None and here:
            raise ValueError("cannot tell which preset is loaded; step with d instead")
        # a plugin that names no preset yet takes its first step forward to the first one
        steps = hits[0] - (-1 if at is None else at)
    steps = _idx(steps or 0, -total, total, "steps")
    for _ in range(abs(steps)):
        if steps > 0:
            plugins.nextPreset(i, slot, glob)
        else:
            plugins.prevPreset(i, slot, glob)
    # FL names the new preset on its next tick, so the answer takes the name from the list.
    # With no preset named, a step forward starts before the first and a step back after the last.
    if at is None and not here:
        at = -1 if steps > 0 else 0
    if steps and at is not None:
        here = names[(at + steps) % total]
    return {"preset": here, "count": total, "moved": steps}


def _named_series(i, slot, glob, flag, cap):
    rows = []
    for k in range(cap):
        name = _try(plugins.getName, i, slot, flag, k, glob)
        if not name:
            break
        rows.append([k, name])
    return rows


def _note_names(i, slot, glob, limit):
    rows = []
    for note in range(128):
        name = _try(plugins.getName, i, slot, midi.FPN_Semitone, note, glob)
        if name:
            rows.append([note, name])
            if len(rows) >= limit:
                break
    return rows


def _track_slots_io(trk):
    rows = []
    for s in range(_slot_max()):
        if plugins.isValid(trk, s, False):
            muted = _slot_mute_get(trk, s)
            mix = _slot_mix_get(trk, s)
            rows.append(
                [
                    s,
                    plugins.getPluginName(trk, s, True, False),
                    None if muted is None else int(muted),
                    None if mix is None else _r(mix),
                ]
            )
    return rows


def _track_sends(trk, n_trk):
    out = []
    for d in range(n_trk):
        if d != trk and _try(mixer.getRouteSendActive, trk, d):
            get_level = getattr(mixer, "getRouteToLevel", None)
            lvl = _try(get_level, trk, d) if callable(get_level) else None
            out.append([d, mixer.getTrackName(d), None if lvl is None else _r(lvl)])
            if len(out) >= 32:
                break
    return out


def _plug_io(i, slot, glob):
    n_trk = mixer.trackCount() - 1
    out = {
        "kind": "channel" if slot == -1 else "mixer",
        "params": plugins.getParamCount(i, slot, glob),
        "presets": plugins.getPresetCount(i, slot, glob),
        "preset": _try(_current_preset, i, slot, glob),
        "out_ctrls": _named_series(i, slot, glob, midi.FPN_OutCtrl, 32),
        "out_voices": _named_series(i, slot, glob, midi.FPN_OutVoice, 16),
        "notes": _note_names(i, slot, glob, 48),
    }
    if slot == -1:
        trk = _try(channels.getTargetFxTrack, i)
        if trk is None:
            trk = 0
        out.update(
            {
                "channel": i,
                "channel_name": channels.getChannelName(i),
                "channel_type": channels.getChannelType(i),
                "midi_in_port": _try(channels.getChannelMidiInPort, i),
                "activity": _r(_try(channels.getActivityLevel, i) or 0.0),
                "target_track": trk,
                "target_track_name": _try(mixer.getTrackName, trk),
                "track_slots_enabled": _try(mixer.isTrackSlotsEnabled, trk),
                "fx_slots": _track_slots_io(trk),
                "sends": _track_sends(trk, n_trk),
            }
        )
    else:
        in_chans = [
            [c, channels.getChannelName(c)]
            for c in range(channels.channelCount())
            if _try(channels.getTargetFxTrack, c) == i
        ][:32]
        slot_muted = _slot_mute_get(i, slot)
        slot_mix = _slot_mix_get(i, slot)
        in_trks = []
        for s in range(n_trk):
            if s != i and _try(mixer.getRouteSendActive, s, i):
                get_level = getattr(mixer, "getRouteToLevel", None)
                lvl = _try(get_level, s, i) if callable(get_level) else None
                in_trks.append([s, mixer.getTrackName(s), None if lvl is None else _r(lvl)])
                if len(in_trks) >= 32:
                    break
        out.update(
            {
                "track": i,
                "track_name": mixer.getTrackName(i),
                "slot": slot,
                "muted": slot_muted,
                "mix": None if slot_mix is None else _r(slot_mix),
                "track_slots_enabled": _try(mixer.isTrackSlotsEnabled, i),
                "automation_enabled": _try(mixer.isTrackAutomationEnabled, i, slot),
                "in_channels": in_chans,
                "in_tracks": in_trks,
                "fx_slots": _track_slots_io(i),
                "sends": _track_sends(i, n_trk),
            }
        )
    return out


def _op_param(r):
    i, slot, glob = _plug_ref(r)
    act = r.get("a") or ("many" if r.get("set") else "set" if r.get("p") is not None else "list")
    out = {
        "plugin": plugins.getPluginName(i, slot, False, glob),
        "name": plugins.getPluginName(i, slot, True, glob),
    }
    if act == "info":
        out.update(
            {
                "params": plugins.getParamCount(i, slot, glob),
                "presets": plugins.getPresetCount(i, slot, glob),
                "preset": _try(_current_preset, i, slot, glob),
            }
        )
    elif act == "io":
        out.update(_plug_io(i, slot, glob))
    elif act == "set":
        _save_undo("FL MCP: param set")
        out["param"] = _set_one(i, slot, glob, r)
    elif act == "many":
        items = r.get("set") or []
        if len(items) > 40:
            raise ValueError("at most 40 parameters per call")
        need_idx = any(
            isinstance(it.get("p"), str)
            and not it.get("p", "").strip().isdigit()
            and not it.get("p", "").strip().lower().startswith("fl:")
            for it in items
        )
        cache = _param_index(i, slot, glob) if need_idx else None
        _save_undo("FL MCP: param batch")
        done = []
        for n, item in enumerate(items):
            try:
                done.append(_set_one(i, slot, glob, item, cache=cache))
            except Exception as exc:
                raise ValueError("item %d (%s): %s" % (n, item.get("p"), exc)) from None
        out["params"] = done
        out["cols"] = ["i", "name", "val", "text", "ok"]
    elif act == "presets":
        total, rows = _preset_names(
            i, slot, glob, r.get("st") or 0, _idx(r.get("n") or 40, 1, 120, "limit")
        )
        out.update(
            {
                "count": total,
                "cols": ["i", "name"],
                "rows": rows,
                "cur": _try(_current_preset, i, slot, glob),
            }
        )
    elif act == "preset":
        out.update(_op_preset(i, slot, glob, r))
    elif act == "enum":
        p = _find_param(i, slot, glob, r.get("p"))
        steps = _idx(r.get("n") or 25, 2, 65, "steps")
        _save_undo("FL MCP: param enum")
        start_v = plugins.getParamValue(p, i, slot, glob)
        seen_txt = {}
        options = []
        try:
            for k in range(steps):
                x = k / float(steps - 1)
                plugins.setParamValue(x, p, i, slot, midi.PIM_None, glob)
                txt = _shown(i, slot, glob, p)
                if txt not in seen_txt:
                    seen_txt[txt] = _r(x)
                    options.append([_r(x), txt])
        finally:
            plugins.setParamValue(start_v, p, i, slot, midi.PIM_None, glob)
        out.update(
            {
                "param": _param_row(i, slot, glob, p),
                "options": options,
                "cols": ["val", "text"],
            }
        )
    elif act == "list":
        find = _key(r.get("f"))
        limit = _idx(r.get("n") or 40, 1, 120, "limit")
        count = plugins.getParamCount(i, slot, glob)
        start = _idx(r.get("st") or 0, 0, count, "start")
        rows, nxt = [], None
        for k in range(start, count):
            name = plugins.getParamName(k, i, slot, glob)
            if name and (not find or find in _key(name)):
                if len(rows) >= limit:
                    nxt = k
                    break
                rows.append(_param_row(i, slot, glob, k))
        out.update(
            {"count": count, "cols": ["i", "name", "val", "text"], "rows": rows, "next": nxt}
        )
    else:
        raise ValueError("unknown action")
    return out


def _op_roll(r):
    c = _idx(r.get("c", -1), -1, channels.channelCount() - 1, "channel")
    p = _idx(r.get("p") or 0, 0, patterns.patternMax(), "pattern")
    if p > 0:
        patterns.jumpToPattern(p)
    if c >= 0:
        target = c
        prev = _try(channels.selectedChannel, True, 0)
        channels.selectOneChannel(target)
        # FL does not retarget an already-open Piano Roll on selectOneChannel; reopen it cleanly.
        if ui.getVisible(midi.widPianoRoll) and prev != target:
            ui.hideWindow(midi.widPianoRoll)
    if not ui.getVisible(midi.widPianoRoll):
        ui.showWindow(midi.widPianoRoll)
    _try(ui.setFocused, midi.widPianoRoll)
    return {
        "pat": patterns.patternNumber(),
        "ch": channels.selectedChannel(True, 0),
        "ppq": general.getRecPPQ(),
    }


# ---------------------------------------------------------------- real units, metering, batches


def _db(x):
    return round(max(-120.0, float(x)), 2)


def _solve(setter, getter, target, tol, lo=0.0, hi=1.0):
    """Find the normalised value whose real-unit read-back matches `target` (monotonic rising)."""
    a, b = lo, hi
    mid, val = a, None
    for _ in range(24):
        mid = (a + b) / 2
        setter(mid)
        val = getter()
        if abs(val - target) <= tol:
            break
        if val < target:
            a = mid
        else:
            b = mid
    return mid, val


def _fader_for(db):
    """Where a mixer fader stands for a level in dB.

    FL's law, exact on FL Studio 25.2.5 for the inserts and the master:
    gain = (11^(v / 0.8) - 1) / 10, so 0.8 is 0 dB and 1.0 is +5.59 dB."""
    v = 0.8 * math.log(1.0 + 10.0 * 10.0 ** (db / 20.0)) / math.log(11.0)
    return max(0.0, min(1.0, v))


def _fader_db(v):
    gain = (11.0 ** (v / 0.8) - 1.0) / 10.0
    return 20.0 * math.log10(gain) if gain > 1e-6 else -120.0


def _by_law(setter, getter, raw, v, target, tol, shown, key=None):
    """Write v, where FL's own law puts `target`, and return (v, what it reads in real units).

    The master shows a write to its fader or EQ only in the next request: a search by
    read-back saw the old value at every step and ended at one end. Where FL does not show
    the write yet, `shown` (the law's value for v) is the answer; where it shows a value
    that is not the target, this FL has another law and the search runs."""
    was = raw()
    setter(v)
    if abs(v - was) < 1e-4 or abs(raw() - v) > 1e-4:
        if key is not None:
            _late[key] = v  # the journal's "after", for a redo
        return v, shown
    got = getter()
    if abs(got - target) > tol and 0.0 < v < 1.0:
        return _solve(setter, getter, target, tol)
    return v, got


def _gain_track(i, r):
    """A mixer fader by FL's law, checked against FL where FL reads the write back."""
    setter, getter = lambda x: mixer.setTrackVolume(i, x), lambda: mixer.getTrackVolume(i, 1)
    if r.get("db") is not None:
        db = _num(r["db"], -90, 12, "db")
    else:
        db = max(-90.0, min(12.0, max(-120.0, getter()) + _num(r["d"], -60, 60, "d")))
    if math is None:
        return _solve(setter, getter, db, 0.05) + (db,)
    v = _fader_for(db)
    at = _by_law(setter, getter, lambda: mixer.getTrackVolume(i), v, db, 0.05, _fader_db(v))
    return at + (db,)


def _eq_hz(i, b, hz):
    """A band's frequency. FL's law on 25.2.5: hz = 10 + 159.9 * (101^v - 1), 16 kHz at 1."""
    setter, getter = lambda x: mixer.setEqFrequency(i, b, x), lambda: mixer.getEqFrequency(i, b, 1)
    if math is None:
        return _solve(setter, getter, hz, hz * 0.01)[1]
    v = max(0.0, min(1.0, math.log(1.0 + (hz - 10.0) / 159.9) / math.log(101.0)))
    shown, key = 10.0 + 159.9 * (101.0**v - 1.0), ("eq", i, "f%d" % b)
    raw = _EQ_READ["f"]
    return _by_law(setter, getter, lambda: raw(i, b), v, hz, hz * 0.01, shown, key)[1]


def _eq_db(i, b, db):
    """A band's gain. FL's law: 18 dB either side of the middle, in a straight line."""
    setter, getter = lambda x: mixer.setEqGain(i, b, x), lambda: mixer.getEqGain(i, b, 1)
    v = max(0.0, min(1.0, 0.5 + db / 36.0))
    shown, key = (v - 0.5) * 36.0, ("eq", i, "g%d" % b)
    raw = _EQ_READ["g"]
    return _by_law(setter, getter, lambda: raw(i, b), v, db, 0.05, shown, key)[1]


def _op_gain(r):
    """Set a fader to a level in dB; the exact curve is found by reading the dB value back."""
    k = r.get("t")
    if k == "mixer":
        i = _idx(r["i"], 0, mixer.trackCount() - 2, "track")
        mid, got, db = _gain_track(i, r)
        return {"v": _r(mid), "db": _db(got), "clamped": abs(got - db) > 0.25}
    elif k == "channel":
        i = _idx(r["i"], 0, channels.channelCount() - 1, "channel")
        setter, getter = (
            lambda x: channels.setChannelVolume(i, x, midi.PIM_None),
            lambda: channels.getChannelVolume(i, True),
        )
    else:
        raise ValueError("target must be mixer or channel")
    # "db" is absolute; "d" changes the current level by that many dB
    db = (
        _num(r["db"], -90, 12, "db")
        if r.get("db") is not None
        else max(-90.0, min(12.0, getter() + _num(r["d"], -60, 60, "d")))
    )
    mid, got = _solve(setter, getter, db, 0.05)
    return {"v": _r(mid), "db": _db(got), "clamped": abs(got - db) > 0.25}


def _op_eq(r):
    """Built-in mixer EQ, when exposed by this FL Studio API build."""
    required = ["getEqBandCount", "getEqBandwidth", "setEqBandwidth"]
    if r.get("f") is not None:
        required.extend(["getEqFrequency", "setEqFrequency"])
    if r.get("g") is not None:
        required.extend(["getEqGain", "setEqGain"])
    missing = [name for name in required if not callable(getattr(mixer, name, None))]
    if missing:
        raise ValueError(
            "Built-in mixer EQ is not exposed by this FL Studio API (%s). "
            "Use an EQ plugin through fl_param instead." % ", ".join(missing)
        )
    i = _idx(r["i"], 0, mixer.trackCount() - 2, "track")
    b = _idx(r["b"], 0, mixer.getEqBandCount() - 1, "band")
    freq = None if r.get("f") is None else _num(r["f"], 20, 20000, "frequency")
    gain = None if r.get("g") is None else _num(r["g"], -24, 24, "gain")
    width = None if r.get("w") is None else _num(r["w"], 0, 1, "bandwidth")
    keys = [key for key, value in (("f", freq), ("g", gain), ("w", width)) if value is not None]
    if keys:
        # an undo level of its own, so a rollback knows this move came after the checkpoint
        _save_undo("FL MCP: eq %d" % i)
        _keep_eq(i, b, keys)
    out = {"b": b}
    if freq is not None:
        out["f"] = round(_eq_hz(i, b, freq), 1)
    if gain is not None:
        out["g"] = _db(_eq_db(i, b, gain))
    if width is not None:
        mixer.setEqBandwidth(i, b, width)
    out["w"] = _r(mixer.getEqBandwidth(i, b))
    if i == 0 and width is not None:  # the master shows it in the next request
        _late[("eq", 0, "w%d" % b)] = width
        out["w"] = _r(width)
    return out


def _op_peaks(r):
    """Each track's value on FL's meter scale (the host turns it into dBFS) and, as "m", the
    linear peak of what leaves the master. With "lr" the left and right value of each instead."""
    ts = [_idx(t, 0, mixer.trackCount() - 2, "track") for t in r["t"][:64]]
    if r.get("lr"):
        out = {"lr": [[round(float(mixer.getTrackPeaks(t, s)), 4) for s in (0, 1)] for t in ts]}
    else:
        out = {"p": [round(float(mixer.getTrackPeaks(t, 2)), 4) for t in ts]}
    last = getattr(mixer, "getLastPeakVol", None)
    sides = [_try(last, 0), _try(last, 1)] if last else []
    if sides and all(isinstance(v, (int, float)) for v in sides):
        out["m"] = round(float(max(sides)), 5)
    return out


def _op_markers(r):
    markers = r.get("m")
    if not isinstance(markers, (list, tuple)) or len(markers) > 64:
        raise ValueError("markers must be a list of at most 64 entries")
    prepared = []
    for item in markers:
        if not isinstance(item, (list, tuple)) or len(item) != 2:
            raise ValueError("each marker must contain [ticks, name]")
        ticks = _idx(item[0], 0, 10**9, "time")
        name = str(item[1])[:40]
        prepared.append((ticks, name))
    for ticks, name in prepared:
        arrangement.addAutoTimeMarker(ticks, name)
    return {"n": len(prepared)}


def _notes_settle():
    now = _clock()
    keep = []
    for index, note, due in _pending_notes:
        if now >= due:
            channels.midiNoteOn(index, note, 0)
        else:
            keep.append((index, note, due))
    _pending_notes[:] = keep


def _notes_off():
    for index, note, due in list(_pending_notes):
        try:
            channels.midiNoteOn(index, note, 0)
        except Exception:
            pass
    _pending_notes[:] = []


def _op_note(r):
    if _clock is None:
        raise ValueError("timed note preview requires the FL script clock")
    c = _idx(r["c"], 0, channels.channelCount() - 1, "channel")
    index = channels.getChannelIndex(c)
    note = _idx(r["n"], 0, 127, "note")
    velocity = _idx(r.get("v", 100), 0, 127, "velocity")
    if velocity == 0:
        channels.midiNoteOn(index, note, 0)
        _pending_notes[:] = [x for x in _pending_notes if x[:2] != (index, note)]
        return {"c": c, "note": note, "off": True}
    duration_ms = _num(r.get("d", 120), 10, 5000, "duration_ms")
    _pending_notes[:] = [x for x in _pending_notes if x[:2] != (index, note)]
    _pending_notes.append((index, note, _clock() + duration_ms / 1000.0))
    channels.midiNoteOn(index, note, velocity)
    return {"c": c, "note": note, "duration_ms": duration_ms, "scheduled_off": True}


def _op_grid(r):
    """Replace one channel's steps in a pattern from a string: '.' = off, 1-9/a-z = velocity."""
    c = _idx(r["c"], 0, channels.channelCount() - 1, "channel")
    pat = _idx(r["p"], 1, patterns.patternMax(), "pattern")
    g = str(r["g"])
    if len(g) > 512 or any(ch not in ".0123456789abcdefghijklmnopqrstuvwxyz" for ch in g):
        raise ValueError("grid must be at most 512 characters of . 0-9 a-z")
    if pat != patterns.patternNumber():
        patterns.jumpToPattern(pat)
    sw = _idx(r.get("sw") or 0, 0, 48, "swing")
    _keep_steps(c, range(len(g)))
    on = bad = 0
    for s, ch in enumerate(g):
        want = ch not in ".0"
        if want != bool(channels.getGridBit(c, s)):
            channels.setGridBit(c, s, want)
        if want:
            on += 1
            vel = round(int(ch, 36) * 127 / 35)
            channels.setStepParameterByIndex(c, pat, s, midi.pVelocity, vel)
            if sw and s % 2:
                channels.setStepParameterByIndex(c, pat, s, midi.pShift, sw)
    for s in range(len(g)):  # verify what FL actually kept
        if (g[s] not in ".0") != bool(channels.getGridBit(c, s)):
            bad += 1
    return {"on": on, "bad": bad}


def _op_batch(r):
    """Run many ops in one request; one undo step covers them all."""
    steps = r["s"]
    if not isinstance(steps, (list, tuple)):
        raise ValueError("batch steps must be a list")
    if len(steps) > 300:
        raise ValueError("at most 300 steps per batch")
    for n, sub in enumerate(steps):
        if not isinstance(sub, dict):
            raise ValueError("step %d must be an operation object" % n)
        op = sub.get("o")
        if op in ("batch", "ping"):
            raise ValueError("step %d: %s cannot run inside a batch" % (n, op))
        if op not in _OPS:
            raise ValueError("step %d: unknown operation %s" % (n, op))
    bad = 0
    _in_batch[0] = True
    try:
        for n, sub in enumerate(steps):
            try:
                res = _run(sub)
            except Exception as exc:
                raise ValueError("step %d (%s): %s" % (n, sub.get("o"), _err(exc))) from None
            if isinstance(res, dict):
                bad += int(res.get("bad") or 0)
    finally:
        _in_batch[0] = False
    if r.get("u"):
        general.saveUndo(
            "FL MCP: " + str(r["u"])[:40], midi.UF_EE | midi.UF_PR | midi.UF_PL | midi.UF_Knob
        )
        _journal["saves"] += 1
    return {"n": len(steps), "bad": bad}


# ---------------------------------------------------------------- windows, keys, browser

_WIN = {
    "mixer": midi.widMixer,
    "channels": midi.widChannelRack,
    "playlist": midi.widPlaylist,
    "roll": midi.widPianoRoll,
    "browser": midi.widBrowser,
}

_KEYS = {
    "up": lambda: ui.up(1),
    "down": lambda: ui.down(1),
    "left": lambda: ui.left(1),
    "right": lambda: ui.right(1),
    "enter": lambda: ui.enter(),
    "escape": lambda: ui.escape(),
    "yes": lambda: ui.yes(),
    "no": lambda: ui.no(),
    "cut": lambda: ui.cut(),
    "copy": lambda: ui.copy(),
    "paste": lambda: ui.paste(),
    "insert": lambda: ui.insert(),
    "delete": lambda: ui.delete(),
    "next": lambda: ui.next(),
    "previous": lambda: ui.previous(),
    "tab": lambda: ui.selectWindow(False),
    "shift_tab": lambda: ui.selectWindow(True),
    "nextwindow": lambda: ui.nextWindow(),
    "menu": lambda: transport.globalTransport(midi.FPT_Menu, 1),
    "itemmenu": lambda: transport.globalTransport(midi.FPT_ItemMenu, 1),
}


def _valid_key(name):
    name = str(name).lower()
    if name in _KEYS or (
        name.startswith("f") and name[1:].isdigit() and 1 <= int(name[1:]) <= 12
    ):
        return name
    raise ValueError("unknown key %s (%s, f1-f12)" % (name, ", ".join(sorted(_KEYS))))


def _press(name):
    name = _valid_key(name)
    if name in _KEYS:
        _KEYS[name]()
    else:
        transport.globalTransport(midi.FPT_F1 + int(name[1:]) - 1, 1)


def _win_state(name):
    w = _WIN[name]
    return {"visible": bool(ui.getVisible(w)), "focused": bool(ui.getFocused(w))}


_SKIP_EXPAND = (
    "currentproject",
    "recentfiles",
    "pluginpresets",
    "channelpresets",
    "mixerpresets",
    "scores",
    "backup",
    "channelenvelopes",
    "clipboardfiles",
)


def _browser_item(name=None):
    cap = name or ui.getFocusedNodeCaption()
    if not cap:
        _try(ui.navigateBrowserTabs, 0)
        cap = ui.getFocusedNodeCaption()
    return [cap, ui.getFocusedNodeFileType()]


def _browser_walk(count, expand, want, here=False):
    """Step down the browser tree reading each item; stop at a match or at the end of the list.
    With here, the item that has the focus now is checked before the first step."""
    rows, same, last = [], 0, None
    cur = _browser_item()
    if here and want and want in _key(cur[0]):
        return [cur], 0, True
    for step in range(count):
        sh = bool(expand) and cur[1] == -100 and _key(cur[0]) not in _SKIP_EXPAND
        cur = _browser_item(ui.navigateBrowser(41, sh))
        same = same + 1 if cur[0] == last else 0
        if same >= 2:
            break
        last = cur[0]
        rows.append(cur)
        if want and want in _key(cur[0]):
            return rows, step + 1, True
    return rows, len(rows), False


def _close_popup():
    if _try(ui.isInPopupMenu):
        _try(ui.left, 1)
        _try(ui.escape)
        _try(ui.closeActivePopupMenu)


def _op_browser(r):
    b = r.get("b")
    if b == "caption":
        return {"item": _browser_item()}
    if b == "nav":
        _close_popup()
        down = r.get("d") not in ("prev", "up", 40)
        return {"item": _browser_item(ui.navigateBrowser(41 if down else 40, bool(r.get("sh"))))}
    if b == "tab":
        way = {"left": midi.FPT_Left, "right": midi.FPT_Right}.get(r.get("d"), 0)
        return {"tab": ui.navigateBrowserTabs(way)}
    if b == "toggle":
        toggle_node = getattr(ui, "toggleBrowserNode", None)
        if not callable(toggle_node):
            raise ValueError("Browser folder toggling requires FL Studio API v34+.")
        toggle_node(_idx(r.get("v", -1), -1, 100000, "browser_node"))
        return {"item": _browser_item()}
    if b == "select":
        # A plugin's context menu opens and stays open: its first entry (Send to selected
        # channel / Open in new channel) is confirmed from outside FL, because the menu takes
        # no keys through the scripting API. Other entries (favourite, delete file) are never
        # reached: no key but the first-entry confirm is ever sent to it.
        if not ui.getVisible(midi.widBrowser):
            ui.showWindow(midi.widBrowser)
        if _try(ui.isBrowserAutoHide):
            _try(ui.setBrowserAutoHide, False)
        ui.selectBrowserMenuItem()
        return {"item": _browser_item(), "popup": True}
    if b == "preview":
        ui.previewBrowserMenuItem()
        return {"item": _browser_item()}
    if b == "top":
        _close_popup()
        want_tab = _key(r.get("tab"))
        if want_tab:
            for _ in range(8):
                _try(ui.navigateBrowserTabs, midi.FPT_Left)
            for _ in range(8):
                t = _key(_try(ui.navigateBrowserTabs, 0))
                if not t or want_tab in t:
                    break
                nxt = _key(_try(ui.navigateBrowserTabs, midi.FPT_Right))
                if want_tab in nxt:
                    break
        _browser_item()
        last, same = None, 0
        for _ in range(_idx(r.get("n") or 80, 1, 600, "count")):
            name = _browser_item(ui.navigateBrowser(40, False))[0]
            same = same + 1 if name == last else 0
            if same >= 2:
                break
            last = name
        return {"item": _browser_item(), "done": same >= 2}
    if b in ("scan", "goto"):
        want = _key(r.get("q")) if b == "goto" else ""
        if b == "goto" and not want:
            raise ValueError("goto needs q (part of the item name)")
        rows, steps, found = _browser_walk(
            _idx(r.get("n") or 60, 1, 400, "count"), r.get("sh"), want, bool(r.get("here"))
        )
        if b == "goto":
            return {"found": found, "steps": steps, "item": _browser_item()}
        return {"cols": ["name", "type"], "rows": rows}
    raise ValueError(
        "browser action must be caption, nav, tab, toggle, select, preview, scan, goto or top"
    )


def _op_ui(r):
    a = r.get("a")
    if a == "win":
        name = r.get("w")
        if name not in _WIN:
            raise ValueError("window must be one of " + ", ".join(sorted(_WIN)))
        w = _WIN[name]
        v = r.get("v") or "?"
        if v in ("show", "focus"):
            if not ui.getVisible(w):
                ui.showWindow(w)
            if w == midi.widBrowser and _try(ui.isBrowserAutoHide):
                _try(ui.setBrowserAutoHide, False)
            if v == "focus" and w != midi.widBrowser and ui.getVisible(w) and not ui.getFocused(w):
                ui.setFocused(w)
        elif v == "hide":
            if ui.getVisible(w):
                ui.hideWindow(w)
        elif v != "?":
            raise ValueError("v must be show, hide, focus or ?")
        return _win_state(name)
    if a == "key":
        keys = r.get("ks") or [r.get("k")]
        if not isinstance(keys, (list, tuple)):
            raise ValueError("keys must be a list")
        if len(keys) > 20:
            raise ValueError("at most 20 keys per call")
        keys = [_valid_key(k) for k in keys]
        for k in keys:
            _press(k)
        return {"n": len(keys), "hint": _try(ui.getHintMsg)}
    if a == "hint":
        return {"hint": _try(ui.getHintMsg)}
    if a == "form":
        return {
            "caption": _try(ui.getFocusedFormCaption),
            "plugin": _try(ui.getFocusedPluginName),
            "fx": _try(mixer.getActiveEffectIndex),
            "ch": _try(channels.selectedChannel, True, 0, True),
            "windows": dict((n, _win_state(n)) for n in sorted(_WIN)),
        }
    if a == "browser":
        return _op_browser(r)
    raise ValueError("ui action must be win, key, hint, form or browser")


# ---------------------------------------------------------------- capability probe, diagnostics

_OPTIONAL = (
    ("ui", "navigateBrowser"),
    ("ui", "toggleBrowserNode"),
    ("ui", "getFocusedNodeCaption"),
    ("plugins", "getName"),
    ("plugins", "getPresetCount"),
    ("plugins", "nextPreset"),
    ("plugins", "getParamValueString"),
    ("plugins", "getPadInfo"),
    ("mixer", "getTrackCount"),
    ("mixer", "getActiveEffectIndex"),
    ("mixer", "linkChannelToTrack"),
    ("mixer", "setPluginMixLevel"),
    ("mixer", "setCurrentTempo"),
    ("patterns", "setPatternLength"),
    ("channels", "getChannelType"),
    ("channels", "getShuffle"),
    ("channels", "setShuffle"),
    ("channels", "fillEachNSteps"),
    ("general", "getChangedFlag"),
    ("general", "saveUndo"),
    ("arrangement", "addAutoTimeMarker"),
    ("arrangement", "selectionSet"),
)


def _op_probe(r):
    """What this FL Studio build offers, so the server can pick a method that will work."""
    return {
        "ver": VERSION,
        "fl": _try(ui.getVersion),
        "api": _try(general.getVersion),
        "title": _try(ui.getProgTitle),
        "has": dict(
            ("%s.%s" % (m, n), getattr(_MODS[m], n, None) is not None) for m, n in _OPTIONAL
        ),
        "n_ch": _try(channels.channelCount, True),
        "n_trk": _try(mixer.trackCount),
        "n_inserts": _insert_max(),
        "n_slots": _slot_max(),
        "n_pat": _try(patterns.patternCount),
        "changed": _try(general.getChangedFlag),
        "port": _try(device.getPortNumber),
        "linked": bool(_try(device.isAssigned)),
    }


def _op_summary(r):
    inc = str(r.get("inc") or "channels,mixer,patterns").lower()
    want_all = inc == "all"
    tokens = set(t.strip() for t in inc.split(",") if t.strip())
    limit = _idx(r.get("n") or 40, 1, 100, "limit")
    out = _op_status(r)
    out["sel"] = {
        "ch": out.get("ch"),
        "trk": out.get("trk"),
        "pat": out.get("pat"),
        "form": _try(ui.getFocusedFormCaption),
        "plugin": _try(ui.getFocusedPluginName),
    }
    for kind in ("channels", "mixer", "patterns", "playlist", "plugins"):
        if not want_all and kind not in tokens:
            continue
        cols, lo, hi, make = _LISTS[kind](bool(r.get("a")))
        rows, truncated = [], False
        for idx in range(lo, hi + 1):
            row = make(idx)
            if row is not None:
                if len(rows) >= limit:
                    truncated = True
                    break
                rows.append(row)
        out[kind] = {"cols": cols, "rows": rows, "truncated": truncated}
    return out


def _op_clip(r):
    act = str(r.get("a") or "").lower()
    if act not in ("copy", "paste", "cut", "delete", "duplicate"):
        raise ValueError("clip action must be copy, paste, cut, delete or duplicate")
    dest_bars = []
    if act in ("paste", "duplicate"):
        dests = r.get("d")
        if dests is None:
            raise ValueError("%s needs destination bar(s)" % act)
        if not isinstance(dests, (list, tuple)):
            dests = [dests]
        if not 1 <= len(dests) <= 64:
            raise ValueError("destination bars must contain 1-64 entries")
        dest_bars = [_num(b, 1, 100000, "dest_bar") for b in dests]
    source_bars = None
    if act in ("copy", "cut", "delete", "duplicate"):
        if r.get("s") is None or r.get("e") is None:
            raise ValueError("%s needs start and end bars" % act)
        s_bar = _num(r["s"], 1, 100000, "start")
        e_bar = _num(r["e"], 1, 100000, "end")
        if e_bar <= s_bar:
            raise ValueError("end bar must be greater than start bar")
        source_bars = (s_bar, e_bar)
    sel_set = getattr(arrangement, "selectionSet", None)
    sel_clr = getattr(arrangement, "selectionClear", None)
    desel = getattr(playlist, "deselectAll", None)
    if source_bars is not None and sel_set is None:
        raise ValueError("arrangement.selectionSet requires FL Studio 24.2+ (API v38+)")
    bar_ticks = int(general.getRecPPB() or (general.getRecPPQ() * 4))
    ui.showWindow(midi.widPlaylist)
    _try(ui.setFocused, midi.widPlaylist)
    if source_bars is not None:
        if desel is not None:
            _try(desel)
        if sel_clr is not None:
            _try(sel_clr)
        sel_set(
            int(round((source_bars[0] - 1.0) * bar_ticks)),
            int(round((source_bars[1] - 1.0) * bar_ticks)),
        )
        _save_undo("FL MCP: clip %s" % act)
        fpt = (
            midi.FPT_Copy
            if act in ("copy", "duplicate")
            else (midi.FPT_Cut if act == "cut" else midi.FPT_Delete)
        )
        transport.globalTransport(fpt, 1)
    pastes = 0
    if dest_bars:
        if act == "paste":
            _save_undo("FL MCP: clip paste")
        for bar in dest_bars:
            transport.setSongPos(int(round((bar - 1.0) * bar_ticks)), midi.SONGLENGTH_ABSTICKS)
            transport.globalTransport(midi.FPT_Paste, 1)
            pastes += 1
    return {"action": act, "bar_ticks": bar_ticks, "pastes": pastes}


def _op_link(r):
    act = str(r.get("a") or "status").lower()
    if act == "last_tweaked":
        ctrl = _idx(r.get("ci") or 0, 0, 16384, "control")
        ch = _idx(r.get("ch") or 0, 0, 15, "midi_channel")
        glob = bool(r.get("g"))
        eid = _idx(r.get("eid") if r.get("eid") is not None else 2147483647, 0, 2147483647, "event_id")
        res = device.linkToLastTweaked(ctrl, ch, glob, eid)
        found = _try(device.findEventID, ctrl, 1 if glob else 0)
        return {
            "linked": res,
            "control": ctrl,
            "event_id": found,
            "param": _try(device.getLinkedParamName, found)
            if isinstance(found, int) and found >= 0
            else "",
            "text": _try(device.getLinkedValueString, found)
            if isinstance(found, int) and found >= 0
            else "",
        }
    if act == "cc":
        cc = _idx(r["cc"], 0, 127, "cc")
        val = _idx(r["v"], 0, 127, "val")
        ch = _idx(r.get("ch") or 0, 0, 15, "midi_channel")
        msg = (0xB0 | ch) | (cc << 8) | (val << 16)
        device.forwardMIDICC(msg, 1)
        return {"cc": cc, "val": val, "ch": ch, "forwarded": True}
    if act == "pads":
        i, slot, glob = _plug_ref(r)
        fn = getattr(plugins, "getPadInfo", None)
        if fn is None:
            raise ValueError("plugins.getPadInfo is not supported on this FL Studio version")
        count = _try(fn, i, slot, 0, -1, glob)
        return {"plugin": plugins.getPluginName(i, slot, True, glob), "pad_count": count}
    if act == "status":
        ctrl = _idx(r.get("ci") or 0, 0, 16384, "control")
        glob = bool(r.get("g"))
        found = _try(device.findEventID, ctrl, 1 if glob else 0)
        return {
            "assigned": bool(_try(device.isAssigned)),
            "port": _try(device.getPortNumber),
            "control": ctrl,
            "event_id": found,
            "param": _try(device.getLinkedParamName, found)
            if isinstance(found, int) and found >= 0
            else "",
        }
    raise ValueError("link action must be status, last_tweaked, cc or pads")


def _op_diag(r):
    out = {"n": _diag["n"], "failed": _diag["failed"], "errors": _diag["errors"]}
    out["files"] = _box_dir() or ("off: " + _box["why"])
    return out


def _op_api(r):
    """The names this FL build really has, per module: the reference can be checked against it."""
    mods = dict(_MODS, device=device)
    want = r.get("m")
    if want and want not in mods:
        raise ValueError("unknown module")
    out = {"api": _try(general.getVersion), "fl": _try(ui.getVersion), "mods": {}}
    for name in sorted(mods):
        if want in (None, "", name):
            out["mods"][name] = sorted(n for n in dir(mods[name]) if not n.startswith("_"))
    return out


# ---------------------------------------------------------------- raw API access

_MODS = {
    "transport": transport,
    "mixer": mixer,
    "channels": channels,
    "patterns": patterns,
    "playlist": playlist,
    "plugins": plugins,
    "ui": ui,
    "general": general,
    "arrangement": arrangement,
}


def _arg(a):
    if isinstance(a, str) and a.startswith("midi."):
        v = 0
        for part in a.split("|"):
            part = part.strip()
            if not part.startswith("midi."):
                raise ValueError("bad constant " + part)
            v |= int(getattr(midi, part[5:]))
        return v
    return a


def _op_call(r):
    # "x": values as FL holds them, for a caller that will write them back
    places = 9 if r.get("x") else 4
    out = []
    for n, c in enumerate(r["c"]):
        name = str(c[0])
        mod, _, fn = name.partition(".")
        if mod not in _MODS or not fn or fn.startswith("_"):
            raise ValueError("call %d: %s is not allowed" % (n, name))
        try:
            args = [_arg(a) for a in c[1:]]
            if name == "mixer.muteTrack" and args:
                if len(args) == 2 and args[1] in (0, 1):
                    out.append(_plain(_mute_track(args[0], args[1]), places))  # so that it lands
                    continue
                _mutes.pop(args[0], None)  # a toggle: what was written before no longer holds
            out.append(_plain(getattr(_MODS[mod], fn)(*args), places))
            if name == "general.saveUndo":
                _journal["saves"] += 1
        except Exception as exc:
            raise ValueError(
                "call %d (%s) failed after %d ok: %s" % (n, name, n, _err(exc))
            ) from None
    return out


_OPS = {
    "ping": _op_ping,
    "status": _op_status,
    "summary": _op_summary,
    "list": _op_list,
    "set": _op_set,
    "tr": _op_tr,
    "steps": _op_steps,
    "param": _op_param,
    "roll": _op_roll,
    "call": _op_call,
    "gain": _op_gain,
    "eq": _op_eq,
    "peaks": _op_peaks,
    "markers": _op_markers,
    "note": _op_note,
    "grid": _op_grid,
    "clip": _op_clip,
    "link": _op_link,
    "batch": _op_batch,
    "ui": _op_ui,
    "probe": _op_probe,
    "diag": _op_diag,
    "undo": _op_undo,
    "api": _op_api,
    "changes": _op_changes,
}
