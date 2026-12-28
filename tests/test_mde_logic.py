"""Headless unit and static-config tests for MDE 1.0."""

from __future__ import annotations

import importlib.util
import json
import os
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
APPS = ROOT / "apps"


def _load_module(name: str, filename: str):
    spec = importlib.util.spec_from_file_location(name, APPS / filename)
    mod = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    spec.loader.exec_module(mod)
    return mod


ui = _load_module("material1_ui", "material1_ui.py")
launcher = _load_module("mde_launcher", "material1-launcher.py")
recents = _load_module("mde_recents", "material1-recents.py")
settings = _load_module("mde_settings", "material1-settings.py")
discover = _load_module("mde_discover", "material1-discover.py")
mdeconnect = _load_module("mde_connect", "material1-mdeconnect.py")
terminal = _load_module("mde_terminal", "material1-konsole.py")
mdevim = _load_module("mde_mdevim", "material1-mdevim.py")
postinstall = _load_module("mde_postinstall", "material1-postinstall.py")


class TestThemeAndUI(unittest.TestCase):
    def test_all_schemes_generate_css(self):
        self.assertEqual(
            set(ui.SCHEMES.keys()),
            {"Classic Blue", "Red", "Amber", "Light Blue", "Purple"},
        )
        for name, vals in ui.SCHEMES.items():
            css = ui.build_css(name).decode("utf-8")
            self.assertIn(vals["primary"], css)
            self.assertIn(vals["accent"], css)
            self.assertIn(".m1-status-error", css)
            self.assertIn(".m1-appbar-amber", css)

    def test_scheme_save_and_load_atomic(self):
        with tempfile.TemporaryDirectory() as td:
            sf = os.path.join(td, "scheme.json")
            ui.save_scheme_name("Amber", sf)
            self.assertEqual(ui.load_scheme_name(sf), "Amber")
            Path(sf).write_text("{invalid json", encoding="utf-8")
            self.assertEqual(ui.load_scheme_name(sf), ui.DEFAULT_SCHEME)
            with self.assertRaises(ValueError):
                ui.save_scheme_name("NonExistent", sf)

    def test_pid_matching_current_process(self):
        self.assertTrue(ui.is_pid_matching(os.getpid(), "python"))
        self.assertFalse(ui.is_pid_matching(-1, "python"))
        self.assertFalse(ui.is_pid_matching(os.getpid(), "definitely_not_this_process_xyz"))


    def test_install_help_and_optional_flags(self):
        import subprocess
        res = subprocess.run(["bash", str(ROOT / "install.sh"), "--help"], capture_output=True, text=True, check=True)
        self.assertIn("--with-optional", res.stdout)
        self.assertIn("--without-optional", res.stdout)
        self.assertIn("--with-kdeconnect", res.stdout)
        self.assertIn("--no-kdeconnect", res.stdout)


class TestLauncherLogic(unittest.TestCase):
    def test_categorize_app(self):
        self.assertEqual(launcher.categorize_app("material1-settings.desktop", "Settings", "Settings;"), "Material DE")
        self.assertEqual(launcher.categorize_app("custom.desktop", "MDE Connect", "Network;"), "Material DE")
        self.assertEqual(launcher.categorize_app("org.kde.dolphin.desktop", "Dolphin", "System;"), "KDE Apps")
        self.assertEqual(launcher.categorize_app("okularApplication_pdf.desktop", "Okular", "Graphics;"), "KDE Apps")
        self.assertEqual(launcher.categorize_app("systemsettings.desktop", "System Settings", "Qt;KDE;Settings;"), "KDE Apps")
        self.assertEqual(launcher.categorize_app("kcalc.desktop", "KCalc", "Utility;"), "KDE Apps")
        self.assertEqual(launcher.categorize_app("material1-konsole.desktop", "MDE Terminal", "System;"), "Material DE")
        self.assertEqual(launcher.categorize_app("material1-mdevim.desktop", "MDEvim", "Utility;TextEditor;"), "Material DE")
        self.assertEqual(launcher.categorize_app("firefox.desktop", "Firefox", "Network;WebBrowser;"), "Internet & Media")
        self.assertEqual(launcher.categorize_app("htop.desktop", "Htop", "System;"), "System")
        self.assertEqual(launcher.categorize_app("libreoffice.desktop", "Writer", "Office;"), "Other")

    def test_dedup_apps(self):
        items = [
            {"id": "material1-settings.desktop", "name": "Settings"},
            {"id": "MATERIAL1-SETTINGS.desktop", "name": "Settings Dup"},
            {"id": "firefox.desktop", "name": "Firefox"},
        ]
        res = launcher.dedup_apps(items)
        self.assertEqual(len(res), 2)
        self.assertEqual(res[0]["name"], "Settings")


