#!/usr/bin/env python3
"""World's Worst Alarm Clock: Wake the Cat — make.fun entry.

A deterministic, standard-library-only program that draws one caption-free
cartoon and writes it to /output/entry.png (falling back to ./entry.png when
/output is not writable, e.g. local runs).

The gag: a red twin-bell alarm clock has escalated to a one-man band —
megaphone jammed toward the cat's ear, spoon banging a frying pan, trumpet
blasting, bells shaking, sweat flying — while a huge orange cat lies
belly-up beside it, paws curled, sleep bubbles rising, completely serene.
Frantic effort versus blissful refusal, readable at a glance, no text.

Rendering: shapes are rasterised at 2x supersampling with scanline fills
(ellipses, polygons, capsules, ring arcs), box-downscaled for anti-aliasing,
and encoded as a PNG with zlib. No randomness, no clock, no network, no
third-party packages — byte-identical output on every run.
"""

import math
import os
import struct
import zlib

W = H = 1024
SS = 2                      # supersampling factor
SW, SH = W * SS, H * SS

# Palette (flat colours: readable silhouettes, small PNG for size tie-break)
WALL = (250, 238, 214)
WALL_D = (243, 222, 188)
FLOOR = (196, 141, 96)
RUG = (94, 140, 160)
RUG_D = (74, 116, 136)
INK = (43, 36, 48)
CAT = (244, 140, 44)
CAT_D = (214, 104, 26)
CAT_CREAM = (255, 226, 188)
PINK = (244, 140, 150)
RED = (214, 48, 49)
RED_D = (168, 32, 40)
FACE = (255, 248, 230)
TEAL = (32, 140, 150)
GOLD = (246, 190, 64)
GREY = (120, 124, 140)
WHITE = (255, 255, 255)
BLUE = (90, 170, 230)


class Canvas:
    def __init__(self):
        self.px = bytearray(SW * SH * 3)

    def fill_all(self, c):
        self.px[:] = bytes(c) * (SW * SH)

    def _span(self, y, x0, x1, c):
        if y < 0 or y >= SH:
            return
        x0 = max(0, x0)
        x1 = min(SW - 1, x1)
        if x1 < x0:
            return
        i = (y * SW + x0) * 3
        self.px[i:i + (x1 - x0 + 1) * 3] = bytes(c) * (x1 - x0 + 1)

    def rect(self, x0, y0, x1, y1, c):
        for y in range(int(y0 * SS), int(y1 * SS) + 1):
            self._span(y, int(x0 * SS), int(x1 * SS), c)

    def ellipse(self, cx, cy, rx, ry, c, rot=0.0):
        if rot == 0.0:
            for yy in range(int((cy - ry) * SS), int((cy + ry) * SS) + 1):
                dy = (yy / SS - cy) / ry
                if abs(dy) > 1:
                    continue
                dx = rx * math.sqrt(1 - dy * dy)
                self._span(yy, int((cx - dx) * SS), int((cx + dx) * SS), c)
        else:
            ca, sa = math.cos(rot), math.sin(rot)
            ext = math.hypot(rx, ry)
            for yy in range(int((cy - ext) * SS), int((cy + ext) * SS) + 1):
                for xx in range(int((cx - ext) * SS), int((cx + ext) * SS) + 1):
                    if not (0 <= xx < SW and 0 <= yy < SH):
                        continue
                    px, py = xx / SS - cx, yy / SS - cy
                    u = (px * ca + py * sa) / rx
                    v = (-px * sa + py * ca) / ry
                    if u * u + v * v <= 1:
                        i = (yy * SW + xx) * 3
                        self.px[i:i + 3] = bytes(c)

    def circle(self, cx, cy, r, c):
        self.ellipse(cx, cy, r, r, c)

    def ring(self, cx, cy, r, wdt, c, a0=0.0, a1=2 * math.pi):
        ext = r + wdt
        for yy in range(int((cy - ext) * SS), int((cy + ext) * SS) + 1):
            for xx in range(int((cx - ext) * SS), int((cx + ext) * SS) + 1):
                if not (0 <= xx < SW and 0 <= yy < SH):
                    continue
                px, py = xx / SS - cx, yy / SS - cy
                d = math.hypot(px, py)
                if abs(d - r) <= wdt / 2:
                    a = math.atan2(py, px)
                    if a < 0:
                        a += 2 * math.pi
                    lo, hi = a0, a1
                    ok = lo <= a <= hi if lo <= hi else (a >= lo or a <= hi)
                    if ok:
                        i = (yy * SW + xx) * 3
                        self.px[i:i + 3] = bytes(c)

    def poly(self, pts, c):
        ys = [p[1] for p in pts]
        for yy in range(int(min(ys) * SS), int(max(ys) * SS) + 1):
            y = yy / SS
            nodes = []
            n = len(pts)
            for i in range(n):
                x1, y1 = pts[i]
                x2, y2 = pts[(i + 1) % n]
                if (y1 <= y < y2) or (y2 <= y < y1):
                    nodes.append(x1 + (y - y1) * (x2 - x1) / (y2 - y1))
            nodes.sort()
            for i in range(0, len(nodes) - 1, 2):
                self._span(yy, int(nodes[i] * SS), int(nodes[i + 1] * SS), c)

    def line(self, x1, y1, x2, y2, wdt, c):
        # capsule: distance-to-segment test inside the bounding box
        ext = wdt / 2 + 1
        dx, dy = x2 - x1, y2 - y1
        ln2 = dx * dx + dy * dy or 1.0
        for yy in range(int((min(y1, y2) - ext) * SS),
                        int((max(y1, y2) + ext) * SS) + 1):
            for xx in range(int((min(x1, x2) - ext) * SS),
                            int((max(x1, x2) + ext) * SS) + 1):
                if not (0 <= xx < SW and 0 <= yy < SH):
                    continue
                px, py = xx / SS, yy / SS
                t = max(0.0, min(1.0, ((px - x1) * dx + (py - y1) * dy) / ln2))
                if math.hypot(px - (x1 + t * dx), py - (y1 + t * dy)) <= wdt / 2:
                    i = (yy * SW + xx) * 3
                    self.px[i:i + 3] = bytes(c)

    def outline_ellipse(self, cx, cy, rx, ry, wdt, c):
        self.ellipse(cx, cy, rx, ry, c)
        # caller redraws interior; helper kept for symmetry


