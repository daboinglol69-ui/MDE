#!/usr/bin/env python3
"""Material Design 1 Back Button (◁) handler.

Walks back inside open MDE overlays first (closing folder popups, clearing
search, switching to previous drawer tab, or dismissing Recent Apps), then
falls back to sending Escape to the focused Wayland window via wtype.
"""

from __future__ import annotations

import os
import shutil
import socket
import subprocess
import sys

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
if SCRIPT_DIR not in sys.path:
    sys.path.insert(0, SCRIPT_DIR)

from material1_ui import socket_path


def send_back_to_daemon(name: str, timeout: float = 0.5) -> bool:
    """Ask an MDE daemon to handle BACK; return True if it consumed the action."""
    sp = socket_path(name)
    if not os.path.exists(sp):
        return False
    sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    sock.settimeout(timeout)
    try:
        sock.connect(sp)
        sock.sendall(b"BACK\n")
        reply = sock.recv(32).decode("utf-8", errors="ignore").strip().upper()
        return reply == "HANDLED"
    except OSError:
        return False
    finally:
        try:
            sock.close()
        except OSError:
            pass


def main() -> int:
    # 1. Dismiss Recent Apps if it is visible
    if send_back_to_daemon("material1-recents"):
        return 0
    # 2. Step back inside App Drawer (popup -> search -> previous tab -> hide)
    if send_back_to_daemon("material1-launcher"):
        return 0
    # 3. Send Escape to the focused app (closes menus, dialogs, and sub-views)
    if shutil.which("wtype"):
        try:
            subprocess.Popen(
                ["wtype", "-k", "Escape"],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            return 0
        except OSError:
            pass
    print("[MDE Back] Install optional 'wtype' to send Back/Escape to non-MDE apps.", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
