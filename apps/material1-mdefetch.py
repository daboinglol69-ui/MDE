#!/usr/bin/env python3
"""mdefetch — Terminal-only Material Design 1 system fetch app.

Launch from MDE Terminal (or any terminal) — no .desktop entry in App Drawer:
  mdefetch                # Open MD1 fetch card window themed to your distro
  mdefetch --text         # Print colored MD1 fetch summary inside terminal
  mdefetch --distro arch  # Preview another distro's logo & MD1 color scheme
  mdefetch --headless     # Print plain-text specs without opening a GUI window
"""

from __future__ import annotations

import argparse
import os
import platform
import re
import shutil
import socket
import subprocess
import sys
import time
from pathlib import Path
from typing import Dict, List, Optional, Tuple

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
if SCRIPT_DIR not in sys.path:
    sys.path.insert(0, SCRIPT_DIR)

# Material Design 1 palettes per distro (https://materialui.co/colors)
DISTRO_THEMES: Dict[str, Dict] = {
    "fedora": {
        "label": "Fedora",
        "primary": "#1976D2",
        "primary_dark": "#1565C0",
        "accent": "#448AFF",
        "tint": "#E3F2FD",
        "subtone": "#0D47A1",
        "ansi": "34",
        "logo": "fedora.svg",
    },
    "ubuntu": {
        "label": "Ubuntu",
        "primary": "#E65100",
        "primary_dark": "#BF360C",
        "accent": "#FF6E40",
        "tint": "#FBE9E7",
        "subtone": "#D84315",
        "ansi": "33",
        "logo": "ubuntu.svg",
    },
    "mint": {
        "label": "Linux Mint",
        "primary": "#4CAF50",
        "primary_dark": "#388E3C",
        "accent": "#69F0AE",
        "tint": "#E8F5E9",
        "subtone": "#2E7D32",
        "ansi": "32",
        "logo": "mint.svg",
    },
    "debian": {
        "label": "Debian",
        "primary": "#C2185B",
        "primary_dark": "#880E4F",
        "accent": "#FF4081",
        "tint": "#FCE4EC",
        "subtone": "#AD1457",
        "ansi": "35",
        "logo": "debian.svg",
    },
    "arch": {
        "label": "Arch Linux",
        "primary": "#0288D1",
        "primary_dark": "#01579B",
        "accent": "#00BCD4",
        "tint": "#E1F5FE",
        "subtone": "#0097A7",
        "ansi": "36",
        "logo": "arch.svg",
    },
    "opensuse": {
        "label": "openSUSE",
        "primary": "#689F38",
        "primary_dark": "#33691E",
        "accent": "#8BC34A",
        "tint": "#F1F8E9",
        "subtone": "#558B2F",
        "ansi": "32",
        "logo": "opensuse.svg",
    },
    "alpine": {
        "label": "Alpine Linux",
        "primary": "#1565C0",
        "primary_dark": "#0D47A1",
        "accent": "#448AFF",
        "tint": "#E3F2FD",
        "subtone": "#1976D2",
        "ansi": "34",
        "logo": "alpine.svg",
    },
    "gentoo": {
        "label": "Gentoo",
        "primary": "#673AB7",
        "primary_dark": "#4527A0",
        "accent": "#B388FF",
        "tint": "#EDE7F6",
        "subtone": "#512DA8",
        "ansi": "35",
        "logo": "gentoo.svg",
    },
    "void": {
        "label": "Void Linux",
        "primary": "#00796B",
        "primary_dark": "#004D40",
        "accent": "#1DE9B6",
        "tint": "#E0F2F1",
        "subtone": "#00695C",
        "ansi": "36",
        "logo": "void.svg",
    },
    "nixos": {
        "label": "NixOS",
        "primary": "#3F51B5",
        "primary_dark": "#303F9F",
        "accent": "#40C4FF",
        "tint": "#E8EAF6",
        "subtone": "#0288D1",
        "ansi": "34",
        "logo": "nixos.svg",
    },
    "visnux": {
        "label": "Visnux",
        "primary": "#558B2F",
        "primary_dark": "#33691E",
        "accent": "#6D4C41",
        "tint": "#F1F8E9",
        "subtone": "#689F38",
        "ansi": "32",
        "logo": "visnux.svg",
    },
    "solus": {
        "label": "Solus",
        "primary": "#303F9F",
        "primary_dark": "#1A237E",
        "accent": "#536DFE",
        "tint": "#E8EAF6",
        "subtone": "#3949AB",
        "ansi": "34",
        "logo": "solus.svg",
    },
    "freebsd": {
        "label": "FreeBSD",
        "primary": "#D32F2F",
        "primary_dark": "#B71C1C",
        "accent": "#FF5252",
        "tint": "#FFEBEE",
        "subtone": "#C62828",
        "ansi": "31",
        "logo": "freebsd.svg",
    },
}