class TestRecentsLogic(unittest.TestCase):
    def test_shell_filtering_and_parse(self):
        raw = "\n".join([
            "material1-recents: Recent Apps",
            "material1-launcher: App Drawer",
            "waybar: waybar",
            "firefox: Mozilla Firefox — Fedora",
            "org.kde.kate: notes.txt: draft",
        ])
        wins = recents.parse_toplevel_list(raw)
        self.assertEqual(
            wins,
            [
                ("firefox", "Mozilla Firefox — Fedora"),
                ("org.kde.kate", "notes.txt: draft"),
            ],
        )

    def test_unique_snapshot_keys(self):
        wins = [
            ("firefox", "Tab 1"),
            ("firefox", "Tab 2"),
            ("firefox", "Tab 1"),
        ]
        keyed = recents.assign_window_keys(wins)
        keys = [k for _, _, k in keyed]
        self.assertEqual(len(keys), len(set(keys)))

    def test_mru_history_and_prune(self):
        prev = [("a", "1"), ("b", "2"), ("c", "3")]
        open_wins = [("a", "1"), ("c", "3"), ("d", "4")]
        updated = recents.update_mru_history(prev, open_wins, active_win=("c", "3"))
        self.assertEqual(updated, [("c", "3"), ("a", "1"), ("d", "4")])

        with tempfile.TemporaryDirectory() as td:
            for k in ("keep1", "stale1", "stale2"):
                Path(td, f"{k}.png").write_bytes(b"png")
            removed = recents.prune_stale_snapshots(td, {"keep1"})
            self.assertEqual(removed, 2)
            self.assertEqual(os.listdir(td), ["keep1.png"])


class TestSettingsLogic(unittest.TestCase):
    def test_nmcli_escaped_colons(self):
        self.assertEqual(
            settings.parse_nmcli_terse_line(r"My\:WiFi\\5G:78:WPA2"),
            ["My:WiFi\\5G", "78", "WPA2"],
        )

    def test_parse_wifi_list_dedup_strongest(self):
        raw = "\n".join([
            "HomeNet:42:WPA2",
            "HomeNet:88:WPA2",
            ":99:Open",
            r"Cafe\:Guest:65:",
        ])
        nets = settings.parse_wifi_list(raw)
        self.assertEqual(nets, [("HomeNet", 88, "WPA2"), ("Cafe:Guest", 65, "Open")])

    def test_parse_volume_percent(self):
        self.assertEqual(settings.parse_volume_percent("Volume: front-left: 42598 /  65% / -11.20 dB"), 65)
        self.assertIsNone(settings.parse_volume_percent("no volume"))


