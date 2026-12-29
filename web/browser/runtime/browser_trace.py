"""GENERATED from the Specter DIY harness's trace launcher (tools/legacy_sim/trace_sim.py,
sha256 246d584b048903d7) by gen_trace_browser.py: the trace console of the web simulator's browser
build. The instrumentation, the registries, the snapshot and the dispatch are the unix
simulator's, copied verbatim; only the transport differs (two files under /bridge that the
worker polls) and the base class (SpecterGUI: what main.py instantiates where
platform.simulator is false). The protocol is the harness's: the JSON lines of the
simulator's GUI channel. Not generated: the imports, the /bridge transport (the class
header up to _emit), the identity answer and run(). Regenerate, never edit by hand.
"""

import asyncio
import gc
import json
import os
import sys
import time

import lvgl as lv

import gui.specter
from gui.core import update as _gui_update
from gui.specter import SpecterGUI

TRACE_DEBUG = False

# --- GENERATED FROM trace_sim.py (instrumentation, registries, snapshot, helpers) --- #

# --------------------------------------------------------------------------- #
# Instrumentation: per-screen widget registry (no source changes)
# --------------------------------------------------------------------------- #
_ON_RELEASE_INNER = {}   # id(on_release wrapper) -> inner callable
_CB_ARGS = {}            # id(cb_with_args closure) -> (callback, args, kwargs)
SCREEN_BTNS = {}         # id(screen) -> [{"btn": obj, "text": str, "value": obj, "has_value": bool}]
SCREEN_LBLS = {}         # id(screen) -> [{"lbl": obj, "text": str, "style": str}]
_CB_TAIL = []            # (gen, dict, key): callback-wrapper entries, newest per key, see _prune
_CB_KEEP_GEN = 1         # callback entries survive this many earlier screen generations (see _prune)
_STATE = {"last_screen": None, "container_owner": {},   # widget -> owning screen (see _resolve_owner)
          "gen": 0,      # screen generation: widgets registered during the construction of screen N carry gen N
          "prev_instance": {}}   # screen class name -> id of the previous instance that was loaded


def _prune(scr):
    """Drop registry entries of DELETED screens that happened to be allocated at
    the same address as `scr` (MicroPython reuses ids eagerly). Entries of
    the screen being loaded were registered after the previous load, so they carry
    the current generation; anything older is stale."""
    for reg in (SCREEN_BTNS, SCREEN_LBLS):
        bucket = reg.get(id(scr))
        if bucket:
            # identity, not generation: a popup closing re-loads the SAME
            # background screen and its buttons must stay registered
            fresh = [e for e in bucket if e.get("scr") is scr]
            if len(fresh) != len(bucket):
                reg[id(scr)] = fresh
    # The registries hold strong references (to the screen, its buttons and its
    # callbacks). Without a bound a long session leaks every screen it visited
    # and the MicroPython heap is full after a few memory-hungry screens (an
    # XPubScreen with its QR data costs ~40 KB per visit; the simulator died in
    # the 6th cycle of  Master public keys > Single key > Close > Back).
    # 1. callback wrapper entries are read exactly once, in _register() at button
    #    registration, which happens in the same screen generation as the wrapper's
    #    creation (a screen builds all its buttons before it is loaded). Entries from
    #    earlier generations than the previous one are dead.
    newest = {}
    for g, dct, key in _CB_TAIL:
        newest[(id(dct), key)] = (g, dct, key)
    _CB_TAIL[:] = [e for e in newest.values() if e[0] >= _STATE["gen"] - _CB_KEEP_GEN]
    for g, dct, key in newest.values():
        if g < _STATE["gen"] - _CB_KEEP_GEN:
            dct.pop(key, None)
    # 2. when a NEW instance of a screen class is loaded, the previous instance
    #    of that class is gone from the navigation; its widget bucket goes with it.
    #    (Screens that are shown again re-register their buttons, as the menus do.)
    cls = type(scr).__name__
    prev = _STATE["prev_instance"].get(cls)
    if prev is not None and prev != id(scr):
        for reg in (SCREEN_BTNS, SCREEN_LBLS):
            reg.pop(prev, None)
    _STATE["prev_instance"][cls] = id(scr)


