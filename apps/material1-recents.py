#!/usr/bin/env python3
"""Material Design 1 Recent Apps Overview (Android 7 Tablet style).

Uses unique per-window snapshot keys, maintains MRU history, prunes stale
screenshots, and protects MDE's own shell/overlay windows from CLEAR ALL.
"""

from __future__ import annotations

import hashlib
import os
import socket
import subprocess
import sys
import threading
from typing import List, Sequence, Set, Tuple

APP_NAME = "material1-recents"
SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
if SCRIPT_DIR not in sys.path:
    sys.path.insert(0, SCRIPT_DIR)

from material1_ui import (
    GENERIC_ICON,
    apply_material1_theme,
    attach_ripples_recursive,
    command_exists,
    is_pid_matching,
    make_fab,
    make_icon_image,
    pid_path,
    remove_pid_file,
    run_cmd,
    send_daemon_command,
    set_app_identity,
    set_window_icon,
    snaps_dir,
    socket_path,
    write_pid_file,
)

SHELL_APP_IDS = {
    "material1-recents",
    "material1-launcher",
    "waybar",
    "swaync",
    "swaync-client",
    "rofi",
}
SHELL_TITLES = {
    "recent apps",
    "app drawer",
}


def is_mde_shell_window(app_id: str, title: str) -> bool:
    """Return True for MDE shell/overlay windows that must not appear in Recents."""
    aid = (app_id or "").strip().lower()
    t = (title or "").strip().lower()
    if aid in SHELL_APP_IDS or t in SHELL_TITLES:
        return True
    if "material1-recents" in aid or "material1-launcher" in aid:
        return True
    return False


def normalize_app_id(app_id: str) -> str:
    """Lower-case an app_id or desktop file ID and drop a .desktop/.py suffix."""
    aid = (app_id or "").strip().lower()
    for suffix in (".desktop", ".py"):
        if aid.endswith(suffix):
            aid = aid[: -len(suffix)]
    return aid


def match_desktop_entry(app_id: str, entries: Sequence[Tuple[str, str]]) -> int | None:
    """Return the index of the (desktop_id, StartupWMClass) entry owning app_id.

    Exact matches win. Otherwise the last part of a reverse-DNS name may match
    ("org.kde.dolphin" and "dolphin"), but never an arbitrary substring.
    """
    aid = normalize_app_id(app_id)
    if not aid:
        return None
    ids = [normalize_app_id(desktop_id) for desktop_id, _ in entries]
    if aid in ids:
        return ids.index(aid)
    for i, (_, wm_class) in enumerate(entries):
        if normalize_app_id(wm_class) == aid:
            return i
    for i, did in enumerate(ids):
        if ("." in did) != ("." in aid) and did.rsplit(".", 1)[-1] == aid.rsplit(".", 1)[-1]:
            return i
    return None


def parse_toplevel_list(raw: str) -> List[Tuple[str, str]]:
    """Parse `wlrctl toplevel list` output into (app_id, title) pairs."""
    wins: List[Tuple[str, str]] = []
    for line in (raw or "").splitlines():
        line = line.strip()
        if not line or ":" not in line:
            continue
        app_id, title = line.split(":", 1)
        app_id = app_id.strip()
        title = title.strip()
        if is_mde_shell_window(app_id, title):
            continue
        wins.append((app_id, title))
    return wins


def window_snapshot_key(app_id: str, title: str, occurrence: int = 0) -> str:
    """Generate a collision-resistant snapshot key per window."""
    payload = f"{app_id}\0{title}\0{occurrence}".encode("utf-8", errors="ignore")
    return hashlib.sha256(payload).hexdigest()[:16]


def assign_window_keys(wins: List[Tuple[str, str]]) -> List[Tuple[str, str, str]]:
    """Attach unique snapshot keys even when two windows share app_id and title."""
    counts = {}
    keyed = []
    for app_id, title in wins:
        sig = (app_id, title)
        occ = counts.get(sig, 0)
        counts[sig] = occ + 1
        keyed.append((app_id, title, window_snapshot_key(app_id, title, occ)))
    return keyed


