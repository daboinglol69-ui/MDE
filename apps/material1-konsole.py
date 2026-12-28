#!/usr/bin/env python3
"""MDE Terminal — Material Design 1 Terminal powered by VTE 2.91."""

from __future__ import annotations

import os
import signal
import subprocess
import sys
import threading
from typing import Optional

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
if SCRIPT_DIR not in sys.path:
    sys.path.insert(0, SCRIPT_DIR)

from material1_ui import (
    apply_material1_theme,
    attach_ripples_recursive,
    get_scheme,
    make_appbar,
    make_fab,
    set_app_identity,
    set_window_icon,
)

HAS_VTE = False
try:
    import gi

    gi.require_version("Gdk", "3.0")
    gi.require_version("Gtk", "3.0")
    gi.require_version("Vte", "2.91")
    from gi.repository import Vte

    HAS_VTE = True
except Exception:
    Vte = None  # type: ignore


def ordered_tab_titles(count: int):
    """Return strictly ordered tab labels: ['Shell 1', 'Shell 2', ...]."""
    return [f"Shell {i + 1}" for i in range(max(0, int(count)))]


def next_shell_index(active_indices) -> int:
    """Return the lowest positive Shell tab number not currently open."""
    used = set(active_indices)
    idx = 1
    while idx in used:
        idx += 1
    return idx


def classify_terminal_shortcut(key_name: str, has_ctrl: bool, has_shift: bool) -> Optional[str]:
    """Map Konsole-style terminal keyboard shortcuts to actions."""
    k = (key_name or "").lower()
    if has_ctrl and has_shift:
        if k == "c":
            return "copy"
        if k == "v":
            return "paste"
        if k == "t":
            return "new_tab"
        if k == "w":
            return "close_tab"
    if has_ctrl and not has_shift and k == "insert":
        return "copy"
    if has_shift and not has_ctrl and k == "insert":
        return "paste"
    return None


