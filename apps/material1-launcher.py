#!/usr/bin/env python3
"""Material Design 1 App Drawer (Android 7 Nougat circular folders).

Runs as a persistent single-instance daemon using a private per-user Unix
domain socket and PID file for fast toggling without duplicate windows.
"""

from __future__ import annotations

import os
import socket
import subprocess
import sys
from typing import Dict, List, Tuple

APP_NAME = "material1-launcher"
SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
if SCRIPT_DIR not in sys.path:
    sys.path.insert(0, SCRIPT_DIR)

from material1_ui import (
    apply_material1_theme,
    attach_ripples_recursive,
    is_pid_matching,
    make_appbar,
    make_fab,
    pid_path,
    remove_pid_file,
    send_daemon_command,
    set_window_icon,
    socket_path,
    write_pid_file,
)


KNOWN_KDE_PREFIXES = (
    "kcalc", "okular", "gwenview", "kate", "kwrite", "konsole", "dolphin",
    "ark", "spectacle", "elisa", "krita", "kdenlive", "systemsettings",
    "kinfocenter", "khelpcenter", "kmenuedit", "kfind", "kolourpaint",
    "kcharselect", "kwallet", "kcolorchooser", "dragonplayer", "kmail",
    "kontact", "akregator", "kaddressbook", "korganizer", "knotes", "kmag",
    "kmousetool", "kpat", "krunner", "kscreen", "kdeconnect", "plasma",
)


def categorize_app(app_id: str, display_name: str, categories: str) -> str:
    """Assign an app to a Nougat folder or top-level 'Other' bucket."""
    aid = (app_id or "").lower()
    stem = aid[:-8] if aid.endswith(".desktop") else aid
    dname = (display_name or "").lower()
    cats = (categories or "").lower()
    cat_tokens = {tok.strip() for tok in cats.split(";") if tok.strip()}
    if aid.startswith("material1-") or dname in ("mde connect", "mde terminal"):
        return "Material DE"
    if (
        "kde" in cat_tokens
        or "kde" in aid
        or "org.kde." in aid
        or "plasma" in aid
        or any(stem == p or stem.startswith(p + "-") or stem.startswith(p + ".") or stem.startswith(p + "application") for p in KNOWN_KDE_PREFIXES)
    ):
        return "KDE Apps"
    if any(c in cat_tokens for c in ("network", "audiovideo", "graphics", "game")):
        return "Internet & Media"
    if any(c in cat_tokens for c in ("system", "settings", "utility")):
        return "System"
    return "Other"


def dedup_apps(entries: List[dict]) -> List[dict]:
    """Deduplicate app metadata dicts by lowercase id, preferring first entry."""
    seen = set()
    out = []
    for item in entries:
        key = (item.get("id") or item.get("name") or "").lower()
        if not key or key in seen:
            continue
        seen.add(key)
        out.append(item)
    return out


def _client_dispatch() -> bool:
    """If launched without --daemon, toggle existing daemon and exit."""
    if "--daemon" in sys.argv:
        return False
    if send_daemon_command(APP_NAME, "TOGGLE"):
        return True
    # Clean stale socket only when no live matching daemon owns PID
    pfile = pid_path(APP_NAME)
    sp = socket_path(APP_NAME)
    alive = False
    if os.path.exists(pfile):
        try:
            pid = int(open(pfile, encoding="utf-8").read().strip())
            alive = is_pid_matching(pid, "material1-launcher.py")
        except (OSError, ValueError):
            alive = False
    if not alive and os.path.exists(sp):
        try:
            os.unlink(sp)
        except OSError:
            pass
    return False


def launch_desktop_app(app_info) -> bool:
    import gi

    gi.require_version("Gdk", "3.0")
    gi.require_version("Gtk", "3.0")
    from gi.repository import Gdk, Gtk

    try:
        display = Gdk.Display.get_default()
        if display is not None:
            ctx = display.get_app_launch_context()
            ctx.set_timestamp(Gtk.get_current_event_time())
            app_info.launch([], ctx)
            return True
        app_info.launch([], None)
        return True
    except Exception:
        fname = app_info.get_filename() if hasattr(app_info, "get_filename") else None
        if fname:
            try:
                subprocess.Popen(["gio", "launch", fname], start_new_session=True)
                return True
            except OSError:
                pass
    return False


