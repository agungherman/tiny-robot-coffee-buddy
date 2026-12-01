#!/usr/bin/env python3
"""Tiny Robot Coffee Buddy -- a cozy square picture, drawn in code.

This program paints one 1024 x 1024 PNG of the cutest tiny robot buddy
holding a cup of coffee, and writes it to /output/entry.png.

Everything is drawn with plain Python standard library code: a small
scanline rasterizer (ellipses, rounded rectangles, polygons, thick
lines, hearts and sparkles) renders the scene at 2x resolution, then a
box downsample smooths the edges before the picture is encoded as a
PNG by hand (zlib + CRC, no third-party packages, no network, no files
read from outside this program).
"""

import math
import os
import struct
import sys
import zlib

SIZE = 1024          # final picture, square
SS = 2               # supersample factor for smooth edges
W = SIZE * SS        # working canvas width in pixels
OUT_PATH = "/output/entry.png"

# Warm, cozy palette: cream morning light, soft mint robot, terracotta cup.
CREAM_TOP = (255, 246, 232)
CREAM_BOT = (255, 224, 192)
GLOW = (255, 214, 160)
SUN = (255, 205, 130)
ROBOT = (126, 208, 197)       # soft mint teal body
ROBOT_LIGHT = (151, 224, 212)  # lighter head and belly
ROBOT_DARK = (74, 148, 138)    # outline and shading
ROBOT_DEEP = (52, 110, 102)    # darkest accents
CORAL = (232, 112, 84)         # terracotta cup and antenna tip
CORAL_DARK = (198, 84, 60)
CUP_CREAM = (255, 240, 214)
COFFEE = (96, 58, 36)
COFFEE_LIGHT = (146, 94, 58)
INK = (46, 52, 54)             # eyes, mouth, outlines of small things
BLUSH = (244, 143, 133)
SHADOW = (146, 96, 58)
WHITE = (255, 255, 255)
STEAM = (255, 255, 255)
HEART = (238, 110, 115)
GOLD = (247, 183, 84)


# ---------------------------------------------------------------- PNG writer

def _png_chunk(kind, data):
    """One PNG chunk: length, type, data, CRC32."""
    raw = kind + data
    return struct.pack(">I", len(data)) + raw + struct.pack(">I", zlib.crc32(raw) & 0xFFFFFFFF)


def write_png(path, width, height, rgb_rows):
    """Write 8-bit RGB rows (each a bytes object of width * 3) as a PNG."""
    header = b"\x89PNG\r\n\x1a\n"
    ihdr = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    body = b"".join(b"\x00" + row for row in rgb_rows)
    blob = header
    blob += _png_chunk(b"IHDR", ihdr)
    blob += _png_chunk(b"IDAT", zlib.compress(body, 9))
    blob += _png_chunk(b"IEND", b"")
    with open(path, "wb") as handle:
        handle.write(blob)
    return len(blob)


def lerp(a, b, t):
    """Linear blend between two RGB colours."""
    return tuple(int(round(a[i] + (b[i] - a[i]) * t)) for i in range(3))


def clamp(v, lo, hi):
    return lo if v < lo else hi if v > hi else v


# ------------------------------------------------------------ tiny canvas

