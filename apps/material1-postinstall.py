#!/usr/bin/env python3
"""MDE Setup (Post-Installer) — Pick daily apps & trim background/other-DE processes.

All MDE apps stay preinstalled and enabled as a unified daily suite.
Optional background daemons and leftover KDE/GNOME autostart services can be
disabled reversibly (via ~/.config/material1-autostart-disabled and XDG
~/.config/autostart/*.desktop Hidden=true overrides) and restored anytime.
"""

from __future__ import annotations

import json
import os
import tempfile
import threading
from pathlib import Path
from typing import Dict, List, Optional
import sys

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
if SCRIPT_DIR not in sys.path:
    sys.path.insert(0, SCRIPT_DIR)

from material1_ui import (
    apply_material1_theme,
    attach_ripples_recursive,
    command_exists,
    make_appbar,
    run_cmd,
    set_window_icon,
)

STATE_PATH = Path.home() / ".config" / "material1-postinstall.json"
DISABLED_ENV_PATH = Path.home() / ".config" / "material1-autostart-disabled"
USER_AUTOSTART_DIR = Path.home() / ".config" / "autostart"
SYS_AUTOSTART_DIR = Path("/etc/xdg/autostart")

# Core MDE suite — always preinstalled and kept enabled together
MDE_SUITE_APPS: List[Dict[str, str]] = [
    {"title": "App Drawer", "desc": "Fast categorized application launcher."},
    {"title": "Recent Apps", "desc": "Visual overview and switcher for open windows."},
    {"title": "Settings", "desc": "Wi-Fi, Bluetooth, audio, display, themes, and input."},
    {"title": "Discover", "desc": "Search, install, and update apps via your distro's package manager."},
    {"title": "MDE Terminal", "desc": "Lightweight tabbed terminal with Konsole shortcuts."},
    {"title": "MDEvim", "desc": "MD1 graphical Vim editor with category tabs and interactive guide."},
    {"title": "Files", "desc": "Clean Material Design 1 file manager."},
    {"title": "MDE Connect", "desc": "Native phone sync for battery, files, ping, and SMS threads."},
]

# Optional daily-use external apps users can install or remove via their distro's package manager
DAILY_PKG_APPS: List[Dict] = [
    {
        "id": "firefox",
        "title": "Firefox",
        "desc": "Web browser for daily browsing.",
        "bin": "firefox",
        "pkgs": {
            "fedora": "firefox",
            "debian": "firefox",
            "arch": "firefox",
            "gentoo": "www-client/firefox",
            "void": "firefox",
        },
    },
    {
        "id": "mpv",
        "title": "MPV Media Player",
        "desc": "Fast, low-RAM video and audio player.",
        "bin": "mpv",
        "pkgs": {
            "fedora": "mpv",
            "debian": "mpv",
            "arch": "mpv",
            "gentoo": "media-video/mpv",
            "void": "mpv",
        },
    },
    {
        "id": "calculator",
        "title": "Calculator",
        "desc": "GNOME Calculator for quick math.",
        "bin": "gnome-calculator",
        "pkgs": {
            "fedora": "gnome-calculator",
            "debian": "gnome-calculator",
            "arch": "gnome-calculator",
            "gentoo": "gnome-extra/gnome-calculator",
            "void": "gnome-calculator",
        },
    },
    {
        "id": "evince",
        "title": "Document Viewer (Evince)",
        "desc": "Lightweight PDF viewer.",
        "bin": "evince",
        "pkgs": {
            "fedora": "evince",
            "debian": "evince",
            "arch": "evince",
            "gentoo": "app-text/evince",
            "void": "evince",
        },
    },
]

