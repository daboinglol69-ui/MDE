import importlib.util
import io
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "apps"))
spec = importlib.util.spec_from_file_location("screenshare", ROOT / "apps/material1-screenshare.py")
share = importlib.util.module_from_spec(spec)
spec.loader.exec_module(share)


class TestSources(unittest.TestCase):
    def test_monitor_and_window_lines(self):
        self.assertEqual(share.parse_source("Monitor: DP-1 Dell U2720Q"), ("Screen DP-1", "Dell U2720Q"))
        self.assertEqual(share.parse_source("HDMI-A-1"), ("Screen HDMI-A-1", "Entire screen"))
        self.assertEqual(share.parse_source("Window: notes (v2) (abc123)"), ("notes (v2)", "Window"))

    def test_lines_are_returned_unchanged(self):
        self.assertEqual(share.read_sources(io.StringIO("Monitor: DP-1 X \n\n")), ["Monitor: DP-1 X "])


if __name__ == "__main__":
    unittest.main()
