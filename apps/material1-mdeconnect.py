#!/usr/bin/env python3
"""MDE Connect — Native Material Design 1 (Amber/Orange/Yellow) UI for kdeconnectd.

Talks directly to the org.kde.kdeconnect D-Bus service (with kdeconnect-cli
fallback for actions) and never wraps KDE's GUI application.
"""

from __future__ import annotations

import os
import re
import sys
import threading
import time
from typing import Dict, List, Optional, Tuple

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
if SCRIPT_DIR not in sys.path:
    sys.path.insert(0, SCRIPT_DIR)

from material1_ui import (
    apply_material1_theme,
    attach_ripples_recursive,
    command_exists,
    make_appbar,
    make_fab,
    run_cmd,
    set_window_icon,
)

DBUS_DEST = "org.kde.kdeconnect"
DBUS_ROOT = "/modules/kdeconnect"


def parse_dbus_device_ids(raw: str) -> List[str]:
    """Parse `gdbus call ... daemon.devices` return tuple into device IDs."""
    return re.findall(r"'([^']+)'", raw or "")


def parse_dbus_string(raw: str) -> Optional[str]:
    """Parse gdbus Properties.Get string variant like `(<'Pixel 7'>,)`."""
    m = re.search(r"<'([^']*)'>", raw or "")
    return m.group(1) if m else None


def parse_dbus_bool(raw: str) -> bool:
    return "true" in (raw or "").lower()


def parse_battery_charge(raw: str) -> Optional[int]:
    """Parse gdbus Properties.Get int32 variant; return None if out of 0..100."""
    m = re.search(r"(-?\d+)", raw or "")
    if not m:
        return None
    val = int(m.group(1))
    return val if 0 <= val <= 100 else None


def parse_devices_cli(raw: str) -> List[Dict]:
    """Parse `kdeconnect-cli -l` lines like `- Pixel 7: abc123 (paired and reachable)`."""
    devices: List[Dict] = []
    for line in (raw or "").splitlines():
        s = line.strip()
        if not s.startswith("- "):
            continue
        m = re.match(r"^-\s+(.+?):\s+(\S+)\s+\((.+?)\)$", s)
        if not m:
            continue
        name, dev_id, status = m.group(1).strip(), m.group(2).strip(), m.group(3).strip()
        low = status.lower()
        paired = "paired" in low and "not paired" not in low
        reachable = "reachable" in low and "not reachable" not in low
        devices.append(
            {
                "name": name,
                "id": dev_id,
                "status": status.capitalize(),
                "paired": paired,
                "reachable": reachable,
            }
        )
    return devices


def _split_gvariant_items(s: str) -> List[str]:
    """Split a comma-separated GVariant sequence respecting quotes, (), and []."""
    items: List[str] = []
    buf: List[str] = []
    depth_paren = 0
    depth_bracket = 0
    quote: Optional[str] = None
    escape = False
    for ch in s:
        if escape:
            buf.append(ch)
            escape = False
            continue
        if quote is not None:
            buf.append(ch)
            if ch == "\\":
                escape = True
            elif ch == quote:
                quote = None
            continue
        if ch in ("'", '"'):
            quote = ch
            buf.append(ch)
        elif ch == "(":
            depth_paren += 1
            buf.append(ch)
        elif ch == ")":
            depth_paren = max(0, depth_paren - 1)
            buf.append(ch)
        elif ch == "[":
            depth_bracket += 1
            buf.append(ch)
        elif ch == "]":
            depth_bracket = max(0, depth_bracket - 1)
            buf.append(ch)
        elif ch == "," and depth_paren == 0 and depth_bracket == 0:
            part = "".join(buf).strip()
            if part:
                items.append(part)
            buf = []
        else:
            buf.append(ch)
    tail = "".join(buf).strip()
    if tail:
        items.append(tail)
    return items


def _strip_gvariant_quotes(s: str) -> str:
    """Strip outer GVariant string quotes/variant wrappers and normalize whitespace."""
    t = (s or "").strip()
    while len(t) >= 2 and t[0] == "<" and t[-1] == ">":
        t = t[1:-1].strip()
    if len(t) >= 2 and t[0] == t[-1] and t[0] in ("'", '"'):
        q = t[0]
        t = t[1:-1]
        t = t.replace("\\" + q, q).replace("\\n", " ").replace("\\r", " ").replace("\\t", " ")
        t = t.replace("\\\\", "\\")
    return re.sub(r"\s+", " ", t).strip()


def _extract_quoted_strings(s: str) -> List[str]:
    """Extract all single- or double-quoted strings from a GVariant snippet."""
    out: List[str] = []
    i = 0
    n = len(s)
    while i < n:
        ch = s[i]
        if ch in ("'", '"'):
            q = ch
            i += 1
            buf: List[str] = []
            while i < n:
                c = s[i]
                if c == "\\" and i + 1 < n:
                    nxt = s[i + 1]
                    if nxt == "n":
                        buf.append(" ")
                    elif nxt == "r":
                        buf.append(" ")
                    elif nxt == "t":
                        buf.append(" ")
                    else:
                        buf.append(nxt)
                    i += 2
                    continue
                if c == q:
                    i += 1
                    break
                buf.append(c)
                i += 1
            val = re.sub(r"\s+", " ", "".join(buf)).strip()
            if val:
                out.append(val)
        else:
            i += 1
    return out