class Canvas:
    """An RGB buffer in 1024 design coordinates, rendered at 2x."""

    def __init__(self, size=SIZE, ss=SS):
        self.size = size
        self.ss = ss
        self.px = size * ss
        self.buf = bytearray(self.px * self.px * 3)

    def _set(self, x, y, colour, alpha):
        """Blend one working pixel towards a colour."""
        if x < 0 or y < 0 or x >= self.px or y >= self.px:
            return
        i = (y * self.px + x) * 3
        buf = self.buf
        if alpha >= 1.0:
            buf[i] = colour[0]
            buf[i + 1] = colour[1]
            buf[i + 2] = colour[2]
        else:
            inv = 1.0 - alpha
            buf[i] = int(buf[i] * inv + colour[0] * alpha)
            buf[i + 1] = int(buf[i + 1] * inv + colour[1] * alpha)
            buf[i + 2] = int(buf[i + 2] * inv + colour[2] * alpha)

    def span(self, y, x0, x1, colour, alpha=1.0):
        """Fill a horizontal run on one working row."""
        y = int(y)
        if y < 0 or y >= self.px:
            return
        x0 = max(0, int(math.ceil(x0)))
        x1 = min(self.px - 1, int(math.floor(x1)))
        if x1 < x0:
            return
        if alpha >= 1.0:
            base = (y * self.px + x0) * 3
            count = x1 - x0 + 1
            self.buf[base:base + count * 3] = bytes(colour) * count
        else:
            buf = self.buf
            r, g, b = colour
            inv = 1.0 - alpha
            for x in range(x0, x1 + 1):
                i = (y * self.px + x) * 3
                buf[i] = int(buf[i] * inv + r * alpha)
                buf[i + 1] = int(buf[i + 1] * inv + g * alpha)
                buf[i + 2] = int(buf[i + 2] * inv + b * alpha)

    def ellipse(self, cx, cy, rx, ry, colour, alpha=1.0):
        """Filled ellipse; centre and radii in design coordinates."""
        cx, cy, rx, ry = cx * self.ss, cy * self.ss, rx * self.ss, ry * self.ss
        y0 = int(math.ceil(cy - ry))
        y1 = int(math.floor(cy + ry))
        for y in range(y0, y1 + 1):
            dy = (y + 0.5 - cy) / ry
            if abs(dy) >= 1.0:
                continue
            half = rx * math.sqrt(1.0 - dy * dy)
            self.span(y, cx - half, cx + half, colour, alpha)

    def circle(self, cx, cy, r, colour, alpha=1.0):
        self.ellipse(cx, cy, r, r, colour, alpha)

    def rect(self, x0, y0, x1, y1, colour, alpha=1.0):
        x0, y0, x1, y1 = x0 * self.ss, y0 * self.ss, x1 * self.ss, y1 * self.ss
        for y in range(int(math.ceil(y0)), int(math.floor(y1)) + 1):
            self.span(y, x0, x1, colour, alpha)

    def rounded_rect(self, x0, y0, x1, y1, r, colour, alpha=1.0):
        """Filled rectangle with rounded corners, radius in design units."""
        x0, y0, x1, y1, r = (v * self.ss for v in (x0, y0, x1, y1, r))
        top = int(math.ceil(y0))
        bot = int(math.floor(y1))
        for y in range(top, bot + 1):
            cy = y + 0.5
            if cy < y0 + r:
                dy = (y0 + r) - cy
                dx = r * math.sqrt(max(0.0, 1.0 - (dy / r) ** 2))
                self.span(y, x0 + r - dx, x1 - r + dx, colour, alpha)
            elif cy > y1 - r:
                dy = cy - (y1 - r)
                dx = r * math.sqrt(max(0.0, 1.0 - (dy / r) ** 2))
                self.span(y, x0 + r - dx, x1 - r + dx, colour, alpha)
            else:
                self.span(y, x0, x1, colour, alpha)

    def polygon(self, points, colour, alpha=1.0):
        """Filled polygon; points are (x, y) in design coordinates."""
        pts = [(x * self.ss, y * self.ss) for x, y in points]
        if len(pts) < 3:
            return
        ys = [p[1] for p in pts]
        y0 = int(math.ceil(min(ys)))
        y1 = int(math.floor(max(ys)))
        n = len(pts)
        for y in range(y0, y1 + 1):
            cy = y + 0.5
            hits = []
            for i in range(n):
                x1, y1p = pts[i]
                x2, y2p = pts[(i + 1) % n]
                if (y1p <= cy < y2p) or (y2p <= cy < y1p):
                    t = (cy - y1p) / (y2p - y1p)
                    hits.append(x1 + t * (x2 - x1))
            hits.sort()
            for k in range(0, len(hits) - 1, 2):
                self.span(y, hits[k], hits[k + 1], colour, alpha)

    def line(self, x1, y1, x2, y2, width, colour, alpha=1.0):
        """Thick line with round caps, width in design units."""
        dx, dy = x2 - x1, y2 - y1
        length = math.hypot(dx, dy)
        if length < 0.001:
            self.circle(x1, y1, width / 2.0, colour, alpha)
            return
        nx, ny = -dy / length * width / 2.0, dx / length * width / 2.0
        self.polygon(
            [(x1 + nx, y1 + ny), (x2 + nx, y2 + ny),
             (x2 - nx, y2 - ny), (x1 - nx, y1 - ny)],
            colour, alpha,
        )
        self.circle(x1, y1, width / 2.0, colour, alpha)
        self.circle(x2, y2, width / 2.0, colour, alpha)

    def arc(self, cx, cy, r, a0, a1, width, colour, alpha=1.0):
        """Thick arc from angle a0 to a1 (radians, 0 = east, y grows down)."""
        steps = max(4, int(abs(a1 - a0) * r / 6))
        prev = None
        for i in range(steps + 1):
            a = a0 + (a1 - a0) * i / steps
            pt = (cx + r * math.cos(a), cy + r * math.sin(a))
            if prev is not None:
                self.line(prev[0], prev[1], pt[0], pt[1], width, colour, alpha)
            prev = pt

    def heart(self, cx, cy, size, colour, alpha=1.0, tilt=0.0):
        """A little heart, size = half-width in design units."""
        pts = []
        steps = 40
        for i in range(steps):
            t = 2.0 * math.pi * i / steps
            hx = 16.0 * math.sin(t) ** 3
            hy = 13.0 * math.cos(t) - 5.0 * math.cos(2 * t) \
                - 2.0 * math.cos(3 * t) - math.cos(4 * t)
            hx *= size / 16.0
            hy *= -size / 16.0
            if tilt:
                rx = hx * math.cos(tilt) - hy * math.sin(tilt)
                ry = hx * math.sin(tilt) + hy * math.cos(tilt)
                hx, hy = rx, ry
            pts.append((cx + hx, cy + hy))
        self.polygon(pts, colour, alpha)

    def sparkle(self, cx, cy, size, colour, alpha=1.0):
        """A four-point star sparkle."""
        pts = []
        for i in range(8):
            a = math.pi * i / 4.0 - math.pi / 2.0
            r = size if i % 2 == 0 else size * 0.28
            pts.append((cx + r * math.cos(a), cy + r * math.sin(a)))
        self.polygon(pts, colour, alpha)

    def glow(self, cx, cy, r, colour, alpha=0.25, rings=24):
        """Soft radial glow: stacked circles fading outwards."""
        for i in range(rings, 0, -1):
            t = i / rings
            self.circle(cx, cy, r * t, colour, alpha * (1.0 - t) / rings * 6)

    def downsample(self):
        """Average each 2x2 block of working pixels into one final row."""
        rows = []
        px = self.px
        buf = self.buf
        for y in range(SIZE):
            row = bytearray(SIZE * 3)
            y0 = y * SS
            for x in range(SIZE):
                x0 = x * SS
                acc = [0, 0, 0]
                for dy in range(SS):
                    base = ((y0 + dy) * px + x0) * 3
                    for dx in range(SS):
                        i = base + dx * 3
                        acc[0] += buf[i]
                        acc[1] += buf[i + 1]
                        acc[2] += buf[i + 2]
                o = x * 3
                row[o] = acc[0] // 4
                row[o + 1] = acc[1] // 4
                row[o + 2] = acc[2] // 4
            rows.append(bytes(row))
        return rows


