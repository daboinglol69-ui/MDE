"""Shared Material Design 1 UI helpers, color schemes, and daemon IPC utilities.

Pure-Python helpers (schemes, CSS generation, runtime paths, command runners,
and socket IPC) do not require GTK so they can be unit-tested headlessly.
"""

from __future__ import annotations

import json
import math
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Callable, Optional, Sequence, Tuple

SCHEME_FILE = os.path.expanduser("~/.config/material1-scheme.json")
ICON_DIR = os.path.expanduser("~/.local/share/icons/material1")

# Material Design 1 Palettes (https://materialui.co/colors)
SCHEMES = {
    "Classic Blue": {
        "desc": "Indigo 500 + Pink A200 (Default)",
        "primary": "#3F51B5",
        "primary_dark": "#303F9F",
        "accent": "#FF4081",
        "accent_hover": "#F50057",
        "tint": "#E8EAF6",
        "subtone": "#009688",
    },
    "Red": {
        "desc": "Red 500 + Pink subtones",
        "primary": "#F44336",
        "primary_dark": "#D32F2F",
        "accent": "#FF4081",
        "accent_hover": "#E91E63",
        "tint": "#FFEBEE",
        "subtone": "#E91E63",
    },
    "Amber": {
        "desc": "Amber 700 + Yellow & Orange subtones",
        "primary": "#FFA000",
        "primary_dark": "#FF8F00",
        "accent": "#FF6D00",
        "accent_hover": "#E65100",
        "tint": "#FFF8E1",
        "subtone": "#F57C00",
    },
    "Light Blue": {
        "desc": "Light Blue 500 + Cyan & Blue subtones",
        "primary": "#03A9F4",
        "primary_dark": "#0288D1",
        "accent": "#00BCD4",
        "accent_hover": "#0097A7",
        "tint": "#E1F5FE",
        "subtone": "#2196F3",
    },
    "Purple": {
        "desc": "Purple 500 + Deep Purple & Indigo",
        "primary": "#9C27B0",
        "primary_dark": "#7B1FA2",
        "accent": "#7C4DFF",
        "accent_hover": "#651FFF",
        "tint": "#F3E5F5",
        "subtone": "#3F51B5",
    },
}

DEFAULT_SCHEME = "Classic Blue"

# Android Material Design 1 XML motion & RippleDrawable specs
# (res/interpolator/fast_out_slow_in.xml, linear_out_slow_in.xml, fast_out_linear_in.xml)
MD1_FAST_OUT_SLOW_IN = (0.4, 0.0, 0.2, 1.0)
MD1_LINEAR_OUT_SLOW_IN = (0.0, 0.0, 0.2, 1.0)
MD1_FAST_OUT_LINEAR_IN = (0.4, 0.0, 1.0, 1.0)
MD1_RIPPLE_EXPAND_MS = 225.0
MD1_RIPPLE_FADE_MS = 180.0
# ?attr/colorControlHighlight
MD1_RIPPLE_COLOR_LIGHT = (0.0, 0.0, 0.0, 0.14)     # ~#24000000 on light surfaces
MD1_RIPPLE_COLOR_DARK = (1.0, 1.0, 1.0, 0.26)      # ~#42FFFFFF on primary/dark/FAB surfaces


def cubic_bezier_ease(
    t: float,
    p1x: float = MD1_FAST_OUT_SLOW_IN[0],
    p1y: float = MD1_FAST_OUT_SLOW_IN[1],
    p2x: float = MD1_FAST_OUT_SLOW_IN[2],
    p2y: float = MD1_FAST_OUT_SLOW_IN[3],
) -> float:
    """Evaluate an Android XML PathInterpolator cubic-bezier curve for t in [0, 1]."""
    if t <= 0.0:
        return 0.0
    if t >= 1.0:
        return 1.0

    # Solve x(u) = t via bounded Newton-Raphson iterations
    u = t
    for _ in range(8):
        inv = 1.0 - u
        x = 3.0 * inv * inv * u * p1x + 3.0 * inv * u * u * p2x + u * u * u
        dx = 3.0 * inv * inv * p1x + 6.0 * inv * u * (p2x - p1x) + 3.0 * u * u * (1.0 - p2x)
        if abs(dx) < 1e-6:
            break
        u_next = u - (x - t) / dx
        u = max(0.0, min(1.0, u_next))
        if abs(x - t) < 1e-5:
            break

    inv = 1.0 - u
    return 3.0 * inv * inv * u * p1y + 3.0 * inv * u * u * p2y + u * u * u


def compute_ripple_state(
    origin_x: float,
    origin_y: float,
    width: float,
    height: float,
    expand_progress: float,
    fade_progress: float = 0.0,
    base_alpha: float = 0.26,
) -> dict:
    """Compute MD1 RippleDrawable circle center, radius, and alpha at a frame.

    Matches Android's RippleForeground behavior: starts at the pointer click
    coordinate, expands to the farthest corner using fast_out_slow_in, gently
    drifts toward the widget center, and fades out cleanly on release.
    """
    w = max(1.0, float(width))
    h = max(1.0, float(height))
    ox = max(0.0, min(w, float(origin_x)))
    oy = max(0.0, min(h, float(origin_y)))

    eased_expand = cubic_bezier_ease(max(0.0, min(1.0, expand_progress)), *MD1_FAST_OUT_SLOW_IN)
    eased_fade = cubic_bezier_ease(max(0.0, min(1.0, fade_progress)), *MD1_FAST_OUT_LINEAR_IN)

    max_r = math.hypot(max(ox, w - ox), max(oy, h - oy))
    # Start slightly visible like Android Lollipop RippleForeground (30% corner bias)
    radius = max_r * (0.18 + 0.82 * eased_expand)
    cx = ox + (w * 0.5 - ox) * eased_expand
    cy = oy + (h * 0.5 - oy) * eased_expand
    alpha = max(0.0, base_alpha * (1.0 - eased_fade))
    return {"cx": cx, "cy": cy, "r": radius, "alpha": alpha}