def main() -> None:
    set_app_identity("material1-konsole")
    from gi.repository import Gdk, GLib, Gtk

    class MaterialTerminal(Gtk.Window):
        def __init__(self):
            super().__init__(title="MDE Terminal")
            self.set_wmclass("material1-konsole", "material1-konsole")
            self.set_default_size(800, 540)
            set_window_icon(self, "mde-konsole.svg")
            self._page_indices = {}
            self._destroyed = False
            self._closing_pages = set()
            self._page_pids = {}
            self._page_widgets = {}
            self.connect("destroy", self._on_destroy)
            self.connect("key-press-event", self._on_key_press)

            overlay = Gtk.Overlay()
            root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
            root.get_style_context().add_class("m1-canvas")

            new_btn = Gtk.Button(label="NEW TAB")
            new_btn.get_style_context().add_class("m1-btn-appbar")
            new_btn.connect("clicked", lambda *_: self.add_tab())
            root.pack_start(
                make_appbar("MDE Terminal", "Material Design 1 Shell", variant="m1-appbar-bluegrey", right_widgets=[new_btn]),
                False,
                False,
                0,
            )

            self.banner = Gtk.Label(label="", xalign=0)
            self.banner.set_line_wrap(True)
            self.banner.get_style_context().add_class("m1-status-warn")
            self.banner.set_no_show_all(True)
            root.pack_start(self.banner, False, False, 0)

            self.notebook = Gtk.Notebook()
            self.notebook.set_scrollable(True)
            self.notebook.connect("switch-page", self._on_switch_page)
            root.pack_start(self.notebook, True, True, 0)
            overlay.add(root)
            overlay.add_overlay(make_fab("+", "New Terminal Tab", self.add_tab))

            self.add(overlay)
            self.add_tab()

        def _on_destroy(self, _win):
            self._destroyed = True
            for pid in list(self._page_pids.values()):
                self._signal_child_hup(pid)
            self._page_pids.clear()
            Gtk.main_quit()

        @staticmethod
        def _signal_child_hup(pid: Optional[int]) -> None:
            if not pid or pid <= 0:
                return
            try:
                os.kill(pid, signal.SIGHUP)
            except OSError:
                pass

        def _on_switch_page(self, _nb, page, _page_num):
            widget = self._page_widgets.get(page)
            if widget is not None:
                GLib.idle_add(lambda w=widget: (not self._destroyed and w.grab_focus(), False)[1])

        def _current_page_and_widget(self):
            idx = self.notebook.get_current_page()
            if idx < 0:
                return None, None
            page = self.notebook.get_nth_page(idx)
            return page, self._page_widgets.get(page)

        def copy_active(self) -> None:
            _page, widget = self._current_page_and_widget()
            if widget is None:
                return
            if HAS_VTE and Vte is not None and isinstance(widget, Vte.Terminal):
                if hasattr(widget, "copy_clipboard_format") and hasattr(Vte, "Format"):
                    widget.copy_clipboard_format(Vte.Format.TEXT)
                else:
                    widget.copy_clipboard()
                return
            if isinstance(widget, Gtk.TextView):
                buf = widget.get_buffer()
                clip = Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD)
                buf.copy_clipboard(clip)
                clip.store()
            elif isinstance(widget, Gtk.Entry):
                widget.copy_clipboard()

        def paste_active(self) -> None:
            _page, widget = self._current_page_and_widget()
            if widget is None:
                return
            if HAS_VTE and Vte is not None and isinstance(widget, Vte.Terminal):
                widget.paste_clipboard()
                return
            if isinstance(widget, Gtk.Entry):
                widget.paste_clipboard()
            elif isinstance(widget, Gtk.TextView):
                clip = Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD)
                widget.get_buffer().paste_clipboard(clip, None, widget.get_editable())

        def _on_key_press(self, _win, event) -> bool:
            state = event.state & (Gdk.ModifierType.CONTROL_MASK | Gdk.ModifierType.SHIFT_MASK)
            has_ctrl = bool(state & Gdk.ModifierType.CONTROL_MASK)
            has_shift = bool(state & Gdk.ModifierType.SHIFT_MASK)
            key_name = Gdk.keyval_name(event.keyval) or ""
            action = classify_terminal_shortcut(key_name, has_ctrl, has_shift)
            if action == "copy":
                self.copy_active()
                return True
            if action == "paste":
                self.paste_active()
                return True
            if action == "new_tab":
                self.add_tab()
                return True
            if action == "close_tab":
                page, _w = self._current_page_and_widget()
                if page is not None:
                    self._close_tab(page)
                return True
            return False

        def show_banner(self, text: str, kind: str = "m1-status-warn"):
            ctx = self.banner.get_style_context()
            for cls in ("m1-status-error", "m1-status-ok", "m1-status-warn"):
                ctx.remove_class(cls)
            if not text:
                self.banner.hide()
                return
            ctx.add_class(kind)
            self.banner.set_text(text)
            self.banner.show()

        def _close_tab(self, page, from_child_exit: bool = False):
            if self._destroyed or page in self._closing_pages:
                return
            self._closing_pages.add(page)
            pid = self._page_pids.pop(page, None)
            self._page_widgets.pop(page, None)
            self._page_indices.pop(page, None)
            if not from_child_exit:
                self._signal_child_hup(pid)
            num = self.notebook.page_num(page)
            if num != -1:
                self.notebook.remove_page(num)
            if self.notebook.get_n_pages() == 0:
                self.destroy()
            else:
                _p, w = self._current_page_and_widget()
                if w is not None:
                    w.grab_focus()

        def _make_context_menu(self, page):
            menu = Gtk.Menu()
            for label, cb in (
                ("Copy   (Ctrl+Shift+C)", lambda *_: self.copy_active()),
                ("Paste  (Ctrl+Shift+V)", lambda *_: self.paste_active()),
                ("New Tab   (Ctrl+Shift+T)", lambda *_: self.add_tab()),
                ("Close Tab (Ctrl+Shift+W)", lambda *_: self._close_tab(page)),
            ):
                item = Gtk.MenuItem(label=label)
                item.connect("activate", cb)
                menu.append(item)
            menu.show_all()
            return menu

        def _make_tab_label(self, title: str, page):
            box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
            lbl = Gtk.Label(label=title)
            xbtn = Gtk.Button(label="×")
            xbtn.set_relief(Gtk.ReliefStyle.NONE)
            xbtn.set_can_focus(False)
            xbtn.set_tooltip_text("Close tab (Ctrl+Shift+W)")
            xbtn.set_size_request(24, 24)
            xbtn.connect("clicked", lambda *_: self._close_tab(page))
            box._mde_title_lbl = lbl
            box.pack_start(lbl, False, False, 0)
            box.pack_start(xbtn, False, False, 0)
            box.show_all()
            return box

        def _renumber_tabs(self):
            n = self.notebook.get_n_pages()
            for i, title in enumerate(ordered_tab_titles(n)):
                page = self.notebook.get_nth_page(i)
                tab_box = self.notebook.get_tab_label(page)
                lbl = getattr(tab_box, "_mde_title_lbl", None)
                if lbl is not None:
                    lbl.set_text(title)
                self._page_indices[page] = i + 1

        def add_tab(self):
            idx = next_shell_index(self._page_indices.values())
            scheme = get_scheme()

            if HAS_VTE and Vte is not None:
                term = Vte.Terminal()
                bg = Gdk.RGBA()
                bg.parse("#263238")
                fg = Gdk.RGBA()
                fg.parse("#ECEFF1")
                cursor = Gdk.RGBA()
                cursor.parse(scheme["accent"])
                palette = []
                for hex_c in (
                    "#212121", "#F44336", "#4CAF50", "#FFC107",
                    "#3F51B5", "#FF4081", "#00BCD4", "#ECEFF1",
                    "#616161", "#FF8A80", "#69F0AE", "#FFE57F",
                    "#8C9EFF", "#FF80AB", "#84FFFF", "#FFFFFF",
                ):
                    c = Gdk.RGBA()
                    c.parse(hex_c)
                    palette.append(c)
                term.set_colors(fg, bg, palette)
                term.set_color_cursor(cursor)
                term.set_scrollback_lines(10000)

                page = Gtk.ScrolledWindow()
                page.add(term)
                self._page_widgets[page] = term

                def _on_button_press(_widget, event):
                    if event.type == Gdk.EventType.BUTTON_PRESS and event.button == 3:
                        menu = self._make_context_menu(page)
                        menu.popup_at_pointer(event)
                        return True
                    return False

                term.connect("button-press-event", _on_button_press)

                def _on_spawn(_term, pid, err):
                    if self._destroyed:
                        return
                    if err is not None:
                        self.show_banner(f"Failed to start shell: {err.message}", "m1-status-error")
                    elif pid and pid > 0:
                        self._page_pids[page] = pid

                shell = os.environ.get("SHELL", "/bin/bash")
                if not os.path.isfile(shell):
                    shell = "/bin/sh"
                term.spawn_async(
                    Vte.PtyFlags.DEFAULT,
                    os.path.expanduser("~"),
                    [shell],
                    None,
                    GLib.SpawnFlags.DEFAULT,
                    None,
                    None,
                    -1,
                    None,
                    _on_spawn,
                )
                term.connect(
                    "child-exited",
                    lambda *_: GLib.idle_add(lambda: (self._close_tab(page, from_child_exit=True), False)[1]),
                )
                focus_target = term
            else:
                self.show_banner("vte291 is not installed; running in basic fallback command mode.", "m1-status-warn")
                page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
                page.set_border_width(12)
                out = Gtk.TextView(editable=False, monospace=True)
                buf = out.get_buffer()
                buf.set_text("Install vte291 for full interactive PTY tabs: sudo dnf install vte291\n\n")
                sc = Gtk.ScrolledWindow()
                sc.add(out)
                entry = Gtk.Entry()
                entry.set_placeholder_text("Run shell command...")
                self._page_widgets[page] = entry
                focus_target = entry

                def run_cmd_async(_e):
                    cmd = entry.get_text().strip()
                    entry.set_text("")
                    if not cmd:
                        return
                    entry.set_sensitive(False)

                    def worker():
                        try:
                            res = subprocess.run(["bash", "-c", cmd], capture_output=True, text=True, timeout=30)
                            text = f"$ {cmd}\n{res.stdout}{res.stderr}\n"
                        except Exception as exc:
                            text = f"$ {cmd}\nError: {exc}\n"

                        def finish():
                            if self._destroyed:
                                return False
                            buf.insert(buf.get_end_iter(), text)
                            entry.set_sensitive(True)
                            entry.grab_focus()
                            return False

                        GLib.idle_add(finish)

                    threading.Thread(target=worker, daemon=True).start()

                entry.connect("activate", run_cmd_async)
                page.pack_start(sc, True, True, 0)
                page.pack_start(entry, False, False, 0)

            self._page_indices[page] = idx
            tab_lbl = self._make_tab_label(f"Shell {idx}", page)
            page_num = self.notebook.append_page(page, tab_lbl)
            self.notebook.show_all()
            self._renumber_tabs()
            self.notebook.set_current_page(page_num)
            focus_target.grab_focus()

    apply_material1_theme()
    win = MaterialTerminal()
    attach_ripples_recursive(win)
    win.show_all()
    Gtk.main()


if __name__ == "__main__":
    main()
