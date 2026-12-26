#!/usr/bin/env python3
"""Eight Arms, One Ramen Pot.

A focused octopus chef runs a busy ramen counter, drawn entirely with
procedural vector shapes and encoded as a PNG using only the Python
standard library (zlib + struct). Rendered at 2x and downsampled for
clean anti-aliased edges. Deterministic: every run is byte-identical.
"""
import math
import os
import struct
import zlib

S = 2                      # supersample factor
W = H = 1024               # logical canvas
PW = PH = W * S            # physical canvas

# ---------- palette ----------
INK      = (43, 24, 20)
WALL_TOP = (23, 58, 56)
WALL_BOT = (84, 48, 32)
WOOD     = (146, 90, 52)
WOOD_D   = (96, 54, 32)
WOOD_L   = (186, 128, 78)
CREAM    = (252, 240, 216)
PAPER    = (250, 244, 228)
RED      = (205, 52, 44)
RED_D    = (158, 36, 34)
ORANGE   = (238, 128, 52)
GLOW     = (255, 184, 84)
OCTO     = (232, 104, 74)
OCTO_D   = (196, 76, 52)
OCTO_L   = (248, 158, 120)
SUCKER   = (255, 222, 190)
COAT     = (36, 80, 107)
COAT_D   = (26, 60, 82)
BROTH    = (242, 176, 74)
BROTH_L  = (252, 204, 110)
NOODLE   = (250, 216, 120)
NOODLE_D = (222, 172, 76)
GREEN    = (92, 168, 84)
GREEN_D  = (38, 92, 62)
STEAM    = (255, 246, 230)
STEAM_D  = (226, 214, 196)
METAL    = (122, 128, 138)
METAL_D  = (78, 84, 96)
METAL_L  = (176, 184, 196)
DARKFG   = (42, 26, 34)


def mix(a, b, t):
    return tuple(int(a[i] + (b[i] - a[i]) * t) for i in range(3))


class Canvas:
    def __init__(self):
        self.buf = bytearray(PW * PH * 3)

    def _row(self, y, x0, x1, color):
        if y < 0 or y >= PH:
            return
        x0 = max(0, x0); x1 = min(PW - 1, x1)
        if x1 < x0:
            return
        i = (y * PW + x0) * 3
        self.buf[i:i + (x1 - x0 + 1) * 3] = bytes(color) * (x1 - x0 + 1)

    def rect(self, x, y, w, h, color):
        x0, y0 = int(x * S), int(y * S)
        x1, y1 = int((x + w) * S) - 1, int((y + h) * S) - 1
        for yy in range(y0, y1 + 1):
            self._row(yy, x0, x1, color)

    def ellipse(self, cx, cy, rx, ry, color):
        cx, cy, rx, ry = cx * S, cy * S, rx * S, ry * S
        y0, y1 = int(cy - ry), int(cy + ry)
        for yy in range(y0, y1 + 1):
            t = (yy - cy) / ry
            if abs(t) > 1:
                continue
            dx = rx * math.sqrt(1 - t * t)
            self._row(yy, int(cx - dx), int(cx + dx), color)

    def circle(self, cx, cy, r, color):
        self.ellipse(cx, cy, r, r, color)

    def polygon(self, pts, color):
        pts = [(x * S, y * S) for x, y in pts]
        ys = [p[1] for p in pts]
        for yy in range(int(min(ys)), int(max(ys)) + 1):
            xs = []
            n = len(pts)
            for i in range(n):
                x1, y1 = pts[i]; x2, y2 = pts[(i + 1) % n]
                if (y1 <= yy < y2) or (y2 <= yy < y1):
                    xs.append(x1 + (yy - y1) * (x2 - x1) / (y2 - y1))
            xs.sort()
            for i in range(0, len(xs) - 1, 2):
                self._row(yy, int(xs[i]), int(xs[i + 1]), color)

    def rounded_rect(self, x, y, w, h, r, color):
        self.rect(x + r, y, w - 2 * r, h, color)
        self.rect(x, y + r, w, h - 2 * r, color)
        for cx, cy in ((x + r, y + r), (x + w - r, y + r),
                       (x + r, y + h - r), (x + w - r, y + h - r)):
            self.circle(cx, cy, r, color)

    def line(self, p1, p2, width, color):
        dist = math.hypot(p2[0] - p1[0], p2[1] - p1[1])
        steps = max(2, int(dist / max(2.0, width * 0.35)))
        for i in range(steps + 1):
            t = i / steps
            self.circle(p1[0] + (p2[0] - p1[0]) * t,
                        p1[1] + (p2[1] - p1[1]) * t, width / 2, color)

    def polyline(self, pts, width, color):
        for a, b in zip(pts, pts[1:]):
            self.line(a, b, width, color)

    def bezier_pts(self, p0, p1, p2, p3, n=48):
        pts = []
        for i in range(n + 1):
            t = i / n; u = 1 - t
            pts.append((
                u**3 * p0[0] + 3 * u * u * t * p1[0] + 3 * u * t * t * p2[0] + t**3 * p3[0],
                u**3 * p0[1] + 3 * u * u * t * p1[1] + 3 * u * t * t * p2[1] + t**3 * p3[1]))
        return pts

    def tapered(self, pts, r0, r1, color, ox=0.0, oy=0.0):
        n = len(pts) - 1
        for i, (x, y) in enumerate(pts):
            r = r0 + (r1 - r0) * (i / n)
            self.circle(x + ox, y + oy, r, color)

    def arc(self, cx, cy, r, a0, a1, width, color):
        steps = max(8, int(abs(a1 - a0) * r / 6))
        prev = None
        for i in range(steps + 1):
            a = a0 + (a1 - a0) * i / steps
            p = (cx + r * math.cos(a), cy + r * math.sin(a))
            if prev:
                self.line(prev, p, width, color)
            prev = p


