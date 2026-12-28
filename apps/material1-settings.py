#!/usr/bin/env python3
"""Material Design 1 Settings app for MDE 1.0.

Preserves all 9 pages, adds proper nmcli terse SSID unescaping, switch state
synchronization with failure rollback, async widget-lifetime safety, and
live color-scheme broadcasting across all MDE daemons.
"""

from __future__ import annotations

import glob
import json
import os
import platform
import re
import shutil
import subprocess
import sys
import threading
from typing import List, Tuple

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
if SCRIPT_DIR not in sys.path:
    sys.path.insert(0, SCRIPT_DIR)

from material1_ui import (
    SCHEMES,
    apply_material1_theme,
    attach_ripples_recursive,
    command_exists,
    load_scheme_name,
    make_appbar,
    notify_all_daemons,
    run_cmd,
    save_scheme_name,
    set_window_icon,
)


def parse_nmcli_terse_line(line: str) -> List[str]:
    """Split an `nmcli -t` line on unescaped colons and unescape \\: and \\\\."""
    fields: List[str] = []
    buf: List[str] = []
    escaped = False
    for ch in line:
        if escaped:
            buf.append(ch)
            escaped = False
        elif ch == "\\":
            escaped = True
        elif ch == ":":
            fields.append("".join(buf))
            buf = []
        else:
            buf.append(ch)
    if escaped:
        buf.append("\\")
    fields.append("".join(buf))
    return fields


def parse_wifi_list(raw: str, limit: int = 10) -> List[Tuple[str, int, str]]:
    """Parse `nmcli -t -f SSID,SIGNAL,SECURITY dev wifi list` output."""
    best = {}
    for line in (raw or "").splitlines():
        line = line.strip()
        if not line:
            continue
        parts = parse_nmcli_terse_line(line)
        ssid = parts[0].strip() if parts else ""
        if not ssid:
            continue
        try:
            sig = int(parts[1].strip()) if len(parts) > 1 and parts[1].strip() else 0
        except ValueError:
            sig = 0
        sec = parts[2].strip() if len(parts) > 2 and parts[2].strip() else "Open"
        prev = best.get(ssid)
        if prev is None or sig > prev[0]:
            best[ssid] = (sig, sec)
    items = [(ssid, sig, sec) for ssid, (sig, sec) in best.items()]
    items.sort(key=lambda x: (-x[1], x[0].lower()))
    return items[:limit]


SETTINGS_PREFS_FILE = os.path.expanduser("~/.config/material1-settings.json")