def _looks_like_address(val: str) -> bool:
    """Return True if a string looks like a phone number, short code, or email/handle."""
    t = val.strip()
    if not t or len(t) > 40:
        return False
    # Phone number or short code (digits, optional +, spaces, dashes, parens)
    if re.fullmatch(r"\+?[\d\s\-()]{3,20}", t) and sum(c.isdigit() for c in t) >= 3:
        return True
    # Email / RCS-style identifier
    if "@" in t and " " not in t and len(t) <= 40:
        return True
    return False


def _truncate_preview(text: str, max_len: int = 180) -> str:
    clean = re.sub(r"\s+", " ", (text or "")).strip()
    if len(clean) <= max_len:
        return clean
    return clean[: max_len - 1].rstrip() + "…"


def parse_conversations_dbus(raw: str, limit: int = 25) -> List[Dict]:
    """Parse gdbus `conversations.activeConversations` output into thread dicts.

    Handles real KDE Connect GVariant tuples (including nested parentheses,
    double-quoted bodies containing apostrophes, and `a(s)` address arrays)
    without requiring GVariant C bindings.
    """
    text = (raw or "").strip()
    if not text:
        return []

    # Strip outer gdbus tuple wrapper `(<...>,)` or `([...],)`
    inner = text
    if inner.startswith("(") and inner.endswith(")"):
        inner = inner[1:-1].strip()
        if inner.endswith(","):
            inner = inner[:-1].strip()
    if inner.startswith("[") and inner.endswith("]"):
        inner = inner[1:-1].strip()

    entries = _split_gvariant_items(inner)
    threads: List[Dict] = []
    seen = set()

    for entry in entries:
        e = entry.strip()
        while len(e) >= 2 and e[0] == "<" and e[-1] == ">":
            e = e[1:-1].strip()
        if e.startswith("(") and e.endswith(")"):
            fields = _split_gvariant_items(e[1:-1])
        else:
            fields = [e]

        address = ""
        body = ""
        # Typical KDE Connect ConversationMessage struct:
        # (event_field, body, [(addr1,), ...], date, type, read, thread_id, ...)
        for f in fields:
            fs = f.strip()
            if fs.startswith("[") and fs.endswith("]"):
                for q in _extract_quoted_strings(fs):
                    if _looks_like_address(q):
                        address = q
                        break
            elif fs and fs[0] in ("'", '"', "<"):
                val = _strip_gvariant_quotes(fs)
                if not val:
                    continue
                if not address and _looks_like_address(val):
                    address = val
                elif not body:
                    body = val

        # Fallback: scan all quoted strings in entry
        if not address or not body:
            for q in _extract_quoted_strings(e):
                if not address and _looks_like_address(q):
                    address = q
                elif not body and q != address:
                    body = q

        if not address and not body:
            continue
        final_addr = address or "Unknown sender"
        final_prev = _truncate_preview(body) if body else "(No message preview)"
        key = (final_addr, final_prev)
        if key in seen:
            continue
        seen.add(key)
        threads.append({"address": final_addr, "preview": final_prev})
        if len(threads) >= limit:
            return threads

    return threads

def list_conversations_dbus(dev_id: str) -> Tuple[List[Dict], str]:
    """Request and read SMS conversations from kdeconnectd over session D-Bus."""
    if not command_exists("gdbus"):
        return [], "gdbus is not installed; cannot read SMS conversations."
    path = f"{DBUS_ROOT}/devices/{dev_id}"
    # Ask phone to sync latest SMS threads (non-fatal if unsupported/slow)
    run_cmd(
        [
            "gdbus", "call", "--session",
            "--dest", DBUS_DEST,
            "--object-path", path,
            "--method", "org.kde.kdeconnect.device.conversations.requestAllConversationThreads",
        ],
        timeout=2.5,
    )
    rc, out, err = run_cmd(
        [
            "gdbus", "call", "--session",
            "--dest", DBUS_DEST,
            "--object-path", path,
            "--method", "org.kde.kdeconnect.device.conversations.activeConversations",
        ],
        timeout=3.5,
    )
    if rc != 0:
        return [], err or "SMS conversations interface unavailable. Enable SMS permission in KDE Connect on your phone."
    return parse_conversations_dbus(out), ""


def daemon_running() -> bool:
    rc, _, _ = run_cmd(["pgrep", "-x", "kdeconnectd"], timeout=1.5)
    if rc == 0:
        return True
    if command_exists("gdbus"):
        rc_d, _, _ = run_cmd(
            [
                "gdbus", "call", "--session",
                "--dest", DBUS_DEST,
                "--object-path", DBUS_ROOT,
                "--method", "org.kde.kdeconnect.daemon.announcedName",
            ],
            timeout=1.5,
        )
        return rc_d == 0
    return False