C = Canvas()


def tentacle(p0, p1, p2, p3, r0=34, r1=17):
    """One octopus arm: dark outline, coral body, highlight, suckers."""
    pts = C.bezier_pts(p0, p1, p2, p3, 56)
    C.tapered(pts, r0 + 5, r1 + 5, INK)
    C.tapered(pts, r0, r1, OCTO)
    C.tapered(pts, r0 * 0.42, r1 * 0.42, OCTO_L, ox=-r0 * 0.34, oy=-r0 * 0.34)
    # suckers along the underside
    for i in range(10, 54, 7):
        x, y = pts[i]
        r = r0 + (r1 - r0) * (i / 56)
        C.circle(x + r * 0.38, y + r * 0.42, max(4.5, r * 0.30), SUCKER)
        C.circle(x + r * 0.38, y + r * 0.42, max(2.2, r * 0.15), OCTO_D)
    return pts[-1]


def steam(cx, cy, height=150, sway=26, width=15):
    """A curl of steam as soft overlapping puffs, fading as it rises."""
    pts = C.bezier_pts((cx, cy), (cx - sway, cy - height * 0.35),
                       (cx + sway, cy - height * 0.7), (cx - sway * 0.4, cy - height), 60)
    for i in range(0, 61, 3):
        t = i / 60
        x, y = pts[i]
        r = width * (0.85 + 0.65 * math.sin(t * math.pi)) * (1 - 0.30 * t)
        C.circle(x, y, r, mix(STEAM_D, (206, 188, 164), t * 0.55))
    for i in range(0, 61, 3):
        t = i / 60
        x, y = pts[i]
        r = width * (0.85 + 0.65 * math.sin(t * math.pi)) * (1 - 0.30 * t)
        C.circle(x - 2, y - 2, r * 0.80, mix(STEAM, (222, 204, 178), t * 0.5))


def sparkle(cx, cy, r, color=CREAM):
    C.polygon([(cx, cy - r), (cx + r * 0.28, cy - r * 0.28), (cx + r, cy),
               (cx + r * 0.28, cy + r * 0.28), (cx, cy + r),
               (cx - r * 0.28, cy + r * 0.28), (cx - r, cy),
               (cx - r * 0.28, cy - r * 0.28)], color)