DAEMON_NAMES = ("material1-launcher", "material1-recents")
_PROVIDER = None


def get_runtime_dir() -> str:
    """Return a private per-user runtime directory for sockets and PID files."""
    xdg = os.environ.get("XDG_RUNTIME_DIR")
    if xdg and os.path.isdir(xdg) and os.access(xdg, os.W_OK):
        rdir = os.path.join(xdg, "material1")
    else:
        user = os.environ.get("USER") or str(os.getuid())
        rdir = os.path.join(tempfile.gettempdir(), f"material1-{user}")
    os.makedirs(rdir, mode=0o700, exist_ok=True)
    return rdir


def socket_path(name: str) -> str:
    return os.path.join(get_runtime_dir(), f"{name}.sock")


def pid_path(name: str) -> str:
    return os.path.join(get_runtime_dir(), f"{name}.pid")


def snaps_dir() -> str:
    sdir = os.path.join(get_runtime_dir(), "snaps")
    os.makedirs(sdir, mode=0o700, exist_ok=True)
    return sdir


def is_pid_matching(pid: int, expected_substr: str) -> bool:
    """Check process cmdline safely (Linux /proc with BSD ps fallback)."""
    if pid <= 0:
        return False
    cmdline_file = f"/proc/{pid}/cmdline"
    if os.path.exists(cmdline_file):
        try:
            data = Path(cmdline_file).read_bytes().decode("utf-8", errors="ignore")
            return expected_substr in data
        except OSError:
            return False
    try:
        res = subprocess.run(
            ["ps", "-p", str(pid), "-o", "args="],
            capture_output=True,
            text=True,
            timeout=1.5,
            check=False,
        )
        return res.returncode == 0 and expected_substr in res.stdout
    except Exception:
        return False


def write_pid_file(name: str) -> str:
    pfile = pid_path(name)
    tmp = f"{pfile}.tmp.{os.getpid()}"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(f"{os.getpid()}\n")
    os.replace(tmp, pfile)
    return pfile


def remove_pid_file(name: str) -> None:
    pfile = pid_path(name)
    try:
        content = Path(pfile).read_text(encoding="utf-8").strip()
        if content == str(os.getpid()):
            os.unlink(pfile)
    except OSError:
        pass


def send_daemon_command(name: str, command: str = "TOGGLE", timeout: float = 1.0) -> bool:
    """Send a newline-terminated command to a running MDE daemon socket."""
    sp = socket_path(name)
    if not os.path.exists(sp):
        return False
    sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    sock.settimeout(timeout)
    try:
        sock.connect(sp)
        sock.sendall((command.strip() + "\n").encode("utf-8"))
        try:
            ack = sock.recv(32)
            # Treat explicit empty EOF from an older daemon as accepted only if no error
            if ack and b"ERR" in ack:
                return False
        except OSError:
            return False
        return True
    except OSError:
        return False
    finally:
        try:
            sock.close()
        except OSError:
            pass


def notify_all_daemons(command: str = "RELOAD_THEME") -> None:
    for dname in DAEMON_NAMES:
        send_daemon_command(dname, command)


def load_scheme_name(path: Optional[str] = None) -> str:
    target = path or SCHEME_FILE
    try:
        with open(target, "r", encoding="utf-8") as f:
            data = json.load(f)
        name = data.get("scheme", DEFAULT_SCHEME) if isinstance(data, dict) else DEFAULT_SCHEME
        if name in SCHEMES:
            return name
    except (OSError, json.JSONDecodeError, ValueError):
        pass
    return DEFAULT_SCHEME


def save_scheme_name(name: str, path: Optional[str] = None) -> None:
    if name not in SCHEMES:
        raise ValueError(f"Unknown color scheme: {name}")
    target = path or SCHEME_FILE
    parent = os.path.dirname(target)
    if parent:
        os.makedirs(parent, exist_ok=True)
    tmp = f"{target}.tmp.{os.getpid()}"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump({"scheme": name}, f, indent=2)
    os.replace(tmp, target)


def get_scheme(scheme_name: Optional[str] = None) -> dict:
    return SCHEMES[scheme_name if scheme_name in SCHEMES else load_scheme_name()]


def command_exists(cmd: str) -> bool:
    return shutil.which(cmd) is not None


