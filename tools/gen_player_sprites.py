#!/usr/bin/env python3
"""Generate assets/sprites/player.png — the Ashen Knight player sprite sheet.

Grid: 64x64 cells, 8 columns x 12 rows (512x768), RGBA, facing RIGHT.
Rows:
  0 Idle(6) 1 Run(8) 2 Roll(6) 3 Attack1(6) 4 Attack2(6) 5 Attack3(8)
  6 HeavyAttack(8) 7 Block(4) 8 Parry(5) 9 EstusDrink(6) 10 Hurt(4) 11 Death(6)
"""
from __future__ import annotations

import math
import os
import sys

from PIL import Image, ImageDraw

TOOLS_DIR = os.path.dirname(os.path.abspath(__file__))
ROOT_DIR = os.path.dirname(TOOLS_DIR)
sys.path.insert(0, TOOLS_DIR)

from palette import (  # noqa: E402
    OUTLINE, VOID_DARK, SHADOW, SHADOW_SOFT,
    STONE_DEEP, STONE_DARK, STONE_MID, STONE_LIGHT, STONE_HIGH,
    IRON_DARK, IRON_MID, IRON_LIGHT, STEEL_BRIGHT, STEEL_WHITE,
    BRONZE_DARK, BRONZE_MID, GOLD_MID, GOLD_BRIGHT, GOLD_WHITE,
    BLOOD_DEEP, CRIMSON_DARK, CRIMSON_MID, CRIMSON_HIGH,
    EMBER_DARK, EMBER_MID, EMBER_BRIGHT, EMBER_CORE,
    BONE_DARK, BONE_MID, BONE_LIGHT, HOLLOW_DARK, HOLLOW_MID,
    CLOTH_DARK, CLOTH_MID, CLOTH_LIGHT,
    FOG_PALE, new_sheet, paste_cell, add_outline, draw_shadow,
    draw_glow, draw_arc_smear,
)

W = H = 64
GROUND_Y = 55.0
SHADOW_CX, SHADOW_CY = 32, 56
ARM_L1, ARM_L2 = 5.5, 5.5
LEG_L1, LEG_L2 = 8.0, 8.5
BOOT_H = 2.5

# ---------------------------------------------------------------------------
# Small math helpers
# ---------------------------------------------------------------------------

def rad(deg: float) -> float:
    return math.radians(deg)


def vadd(a, b):
    return (a[0] + b[0], a[1] + b[1])


def vsub(a, b):
    return (a[0] - b[0], a[1] - b[1])


def vmul(a, s):
    return (a[0] * s, a[1] * s)


def vlen(a):
    return math.hypot(a[0], a[1])


def vnorm(a):
    l = math.hypot(a[0], a[1])
    if l < 1e-9:
        return (1.0, 0.0)
    return (a[0] / l, a[1] / l)


def lerp(a, b, t):
    return a + (b - a) * t


def lerp2(a, b, t):
    return (a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t)


def rot_pt(p, c, deg):
    """Rotate p around c by deg (clockwise positive in screen coords)."""
    r = math.radians(deg)
    cs, sn = math.cos(r), math.sin(r)
    dx, dy = p[0] - c[0], p[1] - c[1]
    return (c[0] + dx * cs - dy * sn, c[1] + dx * sn + dy * cs)


def rot_vec(v, deg):
    r = math.radians(deg)
    cs, sn = math.cos(r), math.sin(r)
    return (v[0] * cs - v[1] * sn, v[0] * sn + v[1] * cs)


def ik2(a, b, l1, l2, bend=1):
    """Two-bone IK. Returns (joint, clamped_end). bend=+1 bends toward +x for a downward limb."""
    dx, dy = b[0] - a[0], b[1] - a[1]
    d = math.hypot(dx, dy)
    if d < 1e-6:
        return (a[0] + (0.7 * l1 if bend >= 0 else -0.7 * l1), a[1] + 0.7 * l1), b
    dc = max(abs(l1 - l2) + 0.05, min(d, l1 + l2 - 0.08))
    base = math.atan2(dy, dx)
    cos_a = (l1 * l1 + dc * dc - l2 * l2) / (2 * l1 * dc)
    cos_a = max(-1.0, min(1.0, cos_a))
    ang = base - bend * math.acos(cos_a)
    joint = (a[0] + l1 * math.cos(ang), a[1] + l1 * math.sin(ang))
    end = (a[0] + dx / d * dc, a[1] + dy / d * dc)
    return joint, end


def ellipse_pts(cx, cy, rx, ry, rot=0.0, n=16):
    pts = []
    r = math.radians(rot)
    cs, sn = math.cos(r), math.sin(r)
    for i in range(n):
        a = 2 * math.pi * i / n
        x = rx * math.cos(a)
        y = ry * math.sin(a)
        pts.append((cx + x * cs - y * sn, cy + x * sn + y * cs))
    return pts


def arc_band(d, cx, cy, r_in, r_out, a0, a1, fill, steps=None):
    """Annular sector polygon (degrees, clockwise positive)."""
    if steps is None:
        steps = max(4, int(abs(a1 - a0) / 12) + 2)
    outer = []
    inner = []
    for i in range(steps + 1):
        a = math.radians(lerp(a0, a1, i / steps))
        outer.append((cx + r_out * math.cos(a), cy + r_out * math.sin(a)))
        inner.append((cx + r_in * math.cos(a), cy + r_in * math.sin(a)))
    d.polygon(outer + inner[::-1], fill=fill)


# ---------------------------------------------------------------------------
# Palette bundles
# ---------------------------------------------------------------------------

NEAR = {'main': IRON_MID, 'light': IRON_LIGHT, 'bright': STEEL_BRIGHT, 'dark': IRON_DARK}
FAR = {'main': IRON_DARK, 'light': IRON_MID, 'bright': IRON_LIGHT, 'dark': STONE_DEEP}


# ---------------------------------------------------------------------------
# Armor pieces
# ---------------------------------------------------------------------------

def draw_limb_seg(d, a, b, wa, wb, pal):
    """Armored limb segment with highlight on the front/top edge and dark back edge."""
    u = vnorm(vsub(b, a))
    n = (-u[1], u[0])  # for downward limb points left/back; highlight uses -n
    hx, hy = -n[0], -n[1]

    def pt(p, s_side, w):
        return (p[0] + s_side[0] * w, p[1] + s_side[1] * w)

    # main body
    quad = [
        (a[0] + n[0] * wa / 2, a[1] + n[1] * wa / 2),
        (a[0] - n[0] * wa / 2, a[1] - n[1] * wa / 2),
        (b[0] - n[0] * wb / 2, b[1] - n[1] * wb / 2),
        (b[0] + n[0] * wb / 2, b[1] + n[1] * wb / 2),
    ]
    d.polygon(quad, fill=pal['main'])
    # dark strip along +n edge
    da = min(1.35, wa * 0.32)
    db = min(1.35, wb * 0.32)
    d.polygon([
        (a[0] + n[0] * wa / 2, a[1] + n[1] * wa / 2),
        (a[0] + n[0] * (wa / 2 - da), a[1] + n[1] * (wa / 2 - da)),
        (b[0] + n[0] * (wb / 2 - db), b[1] + n[1] * (wb / 2 - db)),
        (b[0] + n[0] * wb / 2, b[1] + n[1] * wb / 2),
    ], fill=pal['dark'])
    # highlight strip along -n edge
    ha = min(1.5, wa * 0.34)
    hb = min(1.5, wb * 0.34)
    d.polygon([
        (a[0] - n[0] * wa / 2, a[1] - n[1] * wa / 2),
        (a[0] - n[0] * (wa / 2 - ha), a[1] - n[1] * (wa / 2 - ha)),
        (b[0] - n[0] * (wb / 2 - hb), b[1] - n[1] * (wb / 2 - hb)),
        (b[0] - n[0] * wb / 2, b[1] - n[1] * wb / 2),
    ], fill=pal['light'])


def draw_leg(d, hipj, spec, near=True):
    pal = NEAR if near else FAR
    boot_main = pal['main']
    sole = pal['dark']
    boot_hi = pal['light']
    if 'knee' in spec:
        knee = spec['knee']
        ankle = spec['ankle']
        toe = spec.get('toe')
    else:
        foot = spec['foot']
        bend = spec.get('bend', 1)
        ankle = (foot[0], foot[1] - BOOT_H)
        knee, ankle = ik2(hipj, ankle, LEG_L1, LEG_L2, bend)
        toe = None
    # thigh
    draw_limb_seg(d, hipj, knee, 5.4, 4.8, pal)
    # shin / greave
    draw_limb_seg(d, knee, ankle, 4.6, 3.7, pal)
    if toe is not None:
        # boot lying / pointing toward explicit toe
        tv = vsub(toe, ankle)
        tl = vlen(tv)
        if tl > 0.5:
            tdir = vnorm(tv)
            # short thick boot segment + rounded toe
            draw_limb_seg(d, vadd(ankle, vmul(tdir, -0.4)), toe, 4.0, 3.6, {'main': boot_main, 'light': boot_hi, 'dark': sole, 'bright': pal['bright']})
            d.ellipse((toe[0] - 2.0, toe[1] - 2.0, toe[0] + 2.0, toe[1] + 2.0), fill=boot_main)
    else:
        ax, ay = ankle
        boot = [
            (ax - 2.5, ay - 1.7), (ax + 1.8, ay - 1.9), (ax + 4.3, ay - 0.2),
            (ax + 5.0, ay + 2.5), (ax - 2.7, ay + 2.5),
        ]
        d.polygon(boot, fill=boot_main)
        # sole
        d.polygon([(ax - 2.7, ay + 1.6), (ax + 4.9, ay + 1.6), (ax + 5.0, ay + 2.5), (ax - 2.7, ay + 2.5)], fill=sole)
        # instep highlight
        d.polygon([(ax - 1.9, ay - 1.4), (ax + 1.7, ay - 1.6), (ax + 3.7, ay - 0.2), (ax + 4.0, ay + 0.7), (ax + 0.6, ay + 0.3), (ax - 1.6, ay - 0.2)], fill=boot_hi)
        if near:
            d.point((int(round(ax + 2.6)), int(round(ay - 0.4))), fill=pal['bright'])
            d.point((int(round(ax + 3.2)), int(round(ay - 0.1))), fill=pal['bright'])
    # knee cop (poleyn)
    kx, ky = knee
    d.ellipse((kx - 2.8, ky - 2.8, kx + 2.8, ky + 2.8), fill=pal['main'])
    d.ellipse((kx - 1.4, ky - 2.6, kx + 2.8, ky + 0.9), fill=pal['light'])
    d.ellipse((kx + 0.2, ky - 1.9, kx + 1.9, ky - 0.2), fill=pal['bright'])
    # dark bottom edge of cop
    d.line([(kx - 2.4, ky + 1.4), (kx, ky + 2.7), (kx + 2.3, ky + 1.5)], fill=pal['dark'], width=1)


def draw_arm(d, shoulder, hand, bend=1, near=True):
    pal = NEAR if near else FAR
    elbow, hand_eff = ik2(shoulder, hand, ARM_L1, ARM_L2, bend)
    draw_limb_seg(d, shoulder, elbow, 4.3, 3.9, pal)
    draw_limb_seg(d, elbow, hand_eff, 3.9, 3.4, pal)
    # elbow couter
    d.ellipse((elbow[0] - 2.0, elbow[1] - 2.0, elbow[0] + 2.0, elbow[1] + 2.0), fill=pal['main'])
    d.ellipse((elbow[0] - 0.6, elbow[1] - 1.8, elbow[0] + 1.6, elbow[1] + 0.4), fill=pal['light'])
    # gauntlet
    hx, hy = hand_eff
    d.ellipse((hx - 2.5, hy - 2.5, hx + 2.5, hy + 2.5), fill=pal['main'])
    d.ellipse((hx - 0.8, hy - 2.3, hx + 2.3, hy + 0.8), fill=pal['light'])
    d.ellipse((hx + 0.3, hy - 1.6, hx + 1.8, hy - 0.1), fill=pal['bright'])
    d.line([(hx - 2.2, hy + 1.2), (hx - 0.2, hy + 2.4), (hx + 2.0, hy + 1.4)], fill=pal['dark'], width=1)
    return hand_eff


# ---------------------------------------------------------------------------
# Cloak (tattered crimson-ash flowing ribbon)
# ---------------------------------------------------------------------------

def draw_cloak(d, top, ctrl, hem, w_top=5.6, w_hem=10.0, phase=0.0):
    p0, p1, p2 = top, ctrl, hem
    n = 10
    centers, perps, widths = [], [], []
    for i in range(n):
        t = i / (n - 1)
        mt = 1 - t
        c = (
            mt * mt * p0[0] + 2 * mt * t * p1[0] + t * t * p2[0],
            mt * mt * p0[1] + 2 * mt * t * p1[1] + t * t * p2[1],
        )
        tx = 2 * mt * (p1[0] - p0[0]) + 2 * t * (p2[0] - p1[0])
        ty = 2 * mt * (p1[1] - p0[1]) + 2 * t * (p2[1] - p1[1])
        tang = vnorm((tx, ty))
        perp = (-tang[1], tang[0])
        w = lerp(w_top, w_hem, t ** 0.85)
        centers.append(c)
        perps.append(perp)
        widths.append(w)
    left = [(centers[i][0] + perps[i][0] * widths[i] / 2, centers[i][1] + perps[i][1] * widths[i] / 2) for i in range(n)]
    right = [(centers[i][0] - perps[i][0] * widths[i] / 2, centers[i][1] - perps[i][1] * widths[i] / 2) for i in range(n)]
    t_end = vnorm(vsub(centers[-1], centers[-2]))
    inward = (-t_end[0], -t_end[1])
    hl = left[-1]
    hr = right[-1]
    # tattered hem with alternating teeth
    hem_line = []
    fracs = [0.0, 0.14, 0.24, 0.40, 0.52, 0.67, 0.78, 0.90, 1.0]
    for k, fr in enumerate(fracs):
        base = lerp2(hl, hr, fr)
        if k % 2 == 1:
            depth = 2.6 + 1.4 * math.sin(phase * 1.3 + k * 1.9)
            base = (base[0] + inward[0] * depth, base[1] + inward[1] * depth)
        else:
            ext = 0.8 + 0.6 * math.cos(phase + k)
            base = (base[0] - inward[0] * ext, base[1] - inward[1] * ext)
        hem_line.append(base)
    poly = left + hem_line[1:-1] + [hr] + right[::-1]
    d.polygon(poly, fill=CRIMSON_DARK)

    # outer dark fold along left/back edge
    outer_dark = []
    outer_in = []
    for i in range(n):
        w = widths[i]
        outer_dark.append(left[i])
        outer_in.append((centers[i][0] + perps[i][0] * (w / 2 - min(2.2, w * 0.3)), centers[i][1] + perps[i][1] * (w / 2 - min(2.2, w * 0.3))))
    d.polygon(outer_dark + outer_in[::-1], fill=BLOOD_DEEP)

    # mid-tone lit ribbon along inner (facing) side
    i0, i1 = 1, 8
    mid_out = []
    mid_in = []
    for i in range(i0, i1 + 1):
        w = widths[i]
        mid_out.append(right[i])
        mid_in.append((centers[i][0] - perps[i][0] * max(0.0, w / 2 - 2.3), centers[i][1] - perps[i][1] * max(0.0, w / 2 - 2.3)))
    d.polygon(mid_out + mid_in[::-1], fill=CRIMSON_MID)

    # bright crest near the top
    hi_out, hi_in = [], []
    for i in range(1, 5):
        w = widths[i]
        hi_out.append(right[i])
        hi_in.append((centers[i][0] - perps[i][0] * max(0.0, w / 2 - 1.15), centers[i][1] - perps[i][1] * max(0.0, w / 2 - 1.15)))
    d.polygon(hi_out + hi_in[::-1], fill=CRIMSON_HIGH)

    # inner fold shadow line
    fold = [(centers[i][0] + perps[i][0] * widths[i] * 0.08, centers[i][1] + perps[i][1] * widths[i] * 0.08) for i in range(3, 9)]
    d.line(fold, fill=BLOOD_DEEP, width=1)

    # ash stains / tattered holes on lower cloak
    for k, tpos in enumerate((0.58, 0.74, 0.88)):
        idx = min(n - 2, int(tpos * (n - 1)))
        c = centers[idx]
        pp = perps[idx]
        w = widths[idx]
        off = math.sin(phase * 0.9 + k * 2.1) * (w * 0.22)
        base = (c[0] + pp[0] * off, c[1] + pp[1] * off)
        r = 1.2 + 0.5 * (k % 2)
        col = BONE_DARK if k != 1 else STONE_DARK
        d.ellipse((base[0] - r, base[1] - r * 0.8, base[0] + r, base[1] + r * 0.8), fill=col)
        if k == 1:
            d.point((int(round(base[0])), int(round(base[1]))), fill=BLOOD_DEEP)


# ---------------------------------------------------------------------------
# Torso, pauldrons, helm, shield, sword
# ---------------------------------------------------------------------------

class Frame:
    """Torso-local coordinate helper: f = forward/right, u = up along spine."""

    def __init__(self, hip, lean, tlen=11.5):
        self.hip = hip
        lr = math.radians(lean)
        self.u = (math.sin(lr), -math.cos(lr))
        self.f = (math.cos(lr), math.sin(lr))
        self.tlen = tlen
        self.shoulder = self.lp(0.0, tlen)

    def lp(self, fo, uo):
        return (
            self.hip[0] + self.f[0] * fo + self.u[0] * uo,
            self.hip[1] + self.f[1] * fo + self.u[1] * uo,
        )

    def poly(self, pts, fill):
        return [self.lp(a, b) for a, b in pts]


