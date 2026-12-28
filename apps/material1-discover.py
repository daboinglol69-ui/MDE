#!/usr/bin/env python3
"""Material Design 1 Software Center (Discover) — Multi-Distro Edition.

Auto-detects the host Linux distribution via /etc/os-release and queries only
that distro's native package manager (DNF/RPM, APT/DPKG, Pacman, Portage/emerge,
or XBPS) without ever calling another distro's tools.
"""

from __future__ import annotations

import os
import re
import subprocess
import sys
import threading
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


def detect_distro_family(os_release_path: Optional[str] = None) -> str:
    """Detect distro family from /etc/os-release (matches install.sh rules)."""
    target = os_release_path or os.environ.get("MDE_OS_RELEASE") or "/etc/os-release"
    dist_id = ""
    id_like = ""
    try:
        with open(target, "r", encoding="utf-8") as f:
            for line in f:
                s = line.strip()
                if s.startswith("ID=") and not dist_id:
                    dist_id = s.split("=", 1)[1].strip().strip('"').lower()
                elif s.startswith("ID_LIKE=") and not id_like:
                    id_like = s.split("=", 1)[1].strip().strip('"').lower()
    except OSError:
        pass

    padded = f" {dist_id} {id_like} "
    if " nixos " in padded:
        return "nixos"
    if any(k in padded for k in (" fedora ", " nobara ", " ultramarine ")):
        return "fedora"
    if any(k in padded for k in (" linuxmint ", " lmde ")):
        return "mint"
    if any(k in padded for k in (" ubuntu ", " pop ", " elementary ", " zorin ")):
        return "ubuntu"
    if any(k in padded for k in (" debian ", " kali ")):
        return "debian"
    if any(k in padded for k in (" arch ", " endeavouros ", " manjaro ", " cachyos ", " garuda ", " arcolinux ")):
        return "arch"
    if " gentoo " in padded:
        return "gentoo"
    if " freebsd " in padded:
        return "freebsd"
    if " void " in padded:
        return "void"
    if " lfs " in padded:
        return "lfs"

    if command_exists("dnf"):
        return "fedora"
    if command_exists("apt-get"):
        return "debian"
    if command_exists("pacman"):
        return "arch"
    if command_exists("xbps-install"):
        return "void"
    if command_exists("emerge"):
        return "gentoo"
    if command_exists("pkg"):
        return "freebsd"
    return "unknown"


# --- Distro-specific pure-Python parsers ---

def parse_freebsd_search(raw: str, limit: int = 40) -> List[Tuple[str, str, str]]:
    """Parse `pkg search -Q comment` lines."""
    out: List[Tuple[str, str, str]] = []
    for ln in raw.splitlines():
        s = ln.strip()
        if not s or " " not in s:
            continue
        pkg_ver, desc = s.split(None, 1)
        if "-" in pkg_ver:
            name, ver = pkg_ver.rsplit("-", 1)
        else:
            name, ver = pkg_ver, ""
        out.append((name, ver, desc.strip()))
        if len(out) >= limit:
            break
    return out


def parse_freebsd_installed(raw: str, limit: int = 120) -> List[Tuple[str, str]]:
    """Parse `pkg info -q` lines (`name-version`)."""
    out: List[Tuple[str, str]] = []
    for ln in raw.splitlines():
        s = ln.strip()
        if not s:
            continue
        if "-" in s:
            name, ver = s.rsplit("-", 1)
        else:
            name, ver = s, ""
        out.append((name, ver))
        if len(out) >= limit:
            break
    return out


def parse_dnf_updates(raw: str) -> List[Tuple[str, str]]:
    updates: List[Tuple[str, str]] = []
    for line in (raw or "").splitlines():
        s = line.strip()
        if not s:
            continue
        low = s.lower()
        if low.startswith(("obsoleting packages", "last metadata", "updating and loading")):
            break
        parts = s.split()
        if len(parts) < 2 or parts[0].startswith(("=", "-")):
            continue
        updates.append((parts[0], " ".join(parts[1:])))
    return updates