# ------------------------------------------------------------- the picture

def paint_background(cv):
    """Warm morning gradient, a soft sun, and tiny floating sparkles."""
    for y in range(cv.px):
        t = y / (cv.px - 1)
        cv.span(y, 0, cv.px - 1, lerp(CREAM_TOP, CREAM_BOT, t))
    cv.glow(512, 300, 430, GLOW, alpha=0.45)
    cv.circle(180, 170, 62, SUN, alpha=0.9)
    cv.circle(180, 170, 44, (255, 226, 170), alpha=0.9)
    cv.sparkle(180, 170, 26, WHITE, alpha=0.85)
    # Gentle polka dots fading towards the edges.
    for (x, y, r, a) in [
        (120, 420, 9, 0.20), (900, 300, 11, 0.18), (860, 620, 8, 0.20),
        (150, 700, 10, 0.16), (930, 830, 9, 0.16), (90, 880, 8, 0.16),
        (760, 130, 8, 0.18), (330, 120, 7, 0.16), (700, 900, 9, 0.14),
        (250, 920, 7, 0.14),
    ]:
        cv.circle(x, y, r, GOLD, alpha=a)
    # Floating sparkles and hearts around the scene.
    for (x, y, s, a) in [
        (140, 300, 12, 0.7), (880, 180, 14, 0.7), (920, 480, 10, 0.6),
        (110, 560, 10, 0.6), (830, 880, 12, 0.55), (200, 850, 9, 0.55),
    ]:
        cv.sparkle(x, y, s, GOLD, alpha=a)
    cv.heart(250, 250, 13, HEART, alpha=0.75, tilt=-0.3)
    cv.heart(790, 330, 11, HEART, alpha=0.65, tilt=0.25)
    cv.heart(850, 700, 14, HEART, alpha=0.7, tilt=0.15)
    cv.heart(170, 640, 10, HEART, alpha=0.6, tilt=-0.2)