def bowl(cx, cy, w, body=RED, rim=CREAM, toppings=True):
    """Ramen bowl: rim at cy, body below. Returns broth centre."""
    h = w * 0.42
    # body
    for i in range(41):
        t = i / 40
        y = cy + t * h
        half = (w / 2) * math.sqrt(max(0.02, 1 - (t * 1.06) ** 2))
        C.rect(cx - half - 4, y - 3, 2 * half + 8, 7, INK)
    for i in range(41):
        t = i / 40
        y = cy + t * h
        half = (w / 2) * math.sqrt(max(0.02, 1 - (t * 1.06) ** 2))
        C.rect(cx - half, y - 3, 2 * half, 7, body)
    # foot + stripe
    C.rounded_rect(cx - w * 0.20, cy + h - 4, w * 0.40, 16, 6, INK)
    C.rounded_rect(cx - w * 0.17, cy + h - 2, w * 0.34, 12, 5, body)
    C.arc(cx, cy - w * 0.02, w * 0.40, math.radians(25), math.radians(155), 7, rim)
    # broth
    C.ellipse(cx, cy, w / 2 + 5, w * 0.155 + 5, INK)
    C.ellipse(cx, cy, w / 2, w * 0.155, BROTH)
    C.ellipse(cx - w * 0.10, cy - 3, w * 0.34, w * 0.10, BROTH_L)
    if toppings:
        # noodle swirls
        for dx, dy, r in ((-0.22, 0.01, 0.13), (0.05, 0.05, 0.15), (0.26, -0.02, 0.11)):
            C.arc(cx + dx * w, cy + dy * w, r * w, math.radians(200), math.radians(520), 6, NOODLE)
        # egg half
        ex, ey = cx - w * 0.30, cy - w * 0.045
        C.ellipse(ex, ey, w * 0.115, w * 0.085, INK)
        C.ellipse(ex, ey, w * 0.105, w * 0.075, PAPER)
        C.circle(ex, ey, w * 0.048, ORANGE)
        C.circle(ex - w * 0.015, ey - w * 0.015, w * 0.016, GLOW)
        # narutomaki swirl
        nx, ny = cx + w * 0.30, cy + w * 0.02
        C.circle(nx, ny, w * 0.085, INK)
        C.circle(nx, ny, w * 0.075, PAPER)
        C.arc(nx, ny, w * 0.042, math.radians(0), math.radians(300), 6, (240, 130, 160))
        C.circle(nx, ny, w * 0.018, (240, 130, 160))
        # nori sheet
        C.polygon([(cx + w * 0.10, cy - w * 0.16), (cx + w * 0.30, cy - w * 0.20),
                   (cx + w * 0.32, cy - w * 0.02), (cx + w * 0.12, cy + w * 0.01)], GREEN_D)
        # green onions
        for dx, dy in ((-0.08, -0.05), (0.14, 0.07), (-0.36, 0.05), (0.02, -0.08), (0.38, 0.06)):
            C.circle(cx + dx * w, cy + dy * w, 6, GREEN)
            C.circle(cx + dx * w, cy + dy * w, 2.6, CREAM)
    return cy


FONT = {
    'R': ["11110", "10001", "10001", "11110", "10100", "10010", "10001"],
    'A': ["01110", "10001", "10001", "11111", "10001", "10001", "10001"],
    'M': ["10001", "11011", "10101", "10101", "10001", "10001", "10001"],
    'E': ["11111", "10000", "10000", "11110", "10000", "10000", "11111"],
    'N': ["10001", "11001", "10101", "10011", "10001", "10001", "10001"],
    '!': ["00100", "00100", "00100", "00100", "00100", "00000", "00100"],
}


def text(cx, cy, s, cell, color):
    w = len(s) * 6 * cell - cell
    x = cx - w / 2
    for ch in s:
        glyph = FONT[ch]
        for r, row in enumerate(glyph):
            for c, bit in enumerate(row):
                if bit == '1':
                    C.rounded_rect(x + c * cell, cy + r * cell, cell * 0.92, cell * 0.92,
                                   cell * 0.3, color)
        x += 6 * cell


def lantern(cx, cy, r):
    for i in range(14, 0, -1):
        C.circle(cx, cy, r * (0.9 + i * 0.13),
                 mix(WALL_TOP, GLOW, 0.34 * (1 - i / 15) ** 1.5))
    C.line((cx, 0), (cx, cy - r), 5, INK)
    C.ellipse(cx, cy, r * 0.82 + 5, r + 5, INK)
    C.ellipse(cx, cy, r * 0.82, r, RED)
    C.ellipse(cx - r * 0.22, cy - r * 0.18, r * 0.42, r * 0.62, ORANGE)
    for t in (-0.55, -0.28, 0.0, 0.28, 0.55):
        C.arc(cx, cy, r * (0.82 - abs(t) * 0.1), math.radians(90 + t * 160),
              math.radians(270 - t * 160), 4, RED_D)
    C.rect(cx - r * 0.34, cy - r - 12, r * 0.68, 14, INK)
    C.rect(cx - r * 0.34, cy + r - 2, r * 0.68, 14, INK)
    C.line((cx, cy + r + 12), (cx, cy + r + 44), 4, GLOW)
    C.polygon([(cx - 9, cy + r + 44), (cx + 9, cy + r + 44), (cx, cy + r + 78)], GLOW)