def load_settings_prefs(path: Optional[str] = None) -> dict:
    target = path or SETTINGS_PREFS_FILE
    defaults = {"show_kde_advanced": False}
    try:
        with open(target, "r", encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(data, dict):
            defaults.update({k: data[k] for k in defaults if k in data})
    except (OSError, json.JSONDecodeError, ValueError):
        pass
    return defaults


def save_settings_prefs(prefs: dict, path: Optional[str] = None) -> None:
    target = path or SETTINGS_PREFS_FILE
    parent = os.path.dirname(target)
    if parent:
        os.makedirs(parent, exist_ok=True)
    tmp = f"{target}.tmp.{os.getpid()}"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(prefs, f, indent=2)
    os.replace(tmp, target)


def parse_wlr_randr_outputs(raw: str) -> List[dict]:
    """Parse `wlr-randr` output into structured monitor dictionaries."""
    outputs: List[dict] = []
    cur: Optional[dict] = None
    in_modes = False
    for line in (raw or "").splitlines():
        if not line.strip():
            continue
        if not line[0].isspace():
            name = line.split()[0].strip()
            cur = {"name": name, "enabled": True, "width": 0, "height": 0, "x": 0, "y": 0, "modes": []}
            outputs.append(cur)
            in_modes = False
            continue
        if cur is None:
            continue
        s = line.strip()
        if s.startswith("Enabled:"):
            cur["enabled"] = "yes" in s.lower()
        elif s.startswith("Position:"):
            m = re.search(r"(-?\d+),(-?\d+)", s)
            if m:
                cur["x"] = int(m.group(1))
                cur["y"] = int(m.group(2))
        elif s == "Modes:":
            in_modes = True
        elif in_modes:
            m = re.match(r"(\d+)x(\d+)\s+px", s)
            if m:
                res = (int(m.group(1)), int(m.group(2)))
                if res not in cur["modes"]:
                    cur["modes"].append(res)
                if "current" in s.lower():
                    cur["width"], cur["height"] = res
        elif s.startswith("Current:") or "px" in s:
            m = re.search(r"(\d+)x(\d+)", s)
            if m and cur["width"] == 0:
                cur["width"], cur["height"] = int(m.group(1)), int(m.group(2))
    # Fallback width/height from first mode if current wasn't tagged
    for o in outputs:
        if (o["width"] == 0 or o["height"] == 0) and o["modes"]:
            o["width"], o["height"] = o["modes"][0]
    return outputs


def choose_mirror_resolution(outputs: List[dict]) -> Optional[Tuple[int, int]]:
    """Return the largest common (width, height) supported by all outputs."""
    if not outputs:
        return None
    mode_sets = [set(o.get("modes") or []) for o in outputs if o.get("modes")]
    if len(mode_sets) >= 2:
        common = set.intersection(*mode_sets)
        if common:
            return max(common, key=lambda r: (r[0] * r[1], r[0]))
    first = outputs[0]
    if first.get("width", 0) > 0 and first.get("height", 0) > 0:
        return (first["width"], first["height"])
    return None


def build_display_mode_cmd(outputs: List[dict], mode: str) -> Optional[List[str]]:
    """Build a `wlr-randr` command for `extend` or `duplicate` (mirror) layout."""
    if len(outputs) < 2:
        return None
    mode = mode.strip().lower()
    cmd = ["wlr-randr"]
    if mode == "duplicate":
        mirror_res = choose_mirror_resolution(outputs)
        for o in outputs:
            cmd.extend(["--output", o["name"], "--on", "--pos", "0,0"])
            if mirror_res:
                cmd.extend(["--mode", f"{mirror_res[0]}x{mirror_res[1]}"])
        return cmd
    if mode == "extend":
        cur_x = 0
        for o in outputs:
            cmd.extend(["--output", o["name"], "--on", "--pos", f"{cur_x},0"])
            if o.get("width", 0) > 0 and o.get("height", 0) > 0:
                cmd.extend(["--mode", f"{o['width']}x{o['height']}"])
            cur_x += o.get("width") or 1920
        return cmd
    return None


def parse_volume_percent(raw: str) -> int | None:
    """Extract first percentage integer from `pactl get-sink-volume` output."""
    m = re.search(r"(\d+)\s*%", raw or "")
    if not m:
        return None
    return max(0, min(150, int(m.group(1))))


def main() -> None:
    import gi

    gi.require_version("Gdk", "3.0")
    gi.require_version("Gtk", "3.0")
    from gi.repository import Gdk, GLib, Gtk

    class MaterialSettings(Gtk.Window):
        def __init__(self):
            super().__init__(title="Settings")
            self.set_wmclass("material1-settings", "material1-settings")
            self.set_default_size(840, 640)
            set_window_icon(self, "mde-settings.svg")
            self._destroyed = False
            self._vol_timer = 0
            self._bri_timer = 0
            self.connect("destroy", self._on_destroy)

            root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
            root.get_style_context().add_class("m1-canvas")

            self._prefs = load_settings_prefs()
            self._kde_btn = Gtk.Button(label="KDE ADVANCED")
            self._kde_btn.get_style_context().add_class("m1-btn-appbar")
            self._kde_btn.set_sensitive(command_exists("systemsettings"))
            self._kde_btn.set_tooltip_text(
                "Open KDE System Settings" if command_exists("systemsettings") else "systemsettings is not installed"
            )
            self._kde_btn.connect("clicked", lambda *_: self._launch_optional(["systemsettings"]))
            self._kde_btn.set_no_show_all(True)
            if self._prefs.get("show_kde_advanced") and command_exists("systemsettings"):
                self._kde_btn.show()
            root.pack_start(make_appbar("Settings", "System Preferences", right_widgets=[self._kde_btn]), False, False, 0)

            split = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)
            nav_scroll = Gtk.ScrolledWindow()
            nav_scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
            nav_scroll.set_size_request(218, -1)
            self.nav = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
            self.nav.get_style_context().add_class("m1-drawer")
            nav_scroll.add(self.nav)

            self.stack = Gtk.Stack()
            self.stack.set_transition_type(Gtk.StackTransitionType.CROSSFADE)

            pages = [
                ("network", "network-wireless", "Wi-Fi & Network", self.build_network_page),
                ("bluetooth", "bluetooth", "Bluetooth", self.build_bluetooth_page),
                ("sound", "audio-volume-high", "Sound", self.build_sound_page),
                ("display", "video-display", "Display & Brightness", self.build_display_page),
                ("power", "battery", "Power & Battery", self.build_power_page),
                ("input", "input-touchpad", "Mouse & Touchpad", self.build_input_page),
                ("theme", "preferences-desktop-theme", "Appearance", self.build_theme_page),
                ("datetime", "preferences-system-time", "Date & Time", self.build_datetime_page),
                ("about", "help-about", "About Tablet", self.build_about_page),
            ]

            self.nav_buttons = {}
            self.page_boxes = {}
            self.page_builders = {}
            self.built_pages = set()
            for key, icon, label, builder in pages:
                btn = Gtk.Button()
                btn.get_style_context().add_class("m1-nav-item")
                row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
                row.pack_start(Gtk.Image.new_from_icon_name(icon, Gtk.IconSize.MENU), False, False, 0)
                row.pack_start(Gtk.Label(label=label, xalign=0), True, True, 0)
                btn.add(row)
                btn.connect("clicked", lambda _, k=key: self.select_page(k))
                self.nav.pack_start(btn, False, False, 0)
                self.nav_buttons[key] = btn

                scroll = Gtk.ScrolledWindow()
                box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
                box.set_border_width(16)
                scroll.add(box)
                self.stack.add_named(scroll, key)
                self.page_boxes[key] = box
                self.page_builders[key] = builder

            split.pack_start(nav_scroll, False, False, 0)
            split.pack_start(self.stack, True, True, 0)
            root.pack_start(split, True, True, 0)
            self.add(root)
            self.select_page("network")

        def _on_destroy(self, _win):
            self._destroyed = True
            for tid in (self._vol_timer, self._bri_timer):
                if tid:
                    GLib.source_remove(tid)
            self._vol_timer = 0
            self._bri_timer = 0
            Gtk.main_quit()

        def _safe_idle(self, fn):
            def wrapper():
                if self._destroyed:
                    return False
                fn()
                return False

            GLib.idle_add(wrapper)

        def _launch_optional(self, cmd):
            if not command_exists(cmd[0]):
                return
            try:
                subprocess.Popen(cmd, start_new_session=True)
            except OSError:
                pass

        def make_banner(self, parent, text="", kind="m1-status-warn"):
            lbl = Gtk.Label(label=text, xalign=0)
            lbl.set_line_wrap(True)
            lbl.get_style_context().add_class(kind)
            lbl.set_no_show_all(True)
            if text:
                lbl.show()
            parent.pack_start(lbl, False, False, 0)
            return lbl

        def set_banner(self, lbl, text, kind="m1-status-error"):
            ctx = lbl.get_style_context()
            for cls in ("m1-status-error", "m1-status-ok", "m1-status-warn"):
                ctx.remove_class(cls)
            if not text:
                lbl.hide()
                return
            ctx.add_class(kind)
            lbl.set_text(text)
            lbl.show()

        def select_page(self, key: str):
            if key not in self.built_pages:
                self.built_pages.add(key)
                box = self.page_boxes[key]
                self.page_builders[key](box)
                box.show_all()
            self.stack.set_visible_child_name(key)
            for k, b in self.nav_buttons.items():
                ctx = b.get_style_context()
                if k == key:
                    ctx.add_class("m1-nav-item-active")
                else:
                    ctx.remove_class("m1-nav-item-active")

        def card(self, parent, title: str):
            lbl = Gtk.Label(label=title, xalign=0)
            lbl.get_style_context().add_class("m1-section-label")
            parent.pack_start(lbl, False, False, 0)
            c = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
            c.get_style_context().add_class("m1-card")
            parent.pack_start(c, False, False, 0)
            return c

        def setting_row(self, parent, title: str, subtitle: str, widget):
            row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
            row.get_style_context().add_class("m1-row")
            col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=1)
            col.set_valign(Gtk.Align.CENTER)
            t = Gtk.Label(label=title, xalign=0)
            t.set_line_wrap(True)
            t.get_style_context().add_class("m1-title")
            col.pack_start(t, False, False, 0)
            if subtitle:
                s = Gtk.Label(label=subtitle, xalign=0)
                s.set_line_wrap(True)
                s.get_style_context().add_class("m1-sub")
                col.pack_start(s, False, False, 0)
            row.pack_start(col, True, True, 0)
            widget.set_valign(Gtk.Align.CENTER)
            row.pack_end(widget, False, False, 0)
            parent.pack_start(row, False, False, 0)

        def build_network_page(self, box):
            banner = self.make_banner(box)
            if not command_exists("nmcli"):
                self.set_banner(banner, "nmcli (NetworkManager) is not installed.", "m1-status-warn")
                return

            c = self.card(box, "WI-FI")
            state = {"sync": True}
            sw = Gtk.Switch()
            sw.set_sensitive(False)

            def on_wifi_toggle(_sw, desired):
                if state["sync"]:
                    return False
                sw.set_sensitive(False)

                def worker():
                    rc, _, err = run_cmd(["nmcli", "radio", "wifi", "on" if desired else "off"], timeout=6.0)
                    _, radio_out, _ = run_cmd(["nmcli", "radio", "wifi"], timeout=3.0)
                    actual = radio_out.strip().lower() == "enabled"

                    def finish():
                        state["sync"] = True
                        sw.set_active(actual)
                        state["sync"] = False
                        sw.set_sensitive(True)
                        if rc != 0:
                            self.set_banner(banner, err or "Failed to change Wi-Fi state.", "m1-status-error")
                        else:
                            self.set_banner(banner, "Wi-Fi enabled." if actual else "Wi-Fi disabled.", "m1-status-ok")

                    self._safe_idle(finish)

                threading.Thread(target=worker, daemon=True).start()
                return True

            sw.connect("state-set", on_wifi_toggle)
            self.setting_row(c, "Wi-Fi", "Enable wireless networking", sw)

            active_lbl = Gtk.Label(label="Checking connection...", xalign=0)
            active_lbl.set_line_wrap(True)
            active_lbl.get_style_context().add_class("m1-sub")
            c.pack_start(active_lbl, False, False, 0)

            c2 = self.card(box, "AVAILABLE NETWORKS")
            scanning_lbl = Gtk.Label(label="Scanning networks...", xalign=0)
            scanning_lbl.get_style_context().add_class("m1-sub")
            c2.pack_start(scanning_lbl, False, False, 0)

            def load_worker():
                rc_r, radio_out, err_r = run_cmd(["nmcli", "radio", "wifi"], timeout=3.0)
                wifi_on = radio_out.strip().lower() == "enabled"
                _, active_out, _ = run_cmd(
                    ["nmcli", "-t", "-f", "NAME,DEVICE", "connection", "show", "--active"], timeout=4.0
                )
                active_items = []
                for ln in active_out.splitlines():
                    parts = parse_nmcli_terse_line(ln)
                    if parts and parts[0]:
                        active_items.append(f"{parts[0]} ({parts[1]})" if len(parts) > 1 and parts[1] else parts[0])
                active_txt = "  |  ".join(active_items) if active_items else "Not connected"
                nets = []
                if wifi_on:
                    _, nets_out, _ = run_cmd(
                        ["nmcli", "-t", "-f", "SSID,SIGNAL,SECURITY", "dev", "wifi", "list"], timeout=6.0
                    )
                    nets = parse_wifi_list(nets_out, limit=8)

                def apply_ui():
                    state["sync"] = True
                    sw.set_active(wifi_on)
                    state["sync"] = False
                    sw.set_sensitive(rc_r == 0)
                    if rc_r != 0:
                        self.set_banner(banner, err_r or "Could not query Wi-Fi status.", "m1-status-error")
                    active_lbl.set_text(f"Active: {active_txt}")
                    c2.remove(scanning_lbl)
                    if not nets:
                        empty = Gtk.Label(
                            label="No Wi-Fi networks found." if wifi_on else "Turn on Wi-Fi to scan networks.",
                            xalign=0,
                        )
                        empty.get_style_context().add_class("m1-sub")
                        c2.pack_start(empty, False, False, 0)
                    else:
                        for ssid, sig, sec in nets:
                            btn = Gtk.Button(label="CONNECT")
                            btn.get_style_context().add_class("m1-btn-flat")

                            def _connect(_b, target_ssid=ssid):
                                self.set_banner(banner, f"Connecting to {target_ssid}...", "m1-status-warn")

                                def conn_worker():
                                    rc_c, _, err_c = run_cmd(["nmcli", "dev", "wifi", "connect", target_ssid], timeout=15.0)
                                    self._safe_idle(
                                        lambda: self.set_banner(
                                            banner,
                                            f"Connected to {target_ssid}." if rc_c == 0 else (err_c or f"Failed to connect to {target_ssid}."),
                                            "m1-status-ok" if rc_c == 0 else "m1-status-error",
                                        )
                                    )

                                threading.Thread(target=conn_worker, daemon=True).start()

                            btn.connect("clicked", _connect)
                            self.setting_row(c2, ssid, f"Signal {sig}% • {sec}", btn)
                    c2.show_all()

                self._safe_idle(apply_ui)

            threading.Thread(target=load_worker, daemon=True).start()

        def build_bluetooth_page(self, box):
            banner = self.make_banner(box)
            if not command_exists("bluetoothctl"):
                self.set_banner(banner, "bluetoothctl (bluez) is not installed.", "m1-status-warn")
                return

            c = self.card(box, "BLUETOOTH")
            state = {"sync": True}
            sw = Gtk.Switch()
            sw.set_sensitive(False)

            def on_bt_toggle(_sw, desired):
                if state["sync"]:
                    return False
                sw.set_sensitive(False)

                def worker():
                    rc, _, err = run_cmd(["bluetoothctl", "power", "on" if desired else "off"], timeout=5.0)
                    _, show_out, _ = run_cmd(["bluetoothctl", "show"], timeout=3.0)
                    actual = "Powered: yes" in show_out

                    def finish():
                        state["sync"] = True
                        sw.set_active(actual)
                        state["sync"] = False
                        sw.set_sensitive(True)
                        if rc != 0:
                            self.set_banner(banner, err or "Failed to change Bluetooth power state.", "m1-status-error")
                        else:
                            self.set_banner(banner, "Bluetooth enabled." if actual else "Bluetooth disabled.", "m1-status-ok")

                    self._safe_idle(finish)

                threading.Thread(target=worker, daemon=True).start()
                return True

            sw.connect("state-set", on_bt_toggle)
            self.setting_row(c, "Bluetooth", "Discover and connect wireless devices", sw)

            c2 = self.card(box, "PAIRED DEVICES")
            loading = Gtk.Label(label="Loading paired devices...", xalign=0)
            loading.get_style_context().add_class("m1-sub")
            c2.pack_start(loading, False, False, 0)

            def load_worker():
                rc_s, show_out, err_s = run_cmd(["bluetoothctl", "show"], timeout=3.0)
                powered = "Powered: yes" in show_out
                rc_d, devs_out, _ = run_cmd(["bluetoothctl", "devices", "Paired"], timeout=3.0)
                devs = []
                if rc_d == 0:
                    for line in devs_out.splitlines():
                        parts = line.split(" ", 2)
                        if len(parts) >= 3:
                            devs.append((parts[1], parts[2]))

                def apply_ui():
                    state["sync"] = True
                    sw.set_active(powered)
                    state["sync"] = False
                    sw.set_sensitive(rc_s == 0)
                    if rc_s != 0:
                        self.set_banner(banner, err_s or "No Bluetooth controller detected.", "m1-status-warn")
                    c2.remove(loading)
                    if not devs:
                        empty = Gtk.Label(label="No paired devices found.", xalign=0)
                        empty.get_style_context().add_class("m1-sub")
                        c2.pack_start(empty, False, False, 0)
                    else:
                        for mac, name in devs[:8]:
                            btn = Gtk.Button(label="CONNECT")
                            btn.get_style_context().add_class("m1-btn-flat")

                            def _conn(_b, m=mac, n=name):
                                self.set_banner(banner, f"Connecting to {n}...", "m1-status-warn")

                                def cw():
                                    rc_c, _, err_c = run_cmd(["bluetoothctl", "connect", m], timeout=12.0)
                                    self._safe_idle(
                                        lambda: self.set_banner(
                                            banner,
                                            f"Connected to {n}." if rc_c == 0 else (err_c or f"Failed to connect to {n}."),
                                            "m1-status-ok" if rc_c == 0 else "m1-status-error",
                                        )
                                    )

                                threading.Thread(target=cw, daemon=True).start()

                            btn.connect("clicked", _conn)
                            self.setting_row(c2, name, mac, btn)
                    c2.show_all()

                self._safe_idle(apply_ui)

            threading.Thread(target=load_worker, daemon=True).start()

        def build_sound_page(self, box):
            banner = self.make_banner(box)
            if not command_exists("pactl"):
                self.set_banner(banner, "pactl (pulseaudio-utils) is not installed.", "m1-status-warn")
                return

            c = self.card(box, "OUTPUT AUDIO")
            scale = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0, 100, 2)
            scale.set_size_request(220, -1)
            rc_v, vol_txt, err_v = run_cmd(["pactl", "get-sink-volume", "@DEFAULT_SINK@"], timeout=2.0)
            cur = parse_volume_percent(vol_txt)
            if rc_v == 0 and cur is not None:
                scale.set_value(min(100, cur))
            else:
                scale.set_value(50)
                scale.set_sensitive(False)
                self.set_banner(banner, err_v or "Audio output sink unavailable.", "m1-status-warn")

            def _apply_vol():
                self._vol_timer = 0
                if self._destroyed:
                    return False
                val = max(0, min(100, int(scale.get_value())))
                rc, _, err = run_cmd(["pactl", "set-sink-volume", "@DEFAULT_SINK@", f"{val}%"], timeout=2.0)
                if rc != 0:
                    self.set_banner(banner, err or "Failed to update output volume.", "m1-status-error")
                return False

            def _on_vol_changed(_s):
                if self._vol_timer:
                    GLib.source_remove(self._vol_timer)
                self._vol_timer = GLib.timeout_add(80, _apply_vol)

            scale.connect("value-changed", _on_vol_changed)
            self.setting_row(c, "Media Volume", "Speaker & headphone output", scale)

            rc_m, mute_out, _ = run_cmd(["pactl", "get-sink-mute", "@DEFAULT_SINK@"], timeout=2.0)
            sw = Gtk.Switch()
            sw.set_active("yes" in mute_out.lower())
            sw.set_sensitive(rc_m == 0)
            sw.connect(
                "state-set",
                lambda _s, st: (
                    run_cmd(["pactl", "set-sink-mute", "@DEFAULT_SINK@", "1" if st else "0"], timeout=2.0)[0] != 0
                ),
            )
            self.setting_row(c, "Mute Output", "Silence system audio", sw)

            c2 = self.card(box, "MICROPHONE")
            rc_mic, mic_out, _ = run_cmd(["pactl", "get-source-mute", "@DEFAULT_SOURCE@"], timeout=2.0)
            mic_sw = Gtk.Switch()
            mic_sw.set_active("yes" in mic_out.lower())
            mic_sw.set_sensitive(rc_mic == 0)
            mic_sw.connect(
                "state-set",
                lambda _s, st: (
                    run_cmd(["pactl", "set-source-mute", "@DEFAULT_SOURCE@", "1" if st else "0"], timeout=2.0)[0] != 0
                ),
            )
            self.setting_row(c2, "Mute Microphone", "Disable default audio input", mic_sw)

        def build_display_page(self, box):
            banner = self.make_banner(box)
            c = self.card(box, "BRIGHTNESS")
            has_backlight = bool(glob.glob("/sys/class/backlight/*"))
            b_scale = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 5, 100, 5)
            b_scale.set_size_request(220, -1)

            if command_exists("brightnessctl") and has_backlight:
                rc1, cur_b, _ = run_cmd(["brightnessctl", "get"], timeout=2.0)
                rc2, max_b, _ = run_cmd(["brightnessctl", "max"], timeout=2.0)
                if rc1 == 0 and rc2 == 0 and cur_b.isdigit() and max_b.isdigit() and int(max_b) > 0:
                    b_scale.set_value(int(cur_b) * 100 / int(max_b))
                else:
                    b_scale.set_value(75)

                def _apply_bri():
                    self._bri_timer = 0
                    if self._destroyed:
                        return False
                    val = int(b_scale.get_value())
                    rc, _, err = run_cmd(["brightnessctl", "set", f"{val}%"], timeout=2.0)
                    if rc != 0:
                        self.set_banner(banner, err or "Failed to update brightness.", "m1-status-error")
                    return False

                def _on_bri_changed(_s):
                    if self._bri_timer:
                        GLib.source_remove(self._bri_timer)
                    self._bri_timer = GLib.timeout_add(80, _apply_bri)

                b_scale.connect("value-changed", _on_bri_changed)
            else:
                b_scale.set_value(100)
                b_scale.set_sensitive(False)
                if not command_exists("brightnessctl"):
                    self.set_banner(banner, "brightnessctl is not installed.", "m1-status-warn")
                else:
                    self.set_banner(banner, "No backlight device found on this hardware.", "m1-status-warn")
            self.setting_row(c, "Screen Brightness", "Adjust backlight level", b_scale)

            c2 = self.card(box, "CONNECTED MONITORS")
            outputs = []
            if command_exists("wlr-randr"):
                rc, info, err = run_cmd(["wlr-randr"], timeout=3.0)
                if rc == 0 and info:
                    outputs = parse_wlr_randr_outputs(info)
                    txt = info[:600]
                else:
                    txt = err or "No monitor details reported."
            else:
                txt = "Install wlr-randr to inspect and configure Wayland display outputs."
            lbl = Gtk.Label(label=txt, xalign=0)
            lbl.set_line_wrap(True)
            lbl.get_style_context().add_class("m1-sub")
            c2.pack_start(lbl, False, False, 0)

            c3 = self.card(box, "MULTI-DISPLAY LAYOUT")
            mode_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
            ext_btn = Gtk.Button(label="EXTEND SCREENS")
            ext_btn.get_style_context().add_class("m1-btn-raised")
            dup_btn = Gtk.Button(label="DUPLICATE / MIRROR")
            dup_btn.get_style_context().add_class("m1-btn-flat")
            can_dual = command_exists("wlr-randr") and len(outputs) >= 2
            ext_btn.set_sensitive(can_dual)
            dup_btn.set_sensitive(can_dual)

            def _apply_layout(mode_name: str):
                if not command_exists("wlr-randr"):
                    self.set_banner(banner, "Install wlr-randr to extend or duplicate displays.", "m1-status-warn")
                    return
                rc_q, out_q, _ = run_cmd(["wlr-randr"], timeout=3.0)
                cur_outs = parse_wlr_randr_outputs(out_q) if rc_q == 0 else outputs
                cmd = build_display_mode_cmd(cur_outs, mode_name)
                if not cmd:
                    self.set_banner(banner, "Connect a second monitor to use Extend or Duplicate.", "m1-status-warn")
                    return
                rc1, _, err1 = run_cmd(cmd, timeout=4.0)
                if rc1 == 0 and mode_name == "duplicate":
                    # labwc 0.20.x workaround: applying shared 0,0 pos a second time ensures mirror sticks
                    GLib.timeout_add(150, lambda c=cmd: (run_cmd(c, timeout=4.0), False)[1])
                if rc1 == 0:
                    label = "Duplicate (Mirror)" if mode_name == "duplicate" else "Extend"
                    self.set_banner(banner, f"Applied {label} layout.", "m1-status-ok")
                else:
                    self.set_banner(banner, err1 or "Failed to apply display layout.", "m1-status-error")

            ext_btn.connect("clicked", lambda *_: _apply_layout("extend"))
            dup_btn.connect("clicked", lambda *_: _apply_layout("duplicate"))
            mode_row.pack_start(ext_btn, False, False, 0)
            mode_row.pack_start(dup_btn, False, False, 0)
            hint_txt = (
                f"{len(outputs)} display(s) detected."
                if command_exists("wlr-randr")
                else "Install wlr-randr to enable Extend / Duplicate."
            )
            if command_exists("wlr-randr") and len(outputs) < 2:
                hint_txt += " Connect a second monitor to enable these options."
            hint = Gtk.Label(label=hint_txt, xalign=0)
            hint.set_line_wrap(True)
            hint.get_style_context().add_class("m1-sub")
            c3.pack_start(mode_row, False, False, 4)
            c3.pack_start(hint, False, False, 0)

            c_opt = self.card(box, "OPTIONAL INTEGRATIONS")
            kde_sw = Gtk.Switch()
            kde_sw.set_active(bool(self._prefs.get("show_kde_advanced")))
            kde_sw.set_sensitive(command_exists("systemsettings"))
            def _on_kde_toggle(sw, _param):
                enabled = bool(sw.get_active())
                self._prefs["show_kde_advanced"] = enabled
                save_settings_prefs(self._prefs)
                if enabled and command_exists("systemsettings"):
                    self._kde_btn.show()
                else:
                    self._kde_btn.hide()
            kde_sw.connect("notify::active", _on_kde_toggle)
            kde_sub = "Show the KDE System Settings button in the header" if command_exists("systemsettings") else "KDE systemsettings is not installed"
            self.setting_row(c_opt, "KDE Advanced Button (Optional)", kde_sub, kde_sw)

        def build_power_page(self, box):
            banner = self.make_banner(box)
            c = self.card(box, "BATTERY")
            bats = glob.glob("/sys/class/power_supply/BAT*")
            if bats:
                bat = bats[0]
                cap_p = os.path.join(bat, "capacity")
                st_p = os.path.join(bat, "status")
                cap = open(cap_p, encoding="utf-8").read().strip() if os.path.exists(cap_p) else "?"
                st = open(st_p, encoding="utf-8").read().strip() if os.path.exists(st_p) else "Unknown"
                val = Gtk.Label(label=f"{cap}% ({st})", xalign=1)
            else:
                val = Gtk.Label(label="AC Power / Desktop", xalign=1)
            val.get_style_context().add_class("m1-sub")
            self.setting_row(c, "Battery Status", "Current charge and state", val)

            c2 = self.card(box, "POWER PROFILE")
            if not command_exists("powerprofilesctl"):
                self.set_banner(banner, "powerprofilesctl (power-profiles-daemon) is not installed.", "m1-status-warn")
                note = Gtk.Label(label="Install power-profiles-daemon to switch profiles.", xalign=0)
                note.get_style_context().add_class("m1-sub")
                c2.pack_start(note, False, False, 0)
                return

            rc_p, cur_p, _ = run_cmd(["powerprofilesctl", "get"], timeout=2.0)
            active_prof = cur_p.strip() if rc_p == 0 and cur_p.strip() else "balanced"
            row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
            prof_btns = {}

            def sync_buttons(selected: str):
                for name, btn in prof_btns.items():
                    ctx = btn.get_style_context()
                    ctx.remove_class("m1-btn-raised")
                    ctx.remove_class("m1-btn-flat")
                    ctx.add_class("m1-btn-raised" if name == selected else "m1-btn-flat")

            for prof in ("power-saver", "balanced", "performance"):
                b = Gtk.Button(label=prof.upper())
                prof_btns[prof] = b

                def _set_prof(_b, target=prof):
                    rc, _, err = run_cmd(["powerprofilesctl", "set", target], timeout=3.0)
                    if rc == 0:
                        sync_buttons(target)
                        self.set_banner(banner, f"Power profile set to {target}.", "m1-status-ok")
                    else:
                        self.set_banner(banner, err or f"Failed to set profile '{target}'.", "m1-status-error")

                b.connect("clicked", _set_prof)
                row.pack_start(b, False, False, 0)
            sync_buttons(active_prof)
            c2.pack_start(row, False, False, 0)

        def build_input_page(self, box):
            banner = self.make_banner(box)
            if not command_exists("gsettings"):
                self.set_banner(banner, "gsettings is not installed.", "m1-status-warn")
                return
            c = self.card(box, "TOUCHPAD & POINTER")
            _, nat_out, _ = run_cmd(["gsettings", "get", "org.gnome.desktop.peripherals.touchpad", "natural-scroll"])
            sw = Gtk.Switch()
            sw.set_active(nat_out.strip() == "true")
            sw.connect(
                "state-set",
                lambda _s, st: (
                    run_cmd(
                        ["gsettings", "set", "org.gnome.desktop.peripherals.touchpad", "natural-scroll", "true" if st else "false"]
                    )[0]
                    != 0
                ),
            )
            self.setting_row(c, "Natural Scrolling", "Tablet-style reverse scroll direction", sw)

            _, tap_out, _ = run_cmd(["gsettings", "get", "org.gnome.desktop.peripherals.touchpad", "tap-to-click"])
            sw2 = Gtk.Switch()
            sw2.set_active(tap_out.strip() == "true")
            sw2.connect(
                "state-set",
                lambda _s, st: (
                    run_cmd(
                        ["gsettings", "set", "org.gnome.desktop.peripherals.touchpad", "tap-to-click", "true" if st else "false"]
                    )[0]
                    != 0
                ),
            )
            self.setting_row(c, "Tap to Click", "Single tap acts as left click", sw2)

        def build_theme_page(self, box):
            banner = self.make_banner(box)
            c_scheme = self.card(box, "COLOR SCHEME (MATERIALUI.CO)")
            self.scheme_buttons = {}
            current = load_scheme_name()

            def pick_scheme(name: str):
                save_scheme_name(name)
                apply_material1_theme(name)
                notify_all_daemons("RELOAD_THEME")
                for n, b in self.scheme_buttons.items():
                    ctx = b.get_style_context()
                    ctx.remove_class("m1-btn-raised")
                    ctx.remove_class("m1-btn-flat")
                    if n == name:
                        b.set_label("ACTIVE")
                        ctx.add_class("m1-btn-raised")
                    else:
                        b.set_label("APPLY")
                        ctx.add_class("m1-btn-flat")
                self.set_banner(banner, f"Applied '{name}' scheme across MDE apps.", "m1-status-ok")

            for name, info in SCHEMES.items():
                row_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
                row_box.get_style_context().add_class("m1-row")

                swatch = Gtk.DrawingArea()
                swatch.set_size_request(28, 28)
                swatch.set_valign(Gtk.Align.CENTER)

                def draw_swatch(_da, cr, p=info["primary"], a=info["accent"]):
                    c1 = Gdk.RGBA()
                    c1.parse(p)
                    c2 = Gdk.RGBA()
                    c2.parse(a)
                    cr.arc(14, 14, 13, 0, 6.283)
                    cr.set_source_rgb(c1.red, c1.green, c1.blue)
                    cr.fill()
                    cr.arc(21, 21, 6, 0, 6.283)
                    cr.set_source_rgb(c2.red, c2.green, c2.blue)
                    cr.fill()

                swatch.connect("draw", draw_swatch)

                col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=1)
                col.set_valign(Gtk.Align.CENTER)
                t = Gtk.Label(label=name, xalign=0)
                t.get_style_context().add_class("m1-title")
                s = Gtk.Label(label=info["desc"], xalign=0)
                s.set_line_wrap(True)
                s.get_style_context().add_class("m1-sub")
                col.pack_start(t, False, False, 0)
                col.pack_start(s, False, False, 0)

                btn = Gtk.Button(label="ACTIVE" if name == current else "APPLY")
                btn.set_valign(Gtk.Align.CENTER)
                btn.get_style_context().add_class("m1-btn-raised" if name == current else "m1-btn-flat")
                btn.connect("clicked", lambda _, n=name: pick_scheme(n))
                self.scheme_buttons[name] = btn

                row_box.pack_start(swatch, False, False, 0)
                row_box.pack_start(col, True, True, 0)
                row_box.pack_end(btn, False, False, 0)
                c_scheme.pack_start(row_box, False, False, 0)

            c = self.card(box, "SYSTEM GTK & ICONS")
            apply_btn = Gtk.Button(label="APPLY THEME")
            apply_btn.get_style_context().add_class("m1-btn-raised")
            apply_btn.set_sensitive(command_exists("gsettings"))

            def _apply_gtk(_b):
                msgs = []
                if os.path.isdir("/usr/share/themes/Materia") or os.path.isdir(os.path.expanduser("~/.local/share/themes/Materia")):
                    run_cmd(["gsettings", "set", "org.gnome.desktop.interface", "gtk-theme", "Materia"])
                    msgs.append("Materia GTK")
                else:
                    msgs.append("Materia GTK not installed (MDE CSS active)")
                if os.path.isdir("/usr/share/icons/Papirus") or os.path.isdir(os.path.expanduser("~/.local/share/icons/Papirus")):
                    run_cmd(["gsettings", "set", "org.gnome.desktop.interface", "icon-theme", "Papirus"])
                    msgs.append("Papirus icons")
                run_cmd(["gsettings", "set", "org.gnome.desktop.interface", "font-name", "Roboto 10"])
                self.set_banner(banner, "Updated: " + ", ".join(msgs), "m1-status-ok")

            apply_btn.connect("clicked", _apply_gtk)
            self.setting_row(c, "GTK & Icons", "Papirus + Roboto (+ Materia if installed)", apply_btn)

            _, cs_out, _ = run_cmd(["gsettings", "get", "org.gnome.desktop.interface", "color-scheme"])
            dark_sw = Gtk.Switch()
            dark_sw.set_active("prefer-dark" in cs_out)
            dark_sw.set_sensitive(command_exists("gsettings"))
            dark_sw.connect(
                "state-set",
                lambda _s, st: (
                    run_cmd(
                        ["gsettings", "set", "org.gnome.desktop.interface", "color-scheme", "prefer-dark" if st else "prefer-light"]
                    )[0]
                    != 0
                ),
            )
            self.setting_row(c, "Dark Mode Preference", "Switch system color-scheme hint", dark_sw)

        def build_datetime_page(self, box):
            banner = self.make_banner(box)
            c = self.card(box, "DATE & TIME")
            if not command_exists("timedatectl"):
                self.set_banner(banner, "timedatectl is not installed.", "m1-status-warn")
                return
            rc, t_info, err = run_cmd(["timedatectl"], timeout=3.0)
            lbl = Gtk.Label(label=t_info if rc == 0 else (err or "Could not query system clock."), xalign=0)
            lbl.set_line_wrap(True)
            lbl.get_style_context().add_class("m1-sub")
            c.pack_start(lbl, False, False, 0)

        def build_about_page(self, box):
            c = self.card(box, "DEVICE INFORMATION")
            total, used, _ = shutil.disk_usage(os.path.expanduser("~"))
            gb = 1024 ** 3
            os_name = "Fedora Linux"
            if os.path.exists("/etc/os-release"):
                with open("/etc/os-release", encoding="utf-8") as f:
                    for line in f:
                        if line.startswith("PRETTY_NAME="):
                            os_name = line.split("=", 1)[1].strip().strip('"')
                            break
            rows = [
                ("OS", os_name),
                ("Desktop", "Material DE (MDE 1.0)"),
                ("Hostname", platform.node()),
                ("Kernel", platform.release()),
                ("Architecture", platform.machine()),
                ("Compositor", "Labwc (Wayland)"),
                ("Storage", f"{used / gb:.1f} GB / {total / gb:.1f} GB used"),
            ]
            for k, v in rows:
                val = Gtk.Label(label=v, xalign=1)
                val.get_style_context().add_class("m1-sub")
                self.setting_row(c, k, "", val)

    apply_material1_theme()
    win = MaterialSettings()
    attach_ripples_recursive(win)
    win.show_all()
    Gtk.main()


if __name__ == "__main__":
    main()