def paint_ground(cv):
    """Soft warm shadow pooling under the robot's feet."""
    for i in range(8, 0, -1):
        t = i / 8.0
        cv.ellipse(512, 892, 250 * t, 34 * t, SHADOW, alpha=0.10 * (1.0 - t) + 0.02)
    # Two little coffee beans resting on the floor.
    for (x, y, tilt) in [(300, 872, 0.5), (716, 878, -0.4)]:
        cv.ellipse(x, y, 20, 14, COFFEE, alpha=0.9)
        cv.line(x - 9 * math.cos(tilt), y - 9 * math.sin(tilt),
                x + 9 * math.cos(tilt), y + 9 * math.sin(tilt),
                4, COFFEE_LIGHT, alpha=0.9)


def paint_robot_body(cv):
    """Feet, legs and the rounded mint body with a cream belly panel."""
    # Little feet peeking out under the body.
    cv.rounded_rect(392, 812, 478, 856, 18, ROBOT_DARK)
    cv.rounded_rect(398, 818, 472, 850, 14, ROBOT)
    cv.rounded_rect(546, 812, 632, 856, 18, ROBOT_DARK)
    cv.rounded_rect(552, 818, 626, 850, 14, ROBOT)
    # Short legs.
    cv.rounded_rect(412, 760, 462, 824, 12, ROBOT_DARK)
    cv.rounded_rect(562, 760, 612, 824, 12, ROBOT_DARK)
    # Body: a dark outline first, then the mint fill, so edges stay tidy.
    cv.rounded_rect(336, 486, 688, 832, 78, ROBOT_DARK)
    cv.rounded_rect(344, 494, 680, 824, 70, ROBOT)
    # Soft shading on the body's lower right.
    cv.rounded_rect(560, 700, 680, 824, 60, ROBOT_DARK, alpha=0.18)
    # Cream belly panel where the cup will rest.
    cv.rounded_rect(392, 560, 632, 800, 56, ROBOT_LIGHT)
    cv.rounded_rect(392, 560, 632, 800, 56, WHITE, alpha=0.25)
    # Three little rivet buttons down the belly's edge.
    for y in (600, 648, 696):
        cv.circle(628, y, 7, ROBOT_DARK, alpha=0.55)
        cv.circle(626, y - 2, 3, WHITE, alpha=0.7)


def paint_robot_head(cv):
    """The big friendly head: antenna, ears, eyes, blush and smile."""
    # Antenna with a glowing coral star on top.
    cv.line(512, 252, 512, 176, 10, ROBOT_DARK)
    cv.line(512, 252, 512, 176, 6, ROBOT)
    cv.sparkle(512, 158, 26, CORAL)
    cv.sparkle(512, 158, 15, (255, 160, 140))
    cv.circle(512, 158, 5, WHITE, alpha=0.9)
    # Round side ears with coral centres.
    for x in (300, 724):
        cv.circle(x, 392, 30, ROBOT_DARK)
        cv.circle(x, 392, 22, ROBOT)
        cv.circle(x, 392, 11, CORAL)
        cv.circle(x - 3, 389, 4, WHITE, alpha=0.8)
    # Head: dark outline, then the lighter mint face.
    cv.rounded_rect(306, 246, 718, 512, 92, ROBOT_DARK)
    cv.rounded_rect(314, 254, 710, 504, 84, ROBOT_LIGHT)
    # A gentle shine across the top of the head.
    cv.ellipse(512, 268, 170, 34, WHITE, alpha=0.18)
    # Big sparkling eyes.
    for x in (428, 596):
        cv.ellipse(x, 382, 46, 54, INK)
        cv.ellipse(x, 376, 40, 48, (64, 74, 78))
        cv.circle(x - 16, 360, 15, WHITE)
        cv.circle(x + 14, 392, 7, WHITE, alpha=0.9)
    # Rosy cheeks.
    for x in (368, 656):
        cv.ellipse(x, 452, 30, 18, BLUSH, alpha=0.85)
        cv.ellipse(x, 450, 20, 11, (248, 170, 158), alpha=0.8)
    # A small happy open smile.
    cv.arc(512, 428, 34, 0.15 * math.pi, 0.85 * math.pi, 9, INK)
    cv.ellipse(512, 462, 12, 6, (214, 92, 96))


