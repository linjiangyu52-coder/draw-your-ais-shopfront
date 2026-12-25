#!/usr/bin/env python3
"""EXTRA MINUTES, No. 60 -- a pocket-watch shopfront that sells time by the minute.

Pure-stdlib renderer: draws the 600x800 portrait shopfront at 2x with scanline
shapes and a hand-built stroke font, box-downsamples for antialiasing, and
writes a PNG to /output/entry.png (falling back to ./output/entry.png).
"""
import math
import os
import struct
import zlib

W, H, SS = 600, 800, 2
DW, DH = W * SS, H * SS
rows = [bytearray(DW * 3) for _ in range(DH)]


def C(hexstr):
    h = hexstr.lstrip("#")
    return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16))


def mix(a, b, t):
    return tuple(round(a[i] + (b[i] - a[i]) * t) for i in range(3))


# palette
INK = C("#1c2447")
SKY_TOP, SKY_MID, SKY_LOW = C("#141b45"), C("#21406b"), C("#2e7d84")
CREAM = C("#fff3d6")
PAPER = C("#f7e8c3")
GOLD = C("#e9a83a")
GOLD_D = C("#b97a1e")
CORAL = C("#e4573d")
CORAL_D = C("#c23e2a")
TEAL = C("#0f6f6a")
TEAL_D = C("#0a4a4e")
BOARD = C("#0d3742")
AMBER = C("#ffc95e")
AMBER_L = C("#ffe3a1")
PAVE = C("#4b3554")
PAVE_D = C("#3a2942")
PINK = C("#ef7fa8")
GREEN = C("#3f9e63")
GREEN_D = C("#2c7a4a")
WHITE = C("#ffffff")


def span(y, x0, x1, col):
    if y < 0 or y >= DH:
        return
    x0 = max(0, int(round(x0)))
    x1 = min(DW - 1, int(round(x1)))
    if x1 < x0:
        return
    row = rows[y]
    px = bytes(col)
    row[x0 * 3:(x1 + 1) * 3] = px * (x1 - x0 + 1)


def fill_rect(x, y, w, h, col):
    for yy in range(int(y * SS), int((y + h) * SS)):
        span(yy, x * SS, (x + w) * SS - 1, col)


def vgrad(x, y, w, h, stops):
    """Vertical gradient; stops = [(pos0..1, colour), ...]."""
    y0, y1 = int(y * SS), int((y + h) * SS)
    for yy in range(y0, y1):
        t = (yy - y0) / max(1, y1 - y0 - 1)
        col = stops[-1][1]
        for (p0, c0), (p1, c1) in zip(stops, stops[1:]):
            if p0 <= t <= p1:
                col = mix(c0, c1, (t - p0) / max(1e-9, p1 - p0))
                break
        span(yy, x * SS, (x + w) * SS - 1, col)


def fill_ellipse(cx, cy, rx, ry, col):
    for yy in range(int((cy - ry) * SS), int((cy + ry) * SS) + 1):
        dy = (yy / SS - cy) / ry
        if abs(dy) > 1:
            continue
        dx = rx * math.sqrt(1 - dy * dy)
        span(yy, (cx - dx) * SS, (cx + dx) * SS - 1, col)


def fill_circle(cx, cy, r, col):
    fill_ellipse(cx, cy, r, r, col)


def ring(cx, cy, r_out, r_in, col):
    for yy in range(int((cy - r_out) * SS), int((cy + r_out) * SS) + 1):
        dy = yy / SS - cy
        if abs(dy) > r_out:
            continue
        dxo = math.sqrt(r_out * r_out - dy * dy)
        if abs(dy) < r_in:
            dxi = math.sqrt(r_in * r_in - dy * dy)
            span(yy, (cx - dxo) * SS, (cx - dxi) * SS - 1, col)
            span(yy, (cx + dxi) * SS, (cx + dxo) * SS - 1, col)
        else:
            span(yy, (cx - dxo) * SS, (cx + dxo) * SS - 1, col)