def draw():
    # ---- background wall ----
    for y in range(H):
        C.rect(0, y, W, 1, mix(WALL_TOP, WALL_BOT, y / H))
    for x in range(64, W, 128):                     # wall panels
        C.rect(x, 0, 4, 760, mix(WALL_TOP, INK, 0.35))
    # warm halo behind the chef, in fine steps so it glows, not rings
    for i in range(26, 0, -1):
        C.circle(512, 470, 150 + i * 13,
                 mix(mix(WALL_TOP, WALL_BOT, 0.45), GLOW, 0.30 * (1 - i / 27) ** 1.6))

    lantern(118, 128, 62)
    lantern(906, 128, 62)

    # ---- shelves with jars and stacked bowls (over the lantern glow) ----
    for sx, flip in ((36, 1), (988, -1)):
        C.rounded_rect(min(sx, sx + flip * 240), 268, 240, 16, 6, WOOD_D)
        C.rounded_rect(min(sx, sx + flip * 240), 262, 240, 10, 5, WOOD)
        for i, (jw, jh, col) in enumerate(((44, 74, (214, 164, 92)),
                                           (36, 58, (150, 190, 170)),
                                           (50, 84, (206, 110, 84)))):
            jx = sx + flip * (34 + i * 74)
            C.rounded_rect(jx - jw / 2, 262 - jh, jw, jh, 10, INK)
            C.rounded_rect(jx - jw / 2 + 4, 262 - jh + 4, jw - 8, jh - 8, 8, col)
            C.rect(jx - jw / 2 + 2, 262 - jh - 10, jw - 4, 12, WOOD_D)
            C.rect(jx - jw / 4, 262 - jh * 0.62, jw / 2, jh * 0.34, PAPER)
        # stacked bowls on the lower shelf line
        bx = sx + flip * 120
        for i in range(3):
            C.ellipse(bx, 356 - i * 20, 56, 17, INK)
            C.ellipse(bx, 352 - i * 20, 52, 15, (240, 232, 214) if i % 2 else COAT)
        C.rounded_rect(min(sx, sx + flip * 240), 372, 240, 14, 6, WOOD_D)

    # ---- sign ----
    C.rounded_rect(322, 34, 380, 104, 18, INK)
    C.rounded_rect(330, 42, 364, 88, 14, RED_D)
    C.rounded_rect(330, 42, 364, 44, 14, RED)
    text(512, 58, "RAMEN!", 8.6, CREAM)

    # ---- back arms (behind body): ticket, ladle, chopsticks, kettle ----
    # arm 8: upper right, holding the order ticket high
    tentacle((640, 560), (800, 470), (880, 420), (862, 330), 32, 16)
    # arm 1: upper left, ladle raised to pour (routed clear of the head)
    tentacle((384, 560), (210, 540), (205, 420), (302, 466), 32, 16)
    # arm 2: left, chopsticks lifting noodles (tip clear of the face)
    tentacle((370, 630), (205, 640), (180, 500), (248, 438), 33, 17)
    # arm 7: right, kettle pouring
    tentacle((654, 620), (810, 610), (850, 560), (818, 508), 33, 17)

    # ---- body: coat, apron ----
    C.ellipse(512, 640, 196, 186, INK)
    C.ellipse(512, 640, 188, 178, COAT)
    C.ellipse(512, 612, 168, 150, COAT_D)
    C.polygon([(420, 540), (512, 660), (604, 540), (640, 560), (512, 720), (384, 560)], CREAM)
    C.polygon([(420, 540), (512, 660), (604, 540), (580, 528), (512, 618), (444, 528)], COAT)
    for bx, by in ((512, 690), (512, 730)):
        C.circle(bx, by, 9, INK); C.circle(bx, by, 6, GLOW)
    # apron pocket with a spare spoon
    C.rounded_rect(566, 700, 62, 48, 8, mix(CREAM, WOOD, 0.25))
    C.line((596, 706), (612, 664), 8, METAL_D)
    C.ellipse(614, 658, 11, 15, METAL_L)

    # ---- head ----
    C.ellipse(512, 412, 212, 198, INK)
    C.ellipse(512, 412, 204, 190, OCTO)
    C.ellipse(448, 352, 128, 104, OCTO_L)
    C.ellipse(512, 438, 176, 148, OCTO)
    for sx, sy, sr in ((352, 470, 15), (382, 520, 11), (676, 462, 14),
                       (648, 516, 10), (340, 410, 10), (688, 404, 11)):
        C.circle(sx, sy, sr, OCTO_D)
    # cheeks
    C.ellipse(392, 492, 34, 20, (244, 140, 120))
    C.ellipse(632, 492, 34, 20, (244, 140, 120))
    # focused eyes, glancing left at the pot
    for ex in (448, 578):
        C.ellipse(ex, 448, 40, 46, INK)
        C.ellipse(ex, 448, 35, 41, PAPER)
        C.circle(ex - 11, 456, 17, INK)
        C.circle(ex - 17, 448, 6, PAPER)
        C.circle(ex - 5, 464, 3.5, PAPER)
    # determined brows, focused rather than angry
    C.line((408, 392), (484, 410), 16, INK)
    C.line((616, 392), (542, 410), 16, INK)
    # open, concentrating mouth
    C.ellipse(512, 528, 30, 24, INK)
    C.ellipse(512, 536, 19, 13, (196, 84, 92))
    # sweat drops of effort
    for dx, dy in ((300, 330), (724, 318)):
        C.polygon([(dx, dy - 26), (dx + 15, dy + 12), (dx - 15, dy + 12)], (150, 210, 240))
        C.circle(dx, dy + 10, 15, (150, 210, 240))
        C.circle(dx - 5, dy + 4, 5, PAPER)

    # ---- hachimaki headband ----
    band = [(326, 342), (400, 302), (512, 290), (624, 302), (698, 342)]
    C.polyline(band, 54, INK)
    C.polyline(band, 45, PAPER)
    C.polyline([(x, y - 15) for x, y in band], 6, RED)
    C.polyline([(x, y + 15) for x, y in band], 6, RED)
    C.circle(512, 292, 31, INK)
    C.circle(512, 292, 26, RED)
    C.circle(503, 283, 8, (236, 110, 96))
    # knot + fluttering tails on the right
    C.circle(702, 340, 22, INK); C.circle(702, 340, 17, PAPER)
    C.polygon([(712, 350), (792, 366), (766, 406), (716, 384)], INK)
    C.polygon([(714, 354), (782, 368), (762, 398), (718, 380)], PAPER)
    C.polygon([(706, 368), (772, 424), (730, 452), (700, 402)], INK)
    C.polygon([(708, 372), (762, 422), (730, 442), (704, 400)], RED)

    # ---- counter ----
    C.polygon([(0, 752), (1024, 752), (1024, 812), (0, 812)], WOOD_L)
    C.rect(0, 752, 1024, 10, mix(WOOD_L, CREAM, 0.35))
    for x in range(40, 1024, 92):
        C.line((x, 758), (x - 18, 808), 4, WOOD)
    C.rect(0, 812, 1024, 212, WOOD_D)
    for x in range(0, 1024, 128):
        C.rect(x, 812, 5, 212, mix(WOOD_D, INK, 0.4))
        C.rect(x + 8, 812, 3, 212, WOOD)
    C.rect(0, 812, 1024, 8, INK)
    # hanging noren strips on the counter front
    for i, nx in enumerate(range(150, 900, 150)):
        col = COAT if i % 2 else RED_D
        C.rounded_rect(nx, 836, 96, 118, 8, INK)
        C.rounded_rect(nx + 5, 841, 86, 108, 6, col)
        C.circle(nx + 48, 884, 21, CREAM)
        C.circle(nx + 48, 884, 13, col)

    # ---- big stock pot, left ----
    steam(150, 700, 170, 30, 17)
    steam(238, 690, 205, 34, 19)
    C.arc(88, 800, 34, math.radians(100), math.radians(270), 13, METAL_D)
    C.arc(330, 800, 34, math.radians(-90), math.radians(80), 13, METAL_D)
    C.rounded_rect(84, 742, 252, 168, 34, INK)
    C.rounded_rect(92, 750, 236, 152, 28, METAL)
    C.rounded_rect(92, 750, 74, 152, 28, METAL_L)
    C.rect(92, 838, 236, 12, METAL_D)
    C.ellipse(210, 748, 132, 36, INK)
    C.ellipse(210, 748, 124, 31, BROTH)
    C.ellipse(178, 742, 76, 19, BROTH_L)
    for bx, by, br in ((140, 744, 13), (196, 754, 10), (262, 742, 15), (300, 752, 9)):
        C.circle(bx, by, br, BROTH_L)
        C.circle(bx - 3, by - 3, br * 0.4, CREAM)
    # burner ring under the pot, flames licking its base
    C.ellipse(210, 916, 128, 22, INK)
    C.ellipse(210, 912, 118, 18, METAL_D)
    for fx in (128, 172, 216, 260, 300):
        C.polygon([(fx - 15, 910), (fx, 878), (fx + 15, 910)], ORANGE)
        C.polygon([(fx - 7, 910), (fx, 892), (fx + 7, 910)], GLOW)

    # ---- bowls on the counter ----
    steam(452, 790, 130, 24, 14)
    bowl(452, 822, 216, body=COAT)
    steam(668, 800, 118, 22, 13)
    bowl(668, 830, 196, body=RED)

    # ---- front arms over the counter ----
    # arm 3: left-lower, stirring the pot with a big spoon
    tentacle((368, 700), (250, 760), (170, 730), (196, 668), 33, 17)
    C.line((196, 668), (238, 748), 13, WOOD_D)
    C.ellipse(242, 756, 17, 22, WOOD)
    # arm 4: bottom-left, serving a bowl on a tray
    tentacle((390, 760), (250, 880), (150, 900), (128, 852), 32, 16)
    C.ellipse(128, 848, 104, 20, INK)
    C.ellipse(128, 844, 100, 17, WOOD_D)
    bowl(128, 800, 148, body=(240, 232, 214))
    steam(112, 762, 92, 18, 11)
    # arm 5: bottom-right, presenting a fresh bowl
    tentacle((634, 760), (780, 890), (880, 900), (898, 848), 32, 16)
    bowl(898, 796, 156, body=GREEN_D)
    steam(914, 758, 96, 18, 11)
    # arm 6: right-lower, sprinkling green onions
    tentacle((656, 700), (800, 740), (812, 690), (762, 652), 33, 17)

    # ---- props in the raised arms ----
    # ticket (arm 8) with motion arcs
    C.arc(862, 300, 74, math.radians(-60), math.radians(30), 7, GLOW)
    C.arc(862, 300, 96, math.radians(-55), math.radians(25), 6, GLOW)
    C.polygon([(818, 214), (906, 196), (920, 318), (832, 336)], INK)
    C.polygon([(824, 220), (900, 204), (913, 312), (838, 328)], PAPER)
    for i in range(4):
        C.line((840, 244 + i * 22), (892 - (i % 2) * 18, 236 + i * 22), 7, (150, 140, 128))
    C.circle(862, 222, 10, RED)
    # ladle (arm 1) pouring broth into the centre bowl
    C.line((302, 466), (420, 566), 14, WOOD_D)
    C.ellipse(428, 578, 34, 26, INK)
    C.ellipse(428, 574, 30, 22, METAL)
    C.ellipse(428, 570, 24, 15, BROTH)
    for off in (-4, 0, 4):
        pts = C.bezier_pts((452 + off, 590), (458 + off, 660), (452 + off, 730), (452 + off, 806), 90)
        C.tapered(pts, 3.6, 2.3, BROTH_L)
    for dx, dy in ((430, 700), (474, 748), (440, 782)):
        C.circle(dx, dy, 6, BROTH_L)
    # chopsticks (arm 2) lifting a noodle bundle from the pot
    C.line((248, 438), (310, 366), 11, WOOD_D)
    C.line((262, 452), (330, 384), 11, WOOD_D)
    for i in range(9):
        x0 = 292 + i * 6
        pts = C.bezier_pts((x0, 392), (x0 - 18 + (i % 3) * 12, 500),
                           (x0 + 12 - (i % 4) * 8, 620), (x0 - 52 + i * 9, 732), 110)
        C.tapered(pts, 5.2, 4.2, NOODLE_D)
        C.tapered(pts, 3.6, 2.8, NOODLE, ox=-1.5, oy=-1.5)
    C.ellipse(318, 388, 36, 21, NOODLE)
    C.arc(318, 388, 23, math.radians(180), math.radians(500), 6, NOODLE_D)
    # arm tips gripping the chopsticks and the ladle handle
    for gx, gy in ((248, 438), (302, 466)):
        C.circle(gx, gy, 20, INK)
        C.circle(gx, gy, 16, OCTO)
        C.circle(gx - 5, gy - 5, 6, OCTO_L)
        C.circle(gx + 6, gy + 7, 5, SUCKER)
    # kettle (arm 7) pouring into the right bowl
    C.arc(818, 470, 52, math.radians(180), math.radians(360), 12, METAL_D)
    C.ellipse(818, 540, 66, 56, INK)
    C.ellipse(818, 540, 60, 50, METAL)
    C.ellipse(796, 522, 30, 34, METAL_L)
    C.polygon([(764, 522), (700, 566), (716, 588), (772, 556)], INK)
    C.polygon([(762, 526), (708, 564), (720, 580), (768, 552)], METAL_D)
    C.circle(818, 488, 13, INK); C.circle(818, 488, 9, WOOD_D)
    for off in (-4, 0, 4):
        pts = C.bezier_pts((712 + off, 578), (700 + off, 660), (692 + off, 740), (686 + off, 814), 90)
        C.tapered(pts, 3.4, 2.1, (190, 226, 240))
    # onion shaker (arm 6) + falling greens
    C.rounded_rect(736, 596, 52, 66, 12, INK)
    C.rounded_rect(741, 601, 42, 56, 9, (240, 232, 214))
    C.rect(736, 596, 52, 18, RED)
    C.circle(762, 656, 19, INK)                  # arm tip gripping the shaker
    C.circle(762, 656, 15, OCTO)
    C.circle(757, 651, 6, OCTO_L)
    for dx, dy in ((724, 700), (748, 728), (706, 756), (736, 786), (764, 712), (716, 812)):
        C.circle(dx, dy, 7, GREEN)
        C.circle(dx, dy, 3, CREAM)

    # ---- customers waiting at the counter (foreground silhouettes) ----
    # cat, bottom left, paw up for another bowl
    C.polygon([(2, 1006), (26, 896), (88, 956)], DARKFG)
    C.polygon([(156, 1006), (132, 896), (72, 956)], DARKFG)
    C.circle(80, 998, 84, DARKFG)
    C.arc(80, 998, 84, math.radians(195), math.radians(335), 7, GLOW)
    C.ellipse(176, 956, 25, 33, DARKFG)          # raised paw
    for tx in (160, 176, 192):
        C.circle(tx, 928, 10, DARKFG)
    # rabbit, bottom right
    C.ellipse(912, 918, 23, 62, DARKFG)
    C.ellipse(972, 918, 23, 62, DARKFG)
    C.ellipse(912, 926, 10, 40, (120, 74, 88))
    C.ellipse(972, 926, 10, 40, (120, 74, 88))
    C.circle(942, 1004, 82, DARKFG)
    C.arc(942, 1004, 82, math.radians(205), math.radians(340), 7, GLOW)

    # sparkles of a job well done
    for sx, sy, sr in ((262, 300, 17), (770, 250, 14), (560, 196, 13),
                       (150, 560, 12), (884, 640, 13)):
        sparkle(sx, sy, sr, GLOW)


