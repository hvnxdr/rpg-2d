# Asset Manifest — Ashes of the Sunken Cathedral

All sprite sheets use nearest-neighbor pixel art with transparent RGBA backgrounds, crisp 1px dark outlines (`#0B0A10`), warm torchlight rim highlights, and consistent bottom-center foot anchors so Y-sorting and hitboxes align seamlessly.

## 1. Player Sprite Sheet (`assets/sprites/player.png`)
- **Cell Size**: `64 x 64` px | **Grid**: `8 columns x 12 rows` (`512 x 768` px total)
- Facing RIGHT by default (engine flips `sprite.flip_x` for left; subtle torso shading reads cleanly in all directions).
- **Rows**:
  - Row 0: `Idle` (6 frames, subtle breathing + cloak sway + sword gleam)
  - Row 1: `Run` (8 frames, crisp knight stride + billowing tattered crimson-ash cloak)
  - Row 2: `Roll` (6 frames, tucked armored somersault with motion blur/dust arc)
  - Row 3: `Attack1` (6 frames: 2 windup, 2 wide horizontal slash with steel smear, 2 recovery)
  - Row 4: `Attack2` (6 frames: 2 backhand windup, 2 reverse diagonal cleave + smear, 2 recovery)
  - Row 5: `Attack3` (8 frames: 3 dramatic overhead windup, 2 crushing slam + ember spark smear, 3 recovery)
  - Row 6: `HeavyAttack` (8 frames: 3 sword-raised glowing charge, 2 lunging thrust + golden-steel shock smear, 3 recovery)
  - Row 7: `Block` (4 frames: heater shield raised forward, braced stance + subtle shimmer)
  - Row 8: `Parry` (5 frames: shield sweep outward with golden parry arc flash)
  - Row 9: `EstusDrink` (6 frames: raising glowing amber Estus flask, drinking with warm golden mist)
  - Row 10: `Hurt` (4 frames: recoil stagger + cloak flare)
  - Row 11: `Death` (6 frames: dropping to knees, collapsing into ash)

## 2. Enemy Sprite Sheets (`assets/sprites/enemies/`)
Each standard enemy (`hollow_soldier.png`, `crossbowman.png`, `skeleton.png`, `acolyte.png`):
- **Cell Size**: `48 x 48` px | **Grid**: `8 columns x 6 rows` (`384 x 288` px)
- **Rows**:
  - Row 0: `Idle` (4 frames)
  - Row 1: `Walk` (6 frames)
  - Row 2: `Attack` (7 frames: 3 clear telegraph windup with eye/weapon glint, 2 active strike/shot, 2 recovery)
  - Row 3: `Hurt` (3 frames)
  - Row 4: `Stagger` (4 frames: dazed kneeling/swaying posture for riposte telegraph)
  - Row 5: `Death` (6 frames: collapsing & crumbling)

Heavy enemy (`halberdier.png`):
- **Cell Size**: `64 x 64` px | **Grid**: `8 columns x 6 rows` (`512 x 384` px), same 6 rows with towering dark iron armor and long polearm sweep.

## 3. Boss Sprite Sheets (`assets/sprites/bosses/`)
### Mini-Boss: `bell_keeper.png`
- **Cell Size**: `80 x 80` px | **Grid**: `8 columns x 7 rows` (`640 x 560` px)
- Towering bronze-and-iron cathedral sentinel wielding a Great Bell-Hammer.
- **Rows**:
  - Row 0: `Idle` (6 frames, heavy breathing, glowing censer vents)
  - Row 1: `Walk` (6 frames, heavy stomping stride)
  - Row 2: `Slam` (8 frames: 4 high overhead windup, 2 massive hammer crush, 2 recovery)
  - Row 3: `Sweep` (8 frames: 3 coil back, 3 wide bronze arc cleave, 2 recovery)
  - Row 4: `BellToll` (8 frames: raising bell-hammer, golden-crimson sonic ring emanation)
  - Row 5: `Stagger` (4 frames: kneeling, sparks off helm)
  - Row 6: `Death` (8 frames: armor cracking, collapsing into golden ash)

### Final Boss: `vaelor.png` (Vaelor, the Cinder Abbot)
- **Cell Size**: `96 x 96` px | **Grid**: `8 columns x 9 rows` (`768 x 864` px)
- Tall, gaunt dark-robed Abbot with charred miter crown, chains, and a flaming Greatsword-Censer.
- **Rows**:
  - Row 0: `Idle` (6 frames, floating embers, robes billowing)
  - Row 1: `Walk` (6 frames, gliding ominous stride)
  - Row 2: `CenserCombo` (8 frames: 2 windup, 2 wide arc, 2 reverse flame sweep, 2 recovery)
  - Row 3: `Thrust` (8 frames: 3 crouch & coiled blade glint, 3 long lunging skewer, 2 recovery)
  - Row 4: `OverheadSlam` (8 frames: 4 blazing raised-blade telegraph, 2 molten slam, 2 recovery)
  - Row 5: `PhaseTransition` (8 frames: kneeling -> erupting into blazing Cinder Aura, crown igniting)
  - Row 6: `DashCleave` (8 frames: 2 crouch ignite, 4 blazing dash-slash blur, 2 slide stop)
  - Row 7: `FireWave` (8 frames: 3 thrusting sword into stone, 3 crimson-gold fire surge, 2 recovery)
  - Row 8: `Death` (8 frames: disintegrating into soaring golden-orange cinders)

