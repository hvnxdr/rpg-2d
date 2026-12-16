# Baku CLI (`ba`) Headless Blender 5.3 Pipeline

Reference for rendering 2.5D HD-2D showcases, parallax boss trailers, volumetric cathedral shots, and animated camera sequences using the installed Baku CLI (`ba`), which drives a warm in-process Blender 5.3 daemon via JavaScript (`bpy`-identical API: globals `D = bpy.data`, `C = bpy.context`, `bpy`, `mathutils`).

## 1. Session Lifecycle

Use a dedicated named session per video job and shut it down when done:

```bash
# Start a clean 1280x720 30fps scene
ba --session rpg-video session.reset --width 1280 --height 720 --fps 30

# Inspect state / validate scene
ba --session rpg-video scene.inspect
ba --session rpg-video scene.validate

# Always close your named session after exporting
ba --session rpg-video session.shutdown
```

## 2. Building Crisp 2.5D Pixel-Art Sprite Cards

Use `ba --session rpg-video script.run` (or `ba --session rpg-video script /tmp/build_scene.js`) with inline/file ESM JavaScript:

- **Pixel-crisp sprite textures:** Set every `ShaderNodeTexImage` node's `interpolation = 'Closest'` so pixel art stays razor-sharp without bilinear blur, and wire `Alpha` -> `Principled BSDF.Alpha` (or `Mix Shader` with `Transparent BSDF`) so sprite transparency cuts cleanly.
- **Sprite animation frames:** Either pre-slice individual frames into `/tmp/baku_frames/*.png` (using `.venv/bin/python3` + Pillow) and load as an image sequence (`image.source = 'SEQUENCE'`), or keyframe UV offsets on the sprite card's `Mapping` node with `CONSTANT` interpolation.
- **Atmosphere & depth:** Place upright sprite cards (knight, enemies, bosses, props) at staggered Y-depth layers over a 3D stone floor, add warm flickering point lights for bonfires/braziers, subtle world `Principled Volume` mist, and an `EEVEE` camera with smooth keyframed dolly/zoom and optional shallow depth-of-field.
- **Verify framing before rendering:** Run `ba --session rpg-video camera.project --objects '["Knight","Boss"]'` or `ba --session rpg-video camera.fit` to guarantee subjects stay cleanly inside the frame with zero clipping.

## 3. Fast Visual QA with `render.contact_sheet`

Always preview sampled frames in a single labelled grid before running a full sequence render:

```bash
ba --session rpg-video render.contact_sheet \
  --frame_start 1 --frame_end 240 --count 12 \
  --preset eevee_fast --path /tmp/baku_contact.png
```

Inspect `/tmp/baku_contact.png` with `read_file`. Check lighting exposure, framing, sprite crispness, and pacing before committing to the final sequence.

## 4. Final Sequence & MP4 Export

Render numbered frames to a temp directory and let `ba` encode directly into `media/<slug>.mp4` (H.264, CRF 20, `yuv420p`):

```bash
mkdir -p media /tmp/baku_seq
ba --session rpg-video render.sequence \
  --out_dir /tmp/baku_seq \
  --frame_start 1 --frame_end 240 \
  --fps 30 \
  --encode_mp4 "$(pwd)/media/showcase.mp4" \
  --background true
```

Wait for completion with `ba --session rpg-video job.wait --job_id <id>`. Check `blank_frames` in the JSON output (must be empty), inspect `media/showcase.mp4` with `read_file` for the mandatory Visual QA gate, and clean up with `ba --session rpg-video session.shutdown`.