def draw_torso(d, fr: Frame, pose):
    lp = fr.lp
    # main cuirass silhouette
    body = [(-4.2, 0.0), (-4.9, 3.6), (-5.7, 7.6), (-5.4, 10.4), (-3.6, 11.9),
            (2.8, 11.9), (5.2, 10.8), (6.2, 8.2), (5.8, 5.4), (4.8, 3.0), (4.1, 0.0), (0.0, -0.6)]
    d.polygon([lp(*p) for p in body], fill=IRON_MID)

    # back shadow
    back = [(-4.2, 0.0), (-4.9, 3.6), (-5.7, 7.6), (-5.4, 10.4), (-3.8, 11.7),
            (-3.1, 8.2), (-2.6, 4.2), (-2.4, 0.0)]
    d.polygon([lp(*p) for p in back], fill=IRON_DARK)

    # belly plackart ribs
    for uu in (2.1, 3.15):
        d.line([lp(-3.1, uu), lp(0.6, uu + 0.15), lp(3.6, uu)], fill=IRON_DARK, width=1)
        d.line([lp(-2.8, uu + 0.9), lp(0.6, uu + 1.0), lp(3.8, uu + 0.85)], fill=IRON_LIGHT, width=1)

    # chest highlight plate
    chest = [(1.3, 10.7), (4.8, 10.3), (5.7, 8.3), (5.1, 5.7), (3.6, 4.7), (2.3, 6.1), (2.4, 8.9)]
    d.polygon([lp(*p) for p in chest], fill=IRON_LIGHT)
    # bright front rim
    rim = [(4.4, 10.4), (5.1, 10.1), (5.8, 8.3), (5.2, 5.8), (4.6, 5.8), (5.1, 8.3)]
    d.polygon([lp(*p) for p in rim], fill=STEEL_BRIGHT)
    # upper chest highlight
    d.polygon([lp(*p) for p in [(0.8, 10.6), (3.4, 10.3), (4.1, 8.9), (1.9, 9.3)]], fill=STEEL_BRIGHT)

    # chest seams / layered plates
    d.line([lp(-3.2, 7.7), lp(-0.6, 8.0), lp(1.6, 8.5), lp(3.8, 8.1)], fill=IRON_DARK, width=1)
    d.line([lp(0.4, 5.2), lp(0.5, 7.4), lp(0.2, 10.3)], fill=IRON_DARK, width=1)

    # small golden sun emblem on breastplate
    ex, ey = 3.0, 9.1
    d.polygon(fr.poly([(ex, ey + 1.15), (ex + 0.9, ey), (ex, ey - 1.15), (ex - 0.9, ey)], GOLD_MID))
    d.polygon(fr.poly([(ex + 0.15, ey + 0.7), (ex + 0.65, ey), (ex + 0.3, ey - 0.4), (ex - 0.1, ey + 0.3)], GOLD_BRIGHT))
    d.point(tuple(int(round(c)) for c in lp(ex + 0.2, ey - 0.1)), fill=GOLD_WHITE)

    # gorget / collar
    collar = [(-3.8, 11.1), (-2.6, 12.7), (2.2, 12.7), (3.9, 11.3), (2.7, 10.5), (-2.8, 10.5)]
    d.polygon([lp(*p) for p in collar], fill=IRON_DARK)
    d.polygon(fr.poly([(0.7, 11.0), (2.3, 12.5), (3.7, 11.4), (2.7, 10.8)], IRON_LIGHT))
    d.polygon(fr.poly([(1.8, 12.3), (3.2, 11.5), (2.8, 11.8), (2.0, 12.0)], GOLD_MID))

    # crimson mantle over back shoulders
    mantle = [(-5.7, 10.3), (-4.7, 12.0), (-1.5, 12.0), (-0.3, 10.8), (-2.1, 9.2), (-5.1, 8.7)]
    d.polygon([lp(*p) for p in mantle], fill=CRIMSON_DARK)
    d.polygon(fr.poly([(-4.7, 12.0), (-1.5, 12.0), (-0.9, 11.2), (-4.3, 11.2)], CRIMSON_MID))
    d.polygon(fr.poly([(-4.4, 11.6), (-1.9, 11.7), (-1.7, 11.2), (-4.1, 11.1)], CRIMSON_HIGH))
    d.polygon(fr.poly([(-3.3, 10.8), (-1.6, 10.9), (-0.9, 9.6), (-2.9, 9.4)], BLOOD_DEEP))
    # cloak clasp
    cx_, cy_ = lp(-0.1, 11.1)
    d.ellipse((cx_ - 1.2, cy_ - 1.2, cx_ + 1.2, cy_ + 1.2), fill=GOLD_MID)
    d.point((int(round(cx_ - 0.4)), int(round(cy_ - 0.4))), fill=GOLD_BRIGHT)

    # belt
    belt = [(-4.3, -0.1), (4.2, -0.1), (4.4, 1.3), (-4.5, 1.3)]
    d.polygon([lp(*p) for p in belt], fill=BRONZE_DARK)
    d.line([lp(-4.2, 1.0), lp(0.0, 1.1), lp(4.2, 0.95)], fill=BRONZE_MID, width=1)
    # buckle
    d.polygon(fr.poly([(0.9, 0.0), (2.7, 0.0), (2.7, 1.5), (0.9, 1.5)], GOLD_MID))
    d.polygon(fr.poly([(1.3, 0.35), (2.3, 0.35), (2.3, 1.1), (1.3, 1.1)], BRONZE_DARK))
    d.point(tuple(int(round(c)) for c in lp(1.8, 1.15)), fill=GOLD_BRIGHT)

    # tattered crimson tabard between tassets
    if pose.get('tabard', True):
        sway = pose.get('tabard_sway', 0.0)
        tab = [(-0.8, 0.1), (2.0, 0.1), (2.4 + sway, -3.6), (1.5 + sway, -6.2), (0.9 + sway * 0.8, -4.8),
               (0.2 + sway, -7.0), (-0.5 + sway, -4.4), (-1.0 + sway * 0.7, -3.0)]
        d.polygon([lp(*p) for p in tab], fill=CRIMSON_DARK)
        d.polygon(fr.poly([(0.2, 0.0), (1.5, 0.0), (1.7 + sway, -3.4), (1.2 + sway, -5.0), (0.7 + sway, -3.6)], CRIMSON_MID))
        d.polygon(fr.poly([(0.4, -0.2), (1.0, -0.2), (1.1 + sway, -3.2), (0.8 + sway, -3.9)], CRIMSON_HIGH))

    # tassets (layered armored skirt plates)
    tass_b = [(-4.7, 0.2), (-1.6, 0.2), (-1.3, -4.0), (-2.9, -5.3), (-4.9, -3.5)]
    d.polygon([lp(*p) for p in tass_b], fill=IRON_MID)
    d.polygon(fr.poly([(-4.9, -3.5), (-2.9, -5.3), (-1.3, -4.0), (-1.9, -3.7), (-2.9, -4.3), (-4.3, -2.8)], IRON_LIGHT))
    d.polygon(fr.poly([(-4.7, 0.2), (-3.6, 0.2), (-3.6, -3.0), (-4.9, -3.5)], IRON_DARK))
    d.line([lp(-2.9, -5.1), lp(-2.9, -1.2)], fill=IRON_DARK, width=1)
    tass_f = [(1.9, 0.2), (4.5, 0.2), (5.4, -3.0), (3.6, -5.0), (1.8, -3.8)]
    d.polygon([lp(*p) for p in tass_f], fill=IRON_MID)
    d.polygon(fr.poly([(1.8, -3.8), (3.6, -5.0), (5.4, -3.0), (4.8, -2.7), (3.5, -4.0), (2.2, -3.1)], IRON_LIGHT))
    d.polygon(fr.poly([(3.9, -4.2), (4.9, -3.2), (4.6, -2.9), (3.7, -3.8)], STEEL_BRIGHT))
    d.line([lp(3.5, -4.6), lp(3.5, -1.0)], fill=IRON_DARK, width=1)


def draw_pauldron_far(d, fr: Frame):
    lp = fr.lp
    # two layered plates peeking behind the back shoulder
    for (cf, cu, rx, ry) in [(-4.7, 9.0, 3.0, 1.9), (-4.9, 10.4, 3.4, 2.3)]:
        pts = [lp(cf + rx * math.cos(a), cu + ry * math.sin(a)) for a in [i * math.pi / 8 for i in range(16)]]
        d.polygon(pts, fill=IRON_DARK)
        hi = [lp(cf - 0.2 + rx * 0.72 * math.cos(a), cu + 0.5 + ry * 0.5 * math.sin(a)) for a in [i * math.pi / 8 for i in range(16)]]
        d.polygon(hi, fill=IRON_MID)
    # glint
    d.point(tuple(int(round(c)) for c in lp(-4.2, 11.2)), fill=IRON_LIGHT)


def draw_pauldron_near(d, fr: Frame):
    lp = fr.lp
    plates = [
        (-0.3, 7.9, 3.9, 1.9, IRON_MID, IRON_DARK, IRON_LIGHT, None),
        (-0.6, 9.25, 4.7, 2.25, IRON_MID, IRON_DARK, IRON_LIGHT, STEEL_BRIGHT),
        (-0.9, 10.85, 5.2, 2.65, IRON_MID, IRON_DARK, IRON_LIGHT, STEEL_BRIGHT),
    ]
    for (cf, cu, rx, ry, main, dark, light, bright) in plates:
        # dark under-rim
        under = [lp(cf, cu - 0.55 + (ry + 0.3) * math.sin(a)) for a in [i * math.pi / 8 for i in range(16)]]
        under = [lp(cf + (rx + 0.25) * math.cos(a), cu - 0.55 + (ry + 0.35) * math.sin(a)) for a in [i * math.pi / 8 for i in range(16)]]
        d.polygon(under, fill=dark)
        body = [lp(cf + rx * math.cos(a), cu + ry * math.sin(a)) for a in [i * math.pi / 8 for i in range(16)]]
        d.polygon(body, fill=main)
        # back-side shade
        shade = [lp(cf - rx * 0.55 + rx * 0.5 * math.cos(a), cu + ry * 0.9 * math.sin(a)) for a in [i * math.pi / 8 for i in range(16)]]
        d.polygon(shade, fill=dark)
        # top highlight
        hi = [lp(cf - 0.2 + rx * 0.74 * math.cos(a), cu + ry * 0.42 + ry * 0.52 * math.sin(a)) for a in [i * math.pi / 8 for i in range(16)]]
        d.polygon(hi, fill=light)
        if bright is not None:
            gl = [lp(cf + rx * 0.28 + rx * 0.3 * math.cos(a), cu + ry * 0.55 + ry * 0.25 * math.sin(a)) for a in [i * math.pi / 8 for i in range(16)]]
            d.polygon(gl, fill=bright)
    # ridge groove between plates
    d.line([lp(-4.4, 9.9), lp(-1.0, 8.6), lp(2.8, 9.6)], fill=IRON_DARK, width=1)
    d.line([lp(-4.4, 11.4), lp(-1.0, 10.2), lp(3.0, 11.2)], fill=IRON_DARK, width=1)
    # rivets
    for (rf, ru) in [(-3.6, 10.9), (-0.8, 10.1), (2.2, 10.9), (-2.6, 12.0)]:
        px = lp(rf, ru)
        d.point((int(round(px[0])), int(round(px[1]))), fill=GOLD_MID)


def draw_helm(d, cx, cy, tilt=0.0, glint=0):
    def hp(x, y):
        return rot_pt((cx + x, cy + y), (cx, cy), tilt)

    def poly(pts, fill):
        d.polygon([hp(x, y) for x, y in pts], fill=fill)

    def pt(x, y, fill):
        p = hp(x, y)
        d.point((int(round(p[0])), int(round(p[1]))), fill=fill)

    # neck / gorget stub
    poly([(-3.0, 3.8), (3.0, 3.8), (3.2, 6.0), (0.0, 6.6), (-3.3, 6.0)], IRON_DARK)
    poly([(1.1, 4.0), (2.9, 4.0), (3.0, 5.7), (1.5, 6.0)], IRON_MID)

    # skull base
    skull = [(-5.0, 0.2), (-4.6, -2.8), (-3.0, -5.2), (-0.2, -6.6), (2.6, -6.2),
             (4.6, -4.2), (5.4, -1.6), (5.2, 0.8), (4.2, 3.6), (2.2, 5.0), (-1.8, 5.0), (-4.0, 3.6)]
    poly(skull, IRON_MID)
    # back shadow
    poly([(-5.0, 0.2), (-4.6, -2.8), (-3.0, -5.2), (-1.2, -6.2), (-1.9, -3.0), (-2.3, 0.4),
          (-2.0, 4.4), (-4.0, 3.6)], IRON_DARK)
    # top dome highlight
    poly([(-1.4, -5.8), (1.2, -6.3), (3.9, -4.7), (4.9, -1.9), (4.3, -1.0), (2.5, -3.3),
          (0.0, -4.3), (-1.8, -4.1)], IRON_LIGHT)
    poly([(-0.8, -5.8), (1.0, -6.1), (3.3, -4.9), (4.4, -2.9), (3.9, -2.7), (2.7, -4.1),
          (0.9, -5.1), (-1.0, -5.1)], STEEL_BRIGHT)
    pt(0.4, -5.6, STEEL_WHITE)
    pt(2.4, -4.8, STEEL_WHITE)

    # fluted crest ridge on top
    poly([(-3.4, -4.5), (-1.6, -6.9), (0.3, -7.1), (0.9, -6.5), (-0.7, -6.0), (-2.3, -4.3)], IRON_LIGHT)
    poly([(-2.6, -5.0), (-1.5, -6.7), (-0.2, -6.9), (-0.6, -6.3), (-1.6, -5.8), (-2.2, -4.8)], STEEL_BRIGHT)
    poly([(-3.9, -3.6), (-3.0, -5.4), (-2.3, -4.4), (-3.2, -3.0)], IRON_DARK)

    # fluting grooves on back / cheek
    poly([(-3.1, -2.6), (-2.6, -2.6), (-2.2, 2.6), (-2.7, 2.7)], IRON_DARK)
    poly([(-2.3, -2.8), (-1.9, -2.7), (-1.5, 2.8), (-1.9, 2.8)], IRON_LIGHT)
    poly([(-1.0, -2.4), (-0.5, -2.5), (-0.1, 3.7), (-0.6, 3.7)], IRON_DARK)
    poly([(-0.2, -2.7), (0.2, -2.7), (0.5, 3.2), (0.1, 3.2)], IRON_LIGHT)

    # cheek / chin plate
    poly([(-3.9, 2.2), (-1.2, 2.0), (0.5, 2.6), (0.3, 4.8), (-1.8, 4.9), (-3.9, 3.5)], IRON_MID)
    poly([(-3.7, 2.4), (-1.4, 2.2), (-1.3, 3.0), (-3.4, 3.5)], IRON_LIGHT)
    poly([(-2.6, 3.6), (-2.3, 4.4), (-2.9, 4.2)], IRON_DARK)
    poly([(-1.6, 3.5), (-1.3, 4.6), (-1.9, 4.5)], IRON_DARK)

    # forward visor / beak
    poly([(2.0, -2.8), (4.8, -1.8), (6.5, 0.4), (5.6, 2.7), (3.0, 3.3), (1.8, 1.0)], IRON_LIGHT)
    poly([(2.4, -2.6), (4.6, -1.6), (6.3, 0.4), (5.9, 1.0), (4.2, -1.0), (2.2, -2.0)], STEEL_BRIGHT)
    poly([(3.0, 2.7), (5.4, 2.2), (6.2, 0.9), (5.4, 1.7), (3.4, 2.1)], IRON_MID)
    poly([(4.8, 1.6), (5.2, 1.7), (5.0, 2.2), (4.6, 2.1)], IRON_DARK)

    # dark visor slit (wide, angled slightly down toward the beak)
    slit = [(-3.9, -0.5), (0.5, -0.9), (4.1, -0.6), (5.9, 0.2), (5.7, 1.7), (3.8, 1.5),
            (0.5, 1.6), (-3.7, 1.1)]
    poly(slit, VOID_DARK)
    poly([(-3.5, 0.25), (0.5, -0.05), (3.7, 0.15), (5.0, 0.65), (3.8, 1.05), (0.5, 1.15), (-3.4, 0.8)], OUTLINE)
    # brow ridge above slit
    poly([(-3.7, -1.5), (0.4, -1.9), (4.0, -1.6), (5.4, -0.9), (4.2, -0.45), (0.5, -0.7), (-3.7, -0.25)], IRON_MID)
    poly([(-2.8, -1.7), (0.4, -2.0), (3.6, -1.7), (4.6, -1.25), (3.4, -1.25), (0.4, -1.45), (-2.8, -1.2)], IRON_LIGHT)
    # nasal ridge splitting the visor
    poly([(0.4, -2.6), (1.2, -2.6), (1.4, -0.7), (0.6, -0.8)], STEEL_BRIGHT)
    # breathing slits on lower cheek/visor
    poly([(2.0, 2.0), (2.6, 2.0), (2.7, 2.8), (2.1, 2.8)], IRON_DARK)
    # chin line below slit
    poly([(-3.2, 1.4), (0.4, 1.85), (3.5, 1.8), (3.4, 2.2), (0.4, 2.2), (-3.2, 1.8)], IRON_LIGHT)
    # eye glint inside slit
    if glint:
        pt(3.3, 0.55, STEEL_WHITE if glint >= 2 else STEEL_BRIGHT)
        if glint >= 2:
            pt(2.6, 0.6, IRON_LIGHT)


