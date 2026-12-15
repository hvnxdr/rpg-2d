#!/usr/bin/env python3
"""Generate all enemy sprite sheets for Ashes of the Sunken Cathedral.

Outputs (RGBA PNG, crisp pixel art with 1px dark outline):
  assets/sprites/enemies/hollow_soldier.png  384x288  (48x48 cells, 8x6)
  assets/sprites/enemies/crossbowman.png     384x288  (48x48 cells, 8x6)
  assets/sprites/enemies/skeleton.png        384x288  (48x48 cells, 8x6)
  assets/sprites/enemies/acolyte.png         384x288  (48x48 cells, 8x6)
  assets/sprites/enemies/halberdier.png      512x384  (64x64 cells, 8x6)
"""
from __future__ import annotations

import math
import os
import sys

from PIL import Image, ImageDraw

TOOLS_DIR = os.path.dirname(os.path.abspath(__file__))
ROOT_DIR = os.path.dirname(TOOLS_DIR)
if TOOLS_DIR not in sys.path:
    sys.path.insert(0, TOOLS_DIR)

from palette import (  # noqa: E402
    OUTLINE, VOID_DARK, SHADOW, SHADOW_SOFT,
    STONE_DEEP, STONE_DARK, STONE_MID, STONE_LIGHT, STONE_HIGH,
    IRON_DARK, IRON_MID, IRON_LIGHT, STEEL_BRIGHT, STEEL_WHITE,
    BRONZE_DARK, BRONZE_MID, GOLD_MID, GOLD_BRIGHT, GOLD_WHITE,
    BLOOD_DEEP, CRIMSON_DARK, CRIMSON_MID, CRIMSON_HIGH,
    EMBER_DARK, EMBER_MID, EMBER_BRIGHT, EMBER_CORE,
    BONE_DARK, BONE_MID, BONE_LIGHT,
    HOLLOW_DARK, HOLLOW_MID,
    CLOTH_DARK, CLOTH_MID, CLOTH_LIGHT,
    CURSE_DARK, CURSE_MID, CURSE_BRIGHT, FOG_PALE,
    MOSS_DARK, MOSS_MID,
    add_outline, draw_shadow, draw_glow, draw_arc_smear,
    new_sheet, paste_cell,
)

ENEMY_DIR = os.path.join(ROOT_DIR, "assets", "sprites", "enemies")

# ---------------------------------------------------------------------------
# Derived supporting tones (kept close to the shared dark-fantasy palette)
# ---------------------------------------------------------------------------
RUST_DARK = (82, 40, 24, 255)
RUST_MID = (132, 66, 34, 255)
RUST_LIGHT = (184, 100, 48, 255)
WOOD_DARK = (56, 36, 24, 255)
WOOD_MID = (92, 60, 34, 255)
WOOD_LIGHT = (130, 86, 48, 255)
LEATHER_MID = (108, 72, 40, 255)
LEATHER_LIGHT = BRONZE_MID
PURPLE_BLACK = (24, 14, 38, 255)
PURPLE_DEEP = (42, 22, 72, 255)
PURPLE_MID = (78, 40, 126, 255)

ROWS = 6
COLS = 8
ROW_FRAMES = [4, 6, 7, 3, 4, 6]  # Idle, Walk, Attack, Hurt, Stagger, Death


# ---------------------------------------------------------------------------
# Small drawing / effect utilities
# ---------------------------------------------------------------------------
def rad(deg: float) -> float:
    return math.radians(deg)


def vec(deg: float) -> tuple[float, float]:
    r = rad(deg)
    return math.cos(r), math.sin(r)


def ip(x: float, y: float) -> tuple[int, int]:
    return int(round(x)), int(round(y))


def thick_line(d: ImageDraw.ImageDraw, p1, p2, width: int, fill, outline=OUTLINE, caps: bool = True) -> None:
    x1, y1 = ip(*p1)
    x2, y2 = ip(*p2)
    if outline is not None:
        d.line([(x1, y1), (x2, y2)], fill=outline, width=width + 2)
        if caps and width <= 4:
            r = width // 2 + 1
            for px, py in ((x1, y1), (x2, y2)):
                d.ellipse((px - r, py - r, px + r, py + r), fill=outline)
    d.line([(x1, y1), (x2, y2)], fill=fill, width=width)
    if caps and width <= 4:
        r = width // 2
        for px, py in ((x1, y1), (x2, y2)):
            if r >= 1:
                d.ellipse((px - r, py - r, px + r, py + r), fill=fill)
            else:
                d.point((px, py), fill=fill)


def poly(d: ImageDraw.ImageDraw, pts, fill, outline=OUTLINE):
    ipts = [ip(x, y) for x, y in pts]
    d.polygon(ipts, fill=fill, outline=outline)


def rect(d: ImageDraw.ImageDraw, x0, y0, x1, y1, fill, outline=None):
    d.rectangle((int(x0), int(y0), int(x1), int(y1)), fill=fill, outline=outline)


def ell(d: ImageDraw.ImageDraw, x0, y0, x1, y1, fill, outline=OUTLINE, width=1):
    d.ellipse((int(x0), int(y0), int(x1), int(y1)), fill=fill, outline=outline, width=width)


def px(d: ImageDraw.ImageDraw, x, y, fill):
    d.point((int(round(x)), int(round(y))), fill=fill)


def draw_star(cell: Image.Image, x: float, y: float, arm: int,
              core=GOLD_WHITE, arm_col=GOLD_BRIGHT, diag_col=GOLD_MID,
              glow_col=(250, 218, 122),
              glow_r: float | None = None, glow_a: int = 180) -> None:
    """Crisp 4-point sparkle with a soft additive halo (used for telegraphs)."""
    ix, iy = ip(x, y)
    if glow_r and glow_r > 0:
        draw_glow(cell, ix, iy, glow_r, glow_col, glow_a)
    d = ImageDraw.Draw(cell)
    if arm <= 0:
        d.point((ix, iy), fill=core)
        return
    for i in range(1, arm + 1):
        col = arm_col if i < arm else GOLD_MID
        d.point((ix + i, iy), fill=col)
        d.point((ix - i, iy), fill=col)
        d.point((ix, iy + i), fill=col)
        d.point((ix, iy - i), fill=col)
    # thicken the heart of the star for larger glints
    if arm >= 2:
        for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            d.point((ix + dx, iy + dy), fill=arm_col)
    d.point((ix, iy), fill=core)
    if arm >= 4:
        # extra cross-glint thickness at arm 2
        for dx, dy in ((2, 0), (-2, 0), (0, 2), (0, -2)):
            d.point((ix + dx, iy + dy), fill=GOLD_WHITE)
    if arm >= 3:
        for dx, dy in ((-1, -1), (1, -1), (-1, 1), (1, 1)):
            d.point((ix + dx, iy + dy), fill=diag_col)


def draw_glint(cell: Image.Image, x: float, y: float, level: int) -> None:
    """Escalating weapon/bolt glint telegraph: level 1 (small) .. 4 (big)."""
    if level <= 0:
        return
    arm = {1: 2, 2: 2, 3: 3, 4: 4, 5: 5}.get(level, 3)
    glow_r = {1: 4.5, 2: 6.0, 3: 8.0, 4: 10.0, 5: 13.0}.get(level, 6.0)
    glow_a = {1: 120, 2: 150, 3: 185, 4: 215, 5: 230}.get(level, 150)
    draw_star(cell, x, y, arm, core=GOLD_WHITE, arm_col=GOLD_BRIGHT,
              diag_col=GOLD_MID, glow_col=GOLD_BRIGHT, glow_r=glow_r, glow_a=glow_a)
    if level >= 3:
        # secondary tiny sparkle twinkling next to the main one
        sx = x + (4 if (int(x) % 2 == 0) else -4)
        sy = y - 2
        draw_star(cell, sx, sy, 1, core=STEEL_WHITE, arm_col=GOLD_BRIGHT,
                  glow_col=GOLD_BRIGHT, glow_r=3.0, glow_a=120)


def draw_eye_glow(cell: Image.Image, x: float, y: float, power: float = 1.0,
                  color=(255, 168, 48)) -> None:
    if power <= 0:
        return
    r = 2.4 + 1.5 * power
    a = min(225, int(55 + 60 * power))
    draw_glow(cell, x, y, r, color, a)
    if power >= 1.6:
        draw_glow(cell, x, y, 1.8 + 0.5 * power, (255, 236, 148), min(220, int(140 + 30 * power)))