def _instrument():
    import gui.decorators as dec
    import gui.common as common

    orig_on_release = dec.on_release
    orig_cb_with_args = dec.cb_with_args
    orig_add_button = common.add_button
    orig_add_button_pair = common.add_button_pair
    orig_add_label = common.add_label

    def on_release(func):
        w = orig_on_release(func)
        _ON_RELEASE_INNER[id(w)] = func
        _CB_TAIL.append((_STATE["gen"], _ON_RELEASE_INNER, id(w)))
        return w

    def cb_with_args(callback, *args, **kwargs):
        cb = orig_cb_with_args(callback, *args, **kwargs)
        _CB_ARGS[id(cb)] = (callback, args, kwargs)
        _CB_TAIL.append((_STATE["gen"], _CB_ARGS, id(cb)))
        return cb

    def _resolve_owner(scr):
        """Map the object a widget is created on to the screen that owns it.

        get_parent() SEGFAULTS in this build (same as get_child), so the
        parent chain cannot be walked. Instead we remember the last screen
        object a widget was placed on directly: every legacy screen creates
        its title on itself first, then fills self.page / self.kb / self.mbox.
        Containers are remembered per screen load, so a page is mapped to the
        screen that was being built when it was first seen.
        """
        obj = scr if scr is not None else lv.scr_act()
        if type(obj).__name__ in SCREEN_CLASS_NAMES:
            _STATE["last_screen"] = obj
            return obj
        owner = _STATE["container_owner"].get(id(obj))
        if owner is None:
            owner = _STATE["last_screen"] or obj
            _STATE["container_owner"][id(obj)] = owner
        return owner

    def _register(btn, text, callback, scr):
        screen = _resolve_owner(scr)
        value = None
        has_value = False
        inner = _ON_RELEASE_INNER.get(id(callback)) if callback is not None else None
        if inner is not None and id(inner) in _CB_ARGS:
            cbk, args, kwargs = _CB_ARGS[id(inner)]
            # only set_value-style callbacks carry a meaningful value
            if getattr(cbk, "__name__", "") == "set_value" and len(args) == 1:
                value = args[0]
                has_value = True
        # The firmware's add_button_pair calls add_button, which is wrapped by now, so a
        # button of a pair arrives here twice, once from each wrapper. Registered once.
        entries = SCREEN_BTNS.setdefault(id(screen), [])
        if any(e["btn"] is btn for e in entries):
            return
        entries.append(
            {"btn": btn, "text": text, "value": value, "has_value": has_value,
             "cb": callback, "scr": screen, "gen": _STATE["gen"]})

    def add_button(text=None, callback=None, scr=None, y=700):
        btn = orig_add_button(text, callback, scr, y)
        if TRACE_DEBUG:
            print("[dbg] add_button", text, type(btn).__name__)
        _register(btn, text, callback, scr)
        return btn

    def add_button_pair(text1, callback1, text2, callback2, scr=None, y=700):
        b1, b2 = orig_add_button_pair(text1, callback1, text2, callback2, scr, y)
        _register(b1, text1, callback1, scr)
        _register(b2, text2, callback2, scr)
        return b1, b2

    def add_label(text, y=20, scr=None, style=None, width=None):
        screen = scr if scr is not None else lv.scr_act()
        lbl = orig_add_label(text, y, scr, style, width)
        if TRACE_DEBUG:
            print("[dbg] add_label", text, "scr:", type(screen).__name__)
        # labels living directly on a screen are registered under that screen;
        # labels inside pages/containers are attached to their owning screen.
        owner = _resolve_owner(scr)
        SCREEN_LBLS.setdefault(id(owner), []).append({"lbl": lbl, "text": text, "style": style, "scr": owner, "gen": _STATE["gen"]})
        return lbl

    dec.on_release = on_release
    dec.cb_with_args = cb_with_args
    common.add_button = add_button
    common.add_button_pair = add_button_pair
    common.add_label = add_label

    # `import gui.<anything>` runs gui/__init__, which imports the screen
    # modules, which bind `from ..common import add_button` to the ORIGINAL
    # function objects before this instrumentation ran. Rebinding the module
    # attributes is not enough, so patch the names inside every already
    # imported gui.* module as well. Modules imported later (apps, hosts)
    # resolve the wrapped functions directly.
    originals = (orig_on_release, orig_cb_with_args, orig_add_button,
                 orig_add_button_pair, orig_add_label)
    wrapped_names = {
        "on_release": on_release, "cb_with_args": cb_with_args,
        "add_button": add_button, "add_button_pair": add_button_pair,
        "add_label": add_label,
    }
    for modname, mod in list(sys.modules.items()):
        if not modname.startswith("gui") or mod is None:
            continue
        for attr, wrapped in wrapped_names.items():
            if getattr(mod, attr, None) in originals and getattr(mod, attr, None) is not None:
                setattr(mod, attr, wrapped)