# Optional MDE background processes started by config/labwc/autostart
BACKGROUND_PROCESSES: List[Dict] = [
    {
        "id": "kdeconnectd",
        "title": "KDE Connect Daemon (kdeconnectd)",
        "desc": "Phone sync, clipboard, and SMS background service.",
        "pgrep": "kdeconnectd",
        "ram_hint": "~25–45 MB RAM",
    },
    {
        "id": "nm-applet",
        "title": "Network Tray Applet (nm-applet)",
        "desc": "Legacy tray Wi-Fi icon. Safe to disable since Settings already manages Wi-Fi.",
        "pgrep": "nm-applet",
        "ram_hint": "~15–25 MB RAM",
    },
    {
        "id": "swaync",
        "title": "Notifications & Quick Settings (swaync)",
        "desc": "Notification popups and top-right shade panel.",
        "pgrep": "swaync",
        "ram_hint": "~20–35 MB RAM",
    },
    {
        "id": "launcher-daemon",
        "title": "Preload App Drawer Daemon",
        "desc": "Keeps App Drawer warm in RAM. Still launches on demand if disabled.",
        "pgrep": None,
        "ram_hint": "~25–40 MB RAM",
    },
    {
        "id": "recents-daemon",
        "title": "Preload Recent Apps Daemon",
        "desc": "Keeps Recent Apps overview warm in RAM. Still launches on demand if disabled.",
        "pgrep": None,
        "ram_hint": "~25–40 MB RAM",
    },
    {
        "id": "polkit-agent",
        "title": "Polkit Password Agent",
        "desc": "GUI password prompts for installing/removing packages or admin tasks.",
        "pgrep": None,
        "ram_hint": "~10–20 MB RAM",
    },
]

# Leftover KDE Plasma & GNOME background services commonly present when another DE is installed
OTHER_DE_PROCESSES: List[Dict] = [
    {
        "id": "kde-baloo",
        "de": "KDE",
        "title": "Baloo File Indexer",
        "desc": "Background file search indexing daemon (often high disk/RAM usage).",
        "desktop": "baloo_file.desktop",
        "pgrep": "baloo_file",
    },
    {
        "id": "kde-kwallet",
        "de": "KDE",
        "title": "KWallet Service",
        "desc": "KDE Plasma background wallet daemon.",
        "desktop": "org.kde.kwalletd6.desktop",
        "pgrep": "kwalletd6",
    },
    {
        "id": "kde-kalendarac",
        "de": "KDE",
        "title": "KDE Calendar Reminders (kalendarac)",
        "desc": "Background Akonadi/KDE calendar notification service.",
        "desktop": "org.kde.kalendarac.desktop",
        "pgrep": "kalendarac",
    },
    {
        "id": "kde-discover-notifier",
        "de": "KDE",
        "title": "KDE Discover Notifier",
        "desc": "Background update checker from KDE Plasma (MDE has its own Discover).",
        "desktop": "org.kde.discover.notifier.desktop",
        "pgrep": "DiscoverNotifier",
    },
    {
        "id": "kde-kaccess",
        "de": "KDE",
        "title": "KDE Accessibility Daemon (kaccess)",
        "desc": "Plasma accessibility helper not required under labwc.",
        "desktop": "kaccess.desktop",
        "pgrep": "kaccess",
    },
    {
        "id": "gnome-software",
        "de": "GNOME",
        "title": "GNOME Software Background Service",
        "desc": "Auto-update daemon from GNOME Software (~100–250 MB RAM).",
        "desktop": "org.gnome.Software.desktop",
        "pgrep": "gnome-software",
    },
    {
        "id": "gnome-evolution-alarm",
        "de": "GNOME",
        "title": "Evolution Alarm Notify",
        "desc": "GNOME calendar/mail reminder background daemon.",
        "desktop": "org.gnome.Evolution-alarm-notify.desktop",
        "pgrep": "evolution-alarm-notify",
    },
    {
        "id": "gnome-tracker",
        "de": "GNOME",
        "title": "Tracker File Miner (tracker-miner-fs-3)",
        "desc": "GNOME background file indexing daemon.",
        "desktop": "tracker-miner-fs-3.desktop",
        "pgrep": "tracker-miner-fs-3",
    },
    {
        "id": "gnome-keyring",
        "de": "GNOME",
        "title": "GNOME Keyring Secrets Daemon",
        "desc": "Background keyring helper (only disable if you don't rely on saved GNOME secrets).",
        "desktop": "gnome-keyring-secrets.desktop",
        "pgrep": "gnome-keyring-daemon",
    },
]