class TestDiscoverLogic(unittest.TestCase):
    def test_parse_dnf_updates(self):
        raw = "\n".join([
            "firefox.x86_64   130.0-1.fc41   updates",
            "vim-enhanced.x86_64   9.1-2.fc41   updates",
            "",
            "Obsoleting Packages",
            "oldpkg.x86_64   1.0-1.fc41   updates",
        ])
        updates = discover.parse_dnf_updates(raw)
        self.assertEqual(len(updates), 2)
        self.assertEqual(updates[0][0], "firefox.x86_64")

    def test_parse_dnf_search(self):
        raw = "\n".join([
            "=== Name Exactly Matched: htop ===",
            "htop.x86_64 : Interactive process viewer",
            "htop-debuginfo.x86_64 : Debug info for htop",
            "Matched fields: summary",
        ])
        results = discover.parse_dnf_search(raw)
        self.assertEqual(results[0], ("htop.x86_64", "htop", "Interactive process viewer"))
        self.assertEqual(results[1], ("htop-debuginfo.x86_64", "htop-debuginfo", "Debug info for htop"))

    def test_parse_rpm_installed(self):
        raw = "zlib\t1.3.1-1.fc41\nbash\t5.2.32-1.fc41\n"
        self.assertEqual(
            discover.parse_rpm_installed(raw),
            [("bash", "5.2.32-1.fc41"), ("zlib", "1.3.1-1.fc41")],
        )

    def test_discover_detect_distro_family(self):
        cases = {
            'ID=fedora\n': "fedora",
            'ID=ubuntu\nID_LIKE=debian\n': "ubuntu",
            'ID=linuxmint\nID_LIKE="ubuntu debian"\n': "mint",
            'ID=debian\n': "debian",
            'ID=arch\n': "arch",
            'ID=manjaro\nID_LIKE=arch\n': "arch",
            'ID=gentoo\n': "gentoo",
            'ID=void\n': "void",
            'ID=nixos\n': "nixos",
            'ID=lfs\n': "lfs",
        }
        for content, expected in cases.items():
            with tempfile.NamedTemporaryFile("w", encoding="utf-8", delete=False) as tf:
                tf.write(content)
                tmp_path = tf.name
            try:
                self.assertEqual(discover.detect_distro_family(tmp_path), expected)
            finally:
                os.unlink(tmp_path)

    def test_parse_apt_search_and_updates(self):
        raw_search = "htop - interactive processes viewer\nvim - Vi IMproved - enhanced vi editor\n"
        res = discover.parse_apt_search(raw_search)
        self.assertEqual(res[0], ("htop", "htop", "interactive processes viewer"))
        self.assertEqual(res[1], ("vim", "vim", "Vi IMproved - enhanced vi editor"))

        raw_upd = "Listing... Done\nfirefox/stable 130.0-1 amd64 [upgradable from: 129.0-1]\n"
        upd = discover.parse_apt_updates(raw_upd)
        self.assertEqual(upd, [("firefox", "130.0-1 amd64 [upgradable from: 129.0-1]")])

    def test_parse_pacman_search_installed_updates(self):
        raw_search = (
            "extra/htop 3.3.0-2 [installed]\n"
            "    Interactive process viewer\n"
            "core/bash 5.2.032-1\n"
            "    The GNU Bourne Again shell\n"
        )
        res = discover.parse_pacman_search(raw_search)
        self.assertEqual(res[0], ("extra/htop", "htop", "3.3.0-2 [installed] — Interactive process viewer"))
        self.assertEqual(res[1], ("core/bash", "bash", "5.2.032-1 — The GNU Bourne Again shell"))

        inst = discover.parse_pacman_installed("zlib 1:1.3.1-2\nbash 5.2.032-1\n")
        self.assertEqual(inst, [("bash", "5.2.032-1"), ("zlib", "1:1.3.1-2")])

        upd = discover.parse_pacman_updates("firefox 129.0-1 -> 130.0-1\n")
        self.assertEqual(upd, [("firefox", "129.0-1 -> 130.0-1")])

    def test_parse_gentoo_search_and_installed(self):
        raw_search = (
            "*  sys-process/htop\n"
            "      Latest version available: 3.3.0\n"
            "      Description: Interactive process viewer\n"
            "*  app-editors/vim\n"
            "      Latest version available: 9.1.0\n"
            "      Description: Vim, an improved vi-style text editor\n"
        )
        res = discover.parse_gentoo_search(raw_search)
        self.assertEqual(res[0], ("sys-process/htop", "sys-process/htop", "3.3.0 — Interactive process viewer"))
        self.assertEqual(res[1], ("app-editors/vim", "app-editors/vim", "9.1.0 — Vim, an improved vi-style text editor"))

        inst = discover.parse_gentoo_installed("sys-libs/zlib-1.3.1\napp-shells/bash-5.2_p32\n")
        self.assertEqual(inst, [("app-shells/bash", "5.2_p32"), ("sys-libs/zlib", "1.3.1")])

    def test_parse_xbps_search_and_installed(self):
        raw_search = (
            "[-] htop-3.3.0_1 Interactive process viewer\n"
            "[*] bash-5.2.32_1 GNU Bourne Again Shell\n"
        )
        res = discover.parse_xbps_search(raw_search)
        self.assertEqual(res[0], ("htop-3.3.0_1", "htop", "Interactive process viewer"))
        self.assertEqual(res[1], ("bash-5.2.32_1", "bash", "GNU Bourne Again Shell"))

        inst = discover.parse_xbps_installed("ii zlib-1.3.1_1 compression library\nii bash-5.2.32_1 shell\n")
        self.assertEqual(inst, [("bash", "5.2.32_1"), ("zlib", "1.3.1_1")])


class TestMDEConnectLogic(unittest.TestCase):
    def test_dbus_helpers(self):
        self.assertEqual(mdeconnect.parse_dbus_device_ids("(['dev1', 'dev2'],)"), ["dev1", "dev2"])
        self.assertEqual(mdeconnect.parse_dbus_string("(<'Pixel 7'>,)"), "Pixel 7")
        self.assertTrue(mdeconnect.parse_dbus_bool("(<true>,)"))
        self.assertFalse(mdeconnect.parse_dbus_bool("(<false>,)"))
        self.assertEqual(mdeconnect.parse_battery_charge("(<84>,)"), 84)
        self.assertIsNone(mdeconnect.parse_battery_charge("(-1,)"))

    def test_parse_conversations_dbus(self):
        raw = "([('Hey, on my way!', [('+15551234567',)]), ('See you at 6', [('+15559876543',)])],)"
        threads = mdeconnect.parse_conversations_dbus(raw)
        self.assertEqual(len(threads), 2)
        self.assertEqual(threads[0]["address"], "+15551234567")
        self.assertEqual(threads[0]["preview"], "Hey, on my way!")
        self.assertEqual(threads[1]["address"], "+15559876543")


    def test_parse_conversations_dbus_real_gvariant(self):
        # Mirrors real kdeconnectd gdbus output: double-quoted body with URL/apostrophes + nested address tuple
        raw = (
            '([<(1, "Download the AT&T ActiveArmor app. Visit activearmor.att.com/activateadvanced or go to your app store to download.", '
            '[("28878",)], 1700000000000, 1, 1, 42, 99, -1)>, '
            '<(1, "Hey it\'s Alex — on my way!", [("+15551234567",)], 1700000001000, 1, 1, 43, 100, -1)>],)'
        )
        threads = mdeconnect.parse_conversations_dbus(raw)
        self.assertEqual(len(threads), 2)
        self.assertEqual(threads[0]["address"], "28878")
        self.assertIn("AT&T ActiveArmor", threads[0]["preview"])
        self.assertNotIn("[(", threads[0]["preview"])
        self.assertEqual(threads[1]["address"], "+15551234567")
        self.assertEqual(threads[1]["preview"], "Hey it's Alex — on my way!")

    def test_parse_devices_cli(self):
        raw = "\n".join([
            "- Pixel 7: abc123 (paired and reachable)",
            "- Tablet: def456 (paired)",
            "- Guest Phone: ghi789 (reachable)",
        ])
        devs = mdeconnect.parse_devices_cli(raw)
        self.assertEqual(len(devs), 3)
        self.assertTrue(devs[0]["paired"] and devs[0]["reachable"])
        self.assertTrue(devs[1]["paired"] and not devs[1]["reachable"])
        self.assertTrue(not devs[2]["paired"] and devs[2]["reachable"])