def parse_dnf_search(raw: str, limit: int = 40) -> List[Tuple[str, str, str]]:
    results: List[Tuple[str, str, str]] = []
    seen = set()
    for line in (raw or "").splitlines():
        s = line.strip()
        if not s or s.startswith(("=", "-", "Matched fields:", "No matches")):
            continue
        if ":" not in s:
            continue
        left, desc = s.split(":", 1)
        left = left.strip()
        desc = desc.strip()
        if not left or " " in left:
            continue
        install_name = re.sub(r"\.(x86_64|aarch64|noarch|i686|armv7hl|s390x|ppc64le)$", "", left)
        if not install_name or install_name in seen:
            continue
        seen.add(install_name)
        results.append((left, install_name, desc))
        if len(results) >= limit:
            break
    return results


def parse_rpm_installed(raw: str, limit: int = 120) -> List[Tuple[str, str]]:
    items: List[Tuple[str, str]] = []
    for line in (raw or "").splitlines():
        s = line.strip()
        if not s:
            continue
        parts = s.split("\t", 1)
        name = parts[0].strip()
        ver = parts[1].strip() if len(parts) > 1 else ""
        if name:
            items.append((name, ver))
    items.sort(key=lambda x: x[0].lower())
    return items[:limit]


def parse_apt_search(raw: str, limit: int = 40) -> List[Tuple[str, str, str]]:
    """Parse `apt-cache search` lines: `pkg-name - short description`."""
    results: List[Tuple[str, str, str]] = []
    seen = set()
    for line in (raw or "").splitlines():
        s = line.strip()
        if not s or " - " not in s:
            continue
        pkg, desc = s.split(" - ", 1)
        pkg = pkg.strip()
        if not pkg or " " in pkg or pkg in seen:
            continue
        seen.add(pkg)
        results.append((pkg, pkg, desc.strip()))
        if len(results) >= limit:
            break
    return results


def parse_apt_updates(raw: str) -> List[Tuple[str, str]]:
    """Parse `apt list --upgradable` lines."""
    updates: List[Tuple[str, str]] = []
    for line in (raw or "").splitlines():
        s = line.strip()
        if not s or s.lower().startswith("listing"):
            continue
        if "/" in s:
            pkg = s.split("/", 1)[0].strip()
            detail = s.split(" ", 1)[1].strip() if " " in s else ""
            if pkg:
                updates.append((pkg, detail))
    return updates


def parse_pacman_search(raw: str, limit: int = 40) -> List[Tuple[str, str, str]]:
    """Parse `pacman -Ss` two-line pairs (`repo/pkg ver`, indented description)."""
    results: List[Tuple[str, str, str]] = []
    lines = (raw or "").splitlines()
    i = 0
    while i < len(lines) and len(results) < limit:
        hdr = lines[i].strip()
        if hdr and not lines[i].startswith((" ", "\t")) and "/" in hdr:
            repo_pkg = hdr.split()[0]
            ver_part = " ".join(hdr.split()[1:])
            pkg_name = repo_pkg.split("/", 1)[1] if "/" in repo_pkg else repo_pkg
            desc = ""
            if i + 1 < len(lines) and lines[i + 1].startswith((" ", "\t")):
                desc = lines[i + 1].strip()
                i += 1
            if ver_part:
                desc = f"{ver_part} — {desc}" if desc else ver_part
            results.append((repo_pkg, pkg_name, desc))
        i += 1
    return results


def parse_pacman_installed(raw: str, limit: int = 120) -> List[Tuple[str, str]]:
    items: List[Tuple[str, str]] = []
    for line in (raw or "").splitlines():
        parts = line.strip().split(None, 1)
        if parts:
            items.append((parts[0], parts[1] if len(parts) > 1 else ""))
    items.sort(key=lambda x: x[0].lower())
    return items[:limit]


def parse_pacman_updates(raw: str) -> List[Tuple[str, str]]:
    updates: List[Tuple[str, str]] = []
    for line in (raw or "").splitlines():
        s = line.strip()
        if not s:
            continue
        parts = s.split(None, 1)
        updates.append((parts[0], parts[1] if len(parts) > 1 else ""))
    return updates