def draw_dust(cell: Image.Image, puffs, color=(132, 136, 154)) -> None:
    """puffs: iterable of (x, y, rx, ry, alpha)."""
    fx = Image.new("RGBA", cell.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(fx)
    for x, y, rx, ry, a in puffs:
        d.ellipse((int(x - rx), int(y - ry), int(x + rx), int(y + ry)), fill=(color[0], color[1], color[2], a))
    cell.alpha_composite(fx)


def draw_motes(cell: Image.Image, pts, color=(255, 236, 148), glow: bool = False) -> None:
    """Tiny crisp particles; pts: iterable of (x, y) or (x, y, size)."""
    for p in pts:
        x, y = p[0], p[1]
        s = p[2] if len(p) > 2 else 1
        if glow:
            draw_glow(cell, x, y, 2.2 + s, color, 130)
        d = ImageDraw.Draw(cell)
        ix, iy = int(round(x)), int(round(y))
        d.point((ix, iy), fill=color + (255,) if len(color) == 3 else color)
        if s >= 2:
            for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                d.point((ix + dx, iy + dy), fill=color + (255,) if len(color) == 3 else color)


def draw_slash_arc(cell: Image.Image, cx: float, cy: float, r_in: float, r_out: float,
                   a0: float, a1: float,
                   outer=(242, 248, 255, 250), inner=(136, 148, 172, 190),
                   accent=None, accent_a0_frac: float = 0.45) -> None:
    """Steel weapon smear crescent built on palette.draw_arc_smear."""
    draw_arc_smear(cell, cx, cy, r_in, r_out, a0, a1, outer, inner)
    # Brighter, narrower leading-edge band near the outer rim for a crisp crescent feel
    span = a1 - a0
    mid_a0 = a0 + span * accent_a0_frac
    band_in = r_in + (r_out - r_in) * 0.38
    if accent is None:
        accent_outer = (255, 255, 255, 255)
        accent_inner = (204, 216, 232, 205)
    else:
        accent_outer, accent_inner = accent
    draw_arc_smear(cell, cx, cy, band_in, r_out, mid_a0, a1, accent_outer, accent_inner)
    # leading tip flare (bright edge at the end of the swing)
    ang = rad(a1)
    tip_x = cx + math.cos(ang) * (r_in + (r_out - r_in) * 0.72)
    tip_y = cy + math.sin(ang) * (r_in + (r_out - r_in) * 0.72)
    return tip_x, tip_y


def draw_vulnerability_stars(cell: Image.Image, cx: float, cy: float, frame: int) -> None:
    """Golden orbiting vulnerability stars for Stagger readability."""
    n = 3
    for i in range(n):
        ang = rad(-150 + i * 120 + frame * 28)
        sx = cx + math.cos(ang) * 10.5
        sy = cy + math.sin(ang) * 3.4 - (0.5 if (i + frame) % 2 else 0.0)
        arm = 2 if i == frame % n else 1
        draw_star(cell, sx, sy, arm, core=GOLD_WHITE, arm_col=GOLD_BRIGHT,
                  diag_col=GOLD_MID, glow_col=(250, 218, 122), glow_r=4.6 if arm == 2 else 3.2,
                  glow_a=165 if arm == 2 else 120)
    # little golden sparks trailing between the stars
    trail = [
        (cx - 7 + (frame % 2) * 2, cy - 4, 1),
        (cx + 6 - (frame % 2) * 2, cy + 3, 1),
    ]
    draw_motes(cell, trail, color=(250, 218, 122))


def draw_hit_spark(cell: Image.Image, x: float, y: float, power: float = 1.0) -> None:
    color = (214, 68, 72) if power < 1.5 else (255, 236, 148)
    draw_star(cell, x, y, 2 if power < 1.5 else 3, core=STEEL_WHITE,
              arm_col=color, diag_col=GOLD_MID, glow_col=color, glow_r=5.5 * power, glow_a=150)


def make_frame(size: tuple[int, int], draw_body, pose: dict, shadow, effects=None) -> Image.Image:
    cell = Image.new("RGBA", size, (0, 0, 0, 0))
    draw_shadow(cell, *shadow)
    body = Image.new("RGBA", size, (0, 0, 0, 0))
    d = ImageDraw.Draw(body)
    meta = draw_body(d, pose)
    cell.alpha_composite(add_outline(body))
    if effects is not None:
        effects(cell, meta, pose)
    return cell


def blade_point(hand, angle: float, t: float, length: float = 13.0):
    ux, uy = vec(angle)
    return hand[0] + ux * (2.0 + (length - 2.0) * t), hand[1] + uy * (2.0 + (length - 2.0) * t)


# ===========================================================================
# 1. HOLLOW SOLDIER
# ===========================================================================
def draw_sword(d: ImageDraw.ImageDraw, hx: float, hy: float, angle: float,
               length: float = 13.5, chipped: bool = True, rust: bool = True) -> None:
    """Chipped notched straight sword; angle 0 = right, -90 = up."""
    ux, uy = vec(angle)
    px_, py_ = -uy, ux

    # grip & pommel
    gx, gy = hx - ux * 3.0, hy - uy * 3.0
    d.line([ip(gx, gy), ip(hx, hy)], fill=OUTLINE, width=4)
    d.line([ip(gx, gy), ip(hx, hy)], fill=BRONZE_DARK, width=2)
    rect(d, gx - 1, gy - 1, gx + 1, gy + 1, OUTLINE)
    px(d, gx, gy, GOLD_MID)

    # crossguard
    g1 = (hx + px_ * 3.0, hy + py_ * 3.0)
    g2 = (hx - px_ * 3.0, hy - py_ * 3.0)
    d.line([ip(*g1), ip(*g2)], fill=OUTLINE, width=4)
    d.line([ip(*g1), ip(*g2)], fill=BRONZE_MID, width=2)
    px(d, g1[0], g1[1], GOLD_BRIGHT)

    # blade polygon (with a sharp V-notch cut into one edge)
    bx, by = hx + ux * 2.0, hy + uy * 2.0
    tx, ty = hx + ux * length, hy + uy * length

    def edge_pt(t: float, w: float):
        x = bx + (tx - bx) * t + px_ * w
        y = by + (ty - by) * t + py_ * w
        return x, y

    pts = [edge_pt(0.0, -1.8), edge_pt(0.66, -1.8)]
    if chipped:
        pts += [edge_pt(0.66, -1.8), edge_pt(0.72, -0.15), edge_pt(0.80, -1.7)]
    pts += [edge_pt(0.90, -1.2), (tx, ty), edge_pt(0.88, 1.3), edge_pt(0.5, 1.8), edge_pt(0.0, 1.8)]
    d.polygon([ip(*p) for p in pts], fill=STEEL_BRIGHT, outline=OUTLINE)
    # leading edge highlight & shaded spine
    d.line([ip(*edge_pt(0.08, 1.1)), ip(*edge_pt(0.85, 1.0))], fill=STEEL_WHITE, width=1)
    d.line([ip(*edge_pt(0.05, -1.1)), ip(*edge_pt(0.62, -1.1))], fill=IRON_LIGHT, width=1)
    if rust:
        rx_, ry_ = edge_pt(0.32, -0.6)
        px(d, rx_, ry_, RUST_MID)
        rx_, ry_ = edge_pt(0.36, 0.4)
        px(d, rx_, ry_, RUST_MID)
        rx_, ry_ = edge_pt(0.16, 0.0)
        px(d, rx_, ry_, RUST_DARK)
    px(d, tx - ux * 1.2, ty - uy * 1.2, STEEL_WHITE)


def draw_round_shield(d: ImageDraw.ImageDraw, cx: float, cy: float, rx: int = 6, ry: int = 7,
                      cracked: bool = True) -> None:
    cx, cy = int(round(cx)), int(round(cy))
    d.ellipse((cx - rx, cy - ry, cx + rx, cy + ry), fill=IRON_MID, outline=OUTLINE)
    # rim lighting
    d.arc((cx - rx, cy - ry, cx + rx, cy + ry), 295, 40, fill=IRON_LIGHT)
    d.arc((cx - rx, cy - ry, cx + rx, cy + ry), 120, 240, fill=IRON_DARK)
    # wooden face
    d.ellipse((cx - rx + 1, cy - ry + 1, cx + rx - 1, cy + ry - 1), fill=WOOD_MID)
    d.pieslice((cx - rx + 2, cy - ry + 2, cx + rx - 2, cy + ry - 2), 95, 250, fill=WOOD_DARK)
    # faint planks
    if rx >= 5:
        d.line((cx - 2, cy - ry + 2, cx - 2, cy + ry - 2), fill=WOOD_DARK)
        d.line((cx + 2, cy - ry + 2, cx + 2, cy + ry - 2), fill=WOOD_DARK)
    # iron boss
    d.ellipse((cx - 2, cy - 2, cx + 2, cy + 2), fill=IRON_MID, outline=OUTLINE)
    px(d, cx - 1, cy - 1, STEEL_BRIGHT)
    px(d, cx, cy, IRON_LIGHT)
    px(d, cx + 1, cy + 1, IRON_DARK)
    # rivets
    for ang in (40, 140, 220, 320):
        r = rad(ang)
        px(d, cx + math.cos(r) * (rx - 2), cy + math.sin(r) * (ry - 2), BRONZE_MID)
    # rust nicks on rim
    px(d, cx + 3, cy - ry + 1, RUST_MID)
    px(d, cx - rx + 1, cy + 3, RUST_LIGHT)
    px(d, cx - rx + 2, cy + 2, RUST_MID)
    if cracked:
        # jagged crack across the face + chipped rim notch
        d.line([ip(cx - 4, cy - 4), ip(cx - 2, cy - 2), ip(cx - 3, cy), ip(cx - 1, cy + 1)], fill=OUTLINE)
        px(d, cx - 3, cy - 3, RUST_LIGHT)
        px(d, cx + 4, cy + 4, OUTLINE)
        px(d, cx + rx - 1, cy + 2, RUST_DARK)


def draw_hollow_helm(d: ImageDraw.ImageDraw, x: int, y: int, eye_boost: bool = False) -> tuple[int, int]:
    """x,y = center of helm top area (dome spans x-4..x+4, y..y+10)."""
    # dome
    poly(d, [(x - 4, y + 5), (x - 3, y + 2), (x - 1, y), (x + 2, y), (x + 4, y + 3),
             (x + 5, y + 6), (x + 4, y + 8), (x - 4, y + 8), (x - 5, y + 6)],
         IRON_MID, outline=OUTLINE)
    # shaded back & rusted top
    rect(d, x - 4, y + 4, x - 3, y + 7, IRON_DARK)
    rect(d, x - 2, y + 1, x + 1, y + 1, IRON_LIGHT)
    px(d, x, y, STEEL_BRIGHT)
    px(d, x - 3, y + 2, RUST_MID)
    px(d, x - 2, y + 3, RUST_LIGHT)
    # brim / cheek plate
    rect(d, x - 5, y + 7, x + 5, y + 8, IRON_DARK, outline=OUTLINE)
    px(d, x + 4, y + 7, IRON_LIGHT)
    px(d, x - 4, y + 8, RUST_MID)
    # visor slit & nasal guard
    rect(d, x - 1, y + 5, x + 4, y + 6, VOID_DARK)
    rect(d, x - 1, y + 5, x, y + 8, IRON_MID)
    # glowing pale-ember eye (front of slit)
    rect(d, x + 2, y + 5, x + 3, y + 6, EMBER_BRIGHT)
    px(d, x + 3, y + 5, EMBER_CORE)
    if eye_boost:
        px(d, x + 2, y + 4, EMBER_BRIGHT)
    # dent / crack
    d.line([ip(x + 1, y + 2), ip(x + 2, y + 4)], fill=OUTLINE)
    # neck guard / gorget
    rect(d, x - 4, y + 9, x + 4, y + 10, IRON_DARK, outline=OUTLINE)
    return x + 3, y + 6


def hollow_body(d: ImageDraw.ImageDraw, p: dict) -> dict:
    ax, ay = 24, 42
    udx = p.get("udx", 0)
    udy = p.get("udy", 0)
    head_dx = p.get("head_dx", 0)
    head_dy = p.get("head_dy", 0)
    cloak_sway = p.get("cloak_sway", 0)
    kneel = p.get("kneel", False)

    # ---- Tattered dark cloak (behind everything) ----
    cs = cloak_sway
    cloak_pts = [
        (ax - 5 + udx, 18 + udy), (ax - 8 + udx + cs // 2, 22 + udy),
        (ax - 10 + udx + cs, 29 + udy), (ax - 11 + udx + cs, 34 + udy),
        (ax - 8 + udx + cs, 32 + udy), (ax - 7 + udx + cs, 36 + udy),
        (ax - 4 + udx + cs, 32 + udy), (ax - 2 + udx + cs, 35 + udy),
        (ax - 1 + udx, 30 + udy), (ax - 2 + udx, 22 + udy),
    ]
    if kneel:
        cloak_pts = [
            (ax - 5 + udx, 24), (ax - 9 + udx + cs // 2, 29),
            (ax - 12 + udx + cs, 36), (ax - 14 + udx + cs, 40),
            (ax - 10 + udx + cs, 39), (ax - 8 + udx + cs, 41),
            (ax - 4 + udx + cs, 38), (ax - 2 + udx, 36), (ax - 2 + udx, 28),
        ]
    poly(d, cloak_pts, CLOTH_DARK, outline=OUTLINE)
    # cloak folds & upper rim light
    fold_x = ax - 7 + udx + cs // 2
    d.line([ip(fold_x, 22 + udy), ip(fold_x - 2 + cs, 31 + udy)], fill=CLOTH_MID)
    d.line([ip(fold_x + 2, 24 + udy), ip(fold_x + 2 + cs, 32 + udy)], fill=CLOTH_MID)
    d.line([ip(ax - 5 + udx, 19 + udy), ip(ax - 8 + udx + cs // 2, 24 + udy)], fill=CLOTH_LIGHT)
    px(d, ax - 9 + udx + cs, 33 + udy, CLOTH_MID)
    px(d, ax - 6 + udx + cs, 34 + udy, CLOTH_LIGHT)
    # ragged holes
    px(d, fold_x - 1, 29 + udy, OUTLINE)

    # ---- Legs & boots ----
    fb = p.get("foot_back", (0.0, 0.0))  # (dx offset, lift)
    ff = p.get("foot_front", (0.0, 0.0))

    def draw_leg(hip, ankle, dark: bool, boot_lift: float, knee_bend: float = 2.0):
        hx_, hy_ = hip
        tx_, ty_ = ankle
        mx = (hx_ + tx_) * 0.5 + knee_bend
        my = (hy_ + ty_) * 0.5
        leg_col = IRON_DARK if dark else IRON_MID
        thick_line(d, hip, (mx, my), 3, leg_col)
        thick_line(d, (mx, my), ankle, 3, leg_col)
        # knee cop
        rect(d, mx - 1, my - 1, mx + 1, my, IRON_MID if dark else IRON_LIGHT, outline=OUTLINE)
        # boot
        bx, by = int(round(tx_)), int(round(ty_))
        pts = [(bx - 2, by), (bx + 2, by), (bx + 5, by + 2), (bx + 4, by + 4),
               (bx - 3, by + 4), (bx - 3, by + 1)]
        poly(d, pts, RUST_DARK if dark else LEATHER_MID, outline=OUTLINE)
        rect(d, bx - 2, by + 2, bx + 3, by + 2, BRONZE_MID if not dark else RUST_MID)
        px(d, bx + 4, by + 3, IRON_MID)
        px(d, bx - 3, by + 4, OUTLINE)

    if kneel:
        # back leg folded, knee resting on the ground; front leg planted
        hb = (ax - 3 + udx, 36)
        kb = (ax - 7 + udx, 40)
        fb_ = (ax - 12 + udx, 40)
        thick_line(d, hb, kb, 3, IRON_DARK)
        thick_line(d, kb, fb_, 3, IRON_DARK)
        rect(d, kb[0] - 1, kb[1] - 1, kb[0] + 1, kb[1] + 1, IRON_MID, outline=OUTLINE)
        poly(d, [(fb_[0] - 2, 39), (fb_[0] + 2, 38), (fb_[0] + 3, 41), (fb_[0] - 3, 41)], RUST_DARK, outline=OUTLINE)
        hf = (ax + 1 + udx, 36)
        kf = (ax + 5 + udx, 35)
        af = (ax + 4 + udx, 38)
        thick_line(d, hf, kf, 3, IRON_MID)
        thick_line(d, kf, af, 3, IRON_MID)
        rect(d, kf[0] - 1, kf[1] - 2, kf[0] + 1, kf[1], IRON_LIGHT, outline=OUTLINE)
        bx, by = af
        poly(d, [(bx - 2, by), (bx + 2, by), (bx + 5, by + 2), (bx + 4, by + 4),
                 (bx - 3, by + 4), (bx - 3, by + 1)], LEATHER_MID, outline=OUTLINE)
        rect(d, bx - 2, by + 2, bx + 3, by + 2, BRONZE_MID)
    else:
        hip_back = (ax - 3 + udx, 30 + udy)
        hip_front = (ax + 1 + udx, 30 + udy)
        ankle_back = (ax - 4 + fb[0], 38 - fb[1])
        ankle_front = (ax + 3 + ff[0], 38 - ff[1])
        draw_leg(hip_back, ankle_back, True, fb[1], knee_bend=2.0)
        draw_leg(hip_front, ankle_front, False, ff[1], knee_bend=1.5)

    # ---- Tattered waist tabard / skirt ----
    skirt_sway = p.get("skirt_sway", cloak_sway)
    wa = ax - 4 + udx
    wb = ax + 4 + udx
    wy = 29 + udy
    sk_pts = [(wa, wy), (wb, wy), (wb + 1, wy + 5), (wb - 2 + skirt_sway, wy + 6),
              (wb - 3, wy + 4), (wb - 5, wy + 7), (wb - 7 + skirt_sway, wy + 5),
              (wa - 1, wy + 6), (wa - 1, wy + 3)]
    poly(d, sk_pts, CRIMSON_DARK, outline=OUTLINE)
    d.line([ip(ax - 1 + udx, wy + 1), ip(ax - 1 + udx, wy + 5)], fill=CRIMSON_MID)
    d.line([ip(ax + 2 + udx, wy + 1), ip(ax + 2 + udx + skirt_sway // 2, wy + 5)], fill=BLOOD_DEEP)
    px(d, ax + 3 + udx, wy + 5, CRIMSON_HIGH)

    # ---- Hunched mail torso ----
    tx, ty = udx, udy  # offsets added to the ax-based coordinates below
    torso_pts = [
        (ax - 5 + tx, 19 + ty), (ax - 2 + tx, 17 + ty), (ax + 3 + tx, 17 + ty),
        (ax + 6 + tx, 20 + ty), (ax + 5 + tx, 26 + ty), (ax + 4 + tx, 30 + ty),
        (ax - 4 + tx, 30 + ty), (ax - 6 + tx, 26 + ty),
    ]
    poly(d, torso_pts, IRON_DARK, outline=OUTLINE)
    # mail chest plates
    poly(d, [(ax - 3 + tx, 19 + ty), (ax + 3 + tx, 19 + ty), (ax + 4 + tx, 25 + ty),
             (ax + 3 + tx, 29 + ty), (ax - 2 + tx, 29 + ty), (ax - 4 + tx, 25 + ty)],
         IRON_MID, outline=None)
    # riveted fluting / vertical plates
    d.line([ip(ax - 1 + tx, 19 + ty), ip(ax - 1 + tx, 28 + ty)], fill=IRON_DARK)
    d.line([ip(ax + 2 + tx, 20 + ty), ip(ax + 2 + tx, 28 + ty)], fill=IRON_DARK)
    d.line([ip(ax + 3 + tx, 20 + ty), ip(ax + 3 + tx, 26 + ty)], fill=IRON_LIGHT)
    px(d, ax - 2 + tx, 21 + ty, IRON_LIGHT)
    px(d, ax - 2 + tx, 24 + ty, IRON_LIGHT)
    # chainmail dots
    for cx_, cy_ in ((ax - 4, 22), (ax - 5, 25), (ax - 3, 27), (ax, 26), (ax + 1, 22)):
        px(d, cx_ + tx, cy_ + ty, IRON_LIGHT)
    # rust patches
    px(d, ax + 1 + tx, 26 + ty, RUST_MID)
    px(d, ax + 2 + tx, 27 + ty, RUST_LIGHT)
    px(d, ax - 4 + tx, 23 + ty, RUST_DARK)
    # belt with buckle
    rect(d, ax - 4 + tx, 28 + ty, ax + 4 + tx, 29 + ty, BRONZE_DARK, outline=OUTLINE)
    rect(d, ax + 1 + tx, 28 + ty, ax + 2 + tx, 29 + ty, GOLD_MID)

    # ---- Head / helm ----
    hx = ax + 2 + udx + head_dx
    hy = 8 + udy + head_dy
    eye_x, eye_y = draw_hollow_helm(d, hx, hy, eye_boost=p.get("eye", 1.0) >= 1.8)
    # ragged helmet cloth cowl peeking behind
    px(d, hx - 6, hy + 7, CLOTH_MID)
    px(d, hx - 5, hy + 8, CLOTH_DARK)

    # ---- Round shield (front/left arm) ----
    sh_cx = ax + udx + 8 + p.get("sh_dx", 0)
    sh_cy = 28 + udy + p.get("sh_dy", 0)
    draw_round_shield(d, sh_cx, sh_cy, rx=6, ry=7, cracked=p.get("cracked", True))

    # ---- Sword arm & sword ----
    hand = p.get("hand", (ax + 7, 19))
    hx_, hy_ = hand
    sh_pt = (ax + 4 + udx, 20 + udy)
    # upper arm goes to elbow slightly below hand, then forearm rises to hand
    ex = (sh_pt[0] + hx_) * 0.5 + 1.0
    ey = (sh_pt[1] + hy_) * 0.5 + 1.5
    thick_line(d, sh_pt, (ex, ey), 3, IRON_MID)
    thick_line(d, (ex, ey), hand, 3, IRON_MID)
    # pauldron (layered rusted iron shoulder plate)
    ell(d, sh_pt[0] - 2, sh_pt[1] - 2, sh_pt[0] + 3, sh_pt[1] + 3, IRON_MID, outline=OUTLINE)
    rect(d, sh_pt[0] - 1, sh_pt[1] - 2, sh_pt[0] + 2, sh_pt[1] - 2, IRON_LIGHT)
    px(d, sh_pt[0] + 2, sh_pt[1] + 1, RUST_MID)
    px(d, sh_pt[0] - 2, sh_pt[1] + 1, IRON_DARK)
    # gauntlet
    rect(d, hx_ - 1, hy_ - 1, hx_ + 2, hy_ + 2, IRON_LIGHT, outline=OUTLINE)
    px(d, hx_, hy_, IRON_MID)

    angle = p.get("angle", -42)
    length = p.get("sword_len", 13.5)
    draw_sword(d, hx_, hy_, angle, length=length, chipped=True, rust=True)

    return {
        "eye": (eye_x, eye_y),
        "hand": (hx_, hy_),
        "angle": angle,
        "length": length,
    }


def hollow_effects(cell: Image.Image, meta: dict, p: dict) -> None:
    ex, ey = meta["eye"]
    power = p.get("eye", 1.0)
    if power > 0:
        draw_eye_glow(cell, ex, ey, power)
    glint = p.get("glint", 0)
    if glint:
        gx, gy = blade_point(meta["hand"], meta["angle"], 0.78, meta["length"])
        draw_glint(cell, gx, gy, glint)
    # converging ember sparks during windup
    sparks = p.get("sparks")
    if sparks:
        draw_motes(cell, sparks, color=(255, 236, 148))
    # attack smear arcs
    smear = p.get("smear")
    if smear == "a1":
        tip = draw_slash_arc(cell, 29, 20, 6.5, 15.0, -124, -52,
                             outer=(242, 248, 255, 245), inner=(136, 148, 172, 185))
        draw_motes(cell, [(tip[0], tip[1], 2), (tip[0] - 3, tip[1] - 2)], color=(255, 246, 206))
    elif smear == "a2":
        tip = draw_slash_arc(cell, 31, 22, 6.5, 16.0, -74, 38,
                             outer=(242, 248, 255, 250), inner=(136, 148, 172, 195))
        draw_motes(cell, [(tip[0], tip[1], 2), (tip[0] + 1, tip[1] + 3), (tip[0] - 4, tip[1] - 2)],
                   color=(255, 246, 206))
    elif smear == "a2b":
        # fading residue during recovery
        draw_arc_smear(cell, 31, 22, 8, 15, 15, 42, (204, 216, 232, 150), (136, 148, 172, 100))
    hit = p.get("hit", 0)
    if hit:
        draw_hit_spark(cell, 31, 22, hit)
    stars = p.get("stars_frame")
    if stars is not None:
        scx, scy = p.get("stars_center", (26 + p.get("udx", 0), 10))
        draw_vulnerability_stars(cell, scx, scy, stars)
    dust = p.get("dust")
    if dust:
        draw_dust(cell, dust)
    motes = p.get("motes")
    if motes:
        draw_motes(cell, motes, color=p.get("mote_color", (255, 236, 148)))


def build_hollow_soldier() -> Image.Image:
    size = (48, 48)
    sheet = new_sheet(48, 48, COLS, ROWS)
    ax, ay = 24, 42

    def shadow(rx=9, ry=2):
        return (ax, ay + 1, rx, ry)

    # ---- Row 0: Idle (4) ----
    for i in range(4):
        breath = [0, 1, 1, 0][i]
        p = {
            "udx": [0, 0, 0, -1][i],
            "udy": breath,
            "head_dy": [0, 1, 0, 0][i],
            "hand": (31, 19 + breath + [0, 0, 1, 0][i]),
            "angle": [-42, -38, -34, -39][i],
            "cloak_sway": [-1, 0, 1, 0][i],
            "skirt_sway": [0, 1, 0, -1][i],
            "sh_dy": breath,
            "eye": [1.0, 1.05, 0.95, 1.0][i],
            "glint": 0,
        }
        cell = make_frame(size, hollow_body, p, shadow(), hollow_effects)
        paste_cell(sheet, cell, i, 0)

    # ---- Row 1: Walk (6) ----
    for i in range(6):
        ph = 2 * math.pi * i / 6
        s = math.sin(ph)
        ff_dx = 4.2 * s
        fb_dx = -4.2 * s
        lift_f = max(0.0, math.cos(ph)) * 3.0
        lift_b = max(0.0, -math.cos(ph)) * 3.0
        bob = -1 if i in (1, 4) else 0
        p = {
            "udx": 1,
            "udy": bob,
            "head_dy": 0 if i not in (2, 5) else 1,
            "foot_front": (ff_dx, lift_f),
            "foot_back": (fb_dx, lift_b),
            "hand": (31 + (1 if i in (1, 2) else 0), 19 + bob + (1 if i in (4, 5) else 0)),
            "angle": -40 + 6 * s,
            "cloak_sway": int(round(2.4 * math.sin(ph + 0.7))),
            "skirt_sway": int(round(1.6 * math.sin(ph + 0.3))),
            "sh_dx": 1,
            "sh_dy": bob + (1 if i in (2, 5) else 0),
            "eye": 1.0,
        }
        cell = make_frame(size, hollow_body, p, shadow(), hollow_effects)
        paste_cell(sheet, cell, i, 1)

    # ---- Row 2: Attack (7) ----
    attack_poses = [
        # f0 windup 1: sword swings up, eye + tiny glint
        dict(udx=-1, udy=0, hand=(30, 18), angle=-78, sh_dx=-1, sh_dy=0,
             fb=(-1, 0), ff=(1, 0), cloak_sway=-1, skirt_sway=-1, eye=1.35, glint=1,
             sparks=[(34, 13), (37, 16)]),
        # f1 windup 2: coiled further, glint grows
        dict(udx=-2, udy=0, hand=(29, 17), angle=-106, sh_dx=0, sh_dy=-1,
             fb=(-2, 0), ff=(1, 0), cloak_sway=-2, skirt_sway=-1, eye=1.75, glint=2,
             sparks=[(31, 10), (27, 9), (35, 14)]),
        # f2 windup 3: max coil, big star glint + eye flare
        dict(udx=-2, udy=1, hand=(28, 16), angle=-122, sh_dx=2, sh_dy=-1,
             fb=(-2, 0), ff=(2, 0), cloak_sway=-2, skirt_sway=-2, eye=2.4, glint=4,
             head_dy=-1, sparks=[(22, 8), (26, 4), (31, 8), (19, 12), (33, 4)]),
        # f3 active 1: lunging downward slash + steel arc
        dict(udx=2, udy=1, hand=(32, 20), angle=-40, sh_dx=1, sh_dy=1,
             fb=(-3, 0), ff=(3, 0), cloak_sway=2, skirt_sway=2, eye=1.5, glint=0,
             smear="a1", dust=[(17, 40, 3, 1.5, 110), (33, 41, 2, 1.2, 90)]),
        # f4 active 2: follow-through low cleave + wider smear
        dict(udx=2, udy=1, hand=(33, 24), angle=44, sh_dx=1, sh_dy=1,
             fb=(-4, 0), ff=(3, 0), cloak_sway=3, skirt_sway=2, eye=1.2, glint=0,
             smear="a2", dust=[(16, 40, 3, 1.5, 90), (35, 41, 3, 1.5, 100)]),
        # f5 recovery 1
        dict(udx=0, udy=1, hand=(31, 23), angle=12, sh_dx=0, sh_dy=1,
             fb=(-2, 0), ff=(2, 0), cloak_sway=1, skirt_sway=1, eye=1.0,
             smear="a2b"),
        # f6 recovery 2
        dict(udx=0, udy=0, hand=(31, 20), angle=-20, sh_dx=0, sh_dy=0,
             fb=(-1, 0), ff=(1, 0), cloak_sway=0, skirt_sway=0, eye=1.0),
    ]
    for i, ap in enumerate(attack_poses):
        p = dict(ap)
        p["foot_back"] = p.pop("fb")
        p["foot_front"] = p.pop("ff")
        cell = make_frame(size, hollow_body, p, shadow(), hollow_effects)
        paste_cell(sheet, cell, i, 2)

    # ---- Row 3: Hurt (3) ----
    hurt_poses = [
        dict(udx=-2, udy=0, head_dx=-1, head_dy=-1, hand=(29, 18), angle=-12,
             sh_dx=-1, sh_dy=-1, fb=(-1, 0), ff=(0, 0), cloak_sway=-2, eye=1.4, hit=1.2),
        dict(udx=-4, udy=1, head_dx=-2, head_dy=0, hand=(28, 20), angle=16,
             sh_dx=-2, sh_dy=0, fb=(-2, 0), ff=(-1, 0), cloak_sway=-3, eye=1.1,
             dust=[(13, 41, 3, 1.5, 90)]),
        dict(udx=-1, udy=0, head_dx=0, head_dy=0, hand=(30, 20), angle=-26,
             sh_dx=0, sh_dy=0, fb=(-1, 0), ff=(0, 0), cloak_sway=-1, eye=1.0),
    ]
    for i, hp in enumerate(hurt_poses):
        p = dict(hp)
        p["foot_back"] = p.pop("fb")
        p["foot_front"] = p.pop("ff")
        cell = make_frame(size, hollow_body, p, shadow(), hollow_effects)
        paste_cell(sheet, cell, i, 3)

    # ---- Row 4: Stagger (4) ----
    for i in range(4):
        sway = [-1, 0, 1, 0][i]
        p = {
            "udx": sway,
            "udy": 7,
            "kneel": True,
            "head_dx": [0, 1, 0, -1][i],
            "head_dy": [2, 1, 2, 1][i],
            "hand": (30 + sway, 30 + [0, 0, 1, 0][i]),
            "angle": [68, 72, 70, 66][i],
            "sword_len": 12.5,
            "sh_dx": 2,
            "sh_dy": -1,
            "cloak_sway": [-1, 0, 1, 0][i],
            "skirt_sway": 0,
            "eye": 0.55,
            "stars_frame": i,
            "stars_center": (26 + sway, 10),
        }
        cell = make_frame(size, hollow_body, p, shadow(10, 2), hollow_effects)
        paste_cell(sheet, cell, i, 4)

    # ---- Row 5: Death (6) ----
    for i in range(6):
        if i == 0:
            p = dict(udx=-2, udy=3, head_dx=-1, head_dy=-1, hand=(29, 22), angle=40,
                     sh_dx=-1, sh_dy=1, fb=(-1, 0), ff=(0, 0), cloak_sway=-2,
                     eye=0.8, hit=1.3)
            p["foot_back"] = p.pop("fb")
            p["foot_front"] = p.pop("ff")
            cell = make_frame(size, hollow_body, p, shadow(), hollow_effects)
        elif i == 1:
            p = dict(udx=0, udy=6, kneel=True, head_dx=0, head_dy=2,
                     hand=(30, 30), angle=74, sword_len=12.0, sh_dx=2, sh_dy=-1,
                     cloak_sway=1, eye=0.55, dust=[(15, 40, 3, 1.5, 100)])
            cell = make_frame(size, hollow_body, p, shadow(10, 2), hollow_effects)
        elif i == 2:
            p = dict(udx=2, udy=8, kneel=True, head_dx=2, head_dy=4,
                     hand=(33, 31), angle=55, sword_len=12.0, sh_dx=3, sh_dy=-2,
                     cloak_sway=2, eye=0.35,
                     dust=[(14, 40, 4, 2, 110), (37, 41, 3, 1.5, 90)])
            cell = make_frame(size, hollow_body, p, shadow(11, 2), hollow_effects)
        else:
            stage = i - 3  # 0 collapsed, 1 settling, 2 remains
            cell = hollow_death_remains(size, stage)
        paste_cell(sheet, cell, i, 5)

    return sheet


def hollow_death_remains(size: tuple[int, int], stage: int) -> Image.Image:
    """Collapsed heap -> settling -> crumbled remains (stages 0..2)."""
    cell = Image.new("RGBA", size, (0, 0, 0, 0))
    draw_shadow(cell, 24, 43, 13, 2)
    body = Image.new("RGBA", size, (0, 0, 0, 0))
    d = ImageDraw.Draw(body)

    # heap height shrinks slightly each stage
    top = [30, 33, 35][stage]
    # ---- Cloak mound ----
    mound = [
        (10, 41), (12, 37), (15, top), (21, top - 2 + 1), (27, top),
        (32, top + 2), (37, 37), (38, 41),
    ]
    poly(d, mound, CLOTH_DARK, outline=OUTLINE)
    d.line([ip(17, top + 3), ip(16, 40)], fill=CLOTH_MID)
    d.line([ip(21, top + 1), ip(22, 39)], fill=CLOTH_MID)
    d.line([ip(26, top + 2), ip(28, 40)], fill=CLOTH_MID)
    d.line([ip(18, top + 2), ip(24, top + 1)], fill=CLOTH_LIGHT)
    px(d, 31, 39, OUTLINE)
    px(d, 14, 38, CLOTH_MID)

    # ---- Iron torso/pauldron remnant poking out ----
    poly(d, [(24, top + 3), (30, top + 4), (33, 40), (25, 40)], IRON_DARK, outline=OUTLINE)
    poly(d, [(25, top + 4), (29, top + 5), (30, 38), (26, 38)], IRON_MID)
    px(d, 28, top + 6, IRON_LIGHT)
    px(d, 26, top + 8, RUST_MID)
    px(d, 30, top + 8, IRON_DARK)
    # crimson tabard scrap draped over heap
    poly(d, [(22, 38), (28, 37), (30, 40), (24, 41)], CRIMSON_DARK, outline=OUTLINE)
    d.line([ip(24, 38), ip(26, 39)], fill=CRIMSON_MID)

    # ---- Cracked round shield lying flat on the left ----
    sx, sy = 13 - (1 if stage >= 1 else 0), 38 + (1 if stage >= 1 else 0)
    ell(d, sx - 6, sy - 2, sx + 6, sy + 3, IRON_MID, outline=OUTLINE)
    ell(d, sx - 4, sy - 1, sx + 4, sy + 2, WOOD_MID, outline=IRON_DARK)
    px(d, sx - 1, sy, WOOD_DARK)
    px(d, sx + 2, sy + 1, WOOD_DARK)
    ell(d, sx - 1, sy - 1, sx + 1, sy + 1, IRON_LIGHT, outline=OUTLINE)
    px(d, sx - 1, sy, STEEL_BRIGHT)
    px(d, sx - 4, sy + 1, RUST_LIGHT)
    d.line([ip(sx + 1, sy - 1), ip(sx + 2, sy), ip(sx + 1, sy + 1)], fill=OUTLINE)

    # ---- Helm lying on its side, front-right ----
    hx = [35, 37, 37][stage]
    hy = [32, 35, 37][stage]  # top of helm
    if stage == 0:
        # upright-tilted helm resting on ground
        draw_hollow_helm(d, hx - 4, hy, eye_boost=False)
        d.rectangle((hx - 4, hy + 5, hx - 1, hy + 6), fill=VOID_DARK)
        px(d, hx - 3, hy + 6, EMBER_MID)
    elif stage == 1:
        # tipped further over
        poly(d, [(hx - 5, hy + 6), (hx - 4, hy + 2), (hx - 1, hy), (hx + 3, hy + 1),
                 (hx + 5, hy + 4), (hx + 4, hy + 7), (hx - 3, hy + 7)], IRON_MID, outline=OUTLINE)
        rect(d, hx - 4, hy + 4, hx - 3, hy + 6, IRON_DARK)
        rect(d, hx - 2, hy + 1, hx + 1, hy + 1, IRON_LIGHT)
        px(d, hx - 4, hy + 2, RUST_MID)
        rect(d, hx - 3, hy + 5, hx + 2, hy + 6, VOID_DARK)
        px(d, hx - 1, hy + 5, EMBER_MID)
        d.line([ip(hx - 5, hy + 7), ip(hx + 4, hy + 8)], fill=OUTLINE)
    else:
        # helm lying on its side with visor slit facing up/right
        poly(d, [(hx - 5, hy + 5), (hx - 4, hy + 2), (hx - 1, hy), (hx + 3, hy + 2),
                 (hx + 4, hy + 5), (hx + 1, hy + 6), (hx - 4, hy + 6)], IRON_MID, outline=OUTLINE)
        rect(d, hx - 4, hy + 4, hx - 3, hy + 5, IRON_DARK)
        rect(d, hx, hy + 1, hx + 2, hy + 1, IRON_LIGHT)
        rect(d, hx + 1, hy + 3, hx + 4, hy + 4, VOID_DARK)
        px(d, hx + 2, hy + 4, IRON_DARK)
        px(d, hx - 2, hy + 2, RUST_MID)
        d.line([ip(hx - 4, hy + 7), ip(hx + 2, hy + 7)], fill=OUTLINE)

    # ---- Sword lying on the ground in front ----
    sy_ = 41
    d.line([(28, sy_), (44, 40)], fill=OUTLINE, width=4)
    d.line([(29, sy_), (43, 40)], fill=STEEL_BRIGHT, width=2)
    d.line([(31, sy_), (42, 40)], fill=STEEL_WHITE, width=1)
    d.line([(27, 41), (25, 41)], fill=OUTLINE, width=4)
    d.line([(27, 41), (25, 41)], fill=BRONZE_DARK, width=2)
    px(d, 28, 40, BRONZE_MID)
    px(d, 28, 42, BRONZE_MID)
    px(d, 35, 40, RUST_MID)
    # notch in blade
    px(d, 38, 41, OUTLINE)

    cell.alpha_composite(add_outline(body))

    # ---- Effects: dust, dim eye ember, drifting ash ----
    if stage == 0:
        draw_dust(cell, [(16, 41, 4, 2, 100), (31, 41, 4, 2, 90), (40, 40, 2, 1.2, 70)])
        draw_eye_glow(cell, hx - 2, hy + 6, 0.35, color=(255, 168, 48))
        draw_motes(cell, [(25, 29), (29, 27), (34, 30)], color=(255, 236, 148))
    elif stage == 1:
        draw_eye_glow(cell, hx - 1, hy + 5, 0.25, color=(255, 168, 48))
        draw_motes(cell, [(22, 31, 1), (29, 28, 1), (33, 27, 1), (38, 30)], color=(255, 236, 148))
        draw_motes(cell, [(19, 34, 1), (35, 33)], color=(132, 136, 154))
        draw_dust(cell, [(15, 41, 4, 1.5, 60)])
    else:
        draw_motes(cell, [(24, 29), (31, 26), (38, 30), (20, 33)], color=(216, 208, 190))
        draw_motes(cell, [(27, 25), (34, 23)], color=(255, 168, 48))
        draw_dust(cell, [(24, 41, 5, 1.2, 45)])
    return cell


# ===========================================================================
# 2. CROSSBOWMAN
# ===========================================================================
def crossbow_geom(cx: float, cy: float, angle: float) -> dict:
    ux, uy = vec(angle)
    px_, py_ = -uy, ux

    def at(s: float, w: float = 0.0) -> tuple[float, float]:
        return cx + ux * s + px_ * w, cy + uy * s + py_ * w

    return {
        "u": (ux, uy), "p": (px_, py_), "at": at,
        "tail": at(-8.0, 0), "nose": at(8.5, 0), "prod": at(5.0, 0),
        "tip1": at(2.5, 8.0), "tip2": at(2.5, -8.0),
        "latch": at(-3.5, 0), "slack": at(3.0, 0),
        "grip": at(-1.5, 0), "support": at(5.0, 1.5),
        "bolt_tip": at(11.8, 0), "crank_knob": at(-5.5, -4.5),
    }


def draw_crossbow(d: ImageDraw.ImageDraw, cx: float, cy: float, angle: float,
                  loaded: bool = True, cocked: bool = True, crank: bool = False) -> dict:
    """Heavy dark-wood cathedral crossbow with steel recurve prod and gold filigree."""
    g = crossbow_geom(cx, cy, angle)
    at = g["at"]

    # ---- String (drawn first, behind the stock) ----
    if cocked:
        latch = at(-3.5, 0)
    else:
        latch = at(3.2, 0)
    art = rad(angle)
    # slight curve in string (kept dark & subtle so it never reads as a second weapon)
    for tip, sign in ((g["tip1"], 1), (g["tip2"], -1)):
        mid = ((tip[0] + latch[0]) * 0.5 - math.sin(art) * 0.5 * sign,
               (tip[1] + latch[1]) * 0.5 + math.cos(art) * 0.5 * sign)
        d.line([ip(*tip), ip(*mid), ip(*latch)], fill=BONE_DARK, width=1)

    # ---- Stock ----
    tail, nose = g["tail"], g["nose"]
    d.line([ip(*tail), ip(*nose)], fill=OUTLINE, width=5)
    d.line([ip(*tail), ip(*nose)], fill=WOOD_MID, width=3)
    # upper edge highlight and lower shade
    d.line([ip(*at(-7.2, -1.0)), ip(*at(7.8, -1.0))], fill=WOOD_LIGHT, width=1)
    d.line([ip(*at(-7.2, 1.0)), ip(*at(7.0, 1.0))], fill=WOOD_DARK, width=1)
    # butt-plate & cathedral finial
    butt = at(-8.0, 0)
    d.rectangle((int(butt[0]) - 1, int(butt[1]) - 2, int(butt[0]) + 1, int(butt[1]) + 2),
                fill=BRONZE_DARK, outline=OUTLINE)
    # bronze / gold bands along the stock
    for s_, col in ((-4.6, BRONZE_MID), (0.4, GOLD_MID), (7.6, BRONZE_MID)):
        b1 = at(s_, -1.7)
        b2 = at(s_, 1.7)
        d.line([ip(*b1), ip(*b2)], fill=OUTLINE, width=3)
        d.line([ip(*b1), ip(*b2)], fill=col, width=1)
    # little gold cathedral diamond inlay
    dia = at(3.2, 0)
    px(d, dia[0], dia[1], GOLD_BRIGHT)
    px(d, dia[0] - 1, dia[1], GOLD_MID)
    px(d, dia[0] + 1, dia[1], GOLD_MID)
    # nose iron cap
    ncap = at(8.2, 0)
    rect(d, ncap[0] - 1, ncap[1] - 2, ncap[0] + 1, ncap[1] + 2, IRON_LIGHT, outline=OUTLINE)
    px(d, ncap[0], ncap[1] - 1, STEEL_BRIGHT)

    # ---- Heavy recurve steel prod ----
    prod = g["prod"]
    for sign in (1, -1):
        elbow = at(4.3, 4.6 * sign)
        tip = at(2.5, 8.0 * sign)
        thick_line(d, prod, elbow, 2, IRON_LIGHT, caps=True)
        thick_line(d, elbow, tip, 2, IRON_LIGHT, caps=True)
        px(d, elbow[0], elbow[1], IRON_MID)
        px(d, tip[0], tip[1], STEEL_BRIGHT)
        px(d, tip[0] - 0.5, tip[1] - 0.5, STEEL_BRIGHT)
        # shaded underside of the steel limb
        midp = ((elbow[0] + tip[0]) * 0.5, (elbow[1] + tip[1]) * 0.5)
        px(d, midp[0] - (0.8 if sign > 0 else -0.8), midp[1], IRON_MID)
        midp2 = ((prod[0] + elbow[0]) * 0.5, (prod[1] + elbow[1]) * 0.5)
        px(d, midp2[0], midp2[1] + (0.8 if sign > 0 else -0.8), IRON_MID)
    # ornate bronze prod collar with a raised center ridge
    pc = g["prod"]
    d.ellipse((int(pc[0]) - 2, int(pc[1]) - 2, int(pc[0]) + 2, int(pc[1]) + 2),
              fill=BRONZE_MID, outline=OUTLINE)
    px(d, pc[0], pc[1], GOLD_BRIGHT)
    px(d, pc[0] - 1, pc[1], GOLD_MID)

    # ---- Loaded bolt ----
    if loaded:
        b0 = at(-2.6, 0)
        b1 = at(11.6, 0)
        d.line([ip(*b0), ip(*b1)], fill=OUTLINE, width=3)
        d.line([ip(*b0), ip(*b1)], fill=BONE_LIGHT, width=1)
        tip = at(11.6, 0)
        px(d, tip[0], tip[1], STEEL_WHITE)
        px(d, tip[0], tip[1] - 1 if abs(math.sin(art)) < 0.6 else tip[1], STEEL_WHITE)
        # fletching
        f0 = at(-2.8, 0)
        px(d, f0[0], f0[1], CRIMSON_MID)
        px(d, f0[0], f0[1] + 1, CRIMSON_DARK)
        px(d, f0[0] + (1 if math.cos(art) >= 0 else -1), f0[1] - 1, BONE_MID)

    # ---- Reload crank / windlass wheel ----
    if crank:
        wheel = at(-2.0, 0)
        ell(d, wheel[0] - 3, wheel[1] - 3, wheel[0] + 3, wheel[1] + 3, BRONZE_MID, outline=OUTLINE)
        ell(d, wheel[0] - 1, wheel[1] - 1, wheel[0] + 1, wheel[1] + 1, GOLD_MID, outline=None)
        px(d, wheel[0], wheel[1], GOLD_BRIGHT)
        px(d, wheel[0] - 2, wheel[1] - 1, IRON_LIGHT)
        hump = at(-3.4, -0.4)
        hub = (wheel[0], wheel[1])
        knob = g["crank_knob"]
        thick_line(d, hub, knob, 2, GOLD_MID, caps=True)
        px(d, hump[0], hump[1], GOLD_BRIGHT)
        ell(d, knob[0] - 2, knob[1] - 2, knob[0] + 2, knob[1] + 2, GOLD_BRIGHT, outline=OUTLINE)
        px(d, knob[0] - 1, knob[1] - 1, GOLD_WHITE)
        px(d, knob[0], knob[1] - 1, GOLD_WHITE)
        px(d, knob[0] + 1, knob[1] + 1, BRONZE_MID)

    return g


def draw_crossbow_hood(d: ImageDraw.ImageDraw, hx: int, hy: int, sway: int = 0) -> tuple[int, int]:
    """Pointed charcoal hood with shadowed hollow face and pale-ember eyes."""
    # main hood silhouette (peak curls back to the left)
    pts = [
        (hx - 7 + sway, hy + 8), (hx - 6 + sway // 2, hy + 5), (hx - 4, hy + 2),
        (hx - 1, hy), (hx + 2, hy + 1), (hx + 5, hy + 3), (hx + 6, hy + 6),
        (hx + 6, hy + 10), (hx + 3, hy + 12), (hx - 2, hy + 12), (hx - 5, hy + 10),
    ]
    poly(d, pts, CLOTH_DARK, outline=OUTLINE)
    # folds & top highlight
    d.line([ip(hx - 1, hy + 2), ip(hx - 3, hy + 7), ip(hx - 4, hy + 10)], fill=CLOTH_MID)
    d.line([ip(hx + 1, hy + 1), ip(hx + 4, hy + 4)], fill=CLOTH_LIGHT)
    px(d, hx + 2, hy + 1, CLOTH_LIGHT)
    px(d, hx - 6 + sway, hy + 7, CLOTH_MID)
    # face opening (deep shadow)
    face = [(hx + 1, hy + 4), (hx + 5, hy + 4), (hx + 6, hy + 7),
            (hx + 5, hy + 10), (hx + 2, hy + 10), (hx, hy + 8)]
    poly(d, face, VOID_DARK, outline=OUTLINE)
    # gaunt hollow cheek/brow
    rect(d, hx + 2, hy + 7, hx + 5, hy + 8, HOLLOW_DARK)
    px(d, hx + 5, hy + 8, HOLLOW_MID)
    px(d, hx + 3, hy + 8, HOLLOW_MID)
    # cloth scarf across lower face
    rect(d, hx + 1, hy + 9, hx + 5, hy + 10, CLOTH_MID)
    px(d, hx + 2, hy + 9, CLOTH_LIGHT)
    px(d, hx + 4, hy + 10, CLOTH_DARK)
    # glowing eyes
    rect(d, hx + 3, hy + 6, hx + 3, hy + 6, EMBER_BRIGHT)
    rect(d, hx + 5, hy + 6, hx + 5, hy + 6, EMBER_BRIGHT)
    px(d, hx + 3, hy + 6, EMBER_CORE)
    return hx + 4, hy + 6


def crossbow_body(d: ImageDraw.ImageDraw, p: dict) -> dict:
    ax, ay = 24, 42
    udx = p.get("udx", 0)
    udy = p.get("udy", 0)
    head_dx = p.get("head_dx", 0)
    head_dy = p.get("head_dy", 0)
    cs = p.get("cloak_sway", 0)
    kneel = p.get("kneel", False)
    hood_sway = p.get("hood_sway", 0)

    # ---- Ragged short cloak (behind) ----
    cloak = [
        (ax - 4 + udx, 18 + udy), (ax - 8 + udx + cs // 2, 22 + udy),
        (ax - 9 + udx + cs, 28 + udy), (ax - 10 + udx + cs, 33 + udy),
        (ax - 7 + udx + cs, 31 + udy), (ax - 6 + udx + cs, 34 + udy),
        (ax - 3 + udx + cs // 2, 31 + udy), (ax - 1 + udx, 27 + udy),
    ]
    if kneel:
        cloak = [
            (ax - 4 + udx, 24), (ax - 8 + udx + cs // 2, 29), (ax - 12 + udx + cs, 37),
            (ax - 14 + udx + cs, 40), (ax - 10 + udx + cs, 39), (ax - 7 + udx + cs, 41),
            (ax - 3 + udx + cs, 38), (ax - 1 + udx, 35),
        ]
    poly(d, cloak, CLOTH_DARK, outline=OUTLINE)
    d.line([ip(ax - 6 + udx + cs // 2, 23 + udy), ip(ax - 7 + udx + cs, 31 + udy)], fill=CLOTH_MID)
    d.line([ip(ax - 3 + udx, 22 + udy), ip(ax - 5 + udx + cs, 29 + udy)], fill=CLOTH_MID)
    d.line([ip(ax - 4 + udx, 19 + udy), ip(ax - 7 + udx + cs // 2, 23 + udy)], fill=CLOTH_LIGHT)

    # ---- Quiver on back with bolt fletchings ----
    q_pts = [(ax - 8 + udx, 16 + udy), (ax - 5 + udx, 15 + udy),
             (ax - 3 + udx, 26 + udy), (ax - 7 + udx, 27 + udy)]
    poly(d, q_pts, BRONZE_DARK, outline=OUTLINE)
    d.line([ip(ax - 7 + udx, 19 + udy), ip(ax - 5 + udx, 20 + udy)], fill=LEATHER_LIGHT)
    d.line([ip(ax - 7 + udx, 24 + udy), ip(ax - 4 + udx, 25 + udy)], fill=BRONZE_MID)
    px(d, ax - 6 + udx, 23 + udy, GOLD_MID)
    # bolt shafts & fletchings poking out
    for k, (x0, y0, x1, y1) in enumerate(((-7, 16, -9, 11), (-6, 15, -7, 10), (-5, 16, -5, 11))):
        d.line([(ax + x0 + udx, ay - 42 + y0 + udy), (ax + x1 + udx, ay - 42 + y1 + udy)],
               fill=OUTLINE, width=2)
    for k, (x0, y0, x1, y1) in enumerate(((-7, 16, -9, 11), (-6, 15, -7, 10), (-5, 16, -5, 11))):
        d.line([(ax + x0 + udx, ay - 42 + y0 + udy), (ax + x1 + udx, ay - 42 + y1 + udy)],
               fill=WOOD_LIGHT, width=1)
        px(d, ax + x1 + udx, ay - 42 + y1 + udy, BONE_LIGHT)
        px(d, ax + x1 + 1 + udx, ay - 42 + y1 + 1 + udy, CRIMSON_MID if k == 1 else BONE_MID)
        px(d, ax + x1 + udx, ay - 42 + y1 + 2 + udy, BONE_DARK)

    # ---- Legs & wrapped boots ----
    fb = p.get("foot_back", (0.0, 0.0))
    ff = p.get("foot_front", (0.0, 0.0))

    def leg(hip, ankle, dark: bool, bend: float = 1.5):
        hx_, hy_ = hip
        tx_, ty_ = ankle
        kx = (hx_ + tx_) * 0.5 + bend
        ky = (hy_ + ty_) * 0.5
        col = BRONZE_DARK if dark else LEATHER_MID
        thick_line(d, hip, (kx, ky), 2, col)
        thick_line(d, (kx, ky), ankle, 2, col)
        rect(d, kx - 1, ky - 1, kx, ky, IRON_DARK if dark else IRON_MID, outline=OUTLINE)
        # shin wrap
        wx, wy = int(round((kx + tx_) * 0.5)), int(round((ky + ty_) * 0.5))
        px(d, wx, wy, BONE_DARK if dark else BONE_MID)
        # boot
        bx, by = int(round(tx_)), int(round(ty_))
        pts = [(bx - 2, by), (bx + 2, by), (bx + 5, by + 2), (bx + 4, by + 4),
               (bx - 3, by + 4), (bx - 3, by + 1)]
        poly(d, pts, RUST_DARK if dark else LEATHER_MID, outline=OUTLINE)
        d.line([(bx - 2, by + 2), (bx + 3, by + 2)], fill=BRONZE_MID if not dark else BRONZE_DARK)
        px(d, bx + 4, by + 3, IRON_DARK)
        px(d, bx - 1, by + 3, BONE_DARK)

    if kneel:
        hb = (ax - 2 + udx, 36)
        kb = (ax - 6 + udx, 40)
        fb_ = (ax - 11 + udx, 40)
        thick_line(d, hb, kb, 2, BRONZE_DARK)
        thick_line(d, kb, fb_, 2, BRONZE_DARK)
        rect(d, kb[0] - 1, kb[1] - 1, kb[0] + 1, kb[1], IRON_MID, outline=OUTLINE)
        poly(d, [(fb_[0] - 2, 39), (fb_[0] + 2, 38), (fb_[0] + 3, 41), (fb_[0] - 3, 41)],
             RUST_DARK, outline=OUTLINE)
        hf = (ax + 1 + udx, 36)
        kf = (ax + 4 + udx, 35)
        af = (ax + 3 + udx, 38)
        thick_line(d, hf, kf, 2, LEATHER_MID)
        thick_line(d, kf, af, 2, LEATHER_MID)
        rect(d, kf[0] - 1, kf[1] - 1, kf[0] + 1, kf[1], IRON_MID, outline=OUTLINE)
        bx, by = af
        poly(d, [(bx - 2, by), (bx + 2, by), (bx + 5, by + 2), (bx + 4, by + 4),
                 (bx - 3, by + 4), (bx - 3, by + 1)], LEATHER_MID, outline=OUTLINE)
        d.line([(bx - 2, by + 2), (bx + 3, by + 2)], fill=BRONZE_MID)
    else:
        leg((ax - 2 + udx, 30 + udy), (ax - 3 + fb[0], 38 - fb[1]), True, bend=1.5)
        leg((ax + 1 + udx, 30 + udy), (ax + 2 + ff[0], 38 - ff[1]), False, bend=1.2)

    # ---- Chain tunic skirt ----
    sk_sway = p.get("skirt_sway", cs)
    sk = [(ax - 3 + udx, 29 + udy), (ax + 3 + udx, 29 + udy), (ax + 4 + udx, 33 + udy),
          (ax + 2 + udx + sk_sway, 34 + udy), (ax + 1 + udx, 32 + udy),
          (ax - 1 + udx + sk_sway, 35 + udy), (ax - 3 + udx + sk_sway, 33 + udy),
          (ax - 4 + udx, 32 + udy)]
    poly(d, sk, IRON_DARK, outline=OUTLINE)
    for cx_, cy_ in ((-2, 31), (0, 32), (2, 31), (-1, 33), (1, 30), (3, 31)):
        px(d, ax + cx_ + udx, cy_ + udy, IRON_MID if (cx_ + cy_) % 2 else IRON_LIGHT)
    d.line([ip(ax - 3 + udx, 30 + udy), ip(ax - 3 + udx + sk_sway, 33 + udy)], fill=IRON_MID)

    # ---- Leather over chain torso ----
    torso = [
        (ax - 4 + udx, 20 + udy), (ax - 2 + udx, 18 + udy), (ax + 3 + udx, 18 + udy),
        (ax + 5 + udx, 20 + udy), (ax + 4 + udx, 26 + udy), (ax + 3 + udx, 30 + udy),
        (ax - 3 + udx, 30 + udy), (ax - 5 + udx, 26 + udy),
    ]
    poly(d, torso, IRON_DARK, outline=OUTLINE)
    # chain under-sleeves visible at sides
    rect(d, ax - 5 + udx, 22 + udy, ax - 4 + udx, 26 + udy, IRON_MID)
    px(d, ax - 5 + udx, 24 + udy, IRON_LIGHT)
    px(d, ax - 4 + udx, 25 + udy, IRON_LIGHT)
    # leather cuirass
    cuir = [(ax - 2 + udx, 19 + udy), (ax + 3 + udx, 19 + udy), (ax + 4 + udx, 25 + udy),
            (ax + 2 + udx, 29 + udy), (ax - 2 + udx, 29 + udy), (ax - 4 + udx, 25 + udy)]
    poly(d, cuir, LEATHER_MID, outline=OUTLINE)
    d.line([ip(ax - 2 + udx, 20 + udy), ip(ax - 3 + udx, 25 + udy), ip(ax - 1 + udx, 28 + udy)],
           fill=BRONZE_DARK)
    d.line([ip(ax + 2 + udx, 20 + udy), ip(ax + 3 + udx, 24 + udy)], fill=LEATHER_LIGHT)
    px(d, ax + 2 + udx, 21 + udy, LEATHER_LIGHT)
    px(d, ax + 1 + udx, 30 - 3 + udy, BRONZE_DARK)
    # chest seam & studs
    d.line([ip(ax + udx, 20 + udy), ip(ax + udx, 28 + udy)], fill=BRONZE_DARK)
    for sy_ in (21, 24, 27):
        px(d, ax - 2 + udx, sy_ + udy, IRON_LIGHT)
        px(d, ax + 2 + udx, sy_ + udy, IRON_DARK)
    # diagonal bandolier strap with gold buckle
    thick_line(d, (ax - 3 + udx, 20 + udy), (ax + 3 + udx, 27 + udy), 1, BRONZE_MID, caps=False)
    px(d, ax + udx, 23 + udy, GOLD_BRIGHT)
    px(d, ax + udx, 24 + udy, GOLD_MID)
    # belt, buckle & hip pouch
    rect(d, ax - 4 + udx, 28 + udy, ax + 4 + udx, 29 + udy, BRONZE_DARK, outline=OUTLINE)
    rect(d, ax + 1 + udx, 28 + udy, ax + 2 + udx, 29 + udy, GOLD_MID)
    rect(d, ax - 7 + udx, 27 + udy, ax - 4 + udx, 31 + udy, BRONZE_DARK, outline=OUTLINE)
    rect(d, ax - 6 + udx, 28 + udy, ax - 5 + udx, 28 + udy, LEATHER_LIGHT)
    px(d, ax - 5 + udx, 30 + udy, BRONZE_MID)

    # ---- Shoulder cowl / ragged mantle ----
    cowl = [
        (ax - 6 + udx, 18 + udy), (ax - 3 + udx, 19 + udy), (ax + 4 + udx, 19 + udy),
        (ax + 6 + udx, 18 + udy), (ax + 6 + udx, 21 + udy), (ax + 3 + udx, 22 + udy),
        (ax + 1 + udx, 21 + udy), (ax - 2 + udx, 23 + udy), (ax - 5 + udx, 21 + udy),
        (ax - 6 + udx, 20 + udy),
    ]
    poly(d, cowl, CLOTH_MID, outline=OUTLINE)
    d.line([ip(ax - 4 + udx, 19 + udy), ip(ax - 1 + udx, 21 + udy)], fill=CLOTH_DARK)
    d.line([ip(ax + 1 + udx, 20 + udy), ip(ax + 5 + udx, 19 + udy)], fill=CLOTH_LIGHT)
    px(d, ax + 4 + udx, 20 + udy, CLOTH_LIGHT)

    # ---- Hooded head ----
    hx = ax + 2 + udx + head_dx
    hy = 7 + udy + head_dy
    eye_x, eye_y = draw_crossbow_hood(d, hx, hy, hood_sway)

    # ---- Arms (computed to grip the crossbow) ----
    bcx = p.get("bow_center", (ax + 7, 24 + udy))[0]
    bcy = p.get("bow_center", (ax + 7, 24 + udy))[1]
    bangle = p.get("bow_angle", 9)
    geom = crossbow_geom(bcx, bcy, bangle)
    crank = p.get("crank", False)
    trigger_hand = geom["crank_knob"] if crank else geom["grip"]
    support_hand = geom["support"]

    # trigger arm (back shoulder, across torso)
    s1 = (ax - 3 + udx, 21 + udy)
    e1 = ((s1[0] + trigger_hand[0]) * 0.5 - 1.0, (s1[1] + trigger_hand[1]) * 0.5 + 2.6)
    thick_line(d, s1, e1, 3, IRON_MID)
    thick_line(d, e1, trigger_hand, 3, BRONZE_MID)
    # support arm (front shoulder)
    s2 = (ax + 4 + udx, 21 + udy)
    e2 = ((s2[0] + support_hand[0]) * 0.5 + 1.2, (s2[1] + support_hand[1]) * 0.5 + 2.2)
    thick_line(d, s2, e2, 3, IRON_MID)
    thick_line(d, e2, support_hand, 3, BRONZE_MID)
    # shoulder caps
    rect(d, s1[0] - 1, s1[1] - 1, s1[0] + 1, s1[1] + 1, IRON_MID, outline=OUTLINE)
    rect(d, s2[0] - 1, s2[1] - 1, s2[0] + 2, s2[1] + 1, IRON_LIGHT, outline=OUTLINE)
    px(d, s2[0] + 1, s2[1], IRON_MID)

    # ---- Crossbow ----
    draw_crossbow(d, bcx, bcy, bangle,
                  loaded=p.get("loaded", True), cocked=p.get("cocked", True), crank=crank)

    # ---- Gloves on top of the weapon ----
    for hx_, hy_ in (trigger_hand, support_hand):
        rect(d, hx_ - 1, hy_ - 1, hx_ + 1, hy_ + 1, LEATHER_MID, outline=OUTLINE)
        px(d, hx_, hy_ - 1, LEATHER_LIGHT)
        px(d, hx_ - 1, hy_ + 1, BRONZE_DARK)

    return {
        "eye": (eye_x, eye_y),
        "geom": geom,
        "bow_center": (bcx, bcy),
        "bow_angle": bangle,
        "crank_knob": geom["crank_knob"],
        "loaded": p.get("loaded", True),
    }


def crossbow_effects(cell: Image.Image, meta: dict, p: dict) -> None:
    ex, ey = meta["eye"]
    power = p.get("eye", 1.0)
    if power > 0:
        draw_eye_glow(cell, ex, ey, power)
    g = meta["geom"]
    glint = p.get("glint", 0)
    if glint:
        gx, gy = g["bolt_tip"] if meta.get("loaded", True) else g["nose"]
        gx = min(gx, 42.0)
        draw_glint(cell, gx, gy, glint)
    # aim sparks during telegraph
    if p.get("aim_sparks"):
        nose = g["nose"]
        draw_motes(cell, [p_ for p_ in p["aim_sparks"]], color=(255, 236, 148))
    # firing frame: muzzle flash, shock crescent and flying bolt streak
    if p.get("fire"):
        nose = g["nose"]
        ux, uy = g["u"]
        ang = meta["bow_angle"]
        draw_arc_smear(cell, nose[0], nose[1], 2.5, 7.5, ang - 38, ang + 38,
                       (255, 236, 148, 235), (255, 168, 48, 175))
        draw_glow(cell, nose[0], nose[1], 8.0, (255, 168, 48), 200)
        draw_star(cell, nose[0] + 0.5, nose[1], 3, core=STEEL_WHITE, arm_col=GOLD_BRIGHT,
                  diag_col=EMBER_BRIGHT, glow_col=GOLD_BRIGHT, glow_r=7.0, glow_a=205)
        # flying bolt streak
        p0 = (nose[0] + ux * 1.8, nose[1] + uy * 1.8)
        p1 = (min(47.0, nose[0] + ux * 12.5), nose[1] + uy * 12.5)
        draw_glow(cell, (p0[0] + p1[0]) * 0.5, (p0[1] + p1[1]) * 0.5, 4.5, (255, 236, 148), 185)
        d = ImageDraw.Draw(cell)
        d.line([ip(*p0), ip(*p1)], fill=EMBER_BRIGHT, width=3)
        d.line([ip(*p0), ip(*p1)], fill=STEEL_WHITE, width=1)
        px(d, p1[0], p1[1], STEEL_WHITE)
        px(d, p1[0] - ux * 1.5, p1[1] - uy * 1.5 + 1, GOLD_BRIGHT)
        # ejected sparks
        draw_motes(cell, [(nose[0] - 2, nose[1] - 4, 2), (nose[0] + 2, nose[1] + 4),
                          (nose[0] - 4, nose[1] + 2)], color=(255, 236, 148))
    if p.get("smoke"):
        nose = g["nose"]
        ux, uy = g["u"]
        puffs = []
        for k, (ds, dw, r, a) in enumerate(p["smoke"]):
            puffs.append((nose[0] + ux * ds - uy * dw, nose[1] + uy * ds + ux * dw, r, r * 0.7, a))
        draw_dust(cell, puffs, color=(166, 156, 138))
    if p.get("bolt_trail"):
        for (x, y, col) in p["bolt_trail"]:
            draw_glow(cell, x, y, 2.6, (255, 236, 148), 120)
            d = ImageDraw.Draw(cell)
            d.point((int(x), int(y)), fill=col)
    if p.get("reload_spark"):
        kx, ky = meta["crank_knob"]
        draw_star(cell, kx - 1, ky + 1, 1, core=STEEL_WHITE, arm_col=GOLD_BRIGHT,
                  glow_col=GOLD_BRIGHT, glow_r=3.2, glow_a=150)
    hit = p.get("hit", 0)
    if hit:
        draw_hit_spark(cell, 31, 22, hit)
    stars = p.get("stars_frame")
    if stars is not None:
        scx, scy = p.get("stars_center", (26 + p.get("udx", 0), 11))
        draw_vulnerability_stars(cell, scx, scy, stars)
    dust = p.get("dust")
    if dust:
        draw_dust(cell, dust)
    motes = p.get("motes")
    if motes:
        draw_motes(cell, motes, color=p.get("mote_color", (255, 236, 148)))


def build_crossbowman() -> Image.Image:
    size = (48, 48)
    sheet = new_sheet(48, 48, COLS, ROWS)
    ax, ay = 24, 42

    def shadow(rx=9, ry=2):
        return (ax, ay + 1, rx, ry)

    # ---- Row 0: Idle (4) ----
    for i in range(4):
        breath = [0, 1, 1, 0][i]
        p = {
            "udx": 0,
            "udy": breath,
            "head_dy": [0, 1, 0, 0][i],
            "hood_sway": [-1, 0, 1, 0][i],
            "cloak_sway": [0, 1, 0, -1][i],
            "bow_center": (31, 24 + breath + [0, 0, 1, 0][i]),
            "bow_angle": [9, 7, 6, 8][i],
            "loaded": True, "cocked": True,
            "eye": [1.0, 1.05, 0.95, 1.0][i],
        }
        cell = make_frame(size, crossbow_body, p, shadow(), crossbow_effects)
        paste_cell(sheet, cell, i, 0)

    # ---- Row 1: Walk (6) ----
    for i in range(6):
        ph = 2 * math.pi * i / 6
        s = math.sin(ph)
        ff_dx = 4.0 * s
        fb_dx = -4.0 * s
        lift_f = max(0.0, math.cos(ph)) * 2.8
        lift_b = max(0.0, -math.cos(ph)) * 2.8
        bob = -1 if i in (1, 4) else 0
        p = {
            "udx": 1,
            "udy": bob,
            "head_dy": 0 if i not in (2, 5) else 1,
            "hood_sway": int(round(2 * math.sin(ph + 0.5))),
            "cloak_sway": int(round(2.2 * math.sin(ph + 0.8))),
            "skirt_sway": int(round(1.5 * math.sin(ph + 0.3))),
            "foot_front": (ff_dx, lift_f),
            "foot_back": (fb_dx, lift_b),
            "bow_center": (31 + (1 if i in (1, 2) else 0), 24 + bob + (1 if i in (3, 4) else 0)),
            "bow_angle": 10 + 4 * s,
            "loaded": True, "cocked": True,
            "eye": 1.0,
        }
        cell = make_frame(size, crossbow_body, p, shadow(), crossbow_effects)
        paste_cell(sheet, cell, i, 1)

    # ---- Row 2: Attack (7) ----
    attack_poses = [
        # f0 windup 1: raising heavy crossbow to aim, glint starts
        dict(udx=0, udy=0, bow_center=(30, 20), bow_angle=-2,
             fb=(-1, 0), ff=(1, 0), cloak_sway=-1, eye=1.3, glint=1,
             aim_sparks=[(37, 15), (35, 24)]),
        # f1 windup 2: locked aim, glint growing
        dict(udx=1, udy=0, bow_center=(29, 19), bow_angle=0,
             fb=(-2, 0), ff=(2, 0), cloak_sway=-1, eye=1.7, glint=2,
             aim_sparks=[(36, 14), (38, 23), (30, 12)]),
        # f2 windup 3: bright glowing bolt glint telegraph + eye flare
        dict(udx=1, udy=0, bow_center=(29, 18), bow_angle=0,
             fb=(-2, 0), ff=(2, 0), cloak_sway=-2, eye=2.4, glint=4,
             aim_sparks=[(35, 12), (37, 24), (25, 13), (39, 16)]),
        # f3 active 1: fire! recoil + bolt streak + muzzle flash
        dict(udx=-2, udy=0, bow_center=(27, 17), bow_angle=-14,
             fb=(-2, 0), ff=(1, 0), cloak_sway=2, eye=1.4, loaded=False, cocked=False,
             fire=True, dust=[(16, 40, 2, 1.2, 80)]),
        # f4 active 2: heavy recoil follow-through + smoke
        dict(udx=-2, udy=1, bow_center=(28, 16), bow_angle=-24,
             fb=(-3, 0), ff=(1, 0), cloak_sway=2, eye=1.1, loaded=False, cocked=False,
             smoke=[(5, 1, 2.4, 105), (8, 3, 2.0, 85), (11, -1, 1.6, 65)],
             bolt_trail=[(44, 8, STEEL_WHITE), (45, 7, EMBER_BRIGHT), (43, 9, GOLD_BRIGHT)]),
        # f5 recovery 1: reload crank
        dict(udx=1, udy=2, head_dy=1, bow_center=(37, 27), bow_angle=30,
             fb=(-1, 0), ff=(1, 0), cloak_sway=1, eye=0.95, loaded=False, cocked=False,
             crank=True, reload_spark=True),
        # f6 recovery 2: fresh bolt nocked, settling
        dict(udx=0, udy=1, head_dy=0, bow_center=(31, 23), bow_angle=7,
             fb=(-1, 0), ff=(1, 0), cloak_sway=0, eye=1.0, loaded=True, cocked=True),
    ]
    for i, ap in enumerate(attack_poses):
        p = dict(ap)
        p["foot_back"] = p.pop("fb")
        p["foot_front"] = p.pop("ff")
        cell = make_frame(size, crossbow_body, p, shadow(), crossbow_effects)
        paste_cell(sheet, cell, i, 2)

    # ---- Row 3: Hurt (3) ----
    hurt_poses = [
        dict(udx=-2, udy=0, head_dx=-1, head_dy=-1, hood_sway=2,
             bow_center=(27, 21), bow_angle=-28, fb=(-1, 0), ff=(0, 0),
             cloak_sway=-2, eye=1.4, hit=1.2, loaded=True, cocked=True),
        dict(udx=-4, udy=1, head_dx=-2, head_dy=0, hood_sway=3,
             bow_center=(25, 22), bow_angle=-42, fb=(-2, 0), ff=(-1, 0),
             cloak_sway=-3, eye=1.1, loaded=True, cocked=True,
             dust=[(12, 41, 3, 1.5, 90)]),
        dict(udx=-1, udy=0, head_dx=0, head_dy=0, hood_sway=1,
             bow_center=(30, 24), bow_angle=-4, fb=(-1, 0), ff=(0, 0),
             cloak_sway=-1, eye=1.0, loaded=True, cocked=True),
    ]
    for i, hp in enumerate(hurt_poses):
        p = dict(hp)
        p["foot_back"] = p.pop("fb")
        p["foot_front"] = p.pop("ff")
        cell = make_frame(size, crossbow_body, p, shadow(), crossbow_effects)
        paste_cell(sheet, cell, i, 3)

    # ---- Row 4: Stagger (4) ----
    for i in range(4):
        sway = [-1, 0, 1, 0][i]
        p = {
            "udx": sway,
            "udy": 7,
            "kneel": True,
            "head_dx": [0, 1, 0, -1][i],
            "head_dy": [2, 1, 2, 1][i],
            "hood_sway": [1, 0, -1, 0][i],
            "cloak_sway": [-1, 0, 1, 0][i],
            "bow_center": (32 + sway, 32 + [0, 0, 1, 0][i]),
            "bow_angle": [62, 66, 64, 60][i],
            "loaded": True, "cocked": True,
            "eye": 0.55,
            "stars_frame": i,
            "stars_center": (27 + sway, 11),
        }
        cell = make_frame(size, crossbow_body, p, shadow(10, 2), crossbow_effects)
        paste_cell(sheet, cell, i, 4)

    # ---- Row 5: Death (6) ----
    for i in range(6):
        if i == 0:
            p = dict(udx=-2, udy=2, head_dx=-1, head_dy=-1, hood_sway=2,
                     bow_center=(27, 23), bow_angle=-24, fb=(-1, 0), ff=(0, 0),
                     cloak_sway=-2, eye=0.8, hit=1.3, loaded=True, cocked=True)
            p["foot_back"] = p.pop("fb")
            p["foot_front"] = p.pop("ff")
            cell = make_frame(size, crossbow_body, p, shadow(), crossbow_effects)
        elif i == 1:
            p = dict(udx=0, udy=6, kneel=True, head_dy=2, hood_sway=1,
                     bow_center=(32, 31), bow_angle=56, cloak_sway=1, eye=0.55,
                     loaded=False, cocked=False, dust=[(14, 40, 3, 1.5, 100)])
            cell = make_frame(size, crossbow_body, p, shadow(10, 2), crossbow_effects)
        elif i == 2:
            p = dict(udx=2, udy=8, kneel=True, head_dx=2, head_dy=4, hood_sway=-1,
                     bow_center=(34, 34), bow_angle=72, cloak_sway=2, eye=0.35,
                     loaded=False, cocked=False,
                     dust=[(13, 40, 4, 2, 110), (36, 41, 3, 1.5, 90)])
            cell = make_frame(size, crossbow_body, p, shadow(11, 2), crossbow_effects)
        else:
            cell = crossbow_death_remains(size, i - 3)
        paste_cell(sheet, cell, i, 5)

    return sheet


def crossbow_death_remains(size: tuple[int, int], stage: int) -> Image.Image:
    """Collapsed hooded crossbowman, fallen crossbow, spilled bolts (stages 0..2)."""
    cell = Image.new("RGBA", size, (0, 0, 0, 0))
    draw_shadow(cell, 24, 43, 13, 2)
    body = Image.new("RGBA", size, (0, 0, 0, 0))
    d = ImageDraw.Draw(body)

    top = [31, 33, 35][stage]
    # ---- Cloak mound ----
    mound = [(11, 41), (12, 37), (15, top), (20, top - 2), (25, top), (30, top + 2),
             (35, 36), (37, 41)]
    poly(d, mound, CLOTH_DARK, outline=OUTLINE)
    d.line([ip(16, top + 3), ip(15, 40)], fill=CLOTH_MID)
    d.line([ip(20, top + 1), ip(21, 39)], fill=CLOTH_MID)
    d.line([ip(25, top + 2), ip(27, 40)], fill=CLOTH_MID)
    d.line([ip(17, top + 2), ip(23, top + 1)], fill=CLOTH_LIGHT)
    px(d, 29, 38, OUTLINE)
    px(d, 13, 38, CLOTH_MID)
    # leather/chain torso scraps
    poly(d, [(23, top + 4), (29, top + 5), (31, 40), (23, 40)], LEATHER_MID, outline=OUTLINE)
    poly(d, [(24, top + 5), (28, top + 6), (29, 38), (25, 38)], IRON_MID)
    px(d, 27, top + 7, IRON_LIGHT)
    px(d, 25, top + 9, BRONZE_DARK)
    d.line([ip(23, 39), ip(30, 40)], fill=BRONZE_DARK)

    # ---- Fallen hood / head on front-right ----
    hx = [35, 36, 36][stage]
    hy = [31, 34, 36][stage]
    hood = [(hx - 5, hy + 7), (hx - 4, hy + 3), (hx - 2, hy + 1), (hx + 2, hy),
            (hx + 4, hy + 3), (hx + 4, hy + 7), (hx + 1, hy + 8), (hx - 3, hy + 8)]
    poly(d, hood, CLOTH_DARK, outline=OUTLINE)
    d.line([ip(hx - 2, hy + 2), ip(hx - 3, hy + 6)], fill=CLOTH_MID)
    d.line([ip(hx + 1, hy + 1), ip(hx + 3, hy + 4)], fill=CLOTH_LIGHT)
    if stage == 0:
        # face opening still visible, eye dimming
        poly(d, [(hx - 1, hy + 4), (hx + 3, hy + 4), (hx + 3, hy + 7), (hx, hy + 7)],
             VOID_DARK, outline=OUTLINE)
        px(d, hx + 1, hy + 5, EMBER_MID)
        px(d, hx - 1, hy + 6, CLOTH_MID)
    elif stage == 1:
        poly(d, [(hx - 1, hy + 5), (hx + 3, hy + 4), (hx + 3, hy + 6), (hx, hy + 7)],
             VOID_DARK, outline=OUTLINE)
        px(d, hx + 1, hy + 6, EMBER_DARK)
    else:
        poly(d, [(hx, hy + 5), (hx + 3, hy + 4), (hx + 3, hy + 6), (hx + 1, hy + 7)],
             VOID_DARK, outline=OUTLINE)
        px(d, hx + 2, hy + 6, RUST_DARK)

    # ---- Fallen crossbow lying across foreground ----
    # stock on the ground
    d.line([(24, 41), (43, 40)], fill=OUTLINE, width=4)
    d.line([(25, 41), (42, 40)], fill=WOOD_MID, width=2)
    d.line([(27, 40), (39, 40)], fill=WOOD_LIGHT, width=1)
    px(d, 30, 41, GOLD_MID)
    px(d, 36, 41, BRONZE_MID)
    px(d, 42, 40, IRON_LIGHT)
    # prod limbs splayed on the ground (seen flat)
    d.line([(37, 41), (41, 36), (45, 35)], fill=OUTLINE, width=3)
    d.line([(37, 41), (41, 36), (45, 35)], fill=IRON_MID, width=1)
    d.line([(38, 41), (41, 44), (44, 44)], fill=OUTLINE, width=3)
    d.line([(38, 41), (41, 44), (44, 44)], fill=IRON_LIGHT, width=1)
    px(d, 45, 35, STEEL_BRIGHT)
    px(d, 44, 44, STEEL_BRIGHT)
    # slack string
    d.line([(45, 35), (39, 41), (44, 44)], fill=BONE_MID, width=1)
    # crank handle
    px(d, 25, 39, BRONZE_MID)
    px(d, 24, 39, GOLD_MID)

    # ---- Spilled bolts & quiver on the left ----
    qx, qy = 12, 37 + (1 if stage >= 1 else 0)
    poly(d, [(qx - 3, qy), (qx + 2, qy - 1), (qx + 3, qy + 5), (qx - 2, qy + 5)],
         BRONZE_DARK, outline=OUTLINE)
    d.line([(qx - 2, qy + 1), (qx + 2, qy + 1)], fill=BRONZE_MID)
    # loose bolts scattered
    for k, (x0, y0, x1, y1) in enumerate(((10, 40, 19, 38), (14, 41, 23, 40), (16, 39, 24, 37))):
        d.line([(x0, y0), (x1, y1)], fill=OUTLINE, width=3)
        d.line([(x0, y0), (x1, y1)], fill=WOOD_LIGHT, width=1)
        px(d, x1, y1, STEEL_WHITE)
        px(d, x0, y0, CRIMSON_MID if k == 0 else BONE_LIGHT)
        px(d, x0 + 1, y0, BONE_MID)

    cell.alpha_composite(add_outline(body))

    # ---- Effects ----
    if stage == 0:
        draw_dust(cell, [(15, 41, 4, 2, 100), (32, 41, 4, 2, 90), (41, 40, 2, 1.2, 70)])
        draw_eye_glow(cell, hx + 1, hy + 5, 0.3, color=(255, 168, 48))
        draw_motes(cell, [(24, 27), (29, 25), (33, 28)], color=(255, 236, 148))
    elif stage == 1:
        draw_eye_glow(cell, hx + 1, hy + 6, 0.2, color=(255, 168, 48))
        draw_motes(cell, [(21, 30, 1), (28, 27, 1), (34, 26, 1), (38, 29)], color=(255, 236, 148))
        draw_motes(cell, [(18, 33), (33, 32)], color=(132, 136, 154))
        draw_dust(cell, [(14, 41, 4, 1.5, 60)])
    else:
        draw_motes(cell, [(22, 28), (30, 24), (37, 29), (19, 32)], color=(216, 208, 190))
        draw_motes(cell, [(26, 24), (33, 22)], color=(255, 168, 48))
        draw_dust(cell, [(24, 41, 5, 1.2, 45)])
    return cell


# ===========================================================================
# 3. SKELETON
# ===========================================================================
def draw_bone(d: ImageDraw.ImageDraw, p1, p2, col=BONE_LIGHT, width: int = 2) -> None:
    """Skeletal limb / bone segment with knobby rounded ends."""
    x1, y1 = p1
    x2, y2 = p2
    d.line([ip(x1, y1), ip(x2, y2)], fill=OUTLINE, width=width + 2)
    r_out = width // 2 + 1
    for px_, py_ in ((x1, y1), (x2, y2)):
        d.ellipse((int(round(px_)) - r_out, int(round(py_)) - r_out,
                   int(round(px_)) + r_out, int(round(py_)) + r_out), fill=OUTLINE)
    d.line([ip(x1, y1), ip(x2, y2)], fill=col, width=width)
    r_in = max(1, width // 2)
    for px_, py_ in ((x1, y1), (x2, y2)):
        d.ellipse((int(round(px_)) - r_in, int(round(py_)) - r_in,
                   int(round(px_)) + r_in, int(round(py_)) + r_in), fill=col)
    # slight shading pixel at midpoint
    mx, my = (x1 + x2) * 0.5, (y1 + y2) * 0.5
    px(d, mx, my + 0.6, BONE_MID if col == BONE_LIGHT else BONE_DARK)


def draw_bone_foot(d: ImageDraw.ImageDraw, x: float, y: float, dark: bool = False) -> None:
    """Bony foot wedge with toe separations; (x,y) is ankle top (bottom at y+3)."""
    bx, by = int(round(x)), int(round(y))
    col = BONE_MID if dark else BONE_LIGHT
    pts = [(bx - 2, by + 1), (bx, by), (bx + 3, by + 1), (bx + 4, by + 3),
           (bx + 3, by + 4), (bx - 2, by + 4), (bx - 3, by + 2)]
    poly(d, pts, col, outline=OUTLINE)
    px(d, bx + 1, by + 3, BONE_DARK)
    px(d, bx + 2, by + 3, BONE_DARK)
    px(d, bx - 1, by + 2, BONE_MID if not dark else BONE_DARK)
    px(d, bx + 2, by + 2, BONE_LIGHT if dark else STEEL_WHITE)


def draw_skull(d: ImageDraw.ImageDraw, cx: int, cy: int, jaw_open: int = 0,
               ember: bool = True) -> tuple[int, int]:
    """Crisp ivory skull (cx = center, cy = top). Returns front eye position."""
    cx, cy = int(cx), int(cy)
    # cranium
    pts = [(cx - 3, cy), (cx + 1, cy), (cx + 3, cy + 2), (cx + 4, cy + 5),
           (cx + 3, cy + 7), (cx - 3, cy + 7), (cx - 4, cy + 5), (cx - 3, cy + 2)]
    poly(d, pts, BONE_LIGHT, outline=OUTLINE)
    # shading & highlights
    px(d, cx - 3, cy + 3, BONE_MID)
    px(d, cx - 3, cy + 4, BONE_MID)
    px(d, cx - 2, cy + 5, BONE_MID)
    px(d, cx + 1, cy + 1, STEEL_WHITE)
    px(d, cx + 2, cy + 2, STEEL_WHITE)
    px(d, cx - 1, cy + 1, BONE_LIGHT)
    # tempest crack
    px(d, cx - 2, cy + 1, BONE_DARK)
    px(d, cx - 1, cy + 2, BONE_DARK)
    px(d, cx - 2, cy + 2, BONE_MID)
    # brow shadow line
    d.line([(cx - 2, cy + 2), (cx + 3, cy + 2)], fill=BONE_MID)
    # eye sockets (two dark hollows)
    rect(d, cx - 2, cy + 3, cx - 1, cy + 4, VOID_DARK)
    rect(d, cx + 1, cy + 3, cx + 2, cy + 4, VOID_DARK)
    # ember pinpoints of unlife
    if ember:
        px(d, cx - 1, cy + 4, EMBER_BRIGHT)
        px(d, cx + 2, cy + 4, EMBER_BRIGHT)
        px(d, cx + 2, cy + 4, EMBER_CORE)
    else:
        px(d, cx - 1, cy + 4, STONE_DEEP)
        px(d, cx + 2, cy + 4, STONE_DEEP)
    # nasal cavity
    px(d, cx, cy + 5, OUTLINE)
    px(d, cx, cy + 6, OUTLINE)
    px(d, cx + 1, cy + 6, OUTLINE)
    # cheekbone accents
    px(d, cx - 4, cy + 5, BONE_LIGHT)
    px(d, cx + 4, cy + 4, BONE_LIGHT)
    px(d, cx - 3, cy + 7, BONE_MID)
    # upper jaw / teeth
    rect(d, cx - 2, cy + 7, cx + 3, cy + 8, BONE_LIGHT, outline=OUTLINE)
    for tx_ in (cx - 1, cx + 1, cx + 3):
        px(d, tx_, cy + 8, BONE_DARK if tx_ != cx + 3 else OUTLINE)
    # lower jaw
    jo = jaw_open
    if jo > 0:
        rect(d, cx - 2, cy + 9, cx + 3, cy + 8 + jo, OUTLINE)
    rect(d, cx - 2, cy + 9 + jo, cx + 2, cy + 10 + jo, BONE_MID, outline=OUTLINE)
    px(d, cx - 1, cy + 9 + jo, BONE_LIGHT)
    px(d, cx + 1, cy + 9 + jo, BONE_LIGHT)
    px(d, cx, cy + 10 + jo, BONE_DARK)
    px(d, cx + 1, cy + 8, BONE_MID)
    return cx + 2, cy + 4


def scimitar_point(hand, angle: float, t: float, length: float = 14.0, curve: float = 0.32):
    ux, uy = vec(angle)
    px_, py_ = -uy, ux
    s = 2.0 + (length - 2.0) * t
    bend = -curve * length * (t ** 1.8)
    return hand[0] + ux * s + px_ * bend, hand[1] + uy * s + py_ * bend


def draw_scimitar(d: ImageDraw.ImageDraw, hx: float, hy: float, angle: float,
                  length: float = 14.0, curve: float = 0.32) -> None:
    """Curved scimitar with bronze guard and crescent-tipped bright edge."""
    ux, uy = vec(angle)
    px_, py_ = -uy, ux
    # grip & pommel
    gx, gy = hx - ux * 3.0, hy - uy * 3.0
    d.line([ip(gx, gy), ip(hx, hy)], fill=OUTLINE, width=4)
    d.line([ip(gx, gy), ip(hx, hy)], fill=BRONZE_DARK, width=2)
    d.ellipse((int(round(gx)) - 1, int(round(gy)) - 1, int(round(gx)) + 1, int(round(gy)) + 1),
              fill=GOLD_MID, outline=OUTLINE)
    # curved crossguard
    g1 = (hx + px_ * 2.6, hy + py_ * 2.6)
    g2 = (hx - px_ * 2.4, hy - py_ * 2.4)
    d.line([ip(*g1), ip(*g2)], fill=OUTLINE, width=4)
    d.line([ip(*g1), ip(*g2)], fill=GOLD_MID, width=2)
    px(d, g1[0], g1[1], GOLD_BRIGHT)

    # build curved blade polygon from centerline samples
    n = 10
    centers = []
    for i in range(n + 1):
        t = i / n
        c = scimitar_point((hx, hy), angle, t, length, curve)
        centers.append((c[0], c[1], t))
    outer, inner = [], []
    for i, (cxx, cyy, t) in enumerate(centers):
        if i == 0:
            tx_, ty_ = centers[1][0] - cxx, centers[1][1] - cyy
        elif i == n:
            tx_, ty_ = cxx - centers[i - 1][0], cyy - centers[i - 1][1]
        else:
            tx_, ty_ = centers[i + 1][0] - centers[i - 1][0], centers[i + 1][1] - centers[i - 1][1]
        ln = math.hypot(tx_, ty_) or 1.0
        nx_, ny_ = -ty_ / ln, tx_ / ln
        w = max(0.35, 1.95 * (1.0 - t) ** 0.55 + 0.35)
        outer.append((cxx + nx_ * w, cyy + ny_ * w, t))
        inner.append((cxx - nx_ * w, cyy - ny_ * w, t))
    blade_pts = [(x, y) for x, y, _ in outer] + [(x, y) for x, y, _ in reversed(inner)]
    d.polygon([ip(x, y) for x, y in blade_pts], fill=STEEL_BRIGHT, outline=OUTLINE)
    # bright leading edge along convex (outer) side and shaded spine on inner side
    edge_pts = [ip(x, y) for x, y, t in outer if 0.08 <= t <= 0.94]
    if len(edge_pts) >= 2:
        d.line(edge_pts, fill=STEEL_WHITE, width=1)
    spine_pts = [ip(x, y) for x, y, t in inner if 0.08 <= t <= 0.88]
    if len(spine_pts) >= 2:
        d.line(spine_pts, fill=IRON_LIGHT, width=1)
    tip = centers[-1]
    px(d, tip[0], tip[1], STEEL_WHITE)
    # bronze collar at blade base
    base = scimitar_point((hx, hy), angle, 0.06, length, curve)
    px(d, base[0], base[1], GOLD_MID)


def skeleton_body(d: ImageDraw.ImageDraw, p: dict) -> dict:
    ax, ay = 24, 42
    udx = p.get("udx", 0)
    udy = p.get("udy", 0)
    head_dx = p.get("head_dx", 0)
    head_dy = p.get("head_dy", 0)
    jaw_open = p.get("jaw_open", 0)
    sash_sway = p.get("sash_sway", 0)
    kneel = p.get("kneel", False)

    # ---- Sash trailing tail (behind body) ----
    ss = sash_sway
    tail = [(ax - 4 + udx, 29 + udy), (ax - 7 + udx + ss // 2, 31 + udy),
            (ax - 8 + udx + ss, 36 + udy), (ax - 6 + udx + ss, 35 + udy),
            (ax - 5 + udx + ss, 38 + udy), (ax - 4 + udx + ss // 2, 34 + udy),
            (ax - 2 + udx, 31 + udy)]
    if kneel:
        tail = [(ax - 4 + udx, 36), (ax - 8 + udx + ss // 2, 38), (ax - 11 + udx + ss, 40),
                (ax - 8 + udx + ss, 40), (ax - 7 + udx + ss, 41), (ax - 5 + udx, 38), (ax - 2 + udx, 37)]
    poly(d, tail, CRIMSON_DARK, outline=OUTLINE)
    d.line([ip(ax - 5 + udx, 31 + udy), ip(ax - 6 + udx + ss, 35 + udy)], fill=CRIMSON_MID)
    if not kneel:
        px(d, ax - 6 + udx + ss, 36 + udy, CRIMSON_HIGH)
        px(d, ax - 7 + udx + ss // 2, 32 + udy, CRIMSON_MID)

    # ---- Legs (exposed bones) ----
    fb = p.get("foot_back", (0.0, 0.0))
    ff = p.get("foot_front", (0.0, 0.0))
    if kneel:
        # back leg folded on the ground
        hb = (ax - 2 + udx, 36)
        kb = (ax - 6 + udx, 40)
        ab = (ax - 10 + udx, 40)
        draw_bone(d, hb, kb, BONE_MID)
        draw_bone(d, kb, ab, BONE_MID)
        draw_bone_foot(d, ab[0] - 1, 37, dark=True)
        # front leg planted, knee up
        hf = (ax + 2 + udx, 36)
        kf = (ax + 5 + udx, 34)
        af = (ax + 3 + udx, 38)
        draw_bone(d, hf, kf, BONE_LIGHT)
        draw_bone(d, kf, af, BONE_LIGHT)
        draw_bone_foot(d, af[0], 37, dark=False)
    else:
        hb = (ax - 2 + udx, 32 + udy)
        hf = (ax + 2 + udx, 32 + udy)
        ab = (ax - 3 + fb[0], 38 - fb[1])
        af = (ax + 2 + ff[0], 38 - ff[1])
        draw_bone(d, hb, ((hb[0] + ab[0]) * 0.5 + 0.8, (hb[1] + ab[1]) * 0.5), BONE_MID)
        kb = ((hb[0] + ab[0]) * 0.5 + 0.8, (hb[1] + ab[1]) * 0.5)
        draw_bone(d, kb, ab, BONE_MID)
        draw_bone_foot(d, ab[0], ab[1], dark=True)
        kf = ((hf[0] + af[0]) * 0.5 + 1.2, (hf[1] + af[1]) * 0.5)
        draw_bone(d, hf, kf, BONE_LIGHT)
        draw_bone(d, kf, af, BONE_LIGHT)
        draw_bone_foot(d, af[0], af[1], dark=False)
        # kneecap glints
        px(d, kb[0], kb[1], BONE_LIGHT)
        px(d, kf[0], kf[1], STEEL_WHITE)

    # ---- Off-hand arm (drawn behind ribcage) ----
    off_hand = p.get("off_hand", (ax - 5 + udx, 27 + udy))
    s_off = (ax - 4 + udx, 19 + udy)
    e_off = ((s_off[0] + off_hand[0]) * 0.5 - 1.5, (s_off[1] + off_hand[1]) * 0.5 + 1.0)
    draw_bone(d, s_off, e_off, BONE_MID)
    draw_bone(d, e_off, off_hand, BONE_MID)
    # off-hand small finger bones
    px(d, off_hand[0] + 1, off_hand[1] + 1, BONE_LIGHT)
    px(d, off_hand[0] - 1, off_hand[1] + 1, BONE_LIGHT)

    # ---- Pelvis ----
    pelvis = [(ax - 4 + udx, 29 + udy), (ax - 1 + udx, 28 + udy), (ax + udx, 30 + udy),
              (ax + 1 + udx, 28 + udy), (ax + 4 + udx, 29 + udy), (ax + 3 + udx, 32 + udy),
              (ax + 1 + udx, 31 + udy), (ax + 1 + udx, 33 + udy), (ax - 1 + udx, 33 + udy),
              (ax - 1 + udx, 31 + udy), (ax - 3 + udx, 32 + udy)]
    poly(d, pelvis, BONE_LIGHT, outline=OUTLINE)
    px(d, ax - 3 + udx, 30 + udy, BONE_MID)
    px(d, ax + 3 + udx, 30 + udy, BONE_MID)
    px(d, ax - 1 + udx, 31 + udy, BONE_DARK)
    px(d, ax + 1 + udx, 31 + udy, BONE_DARK)
    px(d, ax + udx, 32 + udy, BONE_MID)

    # ---- Spine & ribcage (open skeletal cage) ----
    tx, ty = udx, udy
    spine_top = (ax - 3 + tx, 18 + ty)
    spine_bot = (ax - 3 + tx, 29 + ty)
    d.line([ip(*spine_top), ip(*spine_bot)], fill=OUTLINE, width=4)
    d.line([ip(*spine_top), ip(*spine_bot)], fill=BONE_MID, width=2)
    for vy in range(20, 30, 2):
        px(d, ax - 3 + tx, vy + ty, BONE_LIGHT)
        px(d, ax - 4 + tx, vy + 1 + ty, BONE_DARK)
    # collarbones / shoulder girdle
    thick_line(d, (ax - 4 + tx, 18 + ty), (ax + 4 + tx, 18 + ty), 2, BONE_LIGHT, caps=False)
    # 4 curved rib bands
    rib_specs = [(-4, 3, 19), (-5, 4, 22), (-5, 4, 25), (-4, 3, 28)]
    for xl, xr, yy in rib_specs:
        pts = [(ax + xl + tx, yy + 2 + ty), (ax + xl + tx, yy + 1 + ty),
               (ax + xr + tx, yy + 1 + ty), (ax + xr + tx, yy + 2 + ty)]
        d.line([ip(*q) for q in pts], fill=OUTLINE, width=4, joint="curve")
        d.line([ip(*q) for q in pts], fill=BONE_LIGHT, width=2, joint="curve")
        # shade lower edge and highlight upper rib
        px(d, ax + xl + 1 + tx, yy + 2 + ty, BONE_MID)
        px(d, ax + xr - 1 + tx, yy + 2 + ty, BONE_MID)
        px(d, ax - 1 + tx, yy + 1 + ty, STEEL_WHITE)
        px(d, ax + 1 + tx, yy + ty, BONE_LIGHT)
    # sternum plate (over front rib ends)
    rect(d, ax + 2 + tx, 20 + ty, ax + 3 + tx, 27 + ty, BONE_LIGHT, outline=OUTLINE)
    px(d, ax + 3 + tx, 21 + ty, STEEL_WHITE)
    px(d, ax + 2 + tx, 24 + ty, BONE_MID)
    px(d, ax + 3 + tx, 26 + ty, BONE_MID)
    # neck vertebrae
    thick_line(d, (ax - 1 + tx, 17 + ty), (ax - 1 + tx, 18 + ty), 2, BONE_MID, caps=False)

    # ---- Crimson waist sash (wrapped + frayed front tail) ----
    band = [(ax - 4 + tx, 28 + ty), (ax + 4 + tx, 28 + ty), (ax + 4 + tx, 30 + ty),
            (ax + 1 + tx, 31 + ty), (ax - 3 + tx, 30 + ty), (ax - 5 + tx, 29 + ty)]
    poly(d, band, CRIMSON_MID, outline=OUTLINE)
    d.line([ip(ax - 3 + tx, 29 + ty), ip(ax + 2 + tx, 29 + ty)], fill=CRIMSON_HIGH)
    d.line([ip(ax - 1 + tx, 30 + ty), ip(ax + 3 + tx, 30 + ty)], fill=CRIMSON_DARK)
    px(d, ax + 4 + tx, 29 + ty, CRIMSON_HIGH)
    # knot
    ell(d, ax - 5 + tx, 28 + ty, ax - 3 + tx, 30 + ty, CRIMSON_DARK, outline=OUTLINE)
    px(d, ax - 4 + tx, 29 + ty, CRIMSON_HIGH)
    # front tatter hanging between legs
    ft = [(ax + 1 + tx, 31 + ty), (ax + 3 + tx, 31 + ty), (ax + 3 + tx + ss // 2, 35 + ty),
          (ax + 2 + tx + ss // 2, 34 + ty), (ax + 1 + tx + ss // 2, 37 + ty),
          (ax + 0 + tx + ss // 2, 34 + ty)]
    poly(d, ft, CRIMSON_MID, outline=OUTLINE)
    d.line([ip(ax + 2 + tx, 32 + ty), ip(ax + 2 + tx + ss // 2, 35 + ty)], fill=CRIMSON_DARK)
    px(d, ax + 1 + tx, 32 + ty, CRIMSON_HIGH)

    # ---- Skull ----
    override = p.get("skull_override")
    if override is not None:
        scx, scy = override
        neck_len = 0
    else:
        scx = ax + 2 + udx + head_dx
        scy = 6 + udy + head_dy
        neck_len = 1
    eye_x, eye_y = draw_skull(d, scx, scy, jaw_open=jaw_open, ember=p.get("ember", True))
    if override is not None:
        # snapped neck stump
        px(d, ax - 1 + tx, 17 + ty, BONE_LIGHT)
        px(d, ax + tx, 17 + ty, BONE_MID)

    # ---- Sword arm ----
    hand = p.get("hand", (32, 22))
    s_arm = (ax + 4 + udx, 19 + udy)
    e_arm = ((s_arm[0] + hand[0]) * 0.5 + 1.2, (s_arm[1] + hand[1]) * 0.5 + 1.6)
    draw_bone(d, s_arm, e_arm, BONE_LIGHT)
    draw_bone(d, e_arm, hand, BONE_LIGHT)
    # hand knuckles gripping hilt
    ell(d, hand[0] - 1, hand[1] - 1, hand[0] + 1, hand[1] + 1, BONE_LIGHT, outline=OUTLINE)
    px(d, hand[0], hand[1] - 1, STEEL_WHITE)

    angle = p.get("angle", -30)
    length = p.get("schim_len", 14.0)
    curve = p.get("curve", 0.32)
    if p.get("ground_sword") is not None:
        ghx, ghy, gang, glen = p["ground_sword"]
        draw_scimitar(d, ghx, ghy, gang, length=glen, curve=curve)
    else:
        draw_scimitar(d, hand[0], hand[1], angle, length=length, curve=curve)

    return {
        "eye": (eye_x, eye_y),
        "hand": (hand[0], hand[1]),
        "angle": angle,
        "length": length,
        "curve": curve,
    }


def skeleton_effects(cell: Image.Image, meta: dict, p: dict) -> None:
    ex, ey = meta["eye"]
    power = p.get("eye", 1.0)
    if power > 0:
        draw_eye_glow(cell, ex, ey, power)
    glint = p.get("glint", 0)
    if glint:
        gx, gy = scimitar_point(meta["hand"], meta["angle"], 0.78, meta["length"], meta["curve"])
        draw_glint(cell, gx, gy, glint)
    sparks = p.get("sparks")
    if sparks:
        draw_motes(cell, sparks, color=(255, 236, 148))
    smear = p.get("smear")
    if smear == "a1":
        tip = draw_slash_arc(cell, 30, 21, 6.5, 15.0, -118, -52,
                             outer=(242, 248, 255, 245), inner=(136, 148, 172, 185))
        draw_motes(cell, [(tip[0], tip[1], 2), (tip[0] - 3, tip[1] - 1)], color=(255, 246, 206))
    elif smear == "a2":
        tip = draw_slash_arc(cell, 30, 23, 6.5, 15.5, -74, 46,
                             outer=(242, 248, 255, 250), inner=(136, 148, 172, 195))
        draw_motes(cell, [(tip[0], tip[1], 2), (tip[0] - 2, tip[1] + 3), (tip[0] - 5, tip[1] - 2)],
                   color=(255, 246, 206))
    elif smear == "a2b":
        draw_arc_smear(cell, 30, 23, 8, 15, 18, 48, (204, 216, 232, 150), (136, 148, 172, 95))
    hit = p.get("hit", 0)
    if hit:
        draw_hit_spark(cell, 31, 22, hit)
    stars = p.get("stars_frame")
    if stars is not None:
        scx, scy = p.get("stars_center", (26 + p.get("udx", 0), 10))
        draw_vulnerability_stars(cell, scx, scy, stars)
    dust = p.get("dust")
    if dust:
        draw_dust(cell, dust)
    motes = p.get("motes")
    if motes:
        draw_motes(cell, motes, color=p.get("mote_color", (255, 236, 148)))


def build_skeleton() -> Image.Image:
    size = (48, 48)
    sheet = new_sheet(48, 48, COLS, ROWS)
    ax, ay = 24, 42

    def shadow(rx=9, ry=2):
        return (ax, ay + 1, rx, ry)

    # ---- Row 0: Idle (4) ----
    for i in range(4):
        breath = [0, 1, 0, 0][i]
        p = {
            "udx": 0,
            "udy": breath,
            "head_dy": [0, 1, 0, -1][i],
            "jaw_open": [0, 0, 1, 0][i],
            "hand": (32, 22 + breath),
            "angle": [-30, -26, -24, -29][i],
            "off_hand": (20, 27 + breath),
            "sash_sway": [-1, 0, 1, 0][i],
            "eye": [1.0, 1.05, 0.95, 1.0][i],
        }
        cell = make_frame(size, skeleton_body, p, shadow(), skeleton_effects)
        paste_cell(sheet, cell, i, 0)

    # ---- Row 1: Walk (6) ----
    for i in range(6):
        ph = 2 * math.pi * i / 6
        s = math.sin(ph)
        ff_dx = 4.4 * s
        fb_dx = -4.4 * s
        lift_f = max(0.0, math.cos(ph)) * 3.0
        lift_b = max(0.0, -math.cos(ph)) * 3.0
        bob = -1 if i in (1, 4) else 0
        p = {
            "udx": 1,
            "udy": bob,
            "head_dy": -1 if i in (1, 4) else 0,
            "jaw_open": 1 if i in (2, 5) else 0,
            "foot_front": (ff_dx, lift_f),
            "foot_back": (fb_dx, lift_b),
            "hand": (32 + (1 if i in (1, 2) else 0), 22 + bob + (1 if i in (4, 5) else 0)),
            "angle": -28 + 7 * s,
            "off_hand": (20 + int(round(2 * s)), 27 + bob),
            "sash_sway": int(round(2.6 * math.sin(ph + 0.7))),
            "eye": 1.0,
        }
        cell = make_frame(size, skeleton_body, p, shadow(), skeleton_effects)
        paste_cell(sheet, cell, i, 1)

    # ---- Row 2: Attack (7) ----
    attack_poses = [
        # f0 windup 1
        dict(udx=-1, udy=0, hand=(29, 19), angle=-85, off_hand=(31, 24),
             fb=(-1, 0), ff=(1, 0), sash_sway=-1, jaw_open=1, eye=1.35, glint=1,
             sparks=[(33, 13), (36, 15)]),
        # f1 windup 2
        dict(udx=-1, udy=0, hand=(28, 18), angle=-110, off_hand=(32, 24),
             fb=(-2, 0), ff=(1, 0), sash_sway=-2, jaw_open=1, eye=1.75, glint=2,
             sparks=[(24, 11), (30, 10), (35, 14)]),
        # f2 windup 3: max coil + bright glint
        dict(udx=-2, udy=1, hand=(27, 19), angle=-100, schim_len=14.0, off_hand=(33, 24),
             fb=(-2, 0), ff=(2, 0), sash_sway=-2, jaw_open=1, eye=2.4, glint=4,
             sparks=[(20, 9), (24, 5), (30, 9), (18, 13), (31, 4)]),
        # f3 active 1: overhead slash + steel arc
        dict(udx=2, udy=1, hand=(32, 20), angle=-45, off_hand=(20, 24),
             fb=(-3, 0), ff=(3, 0), sash_sway=2, jaw_open=1, eye=1.5,
             smear="a1", dust=[(16, 40, 3, 1.5, 110), (33, 41, 2, 1.2, 90)]),
        # f4 active 2: follow-through wide slash + smear
        dict(udx=2, udy=1, hand=(30, 24), angle=25, schim_len=13.0, off_hand=(20, 23),
             fb=(-4, 0), ff=(3, 0), sash_sway=3, jaw_open=1, eye=1.2,
             smear="a2", dust=[(15, 40, 3, 1.5, 90), (34, 41, 3, 1.5, 100)]),
        # f5 recovery 1
        dict(udx=0, udy=1, hand=(32, 24), angle=18, schim_len=13.0, off_hand=(24, 27),
             fb=(-2, 0), ff=(2, 0), sash_sway=1, jaw_open=0, eye=1.0, smear="a2b"),
        # f6 recovery 2
        dict(udx=0, udy=0, hand=(32, 22), angle=-14, off_hand=(21, 27),
             fb=(-1, 0), ff=(1, 0), sash_sway=0, jaw_open=0, eye=1.0),
    ]
    for i, ap in enumerate(attack_poses):
        p = dict(ap)
        p["foot_back"] = p.pop("fb")
        p["foot_front"] = p.pop("ff")
        cell = make_frame(size, skeleton_body, p, shadow(), skeleton_effects)
        paste_cell(sheet, cell, i, 2)

    # ---- Row 3: Hurt (3) ----
    hurt_poses = [
        dict(udx=-2, udy=0, head_dx=-1, head_dy=-1, jaw_open=2, hand=(29, 19), angle=-70,
             off_hand=(18, 23), fb=(-1, 0), ff=(0, 0), sash_sway=-2, eye=1.4, hit=1.2,
             motes=[(33, 17), (34, 20)], mote_color=(216, 208, 190)),
        dict(udx=-4, udy=1, head_dx=-2, head_dy=0, jaw_open=2, hand=(27, 20), angle=-100,
             off_hand=(19, 25), fb=(-2, 0), ff=(-1, 0), sash_sway=-3, eye=1.1,
             dust=[(12, 41, 3, 1.5, 90)], motes=[(29, 14), (31, 16)], mote_color=(216, 208, 190)),
        dict(udx=-1, udy=0, hand=(31, 21), angle=-45, off_hand=(20, 27),
             fb=(-1, 0), ff=(0, 0), sash_sway=-1, eye=1.0),
    ]
    for i, hp in enumerate(hurt_poses):
        p = dict(hp)
        p["foot_back"] = p.pop("fb")
        p["foot_front"] = p.pop("ff")
        cell = make_frame(size, skeleton_body, p, shadow(), skeleton_effects)
        paste_cell(sheet, cell, i, 3)

    # ---- Row 4: Stagger (4) ----
    for i in range(4):
        sway = [-1, 0, 1, 0][i]
        p = {
            "udx": sway,
            "udy": 7,
            "kneel": True,
            "head_dx": [0, 1, 0, -1][i],
            "head_dy": [2, 1, 2, 1][i],
            "jaw_open": 1,
            "hand": (30 + sway, 30 + [0, 0, 1, 0][i]),
            "angle": [68, 72, 70, 66][i],
            "schim_len": 12.5,
            "off_hand": (19 + sway, 37),
            "sash_sway": [-1, 0, 1, 0][i],
            "eye": 0.55,
            "stars_frame": i,
            "stars_center": (26 + sway, 11),
        }
        cell = make_frame(size, skeleton_body, p, shadow(10, 2), skeleton_effects)
        paste_cell(sheet, cell, i, 4)

    # ---- Row 5: Death (6) ----
    for i in range(6):
        if i == 0:
            p = dict(udx=-2, udy=2, head_dx=-2, head_dy=-1, jaw_open=2, hand=(28, 22),
                     angle=10, off_hand=(18, 24), fb=(-1, 0), ff=(0, 0), sash_sway=-2,
                     eye=0.8, hit=1.3, motes=[(34, 16), (35, 19)], mote_color=(216, 208, 190))
            p["foot_back"] = p.pop("fb")
            p["foot_front"] = p.pop("ff")
            cell = make_frame(size, skeleton_body, p, shadow(), skeleton_effects)
        elif i == 1:
            p = dict(udx=1, udy=6, kneel=True, head_dx=0, head_dy=2, jaw_open=2,
                     hand=(31, 31), angle=58, schim_len=12.0, off_hand=(20, 38),
                     sash_sway=1, eye=0.55, dust=[(15, 40, 3, 1.5, 100)],
                     motes=[(30, 22), (34, 25), (26, 19)], mote_color=(216, 208, 190))
            cell = make_frame(size, skeleton_body, p, shadow(10, 2), skeleton_effects)
        elif i == 2:
            # skull pops loose as the skeleton shatters and falls forward
            p = dict(udx=1, udy=8, kneel=True, jaw_open=2, hand=(31, 34), angle=50,
                     off_hand=(19, 38), sash_sway=2, eye=0.3,
                     skull_override=(36, 22), ground_sword=(35, 40, -8, 12.0),
                     dust=[(14, 40, 4, 2, 115), (36, 41, 3, 1.5, 95)],
                     motes=[(21, 29, 2), (24, 26), (31, 23), (28, 31)], mote_color=(216, 208, 190))
            cell = make_frame(size, skeleton_body, p, shadow(12, 2), skeleton_effects)
        else:
            cell = skeleton_scatter(size, i - 3)
        paste_cell(sheet, cell, i, 5)

    return sheet


def skeleton_scatter(size: tuple[int, int], stage: int) -> Image.Image:
    """Clean scattered bones on the ground (stage 0 = first scatter, 2 = settled)."""
    cell = Image.new("RGBA", size, (0, 0, 0, 0))
    draw_shadow(cell, 24, 43, 15, 2)
    body = Image.new("RGBA", size, (0, 0, 0, 0))
    d = ImageDraw.Draw(body)

    # stage-dependent small shifts so the scattered bones rattle into place
    j1 = [0, 1, 0][stage]
    j2 = [0, -1, 0][stage]
    j3 = [0, 1, 1][stage]
    ember = stage == 0

    # ---- Ribcage resting center-left (clean, recognizable) ----
    rx0 = 15
    ry0 = 31
    # spine along left edge of the ribcage
    draw_bone(d, (rx0 + 1, ry0 + 8), (rx0 + 1, ry0 + 1), BONE_MID, width=2)
    # three rib bands curving from the spine to the sternum
    for k, (yoff, xend) in enumerate(((1, 8), (4 + j2, 9), (7, 8))):
        yy = ry0 + yoff
        pts = [(rx0 + 2, yy + 1), (rx0 + 4, yy), (rx0 + xend, yy), (rx0 + xend, yy + 1)]
        d.line([ip(*q) for q in pts], fill=OUTLINE, width=4, joint="curve")
        d.line([ip(*q) for q in pts], fill=BONE_LIGHT, width=2, joint="curve")
        px(d, rx0 + 5, yy + 1, BONE_MID)
        px(d, rx0 + 7, yy + 1, BONE_MID)
        px(d, rx0 + 6, yy, STEEL_WHITE)
    # sternum bar across the right rib ends
    draw_bone(d, (rx0 + 9, ry0 + 2), (rx0 + 9, ry0 + 7), BONE_LIGHT, width=2)

    # ---- Pelvis resting center-right ----
    px0, py0 = 32 + j2, 36
    pelvis = [(px0 - 3, py0), (px0 - 1, py0 + 1), (px0, py0 + 2),
              (px0 + 1, py0 + 1), (px0 + 3, py0), (px0 + 4, py0 + 2),
              (px0 + 2, py0 + 4), (px0, py0 + 3), (px0 - 2, py0 + 4), (px0 - 4, py0 + 2)]
    poly(d, pelvis, BONE_LIGHT, outline=OUTLINE)
    px(d, px0 - 2, py0 + 1, BONE_MID)
    px(d, px0 + 2, py0 + 1, BONE_MID)
    px(d, px0 - 1, py0 + 2, VOID_DARK)
    px(d, px0 + 1, py0 + 2, VOID_DARK)
    px(d, px0, py0 + 3, BONE_MID)

    # ---- Tattered crimson sash draped over the lower ribcage ----
    sash_pts = [(16, 37), (20, 36), (24, 38), (28 + j1, 37), (31, 39),
                (28, 41), (24, 40), (20, 41), (17, 39)]
    poly(d, sash_pts, CRIMSON_DARK, outline=OUTLINE)
    d.line([ip(18, 38), ip(21, 38), ip(24, 39), ip(27, 39 + j1)], fill=CRIMSON_MID)
    px(d, 20, 37, CRIMSON_HIGH)
    px(d, 25, 40, CRIMSON_MID)
    px(d, 29, 40, CRIMSON_HIGH)
    px(d, 22, 40, BLOOD_DEEP)

    # ---- Long bones laid cleanly across the foreground ----
    # femur under the ribcage
    draw_bone(d, (16, 41), (27 + j1, 41), BONE_LIGHT, width=2)
    px(d, 20, 41, BONE_MID)
    px(d, 24, 41, BONE_MID)
    # tibia under the scimitar blade on the right
    draw_bone(d, (32 + j3, 41), (43, 40 + j2), BONE_MID, width=2)
    px(d, 36, 41, BONE_DARK)
    px(d, 40, 40, BONE_DARK)
    # small arm bone tucked between skull and ribcage
    draw_bone(d, (13, 35 + j1), (14, 39 + j1), BONE_MID, width=1)

    # ---- Skull resting cleanly on the far left ----
    skull_cx = 7
    skull_cy = 30
    eye_pos = draw_skull(d, skull_cx, skull_cy, jaw_open=1, ember=ember)
    px(d, skull_cx - 3, skull_cy + 6, BONE_MID)

    # ---- Scimitar resting at the right (blade curving up off the ground) ----
    draw_scimitar(d, 38, 39, -26, length=10.5, curve=0.28)

    # ---- Loose teeth / finger bones ----
    for tx_, ty_ in ((13, 42), (29, 42), (31, 34)):
        px(d, tx_, ty_, BONE_LIGHT)
    px(d, 28, 42, OUTLINE)
    # vertebra piece rattling in the air on early frames, landing by the last
    if stage == 0:
        ell(d, 30, 28, 33, 31, BONE_LIGHT, outline=OUTLINE)
        px(d, 31, 29, BONE_MID)
    elif stage == 1:
        ell(d, 24, 33, 27, 36, BONE_LIGHT, outline=OUTLINE)
        px(d, 25, 34, BONE_MID)

    cell.alpha_composite(add_outline(body))

    # ---- Effects ----
    if ember:
        draw_eye_glow(cell, eye_pos[0], eye_pos[1], 0.35)
    if stage == 0:
        draw_dust(cell, [(13, 41, 4, 2, 105), (31, 41, 4, 2, 95), (44, 40, 2, 1.2, 75)])
        draw_motes(cell, [(22, 27), (27, 25), (36, 27), (42, 28)], color=(216, 208, 190))
        draw_motes(cell, [(5, 37), (45, 36), (18, 35)], color=(255, 246, 206))
    elif stage == 1:
        draw_dust(cell, [(14, 41, 4, 1.5, 65), (32, 41, 3, 1.2, 55)])
        draw_motes(cell, [(23, 31, 1), (28, 29), (36, 30), (41, 29)], color=(216, 208, 190))
    else:
        draw_dust(cell, [(24, 41, 5, 1.2, 40)])
        draw_motes(cell, [(27, 29), (34, 27), (40, 30), (19, 32)], color=(216, 208, 190))
    return cell


# ===========================================================================
# 4. ACOLYTE
# ===========================================================================
def draw_orb(d: ImageDraw.ImageDraw, ox: float, oy: float) -> None:
    ox, oy = int(round(ox)), int(round(oy))
    ell(d, ox - 3, oy - 3, ox + 3, oy + 3, CURSE_DARK, outline=OUTLINE)
    ell(d, ox - 2, oy - 2, ox + 2, oy + 2, CURSE_MID, outline=None)
    ell(d, ox - 1, oy - 1, ox + 1, oy + 1, CURSE_BRIGHT, outline=None)
    px(d, ox - 1, oy - 1, FOG_PALE)
    px(d, ox, oy - 1, (232, 214, 255, 255))
    px(d, ox, oy, (232, 214, 255, 255))
    px(d, ox + 1, oy + 1, CURSE_MID)


def draw_ritual_staff(d: ImageDraw.ImageDraw, hand, angle: float,
                      orb_dist: float = 15.0, butt_dist: float = 18.0) -> tuple[float, float]:
    """Gnarled ritual staff with golden bands, crooked cradle and violet curse orb."""
    ux, uy = vec(angle)
    px_, py_ = -uy, ux

    def at(s: float, w: float = 0.0):
        return hand[0] + ux * s + px_ * w, hand[1] + uy * s + py_ * w

    # crooked wooden shaft
    shaft = [
        at(-butt_dist, 0), at(-butt_dist * 0.62, 0.9), at(-butt_dist * 0.28, -0.7),
        at(0, 0), at(orb_dist * 0.35, 0.7), at(orb_dist * 0.65, -0.5),
        at(orb_dist - 4.0, 0),
    ]
    for i in range(len(shaft) - 1):
        thick_line(d, shaft[i], shaft[i + 1], 2, BRONZE_DARK, caps=True)
    # wood highlights & gnarled knots
    for s_ in range(int(-butt_dist) + 2, int(orb_dist - 5), 4):
        hp = at(s_, -0.6)
        px(d, hp[0], hp[1], BRONZE_MID)
    for s_, w_ in ((-butt_dist * 0.34, 2.0), (orb_dist * 0.52, -2.0)):
        kp = at(s_, w_)
        ell(d, kp[0] - 1, kp[1] - 1, kp[0] + 1, kp[1] + 1, BRONZE_DARK, outline=OUTLINE)
        px(d, kp[0], kp[1], BRONZE_MID)
    # gold collar below the cradle
    bc = orb_dist - 4.8
    d.line([ip(*at(bc, -2.2)), ip(*at(bc, 2.2))], fill=OUTLINE, width=3)
    d.line([ip(*at(bc, -2)), ip(*at(bc, 2))], fill=GOLD_MID, width=1)
    gbp = at(bc, -1)
    px(d, gbp[0], gbp[1], GOLD_BRIGHT)
    # butt ferrule
    bp = at(-butt_dist, 0)
    ell(d, bp[0] - 1, bp[1] - 1, bp[0] + 1, bp[1] + 1, GOLD_MID, outline=OUTLINE)
    px(d, bp[0], bp[1], GOLD_BRIGHT)
    # twisted cradle branches curling around the orb
    orb_x, orb_y = at(orb_dist, 0)
    for sign in (1, -1):
        branch_local = [(-4.4, 0.0), (-2.4, 3.4 * sign), (0.8, 4.2 * sign), (3.3, 2.2 * sign)]
        bpts = [at(orb_dist + s_, w_) for s_, w_ in branch_local]
        for i in range(len(bpts) - 1):
            thick_line(d, bpts[i], bpts[i + 1], 1, BRONZE_DARK, caps=True)
        px(d, bpts[1][0], bpts[1][1], BRONZE_MID)
        px(d, bpts[-1][0], bpts[-1][1], GOLD_MID)
    # glowing orb seated in the cradle
    draw_orb(d, orb_x, orb_y)
    return orb_x, orb_y


def acolyte_hood(d: ImageDraw.ImageDraw, hx: int, hy: int, sway: int = 0) -> tuple[float, float]:
    """Deep purple-black hood with golden trim and burning violet eyes."""
    pts = [
        (hx - 7 + sway, hy + 5), (hx - 5, hy + 2), (hx - 2, hy), (hx + 2, hy + 1),
        (hx + 5, hy + 4), (hx + 6, hy + 8), (hx + 6, hy + 12), (hx + 3, hy + 14),
        (hx - 2, hy + 14), (hx - 6, hy + 11), (hx - 7, hy + 8),
    ]
    poly(d, pts, PURPLE_DEEP, outline=OUTLINE)
    # back folds & shaded side
    d.line([ip(hx - 3, hy + 3), ip(hx - 5, hy + 8), ip(hx - 4, hy + 12)], fill=PURPLE_BLACK)
    d.line([ip(hx - 6 + sway, hy + 6), ip(hx - 6, hy + 10)], fill=PURPLE_BLACK)
    d.line([ip(hx - 5, hy + 9), ip(hx - 3, hy + 13)], fill=CURSE_DARK)
    # top highlight rim (torchlight)
    d.line([ip(hx - 1, hy + 1), ip(hx + 2, hy + 2), ip(hx + 4, hy + 5)], fill=CURSE_DARK)
    px(d, hx + 1, hy + 1, PURPLE_MID)
    px(d, hx - 2, hy + 2, PURPLE_MID)
    px(d, hx + 3, hy + 4, CURSE_DARK)
    # shadowed face opening
    face = [(hx + 1, hy + 5), (hx + 4, hy + 5), (hx + 6, hy + 8), (hx + 5, hy + 12),
            (hx + 2, hy + 12), (hx, hy + 9)]
    poly(d, face, VOID_DARK, outline=OUTLINE)
    px(d, hx + 1, hy + 11, CURSE_DARK)
    px(d, hx + 4, hy + 11, CURSE_DARK)
    px(d, hx + 2, hy + 6, PURPLE_BLACK)
    # golden hood trim around brow and opening
    d.line([ip(hx - 1, hy + 4), ip(hx + 4, hy + 4)], fill=GOLD_MID)
    px(d, hx + 1, hy + 4, GOLD_BRIGHT)
    px(d, hx + 4, hy + 4, GOLD_BRIGHT)
    d.line([ip(hx - 1, hy + 5), ip(hx - 1, hy + 8)], fill=GOLD_MID)
    px(d, hx - 1, hy + 6, GOLD_BRIGHT)
    d.line([ip(hx + 6, hy + 8), ip(hx + 6, hy + 11)], fill=GOLD_MID)
    px(d, hx + 6, hy + 9, GOLD_BRIGHT)
    # hood tip gold accent
    px(d, hx - 2, hy + 1, GOLD_MID)
    # glowing violet eyes
    px(d, hx + 2, hy + 8, CURSE_BRIGHT)
    px(d, hx + 4, hy + 8, CURSE_BRIGHT)
    px(d, hx + 4, hy + 8, (232, 214, 255, 255))
    px(d, hx + 2, hy + 9, CURSE_MID)
    return hx + 3, hy + 8


def acolyte_body(d: ImageDraw.ImageDraw, p: dict) -> dict:
    ax, ay = 24, 42
    udx = p.get("udx", 0)
    udy = p.get("udy", 0)
    head_dx = p.get("head_dx", 0)
    head_dy = p.get("head_dy", 0)
    hood_sway = p.get("hood_sway", 0)
    hem_sway = p.get("hem_sway", 0)
    kneel = p.get("kneel", False)
    sleeve_sway = p.get("sleeve_sway", 0)

    tx, ty = udx, udy

    # ---- Flowing purple-black robe silhouette ----
    if kneel:
        robe = [
            (ax - 5 + tx, 19 + ty), (ax - 2 + tx, 18 + ty), (ax + 3 + tx, 18 + ty),
            (ax + 5 + tx, 19 + ty), (ax + 6 + tx, 24 + ty), (ax + 6 + tx, 28 + ty),
            (ax + 9 + hem_sway, 33 + ty // 2), (ax + 12 + hem_sway, 39),
            (ax + 11 + hem_sway, 41), (ax + 7 + hem_sway, 40), (ax + 4, 41),
            (ax + 1, 40), (ax - 2, 41), (ax - 5 + hem_sway, 40),
            (ax - 8 + hem_sway, 41), (ax - 12 + hem_sway, 40), (ax - 12 + hem_sway // 2, 37),
            (ax - 7 + tx, 30 + ty // 2), (ax - 6 + tx, 25 + ty),
        ]
    else:
        robe = [
            (ax - 5 + tx, 19 + ty), (ax - 2 + tx, 18 + ty), (ax + 3 + tx, 18 + ty),
            (ax + 5 + tx, 19 + ty), (ax + 6 + tx, 25 + ty), (ax + 5 + tx, 29 + ty),
            (ax + 7 + hem_sway // 2, 34), (ax + 10 + hem_sway, 39), (ax + 9 + hem_sway, 41),
            (ax + 6 + hem_sway, 40), (ax + 4 + hem_sway, 41), (ax + 1 + hem_sway, 40),
            (ax - 2 + hem_sway, 41), (ax - 5 + hem_sway, 40), (ax - 7 + hem_sway, 41),
            (ax - 10 + hem_sway, 39), (ax - 8 + hem_sway // 2, 34), (ax - 5 + tx, 29 + ty),
            (ax - 7 + tx, 24 + ty),
        ]
    poly(d, robe, PURPLE_DEEP, outline=OUTLINE)

    # ---- Robe folds & shading ----
    bottom_y = 41 if kneel else 40
    d.line([ip(ax - 4 + tx, 29 + ty), ip(ax - 7 + hem_sway, bottom_y - 1)], fill=PURPLE_BLACK, width=2)
    d.line([ip(ax - 1 + tx, 30 + ty), ip(ax - 4 + hem_sway, bottom_y - 1)], fill=PURPLE_BLACK)
    d.line([ip(ax + 4 + tx, 30 + ty), ip(ax + 5 + hem_sway, bottom_y - 2)], fill=PURPLE_BLACK)
    d.line([ip(ax + 4 + tx, 28 + ty), ip(ax + 7 + hem_sway, bottom_y - 3)], fill=CURSE_DARK)
    d.line([ip(ax - 7 + tx, 25 + ty), ip(ax - 8 + hem_sway // 2, 34)], fill=CURSE_DARK)
    px(d, ax - 7 + tx, 24 + ty, PURPLE_MID)
    px(d, ax - 8 + tx, 26 + ty, PURPLE_MID)
    px(d, ax + 5 + tx, 21 + ty, CURSE_DARK)
    px(d, ax + 6 + tx, 26 + ty, CURSE_DARK)
    # hem tatter shadows
    d.line([ip(ax - 8 + hem_sway, 37), ip(ax - 7 + hem_sway, 39)], fill=PURPLE_BLACK)
    d.line([ip(ax + 8 + hem_sway, 37), ip(ax + 9 + hem_sway, 39)], fill=CURSE_DARK)

    # ---- Ornate central stole with golden sigils ----
    top_y = 19 + ty
    bot_y = 40
    fracs = (0.22, 0.48, 0.74)
    sig_ys = [int(round(top_y + (bot_y - top_y) * f)) for f in fracs]
    for yy in range(top_y, bot_y):
        f = (yy - top_y) / max(1, bot_y - top_y)
        cx_ = ax + 1 + tx + (1 + hem_sway - tx) * f
        ix = int(round(cx_))
        # inner violet-black strip
        px(d, ix - 1, yy, CURSE_DARK)
        px(d, ix, yy, PURPLE_BLACK)
        px(d, ix + 1, yy, CURSE_DARK)
        # continuous gold edges, leaving clean room around the sigils
        if all(abs(yy - sy) > 1 for sy in sig_ys):
            px(d, ix - 2, yy, GOLD_MID)
            px(d, ix + 2, yy, GOLD_MID)
            if yy % 5 == 0:
                px(d, ix + 2, yy, GOLD_BRIGHT)
                px(d, ix - 2, yy, BRONZE_MID)
    # golden cathedral cross-sigils down the stole
    for f, sy in zip(fracs, sig_ys):
        cx_ = ax + 1 + tx + (1 + hem_sway - tx) * f
        ix = int(round(cx_))
        px(d, ix, sy, GOLD_BRIGHT)
        px(d, ix - 1, sy, GOLD_MID)
        px(d, ix + 1, sy, GOLD_MID)
        px(d, ix, sy - 1, GOLD_MID)
        px(d, ix, sy + 1, GOLD_MID)

    # ---- Hem gold trim (dotted along the ragged hem) ----
    for k, (tx_, ty_) in enumerate((
        (ax + 8 + hem_sway, 39), (ax + 6 + hem_sway, 39), (ax + 4 + hem_sway, 40),
        (ax + 1 + hem_sway, 39), (ax - 2 + hem_sway, 40), (ax - 5 + hem_sway, 39),
        (ax - 7 + hem_sway, 39),
    )):
        px(d, tx_, ty_, GOLD_BRIGHT if k in (1, 4) else GOLD_MID)

    # ---- Golden waist cincture & tassel ----
    wy = 28 + ty
    d.line([ip(ax - 5 + tx, wy), ip(ax + 5 + tx, wy)], fill=OUTLINE, width=3)
    d.line([ip(ax - 5 + tx, wy), ip(ax + 5 + tx, wy)], fill=GOLD_MID, width=1)
    for gx_ in (ax - 4, ax + 2, ax + 5):
        px(d, gx_ + tx, wy, GOLD_BRIGHT)
    rect(d, ax - 5 + tx, wy - 1, ax - 4 + tx, wy + 1, GOLD_BRIGHT, outline=OUTLINE)
    # hanging tassel cord
    d.line([ip(ax - 5 + tx, wy + 1), ip(ax - 6 + tx, wy + 5)], fill=GOLD_MID)
    px(d, ax - 6 + tx, wy + 5, CURSE_MID)
    px(d, ax - 6 + tx, wy + 6, CURSE_BRIGHT)

    # ---- Staff geometry (computed up front for arms/hands) ----
    has_staff = p.get("staff", True)
    staff_hand = p.get("staff_hand", (ax + 8, 23 + ty))
    staff_angle = p.get("staff_angle", -93)
    orb_dist = p.get("orb_dist", 15.0)
    butt_dist = p.get("butt_dist", 18.0)
    sux, suy = vec(staff_angle)
    spx, spy = -suy, sux
    lower_grip = (staff_hand[0] - sux * 5.0, staff_hand[1] - suy * 5.0)
    two_hands = p.get("two_hands", False) and has_staff

    # ---- Left sleeve (hanging bell sleeve or second casting arm) ----
    shoulder_l = (ax - 5 + tx, 20 + ty)
    if two_hands:
        elbow_l = ((shoulder_l[0] + lower_grip[0]) * 0.5 - 0.5,
                   (shoulder_l[1] + lower_grip[1]) * 0.5 + 2.6)
        thick_line(d, shoulder_l, elbow_l, 4, PURPLE_DEEP)
        thick_line(d, elbow_l, lower_grip, 3, PURPLE_DEEP)
        d.line([ip(shoulder_l[0], shoulder_l[1] - 1), ip(elbow_l[0], elbow_l[1] - 1)], fill=CURSE_DARK)
        # small hanging drape from elbow
        dr = [(elbow_l[0] - 2, elbow_l[1]), (elbow_l[0] + 1, elbow_l[1] + 1),
              (elbow_l[0] + 1, elbow_l[1] + 6), (elbow_l[0] - 1, elbow_l[1] + 4),
              (elbow_l[0] - 3, elbow_l[1] + 5)]
        poly(d, dr, PURPLE_DEEP, outline=OUTLINE)
        px(d, elbow_l[0], elbow_l[1] + 5, BRONZE_MID)
    else:
        hand_hang = (ax - 9 + tx + sleeve_sway, 30 + ty)
        elbow_l = (ax - 8 + tx, 25 + ty)
        thick_line(d, shoulder_l, elbow_l, 4, PURPLE_DEEP)
        thick_line(d, elbow_l, hand_hang, 4, PURPLE_DEEP)
        d.line([ip(shoulder_l[0], shoulder_l[1] - 1), ip(elbow_l[0], elbow_l[1] - 1)], fill=CURSE_DARK)
        # wide ragged bell cuff
        cuff = [(hand_hang[0] - 3, hand_hang[1] - 1), (hand_hang[0] + 2, hand_hang[1] - 1),
                (hand_hang[0] + 3, hand_hang[1] + 3), (hand_hang[0] + 1, hand_hang[1] + 2),
                (hand_hang[0], hand_hang[1] + 4), (hand_hang[0] - 2, hand_hang[1] + 2),
                (hand_hang[0] - 4, hand_hang[1] + 3)]
        poly(d, cuff, PURPLE_DEEP, outline=OUTLINE)
        d.line([ip(hand_hang[0] - 3, hand_hang[1] + 2), ip(hand_hang[0] + 2, hand_hang[1] + 2)],
               fill=GOLD_MID)
        px(d, hand_hang[0] + 1, hand_hang[1] + 2, GOLD_BRIGHT)
        px(d, hand_hang[0] - 1, hand_hang[1] + 1, CURSE_DARK)

    # ---- Hooded head ----
    hx = ax + 1 + tx + head_dx
    hy = 5 + ty + head_dy
    eye_x, eye_y = acolyte_hood(d, hx, hy, hood_sway)

    # ---- Right sleeve reaching to the staff hand ----
    shoulder_r = (ax + 5 + tx, 20 + ty)
    elbow_r = ((shoulder_r[0] + staff_hand[0]) * 0.5 + 1.0,
               (shoulder_r[1] + staff_hand[1]) * 0.5 + 2.2)
    thick_line(d, shoulder_r, elbow_r, 4, PURPLE_DEEP)
    thick_line(d, elbow_r, staff_hand, 3, PURPLE_DEEP)
    d.line([ip(shoulder_r[0] + 1, shoulder_r[1] - 1), ip(elbow_r[0], elbow_r[1] - 1)], fill=CURSE_DARK)
    # hanging wide sleeve drape beneath the elbow
    drp = 6 if not kneel else 4
    dr_pts = [(elbow_r[0] - 2, elbow_r[1] + 1), (elbow_r[0] + 2, elbow_r[1] + 1),
              (elbow_r[0] + 2, elbow_r[1] + drp), (elbow_r[0], elbow_r[1] + drp - 2),
              (elbow_r[0] - 2, elbow_r[1] + drp + 1), (elbow_r[0] - 3, elbow_r[1] + drp - 3)]
    poly(d, dr_pts, PURPLE_DEEP, outline=OUTLINE)
    px(d, elbow_r[0] - 1, elbow_r[1] + drp - 1, BRONZE_MID)
    px(d, elbow_r[0] + 1, elbow_r[1] + 2, CURSE_DARK)

    # ---- Fallen staff (used in collapse frames) ----
    if p.get("ground_staff") is not None:
        gs = p["ground_staff"]
        draw_ritual_staff(d, (gs["hand"][0], gs["hand"][1]), gs["angle"],
                          orb_dist=gs.get("orb_dist", 11.0), butt_dist=gs.get("butt_dist", 13.0))

    # ---- Staff & gripping hands ----
    orb_x = orb_y = 0.0
    if has_staff:
        orb_x, orb_y = draw_ritual_staff(d, staff_hand, staff_angle,
                                          orb_dist=orb_dist, butt_dist=butt_dist)
        # gold wrist cuffs
        for (hx_, hy_), src_pt in ((staff_hand, elbow_r), (lower_grip, elbow_l)):
            if (hx_, hy_) == staff_hand or two_hands:
                dx_, dy_ = src_pt[0] - hx_, src_pt[1] - hy_
                dl = math.hypot(dx_, dy_) or 1.0
                ux_, uy_ = dx_ / dl, dy_ / dl
                c = (hx_ + ux_ * 2.6, hy_ + uy_ * 2.6)
                cpx, cpy = -uy_, ux_
                c1 = (c[0] + cpx * 2.2, c[1] + cpy * 2.2)
                c2 = (c[0] - cpx * 2.2, c[1] - cpy * 2.2)
                d.line([ip(*c1), ip(*c2)], fill=OUTLINE, width=3)
                d.line([ip(*c1), ip(*c2)], fill=GOLD_MID, width=1)
                px(d, c[0], c[1], GOLD_BRIGHT)
        # hands gripping the staff
        for hx_, hy_ in ((staff_hand,) if not two_hands else (staff_hand, lower_grip)):
            rect(d, hx_ - 1, hy_ - 1, hx_ + 1, hy_ + 1, PURPLE_BLACK, outline=OUTLINE)
            px(d, hx_, hy_ - 1, PURPLE_MID)
            px(d, hx_ - 1, hy_, GOLD_MID)

    return {
        "eye": (eye_x, eye_y),
        "orb": (orb_x, orb_y),
        "staff_hand": staff_hand,
        "staff_angle": staff_angle,
        "has_staff": has_staff,
    }


def draw_orb_magic(cell: Image.Image, ox: float, oy: float, power: float,
                   ring_phase: int = 0, charge: bool = False) -> None:
    if power <= 0:
        return
    r = 3.6 + 2.4 * power
    draw_glow(cell, ox, oy, r, CURSE_BRIGHT, min(235, int(110 + 38 * power)))
    if power >= 1.4:
        draw_glow(cell, ox, oy, 1.8 + 0.8 * power, (232, 212, 255), min(220, int(90 + 28 * power)))
    # orbiting violet motes
    for i in range(3):
        ang = rad(-140 + i * 120 + ring_phase * 34)
        rr = 4.4 + 0.9 * power
        mx, my = ox + math.cos(ang) * rr, oy + math.sin(ang) * rr * 0.85
        if 1 <= mx <= cell.width - 2 and 1 <= my <= cell.height - 2:
            px(ImageDraw.Draw(cell), mx, my, CURSE_BRIGHT if i == 0 else FOG_PALE)
    if charge:
        fx = Image.new("RGBA", cell.size, (0, 0, 0, 0))
        d = ImageDraw.Draw(fx)
        rings = []
        if power >= 1.9:
            rings.append((6, 200))
        if power >= 2.5:
            rings.append((8, 165))
        if power >= 3.0:
            rings.append((10, 135))
        for rr, a in rings:
            d.ellipse((ox - rr, oy - rr, ox + rr, oy + rr), outline=(188, 126, 255, a), width=1)
        # radial charge ticks / runes on the outer ring
        if rings:
            rr = rings[-1][0]
            for i in range(8):
                ang = rad(i * 45 + ring_phase * 12)
                p1 = (ox + math.cos(ang) * (rr - 1.5), oy + math.sin(ang) * (rr - 1.5))
                p2 = (ox + math.cos(ang) * (rr + 1.6), oy + math.sin(ang) * (rr + 1.6))
                d.line([ip(*p1), ip(*p2)], fill=(232, 214, 255, 210))
        cell.alpha_composite(fx)
    if power >= 3.0:
        draw_star(cell, ox, oy, 3, core=(255, 250, 255), arm_col=CURSE_BRIGHT,
                  diag_col=(216, 186, 255, 255),
                  glow_col=CURSE_BRIGHT, glow_r=9.0, glow_a=170)


def draw_energy_pulse(cell: Image.Image, ox: float, oy: float, strength: float = 1.0) -> None:
    """Unleashed dark-energy pulse: violet core glow, ragged wave and shock crescents."""
    draw_glow(cell, ox, oy, 11.0 * strength, CURSE_BRIGHT, 215)
    draw_glow(cell, ox, oy, 6.0 * strength, (226, 204, 255), 190)
    fx = Image.new("RGBA", cell.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(fx)
    max_h = 7.0 * strength
    start_x = int(round(ox)) + 1
    end_x = min(cell.width - 1, 47)
    span = max(1, end_x - start_x)
    for x in range(start_x, end_x + 1):
        prog = (x - start_x) / span
        h = max(1, int(round(max_h * (0.5 + 0.5 * math.sin(min(1.0, prog * 1.25) * math.pi / 2)))))
        cy = int(round(oy + math.sin(prog * 5.2 + 0.4) * 1.6))
        # ragged outer aura
        for yy in range(cy - h, cy + h + 1):
            if 0 <= yy < cell.height:
                edge = abs(yy - cy) / max(1, h)
                if edge > 0.72 and (x + yy) % 2 == 0:
                    continue
                d.point((x, yy), fill=(78, 40, 126, 185))
        h2 = max(1, int(round(h * 0.62)))
        for yy in range(cy - h2, cy + h2 + 1):
            if 0 <= yy < cell.height:
                d.point((x, yy), fill=(188, 126, 255, 220))
        if h2 >= 2:
            for yy in range(cy - 1, cy + 2):
                if 0 <= yy < cell.height:
                    d.point((x, yy), fill=(244, 232, 255, 255))
        elif x % 3 != 0:
            d.point((x, cy), fill=(244, 232, 255, 240))
    # forked outer tendrils
    fx2 = min(cell.width - 1, int(round(ox)) + 10)
    d.line([(start_x + 2, int(round(oy)) - 6), (fx2, int(round(oy)) - 9)], fill=(188, 126, 255, 200))
    d.line([(start_x + 2, int(round(oy)) + 6), (fx2 - 1, int(round(oy)) + 10)], fill=(188, 126, 255, 200))
    cell.alpha_composite(fx)
    # shock crescents built on palette.draw_arc_smear
    draw_arc_smear(cell, ox, oy, 5.5, 12.5, -72, 72,
                   (222, 180, 255, 240), (78, 40, 126, 185))
    draw_arc_smear(cell, ox, oy, 7.5, 11.5, -38, 42,
                   (248, 238, 255, 250), (188, 126, 255, 210))
    draw_motes(cell, [(ox - 3, oy - 4), (ox - 5, oy + 3), (ox + 4, oy - 7), (ox + 6, oy + 7)],
               color=(216, 186, 255))


def acolyte_effects(cell: Image.Image, meta: dict, p: dict) -> None:
    ex, ey = meta["eye"]
    eye_power = p.get("eye", 1.0)
    if eye_power > 0:
        draw_glow(cell, ex, ey, 2.2 + 1.4 * eye_power, CURSE_BRIGHT, min(215, int(55 + 60 * eye_power)))
        if eye_power >= 1.6:
            draw_glow(cell, ex + 1, ey, 2.4, (232, 212, 255), 150)
    if meta.get("has_staff"):
        ox, oy = meta["orb"]
        orb_power = p.get("orb_power", 1.0)
        draw_orb_magic(cell, ox, oy, orb_power, ring_phase=p.get("ring_phase", 0),
                       charge=p.get("charge", False))
        if p.get("pulse") == "release":
            draw_energy_pulse(cell, ox, oy, strength=1.0)
        elif p.get("pulse") == "surge":
            draw_energy_pulse(cell, ox, oy, strength=0.82)
            draw_arc_smear(cell, ox - 2, oy, 10.5, 16.5, -68, 68,
                           (188, 126, 255, 195), (56, 28, 92, 140))
    sparks = p.get("sparks")
    if sparks:
        draw_motes(cell, sparks, color=(216, 186, 255), glow=True)
    hit = p.get("hit", 0)
    if hit:
        draw_star(cell, 31, 22, 2, core=STEEL_WHITE, arm_col=CRIMSON_HIGH, diag_col=CURSE_BRIGHT,
                  glow_col=CRIMSON_HIGH, glow_r=5.5 * hit, glow_a=150)
    stars = p.get("stars_frame")
    if stars is not None:
        scx, scy = p.get("stars_center", (26 + p.get("udx", 0), 10))
        draw_vulnerability_stars(cell, scx, scy, stars)
    dust = p.get("dust")
    if dust:
        draw_dust(cell, dust)
    motes = p.get("motes")
    if motes:
        draw_motes(cell, motes, color=p.get("mote_color", (188, 126, 255)))
    if p.get("motes_glow"):
        for m in p["motes_glow"]:
            draw_glow(cell, m[0], m[1], m[2] if len(m) > 2 else 2.5, CURSE_BRIGHT, 150)
            d = ImageDraw.Draw(cell)
            d.point((int(round(m[0])), int(round(m[1]))), fill=(232, 214, 255))


def build_acolyte() -> Image.Image:
    size = (48, 48)
    sheet = new_sheet(48, 48, COLS, ROWS)
    ax, ay = 24, 42

    def shadow(rx=10, ry=2):
        return (ax, ay + 1, rx, ry)

    # ---- Row 0: Idle (4) ----
    for i in range(4):
        breath = [0, 1, 1, 0][i]
        p = {
            "udx": 0,
            "udy": breath,
            "hood_sway": [-1, 0, 1, 0][i],
            "hem_sway": [0, 1, 0, -1][i],
            "sleeve_sway": [0, 1, 0, -1][i],
            "staff_hand": (34, 23 + breath),
            "staff_angle": -90 + [0, -1, -2, -1][i],
            "orb_dist": 15.0, "butt_dist": 18.0,
            "orb_power": [1.0, 1.3, 1.55, 1.2][i],
            "ring_phase": i,
            "eye": [1.0, 1.05, 0.95, 1.0][i],
        }
        cell = make_frame(size, acolyte_body, p, shadow(), acolyte_effects)
        paste_cell(sheet, cell, i, 0)

    # ---- Row 1: Walk (6) ----
    for i in range(6):
        ph = 2 * math.pi * i / 6
        s = math.sin(ph)
        bob = -1 if i in (1, 4) else 0
        p = {
            "udx": int(round(s * 1.0)),
            "udy": bob,
            "hood_sway": int(round(1.6 * math.sin(ph + 0.5))),
            "hem_sway": int(round(2.6 * math.sin(ph + 0.8))),
            "sleeve_sway": int(round(2.0 * math.sin(ph + 0.8))),
            "staff_hand": (34 + int(round(s * 0.7)), 23 + bob + (1 if i in (2, 5) else 0)),
            "staff_angle": -90 + 3.5 * s,
            "orb_dist": 15.0, "butt_dist": 17.5,
            "orb_power": [1.05, 1.25, 1.1, 1.05, 1.25, 1.1][i],
            "ring_phase": i,
            "eye": 1.0,
            "motes": [(18 + i * 2, 34 - (i % 2))] if i in (1, 3, 5) else None,
        }
        cell = make_frame(size, acolyte_body, p, shadow(), acolyte_effects)
        paste_cell(sheet, cell, i, 1)

    # ---- Row 2: Attack (7) ----
    attack_poses = [
        # f0 windup 1: both hands raise staff, orb kindles
        dict(udx=-1, udy=0, two_hands=True, staff_hand=(30, 22), staff_angle=-98,
             orb_dist=12.0, butt_dist=18.0, orb_power=1.7, charge=True, ring_phase=0,
             hem_sway=-1, hood_sway=-1, eye=1.35,
             sparks=[(22, 14), (26, 16), (34, 13)]),
        # f1 windup 2: staff raised higher, expanding charge glow
        dict(udx=-1, udy=0, two_hands=True, staff_hand=(31, 21), staff_angle=-104,
             orb_dist=12.0, butt_dist=18.0, orb_power=2.45, charge=True, ring_phase=1,
             hem_sway=-1, hood_sway=-1, eye=1.75,
             sparks=[(19, 11), (24, 7), (31, 11), (21, 17), (33, 14)]),
        # f2 windup 3: max purple charge glow, rings + bright star on orb
        dict(udx=-2, udy=1, two_hands=True, staff_hand=(30, 22), staff_angle=-108,
             orb_dist=12.0, butt_dist=18.0, orb_power=3.35, charge=True, ring_phase=2,
             hem_sway=-2, hood_sway=-2, eye=2.4, head_dy=-1,
             sparks=[(15, 12), (18, 6), (28, 3), (34, 10), (17, 18), (25, 18), (32, 15), (22, 4)]),
        # f3 active 1: thrust staff forward, unleash dark energy pulse
        dict(udx=2, udy=1, two_hands=True, staff_hand=(28, 22), staff_angle=-28,
             orb_dist=12.0, butt_dist=17.0, orb_power=3.0, pulse="release",
             hem_sway=-2, hood_sway=1, eye=1.5, head_dy=0,
             dust=[(16, 40, 3, 1.5, 100), (40, 41, 2, 1.2, 80)]),
        # f4 active 2: energy wave widens, robes flare
        dict(udx=2, udy=1, two_hands=True, staff_hand=(28, 23), staff_angle=-24,
             orb_dist=12.0, butt_dist=17.0, orb_power=2.1, pulse="surge",
             hem_sway=-1, hood_sway=1, eye=1.2, head_dy=0,
             sparks=[(17, 28), (44, 10), (45, 26), (24, 34)],
             dust=[(15, 40, 3, 1.5, 80), (41, 41, 2, 1.2, 65)]),
        # f5 recovery 1: staff lowers, lingering wisps
        dict(udx=0, udy=1, staff_hand=(33, 23), staff_angle=-78,
             orb_dist=15.0, butt_dist=18.0, orb_power=1.45,
             hem_sway=1, hood_sway=0, eye=1.0,
             motes=[(40, 16), (43, 19), (41, 22), (44, 14)],
             motes_glow=[(41, 18, 2.2)]),
        # f6 recovery 2: settling back to idle
        dict(udx=0, udy=0, staff_hand=(34, 23), staff_angle=-90,
             orb_dist=15.0, butt_dist=18.0, orb_power=1.1,
             hem_sway=0, hood_sway=1, eye=1.0,
             motes=[(39, 20), (40, 14)]),
    ]
    for i, ap in enumerate(attack_poses):
        cell = make_frame(size, acolyte_body, ap, shadow(), acolyte_effects)
        paste_cell(sheet, cell, i, 2)

    # ---- Row 3: Hurt (3) ----
    hurt_poses = [
        dict(udx=-2, udy=0, head_dx=-1, head_dy=-1, hood_sway=2, hem_sway=-2,
             sleeve_sway=2, staff_hand=(32, 21), staff_angle=-108,
             orb_dist=15.0, butt_dist=18.0, orb_power=1.6, ring_phase=1,
             eye=1.4, hit=1.2, sparks=[(34, 17), (35, 20)]),
        dict(udx=-4, udy=1, head_dx=-2, head_dy=0, hood_sway=3, hem_sway=-3,
             sleeve_sway=3, staff_hand=(30, 22), staff_angle=-118,
             orb_dist=15.0, butt_dist=18.0, orb_power=1.25, ring_phase=2,
             eye=1.1, dust=[(12, 41, 3, 1.5, 90)], motes=[(20, 16), (17, 20)]),
        dict(udx=-1, udy=0, head_dx=0, head_dy=0, hood_sway=1, hem_sway=-1,
             sleeve_sway=1, staff_hand=(33, 23), staff_angle=-94,
             orb_dist=15.0, butt_dist=18.0, orb_power=1.0,
             eye=1.0),
    ]
    for i, hp in enumerate(hurt_poses):
        cell = make_frame(size, acolyte_body, hp, shadow(), acolyte_effects)
        paste_cell(sheet, cell, i, 3)

    # ---- Row 4: Stagger (4) ----
    for i in range(4):
        sway = [-1, 0, 1, 0][i]
        p = {
            "udx": sway,
            "udy": 7,
            "kneel": True,
            "head_dx": [0, 1, 0, -1][i],
            "head_dy": [2, 1, 2, 1][i],
            "hood_sway": [1, 0, -1, 0][i],
            "hem_sway": [1, 0, -1, 0][i],
            "sleeve_sway": 1,
            "staff_hand": (33 + sway, 28 + [0, 0, 1, 0][i]),
            "staff_angle": -88 + [0, 2, -1, 1][i],
            "orb_dist": 12.0, "butt_dist": 13.0,
            "orb_power": 0.55,
            "eye": 0.55,
            "stars_frame": i,
            "stars_center": (25 + sway, 10),
        }
        cell = make_frame(size, acolyte_body, p, shadow(11, 2), acolyte_effects)
        paste_cell(sheet, cell, i, 4)

    # ---- Row 5: Death (6) ----
    for i in range(6):
        if i == 0:
            p = dict(udx=-2, udy=2, head_dx=-1, head_dy=-1, hood_sway=2, hem_sway=-2,
                     sleeve_sway=2, staff_hand=(29, 22), staff_angle=-112,
                     orb_dist=15.0, butt_dist=18.0, orb_power=1.8, ring_phase=1,
                     eye=0.8, hit=1.3, sparks=[(33, 17), (35, 20)])
            cell = make_frame(size, acolyte_body, p, shadow(), acolyte_effects)
        elif i == 1:
            p = dict(udx=1, udy=6, kneel=True, head_dy=2, hood_sway=1, hem_sway=1,
                     staff_hand=(29, 27), staff_angle=-116,
                     orb_dist=14.0, butt_dist=13.0, orb_power=0.95,
                     eye=0.55, dust=[(14, 40, 3, 1.5, 100)],
                     motes=[(18, 20), (21, 17)])
            cell = make_frame(size, acolyte_body, p, shadow(11, 2), acolyte_effects)
        elif i == 2:
            p = dict(udx=2, udy=8, kneel=True, head_dx=2, head_dy=4, hood_sway=-1,
                     hem_sway=2, staff=False, staff_hand=(34, 33), staff_angle=-60,
                     ground_staff=dict(hand=(26, 39), angle=-6, orb_dist=11.0, butt_dist=13.0),
                     orb_power=0.0, eye=0.35,
                     dust=[(13, 40, 4, 2, 110), (37, 41, 3, 1.5, 90)],
                     motes=[(24, 25), (28, 27), (32, 24), (21, 30)],
                     motes_glow=[(27, 26, 2.0)])
            cell = make_frame(size, acolyte_body, p, shadow(12, 2), acolyte_effects)
            # dim orb on the fallen staff
            draw_orb_magic(cell, 37.5, 37.8, 0.45, ring_phase=1)
        else:
            cell = acolyte_death_remains(size, i - 3)
        paste_cell(sheet, cell, i, 5)

    return sheet


def acolyte_death_remains(size: tuple[int, int], stage: int) -> Image.Image:
    """Collapsed empty vestments, fallen ritual staff and dying curse orb (stages 0..2)."""
    cell = Image.new("RGBA", size, (0, 0, 0, 0))
    draw_shadow(cell, 24, 43, 13, 2)
    body = Image.new("RGBA", size, (0, 0, 0, 0))
    d = ImageDraw.Draw(body)

    top = [30, 33, 35][stage]
    # ---- Collapsed purple vestments heap ----
    mound = [(10, 41), (11, 37), (14, top + 2), (19, top), (24, top - 1), (29, top + 1),
             (33, top + 4), (37, 38), (38, 41)]
    poly(d, mound, PURPLE_DEEP, outline=OUTLINE)
    # deep folds and highlights
    d.line([ip(15, top + 4), ip(13, 40)], fill=PURPLE_BLACK, width=2)
    d.line([ip(20, top + 2), ip(20, 40)], fill=PURPLE_BLACK)
    d.line([ip(25, top + 1), ip(27, 39)], fill=PURPLE_BLACK)
    d.line([ip(17, top + 2), ip(23, top)], fill=CURSE_DARK)
    d.line([ip(29, top + 3), ip(34, 38)], fill=CURSE_DARK)
    px(d, 26, top + 5, PURPLE_MID)
    px(d, 18, top + 6, CURSE_DARK)
    px(d, 31, top + 8, PURPLE_BLACK)
    # collapsed hood on the right with empty dark face
    hx, hy = 33, top + 5
    hood = [(hx - 4, hy + 5), (hx - 2, hy + 1), (hx + 2, hy), (hx + 5, hy + 3),
            (hx + 5, hy + 6), (hx + 2, hy + 8), (hx - 3, hy + 7)]
    poly(d, hood, PURPLE_DEEP, outline=OUTLINE)
    d.line([ip(hx - 3, hy + 5), ip(hx, hy + 7)], fill=PURPLE_BLACK)
    d.line([ip(hx - 1, hy + 2), ip(hx + 3, hy + 2)], fill=GOLD_MID)
    px(d, hx + 1, hy + 2, GOLD_BRIGHT)
    px(d, hx + 3, hy + 4, GOLD_MID)
    # empty face opening
    face = [(hx, hy + 3), (hx + 4, hy + 3), (hx + 4, hy + 6), (hx + 1, hy + 7)]
    poly(d, face, VOID_DARK, outline=OUTLINE)
    if stage == 0:
        px(d, hx + 2, hy + 4, CURSE_BRIGHT)
        px(d, hx + 3, hy + 5, CURSE_MID)
    elif stage == 1:
        px(d, hx + 2, hy + 5, CURSE_MID)
    else:
        px(d, hx + 3, hy + 5, CURSE_DARK)

    # ---- Golden stole / hem trim flung across the heap ----
    trim = [(11, 38), (15, 36), (19, 38), (24, 37), (28, 38), (32, 37)]
    d.line([ip(*q) for q in trim], fill=GOLD_MID, width=1)
    px(d, 16, 36, GOLD_BRIGHT)
    px(d, 25, 37, GOLD_BRIGHT)
    px(d, 30, 38, BRONZE_MID)
    # gold sigil fragment
    px(d, 21, 38, GOLD_BRIGHT)
    px(d, 22, 38, GOLD_MID)

    # ---- Fallen ritual staff in foreground ----
    draw_ritual_staff(d, (26, 39 + (1 if stage >= 1 else 0)), -6 + stage,
                      orb_dist=11.0, butt_dist=13.0)

    cell.alpha_composite(add_outline(body))

    # ---- Effects: curse glow, wisps, dust, embers ----
    orb_pos = (37.6, 38.2)
    if stage == 0:
        draw_glow(cell, hx + 2, hy + 4, 3.0, CURSE_BRIGHT, 150)
        draw_dust(cell, [(16, 41, 4, 2, 100), (32, 41, 4, 2, 90), (41, 40, 2, 1.2, 70)])
        draw_orb_magic(cell, 37.5, 38.0, 0.75, ring_phase=1)
        draw_motes(cell, [(22, 27), (27, 24), (31, 26), (36, 29)], color=(216, 186, 255))
        draw_motes(cell, [(25, 29, 2)], color=(232, 214, 255))
    elif stage == 1:
        draw_dust(cell, [(15, 41, 4, 1.5, 60)])
        draw_orb_magic(cell, 37.6, 38.2, 0.4, ring_phase=2)
        draw_motes(cell, [(21, 30), (26, 27), (30, 25), (35, 28), (18, 33)], color=(188, 126, 255))
    else:
        draw_dust(cell, [(24, 41, 5, 1.2, 40)])
        draw_motes(cell, [(23, 30), (28, 27), (33, 29), (19, 34)], color=(88, 76, 102))
        draw_motes(cell, [(25, 25), (31, 22)], color=(188, 126, 255))
    return cell


# ===========================================================================
# 5. HALBERDIER (64x64 elite)
# ===========================================================================
def halberd_geom(hand, angle: float, butt_dist: float = 23.0, tip_len: float = 27.0) -> dict:
    ux, uy = vec(angle)
    px_, py_ = -uy, ux

    def at(s: float, w: float = 0.0):
        return hand[0] + ux * s + px_ * w, hand[1] + uy * s + py_ * w

    return {
        "u": (ux, uy), "p": (px_, py_), "at": at,
        "hand": hand, "angle": angle,
        "butt": at(-butt_dist, 0), "tip": at(tip_len, 0),
        "blade_glint": at(17.5, 10.2), "blade_edge": at(17.0, 11.8),
        "upper_grip": at(0, 0), "lower_grip": at(-7.0, 0),
        "blade_tip_low": at(9.5, 8.0), "blade_tip_top": at(24.5, 7.5),
    }


def draw_halberd(d: ImageDraw.ImageDraw, hand, angle: float,
                 butt_dist: float = 23.0, tip_len: float = 27.0) -> dict:
    """Huge cathedral halberd: iron-shod shaft, broad bearded axe blade, back hook, top spike."""
    g = halberd_geom(hand, angle, butt_dist, tip_len)
    at = g["at"]

    # ---- Shaft ----
    p_butt = at(-butt_dist, 0)
    p_top = at(17.0, 0)
    d.line([ip(*p_butt), ip(*p_top)], fill=OUTLINE, width=5)
    d.line([ip(*p_butt), ip(*p_top)], fill=WOOD_DARK, width=3)
    d.line([ip(*at(-butt_dist + 1.5, -0.9)), ip(*at(15.5, -0.9))], fill=WOOD_MID, width=1)
    # butt ferrule
    poly(d, [at(-butt_dist - 1.6, 0), at(-butt_dist + 3.0, -1.8), at(-butt_dist + 3.0, 1.8)],
         IRON_MID, outline=OUTLINE)
    px(d, *at(-butt_dist - 0.2, 0), fill=STEEL_BRIGHT)
    # iron / gold reinforcing bands along the shaft
    for s_, col in ((-butt_dist + 6.0, BRONZE_MID), (-butt_dist + 12.5, IRON_LIGHT),
                    (-8.5, BRONZE_MID), (8.0, GOLD_MID)):
        d.line([ip(*at(s_, -2.2)), ip(*at(s_, 2.2))], fill=OUTLINE, width=3)
        d.line([ip(*at(s_, -1.7)), ip(*at(s_, 1.7))], fill=col, width=1)
        px(d, *at(s_, -1.0), fill=STEEL_BRIGHT if col != GOLD_MID else GOLD_BRIGHT)

    # ---- Top spike ----
    spike_pts = [at(15.5, -1.5), at(15.5, 1.5), at(tip_len * 0.66, 2.4), at(tip_len, 0),
                 at(tip_len * 0.66, -2.4)]
    # reorder for a clean polygon around the axis
    spike_pts = [at(15.5, -1.5), at(tip_len * 0.66, -2.4), at(tip_len, 0),
                 at(tip_len * 0.66, 2.4), at(15.5, 1.5)]
    poly(d, spike_pts, IRON_LIGHT, outline=OUTLINE)
    d.line([ip(*at(16.5, 0.7)), ip(*at(tip_len - 1.2, 0))], fill=STEEL_WHITE)
    d.line([ip(*at(16.5, -1.0)), ip(*at(tip_len * 0.64, -1.3))], fill=IRON_MID)
    px(d, *at(tip_len - 0.6, 0), fill=STEEL_WHITE)

    # ---- Broad bearded axe blade (+w side) ----
    blade_local = [(21.5, 0.6), (24.0, 3.6), (24.5, 7.5), (21.5, 10.8), (17.0, 11.8),
                   (12.5, 10.6), (9.5, 8.0), (11.5, 5.0), (12.6, 1.5)]
    poly(d, [at(s, w) for s, w in blade_local], IRON_MID, outline=OUTLINE)
    # dark fluted inner panel
    inner_local = [(21.4, 2.1), (22.5, 4.3), (22.6, 7.2), (20.2, 9.5), (16.8, 10.4),
                   (13.2, 9.3), (12.2, 6.4), (13.5, 2.6)]
    poly(d, [at(s, w) for s, w in inner_local], IRON_DARK, outline=None)
    # fuller / engraved lines
    d.line([ip(*at(20.3, 3.2)), ip(*at(19.8, 6.0)), ip(*at(19.0, 8.0))], fill=IRON_LIGHT)
    d.line([ip(*at(16.4, 4.0)), ip(*at(15.8, 6.8)), ip(*at(15.2, 8.4))], fill=IRON_MID)
    # bright cutting edge (outer convex curve)
    edge_local = [(24.0, 4.0), (24.5, 7.5), (21.5, 10.8), (17.0, 11.8), (12.5, 10.6), (9.5, 8.0)]
    edge_pts = [ip(*at(s, w)) for s, w in edge_local]
    d.line(edge_pts, fill=STEEL_BRIGHT, width=2, joint="curve")
    d.line(edge_pts[1:-1], fill=STEEL_WHITE, width=1, joint="curve")
    px(d, *edge_pts[-1], fill=STEEL_WHITE)
    # gold cathedral inlay diamond on the blade
    for s_, w_, c_ in ((18.5, 5.0, GOLD_MID), (18.5, 4.0, GOLD_MID), (18.5, 6.0, GOLD_MID),
                       (17.5, 5.0, GOLD_MID), (19.5, 5.0, GOLD_MID), (18.5, 5.0, GOLD_BRIGHT)):
        px(d, *at(s_, w_), fill=c_)
    # blade rivets
    px(d, *at(22.0, 3.0), fill=IRON_LIGHT)
    px(d, *at(13.2, 3.2), fill=IRON_DARK)

    # ---- Back hook / fluke (-w side) ----
    hook_local = [(20.5, -0.8), (20.0, -4.5), (17.5, -7.2), (15.8, -5.2), (16.8, -2.6), (14.5, -0.8)]
    poly(d, [at(s, w) for s, w in hook_local], IRON_MID, outline=OUTLINE)
    d.line([ip(*at(20.0, -4.5)), ip(*at(17.5, -7.2))], fill=STEEL_BRIGHT)
    px(d, *at(16.6, -3.4), fill=IRON_LIGHT)
    px(d, *at(18.0, -3.0), fill=IRON_DARK)

    # ---- Socket plate & gold collars at the head ----
    sock_local = [(11.0, -1.8), (13.5, -2.5), (16.6, -1.8), (16.6, 1.8),
                  (13.5, 2.6), (11.0, 1.8)]
    poly(d, [at(s, w) for s, w in sock_local], BRONZE_MID, outline=OUTLINE)
    d.line([ip(*at(11.8, 0)), ip(*at(16.0, 0))], fill=GOLD_BRIGHT)
    for s_ in (10.8, 16.4):
        d.line([ip(*at(s_, -2.4)), ip(*at(s_, 2.4))], fill=OUTLINE, width=3)
        d.line([ip(*at(s_, -1.9)), ip(*at(s_, 1.9))], fill=GOLD_MID, width=1)
        px(d, *at(s_, -1.0), fill=GOLD_BRIGHT)
    return g


def draw_halberdier_helm(d: ImageDraw.ImageDraw, hx: int, hy: int, eyes: bool = True,
                         eye_boost: bool = False) -> tuple[int, int]:
    """Horned sallet helm with dark fluted steel, gold brow trim and glowing slit eyes."""
    # ---- Sweeping bone horns ----
    for sign in (-1, 1):
        p0 = (hx + 5 * sign, hy + 3)
        p1 = (hx + 8 * sign, hy + 1)
        p2 = (hx + 9 * sign, hy - 2)
        p3 = (hx + 9 * sign, hy - 5)
        thick_line(d, p0, p1, 3, BONE_MID, caps=True)
        thick_line(d, p1, p2, 2, BONE_MID, caps=True)
        thick_line(d, p2, p3, 1, BONE_LIGHT, caps=True)
        # highlights & shading along each horn
        px(d, p1[0], p1[1] - 1, BONE_LIGHT)
        px(d, p2[0], p2[1] - 1, BONE_LIGHT)
        px(d, p1[0], p1[1] + 1, BONE_DARK)
        px(d, p2[0], p2[1] + 1, BONE_DARK)
        px(d, p3[0], p3[1], STEEL_WHITE)
        # bronze socket ring at the horn base
        ell(d, p0[0] - 2, p0[1] - 2, p0[0] + 2, p0[1] + 2, BRONZE_MID, outline=OUTLINE)
        px(d, p0[0], p0[1] - 1, GOLD_BRIGHT)
        px(d, p0[0], p0[1], GOLD_MID)

    # ---- Sallet tail at the back ----
    poly(d, [(hx - 4, hy + 6), (hx - 9, hy + 10), (hx - 7, hy + 12), (hx - 2, hy + 10)],
         IRON_DARK, outline=OUTLINE)
    d.line([ip(hx - 7, hy + 9), ip(hx - 4, hy + 8)], fill=IRON_MID)
    px(d, hx - 6, hy + 11, IRON_LIGHT)

    # ---- Dome ----
    dome = [(hx - 5, hy + 6), (hx - 4, hy + 2), (hx - 1, hy), (hx + 3, hy), (hx + 5, hy + 2),
            (hx + 6, hy + 6), (hx + 5, hy + 10), (hx - 5, hy + 10)]
    poly(d, dome, IRON_MID, outline=OUTLINE)
    # darker back of dome & fluting ridges
    rect(d, hx - 4, hy + 3, hx - 3, hy + 9, IRON_DARK)
    px(d, hx - 4, hy + 2, IRON_MID)
    d.line([ip(hx - 1, hy + 1), ip(hx - 1, hy + 9)], fill=IRON_DARK)
    d.line([ip(hx + 2, hy + 1), ip(hx + 2, hy + 8)], fill=IRON_LIGHT)
    px(d, hx + 2, hy + 1, STEEL_BRIGHT)
    px(d, hx + 3, hy + 2, STEEL_BRIGHT)
    px(d, hx, hy + 1, IRON_LIGHT)
    # gold brow band & forehead jewel
    d.line([ip(hx - 4, hy + 5), ip(hx + 4, hy + 5)], fill=GOLD_MID)
    px(d, hx - 2, hy + 5, GOLD_BRIGHT)
    px(d, hx + 2, hy + 5, GOLD_BRIGHT)
    px(d, hx, hy + 4, GOLD_BRIGHT)
    px(d, hx, hy + 3, GOLD_MID)
    px(d, hx - 5, hy + 6, RUST_MID)

    # ---- Protruding visor ----
    visor = [(hx + 1, hy + 5), (hx + 9, hy + 6), (hx + 9, hy + 10), (hx + 7, hy + 12),
             (hx + 2, hy + 11)]
    poly(d, visor, IRON_DARK, outline=OUTLINE)
    d.line([ip(hx + 2, hy + 6), ip(hx + 8, hy + 7)], fill=IRON_LIGHT)
    d.line([ip(hx + 2, hy + 7), ip(hx + 3, hy + 10)], fill=IRON_MID)
    # visor slit
    rect(d, hx + 4, hy + 7, hx + 8, hy + 8, VOID_DARK)
    rect(d, hx + 4, hy + 8, hx + 8, hy + 8, VOID_DARK)
    if eyes:
        rect(d, hx + 5, hy + 8, hx + 5, hy + 8, EMBER_BRIGHT)
        rect(d, hx + 7, hy + 8, hx + 7, hy + 8, EMBER_BRIGHT)
        px(d, hx + 5, hy + 8, EMBER_CORE)
        if eye_boost:
            px(d, hx + 7, hy + 7, EMBER_BRIGHT)
    else:
        px(d, hx + 5, hy + 8, STONE_DEEP)
        px(d, hx + 7, hy + 8, STONE_DEEP)
    # vents & visor edge
    px(d, hx + 5, hy + 10, OUTLINE)
    px(d, hx + 7, hy + 10, OUTLINE)
    d.line([ip(hx + 8, hy + 9), ip(hx + 7, hy + 11)], fill=GOLD_MID)
    # cheek/chin bevor
    bevor = [(hx - 4, hy + 10), (hx + 3, hy + 11), (hx + 6, hy + 12), (hx + 4, hy + 14),
             (hx - 4, hy + 14)]
    poly(d, bevor, IRON_MID, outline=OUTLINE)
    d.line([ip(hx - 2, hy + 11), ip(hx - 2, hy + 13)], fill=IRON_DARK)
    d.line([ip(hx + 1, hy + 12), ip(hx + 1, hy + 13)], fill=IRON_LIGHT)
    px(d, hx - 3, hy + 14, GOLD_MID)
    px(d, hx, hy + 14, GOLD_BRIGHT)
    px(d, hx + 2, hy + 14, GOLD_MID)
    return hx + 6, hy + 8


def halberdier_body(d: ImageDraw.ImageDraw, p: dict) -> dict:
    ax, ay = 32, 56
    udx = p.get("udx", 0)
    udy = p.get("udy", 0)
    head_dx = p.get("head_dx", 0)
    head_dy = p.get("head_dy", 0)
    cs = p.get("cloak_sway", 0)
    ts = p.get("tabard_sway", 0)
    kneel = p.get("kneel", False)
    eye_boost = p.get("eye", 1.0) >= 1.8

    # ---- Tattered dark cloak behind the left side ----
    cloak = [
        (26 + udx, 21 + udy), (20 + udx + cs // 2, 25 + udy), (17 + udx + cs, 34 + udy),
        (15 + udx + cs, 45 + udy // 2), (19 + udx + cs, 42 + udy // 2),
        (21 + udx + cs, 46 + udy // 2), (25 + udx + cs // 2, 40 + udy),
        (28 + udx, 32 + udy),
    ]
    if kneel:
        cloak = [
            (25 + udx, 32), (19 + udx + cs // 2, 38), (12 + udx + cs, 50),
            (9 + udx + cs, 54), (15 + udx + cs, 53), (18 + udx + cs, 55),
            (23 + udx + cs, 51), (27 + udx, 46),
        ]
    poly(d, cloak, CLOTH_DARK, outline=OUTLINE)
    d.line([ip(21 + udx + cs // 2, 29 + udy), ip(18 + udx + cs, 40 + udy)], fill=CLOTH_MID)
    d.line([ip(24 + udx, 26 + udy), ip(21 + udx + cs, 37 + udy)], fill=CLOTH_MID)
    d.line([ip(24 + udx, 22 + udy), ip(20 + udx + cs // 2, 27 + udy)], fill=CLOTH_LIGHT)
    px(d, 18 + udx + cs, 41 + udy, CLOTH_MID)

    # ---- Legs: cuisses, poleyns, greaves and sabatons ----
    def leg(hip, ankle, dark: bool, bend: float = 1.6):
        hx_, hy_ = hip
        tx_, ty_ = ankle
        kx = (hx_ + tx_) * 0.5 + bend
        ky = (hy_ + ty_) * 0.5
        thigh_col = IRON_DARK if dark else IRON_MID
        greave_col = IRON_DARK if dark else IRON_MID
        thick_line(d, hip, (kx, ky), 4, thigh_col)
        thick_line(d, (kx, ky), ankle, 4, greave_col)
        # fluting ridges along thigh and greave
        ridge = IRON_LIGHT if not dark else IRON_MID
        d.line([ip(hx_ + 1, hy_ + 1), ip(kx + 1, ky - 1)], fill=ridge)
        d.line([ip(kx + 1, ky + 1), ip(tx_ + 1, ty_ - 2)], fill=ridge)
        px(d, kx + 2, ky, STEEL_BRIGHT if not dark else IRON_LIGHT)
        # poleyn (knee cop)
        ell(d, kx - 3, ky - 3, kx + 3, ky + 3, IRON_MID if not dark else IRON_DARK, outline=OUTLINE)
        ell(d, kx - 2, ky - 2, kx + 1, ky + 1, IRON_LIGHT if not dark else IRON_MID, outline=None)
        px(d, kx, ky, STEEL_BRIGHT if not dark else IRON_LIGHT)
        # sabaton
        bx, by = int(round(tx_)), int(round(ty_))
        bot = by + 4
        sab = [(bx - 3, bot - 5), (bx + 2, bot - 5), (bx + 6, bot - 2), (bx + 7, bot),
               (bx - 4, bot), (bx - 5, bot - 2)]
        poly(d, sab, IRON_MID if not dark else IRON_DARK, outline=OUTLINE)
        d.line([(bx, bot - 4), (bx + 5, bot - 2)], fill=IRON_LIGHT if not dark else IRON_MID)
        px(d, bx + 5, bot - 1, STEEL_BRIGHT if not dark else IRON_LIGHT)
        px(d, bx - 1, bot - 2, GOLD_MID if not dark else BRONZE_MID)
        px(d, bx + 2, bot - 1, IRON_DARK)
        d.line([(bx - 3, bot - 1), (bx + 6, bot - 1)], fill=IRON_DARK if not dark else BRONZE_DARK)

    fb = p.get("foot_back", (0.0, 0.0))
    ff = p.get("foot_front", (0.0, 0.0))
    if kneel:
        hip_y = 38 + udy
        # back leg folded, knee on ground
        hb = (30 + udx, hip_y)
        kb = (23 + udx, 54)
        ab = (16 + udx, 54)
        thick_line(d, hb, kb, 4, IRON_DARK)
        thick_line(d, kb, ab, 4, IRON_DARK)
        d.line([ip(hb[0], hb[1] + 1), ip(kb[0] + 1, kb[1] - 1)], fill=IRON_MID)
        ell(d, kb[0] - 3, kb[1] - 3, kb[0] + 3, kb[1] + 2, IRON_DARK, outline=OUTLINE)
        px(d, kb[0], kb[1] - 1, IRON_MID)
        poly(d, [(ab[0] - 4, 51), (ab[0] + 3, 51), (ab[0] + 2, 55), (ab[0] - 5, 55)],
             IRON_DARK, outline=OUTLINE)
        px(d, ab[0] - 2, 53, IRON_MID)
        # front leg planted, knee raised
        hf = (35 + udx, hip_y)
        kf = (41 + udx, 45)
        af = (38 + udx, 51)
        thick_line(d, hf, kf, 4, IRON_MID)
        thick_line(d, kf, af, 4, IRON_MID)
        d.line([ip(hf[0] + 1, hf[1]), ip(kf[0], kf[1] - 2)], fill=IRON_LIGHT)
        d.line([ip(kf[0] + 1, kf[1] + 1), ip(af[0] + 1, af[1] - 2)], fill=IRON_LIGHT)
        ell(d, kf[0] - 3, kf[1] - 3, kf[0] + 3, kf[1] + 3, IRON_MID, outline=OUTLINE)
        ell(d, kf[0] - 2, kf[1] - 2, kf[0] + 1, kf[1] + 1, IRON_LIGHT, outline=None)
        px(d, kf[0] + 1, kf[1] - 1, STEEL_BRIGHT)
        bx, by = af
        bot = by + 4
        sab = [(bx - 3, bot - 5), (bx + 2, bot - 5), (bx + 6, bot - 2), (bx + 7, bot),
               (bx - 4, bot), (bx - 5, bot - 2)]
        poly(d, sab, IRON_MID, outline=OUTLINE)
        d.line([(bx, bot - 4), (bx + 5, bot - 2)], fill=IRON_LIGHT)
        px(d, bx + 5, bot - 1, STEEL_BRIGHT)
        px(d, bx - 1, bot - 2, GOLD_MID)
        d.line([(bx - 3, bot - 1), (bx + 6, bot - 1)], fill=BRONZE_DARK)
    else:
        hip_b = (29 + udx, 38 + udy)
        hip_f = (35 + udx, 38 + udy)
        ank_b = (29 + fb[0], 51 - fb[1])
        ank_f = (35 + ff[0], 51 - ff[1])
        leg(hip_b, ank_b, True, bend=1.6)
        leg(hip_f, ank_f, False, bend=1.2)

    # ---- Fauld / tassets (layered hip plates) ----
    ty = udy
    if kneel:
        # splayed tassets resting on thighs
        poly(d, [(22 + udx, 42), (30 + udx, 42), (27 + udx, 49), (19 + udx, 47)],
             IRON_DARK, outline=OUTLINE)
        d.line([ip(23 + udx, 45), ip(28 + udx, 45)], fill=IRON_MID)
        poly(d, [(36 + udx, 42), (43 + udx, 42), (45 + udx, 48), (38 + udx, 50)],
             IRON_MID, outline=OUTLINE)
        d.line([ip(38 + udx, 45), ip(43 + udx, 45)], fill=IRON_DARK)
        px(d, 42 + udx, 47, GOLD_MID)
    else:
        left_t = [(24 + udx, 36 + ty), (30 + udx, 36 + ty), (28 + udx + ts // 2, 44 + ty),
                  (22 + udx + ts // 2, 42 + ty)]
        poly(d, left_t, IRON_DARK, outline=OUTLINE)
        d.line([ip(24 + udx, 39 + ty), ip(28 + udx, 39 + ty)], fill=IRON_MID)
        d.line([ip(23 + udx, 41 + ty), ip(27 + udx + ts // 2, 42 + ty)], fill=IRON_MID)
        px(d, 23 + udx, 40 + ty, IRON_LIGHT)
        right_t = [(35 + udx, 36 + ty), (40 + udx, 36 + ty), (43 + udx + ts // 2, 43 + ty),
                   (37 + udx, 45 + ty)]
        poly(d, right_t, IRON_MID, outline=OUTLINE)
        d.line([ip(36 + udx, 39 + ty), ip(41 + udx, 39 + ty)], fill=IRON_DARK)
        d.line([ip(37 + udx, 42 + ty), ip(42 + udx + ts // 2, 42 + ty)], fill=IRON_LIGHT)
        px(d, 41 + udx, 41 + ty, STEEL_BRIGHT)
        px(d, 42 + udx, 44 + ty, GOLD_MID)

    # ---- Fluted dark plate cuirass ----
    tx = udx
    cuir = [(25 + tx, 24 + ty), (28 + tx, 22 + ty), (36 + tx, 22 + ty), (39 + tx, 24 + ty),
            (38 + tx, 31 + ty), (36 + tx, 38 + ty), (28 + tx, 38 + ty), (26 + tx, 31 + ty)]
    poly(d, cuir, IRON_DARK, outline=OUTLINE)
    inner = [(27 + tx, 24 + ty), (30 + tx, 23 + ty), (35 + tx, 23 + ty), (37 + tx, 25 + ty),
             (36 + tx, 37 + ty), (28 + tx, 37 + ty)]
    poly(d, inner, IRON_MID, outline=None)
    # dark shadow side and fluted vertical ridges
    poly(d, [(27 + tx, 24 + ty), (30 + tx, 23 + ty), (30 + tx, 37 + ty), (28 + tx, 37 + ty)],
         IRON_DARK, outline=None)
    for rx_ in (30, 32.5, 35):
        d.line([ip(rx_ + tx, 24 + ty), ip(rx_ + tx, 36 + ty)],
               fill=IRON_LIGHT if rx_ in (32.5, 35) else IRON_DARK)
    d.line([ip(33.5 + tx, 24 + ty), ip(33.5 + tx, 32 + ty)], fill=IRON_DARK)
    px(d, 35 + tx, 25 + ty, STEEL_BRIGHT)
    px(d, 35 + tx, 27 + ty, STEEL_BRIGHT)
    px(d, 33 + tx, 24 + ty, IRON_LIGHT)
    # gold chest emblem (cathedral cross)
    px(d, 32 + tx, 26 + ty, GOLD_BRIGHT)
    px(d, 31 + tx, 27 + ty, GOLD_MID)
    px(d, 32 + tx, 27 + ty, GOLD_BRIGHT)
    px(d, 33 + tx, 27 + ty, GOLD_MID)
    px(d, 32 + tx, 28 + ty, GOLD_BRIGHT)
    px(d, 32 + tx, 29 + ty, GOLD_MID)
    # waist belt with gold band & buckle
    rect(d, 27 + tx, 37 + ty, 37 + tx, 38 + ty, BRONZE_DARK, outline=OUTLINE)
    d.line([ip(28 + tx, 37 + ty), ip(36 + tx, 37 + ty)], fill=GOLD_MID)
    rect(d, 31 + tx, 37 + ty, 33 + tx, 38 + ty, GOLD_BRIGHT, outline=OUTLINE)
    # gorget collar
    gorget = [(27 + tx, 20 + ty), (37 + tx, 20 + ty), (38 + tx, 23 + ty), (26 + tx, 23 + ty)]
    poly(d, gorget, IRON_DARK, outline=OUTLINE)
    d.line([ip(27 + tx, 21 + ty), ip(37 + tx, 21 + ty)], fill=IRON_MID)
    d.line([ip(28 + tx, 22 + ty), ip(36 + tx, 22 + ty)], fill=GOLD_MID)
    px(d, 29 + tx, 22 + ty, GOLD_BRIGHT)
    px(d, 35 + tx, 22 + ty, GOLD_BRIGHT)

    # ---- Crimson tabard hanging from the waist ----
    if kneel:
        # tabard pooled across the knees / ground
        tab = [(28 + udx, 44), (37 + udx, 44), (41 + udx + ts, 52), (39 + udx + ts, 55),
               (34 + udx + ts, 53), (30 + udx + ts, 55), (25 + udx + ts, 54), (22 + udx + ts, 51)]
        poly(d, tab, CRIMSON_DARK, outline=OUTLINE)
        d.line([ip(31 + udx, 46), ip(29 + udx + ts, 53)], fill=CRIMSON_MID)
        d.line([ip(35 + udx, 46), ip(36 + udx + ts, 52)], fill=CRIMSON_MID)
        d.line([ip(33 + udx, 46), ip(33 + udx + ts, 52)], fill=BLOOD_DEEP)
        px(d, 37 + udx + ts, 49, CRIMSON_HIGH)
        d.line([(24 + udx + ts, 52), (28 + udx + ts, 54)], fill=GOLD_MID)
        d.line([(37 + udx + ts, 53), (40 + udx + ts, 52)], fill=GOLD_MID)
        px(d, 33 + udx + ts, 50, GOLD_BRIGHT)
        px(d, 32 + udx + ts, 50, GOLD_MID)
        px(d, 34 + udx + ts, 50, GOLD_MID)
        px(d, 33 + udx + ts, 49, GOLD_MID)
        px(d, 33 + udx + ts, 51, GOLD_MID)
    else:
        top_y = 38 + ty
        bot_y = 51
        tab = [(28 + udx, top_y), (37 + udx, top_y), (39 + udx + ts // 2, 44 + ty),
               (39 + udx + ts, bot_y - 1), (36 + udx + ts, bot_y - 3), (34 + udx + ts, bot_y + 1),
               (32 + udx + ts, bot_y - 2), (29 + udx + ts, bot_y + 1), (27 + udx + ts, bot_y - 3),
               (26 + udx + ts, bot_y - 1), (27 + udx + ts // 2, 44 + ty)]
        poly(d, tab, CRIMSON_DARK, outline=OUTLINE)
        # folds
        d.line([ip(30 + udx, top_y + 1), ip(29 + udx + ts, bot_y - 3)], fill=CRIMSON_MID)
        d.line([ip(34 + udx, top_y + 1), ip(35 + udx + ts, bot_y - 3)], fill=CRIMSON_MID)
        d.line([ip(32 + udx, top_y + 1), ip(32 + udx + ts, bot_y - 4)], fill=BLOOD_DEEP)
        d.line([ip(36 + udx, top_y + 1), ip(37 + udx + ts, bot_y - 5)], fill=CRIMSON_HIGH)
        px(d, 31 + udx, 41 + ty, CRIMSON_HIGH)
        # gold border trim
        d.line([(27 + udx + ts // 2, 44 + ty), (26 + udx + ts, bot_y - 2)], fill=GOLD_MID)
        d.line([(39 + udx + ts // 2, 44 + ty), (39 + udx + ts, bot_y - 2)], fill=GOLD_MID)
        for hx_, hy_ in ((29 + udx + ts, bot_y), (32 + udx + ts, bot_y - 3),
                         (34 + udx + ts, bot_y), (37 + udx + ts, bot_y - 2)):
            px(d, hx_, hy_, GOLD_BRIGHT)
        # gold cathedral emblem on the tabard
        cx_ = 32 + udx + ts // 2
        for ey_ in (41, 42, 43, 44):
            px(d, cx_ + (1 if ts > 0 else 0), ey_ + ty, GOLD_MID if ey_ != 42 + ty else GOLD_BRIGHT)
        px(d, cx_ - 1 + (1 if ts > 0 else 0), 42 + ty, GOLD_MID)
        px(d, cx_ + 1 + (1 if ts > 0 else 0), 42 + ty, GOLD_MID)

    # ---- Halberd geometry (for arms & hands) ----
    hand = p.get("halberd_hand", (46, 31))
    h_angle = p.get("halberd_angle", -90)
    butt_dist = p.get("butt_dist", 23.0)
    tip_len = p.get("tip_len", 27.0)
    off_s = p.get("off_hand_s", -7.0)
    geom = halberd_geom(hand, h_angle, butt_dist, tip_len)
    off_hand = geom["at"](off_s, 0)

    # ---- Arms (left arm reaches across the front to the lower grip) ----
    shoulder_r = (39 + udx, 25 + udy)
    elbow_r = ((shoulder_r[0] + hand[0]) * 0.5 + 1.4, (shoulder_r[1] + hand[1]) * 0.5 + 1.8)
    thick_line(d, shoulder_r, elbow_r, 4, IRON_MID)
    thick_line(d, elbow_r, hand, 4, IRON_MID)
    d.line([ip(shoulder_r[0] + 1, shoulder_r[1]), ip(elbow_r[0], elbow_r[1] - 1)], fill=IRON_LIGHT)
    ell(d, elbow_r[0] - 2, elbow_r[1] - 2, elbow_r[0] + 2, elbow_r[1] + 2, IRON_LIGHT, outline=OUTLINE)
    px(d, elbow_r[0], elbow_r[1], STEEL_BRIGHT)

    shoulder_l = (26 + udx, 25 + udy)
    elbow_l = ((shoulder_l[0] + off_hand[0]) * 0.5 - 0.8, (shoulder_l[1] + off_hand[1]) * 0.5 + 3.2)
    thick_line(d, shoulder_l, elbow_l, 4, IRON_MID)
    thick_line(d, elbow_l, off_hand, 4, IRON_MID)
    d.line([ip(shoulder_l[0] + 2, shoulder_l[1] + 1), ip(elbow_l[0], elbow_l[1] - 1)], fill=IRON_LIGHT)
    d.line([ip(elbow_l[0] + 2, elbow_l[1] + 1), ip(off_hand[0] - 2, off_hand[1] - 1)], fill=IRON_LIGHT)
    px(d, elbow_l[0] - 1, elbow_l[1] + 1, IRON_DARK)
    ell(d, elbow_l[0] - 2, elbow_l[1] - 2, elbow_l[0] + 2, elbow_l[1] + 2, IRON_MID, outline=OUTLINE)
    px(d, elbow_l[0], elbow_l[1] - 1, STEEL_BRIGHT)

    # ---- Layered fluted pauldrons ----
    paul_l = [(22 + tx, 22 + ty), (27 + tx, 20 + ty), (30 + tx, 22 + ty), (30 + tx, 27 + ty),
              (26 + tx, 30 + ty), (21 + tx, 27 + ty), (20 + tx, 24 + ty)]
    poly(d, paul_l, IRON_DARK, outline=OUTLINE)
    d.line([ip(23 + tx, 24 + ty), ip(29 + tx, 23 + ty)], fill=IRON_MID)
    d.line([ip(22 + tx, 26 + ty), ip(28 + tx, 26 + ty)], fill=IRON_MID)
    d.line([ip(22 + tx, 23 + ty), ip(26 + tx, 21 + ty)], fill=IRON_LIGHT)
    px(d, 28 + tx, 22 + ty, IRON_LIGHT)
    px(d, 27 + tx, 29 + ty, GOLD_MID)
    px(d, 23 + tx, 27 + ty, BRONZE_MID)
    # dark ridge fin on the left pauldron
    poly(d, [(22 + tx, 22 + ty), (18 + tx, 18 + ty), (24 + tx, 20 + ty)], IRON_MID, outline=OUTLINE)
    px(d, 21 + tx, 20 + ty, IRON_LIGHT)

    paul_r = [(35 + tx, 21 + ty), (40 + tx, 20 + ty), (44 + tx, 23 + ty), (44 + tx, 27 + ty),
              (40 + tx, 30 + ty), (35 + tx, 28 + ty), (34 + tx, 24 + ty)]
    poly(d, paul_r, IRON_MID, outline=OUTLINE)
    poly(d, [(35 + tx, 22 + ty), (39 + tx, 21 + ty), (42 + tx, 23 + ty), (41 + tx, 26 + ty),
             (36 + tx, 25 + ty)], IRON_DARK, outline=None)
    d.line([ip(36 + tx, 23 + ty), ip(42 + tx, 22 + ty)], fill=IRON_LIGHT)
    d.line([ip(36 + tx, 27 + ty), ip(43 + tx, 26 + ty)], fill=IRON_LIGHT)
    d.line([ip(37 + tx, 29 + ty), ip(41 + tx, 28 + ty)], fill=IRON_MID)
    px(d, 42 + tx, 23 + ty, STEEL_BRIGHT)
    px(d, 38 + tx, 21 + ty, STEEL_BRIGHT)
    px(d, 37 + tx, 24 + ty, IRON_LIGHT)
    px(d, 41 + tx, 29 + ty, GOLD_MID)
    px(d, 43 + tx, 25 + ty, GOLD_MID)
    # upright ridge fin
    poly(d, [(40 + tx, 21 + ty), (43 + tx, 17 + ty), (44 + tx, 22 + ty)], IRON_LIGHT, outline=OUTLINE)
    px(d, 42 + tx, 19 + ty, STEEL_BRIGHT)

    # ---- Horned sallet helm ----
    hx = ax + tx + head_dx
    hy = 10 + ty + head_dy
    eye_x, eye_y = draw_halberdier_helm(d, hx, hy, eyes=p.get("eyes", True), eye_boost=eye_boost)

    # ---- Halberd ----
    draw_halberd(d, hand, h_angle, butt_dist=butt_dist, tip_len=tip_len)

    # ---- Gauntlets gripping the shaft ----
    for (gx_, gy_), acc in ((hand, STEEL_BRIGHT), (off_hand, IRON_LIGHT)):
        rect(d, gx_ - 2, gy_ - 2, gx_ + 2, gy_ + 2, IRON_MID, outline=OUTLINE)
        d.line([(gx_ - 2, gy_ - 2), (gx_ + 1, gy_ - 2)], fill=acc)
        px(d, gx_ + 2, gy_ - 1, IRON_DARK)
        px(d, gx_ - 2, gy_ + 2, IRON_DARK)
        px(d, gx_ + 1, gy_ + 2, GOLD_MID)

    geom["eye"] = (eye_x, eye_y)
    return {"eye": (eye_x, eye_y), "geom": geom, "hand": hand, "angle": h_angle}


def halberdier_effects(cell: Image.Image, meta: dict, p: dict) -> None:
    ex, ey = meta["eye"]
    power = p.get("eye", 1.0)
    if power > 0:
        draw_eye_glow(cell, ex, ey, power * 1.15)
    glint = p.get("glint", 0)
    if glint:
        gx, gy = meta["geom"]["blade_glint"]
        draw_glint(cell, gx, gy, glint)
        if glint >= 4:
            # extra dramatic radiance on the massive windup glint
            draw_glow(cell, gx, gy, 15.0, (255, 236, 148), 120)
            for ang_deg, rr in ((-140, 9), (-40, 10), (55, 8), (160, 9)):
                ax_ = gx + math.cos(rad(ang_deg)) * rr
                ay_ = gy + math.sin(rad(ang_deg)) * rr
                px(ImageDraw.Draw(cell), ax_, ay_, GOLD_BRIGHT)
    sparks = p.get("sparks")
    if sparks:
        draw_motes(cell, sparks, color=(255, 236, 148), glow=True)
    smear = p.get("smear")
    if smear == "sweep1":
        tip = draw_slash_arc(cell, 34, 34, 16.5, 30.0, -126, -48,
                             outer=(240, 246, 255, 245), inner=(110, 124, 150, 180),
                             accent=((255, 255, 255, 255), (226, 232, 240, 210)))
        draw_motes(cell, [(tip[0], tip[1], 2), (tip[0] - 4, tip[1] + 3)], color=(255, 246, 206))
    elif smear == "sweep2":
        tip = draw_slash_arc(cell, 34, 33, 15.5, 30.0, -68, 44,
                             outer=(240, 246, 255, 250), inner=(110, 124, 150, 190))
        draw_motes(cell, [(tip[0], tip[1], 2), (tip[0] - 3, tip[1] + 3), (tip[0] - 6, tip[1] - 2)],
                   color=(255, 246, 206))
        # weapon impacts the flagstones: burst sparks + dust
        draw_star(cell, 47, 51, 2, core=STEEL_WHITE, arm_col=GOLD_BRIGHT, diag_col=EMBER_BRIGHT,
                  glow_col=GOLD_BRIGHT, glow_r=5.5, glow_a=180)
        draw_motes(cell, [(50, 53, 2), (44, 53), (52, 49), (41, 55), (48, 46)], color=(255, 236, 148))
    elif smear == "fade":
        draw_arc_smear(cell, 34, 33, 20, 28, -22, 18, (204, 216, 232, 150), (110, 124, 150, 95))
    impact = p.get("impact")
    if impact:
        draw_dust(cell, [(44, 54, 4, 2, 120), (51, 54, 3, 1.6, 100), (36, 55, 3, 1.5, 85)])
    hit = p.get("hit", 0)
    if hit:
        draw_hit_spark(cell, 40, 32, hit)
    stars = p.get("stars_frame")
    if stars is not None:
        scx, scy = p.get("stars_center", (32 + p.get("udx", 0), 11))
        draw_vulnerability_stars(cell, scx, scy, stars)
    dust = p.get("dust")
    if dust:
        draw_dust(cell, dust)
    motes = p.get("motes")
    if motes:
        draw_motes(cell, motes, color=p.get("mote_color", (255, 236, 148)))


def build_halberdier() -> Image.Image:
    size = (64, 64)
    sheet = new_sheet(64, 64, COLS, ROWS)
    ax, ay = 32, 56

    def shadow(rx=14, ry=3):
        return (ax, ay + 1, rx, ry)

    # ---- Row 0: Idle (4) ----
    for i in range(4):
        breath = [0, 1, 1, 0][i]
        p = {
            "udx": 0,
            "udy": breath,
            "head_dy": [0, 1, 0, 0][i],
            "cloak_sway": [0, 1, 0, -1][i],
            "tabard_sway": [-1, 0, 1, 0][i],
            "halberd_hand": (46, 31 + breath),
            "halberd_angle": -90 + [0, -1, 1, 0][i],
            "butt_dist": 23.0, "tip_len": 27.0,
            "eye": [1.0, 1.05, 0.95, 1.0][i],
        }
        cell = make_frame(size, halberdier_body, p, shadow(), halberdier_effects)
        paste_cell(sheet, cell, i, 0)

    # ---- Row 1: Walk (6) ----
    for i in range(6):
        ph = 2 * math.pi * i / 6
        s = math.sin(ph)
        ff_dx = 5.0 * s
        fb_dx = -5.0 * s
        lift_f = max(0.0, math.cos(ph)) * 3.2
        lift_b = max(0.0, -math.cos(ph)) * 3.2
        bob = -1 if i in (1, 4) else 0
        p = {
            "udx": 1,
            "udy": bob,
            "head_dy": [0, 0, 1, 0, 0, 1][i],
            "cloak_sway": int(round(2.4 * math.sin(ph + 0.7))),
            "tabard_sway": int(round(2.2 * math.sin(ph + 0.4))),
            "foot_front": (ff_dx, lift_f),
            "foot_back": (fb_dx, lift_b),
            "halberd_hand": (45 + (1 if i in (1, 2) else 0), 32 + bob),
            "halberd_angle": -89 + 3.0 * s,
            "butt_dist": 23.0, "tip_len": 27.0,
            "eye": 1.0,
            "dust": [(27 + fb_dx, 55, 2.5, 1.3, 85)] if i in (0, 3) else None,
        }
        cell = make_frame(size, halberdier_body, p, shadow(), halberdier_effects)
        paste_cell(sheet, cell, i, 1)

    # ---- Row 2: Attack (7) ----
    attack_poses = [
        # f0 windup 1: shifts grip, halberd starts rising, small glint + eye flare
        dict(udx=-1, udy=0, halberd_hand=(43, 29), halberd_angle=-102,
             tabard_sway=-1, cloak_sway=-1, eye=1.35, glint=1,
             sparks=[(40, 14), (46, 18)]),
        # f1 windup 2: halberd hauled high overhead, glint grows
        dict(udx=-2, udy=0, halberd_hand=(41, 28), halberd_angle=-116,
             tabard_sway=-2, cloak_sway=-2, eye=1.75, glint=2,
             sparks=[(30, 10), (37, 6), (45, 14), (33, 18)]),
        # f2 windup 3: DRAMATIC high telegraph with huge star glint on the axe blade
        dict(udx=-2, udy=1, halberd_hand=(40, 28), halberd_angle=-130,
             tabard_sway=-3, cloak_sway=-2, eye=2.4, head_dy=-1, glint=5,
             sparks=[(26, 6, 2), (31, 3), (39, 2), (42, 9), (28, 13), (44, 5), (34, 15)]),
        # f3 active 1: sweeping cleave with massive steel arc smear
        dict(udx=2, udy=1, halberd_hand=(37, 32), halberd_angle=-48,
             tabard_sway=2, cloak_sway=2, eye=1.5, smear="sweep1",
             impact=True),
        # f4 active 2: low follow-through cleave, arc widens, weapon hits stone
        dict(udx=2, udy=1, halberd_hand=(34, 36), halberd_angle=34,
             tabard_sway=3, cloak_sway=3, eye=1.2, smear="sweep2",
             impact=True),
        # f5 recovery 1: hauling the halberd back up, fading arc wisp
        dict(udx=0, udy=1, halberd_hand=(42, 34), halberd_angle=-68,
             tabard_sway=1, cloak_sway=1, eye=1.0, smear="fade",
             dust=[(44, 54, 4, 1.8, 80), (51, 54, 3, 1.4, 65)]),
        # f6 recovery 2: settling into guard
        dict(udx=0, udy=0, halberd_hand=(45, 32), halberd_angle=-88,
             tabard_sway=0, cloak_sway=0, eye=1.0),
    ]
    for i, ap in enumerate(attack_poses):
        cell = make_frame(size, halberdier_body, ap, shadow(), halberdier_effects)
        paste_cell(sheet, cell, i, 2)

    # ---- Row 3: Hurt (3) ----
    hurt_poses = [
        dict(udx=-2, udy=1, head_dx=-1, head_dy=-1, halberd_hand=(43, 30), halberd_angle=-98,
             tabard_sway=-2, cloak_sway=-2, eye=1.4, hit=1.2,
             dust=[(23, 55, 3, 1.5, 90)]),
        dict(udx=-4, udy=2, head_dx=-2, head_dy=0, halberd_hand=(41, 31), halberd_angle=-104,
             tabard_sway=-3, cloak_sway=-3, eye=1.1,
             dust=[(20, 55, 4, 2, 105), (46, 55, 3, 1.5, 80)]),
        dict(udx=-1, udy=0, head_dx=0, head_dy=0, halberd_hand=(45, 31), halberd_angle=-92,
             tabard_sway=-1, cloak_sway=-1, eye=1.0),
    ]
    for i, hp in enumerate(hurt_poses):
        cell = make_frame(size, halberdier_body, hp, shadow(), halberdier_effects)
        paste_cell(sheet, cell, i, 3)

    # ---- Row 4: Stagger (4) ----
    for i in range(4):
        sway = [-1, 0, 1, 0][i]
        p = {
            "udx": sway,
            "udy": 9,
            "kneel": True,
            "head_dx": [0, 1, 0, -1][i],
            "head_dy": [2, 1, 2, 1][i],
            "cloak_sway": [-1, 0, 1, 0][i],
            "tabard_sway": [1, 0, -1, 0][i],
            "halberd_hand": (44 + sway, 33 + [0, 0, 1, 0][i]),
            "halberd_angle": -86 + [0, 2, -1, 1][i],
            "butt_dist": 21.0, "tip_len": 27.0, "off_hand_s": -7.0,
            "eye": 0.55,
            "stars_frame": i,
            "stars_center": (32 + sway, 11),
        }
        cell = make_frame(size, halberdier_body, p, shadow(17, 3), halberdier_effects)
        paste_cell(sheet, cell, i, 4)

    # ---- Row 5: Death (6) ----
    for i in range(6):
        if i == 0:
            p = dict(udx=-2, udy=2, head_dx=-2, head_dy=-1, halberd_hand=(43, 31),
                     halberd_angle=-100, tabard_sway=-2, cloak_sway=-2, eye=0.8,
                     hit=1.4, dust=[(22, 55, 3, 1.5, 95)])
            cell = make_frame(size, halberdier_body, p, shadow(), halberdier_effects)
        elif i == 1:
            p = dict(udx=1, udy=8, kneel=True, head_dy=3, halberd_hand=(41, 35),
                     halberd_angle=-98, butt_dist=20.0, tip_len=27.0, off_hand_s=-6.0,
                     tabard_sway=1, cloak_sway=1, eye=0.55,
                     dust=[(22, 55, 4, 2, 110), (48, 55, 3, 1.5, 85)])
            cell = make_frame(size, halberdier_body, p, shadow(17, 3), halberdier_effects)
        elif i == 2:
            p = dict(udx=3, udy=10, kneel=True, head_dx=2, head_dy=4, halberd_hand=(39, 40),
                     halberd_angle=-76, butt_dist=17.0, tip_len=27.0, off_hand_s=-5.0,
                     tabard_sway=2, cloak_sway=2, eye=0.35,
                     dust=[(18, 55, 5, 2.2, 115), (44, 55, 4, 1.8, 95), (54, 55, 3, 1.4, 75)])
            cell = make_frame(size, halberdier_body, p, shadow(19, 3), halberdier_effects)
        else:
            cell = halberdier_death_remains(size, i - 3)
        paste_cell(sheet, cell, i, 5)

    return sheet


def halberdier_death_remains(size: tuple[int, int], stage: int) -> Image.Image:
    """Heavy armored collapse: fallen halberd, crumpled plate heap, horned helm (stages 0..2)."""
    cell = Image.new("RGBA", size, (0, 0, 0, 0))
    draw_shadow(cell, 32, 57, 22, 3)
    body = Image.new("RGBA", size, (0, 0, 0, 0))
    d = ImageDraw.Draw(body)

    top = [38, 40, 42][stage]

    # ---- Fallen halberd lying across the ground behind / around the heap ----
    gh = (33 + (1 if stage >= 1 else 0), 50)
    g_angle = -12 + (2 if stage >= 1 else 0)
    geom = draw_halberd(d, gh, g_angle, butt_dist=23.0, tip_len=25.0)

    # ---- Crimson tabard cloth sprawled from under the armor ----
    cloth = [(20, 55), (22, 49), (28, 46), (35, 48), (41, 51), (44, 55), (36, 54),
             (30, 55), (25, 53)]
    poly(d, cloth, CRIMSON_DARK, outline=OUTLINE)
    d.line([ip(24, 51), ip(29, 48), ip(34, 50)], fill=CRIMSON_MID)
    d.line([ip(29, 53), ip(36, 52)], fill=CRIMSON_MID)
    px(d, 32, 51, CRIMSON_HIGH)
    px(d, 26, 54, BLOOD_DEEP)
    d.line([(34, 53), (41, 54)], fill=GOLD_MID)
    px(d, 28, 50, GOLD_BRIGHT)
    px(d, 29, 50, GOLD_MID)
    px(d, 28, 49, GOLD_MID)
    px(d, 28, 51, GOLD_MID)

    # ---- Crumpled dark plate heap ----
    mound = [(15, 55), (16, 50), (20, top + 3), (26, top), (33, top - 1), (40, top + 2),
             (46, 47), (49, 55)]
    poly(d, mound, IRON_DARK, outline=OUTLINE)
    # visible cuirass / fluted plates
    poly(d, [(22, top + 3), (32, top + 1), (38, top + 4), (41, 51), (34, 54), (24, 53)],
         IRON_MID, outline=OUTLINE)
    d.line([(26, top + 4), (27, 52)], fill=IRON_DARK)
    d.line([(30, top + 3), (31, 52)], fill=IRON_LIGHT)
    d.line([(35, top + 5), (36, 52)], fill=IRON_DARK)
    d.line([(38, top + 6), (39, 50)], fill=IRON_LIGHT)
    px(d, 34, top + 4, STEEL_BRIGHT)
    px(d, 33, top + 7, GOLD_MID)
    px(d, 32, top + 7, GOLD_BRIGHT)
    px(d, 34, top + 7, GOLD_MID)
    px(d, 33, top + 8, GOLD_MID)
    # broken pauldron plates tumbled left and right
    poly(d, [(14, 52), (17, 46), (23, 44), (27, 47), (26, 53), (20, 55)],
         IRON_MID, outline=OUTLINE)
    d.line([(17, 49), (24, 47)], fill=IRON_DARK)
    d.line([(17, 51), (25, 50)], fill=IRON_LIGHT)
    px(d, 20, 46, STEEL_BRIGHT)
    px(d, 25, 51, GOLD_MID)
    # ridge fin
    poly(d, [(15, 47), (11, 42), (19, 44)], IRON_DARK, outline=OUTLINE)
    px(d, 15, 44, IRON_LIGHT)
    poly(d, [(41, 46), (47, 43), (50, 47), (48, 52), (42, 52)], IRON_MID, outline=OUTLINE)
    d.line([(43, 47), (48, 46)], fill=IRON_LIGHT)
    d.line([(43, 50), (48, 50)], fill=IRON_DARK)
    px(d, 46, 45, STEEL_BRIGHT)
    px(d, 47, 51, GOLD_MID)
    # gold collar / belt scrap
    d.line([(24, 53), (34, 54)], fill=GOLD_MID)
    px(d, 30, 53, GOLD_BRIGHT)

    # ---- Horned helm fallen in the foreground-left ----
    hx, hy = 20 - (2 if stage >= 1 else 0), 45 + (1 if stage >= 1 else 0)
    # one long horn curling up-left, the other broken short
    thick_line(d, (hx - 4, hy + 5), (hx - 9, hy + 3), 3, BONE_MID)
    thick_line(d, (hx - 9, hy + 3), (hx - 13, hy), 2, BONE_MID)
    thick_line(d, (hx - 13, hy), (hx - 14, hy - 3), 1, BONE_LIGHT)
    px(d, hx - 9, hy + 2, BONE_LIGHT)
    px(d, hx - 12, hy - 1, BONE_LIGHT)
    ell(d, hx - 6, hy + 3, hx - 2, hy + 7, BRONZE_MID, outline=OUTLINE)
    px(d, hx - 4, hy + 4, GOLD_BRIGHT)
    # broken horn stub on the other side
    thick_line(d, (hx + 4, hy + 6), (hx + 8, hy + 4), 2, BONE_MID)
    px(d, hx + 8, hy + 4, BONE_LIGHT)
    px(d, hx + 7, hy + 5, BONE_DARK)
    # tilted helm dome
    dome = [(hx - 5, hy + 7), (hx - 4, hy + 3), (hx - 1, hy + 1), (hx + 3, hy + 1),
            (hx + 5, hy + 3), (hx + 6, hy + 7), (hx + 4, hy + 10), (hx - 4, hy + 10)]
    poly(d, dome, IRON_MID, outline=OUTLINE)
    rect(d, hx - 4, hy + 4, hx - 3, hy + 8, IRON_DARK)
    d.line([(hx + 1, hy + 2), (hx + 1, hy + 8)], fill=IRON_DARK)
    d.line([(hx + 3, hy + 2), (hx + 3, hy + 7)], fill=IRON_LIGHT)
    px(d, hx + 2, hy + 2, STEEL_BRIGHT)
    # gold brow trim
    d.line([(hx - 3, hy + 5), (hx + 4, hy + 5)], fill=GOLD_MID)
    px(d, hx + 1, hy + 5, GOLD_BRIGHT)
    # visor with dim/none eye
    poly(d, [(hx + 1, hy + 6), (hx + 6, hy + 6), (hx + 6, hy + 9), (hx + 3, hy + 10),
             (hx + 1, hy + 9)], IRON_DARK, outline=OUTLINE)
    rect(d, hx + 2, hy + 7, hx + 5, hy + 8, VOID_DARK)
    if stage == 0:
        px(d, hx + 3, hy + 8, EMBER_MID)
        px(d, hx + 5, hy + 8, EMBER_DARK)
    elif stage == 1:
        px(d, hx + 4, hy + 8, EMBER_DARK)
    else:
        px(d, hx + 4, hy + 8, STONE_DEEP)
    d.line([(hx - 3, hy + 11), (hx + 4, hy + 11)], fill=OUTLINE)

    cell.alpha_composite(add_outline(body))

    # ---- Effects ----
    if stage == 0:
        draw_dust(cell, [(18, 54, 5, 2.5, 115), (39, 54, 5, 2.2, 105), (54, 55, 3, 1.6, 85)])
        draw_eye_glow(cell, hx + 4, hy + 8, 0.4)
        draw_motes(cell, [(28, top - 4), (35, top - 6), (42, top - 3), (21, top - 2)],
                   color=(255, 236, 148))
        draw_motes(cell, [(31, 32), (45, 34)], color=(255, 168, 48))
    elif stage == 1:
        draw_dust(cell, [(17, 55, 5, 2, 70), (40, 55, 4, 1.6, 60)])
        draw_eye_glow(cell, hx + 4, hy + 8, 0.22, color=(224, 92, 26))
        draw_motes(cell, [(26, 34), (33, 31), (41, 33), (47, 37)], color=(255, 236, 148))
        draw_motes(cell, [(29, 36), (38, 35)], color=(216, 208, 190))
        draw_motes(cell, [(45, 30, 1)], color=(255, 168, 48))
    else:
        draw_dust(cell, [(30, 55, 6, 1.6, 45)])
        draw_motes(cell, [(24, 36), (31, 32), (40, 35), (48, 38)], color=(216, 208, 190))
        draw_motes(cell, [(28, 30), (37, 28), (44, 33)], color=(255, 168, 48))
    return cell


# ===========================================================================
# Main
# ===========================================================================
def main() -> None:
    os.makedirs(ENEMY_DIR, exist_ok=True)
    builders = {
        "hollow_soldier.png": (build_hollow_soldier, 48, 48),
        "crossbowman.png": (build_crossbowman, 48, 48),
        "skeleton.png": (build_skeleton, 48, 48),
        "acolyte.png": (build_acolyte, 48, 48),
        "halberdier.png": (build_halberdier, 64, 64),
    }
    for name, (builder, cw, ch) in builders.items():
        sheet = builder()
        path = os.path.join(ENEMY_DIR, name)
        sheet.save(path)
        print(f"wrote {path} ({sheet.size[0]}x{sheet.size[1]})")
    verify()


def verify() -> None:
    expected = {
        "hollow_soldier.png": (384, 288, 48, 48),
        "crossbowman.png": (384, 288, 48, 48),
        "skeleton.png": (384, 288, 48, 48),
        "acolyte.png": (384, 288, 48, 48),
        "halberdier.png": (512, 384, 64, 64),
    }
    for name, (w, h, cw, ch) in expected.items():
        path = os.path.join(ENEMY_DIR, name)
        if not os.path.exists(path):
            print(f"MISSING {name}")
            continue
        img = Image.open(path)
        assert img.mode == "RGBA", f"{name}: mode {img.mode}"
        assert img.size == (w, h), f"{name}: size {img.size}"
        empty = []
        for row, count in enumerate(ROW_FRAMES):
            for col in range(count):
                cell = img.crop((col * cw, row * ch, (col + 1) * cw, (row + 1) * ch))
                if cell.getbbox() is None:
                    empty.append((row, col))
            for col in range(count, COLS):
                cell = img.crop((col * cw, row * ch, (col + 1) * cw, (row + 1) * ch))
                if cell.getbbox() is not None:
                    print(f"  warning: {name} unused cell ({row},{col}) not empty")
        assert not empty, f"{name}: empty frames {empty}"
        print(f"OK {name}: {img.size[0]}x{img.size[1]} RGBA, all frames populated")


if __name__ == "__main__":
    main()
