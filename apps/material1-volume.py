#!/usr/bin/env python3
"""Volume key helper for MDE 1.0 (uses wpctl, or pactl if wpctl is missing).

Usage: material1-volume.py up|down|mute
"""

from __future__ import annotations

import re
import shutil
import subprocess
import sys
from typing import List

STEP = 5


def volume_commands(action: str, tool: str, current: int = 0) -> List[List[str]]:
    """Return the commands for a volume key press. Raising the volume also unmutes."""
    if tool == "wpctl":
        sink = "@DEFAULT_AUDIO_SINK@"
        return {
            "up": [
                ["wpctl", "set-mute", sink, "0"],
                ["wpctl", "set-volume", "-l", "1.0", sink, f"{STEP}%+"],
            ],
            "down": [["wpctl", "set-volume", sink, f"{STEP}%-"]],
            "mute": [["wpctl", "set-mute", sink, "toggle"]],
        }[action]
    sink = "@DEFAULT_SINK@"
    return {
        "up": [
            ["pactl", "set-sink-mute", sink, "0"],
            ["pactl", "set-sink-volume", sink, f"{min(current + STEP, 100)}%"],
        ],
        "down": [["pactl", "set-sink-volume", sink, f"-{STEP}%"]],
        "mute": [["pactl", "set-sink-mute", sink, "toggle"]],
    }[action]


def pactl_volume() -> int:
    res = subprocess.run(
        ["pactl", "get-sink-volume", "@DEFAULT_SINK@"], capture_output=True, text=True, check=False
    )
    match = re.search(r"(\d+)%", res.stdout)
    return int(match.group(1)) if match else 0


def main() -> int:
    if len(sys.argv) != 2 or sys.argv[1] not in ("up", "down", "mute"):
        print(__doc__, file=sys.stderr)
        return 2
    action = sys.argv[1]
    tool = next((t for t in ("wpctl", "pactl") if shutil.which(t)), None)
    if tool is None:
        print("[MDE Volume] Neither wpctl nor pactl is installed.", file=sys.stderr)
        return 1
    current = pactl_volume() if tool == "pactl" and action == "up" else 0
    return max(subprocess.run(cmd, check=False).returncode for cmd in volume_commands(action, tool, current))


if __name__ == "__main__":
    sys.exit(main())
