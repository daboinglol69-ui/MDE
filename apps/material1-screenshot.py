#!/usr/bin/env python3
"""Material Design 1 Screenshot helper for MDE 1.0 (Wayland).

Usage:
  material1-screenshot.py           # Capture full screen
  material1-screenshot.py --region  # Capture selected region (requires slurp)
"""

from __future__ import annotations

import datetime
import os
import shutil
import subprocess
import sys
from pathlib import Path


def notify(title: str, body: str, urgency: str = "normal") -> None:
    if shutil.which("notify-send"):
        try:
            subprocess.Popen(
                ["notify-send", "-u", urgency, "-a", "MDE Screenshot", title, body],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            return
        except OSError:
            pass
    print(f"[MDE Screenshot] {title}: {body}", file=sys.stderr)


def copy_png_to_clipboard(path: Path) -> bool:
    if not shutil.which("wl-copy"):
        return False
    try:
        with open(path, "rb") as f:
            res = subprocess.run(
                ["wl-copy", "--type", "image/png"],
                stdin=f,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=3,
                check=False,
            )
        return res.returncode == 0
    except Exception:
        return False


def main() -> int:
    if not shutil.which("grim"):
        notify("Screenshot failed", "Install 'grim' to capture screenshots on Wayland.", "critical")
        return 1

    region = "--region" in sys.argv
    out_dir = Path.home() / "Pictures" / "Screenshots"
    out_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
    out_path = out_dir / f"mde-{stamp}.png"

    cmd = ["grim"]
    if region:
        if not shutil.which("slurp"):
            notify("Region tool missing", "Install 'slurp' for region capture. Capturing full screen instead.")
        else:
            sel = subprocess.run(["slurp"], capture_output=True, text=True, check=False)
            geom = sel.stdout.strip()
            if sel.returncode != 0 or not geom:
                return 0
            cmd.extend(["-g", geom])

    cmd.append(str(out_path))
    res = subprocess.run(cmd, capture_output=True, text=True, check=False)
    if res.returncode != 0 or not out_path.is_file():
        notify("Screenshot failed", res.stderr.strip() or "grim returned an error.", "critical")
        return 1

    copied = copy_png_to_clipboard(out_path)
    extra = " (copied to clipboard)" if copied else ""
    notify("Screenshot saved", f"{out_path}{extra}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