class TestConfigsAndDesktopEntries(unittest.TestCase):
    def test_json_configs_valid(self):
        for rel in (
            "config/waybar/config-top.jsonc",
            "config/waybar/config-bottom.jsonc",
            "config/swaync/config.json",
        ):
            data = json.loads((ROOT / rel).read_text(encoding="utf-8"))
            self.assertIsInstance(data, dict)


    def test_gdk3_pinned_before_import(self):
        for py in sorted(APPS.glob("*.py")):
            src = py.read_text(encoding="utf-8")
            if "from gi.repository import" in src and "Gdk" in src:
                # set_app_identity() in material1_ui.py pins Gdk and Gtk 3.0.
                pins = [src.find(p) for p in ('gi.require_version("Gdk", "3.0")', "    set_app_identity(")]
                first_import = src.index("from gi.repository import")
                self.assertTrue(
                    any(0 <= pin < first_import for pin in pins),
                    f"{py.name} must pin Gdk 3.0 before importing gi.repository.Gdk",
                )
        ui_src = (APPS / "material1_ui.py").read_text(encoding="utf-8")
        body = ui_src[ui_src.index("def set_app_identity("):]
        self.assertLess(body.index('gi.require_version("Gdk", "3.0")'), body.index("from gi.repository import"))

    def test_xml_and_svgs_valid(self):
        ET.parse(ROOT / "config/labwc/rc.xml")
        ET.parse(ROOT / "assets/material1-wallpaper.svg")
        for svg in (ROOT / "assets/icons").glob("*.svg"):
            ET.parse(svg)

    def test_wayland_session_file_valid(self):
        sf = ROOT / "wayland-sessions/material-de.desktop"
        self.assertTrue(sf.is_file())
        txt = sf.read_text(encoding="utf-8")
        self.assertIn("[Desktop Entry]", txt)
        self.assertIn("Type=Application", txt)
        self.assertIn("Name=Material DE (MDE)", txt)
        self.assertIn("Exec=labwc", txt)
        self.assertIn("DesktopNames=", txt)

    def test_desktop_entries_valid(self):
        desktop_files = sorted((ROOT / "desktop").glob("*.desktop"))
        self.assertEqual(len(desktop_files), 7)
        for df in desktop_files:
            txt = df.read_text(encoding="utf-8")
            self.assertIn("[Desktop Entry]", txt)
            self.assertIn("Type=Application", txt)
            self.assertIn("Name=", txt)
            self.assertIn("Exec=", txt)
            self.assertIn("Icon=__HOME__/.local/share/icons/material1/", txt)
            self.assertIn("StartupWMClass=", txt)
            icon_line = [ln for ln in txt.splitlines() if ln.startswith("Icon=")][0]
            svg_name = icon_line.split("/")[-1]
            self.assertTrue((ROOT / "assets/icons" / svg_name).is_file(), f"Missing icon {svg_name}")