def main() -> None:
    if _client_dispatch():
        sys.exit(0)

    # Prevent duplicate daemon instances if --daemon is invoked twice
    if "--daemon" in sys.argv and send_daemon_command(APP_NAME, "PING"):
        sys.exit(0)

    import gi

    gi.require_version("Gdk", "3.0")
    gi.require_version("Gtk", "3.0")
    from gi.repository import Gdk, GdkPixbuf, Gio, GLib, Gtk, Pango
    GLib.set_prgname("material1-launcher")

    class MaterialLauncherWindow(Gtk.Window):
        def __init__(self):
            super().__init__(title="App Drawer")
            self.set_wmclass("material1-launcher", "material1-launcher")
            self.set_default_size(840, 600)
            self.set_position(Gtk.WindowPosition.CENTER)
            set_window_icon(self, "mde-settings.svg")
            self.active_tab = "home"
            self._search_timer = 0
            self.apps_dir = os.path.expanduser("~/.local/share/applications")
            self.apps_sig: Tuple[float, int] = (0.0, 0)

            self.outer_overlay = Gtk.Overlay()
            root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
            root.get_style_context().add_class("m1-canvas")

            self.search_entry = Gtk.Entry()
            self.search_entry.set_placeholder_text("Search apps...")
            self.search_entry.get_style_context().add_class("m1-entry")
            self.search_entry.set_size_request(240, -1)
            self.search_entry.connect("changed", self._on_search_changed)

            root.pack_start(
                make_appbar(
                    "Apps",
                    "Android 7 Material Launcher",
                    variant="m1-appbar-drawer",
                    right_widgets=[self.search_entry],
                ),
                False,
                False,
                0,
            )

            tab_bar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)
            tab_bar.get_style_context().add_class("m1-tabs-drawer")
            self.tab_buttons: Dict[str, Gtk.Button] = {}
            for key, label in [("home", "FOLDERS & APPS"), ("all", "ALL APPS")]:
                btn = Gtk.Button(label=label)
                btn.set_can_focus(False)
                btn.get_style_context().add_class("m1-tab-btn")
                btn.connect("clicked", lambda _, k=key: self.switch_tab(k))
                tab_bar.pack_start(btn, False, False, 0)
                self.tab_buttons[key] = btn
            root.pack_start(tab_bar, False, False, 0)

            self.status_lbl = Gtk.Label(label="", xalign=0)
            self.status_lbl.get_style_context().add_class("m1-status-warn")
            self.status_lbl.set_no_show_all(True)
            self.status_lbl.set_margin_start(16)
            self.status_lbl.set_margin_end(16)
            self.status_lbl.set_margin_top(8)
            root.pack_start(self.status_lbl, False, False, 0)

            scroll = Gtk.ScrolledWindow()
            self.content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
            self.content.set_border_width(16)
            scroll.add(self.content)
            root.pack_start(scroll, True, True, 0)
            self.outer_overlay.add(root)
            self.outer_overlay.add_overlay(make_fab("×", "Close Drawer", self.hide_drawer))

            self.folder_scrim = Gtk.EventBox()
            self.folder_scrim.get_style_context().add_class("m1-scrim")
            self.folder_scrim.set_no_show_all(True)
            self.folder_scrim.connect("button-press-event", lambda *_: self.close_folder_popup())

            self.folder_card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
            self.folder_card.get_style_context().add_class("m1-folder-popup")
            self.folder_card.set_halign(Gtk.Align.CENTER)
            self.folder_card.set_valign(Gtk.Align.CENTER)
            self.folder_card.set_size_request(640, -1)
            self.folder_card.set_no_show_all(True)

            f_hdr = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
            self.folder_title_lbl = Gtk.Label(label="", xalign=0)
            self.folder_title_lbl.get_style_context().add_class("m1-folder-popup-title")
            f_close = Gtk.Button(label="CLOSE")
            f_close.set_can_focus(False)
            f_close.get_style_context().add_class("m1-btn-flat")
            f_close.connect("clicked", lambda *_: self.close_folder_popup())
            f_hdr.pack_start(self.folder_title_lbl, True, True, 0)
            f_hdr.pack_end(f_close, False, False, 0)

            self.folder_scroll = Gtk.ScrolledWindow()
            self.folder_scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
            self.folder_scroll.set_max_content_height(380)
            self.folder_scroll.set_propagate_natural_height(True)
            self.folder_grid_wrap = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
            self.folder_scroll.add(self.folder_grid_wrap)

            self.folder_card.pack_start(f_hdr, False, False, 0)
            self.folder_card.pack_start(self.folder_scroll, True, True, 0)

            self.outer_overlay.add_overlay(self.folder_scrim)
            self.outer_overlay.add_overlay(self.folder_card)

            self.connect("key-press-event", self.on_key)
            self.connect("delete-event", lambda *_: (self.hide_drawer(), True)[1])
            self.add(self.outer_overlay)

            self.apps_sig = self._get_apps_sig()
            self.load_apps()
            self.switch_tab("home")

        def _get_apps_sig(self) -> Tuple[float, int]:
            try:
                st = os.stat(self.apps_dir)
                count = len([n for n in os.listdir(self.apps_dir) if n.endswith(".desktop")])
                return (st.st_mtime, count)
            except OSError:
                return (0.0, 0)

        def _on_search_changed(self, _entry):
            if self._search_timer:
                GLib.source_remove(self._search_timer)
            self._search_timer = GLib.timeout_add(60, self._apply_search)

        def _apply_search(self):
            self._search_timer = 0
            self.close_folder_popup()
            self.render()
            return False

        def show_error(self, message: str):
            self.status_lbl.set_text(message)
            self.status_lbl.show()
            GLib.timeout_add(4000, lambda: (self.status_lbl.hide(), False)[1])

        def hide_drawer(self):
            self.close_folder_popup()
            if self._search_timer:
                GLib.source_remove(self._search_timer)
                self._search_timer = 0
            if self.search_entry.get_text():
                self.search_entry.set_text("")
            self.hide()

        def close_folder_popup(self):
            self.folder_scrim.hide()
            self.folder_card.hide()

        def open_folder_popup(self, title: str, apps):
            self.folder_title_lbl.set_text(title)
            for c in self.folder_grid_wrap.get_children():
                self.folder_grid_wrap.remove(c)
            grid = Gtk.Grid(column_spacing=8, row_spacing=8, column_homogeneous=True)
            for idx, app in enumerate(apps):
                grid.attach(self.make_app_button(app), idx % 4, idx // 4, 1, 1)
            self.folder_grid_wrap.pack_start(grid, False, False, 0)
            self.folder_grid_wrap.show_all()
            self.folder_scroll.show_all()
            self.folder_scrim.show()
            self.folder_card.show()
            self.folder_card.show_all()

        def on_key(self, _, event):
            if event.keyval == Gdk.KEY_Escape:
                if self.folder_card.is_visible():
                    self.close_folder_popup()
                else:
                    self.hide_drawer()
                return True
            return False

        def load_apps(self):
            seen_ids = set()
            all_apps = []
            if os.path.isdir(self.apps_dir):
                for fname in sorted(os.listdir(self.apps_dir)):
                    if fname.startswith("material1-") and fname.endswith(".desktop"):
                        fpath = os.path.join(self.apps_dir, fname)
                        try:
                            info = Gio.DesktopAppInfo.new_from_filename(fpath)
                            if info is not None and not info.get_is_hidden():
                                aid = (info.get_id() or fname).lower()
                                seen_ids.add(aid)
                                all_apps.append(info)
                        except Exception:
                            pass
            for a in Gio.AppInfo.get_all():
                show = a.should_show()
                if not show:
                    # Include KDE-only desktop entries (e.g. OnlyShowIn=KDE) when not hidden/nodisplay
                    try:
                        if isinstance(a, Gio.DesktopAppInfo) and not a.get_nodisplay() and not a.get_is_hidden():
                            raw_cats = (a.get_categories() or "").lower()
                            raw_id = (a.get_id() or "").lower()
                            only_in = (a.get_string("OnlyShowIn") or "").lower()
                            if "kde" in only_in or "kde" in raw_cats or "org.kde." in raw_id:
                                show = True
                    except Exception:
                        pass
                if not show:
                    continue
                aid = (a.get_id() or "").lower()
                if not aid or aid in seen_ids:
                    continue
                seen_ids.add(aid)
                all_apps.append(a)
            all_apps.sort(key=lambda a: (a.get_display_name() or "").lower())

            self.folders = {
                "Material DE": [],
                "KDE Apps": [],
                "Internet & Media": [],
                "System": [],
            }
            self.other_apps = []
            for app in all_apps:
                app_id = app.get_id() or ""
                dname = app.get_display_name() or ""
                cats = app.get_categories() if hasattr(app, "get_categories") else ""
                bucket = categorize_app(app_id, dname, cats or "")
                if bucket in self.folders:
                    self.folders[bucket].append(app)
                else:
                    self.other_apps.append(app)
            self.all_apps = all_apps

        def switch_tab(self, key: str):
            self.active_tab = key
            self.close_folder_popup()
            for k, b in self.tab_buttons.items():
                ctx = b.get_style_context()
                if k == key:
                    ctx.add_class("m1-tab-btn-active")
                else:
                    ctx.remove_class("m1-tab-btn-active")
            self.render()

        def _make_icon_image(self, icon, size: int):
            if icon is not None:
                if isinstance(icon, Gio.FileIcon):
                    path = icon.get_file().get_path()
                    if path and os.path.exists(path):
                        try:
                            pb = GdkPixbuf.Pixbuf.new_from_file_at_scale(path, size, size, True)
                            return Gtk.Image.new_from_pixbuf(pb)
                        except Exception:
                            pass
                try:
                    img = Gtk.Image.new_from_gicon(icon, Gtk.IconSize.DND)
                    img.set_pixel_size(size)
                    return img
                except Exception:
                    pass
            img = Gtk.Image.new_from_icon_name("application-x-executable", Gtk.IconSize.DND)
            img.set_pixel_size(size)
            return img

        def make_nougat_folder_button(self, fname: str, apps):
            btn = Gtk.Button()
            btn.set_can_focus(False)
            btn.set_size_request(142, 108)
            btn.get_style_context().add_class("m1-app-tile")
            vbox = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)

            circle = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
            circle.get_style_context().add_class("m1-nougat-circle")
            circle.set_size_request(52, 52)
            circle.set_halign(Gtk.Align.CENTER)
            circle.set_valign(Gtk.Align.CENTER)

            mini = Gtk.Grid(row_spacing=2, column_spacing=2, row_homogeneous=True, column_homogeneous=True)
            mini.set_halign(Gtk.Align.CENTER)
            mini.set_valign(Gtk.Align.CENTER)
            for i, app in enumerate(apps[:4]):
                mini.attach(self._make_icon_image(app.get_icon(), 16), i % 2, i // 2, 1, 1)
            circle.pack_start(mini, True, True, 0)

            lbl = Gtk.Label(label=fname)
            lbl.set_line_wrap(True)
            lbl.set_line_wrap_mode(Pango.WrapMode.WORD_CHAR)
            lbl.set_justify(Gtk.Justification.CENTER)
            lbl.set_xalign(0.5)
            lbl.set_width_chars(14)
            lbl.set_max_width_chars(18)
            lbl.get_style_context().add_class("m1-title")
            vbox.pack_start(circle, False, False, 0)
            vbox.pack_start(lbl, False, False, 0)
            btn.add(vbox)
            btn.connect("clicked", lambda *_: self.open_folder_popup(fname, apps))
            return btn

        def make_app_button(self, app):
            btn = Gtk.Button()
            btn.set_can_focus(False)
            btn.set_size_request(142, 108)
            btn.get_style_context().add_class("m1-app-tile")
            box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
            box.set_valign(Gtk.Align.CENTER)
            img = self._make_icon_image(app.get_icon(), 40)
            lbl = Gtk.Label(label=(app.get_display_name() or "App"))
            lbl.set_line_wrap(True)
            lbl.set_line_wrap_mode(Pango.WrapMode.WORD_CHAR)
            lbl.set_justify(Gtk.Justification.CENTER)
            lbl.set_xalign(0.5)
            lbl.set_width_chars(14)
            lbl.set_max_width_chars(18)
            lbl.get_style_context().add_class("m1-title")
            box.pack_start(img, False, False, 0)
            box.pack_start(lbl, False, False, 0)
            btn.add(box)

            def on_launch(*_):
                if launch_desktop_app(app):
                    self.hide_drawer()
                else:
                    self.show_error(f"Could not launch {app.get_display_name() or 'app'}.")

            btn.connect("clicked", on_launch)
            return btn

        def render(self):
            for child in self.content.get_children():
                self.content.remove(child)

            q = self.search_entry.get_text().strip().lower()
            if q:
                matches = [
                    a for a in self.all_apps
                    if q in (a.get_display_name() or "").lower()
                    or q in (a.get_description() or "").lower()
                ]
                if matches:
                    self.render_grid("SEARCH RESULTS", matches[:40])
                else:
                    empty = Gtk.Label(label=f"No apps match '{q}'", xalign=0)
                    empty.get_style_context().add_class("m1-sub")
                    self.content.pack_start(empty, False, False, 0)
            elif self.active_tab == "all":
                self.render_grid("ALL APPLICATIONS", self.all_apps)
            else:
                lbl = Gtk.Label(label="FOLDERS", xalign=0)
                lbl.get_style_context().add_class("m1-section-label")
                lbl.get_style_context().add_class("m1-drawer-section")
                self.content.pack_start(lbl, False, False, 0)

                fgrid = Gtk.Grid(column_spacing=10, row_spacing=10, column_homogeneous=True)
                col_idx = 0
                for fname, apps in self.folders.items():
                    if not apps:
                        continue
                    fgrid.attach(self.make_nougat_folder_button(fname, apps), col_idx % 4, col_idx // 4, 1, 1)
                    col_idx += 1
                self.content.pack_start(fgrid, False, False, 0)

                self.render_grid("APPS", self.other_apps[:24])

            self.content.show_all()
            self.close_folder_popup()

        def render_grid(self, title: str, apps):
            if not apps:
                return
            lbl = Gtk.Label(label=title, xalign=0)
            lbl.get_style_context().add_class("m1-section-label")
            lbl.get_style_context().add_class("m1-drawer-section")
            self.content.pack_start(lbl, False, False, 0)

            grid = Gtk.Grid(column_spacing=10, row_spacing=10, column_homogeneous=True)
            for idx, app in enumerate(apps):
                grid.attach(self.make_app_button(app), idx % 4, idx // 4, 1, 1)
            self.content.pack_start(grid, False, False, 0)

    apply_material1_theme()
    win = MaterialLauncherWindow()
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
                if not win.is_visible():
                    conn.sendall(b"PASS\n")
                    return True
                if win.folder_card.get_visible():
                    win.close_folder_popup()
                elif win.search_entry.get_text().strip():
                    win.search_entry.set_text("")
                elif win.active_tab != "home":
                    win.switch_tab("home")
                else:
                    win.hide_drawer()
                conn.sendall(b"HANDLED\n")
                return True
            if win.is_visible():
                win.hide_drawer()
            else:
                cur_sig = win._get_apps_sig()
                if cur_sig != win.apps_sig:
                    win.apps_sig = cur_sig
                    win.load_apps()
                    win.render()
                attach_ripples_recursive(win)
                win.show_all()
                win.close_folder_popup()
                win.present()
            conn.sendall(b"OK\n")
        except Exception as exc:
            print(f"[MDE Launcher] socket error: {exc}", file=sys.stderr)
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
        attach_ripples_recursive(win)
        win.show_all()
        win.close_folder_popup()
        win.present()

    try:
        Gtk.main()
    finally:
        cleanup()


if __name__ == "__main__":
    main()