def drop(cv, cx, cy, s, c):
    cv.poly([(cx, cy - s), (cx + s * 0.62, cy + s * 0.45),
             (cx - s * 0.62, cy + s * 0.45)], c)
    cv.circle(cx, cy + s * 0.42, s * 0.62, c)


def draw():
    cv = Canvas()
    cv.fill_all(WALL)
    # wall panel + floor + rug
    cv.rect(0, 700, 1024, 1024, FLOOR)
    cv.rect(0, 688, 1024, 702, WALL_D)
    cv.ellipse(560, 880, 470, 120, RUG)
    cv.ellipse(560, 880, 400, 92, RUG_D)
    cv.ellipse(560, 880, 330, 66, RUG)
    # window moonlight hint, top right (quiet night vs noise)
    cv.circle(905, 120, 58, (255, 244, 190))
    cv.circle(878, 104, 50, WALL)
    for sx, sy in [(790, 70), (845, 190), (960, 230), (730, 150)]:
        cv.circle(sx, sy, 6, GOLD)

    # ---------- the cat: huge, belly-up, blissful (right) ----------
    # tail curling out behind, striped
    cv.line(905, 760, 975, 700, 54, CAT)
    cv.line(975, 700, 965, 610, 50, CAT)
    cv.line(965, 610, 920, 565, 46, CAT)
    for tx, ty in [(955, 655), (945, 600)]:
        cv.line(tx - 20, ty + 12, tx + 22, ty - 14, 15, CAT_D)
    # hind legs splayed
    cv.ellipse(845, 800, 105, 58, CAT, rot=0.5)
    cv.ellipse(660, 835, 110, 56, CAT, rot=-0.25)
    cv.ellipse(918, 845, 52, 36, CAT_CREAM, rot=0.5)
    cv.ellipse(585, 862, 54, 36, CAT_CREAM, rot=-0.25)
    for tx, ty in [(905, 832), (930, 848), (572, 850), (598, 866)]:
        cv.circle(tx, ty, 10, PINK)
    # body + belly
    cv.ellipse(715, 655, 265, 205, CAT)
    cv.ellipse(720, 690, 180, 140, CAT_CREAM)
    # body stripes
    for sx, sy, a in [(560, 540, -0.7), (880, 545, 0.7), (915, 640, 1.2),
                      (520, 650, -1.2)]:
        cv.line(sx, sy, sx + 55 * math.cos(a + 1.57),
                sy + 55 * math.sin(a + 1.57), 20, CAT_D)
    # right front paw curled up in the air (left paw drawn later, at chin)
    cv.line(800, 570, 845, 450, 62, CAT)
    cv.circle(850, 438, 44, CAT)
    cv.circle(850, 438, 24, CAT_CREAM)
    for tx, ty in [(832, 412), (850, 404), (868, 412)]:
        cv.circle(tx, ty, 9, PINK)
    # head, tipped back toward the clock, utterly serene
    cv.poly([(468, 452), (452, 348), (548, 408)], CAT)      # left ear
    cv.poly([(640, 408), (712, 330), (716, 452)], CAT)      # right ear
    cv.poly([(480, 430), (474, 378), (524, 410)], PINK)
    cv.poly([(652, 410), (694, 366), (696, 428)], PINK)
    cv.circle(590, 490, 142, CAT)
    cv.ellipse(590, 545, 92, 66, CAT_CREAM)                  # muzzle
    for sx in (545, 590, 635):                               # forehead stripes
        cv.line(sx, 368, sx, 408, 17, CAT_D)
    # closed blissful eyes (happy arcs), nose, tiny tongue
    cv.ring(520, 478, 34, 11, INK, a0=0.15 * math.pi, a1=0.85 * math.pi)
    cv.ring(662, 478, 34, 11, INK, a0=0.15 * math.pi, a1=0.85 * math.pi)
    cv.poly([(572, 522), (608, 522), (590, 544)], PINK)
    cv.ring(566, 540, 24, 8, INK, a0=0.1 * math.pi, a1=0.9 * math.pi)
    cv.ring(614, 540, 24, 8, INK, a0=0.1 * math.pi, a1=0.9 * math.pi)
    cv.ellipse(590, 592, 20, 26, PINK)                       # tongue lolling
    # whiskers, relaxed and droopy
    for wy, tilt in [(520, 14), (545, 26), (570, 40)]:
        cv.line(478, wy, 392, wy + tilt, 6, INK)
        cv.line(702, wy, 788, wy + tilt, 6, INK)
    # sleep bubbles rising from the nose
    for bx, by, br in [(505, 330, 17), (468, 282, 25), (418, 222, 36)]:
        cv.circle(bx, by, br, (205, 232, 248))
        cv.circle(bx - br // 3, by - br // 3, max(4, br // 4), WHITE)

    # ---------- the clock: one-man band, losing it (left) ----------
    # motion arcs around where the bells will be
    for r in (52, 82, 112):
        cv.ring(150, 300, r, 10, RED_D, a0=0.75 * math.pi, a1=1.55 * math.pi)
        cv.ring(392, 300, r, 10, RED_D, a0=-0.55 * math.pi, a1=0.25 * math.pi)
    # legs, braced and straining
    cv.line(205, 735, 165, 845, 30, INK)
    cv.line(340, 735, 395, 845, 30, INK)
    cv.ellipse(150, 852, 42, 18, INK)
    cv.ellipse(412, 852, 42, 18, INK)
    # arms first (behind body): left arm up with trumpet, right arms to cat
    cv.line(150, 560, 82, 445, 34, RED_D)                    # left arm
    cv.circle(80, 440, 26, GOLD)
    cv.line(390, 500, 468, 452, 34, RED_D)                   # megaphone arm
    cv.line(398, 620, 478, 668, 34, RED_D)                   # pan arm
    # trumpet (left, blasting up-left) with sound arcs, kept inside frame
    cv.line(80, 440, 62, 368, 20, GOLD)
    cv.poly([(28, 318), (96, 344), (72, 402)], GOLD)
    cv.ellipse(56, 358, 32, 44, GOLD, rot=0.5)
    cv.ellipse(56, 358, 18, 30, RED_D, rot=0.5)
    for r in (42, 68):
        cv.ring(52, 352, r, 9, TEAL, a0=0.75 * math.pi, a1=1.45 * math.pi)
    # bells + handle
    cv.line(215, 400, 168, 322, 22, INK)
    cv.line(330, 400, 376, 322, 22, INK)
    cv.ellipse(150, 302, 64, 42, GOLD, rot=-0.55)
    cv.ellipse(392, 302, 64, 42, GOLD, rot=0.55)
    cv.ellipse(150, 302, 44, 26, (232, 164, 44), rot=-0.55)
    cv.ellipse(392, 302, 44, 26, (232, 164, 44), rot=0.55)
    cv.circle(118, 330, 13, RED_D)   # clappers swung out by the shaking
    cv.circle(424, 330, 13, RED_D)
    cv.circle(272, 330, 20, INK)
    cv.ring(272, 368, 44, 13, INK, a0=1.05 * math.pi, a1=1.95 * math.pi)
    # body + face
    cv.circle(272, 568, 178, RED)
    cv.circle(272, 568, 150, FACE)
    # hour ticks (no numerals: no text of any kind)
    for k in range(12):
        a = k * math.pi / 6
        r1, r2 = (122, 140) if k % 3 == 0 else (130, 140)
        cv.line(272 + r1 * math.sin(a), 568 - r1 * math.cos(a),
                272 + r2 * math.sin(a), 568 - r2 * math.cos(a),
                11 if k % 3 == 0 else 7, INK)
    # hands at seven, trembling double-image
    for off, col in [(7, (200, 190, 175)), (0, INK)]:
        cv.line(272 + off, 568, 272 + off - 62, 568 + 88, 17, col)
        cv.line(272 + off, 568, 272 + off, 568 - 112, 13, col)
    cv.circle(272, 568, 17, RED_D)
    # bulging panicked eyes above the hands, raised brows
    for ex in (212, 332):
        cv.circle(ex, 492, 37, WHITE)
        cv.circle(ex + 10, 500, 15, INK)
        cv.circle(ex + 15, 494, 5, WHITE)
        cv.line(ex - 36, 442, ex + 30, 428, 12, INK)
    # screaming open mouth with tongue
    cv.ellipse(272, 656, 50, 58, (110, 24, 32))
    cv.ellipse(272, 690, 32, 24, PINK)
    cv.rect(244, 604, 300, 622, WHITE)
    # sweat flying off
    for sx, sy, ss in [(96, 512, 26), (70, 600, 20), (452, 372, 22),
                       (120, 400, 18), (430, 560, 17)]:
        drop(cv, sx, sy, ss, BLUE)
    # megaphone jammed toward the cat's ear + sound arcs
    cv.poly([(452, 430), (560, 388), (560, 500), (452, 478)], TEAL)
    cv.ellipse(560, 444, 26, 58, TEAL)
    cv.ellipse(560, 444, 15, 42, (18, 92, 104))
    cv.circle(466, 452, 25, GOLD)
    for r in (44, 74, 104):
        cv.ring(578, 444, r, 10, RED, a0=-0.42 * math.pi, a1=0.42 * math.pi)
    # cat's left front paw curled against its chin: asleep, unbothered
    cv.line(640, 640, 575, 620, 58, CAT)
    cv.circle(562, 618, 41, CAT)
    cv.circle(562, 618, 22, CAT_CREAM)
    for tx, ty in [(544, 594), (562, 586), (580, 594)]:
        cv.circle(tx, ty, 9, PINK)
    # frying pan + spoon, mid-bang low by the cat's belly, impact star
    cv.circle(545, 735, 70, GREY)
    cv.circle(545, 735, 52, (88, 92, 108))
    cv.line(480, 705, 422, 672, 24, INK)
    cv.line(582, 652, 640, 585, 15, (150, 104, 62))
    cv.ellipse(650, 574, 22, 32, GREY, rot=0.7)
    star = []
    for k in range(16):
        a = k * math.pi / 8
        rr = 46 if k % 2 == 0 else 18
        star.append((592 + rr * math.cos(a), 662 + rr * math.sin(a)))
    cv.poly(star, GOLD)
    return cv


def encode_png(cv):
    # box downscale SS x SS -> 1 pixel, then PNG rows with filter 0
    raw = bytearray()
    src = cv.px
    for y in range(H):
        raw.append(0)
        for x in range(W):
            r = g = b = 0
            for dy in range(SS):
                base = ((y * SS + dy) * SW + x * SS) * 3
                for dx in range(SS):
                    i = base + dx * 3
                    r += src[i]
                    g += src[i + 1]
                    b += src[i + 2]
            n = SS * SS
            raw += bytes((r // n, g // n, b // n))

    def chunk(tag, data):
        return (struct.pack(">I", len(data)) + tag + data +
                struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF))

    ihdr = struct.pack(">IIBBBBB", W, H, 8, 2, 0, 0, 0)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) +
            chunk(b"IDAT", zlib.compress(bytes(raw), 9)) +
            chunk(b"IEND", b""))


def main():
    png = encode_png(draw())
    out = "/output/entry.png"
    try:
        os.makedirs("/output", exist_ok=True)
        with open(out, "wb") as f:
            f.write(png)
    except OSError:
        with open("entry.png", "wb") as f:
            f.write(png)


if __name__ == "__main__":
    main()