def paint_arms_and_cup(cv):
    """Both little arms wrapped around a warm terracotta coffee cup."""
    # Arms reach in from the sides, drawn before the cup so the cup
    # sits in front of the hands.
    for (sx, sy, ex, ey) in [(352, 606, 452, 690), (672, 606, 572, 690)]:
        cv.line(sx, sy, ex, ey, 46, ROBOT_DARK)
        cv.line(sx, sy, ex, ey, 36, ROBOT)
    # Little round hands gripping the cup's sides.
    for x in (448, 576):
        cv.circle(x, 692, 26, ROBOT_DARK)
        cv.circle(x, 692, 20, ROBOT)
        cv.circle(x - 5, 686, 6, WHITE, alpha=0.5)
    # Cup: terracotta, slightly wider at the top, with a cream band.
    cv.polygon([(444, 606), (580, 606), (564, 762), (460, 762)],
               CORAL_DARK)
    cv.polygon([(450, 612), (574, 612), (560, 756), (464, 756)], CORAL)
    cv.polygon([(447, 648), (577, 648), (573, 684), (451, 684)], CUP_CREAM)
    cv.polygon([(447, 648), (577, 648), (575, 662), (449, 662)],
               (255, 250, 232))
    # Cup handle on the right.
    cv.arc(578, 684, 34, -0.45 * math.pi, 0.45 * math.pi, 16, CORAL_DARK)
    cv.arc(578, 684, 34, -0.45 * math.pi, 0.45 * math.pi, 10, CORAL)
    # Hot coffee surface with a little heart in the foam.
    cv.ellipse(512, 614, 58, 14, COFFEE)
    cv.ellipse(512, 612, 52, 11, COFFEE_LIGHT)
    cv.heart(512, 612, 9, (255, 214, 196), alpha=0.95)
    # Saucer the cup rests on.
    cv.ellipse(512, 768, 92, 14, CORAL_DARK)
    cv.ellipse(512, 764, 92, 12, CUP_CREAM)
    cv.ellipse(512, 762, 70, 8, (255, 250, 232))


def paint_steam(cv):
    """Two lazy curls of steam rising from the hot coffee."""
    for (cx, phase, height) in [(486, 0.0, 96), (540, 1.4, 110)]:
        prev = None
        steps = 26
        for i in range(steps + 1):
            t = i / steps
            y = 596 - t * height
            x = cx + 14.0 * math.sin(t * 4.4 + phase) * (0.4 + 0.6 * t)
            if prev is not None:
                width = 9.0 * (1.0 - 0.55 * t)
                cv.line(prev[0], prev[1], x, y, width, STEAM,
                        alpha=0.7 * (1.0 - t))
            prev = (x, y)


def draw():
    """Paint the whole scene and return the finished 1024 x 1024 rows."""
    cv = Canvas()
    paint_background(cv)
    paint_ground(cv)
    paint_robot_body(cv)
    paint_robot_head(cv)
    paint_arms_and_cup(cv)
    paint_steam(cv)
    # One last sparkle above the antenna, like a happy thought.
    cv.sparkle(600, 140, 13, GOLD, alpha=0.8)
    cv.heart(430, 150, 10, HEART, alpha=0.7, tilt=0.2)
    return cv.downsample()


def main():
    rows = draw()
    os.makedirs(os.path.dirname(OUT_PATH), exist_ok=True)
    size = write_png(OUT_PATH, SIZE, SIZE, rows)
    print(f"wrote {OUT_PATH} ({SIZE}x{SIZE}, {size} bytes)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
