#!/usr/bin/env python3
"""MDEgears — Material Design 1 version of glxgears (terminal-only launch).

Run from MDE Terminal (or any terminal) with:
  mdegears
  # or: python3 ~/.local/share/material1-apps/material1-mdegears.py

Keys:
  1 - 5   Switch Material Design 1 gear color palette (materialui.co/colors)
  Space   Pause / resume rotation
  + / -   Speed up / slow down rotation
  Q / Esc Quit
"""

from __future__ import annotations

import argparse
import math
import os
import sys
import time
from typing import Dict, List, Tuple

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
if SCRIPT_DIR not in sys.path:
    sys.path.insert(0, SCRIPT_DIR)

# Material Design 1 palettes from https://materialui.co/colors
GEAR_PALETTES: Dict[str, Dict] = {
    "1": {
        "name": "Classic RGB",
        "bg": "#263238",        # Blue Grey 900
        "gears": ("#F44336", "#4CAF50", "#2196F3"),     # Red 500, Green 500, Blue 500
        "shadows": ("#D32F2F", "#388E3C", "#1976D2"),   # 700 shades
        "accent": "#FFFFFF",
    },
    "2": {
        "name": "Indigo & Pink",
        "bg": "#1A237E",        # Indigo 900
        "gears": ("#3F51B5", "#FF4081", "#03A9F4"),     # Indigo 500, Pink A200, Light Blue 500
        "shadows": ("#303F9F", "#C51162", "#0288D1"),
        "accent": "#C5CAE9",
    },
    "3": {
        "name": "Amber & Orange",
        "bg": "#3E2723",        # Brown 900
        "gears": ("#FFC107", "#FF9800", "#FF5722"),     # Amber 500, Orange 500, Deep Orange 500
        "shadows": ("#FFA000", "#F57C00", "#E64A19"),
        "accent": "#FFF8E1",
    },
    "4": {
        "name": "Teal & Cyan",
        "bg": "#004D40",        # Teal 900
        "gears": ("#009688", "#00BCD4", "#8BC34A"),     # Teal 500, Cyan 500, Light Green 500
        "shadows": ("#00796B", "#0097A7", "#689F38"),
        "accent": "#E0F2F1",
    },
    "5": {
        "name": "Deep Purple",
        "bg": "#311B92",        # Deep Purple 900
        "gears": ("#673AB7", "#9C27B0", "#FFD740"),     # Deep Purple 500, Purple 500, Amber A200
        "shadows": ("#512DA8", "#7B1FA2", "#FFC400"),
        "accent": "#EDE7F6",
    },
}

# Interlocking gear specs: (teeth, pitch_radius, inner_hole_radius)
GEAR_SPECS: List[Tuple[int, float, float]] = [
    (20, 96.0, 22.0),   # Gear 0: large (red/primary)
    (10, 48.0, 12.0),   # Gear 1: small upper (green/secondary)
    (10, 48.0, 16.0),   # Gear 2: small right (blue/tertiary)
]


def hex_to_rgb(hex_color: str) -> Tuple[float, float, float]:
    """Convert #RRGGBB into normalized (r, g, b) floats in [0.0, 1.0]."""
    h = hex_color.lstrip("#")
    return (int(h[0:2], 16) / 255.0, int(h[2:4], 16) / 255.0, int(h[4:6], 16) / 255.0)


def gear_tooth_polygon(
    teeth: int,
    pitch_radius: float,
    tooth_depth: float = 14.0,
    angle_offset: float = 0.0,
) -> List[Tuple[float, float]]:
    """Generate (x, y) polygon vertices for an involute-style flat MD1 gear."""
    r_inner = pitch_radius - tooth_depth * 0.55
    r_outer = pitch_radius + tooth_depth * 0.45
    step = (2.0 * math.pi) / teeth
    pts: List[Tuple[float, float]] = []
    for i in range(teeth):
        a0 = angle_offset + i * step
        a1 = a0 + step * 0.16
        a2 = a0 + step * 0.30
        a3 = a0 + step * 0.56
        a4 = a0 + step * 0.70
        pts.extend([
            (r_inner * math.cos(a0), r_inner * math.sin(a0)),
            (r_inner * math.cos(a1), r_inner * math.sin(a1)),
            (r_outer * math.cos(a2), r_outer * math.sin(a2)),
            (r_outer * math.cos(a3), r_outer * math.sin(a3)),
            (r_inner * math.cos(a4), r_inner * math.sin(a4)),
        ])
    return pts


