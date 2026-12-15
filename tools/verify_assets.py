"""Verifies all generated spritesheets and WAV audio files against docs/ASSET_MANIFEST.md
and builds a visual contact-sheet preview for manual visual QA."""
from __future__ import annotations
import os
import sys
import wave
import numpy as np
from PIL import Image, ImageDraw

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

EXPECTED_SPRITES = [
    ("assets/sprites/player.png", (512, 768), (64, 64), [6, 8, 6, 6, 6, 8, 8, 4, 5, 6, 4, 6]),
    ("assets/sprites/enemies/hollow_soldier.png", (384, 288), (48, 48), [4, 6, 7, 3, 4, 6]),
    ("assets/sprites/enemies/crossbowman.png", (384, 288), (48, 48), [4, 6, 7, 3, 4, 6]),
    ("assets/sprites/enemies/skeleton.png", (384, 288), (48, 48), [4, 6, 7, 3, 4, 6]),
    ("assets/sprites/enemies/acolyte.png", (384, 288), (48, 48), [4, 6, 7, 3, 4, 6]),
    ("assets/sprites/enemies/halberdier.png", (512, 384), (64, 64), [4, 6, 7, 3, 4, 6]),
    ("assets/sprites/bosses/bell_keeper.png", (640, 560), (80, 80), [6, 6, 8, 8, 8, 4, 8]),
    ("assets/sprites/bosses/vaelor.png", (768, 864), (96, 96), [6, 6, 8, 8, 8, 8, 8, 8, 8]),
    ("assets/sprites/world/tileset.png", (256, 128), (32, 32), [8, 8, 8, 8]),
    ("assets/sprites/world/props.png", (384, 192), (48, 48), [8, 8, 8, 8]),
    ("assets/sprites/vfx/slash_arcs.png", (384, 256), (64, 64), [6, 6, 6, 6]),
    ("assets/sprites/vfx/particles.png", (128, 64), (16, 16), [8, 8, 8, 8]),
    ("assets/sprites/vfx/effects.png", (384, 256), (64, 64), [6, 6, 6, 6]),
]

EXPECTED_AUDIO = [
    "sword_swing_1.wav", "sword_swing_2.wav", "sword_heavy.wav",
    "hit_flesh.wav", "hit_armor.wav", "hit_heavy.wav",
    "parry_chime.wav", "riposte_impact.wav", "block_clang.wav",
    "roll_whoosh.wav", "footstep_stone.wav", "estus_drink.wav",
    "soul_absorb.wav", "bonfire_lit.wav", "bonfire_loop.wav",
    "lever_clank.wav", "gate_open.wav", "fog_enter.wav",
    "player_hurt.wav", "you_died.wav", "boss_slain.wav",
    "bell_toll.wav", "boss_roar.wav", "fire_wave.wav",
    "dark_cast.wav", "crossbow_fire.wav",
    "ambient_cathedral.wav", "boss_drone.wav",
]


def verify_sprites() -> tuple[list[str], list[tuple[str, Image.Image]]]:
    errors: list[str] = []
    loaded: list[tuple[str, Image.Image]] = []
    for rel, exp_size, (cw, ch), row_frames in EXPECTED_SPRITES:
        full = os.path.join(ROOT, rel)
        if not os.path.exists(full):
            errors.append(f"MISSING sprite: {rel}")
            continue
        img = Image.open(full).convert("RGBA")
        loaded.append((rel, img))
        if img.size != exp_size:
            errors.append(f"WRONG SIZE {rel}: got {img.size}, expected {exp_size}")
            continue
        arr = np.array(img)
        for r, nframes in enumerate(row_frames):
            prev_cell = None
            same_count = 0
            for c in range(nframes):
                cell = arr[r * ch:(r + 1) * ch, c * cw:(c + 1) * cw]
                opaque = int(np.sum(cell[:, :, 3] > 20))
                # Tile 0 in tileset is void (allowed to be dark/opaque or empty)
                if opaque < 8 and not (rel.endswith("tileset.png") and r == 0 and c == 0):
                    errors.append(f"EMPTY CELL {rel} row={r} col={c} (opaque={opaque})")
                if prev_cell is not None and np.array_equal(cell, prev_cell):
                    same_count += 1
                prev_cell = cell
            if nframes >= 4 and same_count == nframes - 1 and "tileset" not in rel and "props" not in rel:
                errors.append(f"STATIC ANIMATION {rel} row={r}: all {nframes} frames identical!")
    return errors, loaded


def verify_audio() -> list[str]:
    errors: list[str] = []
    for name in EXPECTED_AUDIO:
        full = os.path.join(ROOT, "assets", "audio", name)
        if not os.path.exists(full):
            errors.append(f"MISSING audio: assets/audio/{name}")
            continue
        try:
            with wave.open(full, "rb") as wf:
                sr = wf.getframerate()
                sw = wf.getsampwidth()
                nframes = wf.getnframes()
                raw = wf.readframes(nframes)
            if sw != 2 or sr < 22050 or nframes < 1000:
                errors.append(f"INVALID WAV {name}: sr={sr}, sw={sw}, frames={nframes}")
                continue
            samples = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
            peak = float(np.max(np.abs(samples)))
            if peak < 0.01:
                errors.append(f"SILENT WAV {name}: peak={peak:.4f}")
        except Exception as e:
            errors.append(f"CORRUPT WAV {name}: {e}")
    return errors


def build_contact_sheet(loaded: list[tuple[str, Image.Image]]) -> str:
    out_dir = os.path.join(ROOT, "assets", "generated_preview")
    os.makedirs(out_dir, exist_ok=True)
    # Build a crisp scaled preview showing key animation frames from every sheet
    canvas = Image.new("RGBA", (1280, 920), (16, 15, 24, 255))
    draw = ImageDraw.Draw(canvas)
    y = 12
    for rel, img in loaded:
        label = os.path.basename(rel)
        # Scale down wide sheets cleanly with nearest-neighbor to fit width
        max_w = 1240
        max_h = 84
        scale = min(max_w / img.width, max_h / img.height, 2.0)
        nw = max(1, int(img.width * scale))
        nh = max(1, int(img.height * scale))
        thumb = img.resize((nw, nh), Image.Resampling.NEAREST)
        if y + nh + 18 > canvas.height:
            break
        draw.text((12, y), f"{label} ({img.width}x{img.height})", fill=(224, 204, 152, 255))
        canvas.alpha_composite(thumb, (12, y + 14))
        y += nh + 20
    out_path = os.path.join(out_dir, "contact_sheet.png")
    canvas.save(out_path)
    return out_path


def main() -> int:
    sprite_errs, loaded = verify_sprites()
    audio_errs = verify_audio()
    print(f"Checked {len(EXPECTED_SPRITES)} sprite sheets, {len(EXPECTED_AUDIO)} audio files.")
    if loaded:
        preview = build_contact_sheet(loaded)
        print(f"Saved preview contact sheet: {preview}")
    all_errs = sprite_errs + audio_errs
    if all_errs:
        for e in all_errs:
            print("ERROR:", e)
        return 1
    print("ALL ASSETS VERIFIED OK!")
    return 0


if __name__ == "__main__":
    sys.exit(main())