class TestInstallDistroDetection(unittest.TestCase):
    def _detect(self, content: str) -> str:
        import subprocess
        with tempfile.NamedTemporaryFile("w", encoding="utf-8", delete=False) as tf:
            tf.write(content)
            tmp_path = tf.name
        try:
            env = dict(os.environ)
            env["MDE_OS_RELEASE"] = tmp_path
            res = subprocess.run(
                ["bash", str(ROOT / "install.sh"), "--detect-only"],
                capture_output=True,
                text=True,
                env=env,
                check=True,
            )
            return res.stdout.strip()
        finally:
            os.unlink(tmp_path)

    def test_detects_all_requested_distros(self):
        cases = {
            'ID=fedora\n': "fedora",
            'ID=nobara\nID_LIKE=fedora\n': "fedora",
            'ID=ubuntu\nID_LIKE=debian\n': "ubuntu",
            'ID=pop\nID_LIKE="ubuntu debian"\n': "ubuntu",
            'ID=linuxmint\nID_LIKE="ubuntu debian"\n': "mint",
            'ID=debian\n': "debian",
            'ID=arch\n': "arch",
            'ID=endeavouros\nID_LIKE=arch\n': "arch",
            'ID=manjaro\nID_LIKE=arch\n': "arch",
            'ID=gentoo\n': "gentoo",
            'ID=void\n': "void",
            'ID=nixos\n': "nixos",
            'ID=lfs\n': "lfs",
                    'ID=opensuse-tumbleweed\n': "opensuse",
            'ID=opensuse-leap\n': "opensuse",
            'ID=alpine\n': "alpine",
            'ID=postmarketos\nID_LIKE=alpine\n': "alpine",
            'ID=solus\n': "solus",
            'ID=bazzite\nID_LIKE=fedora\n': "fedora",
            'ID=rocky\nID_LIKE="rhel centos fedora"\n': "fedora",
            'ID=devuan\nID_LIKE=debian\n': "debian",
            'ID=artix\nID_LIKE=arch\n': "arch",
            'ID=steamos\nID_LIKE=arch\n': "arch",
            'ID=freebsd\n': "freebsd",
}
        for content, expected in cases.items():
            with self.subTest(expected=expected, content=content):
                self.assertEqual(self._detect(content), expected)


class TestTerminalLogic(unittest.TestCase):
    def test_next_shell_index_reuses_closed_numbers(self):
        self.assertEqual(terminal.next_shell_index([]), 1)
        self.assertEqual(terminal.next_shell_index([1]), 2)
        self.assertEqual(terminal.next_shell_index([1, 2]), 3)
        self.assertEqual(terminal.next_shell_index([2]), 1)
        self.assertEqual(terminal.next_shell_index([1, 3]), 2)


    def test_konsole_shortcuts(self):
        self.assertEqual(terminal.classify_terminal_shortcut("C", True, True), "copy")
        self.assertEqual(terminal.classify_terminal_shortcut("V", True, True), "paste")
        self.assertEqual(terminal.classify_terminal_shortcut("T", True, True), "new_tab")
        self.assertEqual(terminal.classify_terminal_shortcut("W", True, True), "close_tab")
        self.assertEqual(terminal.classify_terminal_shortcut("Insert", True, False), "copy")
        self.assertEqual(terminal.classify_terminal_shortcut("Insert", False, True), "paste")
        self.assertIsNone(terminal.classify_terminal_shortcut("c", True, False))



class TestMDEvimLogic(unittest.TestCase):

    def test_mdevim_categories_and_show_keys(self):
        cat_ids = [cid for cid, _title, _acts in mdevim.MDEVIM_CATEGORIES]
        self.assertGreaterEqual(len(cat_ids), 5)
        self.assertIn("modes", cat_ids)
        self.assertIn("edit", cat_ids)
        self.assertIn("nav", cat_ids)
        for _cid, title, acts in mdevim.MDEVIM_CATEGORIES:
            self.assertTrue(title)
            self.assertGreater(len(acts), 0)
            for label, shortcut, seq in acts:
                self.assertTrue(label and shortcut and seq)
        self.assertEqual(mdevim.format_action_button_label("UNDO", "u", False), "UNDO")
        self.assertEqual(mdevim.format_action_button_label("UNDO", "u", True), "UNDO  [u]")
        self.assertEqual(mdevim.format_action_button_label("REDO", "Ctrl+r", True), "REDO  [Ctrl+r]")

    def test_volume_capped_at_100(self):
        wb = json.loads((ROOT / "config/waybar/config-top.jsonc").read_text(encoding="utf-8"))
        self.assertEqual(wb["pulseaudio"].get("max-volume"), 100)
        rc = (ROOT / "config/labwc/rc.xml").read_text(encoding="utf-8")
        self.assertIn("XF86AudioRaiseVolume", rc)
        self.assertIn("material1-volume.py up", rc)
        helper = (APPS / "material1-volume.py").read_text(encoding="utf-8")
        self.assertIn('"-l", "1.0"', helper)
        self.assertIn("min(current + STEP, 100)", helper)
        st = (APPS / "material1-settings.py").read_text(encoding="utf-8")
        self.assertIn("max(0, min(100,", st)


    def test_mdevim_interactive_guide_coverage(self):
        for cid, _title, acts in mdevim.MDEVIM_CATEGORIES:
            entries = mdevim.get_guide_for_category(cid)
            self.assertEqual(len(entries), 3, f"{cid} must have exactly 3 guide entries")
            valid_shortcuts = {sc for _lbl, sc, _seq in acts}
            for label, shortcut, seq, explanation in entries:
                self.assertTrue(label and shortcut and seq and explanation)
                self.assertIn(shortcut, valid_shortcuts, f"{cid}: {shortcut} missing from category actions")


    def test_mdevim_appbar_shortcuts_and_filechooser_css(self):
        labels = [lbl for lbl, _sc in mdevim.MDEVIM_APPBAR_ACTIONS]
        self.assertEqual(labels, ["NEW", "OPEN", "NAME", "SAVE", "SAVE AS"])
        self.assertEqual([sc for _l, sc in mdevim.MDEVIM_APPBAR_ACTIONS], [":enew", ":e", ":f", ":w", ":w /dir"])
        self.assertEqual(mdevim.build_vim_name_command("/tmp/my note.txt"), "\x1b:file /tmp/my\\ note.txt\r")
        self.assertEqual(mdevim.build_vim_write_command("/tmp/my note.txt"), "\x1b:w /tmp/my\\ note.txt\r")
        self.assertEqual(mdevim.build_vim_open_command("/tmp/my note.txt"), "\x1b:e /tmp/my\\ note.txt\r")
        for lbl, sc in mdevim.MDEVIM_APPBAR_ACTIONS:
            self.assertEqual(mdevim.format_action_button_label(lbl, sc, True), f"{lbl}  [{sc}]")
        css = ui.build_css("classic").decode("utf-8")
        self.assertIn("filechooserdialog headerbar", css)
        self.assertIn("placessidebar row:selected", css)

    def test_mdevim_rc_and_argv(self):
        rc = mdevim.build_mdevim_rc()
        self.assertIn("set number", rc)
        self.assertIn("set mouse=a", rc)
        self.assertIn("#263238", rc)
        self.assertEqual(
            mdevim.build_vim_argv("/tmp/notes.txt", "/tmp/mdevim.vim"),
            ["vim", "-u", "/tmp/mdevim.vim", "--", "/tmp/notes.txt"],
        )
        self.assertEqual(mdevim.build_vim_argv(None, "/tmp/mdevim.vim"), ["vim", "-u", "/tmp/mdevim.vim"])