def compute_gear_angles(base_angle_deg: float) -> Tuple[float, float, float]:
    """Return synchronized rotation angles (radians) for the 3 interlocking gears."""
    a0 = math.radians(base_angle_deg)
    a1 = -2.0 * a0 - math.radians(9.0)
    a2 = -2.0 * a0 - math.radians(25.0)
    return (a0, a1, a2)


def get_palette(key: str) -> Dict:
    return GEAR_PALETTES.get(key, GEAR_PALETTES["1"])


def main() -> None:
    parser = argparse.ArgumentParser(description="MDEgears — Material Design 1 glxgears (terminal-only)")
    parser.add_argument("--palette", choices=sorted(GEAR_PALETTES.keys()), default="1", help="Initial color palette (1-5)")
    parser.add_argument("--headless-frames", type=int, default=0, help="Run N geometry steps without opening a window and print FPS")
    args = parser.parse_args()

    if args.headless_frames > 0:
        t0 = time.monotonic()
        angle = 0.0
        for _ in range(args.headless_frames):
            angle = (angle + 1.5) % 360.0
            a0, a1, a2 = compute_gear_angles(angle)
            for (teeth, r, _hole), ang in zip(GEAR_SPECS, (a0, a1, a2)):
                gear_tooth_polygon(teeth, r, angle_offset=ang)
        dt = max(1e-6, time.monotonic() - t0)
        print(f"{args.headless_frames} frames in {dt:.3f} seconds = {args.headless_frames / dt:.1f} FPS (headless)")
        return

    from material1_ui import set_app_identity

    set_app_identity("material1-mdegears")
    from gi.repository import Gdk, GLib, Gtk

    class MDEgearsWindow(Gtk.Window):
        def __init__(self, initial_palette: str = "1"):
            super().__init__(title="MDEgears")
            self.set_wmclass("material1-mdegears", "material1-mdegears")
            self.set_default_size(560, 440)
            self._palette_key = initial_palette
            self._angle = 0.0
            self._speed = 70.0  # degrees per second for main gear
            self._paused = False
            self._last_tick = time.monotonic()
            self._fps_t0 = self._last_tick
            self._fps_frames = 0
            self._fps_display = 0.0

            self.area = Gtk.DrawingArea()
            self.area.connect("draw", self._on_draw)
            self.add(self.area)

            self.connect("key-press-event", self._on_key_press)
            self.connect("destroy", Gtk.main_quit)

            # ~60 FPS animation tick
            self._timer = GLib.timeout_add(16, self._on_tick)

            p = get_palette(self._palette_key)
            print(f"MDEgears started — Palette [{self._palette_key}] {p['name']} (press 1-5 to switch colors, Space to pause, Q to quit)")
            sys.stdout.flush()

        def _on_key_press(self, _win, event) -> bool:
            key = Gdk.keyval_name(event.keyval) or ""
            if key in GEAR_PALETTES:
                self._palette_key = key
                p = get_palette(key)
                print(f"Palette [{key}]: {p['name']}")
                sys.stdout.flush()
                self.area.queue_draw()
                return True
            if key == "space":
                self._paused = not self._paused
                return True
            if key in ("plus", "equal", "KP_Add"):
                self._speed = min(240.0, self._speed + 20.0)
                return True
            if key in ("minus", "underscore", "KP_Subtract"):
                self._speed = max(10.0, self._speed - 20.0)
                return True
            if key.lower() in ("q", "escape"):
                Gtk.main_quit()
                return True
            return False

        def _on_tick(self) -> bool:
            now = time.monotonic()
            dt = now - self._last_tick
            self._last_tick = now
            if not self._paused:
                self._angle = (self._angle + self._speed * dt) % 360.0
            self._fps_frames += 1
            elapsed = now - self._fps_t0
            if elapsed >= 5.0:
                self._fps_display = self._fps_frames / elapsed
                print(f"{self._fps_frames} frames in {elapsed:.1f} seconds = {self._fps_display:.3f} FPS")
                sys.stdout.flush()
                self._fps_t0 = now
                self._fps_frames = 0
            self.area.queue_draw()
            return True

        def _draw_gear(self, cr, cx: float, cy: float, teeth: int, pitch_r: float, hole_r: float, angle: float, fill_hex: str, shadow_hex: str) -> None:
            pts = gear_tooth_polygon(teeth, pitch_r, tooth_depth=14.0, angle_offset=angle)
            # MD1 elevation shadow
            cr.save()
            cr.translate(cx + 0, cy + 7)
            cr.set_source_rgba(0, 0, 0, 0.34)
            cr.move_to(*pts[0])
            for x, y in pts[1:]:
                cr.line_to(x, y)
            cr.close_path()
            cr.arc_negative(0, 0, hole_r, 2 * math.pi, 0)
            cr.fill()
            cr.restore()

            # Beveled 700-shade rim underneath for classic glxgears depth feel
            sr, sg, sb = hex_to_rgb(shadow_hex)
            cr.save()
            cr.translate(cx, cy + 3)
            cr.set_source_rgb(sr, sg, sb)
            cr.move_to(*pts[0])
            for x, y in pts[1:]:
                cr.line_to(x, y)
            cr.close_path()
            cr.arc_negative(0, 0, hole_r, 2 * math.pi, 0)
            cr.fill()
            cr.restore()

            # Primary 500-shade gear face
            fr, fg, fb = hex_to_rgb(fill_hex)
            cr.save()
            cr.translate(cx, cy)
            cr.set_source_rgb(fr, fg, fb)
            cr.move_to(*pts[0])
            for x, y in pts[1:]:
                cr.line_to(x, y)
            cr.close_path()
            cr.arc_negative(0, 0, hole_r, 2 * math.pi, 0)
            cr.fill()

            # Subtle recessed ring accent
            cr.set_source_rgba(0, 0, 0, 0.16)
            cr.set_line_width(4.0)
            cr.arc(0, 0, pitch_r * 0.62, 0, 2 * math.pi)
            cr.stroke()
            cr.restore()

        def _on_draw(self, widget, cr) -> bool:
            alloc = widget.get_allocation()
            w, h = alloc.width, alloc.height
            pal = get_palette(self._palette_key)

            br, bg, bb = hex_to_rgb(pal["bg"])
            cr.set_source_rgb(br, bg, bb)
            cr.paint()

            # Fit gear cluster smoothly to any window size
            scale = min(w / 460.0, h / 380.0)
            cr.save()
            cr.translate(w * 0.5, h * 0.52)
            cr.scale(scale, scale)

            # Positions matching classic glxgears meshing
            positions = [
                (-56.0, 42.0),     # Gear 0 (large)
                (-56.0, -102.0),   # Gear 1 (upper)
                (88.0, 42.0),      # Gear 2 (right)
            ]
            angles = compute_gear_angles(self._angle)
            for idx in range(3):
                teeth, r, hole = GEAR_SPECS[idx]
                gx, gy = positions[idx]
                self._draw_gear(
                    cr, gx, gy, teeth, r, hole, angles[idx],
                    pal["gears"][idx], pal["shadows"][idx],
                )
            cr.restore()

            # Minimal HUD text in top-left
            ar, ag, ab = hex_to_rgb(pal["accent"])
            cr.set_source_rgba(ar, ag, ab, 0.90)
            cr.select_font_face("Roboto", 0, 1)
            cr.set_font_size(13)
            fps_txt = f"{self._fps_display:.1f} FPS" if self._fps_display > 0 else "measuring..."
            cr.move_to(14, 22)
            cr.show_text(f"MDEgears  •  [{self._palette_key}] {pal['name']}  •  {fps_txt}")
            cr.set_font_size(11)
            cr.set_source_rgba(ar, ag, ab, 0.65)
            cr.move_to(14, h - 12)
            cr.show_text("Keys: 1-5 colors  •  Space pause  •  +/- speed  •  Q quit")
            return False

    win = MDEgearsWindow(args.palette)
    win.show_all()
    Gtk.main()


if __name__ == "__main__":
    main()