SCREEN_CLASS_NAMES = ("Menu", "Alert", "Prompt", "Progress", "QRAlert", "InputScreen", "PinScreen",
                      "DerivationScreen", "NumericScreen", "MnemonicScreen", "NewMnemonicScreen",
                      "RecoverMnemonicScreen", "TransactionScreen", "HostSettings", "DevSettings",
                      "WalletScreen", "XPubScreen", "Bip85MnemonicScreen", "QRWithSD",
                      "SignMessageScreen", "ConfirmWalletScreen", "WalletInfoScreen",
                      "ExportMnemonicScreen", "MnemonicPrompt")

_instrument()


# --------------------------------------------------------------------------- #
# Snapshot: widgets -> flat JSON records with absolute coordinates
# --------------------------------------------------------------------------- #
_FONT_BY_H = {}


def _font_name(f):
    """Fonts are compared by line height: the binding hands out a fresh Python
    wrapper for every style access, so id() / == comparisons never match."""
    try:
        h = f.line_height
    except Exception:
        return None
    if not _FONT_BY_H:
        for name in ("font_roboto_12", "font_roboto_16", "font_roboto_22",
                     "font_roboto_28", "font_roboto_mono_16", "font_roboto_mono_22",
                     "font_roboto_mono_28"):
            try:
                _FONT_BY_H[getattr(lv, name).line_height] = name[5:]
            except Exception:
                pass
    return _FONT_BY_H.get(h, "h%d" % h)


def _geom(obj):
    try:
        c = lv.area_t()
        obj.get_coords(c)
        return [c.x1, c.y1, c.x2 - c.x1 + 1, c.y2 - c.y1 + 1]
    except Exception:
        return None


def _color(c):
    try:
        return "#%06X" % c.full
    except Exception:
        return None


def _describe(obj, role, text=None):
    """One flat widget record; never raises, never touches children."""
    rec = {"role": role, "t": type(obj).__name__}
    g = _geom(obj)
    if g is not None:
        rec["x"], rec["y"], rec["w"], rec["h"] = g
    try:
        if obj.get_hidden():
            rec["hidden"] = True
    except Exception:
        pass
    if text is None and hasattr(obj, "get_text"):
        try:
            text = obj.get_text()
        except Exception:
            text = None
    if text is not None:
        rec["text"] = text
    try:
        st = obj.get_style(0)
        rec["font"] = _font_name(st.text.font)
        rec["color"] = _color(st.text.color)
    except Exception:
        pass
    t = rec["t"]
    if t == "btn":
        try:
            st = obj.get_style(lv.btn.STYLE.REL)
            rec["bg"] = _color(st.body.main_color)
            rec["radius"] = st.body.radius
            if obj.get_state() & lv.btn.STATE.INA:
                rec["ina"] = True
        except Exception:
            pass
    elif t == "btnm":
        # get_map_array() SEGFAULTS once a map was replaced by a temporary list
        # (RecoverMnemonicScreen.autocomplete); the keys are exposed through
        # _keyboard_keys() instead and never read back from LVGL here.
        pass
    elif t == "sw":
        try:
            rec["on"] = bool(obj.get_state())
        except Exception:
            pass
    elif t == "table":
        cells = []
        try:
            rows = obj.get_row_cnt()
            cols = obj.get_col_cnt()
            for r in range(rows):
                row = []
                for c in range(cols):
                    try:
                        row.append(obj.get_cell_value(r, c))
                    except Exception:
                        row.append(None)
                cells.append(row)
            rec["cols"] = [obj.get_col_width(c) for c in range(cols)]
        except Exception:
            pass
        rec["cells"] = cells
    return rec