def detect_distro_family(os_release_text: Optional[str] = None) -> str:
    """Detect distro family from /etc/os-release."""
    text = os_release_text
    if text is None:
        try:
            text = Path("/etc/os-release").read_text(encoding="utf-8")
        except OSError:
            return "unknown"
    data: Dict[str, str] = {}
    for line in text.splitlines():
        line = line.strip()
        if "=" in line and not line.startswith("#"):
            k, v = line.split("=", 1)
            data[k.strip().upper()] = v.strip().strip('"').strip("'").lower()
    ids = f"{data.get('ID', '')} {data.get('ID_LIKE', '')}"
    if "fedora" in ids or "rhel" in ids or "centos" in ids:
        return "fedora"
    if any(x in ids for x in ("ubuntu", "mint", "debian", "pop")):
        return "debian"
    if any(x in ids for x in ("arch", "manjaro", "endeavour", "cachyos")):
        return "arch"
    if "gentoo" in ids:
        return "gentoo"
    if "void" in ids:
        return "void"
    if "nixos" in ids:
        return "nixos"
    if "lfs" in ids:
        return "lfs"
    return "unknown"


def build_pkg_command(family: str, pkg: str, action: str = "install") -> Optional[List[str]]:
    """Build native package install/remove argv for the host distro family."""
    if not pkg or action not in ("install", "remove"):
        return None
    if family == "fedora":
        return ["dnf", action, "-y", pkg]
    if family == "debian":
        return ["apt-get", action, "-y", pkg]
    if family == "arch":
        return ["pacman", "-S", "--noconfirm", pkg] if action == "install" else ["pacman", "-R", "--noconfirm", pkg]
    if family == "gentoo":
        return ["emerge", pkg] if action == "install" else ["emerge", "--deselect", pkg]
    if family == "void":
        return ["xbps-install", "-Sy", pkg] if action == "install" else ["xbps-remove", "-y", pkg]
    return None


def default_state() -> Dict:
    return {
        "disabled_bg_procs": [],
        "disabled_other_de": [],
        "completed": False,
    }


def load_postinstall_state(path: Path = STATE_PATH) -> Dict:
    st = default_state()
    if not path.is_file():
        return st
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(raw, dict):
            st["disabled_bg_procs"] = [str(x) for x in raw.get("disabled_bg_procs", []) if x]
            st["disabled_other_de"] = [str(x) for x in raw.get("disabled_other_de", []) if x]
            st["completed"] = bool(raw.get("completed", False))
    except (OSError, ValueError):
        pass
    return st