def fill_poly(points, col):
    pts = [(x * SS, y * SS) for x, y in points]
    ys = [p[1] for p in pts]
    for yy in range(int(min(ys)), int(max(ys)) + 1):
        xs = []
        n = len(pts)
        for i in range(n):
            x0, y0 = pts[i]
            x1, y1 = pts[(i + 1) % n]
            if (y0 <= yy < y1) or (y1 <= yy < y0):
                xs.append(x0 + (yy - y0) * (x1 - x0) / (y1 - y0))
        xs.sort()
        for i in range(0, len(xs) - 1, 2):
            span(yy, xs[i], xs[i + 1] - 1, col)


def capsule(x0, y0, x1, y1, width, col):
    r = width / 2
    minx, maxx = min(x0, x1) - r, max(x0, x1) + r
    miny, maxy = min(y0, y1) - r, max(y0, y1) + r
    vx, vy = x1 - x0, y1 - y0
    vv = vx * vx + vy * vy or 1.0
    for yy in range(int(miny * SS), int(maxy * SS) + 1):
        py = yy / SS
        # solve span of x whose distance to segment <= r, by sampling endpoints
        # of the two offset lines; simpler: scan x in bbox at device res
        xa = int(minx * SS)
        xb = int(maxx * SS)
        run = None
        for xx in range(xa, xb + 1):
            px = xx / SS
            t = max(0.0, min(1.0, ((px - x0) * vx + (py - y0) * vy) / vv))
            dx = px - (x0 + t * vx)
            dy = py - (y0 + t * vy)
            inside = dx * dx + dy * dy <= r * r
            if inside and run is None:
                run = xx
            elif not inside and run is not None:
                span(yy, run, xx - 1, col)
                run = None
        if run is not None:
            span(yy, run, xb, col)


def polyline(points, width, col):
    for (x0, y0), (x1, y1) in zip(points, points[1:]):
        capsule(x0, y0, x1, y1, width, col)
    for x, y in points:
        fill_circle(x, y, width / 2, col)


def rounded_rect(x, y, w, h, r, col):
    fill_rect(x + r, y, w - 2 * r, h, col)
    fill_rect(x, y + r, w, h - 2 * r, col)
    for cx, cy in ((x + r, y + r), (x + w - r, y + r),
                   (x + r, y + h - r), (x + w - r, y + h - r)):
        fill_circle(cx, cy, r, col)


def arc_band(cx, cy, r_out, r_in, a0, a1, col):
    """Annulus sector; angles in degrees, 0 = up, clockwise."""
    for yy in range(int((cy - r_out) * SS), int((cy + r_out) * SS) + 1):
        py = yy / SS
        run = None
        for xx in range(int((cx - r_out) * SS), int((cx + r_out) * SS) + 1):
            px = xx / SS
            d = math.hypot(px - cx, py - cy)
            ang = math.degrees(math.atan2(px - cx, -(py - cy))) % 360
            inside = r_in <= d <= r_out and a0 <= ang <= a1
            if inside and run is None:
                run = xx
            elif not inside and run is not None:
                span(yy, run, xx - 1, col)
                run = None
        if run is not None:
            span(yy, run, int((cx + r_out) * SS), col)