_ATTR_SKIP = ("mbox", "background", "parent", "battery", "topbar", "arc")
# attributes that belong to a deleted widget (see _registered_buttons): touching
# them segfaults once the memory has been reused
_ATTR_SKIP_BY_CLASS = {"RecoverMnemonicScreen": ("close_label", "close_button")}


def _registered_buttons(scr):
    """Registry entries of `scr` that are safe to touch.

    MnemonicScreen.__init__ registers an "OK" button as its FIRST button that
    RecoverMnemonicScreen deletes right away (del_async). Touching a deleted
    object segfaults, so that first entry is skipped by position, never described."""
    entries = SCREEN_BTNS.get(id(scr), [])
    if type(scr).__name__ == "RecoverMnemonicScreen" and entries:
        return entries[1:]
    return entries


def _widgets(scr):
    out = []
    seen = set()
    dbg = TRACE_DEBUG
    # 1. registered buttons (label -> value known)
    for b in _registered_buttons(scr):
        try:
            if dbg:
                print("[dbg] describe button", b["text"], type(scr).__name__, len(SCREEN_BTNS.get(id(scr), [])))
            rec = _describe(b["btn"], "button", b["text"])
            rec["has_value"] = b["has_value"]
            seen.add(id(b["btn"]))
            out.append(rec)
        except Exception as e:
            if dbg:
                print("[dbg] button describe failed:", e)
    # 2. registered labels
    for l in SCREEN_LBLS.get(id(scr), []):
        try:
            if dbg:
                print("[dbg] describe label", l["text"])
            rec = _describe(l["lbl"], "label", l["text"])
            if l["style"]:
                rec["style"] = l["style"]
            seen.add(id(l["lbl"]))
            out.append(rec)
        except Exception as e:
            if dbg:
                print("[dbg] label describe failed:", e)
    # 3. python attributes on the screen object (kb, ta, qr, table, switches...)
    try:
        skip = _ATTR_SKIP + _ATTR_SKIP_BY_CLASS.get(type(scr).__name__, ())
        names = [a for a in dir(scr) if not a.startswith("_") and a not in skip]
    except Exception:
        names = []
    for name in names:
        try:
            v = getattr(scr, name)
            if not hasattr(v, "get_coords") or not hasattr(v, "get_width"):
                continue
            if id(v) in seen or v is scr:
                continue
            seen.add(id(v))
            if TRACE_DEBUG:
                print("[dbg] describe attr", name, type(v).__name__)
            out.append(_describe(v, name))
        except Exception:
            continue
    return out


def _inside(inner, outer, tol=4):
    """Box containment test on [x, y, w, h] geometry records."""
    if inner is None or outer is None:
        return False
    ix, iy, iw, ih = inner
    ox, oy, ow, oh = outer
    return (ix + iw <= ox + ow + tol and ix >= ox - tol
            and iy + ih <= oy + oh + tol and iy >= oy - tol)


def _button_text(scr, b, geom):
    """Buttons built with add_button(text=None) carry their caption in a
    child label (close_label, done_label, next_label...). get_child() is not
    usable in this build, so the caption is found by geometry: a label whose
    box lies inside the button box."""
    if b["text"] is not None:
        return b["text"]
    cands = [l["lbl"] for l in SCREEN_LBLS.get(id(scr), [])]
    try:
        for name in dir(scr):
            if name.startswith("_") or name in _ATTR_SKIP:
                continue
            v = getattr(scr, name)
            if hasattr(v, "get_text") and hasattr(v, "get_coords") and v is not b["btn"]:
                cands.append(v)
    except Exception:
        pass
    best = None
    for lbl in cands:
        try:
            g = _geom(lbl)
            if _inside(g, geom) and lbl.get_text():
                # prefer the smallest containing label (the caption, not a wrapper)
                if best is None or (g[2] * g[3]) < (best[1][2] * best[1][3]):
                    best = (lbl.get_text(), g)
        except Exception:
            continue
    return best[0] if best else None


def _jval(v):
    """Make a menu value JSON-serialisable."""
    if v is None or isinstance(v, (bool, int, float, str)):
        return v
    if isinstance(v, (bytes, bytearray)):
        return "b:" + bytes(v).decode("utf-8", "replace")
    return {"obj": type(v).__name__}


