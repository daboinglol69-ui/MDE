#!/usr/bin/env python3
"""Material Design 1 File Manager (Files) with Papirus MIME-type icons."""

from __future__ import annotations

import os
import subprocess
import sys

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
if SCRIPT_DIR not in sys.path:
    sys.path.insert(0, SCRIPT_DIR)

from material1_ui import (
    apply_material1_theme,
    attach_ripples_recursive,
    make_appbar,
    make_fab,
    run_cmd,
    set_window_icon,
)


def main() -> None:
    import gi

    gi.require_version("Gdk", "3.0")
    gi.require_version("Gtk", "3.0")
    from gi.repository import Gio, Gtk, Pango

    def get_file_image(entry):
        if entry.is_dir():
            special = {
                "Downloads": "folder-download",
                "Documents": "folder-documents",
                "Pictures": "folder-pictures",
                "Music": "folder-music",
                "Videos": "folder-videos",
                "Desktop": "user-desktop",
            }
            img = Gtk.Image.new_from_icon_name(special.get(entry.name, "folder"), Gtk.IconSize.DND)
        else:
            ctype, _ = Gio.content_type_guess(entry.path, None)
            gicon = Gio.content_type_get_icon(ctype) if ctype else None
            if gicon:
                img = Gtk.Image.new_from_gicon(gicon, Gtk.IconSize.DND)
            else:
                img = Gtk.Image.new_from_icon_name("text-x-generic", Gtk.IconSize.DND)
        img.set_pixel_size(32)
        return img

    class MaterialFiles(Gtk.Window):
        def __init__(self):
            super().__init__(title="Files")
            self.set_wmclass("material1-dolphin", "material1-dolphin")
            self.set_default_size(840, 580)
            set_window_icon(self, "mde-files.svg")
            self.current_dir = os.path.expanduser("~")
            self.show_hidden = False

            overlay = Gtk.Overlay()
            root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
            root.get_style_context().add_class("m1-canvas")

            up_btn = Gtk.Button(label="UP")
            up_btn.get_style_context().add_class("m1-btn-appbar")
            up_btn.connect("clicked", lambda *_: self.load_dir(os.path.dirname(self.current_dir)))

            hidden_btn = Gtk.Button(label="HIDDEN")
            hidden_btn.get_style_context().add_class("m1-btn-appbar")
            hidden_btn.connect("clicked", lambda *_: self.toggle_hidden())

            self.appbar = make_appbar("Files", self.current_dir, right_widgets=[hidden_btn, up_btn])
            root.pack_start(self.appbar, False, False, 0)

            self.banner = Gtk.Label(label="", xalign=0)
            self.banner.set_line_wrap(True)
            self.banner.get_style_context().add_class("m1-status-error")
            self.banner.set_no_show_all(True)
            self.banner.set_margin_start(14)
            self.banner.set_margin_end(14)
            self.banner.set_margin_top(6)
            root.pack_start(self.banner, False, False, 0)

            split = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)
            drawer = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
            drawer.set_size_request(195, -1)
            drawer.get_style_context().add_class("m1-drawer")

            home = os.path.expanduser("~")
            places = [
                ("user-home", "Home", home),
                ("folder-download", "Downloads", os.path.join(home, "Downloads")),
                ("folder-documents", "Documents", os.path.join(home, "Documents")),
                ("folder-pictures", "Pictures", os.path.join(home, "Pictures")),
                ("folder-music", "Music", os.path.join(home, "Music")),
                ("drive-harddisk", "Filesystem", "/"),
            ]
            for icon, label, path in places:
                b = Gtk.Button()
                b.get_style_context().add_class("m1-nav-item")
                row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
                row.pack_start(Gtk.Image.new_from_icon_name(icon, Gtk.IconSize.MENU), False, False, 0)
                row.pack_start(Gtk.Label(label=label, xalign=0), True, True, 0)
                b.add(row)
                b.connect("clicked", lambda _, p=path: self.load_dir(p))
                drawer.pack_start(b, False, False, 0)

            scroll = Gtk.ScrolledWindow()
            self.list_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
            self.list_box.set_border_width(14)
            scroll.add(self.list_box)

            split.pack_start(drawer, False, False, 0)
            split.pack_start(scroll, True, True, 0)
            root.pack_start(split, True, True, 0)
            overlay.add(root)
            overlay.add_overlay(make_fab("＋", "New Folder", self.new_folder_dialog))

            self.add(overlay)
            self.load_dir(self.current_dir)

        def show_error(self, msg: str):
            if not msg:
                self.banner.hide()
                return
            self.banner.set_text(msg)
            self.banner.show()

        def toggle_hidden(self):
            self.show_hidden = not self.show_hidden
            self.load_dir(self.current_dir)

        def load_dir(self, path: str):
            if not os.path.isdir(path):
                self.show_error(f"Directory not found: {path}")
                return
            self.show_error("")
            self.current_dir = path
            self.set_title(f"Files — {path}")
            for child in self.list_box.get_children():
                self.list_box.remove(child)

            try:
                entries = sorted(os.scandir(path), key=lambda e: (not e.is_dir(), e.name.lower()))
            except OSError as exc:
                self.show_error(f"Could not read folder: {exc}")
                entries = []

            for entry in entries:
                if not self.show_hidden and entry.name.startswith("."):
                    continue
                row_card = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
                row_card.get_style_context().add_class("m1-card")
                row_card.pack_start(get_file_image(entry), False, False, 0)

                info = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=1)
                info.set_valign(Gtk.Align.CENTER)
                t = Gtk.Label(label=entry.name, xalign=0)
                t.set_ellipsize(Pango.EllipsizeMode.MIDDLE)
                t.set_max_width_chars(38)
                t.get_style_context().add_class("m1-title")
                try:
                    sub_txt = "Folder" if entry.is_dir() else f"{entry.stat().st_size:,} bytes"
                except OSError:
                    sub_txt = "Unreadable"
                s = Gtk.Label(label=sub_txt, xalign=0)
                s.get_style_context().add_class("m1-sub")
                info.pack_start(t, False, False, 0)
                info.pack_start(s, False, False, 0)
                row_card.pack_start(info, True, True, 0)

                open_btn = Gtk.Button(label="OPEN")
                open_btn.set_valign(Gtk.Align.CENTER)
                open_btn.get_style_context().add_class("m1-btn-flat")
                if entry.is_dir():
                    open_btn.connect("clicked", lambda _, p=entry.path: self.load_dir(p))
                else:
                    open_btn.connect(
                        "clicked",
                        lambda _, p=entry.path: subprocess.Popen(["xdg-open", p], start_new_session=True),
                    )
                row_card.pack_end(open_btn, False, False, 0)

                trash_btn = Gtk.Button(label="TRASH")
                trash_btn.set_valign(Gtk.Align.CENTER)
                trash_btn.get_style_context().add_class("m1-btn-flat")

                def _trash(_b, p=entry.path):
                    rc, _, err = run_cmd(["gio", "trash", p], timeout=5.0)
                    if rc != 0:
                        self.show_error(err or f"Failed to move {os.path.basename(p)} to Trash.")
                    self.load_dir(self.current_dir)

                trash_btn.connect("clicked", _trash)
                row_card.pack_end(trash_btn, False, False, 0)

                self.list_box.pack_start(row_card, False, False, 0)

            self.list_box.show_all()

        def new_folder_dialog(self):
            dlg = Gtk.Dialog(title="New Folder", transient_for=self, flags=0)
            dlg.add_buttons(Gtk.STOCK_CANCEL, Gtk.ResponseType.CANCEL, Gtk.STOCK_OK, Gtk.ResponseType.OK)
            entry = Gtk.Entry()
            entry.set_placeholder_text("Folder name")
            area = dlg.get_content_area()
            area.set_border_width(12)
            area.add(entry)
            dlg.show_all()
            if dlg.run() == Gtk.ResponseType.OK:
                name = entry.get_text().strip()
                if name:
                    try:
                        os.makedirs(os.path.join(self.current_dir, name), exist_ok=True)
                        self.load_dir(self.current_dir)
                    except OSError as exc:
                        self.show_error(f"Could not create folder: {exc}")
            dlg.destroy()

    apply_material1_theme()
    win = MaterialFiles()
    win.connect("destroy", Gtk.main_quit)
    attach_ripples_recursive(win)
    win.show_all()
    Gtk.main()


if __name__ == "__main__":
    main()
