# Pillow + FFmpeg 2D Explainer Pipeline

Reference for rendering crisp 2D mechanic explainers, mode comparisons, and annotated gameplay diagrams directly from repository sprite sheets without writing intermediate PNGs to disk.

## 1. Raw-Frame Streaming to `ffmpeg`

Pipe `1280x720` RGB24 frame bytes straight into `ffmpeg`'s `stdin`:

```python
import subprocess
from pathlib import Path

W, H, FPS = 1280, 720, 30
OUT_MP4 = Path("media/example_explainer.mp4")
OUT_MP4.parent.mkdir(parents=True, exist_ok=True)

cmd = [
    "ffmpeg", "-y",
    "-f", "rawvideo", "-vcodec", "rawvideo",
    "-s", f"{W}x{H}", "-pix_fmt", "rgb24", "-r", str(FPS),
    "-i", "-",
    "-c:v", "libx264", "-pix_fmt", "yuv420p",
    "-crf", "18", "-preset", "fast", "-movflags", "+faststart",
    str(OUT_MP4),
]
proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stderr=subprocess.PIPE)
for dur, render_fn in scenes:
    for i in range(int(dur * FPS)):
        proc.stdin.write(render_fn(i / FPS).tobytes())
proc.stdin.close()
_, err = proc.communicate()
if proc.returncode != 0:
    raise RuntimeError(err.decode("utf-8", errors="replace"))
```

## 2. Nearest-Neighbor Sprite Slicing & Hit Tint

Always confirm `(cell_w, cell_h, row, count)` from `docs/ASSET_MANIFEST.md` before slicing:

```python
from PIL import Image

def slice_row(sheet: Image.Image, cw: int, ch: int, row: int, count: int, scale: int = 3):
    frames = []
    for c in range(count):
        crop = sheet.crop((c * cw, row * ch, (c + 1) * cw, (row + 1) * ch))
        frames.append(crop.resize((cw * scale, ch * scale), Image.NEAREST))
    return frames

def paste_sprite(canvas, spr, cx, cy, flip_x=False, tint=None):
    im = spr.transpose(Image.FLIP_LEFT_RIGHT) if flip_x else spr
    if tint is not None:
        alpha = im.split()[3]
        solid = Image.new("RGBA", im.size, (*tint, 255))
        im = Image.blend(im, solid, 0.52)
        im.putalpha(alpha)
    canvas.alpha_composite(im, (int(cx - im.width // 2), int(cy - im.height // 2)))
```

## 3. High-Clarity Visual Primitives

- **Clean Stage Background:** Pre-render a `1200x440` dark slate canvas (`(23, 25, 36)`) with a subtle `60px` grid (`(34, 37, 52)`) and bronze border (`(165, 134, 82)`). Avoid busy high-contrast stone tiles behind annotated diagrams.
- **Fonts:** Load system TrueType fonts (`NotoSerif-Bold.ttf` `34–48px` for titles, `NotoSans-Bold.ttf` `18–26px` for labels/takeaways, `NotoSans-Regular.ttf` `22px` for step captions).
- **Angle Convention in Pillow:** `+Y` points **down**; `ImageDraw.arc` measures `0°` at 3 o'clock increasing clockwise, matching `math.degrees(math.atan2(dy, dx))`.

### Directional Arrow & Dashed Tether
```python
import math

def draw_arrow(draw, x1, y1, x2, y2, color, width=5, head=16):
    draw.line((x1, y1, x2, y2), fill=color, width=width)
    ang = math.atan2(y2 - y1, x2 - x1)
    left = (x2 - head * math.cos(ang - 0.45), y2 - head * math.sin(ang - 0.45))
    right = (x2 - head * math.cos(ang + 0.45), y2 - head * math.sin(ang + 0.45))
    draw.polygon([(x2, y2), left, right], fill=color)

def draw_dashed_line(draw, x1, y1, x2, y2, color, width=3, dash=12, gap=8):
    dist = math.hypot(x2 - x1, y2 - y1)
    if dist < 1:
        return
    ux, uy = (x2 - x1) / dist, (y2 - y1) / dist
    pos = 0.0
    while pos < dist:
        end = min(dist, pos + dash)
        draw.line((x1 + ux * pos, y1 + uy * pos, x1 + ux * end, y1 + uy * end), fill=color, width=width)
        pos += dash + gap
```

### Glowing Vector Crescent Slash
Prefer vector crescent arcs over rotated bitmap smears for clean alignment with directional strike arrows:

```python
def draw_slash_arc(canvas, draw, kx, ky, angle_rad, progress, color):
    ov = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
    od = ImageDraw.Draw(ov)
    r = 76 + progress * 16
    a_deg, half = math.degrees(angle_rad), 52.5
    od.arc((kx - r, ky - r, kx + r, ky + r), start=a_deg - half, end=a_deg + half, fill=(*color, 210), width=14)
    ri = r - 12
    od.arc((kx - ri, ky - ri, kx + ri, ky + ri), start=a_deg - half + 8, end=a_deg + half - 8, fill=(255, 250, 235, 235), width=6)
    canvas.alpha_composite(ov)
    dx, dy = math.cos(angle_rad), math.sin(angle_rad)
    draw_arrow(draw, kx + dx * 44, ky + dy * 44, kx + dx * 205, ky + dy * 205, color, width=6, head=20)
```

### Mouse Pointer, Cone Overlay & Keycaps
- **Mouse pointer:** Draw a crisp white polygon cursor tip at `(x, y)` with dark outline plus optional crosshair ring so viewers immediately see cursor position vs. enemy position.
- **Translucent cone / hitbox:** Draw onto a transparent `RGBA` overlay with low alpha (`fill=(..., 42)`, outline `(..., 175)`) and merge with `canvas.alpha_composite(ov)`.
- **Live input HUD:** Place `W A S D`, `LMB`, and `TAB` rounded-rectangle keycaps in the bottom-left footer bar, lighting active keys in gold/orange/cyan synced to `t`.