def snapshot(scr, popup=False):
    snap = {"event": "screen", "screen": type(scr).__name__, "popup": popup,
            "title": None, "note": None, "buttons": [], "widgets": _widgets(scr)}
    try:
        if hasattr(scr, "title") and hasattr(scr.title, "get_text"):
            snap["title"] = scr.title.get_text()
    except Exception:
        pass
    try:
        if hasattr(scr, "note") and hasattr(scr.note, "get_text"):
            snap["note"] = scr.note.get_text()
    except Exception:
        pass
    # every registered label text (section headers, alert messages, hints...) so
    # expectations can assert on free text without touching the widget tree
    snap["labels"] = [l["text"] for l in SCREEN_LBLS.get(id(scr), [])]
    # MnemonicScreen.__init__ registers an "OK" button that RecoverMnemonicScreen
    # deletes right away (del_async); the object is gone but the registry entry
    # survives, so it is dropped by caption for that screen class only.
    # MnemonicScreen.__init__ registers an "OK" button as its FIRST button that
    # RecoverMnemonicScreen deletes right away (del_async). Touching a deleted
    # object segfaults, so that first entry is skipped by position, never described.
    #
    # in the order the buttons stand on the screen: top to bottom, then left to right.
    # The registry is in creation order, the base class's button first. Buttons at one
    # position, or whose coordinates cannot be read, keep that order.
    drawn = []
    for i, b in enumerate(_registered_buttons(scr)):
        g = _geom(b["btn"])
        drawn.append(((g[1], g[0]) if g else (1 << 30, 1 << 30), i, g, b))
    for _, _, g, b in sorted(drawn, key=lambda t: t[:2]):
        try:
            text = _button_text(scr, b, g)
            item = {"text": text, "has_value": b["has_value"],
                    "value": _jval(b["value"]), "g": g}
            if b["btn"].get_state() & lv.btn.STATE.INA:
                item["ina"] = True
            snap["buttons"].append(item)
        except Exception as e:
            if TRACE_DEBUG:
                print("[dbg] button snapshot failed:", e)
    # keyboard (btnm) keys behave like buttons for the user. get_map_array() is
    # unreliable in this binding, so the maps are taken from the legacy source
    # (class attributes where they exist, mirrored constants otherwise).
    try:
        for key, inactive in _keyboard_keys(scr):
            item = {"text": key, "has_value": False, "value": None, "key": True}
            if inactive:
                item["ina"] = True
            snap["buttons"].append(item)
    except Exception as e:
        if TRACE_DEBUG:
            print("[dbg] kb keys failed:", e)
    try:
        snap["network"] = type(scr).network
    except Exception:
        pass
    return snap


# recover keyboard of src/gui/screens/mnemonic.py:187-223
_RECOVER_KEYS = ["Q", "W", "E", "R", "T", "Y", "U", "I", "O", "P",
                 "A", "S", "D", "F", "G", "H", "J", "K", "L",
                 "Z", "X", "C", "V", "B", "N", "M", "\uf053",
                 "\uf053 Back", "Next word", "\uf00c Done"]
_RECOVER_INACTIVE = {28: "lookup", 29: "checker"}


def _keyboard_keys(scr):
    """(key, inactive) for every key of the visible keyboard of `scr`."""
    name = type(scr).__name__
    kb = getattr(scr, "kb", None)
    if name == "PinScreen":
        # shuffled digits: the order is secret by design, only the keys are known
        return [(c, False) for c in "0123456789"] + [("\uf00d", False)]
    if name == "NumericScreen":
        return [(k, False) for k in type(scr).NUMERIC_CHARSET if k and k != "\n"]
    if name == "DerivationScreen":
        return [(k, False) for k in type(scr).PATH_CHARSET if k and k != "\n"]
    if name == "InputScreen" and kb is not None:
        charset = type(scr).CHARSET_EXTRA if getattr(scr, "_trace_extra", False) else type(scr).CHARSET
        return [(k, False) for k in charset if k and k != "\n"]
    if name == "RecoverMnemonicScreen" and kb is not None:
        out = []
        for i, k in enumerate(_RECOVER_KEYS):
            inactive = False
            try:
                inactive = bool(kb.get_btn_ctrl(i, lv.btnm.CTRL.INACTIVE))
            except Exception:
                inactive = i in _RECOVER_INACTIVE
            out.append((k, inactive))
        return out
    if name == "NewMnemonicScreen" and kb is not None and not kb.get_hidden():
        return [(k, False) for k in ["1", "2", "4", "8", "16", "32", "64", "128", "256", "512", "1024"]]
    return []






