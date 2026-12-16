# Ashes of the Sunken Cathedral

A 15-minute **2D Dark Souls vertical slice** built with **Rust** and **Bevy 0.20.1**.

## Features
- **Deliberate Souls-Like Combat**: Stamina & exhaustion management, 160ms input buffering, 3-hit light combo with forward commitment, charged heavy thrust, directional i-frame dodge roll with silhouette afterimages, shield blocking, timed parry + 2.8× critical riposte, poise & stagger breaks, Estus Flask healing, target lock-on, and retrievable Soul Bloodstains.
- **Interconnected 3-Zone Cathedral World**:
  1. **Ashen Courtyard** — Starting Bonfire, lore tablets, Hollow Soldiers & Crossbowmen, locked shortcut gate, Ring of Iron Poise.
  2. **The Sunken Cloister & Crypt** — Skeleton flankers, Cursed Acolytes, shortcut lever looping back to Bonfire #1, Ashen Ember Resin & Estus Shard, **Mini-Boss: The Bell-Keeper Knight** (awards Sanctum Key & Blade +1), Bonfire #2.
  3. **Bridge of Cinders & High Belfry Sanctum** — Elite Cathedral Halberdiers, second shortcut lever, and **Final Boss: Vaelor, the Cinder Abbot** (2-phase fight that ignites all 8 arena braziers at 50% HP and unleashes blazing dash-cleaves & 3-way cinder fire waves).
- **Animated Pixel Art, Shaders & Procedural Audio**:
  - Multi-state pixel-art sprite sheets for the player knight, 5 enemy archetypes, 2 bosses, animated props, and VFX smears/bursts.
  - Custom Bevy 0.20 `.wesl` `Material2d` shaders for expanding shockwave rings, dual-frequency flickering torchlight auras, and atmospheric cathedral vignette (with low-HP crimson pulse & Phase 2 cinder heat), paired with HDR Bloom, hitstop micro-freezes, ember-ash death dissolve, and directional camera shake.
  - Synthesized dark-fantasy WAV SFX and dynamically crossfading ambient/boss loops.
- **Performance Optimized**:
  - 60Hz `FixedUpdate` decoupled from rendering.
  - Static 16×16 chunked tilemap meshes (~48 draw calls for 12,288 tiles).
  - Pre-allocated zero-allocation VFX pools (320 particles, 24 slash smears, 24 burst effects, 16 afterimages).
  - Reusable $O(1)$ flat `SpatialHash` broad-phase collision & hitbox lookup.
  - Distance-based off-screen enemy hibernation.
  - Toggleable `F3` performance diagnostics overlay.

## Controls
| Action | Keyboard / Mouse | Gamepad |
| :--- | :--- | :--- |
| Move | `WASD` / Arrow Keys | Left Stick |
| Sprint | Hold `Shift` + Move | Hold `B` / Circle |
| Dodge Roll (i-frames) | `Space` | `A` / Cross or `B` / Circle |
| Light Attack / Riposte | `LMB` or `J` | `RB` / R1 |
| Heavy Attack | `Shift + LMB` or `K` | `RT` / R2 |
| Shield Block | Hold `RMB` or `L` | `LB` / L1 |
| Timed Parry | `Q` or `F` | `LT` / L2 |
| Drink Estus Flask | `R` | `X` / Square |
| Lock-On Target | `Tab` or `MMB` | Right Stick Click |
| Interact / Bonfire / Lever | `E` | `Y` / Triangle |
| Mute Audio | `M` | — |
| Dev Drawer (Aim Mode, Warps, Gizmos, Speed, Perf HUD) | `` ` `` (Backtick) | — |
| Pin 10s Playtest Clip + Screenshot | `\` or Mouse Back (`Thumb`) | `Select` / Share |
| Step Slow-Mo (`0.2x` / `0.35x` / `0.5x` / `1.0x`) | `[` / `]` | — |
| Performance HUD (Direct) | `` ` `` then `P` (or `F3`) | — |

### Live Playtest & Hot-Reload Workflow
- **Switchable Combat Aim Modes** (`` ` `` -> `A` or `aim_mode` in [`assets/tuning.json`](assets/tuning.json)): Live-toggle between `MouseMagnet` (mouse aim + soft cone magnetism, default), `MouseAim` (pure cursor free-aim), `HybridLockOn` (mouse free-aim + tight `Tab`/`MMB` lock-on), `CursorFace` (twin-stick always-face-cursor), and `MoveFacing` (original movement-facing mode).
- **Zero-recompile feel tuning**: Edit [`assets/tuning.json`](assets/tuning.json) while the game is running — aim magnetism, recovery cancel timing, acceleration/damping, movement speed, roll duration/i-frames, input buffer, parry windows, hitstop, Estus timing, and camera zoom hot-reload automatically within ~0.25s.
- **Instant telemetry clips**: Tap `\` (or Mouse Thumb Back / Gamepad `Select`) at any moment to dump the last 10 seconds of player/enemy combat telemetry + a live screenshot to `playtest_clips/clip_NNN/` (`timeline.json` + `frame.png`).
- **Live external command file**: Write a JSON command or array to `dev_cmd.json` (e.g. `[{"Warp": "VaelorP2"}, {"SetGizmos": true}, {"SetSlowMo": 0.5}]`) to control the running game from a terminal or AI agent without touching debug keys.

## Running & Testing
```bash
# Run optimized release build (recommended for 120+ FPS)
cargo run --release

# Fast dev run (dependencies compiled at opt-level 3)
cargo run

# Run combat, map connectivity, shortcut, and spatial-hash performance tests
cargo test

# Regenerate all sprites, VFX, and audio assets from source generators
.venv/bin/python3 tools/gen_player_sprites.py
.venv/bin/python3 tools/gen_enemy_sprites.py
.venv/bin/python3 tools/gen_boss_world_sprites.py
.venv/bin/python3 tools/gen_vfx_sprites.py
.venv/bin/python3 tools/gen_audio.py
```