def draw_shield(d, cx, cy, angle=-5.0, scale=1.0):
    def sp(x, y):
        return rot_pt((cx + x * scale, cy + y * scale), (cx, cy), angle)

    def poly(pts, fill):
        d.polygon([sp(x, y) for x, y in pts], fill=fill)

    outer = [(-6.6, -8.4), (-3.4, -9.2), (0.0, -9.4), (3.4, -9.2), (6.6, -8.4), (7.4, -5.8),
             (6.6, -1.6), (4.4, 3.0), (0.0, 9.6), (-4.4, 3.0), (-6.6, -1.6), (-7.4, -5.8)]
    # rim base
    poly(outer, IRON_MID)
    # left rim shadow
    poly([(-6.6, -8.4), (-3.4, -9.2), (-4.0, -7.8), (-5.4, -6.0), (-6.0, -1.8), (-4.4, 2.2), (0.0, 9.6),
          (-4.4, 3.0), (-6.6, -1.6), (-7.4, -5.8)], IRON_DARK)
    # top-right rim highlight
    poly([(0.0, -9.4), (3.4, -9.2), (6.6, -8.4), (7.4, -5.8), (6.6, -6.4), (3.4, -7.6), (0.2, -7.9)], IRON_LIGHT)
    poly([(2.2, -9.1), (5.2, -8.7), (6.6, -7.6), (5.0, -7.6), (2.8, -8.2)], STEEL_BRIGHT)

    # inner field (scaled toward center)
    def inner(x, y):
        return (x * 0.78, 0.15 + (y - 0.15) * 0.80)

    inner_pts = [inner(x, y) for x, y in outer]
    poly(inner_pts, CRIMSON_DARK)
    # left half darker
    left_half = [(-7.4, -8.0), (0.0, -9.6), (0.0, 9.6), (-4.4, 3.0), (-6.6, -1.6)]
    poly([inner(x, y) for x, y in left_half], BLOOD_DEEP)
    # right half crimson highlight strip
    poly([inner(0.4, -7.6), inner(5.6, -6.9), inner(5.9, -4.6), inner(4.9, -2.4), inner(3.6, -4.8), inner(0.4, -5.6)], CRIMSON_MID)
    # field inner edge line
    d.line([sp(x, y) for x, y in inner_pts] + [sp(*inner_pts[0])], fill=IRON_DARK, width=1)

    # golden cathedral-sun crest
    # vertical shaft
    poly([(-0.95, -6.4), (0.95, -6.4), (0.95, 3.4), (0.0, 5.4), (-0.95, 3.4)], BRONZE_MID)
    poly([(-0.35, -5.8), (0.55, -5.8), (0.55, 3.0), (0.0, 4.0), (-0.35, 3.2)], GOLD_MID)
    # cross bar
    poly([(-4.3, -3.7), (4.3, -3.7), (4.3, -2.1), (-4.3, -2.1)], BRONZE_MID)
    poly([(-3.8, -3.35), (3.8, -3.35), (3.8, -2.45), (-3.8, -2.45)], GOLD_MID)
    # center diamond boss
    poly([(0.0, -6.1), (2.1, -3.2), (0.0, -0.3), (-2.1, -3.2)], GOLD_MID)
    poly([(0.0, -5.4), (1.3, -3.2), (0.0, -1.0), (-1.3, -3.2)], GOLD_BRIGHT)
    poly([(-0.5, -4.4), (0.4, -4.4), (0.4, -2.9), (-0.5, -2.9)], GOLD_WHITE)
    # lower tip diamond
    poly([(0.0, 2.9), (1.15, 1.7), (0.0, 0.5), (-1.15, 1.7)], GOLD_MID)
    poly([(0.0, 2.4), (0.6, 1.7), (0.0, 1.0), (-0.6, 1.7)], GOLD_BRIGHT)
    # rim rivets
    for (rx_, ry_) in [(-0.3, -8.4), (4.8, -7.3), (5.8, -2.2), (2.6, 4.6), (-5.4, -2.6), (-4.8, -7.2)]:
        p = sp(rx_, ry_)
        d.point((int(round(p[0])), int(round(p[1]))), fill=GOLD_MID)
    p = sp(5.8, -6.6)
    d.point((int(round(p[0])), int(round(p[1]))), fill=STEEL_WHITE)


def draw_sword(d, x, y, angle=-52.0, length=20.0):
    def tp(lx, ly):
        return rot_pt((x + lx, y + ly), (x, y), angle)

    def poly(pts, fill):
        d.polygon([tp(px, py) for px, py in pts], fill=fill)

    L = 1.6 + length
    # blade
    blade = [(1.7, -1.85), (L - 3.2, -1.62), (L, 0.0), (L - 3.2, 1.62), (1.7, 1.85)]
    poly(blade, STEEL_BRIGHT)
    # bright upper edge & tip
    poly([(1.9, -1.85), (L - 3.2, -1.62), (L, 0.0), (L - 2.4, -0.35), (L - 3.6, -0.9), (2.2, -0.95)], STEEL_WHITE)
    # spine shade (lower edge)
    poly([(1.9, 0.95), (L - 3.0, 0.85), (L - 3.2, 1.62), (1.7, 1.85)], IRON_LIGHT)
    poly([(1.9, 1.3), (L - 4.0, 1.25), (L - 3.2, 1.62), (1.7, 1.85)], IRON_MID)
    # fuller groove
    poly([(3.0, -0.15), (L - 5.2, -0.12), (L - 4.6, 0.35), (3.0, 0.35)], IRON_MID)
    # ricasso
    poly([(1.6, -1.85), (3.0, -1.85), (3.0, 1.85), (1.6, 1.85)], IRON_LIGHT)

    # crossguard
    poly([(-1.1, -3.5), (1.1, -3.5), (1.1, 3.5), (-1.1, 3.5)], BRONZE_DARK)
    poly([(-1.1, -3.5), (1.1, -3.5), (1.1, -0.4), (-1.1, -0.4)], BRONZE_MID)
    poly([(-1.1, -3.5), (0.9, -3.5), (0.9, -2.7), (-1.1, -2.7)], GOLD_MID)
    poly([(0.1, -2.9), (1.0, -2.9), (1.0, 2.9), (0.1, 2.9)], BRONZE_MID)
    poly([(0.4, -2.0), (0.9, -2.0), (0.9, 0.6), (0.4, 0.6)], GOLD_MID)
    # quillon tips
    for qy, qcol, qhi in [(-3.4, GOLD_MID, GOLD_BRIGHT), (3.4, BRONZE_MID, GOLD_MID)]:
        p = tp(0.0, qy)
        d.ellipse((p[0] - 1.25, p[1] - 1.25, p[0] + 1.25, p[1] + 1.25), fill=qcol)
        d.point((int(round(p[0] - 0.4)), int(round(p[1] - 0.5))), fill=qhi)
    # grip
    poly([(-4.7, -1.15), (-1.2, -1.25), (-1.2, 1.25), (-4.7, 1.15)], BRONZE_DARK)
    poly([(-4.4, -0.7), (-1.5, -0.8), (-1.5, 0.1), (-4.4, 0.2)], CLOTH_DARK)
    for gx in (-3.7, -2.9, -2.1):
        p1 = tp(gx, -1.0)
        p2 = tp(gx + 0.4, 1.0)
        d.line([p1, p2], fill=BRONZE_MID, width=1)
    # pommel
    pp = tp(-5.4, 0.0)
    d.ellipse((pp[0] - 1.9, pp[1] - 1.9, pp[0] + 1.9, pp[1] + 1.9), fill=BRONZE_MID)
    d.ellipse((pp[0] - 1.1, pp[1] - 1.1, pp[0] + 1.1, pp[1] + 1.1), fill=GOLD_MID)
    d.point((int(round(pp[0] - 0.5)), int(round(pp[1] - 0.5))), fill=GOLD_BRIGHT)


def draw_flask(d, x, y, angle=0.0):
    def fp(lx, ly):
        return rot_pt((x + lx, y + ly), (x, y), angle)

    def poly(pts, fill):
        d.polygon([fp(px, py) for px, py in pts], fill=fill)

    # body bulb
    body = [fp(2.9 * math.cos(a), 2.9 * math.sin(a) + 0.2) for a in [i * math.pi / 8 for i in range(16)]]
    d.polygon(body, EMBER_MID)
    inner = [fp(2.3 * math.cos(a) - 0.15, 2.3 * math.sin(a) + 0.05) for a in [i * math.pi / 8 for i in range(16)]]
    d.polygon(inner, EMBER_BRIGHT)
    core = [fp(1.35 * math.cos(a) - 0.45, 1.4 * math.sin(a) - 0.25) for a in [i * math.pi / 8 for i in range(16)]]
    d.polygon(core, EMBER_CORE)
    poly([(-0.9, -0.9), (-0.2, -1.1), (-0.3, -0.2), (-1.0, 0.0)], GOLD_WHITE)
    # neck
    poly([(-1.15, -2.0), (1.15, -2.0), (0.85, -4.6), (-0.85, -4.6)], BONE_LIGHT)
    poly([(-0.7, -2.3), (0.4, -2.3), (0.3, -4.4), (-0.5, -4.4)], EMBER_BRIGHT)
    poly([(0.3, -2.4), (1.0, -2.2), (0.8, -4.4), (0.35, -4.5)], STONE_HIGH)
    # lip / stopper
    poly([(-1.5, -5.6), (1.5, -5.6), (1.5, -4.5), (-1.5, -4.5)], BRONZE_MID)
    poly([(-1.3, -5.6), (1.2, -5.6), (1.2, -5.1), (-1.3, -5.1)], GOLD_MID)
    p = fp(-0.6, -5.3)
    d.point((int(round(p[0])), int(round(p[1]))), fill=GOLD_BRIGHT)


# ---------------------------------------------------------------------------
# VFX helpers
# ---------------------------------------------------------------------------

def fx_star(cell, x, y, r, core=STEEL_WHITE, arm=STEEL_BRIGHT, diag=False):
    d = ImageDraw.Draw(cell, 'RGBA')
    xi, yi = int(round(x)), int(round(y))
    r = int(round(r))
    for i in range(1, r + 1):
        col = arm if i > 1 else core
        for dx, dy in ((i, 0), (-i, 0), (0, i), (0, -i)):
            px, py = xi + dx, yi + dy
            if 0 <= px < W and 0 <= py < H:
                d.point((px, py), fill=col)
    if diag and r >= 3:
        for i in range(1, max(2, r - 1)):
            for dx, dy in ((i, i), (-i, i), (i, -i), (-i, -i)):
                px, py = xi + dx, yi + dy
                if 0 <= px < W and 0 <= py < H:
                    d.point((px, py), fill=arm)
    if r >= 2:
        d.rectangle((xi - 1, yi - 1, xi + 1, yi + 1), fill=core)
        d.point((xi, yi), fill=GOLD_WHITE if core == GOLD_WHITE else STEEL_WHITE)


def fx_dot(cell, x, y, col, size=1):
    d = ImageDraw.Draw(cell, 'RGBA')
    xi, yi = int(round(x)), int(round(y))
    if size <= 1:
        if 0 <= xi < W and 0 <= yi < H:
            d.point((xi, yi), fill=col)
    else:
        r = size / 2.0
        d.ellipse((xi - r, yi - r, xi + r, yi + r), fill=col)


def fx_mote(cell, x, y, kind='amber', size=2):
    d = ImageDraw.Draw(cell, 'RGBA')
    xi, yi = int(round(x)), int(round(y))
    if kind == 'amber':
        cols = (EMBER_BRIGHT, EMBER_CORE, GOLD_BRIGHT)
    elif kind == 'gold':
        cols = (GOLD_MID, GOLD_BRIGHT, GOLD_WHITE)
    elif kind == 'ember':
        cols = (EMBER_MID, EMBER_BRIGHT, EMBER_CORE)
    elif kind == 'steel':
        cols = (IRON_LIGHT, STEEL_BRIGHT, STEEL_WHITE)
    else:  # ash / dark
        cols = (STONE_DARK, STONE_MID, CLOTH_MID)
    if size <= 1:
        if 0 <= xi < W and 0 <= yi < H:
            d.point((xi, yi), fill=cols[1])
        return
    r = size * 0.5
    d.ellipse((xi - r, yi - r, xi + r, yi + r), fill=cols[0])
    r2 = max(0.5, r - 0.8)
    d.ellipse((xi - r2, yi - r2, xi + r2, yi + r2), fill=cols[1])
    if size >= 3:
        d.point((xi, yi), fill=cols[2])


def fx_dust(cell, x, y, r=3.0, seed=0, n=5):
    d = ImageDraw.Draw(cell, 'RGBA')
    cols = (STONE_LIGHT, STONE_MID, BONE_MID, STONE_HIGH)
    for i in range(n):
        ang = seed * 1.7 + i * (2 * math.pi / n) + 0.4 * math.sin(i * 3.1 + seed)
        dist = r * (0.35 + 0.55 * ((i * 37 + seed * 13) % 10) / 10.0)
        px = x + math.cos(ang) * dist
        py = y + math.sin(ang) * dist * 0.55 - 0.5
        rad_ = 0.9 + 0.8 * ((i + seed) % 3) / 2.0
        d.ellipse((px - rad_, py - rad_ * 0.8, px + rad_, py + rad_ * 0.8), fill=cols[(i + seed) % len(cols)])


def fx_wisp(cell, x, y, h, phase=0.0, col=CLOTH_MID, col2=STONE_MID, col3=STONE_DARK, amp=1.8, width=1):
    d = ImageDraw.Draw(cell, 'RGBA')
    steps = max(4, int(h * 1.2))
    for i in range(steps + 1):
        t = i / steps
        px = x + math.sin(t * 4.4 + phase) * amp * (0.25 + t)
        py = y - t * h
        xi, yi = int(round(px)), int(round(py))
        c = col if t < 0.45 else (col2 if t < 0.78 else col3)
        if width >= 2 and t < 0.35:
            for dx in (-1, 0):
                if 0 <= xi + dx < W and 0 <= yi < H:
                    d.point((xi + dx, yi), fill=c)
        else:
            if 0 <= xi < W and 0 <= yi < H:
                d.point((xi, yi), fill=c)
        if width >= 2 and 0.12 < t < 0.6 and i % 5 == 0:
            if 0 <= xi + 1 < W and 0 <= yi < H:
                d.point((xi + 1, yi), fill=col2)


def fx_speed(cell, x0, y0, x1, y1, col, width=1):
    d = ImageDraw.Draw(cell, 'RGBA')
    d.line([(x0, y0), (x1, y1)], fill=col, width=width)


def apply_fx(cell, items):
    for it in items:
        kind = it[0]
        if kind == 'arc':
            draw_arc_smear(cell, *it[1:])
        elif kind == 'glow':
            draw_glow(cell, it[1], it[2], it[3], it[4], it[5] if len(it) > 5 else 170)
        elif kind == 'star':
            fx_star(cell, *it[1:])
        elif kind == 'dot':
            fx_dot(cell, *it[1:])
        elif kind == 'mote':
            fx_mote(cell, *it[1:])
        elif kind == 'dust':
            fx_dust(cell, *it[1:])
        elif kind == 'wisp':
            fx_wisp(cell, *it[1:])
        elif kind == 'speed':
            fx_speed(cell, *it[1:])
        elif kind == 'poly':
            d = ImageDraw.Draw(cell, 'RGBA')
            d.polygon(it[1], fill=it[2])
        elif kind == 'line':
            d = ImageDraw.Draw(cell, 'RGBA')
            d.line(it[1], fill=it[2], width=it[3] if len(it) > 3 else 1)
        elif kind == 'ellipse':
            d = ImageDraw.Draw(cell, 'RGBA')
            d.ellipse(it[1], fill=it[2])
        else:
            raise ValueError(f'unknown fx {kind}')


# ---------------------------------------------------------------------------
# Pose model & rendering
# ---------------------------------------------------------------------------

def mk_shield(x, y, angle=-5.0, scale=1.0, back=False, arm=True, hand=None):
    return {'x': x, 'y': y, 'angle': angle, 'scale': scale, 'back': back, 'arm': arm, 'hand': hand}


def mk_sword(x, y, angle=-52.0, length=20.0, front=True):
    return {'x': x, 'y': y, 'angle': angle, 'len': length, 'front': front}


def mk_cloak(hem, ctrl, w_top=5.6, w_hem=10.0, phase=0.0, top=None):
    return {'hem': hem, 'ctrl': ctrl, 'w_top': w_top, 'w_hem': w_hem, 'phase': phase, 'top': top}


def make_pose(**kw):
    p = {
        'hip': (28.0, 38.0), 'lean': 3.0, 'chest': 0.0,
        'head_off': (1.0, 5.8), 'head_tilt': 0.0, 'eye': 0,
        'leg_far': {'foot': (23.5, 55.0), 'bend': 1},
        'leg_near': {'foot': (32.5, 55.0), 'bend': 1},
        'cloak': mk_cloak((15.5, 48.5), (20.5, 37.0)),
        'tabard': True, 'tabard_sway': 0.0,
        'shield': mk_shield(38.5, 35.5, -5.0),
        'sword': mk_sword(33.0, 31.2, -52.0),
        'arm_main_bend': 1, 'arm_off_bend': -1,
        'arm_main_hand': None, 'arm_off_hand': None,
        'flask': None,
        'shadow': (11, 3),
        'ground_shield': None, 'ground_sword': None,
        'mode': 'knight', 'ball': None,
        'fx_back': [], 'fx_front': [],
    }
    p.update(kw)
    return p


def shield_hand_pos(sh):
    grip = rot_vec((-2.2, 1.6), sh['angle'])
    return (sh['x'] + grip[0] * sh.get('scale', 1.0), sh['y'] + grip[1] * sh.get('scale', 1.0))