def run_cmd(cmd: Sequence[str], timeout: float = 5.0) -> Tuple[int, str, str]:
    """Run an external command safely without a shell."""
    try:
        res = subprocess.run(
            list(cmd),
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
        return res.returncode, res.stdout.strip(), res.stderr.strip()
    except FileNotFoundError:
        return 127, "", f"Command not found: {cmd[0]}"
    except subprocess.TimeoutExpired:
        return 124, "", f"Command timed out: {' '.join(cmd)}"
    except Exception as exc:  # pragma: no cover - defensive fallback
        return 1, "", str(exc)


def build_css(scheme_name: Optional[str] = None) -> bytes:
    """Build Material Design 1 GTK3 stylesheet for the selected color scheme."""
    s = get_scheme(scheme_name)
    css = f"""
window, .m1-canvas {{
  background-color: #FAFAFA;
  color: #212121;
  font-family: "Roboto", "Noto Sans", sans-serif;
}}
.m1-recents-canvas {{
  background-color: #263238;
  color: #FFFFFF;
  font-family: "Roboto", "Noto Sans", sans-serif;
}}
.m1-appbar {{
  background-color: {s["primary"]};
  color: #FFFFFF;
  padding: 10px 16px;
  box-shadow: 0 2px 4px -1px rgba(0, 0, 0, 0.20), 0 4px 5px 0 rgba(0, 0, 0, 0.14), 0 1px 10px 0 rgba(0, 0, 0, 0.12);
  transition: background-color 200ms cubic-bezier(0.4, 0.0, 0.2, 1.0);
}}
.m1-appbar-drawer {{
  background-color: {s["primary"]};
}}
.m1-appbar-teal {{
  background-color: #009688;
}}
.m1-appbar-bluegrey {{
  background-color: #37474F;
}}
.m1-appbar-amber {{
  background-color: #EF6C00;
}}
.m1-appbar-green {{
  background-color: #388E3C;
}}
.m1-appbar-title {{
  color: #FFFFFF;
  font-size: 18px;
  font-weight: 500;
}}
.m1-appbar-sub {{
  color: rgba(255, 255, 255, 0.86);
  font-size: 12px;
}}
.m1-tabs,
.m1-tabs-drawer {{
  background-color: {s["primary_dark"]};
}}
.m1-tabs-teal {{
  background-color: #00796B;
}}
.m1-tabs-amber {{
  background-color: #E65100;
}}
.m1-tabs-green {{
  background-color: #2E7D32;
}}
button.m1-tab-btn {{
  background-color: transparent;
  background-image: none;
  border: none;
  box-shadow: none;
  text-shadow: none;
  color: rgba(255, 255, 255, 0.76);
  font-size: 12px;
  font-weight: 700;
  padding: 10px 16px;
  border-radius: 0;
  border-bottom: 3px solid transparent;
  transition: color 180ms cubic-bezier(0.4, 0.0, 0.2, 1.0), background-color 180ms cubic-bezier(0.4, 0.0, 0.2, 1.0), border-bottom-color 220ms cubic-bezier(0.4, 0.0, 0.2, 1.0);
}}
button.m1-tab-btn:hover {{
  background-color: rgba(255, 255, 255, 0.08);
  color: #FFFFFF;
}}
button.m1-tab-btn:active {{
  background-color: rgba(255, 255, 255, 0.18);
}}
button.m1-tab-btn label {{
  color: rgba(255, 255, 255, 0.76);
}}
button.m1-tab-btn-active,
button.m1-tab-btn-active label {{
  color: #FFFFFF;
  border-bottom: 3px solid {s["accent"]};
}}
button.m1-tab-btn-amber-active,
button.m1-tab-btn-amber-active label {{
  color: #FFFFFF;
  border-bottom: 3px solid #FFEB3B;
}}
.m1-drawer {{
  background-color: #FFFFFF;
  border-right: 1px solid #E0E0E0;
}}
button.m1-nav-item {{
  background-color: transparent;
  background-image: none;
  border: none;
  box-shadow: none;
  text-shadow: none;
  color: #212121;
  padding: 9px 14px;
  margin: 0;
  border-radius: 0;
  font-size: 13px;
  font-weight: 500;
  transition: background-color 160ms cubic-bezier(0.4, 0.0, 0.2, 1.0), color 160ms cubic-bezier(0.4, 0.0, 0.2, 1.0);
}}
button.m1-nav-item:active {{
  background-color: rgba(0, 0, 0, 0.12);
}}
button.m1-nav-item label {{
  color: #212121;
}}
button.m1-nav-item:hover {{
  background-color: #EEEEEE;
}}
button.m1-nav-item-active {{
  background-color: {s["tint"]};
}}
button.m1-nav-item-active label {{
  color: {s["primary"]};
  font-weight: 700;
}}
.m1-section-label {{
  color: {s["subtone"]};
  font-size: 12px;
  font-weight: 700;
  margin: 8px 2px 4px 2px;
}}
.m1-drawer-section {{
  color: {s["subtone"]};
}}
.m1-section-amber {{
  color: #E65100;
}}
.m1-card {{
  background-color: #FFFFFF;
  border-radius: 2px;
  border: 1px solid #E0E0E0;
  box-shadow: 0 1px 3px rgba(0, 0, 0, 0.12), 0 1px 2px rgba(0, 0, 0, 0.24);
  padding: 12px 14px;
  transition: box-shadow 200ms cubic-bezier(0.4, 0.0, 0.2, 1.0);
}}
.m1-card-amber {{
  background-color: #FFF8E1;
  border-radius: 2px;
  border: 1px solid #FFE082;
  box-shadow: 0 1px 3px rgba(0, 0, 0, 0.12);
  padding: 12px 14px;
}}
.m1-status-error {{
  background-color: #FFEBEE;
  color: #C62828;
  border: 1px solid #EF9A9A;
  border-radius: 2px;
  padding: 8px 12px;
  font-size: 12px;
}}
.m1-status-ok {{
  background-color: #E8F5E9;
  color: #2E7D32;
  border: 1px solid #A5D6A7;
  border-radius: 2px;
  padding: 8px 12px;
  font-size: 12px;
}}
.m1-status-warn {{
  background-color: #FFF8E1;
  color: #EF6C00;
  border: 1px solid #FFE082;
  border-radius: 2px;
  padding: 8px 12px;
  font-size: 12px;
}}
.m1-badge-yellow {{
  background-color: #FFF9C4;
  color: #E65100;
  border: 1px solid #FBC02D;
  border-radius: 2px;
  padding: 2px 8px;
  font-size: 11px;
  font-weight: 700;
}}
.m1-recent-card {{
  background-color: #FFFFFF;
  border-radius: 2px;
  box-shadow: 0 6px 16px rgba(0, 0, 0, 0.42);
}}
.m1-recent-hdr {{
  background-color: {s["primary"]};
  color: #FFFFFF;
  padding: 8px 12px;
  border-radius: 2px 2px 0 0;
}}
.m1-recent-hdr-teal {{
  background-color: #009688;
}}
.m1-recent-hdr-bluegrey {{
  background-color: #455A64;
}}
.m1-recent-hdr-amber {{
  background-color: #EF6C00;
}}
.m1-recent-hdr-label {{
  color: #FFFFFF;
  font-size: 13px;
  font-weight: 500;
}}
.m1-recent-body {{
  background-color: #FAFAFA;
  background-image: none;
  border: none;
  padding: 10px;
  border-radius: 0 0 2px 2px;
}}
.m1-nougat-circle {{
  background-color: #ECEFF1;
  border: 1px solid #CFD8DC;
  border-radius: 26px;
  padding: 6px;
  box-shadow: 0 2px 4px rgba(0, 0, 0, 0.18);
}}
.m1-scrim {{
  background-color: rgba(0, 0, 0, 0.42);
}}
.m1-folder-popup {{
  background-color: #FFFFFF;
  border-radius: 2px;
  border: 1px solid #E0E0E0;
  box-shadow: 0 8px 24px rgba(0, 0, 0, 0.35);
  padding: 16px;
}}
.m1-folder-popup-title {{
  color: {s["primary"]};
  font-size: 16px;
  font-weight: 700;
}}
button.m1-app-tile {{
  background-color: transparent;
  background-image: none;
  border-radius: 2px;
  border: none;
  box-shadow: none;
  padding: 10px 6px;
  transition: background-color 160ms cubic-bezier(0.4, 0.0, 0.2, 1.0);
}}
button.m1-app-tile:active {{
  background-color: rgba(0, 0, 0, 0.10);
}}
button.m1-app-tile label {{
  color: #212121;
}}
button.m1-app-tile:hover {{
  background-color: {s["tint"]};
}}
.m1-row {{
  padding: 4px 2px;
}}
.m1-title {{
  font-size: 13px;
  font-weight: 500;
  color: #212121;
}}
.m1-sub {{
  font-size: 12px;
  color: #616161;
}}
button.m1-btn-raised {{
  background-color: {s["primary"]};
  background-image: none;
  border: none;
  text-shadow: none;
  color: #FFFFFF;
  font-weight: 700;
  font-size: 12px;
  border-radius: 2px;
  padding: 7px 14px;
  box-shadow: 0 2px 2px 0 rgba(0, 0, 0, 0.14), 0 3px 1px -2px rgba(0, 0, 0, 0.12), 0 1px 5px 0 rgba(0, 0, 0, 0.20);
  transition: background-color 180ms cubic-bezier(0.4, 0.0, 0.2, 1.0), box-shadow 180ms cubic-bezier(0.4, 0.0, 0.2, 1.0);
}}
button.m1-btn-raised label {{
  color: #FFFFFF;
}}
button.m1-btn-raised:hover {{
  background-color: {s["primary_dark"]};
  box-shadow: 0 4px 5px 0 rgba(0, 0, 0, 0.14), 0 1px 10px 0 rgba(0, 0, 0, 0.12), 0 2px 4px -1px rgba(0, 0, 0, 0.20);
}}
button.m1-btn-raised:active {{
  box-shadow: 0 8px 10px 1px rgba(0, 0, 0, 0.14), 0 3px 14px 2px rgba(0, 0, 0, 0.12), 0 5px 5px -3px rgba(0, 0, 0, 0.20);
}}
button.m1-btn-teal {{
  background-color: #009688;
}}
button.m1-btn-teal:hover {{
  background-color: #00796B;
}}
button.m1-btn-amber {{
  background-color: #FFA000;
  background-image: none;
  border: none;
  text-shadow: none;
  color: #FFFFFF;
  font-weight: 700;
  font-size: 12px;
  border-radius: 2px;
  padding: 7px 14px;
  box-shadow: 0 2px 4px rgba(0, 0, 0, 0.24);
}}
button.m1-btn-amber label {{
  color: #FFFFFF;
}}
button.m1-btn-amber:hover {{
  background-color: #FF8F00;
}}
button.m1-btn-flat {{
  background-color: transparent;
  background-image: none;
  border: none;
  box-shadow: none;
  text-shadow: none;
  color: {s["primary"]};
  font-weight: 700;
  font-size: 12px;
  border-radius: 2px;
  padding: 6px 10px;
  transition: background-color 150ms cubic-bezier(0.4, 0.0, 0.2, 1.0);
}}
button.m1-btn-flat:active {{
  background-color: rgba(0, 0, 0, 0.12);
}}
button.m1-btn-flat label {{
  color: {s["primary"]};
}}
button.m1-btn-flat:hover {{
  background-color: {s["tint"]};
}}
button.m1-btn-amber-flat {{
  background-color: transparent;
  background-image: none;
  border: none;
  box-shadow: none;
  text-shadow: none;
  color: #EF6C00;
  font-weight: 700;
  font-size: 12px;
  border-radius: 2px;
  padding: 6px 10px;
}}
button.m1-btn-amber-flat label {{
  color: #EF6C00;
}}
button.m1-btn-amber-flat:hover {{
  background-color: rgba(255, 193, 7, 0.22);
}}
button.m1-btn-appbar {{
  background-color: rgba(255, 255, 255, 0.16);
  background-image: none;
  border: none;
  box-shadow: none;
  text-shadow: none;
  color: #FFFFFF;
  font-weight: 700;
  font-size: 12px;
  border-radius: 2px;
  padding: 6px 12px;
  transition: background-color 160ms cubic-bezier(0.4, 0.0, 0.2, 1.0);
}}
button.m1-btn-appbar:active {{
  background-color: rgba(255, 255, 255, 0.34);
}}
button.m1-btn-appbar label {{
  color: #FFFFFF;
}}
button.m1-btn-appbar:hover {{
  background-color: rgba(255, 255, 255, 0.28);
}}
button.m1-fab {{
  background-color: {s["accent"]};
  background-image: none;
  border: none;
  text-shadow: none;
  color: #FFFFFF;
  border-radius: 28px;
  padding: 0;
  margin: 0;
  font-size: 22px;
  font-weight: 700;
  min-width: 56px;
  min-height: 56px;
  box-shadow: 0 6px 10px 0 rgba(0, 0, 0, 0.14), 0 1px 18px 0 rgba(0, 0, 0, 0.12), 0 3px 5px -1px rgba(0, 0, 0, 0.20);
  transition: background-color 200ms cubic-bezier(0.4, 0.0, 0.2, 1.0), box-shadow 200ms cubic-bezier(0.4, 0.0, 0.2, 1.0);
}}
button.m1-fab label {{
  color: #FFFFFF;
}}
button.m1-fab:hover {{
  background-color: {s["accent_hover"]};
  box-shadow: 0 8px 10px 1px rgba(0, 0, 0, 0.14), 0 3px 14px 2px rgba(0, 0, 0, 0.12), 0 5px 5px -3px rgba(0, 0, 0, 0.20);
}}
button.m1-fab:active {{
  box-shadow: 0 12px 17px 2px rgba(0, 0, 0, 0.14), 0 5px 22px 4px rgba(0, 0, 0, 0.12), 0 7px 8px -4px rgba(0, 0, 0, 0.20);
}}
button.m1-fab-amber {{
  background-color: #FFC107;
  color: #212121;
}}
button.m1-fab-amber label {{
  color: #212121;
}}
button.m1-fab-amber:hover {{
  background-color: #FFB300;
}}
entry.m1-entry {{
  background-color: #FFFFFF;
  background-image: none;
  color: #212121;
  border: none;
  border-bottom: 2px solid #BDBDBD;
  border-radius: 2px;
  padding: 6px 10px;
  transition: border-bottom-color 180ms cubic-bezier(0.4, 0.0, 0.2, 1.0);
}}
entry.m1-entry:focus {{
  border-bottom: 2px solid {s["accent"]};
}}
switch:checked {{
  background-color: {s["accent"]};
}}
scale highlight {{
  background-color: {s["subtone"]};
}}
scale slider {{
  background-color: {s["subtone"]};
  border-radius: 999px;
}}
progressbar trough {{
  background-color: #E0E0E0;
  min-height: 4px;
  border-radius: 2px;
}}
progressbar progress {{
  background-color: #009688;
  min-height: 4px;
  border-radius: 2px;
}}

/* Material Design 1 styling for native GTK3 Open / Save As dialogs */
filechooserdialog,
filechooserdialog > box,
filechooser {{
  background-color: #FAFAFA;
  color: #212121;
}}
filechooserdialog headerbar,
filechooserdialog .titlebar {{
  background-color: {s["primary"]};
  background-image: none;
  border-bottom: 1px solid {s["subtone"]};
  color: #FFFFFF;
  box-shadow: 0 2px 4px rgba(0, 0, 0, 0.20);
  padding: 4px 8px;
}}
filechooserdialog headerbar label,
filechooserdialog headerbar .title {{
  color: #FFFFFF;
  font-weight: 700;
}}
filechooserdialog headerbar button,
filechooserdialog headerbar button.text-button {{
  background-color: transparent;
  background-image: none;
  border: 1px solid rgba(255, 255, 255, 0.35);
  border-radius: 2px;
  color: #FFFFFF;
  font-weight: 700;
  box-shadow: none;
  text-shadow: none;
  padding: 5px 12px;
}}
filechooserdialog headerbar button:hover {{
  background-color: rgba(255, 255, 255, 0.14);
}}
filechooserdialog headerbar button.suggested-action,
filechooserdialog button.suggested-action {{
  background-color: {s["accent"]};
  background-image: none;
  border: none;
  border-radius: 2px;
  color: #FFFFFF;
  font-weight: 700;
  box-shadow: 0 2px 4px rgba(0, 0, 0, 0.22);
}}
filechooserdialog headerbar button.suggested-action:disabled,
filechooserdialog button.suggested-action:disabled {{
  background-color: rgba(255, 255, 255, 0.25);
  color: rgba(255, 255, 255, 0.65);
}}
filechooserdialog headerbar entry,
filechooserdialog entry {{
  background-color: #FFFFFF;
  background-image: none;
  color: #212121;
  border: none;
  border-bottom: 2px solid #BDBDBD;
  border-radius: 2px;
  padding: 5px 8px;
  box-shadow: none;
}}
filechooserdialog headerbar entry:focus,
filechooserdialog entry:focus {{
  border-bottom: 2px solid {s["accent"]};
}}
filechooser placessidebar,
filechooser placessidebar list {{
  background-color: #FFFFFF;
  border-right: 1px solid #E0E0E0;
}}
filechooser placessidebar row {{
  padding: 6px 10px;
  border-radius: 0;
  color: #212121;
}}
filechooser placessidebar row:hover {{
  background-color: #ECEFF1;
}}
filechooser placessidebar row:selected,
filechooser placessidebar row:selected:focus {{
  background-color: {s["primary"]};
  color: #FFFFFF;
}}
filechooser placessidebar row:selected label,
filechooser placessidebar row:selected image {{
  color: #FFFFFF;
}}
filechooser pathbar,
filechooser .path-bar,
filechooser .linked > button {{
  background-color: #FFFFFF;
  background-image: none;
  border: none;
  border-bottom: 2px solid transparent;
  border-radius: 2px;
  box-shadow: none;
  text-shadow: none;
  color: #424242;
  font-weight: 600;
  padding: 4px 10px;
}}
filechooser .linked > button:hover {{
  background-color: #ECEFF1;
}}
filechooser .linked > button:checked,
filechooser .linked > button:active {{
  background-color: #E8EAF6;
  border-bottom: 2px solid {s["primary"]};
  color: {s["primary"]};
}}
filechooser treeview,
filechooser treeview.view {{
  background-color: #FFFFFF;
  color: #212121;
}}
filechooser treeview header button {{
  background-color: #F5F5F5;
  background-image: none;
  border: none;
  border-bottom: 1px solid #E0E0E0;
  border-right: 1px solid #EEEEEE;
  color: #616161;
  font-weight: 700;
  font-size: 11px;
  box-shadow: none;
  padding: 6px 10px;
}}
filechooser treeview:selected,
filechooser treeview.view:selected {{
  background-color: {s["primary"]};
  color: #FFFFFF;
}}
"""
    return css.encode("utf-8")


def apply_material1_theme(scheme_name: Optional[str] = None) -> None:
    global _PROVIDER
    import gi

    gi.require_version("Gdk", "3.0")
    gi.require_version("Gtk", "3.0")
    from gi.repository import Gdk, Gtk

    screen = Gdk.Screen.get_default()
    if screen is None:
        return
    if _PROVIDER is not None:
        Gtk.StyleContext.remove_provider_for_screen(screen, _PROVIDER)
    _PROVIDER = Gtk.CssProvider()
    try:
        _PROVIDER.load_from_data(build_css(scheme_name))
        Gtk.StyleContext.add_provider_for_screen(
            screen,
            _PROVIDER,
            Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION,
        )
    except Exception as exc:
        print(f"[MDE WARN] Failed to load Material 1 CSS theme: {exc}", file=sys.stderr)


def set_app_identity(app_id: str) -> None:
    """Make the Wayland app_id match `<app_id>.desktop`; call before creating windows.

    GTK3 derives the app_id from the program name. PyGObject initialises GTK
    while importing it and may set that name from sys.argv[0]
    ("material1-foo.py"), so set it both before and after the import.
    """
    import gi

    gi.require_version("Gdk", "3.0")
    gi.require_version("Gtk", "3.0")
    from gi.repository import GLib

    GLib.set_prgname(app_id)
    from gi.repository import Gdk, Gtk  # noqa: F401  (importing Gtk initialises it)

    GLib.set_prgname(app_id)
    Gdk.set_program_class(app_id)


GENERIC_ICON = "application-x-executable"
_ICON_THEME = None
_LOADABLE_ICONS: dict = {}

# Alternatives for names that are not present in every icon theme.
ICON_FALLBACKS = {
    "smartphone": ("phone", "phone-symbolic", "multimedia-player"),
    "network-wireless": ("network-wireless-symbolic", "network-workgroup"),
    "bluetooth": ("bluetooth-active", "preferences-system-bluetooth", "bluetooth-symbolic", "bluetooth-active-symbolic"),
    "audio-volume-high": ("audio-volume-high-symbolic", "audio-card"),
    "video-display": ("video-display-symbolic", "computer"),
    "battery": ("battery-full", "battery-good", "battery-symbolic", "battery-good-symbolic"),
    "input-touchpad": ("input-touchpad-symbolic", "input-mouse", "input-mouse-symbolic"),
    "preferences-desktop-theme": ("preferences-desktop-appearance", "applications-graphics", "preferences-desktop-appearance-symbolic"),
    "preferences-system-time": ("preferences-system-time-symbolic", "clock"),
    "help-about": ("help-about-symbolic", "dialog-information"),
    "computer": ("computer-symbolic", "video-display"),
    "drive-harddisk": ("drive-harddisk-symbolic", "folder"),
    "user-home": ("user-home-symbolic", "folder"),
    "user-desktop": ("user-desktop-symbolic", "folder"),
    "folder": ("folder-symbolic", "inode-directory"),
    "folder-download": ("folder-download-symbolic", "folder"),
    "folder-documents": ("folder-documents-symbolic", "folder"),
    "folder-pictures": ("folder-pictures-symbolic", "folder"),
    "folder-music": ("folder-music-symbolic", "folder"),
    "folder-videos": ("folder-videos-symbolic", "folder"),
    "text-x-generic": ("text-x-generic-symbolic",),
    GENERIC_ICON: ("application-x-executable-symbolic",),
}


def icon_name_candidates(names: Sequence[str]) -> list:
    """Expand icon names into an ordered, de-duplicated list of names to try.

    Accepts names carrying an image extension or a path, as some .desktop
    files do ("foo.png", "/opt/foo/foo.svg").
    """
    out: list = []
    for raw in names:
        name = os.path.basename((raw or "").strip())
        stem, ext = os.path.splitext(name)
        if ext.lower() in (".png", ".svg", ".xpm"):
            name = stem
        queue = [name]
        while queue:
            cur = queue.pop(0)
            if cur and cur not in out:
                out.append(cur)
                queue.extend(ICON_FALLBACKS.get(cur, ()))
    return out


def pick_icon_name(names: Sequence[str], has_icon: Callable[[str], bool]) -> Optional[str]:
    """Return the first candidate icon name for which has_icon() is true, else None."""
    for name in icon_name_candidates(names):
        if has_icon(name):
            return name
    return None


def set_image_icon(img, names: Sequence[str], size: int) -> None:
    """Show the first loadable themed icon, or nothing: never the broken-image icon."""
    from gi.repository import Gtk

    global _ICON_THEME
    theme = Gtk.IconTheme.get_default()
    if _ICON_THEME is None:
        _ICON_THEME = theme
        theme.connect("changed", lambda *_: _LOADABLE_ICONS.clear())

    def loadable(name: str) -> bool:
        key = (name, size)
        if key not in _LOADABLE_ICONS:
            try:
                # Loading fails when e.g. the theme is SVG-only and no SVG loader is installed.
                _LOADABLE_ICONS[key] = theme.has_icon(name) and theme.load_icon(name, size, 0) is not None
            except Exception:
                _LOADABLE_ICONS[key] = False
        return _LOADABLE_ICONS[key]

    name = pick_icon_name(names, loadable)
    if name:
        img.set_from_icon_name(name, Gtk.IconSize.DND)
        img.set_pixel_size(size)
    else:
        img.clear()
    img.set_size_request(size, size)


def make_icon_image(icon, size: int, fallbacks: Sequence[str] = (GENERIC_ICON,)):
    """Build a Gtk.Image from a Gio.Icon, an icon name or None, trying fallbacks in turn."""
    from gi.repository import GdkPixbuf, Gio, Gtk

    names: list = []
    if isinstance(icon, str):
        names.append(icon)
    elif isinstance(icon, Gio.FileIcon):
        path = icon.get_file().get_path()
        if path:
            try:
                pb = GdkPixbuf.Pixbuf.new_from_file_at_scale(path, size, size, True)
                return Gtk.Image.new_from_pixbuf(pb)
            except Exception:
                names.append(path)
    elif isinstance(icon, Gio.ThemedIcon):
        names.extend(icon.get_names())
    elif icon is not None:
        # Emblemed or in-memory icons: let GTK render them if it can.
        try:
            info = Gtk.IconTheme.get_default().lookup_by_gicon(icon, size, 0)
            if info is not None and info.load_icon() is not None:
                img = Gtk.Image.new_from_gicon(icon, Gtk.IconSize.DND)
                img.set_pixel_size(size)
                return img
        except Exception:
            pass
    img = Gtk.Image()
    set_image_icon(img, [*names, *fallbacks], size)
    return img


def set_window_icon(win, icon_filename: str) -> None:
    path = os.path.join(ICON_DIR, icon_filename)
    if os.path.isfile(path):
        try:
            win.set_icon_from_file(path)
        except Exception:
            pass


def make_fab(symbol: str, tooltip: str, callback: Callable[[], None]):
    import gi

    gi.require_version("Gdk", "3.0")
    gi.require_version("Gtk", "3.0")
    from gi.repository import Gtk

    fab = Gtk.Button(label=symbol)
    fab.set_tooltip_text(tooltip)
    fab.get_style_context().add_class("m1-fab")
    fab.set_size_request(56, 56)
    fab.set_halign(Gtk.Align.END)
    fab.set_valign(Gtk.Align.END)
    fab.set_margin_end(20)
    fab.set_margin_bottom(20)
    attach_ripple(fab, color="dark", border_radius=28.0)
    fab.connect("clicked", lambda *_: callback())
    return fab


def make_appbar(title: str, subtitle: str = "", variant: Optional[str] = None, right_widgets=None):
    import gi

    gi.require_version("Gdk", "3.0")
    gi.require_version("Gtk", "3.0")
    from gi.repository import Gtk

    bar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
    bar.get_style_context().add_class("m1-appbar")
    if variant:
        bar.get_style_context().add_class(variant)

    titles = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=1)
    t = Gtk.Label(label=title, xalign=0)
    t.get_style_context().add_class("m1-appbar-title")
    titles.pack_start(t, False, False, 0)
    if subtitle:
        s = Gtk.Label(label=subtitle, xalign=0)
        s.get_style_context().add_class("m1-appbar-sub")
        titles.pack_start(s, False, False, 0)
    bar.pack_start(titles, True, True, 0)

    if right_widgets:
        for w in right_widgets:
            w.set_valign(Gtk.Align.CENTER)
            attach_ripples_recursive(w)
            bar.pack_end(w, False, False, 0)
    return bar


