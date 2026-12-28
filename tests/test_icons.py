"""Headless tests for icon lookup, Wayland app IDs and the bundled symbol font."""

from __future__ import annotations

import importlib.util
import json
import re
import struct
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
APPS = ROOT / "apps"
FONT = ROOT / "assets/fonts/MDESymbols-Regular.ttf"


def _load_module(name: str, filename: str):
    spec = importlib.util.spec_from_file_location(name, APPS / filename)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


ui = _load_module("mde_icons_ui", "material1_ui.py")
recents = _load_module("mde_icons_recents", "material1-recents.py")


def font_codepoints(path: Path) -> set:
    """Read the codepoints of a TrueType font's format 12 cmap subtable."""
    data = path.read_bytes()
    for i in range(struct.unpack_from(">H", data, 4)[0]):
        tag, _sum, cmap, _len = struct.unpack_from(">4sIII", data, 12 + 16 * i)
        if tag == b"cmap":
            break
    else:
        raise AssertionError("font has no cmap table")
    found = set()
    for i in range(struct.unpack_from(">H", data, cmap + 2)[0]):
        _pid, _eid, off = struct.unpack_from(">HHI", data, cmap + 4 + 8 * i)
        sub = cmap + off
        if struct.unpack_from(">H", data, sub)[0] != 12:
            continue
        for g in range(struct.unpack_from(">I", data, sub + 12)[0]):
            start, end, _gid = struct.unpack_from(">III", data, sub + 16 + 12 * g)
            found.update(range(start, end + 1))
    return found


class TestIconNames(unittest.TestCase):
    def test_first_available_name_wins(self):
        self.assertEqual(ui.pick_icon_name(["smartphone"], {"phone", "smartphone"}.__contains__), "smartphone")
        self.assertEqual(ui.pick_icon_name(["smartphone"], {"phone"}.__contains__), "phone")

    def test_unknown_name_uses_generic_or_nothing(self):
        names = ["no-such-app", ui.GENERIC_ICON]
        self.assertEqual(ui.pick_icon_name(names, {ui.GENERIC_ICON}.__contains__), ui.GENERIC_ICON)
        self.assertIsNone(ui.pick_icon_name(names, lambda _n: False))

    def test_paths_and_extensions_are_stripped(self):
        self.assertEqual(ui.icon_name_candidates(["/opt/foo/foo.svg", "bar.PNG", "", "org.foo.App"]), ["foo", "bar", "org.foo.App"])


class TestAppIds(unittest.TestCase):
    ENTRIES = [
        ("material1-dolphin.desktop", "material1-dolphin"),
        ("org.kde.dolphin.desktop", ""),
        ("code-oss.desktop", "Code"),
        ("org.gnome.Nautilus.desktop", ""),
    ]

    def match(self, app_id):
        idx = recents.match_desktop_entry(app_id, self.ENTRIES)
        return None if idx is None else self.ENTRIES[idx][0]

    def test_matching(self):
        self.assertEqual(self.match("material1-dolphin.py"), "material1-dolphin.desktop")
        self.assertEqual(self.match("dolphin"), "org.kde.dolphin.desktop")
        self.assertEqual(self.match("org.gnome.Nautilus"), "org.gnome.Nautilus.desktop")
        self.assertEqual(self.match("code"), "code-oss.desktop")

    def test_substrings_do_not_match(self):
        for app_id in ("", "org", "mat", "oss", "phin"):
            self.assertIsNone(self.match(app_id), app_id)

    def test_every_desktop_entry_has_a_matching_app_id(self):
        for desktop in (ROOT / "desktop").glob("*.desktop"):
            text = desktop.read_text(encoding="utf-8")
            script = re.search(r"^Exec=.*/(material1-\w+\.py)", text, re.M).group(1)
            self.assertIn(f'set_app_identity("{desktop.stem}")', (APPS / script).read_text(encoding="utf-8"))
            self.assertIn(f"StartupWMClass={desktop.stem}\n", text)

    def test_every_gtk_window_app_sets_its_app_id(self):
        for app in APPS.glob("material1-*.py"):
            text = app.read_text(encoding="utf-8")
            if "Gtk.main()" in text:
                self.assertIn(f'set_app_identity("{app.stem}")', text)


class TestBarSymbols(unittest.TestCase):
    CONFIGS = ("waybar/config-top.jsonc", "waybar/config-bottom.jsonc", "swaync/config.json")
    STYLES = ("waybar/style-top.css", "waybar/style-bottom.css", "swaync/style.css")

    def test_font_covers_every_private_use_glyph(self):
        used = set()
        for cfg in self.CONFIGS:
            text = (ROOT / "config" / cfg).read_text(encoding="utf-8")
            used |= {ord(c) for c in text if 0xE000 <= ord(c) <= 0xF8FF or ord(c) >= 0xF0000}
        self.assertTrue(used)
        self.assertEqual(sorted(hex(c) for c in used - font_codepoints(FONT)), [])

    def test_styles_use_font_and_licence_is_bundled(self):
        for css in self.STYLES:
            self.assertIn('"MDE Symbols"', (ROOT / "config" / css).read_text(encoding="utf-8"))
        licence = (FONT.parent / "LICENSE-MDESymbols.txt").read_text(encoding="utf-8")
        self.assertIn("Apache License", licence)
        self.assertIn("MIT License", licence)

    def test_waybar_has_no_unknown_window_module(self):
        cfg = json.loads((ROOT / "config/waybar/config-top.jsonc").read_text(encoding="utf-8"))
        self.assertNotIn("wlr/window", cfg["modules-left"])
        self.assertIn("wlr/taskbar", cfg["modules-left"])


if __name__ == "__main__":
    unittest.main()
