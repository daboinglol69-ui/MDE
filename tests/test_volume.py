"""Headless tests for the volume key helper and its labwc keybinds."""

from __future__ import annotations

import importlib.util
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
_spec = importlib.util.spec_from_file_location("mde_volume", ROOT / "apps/material1-volume.py")
volume = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(volume)


class TestVolume(unittest.TestCase):
    def test_raise_unmutes_and_never_exceeds_100(self):
        for tool in ("wpctl", "pactl"):
            unmute, _raise = volume.volume_commands("up", tool, 98)
            self.assertEqual(unmute[-1], "0")
        self.assertEqual(volume.volume_commands("up", "pactl", 98)[1][-1], "100%")
        self.assertIn("1.0", volume.volume_commands("up", "wpctl")[1])

    def test_volume_keys_call_the_helper(self):
        root = ET.parse(ROOT / "config/labwc/rc.xml").getroot()
        cmds = {k.get("key"): k.find("action").get("command") for k in root.iter("keybind")}
        for key, action in (("XF86AudioRaiseVolume", "up"), ("XF86AudioLowerVolume", "down"), ("XF86AudioMute", "mute")):
            self.assertIn(f"material1-volume.py {action}", cmds[key])


if __name__ == "__main__":
    unittest.main()