def update_mru_history(
    prev_history: List[Tuple[str, str]],
    open_wins: List[Tuple[str, str]],
    active_win: Tuple[str, str] | None = None,
) -> List[Tuple[str, str]]:
    """Keep MRU ordering while dropping closed windows and adding new ones."""
    open_set = list(open_wins)
    new_history: List[Tuple[str, str]] = []
    remaining = list(open_set)

    if active_win and active_win in remaining:
        new_history.append(active_win)
        remaining.remove(active_win)

    for item in prev_history:
        if item in remaining:
            new_history.append(item)
            remaining.remove(item)

    new_history.extend(remaining)
    return new_history


def build_close_cmd(app_id: str, title: str) -> List[str] | None:
    """Build a safe `wlrctl toplevel close` command matching a single window.

    Refuses to build a bare/blank selector (which can close multiple or all
    windows in wlrctl) and refuses to target MDE shell windows.
    """
    aid = (app_id or "").strip()
    t = (title or "").strip()
    if is_mde_shell_window(aid, t):
        return None
    if not aid and not t:
        return None
    cmd = ["wlrctl", "toplevel", "close"]
    if aid:
        cmd.append(f"app_id:{aid}")
    if t:
        cmd.append(f"title:{t}")
    return cmd


def prune_stale_snapshots(directory: str, valid_keys: Set[str]) -> int:
    """Delete snapshot PNGs whose keys are no longer open. Returns count removed."""
    if not os.path.isdir(directory):
        return 0
    removed = 0
    for fname in os.listdir(directory):
        if not fname.endswith(".png"):
            continue
        stem = fname[:-4]
        if stem not in valid_keys:
            try:
                os.unlink(os.path.join(directory, fname))
                removed += 1
            except OSError:
                pass
    return removed


def get_open_toplevels() -> Tuple[List[Tuple[str, str]], str]:
    if not command_exists("wlrctl"):
        return [], "wlrctl is not installed. Install wlrctl + grim for window cards and snapshots."
    rc, out, err = run_cmd(["wlrctl", "toplevel", "list"], timeout=2.0)
    if rc != 0:
        return [], err or "Could not query Wayland windows via wlrctl."
    return parse_toplevel_list(out), ""


def get_active_toplevel() -> Tuple[str, str] | None:
    if not command_exists("wlrctl"):
        return None
    rc, out, _ = run_cmd(["wlrctl", "toplevel", "list", "state:activated"], timeout=1.5)
    if rc != 0 or not out:
        return None
    wins = parse_toplevel_list(out)
    return wins[0] if wins else None


def capture_active_snapshot(history: List[Tuple[str, str]]) -> None:
    if not command_exists("grim") or not command_exists("wlrctl"):
        return
    active = get_active_toplevel()
    if not active:
        return
    keyed = assign_window_keys(history)
    target_key = None
    for aid, title, key in keyed:
        if (aid, title) == active:
            target_key = key
            break
    if not target_key:
        target_key = window_snapshot_key(active[0], active[1], 0)
    snap_path = os.path.join(snaps_dir(), f"{target_key}.png")
    try:
        subprocess.run(
            ["grim", snap_path],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=1.5,
            check=False,
        )
    except Exception:
        pass


def _client_dispatch() -> bool:
    if "--daemon" in sys.argv:
        return False
    if send_daemon_command(APP_NAME, "TOGGLE"):
        return True
    pfile = pid_path(APP_NAME)
    sp = socket_path(APP_NAME)
    alive = False
    if os.path.exists(pfile):
        try:
            pid = int(open(pfile, encoding="utf-8").read().strip())
            alive = is_pid_matching(pid, "material1-recents.py")
        except (OSError, ValueError):
            alive = False
    if not alive and os.path.exists(sp):
        try:
            os.unlink(sp)
        except OSError:
            pass
    return False