# ---------------------------------------------------------------- stroke font
# Glyphs on a 4 x 6 grid (y down). Each glyph is a list of polylines.
GLYPHS = {
    "A": [[(0, 6), (2, 0), (4, 6)], [(0.9, 4), (3.1, 4)]],
    "B": [[(0, 0), (0, 6)], [(0, 0), (2.4, 0), (3.4, 1), (3.4, 2), (2.4, 3), (0, 3)],
          [(0, 3), (2.6, 3), (3.8, 4), (3.8, 5), (2.6, 6), (0, 6)]],
    "C": [[(3.8, 1.2), (2.8, 0.2), (1.4, 0.2), (0.3, 1.4), (0.3, 4.6),
           (1.4, 5.8), (2.8, 5.8), (3.8, 4.8)]],
    "D": [[(0, 0), (0, 6)], [(0, 0), (2.2, 0), (3.8, 1.6), (3.8, 4.4), (2.2, 6), (0, 6)]],
    "E": [[(3.8, 0), (0, 0), (0, 6), (3.8, 6)], [(0, 3), (3.2, 3)]],
    "G": [[(3.8, 1.2), (2.8, 0.2), (1.4, 0.2), (0.3, 1.4), (0.3, 4.6),
           (1.4, 5.8), (2.8, 5.8), (4, 4.8), (4, 3.4), (2.4, 3.4)]],
    "H": [[(0, 0), (0, 6)], [(4, 0), (4, 6)], [(0, 3), (4, 3)]],
    "I": [[(2, 0), (2, 6)], [(0.8, 0), (3.2, 0)], [(0.8, 6), (3.2, 6)]],
    "L": [[(0, 0), (0, 6), (3.8, 6)]],
    "M": [[(0, 6), (0, 0), (2, 3.2), (4, 0), (4, 6)]],
    "N": [[(0, 6), (0, 0), (4, 6), (4, 0)]],
    "O": [[(1.2, 0.1), (2.8, 0.1), (3.9, 1.4), (3.9, 4.6), (2.8, 5.9),
           (1.2, 5.9), (0.1, 4.6), (0.1, 1.4), (1.2, 0.1)]],
    "P": [[(0, 6), (0, 0), (2.6, 0), (3.8, 1.2), (3.8, 2.6), (2.6, 3.6), (0, 3.6)]],
    "R": [[(0, 6), (0, 0), (2.6, 0), (3.8, 1.2), (3.8, 2.6), (2.6, 3.6), (0, 3.6)],
          [(2.4, 3.6), (4, 6)]],
    "S": [[(3.8, 1), (2.6, 0.1), (1.2, 0.3), (0.4, 1.4), (0.8, 2.6),
           (3.2, 3.6), (3.7, 4.8), (2.8, 5.9), (1.2, 5.9), (0.2, 5)]],
    "T": [[(0, 0), (4, 0)], [(2, 0), (2, 6)]],
    "U": [[(0, 0), (0, 4.4), (1.2, 5.9), (2.8, 5.9), (4, 4.4), (4, 0)]],
    "X": [[(0, 0), (4, 6)], [(4, 0), (0, 6)]],
    "Y": [[(0, 0), (2, 2.8), (4, 0)], [(2, 2.8), (2, 6)]],
    "0": [[(1.2, 0.1), (2.8, 0.1), (3.9, 1.4), (3.9, 4.6), (2.8, 5.9),
           (1.2, 5.9), (0.1, 4.6), (0.1, 1.4), (1.2, 0.1)]],
    "6": [[(3.6, 1.1), (2.4, 0.1), (1.1, 0.8), (0.3, 2.6), (0.3, 4.6),
           (1.4, 5.9), (2.8, 5.9), (3.8, 4.8), (3.8, 3.9), (2.8, 3.0),
           (1.3, 3.1), (0.4, 4.0)]],
    ",": [[(2.3, 4.9), (1.9, 6.2)]],
    ".": [[(2, 5.8), (2, 6)]],
    " ": [],
}


def text_width(s, size, tracking=0.32):
    unit = size / 6.0
    return len(s) * (4 + tracking) * unit - tracking * unit


def draw_text(s, cx, y, size, col, weight=None, tracking=0.32):
    """Centred text; y is the top, size is cap height."""
    unit = size / 6.0
    w = weight or max(1.6, size * 0.16)
    x = cx - text_width(s, size, tracking) / 2
    for ch in s.upper():
        for line in GLYPHS.get(ch, []):
            pts = [(x + gx * unit, y + gy * unit) for gx, gy in line]
            polyline(pts, w, col)
        x += (4 + tracking) * unit


# ------------------------------------------------------------------- the scene
def star(x, y, r, col):
    fill_poly([(x, y - r), (x + r * 0.28, y - r * 0.28), (x + r, y),
               (x + r * 0.28, y + r * 0.28), (x, y + r),
               (x - r * 0.28, y + r * 0.28), (x - r, y),
               (x - r * 0.28, y - r * 0.28)], col)


def lamp(x):
    capsule(x, 492, x, 656, 7, INK)
    fill_poly([(x - 16, 660), (x + 16, 660), (x + 9, 640), (x - 9, 640)], INK)
    fill_circle(x, 468, 37, mix(C("#1d3a5f"), AMBER, 0.36))  # glow halo
    fill_circle(x, 468, 28, mix(C("#1d3a5f"), AMBER, 0.55))
    fill_circle(x, 468, 20, AMBER_L)
    fill_circle(x - 6, 461, 7, WHITE)
    ring(x, 468, 21, 18, INK)
    fill_poly([(x - 27, 454), (x + 27, 454), (x, 426)], CORAL_D)
    fill_circle(x, 426, 5, GOLD)