def draw_knight(d, pose):
    fr = Frame(pose['hip'], pose['lean'], 11.5 + pose['chest'])
    lp = fr.lp
    tlen = fr.tlen

    # 1. Cloak behind everything
    cl = pose['cloak']
    top = cl.get('top') or lp(-2.7, tlen - 0.6)
    draw_cloak(d, top, cl['ctrl'], cl['hem'], cl.get('w_top', 5.6), cl.get('w_hem', 10.0), cl.get('phase', 0.0))

    # 2. Back-slung shield (behind body)
    sh = pose['shield']
    joint_off = lp(-0.1, tlen - 1.9)
    joint_main = lp(0.9, tlen - 1.9)
    if sh is not None and sh.get('back'):
        if sh.get('arm', True):
            h = sh.get('hand') or shield_hand_pos(sh)
            draw_arm(d, joint_off, h, pose['arm_off_bend'], near=True)
        draw_shield(d, sh['x'], sh['y'], sh['angle'], sh.get('scale', 1.0))

    # 3. Far pauldron peeking behind torso
    draw_pauldron_far(d, fr)

    # 4. Legs
    draw_leg(d, lp(-1.3, -0.3), pose['leg_far'], near=False)
    draw_leg(d, lp(1.4, -0.3), pose['leg_near'], near=True)

    # 5. Sword arm when held behind
    sw = pose['sword']
    sword_front = bool(sw and sw.get('front', True))
    if sw is not None and not sword_front:
        hand_t = pose.get('arm_main_hand') or (sw['x'], sw['y'])
        draw_arm(d, joint_main, hand_t, pose['arm_main_bend'], near=True)
        draw_sword(d, sw['x'], sw['y'], sw['angle'], sw['len'])

    # 6. Torso
    draw_torso(d, fr, pose)

    # 7. Front shield arm + shield
    if sh is not None and not sh.get('back'):
        if sh.get('arm', True):
            h = sh.get('hand') or pose.get('arm_off_hand') or shield_hand_pos(sh)
            draw_arm(d, joint_off, h, pose['arm_off_bend'], near=True)
        draw_shield(d, sh['x'], sh['y'], sh['angle'], sh.get('scale', 1.0))

    # 8. Near pauldron
    draw_pauldron_near(d, fr)

    # 9. Helm
    hc = vadd(fr.shoulder, vadd(vmul(fr.f, pose['head_off'][0]), vmul(fr.u, pose['head_off'][1])))
    draw_helm(d, hc[0], hc[1], pose['head_tilt'], pose.get('eye', 0))

    # 10. Front sword arm + sword
    if sw is not None and sword_front:
        hand_t = pose.get('arm_main_hand') or (sw['x'], sw['y'])
        draw_arm(d, joint_main, hand_t, pose['arm_main_bend'], near=True)
        draw_sword(d, sw['x'], sw['y'], sw['angle'], sw['len'])

    # 11. Estus flask arm
    fl = pose['flask']
    if fl is not None:
        hand_eff = draw_arm(d, joint_off, (fl['x'], fl['y']), fl.get('bend', pose['arm_off_bend']), near=True)
        off = rot_vec((0.0, -1.6), fl['angle'])
        draw_flask(d, hand_eff[0] + off[0], hand_eff[1] + off[1], fl['angle'])

    # 12. Dropped shield / sword on the ground (foreground)
    gs = pose.get('ground_shield')
    if gs is not None:
        draw_shield(d, gs['x'], gs['y'], gs['angle'], gs.get('scale', 1.0))
    gw = pose.get('ground_sword')
    if gw is not None:
        draw_sword(d, gw['x'], gw['y'], gw['angle'], gw.get('len', 20.0))


def draw_roll_ball(d, cx, cy, theta, sword_angle=176.0, sword_len=20.0):
    """Tucked armored somersault ball rotated by theta degrees around (cx, cy)."""
    def bp(lx, ly):
        return rot_pt((cx + lx, cy + ly), (cx, cy), theta)

    def bpoly(pts, fill):
        d.polygon([bp(x, y) for x, y in pts], fill=fill)

    # 1. trailing sword behind ball
    sh_local = (-5.5, 2.5)
    hx, hy = bp(*sh_local)
    draw_sword(d, hx, hy, sword_angle, sword_len)

    # 2. cloak wrapped around the ball (local back/left arc)
    def arc_poly(r_in, r_out, a0, a1, steps=16, jag=0.0, jag_phase=0.0, mode='fill'):
        pts_o, pts_i = [], []
        for i in range(steps + 1):
            t = i / steps
            a = lerp(a0, a1, t)
            ro = r_out + (jag * math.sin(t * 21 + jag_phase) if jag else 0.0)
            ar = math.radians(a)
            pts_o.append(bp(r_out * math.cos(ar), r_out * math.sin(ar)))
            pts_i.append(bp(r_in * math.cos(ar), r_in * math.sin(ar)))
        return pts_o + pts_i[::-1]

    # outer crimson wrap with jagged edge
    d.polygon(arc_poly(7.2, 12.2, 64, 304, 22, jag=1.4, jag_phase=theta * 0.05), fill=CRIMSON_DARK)
    d.polygon(arc_poly(10.4, 12.4, 74, 294, 18, jag=0.8, jag_phase=1.0), fill=BLOOD_DEEP)
    d.polygon(arc_poly(7.6, 10.4, 92, 276, 16), fill=CRIMSON_MID)
    d.polygon(arc_poly(7.4, 9.2, 112, 216, 12), fill=CRIMSON_HIGH)
    # tattered torn notches along the wrap
    for (a_end, sgn) in [(64, 1), (304, -1)]:
        ar = math.radians(a_end + sgn * 14)
        tipx, tipy = bp(10.6 * math.cos(ar), 10.6 * math.sin(ar))
        p1 = bp(7.4 * math.cos(ar), 7.4 * math.sin(ar))
        p2 = bp(12.0 * math.cos(ar - sgn * 0.25), 12.0 * math.sin(ar - sgn * 0.25))
        d.polygon([p1, p2, (tipx, tipy)], fill=CRIMSON_DARK)
    # ash stains on the wrapped cloak
    for (aa, rr_) in [(138, 9.4), (205, 10.0), (252, 9.2)]:
        ar = math.radians(aa)
        px_, py_ = bp(rr_ * math.cos(ar), rr_ * math.sin(ar))
        d.ellipse((px_ - 1.2, py_ - 1.0, px_ + 1.2, py_ + 1.0), fill=BONE_DARK)

    # 2b. shield shell strapped over the back (partly tucked behind torso)
    sc = bp(0.2, -7.5)
    draw_shield(d, sc[0], sc[1], theta + 92, 0.78)

    # 3. curled torso mass
    torso_pts = [bp(6.3 * math.cos(a) - 0.2, 6.8 * math.sin(a) + 1.0) for a in [i * math.pi / 8 for i in range(16)]]
    d.polygon(torso_pts, fill=IRON_MID)
    # back/under shade
    shade = [bp(5.2 * math.cos(a) - 1.3, 5.6 * math.sin(a) + 1.6) for a in [i * math.pi / 8 for i in range(16)]]
    d.polygon(shade, fill=IRON_DARK)
    # breastplate highlight
    hi = [bp(3.9 * math.cos(a) + 0.5, 3.7 * math.sin(a) - 0.2) for a in [i * math.pi / 8 for i in range(16)]]
    d.polygon(hi, fill=IRON_LIGHT)
    gl = [bp(2.1 * math.cos(a) + 1.2, 1.9 * math.sin(a) - 0.8) for a in [i * math.pi / 8 for i in range(16)]]
    d.polygon(gl, fill=STEEL_BRIGHT)
    # plate seams on curled back (local, rotate with ball)
    seam1 = [bp(-4.6, 2.0), bp(-1.0, 1.2), bp(2.8, 2.2)]
    seam2 = [bp(-4.0, 4.2), bp(-0.6, 3.6), bp(2.6, 4.4)]
    d.line(seam1, fill=IRON_DARK, width=1)
    d.line(seam2, fill=IRON_DARK, width=1)
    # belt arc + gold emblem pixel
    belt = [bp(5.6 * math.cos(a), 5.9 * math.sin(a) + 1.0) for a in [math.radians(-25 + i * 10) for i in range(0, 14)]]
    # only draw belt on the exposed side (rough arc across lower exposed part)
    d.line([bp(-4.8, 5.4), bp(-1.2, 6.2), bp(2.2, 5.6)], fill=BRONZE_DARK, width=2)
    ex, ey = bp(1.8, 0.8)
    d.point((int(round(ex)), int(round(ey))), fill=GOLD_MID)

    # 4. tucked greaves & knees
    # far leg (darker)
    hipf = bp(-1.2, 4.4)
    kneef = bp(1.6, 7.0)
    anklef = bp(-3.2, 7.4)
    toef = bp(-5.8, 7.0)
    draw_limb_seg(d, hipf, kneef, 4.6, 4.2, FAR)
    draw_limb_seg(d, kneef, anklef, 4.0, 3.4, FAR)
    draw_limb_seg(d, anklef, toef, 3.6, 3.2, FAR)
    # near leg (lighter)
    hipn = bp(0.2, 4.8)
    kneen = bp(4.0, 6.6)
    anklen = bp(-0.4, 8.2)
    toen = bp(-3.0, 8.6)
    draw_limb_seg(d, hipn, kneen, 5.2, 4.6, NEAR)
    draw_limb_seg(d, kneen, anklen, 4.4, 3.6, NEAR)
    draw_limb_seg(d, anklen, toen, 3.8, 3.2, {'main': IRON_MID, 'light': IRON_LIGHT, 'dark': IRON_DARK, 'bright': STEEL_BRIGHT})
    for kpt in (kneef, kneen):
        d.ellipse((kpt[0] - 2.5, kpt[1] - 2.5, kpt[0] + 2.5, kpt[1] + 2.5), fill=IRON_MID)
        d.ellipse((kpt[0] - 1.2, kpt[1] - 2.2, kpt[0] + 2.0, kpt[1] + 0.6), fill=IRON_LIGHT)
        hx2, hy2 = kpt[0] + 0.3, kpt[1] - 1.5
        d.point((int(round(hx2)), int(round(hy2))), fill=STEEL_BRIGHT)

    # 5. big near pauldron hugging top/back
    pc = bp(-1.6, -4.4)
    # rotated ellipses via local sampling
    def lellipse(cx_l, cy_l, rx, ry, rot_l=0.0, n=16):
        pts = []
        rl = math.radians(rot_l)
        cs, sn = math.cos(rl), math.sin(rl)
        for i in range(n):
            a = 2 * math.pi * i / n
            x = rx * math.cos(a)
            y = ry * math.sin(a)
            pts.append(bp(cx_l + x * cs - y * sn, cy_l + x * sn + y * cs))
        return pts
    d.polygon(lellipse(-2.1, -4.2, 4.7, 2.7, 28), fill=IRON_MID)
    d.polygon(lellipse(-2.5, -4.9, 3.8, 1.5, 28), fill=IRON_LIGHT)
    d.polygon(lellipse(-1.6, -4.9, 2.2, 0.9, 28), fill=STEEL_BRIGHT)
    d.polygon(lellipse(-0.6, -2.0, 3.7, 1.8, 20), fill=IRON_MID)
    d.polygon(lellipse(-0.9, -2.4, 2.8, 0.95, 20), fill=IRON_LIGHT)

    # 6. gauntlet hint near sword hand
    gx, gy = hx, hy
    d.ellipse((gx - 2.3, gy - 2.3, gx + 2.3, gy + 2.3), fill=IRON_MID)
    d.ellipse((gx - 0.8, gy - 2.0, gx + 1.8, gy + 0.6), fill=IRON_LIGHT)

    # 7. helm tucked at front
    hc = bp(3.8, -2.5)
    draw_helm(d, hc[0], hc[1], theta + 22, glint=0)