def encode_png():
    # downsample 2x2 -> 1024x1024
    raw = bytearray()
    buf = C.buf
    stride = PW * 3
    for y in range(H):
        raw.append(0)
        r0 = (2 * y) * stride
        r1 = r0 + stride
        for x in range(W):
            i0 = r0 + 6 * x
            i1 = r1 + 6 * x
            raw.append((buf[i0] + buf[i0 + 3] + buf[i1] + buf[i1 + 3] + 2) >> 2)
            raw.append((buf[i0 + 1] + buf[i0 + 4] + buf[i1 + 1] + buf[i1 + 4] + 2) >> 2)
            raw.append((buf[i0 + 2] + buf[i0 + 5] + buf[i1 + 2] + buf[i1 + 5] + 2) >> 2)

    def chunk(tag, data):
        return (struct.pack(">I", len(data)) + tag + data
                + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF))

    png = b"\x89PNG\r\n\x1a\n"
    png += chunk(b"IHDR", struct.pack(">IIBBBBB", W, H, 8, 2, 0, 0, 0))
    png += chunk(b"IDAT", zlib.compress(bytes(raw), 9))
    png += chunk(b"IEND", b"")
    return png


def main():
    draw()
    os.makedirs("/output", exist_ok=True)
    with open("/output/entry.png", "wb") as f:
        f.write(encode_png())


if __name__ == "__main__":
    main()