DISTRO_ORDER = list(DISTRO_THEMES.keys())


def parse_os_release(path: Optional[str] = None) -> Dict[str, str]:
    target = path or os.environ.get("MDE_OS_RELEASE", "/etc/os-release")
    data: Dict[str, str] = {}
    try:
        for line in Path(target).read_text(encoding="utf-8", errors="ignore").splitlines():
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            data[k.strip()] = v.strip().strip('"').strip("'")
    except OSError:
        pass
    return data


def detect_distro_key(os_release_path: Optional[str] = None) -> str:
    info = parse_os_release(os_release_path)
    hay = f" {info.get('ID', '').lower()} {info.get('ID_LIKE', '').lower()} "
    mapping = [
        ("nixos", ("nixos",)),
        ("fedora", ("fedora", "nobara", "ultramarine", "bazzite", "rhel", "rocky", "almalinux", "centos")),
        ("mint", ("linuxmint", "lmde")),
        ("ubuntu", ("ubuntu", "pop", "elementary", "zorin")),
        ("debian", ("debian", "kali", "devuan", "mx", "raspbian")),
        ("arch", ("arch", "endeavouros", "manjaro", "cachyos", "garuda", "arcolinux", "artix", "steamos")),
        ("opensuse", ("opensuse", "opensuse-tumbleweed", "opensuse-leap", "opensuse-microos", "opensuse-slowroll", "suse")),
        ("alpine", ("alpine", "postmarketos")),
        ("visnux", ("visnux",)),
        ("solus", ("solus",)),
        ("gentoo", ("gentoo",)),
        ("void", ("void",)),
        ("freebsd", ("freebsd",)),
    ]
    for key, tokens in mapping:
        if any(f" {tok} " in hay for tok in tokens):
            return key
    return "fedora"


def get_distro_theme(key: str) -> Dict:
    return DISTRO_THEMES.get((key or "").lower(), {
        "label": "Linux",
        "primary": "#3F51B5",
        "primary_dark": "#303F9F",
        "accent": "#FF4081",
        "tint": "#E8EAF6",
        "subtone": "#009688",
        "ansi": "34",
        "logo": "",
    })


def resolve_logo_path(key: str) -> Optional[Path]:
    theme = get_distro_theme(key)
    fname = theme.get("logo") or ""
    if not fname:
        return None
    candidates = [
        Path(SCRIPT_DIR) / "distro-logos" / fname,
        Path(SCRIPT_DIR).parent / "assets" / "distro-logos" / fname,
        Path(os.path.expanduser("~/.local/share/material1-apps/distro-logos")) / fname,
    ]
    for p in candidates:
        if p.is_file():
            return p
    return None


def _format_uptime(secs: int) -> str:
    days, rem = divmod(max(0, int(secs)), 86400)
    hrs, rem = divmod(rem, 3600)
    mins = rem // 60
    parts = []
    if days:
        parts.append(f"{days}d")
    if hrs:
        parts.append(f"{hrs}h")
    parts.append(f"{mins}m")
    return " ".join(parts)


def _read_uptime() -> str:
    try:
        secs = int(float(Path("/proc/uptime").read_text(encoding="utf-8").split()[0]))
        return _format_uptime(secs)
    except OSError:
        pass
    if shutil.which("sysctl"):
        try:
            res = subprocess.run(["sysctl", "-n", "kern.boottime"], capture_output=True, text=True, timeout=2.0, check=False)
            m = re.search(r"sec\s*=\s*(\d+)", res.stdout)
            if res.returncode == 0 and m:
                return _format_uptime(int(time.time()) - int(m.group(1)))
        except Exception:
            pass
    return "Unknown"


def _read_cpu() -> str:
    try:
        for line in Path("/proc/cpuinfo").read_text(encoding="utf-8", errors="ignore").splitlines():
            if line.lower().startswith("model name") and ":" in line:
                return line.split(":", 1)[1].strip()
    except OSError:
        pass
    if shutil.which("sysctl"):
        try:
            res = subprocess.run(["sysctl", "-n", "hw.model"], capture_output=True, text=True, timeout=2.0, check=False)
            if res.returncode == 0 and res.stdout.strip():
                return res.stdout.strip()
        except Exception:
            pass
    return platform.processor() or platform.machine() or "Unknown"


