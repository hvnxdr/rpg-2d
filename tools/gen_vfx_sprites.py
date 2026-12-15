#!/usr/bin/env python3
"""Procedural VFX sprite-sheet generator for Ashes of the Sunken Cathedral.

Generates three RGBA sprite sheets under assets/sprites/vfx/:
  * slash_arcs.png  (384x256, 64x64 cells, 6x4) - weapon slash arcs
  * particles.png   (128x64,  16x16 cells, 8x4) - 32 particle / projectile frames
  * effects.png     (384x256, 64x64 cells, 6x4) - parry, shockwave, fire pillar, dark burst

Every cell is rendered from analytic SDF / noise fields on a 4x supersampled
float canvas and box-filtered down, so silhouettes stay crisp while alpha falls
off smoothly.  Hot cores are pushed toward white so an HDR bloom pass makes them
pop.  Outer cell borders are guaranteed fully transparent (zero box edges).
"""
from __future__ import annotations

import math
import random
import sys
from pathlib import Path

import numpy as np
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent))
import palette as pal  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
OUT_DIR = ROOT / "assets" / "sprites" / "vfx"

F = np.float64
TAU = math.tau


# ---------------------------------------------------------------------------
# Palette helpers (float 0..1 RGBA derived from tools/palette.py)
# ---------------------------------------------------------------------------

def c4(c):
    return np.array(c[:3], dtype=F) / 255.0


STEEL_WHITE_F = c4(pal.STEEL_WHITE)
GOLD_WHITE_F = c4(pal.GOLD_WHITE)
GOLD_BRIGHT_F = c4(pal.GOLD_BRIGHT)
GOLD_MID_F = c4(pal.GOLD_MID)
EMBER_CORE_F = c4(pal.EMBER_CORE)
EMBER_BRIGHT_F = c4(pal.EMBER_BRIGHT)
CRIMSON_HIGH_F = c4(pal.CRIMSON_HIGH)
CRIMSON_MID_F = c4(pal.CRIMSON_MID)
BLOOD_DEEP_F = c4(pal.BLOOD_DEEP)
CURSE_BRIGHT_F = c4(pal.CURSE_BRIGHT)


# ---------------------------------------------------------------------------
# Math / noise helpers
# ---------------------------------------------------------------------------