_PINNED_MAPS = {}


def _pin_autocomplete_map(scr):
    """Keep the recover screen's autocomplete map alive.

    RecoverMnemonicScreen.get_mnemonic() calls `autocomplete.set_map(lookup(...) + [""])`
    with a TEMPORARY list. The unix binding keeps the C pointer to that list, so
    the next GC leaves the button map dangling and LVGL segfaults on refresh.
    The legacy code is not touched: the map is simply re-set here from a list
    that stays referenced. (Also a real legacy bug worth a note upstream.)
    """
    try:
        if type(scr).__name__ == "RecoverMnemonicScreen" and scr.lookup is not None:
            m = scr.lookup("", 4) + [""]
            _PINNED_MAPS[id(scr)] = m
            scr.autocomplete.set_map(m)
    except Exception as e:
        print("[trace] pin map failed:", e)


def _press_key(scr, index, key):
    """Press one key of an on-screen keyboard (btnm) by its index."""
    if type(scr).__name__ == "InputScreen":
        # remember which symbol page is active so the key list stays right
        if key == "#@":
            scr._trace_extra = True
        elif key == "aA":
            scr._trace_extra = False
    if hasattr(scr, "cb") and callable(getattr(scr, "cb")):
        scr.cb(_FakeBtn(key, index), lv.EVENT.RELEASED)
        _pin_autocomplete_map(scr)
        return None
    if hasattr(scr, "callback") and callable(getattr(scr, "callback")):
        scr.callback(_FakeBtn(key, index), lv.EVENT.RELEASED)
        _pin_autocomplete_map(scr)
        return None
    return "screen has no keyboard callback"


def _press(scr, b):
    """Activate a registered button the way a finger would.

    The Python callback captured at registration is preferred: the binding's
    get_event_cb() hands back an opaque Blob for some buttons in this build."""
    if not b["has_value"]:
        cb = b.get("cb")
        if cb is None or not callable(cb):
            cb = b["btn"].get_event_cb()
        if cb is not None and callable(cb):
            cb(b["btn"], lv.EVENT.RELEASED)
            return None
        return "button has no action"
    scr.set_value(b["value"])
    return None


class _FakeBtn:
    """Stands in for a btnm when a keyboard callback is invoked directly."""
    def __init__(self, text, num=0):
        self._t = text
        self._n = num

    def get_active_btn_text(self):
        return self._t

    def get_active_btn(self):
        return self._n

    def get_btn_ctrl(self, num, ctrl):
        return 0





# /bridge transport (the web simulator's worker polls the files): generated file's own code
# ---------------------------------------------------------------------------- #
TRACE_IN = "/bridge/trace-in.bin"    # what the worker writes: the lines the harness sent
TRACE_OUT = "/bridge/trace-out.bin"  # what the worker reads and posts: the lines the device says
NETWORK = "regtest"


def _read_in():
    """The bytes the worker wrote since the last look; b"" when there are none."""
    try:
        with open(TRACE_IN, "rb") as stream:
            data = stream.read()
    except OSError:
        return b""
    try:
        os.remove(TRACE_IN)
    except OSError:
        pass
    return data


def _append(path, data):
    with open(path, "ab") as stream:
        stream.write(data)


def _fatal(where, e):
    import io
    import sys
    tb = io.StringIO()
    sys.print_exception(e, tb)
    try:
        _append(TRACE_OUT, (json.dumps({"event": "error", "where": where, "error": str(e),
                                        "trace": tb.getvalue()}) + "\n").encode())
    except Exception:
        pass


