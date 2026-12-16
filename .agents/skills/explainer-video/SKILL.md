---
name: explainer-video
description: >-
  Produce silent, step-by-step explainer and showcase MP4 videos saved under media/
  using either Python Pillow + ffmpeg (for 2D mechanic/UI breakdowns) or Baku CLI
  (`ba`, headless Blender 5.3) for 2.5D cinematic trailers and parallax showcases.
  Use when asked to create a video explaining mechanics, comparing modes,
  highlighting differences, or rendering a devlog or trailer clip from repo assets.
---

# Explainer & Showcase Video Workflow

Produce crisp, silent `1280x720` `30fps` H.264 MP4 videos saved in `media/<slug>.mp4`, using actual repository sprite sheets and verified visual QA before delivery.

## 1. Choose the Pipeline Branch

Pick the single branch that fits the request, then read its sibling reference file before coding:

- **2D Mechanic Explainer / Mode Comparison / Diagram** (default for HUD overlays, keycaps, hitboxes, aiming cones, side-by-side rules) -> Read [`PIL-PIPELINE.md`](PIL-PIPELINE.md).
- **2.5D Cinematic / Trailer / Parallax Showcase** (3D camera moves, depth-of-field, volumetric fog, dynamic lighting over upright pixel-art sprite cards) -> Read [`BAKU-PIPELINE.md`](BAKU-PIPELINE.md).

## 2. Verify Environment & Sprite Grids

Before writing a render script, inspect the live environment:

- Confirm exact sprite sheet cell sizes and animation row indices in `docs/ASSET_MANIFEST.md` (or inspect image dimensions directly). Never guess grid counts.
- Confirm installed system TrueType fonts (e.g., `NotoSerif-Bold.ttf`, `NotoSans-Bold.ttf`, `NotoSans-Regular.ttf`) for 2D text overlays.
- For the Pillow branch, verify `.venv/bin/python3` (`PIL`, `numpy`) and `ffmpeg`. For the Baku branch, verify `ba --version`.

*Completion criterion:* Every referenced sprite cell size, row index, font path, and CLI binary is verified.

## 3. Storyboard for Single-Focus Clarity

Design the timeline before writing rendering code:

- **One concept per full-width stage:** Dedicate the full `1280x720` frame to one mode or mechanic at a time on a clean, low-noise dark stage. Use split-screen only when the user explicitly requests side-by-side comparison.
- **Progressive delta order:** Arrange scenes so each adds one clear change over the previous one (e.g., baseline -> fix -> refinement -> summary card).
- **3-beat pacing per scene (~7–8.5s each):**
  1. **Setup (~2.2–2.8s):** Actors move into position; cursor/inputs clearly animate.
  2. **Slow-Mo Action (~0.8s):** Swing, dash, or state transition plays with a bold directional arrow or arc.
  3. **Freeze-Frame Callout Hold (~3.5–4.5s):** Hold the impact frame so viewers comfortably read the badge and one-sentence bottom takeaway.
- **Spacious layout & legible anchors:** Keep interacting actors separated by ~220–260px, upscale pixel art with nearest-neighbor (`Image.NEAREST` in Pillow; `Closest` texture interpolation in Blender), render a crisp white mouse pointer arrow when cursor aim matters, light up live `WASD`/button keycaps in the bottom-left, and set body/takeaway text to `22–26px`.
- **Silent output:** Render video-only (`yuv420p` H.264) into `media/<slug>.mp4` unless the user explicitly asks for audio.

*Completion criterion:* Every scene has an explicit duration, actor placement, active input state, and one-sentence takeaway.

## 4. Render the Video

- Place throwaway render scripts and intermediate frames in scratch or `/tmp` so only the final `media/<slug>.mp4` enters the repository.
- Follow the chosen pipeline reference (`PIL-PIPELINE.md` or `BAKU-PIPELINE.md`) to encode `media/<slug>.mp4` (`1280x720`, `30fps`, `libx264`, `yuv420p`, `+faststart`).

*Completion criterion:* Encoder exits `0` and `media/<slug>.mp4` exists and is non-empty.

## 5. Mandatory Multimodal Visual QA Gate

Open the rendered `media/<slug>.mp4` with `read_file` (or inspect `ba render.contact_sheet` first on the Baku branch) and verify **every scene** against all five checks:

1. **Zero text collisions:** No overlapping, clipped, or truncated titles, badges, or callouts.
2. **Zero sprite artifacts:** No mis-cropped sheet cells, stray fragments, or blurry bilinear pixel art.
3. **High-contrast legibility:** All captions, arrows, and mouse pointers read cleanly at 720p.
4. **Unmistakable action direction:** Impact frames show exact walk, cursor, and attack directions at a glance.
5. **Comfortable hold timing:** Freeze-frames stay up long enough to read without pausing.

If any check fails, fix the scene script, re-render, and re-inspect until all five pass.

*Completion criterion:* Every scene passes all five visual checks in the final `media/<slug>.mp4`.

## 6. Deliver

Embed the video using Markdown image syntax with its absolute path, include a short timestamp guide (`0:03`, `0:10`, ...) covering each scene, and link the `media/<slug>.mp4` file path.