def _is_dark_surface_button(widget) -> bool:
    ctx = widget.get_style_context()
    for cls in ("m1-btn-raised", "m1-btn-teal", "m1-btn-amber", "m1-btn-appbar", "m1-fab", "m1-tab-btn", "m1-recent-hdr"):
        if ctx.has_class(cls):
            return True
    return False


def attach_ripple(
    widget,
    color: str = "auto",
    border_radius: Optional[float] = None,
    unbounded: bool = False,
) -> None:
    """Attach an Android MD1 RippleDrawable-style Cairo ripple to a GTK3 widget.

    Tracks exact click coordinates, expands using fast_out_slow_in (225ms),
    fades out on release using fast_out_linear_in (180ms), clips to the
    widget's rounded corner mask (bounded) unless unbounded=True, and uses
    0% CPU when idle.
    """
    if getattr(widget, "_m1_ripple_attached", False):
        return
    widget._m1_ripple_attached = True

    import gi

    gi.require_version("Gdk", "3.0")
    gi.require_version("Gtk", "3.0")
    from gi.repository import Gdk, GLib

    widget.add_events(
        Gdk.EventMask.BUTTON_PRESS_MASK
        | Gdk.EventMask.BUTTON_RELEASE_MASK
        | Gdk.EventMask.LEAVE_NOTIFY_MASK
    )

    if border_radius is None:
        border_radius = 28.0 if widget.get_style_context().has_class("m1-fab") else 2.0

    if color == "dark":
        rgba = MD1_RIPPLE_COLOR_DARK
    elif color == "light":
        rgba = MD1_RIPPLE_COLOR_LIGHT
    else:
        rgba = MD1_RIPPLE_COLOR_DARK if _is_dark_surface_button(widget) else MD1_RIPPLE_COLOR_LIGHT

    state = {
        "ripples": [],   # list of dicts: x, y, t_press, t_release
        "timer_id": 0,
    }

    def _rounded_rect(cr, w, h, r):
        r = max(0.0, min(r, w * 0.5, h * 0.5))
        cr.new_sub_path()
        cr.arc(w - r, r, r, -math.pi / 2, 0)
        cr.arc(w - r, h - r, r, 0, math.pi / 2)
        cr.arc(r, h - r, r, math.pi / 2, math.pi)
        cr.arc(r, r, r, math.pi, 3 * math.pi / 2)
        cr.close_path()

    def _tick():
        now = time.monotonic()
        alive = []
        for rp in state["ripples"]:
            if rp["t_release"] is not None:
                fade_ms = (now - rp["t_release"]) * 1000.0
                if fade_ms >= MD1_RIPPLE_FADE_MS:
                    continue
            alive.append(rp)
        state["ripples"] = alive
        widget.queue_draw()
        if not alive:
            state["timer_id"] = 0
            return False
        return True

    def _ensure_timer():
        if state["timer_id"] == 0:
            state["timer_id"] = GLib.timeout_add(16, _tick)

    def _release_all():
        now = time.monotonic()
        for rp in state["ripples"]:
            if rp["t_release"] is None:
                rp["t_release"] = now
        if state["ripples"]:
            _ensure_timer()

    def _on_press(_w, event):
        if event.button != 1:
            return False
        state["ripples"].append({
            "x": float(event.x),
            "y": float(event.y),
            "t_press": time.monotonic(),
            "t_release": None,
        })
        if len(state["ripples"]) > 4:
            state["ripples"] = state["ripples"][-4:]
        _ensure_timer()
        return False

    def _on_release(_w, _event):
        _release_all()
        return False

    def _on_leave(_w, _event):
        _release_all()
        return False

    def _on_draw(_w, cr):
        if not state["ripples"]:
            return False
        alloc = widget.get_allocation()
        w = float(alloc.width)
        h = float(alloc.height)
        if w <= 1.0 or h <= 1.0:
            return False
        now = time.monotonic()

        cr.save()
        if not unbounded:
            _rounded_rect(cr, w, h, border_radius)
            cr.clip()

        for rp in state["ripples"]:
            expand_p = ((now - rp["t_press"]) * 1000.0) / MD1_RIPPLE_EXPAND_MS
            fade_p = 0.0 if rp["t_release"] is None else ((now - rp["t_release"]) * 1000.0) / MD1_RIPPLE_FADE_MS
            geom = compute_ripple_state(
                rp["x"], rp["y"], w, h, expand_p, fade_p, base_alpha=rgba[3]
            )
            if geom["alpha"] <= 0.002:
                continue
            cr.set_source_rgba(rgba[0], rgba[1], rgba[2], geom["alpha"])
            cr.arc(geom["cx"], geom["cy"], geom["r"], 0.0, 2.0 * math.pi)
            cr.fill()
        cr.restore()
        return False

    def _on_destroy(_w):
        if state["timer_id"] != 0:
            try:
                GLib.source_remove(state["timer_id"])
            except Exception:
                pass
            state["timer_id"] = 0

    widget.connect("button-press-event", _on_press)
    widget.connect("button-release-event", _on_release)
    widget.connect("leave-notify-event", _on_leave)
    widget.connect_after("draw", _on_draw)
    widget.connect("destroy", _on_destroy)


def attach_ripples_recursive(root) -> int:
    """Walk a GTK3 widget tree and attach MD1 ripples to every Gtk.Button."""
    import gi

    gi.require_version("Gdk", "3.0")
    gi.require_version("Gtk", "3.0")
    from gi.repository import Gtk

    count = 0
    if isinstance(root, Gtk.Button):
        attach_ripple(root)
        count += 1
    if isinstance(root, Gtk.Container):
        for child in root.get_children():
            count += attach_ripples_recursive(child)
    return count