class TraceGUI(SpecterGUI):
    """The simulator's TraceGUI on the worker's bridge: same protocol, same commands."""

    def __init__(self, *args, **kwargs):
        self.seq = 0
        super().__init__(*args, **kwargs)

    def _write(self, obj):
        try:
            _append(TRACE_OUT, (json.dumps(obj) + "\n").encode())
        except Exception:
            pass

    async def bridge_loop(self):
        res = b""
        while True:
            await asyncio.sleep_ms(30)
            try:
                chunk = _read_in()
                if not chunk:
                    continue
                res += chunk
                if len(res) > 16384:
                    res = b""
                    continue
                while b"\n" in res:
                    line, res = res.split(b"\n", 1)
                    line = line.strip(b"\x00 \t\r\n")
                    if not line:
                        continue
                    if line.startswith(b"!"):
                        await self._spike(line)
                    else:
                        await self._handle(line)
            except Exception as e:
                self._write({"event": "error", "where": "bridge_loop", "error": str(e)})
                res = b""

    async def _spike(self, line):
        # spike-only control lines, not part of the harness protocol
        if line == b"!status":
            import platform
            self._write({"event": "status", "seq": self.seq,
                         "screen": type(self.scr).__name__ if self.scr else None,
                         "gc_mem_free": gc.mem_free(), "waiting": self.waiting,
                         "sd": platform.sdcard.is_present})
        elif line == b"!wipe":
            self._write({"event": "ack", "cmd": "wipe", "ok": False,
                         "error": "the browser build has no wipe: its runtime has no hard_reset"})

    def start(self, *args, **kwargs):
        super().start(*args, **kwargs)
        asyncio.create_task(self.bridge_loop())

    async def update_loop(self, dt):
        # LVGL callbacks raise through display.update(); without this the task
        # would die silently and the GUI would freeze with no trace
        while True:
            try:
                _gui_update(dt)
            except BaseException as e:
                _fatal("update_loop", e)
                return
            await asyncio.sleep_ms(dt)

# --- GENERATED FROM trace_sim.py (TraceGUI: _emit, load/open/close, _handle, _dispatch) --- #

    def _emit(self, scr, popup=False):
        self.seq += 1
        try:
            snap = snapshot(scr, popup)
        except Exception as e:
            snap = {"event": "screen", "screen": type(scr).__name__, "popup": popup,
                    "error": str(e)}
        snap["seq"] = self.seq
        self._write(snap)

    async def load_screen(self, scr):
        if TRACE_DEBUG:
            print("[dbg] load_screen", type(scr).__name__)
        _prune(scr)
        # a new screen is taking over: containers of the previous screen are gone
        _STATE["container_owner"].clear()
        _STATE["last_screen"] = scr
        await super().load_screen(scr)
        _STATE["gen"] += 1
        self._emit(scr, popup=False)

    async def open_popup(self, scr):
        _prune(scr)
        await super().open_popup(scr)
        _STATE["gen"] += 1
        self._emit(scr, popup=True)

    async def close_popup(self):
        await super().close_popup()
        if self.scr is not None:
            self._emit(self.scr, popup=False)

    async def tcp_loop(self):
        res = b""
        while True:
            await asyncio.sleep_ms(30)
            try:
                chunk = self.tcp.read(100)
                if chunk is None:
                    continue
                res += chunk
                while b"\n" in res:
                    line, res = res.split(b"\n", 1)
                    line = line.strip()
                    if line:
                        await self._handle(line)
            except Exception as e:
                print("[trace] loop error:", e)
                res = b""

    async def _handle(self, line):
        if line == b"quit":
            self._write({"event": "ack", "cmd": "quit", "ok": True})
            self._write({"event": "ack", "cmd": "quit", "ok": False, "error": "the browser build has no reset: the session goes on"})
        try:
            if line.startswith(b"{"):
                cmd = json.loads(line)
            else:
                # legacy protocol: bare JSON scalar == set value
                cmd = {"cmd": "set", "value": json.loads("[%s]" % line.decode())[0]}
        except Exception as e:
            self._write({"event": "ack", "ok": False, "error": "bad command: %s" % e, "line": str(line)[:80]})
            return
        name = cmd.get("cmd")
        try:
            err = await self._dispatch(name, cmd)
            self._write({"event": "ack", "cmd": name, "ok": err is None,
                         "error": err, "seq": self.seq})
        except Exception as e:
            self._write({"event": "ack", "cmd": name, "ok": False, "error": str(e)})

    async def _dispatch(self, name, cmd):
        scr = self.scr
        if name == "screen":
            if TRACE_DEBUG:
                print("[dbg] re-emit", type(scr).__name__)
            self._emit(scr, popup=self.background is not None)
            return None
        if scr is None:
            return "no active screen"
        if name == "click":
            want = cmd.get("text")
            for b in _registered_buttons(scr):
                if b["text"] == want or _button_text(scr, b, _geom(b["btn"])) == want:
                    return _press(scr, b)
            # keyboard keys (RecoverMnemonicScreen has no clickable Done button)
            keys = [k for k, _ in _keyboard_keys(scr)]
            if want in keys:
                return _press_key(scr, keys.index(want), want)
            return "no button with text %r" % want
        if name == "set":
            scr.set_value(cmd.get("value"))
            return None
        if name == "pin":
            if not hasattr(scr, "pin"):
                return "not a PinScreen"
            scr.pin.set_text(str(cmd.get("value", "")))
            scr.submit()
            return None
        if name == "cancel":
            scr.cancel()
            return None
        if name == "type":
            if not hasattr(scr, "ta"):
                return "screen has no text area"
            scr.ta.set_text(cmd.get("value", ""))
            return None
        if name == "mnemonic":
            # RecoverMnemonicScreen: type every word through the autocomplete bar
            words = cmd.get("value", "").split()
            if not hasattr(scr, "table") or not hasattr(scr, "check_buttons"):
                return "not a recovery screen"
            for w in words:
                if TRACE_DEBUG:
                    print("[dbg] mnemonic word", w)
                scr.table.autocomplete_word(w.lower())
            scr.check_buttons()
            _pin_autocomplete_map(scr)
            return None
        if name == "digits":
            # numeric keypads: one key press per digit (the model just appends)
            for ch in str(cmd.get("value", "")):
                scr.cb(_FakeBtn(ch), lv.EVENT.RELEASED)
            return None
        if name == "key":
            value = cmd.get("value", "")
            keys = [k for k, _ in _keyboard_keys(scr)]
            if value in keys:
                return _press_key(scr, keys.index(value), value)
            if hasattr(scr, "kb") and hasattr(scr, "cb"):
                scr.cb(_FakeBtn(value), lv.EVENT.RELEASED)
                return None
            if hasattr(scr, "kb") and hasattr(scr, "callback"):
                # RecoverMnemonicScreen keeps its keyboard callback as `callback`
                scr.callback(_FakeBtn(value), lv.EVENT.RELEASED)
                return None
            # screens without a keyboard callback (NewMnemonicScreen, RecoverMnemonicScreen)
            # expose their keyboard keys as ordinary buttons: "<DONE>" -> "<OK> Done"
            want = cmd.get("value", "")
            suffix = want.lstrip("\uf000-\uf0ff ").strip()
            for b in SCREEN_BTNS.get(id(scr), []):
                text = b["text"] or _button_text(scr, b, _geom(b["btn"])) or ""
                if suffix and text.strip().endswith(suffix):
                    return _press(scr, b)
            return "screen has no keyboard callback"
        return "unknown command"




