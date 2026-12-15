"""Shared Dark Souls dark-fantasy pixel art palette and drawing helpers."""
from __future__ import annotations
import math
from PIL import Image, ImageDraw

# Cohesive Dark Fantasy Palette (RGBA)
OUTLINE      = (11, 10, 16, 255)
VOID_DARK    = (14, 13, 21, 255)
SHADOW       = (0, 0, 0, 125)
SHADOW_SOFT  = (0, 0, 0, 70)

# Stone / Cathedral grays
STONE_DEEP   = (28, 28, 38, 255)
STONE_DARK   = (44, 44, 58, 255)
STONE_MID    = (68, 69, 86, 255)
STONE_LIGHT  = (98, 100, 118, 255)
STONE_HIGH   = (132, 136, 154, 255)

# Tarnished Iron / Steel Armor
IRON_DARK    = (38, 42, 54, 255)
IRON_MID     = (78, 86, 104, 255)
IRON_LIGHT   = (136, 148, 172, 255)
STEEL_BRIGHT = (204, 216, 232, 255)
STEEL_WHITE  = (242, 248, 255, 255)

# Aged Bronze / Gold (Cathedral trim, Bell-Keeper, Estus, Parry)
BRONZE_DARK  = (78, 52, 28, 255)
BRONZE_MID   = (142, 98, 48, 255)
GOLD_MID     = (212, 162, 68, 255)
GOLD_BRIGHT  = (250, 218, 122, 255)
GOLD_WHITE   = (255, 246, 206, 255)

# Crimson / Blood / Cloak / Carpet
BLOOD_DEEP   = (58, 14, 22, 255)
CRIMSON_DARK = (106, 22, 34, 255)
CRIMSON_MID  = (162, 36, 48, 255)
CRIMSON_HIGH = (214, 68, 72, 255)

# Ember / Cinder Fire
EMBER_DARK   = (146, 38, 18, 255)
EMBER_MID    = (224, 92, 26, 255)
EMBER_BRIGHT = (255, 168, 48, 255)
EMBER_CORE   = (255, 236, 148, 255)

# Bone / Hollow Flesh / Cloth
BONE_DARK    = (108, 100, 88, 255)
BONE_MID     = (166, 156, 138, 255)
BONE_LIGHT   = (216, 208, 190, 255)
HOLLOW_DARK  = (68, 58, 60, 255)
HOLLOW_MID   = (108, 92, 90, 255)
CLOTH_DARK   = (34, 28, 42, 255)
CLOTH_MID    = (58, 48, 70, 255)
CLOTH_LIGHT  = (88, 76, 102, 255)

# Cursed Magic / Fog / Moonlight
CURSE_DARK   = (56, 28, 92, 255)
CURSE_MID    = (118, 58, 182, 255)
CURSE_BRIGHT = (188, 126, 255, 255)
FOG_PALE     = (184, 192, 218, 180)
MOSS_DARK    = (34, 54, 42, 255)
MOSS_MID     = (54, 84, 62, 255)


def new_sheet(cell_w: int, cell_h: int, cols: int, rows: int) -> Image.Image:
    return Image.new("RGBA", (cell_w * cols, cell_h * rows), (0, 0, 0, 0))


def paste_cell(sheet: Image.Image, cell: Image.Image, col: int, row: int) -> None:
    cw, ch = cell.size
    sheet.alpha_composite(cell, (col * cw, row * ch))


def add_outline(img: Image.Image, outline_color: tuple[int, int, int, int] = OUTLINE, alpha_thresh: int = 160) -> Image.Image:
    """Adds a crisp 1px pixel-art outline around opaque pixels without touching soft ground shadows."""
    w, h = img.size
    src = img.load()
    out = img.copy()
    dst = out.load()
    for y in range(h):
        for x in range(w):
            if src[x, y][3] < alpha_thresh:
                # Check 4-neighbors
                has_opaque = False
                for dx, dy in ((-1, 0), (1, 0), (0, -1), (0, 1)):
                    nx, ny = x + dx, y + dy
                    if 0 <= nx < w and 0 <= ny < h and src[nx, ny][3] >= alpha_thresh:
                        has_opaque = True
                        break
                if has_opaque:
                    dst[x, y] = outline_color
    return out


def draw_shadow(cell: Image.Image, cx: int, cy: int, rx: int, ry: int) -> None:
    d = ImageDraw.Draw(cell, "RGBA")
    d.ellipse((cx - rx - 1, cy - ry, cx + rx + 1, cy + ry + 1), fill=SHADOW_SOFT)
    d.ellipse((cx - rx, cy - ry + 1, cx + rx, cy + ry), fill=SHADOW)


def draw_glow(cell: Image.Image, cx: float, cy: float, radius: float, color: tuple[int, int, int], max_alpha: int = 180) -> None:
    """Draws a smooth additive-like radial glow directly onto an RGBA cell."""
    w, h = cell.size
    glow = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    px = glow.load()
    r2 = radius * radius
    x0 = max(0, int(cx - radius - 1))
    x1 = min(w - 1, int(cx + radius + 1))
    y0 = max(0, int(cy - radius - 1))
    y1 = min(h - 1, int(cy + radius + 1))
    for y in range(y0, y1 + 1):
        for x in range(x0, x1 + 1):
            d2 = (x - cx) ** 2 + (y - cy) ** 2
            if d2 < r2:
                t = 1.0 - math.sqrt(d2) / radius
                a = int(max_alpha * (t * t))
                if a > 0:
                    px[x, y] = (color[0], color[1], color[2], a)
    cell.alpha_composite(glow)


def draw_arc_smear(
    cell: Image.Image,
    cx: float,
    cy: float,
    r_inner: float,
    r_outer: float,
    start_deg: float,
    end_deg: float,
    outer_col: tuple[int, int, int, int],
    inner_col: tuple[int, int, int, int],
) -> None:
    """Draws a crisp sweeping weapon smear crescent between start_deg and end_deg."""
    w, h = cell.size
    overlay = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    px = overlay.load()
    s_rad = math.radians(start_deg)
    e_rad = math.radians(end_deg)
    span = e_rad - s_rad
    if abs(span) < 1e-4:
        return
    for y in range(h):
        for x in range(w):
            dx = x - cx
            dy = y - cy
            r = math.hypot(dx, dy)
            if r_inner <= r <= r_outer:
                ang = math.atan2(dy, dx)
                # Normalize relative to start
                rel = (ang - s_rad) % (2 * math.pi)
                if span < 0:
                    rel = ((s_rad - ang) % (2 * math.pi))
                    t = rel / abs(span)
                else:
                    t = rel / span
                if 0.0 <= t <= 1.0:
                    # Taper width at tail (t=0) and bright at leading edge (t=1)
                    radial_t = (r - r_inner) / max(1e-4, r_outer - r_inner)
                    taper_inner = (1.0 - t) * 0.55
                    if radial_t >= taper_inner:
                        mix = radial_t
                        c = (
                            int(inner_col[0] * (1 - mix) + outer_col[0] * mix),
                            int(inner_col[1] * (1 - mix) + outer_col[1] * mix),
                            int(inner_col[2] * (1 - mix) + outer_col[2] * mix),
                            int((inner_col[3] * (1 - mix) + outer_col[3] * mix) * (0.25 + 0.75 * t)),
                        )
                        px[x, y] = c
    cell.alpha_composite(overlay)
