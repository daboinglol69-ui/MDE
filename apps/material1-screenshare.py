#!/usr/bin/env python3
"""Material Design 1 screen share picker for MDE.

xdg-desktop-portal-wlr runs this when an app asks to share the screen. It reads
one source per line on stdin and expects the chosen line, unchanged, on stdout.
Printing nothing means the user declined.
"""

from __future__ import annotations

import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from material1_ui import apply_material1_theme, make_appbar, set_app_identity


def parse_source(line: str) -> tuple:
    """Return (title, detail) for one line from the portal."""
    if line.startswith("Window: "):
        m = re.match(r"Window: (.*) \(([^()]*)\)$", line)
        title = m.group(1) if m else line[len("Window: "):]
        return (title or "Untitled window", "Window")
    # "Monitor: NAME description" (xdpw 0.8+) or a bare output name (older).
    rest = line[len("Monitor: "):] if line.startswith("Monitor: ") else line
    name, _, desc = rest.partition(" ")
    return (f"Screen {name}", desc or "Entire screen")


def read_sources(stream) -> list:
    return [line.rstrip("\n") for line in stream if line.strip()]


def main() -> int:
    sources = read_sources(sys.stdin)
    if not sources:
        print("[MDE] No shareable sources were given.", file=sys.stderr)
        return 1

    set_app_identity("material1-screenshare")
    from gi.repository import Gdk, Gtk, Pango

    apply_material1_theme()
    chosen = []

    win = Gtk.Window(title="Share your screen")
    win.set_default_size(440, 380)
    win.set_position(Gtk.WindowPosition.CENTER)
    win.set_keep_above(True)

    root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
    win.add(root)
    root.pack_start(make_appbar("Share your screen", "An app wants to see what you pick"), False, False, 0)

    listbox = Gtk.ListBox()
    listbox.set_activate_on_single_click(False)
    for line in sources:
        title, detail = parse_source(line)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        box.set_border_width(12)
        for text, bold in ((title, True), (detail, False)):
            label = Gtk.Label(xalign=0)
            label.set_ellipsize(Pango.EllipsizeMode.END)
            label.set_text(text)
            if bold:
                attrs = Pango.AttrList()
                attrs.insert(Pango.attr_weight_new(Pango.Weight.BOLD))
                label.set_attributes(attrs)
            box.pack_start(label, False, False, 0)
        row = Gtk.ListBoxRow()
        row.add(box)
        listbox.add(row)

    scroller = Gtk.ScrolledWindow()
    scroller.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
    scroller.add(listbox)
    root.pack_start(scroller, True, True, 0)

    def share(*_):
        row = listbox.get_selected_row()
        if row is not None:
            chosen.append(sources[row.get_index()])
            win.destroy()

    actions = Gtk.Box(spacing=8)
    actions.set_border_width(12)
    ok = Gtk.Button(label="SHARE")
    ok.get_style_context().add_class("m1-btn-raised")
    ok.connect("clicked", share)
    cancel = Gtk.Button(label="CANCEL")
    cancel.get_style_context().add_class("m1-btn-flat")
    cancel.connect("clicked", lambda *_: win.destroy())
    actions.pack_end(ok, False, False, 0)
    actions.pack_end(cancel, False, False, 0)
    root.pack_start(actions, False, False, 0)

    listbox.connect("row-activated", share)
    win.connect("key-press-event", lambda _w, e: e.keyval == Gdk.KEY_Escape and (win.destroy() or True))
    win.connect("destroy", Gtk.main_quit)
    listbox.select_row(listbox.get_row_at_index(0))
    win.show_all()
    Gtk.main()

    if chosen:
        print(chosen[0], flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