def jar(x, y, s, lid):
    rounded_rect(x, y, 30 * s, 40 * s, 7 * s, mix(CREAM, TEAL, 0.25))
    rounded_rect(x + 3 * s, y + 8 * s, 24 * s, 29 * s, 5 * s, mix(AMBER_L, WHITE, 0.4))
    fill_rect(x + 2 * s, y - 6 * s, 26 * s, 8 * s, lid)
    for dx, dy in ((9, 18), (17, 26), (12, 32), (20, 15)):
        fill_circle(x + dx * s, y + dy * s, 3.2 * s, GOLD)


def planter(x, y):
    fill_poly([(x - 34, y), (x + 34, y), (x + 26, y + 30), (x - 26, y + 30)], CORAL_D)
    fill_rect(x - 37, y - 8, 74, 10, CORAL)
    for dx, dy, r in ((-24, -16, 15), (0, -24, 18), (24, -16, 15), (-12, -8, 13), (13, -8, 13)):
        fill_circle(x + dx, y + dy, r, GREEN)
    for dx, dy, col in ((-22, -22, PINK), (2, -32, AMBER), (24, -20, PINK),
                        (-6, -14, CORAL), (14, -28, WHITE)):
        fill_circle(x + dx, y + dy, 5.5, col)
        fill_circle(x + dx, y + dy, 2.2, GOLD)


def porthole(cx, cy, cat=False):
    fill_circle(cx, cy, 47, GOLD_D)
    fill_circle(cx, cy, 43, GOLD)
    fill_circle(cx, cy, 37, AMBER)
    fill_circle(cx - 10, cy - 12, 24, AMBER_L)
    if cat:
        # the shop cat, keeping shop hours in the window
        fill_ellipse(cx + 2, cy + 18, 19, 15, INK)
        fill_circle(cx - 4, cy - 4, 13, INK)
        fill_poly([(cx - 15, cy - 12), (cx - 13, cy - 24), (cx - 5, cy - 15)], INK)
        fill_poly([(cx + 7, cy - 12), (cx + 5, cy - 24), (cx - 3, cy - 15)], INK)
        polyline([(cx + 18, cy + 26), (cx + 28, cy + 16), (cx + 26, cy + 2)], 6, INK)
        fill_circle(cx - 8, cy - 5, 2.2, AMBER_L)
        fill_circle(cx + 1, cy - 5, 2.2, AMBER_L)
        fill_rect(cx - 30, cy + 30, 60, 5, TEAL_D)
    else:
        # shelf of minute-jars silhouetted in the window
        fill_rect(cx - 30, cy + 16, 60, 5, TEAL_D)
        for dx, col in ((-20, TEAL), (0, CORAL), (20, TEAL)):
            rounded_rect(cx + dx - 8, cy - 8, 16, 24, 4, col)
            fill_rect(cx + dx - 6, cy - 13, 12, 6, INK)
            fill_circle(cx + dx, cy + 4, 3.4, AMBER_L)
    capsule(cx - 30, cy + 2, cx - 14, cy - 27, 4, mix(AMBER_L, WHITE, 0.45))