def start_daemon() -> Tuple[bool, str]:
    import subprocess

    if daemon_running():
        return True, "kdeconnectd is already running."
    for candidate in ("/usr/libexec/kdeconnectd", "/usr/bin/kdeconnectd", "kdeconnectd"):
        if os.path.isabs(candidate) and not os.path.isfile(candidate):
            continue
        if not os.path.isabs(candidate) and not command_exists(candidate):
            continue
        try:
            subprocess.Popen(
                [candidate],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                start_new_session=True,
            )
            for _ in range(8):
                time.sleep(0.15)
                if daemon_running():
                    return True, f"Started kdeconnectd ({candidate})."
            return True, "kdeconnectd launch requested; waiting for D-Bus registration."
        except OSError as exc:
            return False, f"Failed to start {candidate}: {exc}"
    return False, "kdeconnectd not found. Install kde-connect to enable MDE Connect."


def gdbus_prop(path: str, iface: str, prop: str) -> Tuple[int, str, str]:
    if not command_exists("gdbus"):
        return 127, "", "gdbus not installed"
    return run_cmd(
        [
            "gdbus", "call", "--session",
            "--dest", DBUS_DEST,
            "--object-path", path,
            "--method", "org.freedesktop.DBus.Properties.Get",
            iface, prop,
        ],
        timeout=1.8,
    )


def get_battery_info(dev_id: str) -> Tuple[Optional[int], bool]:
    rc, raw_c, _ = gdbus_prop(
        f"{DBUS_ROOT}/devices/{dev_id}/battery",
        "org.kde.kdeconnect.device.battery",
        "charge",
    )
    if rc != 0:
        return None, False
    pct = parse_battery_charge(raw_c)
    if pct is None:
        return None, False
    _, raw_chg, _ = gdbus_prop(
        f"{DBUS_ROOT}/devices/{dev_id}/battery",
        "org.kde.kdeconnect.device.battery",
        "isCharging",
    )
    return pct, parse_dbus_bool(raw_chg)


def list_devices_dbus() -> Tuple[List[Dict], str]:
    if not command_exists("gdbus"):
        return [], "gdbus not installed"
    rc, out, err = run_cmd(
        [
            "gdbus", "call", "--session",
            "--dest", DBUS_DEST,
            "--object-path", DBUS_ROOT,
            "--method", "org.kde.kdeconnect.daemon.devices",
            "false", "false",
        ],
        timeout=2.0,
    )
    if rc != 0:
        return [], err or "Could not reach org.kde.kdeconnect on session D-Bus."
    devices: List[Dict] = []
    for dev_id in parse_dbus_device_ids(out):
        base = f"{DBUS_ROOT}/devices/{dev_id}"
        _, name_raw, _ = gdbus_prop(base, "org.kde.kdeconnect.device", "name")
        name = parse_dbus_string(name_raw) or dev_id
        _, paired_raw, _ = gdbus_prop(base, "org.kde.kdeconnect.device", "isPaired")
        _, reach_raw, _ = gdbus_prop(base, "org.kde.kdeconnect.device", "isReachable")
        paired = parse_dbus_bool(paired_raw)
        reachable = parse_dbus_bool(reach_raw)
        status = (
            "Paired and reachable" if paired and reachable
            else "Paired (offline)" if paired
            else "Reachable (not paired)" if reachable
            else "Offline"
        )
        devices.append(
            {
                "name": name,
                "id": dev_id,
                "status": status,
                "paired": paired,
                "reachable": reachable,
            }
        )
    return devices, ""