## 4. World Tileset & Props (`assets/sprites/world/`)
### `tileset.png`
- **Cell Size**: `32 x 32` px | **Grid**: `8 columns x 4 rows` (`256 x 128` px)
- **Tile Indices (0..31)**:
  - `0`: Abyss / Void (deep dark `#09080E`)
  - `1`: Courtyard Cobblestone A (weathered dark slate)
  - `2`: Courtyard Cobblestone B (moss & ash flecks)
  - `3`: Courtyard Cracked Flagstone
  - `4`: Cloister Dark Marble A
  - `5`: Cloister Dark Marble B (subtle geometric inlay)
  - `6`: Crypt Damp Stone A
  - `7`: Crypt Damp Stone B (bones/grate detail)
  - `8`: Bridge Stone Paving A
  - `9`: Bridge Ash-Dusted Paving B
  - `10`: Belfry Boss Arena Sanctum Tile A (ornate dark bronze trim)
  - `11`: Belfry Boss Arena Sanctum Tile B (scorched cracks)
  - `12`: Red Cathedral Carpet (center)
  - `13`: Red Cathedral Carpet (frayed edge)
  - `14`: Stone Steps / Threshold
  - `15`: Ash Drift Patch (overlay-friendly floor)
  - `16`: Cathedral Wall Front A (gothic stone masonry)
  - `17`: Cathedral Wall Front B (arched niche/pilaster)
  - `18`: Cathedral Wall Top (dark bevel cap)
  - `19`: Crypt Wall Front (mossy rough stone)
  - `20`: Crypt Wall Top
  - `21`: Bridge Parapet Wall (crenellated stone)
  - `22`: Belfry Obsidian Pillar Wall
  - `23`: Belfry Wall Top
  - `24`: Iron Floor Grate
  - `25`: Broken Pillar Base
  - `26`: Chasm Edge North
  - `27`: Chasm Edge South
  - `28`: Mossy Stone Trim
  - `29`: Blood-Stained Flagstone
  - `30`: Scorched Floor Ring
  - `31`: Boss Arena Golden Rune Tile

### `props.png`
- **Cell Size**: `48 x 48` px | **Grid**: `8 columns x 4 rows` (`384 x 192` px)
- **Rows**:
  - Row 0 (idx 0..7): `0..5` = Lit Bonfire (coiled sword in ash pile, 6-frame animated ember flame), `6` = Unlit Bonfire, `7` = Great Brazier Unlit
  - Row 1 (idx 8..15): `8..11` = Lit Brazier (4-frame fire), `12..15` = Wall/Standing Torch (4-frame fire)
  - Row 2 (idx 16..23): `16` = Locked Iron Shortcut Gate, `17` = Open Iron Shortcut Gate, `18` = Lever Off, `19` = Lever On, `20` = Chest Closed, `21` = Chest Open, `22` = Lore Stone Tablet, `23` = Gothic Gargoyle Statue
  - Row 3 (idx 24..31): `24..27` = Boss Fog Gate (4-frame swirling pale-violet mist), `28..31` = Player Bloodstain (4-frame pulsing crimson-gold soul flame)

## 5. VFX Sprite Sheets (`assets/sprites/vfx/`)
### `slash_arcs.png` (`64 x 64` px, `6 cols x 4 rows` = `384 x 256`)
- Row 0: Steel Light Slash (6 frames, crisp crescent sweep fading)
- Row 1: Steel Heavy / Thrust Smear (6 frames, bright silver-gold pierce/cleave)
- Row 2: Crimson Boss Slash (6 frames, wide cursed dark-crimson arc)
- Row 3: Cinder Fire Slash (6 frames, blazing orange-gold ember arc)

### `particles.png` (`16 x 16` px, `8 cols x 4 rows` = `128 x 64`)
- Row 0 (`0..7`): Ember glow (0..3), Soft radial light dot (4..7)
- Row 1 (`8..15`): Blood droplets (8..11), Steel sparks (12..15)
- Row 2 (`16..23`): Ash flakes (16..19), Golden Soul Motes (20..23)
- Row 3 (`24..31`): Estus amber orbs (24..27), Dark Acolyte projectile/wisp (28..31)

### `effects.png` (`64 x 64` px, `6 cols x 4 rows` = `384 x 256`)
- Row 0: Parry Golden Starburst Flash (6 frames)
- Row 1: Ground Shockwave Ring (6 frames, expanding stone/ember ring)
- Row 2: Fire Pillar / Ground Flame Eruption (6 frames)
- Row 3: Dark Magic Burst / Blood Splatter Ring (6 frames)

## 6. Audio Assets (`assets/audio/*.wav`)
Mono/Stereo 44.1kHz 16-bit PCM WAV files:
- Combat: `sword_swing_1.wav`, `sword_swing_2.wav`, `sword_heavy.wav`, `hit_flesh.wav`, `hit_armor.wav`, `hit_heavy.wav`, `parry_chime.wav`, `riposte_impact.wav`, `block_clang.wav`
- Movement/Items: `roll_whoosh.wav`, `footstep_stone.wav`, `estus_drink.wav`, `soul_absorb.wav`
- World/UI: `bonfire_lit.wav`, `bonfire_loop.wav`, `lever_clank.wav`, `gate_open.wav`, `fog_enter.wav`, `player_hurt.wav`, `you_died.wav`, `boss_slain.wav`
- Enemies/Bosses: `bell_toll.wav`, `boss_roar.wav`, `fire_wave.wav`, `dark_cast.wav`, `crossbow_fire.wav`
- Ambience/Music: `ambient_cathedral.wav` (seamless loop), `boss_drone.wav` (seamless loop)