# main.py binds `from gui.specter import SpecterGUI` when it is imported: the
# class is swapped here, before run() imports main.
gui.specter.SpecterGUI = TraceGUI

_trace_dispatch = TraceGUI._dispatch


async def _dispatch_with_identity(self, name, cmd):
    """The identity of the application, as trace_sim.py answers it, then the trace's dispatch."""
    if name == "identity":
        self._write(_code_identity())
        return None
    return await _trace_dispatch(self, name, cmd)


def _code_identity():
    """Where the application was loaded from and which commit git_info names (unknown without
    it), said as the unix simulator says it, with the bridge named."""
    import specter
    try:
        import git_info
        commit = getattr(git_info, "COMMIT", None) or "unknown"
    except ImportError:
        commit = "unknown"
    try:
        import platform
        sd = "present" if platform.sdcard.is_present else "absent"
    except Exception:
        sd = "unknown"
    return {"event": "identity", "code": "frozen" if not specter.__file__.startswith("/") else "source",
            "specter": specter.__file__, "commit": commit, "boot": {}, "sd": sd,
            "bridge": "browser-trace"}


TraceGUI._dispatch = _dispatch_with_identity


def run():
    """Start the unmodified application with the trace GUI (called from trace-boot.py)."""
    _append(TRACE_OUT, b"[trace] console up\n")
    try:
        import main
        print("SPECTER_MAIN_IMPORTED")
        main.main(network=NETWORK)
    except BaseException as e:
        _fatal("main", e)
    while True:
        time.sleep(1)