def _read_memory() -> str:
    info: Dict[str, int] = {}
    try:
        for line in Path("/proc/meminfo").read_text(encoding="utf-8", errors="ignore").splitlines():
            if ":" not in line:
                continue
            k, v = line.split(":", 1)
            parts = v.strip().split()
            if parts and parts[0].isdigit():
                info[k.strip()] = int(parts[0])
        total_kb = info.get("MemTotal", 0)
        avail_kb = info.get("MemAvailable", info.get("MemFree", 0))
        if total_kb > 0:
            used_gib = (total_kb - avail_kb) / (1024 * 1024)
            total_gib = total_kb / (1024 * 1024)
            pct = int(round((total_kb - avail_kb) * 100.0 / total_kb))
            return f"{used_gib:.2f} GiB / {total_gib:.2f} GiB ({pct}%)"
    except OSError:
        pass
    if shutil.which("sysctl"):
        try:
            res = subprocess.run(["sysctl", "-n", "hw.physmem"], capture_output=True, text=True, timeout=2.0, check=False)
            if res.returncode == 0 and res.stdout.strip().isdigit():
                total_gib = int(res.stdout.strip()) / (1024 ** 3)
                return f"{total_gib:.2f} GiB total"
        except Exception:
            pass
    return "Unknown"


def _count_packages() -> str:
    checks: List[Tuple[str, List[str], str]] = [
        ("rpm", ["rpm", "-qa"], "rpm"),
        ("dpkg-query", ["dpkg-query", "-f", ".\n", "-W"], "dpkg"),
        ("pacman", ["pacman", "-Qq"], "pacman"),
        ("xbps-query", ["xbps-query", "-l"], "xbps"),
        ("apk", ["apk", "info"], "apk"),
        ("eopkg", ["eopkg", "list-installed"], "eopkg"),
        ("pkg", ["pkg", "info", "-q"], "pkg"),
    ]
    for bin_name, cmd, label in checks:
        if shutil.which(bin_name):
            try:
                res = subprocess.run(cmd, capture_output=True, text=True, timeout=3.0, check=False)
                if res.returncode == 0:
                    count = sum(1 for ln in res.stdout.splitlines() if ln.strip())
                    return f"{count} ({label})"
            except Exception:
                pass
    return "Unknown"


def collect_system_specs(distro_override: Optional[str] = None) -> Dict[str, object]:
    os_info = parse_os_release()
    distro_key = (distro_override or detect_distro_key()).lower()
    theme = get_distro_theme(distro_key)

    total, used, _ = shutil.disk_usage("/")
    disk_str = f"{used / (1024**3):.1f} GiB / {total / (1024**3):.1f} GiB"
    de = os.environ.get("XDG_CURRENT_DESKTOP") or "MDE 1.0 (labwc)"
    shell = os.path.basename(os.environ.get("SHELL") or "bash")
    user = os.environ.get("USER") or "user"
    host = socket.gethostname()

    return {
        "distro_key": distro_key,
        "theme": theme,
        "header": f"{user}@{host}",
        "rows": [
            ("OS", os_info.get("PRETTY_NAME") or theme["label"]),
            ("Host", host),
            ("Kernel", platform.release()),
            ("Uptime", _read_uptime()),
            ("DE / WM", de),
            ("Shell", shell),
            ("Packages", _count_packages()),
            ("CPU", _read_cpu()),
            ("Memory", _read_memory()),
            ("Disk (/)", disk_str),
            ("Palette", f"{theme['label']} ({theme['primary']} / {theme['accent']})"),
        ],
    }


def format_text_fetch(specs: Dict[str, object], color: bool = True) -> str:
    theme = specs["theme"]
    ansi = theme["ansi"]
    bold = f"\033[1;{ansi}m" if color else ""
    dim = "\033[2m" if color else ""
    reset = "\033[0m" if color else ""

    lines = [
        f"{bold}{specs['header']}{reset}",
        f"{dim}{'─' * max(18, len(str(specs['header'])))}{reset}",
    ]
    for label, val in specs["rows"]:
        lines.append(f"{bold}{label:<9}{reset} {val}")
    return "\n".join(lines)


