#!/usr/bin/env python3
"""Generates boss sprite sheets, the world tileset, and animated props for
"Ashes of the Sunken Cathedral" using the shared palette in tools/palette.py.

Run with:  .venv/bin/python3 tools/gen_boss_world_sprites.py
"""
from __future__ import annotations

import math
import random
import sys
from pathlib import Path

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parent.parent
TOOLS = Path(__file__).resolve().parent
if str(TOOLS) not in sys.path:
    sys.path.insert(0, str(TOOLS))

from palette import (  # noqa: E402
    OUTLINE, VOID_DARK, SHADOW, SHADOW_SOFT,
    STONE_DEEP, STONE_DARK, STONE_MID, STONE_LIGHT, STONE_HIGH,
    IRON_DARK, IRON_MID, IRON_LIGHT, STEEL_BRIGHT, STEEL_WHITE,
    BRONZE_DARK, BRONZE_MID, GOLD_MID, GOLD_BRIGHT, GOLD_WHITE,
    BLOOD_DEEP, CRIMSON_DARK, CRIMSON_MID, CRIMSON_HIGH,
    EMBER_DARK, EMBER_MID, EMBER_BRIGHT, EMBER_CORE,
    BONE_DARK, BONE_MID, BONE_LIGHT, HOLLOW_DARK, HOLLOW_MID,
    CLOTH_DARK, CLOTH_MID, CLOTH_LIGHT,
    CURSE_DARK, CURSE_MID, CURSE_BRIGHT, FOG_PALE, MOSS_DARK, MOSS_MID,
    new_sheet, paste_cell, add_outline, draw_shadow, draw_glow, draw_arc_smear,
)

# ---------------------------------------------------------------------------
# Common geometry / pixel helpers
# ---------------------------------------------------------------------------

TAU = math.tau
VOID_TILE = (9, 8, 14, 255)

EMBER_FLAME = (EMBER_DARK, EMBER_MID, EMBER_BRIGHT, EMBER_CORE)
CINDER_FLAME = (EMBER_DARK, EMBER_MID, EMBER_BRIGHT, GOLD_WHITE)
GOLD_FLAME = (EMBER_MID, EMBER_BRIGHT, EMBER_CORE, GOLD_WHITE)
VIOLET_FLAME = (CURSE_DARK, CURSE_MID, CURSE_BRIGHT, (236, 232, 255, 255))


def P(cx, cy, deg, lx, ly):
    """Rotate local point (lx, ly) by deg (clockwise in screen space) and translate."""
    a = math.radians(deg)
    ca, sa = math.cos(a), math.sin(a)
    return (cx + lx * ca - ly * sa, cy + lx * sa + ly * ca)


def rpoly(d, cx, cy, deg, pts, fill, outline=None):
    d.polygon([P(cx, cy, deg, x, y) for x, y in pts], fill=fill, outline=outline)


def rrect(d, cx, cy, deg, x0, y0, x1, y1, fill, outline=None):
    rpoly(d, cx, cy, deg, [(x0, y0), (x1, y0), (x1, y1), (x0, y1)], fill, outline)


def rline(d, cx, cy, deg, x0, y0, x1, y1, fill, width=1):
    d.line([P(cx, cy, deg, x0, y0), P(cx, cy, deg, x1, y1)], fill=fill, width=width)


def limb(d, x0, y0, x1, y1, w, col, hi=None, shade=None):
    """Thick round-capped limb with optional inner shade and highlight lines."""
    d.line([(x0, y0), (x1, y1)], fill=col, width=int(w))
    r = w / 2.0
    d.ellipse((x0 - r, y0 - r, x0 + r, y0 + r), fill=col)
    d.ellipse((x1 - r, y1 - r, x1 + r, y1 + r), fill=col)
    if shade is not None and w >= 4:
        sw = max(1, int(w) - 3)
        d.line([(x0 + 1, y0 + 1), (x1 + 1, y1 + 1)], fill=shade, width=sw)
    if hi is not None:
        d.line([(x0 - 1, y0 - 1), (x1 - 1, y1 - 1)], fill=hi, width=1)


def new_layer(w, h):
    return Image.new("RGBA", (w, h), (0, 0, 0, 0))


def draw_star(d, x, y, r, core=GOLD_WHITE, arm=GOLD_BRIGHT, tip=GOLD_MID):
    """Crisp 4-point pixel-art sparkle star."""
    x, y = int(round(x)), int(round(y))
    r = max(2, int(r))
    for i in range(1, r + 1):
        c = arm if i <= r - 1 else tip
        d.point((x + i, y), fill=c)
        d.point((x - i, y), fill=c)
        d.point((x, y + i), fill=c)
        d.point((x, y - i), fill=c)
    for dx, dy in ((1, 1), (-1, 1), (1, -1), (-1, -1)):
        if r >= 4:
            d.point((x + dx, y + dy), fill=arm)
        if r >= 6:
            d.point((x + dx * 2, y + dy * 2), fill=arm)
    d.rectangle((x - 1, y - 1, x + 1, y + 1), fill=core)


def draw_diamond_star(d, x, y, r, core, col):
    """Small diamond glint (2*r wide) with crisp pixel edges."""
    x, y = int(round(x)), int(round(y))
    for i in range(r + 1):
        col_i = core if i == 0 else col
        w = r - i
        if w == 0:
            d.point((x, y + i), fill=col_i)
            d.point((x, y - i), fill=col_i)
        else:
            d.line([(x - w, y + i), (x + w, y + i)], fill=col_i)
            d.line([(x - w, y - i), (x + w, y - i)], fill=col_i)


def flame_lobe(d, cx, base_y, w, h, sway, cols, core=True):
    """Draws one layered teardrop flame tongue (outer -> core)."""
    outer, mid, inner, corec = cols

    def shape(sw_s, sh_s, lift=0.0, dx=0.0):
        bw = w * sw_s / 2.0
        hh = h * sh_s
        by = base_y - lift
        return [
            (cx + dx - bw, by),
            (cx + dx - bw * 0.92, by - hh * 0.28),
            (cx + dx - bw * 0.50 + sway * 0.35, by - hh * 0.62),
            (cx + dx - bw * 0.16 + sway * 0.68, by - hh * 0.86),
            (cx + dx + sway, by - hh),
            (cx + dx + bw * 0.30 + sway * 0.55, by - hh * 0.74),
            (cx + dx + bw * 0.72, by - hh * 0.44),
            (cx + dx + bw * 0.95, by - hh * 0.18),
            (cx + dx + bw, by),
        ]

    d.polygon(shape(1.0, 1.0), fill=outer)
    d.polygon(shape(0.74, 0.84, 1.0, sway * 0.04), fill=mid)
    d.polygon(shape(0.48, 0.62, 1.5, sway * 0.08), fill=inner)
    if core and corec is not None:
        d.polygon(shape(0.25, 0.36, 2.0, 0.0), fill=corec)


def draw_flame_cluster(d, cx, base_y, w, h, phase, cols=EMBER_FLAME, n_lobes=3, seed=0.0):
    """Procedural layered flame with swaying tongues; deterministic per phase."""
    lobes = [(0.0, 1.0, 1.0, 0.0)]
    if n_lobes >= 2:
        lobes += [(-0.28 * w, 0.66, 0.60, 1.3), (0.30 * w, 0.60, 0.56, 2.45)]
    if n_lobes >= 3:
        lobes += [(-0.46 * w, 0.40, 0.38, 3.15), (0.46 * w, 0.38, 0.36, 4.1), (0.12 * w, 0.82, 0.40, 5.0)]
    for dx, hs, ws, lag in lobes:
        ph = phase + lag + seed
        hh = h * hs * (0.84 + 0.16 * math.sin(ph))
        sway = math.sin(ph + 0.6) * w * 0.20 * ws + math.sin(ph * 2.1 + 1.0) * w * 0.05
        flame_lobe(d, cx + dx, base_y, w * ws, hh, sway, cols)


def crisp_arc(cell, cx, cy, r_in, r_out, a0, a1, cols, max_alpha=235, fade=True,
              alpha_floor=0.42, jag=0.0, phase=0.0, taper=0.62):
    """Crisp pixel-band sweeping crescent smear. cols = (tail, mid, bright, core)."""
    w, h = cell.size
    overlay = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    px = overlay.load()
    span = a1 - a0
    if abs(span) < 1e-3:
        return
    sgn = 1.0 if span > 0 else -1.0
    astart = math.radians(a0)
    abs_span = math.radians(abs(span))
    for y in range(h):
        for x in range(w):
            dx, dy = x - cx, y - cy
            r = math.hypot(dx, dy)
            if r < r_in or r > r_out:
                continue
            ang = math.atan2(dy, dx)
            rel = ((ang - astart) * sgn) % TAU
            t = rel / abs_span
            if t > 1.0:
                continue
            if jag > 0.0 and t > 0.9 and math.sin(ang * 11.0 + phase) > 1.0 - jag:
                continue
            u = (r - r_in) / max(1e-5, r_out - r_in)
            tp = taper * (1.0 - t) ** 1.35
            if u < tp:
                continue
            u2 = (u - tp) / max(1e-5, 1.0 - tp)
            # raggedy outer leading edge
            if jag > 0.0 and u2 > 0.86 and math.sin(ang * 14.0 + phase * 2.0) > 1.15 - jag:
                continue
            if u2 > 0.84:
                band = 3
            elif u2 > 0.58:
                band = 2
            elif u2 > 0.30:
                band = 1
            else:
                band = 0
            c = cols[band]
            a = max_alpha if not fade else int(max_alpha * (alpha_floor + (1.0 - alpha_floor) * t))
            a = max(48, min(255, (a // 32) * 32))
            if a > px[x, y][3]:
                px[x, y] = (c[0], c[1], c[2], a)
    cell.alpha_composite(overlay)


def crisp_ring(cell, cx, cy, rx, ry, thickness, col_a, col_b, alpha=230, phase=0.0,
               dash=0.0, gap=0.0, col_c=None):
    """Crisp elliptical energy ring (col_a core band, col_b trailing band)."""
    if rx <= 1 or ry <= 1:
        return
    w, h = cell.size
    overlay = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    px = overlay.load()
    x0 = max(0, int(cx - rx - 1))
    x1 = min(w - 1, int(cx + rx + 1))
    y0 = max(0, int(cy - ry - 1))
    y1 = min(h - 1, int(cy + ry + 1))
    for y in range(y0, y1 + 1):
        for x in range(x0, x1 + 1):
            nx = (x + 0.5 - cx) / rx
            ny = (y + 0.5 - cy) / ry
            v = math.hypot(nx, ny)
            if v <= 0.0:
                continue
            th = math.atan2(ny, nx)
            if gap > 0.0 and math.sin(th * 7.0 + phase * 2.0) > 1.0 - gap:
                continue
            dpx = (v - 1.0) * min(rx, ry)
            if -thickness <= dpx <= 0.0:
                if dash > 0.0 and math.sin(th * 12.0 + phase * 3.0) > 1.0 - dash:
                    continue
                if dpx > -thickness * 0.42:
                    c = col_a
                elif col_c is not None and dpx > -thickness * 0.72:
                    c = col_c
                else:
                    c = col_b
                if alpha > px[x, y][3]:
                    px[x, y] = (c[0], c[1], c[2], alpha)
    cell.alpha_composite(overlay)


def draw_dust(cell, x, y, r, seed=0, cols=(STONE_MID, STONE_LIGHT, STONE_HIGH), alpha=195):
    """Soft pixel-art dust puff cluster."""
    overlay = Image.new("RGBA", cell.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(overlay)
    rng = random.Random(seed)
    for i in range(5):
        ox = rng.randint(-r, r)
        oy = rng.randint(-max(1, r // 2), max(1, r // 2))
        rr = rng.randint(max(1, r // 3), max(2, r // 2 + 1))
        c = cols[i % len(cols)]
        d.ellipse((x + ox - rr, y + oy - rr * 0.8, x + ox + rr, y + oy + rr * 0.8),
                  fill=(c[0], c[1], c[2], alpha))
    cell.alpha_composite(overlay)


def draw_embers(cell, cx, base_y, spread, count, phase, cols, top=6, seed=0):
    """Rising, fading ember pixels. Loop with phase in radians."""
    overlay = Image.new("RGBA", cell.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(overlay)
    rng = random.Random(seed)
    span = max(1.0, base_y - top)
    for i in range(count):
        ox = rng.uniform(-spread, spread)
        lag = rng.random()
        speed = rng.uniform(0.55, 1.0)
        u = (phase / TAU * speed + lag) % 1.0
        ex = cx + ox * (0.35 + 0.75 * u) + math.sin(phase + i * 1.9) * 2.2
        ey = base_y - u * span
        a = int(255 * (1.0 - u * 0.78))
        a = max(48, (a // 32) * 32)
        c = cols[(i + int(lag * 10)) % len(cols)]
        sz = 2 if u < 0.42 else 1
        if u < 0.2:
            sz = 2
        ix, iy = int(ex), int(ey)
        if 1 <= ix < cell.width - sz and 1 <= iy < cell.height - sz:
            d.rectangle((ix, iy, ix + sz - 1, iy + sz - 1), fill=(c[0], c[1], c[2], a))
    cell.alpha_composite(overlay)


def draw_sparks(cell, cx, cy, r, count, phase, cols=(GOLD_BRIGHT, EMBER_BRIGHT, GOLD_WHITE), seed=0):
    overlay = Image.new("RGBA", cell.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(overlay)
    rng = random.Random(seed)
    w, h = cell.size
    for i in range(count):
        ang = rng.uniform(0, TAU) + phase * 0.6
        dist = r * rng.uniform(0.35, 1.0)
        x = int(cx + math.cos(ang) * dist)
        y = int(cy + math.sin(ang) * dist * 0.85)
        c = cols[i % len(cols)]
        for ox, oy in (((0, 0), (1, 0), (0, 1)) if i % 3 == 0 else ((0, 0), (1, 0))):
            px_, py_ = x + ox, y + oy
            if 1 <= px_ < w - 1 and 1 <= py_ < h - 1:
                d.point((px_, py_), fill=c)
    cell.alpha_composite(overlay)


def draw_chain_segment(d, p0, p1, link=4, thick=2, col=IRON_MID, hi=IRON_LIGHT, shade=IRON_DARK):
    """Draws small alternating chain links along p0->p1."""
    x0, y0 = p0
    x1, y1 = p1
    dist = math.hypot(x1 - x0, y1 - y0)
    n = max(1, int(dist / link))
    for i in range(n + 1):
        t = i / max(1, n)
        x = x0 + (x1 - x0) * t
        y = y0 + (y1 - y0) * t
        if i % 2 == 0:
            d.rectangle((int(round(x)) - 1, int(round(y)) - 1, int(round(x)) + 1, int(round(y)) + 1), fill=col)
            d.point((int(round(x)) - 1, int(round(y)) - 1), fill=hi)
            d.point((int(round(x)) + 1, int(round(y)) + 1), fill=shade)
        else:
            d.point((int(round(x)), int(round(y))), fill=hi)
            d.point((int(round(x)) + 1, int(round(y))), fill=col)
            d.point((int(round(x)), int(round(y)) + 1), fill=shade)


# ===========================================================================
# WORLD TILESET  (256 x 128 -> 8 x 4 cells of 32 x 32, indices 0..31)
# ===========================================================================

class Tile32:
    """32x32 wrapped tile canvas; drawing wraps around edges for seamless tiling."""

    def __init__(self, base=(0, 0, 0, 0)):
        self.img = Image.new("RGBA", (32, 32), base)
        self.d = ImageDraw.Draw(self.img)

    def fill(self, col):
        self.d.rectangle((0, 0, 31, 31), fill=col)

    def px(self, x, y, col):
        self.img.putpixel((int(x) % 32, int(y) % 32), col)

    def gpx(self, x, y, default=(0, 0, 0, 0)):
        if 0 <= x < 32 and 0 <= y < 32:
            return self.img.getpixel((x, y))
        return default

    def rect(self, x, y, w, h, col):
        if w <= 0 or h <= 0:
            return
        for oy in (-32, 0, 32):
            for ox in (-32, 0, 32):
                x0, y0 = x + ox, y + oy
                if x0 >= 32 or y0 >= 32 or x0 + w <= 0 or y0 + h <= 0:
                    continue
                self.d.rectangle((x0, y0, x0 + w - 1, y0 + h - 1), fill=col)

    def ellipse(self, x0, y0, x1, y1, fill=None, outline=None):
        for oy in (-32, 0, 32):
            for ox in (-32, 0, 32):
                a, b, c, e = x0 + ox, y0 + oy, x1 + ox, y1 + oy
                if c < 0 or e < 0 or a > 31 or b > 31:
                    continue
                self.d.ellipse((a, b, c, e), fill=fill, outline=outline)

    def line(self, x0, y0, x1, y1, fill, width=1):
        for oy in (-32, 0, 32):
            for ox in (-32, 0, 32):
                a, b, c, e = x0 + ox, y0 + oy, x1 + ox, y1 + oy
                if max(a, c) < 0 or min(a, c) > 31 or max(b, e) < 0 or min(b, e) > 31:
                    continue
                self.d.line((a, b, c, e), fill=fill, width=width)

    def poly(self, pts, fill):
        for oy in (-32, 0, 32):
            for ox in (-32, 0, 32):
                shifted = [(x + ox, y + oy) for x, y in pts]
                xs = [p[0] for p in shifted]
                ys = [p[1] for p in shifted]
                if max(xs) < 0 or min(xs) > 31 or max(ys) < 0 or min(ys) > 31:
                    continue
                self.d.polygon(shifted, fill=fill)


def _bevel_stone(tc, x, y, w, h, base, hi, lo, rng=None, hi_px=None, lo_px=None, corners=True):
    tc.rect(x, y, w, h, base)
    tc.rect(x, y, w - 1, 1, hi)
    tc.rect(x, y, 1, h - 1, hi)
    tc.rect(x, y + h - 1, w, 1, lo)
    tc.rect(x + w - 1, y, 1, h, lo)
    if corners:
        # knock 1px off corners for a hand-cut cobble feel
        for cx, cy in ((x, y), (x + w - 1, y), (x, y + h - 1), (x + w - 1, y + h - 1)):
            tc.px(cx, cy, lo if (cx, cy) in ((x, y), (x + w - 1, y + h - 1)) else hi)
    if rng and hi_px:
        for _ in range(hi_px):
            tx = x + 1 + rng.randrange(max(1, w - 2))
            ty = y + 1 + rng.randrange(max(1, h - 2))
            tc.px(tx, ty, STONE_LIGHT if rng.random() < 0.75 else STONE_MID)
    if rng and lo_px:
        for _ in range(lo_px):
            tx = x + 1 + rng.randrange(max(1, w - 2))
            ty = y + 1 + rng.randrange(max(1, h - 2))
            tc.px(tx, ty, STONE_DEEP if rng.random() < 0.7 else STONE_DARK)


def _cobble_tile(seed, moss=False, ash=False):
    rng = random.Random(seed)
    tc = Tile32(STONE_DEEP)
    starts = [0, 5, 2, 7]
    widths_pat = [
        [11, 10, 11],
        [10, 12, 10],
        [12, 10, 10],
        [10, 11, 11],
    ]
    for r in range(4):
        y = r * 8
        x = starts[r]
        for w in widths_pat[r]:
            sw, sh = w - 1, 7
            sx, sy = x, y
            base = rng.choice([STONE_DARK, STONE_DARK, STONE_MID, STONE_MID, STONE_DARK])
            hi = STONE_LIGHT if base == STONE_MID else STONE_MID
            _bevel_stone(tc, sx, sy, sw, sh, base, hi, STONE_DEEP, rng, hi_px=2, lo_px=1)
            if rng.random() < 0.6:
                tc.px(sx + 1, sy + 1, STONE_HIGH)
            x += w
    if moss:
        centers = [(3, 8), (14, 15), (25, 23), (19, 5), (8, 29), (29, 10)]
        for cx, cy in centers:
            for _ in range(rng.randint(4, 7)):
                mx = cx + rng.randint(-2, 2)
                my = cy + rng.randint(-1, 1)
                if tc.gpx(mx % 32, my % 32) == STONE_DEEP:
                    tc.px(mx, my, MOSS_MID if rng.random() < 0.45 else MOSS_DARK)
                elif rng.random() < 0.35:
                    tc.px(mx, my, MOSS_DARK)
            tc.px(cx, cy, MOSS_DARK)
    if ash:
        for cx, cy in [(6, 6), (20, 12), (27, 26), (12, 22), (17, 2), (2, 17)]:
            for _ in range(rng.randint(2, 5)):
                ax = cx + rng.randint(-2, 2)
                ay = cy + rng.randint(-1, 1)
                tc.px(ax, ay, rng.choice([BONE_DARK, BONE_MID, STONE_HIGH, STONE_LIGHT]))
        for _ in range(10):
            tc.px(rng.randrange(32), rng.randrange(32), rng.choice([BONE_DARK, STONE_LIGHT]))
    return tc.img


def _flagstone_tile(seed, crack=True, moss=True):
    rng = random.Random(seed)
    tc = Tile32(STONE_DEEP)
    for sy in (1, 17):
        for sx in (1, 17):
            base = rng.choice([STONE_DARK, STONE_DARK, STONE_MID])
            hi = STONE_LIGHT if base == STONE_MID else STONE_MID
            tc.rect(sx, sy, 15, 15, base)
            tc.rect(sx, sy, 14, 1, hi)
            tc.rect(sx, sy, 1, 14, hi)
            tc.rect(sx, sy + 14, 15, 1, STONE_DEEP)
            tc.rect(sx + 14, sy, 1, 15, STONE_DEEP)
            tc.px(sx, sy, STONE_MID)
            tc.px(sx + 14, sy + 14, STONE_DARK)
            # chiselled surface flecks
            for _ in range(12):
                tx = sx + 1 + rng.randrange(13)
                ty = sy + 1 + rng.randrange(13)
                c = rng.choice([STONE_MID, STONE_DARK, STONE_MID, STONE_LIGHT if rng.random() < 0.2 else STONE_DARK])
                if tc.gpx(tx, ty)[:3] != c[:3]:
                    tc.px(tx, ty, c)
            if rng.random() < 0.7:
                # small edge chip
                cy = sy + 2 + rng.randrange(10)
                tc.px(sx, cy, STONE_DEEP)
                tc.px(sx, cy + 1, STONE_DEEP)
    if crack:
        crack_pts = [(4, 0), (6, 3), (7, 6), (10, 8), (9, 12), (12, 15), (14, 19), (13, 23), (16, 26), (15, 29), (13, 31)]
        for i in range(len(crack_pts) - 1):
            x0, y0 = crack_pts[i]
            x1, y1 = crack_pts[i + 1]
            tc.line(x0, y0, x1, y1, OUTLINE)
            tc.line(x0 - 1, y0, x1 - 1, y1, STONE_LIGHT if (i % 2 == 0) else STONE_DEEP)
        for seg in [((9, 12), (4, 14)), ((4, 14), (2, 19)), ((14, 19), (20, 21)), ((20, 21), (22, 26)), ((22, 26), (28, 28))]:
            tc.line(seg[0][0], seg[0][1], seg[1][0], seg[1][1], OUTLINE)
        tc.px(7, 5, STONE_MID)
        tc.px(11, 9, STONE_MID)
        tc.px(15, 20, STONE_MID)
        if moss:
            for mx, my in [(6, 4), (8, 11), (13, 20), (21, 23), (4, 15)]:
                tc.px(mx, my, MOSS_MID)
                tc.px(mx + 1, my, MOSS_DARK)
                tc.px(mx, my + 1, MOSS_DARK)
    return tc.img


def _marble_tile(seed, inlay=False):
    rng = random.Random(seed)
    tc = Tile32(STONE_DEEP)
    for sy in (1, 17):
        for sx in (1, 17):
            tc.rect(sx, sy, 15, 15, STONE_DARK)
            # diagonal smooth marbling streaks
            for k in range(3):
                ox = rng.randint(0, 9)
                pts = []
                for step in range(7):
                    px_ = sx + ((ox + step * 2 + k * 5) % 14)
                    py_ = sy + ((step * 2 + k * 4) % 14)
                    pts.append((px_, py_))
                for i in range(len(pts) - 1):
                    if abs(pts[i][0] - pts[i + 1][0]) <= 3 and abs(pts[i][1] - pts[i + 1][1]) <= 3:
                        tc.line(pts[i][0], pts[i][1], pts[i + 1][0], pts[i + 1][1], STONE_MID)
            for _ in range(14):
                tx = sx + 1 + rng.randrange(13)
                ty = sy + 1 + rng.randrange(13)
                tc.px(tx, ty, rng.choice([STONE_MID, STONE_DARK, STONE_DARK, STONE_LIGHT if rng.random() < 0.15 else STONE_DARK]))
            # sheen highlight top-left, shadow bottom-right
            tc.rect(sx + 1, sy + 1, 5, 1, STONE_LIGHT)
            tc.rect(sx + 1, sy + 1, 1, 4, STONE_MID)
            tc.px(sx + 2, sy + 1, STONE_HIGH)
            tc.rect(sx + 12, sy + 13, 2, 1, STONE_DEEP)
            tc.rect(sx + 13, sy + 11, 1, 3, STONE_DEEP)
    if inlay:
        # subtle geometric inlay: central diamond + slab corner accents
        def diamond(cx, cy, rad, col):
            for i in range(rad + 1):
                w = rad - i
                tc.px(cx - w, cy - i, col)
                tc.px(cx + w, cy - i, col)
                tc.px(cx - w, cy + i, col)
                tc.px(cx + w, cy + i, col)
        diamond(16, 16, 10, STONE_DEEP)
        diamond(16, 16, 9, BRONZE_DARK)
        diamond(16, 16, 8, STONE_MID)
        diamond(16, 16, 7, STONE_DARK)
        diamond(16, 16, 4, STONE_MID)
        diamond(16, 16, 2, BRONZE_MID)
        tc.px(15, 15, GOLD_MID)
        tc.px(16, 16, GOLD_MID)
        tc.px(16, 15, BRONZE_MID)
        for cx, cy in [(4, 4), (28, 4), (4, 28), (28, 28)]:
            diamond(cx, cy, 3, STONE_MID)
            tc.px(cx, cy, BRONZE_MID)
            tc.px(cx - 1, cy - 1, BRONZE_DARK)
        for cx, cy in [(20, 6), (12, 26), (26, 22), (6, 12)]:
            tc.px(cx, cy, STONE_LIGHT)
    return tc.img


def _crypt_stone_tile(seed, detail=False):
    rng = random.Random(seed)
    tc = Tile32(STONE_DEEP)
    # 4 rough courses with uneven stone widths summing to 32
    patterns = [
        (0, [9, 12, 11]),
        (3, [11, 9, 12]),
        (6, [8, 12, 12]),
        (1, [12, 11, 9]),
    ]
    for r, (start, widths) in enumerate(patterns):
        y = r * 8
        x = start
        for w in widths:
            sw, sh = w - 1, 7
            base = rng.choice([STONE_DARK, IRON_DARK, STONE_DARK, STONE_MID])
            hi = STONE_MID if base != STONE_MID else STONE_LIGHT
            _bevel_stone(tc, x, y, sw, sh, base, hi, STONE_DEEP, rng, hi_px=3, lo_px=1, corners=False)
            # rough chipped edges
            if rng.random() < 0.7:
                cy = y + 1 + rng.randrange(5)
                tc.px(x + sw - 1, cy, STONE_DEEP)
            x += w
    # damp mossy darkness and water sheen seam
    for _ in range(26):
        tx, ty = rng.randrange(32), rng.randrange(32)
        if tc.gpx(tx, ty) == STONE_DEEP and rng.random() < 0.75:
            tc.px(tx, ty, MOSS_DARK if rng.random() < 0.7 else OUTLINE)
    # shallow puddle band along the bottom
    tc.rect(2, 29, 26, 3, (22, 27, 38, 255))
    tc.rect(5, 29, 10, 1, (36, 44, 58, 255))
    tc.rect(18, 30, 8, 1, (30, 38, 52, 255))
    tc.rect(8, 30, 3, 1, STONE_LIGHT)
    tc.rect(23, 29, 2, 1, IRON_LIGHT)
    tc.rect(13, 31, 2, 1, STONE_DARK)
    for mx, my in [(1, 27), (29, 28), (30, 25), (3, 26)]:
        tc.px(mx, my, MOSS_DARK)
        tc.px(mx + 1, my, MOSS_MID)
    if detail:
        # little skull resting in the moss (left side)
        tc.ellipse(5, 15, 11, 21, fill=BONE_MID)
        tc.rect(6, 15, 4, 2, BONE_LIGHT)
        tc.px(6, 17, OUTLINE)
        tc.px(9, 17, OUTLINE)
        tc.px(7, 20, OUTLINE)
        tc.px(8, 20, OUTLINE)
        tc.rect(7, 21, 3, 1, BONE_DARK)
        # crossed bones lower right
        tc.line(17, 24, 25, 28, BONE_MID, 2)
        tc.line(21, 23, 18, 28, BONE_DARK, 2)
        tc.px(17, 24, BONE_LIGHT)
        tc.px(21, 23, BONE_LIGHT)
        # iron drain grate in lower-left corner
        tc.rect(2, 21, 11, 8, STONE_DEEP)
        tc.rect(3, 22, 9, 6, OUTLINE)
        for bx in (4, 6, 8, 10):
            tc.rect(bx, 22, 1, 6, IRON_MID)
            tc.px(bx, 22, IRON_LIGHT)
        tc.rect(3, 22, 9, 1, IRON_DARK)
        tc.rect(3, 27, 9, 1, IRON_DARK)
        tc.px(3, 22, IRON_LIGHT)
        tc.px(11, 22, IRON_LIGHT)
        # moss around grate & skull
        for mx, my in [(2, 20), (12, 21), (4, 14), (12, 17), (14, 23), (22, 29), (27, 22)]:
            tc.px(mx, my, MOSS_MID if rng.random() < 0.5 else MOSS_DARK)
    return tc.img


def _bridge_paving_tile(seed, ash=False):
    rng = random.Random(seed)
    tc = Tile32(STONE_DEEP)
    # two courses of large slabs with running-bond offset, 16px high each
    rows = [(0, 0), (16, 8)]
    for y0, off in rows:
        # slabs: start at off, widths 16 each, clipped/wrapped through rect()
        for i in range(2):
            sx = (off + i * 16 + 1)
            sy = y0 + 1
            base = rng.choice([STONE_DARK, STONE_MID, STONE_DARK, STONE_MID])
            hi = STONE_LIGHT if base == STONE_MID else STONE_MID
            tc.rect(sx, sy, 14, 14, base)
            tc.rect(sx, sy, 13, 1, hi)
            tc.rect(sx, sy, 1, 13, hi)
            tc.rect(sx, sy + 13, 14, 1, STONE_DEEP)
            tc.rect(sx + 13, sy, 1, 14, STONE_DEEP)
            tc.px(sx, sy, STONE_HIGH if rng.random() < 0.5 else STONE_LIGHT)
            # weathering streaks & chisel marks
            for _ in range(14):
                tx = sx + 1 + rng.randrange(12)
                ty = sy + 1 + rng.randrange(12)
                tc.px(tx, ty, rng.choice([STONE_DARK, STONE_MID, STONE_DEEP, STONE_LIGHT if rng.random() < 0.16 else STONE_DARK]))
            # chipped corner
            if rng.random() < 0.6:
                cx_ = sx + rng.choice([0, 12, 13])
                cy_ = sy + rng.choice([0, 12, 13])
                tc.px(cx_, cy_, STONE_DEEP)
                tc.px(cx_ + (1 if cx_ == sx else -1), cy_, STONE_DARK)
            # thin hairline crack
            if rng.random() < 0.45:
                tx = sx + 3 + rng.randrange(6)
                ty = sy + 2
                for k in range(5):
                    tc.px(tx + (k % 2), ty + k, STONE_DEEP if k % 2 == 0 else STONE_DARK)
    if ash:
        for cx, cy, ln in [(4, 4, 5), (18, 8, 4), (9, 19, 6), (27, 22, 4), (20, 28, 5), (14, 14, 3)]:
            for k in range(ln):
                ax = (cx + k) % 32
                ay = (cy + (k % 2)) % 32
                if rng.random() < 0.85:
                    tc.px(ax, ay, rng.choice([BONE_DARK, BONE_MID, STONE_LIGHT, BONE_MID]))
                if rng.random() < 0.4:
                    tc.px(ax, ay + 1, BONE_DARK)
        for _ in range(14):
            tc.px(rng.randrange(32), rng.randrange(32), rng.choice([BONE_MID, BONE_DARK, STONE_DARK]))
    return tc.img


def _sanctum_tile(seed, scorched=False):
    rng = random.Random(seed)
    tc = Tile32(STONE_DEEP)
    # dark base field
    tc.fill(STONE_DEEP)
    for y in range(3, 29):
        for x in range(3, 29):
            d_ = abs(x - 16) + abs(y - 16)
            if 3 <= x <= 28 and 3 <= y <= 28:
                col = STONE_DARK if ((x // 4 + y // 4) % 2 == 0) else STONE_DEEP
                if d_ <= 5:
                    col = STONE_DARK if d_ > 2 else IRON_DARK
                tc.px(x, y, col)
    # inner recessed panel & diamond motif
    tc.rect(4, 4, 24, 1, STONE_DEEP)
    tc.rect(4, 27, 24, 1, STONE_MID)
    # ornate bronze border frame (2px, seamless grid when tiled)
    tc.rect(0, 0, 32, 1, BRONZE_DARK)
    tc.rect(0, 31, 32, 1, BRONZE_DARK)
    tc.rect(0, 0, 1, 32, BRONZE_DARK)
    tc.rect(31, 0, 1, 32, BRONZE_DARK)
    tc.rect(1, 1, 30, 1, BRONZE_MID)
    tc.rect(1, 30, 30, 1, BRONZE_MID)
    tc.rect(1, 1, 1, 30, BRONZE_MID)
    tc.rect(30, 1, 1, 30, BRONZE_MID)
    # inner thin bright trim
    tc.rect(2, 2, 28, 1, GOLD_MID)
    tc.rect(2, 29, 28, 1, BRONZE_MID)
    tc.rect(2, 2, 1, 28, BRONZE_MID)
    tc.rect(29, 2, 1, 28, BRONZE_DARK)
    # corner rivets and mid-edge studs
    for rx, ry in [(2, 2), (29, 2), (2, 29), (29, 29)]:
        tc.px(rx, ry, GOLD_BRIGHT)
    for sx, sy in [(16, 1), (16, 30), (1, 16), (30, 16)]:
        tc.px(sx, sy, GOLD_MID)
        tc.px(sx, sy - 1, BRONZE_DARK)
    # central bronze diamond emblem
    for i in range(7):
        w = 6 - i
        tc.px(16 - w, 16 - i, BRONZE_DARK)
        tc.px(16 + w, 16 - i, BRONZE_DARK)
        tc.px(16 - w, 16 + i, BRONZE_DARK)
        tc.px(16 + w, 16 + i, BRONZE_DARK)
    for i in range(5):
        w = 4 - i
        tc.px(16 - w, 16 - i, BRONZE_MID)
        tc.px(16 + w, 16 - i, BRONZE_MID)
        tc.px(16 - w, 16 + i, BRONZE_MID)
        tc.px(16 + w, 16 + i, BRONZE_MID)
    tc.rect(15, 15, 3, 3, GOLD_MID)
    tc.px(15, 15, GOLD_BRIGHT)
    tc.px(17, 17, BRONZE_DARK)
    # subtle corner filigree curls
    for ox, oy in [(5, 5), (25, 5), (5, 25), (25, 25)]:
        tc.px(ox, oy, BRONZE_MID)
        tc.px(ox + (1 if ox < 16 else -1), oy, BRONZE_DARK)
        tc.px(ox, oy + (1 if oy < 16 else -1), BRONZE_DARK)
    if scorched:
        # scorched, cracked variant
        for _ in range(60):
            tx, ty = rng.randint(4, 27), rng.randint(4, 27)
            d_ = abs(tx - 16) + abs(ty - 16)
            if d_ < 9 and rng.random() < 0.7:
                tc.px(tx, ty, OUTLINE if rng.random() < 0.6 else (22, 18, 22, 255))
            elif rng.random() < 0.35:
                tc.px(tx, ty, STONE_DEEP)
        # cracks with ember glow
        cracks = [
            [(10, 6), (12, 10), (11, 14), (15, 17), (17, 21), (21, 24), (24, 28)],
            [(15, 17), (19, 15), (22, 11), (26, 9)],
            [(11, 14), (7, 15), (5, 18)],
        ]
        for pts in cracks:
            for i in range(len(pts) - 1):
                tc.line(pts[i][0], pts[i][1], pts[i + 1][0], pts[i + 1][1], OUTLINE)
            for k, (px_, py_) in enumerate(pts):
                if k % 2 == 0 and k > 0:
                    tc.px(px_ + 1, py_, EMBER_DARK)
                    tc.px(px_, py_ + 1, EMBER_MID)
        for ex, ey in [(12, 10), (15, 17), (21, 24), (19, 15), (7, 15)]:
            tc.px(ex, ey, EMBER_MID)
            tc.px(ex + 1, ey, EMBER_BRIGHT if rng.random() < 0.5 else EMBER_DARK)
        # damaged trim chunk
        tc.rect(25, 0, 3, 2, STONE_DEEP)
        tc.px(26, 2, STONE_DARK)
        tc.px(25, 1, OUTLINE)
        tc.px(27, 0, OUTLINE)
        tc.px(21, 2, BRONZE_MID)
    return tc.img


def _carpet_center(seed):
    rng = random.Random(seed)
    tc = Tile32(CRIMSON_DARK)
    # woven base with subtle vertical ribbing
    for y in range(32):
        for x in range(32):
            rib = x % 4
            if rib == 0:
                c = CRIMSON_DARK
            elif rib == 1:
                c = CRIMSON_MID if (y % 2 == 0) else (128, 28, 40, 255)
            elif rib == 2:
                c = (88, 18, 30, 255)
            else:
                c = BLOOD_DEEP if (y % 3 == 0) else (126, 26, 38, 255)
            tc.px(x, y, c)
    # damask motif: 4x4 diamonds every 8px with tiny cross highlights
    for cy in (4, 12, 20, 28):
        for cx in (4, 12, 20, 28):
            tc.px(cx, cy - 2, CRIMSON_MID)
            tc.px(cx, cy + 2, BLOOD_DEEP)
            tc.px(cx - 2, cy, CRIMSON_MID)
            tc.px(cx + 2, cy, BLOOD_DEEP)
            tc.px(cx - 1, cy - 1, CRIMSON_MID)
            tc.px(cx + 1, cy - 1, CRIMSON_MID)
            tc.px(cx - 1, cy + 1, BLOOD_DEEP)
            tc.px(cx + 1, cy + 1, BLOOD_DEEP)
            tc.px(cx, cy, CRIMSON_HIGH)
            tc.px(cx - 1, cy, CRIMSON_MID)
            tc.px(cx, cy - 1, CRIMSON_MID)
            # connecting stitch pixels
            tc.px(cx + 4, cy, CRIMSON_DARK)
            tc.px(cx, cy + 4, CRIMSON_DARK)
    # faint wear/thread flecks, deterministic
    for _ in range(22):
        tx, ty = rng.randrange(32), rng.randrange(32)
        cur = tc.gpx(tx, ty)
        if cur[:3] == CRIMSON_DARK[:3]:
            tc.px(tx, ty, (98, 20, 32, 255) if rng.random() < 0.5 else CRIMSON_MID)
    return tc.img


def _carpet_edge(seed):
    rng = random.Random(209)
    tc = Tile32((0, 0, 0, 0))
    # body matches center carpet (cols 0..19)
    body = _carpet_center(seed)
    body_px = body.load()
    for y in range(32):
        for x in range(20):
            tc.px(x, y, body_px[x, y])
    # gold trim bands
    for y in range(32):
        tc.px(20, y, BLOOD_DEEP)
        tc.px(21, y, BRONZE_DARK)
        tc.px(22, y, GOLD_MID)
        tc.px(23, y, GOLD_BRIGHT if (y % 4 != 3) else GOLD_MID)
        tc.px(24, y, GOLD_MID if (y % 2 == 0) else BRONZE_MID)
        tc.px(25, y, BRONZE_MID)
        tc.px(26, y, BLOOD_DEEP)
    # woven gold chevrons on the trim
    for y in range(1, 32, 4):
        tc.px(22, y, GOLD_WHITE)
        tc.px(23, y + 1, BRONZE_DARK)
        tc.px(24, y + 2, GOLD_BRIGHT)
    # frayed tassels / loose threads hanging off the right edge
    for y in range(32):
        if y % 3 == 2:
            continue
        length = 2 + ((y * 7 + 3) % 4)
        if y % 8 == 5:
            length = 1
        for k in range(length):
            x = 27 + k
            if x > 31:
                break
            if k == length - 1 and (y % 2 == 0):
                tc.px(x, y, GOLD_MID if y % 4 == 0 else BRONZE_MID)
            else:
                tc.px(x, y, rng.choice([GOLD_MID, GOLD_MID, BRONZE_MID, GOLD_BRIGHT if rng.random() < 0.2 else GOLD_MID]))
        # occasional loose crimson thread curled downward
        if y % 6 == 1:
            tc.px(27, y, CRIMSON_DARK)
            tc.px(27, y + 1, CRIMSON_MID)
    return tc.img


def _steps_tile(seed):
    rng = random.Random(seed)
    tc = Tile32(STONE_DEEP)
    # 3 worn stone steps with lit treads and dark risers
    bands = [(0, 10), (11, 10), (22, 10)]
    for idx, (y0, h) in enumerate(bands):
        # tread top surface
        tc.rect(0, y0, 32, 3, STONE_MID if idx % 2 == 0 else STONE_DARK)
        tc.rect(0, y0, 32, 1, STONE_LIGHT)
        tc.rect(0, y0 + 2, 32, 1, STONE_DARK if idx % 2 == 0 else STONE_DEEP)
        # tread mid with wear variation
        tc.rect(0, y0 + 3, 32, 3, STONE_DARK if idx % 2 == 0 else STONE_MID)
        for _ in range(18):
            tx = rng.randrange(32)
            ty = y0 + 1 + rng.randrange(4)
            tc.px(tx, ty, rng.choice([STONE_MID, STONE_LIGHT, STONE_DARK, STONE_DEEP]))
        # worn bright center patch
        tc.rect(9, y0 + 1, 12, 1, STONE_LIGHT if idx % 2 else STONE_MID)
        tc.rect(12, y0 + 2, 7, 1, STONE_HIGH if idx == 1 else STONE_LIGHT)
        # riser (vertical face)
        tc.rect(0, y0 + 6, 32, 3, STONE_DEEP)
        tc.rect(0, y0 + 6, 32, 1, STONE_DARK)
        tc.rect(0, y0 + 8, 32, 1, OUTLINE)
        # stone block joints staggered
        for jx in ((4, 20), (12, 27), (6, 22))[idx]:
            tc.rect(jx, y0, 1, 9, STONE_DEEP)
            tc.rect(jx + 1, y0 + 1, 1, 3, STONE_MID)
        # chips/cracks
        if idx == 0:
            tc.px(16, y0 + 4, STONE_DEEP)
            tc.px(17, y0 + 5, STONE_DEEP)
        elif idx == 1:
            tc.px(3, y0 + 2, STONE_DEEP)
            tc.px(4, y0 + 3, STONE_DEEP)
            tc.px(25, y0 + 5, STONE_LIGHT)
        else:
            tc.px(14, y0 + 3, STONE_DEEP)
            tc.px(15, y0 + 4, STONE_DARK)
            tc.px(28, y0 + 1, MOSS_DARK)
            tc.px(29, y0 + 2, MOSS_MID)
    # trailing bottom edge blends to next tile's top
    tc.rect(0, 31, 32, 1, STONE_DARK)
    return tc.img


def _ash_drift_tile(seed):
    rng = random.Random(seed)
    tc = Tile32(STONE_DEEP)
    # dark flagstone base (mini 16px slabs)
    for sy in (1, 17):
        for sx in (1, 17):
            base = rng.choice([STONE_DARK, STONE_DEEP, STONE_DARK])
            tc.rect(sx, sy, 15, 15, base)
            tc.rect(sx, sy, 14, 1, STONE_MID if base == STONE_DARK else STONE_DARK)
            tc.rect(sx, sy, 1, 14, STONE_DARK if base == STONE_DARK else STONE_DEEP)
            for _ in range(8):
                tx = sx + 1 + rng.randrange(13)
                ty = sy + 1 + rng.randrange(13)
                tc.px(tx, ty, rng.choice([STONE_DARK, STONE_DEEP, STONE_MID]))
    # ash drift: irregular wind-piled ash bank (overlay friendly, opaque)
    for y in range(7, 28):
        # asymmetric lobed silhouette across the tile center
        t = (y - 7) / 20.0
        half = 4.5 + 10.5 * math.sin(math.pi * t) ** 0.8
        cx_ = 16 + 2.2 * math.sin(t * 3.1) + 1.5 * math.sin(t * 7.0)
        for x in range(32):
            d_ = abs(x + 0.5 - cx_)
            if d_ > half + 1.8 * math.sin(x * 1.7 + y * 0.9):
                continue
            rel = d_ / max(1.0, half)
            if rel > 0.82:
                if rng.random() < 0.5:
                    tc.px(x, y, BONE_DARK if rng.random() < 0.6 else STONE_MID)
            elif rel > 0.55:
                tc.px(x, y, BONE_DARK)
            elif rel > 0.28:
                tc.px(x, y, BONE_MID if (y > 10) else BONE_DARK)
            else:
                tc.px(x, y, BONE_LIGHT if (y < 21) else BONE_MID)
    # wind-blown ripples & scattered grains
    for _ in range(95):
        tx, ty = rng.randrange(32), rng.randrange(32)
        cur = tc.gpx(tx, ty)
        if cur[:3] in (BONE_MID[:3], BONE_LIGHT[:3], BONE_DARK[:3], STONE_MID[:3]):
            if cur[:3] == BONE_MID[:3] and rng.random() < 0.45:
                tc.px(tx, ty, STONE_LIGHT if rng.random() < 0.5 else BONE_DARK)
            elif cur[:3] == BONE_LIGHT[:3] and rng.random() < 0.45:
                tc.px(tx, ty, BONE_MID if rng.random() < 0.6 else STONE_HIGH)
            elif cur[:3] == BONE_DARK[:3] and rng.random() < 0.4:
                tc.px(tx, ty, STONE_MID if rng.random() < 0.5 else BONE_DARK)
            else:
                tc.px(tx, ty, rng.choice([BONE_MID, BONE_DARK, STONE_LIGHT, BONE_DARK]))
        elif rng.random() < 0.20:
            tc.px(tx, ty, rng.choice([BONE_DARK, STONE_MID]))
    # wind-carved ripple crests
    for y, x0, x1 in [(15, 14, 19), (18, 11, 17), (21, 16, 23), (23, 12, 17), (11, 13, 17)]:
        for x in range(x0, x1):
            tc.px(x, y, STONE_LIGHT if (x + y) % 3 else BONE_LIGHT)
    return tc.img


def _wall_front_tile(seed, niche=False):
    rng = random.Random(seed)
    tc = Tile32(STONE_DEEP)
    # ashlar masonry courses 8px tall, staggered joints
    rows = [
        (0, [16, 16, 0]),
        (8, [0, 11, 21]),
        (16, [8, 16, 8]),
        (24, [0, 13, 19]),
    ]
    for y, widths in rows:
        x = 0
        for w in widths:
            if w == 0:
                continue
            base = rng.choice([STONE_DARK, STONE_DARK, STONE_DEEP, STONE_DARK])
            sw, sh = w - 1, 7
            tc.rect(x + 1, y, sw, sh, base)
            # top & left bevel, bottom/right mortar
            tc.rect(x + 1, y, sw - 1, 1, STONE_MID if base != STONE_MID else STONE_LIGHT)
            tc.rect(x + 1, y, 1, sh - 1, STONE_DARK if base == STONE_DARK else STONE_MID)
            tc.rect(x + 1, y + sh - 1, sw, 1, STONE_DEEP)
            # chisel texture
            for _ in range(max(3, w // 2)):
                tx = x + 2 + rng.randrange(max(1, sw - 2))
                ty = y + 1 + rng.randrange(5)
                tc.px(tx, ty, rng.choice([STONE_DARK, STONE_MID, STONE_DEEP, STONE_LIGHT if rng.random() < 0.12 else STONE_DARK]))
            # mortar vertical seam
            tc.rect(x, y, 1, 8, STONE_DEEP)
            x += w
        # mortar line at the bottom of course
        tc.rect(0, y + 7, 32, 1, OUTLINE if y in (15, 31) else STONE_DEEP)
    # subtle weather stains, moss in a couple joints
    for _ in range(14):
        tx, ty = rng.randrange(32), rng.randrange(32)
        if tc.gpx(tx, ty)[:3] == STONE_DEEP[:3]:
            tc.px(tx, ty, MOSS_DARK if rng.random() < 0.65 else STONE_DARK)
    for mx, my in [(9, 15), (24, 23), (4, 7)]:
        tc.px(mx, my, MOSS_DARK)
        tc.px(mx + 1, my, MOSS_MID if rng.random() < 0.5 else MOSS_DARK)
    if niche:
        # gothic pointed-arch niche with statue-like silhouette and bronze trim
        # carve recess
        for y in range(9, 31):
            if y < 14:
                half = max(0, (y - 8) // 1)  # widens downward into point arch
                half = max(1, int((y - 8) * 1.45))
            else:
                half = 7
            x0, x1 = 16 - half, 16 + half
            tc.rect(x0, y, x1 - x0 + 1, 1, VOID_DARK)
            # inner brick hints
            if y % 3 == 0:
                for x in range(x0 + 1, x1, 3):
                    tc.px(x, y, STONE_DEEP)
        # arch molding (outer ring of light stone + dark inner lip)
        for y in range(5, 31):
            if y < 13:
                half = max(1, int((y - 4) * 1.5))
            else:
                half = 9
            x0, x1 = 16 - half, 16 + half
            tc.px(x0 - 1, y, STONE_MID if y % 2 else STONE_LIGHT)
            tc.px(x1 + 1, y, STONE_DARK)
            tc.px(x0, y, STONE_DEEP if 13 <= y < 29 else STONE_DARK)
            tc.px(x1, y, STONE_DEEP if 13 <= y < 29 else STONE_DARK)
        # pointed apex keystone
        tc.px(16, 4, STONE_HIGH)
        tc.px(15, 5, STONE_LIGHT)
        tc.px(17, 5, STONE_MID)
        tc.px(16, 5, STONE_MID)
        # bronze trim inside arch crown
        for px_, py_ in [(16, 7), (15, 8), (17, 8), (14, 9), (18, 9)]:
            tc.px(px_, py_, BRONZE_MID)
        tc.px(16, 8, GOLD_MID)
        # small hooded reliquary statue silhouette at base of niche
        tc.rect(13, 24, 7, 6, STONE_DARK)
        tc.rect(14, 22, 5, 3, STONE_MID)
        tc.rect(15, 20, 3, 3, STONE_MID)
        tc.px(15, 20, STONE_LIGHT)
        tc.px(16, 21, STONE_LIGHT)
        tc.px(16, 23, GOLD_MID)
        tc.px(16, 24, BRONZE_MID)
        # niche sill
        tc.rect(10, 29, 13, 2, STONE_MID)
        tc.rect(10, 29, 13, 1, STONE_LIGHT)
        tc.rect(10, 31, 13, 1, STONE_DARK)
        # flanking pilasters: framed stone strips on both edges (pair into column when tiled)
        for px0 in (0, 28):
            tc.rect(px0, 0, 4, 32, STONE_DARK)
            tc.rect(px0 + 1, 0, 2, 32, STONE_MID)
            tc.rect(px0 + 1, 0, 1, 32, STONE_LIGHT)
            tc.rect(px0 + 3, 0, 1, 32, STONE_DEEP)
            # capital & base bands
            tc.rect(px0, 2, 4, 2, STONE_LIGHT)
            tc.rect(px0, 3, 4, 1, STONE_MID)
            tc.rect(px0, 27, 4, 2, STONE_MID)
            tc.rect(px0, 28, 4, 1, STONE_DEEP)
            tc.px(px0 + 1, 3, STONE_HIGH)
        # pilaster joints
        for jy in (10, 18, 24):
            tc.rect(1, jy, 2, 1, STONE_DARK)
            tc.rect(29, jy, 2, 1, STONE_DARK)
    return tc.img


def _wall_top_tile(seed, obsidian=False, mossy=False):
    rng = random.Random(seed)
    if obsidian:
        tc = Tile32(VOID_DARK)
        # dark obsidian slab cap with glossy bevel
        for y in range(32):
            for x in range(32):
                if y < 19:
                    tc.px(x, y, IRON_DARK if ((x + y) % 7) else STONE_DEEP)
                elif y < 23:
                    tc.px(x, y, STONE_DEEP)
                else:
                    tc.px(x, y, VOID_DARK)
        # slab seams
        tc.rect(0, 6, 32, 1, VOID_DARK)
        tc.rect(15, 0, 1, 20, VOID_DARK)
        tc.rect(15, 0, 1, 6, IRON_DARK)
        tc.rect(31, 6, 1, 1, VOID_DARK)
        # glossy bevel top edge & corner glints
        tc.rect(0, 1, 32, 1, IRON_MID)
        tc.rect(0, 2, 14, 1, IRON_MID)
        tc.rect(17, 2, 13, 1, IRON_DARK)
        tc.rect(1, 3, 5, 1, IRON_LIGHT)
        tc.rect(3, 4, 3, 1, IRON_LIGHT)
        tc.rect(20, 3, 4, 1, STONE_MID)
        for gx, gy in [(8, 9), (9, 9), (24, 11), (12, 15)]:
            tc.px(gx, gy, STONE_LIGHT)
        # bronze trim band
        tc.rect(0, 19, 32, 1, BRONZE_DARK)
        tc.rect(0, 20, 32, 1, BRONZE_MID)
        tc.rect(0, 21, 32, 1, BRONZE_DARK)
        for bx in range(2, 32, 6):
            tc.px(bx, 20, GOLD_MID)
            tc.px(bx + 1, 20, BRONZE_DARK)
        # deep front lip
        tc.rect(0, 22, 32, 1, OUTLINE)
        tc.rect(0, 26, 32, 1, (7, 7, 12, 255))
        tc.rect(0, 31, 32, 1, OUTLINE)
        return tc.img
    base = STONE_DEEP if not mossy else STONE_DEEP
    tc = Tile32(base)
    for y in range(32):
        for x in range(32):
            if y < 20:
                c = STONE_DARK
                if mossy and rng.random() < 0.3:
                    c = rng.choice([STONE_DEEP, STONE_DARK, STONE_DARK])
                tc.px(x, y, c)
            elif y < 23:
                tc.px(x, y, STONE_DEEP)
            else:
                tc.px(x, y, VOID_DARK if y < 28 else OUTLINE)
    # slab seams
    tc.rect(0, 9, 32, 1, STONE_DEEP)
    tc.rect(15, 0, 1, 19, STONE_DEEP)
    tc.rect(31, 19, 1, 1, STONE_DEEP)
    # beveled top highlight
    tc.rect(0, 1, 32, 1, STONE_MID)
    tc.rect(1, 2, 12, 1, STONE_MID)
    tc.rect(17, 2, 10, 1, STONE_DARK)
    tc.rect(2, 3, 5, 1, STONE_LIGHT)
    tc.rect(18, 3, 3, 1, STONE_MID)
    tc.px(3, 4, STONE_LIGHT)
    # top surface chips and flecks
    for _ in range(26):
        tx, ty = rng.randrange(32), rng.randrange(2, 18)
        tc.px(tx, ty, rng.choice([STONE_DARK, STONE_DEEP, STONE_MID, STONE_MID]))
    # front edge bevel line then deep shadow lip
    tc.rect(0, 18, 32, 1, STONE_MID)
    tc.rect(0, 19, 32, 1, STONE_DARK)
    tc.rect(0, 22, 32, 1, OUTLINE)
    if mossy:
        # moss clumps draped over the top edge
        for cx, cy, ln in [(4, 1, 6), (14, 2, 5), (25, 1, 5), (9, 18, 4)]:
            for k in range(ln):
                mx = cx + k
                tc.px(mx, cy + (k % 2), MOSS_DARK)
                if k % 2 == 0:
                    tc.px(mx, cy, MOSS_MID)
                if k < 3 and cy > 10:
                    tc.px(mx, cy + 2, MOSS_DARK)
        for _ in range(14):
            tx, ty = rng.randrange(32), rng.randrange(21, 31)
            tc.px(tx, ty, MOSS_DARK if rng.random() < 0.7 else STONE_DEEP)
    return tc.img


def _crypt_wall_front(seed):
    rng = random.Random(seed)
    tc = Tile32(STONE_DEEP)
    patterns = [(0, [8, 11, 13]), (4, [12, 10, 10]), (1, [9, 9, 14]), (6, [11, 12, 9])]
    for r, (start, widths) in enumerate(patterns):
        y = r * 8
        x = start
        for w in widths:
            sw, sh = w - 1, 7
            base = rng.choice([STONE_DARK, IRON_DARK, STONE_DARK, STONE_MID])
            hi = STONE_MID if base != STONE_MID else STONE_LIGHT
            tc.rect(x, y, sw, sh, base)
            tc.rect(x, y, sw - 1, 1, hi)
            tc.rect(x, y, 1, sh - 1, hi if base != STONE_MID else STONE_LIGHT)
            tc.rect(x, y + sh - 1, sw, 1, STONE_DEEP)
            tc.rect(x + sw - 1, y, 1, sh, OUTLINE if rng.random() < 0.4 else STONE_DEEP)
            # rough edges & chisel pits
            for _ in range(4):
                tx = x + 1 + rng.randrange(max(1, sw - 2))
                ty = y + 1 + rng.randrange(5)
                tc.px(tx, ty, rng.choice([STONE_DARK, STONE_DEEP, STONE_MID, STONE_DARK]))
            # rounded chip
            if rng.random() < 0.6:
                tc.px(x, y, STONE_DEEP)
                tc.px(x + sw - 1, y, STONE_DEEP)
            x += w
        tc.rect(0, y + 7, 32, 1, OUTLINE)
    # heavy moss draped along joints & hanging strands
    for cx, cy, ln in [(3, 7, 7), (16, 15, 6), (24, 23, 5), (9, 31, 8), (27, 7, 4), (12, 23, 4)]:
        for k in range(ln):
            mx = cx + k
            tc.px(mx, cy, MOSS_DARK)
            if k % 3 != 2:
                tc.px(mx, cy - 1, MOSS_DARK)
            if k % 2 == 0:
                tc.px(mx, cy, MOSS_MID)
            if k in (1, 4):
                tc.px(mx, cy + 1, MOSS_DARK)
                tc.px(mx, cy + 2, MOSS_MID if k == 1 else MOSS_DARK)
    for _ in range(24):
        tx, ty = rng.randrange(32), rng.randrange(32)
        if rng.random() < 0.55:
            tc.px(tx, ty, rng.choice([MOSS_DARK, MOSS_DARK, MOSS_MID if rng.random() < 0.2 else MOSS_DARK]))
    # damp drips
    for dx, dy0, dy1 in [(7, 15, 20), (21, 23, 29), (14, 7, 11)]:
        for y in range(dy0, dy1):
            cur = tc.gpx(dx, y)
            if cur[:3] in (STONE_DARK[:3], STONE_MID[:3], IRON_DARK[:3], STONE_DEEP[:3]):
                tc.px(dx, y, STONE_DEEP if (y - dy0) % 2 else (22, 26, 36, 255))
    return tc.img


def _parapet_tile(seed):
    rng = random.Random(seed)
    tc = Tile32((0, 0, 0, 0))
    # lower solid parapet wall with cap course
    tc.rect(0, 15, 32, 17, STONE_DEEP)
    # merlons (two per tile, seamless at edges): x 0..9 and 16..25, y 0..14
    for mx in (0, 16):
        mw = 10
        tc.rect(mx, 1, mw, 14, STONE_DARK)
        # cap stone on each merlon
        tc.rect(mx, 0, mw, 3, STONE_MID)
        tc.rect(mx, 0, mw - 1, 1, STONE_LIGHT)
        tc.rect(mx + mw - 1, 0, 1, 3, STONE_DARK)
        tc.rect(mx, 3, mw, 1, STONE_DEEP)
        # merlon body bevel & stone block
        tc.rect(mx + 1, 4, 1, 9, STONE_MID)
        tc.rect(mx + mw - 2, 4, 1, 10, STONE_DEEP)
        tc.rect(mx + 3, 7, 4, 1, STONE_DEEP)
        tc.rect(mx + 3, 8, 4, 1, STONE_DARK)
        tc.px(mx + 2, 5, STONE_LIGHT)
        # arrow slit
        tc.rect(mx + 4, 5, 1, 4, OUTLINE)
        tc.rect(mx + 3, 6, 3, 1, OUTLINE)
        tc.px(mx + 5, 9, STONE_MID)
        # chips & moss
        tc.px(mx + 8, 1, STONE_DARK)
        tc.px(mx + 1, 12, MOSS_DARK)
        tc.px(mx + 2, 12, MOSS_MID)
        tc.px(mx + 2, 13, MOSS_DARK)
    # cap rail across full width
    tc.rect(0, 15, 32, 3, STONE_MID)
    tc.rect(0, 15, 32, 1, STONE_LIGHT)
    tc.rect(0, 17, 32, 1, STONE_DARK)
    # parapet wall face blocks
    tc.rect(0, 18, 32, 14, STONE_DARK)
    # two courses of blocks
    for row, (y0, h, off) in enumerate([(18, 7, 0), (25, 7, 8)]):
        x = off
        for w in [16, 16]:
            sx = (x + 1) % 32
            tc.rect(sx, y0, 14, h - 1, rng.choice([STONE_DARK, STONE_MID, STONE_DARK]))
            tc.rect(sx, y0, 14, 1, STONE_MID if row == 0 else STONE_DARK)
            tc.rect(sx, y0, 1, h - 2, STONE_MID)
            tc.rect(sx + 13, y0, 1, h - 1, STONE_DEEP)
            x += w
        tc.rect(0, y0 + h - 1, 32, 1, STONE_DEEP)
        tc.rect(0, y0 + h, 32, 1, OUTLINE if row == 0 else STONE_DEEP)
    # chisel texture
    for _ in range(26):
        tx, ty = rng.randrange(32), rng.randrange(19, 31)
        cur = tc.gpx(tx, ty)
        if cur[:3] in (STONE_DARK[:3], STONE_MID[:3]):
            tc.px(tx, ty, rng.choice([STONE_DARK, STONE_DEEP, STONE_MID, STONE_LIGHT if rng.random() < 0.12 else STONE_DARK]))
    # moss creeping up from bottom
    for mx, my in [(4, 30), (5, 29), (6, 30), (19, 31), (20, 30), (26, 29), (27, 30), (10, 24)]:
        tc.px(mx, my, MOSS_DARK)
        tc.px(mx + 1, my, MOSS_MID if rng.random() < 0.45 else MOSS_DARK)
    # bottom deep shadow
    tc.rect(0, 31, 32, 1, STONE_DEEP)
    return tc.img


def _obsidian_pillar_tile(seed):
    rng = random.Random(209 + seed)
    tc = Tile32(STONE_DEEP)
    # side background wall (dark recess)
    for y in range(32):
        for x in (0, 1, 2, 3, 4, 5, 26, 27, 28, 29, 30, 31):
            tc.px(x, y, STONE_DEEP if ((x // 3 + y // 6) % 2 == 0) else VOID_DARK)
    # pillar x 6..25
    for y in range(32):
        for x in range(6, 26):
            dx = x - 6
            if dx in (0, 19):
                c = OUTLINE
            elif dx in (1, 2):
                c = IRON_MID
            elif dx == 3:
                c = STONE_MID
            elif dx in (4, 15, 16):
                c = IRON_DARK
            elif dx in (5, 14):
                c = IRON_MID if dx == 5 else STONE_DEEP
            elif dx in (16, 17):
                c = VOID_DARK if dx == 17 else IRON_DARK
            elif dx == 18:
                c = STONE_DEEP
            else:
                c = IRON_DARK if (dx + y // 5) % 3 else STONE_DEEP
            tc.px(x, y, c)
    # obsidian glossy facets
    tc.rect(8, 0, 1, 32, IRON_MID)
    tc.rect(9, 0, 1, 32, STONE_DARK)
    for gx, gy, gl in [(9, 4, 3), (12, 9, 2), (10, 21, 3), (18, 7, 2), (20, 24, 2)]:
        for k in range(gl):
            tc.px(gx + k, gy - k, STONE_MID if k == 0 else IRON_LIGHT)
        tc.px(gx, gy, IRON_LIGHT)
    # fluting grooves
    for fy in range(32):
        if 4 <= fy <= 11 or 20 <= fy <= 27:
            tc.px(16, fy, VOID_DARK)
            tc.px(17, fy, IRON_DARK)
            tc.px(15, fy, STONE_DEEP)
    # bronze ring bands at y=0..2 and y=14..16
    for by in (0, 14):
        tc.rect(6, by, 20, 1, BRONZE_DARK)
        tc.rect(6, by + 1, 20, 1, BRONZE_MID)
        tc.rect(6, by + 2, 20, 1, BRONZE_DARK)
        tc.rect(8, by + 1, 3, 1, GOLD_MID)
        tc.px(7, by + 1, GOLD_MID)
        tc.rect(20, by + 1, 4, 1, BRONZE_DARK)
        for rx in (11, 16, 22):
            tc.px(rx, by + 1, GOLD_MID)
        tc.rect(6, by + 3, 20, 1, OUTLINE)
        tc.rect(6, by - 1, 20, 1, STONE_DEEP)
    # edges shadow
    tc.rect(5, 0, 1, 32, OUTLINE)
    tc.rect(26, 0, 1, 32, OUTLINE)
    return tc.img


def _floor_grate_tile(seed):
    rng = random.Random(seed)
    tc = Tile32(VOID_TILE)
    # pit depth hints
    for _ in range(18):
        tx, ty = rng.randint(4, 27), rng.randint(4, 27)
        tc.px(tx, ty, rng.choice([STONE_DEEP, VOID_DARK, (20, 20, 30, 255)]))
    # faint furnace glow far below
    for gx, gy in [(15, 18), (16, 18), (17, 19), (15, 19), (20, 11), (21, 12)]:
        tc.px(gx, gy, EMBER_DARK if rng.random() < 0.6 else (90, 30, 20, 255))
    # outer iron frame
    tc.rect(0, 0, 32, 3, IRON_DARK)
    tc.rect(0, 29, 32, 3, IRON_DARK)
    tc.rect(0, 0, 3, 32, IRON_DARK)
    tc.rect(29, 0, 3, 32, IRON_DARK)
    tc.rect(0, 0, 32, 1, IRON_MID)
    tc.rect(0, 0, 1, 32, IRON_MID)
    tc.rect(0, 31, 32, 1, OUTLINE)
    tc.rect(31, 0, 1, 32, OUTLINE)
    tc.rect(2, 2, 28, 1, OUTLINE)
    tc.rect(2, 2, 1, 28, OUTLINE)
    tc.rect(2, 29, 28, 1, IRON_MID)
    tc.rect(29, 2, 1, 28, IRON_MID)
    tc.px(1, 1, IRON_LIGHT)
    tc.px(30, 30, IRON_DARK)
    # corner rivets
    for rx, ry in [(1, 1), (29, 1), (1, 29), (29, 29)]:
        tc.px(rx, ry, GOLD_MID if (rx, ry) != (29, 29) else BRONZE_MID)
        tc.px(rx + (1 if rx < 16 else -1), ry, IRON_LIGHT if ry < 16 else IRON_MID)
    # vertical bars
    for bx in (7, 13, 19, 25):
        tc.rect(bx, 3, 2, 26, IRON_DARK)
        tc.rect(bx, 3, 1, 26, IRON_MID)
        tc.rect(bx, 3, 1, 3, IRON_LIGHT)
        tc.rect(bx + 1, 27, 1, 2, OUTLINE)
    # horizontal cross bars
    for by in (12, 20):
        tc.rect(3, by, 26, 2, IRON_DARK)
        tc.rect(3, by, 26, 1, IRON_MID)
        tc.rect(3, by, 5, 1, IRON_LIGHT)
    # bolts at intersections
    for bx in (7, 13, 19, 25):
        for by in (12, 20):
            tc.px(bx, by, GOLD_MID if (bx + by) % 3 else BRONZE_MID)
            tc.px(bx + 1, by + 1, OUTLINE)
    # rust / grime specks
    for _ in range(12):
        tx, ty = rng.randrange(3, 29), rng.randrange(3, 29)
        cur = tc.gpx(tx, ty)
        if cur[:3] in (IRON_DARK[:3], IRON_MID[:3]):
            tc.px(tx, ty, BRONZE_DARK if rng.random() < 0.6 else STONE_DEEP)
    return tc.img


def _broken_pillar_tile(seed):
    rng = random.Random(seed)
    tc = Tile32(STONE_DEEP)
    # dark worn floor underneath
    for sy in (1, 17):
        for sx in (1, 17):
            base = STONE_DARK if (sx + sy) % 32 == 1 else STONE_DEEP
            tc.rect(sx, sy, 15, 15, STONE_DARK)
            tc.rect(sx, sy, 14, 1, STONE_MID)
            tc.rect(sx, sy, 1, 13, STONE_DARK)
            for _ in range(10):
                tx = sx + 1 + rng.randrange(13)
                ty = sy + 1 + rng.randrange(13)
                tc.px(tx, ty, rng.choice([STONE_DEEP, STONE_DARK, STONE_MID, STONE_DARK]))
    # floor grout shadow
    tc.rect(0, 0, 32, 1, STONE_DEEP)
    tc.rect(0, 16, 32, 1, STONE_DEEP)
    tc.rect(0, 0, 1, 32, STONE_DEEP)
    tc.rect(16, 0, 1, 32, STONE_DEEP)
    # broken column stump: plinth y 25..30, broken shaft up to jagged top
    # shadow cast by stump
    tc.ellipse(5, 25, 29, 31, fill=VOID_DARK)
    # plinth lower block
    tc.rect(5, 24, 22, 6, STONE_DARK)
    tc.rect(5, 24, 22, 1, STONE_LIGHT)
    tc.rect(5, 25, 20, 1, STONE_MID)
    tc.rect(5, 24, 1, 6, STONE_MID)
    tc.rect(26, 24, 1, 6, STONE_DEEP)
    tc.rect(5, 29, 22, 1, OUTLINE)
    tc.rect(3, 20, 26, 5, STONE_MID)
    tc.rect(3, 20, 26, 1, STONE_HIGH)
    tc.rect(3, 21, 26, 1, STONE_LIGHT)
    tc.rect(3, 20, 1, 5, STONE_LIGHT)
    tc.rect(28, 20, 1, 5, STONE_DARK)
    tc.rect(3, 24, 26, 1, STONE_DARK)
    tc.px(4, 21, STONE_HIGH)
    # shaft x 9..22, jagged broken top around y 6..12
    tops = [12, 10, 9, 11, 7, 6, 8, 10, 9, 5, 7, 9, 8, 11]
    for i, tx in enumerate(range(9, 23)):
        ty = tops[i]
        tc.rect(tx, ty, 1, 21 - ty, STONE_MID)
        tc.px(tx, ty, STONE_LIGHT)
        tc.px(tx, ty + 1, STONE_LIGHT if i < 5 else STONE_MID)
        # fluting
        if tx in (10, 13, 16, 19, 22):
            tc.rect(tx, ty + 2, 1, 21 - ty - 2, STONE_DARK)
        if tx in (11, 14, 17, 20):
            tc.rect(tx, ty + 3, 1, 21 - ty - 3, STONE_LIGHT if i in (2, 5) else STONE_MID)
    # right shade of shaft & cracked edge
    tc.rect(21, 10, 2, 11, STONE_DARK)
    tc.rect(22, 12, 1, 9, STONE_DEEP)
    # shadow under fracture
    for i, tx in enumerate(range(9, 23)):
        ty = tops[i]
        tc.px(tx, ty + 1, STONE_MID if i % 2 else STONE_DARK)
    # cracks and moss
    tc.px(15, 12, OUTLINE)
    tc.px(15, 13, STONE_DEEP)
    tc.px(16, 14, OUTLINE)
    tc.px(16, 15, STONE_DEEP)
    tc.px(11, 17, STONE_DARK)
    tc.px(12, 18, STONE_DARK)
    tc.px(9, 20, MOSS_DARK)
    tc.px(10, 20, MOSS_MID)
    tc.px(11, 21, MOSS_DARK)
    tc.px(24, 19, MOSS_DARK)
    tc.px(21, 8, MOSS_DARK)
    # rubble chunks around base
    for rx, ry, rw, rh, col in [(3, 27, 4, 4, STONE_DARK), (25, 28, 5, 3, STONE_DARK),
                                (27, 17, 4, 4, STONE_MID), (2, 15, 3, 3, STONE_DARK),
                                (22, 30, 4, 2, STONE_MID)]:
        tc.rect(rx, ry, rw, rh, col)
        tc.rect(rx, ry, rw - 1, 1, STONE_LIGHT)
        tc.rect(rx, ry, 1, rh - 1, STONE_MID)
        tc.rect(rx, ry + rh - 1, rw, 1, STONE_DEEP)
        tc.px(rx + rw, ry + rh - 1, STONE_DEEP)
    # ash / dust bits
    for _ in range(8):
        tc.px(rng.randrange(2, 30), rng.randrange(19, 31), rng.choice([STONE_DARK, STONE_MID, BONE_DARK]))
    return tc.img


def _chasm_edge_tile(seed, north=True):
    rng = random.Random(seed)
    tc = Tile32(VOID_TILE)
    # chunky broken rim profile (periodic across the 32px tile, wraps seamlessly)
    if north:
        segments = [(0, 6, 14), (6, 10, 16), (10, 18, 13), (18, 23, 17), (23, 28, 14), (28, 32, 15)]
    else:
        segments = [(0, 5, 17), (5, 11, 15), (11, 16, 18), (16, 22, 14), (22, 27, 16), (27, 32, 17)]
    lip = [0] * 32
    seg_of = [0] * 32
    for si, (a, b, ly) in enumerate(segments):
        for x in range(a, b):
            lip[x] = ly
            seg_of[x] = si

    def floor_px(x, y, north_):
        # staggered dark flagstone paving
        row = y // 8
        off = 0 if row % 2 == 0 else 6
        slab = ((x + off) // 12) % 2
        c = STONE_DARK if slab == 0 else STONE_DEEP
        if y % 8 == 0:
            c = STONE_DEEP
        if (x + off) % 12 == 0:
            c = STONE_DEEP
        elif y % 8 == 1 and (x + off) % 12 != 11:
            c = STONE_MID
        return c

    for x in range(32):
        ly = lip[x]
        si = seg_of[x]
        if north:
            # paved floor down to the rim
            for y in range(0, ly - 3):
                tc.px(x, y, floor_px(x, y, True))
            # slightly lifted, worn rim stones: bevel highlight then cliff face
            tc.px(x, ly - 3, STONE_LIGHT if (x + si) % 5 else STONE_HIGH)
            tc.px(x, ly - 2, STONE_MID if (x + si * 3) % 4 else STONE_LIGHT)
            tc.px(x, ly - 1, STONE_DARK if (x + si) % 3 else STONE_MID)
            tc.px(x, ly, STONE_DARK if (x * 3 + si) % 5 else STONE_DEEP)
            tc.px(x, ly + 1, STONE_DEEP if (x + si) % 2 else STONE_DARK)
            tc.px(x, ly + 2, STONE_DEEP)
            tc.px(x, ly + 3, OUTLINE)
            tc.px(x, ly + 4, (6, 5, 10, 255))
            # hanging rock teeth / rubble just below the rim
            if si in (1, 4) and (x % 4) in (0, 1):
                tc.px(x, ly + 4, STONE_DARK)
                tc.px(x, ly + 5, STONE_DEEP)
                tc.px(x, ly + 6, OUTLINE)
            if si == 2 and x in (12, 13, 15):
                tc.px(x, ly + 4, STONE_DARK)
                tc.px(x, ly + 5, OUTLINE)
        else:
            # abyss above, then rim lip, then paving below
            tc.px(x, ly - 3, OUTLINE)
            tc.px(x, ly - 2, STONE_DEEP)
            tc.px(x, ly - 1, STONE_DARK)
            tc.px(x, ly, STONE_LIGHT if (x + si) % 5 else STONE_HIGH)
            tc.px(x, ly + 1, STONE_MID if (x + si * 2) % 4 else STONE_LIGHT)
            tc.px(x, ly + 2, STONE_DARK if (x + si) % 3 else STONE_MID)
            tc.px(x, ly + 3, STONE_DEEP if (x + si) % 2 else STONE_DARK)
            for y in range(ly + 4, 32):
                tc.px(x, y, floor_px(x, y, False))
            # shadow cast onto the floor just behind the lip
            tc.px(x, ly + 4, STONE_DEEP if (x + si) % 3 else STONE_DARK)
            # overhanging tooth
            if si in (1, 3) and (x % 5) in (1, 2):
                tc.px(x, ly - 2, STONE_DARK)
                tc.px(x, ly - 3, OUTLINE)
                tc.px(x, ly - 4, (6, 5, 10, 255))
    # vertical block joints through the rim face at segment boundaries
    for si, (a, b, ly) in enumerate(segments):
        if not north:
            continue
        tc.rect(a, ly - 3, 1, 6, OUTLINE)
        if b - a >= 5:
            mid = (a + b) // 2
            tc.rect(mid, ly - 2, 1, 4, STONE_DEEP)
            tc.px(mid + 1, ly - 3, STONE_MID)
    for si, (a, b, ly) in enumerate(segments):
        if north:
            continue
        tc.rect(a, ly - 1, 1, 4, STONE_DEEP)
        if b - a >= 5:
            mid = (a + b) // 2
            tc.rect(mid, ly + 1, 1, 3, STONE_DARK)
    # floor texture flecks & moss near the lip
    for _ in range(46):
        tx = rng.randrange(32)
        ly = lip[tx]
        if north:
            ty = rng.randrange(0, max(1, ly - 4))
        else:
            ty = rng.randrange(min(31, ly + 5), 32)
        tc.px(tx, ty, rng.choice([STONE_DARK, STONE_MID, STONE_DEEP, STONE_MID, STONE_DEEP]))
    for mx, si_pick in [(3, 0), (11, 2), (15, 2), (21, 3), (26, 4)]:
        ly = lip[mx]
        if north:
            tc.px(mx, ly - 5, MOSS_DARK)
            tc.px(mx + 1, ly - 5, MOSS_MID)
            tc.px(mx + 1, ly - 4, MOSS_DARK)
            tc.px(mx + 2, ly - 6, MOSS_DARK)
        else:
            tc.px(mx, lip[mx] + 5, MOSS_DARK)
            tc.px(mx + 1, lip[mx] + 5, MOSS_MID)
            tc.px(mx + 2, lip[mx] + 6, MOSS_DARK)
    # sparse falling pebbles in the abyss
    pebbles = [(4, 24), (9, 27), (17, 25), (24, 28), (29, 23)] if north else [(3, 6), (10, 4), (19, 7), (25, 3), (30, 8)]
    for px_, py_ in pebbles:
        tc.px(px_, py_, STONE_DARK)
        tc.px(px_ + 1, py_, STONE_MID if rng.random() < 0.5 else STONE_DEEP)
        tc.px(px_, py_ + 1, STONE_DEEP)
    # subtle abyss depth specks (not flat)
    if north:
        y_range = range(22, 32)
    else:
        y_range = range(0, 9)
    for _ in range(18):
        tx = rng.randrange(32)
        ty = rng.choice(y_range)
        tc.px(tx, ty, rng.choice([(12, 11, 19, 255), (6, 5, 10, 255), (14, 13, 21, 255)]))
    return tc.img


def _mossy_trim_tile(seed):
    rng = random.Random(seed)
    tc = Tile32(STONE_DEEP)
    # top mossy ledge cap
    for x in range(32):
        top = 1 if (x % 9) in (2, 3, 7) else 0
        tc.px(x, 0, STONE_DARK)
        tc.px(x, 1, MOSS_MID if x % 3 == 0 else MOSS_DARK)
        tc.px(x, 2, MOSS_DARK if x % 4 else MOSS_MID)
        tc.px(x, 3, MOSS_DARK if x % 2 == 0 else STONE_DARK)
        if (x % 9) in (2, 3, 7):
            tc.px(x, 4, MOSS_DARK)
            tc.px(x, 5, MOSS_MID if x % 2 == 0 else MOSS_DARK)
    # stone molding band
    tc.rect(0, 4, 32, 5, STONE_MID)
    tc.rect(0, 4, 32, 1, STONE_LIGHT)
    tc.rect(0, 5, 32, 1, STONE_MID)
    tc.rect(0, 8, 32, 1, STONE_DEEP)
    tc.rect(0, 6, 32, 1, STONE_MID)
    for x in range(0, 32, 16):
        tc.rect(x, 4, 1, 5, STONE_DARK)
        tc.px(x + 1, 5, STONE_HIGH)
    for _ in range(16):
        tx, ty = rng.randrange(32), rng.randrange(5, 8)
        tc.px(tx, ty, rng.choice([STONE_MID, STONE_LIGHT, STONE_DARK, STONE_DARK]))
    # groove shadow
    tc.rect(0, 9, 32, 2, STONE_DEEP)
    tc.rect(0, 9, 32, 1, OUTLINE)
    # lower panel stone blocks
    tc.rect(0, 11, 32, 15, STONE_DARK)
    tc.rect(0, 11, 32, 1, STONE_MID)
    for sx, sw in ((0, 10), (11, 10), (22, 10)):
        base = rng.choice([STONE_DARK, STONE_MID, STONE_DARK])
        tc.rect(sx + 1, 12, sw - 2, 13, base)
        tc.rect(sx + 1, 12, sw - 3, 1, STONE_MID if base == STONE_DARK else STONE_LIGHT)
        tc.rect(sx + 1, 12, 1, 12, STONE_MID)
        tc.rect(sx + sw - 1, 12, 1, 13, STONE_DEEP)
        for _ in range(8):
            tx = sx + 2 + rng.randrange(max(1, sw - 4))
            ty = 13 + rng.randrange(11)
            tc.px(tx, ty, rng.choice([STONE_DARK, STONE_DEEP, STONE_MID, STONE_DARK]))
    # dark base with hanging moss
    tc.rect(0, 25, 32, 7, STONE_DEEP)
    tc.rect(0, 25, 32, 1, STONE_DARK)
    tc.rect(0, 31, 32, 1, OUTLINE)
    for cx, ln, col in [(2, 5, MOSS_DARK), (8, 3, MOSS_MID), (14, 6, MOSS_DARK), (21, 4, MOSS_DARK),
                        (25, 7, MOSS_MID), (30, 4, MOSS_DARK)]:
        for k in range(ln):
            tc.px(cx, 25 + k, MOSS_MID if (k == 0 and col == MOSS_MID) else (MOSS_MID if k % 3 == 1 else MOSS_DARK))
            if k < ln - 2:
                tc.px(cx + 1, 25 + k, MOSS_DARK)
    for _ in range(10):
        tc.px(rng.randrange(32), rng.randrange(26, 31), rng.choice([STONE_DARK, MOSS_DARK, MOSS_DARK]))
    return tc.img


def _blood_flagstone_tile(seed):
    rng = random.Random(seed)
    base = _flagstone_tile(seed, crack=True, moss=False)
    tc = Tile32(STONE_DEEP)
    tc.img = base.copy()
    tc.d = ImageDraw.Draw(tc.img)
    # dark soaked stains in grout and stone
    for _ in range(26):
        tx, ty = rng.randrange(3, 29), rng.randrange(3, 29)
        cur = tc.gpx(tx, ty)
        if cur[:3] in (STONE_DARK[:3], STONE_MID[:3], STONE_LIGHT[:3], STONE_DEEP[:3]):
            if rng.random() < 0.5:
                tc.px(tx, ty, BLOOD_DEEP)
    # irregular pooled splatter stretched diagonally across slab seams
    for rx, ry, rw, rh, col in [
        (8, 13, 19, 12, BLOOD_DEEP), (12, 10, 13, 15, BLOOD_DEEP), (10, 16, 13, 7, BLOOD_DEEP),
        (11, 14, 14, 9, CRIMSON_DARK), (14, 12, 10, 10, CRIMSON_DARK),
        (14, 14, 8, 6, CRIMSON_MID), (15, 15, 5, 3, CRIMSON_MID),
    ]:
        tc.ellipse(rx, ry, rx + rw, ry + rh, fill=col)
    # wet glints on the pooled center
    tc.rect(16, 14, 3, 1, CRIMSON_HIGH)
    tc.px(17, 15, CRIMSON_HIGH)
    tc.px(18, 16, (232, 110, 110, 255))
    # ragged lobes & drips reaching for grout lines
    for rx, ry, rw, rh in [(6, 16, 4, 3), (24, 17, 5, 3), (15, 23, 4, 3), (9, 21, 3, 2),
                           (17, 9, 4, 2), (26, 12, 2, 3), (11, 8, 2, 2), (20, 22, 3, 2)]:
        tc.ellipse(rx, ry, rx + rw, ry + rh, fill=BLOOD_DEEP)
        tc.px(rx + 1, ry + 1, CRIMSON_DARK)
    # splatter droplets & drip trails
    droplets = [(5, 6, 2), (28, 22, 2), (22, 4, 1), (4, 24, 1), (29, 8, 1), (14, 29, 2),
                (26, 28, 1), (2, 12, 1), (20, 29, 1), (8, 9, 1), (24, 15, 1), (11, 27, 2),
                (27, 5, 1), (3, 20, 1), (23, 25, 1)]
    for dx, dy, sz in droplets:
        tc.ellipse(dx, dy, dx + sz, dy + sz, fill=BLOOD_DEEP)
        if sz >= 2:
            tc.px(dx, dy, CRIMSON_MID if dx < 20 else CRIMSON_DARK)
    # thin blood running into tile cracks
    tc.line(16, 22, 18, 27, BLOOD_DEEP)
    tc.line(18, 27, 17, 31, BLOOD_DEEP)
    tc.line(9, 16, 4, 18, BLOOD_DEEP)
    tc.line(25, 14, 30, 13, BLOOD_DEEP)
    tc.line(12, 10, 9, 5, BLOOD_DEEP)
    tc.px(19, 28, CRIMSON_DARK)
    tc.px(6, 17, CRIMSON_DARK)
    tc.px(11, 8, CRIMSON_DARK)
    return tc.img


def _scorched_ring_tile(seed):
    rng = random.Random(seed)
    base = _flagstone_tile(seed, crack=False, moss=False)
    tc = Tile32(STONE_DEEP)
    tc.img = base.copy()
    tc.d = ImageDraw.Draw(tc.img)
    cx, cy = 16, 16
    # scorched darkening halo fading into the flagstones
    for y in range(32):
        for x in range(32):
            r = math.hypot(x + 0.5 - cx, y + 0.5 - cy)
            ang = math.atan2(y + 0.5 - cy, x + 0.5 - cx)
            wob = 0.35 * math.sin(ang * 5.0 + 0.4) + 0.2 * math.sin(ang * 11.0)
            if 10.6 + wob <= r <= 12.8 + wob:
                # charred outer scorch band
                c = OUTLINE if r < 12.0 + wob else STONE_DEEP
                if rng.random() < 0.16:
                    c = BONE_DARK
                tc.px(x, y, c)
            elif 6.2 <= r < 10.6 + wob:
                # soot-blackened interior with ashen flecks
                rr = rng.random()
                if rr < 0.42:
                    tc.px(x, y, rng.choice([STONE_DEEP, OUTLINE, STONE_DEEP, (24, 20, 26, 255)]))
                elif rr < 0.52:
                    tc.px(x, y, STONE_DARK)
            elif 12.8 + wob < r < 15.0:
                # blown ash and soot around the ring
                if rng.random() < 0.42:
                    tc.px(x, y, rng.choice([STONE_DARK, STONE_DEEP, BONE_DARK, (36, 32, 40, 255)]))
    # inner glowing rune circle (dashed ember embers)
    for deg in range(0, 360, 10):
        a = math.radians(deg)
        if (deg // 10) % 3 == 2:
            continue
        rx = int(round(cx + math.cos(a) * 6.0 - 0.5))
        ry = int(round(cy + math.sin(a) * 6.0 - 0.5))
        tc.px(rx, ry, EMBER_MID if deg % 30 == 0 else EMBER_DARK)
        if deg % 40 == 0:
            tc.px(rx + 1, ry, EMBER_BRIGHT)
    # central ember core
    tc.ellipse(14, 14, 18, 18, fill=STONE_DEEP)
    tc.rect(15, 15, 3, 3, EMBER_DARK)
    tc.rect(16, 15, 1, 2, EMBER_BRIGHT)
    tc.px(15, 16, EMBER_MID)
    tc.px(17, 17, OUTLINE)
    # thin cracks radiating out from the ring (breaking the torus on 4 sides)
    for a_deg in (18, 102, 196, 288):
        a = math.radians(a_deg)
        for k in range(5, 16):
            rx = int(round(cx + math.cos(a + 0.18 * math.sin(k)) * k))
            ry = int(round(cy + math.sin(a + 0.18 * math.sin(k)) * k))
            if k <= 13:
                tc.px(rx, ry, OUTLINE if k > 5 else rng.choice([STONE_DEEP, OUTLINE]))
            elif k < 15:
                tc.px(rx, ry, STONE_DEEP)
        # ember seam inside the crack
        for k in (8, 9, 11):
            rx = int(round(cx + math.cos(a + 0.18 * math.sin(k)) * k))
            ry = int(round(cy + math.sin(a + 0.18 * math.sin(k)) * k))
            if k != 11:
                tc.px(rx, ry, EMBER_MID if k == 8 else EMBER_DARK)
    # bright ember breaks on the blackened ring
    for deg, c in [(35, EMBER_BRIGHT), (140, EMBER_MID), (215, EMBER_BRIGHT), (320, EMBER_MID), (80, EMBER_DARK)]:
        a = math.radians(deg)
        rx = int(round(cx + math.cos(a) * 11.4 - 0.5))
        ry = int(round(cy + math.sin(a) * 11.4 - 0.5))
        tc.px(rx, ry, c)
        tc.px(rx + 1, ry, EMBER_DARK if c != EMBER_DARK else OUTLINE)
        tc.px(rx, ry + 1, STONE_DEEP)
    # ash specks blown outward
    for _ in range(26):
        tx, ty = rng.randrange(32), rng.randrange(32)
        cur = tc.gpx(tx, ty)
        if cur[:3] in (STONE_DARK[:3], STONE_MID[:3], STONE_DEEP[:3]):
            if rng.random() < 0.7:
                tc.px(tx, ty, rng.choice([BONE_DARK, STONE_LIGHT, BONE_DARK, STONE_DEEP]))
    return tc.img


def _rune_tile(seed):
    rng = random.Random(seed)
    tc = Tile32(STONE_DEEP)
    # dark sanctum stone base
    for y in range(32):
        for x in range(32):
            if (x // 4 + y // 4) % 2 == 0:
                tc.px(x, y, STONE_DARK)
            else:
                tc.px(x, y, STONE_DEEP)
            if x in (0, 31) or y in (0, 31):
                tc.px(x, y, STONE_DEEP)
    # chiselled corners
    for _ in range(26):
        tx, ty = rng.randrange(2, 30), rng.randrange(2, 30)
        tc.px(tx, ty, rng.choice([STONE_DARK, STONE_DEEP, (24, 24, 34, 255), STONE_DEEP]))
    # bronze-gold outer trim border (1px chain with corner blocks)
    tc.rect(0, 0, 32, 1, BRONZE_DARK)
    tc.rect(0, 31, 32, 1, BRONZE_DARK)
    tc.rect(0, 0, 1, 32, BRONZE_DARK)
    tc.rect(31, 0, 1, 32, BRONZE_DARK)
    for x in range(0, 32, 2):
        tc.px(x, 1, BRONZE_MID)
        tc.px(x, 30, BRONZE_MID)
        tc.px(x + 1, 2, GOLD_MID if x % 8 == 0 else BRONZE_DARK)
        tc.px(x + 1, 29, GOLD_MID if x % 8 == 0 else BRONZE_DARK)
    for y in range(0, 32, 2):
        tc.px(1, y, BRONZE_MID)
        tc.px(30, y, BRONZE_MID)
    for cx, cy in ((2, 2), (29, 2), (2, 29), (29, 29)):
        tc.px(cx, cy, GOLD_BRIGHT)
        tc.px(cx + (1 if cx < 16 else -1), cy, GOLD_MID)
        tc.px(cx, cy + (1 if cy < 16 else -1), BRONZE_MID)
    # inlaid golden rune circle
    cx, cy = 16, 16
    for y in range(32):
        for x in range(32):
            r = math.hypot(x + 0.5 - cx, y + 0.5 - cy)
            if 8.8 <= r < 10.3:
                # outer golden ring with darker bronze inner shade
                if r > 9.6:
                    tc.px(x, y, BRONZE_DARK)
                else:
                    tc.px(x, y, GOLD_MID if (x + y) % 3 else GOLD_BRIGHT)
            elif 6.6 <= r < 7.4:
                tc.px(x, y, BRONZE_MID if (x - y) % 2 else BRONZE_DARK)
    # bright highlights top-left of circle
    for hx, hy in [(7, 13), (8, 11), (10, 8), (12, 6)]:
        tc.px(hx, hy, GOLD_BRIGHT)
        tc.px(hx + 1, hy, GOLD_WHITE)
    # rune ticks around ring
    for ang_deg, ln in [(0, 2), (45, 2), (90, 2), (135, 2), (180, 2), (225, 2), (270, 2), (315, 2)]:
        a = math.radians(ang_deg + 22.5)
        for k in range(ln):
            rx = int(round(cx + math.cos(a) * (5.2 - k)))
            ry = int(round(cy + math.sin(a) * (5.2 - k)))
            tc.px(rx, ry, GOLD_MID if k == 0 else BRONZE_MID)
    # central sigil: vertical staff with crossbar and diamond
    tc.rect(16, 11, 1, 11, GOLD_MID)
    tc.rect(15, 11, 3, 1, GOLD_BRIGHT)
    tc.rect(13, 16, 7, 1, GOLD_MID)
    tc.px(13, 16, GOLD_BRIGHT)
    tc.px(19, 16, GOLD_BRIGHT)
    tc.px(15, 20, BRONZE_MID)
    tc.px(17, 20, BRONZE_MID)
    tc.px(16, 21, GOLD_BRIGHT)
    tc.px(15, 14, BRONZE_MID)
    tc.px(17, 14, BRONZE_MID)
    tc.rect(15, 15, 3, 3, BRONZE_MID)
    tc.px(16, 15, GOLD_WHITE)
    tc.px(16, 16, GOLD_BRIGHT)
    tc.px(15, 16, BRONZE_DARK)
    tc.px(17, 17, BRONZE_DARK)
    return tc.img


def build_tileset():
    tiles = []
    # 0 Void / Abyss
    rng = random.Random(900)
    tc = Tile32(VOID_TILE)
    for _ in range(22):
        tx, ty = rng.randrange(32), rng.randrange(32)
        tc.px(tx, ty, rng.choice([(7, 6, 11, 255), (11, 10, 18, 255), (12, 11, 19, 255), (6, 5, 9, 255)]))
    tiles.append(tc.img)
    # 1-2 Courtyard cobblestone
    tiles.append(_cobble_tile(101, moss=False, ash=False))
    tiles.append(_cobble_tile(202, moss=True, ash=True))
    # 3 Cracked flagstone
    tiles.append(_flagstone_tile(303, crack=True, moss=True))
    # 4-5 Cloister dark marble
    tiles.append(_marble_tile(404, inlay=False))
    tiles.append(_marble_tile(505, inlay=True))
    # 6-7 Crypt damp stone
    tiles.append(_crypt_stone_tile(606, detail=False))
    tiles.append(_crypt_stone_tile(707, detail=True))
    # 8-9 Bridge paving
    tiles.append(_bridge_paving_tile(808, ash=False))
    tiles.append(_bridge_paving_tile(909, ash=True))
    # 10-11 Belfry sanctum tile
    tiles.append(_sanctum_tile(1010, scorched=False))
    tiles.append(_sanctum_tile(1111, scorched=True))
    # 12-13 Crimson carpet
    tiles.append(_carpet_center(1212))
    tiles.append(_carpet_edge(1313))
    # 14 Steps / threshold
    tiles.append(_steps_tile(1414))
    # 15 Ash drift patch
    tiles.append(_ash_drift_tile(1515))
    # 16-17 Cathedral wall front A / B
    tiles.append(_wall_front_tile(1616, niche=False))
    tiles.append(_wall_front_tile(1717, niche=True))
    # 18 Cathedral wall top
    tiles.append(_wall_top_tile(1818))
    # 19 Crypt wall front
    tiles.append(_crypt_wall_front(1919))
    # 20 Crypt wall top
    tiles.append(_wall_top_tile(2020, mossy=True))
    # 21 Bridge parapet wall
    tiles.append(_parapet_tile(2121))
    # 22 Belfry obsidian pillar wall
    tiles.append(_obsidian_pillar_tile(22))
    # 23 Belfry wall top
    tiles.append(_wall_top_tile(2323, obsidian=True))
    # 24 Iron floor grate
    tiles.append(_floor_grate_tile(2424))
    # 25 Broken pillar base
    tiles.append(_broken_pillar_tile(2525))
    # 26-27 Chasm edges
    tiles.append(_chasm_edge_tile(2626, north=True))
    tiles.append(_chasm_edge_tile(2727, north=False))
    # 28 Mossy stone trim
    tiles.append(_mossy_trim_tile(2828))
    # 29 Blood-stained flagstone
    tiles.append(_blood_flagstone_tile(2929))
    # 30 Scorched floor ring
    tiles.append(_scorched_ring_tile(3030))
    # 31 Boss arena golden rune tile
    tiles.append(_rune_tile(3131))

    sheet = new_sheet(32, 32, 8, 4)
    for i, tile in enumerate(tiles):
        sheet.alpha_composite(tile, ((i % 8) * 32, (i // 8) * 32))
    return sheet


# ===========================================================================
# WORLD PROPS SHEET (384 x 192 -> 8 x 4 cells of 48 x 48, indices 0..31)
# ===========================================================================

def _draw_bonfire(cell, lit=True, frame=0):
    phase = frame * TAU / 6.0
    draw_shadow(cell, 24, 43, 16, 4)
    if lit:
        draw_glow(cell, 24, 27, 22, (255, 160, 48), 52 + int(10 * (0.5 + 0.5 * math.sin(phase))))

    # back flames behind the coiled sword
    if lit:
        back = new_layer(48, 48)
        bd = ImageDraw.Draw(back)
        draw_flame_cluster(bd, 24, 41, 26, 31, phase, EMBER_FLAME, n_lobes=3)
        cell.alpha_composite(back)

    # ash mound + coiled sword
    body = new_layer(48, 48)
    d = ImageDraw.Draw(body)
    rng = random.Random(4242)
    if lit:
        ash_outer, ash_mid, ash_hi, ash_dark = BONE_DARK, BONE_MID, BONE_LIGHT, STONE_DARK
    else:
        ash_outer, ash_mid, ash_hi, ash_dark = STONE_DARK, BONE_DARK, STONE_MID, STONE_DEEP
    d.ellipse((9, 36, 39, 45), fill=ash_dark)
    d.ellipse((9, 34, 39, 43), fill=ash_outer)
    d.ellipse((12, 33, 35, 41), fill=ash_mid)
    d.ellipse((14, 33, 27, 39), fill=ash_hi)
    d.ellipse((12, 39, 36, 43), fill=ash_outer)
    d.ellipse((15, 40, 33, 43), fill=ash_mid)
    # ash speckle texture
    for _ in range(70):
        tx = rng.randint(11, 37)
        ty = rng.randint(34, 44)
        dx_ = (tx - 24) / 14.5
        dy_ = (ty - 39) / 5.5
        if dx_ * dx_ + dy_ * dy_ > 1.0:
            continue
        cur = body.getpixel((tx, ty))
        if cur[3] == 0:
            continue
        if cur[:3] == ash_mid[:3] and rng.random() < 0.5:
            d.point((tx, ty), fill=ash_hi if rng.random() < 0.45 else ash_outer)
        elif cur[:3] == ash_outer[:3] and rng.random() < 0.4:
            d.point((tx, ty), fill=ash_dark if rng.random() < 0.5 else ash_mid)
    if lit:
        # glowing embers inside the ash bed
        for ex, ey, c in [(15, 40, EMBER_MID), (18, 41, EMBER_BRIGHT), (22, 42, EMBER_MID),
                          (26, 41, EMBER_BRIGHT), (30, 40, EMBER_MID), (33, 41, EMBER_DARK),
                          (19, 43, EMBER_DARK), (25, 43, EMBER_MID), (28, 42, EMBER_BRIGHT)]:
            d.point((ex, ey), fill=c)
    else:
        for ex, ey in [(20, 41), (28, 42), (16, 40)]:
            d.point((ex, ey), fill=EMBER_DARK)

    # coiled sword: twisted blade rising from the ash, tip curled into a spiral
    blade_col = IRON_MID if not lit else IRON_LIGHT
    edge_col = IRON_DARK if not lit else IRON_MID
    bright_col = STEEL_BRIGHT if lit else IRON_LIGHT
    glint_col = STEEL_WHITE if lit else STEEL_BRIGHT
    blade_segs = [
        ((24, 39), (24, 34)), ((24, 34), (25, 30)), ((25, 30), (24, 26)),
        ((24, 26), (23, 22)), ((23, 22), (24, 18)), ((24, 18), (26, 15)),
        ((26, 15), (29, 13)), ((29, 13), (32, 14)), ((32, 14), (33, 17)),
        ((33, 17), (31, 19)), ((31, 19), (29, 18)),
    ]
    for i, (p0, p1) in enumerate(blade_segs):
        d.line((p0, p1), fill=edge_col, width=4)
    for i, (p0, p1) in enumerate(blade_segs):
        d.line((p0, p1), fill=blade_col, width=3)
    for i, (p0, p1) in enumerate(blade_segs):
        if i % 2 == 0:
            d.line((p0, p1), fill=bright_col, width=1)
        else:
            mx = (p0[0] + p1[0]) / 2.0
            my = (p0[1] + p1[1]) / 2.0
            d.line((p0[0], p0[1], mx, my), fill=bright_col, width=1)
    # twist ridges & glints on blade
    for gx, gy in [(23, 35), (25, 31), (24, 27), (22, 23), (24, 19), (27, 15), (31, 13), (33, 16)]:
        d.point((gx, gy), fill=glint_col)
    if lit:
        for gx, gy in [(24, 21), (25, 16), (30, 15), (24, 13)]:
            d.point((gx, gy), fill=STEEL_WHITE)
    # crossguard near the ash line
    d.line((17, 31, 31, 31), fill=BRONZE_DARK, width=3)
    d.line((18, 30, 30, 30), fill=BRONZE_MID, width=1)
    d.line((19, 30, 26, 30), fill=GOLD_MID, width=1)
    d.line((16, 31, 16, 33), fill=BRONZE_MID, width=2)
    d.line((32, 31, 32, 33), fill=BRONZE_DARK, width=2)
    d.point((16, 33), fill=GOLD_MID)
    d.point((32, 33), fill=BRONZE_MID)
    d.rectangle((22, 29, 26, 32), fill=BRONZE_MID)
    d.rectangle((23, 30, 25, 31), fill=GOLD_MID)
    d.point((23, 30), fill=GOLD_BRIGHT)
    # grip disappearing into the ash
    d.rectangle((23, 32, 25, 38), fill=BRONZE_DARK)
    d.line((23, 33, 23, 37), fill=BRONZE_MID)
    for gy in (34, 36):
        d.line((23, gy, 25, gy), fill=IRON_DARK)
    # ash piled in front of the blade root
    d.ellipse((17, 39, 31, 44), fill=ash_outer)
    d.ellipse((19, 39, 28, 42), fill=ash_mid)
    for ax, ay in [(20, 41), (24, 42), (27, 40), (22, 40)]:
        d.point((ax, ay), fill=ash_hi if lit else ash_mid)
    cell.alpha_composite(add_outline(body))

    if lit:
        # small foreground flame tongues licking the ash bed
        front = new_layer(48, 48)
        fd = ImageDraw.Draw(front)
        for dx_, w_, h_, lag in [(-9, 8, 9, 0.9), (9, 8, 8, 2.1), (-3, 6, 6, 3.4), (4, 6, 7, 1.6)]:
            ph = phase + lag
            hh = h_ * (0.8 + 0.25 * math.sin(ph))
            flame_lobe(fd, 24 + dx_, 42, w_, hh, math.sin(ph) * 2.2, EMBER_FLAME)
        for ex, ey, c in [(18, 42, EMBER_BRIGHT), (29, 42, EMBER_BRIGHT), (24, 43, EMBER_CORE),
                          (33, 39, EMBER_MID), (14, 39, EMBER_MID)]:
            fd.point((ex, ey), fill=c)
        draw_embers(cell, 24, 36, 13, 9, phase, [EMBER_BRIGHT, EMBER_MID, GOLD_BRIGHT, EMBER_CORE], top=2, seed=11)
        cell.alpha_composite(front)


def _draw_brazier_body(d, lit=True, flicker=0):
    # stepped stone plinth
    d.rectangle((13, 40, 35, 45), fill=STONE_DARK)
    d.rectangle((13, 40, 35, 41), fill=STONE_MID)
    d.rectangle((14, 40, 33, 40), fill=STONE_LIGHT)
    d.rectangle((13, 40, 13, 44), fill=STONE_MID)
    d.rectangle((35, 41, 35, 45), fill=STONE_DEEP)
    d.rectangle((13, 45, 35, 45), fill=STONE_DEEP)
    d.point((15, 41), fill=STONE_HIGH)
    d.rectangle((17, 37, 31, 40), fill=STONE_DARK)
    d.rectangle((17, 37, 31, 37), fill=STONE_LIGHT)
    d.rectangle((17, 37, 17, 39), fill=STONE_MID)
    d.rectangle((31, 38, 31, 40), fill=STONE_DEEP)
    # carved glyphs on plinth
    for gx in (18, 22, 26, 30):
        d.point((gx, 43), fill=OUTLINE)
        d.point((gx, 44), fill=STONE_DEEP)
    # bronze stem
    d.rectangle((21, 32, 27, 37), fill=BRONZE_DARK)
    d.rectangle((21, 32, 22, 37), fill=BRONZE_MID)
    d.point((21, 33), fill=GOLD_MID)
    d.rectangle((20, 35, 28, 37), fill=BRONZE_MID)
    d.rectangle((20, 35, 27, 35), fill=GOLD_MID)
    d.rectangle((20, 37, 28, 37), fill=BRONZE_DARK)
    # big bronze bowl
    bowl = [(8, 21), (40, 21), (36, 28), (31, 34), (17, 34), (12, 28)]
    d.polygon(bowl, fill=BRONZE_DARK)
    d.polygon([(11, 23), (20, 23), (22, 33), (17, 33), (13, 28)], fill=BRONZE_MID)
    d.polygon([(12, 24), (16, 24), (17, 29), (14, 28)], fill=GOLD_MID)
    # right-side shade & rim shadow
    d.line((34, 24, 29, 33), fill=OUTLINE)
    d.line((38, 23, 35, 28), fill=OUTLINE)
    # bowl rivets / ornament band
    for sx, sy, c in [(16, 27, GOLD_MID), (22, 29, GOLD_BRIGHT), (28, 28, GOLD_MID),
                      (24, 31, BRONZE_MID), (19, 31, GOLD_MID), (31, 26, BRONZE_MID)]:
        d.point((sx, sy), fill=c)
    # side ring handles
    d.arc((3, 22, 10, 30), 90, 270, fill=BRONZE_MID)
    d.point((4, 26), fill=GOLD_MID)
    d.arc((38, 22, 45, 30), 270, 90, fill=BRONZE_DARK)
    d.point((44, 26), fill=BRONZE_MID)
    # rim band
    d.rectangle((7, 20, 41, 22), fill=BRONZE_MID)
    d.rectangle((7, 20, 40, 20), fill=GOLD_MID)
    d.rectangle((8, 20, 24, 20), fill=GOLD_BRIGHT if lit and flicker else GOLD_MID)
    d.rectangle((7, 22, 41, 22), fill=BRONZE_DARK)
    d.point((9, 20), fill=GOLD_WHITE if lit else GOLD_BRIGHT)
    # dark interior + coals heaped above the rim
    d.ellipse((11, 17, 37, 23), fill=OUTLINE)
    rng = random.Random(777)
    for i in range(18):
        cx_ = 14 + rng.randrange(21)
        cy_ = 17 + rng.randrange(4)
        if abs(cx_ - 24) > 10 - (cy_ - 17):
            continue
        c = rng.choice([STONE_DEEP, IRON_DARK, OUTLINE])
        d.rectangle((cx_, cy_, cx_ + 1, cy_ + 1), fill=c)
    if lit:
        for ex, ey, c in [(16, 19, EMBER_MID), (19, 18, EMBER_DARK), (22, 19, EMBER_BRIGHT),
                          (25, 18, EMBER_MID), (28, 19, EMBER_BRIGHT), (31, 19, EMBER_DARK),
                          (21, 20, EMBER_MID), (27, 20, EMBER_BRIGHT)]:
            d.point((ex, ey), fill=c)
            if c in (EMBER_BRIGHT,) and rng.random() < 0.6:
                d.point((ex + 1, ey), fill=EMBER_MID)


def _draw_brazier(cell, lit=True, frame=0):
    phase = frame * TAU / 4.0
    flicker = int((math.sin(phase * 2.0) + 1.0) > 1.2)
    draw_shadow(cell, 24, 45, 14, 3)
    if lit:
        draw_glow(cell, 24, 14, 22, (255, 160, 48), 62 + int(10 * math.sin(phase)))
    body = new_layer(48, 48)
    d = ImageDraw.Draw(body)
    _draw_brazier_body(d, lit=lit, flicker=flicker)
    cell.alpha_composite(add_outline(body))
    if lit:
        front = new_layer(48, 48)
        fd = ImageDraw.Draw(front)
        draw_flame_cluster(fd, 24, 20, 24, 19, phase + 0.4, EMBER_FLAME, n_lobes=3)
        # glowing coals on the front lip of the fire
        for ex, ey, c in [(18, 20, EMBER_BRIGHT), (24, 20, EMBER_CORE), (30, 20, EMBER_BRIGHT),
                          (21, 21, EMBER_MID), (27, 21, EMBER_MID)]:
            fd.point((ex, ey), fill=c)
        cell.alpha_composite(front)
        draw_embers(cell, 24, 14, 13, 8, phase, [EMBER_BRIGHT, EMBER_MID, GOLD_BRIGHT], top=0, seed=21)


def _draw_torch(cell, frame=0):
    phase = frame * TAU / 4.0
    draw_shadow(cell, 24, 46, 9, 2)
    draw_glow(cell, 24, 13, 17, (255, 160, 48), 60 + int(10 * math.sin(phase)))
    # back flame halo behind the sconce
    back = new_layer(48, 48)
    bd = ImageDraw.Draw(back)
    flame_lobe(bd, 24, 19, 12, 15 + 2 * math.sin(phase + 1.0), math.sin(phase) * 2.4, EMBER_FLAME)
    cell.alpha_composite(back)

    body = new_layer(48, 48)
    d = ImageDraw.Draw(body)
    # stone foot block + iron base
    d.rectangle((19, 44, 29, 46), fill=IRON_DARK)
    d.rectangle((19, 44, 28, 44), fill=IRON_MID)
    d.rectangle((20, 41, 28, 44), fill=BRONZE_DARK)
    d.rectangle((20, 41, 27, 41), fill=BRONZE_MID)
    d.point((21, 42), fill=GOLD_MID)
    # tall pole
    d.rectangle((23, 22, 25, 41), fill=IRON_DARK)
    d.rectangle((23, 24, 23, 41), fill=IRON_MID)
    for gy in (26, 31, 36):
        d.point((23, gy), fill=IRON_LIGHT)
    for gy in (28, 33, 38):
        d.rectangle((22, gy, 26, gy), fill=BRONZE_DARK)
        d.point((23, gy), fill=BRONZE_MID)
    # sconce basket cup
    d.polygon([(17, 17), (31, 17), (29, 23), (19, 23), (17, 20)], fill=BRONZE_DARK)
    d.polygon([(18, 18), (22, 18), (22, 22), (20, 22)], fill=BRONZE_MID)
    d.rectangle((17, 17, 31, 18), fill=BRONZE_MID)
    d.rectangle((17, 17, 30, 17), fill=GOLD_MID)
    d.point((18, 17), fill=GOLD_BRIGHT)
    d.rectangle((17, 19, 31, 19), fill=BRONZE_DARK)
    for bx in (20, 24, 28):
        d.line((bx, 18, bx, 23), fill=IRON_DARK)
        d.point((bx, 22), fill=BRONZE_MID)
    d.line((19, 23, 29, 23), fill=IRON_DARK)
    # charred torch head / oil wrap
    d.ellipse((20, 12, 28, 19), fill=STONE_DARK)
    d.rectangle((20, 15, 28, 18), fill=BONE_DARK)
    d.rectangle((21, 14, 27, 15), fill=STONE_MID)
    d.point((22, 13), fill=EMBER_DARK)
    d.point((26, 13), fill=EMBER_MID)
    for gx in (21, 24, 27):
        d.point((gx, 17), fill=EMBER_BRIGHT if gx != 24 else EMBER_CORE)
    d.line((20, 18, 28, 18), fill=BRONZE_MID)
    cell.alpha_composite(add_outline(body))

    front = new_layer(48, 48)
    fd = ImageDraw.Draw(front)
    draw_flame_cluster(fd, 24, 17, 12, 14 + 1.5 * math.sin(phase), phase + 0.6, EMBER_FLAME, n_lobes=2)
    cell.alpha_composite(front)
    draw_embers(cell, 24, 12, 8, 5, phase, [EMBER_BRIGHT, EMBER_MID, GOLD_BRIGHT], top=0, seed=31)


def _scroll_ornament(d, cx, cy, flip=1, col=GOLD_MID, dark=BRONZE_DARK):
    pts = [(-4, 2), (-4, 1), (-3, 0), (-2, 0), (-1, 1), (-1, 2), (0, 3), (1, 3),
           (2, 2), (2, 1), (1, 0), (0, 0), (-1, -1), (-2, -2), (-3, -2), (-4, -1)]
    for i, (dx, dy) in enumerate(pts):
        d.point((cx + dx * flip, cy + dy), fill=col if i % 2 == 0 else dark)


def _gate_frame(d):
    # dark inner passage
    d.rectangle((9, 11, 38, 45), fill=STONE_DEEP)
    for y in range(12, 46):
        for x in range(9, 39):
            if (x // 4 + y // 6) % 3 == 0:
                d.point((x, y), fill=VOID_DARK)
            elif (x + y * 3) % 13 == 0:
                d.point((x, y), fill=STONE_DARK)
    d.rectangle((10, 11, 37, 14), fill=VOID_DARK)
    d.rectangle((9, 11, 9, 45), fill=STONE_DEEP)
    # stone posts
    for px0 in (2, 39):
        d.rectangle((px0, 9, px0 + 6, 45), fill=STONE_DARK)
        d.rectangle((px0, 9, px0 + 1, 45), fill=STONE_MID)
        d.rectangle((px0 + 5, 9, px0 + 5, 45), fill=STONE_DEEP)
        for jy in (19, 28, 37):
            d.line((px0, jy, px0 + 5, jy), fill=STONE_DEEP)
            d.point((px0 + 1, jy + 1), fill=STONE_MID)
        d.point((px0 + 2, 13), fill=STONE_LIGHT)
        d.point((px0 + 2, 23), fill=STONE_LIGHT)
        d.point((px0 + 3, 33), fill=STONE_HIGH)
        d.point((px0 + 3, 41), fill=STONE_LIGHT)
        # capital
        d.rectangle((px0 - 1, 7, px0 + 7, 11), fill=STONE_MID)
        d.rectangle((px0 - 1, 7, px0 + 6, 7), fill=STONE_LIGHT)
        d.rectangle((px0 - 1, 11, px0 + 7, 11), fill=STONE_DARK)
        d.point((px0, 8), fill=STONE_HIGH)
        d.point((px0 + 2, 8), fill=STONE_LIGHT)
        # plinth
        d.rectangle((px0 - 1, 42, px0 + 7, 45), fill=STONE_MID)
        d.rectangle((px0 - 1, 42, px0 + 6, 42), fill=STONE_LIGHT)
        d.rectangle((px0 - 1, 44, px0 + 7, 45), fill=STONE_DARK)
        d.rectangle((px0 - 1, 45, px0 + 7, 45), fill=STONE_DEEP)
        # moss
        d.point((px0 + 1, 41), fill=MOSS_DARK)
        d.point((px0 + 2, 41), fill=MOSS_MID)
        d.point((px0 + 3, 41), fill=MOSS_DARK)
        d.point((px0 + 5, 38), fill=MOSS_DARK)
    # pointed stone arch
    arch = [(1, 10), (2, 6), (6, 3), (12, 1), (24, 1), (36, 1), (42, 3), (46, 6),
            (46, 10), (39, 9), (34, 7), (24, 5), (14, 7), (9, 9)]
    d.polygon(arch, fill=STONE_DARK)
    for i, (ax, ay) in enumerate([(2, 6), (4, 4), (6, 3), (9, 2), (12, 1), (16, 1), (20, 1)]):
        d.point((ax, ay), fill=STONE_LIGHT if i % 2 else STONE_MID)
        d.point((ax, ay + 1), fill=STONE_MID)
    for ax, ay in [(28, 1), (32, 1), (36, 2), (40, 3), (43, 5), (45, 7), (45, 9)]:
        d.point((ax, ay), fill=STONE_MID if (ax + ay) % 2 else STONE_DARK)
    # arch underside shadow
    for ax, ay in [(10, 9), (14, 8), (19, 7), (24, 6), (29, 7), (34, 8), (38, 9)]:
        d.point((ax, ay), fill=STONE_DEEP)
    # keystone with bronze emblem
    d.rectangle((21, 1, 27, 9), fill=STONE_MID)
    d.rectangle((21, 1, 26, 2), fill=STONE_LIGHT)
    d.rectangle((21, 1, 21, 9), fill=STONE_LIGHT)
    d.rectangle((27, 2, 27, 9), fill=STONE_DARK)
    d.rectangle((23, 4, 25, 6), fill=BRONZE_DARK)
    d.rectangle((24, 3, 24, 7), fill=GOLD_MID)
    d.rectangle((23, 5, 25, 5), fill=GOLD_MID)
    d.point((24, 5), fill=GOLD_BRIGHT)


def _draw_gate(cell, open_gate=False, frame=0):
    draw_shadow(cell, 24, 45, 22, 2.5)
    body = new_layer(48, 48)
    d = ImageDraw.Draw(body)
    _gate_frame(d)
    if not open_gate:
        # inner arch shadow under the stone lintel
        d.rectangle((10, 12, 37, 13), fill=OUTLINE)
        # spear-tipped vertical bars
        for bx in (11, 15, 19, 23, 27, 31, 35):
            d.rectangle((bx, 12, bx + 1, 45), fill=IRON_DARK)
            d.rectangle((bx, 14, bx, 44), fill=IRON_MID)
            d.point((bx, 15), fill=IRON_LIGHT)
            d.point((bx, 33), fill=IRON_LIGHT)
            d.point((bx + 1, 44), fill=OUTLINE)
            # spear finial
            d.point((bx, 10), fill=GOLD_MID)
            d.point((bx + 1, 10), fill=BRONZE_MID)
            d.rectangle((bx - 1, 11, bx + 2, 11), fill=IRON_DARK)
            d.point((bx, 11), fill=IRON_MID)
        # horizontal iron rails
        for ry in (14, 29, 41):
            d.rectangle((9, ry, 38, ry + 2), fill=IRON_DARK)
            d.rectangle((9, ry, 38, ry), fill=IRON_MID)
            d.rectangle((9, ry + 2, 38, ry + 2), fill=OUTLINE)
            for bx in (11, 15, 19, 23, 27, 31, 35):
                d.point((bx, ry + 1), fill=GOLD_MID if (bx + ry) % 4 else BRONZE_MID)
        # ornate scrollwork in upper panel
        _scroll_ornament(d, 16, 22, 1)
        _scroll_ornament(d, 32, 22, -1)
        d.point((24, 19), fill=BRONZE_MID)
        d.point((24, 20), fill=GOLD_MID)
        d.point((24, 24), fill=GOLD_MID)
        d.point((23, 23), fill=BRONZE_MID)
        d.point((25, 23), fill=BRONZE_MID)
        d.point((20, 25), fill=BRONZE_MID)
        d.point((28, 25), fill=BRONZE_MID)
        # lower lattice diamonds
        for bx in (13, 21, 29, 37):
            for dy, hw in [(-2, 0), (-1, 1), (0, 2), (1, 1), (2, 0)]:
                for dx_ in range(-hw, hw + 1):
                    if (dx_ + dy) % 2 == 0:
                        d.point((bx + dx_, 35 + dy), fill=GOLD_MID if hw == 2 else BRONZE_MID)
        # heavy ornate lock plate chained to the right post
        draw_chain_segment(d, (29, 35), (41, 38), link=3, col=BRONZE_MID, hi=GOLD_MID, shade=BRONZE_DARK)
        plate = [(18, 30), (30, 30), (32, 33), (30, 39), (24, 43), (18, 39), (16, 33)]
        d.polygon(plate, fill=BRONZE_DARK)
        d.polygon([(19, 31), (29, 31), (30, 34), (29, 38), (24, 41), (19, 38), (18, 34)], fill=BRONZE_MID)
        d.line((19, 32, 18, 34, 19, 38), fill=GOLD_MID)
        d.point((20, 32), fill=GOLD_BRIGHT)
        d.point((21, 32), fill=GOLD_BRIGHT)
        d.line((29, 32, 30, 34, 29, 38), fill=BRONZE_DARK)
        # keyhole
        d.rectangle((23, 33, 25, 35), fill=OUTLINE)
        d.rectangle((24, 35, 24, 38), fill=OUTLINE)
        d.point((23, 33), fill=GOLD_MID)
        d.point((26, 36), fill=GOLD_BRIGHT)
        # rivets on plate corners
        d.point((20, 35), fill=BRONZE_DARK)
        d.point((28, 35), fill=BRONZE_DARK)
    else:
        # open passage: pale draught/light specks inside
        d.rectangle((10, 12, 37, 13), fill=OUTLINE)
        for sx, sy, c in [(14, 21, STONE_MID), (18, 17, STONE_DARK), (23, 25, STONE_MID),
                          (12, 32, STONE_DARK), (26, 20, STONE_MID), (19, 38, STONE_DARK)]:
            d.point((sx, sy), fill=c)
        # subtle inner arch depth
        d.arc((11, 13, 36, 65), 180, 360, fill=STONE_DARK)
        # gate leaf swung open and folded against the right post
        for bx in (33, 36, 39):
            d.rectangle((bx, 12, bx + 1, 45), fill=IRON_DARK)
            d.rectangle((bx, 14, bx, 44), fill=IRON_MID)
            d.point((bx, 15), fill=IRON_LIGHT)
            d.point((bx, 34), fill=IRON_LIGHT)
            d.point((bx, 10), fill=GOLD_MID)
            d.point((bx + 1, 10), fill=BRONZE_MID)
            d.rectangle((bx - 1, 11, bx + 2, 11), fill=IRON_DARK)
        for ry in (14, 29, 41):
            d.rectangle((32, ry, 40, ry + 2), fill=IRON_DARK)
            d.rectangle((32, ry, 40, ry), fill=IRON_MID)
            d.rectangle((32, ry + 2, 40, ry + 2), fill=OUTLINE)
            for bx in (33, 36, 39):
                d.point((bx, ry + 1), fill=GOLD_MID if bx != 36 else BRONZE_MID)
        # folded scroll hint on the open leaf
        for dx_, dy_ in [(-1, -2), (0, -2), (1, -1), (1, 0), (0, 1), (-1, 0), (-1, -1), (0, -1)]:
            d.point((36 + dx_, 22 + dy_), fill=GOLD_MID if (dx_ + dy_) % 2 else BRONZE_DARK)
        # broken chain dangling from the left post, with hanging open padlock
        draw_chain_segment(d, (9, 24), (12, 30), link=3, col=BRONZE_MID, hi=GOLD_MID, shade=BRONZE_DARK)
        d.point((9, 21), fill=IRON_MID)
        d.point((9, 22), fill=IRON_LIGHT)
        d.rectangle((10, 31, 16, 38), fill=BRONZE_DARK)
        d.rectangle((11, 32, 15, 37), fill=BRONZE_MID)
        d.rectangle((11, 32, 15, 32), fill=GOLD_MID)
        d.rectangle((12, 34, 14, 35), fill=OUTLINE)
        d.rectangle((13, 35, 13, 37), fill=OUTLINE)
        d.point((14, 33), fill=GOLD_BRIGHT)
        # chain shackle hanging open
        d.arc((11, 27, 15, 33), 180, 350, fill=GOLD_MID)
        d.point((11, 29), fill=BRONZE_MID)
        # settled dust motes / tiny stone chips at threshold
        for px_, py_, c in [(18, 44, STONE_LIGHT), (22, 44, STONE_MID), (27, 44, STONE_LIGHT)]:
            d.point((px_, py_), fill=c)
    cell.alpha_composite(add_outline(body))


def _draw_lever(cell, on=False):
    draw_shadow(cell, 24, 45, 16, 3)
    body = new_layer(48, 48)
    d = ImageDraw.Draw(body)
    # stone floor plate
    d.rectangle((5, 38, 42, 45), fill=STONE_DARK)
    d.rectangle((5, 38, 41, 39), fill=STONE_MID)
    d.rectangle((6, 38, 39, 38), fill=STONE_LIGHT)
    d.rectangle((5, 45, 42, 45), fill=STONE_DEEP)
    d.rectangle((5, 40, 5, 44), fill=STONE_MID)
    d.rectangle((42, 40, 42, 44), fill=STONE_DEEP)
    d.line((13, 39, 13, 45), fill=STONE_DEEP)
    d.line((34, 39, 34, 45), fill=STONE_DEEP)
    for tx, ty, c in [(8, 41, STONE_MID), (11, 43, STONE_DARK), (38, 42, STONE_MID),
                      (16, 42, STONE_LIGHT), (31, 41, STONE_DARK), (37, 44, STONE_DARK)]:
        d.point((tx, ty), fill=c)
    # iron mechanism housing
    d.rectangle((15, 29, 33, 41), fill=IRON_DARK)
    d.rectangle((15, 29, 32, 30), fill=IRON_MID)
    d.rectangle((15, 29, 16, 40), fill=IRON_MID)
    d.rectangle((32, 31, 33, 41), fill=OUTLINE)
    d.rectangle((18, 32, 30, 39), fill=IRON_MID)
    d.rectangle((18, 32, 29, 32), fill=IRON_LIGHT)
    d.rectangle((19, 34, 29, 38), fill=IRON_DARK)
    for rx, ry in ((17, 31), (31, 31), (17, 40), (31, 40), (17, 35), (31, 35)):
        d.point((rx, ry), fill=GOLD_MID if ry != 40 else BRONZE_MID)
    # bronze plaque
    d.rectangle((19, 36, 24, 38), fill=BRONZE_DARK)
    d.rectangle((20, 36, 23, 36), fill=BRONZE_MID)
    d.point((20, 37), fill=GOLD_MID)
    # indicator lamp
    d.rectangle((26, 32, 31, 37), fill=OUTLINE)
    d.rectangle((27, 33, 30, 36), fill=BRONZE_DARK)
    if not on:
        d.rectangle((28, 34, 29, 35), fill=CRIMSON_DARK)
        d.point((28, 34), fill=EMBER_DARK)
    # lever rod
    knob = (35, 16) if on else (15, 15)
    d.line((24, 33, knob[0], knob[1]), fill=IRON_DARK, width=4)
    d.line((24, 33, knob[0], knob[1]), fill=IRON_MID, width=2)
    d.line((23, 33, knob[0] - 1, knob[1] + 1), fill=IRON_LIGHT, width=1)
    # pivot hub
    d.ellipse((20, 29, 28, 37), fill=BRONZE_DARK)
    d.ellipse((21, 30, 27, 36), fill=BRONZE_MID)
    d.ellipse((22, 31, 25, 34), fill=GOLD_MID)
    d.point((23, 32), fill=GOLD_BRIGHT)
    d.point((25, 35), fill=BRONZE_DARK)
    # lever knob
    kx, ky = knob
    d.ellipse((kx - 4, ky - 4, kx + 4, ky + 4), fill=BRONZE_DARK)
    d.ellipse((kx - 3, ky - 3, kx + 3, ky + 3), fill=BRONZE_MID)
    d.ellipse((kx - 2, ky - 2, kx + 2, ky + 2), fill=GOLD_MID)
    d.rectangle((kx - 1, ky - 2, kx, ky), fill=GOLD_BRIGHT)
    cell.alpha_composite(add_outline(body))
    # lit indicator + sparks and motion ticks
    fx = new_layer(48, 48)
    fd = ImageDraw.Draw(fx)
    if on:
        draw_glow(cell, 28.5, 34.5, 10, (255, 170, 50), 85)
        fd.rectangle((28, 34, 29, 35), fill=EMBER_BRIGHT)
        fd.point((28, 34), fill=GOLD_WHITE)
        fd.point((29, 35), fill=EMBER_CORE)
        # little motion / spark ticks near the pulled lever
        fd.point((40, 11), fill=GOLD_BRIGHT)
        fd.point((41, 14), fill=GOLD_MID)
        fd.point((37, 8), fill=GOLD_MID)
        fd.point((13, 19), fill=IRON_MID)
        fd.point((15, 21), fill=IRON_MID)
        cell.alpha_composite(fx)
    else:
        fd.rectangle((28, 34, 29, 35), fill=CRIMSON_DARK)
        fd.point((28, 34), fill=EMBER_DARK)
        fd.point((33, 13), fill=IRON_MID)
        fd.point((35, 16), fill=IRON_DARK)
        cell.alpha_composite(fx)


def _draw_chest(cell, open_=False):
    draw_shadow(cell, 24, 44, 18, 3)
    if open_:
        draw_glow(cell, 24, 23, 17, (255, 210, 100), 62)
    body = new_layer(48, 48)
    d = ImageDraw.Draw(body)

    if open_:
        # raised open lid behind the chest (we see its darker inner face)
        lid_outer = [(8, 28), (8, 17), (11, 10), (16, 6), (24, 4), (32, 6), (37, 10), (40, 17), (40, 28)]
        d.polygon(lid_outer, fill=BRONZE_DARK)
        d.polygon([(10, 27), (10, 18), (13, 12), (17, 9), (24, 7), (31, 9), (35, 12), (38, 18), (38, 27)],
                  fill=(48, 32, 26, 255))
        for gx in (12, 16, 20, 24, 28, 32, 36):
            d.line((gx, 11 + abs(gx - 24) // 3, gx, 26), fill=(66, 44, 32, 255))
        d.line([(11, 17), (14, 11), (18, 8), (24, 6), (30, 8), (34, 11), (37, 17)], fill=BRONZE_MID)
        d.line([(13, 11), (18, 8), (24, 6)], fill=GOLD_MID)
        d.point((14, 11), fill=GOLD_BRIGHT)
        # iron bands on inner lid
        for bx in (14, 31):
            d.rectangle((bx, 8, bx + 3, 26), fill=IRON_DARK)
            d.rectangle((bx + 1, 9, bx + 1, 25), fill=IRON_MID)
            for by in (11, 17, 23):
                d.point((bx + 2, by), fill=GOLD_MID)
        d.rectangle((8, 26, 40, 28), fill=IRON_DARK)
        d.rectangle((9, 26, 39, 27), fill=IRON_MID)
        d.point((11, 27), fill=IRON_LIGHT)

    # wooden box body
    d.rectangle((8, 30, 40, 44), fill=BRONZE_DARK)
    d.rectangle((9, 31, 39, 43), fill=(92, 60, 32, 255))
    # vertical plank grooves & wood grain
    for gx in (14, 20, 26, 32, 38):
        d.line((gx, 31, gx, 43), fill=(64, 42, 24, 255))
        d.line((gx + 1, 32, gx + 1, 42), fill=(110, 72, 38, 255))
    for gx, gy, gl in [(10, 36, 3), (22, 40, 4), (28, 34, 3), (35, 39, 3), (16, 42, 2)]:
        d.line((gx, gy, gx + gl, gy), fill=(66, 44, 26, 255))
    d.line((9, 31, 39, 31), fill=BRONZE_MID)
    d.line((9, 43, 39, 43), fill=(58, 38, 22, 255))
    # corner iron brackets
    for bx in (8, 38):
        d.rectangle((bx, 30, bx + 2, 44), fill=IRON_DARK)
        d.rectangle((bx, 31, bx + 1, 43), fill=IRON_MID)
    # feet
    d.rectangle((9, 44, 12, 45), fill=IRON_DARK)
    d.rectangle((36, 44, 39, 45), fill=IRON_DARK)

    if not open_:
        # closed curved lid
        lid = [(7, 31), (7, 26), (10, 22), (16, 19), (24, 18), (32, 19), (38, 22), (41, 26), (41, 31)]
        d.polygon(lid, fill=BRONZE_DARK)
        d.polygon([(9, 30), (9, 26), (12, 23), (17, 21), (24, 20), (31, 21), (36, 23), (39, 26), (39, 30)],
                  fill=(96, 62, 34, 255))
        # curved planks
        for gx in (15, 20, 26, 32, 37):
            top_y = 22 - (abs(gx - 24) // 4)
            d.line((gx, top_y, gx, 30), fill=(64, 42, 24, 255))
            d.line((gx + 1, top_y + 1, gx + 1, 29), fill=(112, 74, 40, 255))
        d.line([(10, 26), (13, 23), (18, 21), (24, 20)], fill=GOLD_MID)
        d.line([(11, 25), (16, 22), (20, 21)], fill=BRONZE_MID)
        d.line([(30, 21), (36, 23), (39, 26), (40, 28)], fill=(62, 40, 22, 255))
        # lid bottom iron rim
        d.rectangle((7, 29, 41, 31), fill=IRON_DARK)
        d.rectangle((8, 29, 40, 29), fill=IRON_MID)
        d.point((10, 30), fill=IRON_LIGHT)
        # lower box bottom rim
        d.rectangle((8, 43, 40, 44), fill=IRON_DARK)

    # iron bands wrapping the chest
    for bx in (13, 32):
        top_y = 30 if open_ else 21
        d.rectangle((bx, top_y - (0 if open_ else 1), bx + 3, 43), fill=IRON_DARK)
        d.rectangle((bx + 1, top_y - (0 if open_ else 1), bx + 1, 42), fill=IRON_MID)
        if not open_:
            d.rectangle((bx, 20 - (abs(bx - 24) < 6), bx + 3, 21), fill=IRON_MID)
            d.point((bx + 1, 20), fill=IRON_LIGHT)
        for by in (25, 31, 37, 42):
            if open_ and by < 31:
                continue
            d.point((bx + 2, by), fill=GOLD_MID)
            d.point((bx, by + 1), fill=IRON_LIGHT if by in (31, 37) else BRONZE_DARK)

    if open_:
        # dark opened mouth with glowing treasure heap
        d.rectangle((10, 27, 38, 34), fill=OUTLINE)
        d.rectangle((11, 29, 37, 34), fill=STONE_DEEP)
        for x0, y0, x1, y1 in [(12, 31, 19, 34), (17, 28, 26, 34), (23, 27, 32, 34), (29, 29, 36, 34), (20, 26, 28, 29)]:
            d.rectangle((x0, y0, x1, y1), fill=GOLD_MID)
        for x0, y0, x1, y1 in [(13, 32, 18, 34), (24, 31, 31, 34), (30, 32, 35, 34)]:
            d.rectangle((x0, y0, x1, y1), fill=BRONZE_MID)
        for cx_, cy_, c in [
            (14, 30, GOLD_BRIGHT), (16, 31, GOLD_BRIGHT), (18, 29, GOLD_WHITE), (20, 28, GOLD_BRIGHT),
            (22, 29, GOLD_BRIGHT), (24, 27, GOLD_WHITE), (26, 27, GOLD_BRIGHT), (28, 28, GOLD_WHITE),
            (30, 29, GOLD_BRIGHT), (32, 30, GOLD_BRIGHT), (34, 31, GOLD_BRIGHT), (21, 31, GOLD_BRIGHT),
            (27, 31, GOLD_BRIGHT), (17, 32, GOLD_MID), (29, 32, GOLD_MID), (33, 33, GOLD_MID),
        ]:
            d.point((cx_, cy_), fill=c)
        for cx_, cy_, c in [(21, 30, CRIMSON_MID), (28, 26, CRIMSON_HIGH), (16, 29, EMBER_BRIGHT),
                            (32, 29, EMBER_BRIGHT), (25, 30, GOLD_WHITE), (23, 32, BRONZE_DARK)]:
            d.point((cx_, cy_), fill=c)
        # front rim of the box
        d.rectangle((8, 34, 40, 36), fill=IRON_DARK)
        d.rectangle((9, 34, 39, 34), fill=IRON_MID)
        for rx_ in (11, 18, 24, 30, 37):
            d.point((rx_, 35), fill=GOLD_MID)
        # open lock plate hanging on the front face
        d.rectangle((20, 36, 28, 42), fill=BRONZE_DARK)
        d.rectangle((21, 36, 27, 41), fill=GOLD_MID)
        d.rectangle((21, 36, 26, 36), fill=GOLD_BRIGHT)
        d.point((22, 37), fill=GOLD_WHITE)
        d.rectangle((23, 38, 25, 39), fill=OUTLINE)
        d.rectangle((24, 39, 24, 41), fill=OUTLINE)
        d.point((27, 41), fill=BRONZE_DARK)
    else:
        # ornate lock plate on the front seam
        d.rectangle((20, 29, 28, 37), fill=BRONZE_DARK)
        d.rectangle((21, 29, 27, 36), fill=GOLD_MID)
        d.rectangle((21, 29, 26, 30), fill=GOLD_BRIGHT)
        d.point((22, 30), fill=GOLD_WHITE)
        d.rectangle((27, 31, 27, 36), fill=BRONZE_MID)
        d.rectangle((21, 36, 27, 36), fill=BRONZE_DARK)
        # keyhole
        d.rectangle((23, 31, 25, 33), fill=OUTLINE)
        d.rectangle((24, 33, 24, 35), fill=OUTLINE)
        d.point((26, 34), fill=GOLD_BRIGHT)
        # rivets
        for rx_, ry_ in [(21, 34), (27, 34)]:
            d.point((rx_, ry_), fill=BRONZE_DARK)
    cell.alpha_composite(add_outline(body))

    if open_:
        # golden light rays, soul motes and sparkles rising from the treasure
        fx = new_layer(48, 48)
        fd = ImageDraw.Draw(fx)
        for sx, sy, r, ph in [(16, 22, 3, 0.0), (31, 18, 2, 1.9), (24, 13, 3, 3.2), (36, 26, 2, 4.4), (12, 27, 2, 5.2)]:
            draw_star(fd, sx, sy, r, core=GOLD_WHITE, arm=GOLD_BRIGHT, tip=GOLD_MID)
        for tx, ty, c in [(20, 21, GOLD_BRIGHT), (27, 22, EMBER_BRIGHT), (23, 17, GOLD_MID),
                          (17, 15, GOLD_MID), (34, 22, GOLD_BRIGHT), (29, 14, GOLD_MID),
                          (14, 19, EMBER_MID), (38, 20, GOLD_MID)]:
            fd.point((tx, ty), fill=c)
            if c in (GOLD_BRIGHT, EMBER_BRIGHT):
                fd.point((tx + 1, ty), fill=BRONZE_MID)
        cell.alpha_composite(fx)


def _draw_lore_tablet(cell, frame=0):
    draw_shadow(cell, 24, 44, 15, 3)
    draw_glow(cell, 24, 27, 15, (255, 170, 60), 26)
    body = new_layer(48, 48)
    d = ImageDraw.Draw(body)
    # rubble footing
    d.polygon([(7, 43), (10, 38), (15, 37), (18, 40), (16, 45), (8, 45)], fill=STONE_DARK)
    d.polygon([(31, 38), (38, 36), (41, 40), (40, 45), (32, 45), (29, 41)], fill=STONE_DARK)
    d.line((9, 38, 14, 37), fill=STONE_LIGHT)
    d.line((32, 38, 37, 37), fill=STONE_MID)
    d.line((8, 45, 16, 45), fill=STONE_DEEP)
    d.line((31, 45, 40, 45), fill=STONE_DEEP)
    d.point((11, 41), fill=STONE_MID)
    d.point((36, 42), fill=STONE_MID)
    # weathered standing stele
    stele = [(13, 40), (12, 23), (13, 13), (16, 9), (20, 7), (24, 5), (29, 8), (33, 11),
             (35, 16), (35, 40), (31, 42), (18, 42)]
    d.polygon(stele, fill=STONE_DARK)
    # lit face plane
    face = [(15, 40), (14, 23), (15, 14), (18, 11), (21, 9), (24, 7), (28, 10), (32, 13),
            (33, 17), (33, 40), (30, 41), (18, 41)]
    d.polygon(face, fill=STONE_MID)
    # left highlight rim & top catchlight
    d.line((14, 39, 13, 23, 14, 14, 17, 10, 21, 8), fill=STONE_LIGHT)
    d.line((15, 20, 15, 34), fill=STONE_LIGHT)
    d.point((16, 11), fill=STONE_HIGH)
    # right shaded flank
    d.polygon([(33, 15), (35, 16), (35, 40), (31, 42), (33, 40)], fill=STONE_DARK)
    d.line((35, 17, 35, 39), fill=STONE_DEEP)
    # chipped notch / missing corner top-right
    d.polygon([(29, 8), (31, 8), (30, 12), (27, 11)], fill=STONE_DEEP)
    # surface chips & cracks
    for cx_, cy_, c in [(28, 20, STONE_DEEP), (29, 21, STONE_DEEP), (28, 22, STONE_DARK),
                        (31, 29, STONE_DARK), (30, 30, STONE_DEEP), (17, 32, STONE_LIGHT),
                        (26, 37, STONE_DARK), (22, 11, STONE_LIGHT), (20, 36, STONE_DARK)]:
        d.point((cx_, cy_), fill=c)
    d.line((30, 39, 30, 42), fill=STONE_DEEP)
    # carved glowing sigil (little sun/flame) at top
    d.rectangle((21, 12, 27, 18), fill=STONE_DARK)
    d.rectangle((22, 13, 26, 17), fill=BRONZE_DARK)
    d.rectangle((24, 11, 24, 19), fill=GOLD_MID)
    d.rectangle((21, 15, 27, 15), fill=GOLD_MID)
    d.point((24, 12), fill=GOLD_BRIGHT)
    d.point((24, 15), fill=GOLD_BRIGHT)
    d.point((23, 14), fill=EMBER_BRIGHT)
    d.point((25, 16), fill=EMBER_BRIGHT)
    d.point((22, 13), fill=EMBER_DARK)
    d.point((26, 17), fill=EMBER_DARK)
    d.point((24, 10), fill=GOLD_BRIGHT)
    # rows of carved rune glyphs
    rng = random.Random(555)
    for row_i, ry in enumerate((21, 25, 29, 33, 37)):
        d.line((16, ry + 2, 31, ry + 2), fill=STONE_DARK)
        for gx in range(17, 31, 2):
            if gx > 30:
                break
            c = rng.choice([BRONZE_DARK, BRONZE_DARK, BRONZE_MID, GOLD_MID, OUTLINE])
            d.point((gx, ry), fill=c)
            if rng.random() < 0.6:
                d.point((gx, ry + 1), fill=BRONZE_DARK if c != BRONZE_DARK else OUTLINE)
        # a few faintly glowing runes
        if row_i in (0, 2, 4):
            gx = rng.choice([18, 22, 26, 29])
            d.point((gx, ry), fill=EMBER_MID)
            d.point((gx + 1, ry), fill=GOLD_MID)
            d.point((gx, ry + 1), fill=BRONZE_MID)
    # moss on shoulders and base
    for mx, my, c in [(13, 37, MOSS_DARK), (14, 37, MOSS_MID), (15, 38, MOSS_DARK), (13, 38, MOSS_DARK),
                      (16, 41, MOSS_DARK), (17, 41, MOSS_MID), (31, 39, MOSS_DARK), (32, 40, MOSS_MID),
                      (33, 24, MOSS_DARK), (34, 25, MOSS_MID)]:
        d.point((mx, my), fill=c)
    d.line((13, 39, 13, 42), fill=MOSS_DARK)
    # small pebbles
    d.rectangle((9, 43, 11, 44), fill=STONE_MID)
    d.point((9, 43), fill=STONE_LIGHT)
    d.rectangle((37, 42, 39, 44), fill=STONE_DARK)
    d.point((37, 42), fill=STONE_MID)
    cell.alpha_composite(add_outline(body))
    # tiny drifting amber motes & rune glimmer
    fx = new_layer(48, 48)
    fd = ImageDraw.Draw(fx)
    t = frame * 0.8
    for i, (bx, by) in enumerate([(20, 8), (29, 10), (16, 22)]):
        oy = int(round(math.sin(t + i * 2.1)))
        fd.point((bx, by + oy), fill=GOLD_BRIGHT)
        fd.point((bx + 1, by + oy), fill=GOLD_MID)
    fd.point((24, 14), fill=GOLD_WHITE)
    cell.alpha_composite(fx)


def _draw_gargoyle(cell, frame=0):
    draw_shadow(cell, 24, 45, 16, 3)
    body = new_layer(48, 48)
    d = ImageDraw.Draw(body)
    # stone pedestal
    d.rectangle((10, 37, 38, 39), fill=STONE_MID)
    d.rectangle((10, 37, 37, 37), fill=STONE_LIGHT)
    d.rectangle((11, 38, 26, 38), fill=STONE_HIGH)
    d.rectangle((10, 39, 38, 39), fill=STONE_DARK)
    d.rectangle((11, 40, 37, 45), fill=STONE_DARK)
    d.rectangle((11, 40, 12, 45), fill=STONE_MID)
    d.rectangle((36, 40, 37, 45), fill=STONE_DEEP)
    d.rectangle((10, 45, 38, 45), fill=STONE_DEEP)
    d.line((11, 42, 37, 42), fill=STONE_DEEP)
    for jx in (19, 29):
        d.line((jx, 40, jx, 42), fill=STONE_DEEP)
    for tx, ty, c in [(14, 41, STONE_MID), (22, 43, STONE_MID), (31, 41, STONE_MID),
                      (33, 44, STONE_DARK), (16, 44, STONE_DARK), (25, 40, STONE_MID)]:
        d.point((tx, ty), fill=c)
    # moss on pedestal corner
    for mx, my, c in [(11, 41, MOSS_DARK), (12, 41, MOSS_MID), (13, 42, MOSS_DARK), (12, 43, MOSS_DARK),
                      (36, 44, MOSS_DARK), (35, 44, MOSS_MID)]:
        d.point((mx, my), fill=c)
    # folded bat wings arching behind the body
    for flip in (-1, 1):
        cx_ = 24
        wing = [(18, 24), (12, 21), (5, 12), (4, 17), (6, 21), (4, 25), (8, 26), (7, 31), (12, 30), (16, 33)]
        pts = [(cx_ + (x - 24) * (-flip) * 1.0, y) for x, y in wing]
        if flip == 1:
            pts = [(48 - x, y) for x, y in pts] if False else [(cx_ + (24 - x), y) for x, y in wing]
        d.polygon(pts, fill=STONE_DARK)
        # wing bones & top edge highlight
        if flip == -1:
            d.line([(17, 24), (11, 21), (5, 13)], fill=STONE_MID)
            d.line([(5, 12), (6, 18), (4, 25)], fill=STONE_LIGHT)
            d.line([(10, 24), (8, 27)], fill=STONE_MID)
            d.line([(14, 28), (12, 31)], fill=STONE_MID)
            d.line([(6, 22), (8, 25)], fill=STONE_DEEP)
            d.line([(12, 22), (15, 29)], fill=STONE_DEEP)
        else:
            d.line([(31, 24), (37, 21), (43, 13)], fill=STONE_MID)
            d.line([(43, 12), (42, 18), (44, 25)], fill=STONE_LIGHT)
            d.line([(38, 24), (40, 27)], fill=STONE_MID)
            d.line([(34, 28), (36, 31)], fill=STONE_MID)
            d.line([(42, 22), (40, 25)], fill=STONE_DEEP)
            d.line([(36, 22), (33, 29)], fill=STONE_DEEP)
            d.point((42, 14), fill=STONE_HIGH)
    # haunches & crouched torso
    d.ellipse((14, 28, 34, 39), fill=STONE_DARK)
    d.ellipse((15, 26, 33, 37), fill=STONE_MID)
    # chest lit plane
    d.polygon([(19, 25), (28, 25), (30, 32), (27, 36), (20, 36), (17, 31)], fill=STONE_MID)
    d.polygon([(19, 26), (25, 26), (24, 33), (20, 34), (18, 30)], fill=STONE_LIGHT)
    d.line((28, 27, 30, 32, 28, 36), fill=STONE_DARK)
    d.line((22, 30, 26, 32), fill=STONE_DARK)
    d.line((21, 34, 26, 35), fill=STONE_MID)
    # forelegs & claws gripping pedestal
    d.line((17, 29, 13, 35), fill=STONE_MID, width=4)
    d.line((16, 30, 13, 35), fill=STONE_LIGHT, width=1)
    d.line((31, 29, 35, 35), fill=STONE_DARK, width=4)
    d.line((32, 30, 34, 34), fill=STONE_MID, width=1)
    for cxx in (12, 14, 16):
        d.rectangle((cxx, 36, cxx + 1, 38), fill=STONE_LIGHT)
        d.point((cxx, 38), fill=STONE_MID)
    for cxx in (32, 34, 36):
        d.rectangle((cxx, 36, cxx + 1, 38), fill=STONE_MID)
        d.point((cxx, 38), fill=STONE_LIGHT)
        d.point((cxx + 1, 38), fill=STONE_DARK)
    # hind feet
    d.rectangle((18, 35, 22, 38), fill=STONE_MID)
    d.rectangle((26, 35, 30, 38), fill=STONE_DARK)
    d.point((19, 36), fill=STONE_LIGHT)
    # curled tail on the right
    for tx, ty, c in [(33, 34, STONE_MID), (35, 35, STONE_MID), (37, 36, STONE_DARK), (38, 38, STONE_MID),
                      (37, 40, STONE_DARK), (39, 39, STONE_MID), (36, 38, STONE_LIGHT)]:
        d.point((tx, ty), fill=c)
    # hunched shoulders
    d.ellipse((15, 22, 33, 29), fill=STONE_MID)
    d.ellipse((17, 22, 28, 27), fill=STONE_LIGHT)
    d.line((29, 24, 32, 28), fill=STONE_DARK)
    # gargoyle head with horns, brow and snarl
    d.ellipse((18, 12, 31, 23), fill=STONE_MID)
    d.polygon([(19, 14), (21, 14), (18, 8), (16, 9)], fill=STONE_MID)  # left horn
    d.polygon([(29, 14), (27, 14), (30, 8), (32, 10)], fill=STONE_DARK)  # right horn
    d.line((18, 10, 17, 8), fill=STONE_LIGHT)
    d.point((17, 8), fill=STONE_HIGH)
    d.point((31, 9), fill=STONE_LIGHT)
    # ears
    d.polygon([(18, 15), (15, 12), (16, 17)], fill=STONE_DARK)
    d.polygon([(30, 15), (33, 12), (32, 17)], fill=STONE_DARK)
    # forehead highlight
    d.line((20, 13, 25, 12), fill=STONE_LIGHT)
    d.line((21, 14, 24, 14), fill=STONE_HIGH)
    # brow ridge & glowing eyes
    d.line((19, 16, 23, 17), fill=STONE_DARK)
    d.line((28, 16, 25, 17), fill=STONE_DARK)
    d.rectangle((20, 17, 22, 18), fill=OUTLINE)
    d.rectangle((25, 17, 27, 18), fill=OUTLINE)
    d.point((21, 17), fill=EMBER_BRIGHT)
    d.point((26, 17), fill=EMBER_BRIGHT)
    d.point((22, 17), fill=EMBER_MID)
    d.point((25, 17), fill=EMBER_MID)
    # snout & fanged jaw
    d.rectangle((21, 19, 27, 21), fill=STONE_LIGHT)
    d.rectangle((22, 20, 26, 22), fill=STONE_DARK)
    d.point((20, 20), fill=STONE_DARK)
    d.point((28, 20), fill=STONE_DARK)
    d.point((22, 19), fill=STONE_MID)
    d.point((26, 19), fill=STONE_MID)
    d.rectangle((22, 21, 26, 22), fill=OUTLINE)
    d.point((23, 21), fill=STONE_HIGH)
    d.point((25, 21), fill=STONE_HIGH)
    d.point((24, 22), fill=STONE_LIGHT)
    cell.alpha_composite(add_outline(body))


def _draw_fog_gate(cell, frame=0):
    w, h = 48, 48
    cx, cy = 24.0, 24.0
    rx, ry = 15.0, 19.5
    phase = frame * TAU / 4.0
    overlay = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    px = overlay.load()
    for y in range(h):
        for x in range(w):
            nx = (x + 0.5 - cx) / rx
            ny = (y + 0.5 - cy) / ry
            r = math.hypot(nx, ny)
            th = math.atan2(ny, nx)
            edge = 1.0 + 0.055 * math.sin(th * 5.0 + phase * 0.8) + 0.035 * math.sin(th * 9.0 - phase * 1.6 + 1.0)
            if r > edge:
                continue
            # swirling three-armed spiral fog density
            spiral = math.sin(3.0 * th + phase + r * 7.8)
            swirl = math.sin(6.0 * th + phase * 2.0 + r * 9.5)
            dens = (1.0 - r / edge) * 0.80 + 0.34 * max(0.0, spiral) + 0.14 * max(0.0, swirl)
            dens *= min(1.0, (edge - r) * 5.5 + 0.38)
            # pinhole wisps in the mist
            if math.sin(th * 11.0 - phase * 2.0 + r * 12.0) > 0.90 and dens < 0.78:
                continue
            if dens < 0.20:
                continue
            if dens < 0.36:
                col, a = CURSE_DARK, 120
            elif dens < 0.52:
                col, a = CURSE_MID, 150
            elif dens < 0.68:
                col, a = CURSE_BRIGHT, 185
            elif dens < 0.85:
                col, a = FOG_PALE[:3], 215
            else:
                col, a = (236, 240, 255), 235
            px[x, y] = (col[0], col[1], col[2], a)
    # crisp spiral arm highlights + orbiting pale motes
    for arm in range(3):
        for k in range(14):
            t = k / 13.0
            ang = phase + arm * TAU / 3.0 + t * 2.4
            rad = 0.22 + 0.62 * t
            ex = int(round(cx + math.cos(ang) * rx * rad - 0.5))
            ey = int(round(cy + math.sin(ang) * ry * rad - 0.5))
            if 0 <= ex < w and 0 <= ey < h and px[ex, ey][3] > 0:
                px[ex, ey] = (236, 240, 255, 240) if t > 0.45 else (FOG_PALE[0], FOG_PALE[1], FOG_PALE[2], 230)
                if t < 0.8 and ey + 1 < h and px[ex, ey + 1][3] > 0:
                    px[ex, ey + 1] = (CURSE_BRIGHT[0], CURSE_BRIGHT[1], CURSE_BRIGHT[2], 200)
    cell.alpha_composite(overlay)
    # sparse outward mist wisps and motes
    fx = new_layer(48, 48)
    fd = ImageDraw.Draw(fx)
    for i in range(7):
        ang = phase + i * TAU / 7.0 + 0.4
        rad = 0.95 + 0.12 * math.sin(phase + i)
        ex = int(round(cx + math.cos(ang) * rx * rad))
        ey = int(round(cy + math.sin(ang) * ry * rad))
        if 0 <= ex < w and 0 <= ey < h and overlay.getpixel((ex, ey))[3] == 0:
            fd.point((ex, ey), fill=FOG_PALE)
        ey2 = int(round(cy + math.sin(ang + 0.5) * ry * 0.68))
        if 0 <= ex < w and 0 <= ey2 < h:
            fd.point((ex, ey2), fill=(236, 240, 255, 255) if i % 2 == 0 else CURSE_BRIGHT[:3])
    cell.alpha_composite(fx)


def _draw_bloodstain(cell, frame=0):
    phase = frame * TAU / 4.0
    pulse = 0.5 + 0.5 * math.sin(phase)
    draw_glow(cell, 24, 31, 15 + 3 * pulse, (255, 170, 60), 50 + int(35 * pulse))
    draw_glow(cell, 24, 30, 9 + 1.5 * pulse, (214, 60, 60), 55)
    body = new_layer(48, 48)
    d = ImageDraw.Draw(body)
    # blood-soaked ground pool
    d.ellipse((10, 38, 38, 45), fill=BLOOD_DEEP)
    d.ellipse((13, 39, 34, 44), fill=CRIMSON_DARK)
    d.ellipse((16, 41, 28, 44), fill=CRIMSON_MID)
    d.ellipse((18, 42, 23, 43), fill=CRIMSON_HIGH)
    for rx_, ry_, rw_, rh_ in [(7, 40, 4, 2), (36, 41, 4, 2), (22, 45, 5, 1), (12, 44, 3, 1), (33, 44, 3, 1)]:
        d.ellipse((rx_, ry_, rx_ + rw_, ry_ + rh_), fill=BLOOD_DEEP)
    # dark crimson tendrils rising from the stain
    for dx_, off, h_ in [(-8, 0.0, 9), (7, 1.7, 8), (-4, 3.1, 6), (4, 4.4, 7)]:
        sway = math.sin(phase + off) * 2.2
        d.line([(24 + dx_, 41), (24 + dx_ + sway * 0.5, 36), (24 + dx_ + sway, 35 - h_ * (0.6 + 0.4 * pulse))],
               fill=BLOOD_DEEP, width=3)
        d.point((24 + dx_ + int(sway), 34 - int(h_ * (0.6 + 0.4 * pulse))), fill=CRIMSON_MID)
    cell.alpha_composite(body)

    # pulsing golden-crimson soul flame (no outline, ethereal pixel flame)
    fx = new_layer(48, 48)
    fd = ImageDraw.Draw(fx)
    h_main = 17 + 4 * pulse
    w_main = 14 + 3 * pulse
    # outer crimson flame
    draw_flame_cluster(fd, 24, 41, w_main + 5, h_main + 4, phase + 0.5,
                       (BLOOD_DEEP, CRIMSON_DARK, CRIMSON_MID, CRIMSON_HIGH), n_lobes=2)
    # golden core flame
    draw_flame_cluster(fd, 24, 41, w_main * 0.66, h_main * 0.78, phase + 1.2,
                       (CRIMSON_DARK, GOLD_MID, GOLD_BRIGHT, GOLD_WHITE), n_lobes=2)
    # crisp inner soul wisp
    flame_lobe(fd, 24, 41, 4.5 + pulse * 1.5, 7 + 4 * pulse, math.sin(phase + 0.8) * 1.6,
               (GOLD_MID, GOLD_BRIGHT, GOLD_WHITE, (255, 255, 255, 255)))
    # glowing heart pixels
    for hx, hy, c in [(23, 39, GOLD_WHITE), (24, 38, GOLD_WHITE), (25, 39, GOLD_BRIGHT),
                      (24, 40, GOLD_BRIGHT), (23, 37, EMBER_CORE)]:
        fd.point((hx, hy), fill=c)
    # orbiting soul motes
    for i in range(6):
        ang = phase + i * TAU / 6.0
        rad = 10 + 2 * math.sin(phase * 2 + i)
        ex = int(round(24 + math.cos(ang) * rad))
        ey = int(round(31 + math.sin(ang) * rad * 0.9 - 4 * pulse))
        c = GOLD_BRIGHT if i % 2 == 0 else CRIMSON_HIGH
        fd.point((ex, ey), fill=c)
        if i % 3 == 0:
            fd.point((ex, ey - 1), fill=GOLD_MID)
            fd.point((ex + 1, ey), fill=EMBER_MID)
    # rising gold sparks that fade with pulse
    for i, (sx, s0, sp) in enumerate([(18, 0.0, 1.0), (30, 2.2, 0.8), (24, 4.1, 1.2), (15, 5.0, 0.7), (33, 3.3, 0.9)]):
        u = (phase / TAU * sp + s0 / TAU) % 1.0
        ey = int(round(38 - u * 26))
        ex = int(round(sx + math.sin(phase + i * 1.7) * 3 * u))
        if u < 0.75:
            fd.point((ex, ey), fill=GOLD_BRIGHT if u < 0.4 else GOLD_MID)
            if u < 0.3:
                fd.point((ex + 1, ey), fill=EMBER_BRIGHT)
    cell.alpha_composite(fx)


def build_props():
    sheet = new_sheet(48, 48, 8, 4)
    for f in range(6):
        cell = new_layer(48, 48)
        _draw_bonfire(cell, lit=True, frame=f)
        paste_cell(sheet, cell, f, 0)
    cell = new_layer(48, 48)
    _draw_bonfire(cell, lit=False, frame=0)
    paste_cell(sheet, cell, 6, 0)
    cell = new_layer(48, 48)
    _draw_brazier(cell, lit=False, frame=0)
    paste_cell(sheet, cell, 7, 0)
    for f in range(4):
        cell = new_layer(48, 48)
        _draw_brazier(cell, lit=True, frame=f)
        paste_cell(sheet, cell, f, 1)
    for f in range(4):
        cell = new_layer(48, 48)
        _draw_torch(cell, frame=f)
        paste_cell(sheet, cell, 4 + f, 1)
    cell = new_layer(48, 48)
    _draw_gate(cell, open_gate=False)
    paste_cell(sheet, cell, 0, 2)
    cell = new_layer(48, 48)
    _draw_gate(cell, open_gate=True)
    paste_cell(sheet, cell, 1, 2)
    cell = new_layer(48, 48)
    _draw_lever(cell, on=False)
    paste_cell(sheet, cell, 2, 2)
    cell = new_layer(48, 48)
    _draw_lever(cell, on=True)
    paste_cell(sheet, cell, 3, 2)
    cell = new_layer(48, 48)
    _draw_chest(cell, open_=False)
    paste_cell(sheet, cell, 4, 2)
    cell = new_layer(48, 48)
    _draw_chest(cell, open_=True)
    paste_cell(sheet, cell, 5, 2)
    cell = new_layer(48, 48)
    _draw_lore_tablet(cell, 0)
    paste_cell(sheet, cell, 6, 2)
    cell = new_layer(48, 48)
    _draw_gargoyle(cell, 0)
    paste_cell(sheet, cell, 7, 2)
    for f in range(4):
        cell = new_layer(48, 48)
        _draw_fog_gate(cell, f)
        paste_cell(sheet, cell, f, 3)
    for f in range(4):
        cell = new_layer(48, 48)
        _draw_bloodstain(cell, f)
        paste_cell(sheet, cell, 4 + f, 3)
    return sheet

# ===========================================================================
# BOSS 1: BELL-KEEPER  (640 x 560 -> 8 cols x 7 rows of 80 x 80)
# ===========================================================================

BK_W = BK_H = 80
BK_CX = 28
BK_GROUND = 72


def _bk_arm(d, sx, sy, hx, hy, bend=5.0, front=True):
    mx, my = (sx + hx) / 2.0, (sy + hy) / 2.0
    vx, vy = hx - sx, hy - sy
    L = math.hypot(vx, vy) or 1.0
    nx, ny = -vy / L, vx / L
    ex, ey = mx + nx * bend, my + ny * bend
    if front:
        base, hi, shade = IRON_MID, IRON_LIGHT, IRON_DARK
        el_d, el_m, el_h = BRONZE_DARK, BRONZE_MID, GOLD_MID
        br_d, br_m, br_h = BRONZE_DARK, BRONZE_MID, GOLD_MID
    else:
        base, hi, shade = IRON_DARK, IRON_MID, OUTLINE
        el_d, el_m, el_h = BRONZE_DARK, BRONZE_DARK, BRONZE_MID
        br_d, br_m, br_h = BRONZE_DARK, BRONZE_DARK, BRONZE_MID
    limb(d, sx, sy, ex, ey, 7, base, hi=hi, shade=shade)
    # elbow guard
    d.ellipse((ex - 3.5, ey - 3.5, ex + 3.5, ey + 3.5), fill=el_d)
    d.ellipse((ex - 2.5, ey - 2.5, ex + 2.5, ey + 2.5), fill=el_m)
    if front:
        d.point((round(ex) - 1, round(ey) - 1), fill=el_h)
        d.point((round(ex) + 1, round(ey) + 1), fill=el_d)
    # forearm + bronze bracer
    limb(d, ex, ey, hx, hy, 6.5, base, hi=hi, shade=shade)
    bx0, by0 = ex + (hx - ex) * 0.45, ey + (hy - ey) * 0.45
    limb(d, bx0, by0, hx, hy, 7.5, br_m, hi=br_h, shade=br_d)
    # gauntlet fist
    d.ellipse((hx - 4, hy - 4, hx + 4, hy + 4), fill=br_d)
    d.ellipse((hx - 3, hy - 3, hx + 3, hy + 3), fill=BRONZE_MID if front else BRONZE_DARK)
    if front:
        d.ellipse((hx - 2, hy - 2, hx + 1, hy + 1), fill=GOLD_MID)
        d.point((round(hx) - 1, round(hy) - 1), fill=GOLD_BRIGHT)
    return ex, ey


def _bk_hammer(d, gx, gy, angle, L=19, crack=0.0, rune=1.0, bell_scale=1.0):
    """Draws the massive Sacred Bell-Hammer. Returns {'center': (x,y), 'far': (x,y)}."""
    ca, sa = math.cos(math.radians(angle)), math.sin(math.radians(angle))
    # handle
    rrect(d, gx, gy, angle, -7, -1.8, L, 1.8, IRON_DARK)
    rline(d, gx, gy, angle, -5, -1.2, L, -1.2, IRON_MID, 1)
    rline(d, gx, gy, angle, -5, 1.0, L, 1.0, OUTLINE, 1)
    # pommel
    bx, by = P(gx, gy, angle, -7.5, 0)
    d.ellipse((bx - 2.6, by - 2.6, bx + 2.6, by + 2.6), fill=BRONZE_DARK)
    d.ellipse((bx - 1.6, by - 1.6, bx + 1.6, by + 1.6), fill=BRONZE_MID)
    d.point((int(round(bx)), int(round(by))), fill=GOLD_MID)
    # grip / shaft bronze wraps
    for x0, x1 in ((-1.5, 1.2), (L - 5.5, L - 3.6)):
        rrect(d, gx, gy, angle, x0, -2.1, x1, 2.1, BRONZE_MID)
        rline(d, gx, gy, angle, x0, -1.5, x1, -1.5, GOLD_MID, 1)
        rline(d, gx, gy, angle, x0, 1.5, x1, 1.5, BRONZE_DARK, 1)

    ax, ay = P(gx, gy, angle, L, 0)

    def H(pts, fill):
        rpoly(d, ax, ay, angle, pts, fill)

    def HL(x0, y0, x1, y1, fill, width=1):
        rline(d, ax, ay, angle, x0, y0, x1, y1, fill, width)

    s = bell_scale
    # iron collar joining handle to bell head
    rrect(d, ax, ay, angle, -1.5, -4.8 * s, 3.2, 4.8 * s, IRON_DARK)
    rline(d, ax, ay, angle, -1, -3.8 * s, 3.2, -3.8 * s, IRON_MID, 1)
    rline(d, ax, ay, angle, -1.5, 2.5 * s, 3.2, 2.5 * s, OUTLINE, 1)
    rline(d, ax, ay, angle, 1, -3 * s, 1, 3 * s, BRONZE_MID, 1)
    # bell body silhouette (flares from neck to wide mouth)
    H([(2, -4 * s), (5, -5.5 * s), (8, -7.5 * s), (11, -9 * s), (14, -10 * s), (16.4, -10 * s),
       (16.4, 10 * s), (14, 10 * s), (11, 9 * s), (8, 7.5 * s), (5, 5.5 * s), (2, 4 * s)], BRONZE_MID)
    # lower shade
    H([(2, 2.4 * s), (5, 3.6 * s), (8, 5.0 * s), (11, 6.2 * s), (14, 7.0 * s), (16.4, 7.0 * s),
       (16.4, 10 * s), (14, 10 * s), (11, 9 * s), (8, 7.5 * s), (5, 5.5 * s), (2, 4 * s)], BRONZE_DARK)
    # upper gold-lit ridge
    H([(3, -3.2 * s), (6, -4.6 * s), (9, -6.0 * s), (12, -7.2 * s), (14.5, -8.2 * s), (16.4, -8.2 * s),
       (16.4, -10 * s), (14, -10 * s), (11, -9 * s), (8, -7.5 * s), (5, -5.5 * s), (3, -4.6 * s)], GOLD_MID)
    H([(4, -3.6 * s), (7, -5.2 * s), (9.5, -6.6 * s), (9, -5.6 * s), (6.5, -4.6 * s), (4.5, -3.4 * s)], GOLD_BRIGHT)
    # curved bell ribs
    for rx_ in (6.2, 10.4):
        HL(rx_, -4.8 * s, rx_ + 1.0, -1.5 * s, BRONZE_DARK)
        HL(rx_ + 1.0, -1.5 * s, rx_ + 1.0, 1.5 * s, BRONZE_DARK)
        HL(rx_ + 1.0, 1.5 * s, rx_, 4.8 * s, BRONZE_DARK)
        HL(rx_, -3.8 * s, rx_ + 0.4, -1.5 * s, GOLD_MID)
    # wide rim band of the bell
    rrect(d, ax, ay, angle, 13.2, -10.3 * s, 16.4, 10.3 * s, GOLD_MID)
    rrect(d, ax, ay, angle, 13.2, 1.2 * s, 16.4, 10.3 * s, BRONZE_DARK)
    rline(d, ax, ay, angle, 13.6, -9.4 * s, 16.2, -9.4 * s, GOLD_BRIGHT, 1)
    rline(d, ax, ay, angle, 13.4, -1.0, 13.4, 9.5 * s, BRONZE_MID, 1)
    rline(d, ax, ay, angle, 14.7, -9.6 * s, 14.7, 9.6 * s, BRONZE_MID, 1)
    rline(d, ax, ay, angle, 16.4, -10.3 * s, 16.4, 10.3 * s, OUTLINE, 1)
    # glowing amber rune band on the bell face
    rrect(d, ax, ay, angle, 8.0, -2.3 * s, 11.6, 2.3 * s, (40, 22, 16, 255))
    if rune > 0.15:
        rune_mid = EMBER_MID if rune > 0.5 else EMBER_DARK
        rune_hi = EMBER_BRIGHT if rune > 0.5 else EMBER_MID
        rrect(d, ax, ay, angle, 8.6, -1.5 * s, 11.0, 1.5 * s, rune_mid)
        rline(d, ax, ay, angle, 9.0, -0.5, 10.6, -0.5, rune_hi, 1)
        px_, py_ = P(ax, ay, angle, 9.8, 0.0)
        d.point((int(round(px_)), int(round(py_))), fill=GOLD_WHITE if rune > 0.7 else rune_hi)
    # cracks on the bell during stagger / death
    if crack > 0.0:
        crack_pts = [(9.2, -6.5), (8.2, -2.5), (10.0, 0.8), (9.0, 5.2)]
        for i in range(len(crack_pts) - 1):
            HL(crack_pts[i][0], crack_pts[i][1], crack_pts[i + 1][0], crack_pts[i + 1][1], OUTLINE)
        if crack > 0.4:
            HL(8.6, -4.5, 9.6, -1.0, EMBER_BRIGHT)
            HL(9.4, 2.0, 9.2, 4.0, EMBER_MID)
    # clapper hanging at the bell mouth
    rrect(d, ax, ay, angle, 16.0, -2.6 * s, 19.4, 2.6 * s, IRON_DARK)
    rrect(d, ax, ay, angle, 16.9, -1.7 * s, 18.9, 1.7 * s, BRONZE_DARK)
    rrect(d, ax, ay, angle, 17.3, -1.0 * s, 18.5, 1.0 * s, EMBER_MID if rune > 0.5 else EMBER_DARK)
    cpx, cpy = P(ax, ay, angle, 17.9, 0)
    d.point((int(round(cpx)), int(round(cpy))), fill=GOLD_WHITE if rune > 0.5 else EMBER_MID)
    center = P(ax, ay, angle, 8.5, 0)
    far = P(ax, ay, angle, 15.2, 0)
    return {"center": center, "far": far}


def _bk_helm(d, hx, hy, tilt=0.0, vent=1.0, cracks=0.0):
    def H(pts, fill):
        rpoly(d, hx, hy, tilt, pts, fill)

    def HL(x0, y0, x1, y1, fill, width=1):
        rline(d, hx, hy, tilt, x0, y0, x1, y1, fill, width)

    # curved horns (drawn behind the dome)
    H([(-6, -6), (-9, -8), (-12, -11), (-15, -15), (-12.5, -16.5), (-10, -12.5), (-7, -9.5), (-4, -7)], BRONZE_DARK)
    H([(-7, -7), (-9.2, -9), (-11.5, -12), (-13.6, -15.4), (-12.4, -16), (-10.2, -12.4), (-8, -9.4), (-5, -7.2)], BRONZE_MID)
    H([(-12.2, -13.2), (-14.5, -15.4), (-12.5, -16.5), (-11.4, -13.8)], GOLD_BRIGHT)
    H([(6, -6), (9, -8), (11.5, -11), (14, -14.5), (12, -16.2), (9.6, -12.2), (7, -9.5), (4, -7)], BRONZE_DARK)
    H([(7, -7), (9.2, -9), (11.2, -11.4), (13.0, -14.4), (12.0, -15.4), (9.8, -12.0), (7.6, -9.4), (5, -7.2)], BRONZE_MID)
    H([(11.2, -12.4), (13.6, -14.6), (12, -16.2), (10.8, -13.2)], GOLD_MID)
    # small crest fin between horns
    H([(-1.8, -11.4), (0.2, -15.2), (2.2, -11.4)], BRONZE_DARK)
    H([(-0.8, -11.6), (0.2, -14.2), (1.2, -11.6)], BRONZE_MID)
    # bell-shaped dome
    H([(-9.5, 5), (-8.5, 1), (-7.2, -4), (-5.2, -8), (-2.2, -11), (1, -12.2), (4.2, -11.2), (7.2, -8), (9.2, -3), (10.2, 5)], BRONZE_DARK)
    H([(-8.4, 4.6), (-7.4, 0.5), (-6.2, -3.8), (-4.4, -7.4), (-1.6, -10), (1, -11), (3.8, -10.1), (6.2, -7.4), (7.9, -3), (8.9, 4.6)], BRONZE_MID)
    # lit left panel + shade right panel
    H([(-7.4, 4.2), (-6.4, 0.0), (-5.4, -4.0), (-3.6, -7.0), (-1.4, -9.2), (-2.0, -4.6), (-3.4, -0.6), (-4.4, 4.2)], GOLD_MID)
    H([(-5.8, -3.2), (-4.2, -6.6), (-2.4, -8.6), (-3.0, -5.4), (-4.6, -2.2)], GOLD_BRIGHT)
    H([(3.4, -10.2), (6.2, -7.4), (7.9, -3), (8.9, 4.6), (7.0, 4.6), (6.2, -2.4), (4.4, -7.0)], BRONZE_DARK)
    # iron center ridge
    HL(0.6, -11.6, 0.8, 4.6, IRON_DARK, 2)
    HL(0.2, -10.4, 0.3, 4.4, IRON_MID)
    HL(0.4, -9.0, 0.4, -2.0, IRON_LIGHT)
    # brow band & rim of bell
    HL(-7.4, -1.4, 9.0, -1.8, BRONZE_DARK, 1)
    H([(-11.2, 4.4), (11.2, 4.4), (11.2, 8.2), (-11.2, 8.2)], BRONZE_DARK)
    H([(-10.8, 4.6), (10.8, 4.6), (10.8, 5.7), (-10.8, 5.7)], GOLD_MID)
    HL(-9.5, 5.0, 2.5, 5.0, GOLD_BRIGHT, 1)
    HL(-10, 6.6, 10, 6.6, BRONZE_MID, 1)
    HL(-9.5, 7.4, 9.5, 7.4, OUTLINE, 1)
    for sx in (-8, -4, 0, 4, 8):
        px_, py_ = P(hx, hy, tilt, sx, 6.6)
        d.point((int(round(px_)), int(round(py_))), fill=GOLD_MID if sx < 4 else BRONZE_MID)
    # dark visor slot
    H([(-5.8, 0.0), (9.2, -0.6), (9.6, 2.9), (-4.6, 3.3)], OUTLINE)
    H([(-4.9, 3.0), (9.4, 2.7), (9.4, 3.3), (-4.7, 3.4)], BRONZE_MID)
    # glowing amber visor eyes
    if vent > 0.12:
        c_eye = EMBER_BRIGHT if vent > 0.45 else EMBER_MID
        c_core = GOLD_WHITE if vent > 0.8 else EMBER_CORE
        H([(2.4, 1.2), (8.0, 0.9), (7.7, 2.3), (2.7, 2.4)], c_eye)
        HL(4.4, 1.5, 6.2, 1.4, c_core, 1)
        HL(2.8, 2.0, 7.2, 1.9, EMBER_MID if vent > 0.45 else EMBER_DARK, 1)
        H([(-2.8, 1.3), (0.7, 1.1), (0.6, 2.3), (-2.7, 2.4)], c_eye)
        HL(-1.6, 1.6, -0.5, 1.5, c_core, 1)
    # breather slits below visor
    for sx in (-2, 1.5, 5):
        HL(sx, 3.6, sx, 4.5, OUTLINE)
    # glowing cracks
    if cracks > 0.0:
        HL(-5.2, -4.0, -3.2, -2.0, OUTLINE)
        HL(-3.2, -2.0, -2.2, 1.4, OUTLINE)
        HL(3.2, -8.2, 5.0, -5.2, OUTLINE)
        HL(5.0, -5.2, 4.2, -2.2, OUTLINE)
        if cracks > 0.35:
            HL(-3.1, -1.8, -2.5, 0.6, EMBER_BRIGHT)
            HL(4.8, -5.0, 4.3, -2.8, EMBER_MID)
            HL(-5.6, 5.0, -7.4, 5.6, OUTLINE)
        if cracks > 0.75:
            HL(-2.6, 0.4, -2.3, 1.4, GOLD_BRIGHT)
            HL(4.2, -3.8, 4.2, -2.4, EMBER_BRIGHT)


def _bk_draw_figure(body, *, cx=BK_CX, ground=BK_GROUND, bob=0, lean=0, crouch=0,
                    foot_back=None, foot_front=None, hammer_angle=-28, grip=None,
                    hammer_back=False, hammer=True, hammer_len=19, arm_bend=5.0,
                    back_hand=None, back_bend=-4.0, helm_tilt=0.0, cracks=0.0,
                    vent=1.0, cloak_sway=0.0, rune=1.0, hammer_crack=0.0,
                    head_dy=0.0, body_alpha=None):
    d = ImageDraw.Draw(body)
    hip_y = 51 + bob + crouch
    sh_y = hip_y - 17
    if foot_back is None:
        foot_back = (cx - 8, ground)
    if foot_front is None:
        foot_front = (cx + 8, ground)
    if grip is None:
        grip = (cx + 11, 39 + bob + crouch * 0.25)
    info = {}

    # 1. hammer behind the body (coiled windup frames)
    if hammer and hammer_back:
        info.update(_bk_hammer(d, grip[0], grip[1], hammer_angle, L=hammer_len,
                               crack=hammer_crack, rune=rune))

    # 2. tattered crimson cloak behind the torso (clamped above the ground line)
    ct = (cx - 10 + lean, sh_y)
    cy_c = min(hip_y, ground - 16.5)
    cloak_pts = [
        (ct[0] + 2, ct[1] - 1),
        (ct[0] - 4, ct[1] + 5),
        (ct[0] - 7 - cloak_sway * 0.4, sh_y + 16),
        (ct[0] - 9 - cloak_sway, cy_c + 10),
        (ct[0] - 5 - cloak_sway, cy_c + 14),
        (ct[0] - 3 - cloak_sway * 0.7, cy_c + 9),
        (ct[0] + 1 - cloak_sway * 0.5, cy_c + 12),
        (ct[0] + 4, cy_c + 5),
        (ct[0] + 5, sh_y + 6),
    ]
    d.polygon(cloak_pts, fill=BLOOD_DEEP)
    d.line([(ct[0] - 2, ct[1] + 4), (ct[0] - 5 - cloak_sway * 0.4, sh_y + 15),
            (ct[0] - 7 - cloak_sway, cy_c + 8)], fill=CRIMSON_DARK, width=2)
    d.line([(ct[0] - 5 - cloak_sway * 0.4, sh_y + 10), (ct[0] - 7 - cloak_sway * 0.8, cy_c + 5)],
           fill=CRIMSON_MID, width=1)
    d.line([(ct[0] - 6 - cloak_sway * 0.6, min(sh_y + 21, cy_c + 10)), (ct[0] - 7 - cloak_sway, min(sh_y + 29, cy_c + 13))],
           fill=BLOOD_DEEP, width=1)

    # 3. back arm
    sh_b = (cx - 11 + lean, sh_y + 1)
    if back_hand is None:
        back_hand = (cx - 14 + lean, hip_y - 1)
    _bk_arm(d, sh_b[0], sh_b[1], back_hand[0], back_hand[1], bend=back_bend, front=False)

    # 4. legs & boots
    hip_b = (cx - 4 + lean * 0.3, hip_y + 1)
    hip_f = (cx + 4 + lean * 0.3, hip_y + 1)
    knee_b = ((hip_b[0] + foot_back[0]) / 2.0 - crouch * 0.42 - 2.0,
              (hip_b[1] + foot_back[1]) / 2.0 + 1.0)
    knee_f = ((hip_f[0] + foot_front[0]) / 2.0 + crouch * 0.34 + 2.0,
              (hip_f[1] + foot_front[1]) / 2.0 + 1.0)

    def draw_leg(hip, knee, foot, front):
        fx, fy = foot
        _bk_boot(d, fx, fy, front)
        ankle = (fx, fy - 3)
        if front:
            base, hi, shade = IRON_MID, IRON_LIGHT, IRON_DARK
            kd, km, kh = BRONZE_DARK, BRONZE_MID, GOLD_MID
        else:
            base, hi, shade = IRON_DARK, IRON_MID, OUTLINE
            kd, km, kh = BRONZE_DARK, BRONZE_DARK, BRONZE_MID
        limb(d, hip[0], hip[1], knee[0], knee[1], 9, base, hi=hi, shade=shade)
        limb(d, knee[0], knee[1], ankle[0], ankle[1], 8, base, hi=hi, shade=shade)
        d.ellipse((knee[0] - 4, knee[1] - 4, knee[0] + 4, knee[1] + 4), fill=kd)
        d.ellipse((knee[0] - 3, knee[1] - 3, knee[0] + 3, knee[1] + 3), fill=km)
        d.point((int(round(knee[0])) - 1, int(round(knee[1])) - 1), fill=kh)
        d.point((int(round(knee[0])) + 1, int(round(knee[1])) + 1), fill=kd)

    draw_leg(hip_b, knee_b, foot_back, False)
    draw_leg(hip_f, knee_f, foot_front, True)

    # 5. tattered crimson tabard between the legs (scaled when crouched)
    tw = cloak_sway * 0.35
    ts = max(0.0, min(1.0, (ground - 2.0 - (hip_y + 1)) / 13.0))
    tab = [(cx - 5, hip_y + 1), (cx + 7, hip_y + 1), (cx + 8 + tw * ts, hip_y + 1 + 11 * ts),
           (cx + 4 + tw * ts, hip_y + 1 + 9 * ts), (cx + 1 + tw * ts, hip_y + 1 + 13 * ts),
           (cx - 3 + tw * ts, hip_y + 1 + 9 * ts), (cx - 6 + tw * ts, hip_y + 1 + 10 * ts)]
    if ts > 0.08:
        d.polygon(tab, fill=CRIMSON_DARK)
        d.line([(cx - 3, hip_y + 3), (cx - 4 + tw * ts, hip_y + 1 + 9 * ts)], fill=BLOOD_DEEP, width=2)
        d.line([(cx + 2, hip_y + 3), (cx + 2 + tw * ts, hip_y + 1 + 10 * ts)], fill=BLOOD_DEEP, width=1)
        d.line([(cx + 5, hip_y + 3), (cx + 6 + tw * ts, hip_y + 1 + 8 * ts)], fill=CRIMSON_MID, width=1)
        d.line([(cx - 4 + tw * ts, hip_y + 1 + 8 * ts), (cx - 3 + tw * ts, hip_y + 1 + 9 * ts)], fill=CRIMSON_MID, width=1)

    # 6. barrel torso in dark iron plate
    torso = [(cx - 9, hip_y + 2), (cx + 10, hip_y + 2), (cx + 15 + lean, sh_y + 2),
             (cx + 12 + lean, sh_y - 3), (cx - 12 + lean, sh_y - 3), (cx - 15 + lean, sh_y + 2)]
    d.polygon(torso, fill=IRON_DARK)
    plate = [(cx - 7, hip_y - 2), (cx + 8, hip_y - 2), (cx + 11 + lean, sh_y + 2),
             (cx + 8 + lean, sh_y + 1), (cx - 9 + lean, sh_y + 1), (cx - 11 + lean, sh_y + 2)]
    d.polygon(plate, fill=IRON_MID)
    d.line([(cx - 8 + lean, sh_y + 2), (cx - 6, hip_y - 2)], fill=IRON_LIGHT)
    d.line([(cx - 6 + lean, sh_y + 2), (cx - 4, hip_y - 3)], fill=IRON_LIGHT)
    d.line([(cx + 10 + lean, sh_y + 3), (cx + 8, hip_y - 3)], fill=IRON_DARK)
    d.line([(cx - 7 + lean, sh_y + 5), (cx + 9 + lean, sh_y + 5)], fill=STONE_MID)
    for rx_, ry_, rc in [(cx - 4 + lean, sh_y + 8, IRON_LIGHT), (cx - 4 + lean * 0.6, sh_y + 13, IRON_LIGHT),
                         (cx - 7 + lean * 0.8, sh_y + 10, IRON_DARK), (cx + 8 + lean, sh_y + 7, IRON_DARK)]:
        d.point((int(round(rx_)), int(round(ry_))), fill=rc)
    # bronze sternum / censer vent plate
    vx0 = cx + 2 + lean * 0.7
    d.polygon([(vx0, sh_y + 3), (vx0 + 7, sh_y + 3), (vx0 + 6, sh_y + 14), (vx0, sh_y + 14)], fill=BRONZE_DARK)
    d.line((vx0 + 1, sh_y + 3, vx0 + 6, sh_y + 3), fill=BRONZE_MID)
    d.line((vx0, sh_y + 4, vx0, sh_y + 13), fill=BRONZE_MID)
    d.point((int(round(vx0 + 1)), int(round(sh_y + 4))), fill=GOLD_MID)
    for vi, vy in enumerate((sh_y + 6, sh_y + 10)):
        d.rectangle((vx0 + 2, vy, vx0 + 5, vy + 1), fill=OUTLINE)
        if vent > 0.15:
            c1 = EMBER_BRIGHT if vent > 0.5 else EMBER_MID
            c2 = GOLD_WHITE if vent > 0.9 else (EMBER_BRIGHT if vent > 0.5 else EMBER_MID)
            d.point((int(round(vx0 + 2)), int(round(vy))), fill=c1)
            d.point((int(round(vx0 + 3)), int(round(vy))), fill=c2)
            d.point((int(round(vx0 + 4)), int(round(vy))), fill=c1)
            if vi == 0:
                d.point((int(round(vx0 + 5)), int(round(vy))), fill=EMBER_DARK)
        else:
            d.point((int(round(vx0 + 3)), int(round(vy))), fill=EMBER_DARK)
    # bronze belt & buckle
    d.rectangle((cx - 10, hip_y - 1, cx + 11, hip_y + 2), fill=BRONZE_DARK)
    d.line((cx - 9, hip_y - 1, cx + 10, hip_y - 1), fill=BRONZE_MID)
    d.rectangle((cx + 2, hip_y - 2, cx + 6, hip_y + 3), fill=BRONZE_DARK)
    d.rectangle((cx + 2, hip_y - 1, cx + 5, hip_y + 2), fill=GOLD_MID)
    d.point((cx + 3, hip_y), fill=GOLD_BRIGHT)
    d.point((cx - 6, hip_y), fill=GOLD_MID)
    d.point((cx - 2, hip_y), fill=BRONZE_MID)

    # 7. massive layered pauldrons
    def pauldron(px, py, front):
        ix, iy = int(round(px)), int(round(py))
        if front:
            d.polygon([(ix - 7, iy + 4), (ix - 8, iy), (ix - 5, iy - 5), (ix, iy - 7), (ix + 5, iy - 6),
                       (ix + 8, iy - 2), (ix + 8, iy + 3), (ix + 5, iy + 5), (ix - 4, iy + 5)], fill=BRONZE_DARK)
            d.polygon([(ix - 6, iy + 2), (ix - 6, iy - 1), (ix - 4, iy - 5), (ix, iy - 6), (ix + 4, iy - 5),
                       (ix + 6, iy - 1), (ix + 5, iy + 2), (ix - 3, iy + 2)], fill=BRONZE_MID)
            d.line([(ix - 5, iy - 2), (ix - 3, iy - 5), (ix, iy - 6)], fill=GOLD_MID)
            d.point((ix - 4, iy - 3), fill=GOLD_BRIGHT)
            d.line([(ix + 5, iy - 3), (ix + 7, iy), (ix + 6, iy + 3)], fill=BRONZE_DARK)
            d.polygon([(ix - 6, iy + 3), (ix + 6, iy + 3), (ix + 5, iy + 7), (ix, iy + 8), (ix - 5, iy + 7)], fill=IRON_DARK)
            d.line([(ix - 4, iy + 4), (ix + 4, iy + 4)], fill=IRON_MID)
            d.point((ix, iy + 6), fill=GOLD_MID)
            d.point((ix - 2, iy - 1), fill=GOLD_BRIGHT)
            d.point((ix + 3, iy), fill=BRONZE_DARK)
            d.point((ix + 2, iy + 5), fill=BRONZE_MID)
        else:
            d.polygon([(ix - 6, iy + 3), (ix - 7, iy - 1), (ix - 4, iy - 5), (ix, iy - 6), (ix + 4, iy - 5),
                       (ix + 6, iy - 1), (ix + 5, iy + 3), (ix - 3, iy + 4)], fill=BRONZE_DARK)
            d.polygon([(ix - 5, iy + 1), (ix - 5, iy - 1), (ix - 3, iy - 4), (ix, iy - 5), (ix + 2, iy - 4),
                       (ix + 3, iy - 1), (ix + 2, iy + 1)], fill=BRONZE_DARK)
            d.line([(ix - 4, iy - 2), (ix - 2, iy - 4), (ix, iy - 5)], fill=BRONZE_MID)
            d.polygon([(ix - 5, iy + 2), (ix + 4, iy + 2), (ix + 3, iy + 5), (ix - 4, iy + 5)], fill=IRON_DARK)
            d.point((ix, iy - 1), fill=BRONZE_MID)

    pauldron(cx - 12 + lean, sh_y + 1, False)
    pauldron(cx + 13 + lean, sh_y + 1, True)

    # 8. bell-shaped horned helm
    hx = cx + 2 + lean * 0.6
    hy = sh_y - 11 + head_dy
    _bk_helm(d, hx, hy, tilt=helm_tilt, vent=vent, cracks=cracks)
    info["eye"] = P(hx, hy, helm_tilt, 4.6, 1.6)
    info["helm"] = (hx, hy)
    info["helm_top"] = P(hx, hy, helm_tilt, 0, -8)

    # 9. hammer in front (drawn under the gripping hand)
    if hammer and not hammer_back:
        info.update(_bk_hammer(d, grip[0], grip[1], hammer_angle, L=hammer_len,
                               crack=hammer_crack, rune=rune))

    # 10. front arm & gauntlet gripping the haft
    sh_f = (cx + 12 + lean, sh_y + 1)
    ex, ey = _bk_arm(d, sh_f[0], sh_f[1], grip[0], grip[1], bend=arm_bend, front=True)
    info["elbow_front"] = (ex, ey)
    info["grip"] = grip
    info["shoulder_front"] = sh_f
    info["hip_y"] = hip_y
    info["sh_y"] = sh_y
    return info


def _bk_boot(d, fx, fy, front=True):
    if front:
        d.polygon([(fx - 5, fy - 5), (fx + 4, fy - 5), (fx + 7, fy - 3), (fx + 7, fy), (fx - 5, fy)], fill=IRON_MID)
        d.line((fx - 4, fy - 5, fx + 4, fy - 5), fill=IRON_LIGHT)
        d.line((fx - 5, fy, fx + 7, fy), fill=OUTLINE)
        d.polygon([(fx + 4, fy - 4), (fx + 7, fy - 3), (fx + 7, fy - 1), (fx + 4, fy - 1)], fill=BRONZE_MID)
        d.point((fx + 5, fy - 3), fill=GOLD_MID)
        d.line((fx - 4, fy - 2, fx + 2, fy - 2), fill=IRON_DARK)
        d.point((fx - 4, fy - 4), fill=IRON_MID)
    else:
        d.polygon([(fx - 5, fy - 5), (fx + 4, fy - 5), (fx + 6, fy - 3), (fx + 6, fy), (fx - 5, fy)], fill=IRON_DARK)
        d.line((fx - 4, fy - 5, fx + 3, fy - 5), fill=IRON_MID)
        d.line((fx - 5, fy, fx + 6, fy), fill=OUTLINE)
        d.polygon([(fx + 3, fy - 4), (fx + 6, fy - 3), (fx + 6, fy - 1), (fx + 3, fy - 1)], fill=BRONZE_DARK)
        d.point((fx + 4, fy - 3), fill=BRONZE_MID)


def _bk_finish(cell, body, info=None, vent=1.0, glow_radius_eye=8, hammer_glow=1.0,
               eye_glow=None, rune_pos=None):
    cell.alpha_composite(add_outline(body))
    if info:
        ex, ey = info["eye"]
        if eye_glow is None:
            eye_glow = int(82 * min(1.2, vent)) if vent > 0.12 else 0
        if eye_glow > 0:
            draw_glow(cell, ex, ey, glow_radius_eye, (255, 170, 50), eye_glow)


def _bk_new_cell(shadow_x=31, shadow_rx=16, ground_y=73):
    cell = new_layer(BK_W, BK_H)
    draw_shadow(cell, shadow_x, ground_y, shadow_rx, 4)
    return cell


def _bk_idle(f):
    phase = f * TAU / 6.0
    bob = int(round(math.sin(phase)))
    vent = 0.78 + 0.22 * math.sin(phase + 0.6)
    angle = -28 + 2.5 * math.sin(phase)
    grip = (BK_CX + 11, 39 + bob * 0.6)
    cell = _bk_new_cell()
    body = new_layer(BK_W, BK_H)
    info = _bk_draw_figure(body, bob=bob, hammer_angle=angle, grip=grip, vent=vent,
                           cloak_sway=math.sin(phase) * 1.5)
    cell.alpha_composite(add_outline(body))
    ex, ey = info["eye"]
    draw_glow(cell, ex, ey, 8, (255, 170, 50), int(82 * vent))
    hc = info["center"]
    draw_glow(cell, hc[0], hc[1], 11, (255, 150, 46), 44 + int(16 * vent))
    # vent glow on chest
    vx = BK_CX + 5
    draw_glow(cell, vx, info["sh_y"] + 8, 7, (255, 150, 44), int(48 * vent))
    # faint ember specks curling up from the censer vents
    draw_embers(cell, BK_CX + 6, 42, 9, 3, phase, [EMBER_BRIGHT, EMBER_MID, BRONZE_MID], top=16, seed=5)
    if f in (1, 4):
        fx = ImageDraw.Draw(cell, "RGBA")
        draw_star(fx, hc[0] + 5, hc[1] - 4, 2, core=GOLD_WHITE, arm=GOLD_BRIGHT, tip=GOLD_MID)
    return cell


def _bk_walk(f):
    phase = f * TAU / 6.0
    s = math.sin(phase)
    c = math.cos(phase)
    fb_x = BK_CX + 6 + 5 * s
    ff_x = BK_CX + 6 - 5 * s
    # front foot is the right-most one; swap x track smoothly
    foot_front = (BK_CX + 6 + 5 * s, BK_GROUND - max(0.0, c) * 4.0)
    foot_back = (BK_CX - 6 - 5 * s, BK_GROUND - max(0.0, -c) * 4.0)
    bob = -1 if abs(s) > 0.55 else 0
    lean = 1
    vent = 0.8 + 0.18 * math.sin(phase * 2 + 0.4)
    angle = -30 + 4 * s
    grip = (BK_CX + 11 + 1.5 * s, 39 + bob + 0.8 * abs(c))
    cell = _bk_new_cell(shadow_x=31, shadow_rx=17)
    body = new_layer(BK_W, BK_H)
    info = _bk_draw_figure(body, bob=bob, lean=lean, foot_front=foot_front, foot_back=foot_back,
                           hammer_angle=angle, grip=grip, vent=vent, cloak_sway=2.0 + 2.0 * s,
                           back_hand=(BK_CX - 14 + 3 * s, 50 + bob - 2 * abs(s)),
                           back_bend=-5.0)
    cell.alpha_composite(add_outline(body))
    ex, ey = info["eye"]
    draw_glow(cell, ex, ey, 8, (255, 170, 50), int(80 * vent))
    hc = info["center"]
    draw_glow(cell, hc[0], hc[1], 11, (255, 150, 46), 46)
    draw_glow(cell, BK_CX + 5 + lean, info["sh_y"] + 8, 7, (255, 150, 44), int(45 * vent))
    # heavy stomp dust & impact ticks at footfalls
    if c > 0.55:
        draw_dust(cell, foot_front[0] - 2, BK_GROUND - 1, 4, seed=10 + f, alpha=140)
    elif c < -0.55:
        draw_dust(cell, foot_back[0] - 3, BK_GROUND - 1, 4, seed=20 + f, alpha=140)
    if abs(s) < 0.35:
        fx = ImageDraw.Draw(cell, "RGBA")
        for dx_, dy_ in [(-3, 0), (2, 1)]:
            fx.point((BK_CX - 6 + dx_, BK_GROUND - 1 + dy_), fill=STONE_LIGHT)
    return cell


def _bk_slam(f):
    table = [
        # angle, gx_off, gy, lean, crouch, ham_back, two_handed, arm_bend
        (-18, 11, 38.0, -1, 0, False, False, 5.0),
        (-48, 8, 38.0, -2, 1, False, True, 4.0),
        (-72, 5, 42.0, -4, 1, False, True, 3.0),
        (-78, 4, 43.0, -5, 2, False, True, 3.0),
        (52, 11, 40.0, 5, 4, False, True, 5.0),
        (58, 12, 42.0, 6, 6, False, True, 5.0),
        (45, 10, 40.0, 3, 3, False, False, 5.0),
        (0, 10, 38.0, 0, 0, False, False, 5.0),
    ]
    angle, gx_off, gy, lean, crouch, ham_back, two_hand, bend = table[f]
    bob = -1 if f in (2, 3) else 0
    grip = (BK_CX + gx_off, gy + bob)
    vent = 1.0 if f in (2, 3, 4, 5) else 0.82
    cell = _bk_new_cell(shadow_x=31, shadow_rx=17 if crouch >= 4 else 16)
    body = new_layer(BK_W, BK_H)
    back_hand = None
    if two_hand:
        # second hand grips lower on the haft
        back_hand = P(grip[0], grip[1], angle, -5.0, 1.0)
    info = _bk_draw_figure(body, bob=bob, lean=lean, crouch=crouch, hammer_angle=angle, grip=grip,
                           vent=vent, back_hand=back_hand, back_bend=4.0 if two_hand else -4.0,
                           arm_bend=bend, cloak_sway=-1.5 + lean * 0.5,
                           foot_front=(BK_CX + 8, BK_GROUND), foot_back=(BK_CX - 8, BK_GROUND))
    cell.alpha_composite(add_outline(body))
    ex, ey = info["eye"]
    draw_glow(cell, ex, ey, 8, (255, 170, 50), int(82 * vent))
    hc, hf = info["center"], info["far"]
    draw_glow(cell, hc[0], hc[1], 13, (255, 160, 48), 62 if f in (2, 3, 4, 5) else 44)
    fx = new_layer(BK_W, BK_H)
    fd = ImageDraw.Draw(fx)
    if f == 3:
        # golden glint at the peak of the windup
        draw_star(fd, hf[0], hf[1] - 1, 5, core=GOLD_WHITE, arm=GOLD_BRIGHT, tip=GOLD_MID)
        draw_star(fd, hc[0] - 2, hc[1] - 2, 3, core=GOLD_WHITE, arm=GOLD_BRIGHT, tip=GOLD_MID)
        for dx_, dy_ in [(6, -4), (-5, 3), (3, 5), (-4, -6)]:
            fd.point((int(hf[0] + dx_), int(hf[1] + dy_)), fill=GOLD_BRIGHT)
        cell.alpha_composite(fx)
        draw_glow(cell, hf[0], hf[1], 14, (255, 220, 110), 80)
    elif f == 4:
        # crushing impact
        hit_x, hit_y = hf[0], min(74.0, hf[1])
        cell.alpha_composite(fx)
        draw_star(fd, hit_x, hit_y - 4, 5, core=GOLD_WHITE, arm=EMBER_BRIGHT, tip=EMBER_MID)
        draw_star(fd, hit_x - 9, hit_y - 9, 3, core=GOLD_WHITE, arm=GOLD_BRIGHT, tip=GOLD_MID)
        for ix, iy, ic in [(hit_x - 6, hit_y - 14, EMBER_BRIGHT), (hit_x + 5, hit_y - 12, GOLD_BRIGHT),
                           (hit_x - 14, hit_y - 6, EMBER_MID), (hit_x + 9, hit_y - 5, EMBER_BRIGHT),
                           (hit_x - 2, hit_y - 18, GOLD_BRIGHT)]:
            fd.point((int(ix), int(iy)), fill=ic)
            fd.point((int(ix) + 1, int(iy)), fill=EMBER_MID)
        cell.alpha_composite(fx)
        crisp_ring(cell, hit_x - 2, 70, 16, 4, 2.0, EMBER_BRIGHT, GOLD_MID, alpha=210, phase=1.0, dash=0.25)
        draw_dust(cell, hit_x - 12, 72, 6, seed=31, alpha=180)
        draw_dust(cell, hit_x + 3, 73, 6, seed=32, alpha=170)
        draw_dust(cell, BK_CX - 12, 72, 4, seed=33, alpha=130)
        draw_sparks(cell, hit_x - 4, 64, 13, 9, 0.7, seed=41)
    elif f == 5:
        hit_x, hit_y = hf[0], min(76.0, hf[1])
        cell.alpha_composite(fx)
        draw_star(fd, hit_x - 2, hit_y - 6, 3, core=GOLD_WHITE, arm=EMBER_BRIGHT, tip=EMBER_MID)
        for ix, iy, ic in [(hit_x - 8, hit_y - 16, EMBER_BRIGHT), (hit_x + 4, hit_y - 14, EMBER_MID),
                           (hit_x - 15, hit_y - 8, GOLD_BRIGHT), (hit_x + 8, hit_y - 9, EMBER_BRIGHT),
                           (hit_x - 1, hit_y - 20, EMBER_MID), (hit_x + 2, hit_y - 24, GOLD_MID)]:
            fd.point((int(ix), int(iy)), fill=ic)
        cell.alpha_composite(fx)
        crisp_ring(cell, hit_x - 4, 70, 23, 6, 2.0, GOLD_BRIGHT, BRONZE_MID, alpha=170, phase=2.0, dash=0.35, gap=0.1)
        draw_dust(cell, hit_x - 15, 71, 8, seed=35, alpha=185)
        draw_dust(cell, hit_x + 1, 72, 8, seed=36, alpha=175)
        draw_dust(cell, hit_x - 4, 67, 6, seed=37, alpha=130)
        draw_sparks(cell, hit_x - 5, 62, 17, 11, 2.1, seed=43)
        draw_glow(cell, hit_x, 68, 18, (255, 150, 50), 55)
    elif f == 6:
        draw_dust(cell, hf[0] - 9, 71, 5, seed=39, alpha=120)
        draw_dust(cell, hf[0] + 1, 72, 4, seed=40, alpha=110)
        crisp_ring(cell, hf[0] - 2, 70, 26, 6, 1.5, BRONZE_MID, STONE_LIGHT, alpha=110, phase=3.0, dash=0.5)
        fd.point((int(hc[0] + 3), int(hc[1] - 6)), fill=GOLD_MID)
        cell.alpha_composite(fx)
    return cell


def _bk_sweep(f):
    table = [
        # angle, gx_off, gy, lean, crouch, ham_back, arc(a0,a1,rout)
        (-95, 1, 44.0, -2, 0, True, None),
        (-112, 1, 42.0, -4, 2, True, None),
        (-122, 4, 45.0, -5, 3, True, None),
        (-60, 8, 40.0, 2, 2, False, (160.0, 262.0, 31.0)),
        (-12, 10, 38.0, 5, 2, False, (185.0, 342.0, 34.0)),
        (55, 11, 42.0, 6, 4, False, (322.0, 420.0, 32.0)),
        (18, 8, 40.0, 2, 1, False, None),
        (-30, 8, 38.0, 0, 0, False, None),
    ]
    angle, gx_off, gy, lean, crouch, ham_back, arc = table[f]
    grip = (BK_CX + gx_off, gy)
    vent = 0.95 if f in (2, 3, 4, 5) else 0.8
    cell = _bk_new_cell(shadow_x=31, shadow_rx=17 if crouch >= 2 else 16)
    body = new_layer(BK_W, BK_H)
    info = _bk_draw_figure(body, lean=lean, crouch=crouch, hammer_angle=angle, grip=grip,
                           hammer_back=ham_back, vent=vent, cloak_sway=0.8 - lean * 0.15,
                           back_hand=(BK_CX - 13 - lean * 0.4, 36 - crouch * 0.3) if f in (3, 4, 5) else None,
                           back_bend=-6.0, arm_bend=5.0)
    cell.alpha_composite(add_outline(body))
    ex, ey = info["eye"]
    draw_glow(cell, ex, ey, 8, (255, 170, 50), int(80 * vent))
    hc, hf = info["center"], info["far"]
    draw_glow(cell, hc[0], hc[1], 12, (255, 160, 48), 54)
    # wide bronze cleave smear
    if arc is not None:
        a0, a1, rout = arc
        acx, acy = 34.0, 42.0 if f != 5 else 44.0
        rin = rout - 12.0
        crisp_arc(cell, acx, acy, rin, rout, a0, a1,
                  (BRONZE_DARK, BRONZE_MID, GOLD_MID, GOLD_BRIGHT),
                  max_alpha=220, fade=True, alpha_floor=0.5, jag=0.35, phase=f * 1.3)
        # bright inner speed crescent
        crisp_arc(cell, acx, acy, rin + 4.5, rout - 1.5, a0 - 6 * (1 if a1 > a0 else -1), a1,
                  (BRONZE_MID, GOLD_MID, GOLD_BRIGHT, GOLD_WHITE),
                  max_alpha=235, fade=True, alpha_floor=0.55, taper=0.7)
        draw_sparks(cell, acx, acy, rout - 2, 7, f * 0.9, cols=(GOLD_BRIGHT, GOLD_MID, BRONZE_MID), seed=50 + f)
    fx = new_layer(BK_W, BK_H)
    fd = ImageDraw.Draw(fx)
    if f == 2:
        # glint while coiled back
        draw_star(fd, hc[0] - 1, hc[1], 4, core=GOLD_WHITE, arm=GOLD_BRIGHT, tip=GOLD_MID)
        cell.alpha_composite(fx)
        draw_glow(cell, hc[0], hc[1], 12, (255, 220, 110), 75)
    elif f == 4:
        draw_star(fd, hf[0], hf[1], 4, core=GOLD_WHITE, arm=GOLD_BRIGHT, tip=GOLD_MID)
        cell.alpha_composite(fx)
    elif f == 5:
        draw_star(fd, hf[0], hf[1] + 2, 3, core=GOLD_WHITE, arm=GOLD_BRIGHT, tip=GOLD_MID)
        cell.alpha_composite(fx)
        draw_dust(cell, 58, 72, 5, seed=51, alpha=130)
    elif f == 6:
        draw_dust(cell, 64, 72, 4, seed=52, alpha=100)
        cell.alpha_composite(fx)
    return cell


def _bk_belltoll(f):
    table = [
        # angle, gx_off, gy, crouch, ring_r, ring_alpha, back_arm
        (-35, 10, 40.0, 1, 0, 0, (-13, 46)),
        (-48, 11, 39.0, 1, 8, 215, (-14, 38)),
        (-58, 11, 39.0, 0, 12, 225, (-15, 33)),
        (-62, 10, 39.0, 0, 16, 225, (-15, 32)),
        (-60, 10, 39.0, 0, 20, 205, (-14, 34)),
        (-56, 10, 39.0, 0, 24, 175, (-13, 36)),
        (-46, 10, 38.0, 1, 28, 125, (-13, 40)),
        (-30, 10, 39.0, 0, 0, 0, (-13, 44)),
    ]
    angle, gx_off, gy, crouch, ring_r, ring_a, back_rel = table[f]
    grip = (BK_CX + gx_off, gy)
    phase = f * TAU / 8.0
    vent = 1.05 if 1 <= f <= 5 else 0.85
    cell = _bk_new_cell(shadow_x=31, shadow_rx=17)
    body = new_layer(BK_W, BK_H)
    back_hand = (BK_CX + back_rel[0], back_rel[1])
    info = _bk_draw_figure(body, crouch=crouch, hammer_angle=angle, grip=grip, vent=vent,
                           rune=1.1, back_hand=back_hand, back_bend=5.0,
                           cloak_sway=1.0 + math.sin(phase) * 1.2, arm_bend=4.0)
    cell.alpha_composite(add_outline(body))
    ex, ey = info["eye"]
    draw_glow(cell, ex, ey, 8, (255, 170, 50), 88)
    hc, hf = info["center"], info["far"]
    # expanding golden-crimson sonic rings emanating from the bell
    if ring_r > 0:
        rcx, rcy = hc[0], hc[1] + 8.0
        crisp_ring(cell, rcx, rcy, ring_r, ring_r * 0.80, 2.4,
                   GOLD_BRIGHT, CRIMSON_HIGH, alpha=ring_a, phase=f, dash=0.22, gap=0.10, col_c=GOLD_MID)
        if ring_r > 10:
            crisp_ring(cell, rcx, rcy, ring_r * 0.64, ring_r * 0.64 * 0.80, 1.8,
                       CRIMSON_HIGH, GOLD_MID, alpha=max(90, ring_a - 45), phase=f + 1.5,
                       dash=0.3, gap=0.14, col_c=GOLD_BRIGHT)
        if ring_r > 18:
            crisp_ring(cell, rcx, rcy, ring_r * 1.10, ring_r * 1.10 * 0.82, 1.4,
                       GOLD_MID, CRIMSON_MID, alpha=max(70, ring_a - 80), phase=f + 2.4, gap=0.2)
    draw_glow(cell, hc[0], hc[1], 12 + (ring_r * 0.15 if ring_r else 0), (255, 170, 50), 64)
    draw_glow(cell, hc[0], hc[1], 7, (255, 225, 130), 60 if 1 <= f <= 5 else 25)
    fx = new_layer(BK_W, BK_H)
    fd = ImageDraw.Draw(fx)
    # tolling vibration / glint sparkles at bell
    if 1 <= f <= 5:
        r = 4 if f in (2, 3) else 3
        draw_star(fd, hc[0] + 2, hc[1] - 1, r, core=GOLD_WHITE, arm=GOLD_BRIGHT, tip=GOLD_MID)
        for dx_, dy_ in [(-10, -7), (8, 7), (10, -5), (-7, 8)]:
            if f % 2 == 0 or dx_ > 0:
                fd.point((int(hc[0] + dx_), int(hc[1] + dy_)), fill=GOLD_BRIGHT if dx_ < 0 else CRIMSON_HIGH)
    cell.alpha_composite(fx)
    # crimson-gold motes pulled off the bell
    draw_embers(cell, hc[0], hc[1] + 2, 12, 5 if 1 <= f <= 5 else 2, phase, [GOLD_BRIGHT, CRIMSON_HIGH, GOLD_MID, EMBER_BRIGHT], top=1, seed=61)
    return cell


def _bk_stagger(f):
    table = [
        # crouch, lean, helm_tilt, vent, head_dy, gy
        (13, 4, 8.0, 0.42, 1.0, 48.0),
        (17, 6, 17.0, 0.28, 2.0, 48.5),
        (15, 3, 5.0, 0.36, 1.5, 48.5),
        (13, 2, 2.0, 0.5, 0.5, 48.0),
    ]
    crouch, lean, tilt, vent, head_dy, gy = table[f]
    phase = f * TAU / 4.0
    grip = (BK_CX + 7, gy)
    cell = _bk_new_cell(shadow_x=31, shadow_rx=19)
    body = new_layer(BK_W, BK_H)
    info = _bk_draw_figure(body, lean=lean, crouch=crouch, hammer_angle=28 + f * 1.5, grip=grip,
                           vent=vent, helm_tilt=tilt, head_dy=head_dy, cracks=0.55 + 0.15 * f,
                           hammer_crack=0.5, rune=0.25, cloak_sway=-2.0,
                           back_hand=(BK_CX - 11, BK_GROUND - 2), back_bend=-6.0,
                           foot_back=(BK_CX - 10, BK_GROUND), foot_front=(BK_CX + 8, BK_GROUND),
                           arm_bend=5.0)
    cell.alpha_composite(add_outline(body))
    ex, ey = info["eye"]
    draw_glow(cell, ex, ey, 7, (255, 150, 44), 34)
    # sparks flying off the cracked helm
    hx, hy = info["helm_top"]
    spark_cols = [GOLD_BRIGHT, EMBER_BRIGHT, GOLD_WHITE, EMBER_MID]
    draw_sparks(cell, hx, hy - 2, 12 + f, 7 + (f % 2), phase + 0.5, cols=spark_cols, seed=70 + f)
    fx = new_layer(BK_W, BK_H)
    fd = ImageDraw.Draw(fx)
    draw_star(fd, hx + (4 if f % 2 == 0 else -3), hy - 4, 3 + (f % 2), core=GOLD_WHITE, arm=GOLD_BRIGHT, tip=EMBER_MID)
    if f in (1, 2):
        draw_star(fd, hx - 7, hy + 3, 2, core=GOLD_WHITE, arm=EMBER_BRIGHT, tip=EMBER_MID)
        for dx_, dy_ in [(7, 4), (-4, -7), (9, -2)]:
            fd.point((int(hx + dx_), int(hy + dy_)), fill=EMBER_BRIGHT)
    cell.alpha_composite(fx)
    draw_glow(cell, hx, hy - 2, 12, (255, 200, 90), 42)
    return cell


def _bk_shard(d, cx, cy, w, h, ang, col, hi, lo):
    s = 0.5
    pts = [(-w * s, -h * 0.35), (w * 0.15, -h * s), (w * s, -h * 0.1), (w * 0.35, h * s), (-w * s, h * 0.3)]
    rpoly(d, cx, cy, ang, pts, col)
    p1 = P(cx, cy, ang, -w * s * 0.6, -h * 0.2)
    p2 = P(cx, cy, ang, w * 0.05, -h * s * 0.55)
    d.line([p1, p2], fill=hi)
    p3 = P(cx, cy, ang, w * s * 0.6, h * 0.2)
    d.point((int(round(p3[0])), int(round(p3[1]))), fill=lo)


def _bk_ash_pile(d, cx, cy, rx, ry, rng, glow=1):
    d.ellipse((cx - rx, cy - ry, cx + rx, cy + ry), fill=STONE_DARK)
    d.ellipse((cx - rx + 1, cy - ry - 1, cx + rx - 1, cy + ry - 1), fill=BONE_DARK)
    d.ellipse((cx - rx * 0.65, cy - ry - 1.5, cx + rx * 0.35, cy + ry * 0.3), fill=BONE_MID)
    if rx >= 6:
        d.ellipse((cx - rx * 0.3, cy - ry - 1.5, cx + rx * 0.15, cy + ry * 0.0), fill=BONE_LIGHT)
    for _ in range(int(rx * 2.2)):
        tx = cx + rng.uniform(-rx * 0.85, rx * 0.85)
        ty = cy + rng.uniform(-ry * 0.7, ry * 0.7)
        cur = d._image.getpixel((int(tx), int(ty))) if False else None
    if glow:
        for gx, gy, c in [(cx - 2, cy, GOLD_MID), (cx + 2, cy + 1, EMBER_BRIGHT), (cx, cy - 1, GOLD_BRIGHT),
                          (cx + 4, cy, EMBER_MID), (cx - 4, cy + 1, GOLD_MID)]:
            d.point((int(gx), int(gy)), fill=c)


def _bk_death(f):
    rng = random.Random(800 + f)
    cell = _bk_new_cell(shadow_x=31, shadow_rx=18)
    if f <= 2:
        table = [
            # crouch, lean, tilt, vent, ham_angle, gy, cracks, ham_crack, head_dy
            (2, -2, -5.0, 0.62, -34, 39.0, 0.55, 0.4, 0.0),
            (8, 1, 8.0, 0.38, 12, 44.0, 0.85, 0.7, 1.0),
            (15, 4, 17.0, 0.18, 38, 44.0, 1.0, 1.0, 2.0),
        ]
        crouch, lean, tilt, vent, angle, gy, cracks, hcrack, head_dy = table[f]
        phase = f * 0.8
        grip = (BK_CX + 8, gy)
        body = new_layer(BK_W, BK_H)
        info = _bk_draw_figure(body, lean=lean, crouch=crouch, hammer_angle=angle, grip=grip,
                               vent=vent, helm_tilt=tilt, head_dy=head_dy, cracks=cracks,
                               hammer_crack=hcrack, rune=0.3, cloak_sway=-2.0,
                               back_hand=(BK_CX - 12, 54 + f * 2), back_bend=-5.0,
                               foot_back=(BK_CX - 9, BK_GROUND), foot_front=(BK_CX + 7, BK_GROUND))
        cell.alpha_composite(add_outline(body))
        ex, ey = info["eye"]
        draw_glow(cell, ex, ey, 7, (255, 150, 44), max(0, 46 - 14 * f))
        hc = info["center"]
        draw_glow(cell, hc[0], hc[1], 11 + 4 * f, (255, 200, 90), 50 + 18 * f)
        # golden fissures breaking through armor
        fx = new_layer(BK_W, BK_H)
        fd = ImageDraw.Draw(fx)
        sy_ = info["sh_y"]
        for i, (dx_, dy_, ln) in enumerate([(-4, 6, 7), (4, 9, 6), (-1, 13, 5), (6, 4, 4)]):
            if i <= f + 1:
                x0 = BK_CX + dx_ + lean
                y0 = sy_ + dy_
                fd.line([(x0, y0), (x0 + 2, y0 + 2), (x0, y0 + 4), (x0 + 2, y0 + ln - 2)],
                        fill=GOLD_BRIGHT if i % 2 == 0 else EMBER_BRIGHT)
                fd.point((x0 - 1, y0 + 1), fill=GOLD_WHITE)
        if f == 2:
            draw_star(fd, hc[0], hc[1], 5, core=GOLD_WHITE, arm=GOLD_BRIGHT, tip=EMBER_BRIGHT)
            draw_star(fd, info["helm"][0], info["helm"][1] - 2, 4, core=GOLD_WHITE, arm=GOLD_BRIGHT, tip=GOLD_MID)
        elif f == 1:
            draw_star(fd, hc[0], hc[1], 3, core=GOLD_WHITE, arm=GOLD_BRIGHT, tip=GOLD_MID)
        cell.alpha_composite(fx)
        draw_embers(cell, BK_CX + 2, 64, 14, 6 + 2 * f, phase, [GOLD_BRIGHT, GOLD_MID, GOLD_WHITE, BONE_LIGHT], top=6, seed=81)
        draw_sparks(cell, BK_CX + 2, sy_ + 8, 14, 5 + f, phase, cols=(GOLD_BRIGHT, EMBER_BRIGHT, GOLD_WHITE), seed=82 + f)
        return cell

    # f = 3..7 : armor shatters and crumbles into a golden ash heap
    stage = f - 3  # 0..4
    body = new_layer(BK_W, BK_H)
    d = ImageDraw.Draw(body)

    # scattering armor shards (large & numerous at f3, sparse & small by f6)
    if stage <= 2:
        shard_layouts = [
            # stage 0 (f3): pieces flying apart
            [(20, 46, 11, 10, -25, BRONZE_MID, GOLD_MID, BRONZE_DARK),
             (39, 44, 10, 9, 30, IRON_MID, IRON_LIGHT, IRON_DARK),
             (28, 33, 12, 11, 15, BRONZE_MID, GOLD_BRIGHT, BRONZE_DARK),
             (15, 60, 9, 8, -50, IRON_MID, IRON_LIGHT, IRON_DARK),
             (42, 60, 9, 8, 45, IRON_DARK, IRON_MID, OUTLINE),
             (29, 54, 10, 9, 70, IRON_MID, IRON_LIGHT, IRON_DARK),
             (46, 36, 8, 7, -35, BRONZE_MID, GOLD_MID, BRONZE_DARK)],
            # stage 1 (f4): falling toward the ground
            [(17, 58, 9, 8, 40, BRONZE_MID, GOLD_MID, BRONZE_DARK),
             (40, 57, 9, 8, -35, IRON_MID, IRON_LIGHT, IRON_DARK),
             (27, 52, 10, 9, 65, BRONZE_MID, GOLD_MID, BRONZE_DARK),
             (35, 50, 8, 8, -60, IRON_DARK, IRON_MID, OUTLINE),
             (23, 66, 8, 6, 15, IRON_MID, IRON_LIGHT, IRON_DARK),
             (42, 66, 7, 6, -20, BRONZE_DARK, BRONZE_MID, OUTLINE)],
            # stage 2 (f5): broken on the ground
            [(18, 68, 7, 5, 20, BRONZE_MID, GOLD_MID, BRONZE_DARK),
             (39, 69, 7, 5, -25, IRON_MID, IRON_LIGHT, IRON_DARK),
             (27, 66, 8, 6, 55, IRON_DARK, IRON_MID, OUTLINE),
             (33, 71, 6, 4, -10, BRONZE_DARK, BRONZE_MID, OUTLINE),
             (23, 72, 6, 4, 80, IRON_MID, IRON_LIGHT, IRON_DARK)],
        ]
        for cx_, cy_, w_, h_, ang_, col, hi, lo in shard_layouts[stage]:
            _bk_shard(d, cx_ + rng.randint(-1, 1), cy_ + rng.randint(-1, 1), w_, h_, ang_, col, hi, lo)
        # the cracked helm itself tumbles away
        if stage == 0:
            _bk_helm(d, 24, 30, tilt=-38, vent=0.2, cracks=1.0)
        elif stage == 1:
            _bk_helm(d, 37, 55, tilt=68, vent=0.0, cracks=1.0)
        else:
            _bk_helm(d, 31, 59, tilt=100, vent=0.0, cracks=1.0)
    elif stage == 3:
        for cx_, cy_, w_, h_, ang_, col, hi, lo in [
            (21, 70, 5, 4, 30, BRONZE_DARK, BRONZE_MID, OUTLINE),
            (36, 70, 5, 4, -20, IRON_DARK, IRON_MID, OUTLINE),
            (29, 68, 4, 3, 60, BRONZE_DARK, BRONZE_MID, OUTLINE),
        ]:
            _bk_shard(d, cx_, cy_, w_, h_, ang_, col, hi, lo)

    # growing / settling golden ash mound
    pile_rx = [14, 15, 15, 13, 11][stage]
    pile_ry = [5, 6, 6, 5, 4][stage]
    pile_cy = 71
    _bk_ash_pile(d, 29, pile_cy, pile_rx, pile_ry, rng, glow=1)
    # ash texture dots
    for _ in range(14):
        ax = 29 + rng.randint(-pile_rx + 2, pile_rx - 2)
        ay = pile_cy + rng.randint(-pile_ry + 1, pile_ry - 1)
        d.point((ax, ay), fill=rng.choice([BONE_LIGHT, GOLD_MID, STONE_MID, BONE_DARK, EMBER_MID]))
    cell.alpha_composite(add_outline(body))

    # glowing heart of the ash + rising golden ash motes
    heart_y = 69 - stage * 1.0
    draw_glow(cell, 29, heart_y, max(5, 16 - 2 * stage), (255, 205, 100), max(28, 80 - 10 * stage))
    fx = new_layer(BK_W, BK_H)
    fd = ImageDraw.Draw(fx)
    draw_star(fd, 29, heart_y, max(2, 5 - stage), core=GOLD_WHITE, arm=GOLD_BRIGHT, tip=GOLD_MID)
    if stage <= 1:
        # burst rays from the shattering core
        for ang_deg in range(0, 360, 45):
            a = math.radians(ang_deg + stage * 22)
            for k in range(6, 9):
                rx_ = int(round(29 + math.cos(a) * k * 1.1))
                ry_ = int(round(56 + math.sin(a) * k))
                fd.point((rx_, ry_), fill=GOLD_BRIGHT if k < 8 else EMBER_MID)
        draw_star(fd, 29, 52, 4, core=GOLD_WHITE, arm=GOLD_BRIGHT, tip=EMBER_BRIGHT)
    elif stage == 2:
        draw_star(fd, 24, 62, 2, core=GOLD_WHITE, arm=GOLD_BRIGHT, tip=GOLD_MID)
        draw_star(fd, 37, 60, 2, core=GOLD_WHITE, arm=GOLD_BRIGHT, tip=GOLD_MID)
    cell.alpha_composite(fx)
    phase = 0.7 + stage * 1.1
    n_motes = [11, 12, 10, 8, 6][stage]
    draw_embers(cell, 29, 68, 14, n_motes, phase, [GOLD_BRIGHT, GOLD_MID, GOLD_WHITE, BONE_LIGHT, EMBER_BRIGHT],
                top=4 + (4 if stage >= 3 else 0), seed=90 + stage)
    if stage >= 3:
        # faint lingering souls-sparkle over the ash
        fx2 = ImageDraw.Draw(cell, "RGBA")
        draw_star(fx2, 24 + stage, 58 - stage * 2, 2, core=GOLD_WHITE, arm=GOLD_BRIGHT, tip=GOLD_MID)
    return cell


def build_bell_keeper():
    sheet = new_sheet(BK_W, BK_H, 8, 7)
    rows = [
        (0, 6, _bk_idle),
        (1, 6, _bk_walk),
        (2, 8, _bk_slam),
        (3, 8, _bk_sweep),
        (4, 8, _bk_belltoll),
        (5, 4, _bk_stagger),
        (6, 8, _bk_death),
    ]
    for row, count, fn in rows:
        for f in range(count):
            cell = fn(f)
            sheet.alpha_composite(cell, (f * BK_W, row * BK_H))
    return sheet


# ===========================================================================
# BOSS 2: VAELOR, THE CINDER ABBOT  (768 x 864 -> 8 cols x 9 rows of 96 x 96)
# ===========================================================================

VW = VH = 96
VCX = 42
VGROUND = 88


def acol(c, a):
    return (c[0], c[1], c[2], a)


def _v_arm(d, sx, sy, hx, hy, bend=5.0, front=True, hand=True):
    mx, my = (sx + hx) / 2.0, (sy + hy) / 2.0
    vx, vy = hx - sx, hy - sy
    L = math.hypot(vx, vy) or 1.0
    nx, ny = -vy / L, vx / L
    ex, ey = mx + nx * bend, my + ny * bend
    if front:
        base, hi, shade = CLOTH_DARK, CLOTH_MID, BLOOD_DEEP
    else:
        base, hi, shade = CLOTH_DARK, CLOTH_MID, OUTLINE
    # upper sleeve
    limb(d, sx, sy, ex, ey, 8, base, hi=hi, shade=shade)
    # hanging tattered sleeve drape below elbow / forearm
    drape = [(ex - 3, ey + 2), (ex - 4, ey + 9), (ex - 1, ey + 7), (ex + 1, ey + 11),
             (ex + 4, ey + 7), (ex + 5, ey + 2)]
    d.polygon(drape, fill=CLOTH_DARK)
    d.line([(ex - 2, ey + 3), (ex - 3, ey + 8)], fill=CLOTH_MID)
    d.point((int(ex + 1), int(ey + 8)), fill=CLOTH_MID)
    # forearm sleeve
    limb(d, ex, ey, hx, hy, 7, base, hi=hi, shade=shade)
    # crimson cuff trimmed with bronze + gold thread
    bx0, by0 = ex + (hx - ex) * 0.62, ey + (hy - ey) * 0.62
    limb(d, bx0, by0, hx, hy, 8, CRIMSON_DARK, hi=CRIMSON_MID, shade=BLOOD_DEEP)
    cbx, cby = ex + (hx - ex) * 0.62, ey + (hy - ey) * 0.62
    d.point((int(cbx), int(cby - 3)), fill=BRONZE_MID)
    d.point((int(cbx + 1), int(cby - 2)), fill=GOLD_MID)
    if hand:
        if front:
            d.ellipse((hx - 2.8, hy - 2.8, hx + 2.8, hy + 2.8), fill=BONE_DARK)
            d.ellipse((hx - 2.0, hy - 2.0, hx + 1.8, hy + 1.6), fill=BONE_MID)
            d.point((int(hx - 1), int(hy - 1)), fill=BONE_LIGHT)
            # long skeletal fingers curling down around the grip
            for k in (-2.0, 0.0, 2.0):
                d.line((hx + k * 0.5, hy + 1.0, hx + k, hy + 4.6), fill=BONE_MID)
                d.point((int(round(hx + k)), int(round(hy + 4.6))), fill=BONE_LIGHT)
            d.point((int(hx + 1.5), int(hy + 2.5)), fill=BONE_LIGHT)
        else:
            d.ellipse((hx - 2.6, hy - 2.6, hx + 2.6, hy + 2.6), fill=BONE_DARK)
            d.ellipse((hx - 1.8, hy - 1.8, hx + 1.8, hy + 1.8), fill=BONE_MID)
            for k in (-2.0, 0.0, 2.0):
                d.line((hx + k * 0.6, hy + 1.0, hx + k * 1.2, hy + 5.5), fill=BONE_MID)
                d.point((int(round(hx + k * 1.2)), int(round(hy + 5.5))), fill=BONE_LIGHT)
    return ex, ey


def _v_robe(d, base_x, top_y, hem_y, lean, sway, trail, drop, erode=0.0, ember_hem=0.0):
    bx = base_x + lean * 0.6 + 1.0
    hx_ = base_x + trail
    hy_ = hem_y - erode
    pool = drop * 0.75
    s = sway
    pts = [
        (bx - 10, top_y + 2),
        (base_x - 8, top_y + 11),
        (base_x - 5, top_y + 17),
        (base_x - 9 - pool * 0.55, top_y + 26),
        (hx_ - 17 - pool - s * 0.7, hy_ - 5),
        (hx_ - 18 - pool - s, hy_ + 1),
        (hx_ - 14 - pool * 0.7 - s * 0.8, hy_ - 2),
        (hx_ - 11 - pool * 0.5 - s * 0.6, hy_ + 3),
        (hx_ - 7 - s * 0.5, hy_ - 3),
        (hx_ - 3 - s * 0.3, hy_ + 2),
        (hx_ + 1, hy_ - 2),
        (hx_ + 5 + s * 0.3, hy_ + 3),
        (hx_ + 9 + s * 0.4, hy_ - 3),
        (hx_ + 13 + pool * 0.5 + s * 0.6, hy_ + 2),
        (hx_ + 15 + pool * 0.7 + s * 0.7, hy_ - 3),
        (hx_ + 18 + pool + s, hy_ + 1),
        (hx_ + 16 + pool + s * 0.8, hy_ - 6),
        (base_x + 9 + pool * 0.4, top_y + 26),
        (base_x + 7, top_y + 17),
        (base_x + 9, top_y + 10),
        (bx + 10, top_y + 2),
    ]
    d.polygon(pts, fill=CLOTH_DARK)
    # lit left plane of the robe
    lit = [
        (bx - 8.4, top_y + 4),
        (base_x - 7, top_y + 12),
        (base_x - 4, top_y + 18),
        (base_x - 8 - pool * 0.5, top_y + 26),
        (hx_ - 15 - pool * 0.8 - s * 0.6, hy_ - 5),
        (hx_ - 11 - pool * 0.5 - s * 0.4, hy_ - 1),
        (hx_ - 5 - s * 0.2, hy_ - 2),
        (hx_ - 2, hy_ - 8),
        (base_x - 2, top_y + 24),
        (base_x - 3, top_y + 12),
    ]
    d.polygon(lit, fill=CLOTH_MID)
    # subtle fold shading + highlights
    d.line([(base_x - 4, top_y + 13), (base_x - 6 - pool * 0.3, top_y + 24), (hx_ - 12 - pool * 0.6 - s * 0.4, hy_ - 5)], fill=CLOTH_LIGHT, width=1)
    d.line([(base_x - 1, top_y + 17), (hx_ - 6 - s * 0.2, hy_ - 3)], fill=CLOTH_LIGHT, width=1)
    d.line([(base_x - 6.5, top_y + 21), (hx_ - 14 - pool * 0.6 - s * 0.7, hy_ - 2)], fill=CLOTH_DARK, width=1)
    d.line([(base_x + 4, top_y + 15), (base_x + 5, top_y + 23), (hx_ + 6 + s * 0.2, hy_ - 2)], fill=OUTLINE, width=1)
    d.line([(base_x + 7, top_y + 16), (hx_ + 12 + pool * 0.4 + s * 0.4, hy_ - 3)], fill=OUTLINE, width=1)
    d.line([(base_x + 2, top_y + 22), (hx_ + 2, hy_ - 1)], fill=(24, 20, 32, 255), width=1)
    d.line([(base_x - 6, top_y + 23), (base_x - 7 - pool * 0.3, top_y + 27), (hx_ - 15 - pool * 0.8 - s * 0.5, hy_ - 7)], fill=CLOTH_MID, width=1)
    # ragged outer highlight along left hem
    d.line([(hx_ - 16 - pool - s * 0.75, hy_ - 4), (hx_ - 17 - pool - s, hy_)], fill=CLOTH_MID, width=1)
    # crimson front stole with gold rune stitches
    st_top = (bx + 1, top_y + 9)
    st_top2 = (bx + 6, top_y + 9)
    st_mid = (base_x + 7, top_y + 22)
    st_mid2 = (base_x + 1.5, top_y + 22)
    st_bot = (hx_ + 6, hy_ - 2)
    st_bot2 = (hx_ + 1, hy_ + 2)
    d.polygon([st_top, st_top2, st_mid, st_bot, st_bot2, st_mid2], fill=CRIMSON_DARK)
    d.line([st_top, st_mid, st_bot], fill=CRIMSON_MID, width=1)
    d.line([(st_top2[0] - 1.5, st_top2[1] + 2), (st_mid[0] - 1.5, st_mid[1]), (st_bot[0] - 1.5, st_bot[1] - 1)], fill=BLOOD_DEEP, width=1)
    # gold chevron runes down the stole
    for t in (0.30, 0.52, 0.74, 0.9):
        x_c = (1 - t) ** 2 * (st_top[0] + 2.5) + 2 * (1 - t) * t * (st_mid2[0] + 2.2) + t * t * (st_bot2[0] + 2.2)
        y_c = (1 - t) ** 2 * (st_top[1] + 1) + 2 * (1 - t) * t * (st_mid2[1] + 1) + t * t * (st_bot2[1] + 0)
        ix, iy = int(round(x_c)), int(round(y_c))
        band = BRONZE_MID if t < 0.85 else BRONZE_DARK
        d.point((ix, iy), fill=GOLD_MID)
        d.point((ix - 1, iy), fill=band)
        d.point((ix + 1, iy), fill=band)
        d.point((ix, iy - 1), fill=GOLD_MID if t < 0.6 else band)
        d.point((ix, iy + 1), fill=BRONZE_DARK)
    # ash-stained hem & tiny ember sparks beneath the tatters
    rng = random.Random(1500 + int(base_x))
    n_stain = 16 if erode < 1 else 8
    for _ in range(n_stain):
        tx = hx_ + rng.uniform(-15 - pool, 15 + pool)
        ty = hy_ + rng.uniform(-3.5, 2.5)
        if d._image if False else None:
            pass
        col = rng.choice([BONE_DARK, STONE_DARK, STONE_MID, BONE_DARK, CLOTH_MID])
        d.point((int(tx), int(ty)), fill=col)
    if erode > 0.5 or ember_hem > 0.1:
        n_e = 12 if erode > 0.5 else int(6 * ember_hem)
        for _ in range(n_e):
            tx = int(round(hx_ + rng.uniform(-14 - pool, 14 + pool)))
            ty = int(round(hy_ + rng.uniform(-2.5, 2.5)))
            d.point((tx, ty), fill=rng.choice([EMBER_MID, EMBER_BRIGHT, GOLD_MID, EMBER_DARK, EMBER_BRIGHT]))
            if rng.random() < 0.5:
                d.point((tx + 1, ty), fill=EMBER_DARK)


def _v_miter(d, mx, my, tilt=0.0, burning=0.0, cracks=0.7, vent=1.0):
    def MP(lx, ly):
        return P(mx, my, tilt, lx, ly)

    def MH(pts, fill):
        d.polygon([MP(x, y) for x, y in pts], fill=fill)

    def ML(x0, y0, x1, y1, fill, width=1):
        d.line([MP(x0, y0), MP(x1, y1)], fill=fill, width=width)

    # tall charred miter crown (base sits above the brow)
    MH([(-7.6, -6.5), (-8.6, -9), (-7.1, -12), (-6.3, -18), (-4.3, -24), (-1.7, -28.5),
        (0.4, -30.6), (2.0, -27.6), (3.6, -22), (5.2, -17), (7.2, -12), (8.1, -9), (7.6, -6.5)], CLOTH_DARK)
    # charred left lit panel
    MH([(-7.2, -7.5), (-7.8, -9.5), (-6.5, -12), (-5.8, -18), (-4.0, -23.5), (-1.5, -27.5), (-0.4, -29),
        (-0.9, -24), (-2.4, -18.5), (-3.6, -12.5), (-4.4, -7.5)], HOLLOW_DARK)
    MH([(-6.6, -9), (-6.1, -12.5), (-5.3, -17.5), (-3.8, -22.5), (-2.3, -25.8), (-3.0, -21), (-4.2, -15.5), (-5.2, -11)], STONE_DEEP)
    ML(-6.8, -10, -6.0, -16.5, CLOTH_MID, 1)
    # charred side fins of the miter
    MH([(-7.4, -12.5), (-10.6, -16.5), (-8.5, -18.4), (-6.0, -17)], CLOTH_DARK)
    MH([(7.0, -12.5), (9.8, -16.5), (8.1, -18.2), (5.8, -17.0)], CLOTH_DARK)
    ML(-8.0, -15.5, -9.8, -16.8, CLOTH_MID, 1)
    ML(7.6, -15.5, 9.2, -16.8, BLOOD_DEEP, 1)
    # crown split tip & center iron strip
    ML(1.2, -28.5, 2.2, -10, BRONZE_DARK, 2)
    ML(1.0, -26.5, 0.6, -20, BRONZE_MID, 1)
    ML(-1.0, -19, -3.2, -12.5, OUTLINE, 1)
    ML(2.4, -22, 4.0, -16.5, OUTLINE, 1)
    # charred edges and glowing cracks
    ML(-4.0, -24, -2.0, -21.5, OUTLINE, 1)
    ML(-2.0, -21.5, -2.8, -18, OUTLINE, 1)
    ML(0.8, -24.5, 2.0, -22.5, EMBER_DARK, 1)
    ML(2.0, -22.5, 2.8, -19, OUTLINE, 1)
    ML(-1.4, -16.5, -0.2, -14, OUTLINE, 1)
    ML(5.4, -14.5, 5.8, -11.5, OUTLINE, 1)
    if cracks > 0.2:
        ML(0.8, -23.6, 1.8, -22.0, EMBER_MID, 1)
        ML(-2.0, -21.2, -2.5, -19.2, EMBER_BRIGHT, 1)
        p = MP(0.7, -27.2)
        d.point((int(round(p[0])), int(round(p[1]))), fill=EMBER_BRIGHT)
        ML(-4.6, -19, -5.2, -16.5, EMBER_DARK, 1)
        ML(4.2, -19.5, 4.8, -17.0, EMBER_DARK, 1)
    if burning > 0.1:
        # molten glowing seams across the crown
        ML(-6.2, -15.5, -5.5, -12.2, EMBER_MID, 1)
        ML(-3.5, -23, -2.7, -19.5, EMBER_BRIGHT, 1)
        ML(3.2, -20, 4.2, -16.2, EMBER_MID, 1)
        ML(0.4, -14.5, 0.8, -11, EMBER_BRIGHT, 1)
        p = MP(0.4, -29.6)
        d.point((int(round(p[0])), int(round(p[1]))), fill=EMBER_CORE if burning > 0.6 else EMBER_BRIGHT)
        p2 = MP(-2.8, -18.5)
        d.point((int(round(p2[0])), int(round(p2[1]))), fill=GOLD_WHITE if burning > 0.6 else EMBER_BRIGHT)
    # bronze-gold base band with ember gem
    MH([(-8.3, -10.3), (8.3, -10.3), (8.3, -5.7), (-8.3, -5.7)], CLOTH_DARK)
    ML(-8, -9.9, 8, -9.9, GOLD_MID, 1)
    ML(-7.6, -9.0, 6.6, -9.0, BRONZE_DARK, 1)
    ML(-8, -6.2, 8, -6.2, BRONZE_DARK, 1)
    ML(-7.8, -7.1, 6.8, -7.1, BRONZE_MID, 1)
    for ribx in (-5.2, -2.4, 4.6):
        ML(ribx, -9.4, ribx, -6.4, BRONZE_MID, 1)
    gem = MP(1.4, -8.1)
    gx_, gy_ = int(round(gem[0])), int(round(gem[1]))
    d.rectangle((gx_ - 1, gy_ - 1, gx_ + 1, gy_ + 1), fill=BRONZE_DARK)
    d.point((gx_, gy_), fill=EMBER_BRIGHT if vent > 0.3 else EMBER_DARK)
    d.point((gx_ - 1, gy_ - 1), fill=GOLD_BRIGHT)
    for rx_ in (-6.6, -3.8, 5.8, 7.0):
        p = MP(rx_, -8.0)
        d.point((int(round(p[0])), int(round(p[1]))), fill=GOLD_MID)
    return MP(0.2, -30.0)


def _v_head(d, hx, hy, draw_crown=True, crown_tilt=0.0, burning=0.0, cracks=0.7, vent=1.0):
    # tattered cowl framing the gaunt face
    d.ellipse((hx - 7.5, hy - 8, hx + 7.5, hy + 6), fill=CLOTH_DARK)
    d.ellipse((hx - 6.5, hy - 7.5, hx + 6.5, hy + 4.5), fill=CLOTH_MID)
    d.polygon([(hx - 6, hy - 2), (hx - 8, hy + 8), (hx - 4, hy + 6), (hx - 2.5, hy + 9), (hx - 1, hy + 5)], fill=CLOTH_DARK)
    d.polygon([(hx + 6, hy - 2), (hx + 8, hy + 7), (hx + 4.5, hy + 5), (hx + 3, hy + 8), (hx + 1.5, hy + 5)], fill=CLOTH_DARK)
    d.line([(hx - 6, hy - 6), (hx - 3, hy - 7.5), (hx + 1, hy - 7.5)], fill=CLOTH_LIGHT)
    d.ellipse((hx - 5.2, hy - 5.2, hx + 5.2, hy + 5.6), fill=CLOTH_DARK)
    # gaunt skull-like face
    face = [(hx - 4.2, hy - 4.5), (hx - 2.2, hy - 6.0), (hx + 2.2, hy - 6.0), (hx + 4.6, hy - 3.6),
            (hx + 4.0, hy + 0.8), (hx + 2.6, hy + 4.2), (hx + 0.5, hy + 6.6), (hx - 1.6, hy + 5.0), (hx - 3.6, hy + 1.8)]
    d.polygon(face, fill=BONE_DARK)
    lit = [(hx - 3.2, hy - 4.2), (hx - 1.6, hy - 5.4), (hx + 2.0, hy - 5.2), (hx + 3.6, hy - 3.2),
           (hx + 3.0, hy + 0.4), (hx + 1.6, hy + 3.2), (hx + 0.2, hy + 4.8), (hx - 1.5, hy + 2.4), (hx - 2.9, hy + 0.2)]
    d.polygon(lit, fill=BONE_MID)
    # brow ridge, cheekbone & jaw shading
    d.line([(hx - 2.2, hy - 4.6), (hx + 2.2, hy - 4.2)], fill=BONE_LIGHT)
    d.point((int(hx + 2), int(hy - 3)), fill=BONE_LIGHT)
    d.line([(hx - 2.6, hy + 0.6), (hx - 1.4, hy + 1.8)], fill=BONE_LIGHT)
    d.point((int(hx + 0.4), int(hy + 1.6)), fill=BONE_LIGHT)
    d.line([(hx + 2.0, hy + 1.0), (hx + 1.6, hy + 3.2)], fill=HOLLOW_MID)
    d.point((int(hx - 1), int(hy + 3)), fill=HOLLOW_DARK)
    d.line([(hx - 0.4, hy + 1.0), (hx + 0.6, hy + 0.4)], fill=BONE_LIGHT)
    # hollow eye sockets
    d.rectangle((int(hx - 2.8), int(hy - 2.8), int(hx - 0.2), int(hy - 0.8)), fill=OUTLINE)
    d.rectangle((int(hx + 1.2), int(hy - 2.8), int(hx + 3.8), int(hy - 0.6)), fill=OUTLINE)
    if vent > 0.12:
        ce = EMBER_BRIGHT if vent > 0.45 else EMBER_MID
        cc = GOLD_WHITE if vent > 0.85 else EMBER_CORE
        d.rectangle((int(hx - 1.8), int(hy - 1.9), int(hx - 0.2), int(hy - 0.8)), fill=ce)
        d.rectangle((int(hx + 1.8), int(hy - 1.9), int(hx + 3.2), int(hy - 0.6)), fill=ce)
        d.point((int(hx - 0.8), int(hy - 1.4)), fill=cc)
        d.point((int(hx + 2.4), int(hy - 1.4)), fill=cc)
        # ember tear track down the cheek
        if vent > 0.55:
            d.point((int(hx - 1), int(hy + 0.2)), fill=EMBER_DARK)
    # nose ridge and grim lipless mouth
    d.line([(hx + 1.2, hy - 1.4), (hx + 1.0, hy + 1.2)], fill=BONE_LIGHT)
    d.line([(hx - 1.6, hy + 3.3), (hx + 2.0, hy + 3.1)], fill=OUTLINE)
    d.point((int(hx - 0.5), int(hy + 3.7)), fill=BONE_LIGHT)
    d.point((int(hx + 1.0), int(hy + 3.8)), fill=BONE_LIGHT)
    d.point((int(hx + 0.2), int(hy + 4.6)), fill=HOLLOW_DARK)
    # long ragged beard / chin wisp
    d.polygon([(hx - 1.2, hy + 5.4), (hx + 2.2, hy + 5.2), (hx + 0.8, hy + 11.5), (hx - 0.4, hy + 8.4)], fill=CLOTH_MID)
    d.line([(hx + 0.6, hy + 6.4), (hx + 0.6, hy + 10.2)], fill=CLOTH_LIGHT)
    d.point((int(hx - 1), int(hy + 7.5)), fill=CLOTH_DARK)
    tip = None
    if draw_crown:
        tip = _v_miter(d, hx, hy, tilt=crown_tilt, burning=burning, cracks=cracks, vent=vent)
    return {"eye": (hx + 2.4, hy - 1.2), "eye_l": (hx - 1.0, hy - 1.2), "crown_tip": tip}


def _v_sword(d, gx, gy, angle, phase, flame=1.0, censer_sway=0.0):
    def L(x, y):
        return P(gx, gy, angle, x, y)

    def H(pts, fill):
        rpoly(d, gx, gy, angle, pts, fill)

    def HL(x0, y0, x1, y1, fill, width=1):
        rline(d, gx, gy, angle, x0, y0, x1, y1, fill, width)

    # roaring flames licking both edges of the blade
    if flame > 0.05:
        for side in (-1, 1):
            for i, sx_ in enumerate((13.0, 18.0, 23.0, 28.0, 33.0, 37.5)):
                ph = phase + i * 1.37 + (0.0 if side < 0 else 1.9)
                fb = flame * (0.78 + 0.22 * math.sin(ph))
                tipx = sx_ + 1.8 + math.sin(ph + 0.8) * 2.0
                hgt = (5.5 + 2.6 * (i / 5.0)) * fb + 1.3 * math.sin(ph * 1.7)
                hgt = max(2.5, hgt)
                bh = 2.6
                H([(sx_ - bh, side * 2.4), (sx_ - bh * 0.4, side * 2.2),
                   (sx_ + 0.2 + math.sin(ph) * 1.2, side * (2.4 + hgt * 0.58)),
                   (tipx, side * (2.4 + hgt)),
                   (sx_ + bh * 0.75 + math.sin(ph + 0.5) * 0.6, side * (2.4 + hgt * 0.45)),
                   (sx_ + bh, side * 2.4)], EMBER_MID)
                H([(sx_ - bh * 0.55, side * 2.2), (sx_ + 0.1 + math.sin(ph) * 0.7, side * (2.4 + hgt * 0.42)),
                   (sx_ + 0.5 + math.sin(ph + 0.3) * 0.8, side * (2.4 + hgt * 0.70)),
                   (sx_ + bh * 0.5, side * 2.3)], EMBER_BRIGHT)
                if i < 4:
                    H([(sx_ - 1.1, side * 2.0), (sx_ + 0.2, side * (2.4 + hgt * 0.34)), (sx_ + 1.2, side * 2.0)],
                      EMBER_CORE if i < 3 else GOLD_WHITE)
        # flame plume ripping off the blade's point
        tip_ph = phase + 2.2
        tsw = math.sin(tip_ph) * 2.4
        for pts, col in [
            ([(38.0, -3.4), (40.8, -4.2), (45.0 + tsw, 0.0), (40.8, 4.2), (38.0, 3.4)], EMBER_MID),
            ([(39.2, -2.4), (42.2 + tsw * 0.7, 0.0), (39.2, 2.4)], EMBER_BRIGHT),
            ([(40.2, -1.1), (41.8 + tsw * 0.4, 0.0), (40.2, 1.1)], GOLD_WHITE),
        ]:
            H(pts, col)
    # long dark-iron handle with bronze grip rings
    rrect(d, gx, gy, angle, -5.2, -1.6, 8.6, 1.6, IRON_DARK)
    rline(d, gx, gy, angle, -4, -1.0, 8, -1.0, IRON_MID, 1)
    p = L(-6.2, 0)
    d.ellipse((p[0] - 2.2, p[1] - 2.2, p[0] + 2.2, p[1] + 2.2), fill=BRONZE_DARK)
    d.ellipse((p[0] - 1.3, p[1] - 1.3, p[0] + 1.3, p[1] + 1.3), fill=GOLD_MID)
    for wx in (-2.0, 2.5, 6.4):
        rrect(d, gx, gy, angle, wx - 0.7, -1.9, wx + 0.7, 1.9, BRONZE_MID)
        rline(d, gx, gy, angle, wx, -1.5, wx, 1.5, BRONZE_DARK, 1)
    # ornate bronze crossguard with curled tips
    rrect(d, gx, gy, angle, 8.2, -7.6, 10.6, 7.6, BRONZE_DARK)
    rrect(d, gx, gy, angle, 8.6, -6.4, 10.2, 6.4, BRONZE_MID)
    rline(d, gx, gy, angle, 8.9, -6.0, 8.9, 1.0, GOLD_MID, 1)
    rline(d, gx, gy, angle, 8.2, 4.0, 10.6, 4.0, BRONZE_DARK, 1)
    for wy in (-8.4, 8.4):
        q = L(9.4, wy)
        d.point((int(round(q[0])), int(round(q[1]))), fill=GOLD_MID)
        q2 = L(10.4, wy + (1.2 if wy > 0 else -1.2))
        d.point((int(round(q2[0])), int(round(q2[1]))), fill=BRONZE_MID)
    # greatsword blade
    H([(10.4, -3.3), (29.0, -3.1), (37.5, -2.0), (42.0, 0.0), (37.5, 2.0), (29.0, 3.1), (10.4, 3.3)], IRON_DARK)
    H([(10.8, -2.3), (29.0, -2.2), (36.5, -1.3), (40.4, 0.0), (36.5, 1.3), (29.0, 2.2), (10.8, 2.3)], IRON_MID)
    HL(11.8, -1.9, 36.6, -1.15, IRON_LIGHT, 1)
    HL(14, -1.9, 30, -1.8, STEEL_BRIGHT, 1)
    HL(11.8, 1.7, 35.5, 1.1, STONE_DEEP, 1)
    HL(20, 1.5, 36.5, 0.9, IRON_DARK, 1)
    # blazing molten fuller
    if flame > 0.05:
        HL(11.0, 0, 38.0, 0, EMBER_MID, 2)
        seg_cols = (EMBER_BRIGHT, EMBER_CORE, GOLD_WHITE)
        for k, (a, b) in enumerate([(12, 18), (19, 25), (26, 32), (33, 38.5)]):
            pulse = 0.5 + 0.5 * math.sin(phase + k * 1.4)
            c = seg_cols[1 + (1 if pulse > 0.6 else 0)] if k > 0 else seg_cols[0]
            HL(a, 0, b, 0, c if pulse > 0.35 else EMBER_BRIGHT, 1)
        q = L(39.4, 0)
        d.point((int(round(q[0])), int(round(q[1]))), fill=GOLD_WHITE)
        q2 = L(37.6, 0)
        d.point((int(round(q2[0])), int(round(q2[1]))), fill=GOLD_BRIGHT)
    else:
        HL(11.5, 0, 37.5, 0, IRON_DARK, 1)
        HL(12, -0.8, 34, -0.8, IRON_LIGHT, 1)
    # guard gem
    q = L(9.4, 0)
    qx_, qy_ = int(round(q[0])), int(round(q[1]))
    d.rectangle((qx_ - 1, qy_ - 1, qx_ + 1, qy_ + 1), fill=OUTLINE)
    d.point((qx_, qy_), fill=EMBER_BRIGHT if flame > 0.05 else EMBER_DARK)
    # hanging censer bowl (swings vertically from the guard)
    gd = L(9.4, 5.5)
    ccx = gd[0] + censer_sway
    ccy = gd[1] + 8.0
    for k in range(3):
        t = (k + 1) / 4.0
        lx = gd[0] + censer_sway * t
        ly = gd[1] + 7.0 * t
        col = IRON_MID if k % 2 == 0 else GOLD_MID
        ix, iy = int(round(lx)), int(round(ly))
        d.rectangle((ix - 1, iy, ix, iy + 1), fill=col)
        d.point((ix, iy), fill=IRON_LIGHT)
    d.line((gd[0] + censer_sway, gd[1] + 6, ccx, ccy - 2), fill=IRON_MID, width=2)
    cx_, cy_ = ccx, ccy
    # chain loop & bowl
    d.line((cx_ - 2.5, cy_ - 3.2, cx_ - 3.2, cy_ - 1.2), fill=GOLD_MID)
    d.line((cx_ + 2.5, cy_ - 3.2, cx_ + 3.2, cy_ - 1.2), fill=GOLD_MID)
    d.polygon([(cx_ - 5.6, cy_ - 2.0), (cx_ + 5.6, cy_ - 2.0), (cx_ + 4.0, cy_ + 2.0),
               (cx_ + 2.0, cy_ + 4.2), (cx_ - 2.0, cy_ + 4.2), (cx_ - 4.0, cy_ + 2.0)], fill=BRONZE_DARK)
    d.polygon([(cx_ - 4.6, cy_ - 1.1), (cx_ + 1.4, cy_ - 1.1), (cx_ + 1.0, cy_ + 3.0),
               (cx_ - 1.8, cy_ + 3.0), (cx_ - 3.4, cy_ + 1.4)], fill=BRONZE_MID)
    d.polygon([(cx_ + 1.4, cy_ - 1.1), (cx_ + 4.6, cy_ - 1.1), (cx_ + 3.4, cy_ + 1.6), (cx_ + 1.8, cy_ + 3.2)], fill=BRONZE_DARK)
    d.rectangle((int(round(cx_ - 5.6)), int(round(cy_ - 2.5)), int(round(cx_ + 5.6)), int(round(cy_ - 1.4))), fill=GOLD_MID)
    d.point((int(round(cx_ - 4)), int(round(cy_ - 2))), fill=GOLD_BRIGHT)
    d.point((int(round(cx_ + 3)), int(round(cy_ + 1))), fill=EMBER_BRIGHT)
    d.point((int(round(cx_ - 1)), int(round(cy_ + 1))), fill=EMBER_MID)
    d.point((int(round(cx_)), int(round(cy_ + 2))), fill=EMBER_BRIGHT)
    # little censer flame tongues
    if flame > 0.05:
        for fx_, fh_, lag in [(cx_ - 1.5, 5.2, 0.3), (cx_ + 2.0, 4.2, 1.8), (cx_, 6.8, 2.9)]:
            ph2 = phase + lag
            fh2 = fh_ * flame * (0.8 + 0.25 * math.sin(ph2))
            flame_lobe(d, fx_, cy_ - 2.2, 4.2, fh2, math.sin(ph2) * 1.2, (EMBER_MID, EMBER_BRIGHT, GOLD_BRIGHT, GOLD_WHITE), core=False)
    return {"tip": L(40.5, 0), "guard": (gd[0], gd[1]), "mid": L(25.0, 0), "censer": (cx_, cy_ + 1.0),
            "hilt": L(2.0, 0)}


def _v_chains(d, bx, top_y, sway=0.0):
    # heavy iron chain draped in a U across the shoulders / chest
    pts_u = [(bx - 10, top_y + 3), (bx - 4, top_y + 11), (bx + 2.5, top_y + 15 + sway * 0.2),
             (bx + 8, top_y + 8), (bx + 10, top_y + 3)]
    for i in range(len(pts_u) - 1):
        draw_chain_segment(d, pts_u[i], pts_u[i + 1], link=4, thick=2,
                           col=IRON_MID, hi=IRON_LIGHT, shade=IRON_DARK)
    # pendant reliquary hanging from the lowest link
    px_ = bx + 2.5
    py_ = top_y + 15.5 + sway * 0.2
    d.line((px_, py_, px_ + sway * 0.2, py_ + 4), fill=IRON_MID, width=1)
    d.polygon([(px_ - 2.5, py_ + 4), (px_ + 2.5, py_ + 4), (px_ + 1.5, py_ + 8), (px_ - 1.5, py_ + 8)], fill=BRONZE_DARK)
    d.rectangle((int(round(px_ - 1.5)), int(round(py_ + 4)), int(round(px_ + 1.5)), int(round(py_ + 5))), fill=GOLD_MID)
    d.point((int(round(px_)), int(round(py_ + 6))), fill=EMBER_BRIGHT)
    # second chain crossing diagonally from right shoulder to left hip
    pts_d = [(bx + 9, top_y + 3), (bx + 3, top_y + 11), (bx - 4, top_y + 19), (bx - 9 + sway * 0.4, top_y + 26)]
    for i in range(len(pts_d) - 1):
        draw_chain_segment(d, pts_d[i], pts_d[i + 1], link=4, thick=2,
                           col=IRON_MID, hi=IRON_LIGHT, shade=IRON_DARK)
    # small hanging thurible at the chain's end
    tx = bx - 9 + sway * 0.4
    ty = top_y + 26
    d.line((tx, ty, tx + sway * 0.3, ty + 5), fill=BRONZE_MID, width=1)
    hx_, hy_ = tx + sway * 0.3, ty + 7.5
    d.polygon([(hx_ - 3.4, hy_ - 2), (hx_ + 3.4, hy_ - 2), (hx_ + 2.2, hy_ + 2.4), (hx_ - 2.2, hy_ + 2.4)], fill=BRONZE_MID)
    d.line((hx_ - 3.2, hy_ - 2, hx_ + 3.2, hy_ - 2), fill=GOLD_MID)
    d.point((int(round(hx_)), int(round(hy_ + 0.5))), fill=EMBER_BRIGHT)
    d.point((int(round(hx_ + 1)), int(round(hy_ - 1))), fill=BRONZE_DARK)


def _v_draw_figure(body, *, dx=0.0, lift=0.0, drop=0.0, lean=0.0, sway=0.0, trail=0.0,
                   sword_angle=-68.0, grip=None, sword_back=False, sword=True, flame=1.0,
                   flame_phase=0.0, head_dy=0.0, crown_tilt=0.0, burning=0.0, cracks=0.7,
                   vent=1.0, back_hand=None, arm_bend=5.0, back_bend=-5.0, chains_sway=0.0,
                   censer_sway=None, draw_crown=True, draw_chains=True, erode=0.0,
                   ember_hem=0.0, sword_front_arm=True, back_hand_visible=True):
    d = ImageDraw.Draw(body)
    base_x = VCX + dx
    top_y = 41.0 - lift + drop
    bx = base_x + lean * 0.6 + 1.0
    hem_y = 83.0 + min(drop, 8) * 0.12
    if grip is None:
        grip = (base_x + 15.0 + lean * 0.3, top_y + 15.0)
    if censer_sway is None:
        censer_sway = math.sin(flame_phase + 0.7) * 2.2
    info = {"base_x": base_x, "top_y": top_y, "hem_y": hem_y, "grip": grip, "bx": bx}
    # 1. weapon behind body (coiled windups)
    if sword and sword_back:
        info["sword"] = _v_sword(d, grip[0], grip[1], sword_angle, flame_phase, flame=flame, censer_sway=censer_sway)
    # 2. back arm (behind the robe)
    sh_b = (bx - 8.5, top_y + 4)
    if back_hand is None:
        back_hand = (bx - 14.0, top_y + 26.0)
    if back_hand_visible:
        ex_b, ey_b = _v_arm(d, sh_b[0], sh_b[1], back_hand[0], back_hand[1], bend=back_bend, front=False)
        info["elbow_back"] = (ex_b, ey_b)
    # 3. flowing dark robe
    _v_robe(d, base_x, top_y, hem_y, lean, sway, trail, drop, erode=erode, ember_hem=ember_hem)
    # 4. shoulder mantle / cowl capelet
    mantle = [(bx - 11, top_y + 3), (bx - 8, top_y - 1), (bx - 2, top_y), (bx + 4, top_y - 1),
              (bx + 9, top_y + 1), (bx + 11, top_y + 4), (bx + 8, top_y + 8), (bx + 3, top_y + 6),
              (bx - 1, top_y + 9), (bx - 6, top_y + 6), (bx - 9, top_y + 7)]
    d.polygon(mantle, fill=CLOTH_MID)
    d.line([(bx - 8, top_y), (bx - 2, top_y + 1), (bx + 4, top_y), (bx + 9, top_y + 2)], fill=CLOTH_LIGHT)
    d.line([(bx - 8, top_y + 6), (bx - 2, top_y + 6), (bx + 4, top_y + 6), (bx + 8, top_y + 7)], fill=CLOTH_DARK)
    d.line([(bx - 3, top_y + 2), (bx - 4, top_y + 6)], fill=CLOTH_DARK)
    d.line([(bx + 4, top_y + 2), (bx + 5, top_y + 6)], fill=CLOTH_DARK)
    # 5. iron chains draped over shoulders
    if draw_chains:
        _v_chains(d, bx, top_y, sway=chains_sway)
    # 6. head, cowl & charred miter crown
    hx = bx + 3.0
    hy = top_y - 7.0 + head_dy
    hinfo = _v_head(d, hx, hy, draw_crown=draw_crown, crown_tilt=crown_tilt,
                    burning=burning, cracks=cracks, vent=vent)
    info.update(hinfo)
    info["hx"], info["hy"] = hx, hy
    if not draw_crown:
        info["crown_tip"] = P(hx, hy, crown_tilt, 0.2, -30.0)
    # 7. greatsword-censer held in front (drawn under the gripping hand)
    if sword and not sword_back:
        info["sword"] = _v_sword(d, grip[0], grip[1], sword_angle, flame_phase, flame=flame, censer_sway=censer_sway)
    # 8. front arm & skeletal hand gripping the hilt
    if sword_front_arm:
        sh_f = (bx + 8.5, top_y + 4)
        ex_f, ey_f = _v_arm(d, sh_f[0], sh_f[1], grip[0], grip[1], bend=arm_bend, front=True)
        info["elbow_front"] = (ex_f, ey_f)
    return info


def _v_apply_glows(cell, info, vent=1.0, sword_glow=1.0, burning=0.0, eye_scale=1.0):
    if "eye" in info and vent > 0.12:
        ex, ey = info["eye"]
        draw_glow(cell, ex, ey, 7, (255, 140, 40), int(70 * min(1.2, vent) * eye_scale))
        el = info["eye_l"]
        draw_glow(cell, el[0], el[1], 5, (255, 140, 40), int(40 * min(1.2, vent) * eye_scale))
    sw = info.get("sword")
    if sw and sword_glow > 0.05:
        draw_glow(cell, sw["mid"][0], sw["mid"][1], 18, (255, 128, 40), int(50 * sword_glow))
        cs = sw["censer"]
        draw_glow(cell, cs[0], cs[1], 10, (255, 160, 50), int(58 * sword_glow))
        tp = sw["tip"]
        draw_glow(cell, tp[0], tp[1], 10, (255, 190, 80), int(50 * sword_glow))
    if burning > 0.1 and info.get("crown_tip"):
        cx_, cy_ = info["crown_tip"]
        draw_glow(cell, cx_, cy_ + 2, 13 + 5 * burning, (255, 190, 80), int(75 * burning))


def _v_crown_fire(cell, info, burning, phase):
    if burning <= 0.08 or not info.get("crown_tip"):
        return
    tip = info["crown_tip"]
    fx = new_layer(VW, VH)
    fd = ImageDraw.Draw(fx)
    cols = (EMBER_MID, EMBER_BRIGHT, EMBER_CORE, GOLD_WHITE)
    # main flame crowning the miter tip (kept inside the cell)
    h_main = 10.5 * burning
    draw_flame_cluster(fd, tip[0], tip[1] + 8.5, 9.0 + 1.5 * burning, h_main, phase, cols, n_lobes=2)
    # side licks wrapping the upper crown
    for dx_, dy_, hs, lag in [(-5.8, 12.5, 0.52, 1.3), (5.6, 12.0, 0.48, 2.4), (-2.2, 14.0, 0.4, 3.7), (2.6, 13.5, 0.38, 4.6)]:
        ph = phase + lag
        hh = h_main * hs * (0.82 + 0.2 * math.sin(ph))
        flame_lobe(fd, tip[0] + dx_, tip[1] + dy_, 5.5, max(2.5, hh), math.sin(ph) * 1.8, cols)
    cell.alpha_composite(fx)


def _v_new_cell(shadow_x=44, shadow_rx=17, shadow_y=90):
    cell = new_layer(VW, VH)
    draw_shadow(cell, shadow_x, shadow_y, shadow_rx, 4)
    return cell


def _v_fire_arc(cell, cx, cy, r_in, r_out, a0, a1, phase=0.0, strength=1.0):
    crisp_arc(cell, cx, cy, max(2.0, r_in - 3.0), r_in + 3.0, a0, a1,
              (BLOOD_DEEP, CRIMSON_DARK, EMBER_DARK, EMBER_MID),
              max_alpha=int(150 * strength), fade=True, alpha_floor=0.3, taper=0.8)
    crisp_arc(cell, cx, cy, r_in, r_out, a0, a1,
              (EMBER_DARK, EMBER_MID, EMBER_BRIGHT, GOLD_WHITE),
              max_alpha=int(215 * strength), fade=True, alpha_floor=0.45, jag=0.45, phase=phase)
    crisp_arc(cell, cx, cy, r_in + (r_out - r_in) * 0.28, r_out - 1.0, a0, a1,
              (EMBER_MID, EMBER_BRIGHT, EMBER_CORE, GOLD_WHITE),
              max_alpha=int(240 * strength), fade=True, alpha_floor=0.5, taper=0.7, jag=0.3, phase=phase + 0.8)


def _v_aura(behind, cx, hem_y, intensity, phase, spread=1.0):
    """Blazing golden-orange Cinder Aura flames rising behind Vaelor."""
    if intensity <= 0.02:
        return
    bd = ImageDraw.Draw(behind)
    H = 52.0 * intensity
    cols = (EMBER_MID, EMBER_BRIGHT, EMBER_CORE, GOLD_WHITE)
    # wide back fan of flame
    draw_flame_cluster(bd, cx, hem_y + 2, 36 * spread * min(1.0, intensity + 0.15), H, phase, cols, n_lobes=3)
    # towering side pillars
    for side, off, hs, lag in [(-1, 22 * spread, 0.80, 0.8), (1, 22 * spread, 0.76, 2.0),
                               (-1, 12 * spread, 0.95, 3.1), (1, 12 * spread, 0.9, 4.3)]:
        ph = phase + lag + side
        hh = H * hs * (0.84 + 0.16 * math.sin(ph))
        sway = math.sin(ph) * 4.5 + side * 1.5
        flame_lobe(bd, cx + side * off, hem_y + 1, 14, max(6.0, hh), sway, cols)
    # glowing wing-like flame plumes behind the shoulders
    if intensity > 0.6:
        for side in (-1, 1):
            ph = phase + (1.0 if side < 0 else 2.6)
            fx_ = cx + side * 13
            fy_ = hem_y - 32
            flame_lobe(bd, fx_, fy_ + 12, 12, 26 * intensity * (0.8 + 0.2 * math.sin(ph)),
                       side * 5 + math.sin(ph) * 3, cols)


def _v_flame_afterimage(behind, base_x, top_y, hem_y, strength=1.0, phase=0.0):
    if strength <= 0.03:
        return
    w, h = behind.size
    ov = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(ov)
    a1 = int(104 * strength)
    a2 = int(58 * strength)
    a3 = int(42 * strength)
    am = (EMBER_MID[0], EMBER_MID[1], EMBER_MID[2], a2)
    ab = (EMBER_BRIGHT[0], EMBER_BRIGHT[1], EMBER_BRIGHT[2], a1)
    ac = (EMBER_CORE[0], EMBER_CORE[1], EMBER_CORE[2], a1)
    aw = (GOLD_WHITE[0], GOLD_WHITE[1], GOLD_WHITE[2], a1)
    ao = (EMBER_DARK[0], EMBER_DARK[1], EMBER_DARK[2], a3)
    # slim fiery ghost of the trailing robe (lower half only, so it reads as flame not a hill)
    d.polygon([(base_x - 4, top_y + 15), (base_x + 6, top_y + 13), (base_x + 9, hem_y - 2),
               (base_x - 17, hem_y - 1), (base_x - 13, hem_y - 13), (base_x - 15, hem_y - 24),
               (base_x - 8, top_y + 24)], fill=am)
    d.polygon([(base_x - 7, top_y + 26), (base_x - 15, hem_y - 4), (base_x - 3, hem_y - 3), (base_x + 2, top_y + 24)], fill=ao)
    # bright flame licks carving through the ghost
    for i, (dx_, dy_, hh, ww, lag, tilt) in enumerate([
        (-12, hem_y - 1, 26, 11, 0.0, -3.0),
        (-3, hem_y - 2, 22, 10, 1.4, 1.5),
        (-15, hem_y - 16, 20, 10, 2.7, -4.0),
        (-6, hem_y - 24, 18, 9, 3.9, 0.5),
        (-11, top_y + 27, 14, 8, 5.0, -2.5),
    ]):
        ph = phase + lag
        hgt = hh * strength * (0.82 + 0.18 * math.sin(ph))
        flame_lobe(d, base_x + dx_, dy_, ww, max(4.0, hgt), tilt + math.sin(ph) * 2.0, (am, ab, ac, aw))
    # faint ghost of the miter crown in the wake
    d.polygon([(base_x - 2, top_y - 4), (base_x + 2, top_y - 17), (base_x + 6, top_y - 4)], fill=ao)
    d.polygon([(base_x + 1, top_y - 6), (base_x + 2.5, top_y - 14), (base_x + 4.5, top_y - 6)], fill=ab)
    behind.alpha_composite(ov)


def _v_dash_slash(cell, x_tail, x_head, y, phase, strength=1.0):
    w, h = cell.size
    overlay = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    px = overlay.load()
    span = max(1.0, x_head - x_tail)
    cols = (CRIMSON_DARK, EMBER_MID, EMBER_BRIGHT, GOLD_WHITE)
    for x in range(max(0, int(x_tail)), min(w, int(x_head) + 1)):
        t = (x - x_tail) / span
        prof = math.sin(math.pi * min(1.0, max(0.0, t) ** 0.75)) ** 0.8 * (0.35 + 0.65 * t)
        max_h = 11.5 * strength * prof
        if max_h < 0.6:
            continue
        yc = y + 4.5 * math.sin(math.pi * t) - 3.0 * t + math.sin(t * 17.0 + phase) * 1.2
        for dy_ in range(-int(max_h + 3), int(max_h + 4)):
            yi = int(round(yc)) + dy_
            if yi < 0 or yi >= h:
                continue
            edge_jag = 1.5 * math.sin(x * 1.9 + phase * 1.7) + 0.9 * math.sin(x * 0.9 - phase)
            v = abs(dy_) / max_h
            if v > 1.0 + 0.16 * edge_jag:
                continue
            if v > 0.86:
                band = 0
            elif v > 0.62:
                band = 1
            elif v > 0.36:
                band = 2
            else:
                band = 3
            if t > 0.72 and band < 3 and (dy_ + x) % 3 == 0 and v < 0.8:
                band += 1
            c = cols[min(3, band)]
            a = 220 * strength * (0.32 + 0.68 * t)
            a = max(48, min(255, int(a // 32) * 32))
            if a > px[x, yi][3]:
                px[x, yi] = (c[0], c[1], c[2], a)
    cell.alpha_composite(overlay)


def _v_speed_streaks(cell, x0, x1, y, n, phase, cols=(EMBER_BRIGHT, GOLD_BRIGHT, EMBER_MID, CRIMSON_HIGH), alpha=170):
    w, h = cell.size
    ov = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(ov)
    rng = random.Random(3131)
    for i in range(n):
        sy = int(y + rng.uniform(-13, 13))
        ln = rng.randint(6, 18)
        sx1 = int(x1 - rng.uniform(0, (x1 - x0) * 0.55))
        sx0 = max(0, sx1 - ln)
        c = cols[i % len(cols)]
        a = int(alpha * rng.uniform(0.6, 1.0))
        d.line((sx0, sy, sx1, sy), fill=(c[0], c[1], c[2], a), width=1)
        if i % 2 == 0:
            d.point((sx1 + 1, sy), fill=(c[0], c[1], c[2], a))
    cell.alpha_composite(ov)


def _v_sword_ember_fx(cell, sw, phase, count=6, seed=0):
    rng = random.Random(7000 + seed)
    fx = new_layer(VW, VH)
    fd = ImageDraw.Draw(fx)
    tip, mid, cens = sw["tip"], sw["mid"], sw["censer"]
    for i in range(count):
        t = (i + 0.5) / count
        bx_ = mid[0] + (tip[0] - mid[0]) * t
        by_ = mid[1] + (tip[1] - mid[1]) * t
        ang = rng.uniform(0, TAU)
        rad = rng.uniform(5, 12)
        ex = bx_ + math.cos(ang + phase * 0.5) * rad
        ey = by_ + math.sin(ang + phase * 0.5) * rad - 2
        ix, iy = int(round(ex)), int(round(ey))
        if not (3 <= ix < VW - 3 and 3 <= iy < VH - 3):
            continue
        c = (GOLD_BRIGHT, EMBER_BRIGHT, GOLD_WHITE, EMBER_MID)[i % 4]
        fd.point((ix, iy), fill=c)
        if i % 2 == 0:
            fd.point((ix + 1, iy), fill=EMBER_MID)
    # sparks dropping from the censer
    for k in range(2):
        u = (phase * 0.6 + k * 0.5) % 1.0
        ix = int(round(cens[0] + math.sin(phase + k * 2.1) * 3))
        iy = int(round(cens[1] + 4 + u * 8))
        if 2 <= ix < VW - 2 and 2 <= iy < VH - 2:
            fd.point((ix, iy), fill=GOLD_BRIGHT if u < 0.5 else EMBER_MID)
    cell.alpha_composite(fx)


def _v_idle(f):
    phase = f * TAU / 6.0
    lift = int(round(1.3 * math.sin(phase)))
    sway = math.sin(phase + 0.5) * 2.2
    vent = 0.82 + 0.18 * math.sin(phase + 0.3)
    top_y = 41.0 - lift
    grip = (VCX + 15.0, 56.0 - lift + 1.2 * math.sin(phase + 0.4))
    cell = _v_new_cell(shadow_x=44, shadow_rx=16)
    body = new_layer(VW, VH)
    info = _v_draw_figure(body, lift=lift, sway=sway, sword_angle=-68 + 2.5 * math.sin(phase), grip=grip,
                          flame=1.0, flame_phase=phase, vent=vent, cracks=0.75, burning=0.0,
                          back_hand=(VCX - 14 + 1.5 * math.sin(phase), top_y + 26 - lift * 0.4),
                          chains_sway=math.sin(phase) * 1.5)
    cell.alpha_composite(add_outline(body))
    _v_apply_glows(cell, info, vent=vent, sword_glow=1.0, burning=0.0)
    _v_sword_ember_fx(cell, info["sword"], phase, count=6, seed=f)
    # floating cinders drifting up around the abbot
    draw_embers(cell, VCX + 2, 84, 25, 11, phase, [EMBER_BRIGHT, EMBER_MID, GOLD_BRIGHT, EMBER_CORE], top=12, seed=201)
    # tiny ember glints under the tattered hem
    fx = ImageDraw.Draw(cell, "RGBA")
    for dx_, dy_, c in [(-7, 82, EMBER_MID), (3, 83, EMBER_BRIGHT), (10, 81, EMBER_DARK), (-14, 79, EMBER_MID)]:
        oy = int(round(math.sin(phase + dx_ * 0.4) * 1.2))
        fx.point((VCX + dx_ + 1, dy_ - lift + oy), fill=c)
    if f in (2, 5):
        draw_star(fx, info["crown_tip"][0], info["crown_tip"][1] + 2, 2, core=GOLD_WHITE, arm=GOLD_BRIGHT, tip=GOLD_MID)
    return cell


def _v_walk(f):
    phase = f * TAU / 6.0
    lift = int(round(1.1 * math.sin(phase * 2.0)))
    trail = -5.0 - 2.5 * math.sin(phase)
    sway = 2.6 + 1.2 * math.sin(phase * 2 + 0.8)
    lean = 2.2 + 0.7 * math.sin(phase * 2)
    vent = 0.88 + 0.12 * math.sin(phase + 1.0)
    top_y = 41.0 - lift
    grip = (VCX + 15.0, 56.0 - lift + 1.3 * math.sin(phase + 0.3))
    cell = _v_new_cell(shadow_x=43, shadow_rx=17)
    body = new_layer(VW, VH)
    info = _v_draw_figure(body, lift=lift, trail=trail, sway=sway, lean=lean,
                          sword_angle=-64 + 3.0 * math.sin(phase), grip=grip,
                          flame=1.0, flame_phase=phase * 1.3, vent=vent, cracks=0.8,
                          back_hand=(VCX - 13 + 3.0 * math.sin(phase), top_y + 27 + 1.5 * math.cos(phase)),
                          back_bend=-6.0, chains_sway=2.0 * math.sin(phase + 2.0))
    cell.alpha_composite(add_outline(body))
    _v_apply_glows(cell, info, vent=vent, sword_glow=1.0)
    _v_sword_ember_fx(cell, info["sword"], phase * 1.3, count=5, seed=10 + f)
    # ghostly glide wisps & trailing embers behind the robe
    draw_dust(cell, 36 - 4 * math.sin(phase), 85, 5, seed=220 + f, cols=(CLOTH_LIGHT, STONE_MID, CLOTH_MID), alpha=72)
    draw_embers(cell, 32, 82, 16, 9, phase, [EMBER_BRIGHT, EMBER_MID, GOLD_MID, EMBER_CORE], top=34, seed=221)
    draw_embers(cell, VCX + 4, 84, 20, 6, phase + 1.5, [GOLD_BRIGHT, EMBER_MID, EMBER_CORE], top=16, seed=222)
    return cell


def _v_censer_combo(f):
    phase = f * TAU / 8.0
    if f == 0:
        lift, drop, lean, trail, sway = 0, 1, -2.0, 0.0, 1.0
        grip = (VCX + 6.0, 50.0)
        angle, back = -115.0, True
        two_hand = True
        arc = None
        flame = 0.95
    elif f == 1:
        lift, drop, lean, trail, sway = 0, 2, -4.0, -1.0, 1.5
        grip = (VCX + 4.0, 54.0)
        angle, back = -132.0, True
        two_hand = True
        arc = None
        flame = 1.1
    elif f == 2:
        lift, drop, lean, trail, sway = 0, 1, 4.0, 2.0, -1.0
        grip = (VCX + 10.0, 52.0)
        angle, back = -28.0, False
        two_hand = True
        arc = (48.0, 55.0, 20.0, 40.0, -150.0, -28.0, 1.0)
        flame = 1.15
    elif f == 3:
        lift, drop, lean, trail, sway = 0, 3, 6.0, 3.0, -2.0
        grip = (VCX + 9.0, 56.0)
        angle, back = 22.0, False
        two_hand = True
        arc = (46.0, 56.0, 20.0, 40.0, -58.0, 32.0, 0.9)
        flame = 1.2
    elif f == 4:
        lift, drop, lean, trail, sway = 0, 3, 4.0, 1.0, 0.0
        grip = (VCX + 11.0, 52.0)
        angle, back = 52.0, False
        two_hand = False
        arc = None
        flame = 1.05
    elif f == 5:
        lift, drop, lean, trail, sway = 0, 1, 2.0, 0.0, 1.2
        grip = (VCX + 11.0, 48.0)
        angle, back = -45.0, False
        two_hand = False
        arc = (46.0, 52.0, 20.0, 40.0, 68.0, -58.0, 1.0)
        flame = 1.2
    elif f == 6:
        lift, drop, lean, trail, sway = 0, 0, 0.0, -1.0, 1.6
        grip = (VCX + 12.0, 53.0)
        angle, back = -70.0, False
        two_hand = False
        arc = (46.0, 54.0, 22.0, 38.0, -25.0, -105.0, 0.55)
        flame = 1.05
    else:
        lift, drop, lean, trail, sway = 0, 0, 0.0, 0.0, 0.6
        grip = (VCX + 15.0, 56.0)
        angle, back = -68.0, False
        two_hand = False
        arc = None
        flame = 0.85
    top_y = 41.0 - lift + drop
    cell = _v_new_cell(shadow_x=44, shadow_rx=18 if f in (2, 3, 5) else 17)
    body = new_layer(VW, VH)
    back_hand = None
    if two_hand:
        back_hand = P(grip[0], grip[1], angle, -5.5, 1.0)
    info = _v_draw_figure(body, drop=drop, lift=lift, lean=lean, sway=sway, trail=trail,
                          sword_angle=angle, grip=grip, sword_back=back, flame=flame, flame_phase=phase,
                          vent=0.95, cracks=0.85, back_hand=back_hand,
                          back_bend=4.0 if two_hand else -5.0,
                          chains_sway=-lean * 0.8, arm_bend=4.0 if two_hand else 5.0)
    cell.alpha_composite(add_outline(body))
    _v_apply_glows(cell, info, vent=0.95, sword_glow=1.05)
    if arc is not None:
        acx, acy, rin, rout, a0, a1, strength = arc
        _v_fire_arc(cell, acx, acy, rin, rout, a0, a1, phase=f * 1.1, strength=strength)
        draw_sparks(cell, acx, acy, rout - 2, 8, f * 0.9, cols=(GOLD_BRIGHT, EMBER_BRIGHT, GOLD_WHITE, EMBER_MID), seed=230 + f)
        draw_glow(cell, acx, acy - 6, 26, (255, 140, 40), 46)
    _v_sword_ember_fx(cell, info["sword"], phase, count=6, seed=30 + f)
    fx = new_layer(VW, VH)
    fd = ImageDraw.Draw(fx)
    if f == 1:
        sw = info["sword"]
        gx_, gy_ = sw["guard"]
        draw_star(fd, gx_ + 2, gy_ - 2, 5, core=GOLD_WHITE, arm=GOLD_BRIGHT, tip=EMBER_BRIGHT)
        draw_star(fd, sw["tip"][0], sw["tip"][1] + 1, 3, core=GOLD_WHITE, arm=GOLD_BRIGHT, tip=EMBER_MID)
        cell.alpha_composite(fx)
        draw_glow(cell, gx_, gy_, 13, (255, 220, 120), 85)
    elif f == 2:
        sw = info["sword"]
        draw_star(fd, sw["tip"][0], sw["tip"][1], 4, core=GOLD_WHITE, arm=GOLD_BRIGHT, tip=EMBER_BRIGHT)
        cell.alpha_composite(fx)
    elif f == 3:
        sw = info["sword"]
        draw_star(fd, sw["tip"][0] - 1, sw["tip"][1] - 1, 3, core=GOLD_WHITE, arm=GOLD_BRIGHT, tip=EMBER_BRIGHT)
        cell.alpha_composite(fx)
        draw_dust(cell, 64, 85, 5, seed=236, alpha=120)
    elif f == 5:
        sw = info["sword"]
        draw_star(fd, sw["tip"][0], sw["tip"][1], 4, core=GOLD_WHITE, arm=GOLD_BRIGHT, tip=EMBER_BRIGHT)
        cell.alpha_composite(fx)
    elif f == 6:
        cell.alpha_composite(fx)
        draw_embers(cell, 60, 46, 14, 6, phase, [GOLD_BRIGHT, EMBER_BRIGHT, EMBER_MID], top=20, seed=237)
    else:
        cell.alpha_composite(fx)
    return cell


def _v_thrust_trail(cell, x0, x1, y, phase, strength=1.0):
    w, h = cell.size
    ov = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(ov)
    rng = random.Random(4040)
    for i in range(9):
        yy = int(round(y + rng.uniform(-8, 8)))
        ln = int(rng.uniform(10, 26) * strength)
        xa = max(0, int(x1 - rng.uniform(0, max(1, x1 - x0)) * 0.7))
        xb = min(x1, xa + ln)
        c = (EMBER_MID, EMBER_BRIGHT, GOLD_BRIGHT, EMBER_CORE)[i % 4]
        a = int(120 + 80 * rng.random())
        d.line((xa, yy, xb, yy), fill=(c[0], c[1], c[2], a), width=1)
    # bright linear lance of embers behind the thrusting blade
    for k in range(4):
        yy = int(round(y + (k - 1.5) * 2.2))
        xa = int(x0)
        xb = int(x1 - 2)
        c = (EMBER_MID, EMBER_BRIGHT, GOLD_WHITE, EMBER_BRIGHT)[k]
        a = (120, 180, 215, 180)[k]
        d.line((xa, yy, xb, yy), fill=(c[0], c[1], c[2], a), width=1)
    cell.alpha_composite(ov)


def _v_thrust(f):
    phase = f * TAU / 8.0
    if f == 0:
        dx, lift, drop, lean, trail, angle, grip = 0, 0, 4, -2.0, -2.0, -110.0, (VCX + 8.0, 54.0)
        back, flame, back_hand, arc = True, 0.85, (VCX - 14.0, 54.0), None
    elif f == 1:
        dx, lift, drop, lean, trail, angle, grip = 0, 0, 6, -3.0, -3.0, -150.0, (VCX + 8.0, 58.0)
        back, flame, back_hand, arc = True, 1.0, (VCX - 14.0, 58.0), None
    elif f == 2:
        dx, lift, drop, lean, trail, angle, grip = 0, 0, 7, -4.0, -4.0, -162.0, (VCX + 6.0, 60.0)
        back, flame, back_hand, arc = True, 1.15, (VCX + 13.0, 50.0), None
    elif f == 3:
        dx, lift, drop, lean, trail, angle, grip = 2, 0, 3, 8.0, -5.0, -2.0, (VCX + 2 + 4.0, 52.0)
        back, flame, back_hand, arc = False, 1.2, (VCX + 2 - 15.0, 50.0), (12.0, grip[0] - 2, grip[1], 0.8)
    elif f == 4:
        dx, lift, drop, lean, trail, angle, grip = 5, 0, 2, 11.0, -8.0, 0.0, (VCX + 5 - 3.0, 53.0)
        back, flame, back_hand, arc = False, 1.3, (VCX + 5 - 18.0, 47.0), (8.0, grip[0] - 2, grip[1], 1.0)
    elif f == 5:
        dx, lift, drop, lean, trail, angle, grip = 4, 0, 3, 10.0, -7.0, 3.0, (VCX + 4 + 1.0, 54.0)
        back, flame, back_hand, arc = False, 1.15, (VCX + 4 - 17.0, 49.0), (14.0, grip[0] - 2, grip[1], 0.65)
    elif f == 6:
        dx, lift, drop, lean, trail, angle, grip = 2, 0, 2, 4.0, -2.0, -28.0, (VCX + 2 + 4.0, 53.0)
        back, flame, back_hand, arc = False, 0.85, None, None
    else:
        dx, lift, drop, lean, trail, angle, grip = 0, 0, 0, 0.0, 0.0, -68.0, (VCX + 15.0, 56.0)
        back, flame, back_hand, arc = False, 0.8, None, None
    top_y = 41.0 - lift + drop
    cell = _v_new_cell(shadow_x=45 + dx * 0.5, shadow_rx=20 if f in (3, 4, 5) else 17)
    if arc is not None:
        x0, x1, y, strength = arc
        _v_thrust_trail(cell, x0, x1, y, phase, strength)
    behind = new_layer(VW, VH)
    if f in (3, 4, 5):
        _v_flame_afterimage(behind, VCX + dx - 7, top_y, 84.0, strength=0.85 if f == 4 else 0.55, phase=phase)
    cell.alpha_composite(behind)
    body = new_layer(VW, VH)
    info = _v_draw_figure(body, dx=dx, drop=drop, lift=lift, lean=lean, sway=-1.5 + lean * 0.4,
                          trail=trail, sword_angle=angle, grip=grip, sword_back=back, flame=flame,
                          flame_phase=phase * 1.2, vent=0.95, cracks=0.85, back_hand=back_hand,
                          back_bend=-6.5, arm_bend=3.5 if f in (3, 4, 5) else 5.0,
                          chains_sway=-lean * 0.9)
    cell.alpha_composite(add_outline(body))
    _v_apply_glows(cell, info, vent=0.95, sword_glow=1.1)
    sw = info["sword"]
    _v_sword_ember_fx(cell, sw, phase * 1.2, count=5, seed=40 + f)
    if arc is not None:
        x0, x1, y, strength = arc
        _v_thrust_trail(cell, x0 + 12, x1 + 18, y, phase + 0.6, strength * 0.8)
        draw_sparks(cell, sw["tip"][0] - 2, sw["tip"][1], 10, 8, phase, cols=(GOLD_BRIGHT, EMBER_BRIGHT, GOLD_WHITE, EMBER_MID), seed=250 + f)
    fx = new_layer(VW, VH)
    fd = ImageDraw.Draw(fx)
    if f == 2:
        gx_, gy_ = sw["guard"]
        draw_star(fd, gx_ + 2, gy_ - 2, 5, core=GOLD_WHITE, arm=GOLD_BRIGHT, tip=EMBER_BRIGHT)
        draw_star(fd, VCX + 5, 50, 3, core=GOLD_WHITE, arm=GOLD_MID, tip=EMBER_MID)
        cell.alpha_composite(fx)
        draw_glow(cell, gx_, gy_, 14, (255, 220, 120), 85)
        # coiled embers gathering at the hilt
        for i, (ex, ey, c) in enumerate([(16, 44, EMBER_BRIGHT), (20, 38, GOLD_BRIGHT), (26, 42, EMBER_MID),
                                         (22, 48, GOLD_MID), (30, 34, EMBER_BRIGHT), (34, 40, GOLD_BRIGHT)]):
            oy = int(round(math.sin(phase + i) * 1.5))
            fd.point((ex, ey + oy), fill=c)
            fd.point((ex + 1, ey + oy), fill=EMBER_MID)
        cell.alpha_composite(fx)
    elif f == 4:
        draw_star(fd, sw["tip"][0] - 2, sw["tip"][1] - 1, 5, core=GOLD_WHITE, arm=GOLD_BRIGHT, tip=EMBER_BRIGHT)
        draw_star(fd, sw["tip"][0] - 12, sw["tip"][1] + 6, 3, core=GOLD_WHITE, arm=GOLD_BRIGHT, tip=EMBER_MID)
        cell.alpha_composite(fx)
        draw_glow(cell, sw["tip"][0] - 4, sw["tip"][1], 16, (255, 180, 80), 65)
        draw_dust(cell, 20, 85, 5, seed=260, cols=(STONE_MID, STONE_LIGHT, EMBER_MID), alpha=130)
    elif f == 5:
        draw_star(fd, sw["tip"][0] - 2, sw["tip"][1], 3, core=GOLD_WHITE, arm=GOLD_BRIGHT, tip=EMBER_MID)
        cell.alpha_composite(fx)
        draw_dust(cell, 26, 85, 5, seed=261, cols=(STONE_MID, STONE_LIGHT, EMBER_MID), alpha=110)
    elif f == 6:
        cell.alpha_composite(fx)
        draw_embers(cell, VCX + 12, 54, 14, 6, phase, [GOLD_BRIGHT, EMBER_BRIGHT, EMBER_MID], top=18, seed=262)
    else:
        cell.alpha_composite(fx)
    return cell


def _v_overhead_slam(f):
    phase = f * TAU / 8.0
    if f == 0:
        dx, lift, drop, lean, trail, angle, grip = 0, 0, 1, -1.0, 0.0, -72.0, (VCX + 12.0, 52.0)
        flame, two_hand, back_hand = 1.0, False, None
    elif f == 1:
        dx, lift, drop, lean, trail, angle, grip = 0, 0, 2, -2.0, 0.0, -86.0, (VCX + 10.0, 51.0)
        flame, two_hand, back_hand = 1.25, True, None
    elif f == 2:
        dx, lift, drop, lean, trail, angle, grip = 0, 0, 2, -3.0, -1.0, -93.0, (VCX + 7.0, 52.0)
        flame, two_hand, back_hand = 1.5, True, None
    elif f == 3:
        dx, lift, drop, lean, trail, angle, grip = 0, 0, 3, -4.0, -1.0, -97.0, (VCX + 6.0, 53.0)
        flame, two_hand, back_hand = 1.75, True, None
    elif f == 4:
        dx, lift, drop, lean, trail, angle, grip = 2, 0, 6, 8.0, 2.0, 44.0, (VCX + 2 + 10.0, 56.0)
        flame, two_hand, back_hand = 1.15, True, None
    elif f == 5:
        dx, lift, drop, lean, trail, angle, grip = 2, 0, 7, 9.0, 2.0, 46.0, (VCX + 2 + 10.0, 56.5)
        flame, two_hand, back_hand = 1.1, True, None
    elif f == 6:
        dx, lift, drop, lean, trail, angle, grip = 1, 0, 3, 3.0, 0.0, 15.0, (VCX + 1 + 6.0, 54.0)
        flame, two_hand, back_hand = 0.95, False, None
    else:
        dx, lift, drop, lean, trail, angle, grip = 0, 0, 0, 0.0, 0.0, -68.0, (VCX + 15.0, 56.0)
        flame, two_hand, back_hand = 0.85, False, None
    if two_hand:
        back_hand = P(grip[0], grip[1], angle, -5.5, 1.0)
    top_y = 41.0 - lift + drop
    cell = _v_new_cell(shadow_x=46 if f in (4, 5) else 44, shadow_rx=21 if f in (4, 5) else 17)
    body = new_layer(VW, VH)
    info = _v_draw_figure(body, dx=dx, drop=drop, lift=lift, lean=lean, sway=-0.5 + lean * 0.3,
                          trail=trail, sword_angle=angle, grip=grip, flame=flame, flame_phase=phase * 1.4,
                          vent=1.0 if f in (2, 3, 4, 5) else 0.9, cracks=0.85, back_hand=back_hand,
                          back_bend=4.0 if two_hand else -5.0, arm_bend=3.5 if two_hand else 5.0,
                          chains_sway=-lean * 0.9)
    cell.alpha_composite(add_outline(body))
    _v_apply_glows(cell, info, vent=1.0, sword_glow=1.0 + 0.18 * f if f <= 3 else 1.15)
    sw = info["sword"]
    _v_sword_ember_fx(cell, sw, phase * 1.4, count=5 + (f if f <= 3 else 2), seed=50 + f)
    fx = new_layer(VW, VH)
    fd = ImageDraw.Draw(fx)
    tip = sw["tip"]
    if f == 0:
        cell.alpha_composite(fx)
    elif f == 1:
        # gathering embers spiraling toward the raised blade
        for i in range(7):
            a = phase + i * TAU / 7.0
            ex = int(round(tip[0] + math.cos(a) * (8 + i % 3)))
            ey = int(round(tip[1] + 6 + math.sin(a) * (7 + i % 2)))
            fd.point((ex, ey), fill=GOLD_BRIGHT if i % 2 else EMBER_BRIGHT)
            fd.point((ex + 1, ey), fill=EMBER_MID)
        draw_star(fd, tip[0], tip[1] + 2, 3, core=GOLD_WHITE, arm=GOLD_BRIGHT, tip=EMBER_BRIGHT)
        cell.alpha_composite(fx)
        draw_glow(cell, tip[0], tip[1] + 3, 15, (255, 190, 80), 62)
    elif f == 2:
        cell.alpha_composite(fx)
        crisp_ring(cell, tip[0], tip[1] + 4, 12, 12, 2.0, GOLD_BRIGHT, EMBER_MID, alpha=170, phase=phase, dash=0.3, gap=0.15)
        draw_glow(cell, tip[0], tip[1] + 4, 18, (255, 190, 80), 72)
        for i in range(6):
            a = -phase + i * TAU / 6.0
            ex = int(round(tip[0] + math.cos(a) * 15))
            ey = int(round(tip[1] + 4 + math.sin(a) * 11))
            fd.point((ex, ey), fill=GOLD_BRIGHT)
        cell.alpha_composite(fx)
    elif f == 3:
        # blazing telegraph peak: fiery halo, star glint, raining sparks
        cell.alpha_composite(fx)
        crisp_ring(cell, tip[0], tip[1] + 7, 10, 10, 2.2, GOLD_WHITE, EMBER_BRIGHT, alpha=215, phase=phase, dash=0.18, gap=0.08, col_c=GOLD_BRIGHT)
        crisp_ring(cell, tip[0], tip[1] + 7, 15, 15, 1.8, EMBER_BRIGHT, EMBER_MID, alpha=165, phase=phase + 1.2, dash=0.28, gap=0.12)
        draw_glow(cell, tip[0], tip[1] + 7, 21, (255, 200, 90), 85)
        draw_star(fd, tip[0], tip[1] + 1, 6, core=GOLD_WHITE, arm=GOLD_BRIGHT, tip=EMBER_BRIGHT)
        draw_star(fd, tip[0] - 4, tip[1] + 6, 3, core=GOLD_WHITE, arm=GOLD_BRIGHT, tip=EMBER_MID)
        for i, (ex, ey, c) in enumerate([(tip[0] - 9, tip[1] + 14, EMBER_BRIGHT), (tip[0] + 8, tip[1] + 15, GOLD_BRIGHT),
                                         (tip[0] - 3, tip[1] + 0, GOLD_WHITE), (tip[0] + 6, tip[1] + 6, EMBER_BRIGHT),
                                         (tip[0] - 11, tip[1] + 8, GOLD_MID)]):
            fd.point((int(ex), int(ey)), fill=c)
            fd.point((int(ex) + 1, int(ey)), fill=EMBER_MID)
        cell.alpha_composite(fx)
        draw_embers(cell, tip[0], tip[1] + 18, 15, 7, phase, [GOLD_BRIGHT, EMBER_BRIGHT, EMBER_MID, EMBER_CORE], top=4, seed=270)
    elif f == 4:
        hx_, hy_ = min(88.0, tip[0]), min(87.0, tip[1])
        cell.alpha_composite(fx)
        crisp_ring(cell, hx_ - 6, 85, 15, 4, 2.2, GOLD_BRIGHT, EMBER_BRIGHT, alpha=220, phase=phase, dash=0.22, gap=0.08)
        crisp_ring(cell, hx_ - 9, 85, 19, 4.5, 1.6, EMBER_BRIGHT, EMBER_MID, alpha=170, phase=phase + 1.0, dash=0.32, gap=0.12)
        draw_glow(cell, hx_, hy_, 23, (255, 170, 70), 85)
        # molten burst at the impact point
        draw_flame_cluster(fd, hx_ - 6, 85, 18, 22, phase, (EMBER_MID, EMBER_BRIGHT, EMBER_CORE, GOLD_WHITE), n_lobes=3)
        draw_star(fd, hx_, hy_ - 6, 5, core=GOLD_WHITE, arm=GOLD_BRIGHT, tip=EMBER_BRIGHT)
        draw_star(fd, hx_ - 9, hy_ - 2, 3, core=GOLD_WHITE, arm=EMBER_BRIGHT, tip=EMBER_MID)
        for ex, ey, c in [(hx_ - 13, 74, GOLD_BRIGHT), (hx_ + 3, 68, EMBER_BRIGHT), (hx_ - 5, 64, EMBER_CORE),
                          (hx_ + 1, 78, GOLD_WHITE), (hx_ - 17, 79, EMBER_MID)]:
            fd.point((int(ex), int(ey)), fill=c)
        cell.alpha_composite(fx)
        draw_dust(cell, hx_ - 11, 86, 6, seed=272, alpha=170)
        draw_dust(cell, 32, 86, 5, seed=273, alpha=130)
        draw_sparks(cell, hx_ - 4, 78, 15, 10, phase, seed=274)
    elif f == 5:
        hx_, hy_ = min(86.0, tip[0]), min(88.0, tip[1])
        cell.alpha_composite(fx)
        crisp_ring(cell, hx_ - 9, 85, 21, 5, 2.0, EMBER_BRIGHT, EMBER_MID, alpha=185, phase=phase, dash=0.3, gap=0.1)
        crisp_ring(cell, hx_ - 12, 85, 22, 5.5, 1.5, GOLD_MID, BRONZE_MID, alpha=130, phase=phase + 1.5, dash=0.4, gap=0.15)
        draw_glow(cell, hx_ - 4, hy_, 25, (255, 170, 70), 78)
        draw_flame_cluster(fd, hx_ - 8, 85, 21, 26, phase + 1.2, (EMBER_MID, EMBER_BRIGHT, EMBER_CORE, GOLD_WHITE), n_lobes=3)
        draw_flame_cluster(fd, hx_ - 19, 85, 12, 15, phase + 2.6, (EMBER_MID, EMBER_BRIGHT, EMBER_CORE, GOLD_WHITE), n_lobes=2)
        draw_star(fd, hx_ - 3, hy_ - 8, 4, core=GOLD_WHITE, arm=GOLD_BRIGHT, tip=EMBER_BRIGHT)
        for ex, ey, c in [(hx_ - 16, 70, EMBER_BRIGHT), (hx_ + 1, 62, GOLD_BRIGHT), (hx_ - 6, 58, EMBER_CORE),
                          (hx_ - 21, 76, GOLD_BRIGHT), (hx_ - 10, 54, EMBER_BRIGHT)]:
            fd.point((int(ex), int(ey)), fill=c)
        cell.alpha_composite(fx)
        draw_dust(cell, hx_ - 18, 86, 7, seed=275, alpha=170)
        draw_dust(cell, hx_ - 3, 86, 6, seed=276, alpha=160)
        draw_dust(cell, 30, 86, 5, seed=277, alpha=130)
        draw_sparks(cell, hx_ - 6, 78, 17, 12, phase, seed=278)
    elif f == 6:
        cell.alpha_composite(fx)
        draw_dust(cell, 72, 87, 6, seed=279, alpha=120)
        draw_dust(cell, 84, 88, 5, seed=280, alpha=110)
        for ex, ey, c in [(78, 80, EMBER_MID), (84, 74, EMBER_BRIGHT), (70, 72, GOLD_MID), (88, 66, EMBER_MID)]:
            fd.point((ex, ey), fill=c)
        cell.alpha_composite(fx)
        draw_embers(cell, 80, 84, 14, 6, phase, [EMBER_BRIGHT, GOLD_BRIGHT, EMBER_MID], top=48, seed=281)
    else:
        cell.alpha_composite(fx)
    return cell


def _v_phase_transition(f):
    phase = f * TAU / 8.0
    if f == 0:
        drop, lift, lean, angle, grip = 13, 0, 3.0, 70.0, (VCX + 9.5, 48.0)
        crown_tilt, burning, vent, aura_i, flame = 8.0, 0.0, 0.40, 0.0, 0.35
        back_hand = (VCX - 12.0, 64.0)
    elif f == 1:
        drop, lift, lean, angle, grip = 15, 0, 5.0, 72.0, (VCX + 10.0, 50.0)
        crown_tilt, burning, vent, aura_i, flame = 14.0, 0.12, 0.36, 0.0, 0.35
        back_hand = (VCX - 12.0, 66.0)
    elif f == 2:
        drop, lift, lean, angle, grip = 15, 0, 4.0, 70.0, (VCX + 10.0, 50.0)
        crown_tilt, burning, vent, aura_i, flame = 10.0, 0.45, 0.55, 0.32, 0.5
        back_hand = (VCX - 13.0, 66.0)
    elif f == 3:
        drop, lift, lean, angle, grip = 10, 0, 2.0, 58.0, (VCX + 11.0, 51.0)
        crown_tilt, burning, vent, aura_i, flame = 4.0, 0.75, 0.8, 0.62, 0.85
        back_hand = (VCX - 15.0, 60.0)
    elif f == 4:
        drop, lift, lean, angle, grip = 4, 0, 0.0, 30.0, (VCX + 12.0, 50.0)
        crown_tilt, burning, vent, aura_i, flame = 0.0, 1.0, 1.0, 0.95, 1.2
        back_hand = (VCX - 17.0, 48.0)
    elif f == 5:
        drop, lift, lean, angle, grip = 0, 0, -1.0, -52.0, (VCX + 12.0, 50.0)
        crown_tilt, burning, vent, aura_i, flame = -2.0, 1.0, 1.0, 1.15, 1.4
        back_hand = (VCX - 17.0, 40.0)
    elif f == 6:
        drop, lift, lean, angle, grip = 0, 0, 0.0, -62.0, (VCX + 14.0, 52.0)
        crown_tilt, burning, vent, aura_i, flame = 0.0, 1.0, 0.95, 0.55, 1.1
        back_hand = (VCX - 15.0, 48.0)
    else:
        drop, lift, lean, angle, grip = 0, 0, 0.0, -68.0, (VCX + 15.0, 56.0)
        crown_tilt, burning, vent, aura_i, flame = 0.0, 0.85, 0.9, 0.22, 0.95
        back_hand = None
    top_y = 41.0 - lift + drop
    hem_y = 83.0 + min(drop, 8) * 0.12
    cell = _v_new_cell(shadow_x=44, shadow_rx=19 if drop > 6 else 18)
    # blazing cinder aura behind the body
    behind = new_layer(VW, VH)
    if aura_i > 0:
        _v_aura(behind, VCX + 1, hem_y, aura_i, phase, spread=1.0 + 0.12 * max(0, f - 4))
    cell.alpha_composite(behind)
    if aura_i > 0.5:
        draw_glow(cell, 44, 56, 34, (255, 150, 50), int(55 * aura_i))
    body = new_layer(VW, VH)
    info = _v_draw_figure(body, drop=drop, lift=lift, lean=lean, sway=1.0 + aura_i * 2.5,
                          trail=0.0, sword_angle=angle, grip=grip, flame=flame, flame_phase=phase * 1.3,
                          vent=vent, cracks=1.0, burning=burning, crown_tilt=crown_tilt,
                          back_hand=back_hand, back_bend=-6.0 if drop > 6 else 5.0,
                          arm_bend=4.0, chains_sway=math.sin(phase) * 2.0,
                          ember_hem=min(1.0, aura_i + 0.2))
    cell.alpha_composite(add_outline(body))
    _v_apply_glows(cell, info, vent=vent, sword_glow=0.5 + flame * 0.7, burning=burning)
    _v_crown_fire(cell, info, burning, phase)
    sw = info["sword"]
    _v_sword_ember_fx(cell, sw, phase * 1.3, count=5 + int(3 * aura_i), seed=60 + f)
    # embers swirling inward / bursting outward
    fx = new_layer(VW, VH)
    fd = ImageDraw.Draw(fx)
    if f in (1, 2):
        # motes spiraling inward toward chest & crown
        for i in range(10):
            a = phase * 1.5 + i * TAU / 10.0
            rad = 26 - 2 * f + 3 * math.sin(phase + i)
            ex = int(round(44 + math.cos(a) * rad))
            ey = int(round(52 + math.sin(a) * rad * 0.8))
            fd.point((ex, ey), fill=GOLD_BRIGHT if i % 2 == 0 else EMBER_BRIGHT)
            fd.point((ex + 1, ey), fill=EMBER_MID)
        cell.alpha_composite(fx)
        draw_glow(cell, 44, 52, 16 + 4 * f, (255, 200, 90), 40 + 18 * f)
    elif f == 3:
        cell.alpha_composite(fx)
        crisp_ring(cell, 44, 82, 20, 6, 2.0, GOLD_BRIGHT, EMBER_BRIGHT, alpha=170, phase=phase, dash=0.3, gap=0.12)
        draw_embers(cell, 44, 84, 22, 10, phase, [GOLD_BRIGHT, EMBER_BRIGHT, EMBER_CORE, EMBER_MID], top=18, seed=285)
        draw_glow(cell, 44, 56, 26, (255, 190, 80), 62)
    elif f == 4:
        cell.alpha_composite(fx)
        crisp_ring(cell, 44, 85, 25, 5.5, 2.4, GOLD_WHITE, GOLD_BRIGHT, alpha=225, phase=phase, dash=0.2, gap=0.08, col_c=EMBER_BRIGHT)
        crisp_ring(cell, 44, 85, 33, 6.8, 1.7, GOLD_BRIGHT, EMBER_MID, alpha=160, phase=phase + 1.1, dash=0.3, gap=0.12)
        for ang_deg in range(0, 360, 30):
            a = math.radians(ang_deg + 12)
            for k in range(18, 24):
                ex = int(round(44 + math.cos(a) * k))
                ey = int(round(62 + math.sin(a) * k * 0.9))
                if 0 <= ex < VW and 0 <= ey < VH:
                    fd.point((ex, ey), fill=GOLD_WHITE if k < 21 else GOLD_BRIGHT)
        cell.alpha_composite(fx)
        draw_embers(cell, 44, 84, 28, 14, phase, [GOLD_BRIGHT, EMBER_BRIGHT, GOLD_WHITE, EMBER_CORE, EMBER_MID], top=10, seed=286)
        draw_dust(cell, 26, 86, 6, seed=287, cols=(STONE_LIGHT, GOLD_MID, STONE_MID), alpha=130)
        draw_dust(cell, 62, 86, 6, seed=288, cols=(STONE_LIGHT, GOLD_MID, STONE_MID), alpha=130)
    elif f == 5:
        # blazing corona halo behind the burning crown
        cell.alpha_composite(fx)
        tip = info["crown_tip"]
        cx_, cy_ = tip[0], tip[1] + 16
        crisp_ring(cell, cx_, cy_, 12, 12, 2.2, GOLD_WHITE, GOLD_BRIGHT, alpha=215, phase=phase, dash=0.2, gap=0.1, col_c=EMBER_BRIGHT)
        crisp_ring(cell, cx_, cy_, 17, 17, 1.7, GOLD_BRIGHT, EMBER_MID, alpha=155, phase=phase + 1.4, gap=0.12)
        crisp_ring(cell, 44, 85, 28, 6.5, 2.0, GOLD_BRIGHT, EMBER_BRIGHT, alpha=185, phase=phase + 2.0, dash=0.3, gap=0.12)
        draw_glow(cell, cx_, cy_, 26, (255, 200, 90), 85)
        draw_star(fd, tip[0], tip[1] + 1, 4, core=GOLD_WHITE, arm=GOLD_BRIGHT, tip=EMBER_BRIGHT)
        cell.alpha_composite(fx)
        draw_embers(cell, 44, 82, 30, 16, phase, [GOLD_BRIGHT, EMBER_BRIGHT, GOLD_WHITE, EMBER_CORE, EMBER_MID], top=6, seed=289)
    elif f == 6:
        cell.alpha_composite(fx)
        crisp_ring(cell, 44, 85, 36, 7, 1.5, GOLD_BRIGHT, EMBER_MID, alpha=135, phase=phase + 2.0, dash=0.35, gap=0.12)
        draw_star(fd, info["crown_tip"][0], info["crown_tip"][1] + 1, 3, core=GOLD_WHITE, arm=GOLD_BRIGHT, tip=EMBER_BRIGHT)
        cell.alpha_composite(fx)
        draw_embers(cell, 44, 82, 26, 12, phase, [GOLD_BRIGHT, EMBER_BRIGHT, EMBER_CORE, EMBER_MID], top=12, seed=290)
    else:
        # empowered standing: faint aura licks & drifting cinders
        cell.alpha_composite(fx)
        draw_embers(cell, 44, 82, 24, 9, phase, [GOLD_BRIGHT, EMBER_BRIGHT, EMBER_CORE, EMBER_MID], top=16, seed=291)
        for i, (ex, ey) in enumerate([(24, 72), (64, 70), (30, 64), (58, 60)]):
            oy = int(round(math.sin(phase + i * 1.7) * 2))
            fd.point((ex, ey + oy), fill=EMBER_BRIGHT if i % 2 else GOLD_BRIGHT)
        cell.alpha_composite(fx)
    return cell


def _v_dash_cleave(f):
    phase = f * TAU / 8.0
    if f == 0:
        dx, lift, drop, lean, trail, angle, grip = 0, 0, 7, -3.0, -3.0, 158.0, (VCX + 6.0, 59.0)
        back, flame, back_hand, flare = True, 0.85, (VCX - 13.0, 56.0), 0.0
    elif f == 1:
        dx, lift, drop, lean, trail, angle, grip = 0, 0, 8, -4.0, -4.0, 163.0, (VCX + 6.0, 61.0)
        back, flame, back_hand, flare = True, 1.1, (VCX - 14.0, 58.0), 0.0
    elif f == 2:
        dx, lift, drop, lean, trail, angle, grip = 3, 0, 4, 8.0, -9.0, -4.0, (VCX + 3 + 2.0, 56.0)
        back, flame, back_hand, flare = False, 1.25, (VCX + 3 - 14.0, 48.0), 0.5
    elif f == 3:
        dx, lift, drop, lean, trail, angle, grip = 5, 0, 3, 10.0, -10.0, 0.0, (VCX + 4.0, 56.0)
        back, flame, back_hand, flare = False, 1.35, (VCX + 5 - 16.0, 46.0), 0.85
    elif f == 4:
        dx, lift, drop, lean, trail, angle, grip = 6, 0, 2, 12.0, -11.0, 4.0, (VCX + 3.0, 57.0)
        back, flame, back_hand, flare = False, 1.45, (VCX + 6 - 17.0, 45.0), 1.0
    elif f == 5:
        dx, lift, drop, lean, trail, angle, grip = 5, 0, 3, 9.0, -9.0, 12.0, (VCX + 4.0, 57.0)
        back, flame, back_hand, flare = False, 1.2, (VCX + 5 - 15.0, 48.0), 0.6
    elif f == 6:
        dx, lift, drop, lean, trail, angle, grip = 3, 0, 6, 3.0, -4.0, -30.0, (VCX + 3 + 6.0, 56.0)
        back, flame, back_hand, flare = False, 0.85, None, 0.15
    else:
        dx, lift, drop, lean, trail, angle, grip = 0, 0, 0, 0.0, 0.0, -68.0, (VCX + 15.0, 56.0)
        back, flame, back_hand, flare = False, 0.8, None, 0.0
    top_y = 41.0 - lift + drop
    cell = _v_new_cell(shadow_x=47 + dx * 0.5, shadow_rx=22 if 2 <= f <= 5 else 18)
    # blazing afterimages & horizontal dash slash blur
    behind = new_layer(VW, VH)
    if 2 <= f <= 5:
        _v_flame_afterimage(behind, VCX + dx - 10, top_y, 84.0, strength=0.55 + 0.35 * flare, phase=phase)
        _v_flame_afterimage(behind, VCX + dx - 22, top_y, 84.0, strength=0.32 * flare, phase=phase + 2.0)
    cell.alpha_composite(behind)
    if 2 <= f <= 5:
        _v_speed_streaks(cell, 47 + dx - 38, 47 + dx - 2, 56, 7, phase, alpha=int(130 + 50 * flare))
    body = new_layer(VW, VH)
    info = _v_draw_figure(body, dx=dx, drop=drop, lift=lift, lean=lean, sway=-2.0 + flare * 1.0,
                          trail=trail, sword_angle=angle, grip=grip, sword_back=back, flame=flame,
                          flame_phase=phase * 1.5, vent=1.0, cracks=0.9, back_hand=back_hand,
                          back_bend=-6.5, arm_bend=3.5, chains_sway=-lean * 1.0,
                          ember_hem=flare)
    cell.alpha_composite(add_outline(body))
    _v_apply_glows(cell, info, vent=1.0, sword_glow=1.0 + 0.25 * flare)
    sw = info["sword"]
    _v_sword_ember_fx(cell, sw, phase * 1.5, count=7, seed=70 + f)
    fx = new_layer(VW, VH)
    fd = ImageDraw.Draw(fx)
    if f == 1:
        # coiled glint behind the hip
        tip = sw["tip"]
        draw_star(fd, tip[0] + 5, tip[1] - 8, 5, core=GOLD_WHITE, arm=GOLD_BRIGHT, tip=EMBER_BRIGHT)
        draw_star(fd, sw["guard"][0] + 1, sw["guard"][1] - 1, 3, core=GOLD_WHITE, arm=GOLD_BRIGHT, tip=EMBER_MID)
        for ex, ey, c in [(12, 74, EMBER_BRIGHT), (18, 78, GOLD_BRIGHT), (9, 66, EMBER_MID), (22, 70, GOLD_MID),
                          (15, 84, EMBER_BRIGHT), (26, 76, GOLD_BRIGHT)]:
            fd.point((ex, ey), fill=c)
            fd.point((ex + 1, ey), fill=EMBER_MID)
        cell.alpha_composite(fx)
        draw_glow(cell, tip[0] + 4, tip[1] - 6, 15, (255, 220, 120), 80)
    elif f == 2:
        cell.alpha_composite(fx)
        _v_dash_slash(cell, 18, 86, 58, phase, strength=0.7)
        draw_sparks(cell, 84, 58, 10, 6, phase, seed=300)
    elif f == 3:
        cell.alpha_composite(fx)
        _v_dash_slash(cell, 12, 91, 57, phase, strength=0.95)
        draw_glow(cell, 60, 57, 26, (255, 150, 50), 55)
        draw_sparks(cell, 88, 56, 12, 8, phase, seed=301)
    elif f == 4:
        cell.alpha_composite(fx)
        _v_dash_slash(cell, 8, 93, 57, phase, strength=1.15)
        # bright inner core streak
        crisp_arc(cell, 44, 70, 20, 28, -78, -24, (EMBER_MID, GOLD_BRIGHT, GOLD_WHITE, (255, 255, 255, 255)),
                  max_alpha=215, fade=True, alpha_floor=0.6, taper=0.75)
        draw_glow(cell, 58, 57, 30, (255, 160, 55), 68)
        draw_star(fd, 88, 53, 4, core=GOLD_WHITE, arm=GOLD_BRIGHT, tip=EMBER_BRIGHT)
        draw_star(fd, 83, 63, 3, core=GOLD_WHITE, arm=EMBER_BRIGHT, tip=EMBER_MID)
        cell.alpha_composite(fx)
        draw_sparks(cell, 88, 56, 14, 11, phase, seed=302)
        draw_dust(cell, 14, 86, 6, seed=303, cols=(STONE_MID, STONE_LIGHT, EMBER_MID), alpha=130)
    elif f == 5:
        cell.alpha_composite(fx)
        _v_dash_slash(cell, 34, 92, 58, phase, strength=0.62)
        draw_glow(cell, 70, 57, 20, (255, 150, 50), 45)
        draw_sparks(cell, 87, 60, 12, 7, phase, seed=304)
        cell.alpha_composite(fx)
    elif f == 6:
        # sliding stop: skidding dust & embers
        cell.alpha_composite(fx)
        draw_dust(cell, 38, 85, 6, seed=305, alpha=160)
        draw_dust(cell, 27, 86, 6, seed=306, alpha=140)
        draw_dust(cell, 48, 86, 4, seed=307, alpha=120)
        for lx, ly, c in [(20, 86, STONE_LIGHT), (24, 84, STONE_MID), (30, 86, GOLD_MID), (42, 86, EMBER_MID),
                          (52, 85, STONE_LIGHT), (16, 84, STONE_MID)]:
            fd.point((lx, ly), fill=c)
        for k in range(3):
            fd.line((16 + k * 4, 87 - k, 22 + k * 4, 87 - k), fill=STONE_LIGHT)
        cell.alpha_composite(fx)
        draw_embers(cell, 38, 84, 16, 6, phase, [GOLD_BRIGHT, EMBER_MID, EMBER_BRIGHT], top=56, seed=308)
    elif f == 7:
        cell.alpha_composite(fx)
        draw_embers(cell, 44, 82, 20, 6, phase, [GOLD_BRIGHT, EMBER_MID, EMBER_BRIGHT], top=40, seed=309)
    else:
        cell.alpha_composite(fx)
    return cell


def _v_fire_wave_fx(cell, x0, progress, phase, height=27.0, strength=1.0, ground=86):
    w, h = cell.size
    crest_x = min(82.0, x0 + 26.0 * progress)
    tail_x = max(0.0, x0 - 4.0)
    if crest_x - tail_x < 3:
        return
    overlay = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    px = overlay.load()
    for x in range(int(tail_x), min(w, int(crest_x) + 2)):
        t = (x - tail_x) / (crest_x - tail_x)
        if t < 0:
            continue
        lip = 1.0 if t < 0.86 else max(0.0, (1.0 - t) / 0.14) ** 0.6
        hh = height * strength * (0.12 + 0.88 * t ** 1.6) * lip
        hh *= 0.86 + 0.14 * math.sin(x * 0.55 - phase * 1.4)
        top = ground - hh
        for y in range(max(0, int(top)), min(h, ground + 1)):
            rel = (ground - y) / max(1.0, hh)
            if rel > 0.88 and math.sin(x * 1.3 + phase * 2.2) > 0.3:
                continue
            if rel > 0.80:
                c = EMBER_MID
            elif rel > 0.58:
                c = EMBER_BRIGHT
            elif rel > 0.34:
                c = EMBER_CORE
            else:
                c = GOLD_WHITE if t > 0.45 else EMBER_CORE
            a = 235 if t > 0.25 else int(120 + 100 * t / 0.25)
            a = max(64, min(255, (a // 32) * 32))
            if a > px[x, y][3]:
                px[x, y] = (c[0], c[1], c[2], a)
    cell.alpha_composite(overlay)
    fx = new_layer(w, h)
    fd = ImageDraw.Draw(fx)
    for lag, hh_, w_, dx_ in [(0.0, height * 0.88, 11, 0.0), (0.9, height * 0.64, 9, -7.0), (1.8, height * 0.52, 8, -13.0)]:
        ph = phase + lag
        hgt = hh_ * strength * (0.82 + 0.18 * math.sin(ph))
        sway = 4.0 + 3.0 * math.sin(ph)
        flame_lobe(fd, crest_x + dx_ - 2, ground + 1, w_, hgt, sway, (EMBER_MID, EMBER_BRIGHT, EMBER_CORE, GOLD_WHITE))
    for k in range(5):
        u = (phase * 0.5 + k * 0.21) % 1.0
        fx_ = int(round(crest_x + 2 + u * 8))
        fy_ = int(round(ground - height * (0.35 + 0.5 * ((k * 0.37) % 1.0)) - u * 4))
        if 0 <= fx_ < w - 2 and 0 <= fy_ < h:
            fd.point((fx_, fy_), fill=GOLD_BRIGHT if k % 2 == 0 else EMBER_BRIGHT)
            if k % 2 == 0:
                fd.point((fx_ + 1, fy_), fill=EMBER_MID)
    cell.alpha_composite(fx)


def _v_fire_wave(f):
    phase = f * TAU / 8.0
    if f == 0:
        dx, lift, drop, lean, trail, angle, grip = 0, 0, 1, -1.0, 0.0, -76.0, (VCX + 12.0, 50.0)
        flame, back_hand, wave = 1.05, None, None
    elif f == 1:
        dx, lift, drop, lean, trail, angle, grip = 0, 0, 3, 2.0, 0.0, 14.0, (VCX + 8.0, 46.0)
        flame, back_hand, wave = 1.15, None, None
    elif f == 2:
        dx, lift, drop, lean, trail, angle, grip = 2, 0, 6, 6.0, -1.0, 76.0, (VCX + 2 + 13.0, 47.0)
        flame, back_hand, wave = 1.3, (VCX - 11.0, 46.0), None
    elif f == 3:
        dx, lift, drop, lean, trail, angle, grip = 2, 0, 6, 5.0, -1.0, 77.0, (VCX + 2 + 13.0, 47.0)
        flame, back_hand, wave = 1.35, (VCX - 13.0, 48.0), (57.0, 0.22, 0.75)
    elif f == 4:
        dx, lift, drop, lean, trail, angle, grip = 2, 0, 5, 3.0, -1.0, 78.0, (VCX + 2 + 13.0, 46.5)
        flame, back_hand, wave = 1.4, (VCX - 15.0, 46.0), (57.0, 0.62, 1.0)
    elif f == 5:
        dx, lift, drop, lean, trail, angle, grip = 2, 0, 5, 2.0, -1.0, 80.0, (VCX + 2 + 13.0, 46.0)
        flame, back_hand, wave = 1.3, (VCX - 16.0, 48.0), (57.0, 0.98, 1.05)
    elif f == 6:
        dx, lift, drop, lean, trail, angle, grip = 1, 0, 2, 1.0, 0.0, 33.0, (VCX + 1 + 9.0, 50.0)
        flame, back_hand, wave = 0.9, None, None
    else:
        dx, lift, drop, lean, trail, angle, grip = 0, 0, 0, 0.0, 0.0, -68.0, (VCX + 15.0, 56.0)
        flame, back_hand, wave = 0.8, None, None
    cell = _v_new_cell(shadow_x=46 if wave else 44, shadow_rx=21 if wave else 17)
    body = new_layer(VW, VH)
    info = _v_draw_figure(body, dx=dx, drop=drop, lift=lift, lean=lean, sway=-1.0 + lean * 0.4,
                          trail=trail, sword_angle=angle, grip=grip, flame=flame, flame_phase=phase * 1.4,
                          vent=1.0 if wave else 0.9, cracks=0.9, back_hand=back_hand,
                          back_bend=-6.0, arm_bend=3.5 if 2 <= f <= 5 else 5.0,
                          chains_sway=-lean * 0.8)
    cell.alpha_composite(add_outline(body))
    _v_apply_glows(cell, info, vent=1.0, sword_glow=1.05)
    sw = info["sword"]
    _v_sword_ember_fx(cell, sw, phase * 1.4, count=5, seed=80 + f)
    tip = sw["tip"]
    fx = new_layer(VW, VH)
    fd = ImageDraw.Draw(fx)
    if f == 2:
        # blade strikes stone: chips, sparks and a crack
        ix, iy = int(round(tip[0])), min(87, int(round(tip[1])))
        draw_star(fd, ix, iy - 4, 5, core=GOLD_WHITE, arm=GOLD_BRIGHT, tip=EMBER_BRIGHT)
        for cxp, cyp, c in [(ix - 9, iy - 6, STONE_LIGHT), (ix + 7, iy - 6, STONE_MID), (ix - 4, iy - 12, EMBER_BRIGHT),
                            (ix + 5, iy - 13, GOLD_BRIGHT), (ix - 13, iy - 2, STONE_MID), (ix + 11, iy - 3, STONE_LIGHT)]:
            fd.point((cxp, cyp), fill=c)
            if c in (STONE_LIGHT, STONE_MID):
                fd.point((cxp + 1, cyp + 1), fill=STONE_DARK)
        fd.line((ix - 8, 87, ix - 3, 87), fill=OUTLINE)
        fd.line((ix + 2, 87, ix + 9, 87), fill=OUTLINE)
        fd.point((ix - 5, 86), fill=EMBER_MID)
        fd.point((ix + 4, 86), fill=EMBER_BRIGHT)
        cell.alpha_composite(fx)
        draw_glow(cell, ix, iy - 3, 14, (255, 190, 80), 70)
        draw_dust(cell, ix - 10, 87, 5, seed=310, alpha=140)
        draw_dust(cell, ix + 6, 87, 4, seed=311, alpha=130)
    elif f == 3:
        cell.alpha_composite(fx)
        x0, prog, ht = wave
        _v_fire_wave_fx(cell, x0, prog, phase, height=24.0, strength=ht)
        draw_glow(cell, 68, 80, 16, (255, 160, 50), 60)
        draw_sparks(cell, 68, 84, 10, 6, phase, seed=312)
        draw_dust(cell, 56, 87, 4, seed=313, alpha=120)
    elif f == 4:
        cell.alpha_composite(fx)
        x0, prog, ht = wave
        _v_fire_wave_fx(cell, x0, prog, phase, height=28.0, strength=ht)
        _v_fire_wave_fx(cell, x0 - 6, prog * 0.6, phase + 1.8, height=13.0, strength=0.75)
        crisp_ring(cell, 72, 86, 20, 5, 2.0, GOLD_BRIGHT, EMBER_BRIGHT, alpha=185, phase=phase, dash=0.28, gap=0.1)
        draw_glow(cell, 76, 78, 22, (255, 170, 60), 72)
        draw_sparks(cell, 76, 80, 13, 8, phase, seed=314)
    elif f == 5:
        cell.alpha_composite(fx)
        x0, prog, ht = wave
        _v_fire_wave_fx(cell, x0, min(1.0, prog), phase, height=29.0, strength=ht)
        _v_fire_wave_fx(cell, x0 - 10, 0.75, phase + 1.5, height=13.0, strength=0.7)
        crisp_ring(cell, 72, 85, 19, 5, 1.8, EMBER_BRIGHT, GOLD_BRIGHT, alpha=160, phase=phase + 1.0, dash=0.35, gap=0.12)
        draw_glow(cell, 84, 76, 24, (255, 170, 60), 75)
        draw_sparks(cell, 82, 78, 15, 9, phase, seed=315)
        draw_embers(cell, 82, 84, 14, 9, phase, [GOLD_BRIGHT, EMBER_BRIGHT, EMBER_CORE, EMBER_MID], top=52, seed=316)
    elif f == 6:
        cell.alpha_composite(fx)
        _v_fire_wave_fx(cell, 76, 0.55, phase, height=11.0, strength=0.55)
        draw_dust(cell, 62, 86, 5, seed=317, alpha=120)
        for ex, ey, c in [(66, 80, EMBER_BRIGHT), (74, 84, EMBER_MID), (84, 82, GOLD_MID), (58, 84, EMBER_MID)]:
            fd.point((ex, ey), fill=c)
        cell.alpha_composite(fx)
        draw_embers(cell, 72, 82, 16, 7, phase, [GOLD_BRIGHT, EMBER_BRIGHT, EMBER_MID], top=40, seed=318)
    elif f == 7:
        cell.alpha_composite(fx)
        draw_embers(cell, 60, 84, 18, 5, phase, [GOLD_BRIGHT, EMBER_MID], top=48, seed=319)
    else:
        cell.alpha_composite(fx)
    return cell


def _v_crown_on_ground(d, x, y, tilt, burning=0.0, cracks=1.0):
    """Charred miter lying / falling, drawn as if its head-anchor is at (x, y)."""
    return _v_miter(d, x, y, tilt=tilt, burning=burning, cracks=cracks, vent=0.1)


def _v_ember_column(cell, base_x, base_y, phase, intensity=1.0, height=52.0, width=20.0, seed=0):
    w, h = cell.size
    ov = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    od = ImageDraw.Draw(ov)
    a_outer = acol(EMBER_MID, 205)
    a_mid = acol(EMBER_BRIGHT, 225)
    a_in = acol(EMBER_CORE, 240)
    a_core = acol(GOLD_WHITE, 245)
    cols = (a_outer, a_mid, a_in, a_core)
    for i, (dx_, ws, hs, lag) in enumerate([(0.0, 1.0, 1.0, 0.0), (-0.34, 0.64, 0.74, 1.4), (0.34, 0.62, 0.68, 2.5),
                                            (-0.12, 0.52, 0.88, 3.6), (0.18, 0.44, 0.56, 4.4)]):
        ph = phase + lag + seed
        hh = height * intensity * hs * (0.82 + 0.18 * math.sin(ph)) * (1.0 - i * 0.05)
        sway = math.sin(ph) * width * 0.30 + 2.0
        flame_lobe(od, base_x + dx_ * width, base_y, width * ws, hh, sway, cols)
    cell.alpha_composite(ov)
    draw_embers(cell, base_x, base_y - 4, width * 0.9, int(9 * intensity) + 3, phase, [GOLD_BRIGHT, EMBER_BRIGHT, GOLD_WHITE, BONE_LIGHT, EMBER_CORE],
                top=max(2.0, base_y - height * 1.15), seed=400 + seed)


def _v_death(f):
    phase = f * TAU / 8.0
    rng = random.Random(900 + f)
    cell = _v_new_cell(shadow_x=44, shadow_rx=18)
    if f == 0:
        pos = dict(drop=3, lift=0, lean=-3.0, sword_angle=-55.0, grip=(VCX + 14.0, 54.0), flame=0.85,
                   crown_tilt=-6.0, burning=0.25, vent=0.65)
        body = new_layer(VW, VH)
        info = _v_draw_figure(body, drop=3, lean=-3.0, sword_angle=-55.0, grip=(VCX + 14.0, 54.0),
                              flame=0.85, flame_phase=phase, vent=0.65, cracks=1.0, burning=0.25,
                              crown_tilt=-6.0, ember_hem=0.3)
        cell.alpha_composite(add_outline(body))
        _v_apply_glows(cell, info, vent=0.65, sword_glow=0.8, burning=0.25)
        _v_crown_fire(cell, info, 0.25, phase)
        _v_sword_ember_fx(cell, info["sword"], phase, count=4, seed=90)
        fx = new_layer(VW, VH)
        fd = ImageDraw.Draw(fx)
        hx_, hy_ = info["hx"], info["hy"]
        for dx_, dy_ in [(-2, 6), (3, 10), (-4, 14), (1, 19), (5, 7)]:
            fd.line((hx_ + dx_ - 1, hy_ + dy_, hx_ + dx_ + 1, hy_ + dy_ + 2), fill=GOLD_BRIGHT)
            fd.point((int(hx_ + dx_), int(hy_ + dy_)), fill=GOLD_WHITE)
        cell.alpha_composite(fx)
        draw_glow(cell, info["bx"], info["top_y"] + 14, 20, (255, 190, 80), 50)
        draw_sparks(cell, info["bx"] + 2, info["top_y"] + 12, 17, 7, phase, seed=410)
        draw_embers(cell, VCX + 2, 82, 22, 9, phase, [GOLD_BRIGHT, EMBER_BRIGHT, EMBER_CORE, EMBER_MID], top=16, seed=411)
        return cell
    if f == 1:
        body = new_layer(VW, VH)
        info = _v_draw_figure(body, drop=11, lean=4.0, sword_angle=62.0, grip=(VCX + 11.0, 50.0),
                              flame=0.6, flame_phase=phase * 1.2, vent=0.45, cracks=1.0, burning=0.5,
                              crown_tilt=10.0, back_hand=(VCX - 12.0, 66.0), back_bend=-5.0, ember_hem=0.8)
        cell.alpha_composite(add_outline(body))
        _v_apply_glows(cell, info, vent=0.45, sword_glow=0.6, burning=0.5)
        _v_crown_fire(cell, info, 0.5, phase)
        _v_sword_ember_fx(cell, info["sword"], phase * 1.2, count=4, seed=91)
        # flames eating the robe hem
        fx = new_layer(VW, VH)
        fd = ImageDraw.Draw(fx)
        draw_flame_cluster(fd, VCX - 2, 86, 26, 15, phase + 0.5, (EMBER_MID, EMBER_BRIGHT, EMBER_CORE, GOLD_WHITE), n_lobes=3)
        draw_flame_cluster(fd, VCX + 12, 86, 14, 11, phase + 2.0, (EMBER_MID, EMBER_BRIGHT, EMBER_CORE, GOLD_WHITE), n_lobes=2)
        cell.alpha_composite(fx)
        draw_embers(cell, VCX + 2, 82, 24, 12, phase, [GOLD_BRIGHT, EMBER_BRIGHT, EMBER_CORE, EMBER_MID, GOLD_WHITE], top=8, seed=412)
        draw_sparks(cell, info["bx"], info["hy"] - 4, 14, 6, phase, seed=413)
        return cell
    if f == 2:
        # kneeling body begins to crumble; croun lifts off
        body = new_layer(VW, VH)
        info = _v_draw_figure(body, drop=13, lean=5.0, sword_angle=58.0, grip=(VCX + 11.0, 50.0),
                              flame=0.45, flame_phase=phase * 1.2, vent=0.3, cracks=1.0, burning=0.6,
                              crown_tilt=16.0, draw_crown=False, back_hand=(VCX - 11.0, 68.0),
                              back_bend=-5.0, erode=10.0, ember_hem=1.0)
        hx_, hy_ = info["hx"], info["hy"]
        tip = _v_crown_on_ground(ImageDraw.Draw(body), hx_ - 1.0, hy_ - 4.0, tilt=24.0, burning=0.7, cracks=1.0)
        cell.alpha_composite(add_outline(body))
        _v_apply_glows(cell, info, vent=0.3, sword_glow=0.5, burning=0.6)
        _v_crown_fire(cell, {"crown_tip": tip}, 0.65, phase)
        draw_glow(cell, tip[0], tip[1] + 2, 14, (255, 190, 80), 70)
        fx = new_layer(VW, VH)
        fd = ImageDraw.Draw(fx)
        draw_flame_cluster(fd, VCX - 2, 86, 28, 19, phase + 0.4, (EMBER_MID, EMBER_BRIGHT, EMBER_CORE, GOLD_WHITE), n_lobes=3)
        draw_flame_cluster(fd, VCX + 14, 86, 18, 15, phase + 2.1, (EMBER_MID, EMBER_BRIGHT, EMBER_CORE, GOLD_WHITE), n_lobes=2)
        draw_flame_cluster(fd, VCX - 14, 86, 12, 11, phase + 3.4, (EMBER_MID, EMBER_BRIGHT, EMBER_CORE, GOLD_WHITE), n_lobes=2)
        cell.alpha_composite(fx)
        draw_dust(cell, VCX + 24, 86, 5, seed=414, alpha=130)
        draw_embers(cell, VCX + 2, 82, 26, 14, phase, [GOLD_BRIGHT, EMBER_BRIGHT, EMBER_CORE, EMBER_MID, GOLD_WHITE], top=4, seed=415)
        return cell
    if f == 3:
        # body disintegrating; crown tumbling away; sword slipping
        body = new_layer(VW, VH)
        info = _v_draw_figure(body, drop=11, lean=4.0, sword_angle=22.0, grip=(VCX + 10.0, 68.0),
                              flame=0.35, flame_phase=phase, vent=0.15, cracks=1.0, burning=0.7,
                              crown_tilt=40.0, draw_crown=False, back_hand=None, back_hand_visible=False,
                              erode=24.0, ember_hem=1.0, arm_bend=5.0)
        tipc = _v_crown_on_ground(ImageDraw.Draw(body), 44.0, 42.0, tilt=-55.0, burning=0.8, cracks=1.0)
        # scattered charred robe/armor scraps
        for sx_, sy_, w_, h_, ang_, c1, c2 in [
            (16, 68, 7, 5, -25, CLOTH_MID, CLOTH_LIGHT), (57, 74, 8, 5, 30, CLOTH_DARK, CLOTH_MID),
            (22, 78, 6, 4, 15, CRIMSON_DARK, CRIMSON_MID), (52, 66, 6, 5, -40, CLOTH_DARK, CLOTH_MID),
            (34, 78, 6, 4, 60, CLOTH_MID, CLOTH_LIGHT)]:
            rpoly(ImageDraw.Draw(body), sx_, sy_, ang_, [(-w_, -h_ * 0.5), (w_, -h_ * 0.3), (w_ * 0.7, h_ * 0.5), (-w_ * 0.8, h_ * 0.4)], c1)
            p1 = P(sx_, sy_, ang_, -w_ * 0.6, -h_ * 0.2)
            p2 = P(sx_, sy_, ang_, w_ * 0.4, -h_ * 0.1)
            ImageDraw.Draw(body).line([p1, p2], fill=c2)
        cell.alpha_composite(add_outline(body))
        draw_glow(cell, tipc[0], tipc[1] + 3, 14, (255, 190, 80), 70)
        _v_crown_fire(cell, {"crown_tip": tipc}, 0.75, phase)
        _v_ember_column(cell, 42, 86, phase, intensity=0.85, height=46.0, width=19.0, seed=1)
        draw_embers(cell, VCX + 4, 84, 26, 14, phase + 0.8, [GOLD_BRIGHT, EMBER_BRIGHT, EMBER_CORE, EMBER_MID, GOLD_WHITE], top=4, seed=416)
        return cell
    if f == 4:
        # mostly a soaring column of cinders; crown falls further
        body = new_layer(VW, VH)
        d = ImageDraw.Draw(body)
        # few residual robe scraps tumbling in the updraft
        for sx_, sy_, w_, h_, ang_, c1, c2 in [
            (22, 64, 6, 5, -35, CLOTH_MID, CLOTH_LIGHT), (58, 58, 6, 5, 40, CLOTH_DARK, CLOTH_MID),
            (34, 48, 5, 4, 20, CRIMSON_DARK, CRIMSON_MID), (50, 72, 6, 4, -20, CLOTH_DARK, CLOTH_MID)]:
            rpoly(ImageDraw.Draw(body), sx_, sy_, ang_, [(-w_, -h_ * 0.5), (w_, -h_ * 0.3), (w_ * 0.7, h_ * 0.5), (-w_ * 0.8, h_ * 0.4)], c1)
            p1 = P(sx_, sy_, ang_, -w_ * 0.6, -h_ * 0.2)
            p2 = P(sx_, sy_, ang_, w_ * 0.4, -h_ * 0.1)
            d.line([p1, p2], fill=c2)
        tipc = _v_crown_on_ground(ImageDraw.Draw(body), 40.0, 48.0, tilt=-100.0, burning=0.55, cracks=1.0)
        cell.alpha_composite(add_outline(body))
        _v_crown_fire(cell, {"crown_tip": tipc}, 0.45, phase)
        draw_glow(cell, tipc[0], tipc[1] + 2, 11, (255, 190, 80), 50)
        _v_ember_column(cell, 42, 86, phase + 0.8, intensity=1.05, height=66.0, width=22.0, seed=2)
        draw_glow(cell, 42, 70, 26, (255, 160, 56), 62)
        draw_embers(cell, 42, 84, 28, 16, phase + 1.2, [GOLD_BRIGHT, EMBER_BRIGHT, EMBER_CORE, EMBER_MID, GOLD_WHITE], top=2, seed=417)
        return cell
    if f == 5:
        # embers thinning, crown near the stones
        body = new_layer(VW, VH)
        d = ImageDraw.Draw(body)
        # small golden ash heap
        d.ellipse((24, 82, 56, 88), fill=STONE_DARK)
        d.ellipse((26, 81, 54, 86), fill=BONE_DARK)
        d.ellipse((30, 81, 47, 85), fill=BONE_MID)
        d.ellipse((33, 81, 41, 83), fill=BONE_LIGHT)
        for _ in range(12):
            ax = rng.randint(28, 52)
            ay = rng.randint(82, 87)
            d.point((ax, ay), fill=rng.choice([BONE_LIGHT, GOLD_MID, STONE_MID, BONE_DARK, EMBER_MID]))
        tipc = _v_crown_on_ground(ImageDraw.Draw(body), 56.0, 66.0, tilt=-108.0, burning=0.35, cracks=1.0)
        cell.alpha_composite(add_outline(body))
        _v_crown_fire(cell, {"crown_tip": tipc}, 0.28, phase)
        draw_glow(cell, tipc[0], tipc[1] + 2, 9, (255, 190, 80), 36)
        _v_ember_column(cell, 42, 86, phase + 1.5, intensity=0.52, height=50.0, width=16.0, seed=3)
        draw_embers(cell, 42, 82, 24, 10, phase + 1.6, [GOLD_BRIGHT, EMBER_BRIGHT, EMBER_CORE, EMBER_MID], top=4, seed=418)
        return cell
    if f == 6:
        # crown strikes the ground; last plume gutters out
        body = new_layer(VW, VH)
        d = ImageDraw.Draw(body)
        d.ellipse((22, 81, 58, 88), fill=STONE_DARK)
        d.ellipse((24, 80, 56, 86), fill=BONE_DARK)
        d.ellipse((29, 80, 48, 85), fill=BONE_MID)
        d.ellipse((33, 80, 42, 83), fill=BONE_LIGHT)
        for _ in range(14):
            ax = rng.randint(25, 55)
            ay = rng.randint(81, 87)
            d.point((ax, ay), fill=rng.choice([BONE_LIGHT, GOLD_MID, STONE_MID, BONE_DARK, EMBER_MID, GOLD_BRIGHT]))
        tipc = _v_crown_on_ground(ImageDraw.Draw(body), 55.0, 76.0, tilt=-101.0, burning=0.15, cracks=1.0)
        cell.alpha_composite(add_outline(body))
        draw_glow(cell, tipc[0], tipc[1] + 2, 8, (255, 190, 80), 28)
        fx = new_layer(VW, VH)
        fd = ImageDraw.Draw(fx)
        for i, (dx_, w_, h_, lag) in enumerate([(-4, 9, 13, 0.0), (5, 8, 10, 1.7), (0, 7, 9, 3.0)]):
            ph = phase + lag
            flame_lobe(fd, 42 + dx_, 76, w_, h_ * (0.8 + 0.25 * math.sin(ph)), math.sin(ph) * 2.2, (EMBER_MID, EMBER_BRIGHT, EMBER_CORE, GOLD_WHITE))
        cell.alpha_composite(fx)
        draw_dust(cell, 18, 86, 5, seed=419, alpha=120)
        draw_embers(cell, 40, 78, 22, 9, phase + 2.0, [GOLD_BRIGHT, EMBER_BRIGHT, EMBER_CORE, EMBER_MID], top=8, seed=420)
        return cell
    # f == 7: resting crown, ash heap and last rising cinders
    body = new_layer(VW, VH)
    d = ImageDraw.Draw(body)
    d.ellipse((20, 81, 60, 88), fill=STONE_DARK)
    d.ellipse((22, 80, 58, 86), fill=BONE_DARK)
    d.ellipse((28, 80, 50, 85), fill=BONE_MID)
    d.ellipse((32, 80, 43, 83), fill=BONE_LIGHT)
    for _ in range(16):
        ax = rng.randint(24, 57)
        ay = rng.randint(81, 87)
        d.point((ax, ay), fill=rng.choice([BONE_LIGHT, GOLD_MID, STONE_MID, BONE_DARK, EMBER_MID, GOLD_BRIGHT]))
    # charred cloth rags beside the fallen crown, then the crown resting on top
    d.polygon([(56, 84), (64, 82), (67, 85), (59, 87)], fill=CLOTH_DARK)
    d.line((57, 85, 64, 83), fill=CLOTH_MID)
    tipc = _v_crown_on_ground(ImageDraw.Draw(body), 53.0, 77.5, tilt=-104.0, burning=0.0, cracks=0.9)
    cell.alpha_composite(add_outline(body))
    draw_glow(cell, 44, 83, 12, (255, 190, 80), 34)
    fx = new_layer(VW, VH)
    fd = ImageDraw.Draw(fx)
    # faint last cinders
    for i, (sx, s0, sp) in enumerate([(42, 0.0, 0.9), (36, 1.8, 0.7), (48, 3.4, 1.1), (31, 4.9, 0.8), (52, 2.6, 0.6)]):
        u = (phase / TAU * sp + s0 / TAU) % 1.0
        ex = int(round(sx + math.sin(phase + i * 1.9) * 3 * (0.4 + u)))
        ey = int(round(79 - u * 34))
        if 0 <= ex < VW and 0 <= ey < VH:
            fd.point((ex, ey), fill=GOLD_BRIGHT if u < 0.4 else (EMBER_BRIGHT if u < 0.75 else EMBER_MID))
            if u < 0.3:
                fd.point((ex + 1, ey), fill=EMBER_MID)
    draw_star(fd, 44, 80, 2, core=GOLD_WHITE, arm=GOLD_BRIGHT, tip=GOLD_MID)
    cell.alpha_composite(fx)
    draw_embers(cell, 42, 80, 20, 7, phase + 2.4, [GOLD_BRIGHT, EMBER_BRIGHT, EMBER_CORE, EMBER_MID], top=34, seed=421)
    return cell


def build_vaelor():
    sheet = new_sheet(VW, VH, 8, 9)
    rows = [
        (0, 6, _v_idle),
        (1, 6, _v_walk),
        (2, 8, _v_censer_combo),
        (3, 8, _v_thrust),
        (4, 8, _v_overhead_slam),
        (5, 8, _v_phase_transition),
        (6, 8, _v_dash_cleave),
        (7, 8, _v_fire_wave),
        (8, 8, _v_death),
    ]
    for row, count, fn in rows:
        for f in range(count):
            cell = fn(f)
            sheet.alpha_composite(cell, (f * VW, row * VH))
    return sheet

# ===========================================================================
# OUTPUT + VERIFICATION
# ===========================================================================

SHEET_SPECS = {
    "bell_keeper": {
        "dir": ("assets", "sprites", "bosses"),
        "cell": (80, 80),
        "cols": 8,
        "rows": 7,
        "frames": [6, 6, 8, 8, 8, 4, 8],
        "builder": build_bell_keeper,
    },
    "vaelor": {
        "dir": ("assets", "sprites", "bosses"),
        "cell": (96, 96),
        "cols": 8,
        "rows": 9,
        "frames": [6, 6, 8, 8, 8, 8, 8, 8, 8],
        "builder": build_vaelor,
    },
    "tileset": {
        "dir": ("assets", "sprites", "world"),
        "cell": (32, 32),
        "cols": 8,
        "rows": 4,
        "frames": [8, 8, 8, 8],
        "builder": build_tileset,
    },
    "props": {
        "dir": ("assets", "sprites", "world"),
        "cell": (48, 48),
        "cols": 8,
        "rows": 4,
        "frames": [8, 8, 8, 8],
        "builder": build_props,
    },
}


def sheet_path(name):
    spec = SHEET_SPECS[name]
    return ROOT.joinpath(*spec["dir"]) / f"{name}.png"


def verify_sheet(name, img):
    spec = SHEET_SPECS[name]
    cw, ch = spec["cell"]
    cols, rows = spec["cols"], spec["rows"]
    frames = spec["frames"]
    expected_size = (cw * cols, ch * rows)
    assert img.size == expected_size, f"{name}: size {img.size} != {expected_size}"
    assert img.mode == "RGBA", f"{name}: mode {img.mode} != RGBA"
    total = 0
    for r in range(rows):
        assert len(frames) > r
        for c in range(cols):
            cell = img.crop((c * cw, r * ch, (c + 1) * cw, (r + 1) * ch))
            bbox = cell.getbbox()
            if c < frames[r]:
                assert bbox is not None, f"{name}: empty expected frame row {r} col {c}"
                alpha_hist = cell.getchannel("A").histogram()
                opaque = sum(alpha_hist[160:])
                assert opaque > (cw * ch * 0.01), f"{name}: frame r{r} c{c} nearly empty ({opaque}px)"
                total += 1
            else:
                assert bbox is None, f"{name}: leftover pixels in unused frame r{r} c{c}: {bbox}"
    color_list = img.getcolors(maxcolors=cw * ch * cols * rows)
    colors = len(color_list) if color_list is not None else cw * ch * cols * rows
    print(f"  [ok] {name}.png  {img.width}x{img.height} RGBA  {cols}x{rows} cells of {cw}x{ch}  "
          f"{total} populated frames/cells, {colors} unique RGBA colors")


def main():
    for name, spec in SHEET_SPECS.items():
        path = sheet_path(name)
        path.parent.mkdir(parents=True, exist_ok=True)
        img = spec["builder"]()
        img.save(path, "PNG")
    print("Generated boss/world sprite sheets:")
    for name in SHEET_SPECS:
        path = sheet_path(name)
        with Image.open(path) as img:
            img.load()
            verify_sheet(name, img)
        print(f"       -> {path.relative_to(ROOT)}")
    print("All boss, tileset and prop sheets verified.")


if __name__ == "__main__":
    main()