def smoothstep(e0, e1, x):
    t = np.clip((x - e0) / (e1 - e0 + 1e-12), 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def _hash2(ix, iy, seed):
    n = (ix.astype(np.int64) * 374761393 + iy.astype(np.int64) * 668265263 + int(seed) * 1442695041) & 0xFFFFFFFF
    n = ((n ^ (n >> 13)) * 1274126177) & 0xFFFFFFFF
    n = n ^ (n >> 16)
    return (n & 0xFFFFFF).astype(F) / float(0xFFFFFF)


def value_noise(x, y, seed=0):
    """Smooth 2D value noise in [0, 1]."""
    x = np.asarray(x, dtype=F)
    y = np.asarray(y, dtype=F)
    x0 = np.floor(x).astype(np.int64)
    y0 = np.floor(y).astype(np.int64)
    fx = x - x0
    fy = y - y0
    ux = fx * fx * (3.0 - 2.0 * fx)
    uy = fy * fy * (3.0 - 2.0 * fy)
    a = _hash2(x0, y0, seed)
    b = _hash2(x0 + 1, y0, seed)
    c = _hash2(x0, y0 + 1, seed)
    d = _hash2(x0 + 1, y0 + 1, seed)
    return a * (1 - ux) * (1 - uy) + b * ux * (1 - uy) + c * (1 - ux) * uy + d * ux * uy


def fbm(x, y, seed=0, octaves=3, lac=2.03, gain=0.5):
    """Fractal value noise, roughly in [0, 1]."""
    x = np.asarray(x, dtype=F)
    y = np.asarray(y, dtype=F)
    total = np.zeros(np.broadcast(x, y).shape, dtype=F)
    amp = 1.0
    norm = 0.0
    freq = 1.0
    for o in range(octaves):
        total += amp * value_noise(x * freq + o * 17.3, y * freq - o * 9.1, seed + o * 101)
        norm += amp
        amp *= gain
        freq *= lac
    return total / norm


def ramp_col(t, stops):
    """Multi-stop color ramp. stops: list of (pos, rgb). Returns (..., 3)."""
    t = np.clip(t, 0.0, 1.0)
    pos = [s[0] for s in stops]
    out = np.empty(t.shape + (3,), dtype=F)
    for k in range(3):
        vals = [s[1][k] for s in stops]
        out[..., k] = np.interp(t, pos, vals)
    return out


def radial_stops(cell, cx, cy, stops, mode="over", squash=(1.0, 1.0)):
    """Radial gradient from (radius, rgb, alpha) stops (premultiplied interp)."""
    dx = (cell.X - cx) / squash[0]
    dy = (cell.Y - cy) / squash[1]
    d = np.hypot(dx, dy)
    radii = np.array([s[0] for s in stops], dtype=F)
    alphas = np.array([s[2] for s in stops], dtype=F)
    cols = np.array([s[1] for s in stops], dtype=F)
    a = np.interp(d, radii, alphas, left=alphas[0], right=0.0)
    pr = np.empty(d.shape + (3,), dtype=F)
    for k in range(3):
        pr[..., k] = np.interp(d, radii, cols[:, k] * alphas, left=cols[0, k] * alphas[0], right=0.0)
    if mode == "over":
        cell.over_premul(pr, a)
    else:
        cell.P += pr
        cell.A = 1.0 - (1.0 - cell.A) * (1.0 - np.clip(a, 0.0, 1.0))


# ---------------------------------------------------------------------------
# Supersampled float canvas
# ---------------------------------------------------------------------------

class Cell:
    """Premultiplied float RGBA canvas rendered at ss x supersampling."""

    def __init__(self, size, ss=4):
        self.size = size
        self.ss = ss
        self.N = size * ss
        idx = (np.arange(self.N, dtype=F) + 0.5) / ss
        self.X, self.Y = np.meshgrid(idx, idx)
        self.P = np.zeros((self.N, self.N, 3), dtype=F)
        self.A = np.zeros((self.N, self.N), dtype=F)

    def _col(self, color):
        if isinstance(color, np.ndarray) and color.ndim == 3:
            return color
        c = np.asarray(color, dtype=F)
        if c.shape[-1] == 4:
            c = c[..., :3]
        return c.reshape((1, 1, 3))

    def over_premul(self, p_rgb, a):
        a = np.clip(a, 0.0, 1.0)
        self.P = p_rgb + self.P * (1.0 - a[..., None])
        self.A = a + self.A * (1.0 - a)

    def over(self, color, mask):
        c = self._col(color)
        m = np.clip(mask, 0.0, 1.0)
        self.P = c * m[..., None] + self.P * (1.0 - m[..., None])
        self.A = m + self.A * (1.0 - m)

    def add(self, color, mask):
        c = self._col(color)
        m = np.clip(mask, 0.0, 1.0)
        self.P = self.P + c * m[..., None]
        self.A = 1.0 - (1.0 - self.A) * (1.0 - m)

    def finish(self):
        size, s = self.size, self.ss
        P = self.P.reshape(size, s, size, s, 3).mean(axis=(1, 3))
        A = self.A.reshape(size, s, size, s).mean(axis=(1, 3))
        # Guarantee fully transparent outer pixel ring: no harsh square edges.
        coord = np.arange(size, dtype=F) + 0.5
        gx, gy = np.meshgrid(coord, coord)
        edge = np.minimum.reduce([gx, gy, size - gx, size - gy])
        win = smoothstep(0.52, 1.08, edge)
        P = P * win[..., None]
        A = np.clip(A * win, 0.0, 1.0)
        rgb = np.where(A[..., None] > 1e-6, P / np.maximum(A[..., None], 1e-6), 0.0)
        rgb = np.clip(rgb, 0.0, 1.0)
        rgba = np.concatenate([rgb, A[..., None]], axis=-1)
        arr = np.round(rgba * 255.0).astype(np.uint8)
        arr[A < 0.5 / 255.0] = 0
        return Image.fromarray(arr, "RGBA")


# ---------------------------------------------------------------------------
# SDF / shape helpers
# ---------------------------------------------------------------------------

def seg_dist(X, Y, x0, y0, x1, y1):
    vx = x1 - x0
    vy = y1 - y0
    l2 = vx * vx + vy * vy
    if l2 < 1e-9:
        return np.hypot(X - x0, Y - y0)
    t = np.clip(((X - x0) * vx + (Y - y0) * vy) / l2, 0.0, 1.0)
    return np.hypot(X - (x0 + t * vx), Y - (y0 + t * vy))


def sd_circle(X, Y, cx, cy, r):
    return np.hypot(X - cx, Y - cy) - r


def sd_rot_coords(X, Y, cx, cy, ang):
    ca, sa = math.cos(ang), math.sin(ang)
    dx = X - cx
    dy = Y - cy
    lx = dx * ca + dy * sa
    ly = -dx * sa + dy * ca
    return lx, ly


def sd_ellipse_rot(X, Y, cx, cy, rx, ry, ang):
    lx, ly = sd_rot_coords(X, Y, cx, cy, ang)
    k = np.hypot(lx / rx, ly / ry)
    return (k - 1.0) * min(rx, ry)


def sd_rhombus_rot(X, Y, cx, cy, hx, hy, ang):
    lx, ly = sd_rot_coords(X, Y, cx, cy, ang)
    # distance-ish approximation for a diamond with half-diagonals hx, hy
    k = np.abs(lx) / hx + np.abs(ly) / hy
    scale = (hx * hy) / math.hypot(hx, hy)
    return (k - 1.0) * scale


def sd_box_rot(X, Y, cx, cy, hx, hy, ang):
    lx, ly = sd_rot_coords(X, Y, cx, cy, ang)
    dx = np.abs(lx) - hx
    dy = np.abs(ly) - hy
    outside = np.hypot(np.maximum(dx, 0.0), np.maximum(dy, 0.0))
    inside = np.minimum(np.maximum(dx, dy), 0.0)
    return outside + inside - 0.0


def sdf_mask(sdf, edge=0.55):
    """1 inside (sdf < 0), 0 outside, with anti-aliased/soft border of half-width edge."""
    return 1.0 - smoothstep(-edge, edge, sdf)


def ray_mask(X, Y, cx, cy, ang, length, half_w, taper=1.0, edge=0.4):
    """Tapering kite/spike ray from (cx, cy) along ang; crisp AA edge."""
    ux, uy = math.cos(ang), math.sin(ang)
    dx = X - cx
    dy = Y - cy
    t = dx * ux + dy * uy
    n = np.abs(-dx * uy + dy * ux)
    frac = np.clip(t / max(length, 1e-6), 0.0, 1.0)
    half = half_w * (1.0 - frac) ** taper
    lo = half - edge
    span = max(2.0 * edge, 1e-4)
    x = np.clip((n - lo) / span, 0.0, 1.0)
    m_n = 1.0 - x * x * (3.0 - 2.0 * x)
    m_t = 1.0 - smoothstep(length - 0.45, length + 0.30, t)
    m_s = smoothstep(-0.6, 0.15, t)
    return m_n * m_t * m_s


def glow_dot(cell, x, y, radius, core_col, glow_col, intensity=1.0):
    d = np.hypot(cell.X - x, cell.Y - y)
    halo = np.exp(-(d / (radius * 2.1 + 0.35)) ** 2) * 0.45 * intensity
    core = np.exp(-(d / (radius * 0.62 + 0.12)) ** 2) * intensity
    cell.add(glow_col, halo)
    cell.add(core_col, core)


def glow_capsule(cell, x0, y0, x1, y1, radius, core_col, glow_col, intensity=1.0):
    d = seg_dist(cell.X, cell.Y, x0, y0, x1, y1)
    halo = np.exp(-(d / (radius * 1.9 + 0.4)) ** 2) * 0.45 * intensity
    core = np.exp(-(d / (radius * 0.55 + 0.15)) ** 2) * intensity
    cell.add(glow_col, halo)
    cell.add(core_col, core)


def paint_shaded_sdf(cell, sdf, cx, cy, radius, cols, alpha=0.96, edge=0.55,
                     light=(-0.6, -0.8), spec=None, rim=0.0):
    """Paint a blob SDF with directional shading. cols = (shadow, base, lit, hi)."""
    shadow, base, lit, hi = cols
    X, Y = cell.X, cell.Y
    m = sdf_mask(sdf, edge)
    g = ((X - cx) * light[0] + (Y - cy) * light[1]) / max(radius, 1e-3)
    g = np.clip(g, -1.0, 1.0)
    col = ramp_col((g + 1.0) * 0.5, [(0.0, shadow), (0.42, base), (0.80, lit), (1.0, hi)])
    if rim > 0.0:
        band = np.exp(-((sdf + 0.55) / 0.55) ** 2) * m
        col = col * (1.0 - rim * band[..., None] * 0.55) + np.asarray(shadow)[None, None, :] * (rim * band[..., None] * 0.55)
    cell.over(col, m * alpha)
    if spec:
        for sx, sy, sr, sa in spec:
            d = np.hypot(X - sx, Y - sy)
            cell.add((1.0, 0.88, 0.84), np.exp(-(d / sr) ** 2 * 1.5) * sa)
    return m


# ---------------------------------------------------------------------------
# Slash arc helpers
# ---------------------------------------------------------------------------

def sweep_coords(cell, cx, cy, th0, span_rad, tail_f, lead_f):
    """Polar sweep coordinates for an arc starting at th0 sweeping clockwise (y-down)."""
    dx = cell.X - cx
    dy = cell.Y - cy
    r = np.hypot(dx, dy)
    th = np.arctan2(dy, dx)
    rel = (th - th0) % TAU
    u = rel / span_rad
    q = (u - tail_f) / max(1e-6, lead_f - tail_f)
    return dx, dy, r, th, rel, u, q


def _make_arc_sparks(rng, n, cx, cy, th0, span, r_base, spawn_frames,
                     speed=(0.55, 1.55), radius=(0.5, 0.95), life=(1, 3),
                     drift_angle=(-0.55, 0.35), kinds=("spark",), radial_off=(-2.0, 1.8)):
    sparks = []
    for _ in range(n):
        q_s = rng.uniform(0.06, 1.0)
        ang = th0 + span * q_s
        rr = r_base + rng.uniform(*radial_off)
        x = cx + rr * math.cos(ang)
        y = cy + rr * math.sin(ang)
        dir_ang = ang + rng.uniform(*drift_angle)
        spd = rng.uniform(*speed)
        sparks.append({
            "sf": rng.choice(spawn_frames),
            "x": x, "y": y,
            "vx": math.cos(dir_ang) * spd,
            "vy": math.sin(dir_ang) * spd - rng.uniform(0.0, 0.25),
            "life": rng.randint(*life),
            "r": rng.uniform(*radius),
            "trail": rng.uniform(0.35, 1.0),
            "a": rng.uniform(0.75, 1.0),
            "phase": rng.uniform(0, TAU),
            "kind": rng.choice(kinds),
            "droplet": False,
        })
    return sparks


def _draw_arc_sparks(cell, frame, sparks, palettes, grav=0.0):
    X, Y = cell.X, cell.Y
    for sp in sparks:
        age = frame - sp["sf"]
        if age < 0 or age > sp["life"]:
            continue
        t = age / sp["life"]
        x = sp["x"] + sp["vx"] * age
        y = sp["y"] + sp["vy"] * age + 0.5 * grav * age * age
        if not (1.2 < x < 62.8 and 1.2 < y < 62.8):
            continue
        alpha = (1.0 - t) ** 1.1 * sp["a"] * (0.78 + 0.22 * math.sin(age * 2.7 + sp["phase"]))
        rad = sp["r"] * (1.0 - 0.32 * t)
        core_col, glow_col, drop_col, drop_hi = palettes[sp["kind"]]
        if sp["kind"] == "drop":
            # small dark-crimson droplet / glob
            d = np.hypot(X - x, Y - y)
            rr = rad * 1.45 + 0.45
            hx = x - rr * 0.32
            hy = y - rr * 0.32
            dc = np.asarray(drop_col, dtype=F)
            dh = np.asarray(drop_hi, dtype=F)
            col = dc[None, None, :] + (dh - dc)[None, None, :] * np.exp(-(np.hypot(X - hx, Y - hy) / (rr * 0.55)) ** 2)[..., None] * 0.75
            cell.over(col, sdf_mask(d - rr, 0.45) * min(1.0, alpha * 0.95))
            cell.add(glow_col, np.exp(-(d / (rr * 1.9 + 0.5)) ** 2) * 0.22 * alpha)
        else:
            tx = x - sp["vx"] * sp["trail"] * 1.25
            ty = y - sp["vy"] * sp["trail"] * 1.25
            # keep tiny sparks round: only use a soft trail
            glow_capsule(cell, x, y, tx, ty, rad, core_col, glow_col, alpha)


# --- Row 0: Steel Light Slash ------------------------------------------------

def draw_steel_light(frame, sparks):
    cell = Cell(64, 4)
    X, Y = cell.X, cell.Y
    cx, cy = 32.0, 35.0
    th0 = math.radians(-169.0)
    span = math.radians(158.0)
    R_arr = [19.4, 22.8, 25.4, 26.8, 27.5, 27.8]
    W_arr = [4.3, 7.4, 9.0, 7.8, 5.5, 3.2]
    lead_arr = [0.42, 0.76, 1.0, 1.0, 1.0, 1.0]
    tail_arr = [0.0, 0.0, 0.0, 0.055, 0.19, 0.38]
    fade_arr = [0.98, 1.0, 1.0, 0.90, 0.72, 0.52]
    dis_arr = [0.0, 0.0, 0.0, 0.16, 0.44, 0.72]

    R = R_arr[frame]
    W = W_arr[frame]
    fade = fade_arr[frame]
    q = sweep_coords(
        cell, cx, cy, th0, span, tail_arr[frame], lead_arr[frame]
    )[6]
    r = np.hypot(X - cx, Y - cy)
    rc = np.clip(q, 0.0, 1.0)

    shape = (rc ** 0.92) * (1.0 - 0.30 * smoothstep(0.80, 1.0, rc))
    T = W * shape
    d_out = R - r
    d_in = r - (R - T)

    mask_q = smoothstep(-0.004, 0.032, q) * (1.0 - smoothstep(0.996, 1.012, q))
    m_out = smoothstep(-0.42, 0.62, d_out)
    m_in = smoothstep(-1.35, 0.35, d_in)
    radial = m_out * m_in * mask_q

    nd = fbm(X * 0.085 + 4.2, Y * 0.085 + 1.7, 3, octaves=3)
    d = dis_arr[frame]
    if d > 0.0:
        ero = smoothstep(0.04 + 0.56 * d, 0.34 + 0.52 * d, nd + 0.16 * (1.0 - rc))
    else:
        ero = np.ones_like(q)

    # soft blue-silver outer aura
    halo_q = smoothstep(-0.02, 0.07, q) * (1.0 - smoothstep(0.992, 1.04, q))
    halo = np.exp(-((d_out + 0.4) / 2.5) ** 2) * halo_q * (0.2 + 0.8 * shape) * fade * (0.5 + 0.5 * ero)
    cell.add((0.34, 0.56, 1.0), halo * 0.42)
    cell.add((0.72, 0.86, 1.0), np.exp(-((d_out + 0.2) / 1.25) ** 2) * halo_q * (0.25 + 0.75 * shape) * fade * ero * 0.42)

    # body gradient: blue-silver tail/inner -> bright steel -> white-hot leading rim
    p_in = np.clip(d_in / np.maximum(T, 0.08), 0.0, 1.0)
    heat = 0.08 + 0.42 * rc ** 0.85 + 0.50 * p_in ** 1.55
    body_col = ramp_col(heat, [
        (0.00, (0.16, 0.32, 0.80)),
        (0.26, (0.34, 0.57, 0.98)),
        (0.54, (0.68, 0.84, 1.00)),
        (0.80, (0.91, 0.96, 1.00)),
        (1.00, (1.00, 1.00, 1.00)),
    ])
    stri = 0.84 + 0.16 * value_noise(rc * 42.0, r * 0.10 + frame * 0.3, 5)
    body_a = radial * (0.52 + 0.46 * p_in) * stri * ero * fade
    cell.over(body_col, body_a)

    # crisp white-steel leading rim (outer edge) + leading-tip accent
    tip_boost = 0.72 + 0.42 * smoothstep(0.72, 1.0, rc)
    rim = np.exp(-(np.maximum(d_out, 0.0) / 1.05) ** 2) * m_out * m_in * mask_q * (0.55 + 0.45 * tip_boost)
    cell.add(STEEL_WHITE_F, rim * 0.95 * ero * fade)
    rim_soft = np.exp(-(d_out / 2.0) ** 2) * m_out * m_in * mask_q * tip_boost
    cell.add((0.74, 0.88, 1.0), rim_soft * 0.36 * ero * fade)

    # thin bright inner edge highlight near leading half
    inner_line = np.exp(-((d_in - 0.55) / 0.55) ** 2) * radial * smoothstep(0.35, 0.8, rc)
    cell.add((0.80, 0.90, 1.0), inner_line * 0.25 * ero * fade)

    # dissolving sparks
    pal_map = {
        "spark": ((0.96, 0.98, 1.0), (0.42, 0.66, 1.0), CRIMSON_MID_F, STEEL_WHITE_F),
    }
    _draw_arc_sparks(cell, frame, sparks, pal_map)
    return cell


def make_steel_light_sparks(rng):
    return _make_arc_sparks(
        rng, 24, 32.0, 35.0, math.radians(-169.0), math.radians(158.0), 24.5,
        spawn_frames=[1, 1, 2, 2, 2, 3, 3, 4, 4, 5], speed=(0.45, 1.35), radius=(0.5, 0.9),
        life=(2, 3), kinds=("spark",), radial_off=(-1.5, 2.6),
    )


# --- Row 1: Steel Heavy / Thrust Smear --------------------------------------

def draw_steel_heavy(frame, sparks):
    cell = Cell(64, 4)
    X, Y = cell.X, cell.Y
    cx, cy = 32.0, 35.5
    th0 = math.radians(-177.0)
    span = math.radians(173.0)
    R_arr = [18.0, 22.0, 25.0, 26.8, 27.5, 27.8]
    W_arr = [6.2, 11.2, 14.4, 12.6, 8.6, 4.6]
    lead_arr = [0.48, 0.82, 1.0, 1.0, 1.0, 1.0]
    tail_arr = [0.0, 0.0, 0.0, 0.05, 0.18, 0.37]
    fade_arr = [1.0, 1.0, 1.0, 0.94, 0.78, 0.56]
    dis_arr = [0.0, 0.0, 0.0, 0.12, 0.40, 0.72]

    R = R_arr[frame]
    W = W_arr[frame]
    fade = fade_arr[frame]
    q = sweep_coords(cell, cx, cy, th0, span, tail_arr[frame], lead_arr[frame])[6]
    r = np.hypot(X - cx, Y - cy)
    th = np.arctan2(Y - cy, X - cx)
    rc = np.clip(q, 0.0, 1.0)

    shape = (rc ** 0.86) * (1.0 - 0.28 * smoothstep(0.82, 1.0, rc))
    T = W * shape * (0.92 + 0.08 * np.sin(rc * 19.0 + frame * 0.6))
    d_out = R - r
    d_in = r - (R - T)

    mask_q = smoothstep(-0.004, 0.028, q) * (1.0 - smoothstep(0.996, 1.012, q))
    m_out = smoothstep(-0.42, 0.62, d_out)
    m_in = smoothstep(-1.6, 0.35, d_in)
    radial = m_out * m_in * mask_q

    nd = fbm(X * 0.08 + 8.1, Y * 0.08 - 2.4, 9, octaves=3)
    d = dis_arr[frame]
    if d > 0.0:
        ero = smoothstep(0.03 + 0.55 * d, 0.32 + 0.52 * d, nd + 0.18 * (1.0 - rc))
    else:
        ero = np.ones_like(q)

    # wide warm shock aura
    halo_q = smoothstep(-0.02, 0.06, q) * (1.0 - smoothstep(0.992, 1.045, q))
    glow_band = np.exp(-((d_out + 0.6) / 3.6) ** 2) * halo_q * (0.15 + 0.85 * shape) * fade * (0.45 + 0.55 * ero)
    cell.add((1.0, 0.60, 0.18), glow_band * 0.42)
    cell.add((1.0, 0.86, 0.52), np.exp(-((d_out + 0.2) / 1.7) ** 2) * halo_q * (0.2 + 0.8 * shape) * fade * ero * 0.45)

    # expanding golden shockwave front ahead of the blade rim
    sh_off = [0.0, 1.6, 2.4, 3.0, 3.3, 3.5][frame]
    sh_fade = [0.0, 0.55, 0.80, 0.65, 0.42, 0.22][frame]
    if sh_fade > 0.0:
        d_sh = (R + sh_off) - r
        sh_q = smoothstep(0.10, 0.24, q) * (1.0 - smoothstep(0.985, 1.05, q))
        sh_w = 0.95 - 0.07 * frame
        sh_core = np.exp(-(d_sh / sh_w) ** 2) * sh_q * (0.55 + 0.45 * smoothstep(0.3, 1.0, rc))
        cell.add(GOLD_WHITE_F, sh_core * 0.7 * sh_fade)
        cell.add(GOLD_MID_F, np.exp(-(d_sh / (sh_w * 2.4)) ** 2) * sh_q * 0.36 * sh_fade)
        # a second fainter outer ripple
        d_sh2 = (R + sh_off + 1.6) - r
        cell.add(GOLD_BRIGHT_F, np.exp(-(d_sh2 / 0.75) ** 2) * sh_q * 0.28 * sh_fade * max(0.0, 1.0 - frame * 0.1))

    # cold steel body warming into gold toward rim
    p_in = np.clip(d_in / np.maximum(T, 0.08), 0.0, 1.0)
    stri = 0.76 + 0.24 * value_noise(rc * 54.0 + 2.0, r * 0.08 + frame * 0.25, 13)
    # radial speed striations
    heat = 0.30 + 0.42 * rc ** 0.7 + 0.34 * p_in ** 1.2
    body_col = ramp_col(heat, [
        (0.00, (0.36, 0.40, 0.52)),
        (0.28, (0.62, 0.68, 0.82)),
        (0.55, (0.86, 0.89, 0.95)),
        (0.78, (1.00, 0.92, 0.72)),
        (0.92, (1.00, 0.86, 0.50)),
        (1.00, (1.00, 0.97, 0.82)),
    ])
    body_a = radial * (0.62 + 0.36 * p_in) * stri * ero * fade
    cell.over(body_col, body_a)

    # inner golden edge glow (warm reflected light hugging inner rim)
    inner_gold = np.exp(-((d_in - 0.45) / 0.85) ** 2) * radial * smoothstep(0.08, 0.45, rc)
    cell.add((1.0, 0.60, 0.20), inner_gold * 0.5 * ero * fade)

    # bold white-gold leading rim
    tip_boost = 0.72 + 0.42 * smoothstep(0.66, 1.0, rc)
    rim = np.exp(-(np.maximum(d_out, 0.0) / 1.45) ** 2) * m_out * m_in * mask_q * tip_boost
    cell.add(GOLD_WHITE_F, rim * 0.98 * ero * fade)
    cell.add((1.0, 1.0, 0.96), np.exp(-(np.maximum(d_out, 0.0) / 0.65) ** 2) * m_out * m_in * mask_q * tip_boost * 0.75 * ero * fade)
    # leading angular face flash
    front = np.exp(-((1.0 - rc) * span * np.maximum(R - T * 0.5, 4.0) / 1.35) ** 2) * radial
    cell.add((1.0, 0.94, 0.74), front * 0.55 * ero * fade)

    pal_map = {
        "spark": ((1.0, 0.97, 0.86), (1.0, 0.62, 0.20), CRIMSON_MID_F, STEEL_WHITE_F),
        "shard": ((1.0, 0.99, 0.94), (1.0, 0.74, 0.30), CRIMSON_MID_F, STEEL_WHITE_F),
    }
    _draw_arc_sparks(cell, frame, sparks, pal_map)
    return cell


def make_steel_heavy_sparks(rng):
    base = _make_arc_sparks(
        rng, 26, 32.0, 35.5, math.radians(-177.0), math.radians(173.0), 23.0,
        spawn_frames=[0, 1, 1, 2, 2, 2, 3, 3, 3, 4, 4, 5], speed=(0.7, 1.9), radius=(0.6, 1.1),
        life=(2, 3), kinds=("spark", "spark", "shard"), radial_off=(-2.5, 2.0),
    )
    # a few long golden rays shooting outward for the pierce/shock feel
    for k in range(5):
        ang = math.radians(-160.0 + 150.0 * (k + 0.5) / 5.0) + rng.uniform(-0.08, 0.08)
        rr = rng.uniform(21.0, 25.0)
        spd = rng.uniform(1.6, 2.5)
        base.append({
            "sf": rng.choice([1, 2, 2, 3]),
            "x": 32.0 + rr * math.cos(ang), "y": 35.5 + rr * math.sin(ang),
            "vx": math.cos(ang) * spd, "vy": math.sin(ang) * spd - 0.1,
            "life": 2, "r": rng.uniform(0.8, 1.15), "trail": 1.7,
            "a": 0.95, "phase": rng.uniform(0, TAU), "kind": "shard", "droplet": False,
        })
    return base


# --- Row 2: Crimson Boss Slash ------------------------------------------------

def draw_crimson_boss(frame, sparks):
    cell = Cell(64, 4)
    X, Y = cell.X, cell.Y
    cx, cy = 32.0, 35.0
    th0 = math.radians(-176.0)
    span = math.radians(182.0)
    R_arr = [17.5, 21.4, 24.6, 26.5, 27.4, 27.8]
    W_arr = [6.8, 10.8, 13.2, 11.6, 8.2, 4.4]
    lead_arr = [0.46, 0.80, 1.0, 1.0, 1.0, 1.0]
    tail_arr = [0.0, 0.0, 0.0, 0.05, 0.18, 0.37]
    fade_arr = [0.95, 1.0, 1.0, 0.92, 0.80, 0.60]
    dis_arr = [0.0, 0.0, 0.0, 0.14, 0.40, 0.68]

    R = R_arr[frame]
    W = W_arr[frame]
    fade = fade_arr[frame]
    dx, dy, r, th, rel, u, q = sweep_coords(cell, cx, cy, th0, span, tail_arr[frame], lead_arr[frame])
    rc = np.clip(q, 0.0, 1.0)

    # cursed jagged silhouette: noisy outer radius and thickness
    n_edge = fbm(np.cos(th) * 3.2 + 4.0, np.sin(th) * 3.2 - 1.5 + frame * 0.35, 51, octaves=3)
    n_thick = fbm(rc * 11.0 + 1.7, frame * 0.55 + 0.4, 57, octaves=2)
    jag = (0.35 + 0.65 * smoothstep(0.3, 0.9, rc))
    R_eff = R + (n_edge - 0.5) * 2.6 * jag + 0.45 * np.sin(rc * 31.0 + frame * 0.8) * jag
    shape = (rc ** 0.84) * (1.0 - 0.26 * smoothstep(0.82, 1.0, rc))
    T = W * shape * (0.78 + 0.44 * n_thick)
    d_out = R_eff - r
    d_in = r - (R_eff - T)

    mask_q = smoothstep(-0.004, 0.026, q) * (1.0 - smoothstep(0.996, 1.012, q))
    m_out = smoothstep(-0.48, 0.62, d_out)
    m_in = smoothstep(-1.8, 0.35, d_in)
    radial = m_out * m_in * mask_q

    nd = fbm(X * 0.082 + 1.2, Y * 0.082 + 9.4, 23, octaves=3)
    d = dis_arr[frame]
    if d > 0.0:
        ero = smoothstep(0.02 + 0.54 * d, 0.30 + 0.52 * d, nd + 0.18 * (1.0 - rc))
    else:
        ero = np.ones_like(q)

    # --- dark cursed smoke wisps trailing inward off the blade -------------
    inside_hollow = smoothstep(3.5, -0.6, d_in)  # 1 inside the hollow, 0 in body
    wisp_n = fbm(np.cos(th) * 3.6 + 2.0, np.sin(th) * 3.6 + 8.0, 71, octaves=3)
    wisp_len = 2.6 + 7.6 * wisp_n + 1.6 * frame * 0.35
    wisp_field = np.exp(-((np.maximum(-d_in, 0.0)) / wisp_len) ** 2)
    wisp_ang = smoothstep(0.38, 0.68, wisp_n + 0.25 * value_noise(rc * 17.0 + frame * 0.4, 0.5, 77))
    wisp_a = wisp_field * wisp_ang * smoothstep(-0.02, 0.04, q) * (1.0 - smoothstep(0.99, 1.04, q))
    wisp_a *= (0.92 - 0.22 * (frame / 5.0)) * smoothstep(0.0, 0.15, np.maximum(-d_in, 0.0) + 0.4) + 0.0
    # restrict to hollow side & soft blend at the inner rim
    wisp_a = wisp_a * inside_hollow * (1.0 - 0.45 * radial)
    # draw dark wisps first (under body), then body over them
    wisp_col = ramp_col(np.clip(wisp_n * 1.12, 0, 1), [
        (0.0, (0.040, 0.010, 0.032)),
        (0.45, (0.145, 0.030, 0.055)),
        (0.78, (0.34, 0.050, 0.095)),
        (1.0, (0.56, 0.085, 0.135)),
    ])
    cell.over(wisp_col, wisp_a * 0.92)
    # smouldering crimson rim-light catching the wisp ridges
    ridge = smoothstep(0.60, 0.82, wisp_n + 0.12 * value_noise(rc * 21.0, 1.7, 79))
    cell.add((0.95, 0.16, 0.22), wisp_field * ridge * inside_hollow * smoothstep(0.02, 0.30, np.maximum(-d_in, 0.0)) * smoothstep(-0.01, 0.05, q) * (1.0 - smoothstep(0.985, 1.03, q)) * 0.34 * (0.8 + 0.4 * ero))

    # faint purple-crimson cursed aura behind the arc
    halo_q = smoothstep(-0.02, 0.07, q) * (1.0 - smoothstep(0.992, 1.045, q))
    aura = np.exp(-((d_out + 0.6) / 4.0) ** 2) * halo_q * (0.15 + 0.85 * shape) * fade * (0.45 + 0.55 * ero)
    cell.add((0.78, 0.10, 0.20), aura * 0.42)
    cell.add((0.42, 0.12, 0.62), np.exp(-((d_out + 2.2) / 4.6) ** 2) * halo_q * shape * 0.22 * fade * ero)

    # --- body: viscous deep crimson, darker cursed blotches ----------------
    p_in = np.clip(d_in / np.maximum(T, 0.08), 0.0, 1.0)
    blot = fbm(X * 0.14 + frame * 0.2, Y * 0.14 - 3.0, 83, octaves=2)
    heat = 0.12 + 0.46 * rc ** 0.8 + 0.46 * p_in ** 1.5 - 0.16 * smoothstep(0.45, 0.75, blot)
    body_col = ramp_col(heat, [
        (0.00, (0.13, 0.018, 0.035)),
        (0.24, (0.29, 0.035, 0.065)),
        (0.46, (0.55, 0.085, 0.125)),
        (0.68, (0.78, 0.18, 0.20)),
        (0.88, (0.96, 0.36, 0.32)),
        (1.00, (1.00, 0.66, 0.56)),
    ])
    stri = 0.82 + 0.18 * value_noise(rc * 30.0 + frame * 0.3, r * 0.12, 87)
    body_a = radial * (0.70 + 0.30 * p_in) * stri * ero * fade
    cell.over(body_col, body_a)

    # inner dark rim accent (black-crimson lining)
    inner_dark = np.exp(-((d_in - 0.5) / 0.85) ** 2) * radial * 0.4 * ero * fade
    cell.over((0.10, 0.015, 0.03), inner_dark)
    # thin hot crimson inner lip
    inner_lip = np.exp(-((d_in - 1.5) / 0.55) ** 2) * radial * smoothstep(0.2, 0.65, rc)
    cell.add((0.92, 0.22, 0.24), inner_lip * 0.35 * ero * fade)

    # white-hot crimson leading rim + dark-crimson halo
    tip_boost = 0.70 + 0.44 * smoothstep(0.7, 1.0, rc)
    rim_w = np.exp(-(np.maximum(d_out, 0.0) / 1.5) ** 2) * m_out * m_in * mask_q * tip_boost
    cell.add(CRIMSON_HIGH_F, rim_w * 0.55 * ero * fade)
    rim = np.exp(-(np.maximum(d_out, 0.0) / 0.85) ** 2) * m_out * m_in * mask_q * tip_boost
    cell.add((1.00, 0.74, 0.66), rim * 0.92 * ero * fade)
    cell.add((1.00, 0.95, 0.90), np.exp(-(np.maximum(d_out, 0.0) / 0.42) ** 2) * m_out * m_in * mask_q * tip_boost * 0.72 * ero * fade)

    # floating cursed motes along the inner hollow in late frames
    if frame >= 2:
        cn = fbm(np.cos(th) * 5.0 + 3.0 + frame * 0.3, np.sin(th) * 5.0 - 2.0, 91, octaves=2)
        band = np.exp(-((d_in + 1.4 - 1.2 * cn) / 1.5) ** 2)
        cur = smoothstep(0.58, 0.78, cn) * band * smoothstep(0.04, 0.12, q) * (1 - smoothstep(0.98, 1.02, q))
        cell.add((0.95, 0.14, 0.20), cur * 0.55 * (0.55 + 0.1 * (4 - min(frame, 4))) * (0.6 + 0.4 * ero))

    pal_map = {
        "spark": ((1.0, 0.62, 0.52), (0.95, 0.16, 0.20), CRIMSON_MID_F, (1.0, 0.6, 0.55)),
        "drop": ((1.0, 0.55, 0.5), (0.75, 0.10, 0.16), (0.56, 0.10, 0.14), (0.96, 0.38, 0.36)),
        "dark": ((0.55, 0.25, 0.75), (0.38, 0.08, 0.40), (0.16, 0.03, 0.07), (0.7, 0.2, 0.35)),
    }
    _draw_arc_sparks(cell, frame, sparks, pal_map, grav=0.16)
    return cell


def make_crimson_sparks(rng):
    return _make_arc_sparks(
        rng, 28, 32.0, 35.0, math.radians(-176.0), math.radians(182.0), 23.5,
        spawn_frames=[0, 1, 1, 1, 2, 2, 2, 3, 3, 3, 4, 4, 4, 5], speed=(0.45, 1.5), radius=(0.55, 1.25),
        life=(2, 3), kinds=("spark", "spark", "drop", "drop", "dark"), radial_off=(-3.0, 2.2),
    )


# --- Row 3: Cinder Fire Slash -------------------------------------------------

def draw_cinder_fire(frame, sparks):
    cell = Cell(64, 4)
    X, Y = cell.X, cell.Y
    cx, cy = 32.0, 35.0
    th0 = math.radians(-174.0)
    span = math.radians(165.0)
    R_arr = [18.6, 22.2, 24.8, 26.4, 27.2, 27.6]
    W_arr = [5.2, 8.6, 10.6, 9.4, 7.0, 4.0]
    lead_arr = [0.45, 0.80, 1.0, 1.0, 1.0, 1.0]
    tail_arr = [0.0, 0.0, 0.0, 0.05, 0.18, 0.37]
    fade_arr = [0.95, 1.0, 1.0, 0.92, 0.80, 0.60]
    dis_arr = [0.0, 0.0, 0.0, 0.14, 0.40, 0.68]

    R = R_arr[frame]
    W = W_arr[frame]
    fade = fade_arr[frame]
    dx, dy, r, th, rel, u, q = sweep_coords(cell, cx, cy, th0, span, tail_arr[frame], lead_arr[frame])
    rc = np.clip(q, 0.0, 1.0)

    # rolling fire noise (scrolls along the sweep as frames advance)
    n_fire1 = fbm(np.cos(th) * 3.6 + frame * 0.34, np.sin(th) * 3.6 - frame * 0.16 + 3.0, 101, octaves=3)
    n_fire2 = fbm(rc * 15.0 - frame * 0.85, r * 0.11 + 1.5, 107, octaves=2)
    n_fire3 = value_noise(rc * 34.0 - frame * 1.3, 2.7 + r * 0.05, 109)

    # outer licking tongues: noisy outer radius
    jag = (0.4 + 0.6 * smoothstep(0.25, 0.9, rc))
    R_eff = R + (n_fire1 - 0.52) * 3.8 * jag + (n_fire3 - 0.5) * 1.4 * jag
    shape = (rc ** 0.9) * (1.0 - 0.24 * smoothstep(0.84, 1.0, rc))
    # inner edge tongues licking inward
    T = W * shape * (0.68 + 0.52 * n_fire2)
    T = T + W * 0.52 * shape * smoothstep(0.40, 0.76, n_fire1) * (0.55 + 0.45 * n_fire3)
    d_out = R_eff - r
    d_in = r - (R_eff - T)

    mask_q = smoothstep(-0.004, 0.026, q) * (1.0 - smoothstep(0.996, 1.012, q))
    m_out = smoothstep(-0.48, 0.62, d_out)
    m_in = smoothstep(-1.7, 0.35, d_in)
    radial = m_out * m_in * mask_q

    nd = fbm(X * 0.085 + 7.1, Y * 0.085 - 2.2 + frame * 0.25, 113, octaves=3)
    d = dis_arr[frame]
    # fire is always a bit holey/turbulent; erosion ramps up late
    turb_cut = 0.14 + 0.52 * d
    ero = smoothstep(turb_cut, turb_cut + 0.30, nd * 0.75 + 0.25 * n_fire1 + 0.14 * (1.0 - rc))
    core_ero = smoothstep(0.03 + 0.55 * d, 0.30 + 0.50 * d, nd * 0.8 + 0.2 * n_fire1 + 0.14 * (1.0 - rc))

    # warm fire aura halo
    halo_q = smoothstep(-0.02, 0.07, q) * (1.0 - smoothstep(0.992, 1.045, q))
    aura_shape = 0.25 + 0.75 * np.clip(shape * (0.7 + 0.5 * n_fire1), 0, 1)
    halo = np.exp(-((d_out + 0.3) / 4.2) ** 2) * halo_q * aura_shape * fade * (0.45 + 0.55 * ero)
    cell.add((0.95, 0.28, 0.06), halo * 0.46)
    cell.add((1.0, 0.58, 0.16), np.exp(-((d_out + 0.1) / 1.9) ** 2) * halo_q * aura_shape * 0.44 * fade * ero)

    # body: red -> orange -> gold heat ramp
    p_in = np.clip(d_in / np.maximum(T, 0.08), 0.0, 1.0)
    heat = 0.06 + 0.42 * rc ** 0.80 + 0.46 * p_in ** 1.65 + 0.20 * (n_fire2 - 0.5)
    body_col = ramp_col(heat, [
        (0.00, (0.42, 0.06, 0.025)),
        (0.22, (0.76, 0.16, 0.045)),
        (0.42, (0.98, 0.36, 0.08)),
        (0.60, (1.00, 0.56, 0.13)),
        (0.78, (1.00, 0.78, 0.28)),
        (0.92, (1.00, 0.92, 0.62)),
        (1.00, (1.00, 0.98, 0.84)),
    ])
    body_a = radial * (0.62 + 0.38 * p_in) * (0.80 + 0.20 * n_fire3) * ero * fade
    cell.over(body_col, body_a)

    # fire tongue overlay along inner edge (extra orange licks, hollow side only)
    hollow_mask = smoothstep(0.8, -0.4, d_in)
    lick = np.exp(-(np.maximum(-d_in, 0.0) / (1.2 + 3.2 * n_fire1)) ** 2) * hollow_mask
    lick *= smoothstep(0.48, 0.74, n_fire1) * smoothstep(0.05, 0.3, rc) * smoothstep(-0.02, 0.06, q) * (1 - smoothstep(0.985, 1.03, q))
    cell.add((1.0, 0.42, 0.10), lick * 0.55 * ero * fade)

    # blazing white-gold leading rim + white-hot core line
    tip_boost = 0.72 + 0.42 * smoothstep(0.66, 1.0, rc)
    rim_w = np.exp(-(np.maximum(d_out, 0.0) / 1.7) ** 2) * m_out * m_in * mask_q * tip_boost
    cell.add((1.0, 0.72, 0.24), rim_w * 0.62 * core_ero * fade)
    rim = np.exp(-(np.maximum(d_out, 0.0) / 1.05) ** 2) * m_out * m_in * mask_q * tip_boost
    cell.add(EMBER_CORE_F, rim * 0.98 * core_ero * fade)
    cell.add((1.0, 1.0, 0.94), np.exp(-(np.maximum(d_out, 0.0) / 0.48) ** 2) * m_out * m_in * mask_q * tip_boost * 0.8 * core_ero * fade)
    # leading angular face flash
    front = np.exp(-((1.0 - rc) * span * np.maximum(R - T * 0.5, 4.0) / 1.5) ** 2) * radial
    cell.add((1.0, 0.90, 0.58), front * 0.5 * core_ero * fade)

    pal_map = {
        "spark": ((1.0, 0.94, 0.70), (1.0, 0.50, 0.12), CRIMSON_MID_F, STEEL_WHITE_F),
        "ember": ((1.0, 0.80, 0.40), (1.0, 0.36, 0.08), CRIMSON_MID_F, STEEL_WHITE_F),
    }
    _draw_arc_sparks(cell, frame, sparks, pal_map, grav=-0.10)
    return cell


def make_cinder_sparks(rng):
    return _make_arc_sparks(
        rng, 34, 32.0, 35.0, math.radians(-174.0), math.radians(165.0), 23.5,
        spawn_frames=[0, 1, 1, 2, 2, 2, 2, 3, 3, 3, 3, 4, 4, 4, 4, 5, 5], speed=(0.35, 1.45),
        radius=(0.48, 1.05), life=(2, 3), kinds=("spark", "ember", "ember"), radial_off=(-3.2, 2.2),
    )


def build_slash_arcs():
    sheet = pal.new_sheet(64, 64, 6, 4)
    rng = random.Random(5417)
    rows = [
        (draw_steel_light, make_steel_light_sparks(rng)),
        (draw_steel_heavy, make_steel_heavy_sparks(rng)),
        (draw_crimson_boss, make_crimson_sparks(rng)),
        (draw_cinder_fire, make_cinder_sparks(rng)),
    ]
    for row, (fn, sparks) in enumerate(rows):
        for col in range(6):
            pal.paste_cell(sheet, fn(col, sparks).finish(), col, row)
    return sheet


# ---------------------------------------------------------------------------
# Particles (16x16 cells, 8 cols x 4 rows, indices 0..31)
# ---------------------------------------------------------------------------

def draw_ember_spark(level):
    cell = Cell(16, 4)
    X, Y = cell.X, cell.Y
    rg, rc = [(3.3, 0.85), (4.2, 1.35), (5.2, 1.85), (6.3, 2.35)][level]
    stops = [
        (0.0, (1.0, 0.98, 0.86), 1.0),
        (rc * 0.65, (1.0, 0.92, 0.66), 0.98),
        (rc + (rg - rc) * 0.28, (1.0, 0.66, 0.22), 0.82),
        (rc + (rg - rc) * 0.62, (0.96, 0.38, 0.11), 0.42),
        (rg, (0.74, 0.17, 0.06), 0.0),
    ]
    radial_stops(cell, 8.0, 8.0, stops, mode="over")
    d = np.hypot(X - 8.0, Y - 8.0)
    cell.add((1.0, 0.92, 0.64), np.exp(-(d / (rc * 0.9 + 0.3)) ** 2) * 0.55)
    if level >= 2:
        gl = rg * 0.92
        for ang in (0.0, math.pi / 2, math.pi, -math.pi / 2):
            m = ray_mask(X, Y, 8.0, 8.0, ang, gl, 0.75, taper=1.3, edge=0.42)
            cell.add((1.0, 0.90, 0.62), m * (0.28 + 0.09 * level))
    return cell


def draw_light_orb(level):
    cell = Cell(16, 4)
    X, Y = cell.X, cell.Y
    r_tot, outer_col, core_col, peak, p = [
        (7.05, (1.0, 0.58, 0.22), (1.0, 0.82, 0.52), 0.58, 2.5),
        (7.15, (1.0, 0.68, 0.34), (1.0, 0.90, 0.68), 0.76, 2.3),
        (7.2, (1.0, 0.80, 0.50), (1.0, 0.96, 0.82), 0.90, 2.0),
        (7.25, (1.0, 0.92, 0.76), (1.0, 0.99, 0.94), 1.0, 1.7),
    ][level]
    d = np.hypot(X - 8.0, Y - 8.0)
    t = np.clip(1.0 - d / r_tot, 0.0, 1.0)
    oc = np.asarray(outer_col, dtype=F)
    cc = np.asarray(core_col, dtype=F)
    a = peak * (smoothstep(0.0, 1.0, t) ** p)
    a = a * smoothstep(0.0, 0.14, t)
    col = oc[None, None, :] * (1.0 - t[..., None] ** 2) + cc[None, None, :] * (t[..., None] ** 2)
    cell.over(col, a)
    # extra inner bloom for the brighter two
    if level >= 2:
        cell.add((1.0, 0.88, 0.68), np.exp(-(d / (2.5 + 0.55 * level)) ** 2) * (0.13 + 0.11 * (level - 2)))
    return cell


def draw_blood(shape):
    cell = Cell(16, 4)
    X, Y = cell.X, cell.Y
    cols = (BLOOD_DEEP_F, CRIMSON_MID_F, CRIMSON_HIGH_F, (1.0, 0.52, 0.48))
    if shape == 0:
        # single teardrop pointing up
        sdf = sd_circle(X, Y, 8.2, 9.4, 3.0)
        for dy_, rr in ((2.1, 2.45), (3.35, 1.8), (4.45, 1.15), (5.35, 0.55)):
            sdf = np.minimum(sdf, sd_circle(X, Y, 8.05 + 0.08 * dy_, 9.4 - dy_, rr))
        paint_shaded_sdf(cell, sdf, 8.1, 9.2, 3.6, cols, alpha=0.97, edge=0.5,
                         spec=[(7.0, 8.55, 0.8, 0.75), (6.95, 7.35, 0.4, 0.45)])
    elif shape == 1:
        # round droplet with satellites
        sdf = sd_circle(X, Y, 7.5, 8.4, 3.4)
        sdf = np.minimum(sdf, sd_circle(X, Y, 11.9, 12.0, 1.15))
        sdf = np.minimum(sdf, sd_circle(X, Y, 12.7, 5.6, 0.72))
        sdf = np.minimum(sdf, sd_circle(X, Y, 4.0, 12.7, 0.62))
        paint_shaded_sdf(cell, sdf, 7.5, 8.4, 4.4, cols, alpha=0.97, edge=0.5,
                         spec=[(6.35, 7.3, 0.95, 0.8)])
    elif shape == 2:
        # impact splatter burst with spikes and flung droplets
        sdf = sd_circle(X, Y, 8.0, 8.15, 2.65)
        for ang, dist, rr in ((0.15, 2.15, 1.45), (1.15, 2.35, 1.3), (2.3, 2.25, 1.4),
                              (3.4, 2.15, 1.25), (4.5, 2.4, 1.35), (5.55, 2.05, 1.2)):
            sdf = np.minimum(sdf, sd_circle(X, Y, 8.0 + dist * math.cos(ang), 8.15 + dist * math.sin(ang), rr))
        # connecting spikes
        for ang, length, hw in ((0.5, 5.2, 0.95), (1.75, 5.0, 0.85), (2.9, 5.1, 0.9), (4.1, 5.2, 0.9), (5.3, 5.0, 0.85)):
            ux, uy = math.cos(ang), math.sin(ang)
            px, py = math.cos(ang + math.pi / 2), math.sin(ang + math.pi / 2)
            for t_ in (0.55, 0.78, 1.0):
                sdf = np.minimum(sdf, sd_circle(X, Y, 8.0 + ux * length * t_, 8.15 + uy * length * t_, hw * (1.15 - 0.45 * t_)))
        for cx_, cy_, rr in ((13.4, 3.4, 0.72), (2.3, 4.4, 0.6), (13.2, 12.9, 0.65), (2.8, 12.1, 0.55)):
            sdf = np.minimum(sdf, sd_circle(X, Y, cx_, cy_, rr))
        paint_shaded_sdf(cell, sdf, 7.6, 7.8, 3.5, cols, alpha=0.97, edge=0.48,
                         spec=[(7.0, 6.95, 0.72, 0.7)])
    else:
        # spray of droplets flung along a diagonal
        drops = [(6.1, 10.6, 2.3), (10.2, 9.05, 1.55), (12.4, 6.4, 1.0), (13.45, 4.25, 0.56)]
        sdf = sd_circle(X, Y, *drops[0])
        for x_, y_, r_ in drops[1:]:
            sdf = np.minimum(sdf, sd_circle(X, Y, x_, y_, r_))
        # tapered tails pointing back down-left from the two larger drops
        for (bx, by, br), n in ((drops[0], 3), (drops[1], 2)):
            for k in range(1, n + 1):
                tx = bx - 0.55 * br * k
                ty = by + 0.52 * br * k
                sdf = np.minimum(sdf, sd_circle(X, Y, tx, ty, br * (1.0 - 0.26 * k)))
        sdf = np.minimum(sdf, sd_circle(X, Y, 4.3, 13.0, 0.5))
        paint_shaded_sdf(cell, sdf, 6.1, 10.0, 3.0, cols, alpha=0.97, edge=0.48,
                         spec=[(5.15, 9.75, 0.76, 0.75), (9.55, 8.5, 0.48, 0.55)])
    return cell


def _draw_star_spark(cell, cx, cy, rays, core_r, bright=1.0):
    X, Y = cell.X, cell.Y
    d = np.hypot(X - cx, Y - cy)
    # soft gold halo
    cell.add((1.0, 0.72, 0.26), np.exp(-(d / (core_r * 2.6 + 1.0)) ** 2) * 0.45 * bright)
    # wide glow rays
    for ang, length, hw in rays:
        m = ray_mask(X, Y, cx, cy, ang, length, hw * 2.1, taper=1.25, edge=1.0)
        cell.add((1.0, 0.72, 0.26), m * 0.34 * bright)
    # crisp gold-white rays
    for ang, length, hw in rays:
        m = ray_mask(X, Y, cx, cy, ang, length, hw, taper=1.05, edge=0.4)
        cell.add((1.0, 0.93, 0.68), m * 0.9 * bright)
    # white-hot cores of rays
    for ang, length, hw in rays:
        m = ray_mask(X, Y, cx, cy, ang, length * 0.92, hw * 0.5, taper=1.1, edge=0.38)
        cell.add((1.0, 0.99, 0.90), m * 0.8 * bright)
    # hot center
    cell.add((1.0, 0.99, 0.92), np.exp(-(d / (core_r * 1.05)) ** 2) * 0.95 * bright)
    cell.add((1.0, 1.0, 1.0), np.exp(-(d / (core_r * 0.55)) ** 2) * 0.9 * bright)


def draw_steel_spark(shape):
    cell = Cell(16, 4)
    X, Y = cell.X, cell.Y
    if shape == 0:
        rays = [
            (0.0, 7.0, 1.1), (math.pi, 7.0, 1.1),
            (math.pi / 2, 6.2, 0.95), (-math.pi / 2, 6.2, 0.95),
            (math.pi / 4, 2.7, 0.5), (3 * math.pi / 4, 2.7, 0.5),
            (-math.pi / 4, 2.7, 0.5), (-3 * math.pi / 4, 2.7, 0.5),
        ]
        _draw_star_spark(cell, 8.0, 8.0, rays, 1.35)
    elif shape == 1:
        rays = []
        for k in range(6):
            ang = math.radians(30.0 + 60.0 * k)
            rays.append((ang, 6.4 if k % 2 == 0 else 5.3, 0.82))
        rays += [(math.radians(a), 2.2, 0.42) for a in (0, 60, 120, 180, 240, 300)]
        _draw_star_spark(cell, 8.0, 8.0, rays, 1.15, bright=0.96)
    elif shape == 2:
        # horizontal speed-streak lens flare
        d = np.hypot(X - 8.0, Y - 8.0)
        ex = np.exp(-((X - 8.0) / 4.6) ** 2 - ((Y - 8.0) / 1.25) ** 2)
        cell.add((1.0, 0.68, 0.24), ex * 0.42)
        rays = [
            (0.0, 7.2, 0.95), (math.pi, 7.2, 0.95),
            (math.pi / 2, 2.7, 0.72), (-math.pi / 2, 2.7, 0.72),
            (math.pi / 4, 2.0, 0.42), (-math.pi / 4, 2.0, 0.42),
            (3 * math.pi / 4, 2.0, 0.42), (-3 * math.pi / 4, 2.0, 0.42),
        ]
        _draw_star_spark(cell, 8.0, 8.0, rays, 1.3)
    else:
        # radial impact shard spray
        d = np.hypot(X - 8.0, Y - 8.0)
        cell.add((1.0, 0.70, 0.26), np.exp(-(d / 3.4) ** 2) * 0.35)
        shards = [
            (0.35, 2.0, 4.9, 0.58), (1.35, 2.3, 5.0, 0.55), (2.25, 1.9, 4.6, 0.52),
            (3.25, 2.4, 5.0, 0.58), (4.15, 2.0, 4.8, 0.55), (5.15, 2.2, 5.1, 0.55),
            (5.85, 2.4, 4.4, 0.5),
        ]
        for ang, r0, length, hw in shards:
            x0 = 8.0 + r0 * math.cos(ang)
            y0 = 8.0 + r0 * math.sin(ang)
            x1 = 8.0 + (r0 + length) * math.cos(ang)
            y1 = 8.0 + (r0 + length) * math.sin(ang)
            glow_capsule(cell, x0, y0, x1, y1, 0.9, (1.0, 0.98, 0.88), (1.0, 0.68, 0.24), 0.95)
            m = ray_mask(X, Y, x0 - 0.5 * math.cos(ang), y0 - 0.5 * math.sin(ang), ang, length + 0.9, hw * 0.95, taper=1.4, edge=0.36)
            cell.add((1.0, 0.94, 0.74), m * 0.85)
            cell.add((1.0, 1.0, 0.92), np.exp(-(np.hypot(X - x1, Y - y1) / 0.75) ** 2) * 0.9)
        cell.add((1.0, 0.98, 0.9), np.exp(-(np.hypot(X - 8.0, Y - 8.0) / 1.15) ** 2) * 0.85)
    return cell


def draw_ash(shape):
    cell = Cell(16, 4)
    X, Y = cell.X, cell.Y
    cols = ((0.36, 0.37, 0.44), (0.66, 0.68, 0.73), (0.85, 0.86, 0.90), (0.97, 0.97, 1.0))
    if shape == 0:
        sdf = sd_rhombus_rot(X, Y, 8.0, 8.0, 3.5, 2.4, math.radians(24.0))
        sdf = np.minimum(sdf, sd_rhombus_rot(X, Y, 7.4, 8.3, 2.5, 1.9, math.radians(-35.0)))
        paint_shaded_sdf(cell, sdf, 8.0, 8.0, 3.4, cols, alpha=0.90, edge=0.65, rim=0.25,
                         spec=[(6.6, 6.6, 0.75, 0.35)])
    elif shape == 1:
        sdf = sd_ellipse_rot(X, Y, 6.9, 7.2, 2.8, 1.45, math.radians(-34.0))
        sdf = np.minimum(sdf, sd_ellipse_rot(X, Y, 9.2, 8.9, 2.5, 1.35, math.radians(34.0)))
        sdf = np.minimum(sdf, sd_circle(X, Y, 8.0, 8.0, 1.7))
        paint_shaded_sdf(cell, sdf, 8.0, 8.0, 3.2, cols, alpha=0.90, edge=0.65, rim=0.22,
                         spec=[(5.9, 6.1, 0.65, 0.32)])
    elif shape == 2:
        sdf = sd_ellipse_rot(X, Y, 5.7, 6.0, 1.95, 1.2, math.radians(20.0))
        sdf = np.minimum(sdf, sd_ellipse_rot(X, Y, 11.0, 10.3, 1.55, 0.95, math.radians(-28.0)))
        sdf = np.minimum(sdf, sd_circle(X, Y, 10.1, 4.6, 0.62))
        sdf = np.minimum(sdf, sd_circle(X, Y, 4.2, 11.2, 0.5))
        paint_shaded_sdf(cell, sdf, 6.6, 7.2, 2.4, cols, alpha=0.88, edge=0.62, rim=0.22,
                         spec=[(5.1, 5.5, 0.5, 0.32)])
    else:
        # soft drifting ash wisp streak (fades toward tail)
        sdf = sd_ellipse_rot(X, Y, 8.0, 8.0, 4.3, 1.25, math.radians(-36.0))
        m = sdf_mask(sdf, 1.05)
        ux, uy = math.cos(math.radians(-36.0)), math.sin(math.radians(-36.0))
        t_along = ((X - 8.0) * ux + (Y - 8.0) * uy) / 4.3
        fade = smoothstep(-1.0, 0.55, -t_along) * (0.45 + 0.55 * smoothstep(-0.9, 0.5, t_along))
        col = ramp_col((t_along + 1.0) * 0.5, [(0.0, (0.52, 0.54, 0.62)), (0.55, (0.76, 0.78, 0.83)), (1.0, (0.93, 0.93, 0.97))])
        cell.over(col, m * fade * 0.66)
        cell.add((0.85, 0.88, 0.96), np.exp(-((t_along - 0.55) / 0.5) ** 2) * m * 0.16)
    return cell


def _gold_halo(cell, cx, cy, radius, strength=0.55):
    d = np.hypot(cell.X - cx, cell.Y - cy)
    cell.add((1.0, 0.68, 0.24), np.exp(-(d / radius) ** 2) * 0.40 * strength)
    cell.add(GOLD_BRIGHT_F, np.exp(-(d / (radius * 0.55)) ** 2) * 0.42 * strength)


def draw_soul_mote(shape):
    cell = Cell(16, 4)
    X, Y = cell.X, cell.Y
    if shape == 0:
        _gold_halo(cell, 8.0, 8.0, 4.6)
        radial_stops(cell, 8.0, 8.0, [
            (0.0, (1.0, 0.99, 0.92), 1.0),
            (1.35, GOLD_WHITE_F, 0.98),
            (2.5, GOLD_BRIGHT_F, 0.72),
            (4.4, (0.92, 0.62, 0.22), 0.28),
            (6.4, (0.78, 0.44, 0.12), 0.0),
        ])
        for ang, length, hw in ((0, 4.6, 0.62), (math.pi, 4.6, 0.62), (math.pi / 2, 4.1, 0.55), (-math.pi / 2, 4.1, 0.55)):
            cell.add((1.0, 0.96, 0.80), ray_mask(X, Y, 8.0, 8.0, ang, length, hw, taper=1.3, edge=0.4) * 0.7)
        cell.add((1.0, 1.0, 0.92), np.exp(-(np.hypot(X - 8.0, Y - 8.0) / 1.15) ** 2) * 0.9)
    elif shape == 1:
        # rising mote with soft wisp tail streaming downward
        _gold_halo(cell, 7.9, 6.2, 4.0, 0.95)
        dy = Y - 6.4
        wn = value_noise(dy * 0.5 + 1.3, 0.4, 31)
        width = 0.75 + 1.15 * np.clip(dy / 7.2, 0.0, 1.0) ** 1.1
        cx_t = 7.9 + 0.55 * np.sin(dy * 0.55 + 0.5) * np.clip(dy / 6.0, 0, 1)
        tail = np.exp(-((X - cx_t) / width) ** 2) * smoothstep(8.2, 0.8, Y) * smoothstep(6.0, 7.0, Y) * (0.72 + 0.28 * wn)
        tail = tail * np.clip(1.0 - (dy - 0.4) / 6.8, 0.0, 1.0) ** 0.9
        cell.add((1.0, 0.72, 0.28), tail * 0.62)
        cell.add(GOLD_BRIGHT_F, np.exp(-((X - cx_t) / (width * 0.42 + 0.15)) ** 2) * tail * 0.55)
        radial_stops(cell, 7.9, 6.2, [
            (0.0, (1.0, 0.99, 0.92), 1.0),
            (1.1, GOLD_WHITE_F, 0.98),
            (2.0, GOLD_BRIGHT_F, 0.72),
            (3.7, (0.94, 0.68, 0.26), 0.25),
            (5.8, (0.80, 0.48, 0.14), 0.0),
        ])
        for ang, length, hw in ((0, 3.5, 0.5), (math.pi, 3.5, 0.5), (math.pi / 2, 3.0, 0.46), (-math.pi / 2, 3.3, 0.46)):
            cell.add((1.0, 0.96, 0.80), ray_mask(X, Y, 7.9, 6.2, ang, length, hw, taper=1.3, edge=0.4) * 0.62)
        cell.add((1.0, 1.0, 0.92), np.exp(-(np.hypot(X - 7.9, Y - 6.2) / 1.0) ** 2) * 0.9)
    elif shape == 2:
        # radiant mote with luminous halo ring
        _gold_halo(cell, 8.0, 8.0, 5.2, 1.1)
        d = np.hypot(X - 8.0, Y - 8.0)
        th = np.arctan2(Y - 8.0, X - 8.0)
        ring = np.exp(-((d - 4.15) / 0.62) ** 2) * (0.72 + 0.28 * np.cos(4 * th + 0.6))
        cell.add(GOLD_BRIGHT_F, ring * 0.68)
        cell.add(GOLD_WHITE_F, np.exp(-((d - 4.15) / 0.32) ** 2) * (0.5 + 0.5 * np.cos(4 * th + 0.6)) * 0.45)
        radial_stops(cell, 8.0, 8.0, [
            (0.0, (1.0, 0.99, 0.93), 1.0),
            (1.5, GOLD_WHITE_F, 0.99),
            (2.7, GOLD_BRIGHT_F, 0.74),
            (4.4, (0.94, 0.66, 0.24), 0.22),
            (6.2, (0.80, 0.46, 0.12), 0.0),
        ])
        for ang, length, hw in ((math.pi / 4, 5.0, 0.52), (3 * math.pi / 4, 5.0, 0.52),
                                (-math.pi / 4, 5.0, 0.52), (-3 * math.pi / 4, 5.0, 0.52)):
            cell.add((1.0, 0.96, 0.80), ray_mask(X, Y, 8.0, 8.0, ang, length, hw, taper=1.35, edge=0.38) * 0.72)
        cell.add((1.0, 1.0, 0.94), np.exp(-(d / 1.25) ** 2) * 0.95)
    else:
        # small constellation of distinct soul motes with glints
        _gold_halo(cell, 8.0, 8.0, 4.6, 0.42)
        motes = [(4.4, 4.9, 1.0, 0.97), (11.4, 5.4, 0.78, 0.88), (7.9, 11.4, 1.12, 1.0), (12.1, 11.4, 0.42, 0.8), (3.6, 10.6, 0.4, 0.78), (12.7, 2.6, 0.32, 0.72)]
        for mx, my, mr, ma in motes:
            radial_stops(cell, mx, my, [
                (0.0, (1.0, 0.99, 0.93), ma),
                (mr * 0.66, GOLD_WHITE_F, ma * 0.97),
                (mr * 1.35, GOLD_BRIGHT_F, ma * 0.60),
                (mr * 2.05, (0.92, 0.62, 0.22), ma * 0.14),
                (mr * 2.7, (0.78, 0.44, 0.12), 0.0),
            ])
        for (mx, my, mr, ma), ang0 in (((4.4, 4.9, 1.0, 0.97), 0.15), ((7.9, 11.4, 1.12, 1.0), 0.72), ((11.4, 5.4, 0.78, 0.88), 0.4)):
            for ang in (ang0, ang0 + math.pi / 2, ang0 + math.pi, ang0 + 3 * math.pi / 2):
                cell.add((1.0, 0.95, 0.78), ray_mask(X, Y, mx, my, ang, mr * 2.6, 0.42, taper=1.45, edge=0.36) * 0.62 * ma)
        for mx, my, mr, ma in motes:
            cell.add((1.0, 1.0, 0.94), np.exp(-(np.hypot(X - mx, Y - my) / (mr * 0.62)) ** 2) * ma * 0.85)
    return cell


def draw_estus(shape):
    cell = Cell(16, 4)
    X, Y = cell.X, cell.Y
    if shape == 0:
        # glowing amber orb with glassy highlight
        d = np.hypot(X - 8.0, Y - 8.0)
        cell.add((1.0, 0.56, 0.14), np.exp(-(d / 4.4) ** 2) * 0.38)
        radial_stops(cell, 8.0, 8.0, [
            (0.0, (1.0, 0.99, 0.88), 1.0),
            (1.15, (1.0, 0.93, 0.62), 0.98),
            (2.25, EMBER_BRIGHT_F, 0.95),
            (3.15, (0.98, 0.52, 0.14), 0.82),
            (4.1, (0.80, 0.28, 0.07), 0.34),
            (6.3, (0.72, 0.20, 0.05), 0.0),
        ])
        spec = np.exp(-(np.hypot(X - 6.75, Y - 6.75) / 0.72) ** 2 * 1.4) * 0.78
        cell.add((1.0, 0.99, 0.9), spec)
    elif shape == 1:
        # rising warm amber droplet (tip up)
        sdf = sd_circle(X, Y, 8.0, 9.9, 2.75)
        for dy_, rr in ((1.35, 2.3), (2.45, 1.8), (3.45, 1.22), (4.3, 0.62)):
            sdf = np.minimum(sdf, sd_circle(X, Y, 8.0, 9.9 - dy_, rr))
        d = np.hypot(X - 8.0, Y - 9.2)
        cell.add((1.0, 0.58, 0.15), np.exp(-(d / 4.3) ** 2) * 0.36)
        cols = ((0.72, 0.24, 0.05), (1.0, 0.64, 0.18), (1.0, 0.84, 0.42), (1.0, 0.98, 0.86))
        paint_shaded_sdf(cell, sdf, 8.0, 9.4, 3.3, cols, alpha=0.97, edge=0.5,
                         spec=[(7.0, 9.05, 0.82, 0.8), (7.6, 6.2, 0.38, 0.45)])
        m = sdf_mask(sdf, 0.5)
        cell.add((1.0, 0.92, 0.58), m * np.exp(-(np.hypot(X - 8.0, Y - 9.4) / 1.9) ** 2) * 0.34)
    elif shape == 2:
        # radiant four-point healing sparkle
        d = np.hypot(X - 8.0, Y - 8.0)
        cell.add((1.0, 0.58, 0.16), np.exp(-(d / 4.2) ** 2) * 0.42)
        rays = [
            (math.pi / 2, 6.8, 1.02), (-math.pi / 2, 6.0, 0.96),
            (math.pi, 5.4, 0.9), (0.0, 5.4, 0.9),
            (math.pi / 4, 2.7, 0.42), (3 * math.pi / 4, 2.7, 0.42),
            (-math.pi / 4, 2.7, 0.42), (-3 * math.pi / 4, 2.7, 0.42),
        ]
        for ang, length, hw in rays:
            cell.add((1.0, 0.60, 0.17), ray_mask(X, Y, 8.0, 8.0, ang, length * 1.06, hw * 2.0, taper=1.3, edge=1.0) * 0.32)
        for ang, length, hw in rays:
            cell.add((1.0, 0.93, 0.64), ray_mask(X, Y, 8.0, 8.0, ang, length, hw, taper=1.15, edge=0.4) * 0.92)
        for ang, length, hw in rays[:4]:
            cell.add((1.0, 0.99, 0.90), ray_mask(X, Y, 8.0, 8.0, ang, length * 0.88, hw * 0.5, taper=1.15, edge=0.36) * 0.75)
        cell.add((1.0, 0.99, 0.9), np.exp(-(d / 1.5) ** 2) * 0.95)
    else:
        # cluster: small amber orb + plus sparkles + specks
        d0 = np.hypot(X - 6.0, Y - 9.6)
        cell.add((1.0, 0.56, 0.15), np.exp(-(d0 / 4.0) ** 2) * 0.30)
        radial_stops(cell, 6.0, 9.6, [
            (0.0, (1.0, 0.99, 0.88), 1.0),
            (0.85, (1.0, 0.93, 0.62), 0.98),
            (1.65, EMBER_BRIGHT_F, 0.95),
            (2.3, (0.98, 0.52, 0.14), 0.72),
            (3.1, (0.80, 0.28, 0.07), 0.25),
            (4.6, (0.72, 0.20, 0.05), 0.0),
        ])
        cell.add((1.0, 0.99, 0.9), np.exp(-(np.hypot(X - 5.1, Y - 8.8) / 0.55) ** 2 * 1.4) * 0.75)
        for sx, sy, size, bright in ((10.9, 5.7, 2.5, 1.0), (11.3, 10.5, 1.7, 0.88), (4.8, 4.7, 1.3, 0.75), (8.2, 3.9, 1.0, 0.7)):
            dd = np.hypot(X - sx, Y - sy)
            cell.add((1.0, 0.58, 0.16), np.exp(-(dd / (size * 1.05)) ** 2) * 0.42 * bright)
            for ang, ln in ((0, size), (math.pi, size), (math.pi / 2, size * 1.15), (-math.pi / 2, size * 1.15)):
                cell.add((1.0, 0.94, 0.68), ray_mask(X, Y, sx, sy, ang, ln + 0.35, 0.42 + 0.12 * (size / 2.5), taper=1.25, edge=0.38) * 0.9 * bright)
            cell.add((1.0, 0.99, 0.9), np.exp(-(dd / (0.55 + 0.12 * size)) ** 2) * 0.9 * bright)
    return cell


def draw_dark_orb(frame):
    """4-frame swirling cursed projectile orb (indices 28..31)."""
    cell = Cell(16, 4)
    X, Y = cell.X, cell.Y
    cx = cy = 8.0
    dx = X - cx
    dy = Y - cy
    r = np.hypot(dx, dy)
    th = np.arctan2(dy, dx)

    halo_r = [6.7, 7.0, 6.9, 6.6][frame]
    halo_a = [0.62, 0.86, 0.78, 0.60][frame]
    core_r = [2.85, 3.05, 3.0, 2.8][frame]
    ring_r = [3.45, 3.72, 3.55, 3.3][frame]
    spin = frame * (math.pi / 2.0) + 0.45
    pulse = [0.9, 1.0, 0.96, 0.84][frame]

    # 1) soft violet outer halo behind everything
    radial_stops(cell, cx, cy, [
        (0.0, (0.34, 0.16, 0.62), 0.88 * halo_a),
        (core_r + 0.5, (0.42, 0.20, 0.74), 0.72 * halo_a),
        (core_r + 1.9, (0.52, 0.26, 0.86), 0.44 * halo_a),
        (halo_r * 0.78, (0.36, 0.16, 0.62), 0.20 * halo_a),
        (halo_r, (0.22, 0.09, 0.40), 0.0),
    ], mode="over")
    cell.add((0.50, 0.26, 0.92), np.exp(-(r / (halo_r * 0.52)) ** 2) * 0.34 * halo_a)

    # 2) outer broken thin violet ring (counter-rotating)
    ring_a = np.exp(-((r - halo_r * 0.80) / 0.52) ** 2)
    ring_gap = 0.45 + 0.55 * smoothstep(-0.15, 0.35, np.sin(3.0 * (th + spin * 0.9) + 0.8))
    cell.add(CURSE_BRIGHT_F, ring_a * ring_gap * 0.55 * halo_a)

    # 2b) wispy outer swirl trails spiralling out from the ring
    for trail in range(2):
        t0 = spin * (1.0 if trail == 0 else -0.8) + trail * 2.35
        rel_t = (th - t0) % TAU
        rad_t = ring_r + 0.75 + 1.25 * np.clip(rel_t / 2.1, 0.0, 1.0)
        t_mask = smoothstep(0.0, 0.30, rel_t) * (1.0 - smoothstep(1.35, 2.45, rel_t))
        tm = np.exp(-((r - rad_t) / 0.60) ** 2) * t_mask
        cell.add((0.54, 0.30, 0.98), tm * 0.58 * pulse)

    # 3) swirling crescent arms hugging the dark core
    for arm in range(2):
        start = spin + arm * math.pi
        span_a = 2.05 - 0.25 * arm
        rel = (th - start) % TAU
        along = np.clip(rel / span_a, 0.0, 2.0)
        ang_mask = smoothstep(0.0, 0.22, rel) * (1.0 - smoothstep(span_a - 0.35, span_a, rel))
        rad_c = ring_r + 0.28 * np.sin(rel * 2.6 + 0.4)
        arm_m = np.exp(-((r - rad_c) / 0.62) ** 2) * ang_mask
        arm_glow = np.exp(-((r - rad_c) / 1.35) ** 2) * ang_mask
        cell.add((0.52, 0.28, 0.96), arm_glow * 0.42 * pulse)
        col = ramp_col(np.clip(rel / span_a, 0, 1), [
            (0.0, (0.36, 0.16, 0.70)),
            (0.45, CURSE_BRIGHT_F),
            (0.85, (0.90, 0.76, 1.0)),
            (1.0, (0.98, 0.94, 1.0)),
        ])
        cell.add(col, arm_m * 0.95 * pulse)
        # bright leading spark at the head of the swirl arm
        ha = start + span_a - 0.22
        hx = cx + rad_c * 0.0 + (ring_r - 0.02) * math.cos(ha)
        hy = cy + (ring_r - 0.02) * math.sin(ha)
        cell.add((0.96, 0.88, 1.0), np.exp(-(np.hypot(X - hx, Y - hy) / 0.78) ** 2) * 0.85 * pulse)

    # inner thin counter-swirl
    inner_rel = (th + spin * 1.5) % TAU
    inner_mask = smoothstep(0.0, 0.4, inner_rel) * (1.0 - smoothstep(3.0, 3.9, inner_rel))
    inner_ring = np.exp(-((r - (ring_r - 0.95)) / 0.4) ** 2) * inner_mask
    cell.add((0.62, 0.36, 0.98), inner_ring * 0.5 * pulse)

    # 4) dark purple-black core (over) with subtle inner gradient
    core_m = sdf_mask(r - core_r, 0.55)
    core_col = ramp_col(np.clip(r / core_r, 0.0, 1.0), [
        (0.0, (0.035, 0.012, 0.065)),
        (0.62, (0.075, 0.026, 0.135)),
        (0.88, (0.16, 0.06, 0.27)),
        (1.0, (0.24, 0.10, 0.40)),
    ])
    cell.over(core_col, core_m * 0.975)
    # swirling vortices inside the dark core (dim violet)
    for k, (r0, a0, spn, br) in enumerate(((1.25, 0.3, 1.9, 0.55), (1.95, 2.2, -1.4, 0.42))):
        sa = a0 + spin * (1.35 if k == 0 else -1.25)
        a_rel = (th - sa) % TAU
        am = smoothstep(0.0, 0.35, a_rel) * (1.0 - smoothstep(spn - 0.5, spn, a_rel))
        vm = np.exp(-((r - r0) / 0.46) ** 2) * am * core_m
        cell.add((0.52, 0.30, 0.92), vm * br * pulse)

    # 5) bright orbiting rim crescent on the core edge (back-light)
    rim_a0 = spin + 2.15
    rel_rim = (th - rim_a0) % TAU
    rim_m = np.exp(-((r - (core_r + 0.28)) / 0.58) ** 2) * smoothstep(0.0, 0.55, rel_rim) * (1.0 - smoothstep(2.1, 3.2, rel_rim))
    cell.add((0.82, 0.62, 1.0), rim_m * 0.72 * pulse)
    cell.add((0.97, 0.92, 1.0), np.exp(-((r - (core_r + 0.22)) / 0.28) ** 2) * smoothstep(0.2, 0.9, rel_rim) * (1.0 - smoothstep(1.9, 2.8, rel_rim)) * 0.55 * pulse)

    # 6) orbiting violet ember flecks
    flecks = [
        (spin + 1.15, ring_r + 1.15, 0.52, 0.85),
        (spin + math.pi + 0.65, ring_r + 0.95, 0.44, 0.75),
        (spin * 1.7 + 3.6, halo_r * 0.86, 0.4, 0.6 * halo_a),
    ]
    for ang, rr, sz, br in flecks:
        fx_ = cx + rr * math.cos(ang)
        fy_ = cy + rr * math.sin(ang)
        cell.add((0.74, 0.48, 1.0), np.exp(-(np.hypot(X - fx_, Y - fy_) / (sz * 2.4)) ** 2) * 0.45 * br)
        cell.add((0.95, 0.86, 1.0), np.exp(-(np.hypot(X - fx_, Y - fy_) / sz) ** 2) * br)
    return cell


def build_particles():
    sheet = pal.new_sheet(16, 16, 8, 4)
    layout = [
        (draw_ember_spark, draw_light_orb),    # 0..3 embers, 4..7 soft light orbs
        (draw_blood, draw_steel_spark),        # 8..11 blood, 12..15 steel impact sparks
        (draw_ash, draw_soul_mote),            # 16..19 ash, 20..23 soul motes
        (draw_estus, draw_dark_orb),           # 24..27 estus, 28..31 dark orb anim frames
    ]
    for row, (left_fn, right_fn) in enumerate(layout):
        for col in range(8):
            variant = col % 4
            fn = left_fn if col < 4 else right_fn
            pal.paste_cell(sheet, fn(variant).finish(), col, row)
    return sheet


# ---------------------------------------------------------------------------
# Effects (64x64 cells, 6 cols x 4 rows)
# ---------------------------------------------------------------------------

# --- Row 0: Parry Golden Starburst Flash -------------------------------------

def _parry_sparkles():
    rng = random.Random(9042)
    sp = []
    for _ in range(16):
        ang = rng.uniform(0, TAU)
        sf = rng.choice([1, 2, 2, 3, 3, 4])
        r0 = rng.uniform(6.0, 11.0)
        spd = rng.uniform(2.0, 3.6)
        sp.append({
            "ang": ang, "sf": sf, "r0": r0, "spd": spd,
            "life": rng.randint(2, 3), "size": rng.uniform(0.55, 1.25),
            "star": rng.random() < 0.45, "ph": rng.uniform(0, TAU),
        })
    return sp


PARRY_SPARKLES = _parry_sparkles()


def fx_parry_starburst(frame):
    cell = Cell(64, 4)
    X, Y = cell.X, cell.Y
    cx = cy = 32.0
    dx = X - cx
    dy = Y - cy
    d = np.hypot(dx, dy)
    th = np.arctan2(dy, dx)

    core_r = [2.5, 4.2, 5.2, 4.1, 2.9, 1.7][frame]
    glow_r = [10.5, 18.0, 22.0, 19.0, 14.0, 9.5][frame]
    bright = [0.85, 1.0, 1.0, 0.84, 0.60, 0.36][frame]
    ring_r = [4.4, 12.4, 19.4, 24.4, 27.0, 28.4][frame]
    ring_w = [1.5, 2.0, 1.9, 1.55, 1.15, 0.82][frame]
    ring_a = [0.55, 0.96, 1.0, 0.82, 0.56, 0.32][frame]
    card_L = [7.6, 21.0, 27.2, 26.8, 22.4, 15.0][frame]
    diag_L = [5.0, 13.6, 19.2, 19.8, 16.4, 10.0][frame]
    ray_w = [1.9, 3.0, 2.75, 1.95, 1.35, 0.9][frame]
    ray_a = [0.85, 1.0, 1.0, 0.86, 0.62, 0.34][frame]

    # layers from outside in: warm halo, rays glow, ring, rays, core
    cell.add((1.0, 0.56, 0.14), np.exp(-(d / (glow_r * 0.95)) ** 2) * 0.34 * bright)
    cell.add((1.0, 0.76, 0.30), np.exp(-(d / (glow_r * 0.52)) ** 2) * 0.42 * bright)

    # 8-point star rays: 4 long cardinal + 4 diagonal (plus thin in-between needles)
    rays = []
    for k in range(4):
        a = k * math.pi / 2
        rays.append((a, card_L, ray_w))
        rays.append((a + math.pi / 4, diag_L, ray_w * 0.74))
    if frame in (1, 2, 3):
        for k in range(4):
            a = k * math.pi / 2 + math.pi / 8
            rays.append((a, diag_L * 0.5, ray_w * 0.36))

    # soft gold ray aura
    for ang, L, hw in rays:
        m = ray_mask(X, Y, cx, cy, ang, L * 1.04, hw * 2.2, taper=1.25, edge=1.1)
        cell.add((1.0, 0.64, 0.20), m * 0.36 * ray_a)
    # crisp gold rays
    for ang, L, hw in rays:
        m = ray_mask(X, Y, cx, cy, ang, L, hw, taper=1.06, edge=0.42)
        cell.add((1.0, 0.90, 0.58), m * 0.92 * ray_a)
    # white-hot inner rays
    for ang, L, hw in rays:
        m = ray_mask(X, Y, cx, cy, ang, L * 0.9, hw * 0.48, taper=1.12, edge=0.38)
        cell.add(GOLD_WHITE_F, m * 0.86 * ray_a)
    for ang, L, hw in rays[:4]:
        m = ray_mask(X, Y, cx, cy, ang, L * 0.72, hw * 0.24, taper=1.1, edge=0.35)
        cell.add((1.0, 1.0, 1.0), m * 0.85 * ray_a)

    # expanding golden ring (breaks up in later frames)
    gap_amt = [0.0, 0.0, 0.08, 0.30, 0.55, 0.78][frame]
    ang_n = value_noise(np.cos(th) * 2.6 + 5.0, np.sin(th) * 2.6 - 2.0 + frame * 0.15, 201)
    gap_m = 1.0 - gap_amt * smoothstep(0.48, 0.78, ang_n)
    shimmer = 0.78 + 0.22 * np.cos(4.0 * th + 0.78 + frame * 0.2)
    d_ring = np.abs(d - ring_r)
    ring_soft = np.exp(-(d_ring / (ring_w * 2.6)) ** 2) * gap_m * shimmer
    ring_core = np.exp(-(d_ring / ring_w) ** 2) * gap_m * shimmer
    cell.add((1.0, 0.62, 0.20), ring_soft * 0.46 * ring_a)
    cell.add(GOLD_BRIGHT_F, ring_core * 0.88 * ring_a)
    cell.add(GOLD_WHITE_F, np.exp(-(d_ring / (ring_w * 0.46)) ** 2) * gap_m * shimmer * 0.78 * ring_a)

    # hot core flare (white-hot center + gold collar)
    collar = np.exp(-(d / (core_r * 1.8 + 0.6)) ** 2) * 0.62 * bright
    cell.add((1.0, 0.78, 0.34), collar)
    hot = np.exp(-(d / (core_r * 1.02 + 0.15)) ** 2) * 0.95 * bright
    cell.add(GOLD_WHITE_F, hot)
    cell.add((1.0, 1.0, 1.0), np.exp(-(d / (core_r * 0.62 + 0.1)) ** 2) * 0.95 * bright)

    # flying sparkles / motes
    for sp in PARRY_SPARKLES:
        age = frame - sp["sf"]
        if age < 0 or age > sp["life"]:
            continue
        t = age / sp["life"]
        rr = sp["r0"] + sp["spd"] * age * (1.0 - 0.12 * age)
        sx = cx + rr * math.cos(sp["ang"])
        sy = cy + rr * math.sin(sp["ang"])
        if not (2.5 < sx < 61.5 and 2.5 < sy < 61.5):
            continue
        a = (1.0 - t) ** 1.25 * (0.75 + 0.25 * math.sin(age * 3.0 + sp["ph"]))
        sz = sp["size"] * (1.0 - 0.3 * t)
        glow_dot(cell, sx, sy, sz, GOLD_WHITE_F, (1.0, 0.62, 0.22), a)
        if sp["star"]:
            for k in range(4):
                ang = sp["ang"] + math.pi / 4 + k * math.pi / 2
                m = ray_mask(X, Y, sx, sy, ang, sz * 4.4, sz * 0.62, taper=1.4, edge=0.36)
                cell.add(GOLD_BRIGHT_F, m * 0.65 * a)
    return cell


# --- Row 1: Ground Shockwave Ring ---------------------------------------------

def _shockwave_chunks():
    rng = random.Random(3117)
    chunks = []
    n = 11
    for k in range(n):
        ang = (k + 0.5) / n * TAU + rng.uniform(-0.18, 0.18)
        chunks.append({
            "ang": ang,
            "sf": rng.choice([0, 0, 1, 1, 1, 2, 2]),
            "lift": rng.uniform(0.75, 1.45),
            "drift": rng.uniform(0.55, 1.10),
            "size": rng.uniform(2.8, 4.0),
            "rot": rng.uniform(0, TAU),
            "spin": rng.uniform(-0.6, 0.6),
            "aspect": rng.uniform(0.52, 0.78),
        })
    return chunks


def _shockwave_embers():
    rng = random.Random(733)
    out = []
    for _ in range(30):
        ang = rng.uniform(0, TAU)
        out.append({
            "ang": ang,
            "sf": rng.choice([0, 0, 1, 1, 1, 2, 2, 2, 3, 3, 4, 4]),
            "spd": rng.uniform(0.9, 2.3),
            "lift": rng.uniform(0.35, 1.35),
            "life": rng.randint(2, 4),
            "size": rng.uniform(0.55, 1.15),
            "ph": rng.uniform(0, TAU),
        })
    return out


SHOCK_RX = [7.8, 13.6, 19.0, 23.6, 26.8, 28.8]
SHOCK_CHUNKS = _shockwave_chunks()
SHOCK_EMBERS = _shockwave_embers()


def _draw_stone_chunk(cell, cx, cy, hx, hy, ang, alpha, ember=1.0):
    X, Y = cell.X, cell.Y
    sdf = sd_box_rot(X, Y, cx, cy, hx, hy, ang)
    # irregular silhouette: round one side, chip a corner
    sdf = np.minimum(sdf, sd_circle(X, Y, cx, cy, hy * 1.12))
    bite_x = cx + hx * 0.82 * math.cos(ang + 0.85)
    bite_y = cy + hx * 0.82 * math.sin(ang + 0.85)
    sdf = np.maximum(sdf, -sd_circle(X, Y, bite_x, bite_y, hx * 0.42))
    # crisp dark outline
    cell.over((0.055, 0.04, 0.045), sdf_mask(sdf - 0.55, 0.4) * min(1.0, alpha) * 0.82)
    m = sdf_mask(sdf, 0.5)
    g = ((X - cx) * (-0.55) + (Y - cy) * (-0.83)) / max(1e-3, math.hypot(hx, hy))
    g = np.clip(g, -1.0, 1.0)
    col = ramp_col((g + 1.0) * 0.5, [
        (0.0, (0.18, 0.13, 0.11)),
        (0.36, (0.38, 0.30, 0.25)),
        (0.72, (0.64, 0.53, 0.42)),
        (1.0, (0.90, 0.78, 0.60)),
    ])
    cell.over(col, m * alpha)
    under = np.clip(((X - cx) * 0.12 + (Y - cy) * 0.95) / max(1e-3, hy * 1.25), 0.0, 1.0)
    cell.add((1.0, 0.56, 0.16), m * under * under * 0.52 * ember * alpha)
    cell.add((1.0, 0.84, 0.44), m * np.exp(-((sdf + 0.55) / 0.55) ** 2) * under * 0.25 * ember * alpha)


def fx_ground_shockwave(frame):
    cell = Cell(64, 4)
    X, Y = cell.X, cell.Y
    cx, cy, k = 32.0, 37.0, 0.56
    rx = SHOCK_RX[frame]
    bright = [0.95, 1.0, 1.0, 0.88, 0.68, 0.46][frame]
    w_core = [1.25, 1.35, 1.22, 1.02, 0.82, 0.62][frame]
    w_glow = [4.2, 4.8, 4.4, 3.6, 2.9, 2.3][frame]
    gap_amt = [0.0, 0.04, 0.14, 0.34, 0.58, 0.78][frame]

    dx = X - cx
    dy = (Y - cy) / k
    e = np.hypot(dx, dy)          # e-space radius (x units)
    th = np.arctan2(dy, dx)

    ang_n = value_noise(np.cos(th) * 2.6 + 4.0, np.sin(th) * 2.6 - 1.0 + frame * 0.10, 301)
    gap_m = 1.0 - gap_amt * smoothstep(0.44, 0.76, ang_n)
    ang_mod = 0.80 + 0.20 * ang_n

    # wobbly cracked-ring radius
    R_eff = rx + 0.55 * (ang_n - 0.5) + 0.30 * np.sin(7.0 * th + 1.3 + frame * 0.3)
    d = e - R_eff

    # 1) scorched ground inside the ring
    sn = fbm(X * 0.11 + 3.1, Y * 0.18 - 2.0, 313, octaves=2)
    scorch = smoothstep(R_eff + 1.2, R_eff - 1.3, e) * (0.55 + 0.45 * smoothstep(R_eff - 9.0, R_eff - 1.0, e))
    cell.over((0.17, 0.09, 0.06), scorch * (0.22 + 0.18 * sn) * [1.0, 1.0, 0.95, 0.85, 0.70, 0.50][frame])

    # 2) kicked-up grey-brown dust skirt hugging the wave
    dust_n = fbm(X * 0.15 + 0.7, Y * 0.23 + frame * 0.12, 317, octaves=3)
    dust_band = np.exp(-((d + 1.4) / 4.0) ** 2)
    dust_a = dust_band * (0.30 + 0.70 * dust_n) * [0.50, 0.80, 0.84, 0.72, 0.56, 0.38][frame]
    dust_col = ramp_col(np.clip((d + 4.3) / 4.3, 0.0, 1.0), [
        (0.0, (0.33, 0.25, 0.21)),
        (0.55, (0.55, 0.45, 0.37)),
        (1.0, (0.82, 0.68, 0.52)),
    ])
    cell.over(dust_col, np.clip(dust_a * 0.95, 0.0, 0.78))

    # 3) outer shock ripple on early frames
    if frame <= 2:
        sh_r = rx + 2.4 + 0.7 * frame
        d_sh = e - sh_r
        sh_a = [0.40, 0.60, 0.46][frame]
        cell.add(GOLD_BRIGHT_F, np.exp(-(d_sh / 0.72) ** 2) * 0.62 * sh_a)
        cell.add((1.0, 0.58, 0.18), np.exp(-(d_sh / 1.9) ** 2) * 0.34 * sh_a)

    # 4) warm ember body of the wave
    body_band = np.exp(-((d + 1.4) / 2.0) ** 2) * gap_m
    cell.add((1.0, 0.40, 0.08), body_band * 0.50 * bright)
    cell.add((1.0, 0.64, 0.20), np.exp(-((d + 0.6) / 2.7) ** 2) * 0.44 * bright)

    # 5) cracked stone slab ring segments riding the wave
    seg_n = 14
    seg = th / TAU * seg_n
    seg_id = np.floor(seg).astype(np.int64)
    seg_f = seg - np.floor(seg)
    seg_end = smoothstep(0.055, 0.14, seg_f) * (1.0 - smoothstep(0.86, 0.945, seg_f))
    h1 = _hash2(seg_id, np.zeros_like(seg_id), 401)
    present = smoothstep(0.10, 0.20, h1)
    h2 = _hash2(seg_id, np.ones_like(seg_id), 409)
    per_seg_off = (h2 - 0.5) * 1.2
    d_seg = d + per_seg_off + 1.65
    slab_t = 1.55 + 0.38 * (h1 - 0.5)
    slab = 1.0 - smoothstep(slab_t - 0.55, slab_t + 0.40, np.abs(d_seg))
    stone_a = slab * seg_end * present * [0.95, 1.0, 0.95, 0.80, 0.55, 0.30][frame]
    stone_heat = np.clip((d_seg / np.maximum(slab_t, 0.3) + 1.0) * 0.5 + 0.20 * (h2 - 0.5) + 0.14 * (sn - 0.5), 0.0, 1.0)
    stone_col = ramp_col(stone_heat, [
        (0.0, (0.19, 0.13, 0.11)),
        (0.32, (0.41, 0.33, 0.27)),
        (0.68, (0.65, 0.54, 0.43)),
        (1.0, (0.90, 0.78, 0.58)),
    ])
    # dark seams between the slabs first, then the stone faces
    seam = (1.0 - seg_end) * (1.0 - smoothstep(slab_t * 0.55, slab_t + 0.45, np.abs(d_seg))) * present
    cell.over((0.07, 0.045, 0.05), seam * 0.62 * [0.85, 0.95, 0.85, 0.65, 0.42, 0.22][frame])
    cell.over(stone_col, stone_a)
    # ember glow seeping from under the slabs
    under_glow = np.exp(-((d_seg - slab_t * 0.85) / 0.75) ** 2) * seg_end * present
    cell.add((1.0, 0.58, 0.18), under_glow * 0.42 * bright)

    # 6) blazing white-gold leading rim
    glow = np.exp(-(d / w_glow) ** 2) * ang_mod * gap_m
    cell.add((1.0, 0.42, 0.08), glow * 0.52 * bright)
    cell.add((1.0, 0.70, 0.26), np.exp(-(d / (w_core * 2.1)) ** 2) * ang_mod * gap_m * 0.62 * bright)
    cell.add(EMBER_CORE_F, np.exp(-(d / w_core) ** 2) * ang_mod * gap_m * 0.96 * bright)
    cell.add((1.0, 0.99, 0.90), np.exp(-(d / (w_core * 0.46)) ** 2) * ang_mod * gap_m * 0.86 * bright)

    # 7) glowing jagged ground cracks splitting inward from the rim
    if frame <= 4:
        crack_specs = [(-2.98, 5.4), (-2.48, 3.9), (-1.94, 5.0), (-1.36, 3.6), (-0.82, 4.6),
                       (-0.22, 5.2), (0.40, 3.8), (0.96, 4.8), (1.52, 3.7), (2.14, 5.0), (2.74, 4.4)]
        crack_a = [0.85, 1.0, 1.0, 0.80, 0.55][min(frame, 4)]
        total = np.zeros_like(X)
        for ang, length in crack_specs:
            bend = 0.18 * np.sin(e * 2.0 + ang * 5.0)
            lateral = e * np.abs(((th - ang + bend) + math.pi) % TAU - math.pi)
            len_f = length * (1.0 - 0.07 * frame) * rx / 19.0 if rx < 19 else length * (1.0 - 0.05 * frame)
            len_f = max(1.6, min(length, len_f))
            radial = smoothstep(R_eff - len_f * 1.06, R_eff - len_f, e) * (1.0 - smoothstep(R_eff - 0.6, R_eff - 0.1, e))
            width = 0.62 + 0.26 * (R_eff - e) / max(len_f, 1.0)
            line = np.exp(-(lateral / width) ** 2)
            total = np.maximum(total, line * radial)
        cell.add((1.0, 0.52, 0.14), total * 0.70 * crack_a)
        cell.add((1.0, 0.84, 0.44), total * 0.55 * crack_a)
        cell.add((1.0, 0.99, 0.86), total * np.exp(-((e - R_eff + 0.9) / 1.5) ** 2) * 0.55 * crack_a)

    # 8) kicked-up glowing stone chunks (physical debris, over)
    for c in SHOCK_CHUNKS:
        age = frame - c["sf"]
        if age < 0 or age > 3:
            continue
        fade_c = (1.0 - age / 3.7) ** 1.05
        e_c = SHOCK_RX[c["sf"]] + 0.4 + age * c["drift"]
        ca_, sa_ = math.cos(c["ang"]), math.sin(c["ang"])
        px = cx + e_c * ca_
        py = cy + k * e_c * sa_ - c["lift"] * (age ** 1.25) * 1.75
        if not (3.5 < px < 60.5 and 3.5 < py < 60.5):
            continue
        sz = c["size"] * (1.0 - 0.12 * age)
        _draw_stone_chunk(cell, px, py, sz * 1.12, sz * c["aspect"], c["rot"] + c["spin"] * age, min(1.0, fade_c * 1.2), ember=bright)

    # 9) embers & sparks thrown outward
    for sp in SHOCK_EMBERS:
        age = frame - sp["sf"]
        if age < 0 or age > sp["life"]:
            continue
        t = age / sp["life"]
        e_e = SHOCK_RX[sp["sf"]] + 0.8 + sp["spd"] * age
        ex = cx + e_e * math.cos(sp["ang"])
        ey = cy + k * e_e * math.sin(sp["ang"]) - sp["lift"] * age * (0.55 + 0.32 * age)
        if not (2.0 < ex < 62.0 and 2.0 < ey < 62.0):
            continue
        a = (1.0 - t) ** 1.05 * (0.78 + 0.22 * math.sin(age * 2.8 + sp["ph"])) * (0.65 + 0.35 * bright)
        sz = sp["size"] * (1.0 - 0.22 * t)
        tx = ex - math.cos(sp["ang"]) * sp["spd"] * 0.62
        ty = ey - k * math.sin(sp["ang"]) * sp["spd"] * 0.62 + sp["lift"] * age * 0.28
        glow_capsule(cell, ex, ey, tx, ty, sz, EMBER_CORE_F, (1.0, 0.48, 0.12), a)
    return cell


# --- Row 2: Fire Pillar / Ground Flame Eruption -------------------------------

def _pillar_embers():
    rng = random.Random(6061)
    out = []
    for _ in range(60):
        out.append({
            "sf": rng.choice([0, 1, 1, 2, 2, 2, 2, 3, 3, 3, 3, 4, 4, 4, 4, 5, 5]),
            "x0": rng.uniform(-9.5, 9.5),
            "vy": rng.uniform(2.2, 4.6),
            "vx": rng.uniform(-1.3, 1.3),
            "life": rng.randint(2, 4),
            "size": rng.uniform(0.85, 1.6),
            "ph": rng.uniform(0, TAU),
            "kind": rng.choice(["ember", "ember", "spark"]),
        })
    return out


PILLAR_BASE_Y = 56.5
PILLAR_H = [15.0, 31.0, 43.0, 44.0, 35.0, 21.0]
PILLAR_EMBERS = _pillar_embers()


def fx_fire_pillar(frame):
    cell = Cell(64, 4)
    X, Y = cell.X, cell.Y
    cx = 32.0
    base_y = PILLAR_BASE_Y

    H = PILLAR_H[frame]
    base_w = [10.5, 13.0, 15.2, 14.8, 12.8, 10.8][frame]
    core_w = [2.2, 3.2, 3.8, 3.6, 2.9, 2.0][frame]
    inten = [0.92, 1.0, 1.0, 0.97, 0.84, 0.62][frame]

    h = base_y - Y                      # height above ground (px)
    hn = h / H

    # swaying flame axis
    hpos = np.clip(h, 0.0, 64.0)
    sway = (hpos / 42.0) ** 1.3 * (2.8 * np.sin(hpos * 0.16 - frame * 0.62 + 0.4) + 1.3 * np.sin(hpos * 0.34 + frame * 0.85))
    axis = cx + sway
    dx = X - axis
    dx0 = X - cx

    # scrolling turbulence (features travel upward as frames advance)
    n_big = fbm(X * 0.14 + 2.3, h * 0.072 - frame * 0.44, 21, octaves=3)
    n_med = fbm(X * 0.30 - 1.1, h * 0.130 - frame * 0.74, 33, octaves=2)
    n_fine = value_noise(X * 0.56 + 5.4, h * 0.20 - frame * 1.02, 47)
    streak = 0.62 * value_noise(X * 0.34 + 4.2, h * 0.046 - frame * 0.30, 53) + 0.38 * value_noise(X * 0.68 - 2.0, h * 0.075 - frame * 0.46, 59)

    # horizontal width profile: flared base, billowing mid, tapering top
    base_flare = 0.62 + 0.38 * smoothstep(-3.0, 6.0, h)
    top_taper = 1.0 - 0.42 * smoothstep(H * 0.28, H, h)
    bulge = 0.78 + 0.42 * n_big
    W = np.maximum(base_w * base_flare * top_taper * bulge, 1.6)

    hclip = np.clip(hn, 0.0, 1.2)
    q = np.abs(dx) / W + 0.42 * (n_med - 0.5) * (0.25 + 0.75 * hclip) + 0.20 * (n_fine - 0.5)
    col = smoothstep(1.20, 0.26, q)

    # ragged licking top edge: several tongues of different heights
    top_n = 0.55 * value_noise(X * 0.24 + 3.0, frame * 0.55, 61) + 0.45 * value_noise(X * 0.52 - 2.0, frame * 1.0 + 1.0, 67)
    top_h = np.clip(0.50 + 0.60 * top_n, 0.36, 1.08)
    venv = smoothstep(-0.06, 0.09, hn) * (1.0 - smoothstep(top_h * 0.88, top_h * 1.03, hn))

    turb = 0.30 * n_big + 0.24 * n_med + 0.14 * n_fine + 0.32 * streak
    carve = smoothstep(0.22, 0.56, turb + 0.30 * streak - 0.16 * hn + 0.22 * (1.0 - np.clip(q, 0.0, 1.0)))
    density = col * venv * (0.14 + 0.98 * carve) * (0.86 + 0.24 * streak) * (1.0 - 0.14 * np.clip(hn, 0.0, 1.0))

    # --- wide warm halo behind the column -------------------------------
    halo_env = smoothstep(-0.05, 0.08, hn) * (1.0 - smoothstep(0.50, 1.02, hn))
    halo = np.exp(-(np.abs(dx) / (W * 1.30 + 4.5)) ** 2) * halo_env * inten
    cell.add((0.95, 0.34, 0.07), halo * 0.42)
    cell.add((1.0, 0.54, 0.15), np.exp(-(np.abs(dx) / (W * 0.80 + 2.0)) ** 2) * halo_env * inten * 0.30)

    # --- outer licking flame layer (deep orange tongues, wider than body) -
    q_out = np.abs(dx) / (W * 1.26 + 2.0) + 0.52 * (n_med - 0.5) + 0.34 * (streak - 0.5) + 0.24 * (n_fine - 0.5)
    out_col = smoothstep(1.04, 0.34, q_out)
    out_top_n = 0.52 * value_noise(X * 0.30 - 1.0, frame * 0.78 + 3.0, 69) + 0.48 * value_noise(X * 0.62 + 2.0, frame * 1.3 + 5.0, 71)
    out_top = np.clip(0.55 + 0.52 * out_top_n, 0.36, 1.06)
    out_venv = smoothstep(-0.06, 0.10, hn) * (1.0 - smoothstep(out_top * 0.84, out_top * 1.03, hn))
    out_d = out_col * out_venv * smoothstep(0.32, 0.66, 0.52 * streak + 0.34 * n_fine + 0.22 * n_med + 0.10 * n_big)
    out_col_ramp = ramp_col(np.clip(out_d * 1.22, 0.0, 1.0), [
        (0.00, (0.40, 0.055, 0.025)),
        (0.40, (0.82, 0.19, 0.045)),
        (0.70, (0.99, 0.42, 0.09)),
        (1.00, (1.00, 0.70, 0.24)),
    ])
    cell.over(out_col_ramp, smoothstep(0.08, 0.40, out_d) * inten * 0.90)

    # --- ground burst flare at the base ----------------------------------
    burst_a = [1.0, 0.95, 0.85, 0.70, 0.55, 0.38][frame]
    fl = np.exp(-((dx0 / (base_w * 1.65)) ** 2 + ((Y - (base_y - 1.0)) / 3.4) ** 2) * 1.1)
    cell.add((1.0, 0.42, 0.09), fl * 0.68 * burst_a)
    cell.add(EMBER_BRIGHT_F, np.exp(-((dx0 / (base_w * 0.98)) ** 2 + ((Y - (base_y - 1.2)) / 2.1) ** 2) * 1.2) * 0.64 * burst_a)
    cell.add((1.0, 0.98, 0.84), np.exp(-((dx0 / (base_w * 0.44 + 1.2)) ** 2 + ((Y - (base_y - 1.4)) / 1.5) ** 2) * 1.3) * 0.78 * burst_a)

    # --- main flame body (over) ------------------------------------------
    heat = np.clip(density * 0.84 + 0.12 * (1.0 - np.clip(q, 0.0, 1.0)) - 0.15 * hn + 0.16 * (n_med - 0.5), 0.0, 1.2)
    fire_stops = [
        (0.00, (0.38, 0.055, 0.025)),
        (0.22, (0.74, 0.16, 0.04)),
        (0.42, (0.96, 0.34, 0.07)),
        (0.60, (1.00, 0.56, 0.13)),
        (0.78, (1.00, 0.80, 0.32)),
        (0.92, (1.00, 0.94, 0.66)),
        (1.00, (1.00, 0.99, 0.88)),
    ]
    cell.over(ramp_col(heat, fire_stops), smoothstep(0.10, 0.46, density) * inten * 0.95)

    # --- blazing inner core ----------------------------------------------
    Wc = core_w * (0.62 + 0.38 * smoothstep(-2.0, 6.0, h)) * (1.0 - 0.60 * smoothstep(H * 0.24, H, h)) * (0.90 + 0.10 * np.sin(h * 0.30 - frame * 0.8))
    Wc = np.maximum(Wc, 0.4)
    qc = np.abs(dx - 0.10 * sway) / Wc + 0.56 * (n_med - 0.5) * np.clip(hn, 0.0, 1.0) + 0.24 * (n_fine - 0.5)
    core_top = 0.42 + 0.26 * n_big + 0.12 * n_med
    core_env = smoothstep(0.03, 0.13, hn) * (1.0 - smoothstep(core_top - 0.10, core_top + 0.10, hn))
    core = smoothstep(1.06, 0.05, qc) * core_env * (0.66 + 0.34 * smoothstep(0.2, 0.7, turb))
    core *= smoothstep(0.05, 0.34, density + 0.16 * core_env)
    cell.add((1.0, 0.68, 0.22), core * 0.34 * inten)
    cell.add(EMBER_CORE_F, core ** 1.45 * 0.44 * inten)
    cell.add((1.0, 1.0, 0.92), core ** 2.7 * 0.46 * inten)

    # luminous gold combustion edges around tongues
    edge_halo = smoothstep(0.16, 0.40, density) * (1.0 - smoothstep(0.40, 0.66, density)) * (0.40 + 0.60 * turb)
    cell.add((1.0, 0.62, 0.18), edge_halo * 0.32 * inten)

    # --- embers & rising sparks ------------------------------------------
    for sp in PILLAR_EMBERS:
        age = frame - sp["sf"]
        if age < 0 or age > sp["life"]:
            continue
        t = age / sp["life"]
        ex = cx + sp["x0"] * (1.0 + 0.32 * age) + sp["vx"] * age + 1.1 * math.sin(age * 1.15 + sp["ph"])
        ey = base_y - 3.0 - sp["vy"] * age * (0.72 + 0.28 * (age + 1))
        if not (2.2 < ex < 61.8 and 2.2 < ey < 61.8):
            continue
        a = (1.0 - t) ** 1.05 * inten * (0.78 + 0.22 * math.sin(age * 2.9 + sp["ph"]))
        sz = sp["size"] * (1.0 - 0.25 * t)
        tx = ex - sp["vx"] * 0.6
        ty = ey + (2.2 + 0.7 * sp["vy"]) * 0.9
        if sp["kind"] == "spark":
            glow_capsule(cell, ex, ey, tx, ty, sz, EMBER_CORE_F, (1.0, 0.50, 0.13), a)
        else:
            glow_capsule(cell, ex, ey, tx, ty, sz, (1.0, 0.88, 0.52), (1.0, 0.38, 0.08), a)
    return cell


# --- Row 3: Dark Magic Burst / Blood Ring -------------------------------------

def _dark_burst_spikes():
    rng = random.Random(8821)
    out = []
    n = 12
    for k in range(n):
        ang = (k + 0.5) / n * TAU + rng.uniform(-0.18, 0.18)
        out.append({
            "ang": ang,
            "len_scale": rng.uniform(0.70, 1.0),
            "wid": rng.uniform(0.072, 0.125),       # half-angle at base (rad)
            "bend": rng.uniform(-0.80, 0.80),
            "tint": rng.uniform(0.0, 1.0),
            "phase": rng.uniform(0, TAU),
        })
    return out


def _dark_burst_sparks():
    rng = random.Random(4410)
    out = []
    for _ in range(22):
        out.append({
            "ang": rng.uniform(0, TAU),
            "sf": rng.choice([0, 1, 1, 2, 2, 2, 3, 3, 3, 4, 4]),
            "spd": rng.uniform(1.1, 2.5),
            "life": rng.randint(2, 4),
            "size": rng.uniform(0.55, 1.2),
            "kind": rng.choice(["violet", "violet", "violet", "blood", "blood"]),
            "ph": rng.uniform(0, TAU),
        })
    return out


DARK_SPIKES = _dark_burst_spikes()
DARK_SPARKS = _dark_burst_sparks()


def fx_dark_burst(frame):
    cell = Cell(64, 4)
    X, Y = cell.X, cell.Y
    cx = cy = 32.0
    dx = X - cx
    dy = Y - cy
    r = np.hypot(dx, dy)
    th = np.arctan2(dy, dx)

    R = [5.8, 12.0, 19.0, 24.2, 27.0, 28.4][frame]
    bright = [0.90, 1.0, 1.0, 0.88, 0.66, 0.42][frame]
    ring_w = [1.45, 1.75, 1.65, 1.32, 1.02, 0.76][frame]
    dark_fill = [0.92, 0.86, 0.66, 0.44, 0.26, 0.12][frame]
    mist_f = [0.35, 0.42, 0.52, 0.72, 0.86, 0.72][frame]
    spike_gate = [0.40, 0.95, 1.0, 0.82, 0.58, 0.32][frame]
    tip_target = [8.2, 21.2, 28.4, 28.8, 28.6, 28.6][frame]

    # organic wobbling ring radius
    wob_n = value_noise(np.cos(th) * 2.1 + 4.7, np.sin(th) * 2.1 + frame * 0.3, 41)
    wob = (wob_n - 0.5) * (1.5 + 0.35 * frame) + 0.90 * np.sin(3.0 * th + frame * 0.75 + 0.5)
    R_eff = R + wob
    d = r - R_eff

    # slow morphing smoke & swirl fields
    cloud = fbm(X * 0.088 + 2.0 + frame * 0.10, Y * 0.088 - 1.0 - frame * 0.07, 17, octaves=3)
    cloud2 = fbm(np.cos(th) * 3.3 + 1.3 - frame * 0.22, np.sin(th) * 3.3 + 2.1 + frame * 0.16, 63, octaves=2)

    # --- 1) violet cursed outer aura -------------------------------------
    aura_band = np.exp(-((d + 0.5) / 4.8) ** 2) * (0.30 + 0.55 * cloud2)
    cell.add((0.40, 0.12, 0.62), aura_band * 0.46 * bright)
    cell.add((0.60, 0.28, 0.95), np.exp(-((d + 0.1) / 2.2) ** 2) * 0.26 * bright)

    # --- 2) dark smoke-black interior with crimson swirl -----------------
    if dark_fill > 0.02:
        swirl = fbm(np.cos(th + r * 0.10 + frame * 0.32) * 2.3 + 4.0, np.sin(th + r * 0.10 + frame * 0.32) * 2.3 - 1.0, 73, octaves=2)
        inner = smoothstep(R * 1.02, R * 0.36, r + (cloud - 0.5) * 3.2)
        alpha_in = inner * (0.58 + 0.34 * (1.0 - cloud)) * dark_fill
        col_in = ramp_col(np.clip(r / max(R, 1e-3), 0.0, 1.0), [
            (0.00, (0.050, 0.014, 0.090)),
            (0.42, (0.110, 0.026, 0.165)),
            (0.76, (0.220, 0.038, 0.150)),
            (1.00, (0.330, 0.050, 0.100)),
        ])
        cell.over(col_in, alpha_in)
        veins = smoothstep(0.55, 0.76, swirl) * smoothstep(R * 0.96, R * 0.40, r) * dark_fill
        cell.over((0.62, 0.075, 0.135), veins * 0.55)
        veins_hi = smoothstep(0.66, 0.80, swirl) * smoothstep(R * 0.9, R * 0.35, r) * dark_fill
        cell.add((0.96, 0.22, 0.24), veins_hi * 0.35)

    # --- 3) dissipating purple-black mist puffs around the ring -----------
    mist_w = 2.7 + 2.8 * cloud2
    mist_band = np.exp(-((d + 0.3) / mist_w) ** 2)
    mist_m = mist_band * smoothstep(0.33, 0.63, cloud) * (0.55 + 0.45 * cloud2) * mist_f * 1.55
    outer_m = np.exp(-((d - 2.6 - 2.8 * cloud2) / 2.7) ** 2) * smoothstep(0.44, 0.70, cloud) * [0.0, 0.0, 0.0, 0.24, 0.38, 0.34][frame]
    wisp_s = fbm(np.cos(th - frame * 0.24) * 3.4 + 2.0, np.sin(th - frame * 0.24) * 3.4 + r * 0.075, 77, octaves=2)
    wisp_w = 1.9 + 2.5 * wisp_s * (0.55 + 0.45 * mist_f)
    outer_w = np.exp(-((d - 1.6 - 4.2 * mist_f * (wisp_s - 0.25)) / wisp_w) ** 2) * smoothstep(0.38 + 0.14 * (1 - mist_f), 0.62, wisp_s) * [0.0, 0.12, 0.30, 0.64, 0.88, 0.74][frame]
    mist_a = np.clip(mist_m + outer_m + outer_w, 0.0, 0.82)
    mist_mix = np.clip(0.55 * cloud2 + 0.45 * wisp_s, 0.0, 1.0) * 1.2
    mist_col = ramp_col(mist_mix, [
        (0.0, (0.070, 0.024, 0.120)),
        (0.50, (0.205, 0.080, 0.320)),
        (1.0, (0.470, 0.240, 0.660)),
    ])
    cell.over(mist_col, mist_a)
    # violet mist rim light
    cell.add((0.50, 0.22, 0.86), np.exp(-((d - mist_w * 0.62) / 1.4) ** 2) * smoothstep(0.48, 0.76, cloud2) * 0.26 * bright)
    cell.add((0.62, 0.34, 0.98), outer_w * smoothstep(0.42, 0.78, wisp_s) * 0.34)

    # --- 4) jagged cursed tendrils bursting outward -----------------------
    for spk in DARK_SPIKES:
        tip_r = tip_target * (0.70 + 0.30 * spk["len_scale"])
        L = tip_r - R
        if L <= 0.8:
            continue
        rel_r = r - R
        tc = np.clip(rel_r / L, 0.0, 1.0)
        ang_c = spk["ang"] + spk["bend"] * (tc ** 1.5)
        diff = ((th - ang_c + math.pi) % TAU) - math.pi
        lat = r * diff
        half = (spk["wid"] * L + 0.62) * (1.0 - tc) ** 0.80 + 0.32
        core_m = 1.0 - smoothstep(half - 0.42, half + 0.42, np.abs(lat))
        along = smoothstep(-0.6, 0.35, rel_r) * (1.0 - smoothstep(L - 0.8, L + 0.25, rel_r))
        m = core_m * along
        if float(m.max()) < 1e-4:
            continue
        col = ramp_col(tc, [
            (0.00, (0.60, 0.07, 0.14)),
            (0.30, (0.80, 0.15, 0.36)),
            (0.60, (0.52, 0.22, 0.92)),
            (0.86, (0.72, 0.48, 1.00)),
            (1.00, (0.96, 0.90, 1.00)),
        ])
        a = m * (0.96 - 0.36 * tc) * spike_gate * (0.78 + 0.22 * spk["tint"])
        halo = (1.0 - smoothstep(half * 2.4 - 0.6, half * 2.4 + 0.8, np.abs(lat))) * along * spike_gate
        cell.add((0.46, 0.16, 0.88), halo * 0.30 * bright)
        cell.over(col, a)
        spine = (1.0 - smoothstep(half * 0.30, half * 0.30 + 0.5, np.abs(lat))) * along * (1.0 - smoothstep(L * 0.5, L, rel_r))
        cell.add((0.95, 0.86, 1.0), spine * 0.42 * spike_gate)

    # --- 5) main cursed ring: crimson inner + violet-white blazing outer --
    gap_amt = [0.0, 0.0, 0.05, 0.32, 0.60, 0.82][frame]
    gap_m = np.clip(1.0 - gap_amt * smoothstep(0.44, 0.72, cloud2), 0.0, 1.0)
    ring_var = 0.74 + 0.26 * cloud2

    # crimson inner ring (blood ring)
    d_inner = r - (R_eff - ring_w * 2.15)
    cell.add((0.78, 0.07, 0.13), np.exp(-(d_inner / (ring_w * 1.55)) ** 2) * ring_var * gap_m * 0.72 * bright)
    cell.add((1.00, 0.30, 0.24), np.exp(-(d_inner / (ring_w * 0.70)) ** 2) * ring_var * gap_m * 0.48 * bright)

    # violet outer ring with hot lavender core
    cell.add((0.34, 0.10, 0.86), np.exp(-(d / (ring_w * 2.7)) ** 2) * ring_var * gap_m * 0.72 * bright)
    cell.add((0.56, 0.30, 0.98), np.exp(-(d / (ring_w * 1.30)) ** 2) * ring_var * gap_m * 0.86 * bright)
    cell.add((0.78, 0.60, 1.00), np.exp(-(d / (ring_w * 0.86)) ** 2) * ring_var * gap_m * 0.88 * bright)
    cell.add((0.98, 0.94, 1.00), np.exp(-(d / (ring_w * 0.38)) ** 2) * np.clip(ring_var - 0.12, 0.0, 1.0) * gap_m * 0.66 * bright)

    # --- 6) central gathering orb / core flash ----------------------------
    if frame == 0:
        # dark gathering orb with a bright violet crescent rim and crimson core
        orb_r = R * 0.78
        sdf = r - orb_r + (cloud - 0.5) * 1.2
        cell.over(ramp_col(np.clip(r / orb_r, 0.0, 1.0), [
            (0.0, (0.055, 0.015, 0.095)),
            (0.60, (0.11, 0.025, 0.17)),
            (1.0, (0.22, 0.04, 0.22)),
        ]), sdf_mask(sdf, 0.7) * 0.95)
        cell.add((0.92, 0.20, 0.26), np.exp(-((r - orb_r * 0.55) / 1.5) ** 2) * 0.55)
        rel_arc = (th - 2.0) % TAU
        cell.add((0.86, 0.68, 1.0), np.exp(-((r - (orb_r + 0.3)) / 0.62) ** 2) * smoothstep(0.0, 0.6, rel_arc) * (1.0 - smoothstep(2.6, 3.6, rel_arc)) * 0.8)
    core_flash = [0.0, 0.58, 0.42, 0.20, 0.07, 0.0][frame]
    if core_flash > 0.02:
        r_core = [1.0, R * 0.50, R * 0.42, R * 0.30, R * 0.20, 1.0][frame]
        cell.add((0.56, 0.24, 0.95), np.exp(-(r / (r_core * 1.7 + 1.4)) ** 2) * 0.46 * core_flash)
        cell.add(CURSE_BRIGHT_F, np.exp(-(r / (r_core * 0.9 + 0.5)) ** 2) * 0.52 * core_flash)
        cell.add((0.96, 0.90, 1.0), np.exp(-(r / (r_core * 0.45 + 0.35)) ** 2) * 0.60 * core_flash)
        cell.add((0.92, 0.20, 0.26), np.exp(-(r / (r_core * 0.8 + 0.4)) ** 2) * 0.22 * core_flash)

    # --- 7) blood droplets & violet embers --------------------------------
    for sp in DARK_SPARKS:
        age = frame - sp["sf"]
        if age < 0 or age > sp["life"]:
            continue
        t = age / sp["life"]
        rr = R + 1.2 + sp["spd"] * age * (1.0 - 0.08 * age)
        sx = cx + rr * math.cos(sp["ang"])
        sy = cy + rr * math.sin(sp["ang"]) - 0.22 * age * age
        if not (2.0 < sx < 62.0 and 2.0 < sy < 62.0):
            continue
        a = (1.0 - t) ** 1.05 * (0.78 + 0.22 * math.sin(age * 2.9 + sp["ph"])) * (0.65 + 0.35 * bright)
        sz = sp["size"] * (1.0 - 0.28 * t)
        if sp["kind"] == "blood":
            d_ = np.hypot(X - sx, Y - sy)
            rr_d = sz * 1.2 + 0.38
            dc = np.asarray((0.58, 0.09, 0.13), dtype=F)
            dh = np.asarray((0.96, 0.40, 0.38), dtype=F)
            col = dc[None, None, :] + (dh - dc)[None, None, :] * np.exp(-(np.hypot(X - sx + 0.3 * rr_d, Y - sy + 0.3 * rr_d) / (rr_d * 0.6)) ** 2)[..., None] * 0.7
            cell.over(col, sdf_mask(d_ - rr_d, 0.45) * min(1.0, a * 0.97))
            cell.add((0.85, 0.14, 0.22), np.exp(-(d_ / (rr_d * 2.3 + 0.4)) ** 2) * 0.24 * a)
        else:
            tx = sx - math.cos(sp["ang"]) * sp["spd"] * 0.62
            ty = sy - math.sin(sp["ang"]) * sp["spd"] * 0.62 + 0.2 * age
            glow_capsule(cell, sx, sy, tx, ty, sz, (0.94, 0.84, 1.0), (0.58, 0.26, 0.98), a)
    return cell


def build_effects():
    sheet = pal.new_sheet(64, 64, 6, 4)
    rows = [fx_parry_starburst, fx_ground_shockwave, fx_fire_pillar, fx_dark_burst]
    for row, fn in enumerate(rows):
        for col in range(6):
            pal.paste_cell(sheet, fn(col).finish(), col, row)
    return sheet


# ---------------------------------------------------------------------------
# Output + verification
# ---------------------------------------------------------------------------

SHEETS = [
    ("slash_arcs.png", (384, 256), 64, 64, 6, 4),
    ("particles.png", (128, 64), 16, 16, 8, 4),
    ("effects.png", (384, 256), 64, 64, 6, 4),
]


def verify_sheet(name, expected_size, cw, ch, cols, rows):
    path = OUT_DIR / name
    assert path.exists(), f"{path} was not created"
    img = Image.open(path)
    assert img.mode == "RGBA", f"{name}: expected RGBA, got {img.mode}"
    assert img.size == expected_size, f"{name}: expected {expected_size}, got {img.size}"
    arr = np.asarray(img)
    assert arr.shape == (expected_size[1], expected_size[0], 4)
    stats = []
    for row in range(rows):
        for col in range(cols):
            cell = arr[row * ch:(row + 1) * ch, col * cw:(col + 1) * cw]
            alpha = cell[..., 3]
            coverage = float((alpha > 8).mean()) * 100.0
            peak_a = int(alpha.max())
            peak_rgb = int(cell[..., :3].max())
            border = int(max(alpha[0].max(), alpha[-1].max(), alpha[:, 0].max(), alpha[:, -1].max()))
            idx = row * cols + col
            assert peak_a >= 90, f"{name} cell {idx} ({col},{row}) looks empty (max alpha {peak_a})"
            assert coverage >= 2.0, f"{name} cell {idx} ({col},{row}) has too little coverage ({coverage:.1f}%)"
            assert peak_rgb >= 235, f"{name} cell {idx} ({col},{row}) lacks a bright bloom core (max rgb {peak_rgb})"
            assert border == 0, f"{name} cell {idx} ({col},{row}) has non-empty border pixels (max alpha {border})"
            stats.append((idx, coverage, peak_a, peak_rgb))
    return stats


def main():
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    sheets = {
        "slash_arcs.png": build_slash_arcs(),
        "particles.png": build_particles(),
        "effects.png": build_effects(),
    }
    for name, img in sheets.items():
        img.save(OUT_DIR / name)

    print("VFX sprite sheets generated:")
    for name, size, cw, ch, cols, rows in SHEETS:
        stats = verify_sheet(name, size, cw, ch, cols, rows)
        covs = [s[1] for s in stats]
        print(
            f"  OK {name}: {size[0]}x{size[1]} RGBA, {cols}x{rows} cells of {cw}x{ch} | "
            f"cells={len(stats)} non-empty, coverage {min(covs):.1f}%-{max(covs):.1f}%, borders transparent"
        )


if __name__ == "__main__":
    main()