def save_postinstall_state(
    state: Dict,
    path: Path = STATE_PATH,
    disabled_env_path: Path = DISABLED_ENV_PATH,
) -> None:
    """Atomically write JSON state and the newline-separated autostart disable list."""
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = json.dumps(state, indent=2, ensure_ascii=False) + "\n"
    fd, tmp_name = tempfile.mkstemp(prefix=".mde-post-", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(payload)
        os.replace(tmp_name, path)
    finally:
        if os.path.exists(tmp_name):
            try:
                os.unlink(tmp_name)
            except OSError:
                pass

    disabled_bg = sorted(set(state.get("disabled_bg_procs", [])))
    env_text = "\n".join(disabled_bg) + ("\n" if disabled_bg else "")
    disabled_env_path.parent.mkdir(parents=True, exist_ok=True)
    fd2, tmp2 = tempfile.mkstemp(prefix=".mde-bg-", dir=str(disabled_env_path.parent))
    try:
        with os.fdopen(fd2, "w", encoding="utf-8") as f:
            f.write(env_text)
        os.replace(tmp2, disabled_env_path)
    finally:
        if os.path.exists(tmp2):
            try:
                os.unlink(tmp2)
            except OSError:
                pass


def toggle_id_in_list(items: List[str], item_id: str, enabled: bool) -> List[str]:
    """Return a deduplicated list where enabled=True removes item_id from disabled list."""
    s = set(items)
    if enabled:
        s.discard(item_id)
    else:
        s.add(item_id)
    return sorted(s)


def set_xdg_autostart_enabled(
    desktop_filename: str,
    enabled: bool,
    user_dir: Path = USER_AUTOSTART_DIR,
) -> None:
    """Enable or disable a system KDE/GNOME autostart entry via user Hidden=true override.

    Never modifies /etc/xdg/autostart directly so changes stay 100% reversible
    and require zero root privileges.
    """
    override = user_dir / desktop_filename
    if enabled:
        if override.is_file():
            try:
                text = override.read_text(encoding="utf-8")
                if "X-MDE-Override=true" in text:
                    override.unlink()
            except OSError:
                pass
    else:
        user_dir.mkdir(parents=True, exist_ok=True)
        override.write_text(
            f"[Desktop Entry]\nType=Application\nName={desktop_filename}\nHidden=true\nX-MDE-Override=true\n",
            encoding="utf-8",
        )


def detect_installed_other_de(sys_dir: Path = SYS_AUTOSTART_DIR) -> List[Dict]:
    """Return OTHER_DE_PROCESSES entries detected in /etc/xdg/autostart (or all if unknown)."""
    if not sys_dir.is_dir():
        return list(OTHER_DE_PROCESSES)
    found = [p for p in OTHER_DE_PROCESSES if (sys_dir / p["desktop"]).is_file()]
    return found if found else list(OTHER_DE_PROCESSES)


def main() -> None:
    import gi

    gi.require_version("Gdk", "3.0")
    gi.require_version("Gtk", "3.0")
    from gi.repository import GLib, Gtk, Pango

    class PostInstallWindow(Gtk.Window):
        def __init__(self):
            super().__init__(title="MDE Setup")
            self.set_wmclass("material1-postinstall", "material1-postinstall")
            self.set_default_size(820, 600)
            self.set_size_request(360, 420)
            set_window_icon(self, "mde-setup.svg")

            self._destroyed = False
            self.active_tab = "apps"
            self.family = detect_distro_family()
            self.state = load_postinstall_state()
            self.other_de_items = detect_installed_other_de()
            self.connect("destroy", self._on_destroy)

            root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
            root.get_style_context().add_class("m1-canvas")

            finish_btn = Gtk.Button(label="FINISH SETUP")
            finish_btn.set_can_focus(False)
            finish_btn.get_style_context().add_class("m1-btn-appbar")
            finish_btn.connect("clicked", lambda *_: self.finish_and_close())

            root.pack_start(
                make_appbar(
                    "MDE Setup",
                    "Post-installer • Daily apps, background daemons & KDE/GNOME cleanup",
                    right_widgets=[finish_btn],
                ),
                False,
                False,
                0,
            )

            tab_bar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)
            tab_bar.get_style_context().add_class("m1-tabs-drawer")
            self.tab_buttons: Dict[str, Gtk.Button] = {}
            for key, label in (
                ("apps", "DAILY APPS"),
                ("bg", "BACKGROUND"),
                ("otherde", "KDE / GNOME"),
                ("later", "RESTORE / LATER"),
            ):
                b = Gtk.Button(label=label)
                b.set_can_focus(False)
                b.get_style_context().add_class("m1-tab-btn")
                b.connect("clicked", lambda _b, k=key: self.switch_tab(k))
                tab_bar.pack_start(b, False, False, 0)
                self.tab_buttons[key] = b
            root.pack_start(tab_bar, False, False, 0)

            self.banner = Gtk.Label(label="", xalign=0)
            self.banner.set_line_wrap(True)
            self.banner.set_line_wrap_mode(Pango.WrapMode.WORD_CHAR)
            self.banner.set_width_chars(1)
            self.banner.set_no_show_all(True)
            self.banner.set_margin_start(16)
            self.banner.set_margin_end(16)
            self.banner.set_margin_top(8)
            root.pack_start(self.banner, False, False, 0)

            scroll = Gtk.ScrolledWindow()
            scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
            if hasattr(scroll, "set_propagate_natural_width"):
                scroll.set_propagate_natural_width(False)
            self.body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
            self.body.set_border_width(16)
            self.body.set_size_request(0, -1)
            scroll.add(self.body)
            root.pack_start(scroll, True, True, 0)

            self.add(root)
            self.switch_tab("apps")

        def _on_destroy(self, _w):
            self._destroyed = True
            Gtk.main_quit()

        def _safe_idle(self, fn):
            def wrap():
                if not self._destroyed:
                    fn()
                return False

            GLib.idle_add(wrap)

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

        def clear_body(self):
            for ch in self.body.get_children():
                self.body.remove(ch)

        def switch_tab(self, key: str):
            self.active_tab = key
            for k, b in self.tab_buttons.items():
                ctx = b.get_style_context()
                if k == key:
                    ctx.add_class("m1-tab-btn-active")
                else:
                    ctx.remove_class("m1-tab-btn-active")
            if key == "apps":
                self.render_apps_tab()
            elif key == "bg":
                self.render_bg_tab()
            elif key == "otherde":
                self.render_other_de_tab()
            else:
                self.render_later_tab()

        def _make_section_label(self, text: str) -> Gtk.Label:
            lbl = Gtk.Label(label=text, xalign=0)
            lbl.get_style_context().add_class("m1-section-label")
            return lbl

        def _make_row_card(self, title: str, desc: str, right_widget: Gtk.Widget) -> Gtk.Box:
            card = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
            card.get_style_context().add_class("m1-card")
            col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
            col.set_hexpand(True)
            t = Gtk.Label(label=title, xalign=0)
            t.set_ellipsize(Pango.EllipsizeMode.END)
            t.set_width_chars(1)
            t.get_style_context().add_class("m1-title")
            s = Gtk.Label(label=desc, xalign=0)
            s.set_line_wrap(True)
            s.set_line_wrap_mode(Pango.WrapMode.WORD_CHAR)
            s.set_width_chars(1)
            s.get_style_context().add_class("m1-sub")
            col.pack_start(t, False, False, 0)
            col.pack_start(s, False, False, 0)
            right_widget.set_valign(Gtk.Align.CENTER)
            card.pack_start(col, True, True, 0)
            card.pack_end(right_widget, False, False, 0)
            return card

        def render_apps_tab(self):
            self.clear_body()
            self.body.pack_start(
                self._make_section_label("BUILT-IN MDE SUITE (ALWAYS PREINSTALLED & ENABLED)"),
                False,
                False,
                0,
            )
            suite_card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
            suite_card.get_style_context().add_class("m1-card")
            note = Gtk.Label(
                label="All MDE apps stay installed together because they are designed to work as one daily suite:",
                xalign=0,
            )
            note.set_line_wrap(True)
            note.set_width_chars(1)
            note.get_style_context().add_class("m1-sub")
            suite_card.pack_start(note, False, False, 0)
            names = "  •  ".join(a["title"] for a in MDE_SUITE_APPS)
            names_lbl = Gtk.Label(label=names, xalign=0)
            names_lbl.set_line_wrap(True)
            names_lbl.set_line_wrap_mode(Pango.WrapMode.WORD_CHAR)
            names_lbl.set_width_chars(1)
            names_lbl.get_style_context().add_class("m1-title")
            suite_card.pack_start(names_lbl, False, False, 0)
            self.body.pack_start(suite_card, False, False, 0)

            self.body.pack_start(
                self._make_section_label(f"OPTIONAL DAILY APPS (HOST DISTRO: {self.family.upper()})"),
                False,
                False,
                0,
            )
            for app in DAILY_PKG_APPS:
                installed = command_exists(app["bin"])
                pkg = app["pkgs"].get(self.family)
                if not pkg:
                    lbl = Gtk.Label(label="MANUAL")
                    lbl.get_style_context().add_class("m1-sub")
                    self.body.pack_start(self._make_row_card(app["title"], app["desc"], lbl), False, False, 0)
                    continue
                action = "remove" if installed else "install"
                btn = Gtk.Button(label="REMOVE" if installed else "INSTALL")
                btn.get_style_context().add_class("m1-btn-flat" if installed else "m1-btn-raised")
                btn.connect("clicked", lambda _b, p=pkg, a=action, t=app["title"]: self.run_pkg_action(t, p, a))
                self.body.pack_start(
                    self._make_row_card(
                        app["title"],
                        f"{app['desc']}  ({'Installed' if installed else 'Not installed'})",
                        btn,
                    ),
                    False,
                    False,
                    0,
                )

            self.body.show_all()

        def render_bg_tab(self):
            self.clear_body()
            self.body.pack_start(
                self._make_section_label("OPTIONAL MDE BACKGROUND PROCESSES (REDUCES RAM & STARTUP)"),
                False,
                False,
                0,
            )
            disabled_bg = set(self.state["disabled_bg_procs"])
            for proc in BACKGROUND_PROCESSES:
                sw = Gtk.Switch()
                sw.set_active(proc["id"] not in disabled_bg)

                def _on_bg(_s, active, pid=proc["id"]):
                    self.state["disabled_bg_procs"] = toggle_id_in_list(
                        self.state["disabled_bg_procs"], pid, bool(active)
                    )
                    return False

                sw.connect("state-set", _on_bg)
                desc = f"{proc['desc']}  •  {proc['ram_hint']}"
                self.body.pack_start(self._make_row_card(proc["title"], desc, sw), False, False, 0)

            self.body.show_all()

        def render_other_de_tab(self):
            self.clear_body()
            self.body.pack_start(
                self._make_section_label("DISABLE LEFTOVER KDE / GNOME BACKGROUND SERVICES"),
                False,
                False,
                0,
            )
            tip = Gtk.Label(
                label="If you already had KDE Plasma or GNOME installed, disable their unused background daemons here. This writes a reversible Hidden=true override in ~/.config/autostart/ (no root needed, nothing deleted).",
                xalign=0,
            )
            tip.set_line_wrap(True)
            tip.set_line_wrap_mode(Pango.WrapMode.WORD_CHAR)
            tip.set_width_chars(1)
            tip.get_style_context().add_class("m1-sub")
            self.body.pack_start(tip, False, False, 0)

            disabled_other = set(self.state["disabled_other_de"])
            for proc in self.other_de_items:
                sw = Gtk.Switch()
                sw.set_active(proc["id"] not in disabled_other)

                def _on_other(_s, active, pid=proc["id"]):
                    self.state["disabled_other_de"] = toggle_id_in_list(
                        self.state["disabled_other_de"], pid, bool(active)
                    )
                    return False

                sw.connect("state-set", _on_other)
                self.body.pack_start(
                    self._make_row_card(f"[{proc['de']}]  {proc['title']}", proc["desc"], sw),
                    False,
                    False,
                    0,
                )

            self.body.show_all()

        def render_later_tab(self):
            self.clear_body()
            disabled_bg = set(self.state["disabled_bg_procs"])
            disabled_other = set(self.state["disabled_other_de"])
            if not disabled_bg and not disabled_other:
                card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
                card.get_style_context().add_class("m1-card")
                t = Gtk.Label(label="Everything is currently enabled", xalign=0)
                t.get_style_context().add_class("m1-title")
                s = Gtk.Label(
                    label="Any MDE or KDE/GNOME background services you disable will appear here so you can re-enable them later with one tap.",
                    xalign=0,
                )
                s.set_line_wrap(True)
                s.set_width_chars(1)
                s.get_style_context().add_class("m1-sub")
                card.pack_start(t, False, False, 0)
                card.pack_start(s, False, False, 0)
                self.body.pack_start(card, False, False, 0)
            else:
                if disabled_bg:
                    self.body.pack_start(self._make_section_label("DISABLED MDE BACKGROUND SERVICES"), False, False, 0)
                    for proc in BACKGROUND_PROCESSES:
                        if proc["id"] not in disabled_bg:
                            continue
                        b = Gtk.Button(label="RE-ENABLE")
                        b.get_style_context().add_class("m1-btn-raised")

                        def _restore_bg(_b, p=proc):
                            self.state["disabled_bg_procs"] = toggle_id_in_list(
                                self.state["disabled_bg_procs"], p["id"], True
                            )
                            save_postinstall_state(self.state)
                            self.show_banner(f"Re-enabled {p['title']} for next login.", "m1-status-ok")
                            self.render_later_tab()

                        b.connect("clicked", _restore_bg)
                        self.body.pack_start(self._make_row_card(proc["title"], proc["desc"], b), False, False, 0)

                if disabled_other:
                    self.body.pack_start(self._make_section_label("DISABLED KDE / GNOME SERVICES"), False, False, 0)
                    for proc in OTHER_DE_PROCESSES:
                        if proc["id"] not in disabled_other:
                            continue
                        b = Gtk.Button(label="RE-ENABLE")
                        b.get_style_context().add_class("m1-btn-raised")

                        def _restore_other(_b, p=proc):
                            self.state["disabled_other_de"] = toggle_id_in_list(
                                self.state["disabled_other_de"], p["id"], True
                            )
                            set_xdg_autostart_enabled(p["desktop"], True)
                            save_postinstall_state(self.state)
                            self.show_banner(f"Re-enabled [{p['de']}] {p['title']}.", "m1-status-ok")
                            self.render_later_tab()

                        b.connect("clicked", _restore_other)
                        self.body.pack_start(
                            self._make_row_card(f"[{proc['de']}]  {proc['title']}", proc["desc"], b),
                            False,
                            False,
                            0,
                        )

            self.body.show_all()

        def run_pkg_action(self, title: str, pkg: str, action: str):
            argv = build_pkg_command(self.family, pkg, action)
            if not argv:
                self.show_banner(f"Run manually on {self.family}: {action} {pkg}", "m1-status-warn")
                return
            if not command_exists("pkexec"):
                self.show_banner(f"pkexec not installed. Run in terminal: sudo {' '.join(argv)}", "m1-status-warn")
                return
            self.show_banner(f"{action.title()}ing {title} ({pkg})...", "m1-status-warn")

            def worker():
                rc, _out, err = run_cmd(["pkexec"] + argv, timeout=180.0)

                def done():
                    if rc == 0:
                        self.show_banner(f"{title} {action}ed successfully.", "m1-status-ok")
                    else:
                        self.show_banner(err or f"Failed to {action} {title} (exit {rc}).", "m1-status-error")
                    if self.active_tab == "apps":
                        self.render_apps_tab()

                self._safe_idle(done)

            threading.Thread(target=worker, daemon=True).start()

        def apply_changes(self) -> int:
            self.state["completed"] = True
            save_postinstall_state(self.state)

            disabled_bg = set(self.state["disabled_bg_procs"])
            disabled_other = set(self.state["disabled_other_de"])

            stopped = 0
            for proc in BACKGROUND_PROCESSES:
                pg = proc.get("pgrep")
                if proc["id"] in disabled_bg and pg:
                    rc, _, _ = run_cmd(["pkill", "-x", pg], timeout=1.5)
                    if rc == 0:
                        stopped += 1

            for proc in OTHER_DE_PROCESSES:
                is_enabled = proc["id"] not in disabled_other
                set_xdg_autostart_enabled(proc["desktop"], is_enabled)
                if not is_enabled and proc.get("pgrep"):
                    rc, _, _ = run_cmd(["pkill", "-x", proc["pgrep"]], timeout=1.5)
                    if rc == 0:
                        stopped += 1

            return stopped

        def finish_and_close(self):
            self.apply_changes()
            self.destroy()

    apply_material1_theme()
    win = PostInstallWindow()
    attach_ripples_recursive(win)
    win.show_all()
    Gtk.main()


if __name__ == "__main__":
    main()