def draw():
    # sky + stars
    vgrad(0, 0, W, 660, [(0, SKY_TOP), (0.5, SKY_MID), (0.85, SKY_LOW),
                         (1, C("#c97b72"))])
    seed = 1234567
    for _ in range(90):
        seed = (seed * 1103515245 + 12345) % (2 ** 31)
        x = seed % 600
        seed = (seed * 1103515245 + 12345) % (2 ** 31)
        y = seed % 430
        if 60 < x < 540 and y < 130:
            continue
        r = 1.4 + (seed % 3)
        fill_circle(x, y, r, mix(WHITE, SKY_MID, 0.35))
    for x, y, r in ((52, 180, 9), (548, 210, 10), (70, 330, 7), (532, 360, 7)):
        star(x, y, r, AMBER_L)
    # crescent moon in the top-right corner, clear of the sign board
    fill_circle(566, 54, 16, AMBER_L)
    fill_circle(575, 47, 14, SKY_TOP)

    # pavement
    fill_rect(0, 648, W, 152, PAVE)
    vgrad(0, 648, W, 152, [(0, C("#5d4166")), (1, PAVE_D)])
    for i, yy in enumerate((692, 734, 776)):
        fill_rect(0, yy, W, 3, PAVE_D)
    for i in range(-4, 5):
        capsule(300 + i * 52, 652, 300 + i * 96, 800, 2.6, mix(PAVE_D, PAVE, 0.45))
    # minute-track curb
    fill_rect(0, 648, W, 16, INK)
    for i in range(61):
        x = 6 + i * 9.8
        tall = 13 if i % 5 == 0 else 8
        fill_rect(x, 664 - tall, 3.4 if i % 5 == 0 else 2.2, tall,
                  GOLD if i % 5 == 0 else CREAM)
    # puddle glow
    fill_ellipse(150, 736, 82, 13, mix(PAVE, SKY_LOW, 0.4))
    fill_ellipse(138, 733, 44, 7, mix(PAVE, AMBER, 0.3))
    fill_ellipse(468, 762, 66, 11, mix(PAVE, SKY_LOW, 0.38))

    # ground shadow + lamps behind building edges
    fill_ellipse(300, 662, 228, 26, C("#2e1f38"))
    lamp(50)
    lamp(550)

    # ---- the pocket-watch building
    cx, cy = 300, 432
    # bow + crown
    ring(cx, 146, 25, 17, GOLD)
    ring(cx, 146, 25, 21, GOLD_D)
    fill_rect(cx - 11, 166, 22, 26, GOLD_D)
    rounded_rect(cx - 30, 186, 60, 30, 9, GOLD)
    for dx in (-20, -10, 0, 10, 20):
        capsule(cx + dx, 190, cx + dx, 212, 4, GOLD_D)
    # case + face
    fill_circle(cx, cy, 210, GOLD_D)
    fill_circle(cx, cy, 204, GOLD)
    fill_circle(cx, cy, 192, CORAL)
    arc_band(cx, cy, 192, 180, 105, 255, CORAL_D)            # case shading
    arc_band(cx, cy, 204, 192, 288, 352, mix(GOLD, WHITE, 0.45))
    fill_circle(cx, cy, 180, CREAM)
    fill_circle(cx - 52, cy - 58, 118, mix(CREAM, WHITE, 0.32))
    ring(cx, cy, 180, 174, CORAL_D)
    # minute track
    for i in range(60):
        a = math.radians(i * 6)
        big = i % 5 == 0
        r0, r1 = (150, 170) if big else (160, 170)
        capsule(cx + r0 * math.sin(a), cy - r0 * math.cos(a),
                cx + r1 * math.sin(a), cy - r1 * math.cos(a),
                7 if big else 3.4, CORAL if big else INK)
    # hands at ten past ten, the classic shop-window smile
    for ang, length, width, col in ((-52, 104, 17, INK), (52, 140, 13, INK)):
        a = math.radians(ang)
        tip = (cx + length * math.sin(a), cy - length * math.cos(a))
        capsule(cx, cy, tip[0], tip[1], width, col)
        fill_circle(tip[0], tip[1], width * 0.62, col)
    fill_circle(cx, cy, 17, GOLD)
    ring(cx, cy, 17, 12, GOLD_D)
    fill_circle(cx, cy, 5, INK)

    porthole(182, 486)
    porthole(418, 486, cat=True)

    # ---- door, awning, number
    # door frame + door
    fill_circle(300, 552, 52, GOLD_D)
    fill_rect(248, 552, 104, 98, GOLD_D)
    fill_circle(300, 552, 46, TEAL)
    fill_rect(254, 552, 92, 98, TEAL)
    # arched glass with OPEN
    fill_circle(300, 556, 33, AMBER)
    fill_rect(267, 556, 66, 26, AMBER)
    fill_circle(286, 542, 17, AMBER_L)
    draw_text("OPEN", 300, 552, 19, TEAL_D, weight=3.8, tracking=0.16)
    # door panels + knob
    rounded_rect(264, 592, 30, 48, 6, TEAL_D)
    rounded_rect(306, 592, 30, 48, 6, TEAL_D)
    fill_circle(334, 600, 6, GOLD)
    # striped canopy over the door arch, scalloped valance, drawn last
    fill_poly([(240, 456), (360, 456), (378, 496), (222, 496)], TEAL_D)
    for i in range(6):
        t0, t1 = i / 6, (i + 1) / 6
        col = CORAL if i % 2 == 0 else CREAM
        fill_poly([(244 + 112 * t0, 458), (244 + 112 * t1, 458),
                   (226 + 148 * t1, 492), (226 + 148 * t0, 492)], col)
        fill_rect(226 + 148 * t0, 492, 148 / 6, 11, col)
        fill_circle(226 + 148 * (t0 + t1) / 2, 503, 12.3, col)
    polyline([(226, 492), (374, 492)], 3.4, TEAL_D)
    fill_rect(238, 449, 124, 9, TEAL_D)
    fill_circle(240, 453, 5, GOLD)
    fill_circle(360, 453, 5, GOLD)
    # steps
    fill_rect(240, 650, 120, 10, C("#6b4d78"))
    fill_rect(228, 660, 144, 10, C("#593f66"))
    # number plaque at the door
    rounded_rect(362, 548, 58, 74, 10, BOARD)
    rounded_rect(366, 552, 50, 66, 8, TEAL_D)
    draw_text("NO", 391, 560, 15, GOLD, weight=3, tracking=0.2)
    draw_text("60", 391, 580, 34, CREAM, weight=6.4, tracking=0.14)

    # minute jars for sale on a crate + planters
    fill_rect(186, 622, 56, 26, C("#8a5a33"))
    fill_rect(186, 622, 56, 6, C("#a06a3c"))
    capsule(190, 648, 238, 628, 4, C("#6f4525"))
    jar(190, 584, 0.95, CORAL)
    jar(216, 592, 0.8, TEAL)
    planter(458, 622)
    planter(132, 638)

    # ---- sign board
    rounded_rect(66, 26, 468, 88, 16, GOLD_D)
    rounded_rect(72, 32, 456, 76, 13, BOARD)
    for x, y in ((88, 44), (512, 44), (88, 96), (512, 96)):
        fill_circle(x, y, 4.5, GOLD)
    draw_text("EXTRA MINUTES", 300, 38, 41, CREAM, weight=7.0, tracking=0.22)
    draw_text("TIME, SOLD BY THE MINUTE", 300, 87, 15.5, AMBER, weight=3.0, tracking=0.3)

    # festoon bulbs swagged under the sign board, clear of the bow
    for x0, x1 in ((84, 252), (348, 516)):
        pts = []
        for i in range(17):
            t = i / 16
            pts.append((x0 + (x1 - x0) * t, 116 + 17 * math.sin(math.pi * t)))
        polyline(pts, 2.4, INK)
        for i in (3, 6, 8, 10, 13):
            x, y = pts[i]
            fill_circle(x, y + 6, 5.6, AMBER if (i // 3) % 2 else PINK)
            fill_circle(x, y + 6, 2.4, WHITE)


def downsample():
    out = []
    for y in range(H):
        row = bytearray(W * 3)
        r0, r1 = rows[2 * y], rows[2 * y + 1]
        for x in range(W):
            for ch in range(3):
                i = 6 * x + ch
                row[3 * x + ch] = (r0[i] + r0[i + 3] + r1[i] + r1[i + 3] + 2) // 4
        out.append(bytes(row))
    return out


def write_png(path, img_rows):
    raw = b"".join(b"\x00" + r for r in img_rows)

    def chunk(tag, data):
        c = struct.pack(">I", len(data)) + tag + data
        return c + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)

    png = (b"\x89PNG\r\n\x1a\n"
           + chunk(b"IHDR", struct.pack(">IIBBBBB", W, H, 8, 2, 0, 0, 0))
           + chunk(b"IDAT", zlib.compress(raw, 9))
           + chunk(b"IEND", b""))
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with open(path, "wb") as fh:
        fh.write(png)
    return len(png)


def main():
    draw()
    img = downsample()
    if os.path.isdir("/output"):
        path = "/output/entry.png"
    else:
        path = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                            "output", "entry.png")
    size = write_png(path, img)
    print(f"wrote {path} {W}x{H} {size} bytes")


if __name__ == "__main__":
    main()