def parse_gentoo_search(raw: str, limit: int = 40) -> List[Tuple[str, str, str]]:
    """Parse `emerge --search` output blocks (`*  cat/pkg` + `Description:`)."""
    results: List[Tuple[str, str, str]] = []
    cur_atom = ""
    cur_ver = ""
    cur_desc = ""

    def flush():
        if cur_atom and len(results) < limit:
            desc = cur_desc
            if cur_ver:
                desc = f"{cur_ver} — {desc}" if desc else cur_ver
            results.append((cur_atom, cur_atom, desc))

    for line in (raw or "").splitlines():
        s = line.strip()
        if s.startswith("* ") and "/" in s:
            flush()
            cur_atom = s.lstrip("* ").split()[0].strip()
            cur_ver = ""
            cur_desc = ""
        elif s.startswith("Latest version available:"):
            cur_ver = s.split(":", 1)[1].strip()
        elif s.startswith("Description:"):
            cur_desc = s.split(":", 1)[1].strip()
    flush()
    return results


def parse_gentoo_installed(raw: str, limit: int = 120) -> List[Tuple[str, str]]:
    items: List[Tuple[str, str]] = []
    for line in (raw or "").splitlines():
        s = line.strip()
        if not s:
            continue
        # qlist -Iv lines look like category/pkg-1.2.3
        m = re.match(r"^([^/]+/[^/]+?)-(\d.*)$", s)
        if m:
            items.append((m.group(1), m.group(2)))
        else:
            items.append((s, ""))
    items.sort(key=lambda x: x[0].lower())
    return items[:limit]


def parse_xbps_search(raw: str, limit: int = 40) -> List[Tuple[str, str, str]]:
    """Parse `xbps-query -Rs` lines: `[-] pkg-1.2_1 short description`."""
    results: List[Tuple[str, str, str]] = []
    for line in (raw or "").splitlines():
        s = line.strip()
        if not s:
            continue
        m = re.match(r"^\[[^\]]+\]\s+(\S+)\s+(.*)$", s)
        if not m:
            continue
        pkg_ver, desc = m.group(1), m.group(2).strip()
        pkg_name = re.sub(r"-[^-]+$", "", pkg_ver) or pkg_ver
        results.append((pkg_ver, pkg_name, desc))
        if len(results) >= limit:
            break
    return results


def parse_xbps_installed(raw: str, limit: int = 120) -> List[Tuple[str, str]]:
    items: List[Tuple[str, str]] = []
    for line in (raw or "").splitlines():
        s = line.strip()
        parts = s.split(None, 2)
        if len(parts) >= 2:
            pkg_ver = parts[1]
            pkg_name = re.sub(r"-[^-]+$", "", pkg_ver) or pkg_ver
            ver = pkg_ver[len(pkg_name) + 1:] if pkg_ver.startswith(pkg_name + "-") else ""
            items.append((pkg_name, ver))
    items.sort(key=lambda x: x[0].lower())
    return items[:limit]


BACKEND_LABELS: Dict[str, str] = {
    "fedora": "Fedora (DNF / RPM)",
    "ubuntu": "Ubuntu (APT / DPKG)",
    "mint": "Linux Mint (APT / DPKG)",
    "debian": "Debian (APT / DPKG)",
    "arch": "Arch Linux (Pacman)",
    "gentoo": "Gentoo (Portage / emerge)",
    "void": "Void Linux (XBPS)",
    "freebsd": "FreeBSD (pkg)",
    "nixos": "NixOS (Declarative)",
    "lfs": "Linux From Scratch",
    "unknown": "Unknown Distro",
}