if __name__ == "__main__":
    unittest.main()


class TestPostInstallerLogic(unittest.TestCase):
    def test_state_roundtrip_and_autostart_disable_file(self):
        with tempfile.TemporaryDirectory() as td:
            sp = Path(td) / "material1-postinstall.json"
            ep = Path(td) / "material1-autostart-disabled"
            st = {
                "disabled_bg_procs": ["kdeconnectd", "nm-applet"],
                "disabled_other_de": ["kde-baloo", "gnome-software"],
                "completed": True,
            }
            postinstall.save_postinstall_state(st, path=sp, disabled_env_path=ep)
            loaded = postinstall.load_postinstall_state(path=sp)
            self.assertEqual(loaded, st)
            self.assertEqual(ep.read_text(encoding="utf-8").splitlines(), ["kdeconnectd", "nm-applet"])

    def test_xdg_autostart_override_reversible(self):
        with tempfile.TemporaryDirectory() as td:
            ud = Path(td) / "autostart"
            postinstall.set_xdg_autostart_enabled("baloo_file.desktop", False, user_dir=ud)
            ov = ud / "baloo_file.desktop"
            self.assertTrue(ov.is_file())
            self.assertIn("Hidden=true", ov.read_text(encoding="utf-8"))
            self.assertIn("X-MDE-Override=true", ov.read_text(encoding="utf-8"))
            postinstall.set_xdg_autostart_enabled("baloo_file.desktop", True, user_dir=ud)
            self.assertFalse(ov.exists())

    def test_mde_suite_always_kept_and_pkg_commands(self):
        titles = [a["title"] for a in postinstall.MDE_SUITE_APPS]
        for expected in ("App Drawer", "Recent Apps", "Settings", "Discover", "MDE Terminal", "MDEvim", "Files", "MDE Connect"):
            self.assertIn(expected, titles)
        self.assertEqual(postinstall.build_pkg_command("fedora", "mpv", "install"), ["dnf", "install", "-y", "mpv"])
        self.assertEqual(postinstall.build_pkg_command("fedora", "mpv", "remove"), ["dnf", "remove", "-y", "mpv"])
        self.assertEqual(postinstall.build_pkg_command("debian", "mpv", "install"), ["apt-get", "install", "-y", "mpv"])
        self.assertEqual(postinstall.build_pkg_command("arch", "mpv", "remove"), ["pacman", "-R", "--noconfirm", "mpv"])
        self.assertEqual(postinstall.build_pkg_command("void", "mpv", "install"), ["xbps-install", "-Sy", "mpv"])
        self.assertEqual(postinstall.build_pkg_command("gentoo", "media-video/mpv", "install"), ["emerge", "media-video/mpv"])