def build_mdefetch_css(theme: Dict) -> bytes:
    css = f"""
.mdefetch-appbar {{
  background-color: {theme["primary"]};
  color: #FFFFFF;
  padding: 12px 18px;
  box-shadow: 0 2px 4px -1px rgba(0,0,0,0.20), 0 4px 5px 0 rgba(0,0,0,0.14), 0 1px 10px 0 rgba(0,0,0,0.12);
}}
.mdefetch-canvas {{
  background-color: {theme["tint"]};
}}
.mdefetch-logo-card {{
  background-color: #FFFFFF;
  border-radius: 2px;
  border: 1px solid #E0E0E0;
  box-shadow: 0 1px 3px rgba(0,0,0,0.12), 0 1px 2px rgba(0,0,0,0.24);
  padding: 18px;
}}
.mdefetch-accent-bar {{
  background-color: {theme["accent"]};
  min-height: 4px;
  border-radius: 2px;
}}
.mdefetch-key {{
  color: {theme["primary_dark"]};
  font-size: 12px;
  font-weight: 700;
}}
.mdefetch-val {{
  color: #212121;
  font-size: 12px;
}}
button.mdefetch-btn-primary {{
  background-color: {theme["primary"]};
  background-image: none;
  color: #FFFFFF;
  border: none;
  border-radius: 2px;
  font-weight: 700;
  font-size: 12px;
  padding: 7px 14px;
  box-shadow: 0 2px 2px 0 rgba(0,0,0,0.14), 0 3px 1px -2px rgba(0,0,0,0.12), 0 1px 5px 0 rgba(0,0,0,0.20);
  transition: background-color 180ms cubic-bezier(0.4, 0.0, 0.2, 1.0);
}}
button.mdefetch-btn-primary:hover {{
  background-color: {theme["primary_dark"]};
}}
button.mdefetch-btn-flat {{
  background-color: transparent;
  background-image: none;
  color: {theme["primary"]};
  border: none;
  border-radius: 2px;
  font-weight: 700;
  font-size: 12px;
  padding: 7px 12px;
  transition: background-color 160ms cubic-bezier(0.4, 0.0, 0.2, 1.0);
}}
button.mdefetch-btn-flat:hover {{
  background-color: rgba(0, 0, 0, 0.06);
}}
"""
    return css.encode("utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(description="mdefetch — MD1 system info fetch (terminal-only)")
    parser.add_argument("--distro", default=None, help="Preview a specific distro logo & MD1 theme")
    parser.add_argument("--text", action="store_true", help="Print colored fetch inside terminal")
    parser.add_argument("--headless", action="store_true", help="Print plain fetch and exit")
    args = parser.parse_args()

    specs = collect_system_specs(distro_override=args.distro)
    if args.headless or args.text:
        print(format_text_fetch(specs, color=args.text and not args.headless))
        return

    from material1_ui import (
        apply_material1_theme,
        attach_ripple,
        attach_ripples_recursive,
        set_app_identity,
        set_image_icon,
    )

    set_app_identity("material1-mdefetch")
    from gi.repository import Gdk, GdkPixbuf, Gtk

    apply_material1_theme()

    state = {"key": specs["distro_key"], "provider": None}

    def apply_distro_css(theme: Dict) -> None:
        screen = Gdk.Screen.get_default()
        if screen is None:
            return
        if state["provider"] is not None:
            Gtk.StyleContext.remove_provider_for_screen(screen, state["provider"])
        prov = Gtk.CssProvider()
        prov.load_from_data(build_mdefetch_css(theme))
        Gtk.StyleContext.add_provider_for_screen(screen, prov, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION + 1)
        state["provider"] = prov

    win = Gtk.Window(title="mdefetch")
    win.set_wmclass("material1-mdefetch", "material1-mdefetch")
    win.set_default_size(640, 420)
    win.set_position(Gtk.WindowPosition.CENTER)
    win.connect("destroy", Gtk.main_quit)

    root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
    root.get_style_context().add_class("mdefetch-canvas")

    appbar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
    appbar.get_style_context().add_class("mdefetch-appbar")
    title_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=1)
    title_lbl = Gtk.Label(label="mdefetch", xalign=0)
    title_lbl.get_style_context().add_class("m1-appbar-title")
    sub_lbl = Gtk.Label(label=specs["header"], xalign=0)
    sub_lbl.get_style_context().add_class("m1-appbar-sub")
    title_box.pack_start(title_lbl, False, False, 0)
    title_box.pack_start(sub_lbl, False, False, 0)
    appbar.pack_start(title_box, True, True, 0)
    distro_badge = Gtk.Label(label=specs["theme"]["label"].upper())
    distro_badge.get_style_context().add_class("m1-appbar-sub")
    appbar.pack_end(distro_badge, False, False, 0)
    root.pack_start(appbar, False, False, 0)

    body = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=16)
    body.set_border_width(18)

    logo_card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
    logo_card.get_style_context().add_class("mdefetch-logo-card")
    logo_card.set_size_request(180, -1)
    logo_img = Gtk.Image()
    logo_name_lbl = Gtk.Label(label="")
    logo_name_lbl.get_style_context().add_class("mdefetch-key")
    accent_bar = Gtk.Box()
    accent_bar.get_style_context().add_class("mdefetch-accent-bar")
    swatch_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
    swatch_box.set_halign(Gtk.Align.CENTER)
    logo_card.pack_start(logo_img, True, False, 6)
    logo_card.pack_start(logo_name_lbl, False, False, 0)
    logo_card.pack_start(accent_bar, False, False, 0)
    logo_card.pack_start(swatch_box, False, False, 2)
    body.pack_start(logo_card, False, False, 0)

    info_card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
    info_card.get_style_context().add_class("mdefetch-logo-card")
    grid = Gtk.Grid(column_spacing=14, row_spacing=6)
    info_card.pack_start(grid, True, True, 0)
    body.pack_start(info_card, True, True, 0)
    root.pack_start(body, True, True, 0)

    actions = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
    actions.set_margin_start(18)
    actions.set_margin_end(18)
    actions.set_margin_bottom(14)

    cycle_btn = Gtk.Button(label="PREVIEW DISTRO")
    cycle_btn.get_style_context().add_class("mdefetch-btn-flat")
    copy_btn = Gtk.Button(label="COPY SPECS")
    copy_btn.get_style_context().add_class("mdefetch-btn-primary")
    close_btn = Gtk.Button(label="CLOSE")
    close_btn.get_style_context().add_class("mdefetch-btn-flat")
    close_btn.connect("clicked", lambda *_: win.destroy())
    actions.pack_start(cycle_btn, False, False, 0)
    actions.pack_end(copy_btn, False, False, 0)
    actions.pack_end(close_btn, False, False, 0)
    root.pack_start(actions, False, False, 0)

    def render_distro(dkey: str) -> None:
        state["key"] = dkey
        cur = collect_system_specs(distro_override=dkey)
        theme = cur["theme"]
        apply_distro_css(theme)
        distro_badge.set_text(theme["label"].upper())
        logo_name_lbl.set_text(theme["label"])

        logo_path = resolve_logo_path(dkey)
        if logo_path is not None:
            try:
                pb = GdkPixbuf.Pixbuf.new_from_file_at_scale(str(logo_path), 124, 124, True)
                logo_img.set_from_pixbuf(pb)
            except Exception:
                set_image_icon(logo_img, ["computer"], 124)
        else:
            set_image_icon(logo_img, ["computer"], 124)

        for c in swatch_box.get_children():
            swatch_box.remove(c)
        for col in (theme["primary"], theme["primary_dark"], theme["accent"], theme["subtone"]):
            dot = Gtk.Label()
            dot.set_markup(f'<span foreground="{col}" size="large">●</span>')
            swatch_box.pack_start(dot, False, False, 0)

        for c in grid.get_children():
            grid.remove(c)
        for row_idx, (k, v) in enumerate(cur["rows"]):
            kl = Gtk.Label(label=k.upper(), xalign=0)
            kl.get_style_context().add_class("mdefetch-key")
            vl = Gtk.Label(label=str(v), xalign=0)
            vl.set_line_wrap(True)
            vl.set_max_width_chars(38)
            vl.get_style_context().add_class("mdefetch-val")
            grid.attach(kl, 0, row_idx, 1, 1)
            grid.attach(vl, 1, row_idx, 1, 1)
        win.show_all()

    def _on_cycle(_b):
        cur_idx = DISTRO_ORDER.index(state["key"]) if state["key"] in DISTRO_ORDER else 0
        nxt = DISTRO_ORDER[(cur_idx + 1) % len(DISTRO_ORDER)]
        render_distro(nxt)

    def _on_copy(_b):
        cur = collect_system_specs(distro_override=state["key"])
        cb = Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD)
        cb.set_text(format_text_fetch(cur, color=False), -1)
        cb.store()
        copy_btn.set_label("COPIED!")

    cycle_btn.connect("clicked", _on_cycle)
    copy_btn.connect("clicked", _on_copy)
    attach_ripple(copy_btn, color="dark", border_radius=2.0)
    attach_ripple(cycle_btn, color="light", border_radius=2.0)
    attach_ripple(close_btn, color="light", border_radius=2.0)

    win.add(root)
    render_distro(state["key"])
    attach_ripples_recursive(win)
    win.present()
    Gtk.main()


if __name__ == "__main__":
    main()