def main() -> None:
    if _client_dispatch():
        sys.exit(0)
    if "--daemon" in sys.argv and send_daemon_command(APP_NAME, "PING"):
        sys.exit(0)

    set_app_identity("material1-recents")
    from gi.repository import Gdk, GdkPixbuf, Gio, GLib, Gtk

    def find_app_icon(app_id: str):
        apps = Gio.AppInfo.get_all()
        idx = match_desktop_entry(
            app_id,
            [
                (a.get_id() or "", (a.get_startup_wm_class() or "") if hasattr(a, "get_startup_wm_class") else "")
                for a in apps
            ],
        )
        return apps[idx].get_icon() if idx is not None else None

    def make_icon_img(gicon, app_id: str, size: int):
        return make_icon_image(gicon, size, [normalize_app_id(app_id), GENERIC_ICON])

    class MaterialRecentsWindow(Gtk.Window):
        def __init__(self):
            super().__init__(title="Recent Apps")
            self.set_wmclass("material1-recents", "material1-recents")
            self.set_default_size(840, 580)
            self.set_position(Gtk.WindowPosition.CENTER)
            set_window_icon(self, "mde-settings.svg")
            self.history: List[Tuple[str, str]] = []

            overlay = Gtk.Overlay()
            root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
            root.get_style_context().add_class("m1-recents-canvas")

            hdr = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
            hdr.set_border_width(14)
            title_lbl = Gtk.Label(label="Recent apps", xalign=0)
            title_lbl.get_style_context().add_class("m1-appbar-title")
            clear_btn = Gtk.Button(label="CLEAR ALL")
            clear_btn.set_can_focus(False)
            clear_btn.get_style_context().add_class("m1-btn-appbar")
            clear_btn.connect("clicked", lambda *_: self.clear_all())
            hdr.pack_start(title_lbl, True, True, 0)
            hdr.pack_end(clear_btn, False, False, 0)
            root.pack_start(hdr, False, False, 0)

            scroll = Gtk.ScrolledWindow()
            self.grid = Gtk.Grid(column_spacing=16, row_spacing=16, column_homogeneous=True)
            self.grid.set_border_width(16)
            scroll.add(self.grid)
            root.pack_start(scroll, True, True, 0)

            overlay.add(root)
            overlay.add_overlay(make_fab("×", "Close Overview", self.hide))
            self.connect("key-press-event", self._on_key)
            self.connect("delete-event", lambda *_: (self.hide(), True)[1])
            self.add(overlay)

        def _on_key(self, _, event):
            if event.keyval == Gdk.KEY_Escape:
                self.hide()
                return True
            return False

        def clear_all(self):
            if command_exists("wlrctl"):
                open_wins, _ = get_open_toplevels()
                for app_id, title in open_wins:
                    if is_mde_shell_window(app_id, title):
                        continue
                    cmd = build_close_cmd(app_id, title)
                    if not cmd:
                        continue
                    try:
                        subprocess.Popen(
                            cmd,
                            stdout=subprocess.DEVNULL,
                            stderr=subprocess.DEVNULL,
                        )
                    except OSError:
                        pass
            self.history = []
            prune_stale_snapshots(snaps_dir(), set())
            self.hide()

        def refresh(self):
            for c in self.grid.get_children():
                self.grid.remove(c)

            open_wins, err = get_open_toplevels()
            active = get_active_toplevel()
            self.history = update_mru_history(self.history, open_wins, active)
            keyed = assign_window_keys(self.history)
            valid_keys = {k for _, _, k in keyed}
            prune_stale_snapshots(snaps_dir(), valid_keys)

            if err:
                msg = Gtk.Label(label=err, xalign=0)
                msg.set_line_wrap(True)
                msg.get_style_context().add_class("m1-appbar-sub")
                self.grid.attach(msg, 0, 0, 2, 1)
                self.grid.show_all()
                return

            if not keyed:
                empty = Gtk.Label(label="No recent apps open.", xalign=0)
                empty.get_style_context().add_class("m1-appbar-sub")
                self.grid.attach(empty, 0, 0, 2, 1)
                self.grid.show_all()
                return

            hdr_variants = ["m1-recent-hdr", "m1-recent-hdr-teal", "m1-recent-hdr-bluegrey", "m1-recent-hdr-amber"]
            for idx, (app_id, title, snap_key) in enumerate(keyed):
                card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
                card.get_style_context().add_class("m1-recent-card")

                chdr = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
                chdr.get_style_context().add_class("m1-recent-hdr")
                v = hdr_variants[idx % len(hdr_variants)]
                if v != "m1-recent-hdr":
                    chdr.get_style_context().add_class(v)

                gicon = find_app_icon(app_id)
                chdr.pack_start(make_icon_img(gicon, app_id, 20), False, False, 0)

                tlbl = Gtk.Label(label=(title or app_id)[:34], xalign=0)
                tlbl.get_style_context().add_class("m1-recent-hdr-label")
                chdr.pack_start(tlbl, True, True, 0)

                xbtn = Gtk.Button(label="×")
                xbtn.set_can_focus(False)
                xbtn.get_style_context().add_class("m1-btn-appbar")

                def _close_one(_btn, aid=app_id, t=title, sk=snap_key):
                    cmd = build_close_cmd(aid, t)
                    if not cmd:
                        return
                    # Remove only this single entry from history immediately
                    try:
                        self.history.remove((aid, t))
                    except ValueError:
                        pass
                    def _do_close():
                        run_cmd(cmd, timeout=1.5)
                        GLib.timeout_add(180, lambda: (self.refresh(), False)[1])
                    threading.Thread(target=_do_close, daemon=True).start()

                xbtn.connect("clicked", _close_one)
                chdr.pack_end(xbtn, False, False, 0)
                card.pack_start(chdr, False, False, 0)

                body_btn = Gtk.Button()
                body_btn.set_can_focus(False)
                body_btn.get_style_context().add_class("m1-recent-body")
                body_btn.set_size_request(340, 175)

                snap_path = os.path.join(snaps_dir(), f"{snap_key}.png")
                added = False
                if os.path.exists(snap_path):
                    try:
                        pb = GdkPixbuf.Pixbuf.new_from_file_at_scale(snap_path, 330, 165, True)
                        body_btn.add(Gtk.Image.new_from_pixbuf(pb))
                        added = True
                    except Exception:
                        pass
                if not added:
                    body_btn.add(make_icon_img(gicon, app_id, 64))

                def _focus_one(_btn, aid=app_id, t=title):
                    try:
                        subprocess.Popen(
                            ["wlrctl", "toplevel", "focus", f"app_id:{aid}", f"title:{t}"],
                            stdout=subprocess.DEVNULL,
                            stderr=subprocess.DEVNULL,
                        )
                    except OSError:
                        pass
                    self.hide()

                body_btn.connect("clicked", _focus_one)
                card.pack_start(body_btn, True, True, 0)
                self.grid.attach(card, idx % 2, idx // 2, 1, 1)

            self.grid.show_all()

    apply_material1_theme()
    win = MaterialRecentsWindow()
    sp = socket_path(APP_NAME)
    if os.path.exists(sp):
        try:
            os.unlink(sp)
        except OSError:
            pass

    srv = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    srv.bind(sp)
    srv.listen(5)
    srv.setblocking(False)
    write_pid_file(APP_NAME)

    def cleanup():
        try:
            srv.close()
        except OSError:
            pass
        try:
            if os.path.exists(sp):
                os.unlink(sp)
        except OSError:
            pass
        remove_pid_file(APP_NAME)

    def on_socket(_src, _cond):
        conn = None
        try:
            conn, _ = srv.accept()
            conn.settimeout(0.5)
            msg = conn.recv(64).decode("utf-8", errors="ignore").strip().upper()
            if msg == "PING":
                conn.sendall(b"OK\n")
                return True
            if msg == "QUIT":
                conn.sendall(b"OK\n")
                cleanup()
                Gtk.main_quit()
                return False
            if msg == "RELOAD_THEME":
                apply_material1_theme()
                conn.sendall(b"OK\n")
                return True
            if msg == "BACK":
                if win.is_visible():
                    win.hide()
                    conn.sendall(b"HANDLED\n")
                else:
                    conn.sendall(b"PASS\n")
                return True
            if win.is_visible():
                win.hide()
            else:
                win.refresh()
                attach_ripples_recursive(win)
                win.show_all()
                win.present()
                hist_copy = list(win.history)
                threading.Thread(target=capture_active_snapshot, args=(hist_copy,), daemon=True).start()
            conn.sendall(b"OK\n")
        except Exception as exc:
            print(f"[MDE Recents] socket error: {exc}", file=sys.stderr)
            if conn is not None:
                try:
                    conn.sendall(b"ERR\n")
                except OSError:
                    pass
        finally:
            if conn is not None:
                try:
                    conn.close()
                except OSError:
                    pass
        return True

    GLib.io_add_watch(srv.fileno(), GLib.IO_IN, on_socket)
    if "--daemon" not in sys.argv:
        win.refresh()
        attach_ripples_recursive(win)
        win.show_all()
        win.present()

    try:
        Gtk.main()
    finally:
        cleanup()


if __name__ == "__main__":
    main()