def render_pose(pose):
    cell = Image.new('RGBA', (W, H), (0, 0, 0, 0))
    rx, ry = pose['shadow']
    draw_shadow(cell, SHADOW_CX, SHADOW_CY, rx, ry)
    apply_fx(cell, pose.get('fx_back', []))
    char = Image.new('RGBA', (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(char, 'RGBA')
    if pose.get('mode') == 'ball':
        b = pose['ball']
        draw_roll_ball(d, b['cx'], b['cy'], b['theta'], b.get('sword_angle', 176.0), b.get('sword_len', 20.0))
    else:
        draw_knight(d, pose)
    outlined = add_outline(char)
    cell.alpha_composite(outlined)
    apply_fx(cell, pose.get('fx_front', []))
    return cell


# ---------------------------------------------------------------------------
# Animation rows (placeholder until filled in)
# ---------------------------------------------------------------------------

def build_idle():
    frames = []
    for i in range(6):
        ph = 2 * math.pi * i / 6
        breath = 0.5 - 0.5 * math.cos(ph)          # 0..1 smooth
        bob = [0.0, -0.7, -1.0, -0.7, 0.0, 0.2][i]
        lean = [3.0, 2.2, 1.6, 2.0, 2.8, 3.4][i]
        tilt = [-2.0, -1.0, 0.0, 1.0, 1.8, 2.2][i]
        fig_hip = (28.0, 38.0 + bob)
        hem = (15.3 + 1.8 * math.sin(ph + 0.4), 48.4 - 1.0 * math.sin(ph) + 0.3 * bob)
        ctrl = (20.3 + 0.9 * math.sin(ph + 1.2), 37.0 - 0.5 * math.cos(ph))
        sh_x = 38.5 + 0.4 * math.sin(ph + 0.6)
        sh_y = 35.5 - 0.55 * breath
        sw_x = 33.0 + 0.35 * math.sin(ph + 0.4)
        sw_y = 31.2 - 0.65 * breath + 0.25 * math.cos(ph)
        sw_angle = -52.0 + 2.6 * math.sin(ph + 0.7)
        glints = [0, 1, 2, 2, 1, 0]
        glint_t = [0.3, 0.52, 0.78, 0.66, 0.42, 0.28]
        eye = 1 if i in (1, 2, 3) else 0
        p = make_pose(
            hip=fig_hip, lean=lean, chest=0.55 * breath,
            head_off=(1.0 + 0.15 * math.sin(ph), 5.8 + 0.25 * breath),
            head_tilt=tilt, eye=eye,
            cloak=mk_cloak(hem, ctrl, 5.6, 10.0 + 1.1 * math.sin(ph + 0.8), phase=ph),
            shield=mk_shield(sh_x, sh_y + 0.2, -5.0 + 1.4 * math.sin(ph + 0.3)),
            sword=mk_sword(sw_x, sw_y, sw_angle),
        )
        # steel glint sweeping along the blade
        g = p['sword']
        ang_r = rad(g['angle'])
        dvec = (math.cos(ang_r), math.sin(ang_r))
        tip = (g['x'] + dvec[0] * (2.0 + glint_t[i] * g['len']), g['y'] + dvec[1] * (2.0 + glint_t[i] * g['len']))
        # upper edge offset
        nvec = (math.sin(ang_r), -math.cos(ang_r))
        gx, gy = tip[0] + nvec[0] * 1.3, tip[1] + nvec[1] * 1.3
        if glints[i] == 2:
            p['fx_front'].append(('star', gx, gy, 3, STEEL_WHITE, STEEL_BRIGHT, True))
        elif glints[i] == 1:
            p['fx_front'].append(('star', gx, gy, 1, STEEL_WHITE, STEEL_BRIGHT))
        if i in (2, 3):
            # tiny warm torchlight glint on helm crest
            p['fx_front'].append(('star', 30.5, 14.6 + bob, 1, GOLD_WHITE, GOLD_BRIGHT))
        frames.append(p)
    return frames


def shield_pt(sh, lx, ly):
    s = sh.get('scale', 1.0)
    return rot_pt((sh['x'] + lx * s, sh['y'] + ly * s), (sh['x'], sh['y']), sh['angle'])


SWORD_TIP_X = 21.6  # local x of blade tip in draw_sword (1.6 + 20)

AMBER = (255, 168, 48)
WARM = (250, 218, 122)
PALE = (255, 246, 206)
STEEL = (204, 216, 232)


def build_run():
    frames = []
    hip_x = 29.0
    leans = [16.0, 20.0, 18.0, 14.0, 16.0, 20.0, 18.0, 14.0]
    hip_ys = [38.5, 40.0, 37.6, 36.8, 38.5, 40.0, 37.6, 36.8]
    near_feet = [(38.0, 55.0), (35.5, 55.0), (31.0, 55.0), (21.0, 50.2),
                 (18.0, 52.2), (15.5, 47.5), (26.5, 46.8), (35.8, 48.2)]
    far_feet = [(17.5, 52.2), (15.5, 47.5), (26.0, 47.0), (35.2, 48.2),
                (38.5, 55.0), (36.0, 55.0), (31.5, 55.0), (23.0, 50.5)]
    sword_angles = [-146.0, -153.0, -157.0, -149.0, -144.0, -151.0, -157.0, -149.0]
    sword_hands = [(25.5, 30.0), (24.5, 31.0), (24.0, 30.5), (25.0, 29.5),
                   (25.5, 30.0), (24.5, 31.0), (24.0, 30.5), (25.0, 29.5)]
    for i in range(8):
        ph = 2 * math.pi * i / 8
        lean = leans[i]
        hip = (hip_x, hip_ys[i])
        hem = (7.4 + 0.8 * math.sin(ph * 2 + 0.4), 38.0 + 4.6 * math.sin(ph + 0.5))
        ctrl = (15.6, 31.2 + 3.0 * math.sin(ph + 1.45))
        sh_x = 39.6 + 1.0 * math.cos(ph + 0.3)
        sh_y = 34.8 - 0.8 * math.cos(2 * ph + 0.2)
        p = make_pose(
            hip=hip, lean=lean, chest=0.2 * math.sin(2 * ph),
            head_off=(1.25, 5.65 + 0.15 * math.cos(2 * ph)),
            head_tilt=-4.0 + 1.5 * math.sin(2 * ph + 0.5), eye=1 if i % 4 in (0, 1) else 0,
            leg_near={'foot': near_feet[i], 'bend': 1},
            leg_far={'foot': far_feet[i], 'bend': 1},
            cloak=mk_cloak(hem, ctrl, w_top=6.0, w_hem=11.4, phase=ph * 1.25),
            tabard_sway=-1.4 + 1.0 * math.sin(ph + 0.8),
            shield=mk_shield(sh_x, sh_y, -6.0 + 4.5 * math.sin(ph + 0.2), scale=1.0),
            sword=mk_sword(sword_hands[i][0], sword_hands[i][1], sword_angles[i], 20.0, front=False),
            arm_main_bend=1, arm_off_bend=-1,
            shadow=(11, 2.8) if i in (3, 7) else (11, 3),
        )
        # dust kicked up on contact / down frames
        if i in (0, 1, 4, 5):
            p['fx_back'].append(('dust', 14.5 - 0.5 * (i % 2), 53.5, 2.8, i, 4))
        elif i in (2, 6):
            p['fx_back'].append(('dust', 17.0, 53.8, 2.0, i, 3))
        # subtle speed streak behind trailing cloak on flight frames
        if i in (3, 7):
            p['fx_back'].append(('speed', 2, 34, 11, 34, (184, 192, 218, 120), 1))
            p['fx_back'].append(('speed', 1, 41, 8, 41, (132, 136, 154, 100), 1))
        frames.append(p)
    return frames


def build_roll():
    frames = []

    # f0 — explosive forward dive
    p0 = make_pose(
        hip=(29.0, 39.5), lean=42.0, chest=0.3,
        head_off=(1.2, 5.6), head_tilt=22.0, eye=2,
        leg_near={'foot': (38.0, 55.0), 'bend': 1},
        leg_far={'foot': (15.5, 50.5), 'bend': 1},
        cloak=mk_cloak((8.0, 30.5), (17.0, 26.5), w_top=6.0, w_hem=11.0, phase=0.4),
        tabard_sway=1.2,
        shield=mk_shield(45.0, 32.5, 18.0),
        sword=mk_sword(24.5, 32.5, 158.0, 20.0, front=False),
        shadow=(12, 3),
    )
    p0['fx_back'] += [
        ('dust', 12.0, 53.2, 3.8, 1, 6),
        ('dust', 16.5, 54.0, 2.4, 2, 4),
        ('speed', 2, 35, 13, 35, (184, 192, 218, 140), 1),
        ('speed', 2, 41, 11, 41, (132, 136, 154, 110), 1),
    ]
    frames.append(p0)

    # f1..f3 — tucked armored somersault ball (rotating)
    ball_specs = [
        # (cx, cy, theta, sword_angle, arc_start, arc_end, dust list, lines)
        (31.5, 40.0, 78.0, 176.0, 188.0, 282.0, [(17.0, 53.4, 3.0, 2, 5)], [(2, 36, 11, 36), (2, 42.5, 9, 42.5)]),
        (32.5, 39.6, 166.0, 180.0, 172.0, 296.0, [(15.5, 53.5, 3.4, 3, 6), (26.0, 54.2, 2.2, 4, 3)],
         [(2, 32.5, 10, 32.5), (2, 38.5, 12, 38.5), (2, 44.5, 8, 44.5)]),
        (33.0, 40.0, 252.0, 174.0, 200.0, 292.0, [(16.0, 53.5, 3.2, 5, 5), (27.0, 54.2, 2.2, 6, 3)],
         [(2, 35.5, 10, 35.5), (3, 42, 9, 42)]),
    ]
    for bi, (cx, cy, theta, sw_a, a0, a1, dusts, lines) in enumerate(ball_specs):
        pb = make_pose(
            mode='ball',
            ball={'cx': cx, 'cy': cy, 'theta': theta, 'sword_angle': sw_a, 'sword_len': 20.0},
            shadow=(11, 2.5),
        )
        pb['fx_back'] += [
            ('arc', cx, cy, 13.6, 16.2, a0, a1, (184, 192, 218, 105), (132, 136, 154, 28)),
            ('arc', cx, cy, 12.8, 14.0, a0 + 18, a1 - 12, (132, 136, 154, 85), (98, 100, 118, 22)),
        ]
        for (dx_, dy_, dr, dseed, dn) in dusts:
            pb['fx_back'].append(('dust', dx_, dy_, dr, dseed, dn))
        for (x0, y0, x1, y1) in lines:
            pb['fx_back'].append(('speed', x0, y0, x1, y1, (184, 192, 218, 135), 1))
        pb['fx_front'] += [
            ('dot', cx - 9 + bi * 2, cy - 11, STONE_LIGHT, 2),
            ('dot', cx - 13 + bi * 2, cy - 4 + bi, STONE_MID, 2),
        ]
        frames.append(pb)

    # f4 — spring recovery crouch
    p4 = make_pose(
        hip=(27.5, 44.5), lean=30.0,
        head_off=(1.2, 5.6), head_tilt=8.0, eye=2,
        leg_near={'foot': (36.5, 55.0), 'bend': 1},
        leg_far={'foot': (20.0, 55.0), 'bend': 1},
        cloak=mk_cloak((13.5, 48.0), (18.5, 38.5), w_top=5.8, w_hem=10.5, phase=1.3),
        tabard_sway=1.0,
        shield=mk_shield(41.5, 36.5, 14.0),
        sword=mk_sword(22.5, 38.5, 150.0, 20.0, front=False),
        shadow=(12, 3),
    )
    p4['fx_back'] += [
        ('dust', 17.0, 53.5, 3.4, 7, 5),
        ('dust', 42.0, 53.8, 2.6, 8, 4),
        ('speed', 3, 36.5, 10, 36.5, (184, 192, 218, 110), 1),
    ]
    frames.append(p4)

    # f5 — rising guard
    p5 = make_pose(
        hip=(28.5, 40.5), lean=10.0, chest=0.2,
        head_off=(1.05, 5.8), head_tilt=2.0, eye=1,
        leg_near={'foot': (34.0, 55.0), 'bend': 1},
        leg_far={'foot': (22.0, 55.0), 'bend': 1},
        cloak=mk_cloak((14.8, 48.4), (20.0, 37.4), w_top=5.6, w_hem=10.1, phase=0.6),
        shield=mk_shield(39.5, 35.5, 0.0),
        sword=mk_sword(32.4, 33.1, -44.0, 20.0, front=True),
        shadow=(11, 3),
    )
    p5['fx_back'].append(('dust', 18.5, 53.8, 2.2, 9, 3))
    frames.append(p5)
    return frames


def build_attack1():
    frames = []
    # f0 — windup 1: sword drawn back high, body coils
    p = make_pose(
        hip=(27.0, 38.5), lean=-8.0, head_off=(1.0, 5.8), head_tilt=-2.0, eye=1,
        leg_near={'foot': (33.5, 55.0), 'bend': 1},
        leg_far={'foot': (21.5, 55.0), 'bend': 1},
        cloak=mk_cloak((14.5, 47.5), (20.0, 36.0), phase=0.3),
        tabard_sway=-0.5,
        shield=mk_shield(19.0, 35.5, -16.0, back=True),
        sword=mk_sword(21.5, 25.5, -120.0, 20.0, front=False),
    )
    p['fx_front'].append(('star', 10.0, 7.2, 1, STEEL_WHITE, STEEL_BRIGHT))
    frames.append(p)

    # f1 — windup 2: deeper coil, blade glints
    p = make_pose(
        hip=(26.5, 39.5), lean=-14.0, head_off=(1.0, 5.8), head_tilt=-3.0, eye=2,
        leg_near={'foot': (34.0, 55.0), 'bend': 1},
        leg_far={'foot': (21.0, 55.0), 'bend': 1},
        cloak=mk_cloak((13.2, 46.5), (19.0, 35.3), phase=0.9),
        tabard_sway=-0.8,
        shield=mk_shield(18.0, 36.2, -24.0, back=True),
        sword=mk_sword(18.8, 27.5, -128.0, 20.0, front=False),
    )
    p['fx_front'].append(('star', 7.8, 12.2, 2, STEEL_WHITE, STEEL_BRIGHT, True))
    frames.append(p)

    # f2 — slash 1: sweeping horizontal cut with steel smear
    p = make_pose(
        hip=(30.5, 39.0), lean=14.0, chest=0.2, head_off=(1.1, 5.8), head_tilt=2.0, eye=2,
        leg_near={'foot': (38.0, 55.0), 'bend': 1},
        leg_far={'foot': (22.0, 54.0), 'bend': 1},
        cloak=mk_cloak((12.5, 45.5), (18.5, 34.5), w_hem=10.5, phase=1.4),
        tabard_sway=1.2,
        shield=mk_shield(18.5, 36.4, -20.0, back=True),
        sword=mk_sword(38.5, 30.5, -12.0, 20.0, front=True),
    )
    p['fx_back'] += [
        ('arc', 30.0, 32.5, 13.5, 29.0, -124.0, -14.0, (204, 216, 232, 105), (78, 86, 104, 55)),
        ('arc', 30.0, 32.5, 20.5, 29.2, -124.0, -10.0, STEEL_WHITE, STEEL_BRIGHT),
        ('arc', 30.0, 32.5, 25.0, 28.9, -102.0, -22.0, STEEL_WHITE, (242, 248, 255, 235)),
        ('glow', 52.0, 26.0, 7.0, STEEL, 70),
    ]
    p['fx_front'] += [
        ('star', 58.8, 23.2, 2, STEEL_WHITE, STEEL_BRIGHT),
        ('dot', 49.0, 15.0, STEEL_WHITE, 1),
        ('dot', 37.0, 12.0, STEEL_BRIGHT, 1),
    ]
    frames.append(p)

    # f3 — slash 2: follow-through sweep down-front
    p = make_pose(
        hip=(32.0, 40.0), lean=20.0, head_off=(1.1, 5.8), head_tilt=4.0, eye=2,
        leg_near={'foot': (38.5, 55.0), 'bend': 1},
        leg_far={'foot': (22.5, 54.5), 'bend': 1},
        cloak=mk_cloak((11.5, 43.0), (18.0, 32.5), w_hem=10.8, phase=2.0),
        tabard_sway=1.6,
        shield=mk_shield(20.5, 37.5, -25.0, back=True),
        sword=mk_sword(39.0, 36.5, 32.0, 20.0, front=True),
    )
    p['fx_back'] += [
        ('arc', 30.5, 32.0, 14.0, 29.0, -16.0, 45.0, (204, 216, 232, 105), (78, 86, 104, 55)),
        ('arc', 30.5, 32.0, 20.5, 29.0, -14.0, 40.0, STEEL_WHITE, STEEL_BRIGHT),
        ('arc', 30.5, 32.0, 25.0, 28.8, 2.0, 34.0, STEEL_WHITE, (242, 248, 255, 235)),
        ('glow', 50.0, 47.0, 7.0, STEEL, 75),
    ]
    p['fx_front'] += [
        ('star', 56.8, 46.5, 2, STEEL_WHITE, STEEL_BRIGHT),
        ('dot', 60.0, 40.0, STEEL_WHITE, 1),
        ('dot', 55.0, 53.5, STEEL_BRIGHT, 1),
    ]
    frames.append(p)

    # f4 — recovery 1: blade low, body settling
    p = make_pose(
        hip=(30.0, 39.5), lean=12.0, head_off=(1.0, 5.8), head_tilt=2.0, eye=0,
        leg_near={'foot': (36.5, 55.0), 'bend': 1},
        leg_far={'foot': (23.0, 55.0), 'bend': 1},
        cloak=mk_cloak((13.8, 47.5), (19.5, 36.5), phase=2.4),
        tabard_sway=0.8,
        shield=mk_shield(21.2, 36.8, -12.0, back=True),
        sword=mk_sword(36.5, 39.0, 46.0, 20.0, front=True),
    )
    p['fx_back'].append(('arc', 30.0, 34.0, 21.0, 27.0, 20.0, 40.0, (242, 248, 255, 150), (204, 216, 232, 85)))
    frames.append(p)

    # f5 — recovery 2: returning to guard
    p = make_pose(
        hip=(28.5, 38.5), lean=5.0, head_off=(1.0, 5.8), head_tilt=1.0, eye=0,
        leg_near={'foot': (34.0, 55.0), 'bend': 1},
        leg_far={'foot': (24.0, 55.0), 'bend': 1},
        cloak=mk_cloak((14.8, 48.3), (20.0, 37.0), phase=2.8),
        shield=mk_shield(37.5, 35.8, -5.0),
        sword=mk_sword(34.0, 33.2, -22.0, 20.0, front=True),
    )
    frames.append(p)
    return frames


def build_attack2():
    frames = []
    # f0 — backhand windup 1: blade dropped low across the body
    p = make_pose(
        hip=(28.0, 39.5), lean=10.0, head_off=(1.0, 5.8), head_tilt=3.0, eye=1,
        leg_near={'foot': (34.5, 55.0), 'bend': 1},
        leg_far={'foot': (22.0, 55.0), 'bend': 1},
        cloak=mk_cloak((14.5, 47.8), (20.0, 36.2), phase=0.5),
        tabard_sway=0.4,
        shield=mk_shield(19.5, 35.8, -18.0, back=True),
        sword=mk_sword(34.0, 39.5, 146.0, 20.0, front=True),
    )
    frames.append(p)

    # f1 — backhand windup 2: crouched coil, blade glints low
    p = make_pose(
        hip=(27.2, 41.0), lean=16.0, head_off=(1.0, 5.8), head_tilt=4.0, eye=2,
        leg_near={'foot': (35.0, 55.0), 'bend': 1},
        leg_far={'foot': (21.5, 55.0), 'bend': 1},
        cloak=mk_cloak((13.3, 46.3), (19.0, 35.5), w_hem=10.4, phase=1.1),
        tabard_sway=0.8,
        shield=mk_shield(18.5, 36.8, -25.0, back=True),
        sword=mk_sword(32.8, 41.5, 160.0, 20.0, front=True),
    )
    p['fx_front'] += [
        ('star', 14.2, 49.4, 2, STEEL_WHITE, STEEL_BRIGHT, True),
        ('dot', 11.2, 46.8, STEEL_BRIGHT, 1),
    ]
    frames.append(p)

    # f2 — reverse rising cleave 1: explosive uncoil, blade sweeps up through horizontal
    p = make_pose(
        hip=(30.0, 38.2), lean=2.0, chest=0.2, head_off=(1.0, 5.8), head_tilt=0.0, eye=2,
        leg_near={'foot': (37.0, 55.0), 'bend': 1},
        leg_far={'foot': (22.0, 54.5), 'bend': 1},
        cloak=mk_cloak((12.3, 44.6), (18.5, 33.5), w_hem=10.8, phase=1.7),
        tabard_sway=1.3,
        shield=mk_shield(19.8, 35.8, -20.0, back=True),
        sword=mk_sword(37.5, 36.0, 8.0, 20.0, front=True),
    )
    p['fx_back'] += [
        ('arc', 31.0, 30.0, 13.5, 26.5, 112.0, 10.0, (204, 216, 232, 105), (78, 86, 104, 50)),
        ('arc', 31.0, 30.0, 20.5, 26.5, 110.0, 8.0, STEEL_WHITE, STEEL_BRIGHT),
        ('arc', 31.0, 30.0, 23.6, 26.3, 86.0, 16.0, STEEL_WHITE, (242, 248, 255, 230)),
        ('glow', 52.0, 35.0, 7.0, STEEL, 70),
    ]
    p['fx_front'] += [
        ('star', 58.2, 38.8, 2, STEEL_WHITE, STEEL_BRIGHT),
        ('dot', 47.5, 52.5, STEEL_BRIGHT, 1),
        ('dot', 22.0, 44.0, STEEL_BRIGHT, 1),
    ]
    frames.append(p)

    # f3 — reverse cleave 2: blade carries high up-forward
    p = make_pose(
        hip=(31.0, 37.2), lean=-10.0, chest=0.2, head_off=(1.0, 5.8), head_tilt=-4.0, eye=2,
        leg_near={'foot': (37.5, 55.0), 'bend': 1},
        leg_far={'foot': (23.0, 54.0), 'bend': 1},
        cloak=mk_cloak((11.3, 42.5), (18.0, 32.0), w_hem=10.8, phase=2.2),
        tabard_sway=1.0,
        shield=mk_shield(20.2, 37.3, -25.0, back=True),
        sword=mk_sword(38.0, 29.5, -48.0, 20.0, front=True),
    )
    p['fx_back'] += [
        ('arc', 30.0, 30.5, 13.5, 27.5, 10.0, -42.0, (204, 216, 232, 110), (78, 86, 104, 55)),
        ('arc', 30.0, 30.5, 19.5, 27.5, 16.0, -46.0, STEEL_WHITE, STEEL_BRIGHT),
        ('arc', 30.0, 30.5, 24.0, 27.3, 6.0, -40.0, STEEL_WHITE, (242, 248, 255, 235)),
        ('glow', 48.0, 15.0, 7.0, STEEL, 80),
    ]
    p['fx_front'] += [
        ('star', 52.5, 13.0, 2, STEEL_WHITE, STEEL_BRIGHT),
        ('dot', 56.5, 24.0, STEEL_WHITE, 1),
        ('dot', 52.0, 33.0, STEEL_BRIGHT, 1),
    ]
    frames.append(p)

    # f4 — recovery 1: blade held high, shield returning
    p = make_pose(
        hip=(29.0, 38.5), lean=-2.0, head_off=(1.0, 5.8), head_tilt=-2.0, eye=0,
        leg_near={'foot': (35.5, 55.0), 'bend': 1},
        leg_far={'foot': (23.0, 55.0), 'bend': 1},
        cloak=mk_cloak((14.0, 47.5), (19.5, 36.5), phase=2.6),
        shield=mk_shield(37.5, 35.5, -8.0),
        sword=mk_sword(36.5, 29.5, -70.0, 20.0, front=True),
    )
    frames.append(p)

    # f5 — recovery 2: guard
    p = make_pose(
        hip=(28.0, 38.0), lean=3.0, head_off=(1.0, 5.8), head_tilt=0.0, eye=0,
        leg_near={'foot': (34.0, 55.0), 'bend': 1},
        leg_far={'foot': (24.0, 55.0), 'bend': 1},
        cloak=mk_cloak((15.4, 48.4), (20.4, 37.0), phase=3.0),
        shield=mk_shield(38.5, 35.5, -5.0),
        sword=mk_sword(33.2, 31.4, -50.0, 20.0, front=True),
    )
    frames.append(p)
    return frames


def build_attack3():
    frames = []
    # f0 — overhead raise 1
    p = make_pose(
        hip=(28.0, 38.5), lean=0.0, head_off=(1.0, 5.8), head_tilt=-2.0, eye=1,
        leg_near={'foot': (34.0, 55.0), 'bend': 1},
        leg_far={'foot': (23.0, 55.0), 'bend': 1},
        cloak=mk_cloak((14.6, 47.8), (20.2, 36.3), phase=0.4),
        shield=mk_shield(20.0, 36.0, -16.0, back=True),
        sword=mk_sword(34.5, 29.5, -68.0, 20.0, front=True),
    )
    frames.append(p)

    # f1 — overhead raise 2: blade vertical, body tall
    p = make_pose(
        hip=(27.5, 38.0), lean=-6.0, chest=0.2, head_off=(1.0, 5.8), head_tilt=-6.0, eye=1,
        leg_near={'foot': (34.0, 55.0), 'bend': 1},
        leg_far={'foot': (22.5, 55.0), 'bend': 1},
        cloak=mk_cloak((14.0, 47.2), (19.8, 36.0), w_hem=10.3, phase=0.8),
        shield=mk_shield(20.0, 36.0, -20.0, back=True),
        sword=mk_sword(34.5, 26.0, -84.0, 20.0, front=True),
    )
    p['fx_back'].append(('glow', 35.8, 14.0, 4.5, WARM, 95))
    p['fx_front'] += [
        ('star', 36.0, 11.0, 2, STEEL_WHITE, GOLD_BRIGHT),
        ('mote', 36.8, 18.0, 'ember', 1),
    ]
    frames.append(p)

    # f2 — overhead raise 3: arched back, blazing ember charge on blade
    p = make_pose(
        hip=(27.0, 39.5), lean=-14.0, chest=0.3, head_off=(1.0, 5.8), head_tilt=-8.0, eye=1,
        leg_near={'foot': (34.0, 55.0), 'bend': 1},
        leg_far={'foot': (22.0, 55.0), 'bend': 1},
        cloak=mk_cloak((13.6, 46.5), (19.3, 35.5), w_hem=10.5, phase=1.2),
        tabard_sway=-0.8,
        shield=mk_shield(18.2, 36.8, -25.0, back=True),
        sword=mk_sword(26.2, 25.2, -124.0, 20.0, front=True),
    )
    p['fx_back'] += [
        ('glow', 20.0, 15.0, 7.0, AMBER, 135),
        ('glow', 20.0, 15.0, 3.8, PALE, 115),
    ]
    p['fx_front'] += [
        ('star', 15.0, 9.5, 2, GOLD_WHITE, GOLD_BRIGHT, True),
        ('mote', 23.0, 12.0, 'ember', 2),
        ('mote', 17.0, 20.0, 'ember', 1),
        ('mote', 12.5, 13.0, 'gold', 1),
    ]
    frames.append(p)

    # f3 — slam 1: crushing overhead swing with blazing ember-steel arc
    p = make_pose(
        hip=(31.0, 40.0), lean=24.0, head_off=(1.1, 5.8), head_tilt=6.0, eye=2,
        leg_near={'foot': (38.5, 55.0), 'bend': 1},
        leg_far={'foot': (21.5, 54.0), 'bend': 1},
        cloak=mk_cloak((11.8, 43.5), (18.2, 32.8), w_hem=10.8, phase=1.8),
        tabard_sway=1.3,
        shield=mk_shield(19.8, 36.8, -25.0, back=True),
        sword=mk_sword(38.0, 27.5, -35.0, 20.0, front=True),
    )
    p['fx_back'] += [
        ('arc', 32.0, 31.0, 14.0, 27.0, -120.0, -34.0, (255, 168, 48, 160), (146, 38, 18, 90)),
        ('arc', 32.0, 31.0, 22.5, 28.0, -122.0, -33.0, STEEL_WHITE, STEEL_BRIGHT),
        ('arc', 32.0, 31.0, 19.0, 26.0, -112.0, -40.0, EMBER_CORE, EMBER_BRIGHT),
        ('arc', 32.0, 31.0, 24.2, 27.6, -106.0, -42.0, GOLD_WHITE, EMBER_CORE),
        ('glow', 53.0, 16.0, 9.0, AMBER, 150),
    ]
    p['fx_front'] += [
        ('mote', 44.0, 7.5, 'ember', 2),
        ('mote', 38.0, 11.0, 'gold', 2),
        ('mote', 27.0, 5.5, 'ember', 1),
        ('star', 55.0, 14.0, 2, GOLD_WHITE, GOLD_BRIGHT),
        ('dot', 47.0, 5.0, EMBER_BRIGHT, 1),
    ]
    frames.append(p)

    # f4 — slam 2: blade smashes ground, ember burst & sparks
    p = make_pose(
        hip=(30.0, 43.0), lean=32.0, head_off=(1.1, 5.8), head_tilt=8.0, eye=2,
        leg_near={'foot': (39.0, 55.0), 'bend': 1},
        leg_far={'foot': (20.0, 55.0), 'bend': 1},
        cloak=mk_cloak((9.5, 40.5), (16.5, 31.5), w_hem=11.0, phase=2.3),
        tabard_sway=1.8,
        shield=mk_shield(20.0, 38.2, -30.0, back=True),
        sword=mk_sword(40.0, 37.0, 50.0, 20.0, front=True),
    )
    p['fx_back'] += [
        ('arc', 32.0, 32.0, 14.0, 28.0, -32.0, 50.0, (255, 168, 48, 165), (146, 38, 18, 95)),
        ('arc', 32.0, 32.0, 22.5, 28.2, -34.0, 52.0, STEEL_WHITE, STEEL_BRIGHT),
        ('arc', 32.0, 32.0, 19.0, 26.5, -28.0, 46.0, EMBER_CORE, EMBER_BRIGHT),
        ('arc', 32.0, 32.0, 24.5, 27.8, -20.0, 42.0, GOLD_WHITE, EMBER_CORE),
        ('glow', 52.0, 51.0, 9.0, AMBER, 165),
        ('glow', 50.5, 52.0, 5.5, PALE, 150),
    ]
    p['fx_front'] += [
        ('star', 53.2, 53.2, 3, GOLD_WHITE, EMBER_BRIGHT, True),
        ('dot', 57.0, 49.0, EMBER_CORE, 3),
        ('dot', 58.0, 54.0, GOLD_BRIGHT, 2),
        ('dot', 49.0, 49.0, EMBER_BRIGHT, 2),
        ('dot', 55.0, 46.0, EMBER_MID, 2),
        ('dot', 60.0, 45.0, GOLD_BRIGHT, 1),
        ('dot', 46.5, 54.5, EMBER_BRIGHT, 1),
        ('dot', 48.0, 51.5, STONE_LIGHT, 2),
        ('dot', 56.5, 51.5, STONE_HIGH, 1),
        ('mote', 43.0, 36.0, 'ember', 2),
        ('mote', 51.0, 26.0, 'gold', 2),
        ('mote', 36.0, 18.0, 'ember', 1),
        ('dot', 26.0, 10.0, EMBER_BRIGHT, 1),
        ('dot', 21.0, 16.0, EMBER_MID, 2),
    ]
    frames.append(p)

    # f5 — heavy recovery 1: blade buried low, crouched
    p = make_pose(
        hip=(29.5, 42.5), lean=26.0, head_off=(1.1, 5.8), head_tilt=6.0, eye=0,
        leg_near={'foot': (37.5, 55.0), 'bend': 1},
        leg_far={'foot': (22.0, 55.0), 'bend': 1},
        cloak=mk_cloak((12.8, 46.0), (18.8, 35.5), phase=2.8),
        tabard_sway=1.0,
        shield=mk_shield(20.5, 38.6, -20.0, back=True),
        sword=mk_sword(38.5, 39.5, 44.0, 20.0, front=True),
    )
    p['fx_back'] += [
        ('glow', 52.5, 52.0, 5.5, AMBER, 85),
        ('glow', 52.5, 52.0, 3.0, PALE, 70),
    ]
    p['fx_front'] += [
        ('mote', 48.0, 49.0, 'ember', 2),
        ('mote', 55.0, 47.0, 'ember', 1),
        ('mote', 51.0, 43.0, 'gold', 1),
        ('dot', 57.5, 50.0, EMBER_BRIGHT, 1),
        ('dot', 43.0, 51.0, EMBER_MID, 2),
    ]
    frames.append(p)

    # f6 — heavy recovery 2: rising, blade lifting
    p = make_pose(
        hip=(28.5, 40.0), lean=12.0, head_off=(1.0, 5.8), head_tilt=3.0, eye=0,
        leg_near={'foot': (35.5, 55.0), 'bend': 1},
        leg_far={'foot': (23.0, 55.0), 'bend': 1},
        cloak=mk_cloak((14.2, 47.6), (19.8, 36.5), phase=3.1),
        tabard_sway=0.5,
        shield=mk_shield(38.5, 36.0, -2.0),
        sword=mk_sword(36.0, 36.0, 15.0, 20.0, front=True),
    )
    p['fx_front'] += [
        ('mote', 50.0, 42.0, 'ember', 1),
        ('dot', 45.0, 46.0, EMBER_MID, 2),
        ('dot', 55.0, 39.0, GOLD_MID, 1),
    ]
    frames.append(p)

    # f7 — heavy recovery 3: guard
    p = make_pose(
        hip=(28.0, 38.0), lean=3.0, head_off=(1.0, 5.8), head_tilt=0.0,
        leg_near={'foot': (33.5, 55.0), 'bend': 1},
        leg_far={'foot': (23.5, 55.0), 'bend': 1},
        cloak=mk_cloak((15.4, 48.5), (20.5, 37.0), phase=3.5),
        shield=mk_shield(38.5, 35.5, -5.0),
        sword=mk_sword(33.0, 31.2, -52.0, 20.0, front=True),
    )
    frames.append(p)
    return frames


def build_heavy():
    frames = []
    # f0 — crouching charge 1: sword drawn back, golden glint begins
    p = make_pose(
        hip=(27.5, 39.5), lean=9.0, head_off=(1.0, 5.8), head_tilt=1.0, eye=1,
        leg_near={'foot': (34.0, 55.0), 'bend': 1},
        leg_far={'foot': (21.5, 55.0), 'bend': 1},
        cloak=mk_cloak((14.0, 47.5), (19.8, 36.0), phase=0.4),
        tabard_sway=-0.4,
        shield=mk_shield(39.5, 36.0, -3.0),
        sword=mk_sword(25.0, 35.5, 168.0, 20.0, front=False),
    )
    p['fx_back'] += [
        ('glow', 19.0, 37.0, 5.5, WARM, 120),
        ('glow', 16.5, 37.5, 3.0, PALE, 75),
    ]
    p['fx_front'] += [
        ('dot', 11.0, 38.6, GOLD_BRIGHT, 2),
        ('dot', 15.0, 39.6, GOLD_MID, 1),
        ('mote', 7.0, 39.5, 'gold', 1),
        ('star', 6.5, 37.8, 1, GOLD_WHITE, GOLD_BRIGHT),
    ]
    frames.append(p)

    # f1 — crouching charge 2: deeper coil, glow builds
    p = make_pose(
        hip=(26.0, 42.0), lean=14.0, head_off=(1.0, 5.8), head_tilt=3.0, eye=1,
        leg_near={'foot': (35.0, 55.0), 'bend': 1},
        leg_far={'foot': (20.5, 55.0), 'bend': 1},
        cloak=mk_cloak((13.0, 46.0), (19.3, 35.6), phase=1.0),
        tabard_sway=-0.8,
        shield=mk_shield(40.0, 37.0, -1.0),
        sword=mk_sword(24.0, 36.5, 175.0, 20.0, front=False),
    )
    p['fx_back'] += [
        ('glow', 16.0, 38.0, 8.2, WARM, 170),
        ('glow', 12.5, 38.5, 4.5, PALE, 125),
    ]
    p['fx_front'] += [
        ('star', 8.0, 37.8, 2, GOLD_WHITE, GOLD_BRIGHT),
        ('dot', 13.0, 40.4, GOLD_BRIGHT, 2),
        ('mote', 19.0, 38.0, 'gold', 1),
        ('dot', 5.5, 35.5, GOLD_BRIGHT, 1),
    ]
    frames.append(p)

    # f2 — crouching charge 3: max compression, bright golden charge
    p = make_pose(
        hip=(25.8, 43.2), lean=18.0, chest=-0.3, head_off=(1.0, 5.8), head_tilt=4.0, eye=2,
        leg_near={'foot': (35.2, 55.0), 'bend': 1},
        leg_far={'foot': (20.0, 55.0), 'bend': 1},
        cloak=mk_cloak((12.2, 44.8), (18.8, 35.2), w_hem=10.2, phase=1.6),
        tabard_sway=-1.2,
        shield=mk_shield(40.5, 37.5, 0.0),
        sword=mk_sword(24.5, 37.2, 184.0, 20.0, front=False),
    )
    p['fx_back'] += [
        ('glow', 14.0, 37.4, 10.5, WARM, 205),
        ('glow', 10.0, 37.2, 5.5, PALE, 150),
    ]
    p['fx_front'] += [
        ('star', 7.0, 37.2, 3, GOLD_WHITE, GOLD_BRIGHT, True),
        ('mote', 4.0, 34.0, 'gold', 2),
        ('mote', 12.0, 33.6, 'gold', 2),
        ('mote', 16.5, 41.0, 'gold', 1),
        ('dot', 5.0, 41.0, GOLD_BRIGHT, 1),
        ('speed', 2, 31, 8, 31, (250, 218, 122, 200), 1),
        ('speed', 2, 43, 7, 43, (250, 218, 122, 170), 1),
    ]
    frames.append(p)

    # f3 — explosive lunging thrust 1: long silver-gold piercing smear
    p = make_pose(
        hip=(25.0, 40.5), lean=32.0, chest=0.2, head_off=(1.1, 5.8), head_tilt=-4.0, eye=2,
        leg_near={'foot': (38.0, 55.0), 'bend': 1},
        leg_far={'foot': (11.5, 53.0), 'bend': 1},
        cloak=mk_cloak((7.5, 35.5), (16.0, 30.0), w_hem=10.8, phase=2.0),
        tabard_sway=2.0,
        shield=mk_shield(18.5, 36.2, -25.0, back=True),
        sword=mk_sword(39.0, 34.0, -3.0, 20.0, front=True),
        shadow=(12.5, 3),
    )
    p['fx_back'] += [
        ('poly', [(20, 33.4), (31, 29.2), (47, 28.8), (62.4, 32.9), (47, 38.0), (31, 37.4)], (250, 218, 122, 225)),
        ('poly', [(24, 33.4), (34, 30.8), (48, 30.5), (60.4, 32.9), (48, 36.3), (34, 36.0)], (204, 216, 232, 255)),
        ('poly', [(28, 33.4), (36, 32.3), (48, 32.1), (58.5, 32.9), (48, 34.7), (36, 34.5)], GOLD_WHITE),
        ('speed', 26, 27.0, 46, 27.0, GOLD_BRIGHT, 1),
        ('speed', 32, 24.6, 44, 24.6, STEEL_BRIGHT, 1),
        ('speed', 28, 39.8, 48, 39.8, GOLD_BRIGHT, 1),
        ('speed', 36, 42.0, 46, 42.0, STEEL_BRIGHT, 1),
        ('glow', 54.0, 33.0, 8.0, WARM, 155),
    ]
    p['fx_front'] += [
        ('star', 59.5, 29.8, 2, GOLD_WHITE, GOLD_BRIGHT, True),
        ('dot', 61.0, 35.5, STEEL_WHITE, 1),
        ('mote', 24.0, 41.0, 'gold', 2),
        ('mote', 31.0, 25.0, 'gold', 1),
    ]
    frames.append(p)

    # f4 — explosive lunging thrust 2: full extension, shock burst at tip
    p = make_pose(
        hip=(24.5, 41.0), lean=36.0, chest=0.2, head_off=(1.1, 5.8), head_tilt=-6.0, eye=2,
        leg_near={'foot': (37.5, 55.0), 'bend': 1},
        leg_far={'foot': (10.5, 53.0), 'bend': 1},
        cloak=mk_cloak((6.8, 34.0), (15.5, 29.5), w_hem=11.0, phase=2.5),
        tabard_sway=2.2,
        shield=mk_shield(18.0, 36.6, -30.0, back=True),
        sword=mk_sword(38.5, 33.0, -1.0, 20.0, front=True),
        shadow=(12.5, 3),
    )
    p['fx_back'] += [
        ('poly', [(16, 32.8), (30, 27.8), (48, 27.4), (62.0, 32.6), (48, 37.8), (30, 37.2)], (250, 218, 122, 235)),
        ('poly', [(21, 32.8), (33, 29.8), (48, 29.5), (60.0, 32.6), (48, 35.8), (33, 35.4)], (204, 216, 232, 255)),
        ('poly', [(26, 32.8), (36, 31.6), (48, 31.4), (58.0, 32.6), (48, 34.2), (36, 34.0)], GOLD_WHITE),
        ('speed', 18, 26.2, 42, 26.2, GOLD_BRIGHT, 1),
        ('speed', 26, 23.6, 46, 23.6, STEEL_BRIGHT, 1),
        ('speed', 20, 40.6, 50, 40.6, GOLD_BRIGHT, 1),
        ('speed', 30, 43.0, 48, 43.0, STEEL_BRIGHT, 1),
        ('glow', 55.0, 32.5, 9.0, WARM, 180),
        ('glow', 15.0, 37.0, 6.0, WARM, 100),
    ]
    p['fx_front'] += [
        ('star', 58.0, 28.5, 2, GOLD_WHITE, GOLD_BRIGHT, True),
        ('star', 59.5, 36.0, 1, STEEL_WHITE, STEEL_BRIGHT),
        ('dot', 61.5, 32.5, GOLD_WHITE, 1),
        ('mote', 22.0, 42.0, 'gold', 2),
        ('mote', 34.0, 23.0, 'gold', 1),
        ('mote', 14.0, 30.0, 'gold', 1),
    ]
    frames.append(p)

    # f5 — recovery 1: pulling the blade back, stepped forward
    p = make_pose(
        hip=(27.5, 40.0), lean=16.0, head_off=(1.0, 5.8), head_tilt=0.0, eye=0,
        leg_near={'foot': (36.5, 55.0), 'bend': 1},
        leg_far={'foot': (17.0, 54.0), 'bend': 1},
        cloak=mk_cloak((11.5, 46.5), (18.0, 35.5), phase=2.9),
        tabard_sway=1.0,
        shield=mk_shield(20.2, 36.8, -20.0, back=True),
        sword=mk_sword(37.0, 35.0, 6.0, 20.0, front=True),
    )
    p['fx_back'] += [
        ('poly', [(28, 34.8), (46, 33.2), (56, 35.2), (46, 37.0)], (204, 216, 232, 115)),
        ('glow', 52.0, 35.5, 5.0, WARM, 70),
    ]
    p['fx_front'] += [
        ('mote', 50.0, 36.0, 'gold', 2),
        ('dot', 45.0, 31.0, GOLD_MID, 2),
        ('dot', 54.0, 39.0, GOLD_BRIGHT, 1),
    ]
    frames.append(p)

    # f6 — recovery 2: shield returning, blade rising
    p = make_pose(
        hip=(28.0, 39.0), lean=8.0, head_off=(1.0, 5.8), head_tilt=0.0, eye=0,
        leg_near={'foot': (35.0, 55.0), 'bend': 1},
        leg_far={'foot': (21.5, 55.0), 'bend': 1},
        cloak=mk_cloak((14.2, 47.8), (19.8, 36.6), phase=3.2),
        tabard_sway=0.5,
        shield=mk_shield(38.5, 36.0, -4.0),
        sword=mk_sword(35.5, 34.5, -8.0, 20.0, front=True),
    )
    p['fx_front'] += [
        ('dot', 48.0, 34.0, GOLD_MID, 2),
        ('dot', 52.0, 29.0, GOLD_BRIGHT, 1),
    ]
    frames.append(p)

    # f7 — recovery 3: guard
    p = make_pose(
        hip=(28.0, 38.0), lean=3.0, head_off=(1.0, 5.8), head_tilt=0.0,
        leg_near={'foot': (33.5, 55.0), 'bend': 1},
        leg_far={'foot': (23.5, 55.0), 'bend': 1},
        cloak=mk_cloak((15.4, 48.5), (20.5, 37.0), phase=3.5),
        shield=mk_shield(38.5, 35.5, -5.0),
        sword=mk_sword(33.0, 31.2, -52.0, 20.0, front=True),
    )
    frames.append(p)
    return frames


def build_block():
    frames = []
    specs = [
        # dy, lean, chest, htilt, eye, sh(x,y,angle), sword hand/angle, hem, ctrl, phase, sheen
        (0.0, 7.0, 0.0, -1.0, 0, (38.0, 34.2, -6.0), (23.0, 36.8, 152.0), (14.6, 47.6), (20.0, 36.2), 0.2, 0),
        (1.4, 0.5, -0.4, 2.0, 1, (36.2, 35.6, -13.0), (23.8, 37.6, 155.0), (13.6, 48.3), (19.5, 36.6), 0.8, 1),
        (0.2, 11.0, 0.2, -2.0, 1, (40.0, 34.0, 0.0), (22.4, 36.2, 148.0), (15.4, 47.7), (20.4, 36.3), 1.4, 2),
        (-0.7, 5.0, 0.3, -3.0, 1, (37.6, 32.8, -11.0), (24.0, 36.0, 149.0), (14.2, 47.9), (20.0, 36.2), 2.0, 3),
    ]
    for (dy, lean, chest, htilt, eye, sh_t, sw_t, hem, ctrl, phase, sheen) in specs:
        sh = mk_shield(sh_t[0], sh_t[1], sh_t[2], scale=1.04)
        p = make_pose(
            hip=(27.5, 40.5 + dy), lean=lean, chest=chest,
            head_off=(0.9, 5.7), head_tilt=htilt + dy * 0.5, eye=eye,
            leg_near={'foot': (34.0, 55.0), 'bend': 1},
            leg_far={'foot': (19.5, 55.0), 'bend': 1},
            cloak=mk_cloak(hem, ctrl, w_top=5.8, w_hem=9.6, phase=phase),
            tabard_sway=-0.6 + 0.3 * dy,
            shield=sh,
            sword=mk_sword(sw_t[0], sw_t[1], sw_t[2], 20.0, front=False),
            arm_off_bend=-1,
        )
        # subtle steel sheen pulse sliding across the raised shield
        if sheen == 1:
            # bright diagonal sheen band sweeping across the shield face
            p['fx_back'].append(('glow', sh['x'], sh['y'], 11.0, STEEL, 70))
            for k, (lx, ly, col, sz) in enumerate([
                (-3.6, 2.8, STEEL_BRIGHT, 2), (-2.6, 1.4, STEEL_WHITE, 2), (-1.6, 0.0, STEEL_WHITE, 2),
                (-0.6, -1.4, STEEL_WHITE, 2), (0.4, -2.8, STEEL_WHITE, 2), (1.4, -4.2, STEEL_WHITE, 2),
                (2.4, -5.6, STEEL_WHITE, 2), (3.4, -7.0, STEEL_BRIGHT, 2),
            ]):
                p['fx_front'].append(('dot', *shield_pt(sh, lx, ly), col, sz))
            p['fx_front'] += [
                ('star', *shield_pt(sh, 4.2, -7.6), 2, STEEL_WHITE, STEEL_BRIGHT),
                ('line', [shield_pt(sh, 5.0, -8.0), shield_pt(sh, 2.2, -2.0), shield_pt(sh, 0.2, 3.6)], (242, 248, 255, 190), 1),
                ('dot', *shield_pt(sh, 1.2, 3.8), STEEL_BRIGHT, 1),
            ]
        elif sheen == 2:
            p['fx_front'] += [
                ('dot', *shield_pt(sh, 5.6, 0.2), STEEL_BRIGHT, 2),
                ('dot', *shield_pt(sh, 4.6, 2.4), STEEL_WHITE, 1),
                ('dot', *shield_pt(sh, 3.2, 4.4), STEEL_BRIGHT, 1),
                ('dot', *shield_pt(sh, 0.0, -3.2), GOLD_BRIGHT, 1),
                ('dot', *shield_pt(sh, -5.6, -5.6), IRON_LIGHT, 1),
            ]
        elif sheen == 3:
            p['fx_back'].append(('glow', sh['x'], sh['y'], 9.0, STEEL, 65))
            p['fx_front'] += [
                ('star', *shield_pt(sh, 3.8, -5.4), 2, STEEL_WHITE, STEEL_BRIGHT, True),
                ('dot', *shield_pt(sh, 0.0, -3.2), GOLD_WHITE, 2),
                ('dot', *shield_pt(sh, 0.0, 1.7), GOLD_WHITE, 1),
                ('line', [shield_pt(sh, 5.2, -8.0), shield_pt(sh, 3.8, -4.6), shield_pt(sh, 4.6, -1.2)], (242, 248, 255, 170), 1),
                ('star', 34.4, 15.4 + dy, 1, STEEL_WHITE, STEEL_BRIGHT),
            ]
        else:
            p['fx_front'] += [
                ('dot', *shield_pt(sh, 5.8, -6.8), STEEL_BRIGHT, 1),
                ('dot', *shield_pt(sh, 6.2, -4.4), IRON_LIGHT, 1),
            ]
        frames.append(p)
    return frames


def build_parry():
    frames = []
    # f0 — coil: shield cocked inward, sword drawn back
    p = make_pose(
        hip=(27.0, 40.0), lean=0.0, head_off=(1.0, 5.8), head_tilt=-1.0, eye=1,
        leg_near={'foot': (32.5, 55.0), 'bend': 1},
        leg_far={'foot': (21.0, 55.0), 'bend': 1},
        cloak=mk_cloak((14.2, 47.5), (19.8, 36.2), phase=0.3),
        tabard_sway=-0.6,
        shield=mk_shield(34.0, 32.5, 26.0, scale=1.0),
        sword=mk_sword(23.0, 34.5, 158.0, 20.0, front=False),
    )
    p['fx_back'].append(('glow', 37.0, 28.0, 4.0, WARM, 60))
    p['fx_front'] += [
        ('dot', *shield_pt(p['shield'], 5.4, -7.0), GOLD_BRIGHT, 2),
        ('star', *shield_pt(p['shield'], 5.4, -7.0), 1, GOLD_WHITE, GOLD_BRIGHT),
    ]
    frames.append(p)

    # f1 — shield sweeps outward, first golden arc
    p = make_pose(
        hip=(28.5, 39.5), lean=8.0, head_off=(1.0, 5.8), head_tilt=-2.0, eye=2,
        leg_near={'foot': (33.5, 55.0), 'bend': 1},
        leg_far={'foot': (20.5, 55.0), 'bend': 1},
        cloak=mk_cloak((13.6, 46.8), (19.5, 35.8), phase=0.9),
        tabard_sway=0.4,
        shield=mk_shield(40.5, 29.8, -26.0, scale=1.0),
        sword=mk_sword(21.5, 36.0, 150.0, 20.0, front=False),
    )
    p['fx_back'] += [
        ('arc', 33.0, 33.0, 9.5, 19.5, -98.0, -44.0, GOLD_WHITE, GOLD_BRIGHT),
        ('glow', 41.0, 29.0, 8.0, WARM, 115),
    ]
    p['fx_front'] += [
        ('star', 44.5, 24.5, 2, GOLD_WHITE, GOLD_BRIGHT, True),
        ('dot', 47.5, 28.0, GOLD_BRIGHT, 2),
        ('dot', 36.0, 19.0, GOLD_WHITE, 1),
    ]
    frames.append(p)

    # f2 — full parry flash: shield extended out, blazing golden crescent
    p = make_pose(
        hip=(29.5, 39.5), lean=12.0, chest=0.2, head_off=(1.0, 5.8), head_tilt=-3.0, eye=2,
        leg_near={'foot': (34.5, 55.0), 'bend': 1},
        leg_far={'foot': (20.5, 55.0), 'bend': 1},
        cloak=mk_cloak((12.2, 44.5), (18.6, 33.8), w_hem=10.6, phase=1.5),
        tabard_sway=1.0,
        shield=mk_shield(44.0, 28.0, -46.0, scale=1.0),
        sword=mk_sword(23.0, 35.0, 160.0, 20.0, front=False),
    )
    p['fx_back'] += [
        ('arc', 31.0, 32.0, 12.0, 27.5, -113.0, -22.0, (250, 218, 122, 115), (142, 98, 48, 45)),
        ('arc', 31.0, 32.0, 19.5, 23.5, -98.0, -38.0, (250, 218, 122, 255), (255, 168, 48, 230)),
        ('arc', 31.0, 32.0, 18.5, 27.6, -112.0, -25.0, GOLD_WHITE, GOLD_BRIGHT),
        ('glow', 45.0, 25.0, 13.0, WARM, 170),
        ('glow', 43.0, 26.0, 6.0, PALE, 125),
    ]
    p['fx_front'] += [
        ('star', 47.0, 22.5, 4, GOLD_WHITE, GOLD_BRIGHT, True),
        ('star', 52.0, 28.0, 2, GOLD_WHITE, GOLD_BRIGHT, True),
        ('star', 38.5, 15.5, 2, GOLD_BRIGHT, GOLD_MID),
        ('mote', 56.0, 19.0, 'gold', 2),
        ('mote', 27.0, 12.0, 'gold', 2),
        ('dot', 51.5, 14.5, GOLD_WHITE, 1),
        ('dot', 48.5, 34.5, GOLD_BRIGHT, 2),
        ('dot', 23.5, 22.0, GOLD_BRIGHT, 1),
        ('dot', 33.0, 6.5, GOLD_BRIGHT, 1),
    ]
    frames.append(p)

    # f3 — follow-through: shield sweeping down-out, fading crescent
    p = make_pose(
        hip=(29.0, 39.5), lean=10.0, head_off=(1.0, 5.8), head_tilt=-1.0, eye=1,
        leg_near={'foot': (34.0, 55.0), 'bend': 1},
        leg_far={'foot': (21.0, 55.0), 'bend': 1},
        cloak=mk_cloak((13.4, 46.8), (19.2, 35.8), phase=2.0),
        tabard_sway=0.6,
        shield=mk_shield(42.5, 33.5, -22.0, scale=1.0),
        sword=mk_sword(22.5, 35.0, 156.0, 20.0, front=False),
    )
    p['fx_back'] += [
        ('arc', 32.0, 33.0, 12.5, 25.2, -72.0, -6.0, (255, 246, 206, 165), (250, 218, 122, 105)),
        ('arc', 32.0, 33.0, 19.5, 25.5, -72.0, -6.0, (255, 246, 206, 225), (250, 218, 122, 170)),
        ('glow', 44.0, 31.0, 8.0, WARM, 100),
    ]
    p['fx_front'] += [
        ('star', 48.0, 27.0, 2, GOLD_WHITE, GOLD_BRIGHT),
        ('mote', 46.0, 36.0, 'gold', 1),
        ('dot', 38.0, 20.0, GOLD_BRIGHT, 1),
        ('dot', 51.0, 22.0, GOLD_BRIGHT, 2),
    ]
    frames.append(p)

    # f4 — recovery to guard
    p = make_pose(
        hip=(28.0, 39.0), lean=5.0, head_off=(1.0, 5.8), head_tilt=0.0, eye=0,
        leg_near={'foot': (33.0, 55.0), 'bend': 1},
        leg_far={'foot': (22.0, 55.0), 'bend': 1},
        cloak=mk_cloak((14.8, 48.2), (20.2, 36.9), phase=2.5),
        shield=mk_shield(38.5, 35.0, -7.0, scale=1.0),
        sword=mk_sword(32.8, 31.4, -54.0, 20.0, front=True),
    )
    p['fx_back'].append(('glow', 42.0, 28.0, 5.0, WARM, 50))
    p['fx_front'] += [
        ('dot', 43.0, 28.0, GOLD_MID, 2),
        ('dot', 46.0, 24.0, GOLD_BRIGHT, 1),
        ('mote', 40.0, 21.5, 'gold', 1),
    ]
    frames.append(p)
    return frames


def build_estus():
    frames = []
    spear_sh = mk_shield(21.5, 32.5, 18.0, scale=0.9, back=True, arm=False)

    def flask_center(fh, angle):
        off = rot_vec((0.0, -1.6), angle)
        return (fh[0] + off[0], fh[1] + off[1])

    specs = [
        # hip_y, lean, chest, head_tilt, eye, sword hand/angle, flask hand, flask angle, glow_r, glow_a, hem, ctrl, phase
        (38.0, 3.0, 0.0, 0.0, 0, (33.5, 36.0, 62.0), (33.8, 38.0), 8.0, 4.5, 110, (15.5, 48.5), (20.5, 37.0), 0.2),
        (38.0, 2.0, 0.2, -1.0, 1, (34.0, 36.3, 64.0), (35.5, 33.5), 4.0, 5.5, 140, (15.0, 48.2), (20.2, 36.8), 0.6),
        (37.9, 1.0, 0.3, -6.0, 1, (34.0, 36.2, 65.0), (37.5, 26.5), -48.0, 6.5, 160, (14.6, 48.0), (20.0, 36.5), 1.0),
        (37.9, -2.0, 0.4, -11.0, 0, (33.8, 36.5, 66.0), (38.0, 24.5), -76.0, 8.0, 180, (15.2, 48.3), (20.3, 36.6), 1.5),
        (38.0, 1.0, 0.3, -3.0, 1, (34.0, 36.2, 64.0), (36.0, 31.5), -14.0, 5.5, 120, (15.6, 48.5), (20.4, 37.0), 2.0),
        (38.0, 3.0, 0.0, 0.0, 0, (33.5, 36.0, 62.0), (33.8, 38.0), 8.0, 4.0, 80, (15.4, 48.5), (20.5, 37.0), 2.5),
    ]
    front_fx = [
        [('mote', 36.0, 34.0, 'amber', 1), ('dot', 31.5, 35.5, GOLD_BRIGHT, 1)],
        [('mote', 37.0, 29.0, 'amber', 2), ('mote', 33.0, 31.0, 'amber', 1), ('dot', 39.0, 32.0, EMBER_CORE, 1)],
        [('mote', 39.0, 21.0, 'amber', 2), ('mote', 32.0, 19.0, 'amber', 1), ('mote', 40.0, 27.0, 'amber', 1),
         ('dot', 34.5, 16.5, GOLD_BRIGHT, 1)],
        [('mote', 42.0, 19.0, 'amber', 2), ('mote', 31.0, 15.0, 'amber', 2), ('mote', 24.0, 27.0, 'amber', 2),
         ('mote', 43.0, 33.0, 'amber', 1), ('mote', 37.0, 11.0, 'amber', 1), ('dot', 19.0, 36.0, GOLD_BRIGHT, 1),
         ('dot', 45.5, 25.0, EMBER_CORE, 1), ('dot', 28.5, 22.5, GOLD_BRIGHT, 1)],
        [('mote', 43.0, 14.0, 'amber', 1), ('mote', 27.0, 12.0, 'amber', 2), ('mote', 22.0, 24.0, 'amber', 1),
         ('mote', 45.0, 29.0, 'amber', 1), ('mote', 33.0, 9.0, 'amber', 1), ('dot', 40.0, 22.0, GOLD_BRIGHT, 1)],
        [('mote', 41.0, 17.0, 'amber', 1), ('mote', 29.0, 10.0, 'amber', 1), ('mote', 24.0, 28.0, 'amber', 1),
         ('dot', 38.0, 14.0, GOLD_BRIGHT, 1)],
    ]
    for idx, (hy, lean, chest, htilt, eye, sw, fh, fa, gr, ga, hem, ctrl, phase) in enumerate(specs):
        p = make_pose(
            hip=(28.0, hy), lean=lean, chest=chest,
            head_off=(0.8 if idx in (2, 3) else 1.0, 5.8), head_tilt=htilt, eye=eye,
            leg_near={'foot': (32.0, 55.0), 'bend': 1},
            leg_far={'foot': (23.5, 55.0), 'bend': 1},
            cloak=mk_cloak(hem, ctrl, phase=phase),
            shield=spear_sh,
            sword=mk_sword(sw[0], sw[1], sw[2], 20.0, front=True),
            flask={'x': fh[0], 'y': fh[1], 'angle': fa, 'bend': -1},
        )
        fc = flask_center(fh, fa)
        p['fx_back'].append(('glow', fc[0], fc[1], gr, AMBER, ga))
        if idx in (2, 3):
            p['fx_back'].append(('glow', fc[0], fc[1], gr * 0.5, PALE, ga - 20))
        p['fx_front'] += front_fx[idx]
        frames.append(p)
    return frames


def build_hurt():
    frames = []
    # f0 — sharp impact: torso snaps back, shield thrown wide, cloak whips
    p = make_pose(
        hip=(26.0, 38.5), lean=-14.0, head_off=(0.6, 5.8), head_tilt=-14.0, eye=0,
        leg_far={'foot': (19.5, 55.0), 'bend': 1},
        leg_near={'foot': (32.0, 55.0), 'bend': 1},
        cloak=mk_cloak((42.0, 21.0), (31.0, 19.5), w_top=5.6, w_hem=10.5, phase=0.6),
        tabard_sway=0.8,
        shield=mk_shield(35.5, 27.5, -35.0, scale=1.0),
        sword=mk_sword(17.5, 26.5, -130.0, 20.0, front=False),
    )
    p['fx_front'] += [
        ('star', 45.5, 30.0, 2, STEEL_WHITE, CRIMSON_HIGH, True),
        ('dot', 47.5, 26.0, CRIMSON_HIGH, 1),
        ('dot', 49.0, 33.0, STEEL_WHITE, 1),
        ('dot', 43.0, 34.0, CRIMSON_MID, 2),
    ]
    frames.append(p)

    # f1 — peak stagger: arched back on one leg, cloak whipped high
    p = make_pose(
        hip=(24.0, 40.0), lean=-26.0, chest=0.2, head_off=(0.6, 5.8), head_tilt=-16.0, eye=0,
        leg_far={'foot': (17.5, 55.0), 'bend': 1},
        leg_near={'foot': (31.5, 51.5), 'bend': 1},
        cloak=mk_cloak((43.5, 19.0), (31.0, 17.5), w_top=5.6, w_hem=10.8, phase=1.2),
        tabard_sway=-1.5,
        shield=mk_shield(34.5, 29.5, 18.0, scale=1.0),
        sword=mk_sword(16.0, 34.5, -118.0, 20.0, front=False),
    )
    p['fx_back'] += [
        ('speed', 2, 33, 9, 33, (184, 192, 218, 130), 1),
        ('speed', 2, 40, 8, 40, (132, 136, 154, 100), 1),
        ('dust', 16.5, 53.6, 2.2, 3, 3),
    ]
    p['fx_front'] += [
        ('star', 38.5, 21.0, 1, STEEL_WHITE, STEEL_BRIGHT),
        ('dot', 41.5, 25.0, STEEL_BRIGHT, 1),
    ]
    frames.append(p)

    # f2 — catching balance: deep crouch on back leg
    p = make_pose(
        hip=(25.5, 42.5), lean=-8.0, head_off=(0.8, 5.8), head_tilt=-4.0, eye=0,
        leg_far={'foot': (19.0, 55.0), 'bend': 1},
        leg_near={'foot': (31.5, 55.0), 'bend': 1},
        cloak=mk_cloak((11.5, 39.0), (18.5, 30.5), w_top=5.6, w_hem=10.5, phase=1.9),
        tabard_sway=-0.6,
        shield=mk_shield(39.0, 35.5, 6.0, scale=1.0),
        sword=mk_sword(21.5, 38.5, 150.0, 20.0, front=False),
    )
    p['fx_back'].append(('dust', 17.5, 53.8, 2.5, 4, 4))
    p['fx_front'] += [
        ('dot', 14.0, 52.0, STONE_LIGHT, 2),
        ('dot', 36.0, 52.5, STONE_MID, 2),
    ]
    frames.append(p)

    # f3 — recovering toward guard
    p = make_pose(
        hip=(27.5, 40.0), lean=4.0, chest=0.1, head_off=(1.0, 5.8), head_tilt=2.0, eye=0,
        leg_near={'foot': (32.5, 55.0), 'bend': 1},
        leg_far={'foot': (22.0, 55.0), 'bend': 1},
        cloak=mk_cloak((14.8, 48.0), (20.2, 36.8), phase=2.5),
        shield=mk_shield(38.5, 35.5, -3.0, scale=1.0),
        sword=mk_sword(33.0, 33.5, -80.0, 20.0, front=True),
    )
    p['fx_back'].append(('dust', 20.0, 53.6, 2.0, 5, 3))
    frames.append(p)
    return frames


def build_death():
    frames = []
    # f0 — fatal hit: sword slips, shield droops, knees buckle
    p = make_pose(
        hip=(27.0, 40.0), lean=-10.0, head_off=(0.8, 5.8), head_tilt=-12.0, eye=0,
        leg_near={'foot': (33.0, 55.0), 'bend': 1},
        leg_far={'foot': (22.0, 55.0), 'bend': 1},
        cloak=mk_cloak((13.5, 35.0), (19.5, 29.5), w_hem=10.5, phase=0.5),
        tabard_sway=0.6,
        shield=mk_shield(38.5, 39.5, 22.0, scale=1.0),
        sword=mk_sword(37.5, 34.5, 68.0, 20.0, front=True),
        arm_main_hand=(35.0, 31.8),
        arm_main_bend=1,
    )
    p['fx_front'] += [
        ('star', 44.5, 31.5, 2, STEEL_WHITE, CRIMSON_HIGH, True),
        ('dot', 47.0, 28.0, CRIMSON_MID, 2),
        ('dot', 41.5, 27.5, CRIMSON_HIGH, 1),
    ]
    frames.append(p)

    # f1 — dropping to knees, sword clatters onto the stone
    p = make_pose(
        hip=(27.0, 45.8), lean=8.0, head_off=(0.8, 5.8), head_tilt=14.0, eye=0,
        leg_near={'knee': (32.5, 51.5), 'ankle': (25.5, 53.5), 'toe': (22.0, 54.5)},
        leg_far={'knee': (25.0, 52.0), 'ankle': (17.5, 54.0), 'toe': (14.5, 54.8)},
        cloak=mk_cloak((17.5, 52.5), (19.5, 41.5), w_top=5.8, w_hem=11.5, phase=0.9),
        tabard=False,
        shield=mk_shield(39.0, 41.0, 34.0, scale=1.0),
        sword=None,
        arm_main_hand=(35.5, 41.5),
        ground_sword={'x': 53.8, 'y': 53.8, 'angle': 184.0, 'len': 20.0},
        shadow=(13, 3.2),
    )
    p['fx_front'] += [
        ('wisp', 34.5, 45.0, 8.0, 0.4, CLOTH_MID, STONE_MID, STONE_DARK, 1.6, 2),
        ('wisp', 23.5, 43.0, 6.0, 1.6, CLOTH_MID, STONE_MID, STONE_DARK, 1.4, 1),
        ('dot', 47.0, 50.5, STONE_LIGHT, 2),
        ('dot', 44.0, 51.5, STONE_HIGH, 1),
    ]
    frames.append(p)

    # f2 — slumped kneeling, shield collapses onto the ground
    p = make_pose(
        hip=(27.0, 46.5), lean=26.0, head_off=(0.8, 5.8), head_tilt=28.0, eye=0,
        leg_near={'knee': (32.8, 51.8), 'ankle': (25.5, 53.8), 'toe': (22.0, 54.6)},
        leg_far={'knee': (24.8, 52.3), 'ankle': (17.2, 54.2), 'toe': (14.2, 54.9)},
        cloak=mk_cloak((15.5, 52.8), (18.5, 42.5), w_top=5.8, w_hem=12.0, phase=1.4),
        tabard=False,
        shield=None,
        sword=None,
        arm_main_hand=(32.5, 48.0),
        arm_off_hand=(35.0, 44.0),
        ground_shield={'x': 42.0, 'y': 49.5, 'angle': 62.0, 'scale': 1.0},
        ground_sword={'x': 54.0, 'y': 53.6, 'angle': 183.0, 'len': 20.0},
        shadow=(14, 3.2),
    )
    p['fx_front'] += [
        ('wisp', 36.0, 38.0, 10.0, 1.0, CLOTH_MID, STONE_MID, STONE_DARK, 1.8, 2),
        ('wisp', 25.0, 40.0, 12.0, 2.2, CLOTH_MID, STONE_MID, STONE_DARK, 1.8, 2),
        ('wisp', 31.0, 45.0, 8.0, 0.3, CLOTH_MID, STONE_MID, STONE_DARK, 1.5, 1),
        ('dot', 50.0, 46.0, STONE_LIGHT, 2),
    ]
    frames.append(p)

    # f3 — pitching forward toward the stone
    p = make_pose(
        hip=(27.0, 48.5), lean=54.0, head_off=(0.9, 5.8), head_tilt=48.0, eye=0,
        leg_near={'knee': (33.0, 51.8), 'ankle': (26.0, 53.8), 'toe': (23.0, 54.6)},
        leg_far={'knee': (25.0, 52.3), 'ankle': (17.5, 54.2), 'toe': (14.5, 54.9)},
        cloak=mk_cloak((15.5, 51.5), (22.0, 39.5), w_top=5.8, w_hem=11.5, phase=1.9),
        tabard=False,
        shield=None,
        sword=None,
        arm_main_hand=(44.0, 53.0),
        arm_main_bend=1,
        arm_off_hand=(29.5, 50.5),
        arm_off_bend=-1,
        ground_shield={'x': 44.5, 'y': 49.5, 'angle': 68.0, 'scale': 1.0},
        ground_sword={'x': 54.0, 'y': 53.8, 'angle': 184.0, 'len': 20.0},
        shadow=(15, 3.2),
    )
    p['fx_front'] += [
        ('wisp', 43.0, 34.5, 11.0, 0.5, CLOTH_MID, STONE_MID, STONE_DARK, 1.8, 2),
        ('wisp', 33.0, 35.0, 13.0, 1.8, CLOTH_MID, STONE_MID, STONE_DARK, 2.0, 2),
        ('wisp', 24.0, 42.0, 9.0, 2.7, CLOTH_MID, STONE_MID, STONE_DARK, 1.6, 2),
        ('wisp', 39.0, 43.5, 8.0, 3.4, CLOTH_MID, STONE_MID, STONE_DARK, 1.5, 1),
    ]
    frames.append(p)

    # f4 — collapsed prone on the stone
    p = make_pose(
        hip=(25.0, 51.2), lean=78.0, head_off=(1.0, 5.8), head_tilt=62.0, eye=0,
        leg_near={'knee': (20.3, 52.0), 'ankle': (13.1, 52.8), 'toe': (9.7, 53.4)},
        leg_far={'knee': (18.2, 53.2), 'ankle': (11.0, 53.8), 'toe': (8.2, 54.2)},
        cloak=mk_cloak((12.5, 51.0), (24.0, 39.0), w_top=5.8, w_hem=12.0, phase=2.3),
        tabard=False,
        shield=None,
        sword=None,
        arm_main_hand=(31.2, 53.8),
        arm_main_bend=-1,
        arm_off_hand=(46.5, 53.4),
        arm_off_bend=1,
        ground_shield={'x': 52.0, 'y': 50.2, 'angle': 66.0, 'scale': 0.85},
        ground_sword={'x': 53.8, 'y': 54.2, 'angle': 185.0, 'len': 20.0},
        shadow=(16, 3.5),
    )
    p['fx_front'] += [
        ('wisp', 44.0, 40.0, 13.0, 0.9, CLOTH_MID, STONE_MID, STONE_DARK, 2.0, 2),
        ('wisp', 34.0, 38.0, 15.0, 2.0, CLOTH_MID, STONE_MID, STONE_DARK, 2.2, 2),
        ('wisp', 23.0, 44.0, 11.0, 3.0, CLOTH_MID, STONE_MID, STONE_DARK, 1.8, 2),
        ('wisp', 15.0, 46.0, 10.0, 4.1, CLOTH_MID, STONE_MID, STONE_DARK, 1.7, 2),
        ('wisp', 48.0, 42.0, 9.0, 5.0, CLOTH_MID, STONE_MID, STONE_DARK, 1.5, 1),
        ('dot', 47.5, 36.0, STONE_MID, 2),
        ('dot', 39.0, 33.5, CLOTH_MID, 2),
    ]
    frames.append(p)

    # f5 — final settle: ash wisps rise, body lies still
    p = make_pose(
        hip=(25.0, 51.5), lean=80.0, chest=-0.2, head_off=(1.0, 5.4), head_tilt=64.0, eye=0,
        leg_near={'knee': (20.2, 52.6), 'ankle': (12.8, 53.2), 'toe': (9.6, 53.8)},
        leg_far={'knee': (17.8, 53.5), 'ankle': (10.6, 53.9), 'toe': (8.0, 54.4)},
        cloak=mk_cloak((11.5, 51.8), (20.5, 40.5), w_top=5.8, w_hem=12.5, phase=2.9),
        tabard=False,
        shield=None,
        sword=None,
        arm_main_hand=(31.0, 54.0),
        arm_main_bend=-1,
        arm_off_hand=(45.8, 53.8),
        arm_off_bend=1,
        ground_shield={'x': 52.0, 'y': 50.0, 'angle': 70.0, 'scale': 0.85},
        ground_sword={'x': 53.6, 'y': 54.3, 'angle': 186.0, 'len': 20.0},
        shadow=(16.5, 3.5),
    )
    p['fx_front'] += [
        ('wisp', 43.0, 39.0, 15.0, 1.4, CLOTH_MID, STONE_MID, STONE_DARK, 2.2, 2),
        ('wisp', 33.0, 37.0, 17.0, 2.5, CLOTH_MID, STONE_MID, STONE_DARK, 2.4, 2),
        ('wisp', 22.0, 42.0, 13.0, 3.5, CLOTH_MID, STONE_MID, STONE_DARK, 2.0, 2),
        ('wisp', 14.0, 45.0, 11.0, 4.6, CLOTH_MID, STONE_MID, STONE_DARK, 1.8, 2),
        ('wisp', 48.0, 41.0, 10.0, 5.5, CLOTH_MID, STONE_MID, STONE_DARK, 1.6, 2),
        ('wisp', 28.0, 33.0, 9.0, 0.7, CLOTH_MID, STONE_MID, STONE_DARK, 1.5, 1),
        ('mote', 38.0, 30.0, 'ash', 2),
        ('mote', 20.0, 30.0, 'ash', 2),
        ('mote', 30.0, 24.0, 'ash', 1),
        ('mote', 45.0, 27.0, 'ash', 2),
        ('mote', 16.0, 36.0, 'ash', 1),
        ('mote', 50.0, 34.0, 'ash', 1),
        ('dot', 36.0, 20.0, STONE_MID, 1),
        ('dot', 24.0, 18.0, CLOTH_LIGHT, 1),
        ('dot', 42.0, 15.0, STONE_LIGHT, 1),
    ]
    frames.append(p)
    return frames


ROWS = [
    ('Idle', 6, 'build_idle'),
    ('Run', 8, 'build_run'),
    ('Roll', 6, 'build_roll'),
    ('Attack1', 6, 'build_attack1'),
    ('Attack2', 6, 'build_attack2'),
    ('Attack3', 8, 'build_attack3'),
    ('HeavyAttack', 8, 'build_heavy'),
    ('Block', 4, 'build_block'),
    ('Parry', 5, 'build_parry'),
    ('EstusDrink', 6, 'build_estus'),
    ('Hurt', 4, 'build_hurt'),
    ('Death', 6, 'build_death'),
]


def build_sheet():
    sheet = new_sheet(W, H, 8, 12)
    builders = {
        'build_idle': build_idle,
        'build_run': build_run,
        'build_roll': build_roll,
        'build_attack1': build_attack1,
        'build_attack2': build_attack2,
        'build_attack3': build_attack3,
        'build_heavy': build_heavy,
        'build_block': build_block,
        'build_parry': build_parry,
        'build_estus': build_estus,
        'build_hurt': build_hurt,
        'build_death': build_death,
    }
    for row, (name, count, bname) in enumerate(ROWS):
        fn = builders.get(bname)
        if fn is None:
            continue
        frames = fn()
        assert len(frames) == count, f'{name}: expected {count} frames, got {len(frames)}'
        for col, pose in enumerate(frames):
            paste_cell(sheet, render_pose(pose), col, row)
    return sheet


def main():
    out_dir = os.path.join(ROOT_DIR, 'assets', 'sprites')
    os.makedirs(out_dir, exist_ok=True)
    sheet = build_sheet()
    out_path = os.path.join(out_dir, 'player.png')
    sheet.save(out_path)
    print(f'Saved {out_path} ({sheet.size[0]}x{sheet.size[1]}, mode={sheet.mode})')


if __name__ == '__main__':
    main()