def main() -> None:
    import gi

    gi.require_version("Gdk", "3.0")
    gi.require_version("Gtk", "3.0")
    from gi.repository import GLib, Gtk, Pango

    class MDEConnectWindow(Gtk.Window):
        def __init__(self):
            super().__init__(title="MDE Connect")
            self.set_wmclass("material1-mdeconnect", "material1-mdeconnect")
            self.set_default_size(820, 560)
            self.set_size_request(320, 360)
            set_window_icon(self, "mde-connect.svg")
            self.active_tab = "devices"
            self._destroyed = False
            self._scanning = False
            self._devices: List[Dict] = []
            self._sms_device_id: Optional[str] = None
            self._sms_number_draft = ""
            self.connect("destroy", self._on_destroy)

            overlay = Gtk.Overlay()
            root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
            root.get_style_context().add_class("m1-canvas")

            self.daemon_badge = Gtk.Label(label="DAEMON CHECK")
            self.daemon_badge.get_style_context().add_class("m1-badge-yellow")
            self.daemon_badge.set_valign(Gtk.Align.CENTER)

            root.pack_start(
                make_appbar(
                    "MDE Connect",
                    "Native MD1 UI powered by kdeconnectd",
                    variant="m1-appbar-amber",
                    right_widgets=[self.daemon_badge],
                ),
                False,
                False,
                0,
            )

            tab_bar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)
            tab_bar.get_style_context().add_class("m1-tabs-amber")
            self.tab_buttons = {}
            for key, label in [("devices", "DEVICES"), ("messages", "MESSAGES"), ("daemon", "DAEMON STATUS")]:
                btn = Gtk.Button(label=label)
                btn.set_can_focus(False)
                btn.get_style_context().add_class("m1-tab-btn")
                btn.connect("clicked", lambda _, k=key: self.switch_tab(k))
                tab_bar.pack_start(btn, False, False, 0)
                self.tab_buttons[key] = btn
            root.pack_start(tab_bar, False, False, 0)

            self.banner = Gtk.Label(label="", xalign=0)
            self.banner.set_line_wrap(True)
            self.banner.set_line_wrap_mode(Pango.WrapMode.WORD_CHAR)
            self.banner.set_width_chars(1)
            self.banner.set_max_width_chars(1)
            self.banner.get_style_context().add_class("m1-status-warn")
            self.banner.set_no_show_all(True)
            self.banner.set_margin_start(16)
            self.banner.set_margin_end(16)
            self.banner.set_margin_top(8)
            root.pack_start(self.banner, False, False, 0)

            self.status_lbl = Gtk.Label(label="Scanning for devices...", xalign=0)
            self.status_lbl.get_style_context().add_class("m1-sub")
            self.status_lbl.set_margin_start(16)
            self.status_lbl.set_line_wrap(True)
            self.status_lbl.set_line_wrap_mode(Pango.WrapMode.WORD_CHAR)
            self.status_lbl.set_width_chars(1)
            self.status_lbl.set_max_width_chars(1)
            self.status_lbl.set_margin_end(16)
            self.status_lbl.set_margin_top(8)
            root.pack_start(self.status_lbl, False, False, 0)

            scroll = Gtk.ScrolledWindow()
            scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
            if hasattr(scroll, 'set_propagate_natural_width'):
                scroll.set_propagate_natural_width(False)
            self.list_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
            self.list_box.set_size_request(0, -1)
            self.list_box.set_border_width(16)
            scroll.add(self.list_box)
            root.pack_start(scroll, True, True, 0)

            overlay.add(root)
            self.fab = make_fab("↻", "Refresh Devices", self.refresh_devices)
            self.fab.get_style_context().add_class("m1-fab-amber")
            overlay.add_overlay(self.fab)
            self.add(overlay)

            self.switch_tab("devices")

        def _on_destroy(self, _win):
            self._destroyed = True
            Gtk.main_quit()

        def _safe_idle(self, fn):
            def wrapper():
                if self._destroyed:
                    return False
                fn()
                return False

            GLib.idle_add(wrapper)

        def show_banner(self, text: str, kind: str = "m1-status-ok"):
            ctx = self.banner.get_style_context()
            for cls in ("m1-status-error", "m1-status-ok", "m1-status-warn"):
                ctx.remove_class(cls)
            if not text:
                self.banner.hide()
                return
            ctx.add_class(kind)
            self.banner.set_text(text)
            self.banner.show()

        def clear_list(self):
            for c in self.list_box.get_children():
                self.list_box.remove(c)

        def switch_tab(self, key: str):
            self.active_tab = key
            for k, b in self.tab_buttons.items():
                ctx = b.get_style_context()
                if k == key:
                    ctx.add_class("m1-tab-btn-amber-active")
                else:
                    ctx.remove_class("m1-tab-btn-amber-active")
            if hasattr(self, "fab"):
                self.fab.set_visible(key != "messages")
            if key == "devices":
                self.refresh_devices()
            elif key == "messages":
                self.render_messages_tab()
            else:
                self.render_daemon_status()

        def update_badge(self, running: bool):
            self.daemon_badge.set_text("DAEMON ONLINE" if running else "DAEMON STOPPED")

        def refresh_devices(self):
            if self._scanning:
                return
            self._scanning = True
            self.status_lbl.set_text("Scanning network via kdeconnectd...")

            def worker():
                running = daemon_running()
                if not running:
                    start_daemon()
                    running = daemon_running()

                err_msg = ""
                devs: List[Dict] = []
                if running:
                    if command_exists("kdeconnect-cli"):
                        run_cmd(["kdeconnect-cli", "--refresh"], timeout=4.0)
                    devs, dbus_err = list_devices_dbus()
                    if not devs and command_exists("kdeconnect-cli"):
                        rc_c, raw_c, cli_err = run_cmd(["kdeconnect-cli", "-l"], timeout=4.0)
                        if rc_c == 0:
                            devs = parse_devices_cli(raw_c)
                        else:
                            err_msg = cli_err or dbus_err
                    elif not devs and dbus_err:
                        err_msg = dbus_err
                else:
                    err_msg = "kdeconnectd is not running or not installed."

                for d in devs:
                    if d["paired"] and d["reachable"]:
                        pct, chg = get_battery_info(d["id"])
                        d["battery"] = pct
                        d["charging"] = chg
                    else:
                        d["battery"] = None
                        d["charging"] = False

                def finish():
                    self._scanning = False
                    self.update_badge(running)
                    if err_msg:
                        self.show_banner(err_msg, "m1-status-warn")
                    self._devices = list(devs)
                    if not self._sms_device_id:
                        for _d in devs:
                            if _d["paired"] and _d["reachable"]:
                                self._sms_device_id = _d["id"]
                                break
                    if self.active_tab == "devices":
                        self.render_devices(devs, running)

                self._safe_idle(finish)

            threading.Thread(target=worker, daemon=True).start()

        def render_daemon_status(self):
            self.clear_list()
            running = daemon_running()
            self.update_badge(running)
            self.status_lbl.set_text("Background daemon health")

            hdr = Gtk.Label(label="KDE CONNECT DAEMON (KDECONNECTD)", xalign=0)
            hdr.get_style_context().add_class("m1-section-label")
            hdr.get_style_context().add_class("m1-section-amber")
            self.list_box.pack_start(hdr, False, False, 0)

            card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
            card.get_style_context().add_class("m1-card-amber")
            title = Gtk.Label(label="Daemon Running" if running else "Daemon Not Running", xalign=0)
            title.get_style_context().add_class("m1-title")
            sub = Gtk.Label(
                label="MDE Connect talks directly to org.kde.kdeconnect over D-Bus without launching KDE's GUI app.",
                xalign=0,
            )
            sub.set_line_wrap(True)
            sub.get_style_context().add_class("m1-sub")
            card.pack_start(title, False, False, 0)
            card.pack_start(sub, False, False, 0)

            tools = [
                ("gdbus", command_exists("gdbus")),
                ("kdeconnect-cli", command_exists("kdeconnect-cli")),
                ("kdeconnectd", os.path.isfile("/usr/libexec/kdeconnectd") or os.path.isfile("/usr/bin/kdeconnectd") or command_exists("kdeconnectd")),
            ]
            t_lbl = Gtk.Label(
                label="Tools: " + "  •  ".join(f"{n}: {'OK' if ok else 'Missing'}" for n, ok in tools),
                xalign=0,
            )
            t_lbl.set_line_wrap(True)
            t_lbl.get_style_context().add_class("m1-sub")
            card.pack_start(t_lbl, False, False, 0)

            start_btn = Gtk.Button(label="START DAEMON")
            start_btn.set_halign(Gtk.Align.START)
            start_btn.get_style_context().add_class("m1-btn-amber")

            def _do_start(_b):
                start_btn.set_sensitive(False)

                def sw():
                    ok, msg = start_daemon()

                    def done():
                        start_btn.set_sensitive(True)
                        self.show_banner(msg, "m1-status-ok" if ok else "m1-status-error")
                        self.render_daemon_status()

                    self._safe_idle(done)

                threading.Thread(target=sw, daemon=True).start()

            start_btn.connect("clicked", _do_start)
            card.pack_start(start_btn, False, False, 0)

            self.list_box.pack_start(card, False, False, 0)
            self.list_box.show_all()

        def _run_cli_action(self, label: str, args: List[str], refresh_after: bool = False):
            if not command_exists("kdeconnect-cli"):
                self.show_banner("kdeconnect-cli is not installed.", "m1-status-error")
                return
            self.show_banner(f"{label}...", "m1-status-warn")

            def worker():
                rc, out, err = run_cmd(["kdeconnect-cli"] + args, timeout=10.0)

                def done():
                    if rc == 0:
                        self.show_banner(out or f"{label} succeeded.", "m1-status-ok")
                        if refresh_after:
                            self.refresh_devices()
                    else:
                        self.show_banner(err or f"{label} failed (exit {rc}).", "m1-status-error")

                self._safe_idle(done)

            threading.Thread(target=worker, daemon=True).start()

        def render_devices(self, devs: List[Dict], running: bool):
            if self.active_tab != "devices":
                return
            self.clear_list()
            if not devs:
                self.status_lbl.set_text("No devices found on this network.")
                card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
                card.get_style_context().add_class("m1-card-amber")
                t = Gtk.Label(
                    label="No devices detected yet" if running else "kdeconnectd is not running",
                    xalign=0,
                )
                t.get_style_context().add_class("m1-title")
                s = Gtk.Label(
                    label="Keep your phone on the same Wi-Fi network with KDE Connect open, then tap the yellow refresh button.",
                    xalign=0,
                )
                s.set_line_wrap(True)
                s.get_style_context().add_class("m1-sub")
                card.pack_start(t, False, False, 0)
                card.pack_start(s, False, False, 0)
                if not running:
                    b = Gtk.Button(label="START DAEMON")
                    b.get_style_context().add_class("m1-btn-amber")
                    b.set_halign(Gtk.Align.START)
                    b.connect(
                        "clicked",
                        lambda *_: threading.Thread(
                            target=lambda: (start_daemon(), self._safe_idle(self.refresh_devices)),
                            daemon=True,
                        ).start(),
                    )
                    card.pack_start(b, False, False, 0)
                self.list_box.pack_start(card, False, False, 0)
                self.list_box.show_all()
                return

            online_cnt = sum(1 for _d in devs if _d["paired"] and _d["reachable"])
            summary = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=18)
            summary.get_style_context().add_class("m1-card-amber")
            for lbl_txt, val_txt in (
                ("DISCOVERED", str(len(devs))),
                ("PAIRED ONLINE", str(online_cnt)),
                ("DAEMON", "ONLINE" if running else "STOPPED"),
            ):
                col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
                vl = Gtk.Label(label=val_txt, xalign=0)
                vl.get_style_context().add_class("m1-title")
                ll = Gtk.Label(label=lbl_txt, xalign=0)
                ll.get_style_context().add_class("m1-sub")
                col.pack_start(vl, False, False, 0)
                col.pack_start(ll, False, False, 0)
                summary.pack_start(col, True, True, 0)
            self.list_box.pack_start(summary, False, False, 0)

            hdr = Gtk.Label(label="NEARBY & PAIRED DEVICES", xalign=0)
            hdr.get_style_context().add_class("m1-section-label")
            hdr.get_style_context().add_class("m1-section-amber")
            self.list_box.pack_start(hdr, False, False, 0)

            self.status_lbl.set_text(f"{len(devs)} device(s) discovered via kdeconnectd")
            for d in devs:
                card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
                card.get_style_context().add_class("m1-card-amber" if d["reachable"] else "m1-card")

                top = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
                icon_name = "smartphone" if "phone" in d["name"].lower() else "network-wireless"
                icon = Gtk.Image.new_from_icon_name(icon_name, Gtk.IconSize.DND)
                icon.set_pixel_size(36)
                top.pack_start(icon, False, False, 0)

                info = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
                info.set_valign(Gtk.Align.CENTER)
                t = Gtk.Label(label=d["name"], xalign=0)
                t.set_line_wrap(True)
                t.get_style_context().add_class("m1-title")
                sub_txt = d["status"]
                if d.get("battery") is not None:
                    chg_txt = " (Charging)" if d.get("charging") else ""
                    sub_txt += f"  •  Battery {d['battery']}%{chg_txt}"
                s = Gtk.Label(label=sub_txt, xalign=0)
                s.set_line_wrap(True)
                s.get_style_context().add_class("m1-sub")
                info.pack_start(t, False, False, 0)
                info.pack_start(s, False, False, 0)
                top.pack_start(info, True, True, 0)
                card.pack_start(top, False, False, 0)
                if d.get("battery") is not None:
                    bbar = Gtk.ProgressBar()
                    bbar.set_fraction(max(0.0, min(1.0, d["battery"] / 100.0)))
                    bbar.set_show_text(True)
                    chg_txt = " (Charging)" if d.get("charging") else ""
                    bbar.set_text(f"Battery {d['battery']}%{chg_txt}")
                    card.pack_start(bbar, False, False, 0)

                actions = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
                dev_id = d["id"]
                if not d["paired"]:
                    pair_b = Gtk.Button(label="PAIR")
                    pair_b.get_style_context().add_class("m1-btn-amber")
                    pair_b.connect(
                        "clicked",
                        lambda _b, i=dev_id, n=d["name"]: self._run_cli_action(
                            f"Pair {n}", ["-d", i, "--pair"], refresh_after=True
                        ),
                    )
                    actions.pack_start(pair_b, False, False, 0)
                else:
                    if d["reachable"]:
                        for lbl, args in [
                            ("PING", ["-d", dev_id, "--ping"]),
                            ("RING PHONE", ["-d", dev_id, "--ring"]),
                        ]:
                            b = Gtk.Button(label=lbl)
                            b.get_style_context().add_class("m1-btn-amber")
                            b.connect(
                                "clicked",
                                lambda _b, l=lbl, a=args: self._run_cli_action(l, a),
                            )
                            actions.pack_start(b, False, False, 0)

                        send_b = Gtk.Button(label="SEND FILE")
                        send_b.get_style_context().add_class("m1-btn-amber-flat")
                        send_b.connect("clicked", lambda _b, i=dev_id: self.send_file_dialog(i))
                        actions.pack_start(send_b, False, False, 0)

                        sms_b = Gtk.Button(label="MESSAGES")
                        sms_b.get_style_context().add_class("m1-btn-amber-flat")
                        def _open_msgs(_b, i=dev_id):
                            self._sms_device_id = i
                            self.switch_tab("messages")
                        sms_b.connect("clicked", _open_msgs)
                        actions.pack_start(sms_b, False, False, 0)

                    unpair_b = Gtk.Button(label="UNPAIR")
                    unpair_b.get_style_context().add_class("m1-btn-amber-flat")
                    unpair_b.connect(
                        "clicked",
                        lambda _b, i=dev_id, n=d["name"]: self._run_cli_action(
                            f"Unpair {n}", ["-d", i, "--unpair"], refresh_after=True
                        ),
                    )
                    actions.pack_end(unpair_b, False, False, 0)

                card.pack_start(actions, False, False, 0)
                self.list_box.pack_start(card, False, False, 0)

            self.list_box.show_all()

        def render_messages_tab(self, threads: Optional[List[Dict]] = None, error_text: str = ""):
            self.clear_list()
            self.status_lbl.set_text("SMS threads via kdeconnectd (RCS appears only if mirrored to Android SMS/MMS)")

            paired_online = [d for d in self._devices if d["paired"] and d["reachable"]]
            if not paired_online:
                card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
                card.get_style_context().add_class("m1-card-amber")
                t = Gtk.Label(label="No paired phone online", xalign=0)
                t.get_style_context().add_class("m1-title")
                s = Gtk.Label(
                    label="Open the DEVICES tab and pair/connect your phone on the same Wi-Fi network to view SMS messages.",
                    xalign=0,
                )
                s.set_line_wrap(True)
                s.get_style_context().add_class("m1-sub")
                go_b = Gtk.Button(label="GO TO DEVICES")
                go_b.set_halign(Gtk.Align.START)
                go_b.get_style_context().add_class("m1-btn-amber")
                go_b.connect("clicked", lambda *_: self.switch_tab("devices"))
                card.pack_start(t, False, False, 0)
                card.pack_start(s, False, False, 0)
                card.pack_start(go_b, False, False, 0)
                self.list_box.pack_start(card, False, False, 0)
                self.list_box.show_all()
                return

            if not self._sms_device_id or all(d["id"] != self._sms_device_id for d in paired_online):
                self._sms_device_id = paired_online[0]["id"]

            # Top toolbar: device picker + load button
            bar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
            bar.get_style_context().add_class("m1-card-amber")
            combo = Gtk.ComboBoxText()
            combo.set_hexpand(True)
            for _cell in combo.get_cells():
                if hasattr(_cell, 'set_property'):
                    try:
                        _cell.set_property('ellipsize', Pango.EllipsizeMode.END)
                    except TypeError:
                        pass
            active_idx = 0
            for idx, d in enumerate(paired_online):
                combo.append(d["id"], d["name"])
                if d["id"] == self._sms_device_id:
                    active_idx = idx
            combo.set_active(active_idx)

            def _on_pick(c):
                did = c.get_active_id()
                if did:
                    self._sms_device_id = did

            combo.connect("changed", _on_pick)
            load_btn = Gtk.Button(label="LOAD THREADS")
            load_btn.get_style_context().add_class("m1-btn-amber")
            bar.pack_start(combo, True, True, 0)
            bar.pack_end(load_btn, False, False, 0)
            self.list_box.pack_start(bar, False, False, 0)

            def _fetch(_b=None):
                dev_id = self._sms_device_id
                if not dev_id:
                    return
                load_btn.set_sensitive(False)
                self.show_banner("Requesting SMS conversations from kdeconnectd...", "m1-status-warn")

                def worker():
                    found, err = list_conversations_dbus(dev_id)

                    def done():
                        load_btn.set_sensitive(True)
                        if err:
                            self.show_banner(err, "m1-status-warn")
                        elif found:
                            self.show_banner(f"Loaded {len(found)} conversation(s).", "m1-status-ok")
                        else:
                            self.show_banner("No conversations returned yet. Open KDE Connect on your phone and grant SMS permission.", "m1-status-warn")
                        self.render_messages_tab(found, err)

                    self._safe_idle(done)

                threading.Thread(target=worker, daemon=True).start()

            load_btn.connect("clicked", _fetch)

            # Inline SMS composer (auto-filled when user taps REPLY)
            comp = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
            comp.get_style_context().add_class("m1-card")
            comp_hdr = Gtk.Label(label="SEND OR REPLY (SMS)", xalign=0)
            comp_hdr.get_style_context().add_class("m1-section-label")
            comp_hdr.get_style_context().add_class("m1-section-amber")
            num_e = Gtk.Entry()
            num_e.set_placeholder_text("Phone number (tap REPLY to auto-fill)")
            num_e.set_width_chars(8)
            num_e.set_hexpand(True)
            num_e.set_text(self._sms_number_draft)
            num_e.get_style_context().add_class("m1-entry")
            msg_e = Gtk.Entry()
            msg_e.set_placeholder_text("Write your SMS message...")
            msg_e.set_width_chars(8)
            msg_e.set_hexpand(True)
            msg_e.get_style_context().add_class("m1-entry")
            send_b = Gtk.Button(label="SEND SMS")
            send_b.set_halign(Gtk.Align.START)
            send_b.get_style_context().add_class("m1-btn-amber")

            def _do_send(*_):
                num = num_e.get_text().strip()
                msg = msg_e.get_text().strip()
                self._sms_number_draft = num
                if not num or not msg:
                    self.show_banner("Enter both a phone number and message.", "m1-status-warn")
                    return
                msg_e.set_text("")
                self._run_cli_action(
                    f"Send SMS to {num}",
                    ["-d", self._sms_device_id, "--send-sms", msg, "--destination", num],
                )

            send_b.connect("clicked", _do_send)
            msg_e.connect("activate", _do_send)
            comp.pack_start(comp_hdr, False, False, 0)
            comp.pack_start(num_e, False, False, 0)
            comp.pack_start(msg_e, False, False, 0)
            comp.pack_start(send_b, False, False, 0)
            self.list_box.pack_start(comp, False, False, 0)

            # Thread list
            th_hdr = Gtk.Label(label="RECENT CONVERSATIONS", xalign=0)
            th_hdr.get_style_context().add_class("m1-section-label")
            th_hdr.get_style_context().add_class("m1-section-amber")
            self.list_box.pack_start(th_hdr, False, False, 0)

            if threads is None:
                hint = Gtk.Label(label="Tap LOAD SMS THREADS above to fetch messages from your paired phone.", xalign=0)
                hint.set_line_wrap(True)
                hint.set_line_wrap_mode(Pango.WrapMode.WORD_CHAR)
                hint.set_width_chars(1)
                hint.get_style_context().add_class("m1-sub")
                self.list_box.pack_start(hint, False, False, 0)
            elif not threads:
                empty = Gtk.Label(label=error_text or "No SMS threads returned yet.", xalign=0)
                empty.set_line_wrap(True)
                empty.set_line_wrap_mode(Pango.WrapMode.WORD_CHAR)
                empty.set_width_chars(1)
                empty.get_style_context().add_class("m1-sub")
                self.list_box.pack_start(empty, False, False, 0)
            else:
                for th in threads:
                    tc = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
                    tc.get_style_context().add_class("m1-card-amber")
                    tc.set_hexpand(True)
                    col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
                    col.set_hexpand(True)
                    col.set_size_request(0, -1)
                    addr_lbl = Gtk.Label(label=th["address"], xalign=0)
                    addr_lbl.set_selectable(True)
                    addr_lbl.set_ellipsize(Pango.EllipsizeMode.END)
                    addr_lbl.set_width_chars(1)
                    addr_lbl.set_max_width_chars(1)
                    addr_lbl.set_hexpand(True)
                    addr_lbl.get_style_context().add_class("m1-title")
                    prev_lbl = Gtk.Label(label=th["preview"], xalign=0)
                    prev_lbl.set_line_wrap(True)
                    prev_lbl.set_line_wrap_mode(Pango.WrapMode.WORD_CHAR)
                    prev_lbl.set_width_chars(1)
                    prev_lbl.set_max_width_chars(1)
                    prev_lbl.set_hexpand(True)
                    prev_lbl.get_style_context().add_class("m1-sub")
                    col.pack_start(addr_lbl, False, False, 0)
                    col.pack_start(prev_lbl, False, False, 0)
                    reply_b = Gtk.Button(label="REPLY")
                    reply_b.set_valign(Gtk.Align.CENTER)
                    reply_b.get_style_context().add_class("m1-btn-amber")

                    def _use_num(_b, a=th["address"]):
                        self._sms_number_draft = a
                        num_e.set_text(a)
                        msg_e.grab_focus()

                    reply_b.connect("clicked", _use_num)
                    tc.pack_start(col, True, True, 0)
                    tc.pack_end(reply_b, False, False, 0)
                    self.list_box.pack_start(tc, False, False, 0)

            self.list_box.show_all()

        def send_file_dialog(self, dev_id: str):
            dlg = Gtk.FileChooserDialog(
                title="Send File to Device",
                parent=self,
                action=Gtk.FileChooserAction.OPEN,
            )
            dlg.add_buttons(Gtk.STOCK_CANCEL, Gtk.ResponseType.CANCEL, Gtk.STOCK_OPEN, Gtk.ResponseType.OK)
            if dlg.run() == Gtk.ResponseType.OK:
                path = dlg.get_filename()
                if path and os.path.isfile(path):
                    self._run_cli_action(f"Send {os.path.basename(path)}", ["-d", dev_id, "--share", path])
                elif path:
                    self.show_banner("Selected file does not exist.", "m1-status-error")
            dlg.destroy()

        def send_sms_dialog(self, dev_id: str):
            dlg = Gtk.Dialog(title="Send SMS", transient_for=self, flags=0)
            dlg.add_buttons(Gtk.STOCK_CANCEL, Gtk.ResponseType.CANCEL, "SEND", Gtk.ResponseType.OK)
            area = dlg.get_content_area()
            area.set_spacing(8)
            area.set_border_width(12)
            num_e = Gtk.Entry()
            num_e.set_placeholder_text("Phone number")
            msg_e = Gtk.Entry()
            msg_e.set_placeholder_text("Message text")
            area.pack_start(num_e, False, False, 0)
            area.pack_start(msg_e, False, False, 0)
            dlg.show_all()
            if dlg.run() == Gtk.ResponseType.OK:
                num = num_e.get_text().strip()
                msg = msg_e.get_text().strip()
                if not num or not msg:
                    self.show_banner("Enter both a phone number and message.", "m1-status-warn")
                else:
                    self._run_cli_action(
                        f"Send SMS to {num}",
                        ["-d", dev_id, "--send-sms", msg, "--destination", num],
                    )
            dlg.destroy()

    apply_material1_theme()
    win = MDEConnectWindow()
    attach_ripples_recursive(win)
    win.show_all()
    Gtk.main()


if __name__ == "__main__":
    main()