class TestMDEgearsLogic(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.mdegears = _load_module("material1_mdegears", "material1-mdegears.py")

    def test_five_material_palettes(self):
        self.assertEqual(sorted(self.mdegears.GEAR_PALETTES.keys()), ["1", "2", "3", "4", "5"])
        for key in ("1", "2", "3", "4", "5"):
            pal = self.mdegears.get_palette(key)
            self.assertEqual(len(pal["gears"]), 3)
            self.assertEqual(len(pal["shadows"]), 3)
            for c in (pal["bg"], pal["accent"], *pal["gears"], *pal["shadows"]):
                r, g, b = self.mdegears.hex_to_rgb(c)
                self.assertTrue(0.0 <= r <= 1.0 and 0.0 <= g <= 1.0 and 0.0 <= b <= 1.0)
        # Fallback to palette 1 for unknown keys
        self.assertEqual(self.mdegears.get_palette("9")["name"], self.mdegears.GEAR_PALETTES["1"]["name"])

    def test_gear_geometry_and_angles(self):
        import math
        pts = self.mdegears.gear_tooth_polygon(teeth=10, pitch_radius=40.0, tooth_depth=14.0, angle_offset=0.0)
        self.assertEqual(len(pts), 50)
        a1, a2, a3 = self.mdegears.compute_gear_angles(10.0)
        self.assertAlmostEqual(a1, math.radians(10.0))
        self.assertLess(a2, 0.0)
        self.assertLess(a3, 0.0)

    def test_terminal_only_no_desktop_entry(self):
        desktop_dir = ROOT / "desktop"
        for f in desktop_dir.glob("*.desktop"):
            self.assertNotIn("mdegears", f.name.lower())
            self.assertNotIn("mdegears", f.read_text(encoding="utf-8").lower())


class TestMD1MotionAndRipples(unittest.TestCase):
    def test_cubic_bezier_fast_out_slow_in(self):
        self.assertEqual(ui.cubic_bezier_ease(0.0), 0.0)
        self.assertEqual(ui.cubic_bezier_ease(1.0), 1.0)
        # fast_out_slow_in accelerates quickly and settles smoothly
        mid = ui.cubic_bezier_ease(0.5, *ui.MD1_FAST_OUT_SLOW_IN)
        self.assertGreater(mid, 0.7)
        self.assertLess(mid, 0.95)
        self.assertGreater(ui.cubic_bezier_ease(0.75), ui.cubic_bezier_ease(0.25))

    def test_compute_ripple_state_geometry_and_fade(self):
        start = ui.compute_ripple_state(10.0, 20.0, 200.0, 60.0, expand_progress=0.0, fade_progress=0.0, base_alpha=0.26)
        end = ui.compute_ripple_state(10.0, 20.0, 200.0, 60.0, expand_progress=1.0, fade_progress=0.0, base_alpha=0.26)
        faded = ui.compute_ripple_state(10.0, 20.0, 200.0, 60.0, expand_progress=1.0, fade_progress=1.0, base_alpha=0.26)
        self.assertAlmostEqual(start["cx"], 10.0, places=2)
        self.assertAlmostEqual(start["cy"], 20.0, places=2)
        self.assertAlmostEqual(end["cx"], 100.0, places=2)
        self.assertAlmostEqual(end["cy"], 30.0, places=2)
        self.assertGreater(end["r"], start["r"])
        self.assertAlmostEqual(end["alpha"], 0.26, places=4)
        self.assertAlmostEqual(faded["alpha"], 0.0, places=4)

    def test_css_includes_md1_transitions_and_elevation(self):
        css = ui.build_css("Classic Blue").decode("utf-8")
        self.assertIn("cubic-bezier(0.4, 0.0, 0.2, 1.0)", css)
        self.assertIn("transition:", css)
        self.assertIn("box-shadow: 0 6px 10px 0 rgba(0, 0, 0, 0.14)", css)
        self.assertIn("box-shadow: 0 12px 17px 2px rgba(0, 0, 0, 0.14)", css)


class TestRecentsCloseAndDisplayModes(unittest.TestCase):
    def test_build_close_cmd_safety(self):
        self.assertIsNone(recents.build_close_cmd("", ""))
        self.assertIsNone(recents.build_close_cmd("waybar", "waybar"))
        self.assertIsNone(recents.build_close_cmd("material1-recents", "Recent apps"))
        self.assertEqual(
            recents.build_close_cmd("firefox", ""),
            ["wlrctl", "toplevel", "close", "app_id:firefox"],
        )
        self.assertEqual(
            recents.build_close_cmd("firefox", "Mozilla Firefox"),
            ["wlrctl", "toplevel", "close", "app_id:firefox", "title:Mozilla Firefox"],
        )

    def test_display_extend_and_duplicate_commands(self):
        sample = """eDP-1 "Built-in" (enabled)
  Enabled: yes
  Modes:
    1920x1080 px, 60.000000 Hz (current)
    1280x720 px, 60.000000 Hz
  Position: 0,0
HDMI-A-1 "External" (enabled)
  Enabled: yes
  Modes:
    2560x1440 px, 60.000000 Hz (current)
    1920x1080 px, 60.000000 Hz
    1280x720 px, 60.000000 Hz
  Position: 1920,0
"""
        outs = settings.parse_wlr_randr_outputs(sample)
        self.assertEqual(len(outs), 2)
        self.assertEqual(settings.choose_mirror_resolution(outs), (1920, 1080))
        dup_cmd = settings.build_display_mode_cmd(outs, "duplicate")
        self.assertEqual(
            dup_cmd,
            [
                "wlr-randr",
                "--output", "eDP-1", "--on", "--pos", "0,0", "--mode", "1920x1080",
                "--output", "HDMI-A-1", "--on", "--pos", "0,0", "--mode", "1920x1080",
            ],
        )
        ext_cmd = settings.build_display_mode_cmd(outs, "extend")
        self.assertEqual(
            ext_cmd,
            [
                "wlr-randr",
                "--output", "eDP-1", "--on", "--pos", "0,0", "--mode", "1920x1080",
                "--output", "HDMI-A-1", "--on", "--pos", "1920,0", "--mode", "2560x1440",
            ],
        )
        self.assertIsNone(settings.build_display_mode_cmd(outs[:1], "duplicate"))

    def test_settings_prefs_kde_optional_default_off(self):
        with tempfile.TemporaryDirectory() as td:
            p = str(Path(td) / "settings.json")
            self.assertFalse(settings.load_settings_prefs(p)["show_kde_advanced"])
            settings.save_settings_prefs({"show_kde_advanced": True}, p)
            self.assertTrue(settings.load_settings_prefs(p)["show_kde_advanced"])


class TestMDEfetchLogic(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.mdefetch = _load_module("material1_mdefetch", "material1-mdefetch.py")

    def test_ordered_terminal_tabs(self):
        self.assertEqual(terminal.ordered_tab_titles(0), [])
        self.assertEqual(terminal.ordered_tab_titles(3), ["Shell 1", "Shell 2", "Shell 3"])

    def test_all_distro_themes_have_valid_svg_logos(self):
        logo_dir = ROOT / "assets" / "distro-logos"
        self.assertEqual(len(self.mdefetch.DISTRO_THEMES), 13)
        self.assertIn("visnux", self.mdefetch.DISTRO_THEMES)
        self.assertNotIn("generic", self.mdefetch.DISTRO_THEMES)
        self.assertFalse((logo_dir / "generic.svg").exists())
        for key, theme in self.mdefetch.DISTRO_THEMES.items():
            svg_path = logo_dir / theme["logo"]
            self.assertTrue(svg_path.is_file(), f"Missing logo for {key}: {svg_path}")
            ET.parse(svg_path)
            self.assertTrue(theme["primary"].startswith("#"))
            self.assertTrue(theme["accent"].startswith("#"))

    def test_detect_distro_and_text_fetch(self):
        with tempfile.NamedTemporaryFile("w", encoding="utf-8", delete=False) as tf:
            tf.write('ID=arch\nPRETTY_NAME="Arch Linux"\n')
            tmp = tf.name
        try:
            self.assertEqual(self.mdefetch.detect_distro_key(tmp), "arch")
            with tempfile.NamedTemporaryFile("w", delete=False) as tf2:
                tf2.write('ID=freebsd\nNAME="FreeBSD"\n')
                tmp2 = tf2.name
            try:
                self.assertEqual(self.mdefetch.detect_distro_key(tmp2), "freebsd")
            finally:
                os.unlink(tmp2)
        finally:
            os.unlink(tmp)
        specs = self.mdefetch.collect_system_specs(distro_override="fedora")
        self.assertEqual(specs["distro_key"], "fedora")
        txt = self.mdefetch.format_text_fetch(specs, color=False)
        self.assertIn("OS", txt)
        self.assertIn("Memory", txt)
        self.assertIn("Fedora", txt)

    def test_mdefetch_terminal_only_no_desktop_entry(self):
        for f in (ROOT / "desktop").glob("*.desktop"):
            self.assertNotIn("mdefetch", f.name.lower())
            self.assertNotIn("mdefetch", f.read_text(encoding="utf-8").lower())


class TestFreeBSDPort(unittest.TestCase):
    def test_discover_freebsd_parsers(self):
        disc = _load_module("mde_discover_freebsd", "material1-discover.py")
        srch = disc.parse_freebsd_search("labwc-0.20.3 Wayland window-stacking compositor\nwaybar-0.16.0 Status bar\n")
        self.assertEqual(srch[0], ("labwc", "0.20.3", "Wayland window-stacking compositor"))
        self.assertEqual(srch[1], ("waybar", "0.16.0", "Status bar"))
        inst = disc.parse_freebsd_installed("labwc-0.20.3\nwaybar-0.16.0\n")
        self.assertEqual(inst, [("labwc", "0.20.3"), ("waybar", "0.16.0")])
        with tempfile.NamedTemporaryFile("w", delete=False) as tf:
            tf.write('ID=freebsd\nNAME="FreeBSD"\n')
            tmp = tf.name
        try:
            self.assertEqual(disc.detect_distro_family(tmp), "freebsd")
        finally:
            os.unlink(tmp)

    def test_is_pid_matching_fallback_safe(self):
        ui = _load_module("mde_ui_bsd", "material1_ui.py")
        self.assertFalse(ui.is_pid_matching(-1, "python"))
        self.assertFalse(ui.is_pid_matching(99999999, "material1-launcher.py"))
