#!/usr/bin/env python3
"""MDEvim — Material Design 1 graphical Vim text editor powered by VTE 2.91."""

from __future__ import annotations

import os
import signal
import sys
from typing import List, Optional, Tuple

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
if SCRIPT_DIR not in sys.path:
    sys.path.insert(0, SCRIPT_DIR)

from material1_ui import (
    apply_material1_theme,
    attach_ripples_recursive,
    command_exists,
    get_runtime_dir,
    make_appbar,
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

# Each category: (category_id, tab_title, [(button_label, shortcut_hint, vim_keys_seq), ...])
MDEVIM_CATEGORIES: List[Tuple[str, str, List[Tuple[str, str, str]]]] = [
    (
        "modes",
        "MODES",
        [
            ("ESC", "Esc", "\x1b"),
            ("INSERT", "i", "i"),
            ("APPEND", "a", "a"),
            ("OPEN LINE", "o", "o"),
            ("VISUAL", "v", "\x1bv"),
            ("VISUAL LINE", "V", "\x1bV"),
            ("REPLACE", "R", "\x1bR"),
        ],
    ),
    (
        "edit",
        "EDIT",
        [
            ("UNDO", "u", "\x1bu"),
            ("REDO", "Ctrl+r", "\x1b\x12"),
            ("YANK LINE", "yy", "\x1byy"),
            ("DELETE LINE", "dd", "\x1bdd"),
            ("PASTE AFTER", "p", "\x1bp"),
            ("PASTE BEFORE", "P", "\x1bP"),
            ("INDENT", ">>", "\x1b>>"),
            ("OUTDENT", "<<", "\x1b<<"),
        ],
    ),
    (
        "nav",
        "NAVIGATE",
        [
            ("TOP", "gg", "\x1bgg"),
            ("BOTTOM", "G", "\x1bG"),
            ("LINE START", "0", "\x1b0"),
            ("LINE END", "$", "\x1b$"),
            ("NEXT WORD", "w", "\x1bw"),
            ("PREV WORD", "b", "\x1bb"),
            ("PAGE UP", "Ctrl+b", "\x1b\x02"),
            ("PAGE DOWN", "Ctrl+f", "\x1b\x06"),
        ],
    ),
    (
        "search",
        "SEARCH",
        [
            ("FIND", "/", "\x1b/"),
            ("FIND BACK", "?", "\x1b?"),
            ("NEXT MATCH", "n", "\x1bn"),
            ("PREV MATCH", "N", "\x1bN"),
            ("CLEAR HL", ":noh", "\x1b:noh\r"),
            ("REPLACE", ":%s/", "\x1b:%s/"),
        ],
    ),
    (
        "file",
        "FILE",
        [
            ("SAVE", ":w", "\x1b:w\r"),
            ("SAVE & QUIT", ":wq", "\x1b:wq\r"),
            ("QUIT", ":q", "\x1b:q\r"),
            ("FORCE QUIT", ":q!", "\x1b:q!\r"),
            ("RELOAD", ":e!", "\x1b:e!\r"),
            ("LINE NUMS", ":set nu!", "\x1b:set nu!\r"),
        ],
    ),
    (
        "windows",
        "WINDOWS",
        [
            ("H-SPLIT", ":sp", "\x1b:sp\r"),
            ("V-SPLIT", ":vsp", "\x1b:vsp\r"),
            ("NEXT WIN", "Ctrl+w w", "\x1b\x17w"),
            ("CLOSE WIN", ":close", "\x1b:close\r"),
            ("NEW TAB", ":tabnew", "\x1b:tabnew\r"),
            ("NEXT TAB", "gt", "\x1bgt"),
            ("PREV TAB", "gT", "\x1bgT"),
        ],
    ),
]


MDEVIM_APPBAR_ACTIONS: List[Tuple[str, str]] = [
    ("NEW", ":enew"),
    ("OPEN", ":e"),
    ("NAME", ":f"),
    ("SAVE", ":w"),
    ("SAVE AS", ":w /dir"),
]


def escape_vim_path(file_path: str) -> str:
    """Escape special characters for safe use in Vim ex commands (:e, :w, :file)."""
    return file_path.replace(" ", r"\ ").replace("#", r"\#").replace("%", r"\%")


def build_vim_name_command(file_path: str) -> str:
    """Return the Vim `:file` sequence that names the current buffer so :w/:wq work."""
    return f"\x1b:file {escape_vim_path(file_path)}\r"


def build_vim_write_command(file_path: str) -> str:
    """Return the Vim `:w <path>` sequence for saving to a chosen directory/file."""
    return f"\x1b:w {escape_vim_path(file_path)}\r"


def build_vim_open_command(file_path: str) -> str:
    """Return the Vim `:e <path>` sequence for opening a file inside the current Vim session."""
    return f"\x1b:e {escape_vim_path(file_path)}\r"


def format_action_button_label(label: str, shortcut: str, show_keys: bool) -> str:
    """Format an MDEvim toolbar button label with an optional shortcut badge."""
    if show_keys and shortcut:
        return f"{label}  [{shortcut}]"
    return label



# Interactive guide: the 3 most confusing commands in each category tab
# Each entry: (label, shortcut, vim_seq, explanation)
MDEVIM_GUIDE = {
    "modes": [
        ("VISUAL", "v", "\x1bv", "Selects character-by-character from the cursor without typing or deleting. Follow it with y (copy) or d (delete)."),
        ("VISUAL LINE", "V", "\x1bV", "Selects entire lines at once instead of single characters — ideal for moving, copying, or indenting whole blocks."),
        ("REPLACE", "R", "\x1bR", "Overwrites existing characters as you type instead of inserting new ones. Press Esc to return to Normal mode."),
    ],
    "edit": [
        ("YANK LINE", "yy", "\x1byy", "Vim's word for copy. Yanks the entire current line into the clipboard register without deleting it."),
        ("DELETE LINE", "dd", "\x1bdd", "Actually cuts the entire line — removes it and copies it so you can paste it elsewhere with p or P."),
        ("PASTE BEFORE", "P", "\x1bP", "Capital P pastes above the current line (or before the cursor), while lowercase p pastes below (or after)."),
    ],
    "nav": [
        ("TOP", "gg", "\x1bgg", "Double g jumps straight to line 1 of the file (a single g waits for a second motion key)."),
        ("BOTTOM", "G", "\x1bG", "Capital G jumps to the very last line. You can also type a line number first (like 42G) to jump there."),
        ("LINE END", "$", "\x1b$", "Jumps to the last character of the current line. Think of regex $ for end-of-line (0 goes to the start)."),
    ],
    "search": [
        ("FIND BACK", "?", "\x1b?", "Searches upward toward the top of the file instead of downward like /."),
        ("CLEAR HL", ":noh", "\x1b:noh\r", "Hides the yellow highlight left after searching (:nohighlight) without clearing your last search term."),
        ("REPLACE", ":%s/", "\x1b:%s/", "Starts a whole-file find-and-replace. Finish typing old/new/g and hit Enter (% = all lines, g = all matches per line)."),
    ],
    "file": [
        ("FORCE QUIT", ":q!", "\x1b:q!\r", "Exits immediately and discards all unsaved edits. The ! overrides Vim's unsaved-changes warning."),
        ("RELOAD", ":e!", "\x1b:e!\r", "Re-reads the file from disk and throws away any unsaved changes in the current buffer."),
        ("LINE NUMS", ":set nu!", "\x1b:set nu!\r", "Toggles line numbers on and off — the trailing ! flips the boolean setting."),
    ],
    "windows": [
        ("H-SPLIT", ":sp", "\x1b:sp\r", "Stacks a new pane horizontally (top and bottom). Use :vsp for side-by-side vertical panes."),
        ("NEXT WIN", "Ctrl+w w", "\x1b\x17w", "Press Ctrl+w, release, then tap w to cycle focus to the next split pane."),
        ("NEXT TAB", "gt", "\x1bgt", "Switches forward through Vim's internal tabs with no Ctrl key needed (gT goes backward)."),
    ],
}


def get_guide_for_category(category_id: str):
    """Return the 3 interactive guide entries for an MDEvim category tab."""
    return list(MDEVIM_GUIDE.get(category_id, []))


def build_mdevim_rc() -> str:
    """Return a clean, self-contained Vim config styled for Material Design 1."""
    return "\n".join([
        '" MDEvim generated configuration',
        "set nocompatible",
        "syntax on",
        "filetype plugin indent on",
        "set number",
        "set mouse=a",
        "set autoindent",
        "set expandtab",
        "set tabstop=4",
        "set shiftwidth=4",
        "set incsearch",
        "set hlsearch",
        "set ignorecase",
        "set smartcase",
        "set laststatus=2",
        "set showmode",
        "set encoding=utf-8",
        "set backspace=indent,eol,start",
        "if has('clipboard')",
        "  set clipboard=unnamedplus",
        "endif",
        "if has('termguicolors')",
        "  set termguicolors",
        "endif",
        "set background=dark",
        "highlight Normal guibg=#263238 guifg=#ECEFF1 ctermbg=236 ctermfg=255",
        "highlight LineNr guibg=#212B30 guifg=#78909C ctermbg=235 ctermfg=246",
        "highlight CursorLineNr guifg=#69F0AE gui=bold ctermfg=85",
        "highlight StatusLine guibg=#2E7D32 guifg=#FFFFFF gui=bold ctermbg=28 ctermfg=231",
        "highlight StatusLineNC guibg=#37474F guifg=#B0BEC5 ctermbg=238 ctermfg=250",
        "highlight Visual guibg=#388E3C guifg=#FFFFFF ctermbg=28 ctermfg=231",
        "highlight Search guibg=#FFEB3B guifg=#212121 ctermbg=227 ctermfg=234",
        "highlight Comment guifg=#78909C gui=italic ctermfg=246",
        "",
    ])


def build_vim_argv(file_path: Optional[str] = None, rc_path: Optional[str] = None, vim_bin: str = "vim") -> List[str]:
    """Build the command-line argv list for launching Vim inside MDEvim."""
    argv = [vim_bin]
    if rc_path:
        argv.extend(["-u", rc_path])
    if file_path:
        argv.extend(["--", file_path])
    return argv


def _write_mdevim_rc() -> str:
    rdir = get_runtime_dir()
    os.makedirs(rdir, mode=0o700, exist_ok=True)
    rc_path = os.path.join(rdir, "mdevim.vim")
    with open(rc_path, "w", encoding="utf-8") as f:
        f.write(build_mdevim_rc())
    return rc_path


def main() -> None:
    set_app_identity("material1-mdevim")
    from gi.repository import Gdk, GLib, Gtk, Pango

    initial_file = sys.argv[1] if len(sys.argv) > 1 and sys.argv[1].strip() else None

    # Local MD1 Green action-strip and Show Keys toggle CSS
    mdevim_css = b"""
    .mdevim-action-strip {
      background-color: #1B5E20;
      border-bottom: 1px solid #144A18;
    }
    button.mdevim-action-btn {
      background-color: #2E7D32;
      background-image: none;
      border: 1px solid #43A047;
      border-radius: 2px;
      color: #FFFFFF;
      font-size: 11px;
      font-weight: 700;
      padding: 5px 10px;
      box-shadow: none;
      text-shadow: none;
    }
    button.mdevim-action-btn:hover {
      background-color: #388E3C;
    }
    button.mdevim-keys-toggle {
      background-color: transparent;
      background-image: none;
      border: 1px solid rgba(255, 255, 255, 0.45);
      border-radius: 2px;
      color: rgba(255, 255, 255, 0.90);
      font-size: 11px;
      font-weight: 700;
      padding: 5px 10px;
      box-shadow: none;
      text-shadow: none;
    }
    button.mdevim-keys-toggle:checked {
      background-color: #FFEB3B;
      border-color: #FFEB3B;
      color: #212121;
    }
    button.mdevim-keys-toggle:checked label {
      color: #212121;
    }
    .mdevim-guide-panel {
      background-color: #E8F5E9;
      border-bottom: 1px solid #A5D6A7;
    }
    .mdevim-guide-card {
      background-color: #FFFFFF;
      border: 1px solid #C8E6C9;
      border-radius: 2px;
      padding: 8px 10px;
    }
    .mdevim-guide-title {
      color: #1B5E20;
      font-size: 11px;
      font-weight: 700;
    }
    .mdevim-guide-body {
      color: #37474F;
      font-size: 11px;
    }
    button.mdevim-try-btn {
      background-color: #388E3C;
      background-image: none;
      border: none;
      border-radius: 2px;
      color: #FFFFFF;
      font-size: 10px;
      font-weight: 700;
      padding: 4px 10px;
      box-shadow: none;
    }
    button.mdevim-try-btn:hover {
      background-color: #2E7D32;
    }
    filechooserdialog.m1-filechooser-green headerbar,
    filechooserdialog.m1-filechooser-green .titlebar {
      background-color: #388E3C;
      border-bottom: 1px solid #2E7D32;
    }
    filechooserdialog.m1-filechooser-green placessidebar row:selected,
    filechooserdialog.m1-filechooser-green treeview:selected {
      background-color: #388E3C;
    }
    filechooserdialog.m1-filechooser-green headerbar button.suggested-action,
    filechooserdialog.m1-filechooser-green button.suggested-action {
      background-color: #2E7D32;
    }
    filechooserdialog.m1-filechooser-green .linked > button:checked {
      background-color: #E8F5E9;
      border-bottom: 2px solid #388E3C;
      color: #2E7D32;
    }
    """

    class MDEvimWindow(Gtk.Window):
        def __init__(self, file_path: Optional[str] = None):
            super().__init__(title="MDEvim")
            self.set_wmclass("material1-mdevim", "material1-mdevim")
            self.set_default_size(940, 640)
            set_window_icon(self, "mde-vim.svg")
            self._destroyed = False
            self._vim_pid: Optional[int] = None
            self._current_file: Optional[str] = os.path.abspath(file_path) if file_path else None
            self._rc_path = _write_mdevim_rc()
            self._active_category = MDEVIM_CATEGORIES[0][0]
            self._show_keys = False
            self._guide_open = False
            self._tab_buttons = {}
            self._action_buttons: List[Tuple[Gtk.Button, str, str]] = []
            self.term = None

            self.connect("destroy", self._on_destroy)
            self.connect("key-press-event", self._on_key_press)

            root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
            root.get_style_context().add_class("m1-canvas")

            # App bar action buttons (also respond to SHOW KEYS mode)
            new_btn = Gtk.Button(label="NEW")
            open_btn = Gtk.Button(label="OPEN")
            name_btn = Gtk.Button(label="NAME")
            save_btn = Gtk.Button(label="SAVE")
            save_as_btn = Gtk.Button(label="SAVE AS")
            self._appbar_buttons: List[Tuple[Gtk.Button, str, str]] = [
                (new_btn, "NEW", ":enew"),
                (open_btn, "OPEN", ":e"),
                (name_btn, "NAME", ":f"),
                (save_btn, "SAVE", ":w"),
                (save_as_btn, "SAVE AS", ":w /dir"),
            ]
            for b, lbl, sc in self._appbar_buttons:
                b.set_can_focus(False)
                b.set_tooltip_text(f"{lbl} ({sc})")
                b.get_style_context().add_class("m1-btn-appbar")

            new_btn.connect("clicked", lambda *_: self.new_file())
            open_btn.connect("clicked", lambda *_: self.open_dialog())
            name_btn.connect("clicked", lambda *_: self.name_document_dialog())
            save_btn.connect("clicked", lambda *_: self.save_file())
            save_as_btn.connect("clicked", lambda *_: self.save_as_dialog())

            appbar = make_appbar(
                "MDEvim",
                self._subtitle_text(),
                variant="m1-appbar-green",
                right_widgets=[new_btn, open_btn, name_btn, save_btn, save_as_btn],
            )
            root.pack_start(appbar, False, False, 0)

            # Row 1: Horizontally scrollable category tabs + SHOW KEYS toggle
            tabs_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)
            tabs_row.get_style_context().add_class("m1-tabs-green")

            tabs_scroll = Gtk.ScrolledWindow()
            tabs_scroll.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.NEVER)
            tabs_scroll.set_overlay_scrolling(True)
            tabs_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=2)
            for cat_id, cat_title, _actions in MDEVIM_CATEGORIES:
                tab_btn = Gtk.Button(label=cat_title)
                tab_btn.set_can_focus(False)
                tab_btn.get_style_context().add_class("m1-tab-btn")
                tab_btn.connect("clicked", lambda _b, cid=cat_id: self.select_category(cid))
                tabs_box.pack_start(tab_btn, False, False, 0)
                self._tab_buttons[cat_id] = tab_btn
            tabs_scroll.add(tabs_box)
            tabs_row.pack_start(tabs_scroll, True, True, 0)

            self.keys_toggle = Gtk.ToggleButton(label="SHOW KEYS")
            self.keys_toggle.set_can_focus(False)
            self.keys_toggle.set_tooltip_text("Show the Vim shortcut behind every toolbar button")
            self.keys_toggle.set_margin_start(6)
            self.keys_toggle.set_margin_end(8)
            self.keys_toggle.set_margin_top(4)
            self.keys_toggle.set_margin_bottom(4)
            self.keys_toggle.get_style_context().add_class("mdevim-keys-toggle")
            self.keys_toggle.connect("toggled", self._on_show_keys_toggled)
            self.guide_toggle = Gtk.ToggleButton(label="GUIDE")
            self.guide_toggle.set_can_focus(False)
            self.guide_toggle.set_tooltip_text("Toggle interactive guide for the 3 most confusing commands in this tab")
            self.guide_toggle.set_margin_start(6)
            self.guide_toggle.set_margin_end(4)
            self.guide_toggle.set_margin_top(4)
            self.guide_toggle.set_margin_bottom(4)
            self.guide_toggle.get_style_context().add_class("mdevim-keys-toggle")
            self.guide_toggle.connect("toggled", self._on_guide_toggled)

            tabs_row.pack_end(self.keys_toggle, False, False, 0)
            tabs_row.pack_end(self.guide_toggle, False, False, 0)

            root.pack_start(tabs_row, False, False, 0)

            # Row 2: Horizontally scrollable quick-action buttons for the active category
            self.actions_scroll = Gtk.ScrolledWindow()
            self.actions_scroll.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.NEVER)
            self.actions_scroll.set_overlay_scrolling(True)
            self.actions_scroll.get_style_context().add_class("mdevim-action-strip")
            self.actions_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
            self.actions_box.set_border_width(6)
            self.actions_scroll.add(self.actions_box)
            root.pack_start(self.actions_scroll, False, False, 0)

            # Row 3: Collapsible interactive guide for the 3 most confusing commands in active tab
            self.guide_panel = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
            self.guide_panel.get_style_context().add_class("mdevim-guide-panel")
            self.guide_panel.set_border_width(8)
            self.guide_panel.set_no_show_all(True)

            guide_hdr_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
            self.guide_hdr_lbl = Gtk.Label(label="", xalign=0)
            self.guide_hdr_lbl.set_ellipsize(Pango.EllipsizeMode.END)
            self.guide_hdr_lbl.set_width_chars(1)
            self.guide_hdr_lbl.get_style_context().add_class("mdevim-guide-title")
            guide_close_btn = Gtk.Button(label="CLOSE")
            guide_close_btn.set_can_focus(False)
            guide_close_btn.get_style_context().add_class("mdevim-try-btn")
            guide_close_btn.connect("clicked", lambda *_: self.guide_toggle.set_active(False))
            guide_hdr_row.pack_start(self.guide_hdr_lbl, True, True, 0)
            guide_hdr_row.pack_end(guide_close_btn, False, False, 0)
            self.guide_panel.pack_start(guide_hdr_row, False, False, 0)

            self.guide_cards_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
            self.guide_cards_box.set_homogeneous(True)
            self.guide_panel.pack_start(self.guide_cards_box, False, False, 0)
            root.pack_start(self.guide_panel, False, False, 0)

            self.select_category(self._active_category)

            self.banner = Gtk.Label(label="", xalign=0)
            self.banner.set_line_wrap(True)
            self.banner.get_style_context().add_class("m1-status-warn")
            self.banner.set_no_show_all(True)
            self.banner.set_margin_start(12)
            self.banner.set_margin_end(12)
            self.banner.set_margin_top(6)
            root.pack_start(self.banner, False, False, 0)

            self.editor_container = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
            root.pack_start(self.editor_container, True, True, 0)

            self.add(root)
            self._launch_editor(self._current_file)

        def select_category(self, category_id: str) -> None:
            self._active_category = category_id
            for cid, btn in self._tab_buttons.items():
                ctx = btn.get_style_context()
                if cid == category_id:
                    ctx.add_class("m1-tab-btn-active")
                else:
                    ctx.remove_class("m1-tab-btn-active")

            for ch in self.actions_box.get_children():
                self.actions_box.remove(ch)
            self._action_buttons.clear()

            actions = next((acts for cid, _t, acts in MDEVIM_CATEGORIES if cid == category_id), [])
            for label, shortcut, seq in actions:
                btn = Gtk.Button(label=format_action_button_label(label, shortcut, self._show_keys))
                btn.set_can_focus(False)
                btn.set_tooltip_text(f"{label} ({shortcut})")
                btn.get_style_context().add_class("mdevim-action-btn")
                btn.connect("clicked", lambda _b, s=seq: self.send_vim_keys(s))
                self.actions_box.pack_start(btn, False, False, 0)
                self._action_buttons.append((btn, label, shortcut))
            self.actions_box.show_all()
            self._refresh_guide()

        def _refresh_guide(self) -> None:
            cat_title = next((t for cid, t, _a in MDEVIM_CATEGORIES if cid == self._active_category), self._active_category.upper())
            self.guide_hdr_lbl.set_text(f"{cat_title} — 3 MOST CONFUSING COMMANDS (TAP TRY IT TO SEND TO VIM)")
            for ch in self.guide_cards_box.get_children():
                self.guide_cards_box.remove(ch)
            for label, shortcut, seq, explanation in get_guide_for_category(self._active_category):
                card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
                card.get_style_context().add_class("mdevim-guide-card")
                top = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
                t_lbl = Gtk.Label(label=f"{label}  [{shortcut}]", xalign=0)
                t_lbl.set_ellipsize(Pango.EllipsizeMode.END)
                t_lbl.set_width_chars(1)
                t_lbl.get_style_context().add_class("mdevim-guide-title")
                try_btn = Gtk.Button(label="TRY IT")
                try_btn.set_can_focus(False)
                try_btn.get_style_context().add_class("mdevim-try-btn")
                try_btn.connect("clicked", lambda _b, s=seq: self.send_vim_keys(s))
                top.pack_start(t_lbl, True, True, 0)
                top.pack_end(try_btn, False, False, 0)
                body = Gtk.Label(label=explanation, xalign=0)
                body.set_line_wrap(True)
                body.set_line_wrap_mode(Pango.WrapMode.WORD_CHAR)
                body.set_width_chars(1)
                body.set_max_width_chars(1)
                body.get_style_context().add_class("mdevim-guide-body")
                card.pack_start(top, False, False, 0)
                card.pack_start(body, False, False, 0)
                self.guide_cards_box.pack_start(card, True, True, 0)
            self.guide_cards_box.show_all()
            if self._guide_open:
                self.guide_panel.show()
            else:
                self.guide_panel.hide()

        def _on_guide_toggled(self, toggle) -> None:
            self._guide_open = bool(toggle.get_active())
            self._refresh_guide()
            if self.term is not None:
                self.term.grab_focus()

        def _on_show_keys_toggled(self, toggle) -> None:
            self._show_keys = bool(toggle.get_active())
            toggle.set_label("KEYS: ON" if self._show_keys else "SHOW KEYS")
            for btn, label, shortcut in self._appbar_buttons:
                btn.set_label(format_action_button_label(label, shortcut, self._show_keys))
            for btn, label, shortcut in self._action_buttons:
                btn.set_label(format_action_button_label(label, shortcut, self._show_keys))
            if self.term is not None:
                self.term.grab_focus()

        def _subtitle_text(self) -> str:
            if self._current_file:
                return f"Material Design 1 Vim • {os.path.basename(self._current_file)}"
            return "Material Design 1 Vim • Untitled"

        def _update_title(self) -> None:
            if self._current_file:
                self.set_title(f"MDEvim — {os.path.basename(self._current_file)}")
            else:
                self.set_title("MDEvim")

        def show_banner(self, text: str, kind: str = "m1-status-warn") -> None:
            ctx = self.banner.get_style_context()
            for cls in ("m1-status-error", "m1-status-ok", "m1-status-warn"):
                ctx.remove_class(cls)
            if not text:
                self.banner.hide()
                return
            ctx.add_class(kind)
            self.banner.set_text(text)
            self.banner.show()

        def _on_destroy(self, _win) -> None:
            self._destroyed = True
            self._stop_vim()
            Gtk.main_quit()

        def _stop_vim(self) -> None:
            if self._vim_pid and self._vim_pid > 0:
                try:
                    os.kill(self._vim_pid, signal.SIGHUP)
                except OSError:
                    pass
                self._vim_pid = None

        def send_vim_keys(self, seq: str) -> None:
            if self.term is None:
                return
            data = seq.encode("utf-8")
            if hasattr(self.term, "feed_child"):
                try:
                    self.term.feed_child(data)
                except TypeError:
                    self.term.feed_child(seq, len(seq))
            self.term.grab_focus()

        def _on_key_press(self, _win, event) -> bool:
            if self.term is None:
                return False
            state = event.state & (Gdk.ModifierType.CONTROL_MASK | Gdk.ModifierType.SHIFT_MASK)
            has_ctrl = bool(state & Gdk.ModifierType.CONTROL_MASK)
            has_shift = bool(state & Gdk.ModifierType.SHIFT_MASK)
            key = (Gdk.keyval_name(event.keyval) or "").lower()
            if has_ctrl and has_shift and key == "c":
                if hasattr(self.term, "copy_clipboard_format") and hasattr(Vte, "Format"):
                    self.term.copy_clipboard_format(Vte.Format.TEXT)
                else:
                    self.term.copy_clipboard()
                return True
            if has_ctrl and has_shift and key == "v":
                self.term.paste_clipboard()
                return True
            return False

        def _clear_editor(self) -> None:
            for ch in self.editor_container.get_children():
                self.editor_container.remove(ch)
            self.term = None

        def _launch_editor(self, file_path: Optional[str]) -> None:
            self._stop_vim()
            self._clear_editor()
            self._current_file = os.path.abspath(file_path) if file_path else None
            self._update_title()

            if not HAS_VTE or Vte is None:
                self.show_banner(
                    "vte291 is not installed; MDEvim requires VTE 2.91 to embed Vim.",
                    "m1-status-error",
                )
                return
            if not command_exists("vim"):
                self.show_banner(
                    "vim is not installed. Re-run ./install.sh or install Vim with your package manager.",
                    "m1-status-error",
                )
                return

            self.show_banner("")
            term = Vte.Terminal()
            bg = Gdk.RGBA()
            bg.parse("#263238")
            fg = Gdk.RGBA()
            fg.parse("#ECEFF1")
            cursor = Gdk.RGBA()
            cursor.parse("#69F0AE")
            palette = []
            for hex_c in (
                "#212121", "#F44336", "#4CAF50", "#FFC107",
                "#42A5F5", "#FF4081", "#00BCD4", "#ECEFF1",
                "#616161", "#FF8A80", "#69F0AE", "#FFE57F",
                "#8C9EFF", "#FF80AB", "#84FFFF", "#FFFFFF",
            ):
                c = Gdk.RGBA()
                c.parse(hex_c)
                palette.append(c)
            term.set_colors(fg, bg, palette)
            term.set_color_cursor(cursor)
            term.set_scrollback_lines(10000)

            def _on_button_press(_widget, event):
                if event.type == Gdk.EventType.BUTTON_PRESS and event.button == 3:
                    menu = Gtk.Menu()
                    for label, cb in (
                        ("Copy  (Ctrl+Shift+C)", lambda *_: term.copy_clipboard_format(Vte.Format.TEXT) if hasattr(term, "copy_clipboard_format") else term.copy_clipboard()),
                        ("Paste (Ctrl+Shift+V)", lambda *_: term.paste_clipboard()),
                        ("Save  (:w)", lambda *_: self.save_file()),
                    ):
                        item = Gtk.MenuItem(label=label)
                        item.connect("activate", cb)
                        menu.append(item)
                    menu.show_all()
                    menu.popup_at_pointer(event)
                    return True
                return False

            term.connect("button-press-event", _on_button_press)

            scroll = Gtk.ScrolledWindow()
            scroll.add(term)
            self.editor_container.pack_start(scroll, True, True, 0)
            self.editor_container.show_all()
            self.term = term

            argv = build_vim_argv(self._current_file, self._rc_path, "vim")
            cwd = os.path.dirname(self._current_file) if self._current_file else os.path.expanduser("~")

            def _on_spawn(_term, pid, err):
                if self._destroyed:
                    return
                if err is not None:
                    self.show_banner(f"Failed to start Vim: {err.message}", "m1-status-error")
                elif pid and pid > 0:
                    self._vim_pid = pid

            term.spawn_async(
                Vte.PtyFlags.DEFAULT,
                cwd,
                argv,
                None,
                GLib.SpawnFlags.SEARCH_PATH,
                None,
                None,
                -1,
                None,
                _on_spawn,
            )
            term.grab_focus()

        def _md1_path_picker(
            self,
            title: str,
            mode: str = "save",  # "save" | "open" | "folder"
            initial_dir: Optional[str] = None,
            initial_name: str = "",
            cmd_prefix: str = ":w",
            parent: Optional[Gtk.Window] = None,
        ) -> Optional[str]:
            """Short-term pure Material Design 1 Green directory/file picker."""
            dlg = Gtk.Dialog(title=title, transient_for=parent or self, flags=0)
            dlg.set_default_size(520, 440)
            dlg.set_size_request(340, 320)
            area = dlg.get_content_area()
            area.set_spacing(0)
            area.set_border_width(0)

            cur_dir = [
                initial_dir
                if initial_dir and os.path.isdir(initial_dir)
                else (os.path.dirname(self._current_file) if self._current_file else os.path.expanduser("~"))
            ]
            show_hidden = [False]
            result_path: List[Optional[str]] = [None]

            # MD1 Green header bar showing live Vim command preview
            hdr = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
            hdr.get_style_context().add_class("m1-appbar-green")
            hdr.set_border_width(10)
            t_lbl = Gtk.Label(label=title, xalign=0)
            t_lbl.get_style_context().add_class("m1-title")
            t_lbl.override_color(Gtk.StateFlags.NORMAL, Gdk.RGBA(1, 1, 1, 1))
            cmd_lbl = Gtk.Label(label=f"{cmd_prefix} {cur_dir[0]}", xalign=0)
            cmd_lbl.set_ellipsize(Pango.EllipsizeMode.START)
            cmd_lbl.set_width_chars(1)
            cmd_lbl.override_color(Gtk.StateFlags.NORMAL, Gdk.RGBA(0.90, 0.96, 0.91, 1))
            hdr.pack_start(t_lbl, False, False, 0)
            hdr.pack_start(cmd_lbl, False, False, 0)
            area.pack_start(hdr, False, False, 0)

            # Navigation row: UP button + path + hidden toggle
            nav = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
            nav.get_style_context().add_class("mdevim-action-strip")
            nav.set_border_width(6)
            up_btn = Gtk.Button(label="▲ UP")
            up_btn.set_can_focus(False)
            up_btn.get_style_context().add_class("mdevim-action-btn")
            path_lbl = Gtk.Label(label=cur_dir[0], xalign=0)
            path_lbl.set_ellipsize(Pango.EllipsizeMode.START)
            path_lbl.set_width_chars(1)
            path_lbl.override_color(Gtk.StateFlags.NORMAL, Gdk.RGBA(1, 1, 1, 1))
            hid_btn = Gtk.ToggleButton(label=".*")
            hid_btn.set_can_focus(False)
            hid_btn.set_tooltip_text("Show hidden files and folders")
            hid_btn.get_style_context().add_class("mdevim-keys-toggle")
            nav.pack_start(up_btn, False, False, 0)
            nav.pack_start(path_lbl, True, True, 0)
            nav.pack_end(hid_btn, False, False, 0)
            area.pack_start(nav, False, False, 0)

            # Directory listing inside vertical-only ScrolledWindow
            scroll = Gtk.ScrolledWindow()
            scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
            listbox = Gtk.ListBox()
            listbox.set_selection_mode(Gtk.SelectionMode.SINGLE)
            scroll.add(listbox)
            area.pack_start(scroll, True, True, 0)

            # Bottom filename & action bar
            footer = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
            footer.set_border_width(10)
            footer.get_style_context().add_class("m1-card")
            name_e = Gtk.Entry()
            name_e.set_placeholder_text("filename.txt")
            name_e.set_text(initial_name)
            name_e.get_style_context().add_class("m1-entry")
            if mode != "folder":
                footer.pack_start(name_e, False, False, 0)

            btn_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
            cancel_b = Gtk.Button(label="CANCEL")
            cancel_b.get_style_context().add_class("m1-btn-flat")
            ok_label = "SELECT FOLDER" if mode == "folder" else ("OPEN" if mode == "open" else "SAVE")
            ok_b = Gtk.Button(label=ok_label)
            ok_b.get_style_context().add_class("mdevim-try-btn")
            btn_row.pack_end(ok_b, False, False, 0)
            btn_row.pack_end(cancel_b, False, False, 0)
            footer.pack_start(btn_row, False, False, 0)
            area.pack_start(footer, False, False, 0)

            def _update_preview(*_):
                nm = name_e.get_text().strip()
                if mode == "folder" or not nm:
                    cmd_lbl.set_text(f"{cmd_prefix} {cur_dir[0]}")
                else:
                    full = os.path.join(cur_dir[0], nm)
                    cmd_lbl.set_text(f"{cmd_prefix} {escape_vim_path(full)}")

            def _populate():
                for ch in listbox.get_children():
                    listbox.remove(ch)
                path_lbl.set_text(cur_dir[0])
                _update_preview()
                try:
                    entries = sorted(os.scandir(cur_dir[0]), key=lambda e: (not e.is_dir(), e.name.lower()))
                except OSError:
                    entries = []
                for e in entries:
                    if not show_hidden[0] and e.name.startswith("."):
                        continue
                    is_d = e.is_dir()
                    if mode == "folder" and not is_d:
                        continue
                    row = Gtk.ListBoxRow()
                    row._mde_name = e.name  # type: ignore[attr-defined]
                    row._mde_is_dir = is_d  # type: ignore[attr-defined]
                    hb = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
                    hb.set_border_width(6)
                    icon = "📁" if is_d else "📄"
                    lbl = Gtk.Label(label=f"{icon}  {e.name}", xalign=0)
                    lbl.set_ellipsize(Pango.EllipsizeMode.END)
                    lbl.set_width_chars(1)
                    hb.pack_start(lbl, True, True, 0)
                    row.add(hb)
                    listbox.add(row)
                listbox.show_all()

            def _on_row_activated(_lb, row):
                if row is None:
                    return
                nm = getattr(row, "_mde_name", "")
                is_d = getattr(row, "_mde_is_dir", False)
                full = os.path.join(cur_dir[0], nm)
                if is_d:
                    cur_dir[0] = full
                    _populate()
                elif mode != "folder":
                    name_e.set_text(nm)
                    _update_preview()
                    if mode == "open":
                        result_path[0] = full
                        dlg.response(Gtk.ResponseType.OK)

            def _go_up(_b):
                parent_d = os.path.dirname(cur_dir[0])
                if parent_d and parent_d != cur_dir[0]:
                    cur_dir[0] = parent_d
                    _populate()

            def _toggle_hid(tb):
                show_hidden[0] = bool(tb.get_active())
                _populate()

            def _accept(*_):
                if mode == "folder":
                    result_path[0] = cur_dir[0]
                    dlg.response(Gtk.ResponseType.OK)
                    return
                raw = name_e.get_text().strip()
                if not raw:
                    return
                result_path[0] = os.path.abspath(raw) if os.path.isabs(raw) else os.path.join(cur_dir[0], raw)
                dlg.response(Gtk.ResponseType.OK)

            up_btn.connect("clicked", _go_up)
            hid_btn.connect("toggled", _toggle_hid)
            listbox.connect("row-activated", _on_row_activated)
            name_e.connect("changed", _update_preview)
            name_e.connect("activate", _accept)
            ok_b.connect("clicked", _accept)
            cancel_b.connect("clicked", lambda *_: dlg.response(Gtk.ResponseType.CANCEL))

            _populate()
            dlg.show_all()
            resp = dlg.run()
            dlg.destroy()
            return result_path[0] if resp == Gtk.ResponseType.OK else None

        def new_file(self) -> None:
            self._current_file = None
            self._update_title()
            self.send_vim_keys("\x1b:enew\r")
            self.show_banner("Opened new buffer (:enew).", "m1-status-ok")

        def name_document_dialog(self) -> None:
            cur_dir = os.path.dirname(self._current_file) if self._current_file else os.path.expanduser("~")
            cur_name = os.path.basename(self._current_file) if self._current_file else ""
            target = self._md1_path_picker(
                title="Name Document (:file)",
                mode="save",
                initial_dir=cur_dir,
                initial_name=cur_name,
                cmd_prefix=":file",
            )
            if target:
                self._current_file = target
                self._update_title()
                self.send_vim_keys(build_vim_name_command(target))
                self.show_banner(
                    f"Named buffer: {os.path.basename(target)} — :w and :wq are ready.",
                    "m1-status-ok",
                )

        def save_file(self) -> None:
            if self._current_file:
                self.send_vim_keys("\x1b:w\r")
            else:
                self.save_as_dialog()

        def open_dialog(self) -> None:
            cur_dir = os.path.dirname(self._current_file) if self._current_file else os.path.expanduser("~")
            target = self._md1_path_picker(
                title="Open File (:e)",
                mode="open",
                initial_dir=cur_dir,
                initial_name="",
                cmd_prefix=":e",
            )
            if target:
                self._current_file = os.path.abspath(target)
                self._update_title()
                self.send_vim_keys(build_vim_open_command(self._current_file))

        def save_as_dialog(self) -> None:
            cur_dir = os.path.dirname(self._current_file) if self._current_file else os.path.expanduser("~")
            cur_name = os.path.basename(self._current_file) if self._current_file else ""
            target = self._md1_path_picker(
                title="Save As (:w /directory)",
                mode="save",
                initial_dir=cur_dir,
                initial_name=cur_name,
                cmd_prefix=":w",
            )
            if target:
                self._current_file = os.path.abspath(target)
                self._update_title()
                self.send_vim_keys(build_vim_write_command(self._current_file))
                self.show_banner(f"Saved via :w to {self._current_file}", "m1-status-ok")

    apply_material1_theme()
    try:
        provider = Gtk.CssProvider()
        provider.load_from_data(mdevim_css)
        screen = Gdk.Screen.get_default()
        if screen is not None:
            Gtk.StyleContext.add_provider_for_screen(
                screen, provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION + 1
            )
    except Exception:
        pass
    win = MDEvimWindow(initial_file)
    attach_ripples_recursive(win)
    win.show_all()
    Gtk.main()


if __name__ == "__main__":
    main()