def main() -> None:
    import gi

    gi.require_version("Gdk", "3.0")
    gi.require_version("Gtk", "3.0")
    from gi.repository import GLib, Gtk

    class MaterialDiscover(Gtk.Window):
        def __init__(self):
            super().__init__(title="Discover")
            self.set_wmclass("material1-discover", "material1-discover")
            self.set_default_size(840, 600)
            set_window_icon(self, "mde-discover.svg")
            self.distro = detect_distro_family()
            self.distro_label = BACKEND_LABELS.get(self.distro, self.distro)
            self._destroyed = False
            self._busy = False
            self._pulse_id = 0
            self.connect("destroy", self._on_destroy)

            overlay = Gtk.Overlay()
            root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
            root.get_style_context().add_class("m1-canvas")

            search_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
            self.search_entry = Gtk.Entry()
            self.search_entry.set_placeholder_text("Search packages in repos...")
            self.search_entry.get_style_context().add_class("m1-entry")
            self.search_entry.set_size_request(230, -1)
            self.search_entry.connect("activate", lambda *_: self.run_search())

            search_btn = Gtk.Button(label="SEARCH")
            search_btn.set_can_focus(False)
            search_btn.get_style_context().add_class("m1-btn-appbar")
            search_btn.connect("clicked", lambda *_: self.run_search())
            search_box.pack_start(self.search_entry, False, False, 0)
            search_box.pack_start(search_btn, False, False, 0)

            root.pack_start(
                make_appbar(
                    "Discover",
                    f"Material 1 Software Center • {self.distro_label}",
                    variant="m1-appbar-teal",
                    right_widgets=[search_box],
                ),
                False,
                False,
                0,
            )

            tab_bar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)
            tab_bar.get_style_context().add_class("m1-tabs-teal")
            self.tab_buttons = {}
            for key, label in [("updates", "UPDATES"), ("installed", "INSTALLED"), ("search", "SEARCH")]:
                btn = Gtk.Button(label=label)
                btn.set_can_focus(False)
                btn.get_style_context().add_class("m1-tab-btn")
                btn.connect("clicked", lambda _, k=key: self.switch_tab(k))
                tab_bar.pack_start(btn, False, False, 0)
                self.tab_buttons[key] = btn
            root.pack_start(tab_bar, False, False, 0)

            self.progress = Gtk.ProgressBar()
            self.progress.set_no_show_all(True)
            root.pack_start(self.progress, False, False, 0)

            self.banner = Gtk.Label(label="", xalign=0)
            self.banner.set_line_wrap(True)
            self.banner.get_style_context().add_class("m1-status-ok")
            self.banner.set_no_show_all(True)
            self.banner.set_margin_start(16)
            self.banner.set_margin_end(16)
            self.banner.set_margin_top(8)
            root.pack_start(self.banner, False, False, 0)

            self.status_lbl = Gtk.Label(label="Loading...", xalign=0)
            self.status_lbl.get_style_context().add_class("m1-sub")
            self.status_lbl.set_margin_start(16)
            self.status_lbl.set_margin_top(8)
            root.pack_start(self.status_lbl, False, False, 0)

            scroll = Gtk.ScrolledWindow()
            self.list_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
            self.list_box.set_border_width(16)
            scroll.add(self.list_box)
            root.pack_start(scroll, True, True, 0)
            overlay.add(root)

            overlay.add_overlay(make_fab("↻", "Refresh Updates", self.load_updates))
            self.add(overlay)
            self.switch_tab("updates")

        def _on_destroy(self, _win):
            self._destroyed = True
            if self._pulse_id:
                GLib.source_remove(self._pulse_id)
                self._pulse_id = 0
            Gtk.main_quit()

        def _safe_idle(self, fn):
            def wrapper():
                if self._destroyed:
                    return False
                fn()
                return False

            GLib.idle_add(wrapper)

        def set_busy(self, busy: bool):
            self._busy = busy
            if busy:
                self.progress.show()
                if not self._pulse_id:
                    def _pulse():
                        if self._destroyed or not self._busy:
                            self._pulse_id = 0
                            return False
                        self.progress.pulse()
                        return True

                    self._pulse_id = GLib.timeout_add(110, _pulse)
            else:
                if self._pulse_id:
                    GLib.source_remove(self._pulse_id)
                    self._pulse_id = 0
                self.progress.hide()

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
            for child in self.list_box.get_children():
                self.list_box.remove(child)

        def add_pkg_card(self, name: str, detail: str, btn_label=None, btn_cb=None):
            card = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
            card.get_style_context().add_class("m1-card")
            col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
            col.set_valign(Gtk.Align.CENTER)
            t = Gtk.Label(label=name, xalign=0)
            t.set_line_wrap(True)
            t.get_style_context().add_class("m1-title")
            s = Gtk.Label(label=detail, xalign=0)
            s.set_line_wrap(True)
            s.get_style_context().add_class("m1-sub")
            col.pack_start(t, False, False, 0)
            col.pack_start(s, False, False, 0)
            card.pack_start(col, True, True, 0)
            if btn_label and btn_cb:
                b = Gtk.Button(label=btn_label)
                b.set_valign(Gtk.Align.CENTER)
                b.get_style_context().add_class("m1-btn-raised")
                b.get_style_context().add_class("m1-btn-teal")
                b.connect("clicked", lambda *_: btn_cb())
                card.pack_end(b, False, False, 0)
            self.list_box.pack_start(card, False, False, 0)

        def _highlight_tab(self, key: str):
            for k, b in self.tab_buttons.items():
                ctx = b.get_style_context()
                if k == key:
                    ctx.add_class("m1-tab-btn-active")
                else:
                    ctx.remove_class("m1-tab-btn-active")

        def switch_tab(self, key: str):
            self._highlight_tab(key)
            if key == "updates":
                self.load_updates()
            elif key == "installed":
                self.load_installed()
            elif key == "search":
                q = self.search_entry.get_text().strip()
                if q:
                    self.run_search()
                else:
                    self.clear_list()
                    self.status_lbl.set_text(f"Search {self.distro_label} repositories")
                    self.add_pkg_card(
                        "Search repositories",
                        "Type a package name in the box above and click SEARCH (or press Enter).",
                    )
                    self.list_box.show_all()
                    self.search_entry.grab_focus()

        def _action_cmd(self, action: str, pkg: str = "") -> Optional[List[str]]:
            d = self.distro
            if d == "fedora":
                if action == "install":
                    return ["dnf", "install", "-y", pkg]
                if action == "remove":
                    return ["dnf", "remove", "-y", pkg]
                if action == "upgrade":
                    return ["dnf", "upgrade", "-y"]
            elif d in ("ubuntu", "mint", "debian"):
                if action == "install":
                    return ["apt-get", "install", "-y", pkg]
                if action == "remove":
                    return ["apt-get", "remove", "-y", pkg]
                if action == "upgrade":
                    return ["apt-get", "upgrade", "-y"]
            elif d == "arch":
                if action == "install":
                    return ["pacman", "-S", "--noconfirm", pkg]
                if action == "remove":
                    return ["pacman", "-R", "--noconfirm", pkg]
                if action == "upgrade":
                    return ["pacman", "-Syu", "--noconfirm"]
            elif d == "gentoo":
                if action == "install":
                    return ["emerge", "--ask=n", pkg]
                if action == "remove":
                    return ["emerge", "--unmerge", "--ask=n", pkg]
                if action == "upgrade":
                    return ["emerge", "--ask=n", "--update", "--deep", "@world"]
            elif d == "void":
                if action == "install":
                    return ["xbps-install", "-y", pkg]
                if action == "remove":
                    return ["xbps-remove", "-y", pkg]
                if action == "upgrade":
                    return ["xbps-install", "-Suy"]
            elif d == "freebsd":
                if action == "install":
                    return ["pkg", "install", "-y", pkg]
                if action == "remove":
                    return ["pkg", "delete", "-y", pkg]
                if action == "upgrade":
                    return ["pkg", "upgrade", "-y"]
            return None

        def run_pkg_action(self, label: str, action: str, pkg: str = "", on_done=None):
            if self._busy:
                self.show_banner("Another package operation is already running.", "m1-status-warn")
                return
            cmd = self._action_cmd(action, pkg)
            if not cmd:
                self.show_banner(f"Direct package actions are not automated on {self.distro_label}.", "m1-status-warn")
                return
            if not command_exists("pkexec") or not command_exists(cmd[0]):
                self.show_banner(f"pkexec and {cmd[0]} are required for package changes.", "m1-status-error")
                return
            self.set_busy(True)
            self.show_banner(f"Running: {label}...", "m1-status-warn")

            def worker():
                try:
                    res = subprocess.run(
                        ["pkexec"] + cmd,
                        capture_output=True,
                        text=True,
                        timeout=600,
                        check=False,
                    )
                    ok = res.returncode == 0
                    err = (res.stderr or res.stdout or "").strip()
                    err_line = err.splitlines()[-1] if err else f"Exit code {res.returncode}"
                except Exception as exc:
                    ok = False
                    err_line = str(exc)

                def finish():
                    self.set_busy(False)
                    if ok:
                        self.show_banner(f"{label} completed successfully.", "m1-status-ok")
                        if on_done:
                            on_done()
                    else:
                        self.show_banner(f"{label} failed: {err_line}", "m1-status-error")

                self._safe_idle(finish)

            threading.Thread(target=worker, daemon=True).start()

        def load_updates(self):
            d = self.distro
            if d in ("nixos", "lfs", "unknown"):
                self.clear_list()
                self.status_lbl.set_text(self.distro_label)
                msg = (
                    "Update NixOS declaratively with: sudo nixos-rebuild switch --upgrade"
                    if d == "nixos"
                    else "Packages are managed from source on LFS."
                    if d == "lfs"
                    else "Could not detect a supported package manager."
                )
                self.add_pkg_card(self.distro_label, msg)
                self.list_box.show_all()
                return

            self.clear_list()
            self.status_lbl.set_text(f"Checking {self.distro_label} for updates...")
            self.set_busy(True)

            def worker():
                updates: List[Tuple[str, str]] = []
                err = ""
                ok = True
                if d == "fedora":
                    if not command_exists("dnf"):
                        ok, err = False, "dnf is not installed."
                    else:
                        rc, out, e = run_cmd(["dnf", "check-update", "-q"], timeout=45.0)
                        if rc in (0, 100):
                            updates = parse_dnf_updates(out)
                        else:
                            ok, err = False, e or f"dnf exited with code {rc}"
                elif d in ("ubuntu", "mint", "debian"):
                    if not command_exists("apt"):
                        ok, err = False, "apt is not installed."
                    else:
                        rc, out, e = run_cmd(["apt", "list", "--upgradable"], timeout=30.0)
                        if rc == 0:
                            updates = parse_apt_updates(out)
                        else:
                            ok, err = False, e or f"apt exited with code {rc}"
                elif d == "arch":
                    tool = "checkupdates" if command_exists("checkupdates") else "pacman"
                    args = ["checkupdates"] if tool == "checkupdates" else ["pacman", "-Qu"]
                    if not command_exists(tool):
                        ok, err = False, "pacman is not installed."
                    else:
                        rc, out, e = run_cmd(args, timeout=30.0)
                        # pacman -Qu / checkupdates return 1 or 2 when no updates exist
                        if rc == 0:
                            updates = parse_pacman_updates(out)
                        elif rc in (1, 2) and not out:
                            updates = []
                        else:
                            ok, err = False, e or f"{tool} exited with code {rc}"
                elif d == "gentoo":
                    if not command_exists("emerge"):
                        ok, err = False, "emerge is not installed."
                    else:
                        rc, out, e = run_cmd(["emerge", "--pretend", "--update", "--deep", "@world"], timeout=60.0)
                        if rc == 0:
                            for ln in out.splitlines():
                                if "[ebuild" in ln:
                                    parts = ln.split("]", 1)
                                    updates.append((parts[1].strip() if len(parts) > 1 else ln.strip(), "Portage update"))
                        else:
                            ok, err = False, e or f"emerge exited with code {rc}"
                elif d == "void":
                    if not command_exists("xbps-install"):
                        ok, err = False, "xbps-install is not installed."
                    else:
                        rc, out, e = run_cmd(["xbps-install", "-un"], timeout=30.0)
                        if rc == 0:
                            for ln in out.splitlines():
                                toks = ln.split()
                                if toks:
                                    updates.append((toks[0], " ".join(toks[1:])))
                        else:
                            ok, err = False, e or f"xbps-install exited with code {rc}"
                elif d == "freebsd":
                    if not command_exists("pkg"):
                        ok, err = False, "pkg is not installed."
                    else:
                        rc, out, e = run_cmd(["pkg", "upgrade", "-n"], timeout=45.0)
                        if rc == 0:
                            for ln in out.splitlines():
                                s = ln.strip()
                                if " -> " in s and ":" in s:
                                    name = s.split(":", 1)[0].strip()
                                    ver = s.split(":", 1)[1].strip()
                                    updates.append((name, ver))
                        else:
                            ok, err = False, e or f"pkg exited with code {rc}"

                def ui():
                    self.set_busy(False)
                    self.clear_list()
                    if not ok:
                        self.status_lbl.set_text("Could not check updates.")
                        self.show_banner(err, "m1-status-error")
                        return
                    if not updates:
                        self.status_lbl.set_text("System is up to date.")
                        self.add_pkg_card("All packages up to date", f"No pending updates reported by {self.distro_label}.")
                    else:
                        self.status_lbl.set_text(f"{len(updates)} updates available")
                        self.add_pkg_card(
                            "System Upgrade",
                            f"Upgrade {len(updates)} package(s) via {self.distro_label}",
                            "UPDATE ALL",
                            lambda: self.run_pkg_action("System Upgrade", "upgrade", on_done=self.load_updates),
                        )
                        for pkg, detail in updates[:50]:
                            self.add_pkg_card(pkg, detail)
                    self.list_box.show_all()

                self._safe_idle(ui)

            threading.Thread(target=worker, daemon=True).start()

        def load_installed(self):
            d = self.distro
            if d in ("nixos", "lfs", "unknown"):
                self.clear_list()
                self.status_lbl.set_text(self.distro_label)
                self.add_pkg_card("Installed packages", f"Automatic listing is not supported on {self.distro_label}.")
                self.list_box.show_all()
                return

            self.clear_list()
            self.status_lbl.set_text(f"Loading installed packages ({self.distro_label})...")
            self.set_busy(True)

            def worker():
                items: List[Tuple[str, str]] = []
                ok, err = True, ""
                if d == "fedora":
                    rc, out, e = run_cmd(["rpm", "-qa", "--qf", "%{NAME}\t%{VERSION}-%{RELEASE}\n"], timeout=20.0)
                    if rc == 0:
                        items = parse_rpm_installed(out)
                    else:
                        ok, err = False, e or "rpm query failed"
                elif d in ("ubuntu", "mint", "debian"):
                    rc, out, e = run_cmd(["dpkg-query", "-W", "-f=${Package}\t${Version}\n"], timeout=20.0)
                    if rc == 0:
                        items = parse_rpm_installed(out)
                    else:
                        ok, err = False, e or "dpkg-query failed"
                elif d == "arch":
                    rc, out, e = run_cmd(["pacman", "-Q"], timeout=20.0)
                    if rc == 0:
                        items = parse_pacman_installed(out)
                    else:
                        ok, err = False, e or "pacman -Q failed"
                elif d == "gentoo":
                    if command_exists("qlist"):
                        rc, out, e = run_cmd(["qlist", "-Iv"], timeout=20.0)
                        if rc == 0:
                            items = parse_gentoo_installed(out)
                        else:
                            ok, err = False, e or "qlist failed"
                    else:
                        db = "/var/db/pkg"
                        if os.path.isdir(db):
                            found = []
                            for cat in sorted(os.listdir(db)):
                                cpath = os.path.join(db, cat)
                                if os.path.isdir(cpath):
                                    for pkg in sorted(os.listdir(cpath)):
                                        found.append(f"{cat}/{pkg}")
                            items = parse_gentoo_installed("\n".join(found))
                        else:
                            ok, err = False, "Portage package DB not found."
                elif d == "void":
                    rc, out, e = run_cmd(["xbps-query", "-l"], timeout=20.0)
                    if rc == 0:
                        items = parse_xbps_installed(out)
                    else:
                        ok, err = False, e or "xbps-query -l failed"

                elif d == "freebsd":
                    rc, out, e = run_cmd(["pkg", "info", "-q"], timeout=20.0)
                    if rc == 0:
                        items = parse_freebsd_installed(out)
                    else:
                        ok, err = False, e or "pkg info failed"

                def ui():
                    self.set_busy(False)
                    self.clear_list()
                    if not ok:
                        self.status_lbl.set_text("Could not list installed packages.")
                        self.show_banner(err, "m1-status-error")
                        return
                    self.status_lbl.set_text(f"Showing first {len(items)} installed packages")
                    for name, ver in items:
                        self.add_pkg_card(
                            name,
                            ver,
                            "REMOVE",
                            lambda n=name: self.run_pkg_action(f"Remove {n}", "remove", n, on_done=self.load_installed),
                        )
                    self.list_box.show_all()

                self._safe_idle(ui)

            threading.Thread(target=worker, daemon=True).start()

        def run_search(self):
            q = self.search_entry.get_text().strip()
            self._highlight_tab("search")
            if not q:
                self.clear_list()
                self.status_lbl.set_text(f"Search {self.distro_label} repositories")
                self.add_pkg_card("Enter a package name", "Type a keyword in the search box above and click SEARCH.")
                self.list_box.show_all()
                self.search_entry.grab_focus()
                return

            d = self.distro
            if d in ("lfs", "unknown"):
                self.show_banner(f"Repository search is not supported on {self.distro_label}.", "m1-status-warn")
                return

            self.clear_list()
            self.status_lbl.set_text(f"Searching {self.distro_label} repos for '{q}'...")
            self.set_busy(True)

            def worker():
                results: List[Tuple[str, str, str]] = []
                ok, err = True, ""
                if d == "fedora":
                    rc, out, e = run_cmd(["dnf", "search", "-q", q], timeout=45.0)
                    if rc == 0:
                        results = parse_dnf_search(out)
                    else:
                        ok, err = False, e or f"dnf search exited with code {rc}"
                elif d in ("ubuntu", "mint", "debian"):
                    rc, out, e = run_cmd(["apt-cache", "search", q], timeout=30.0)
                    if rc == 0:
                        results = parse_apt_search(out)
                    else:
                        ok, err = False, e or f"apt-cache search exited with code {rc}"
                elif d == "arch":
                    rc, out, e = run_cmd(["pacman", "-Ss", q], timeout=30.0)
                    if rc == 0:
                        results = parse_pacman_search(out)
                    elif rc == 1 and not out:
                        results = []
                    else:
                        ok, err = False, e or f"pacman -Ss exited with code {rc}"
                elif d == "gentoo":
                    rc, out, e = run_cmd(["emerge", "--search", q], timeout=45.0)
                    if rc == 0:
                        results = parse_gentoo_search(out)
                    else:
                        ok, err = False, e or f"emerge --search exited with code {rc}"
                elif d == "void":
                    rc, out, e = run_cmd(["xbps-query", "-Rs", q], timeout=30.0)
                    if rc == 0:
                        results = parse_xbps_search(out)
                    elif rc == 2 and not out:
                        results = []
                    else:
                        ok, err = False, e or f"xbps-query -Rs exited with code {rc}"
                elif d == "freebsd":
                    rc, out, e = run_cmd(["pkg", "search", "-Q", "comment", q], timeout=30.0)
                    if rc == 0:
                        results = parse_freebsd_search(out)
                    elif rc == 1 and not out:
                        results = []
                    else:
                        ok, err = False, e or f"pkg search exited with code {rc}"
                elif d == "nixos":
                    if command_exists("nix"):
                        rc, out, e = run_cmd(["nix", "search", "nixpkgs", q], timeout=45.0)
                        if rc == 0:
                            for ln in out.splitlines():
                                if ln.startswith("* "):
                                    tok = ln[2:].strip().split()[0]
                                    results.append((tok, tok, "nixpkgs attribute (add to configuration.nix)"))
                        else:
                            ok, err = False, e or "nix search failed"
                    else:
                        ok, err = False, "nix command not found."

                def ui():
                    self.set_busy(False)
                    self.clear_list()
                    if not ok:
                        self.status_lbl.set_text(f"Search failed for '{q}'.")
                        self.show_banner(err, "m1-status-error")
                        return
                    self.status_lbl.set_text(f"Found {len(results)} result(s) in {self.distro_label} repos for '{q}'")
                    for display_name, install_name, desc in results:
                        if d == "nixos":
                            self.add_pkg_card(display_name, desc)
                        else:
                            self.add_pkg_card(
                                display_name,
                                desc,
                                "INSTALL",
                                lambda n=install_name: self.run_pkg_action(f"Install {n}", "install", n),
                            )
                    if not results:
                        self.add_pkg_card("No matches found", f"No packages matched '{q}' in {self.distro_label} repositories.")
                    self.list_box.show_all()

                self._safe_idle(ui)

            threading.Thread(target=worker, daemon=True).start()

    apply_material1_theme()
    win = MaterialDiscover()
    attach_ripples_recursive(win)
    win.show_all()
    Gtk.main()


if __name__ == "__main__":
    main()
