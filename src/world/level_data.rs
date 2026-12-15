//! Handcrafted level blueprint for "Ashes of the Sunken Cathedral".
//!
//! The map is 128 x 96 tiles. Y increases UP in Bevy world space.
//! Every walkable tile has `wall_solid == false` and a non-zero `floor_tiles`
//! entry. Border walls (indices 16..=23) are generated around every carved
//! floor region, with zone-appropriate masonry themes.
//!
//! Layout summary:
//! - Zone 1 `AshenCourtyard`: south-west courtyard, starting bonfire, tutorial
//!   tablets, Iron Poise Ring alcove, locked shortcut gate #0 to the Nave.
//! - Zone 2 `SunkenCloister`: entry hall, crypt wing with treasure chamber,
//!   Mid-Cloister Nave with lever #0, Bonfire #1, and the Bell-Keeper arena.
//! - Zone 3 `BridgeOfCinders`: long ash bridge with abyss/parapets, side
//!   bastion with Estus Shard, far-west landing with lever #1, and the gated
//!   shortcut stair back to Bonfire #1.
//! - Zone 4 `HighBelfry`: final boss hall with Vaelor, crimson aisle, rune
//!   circle, and 8 phase-2 boss braziers.

use crate::shared::components::{EnemyArchetype, PickupKind};
use crate::shared::constants::{MAP_HEIGHT, MAP_WIDTH};
use crate::shared::states::{ActiveBoss, ZoneId};

// ---------------------------------------------------------------------------
// Public data definitions
// ---------------------------------------------------------------------------

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct BonfireDef {
    pub id: usize,
    pub name: &'static str,
    pub tile_x: usize,
    pub tile_y: usize,
    pub initially_lit: bool,
    pub zone: ZoneId,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct ShortcutGateDef {
    pub id: usize,
    pub tile_x: usize,
    pub tile_y: usize,
    pub width_tiles: usize,
    pub zone: ZoneId,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct LeverDef {
    pub id: usize,
    pub target_gate_id: usize,
    pub tile_x: usize,
    pub tile_y: usize,
}

#[derive(Debug, Clone, Copy, PartialEq)]
pub struct EnemySpawnDef {
    pub archetype: EnemyArchetype,
    pub tile_x: usize,
    pub tile_y: usize,
    /// Patrol offset in tiles along X (symmetric around the spawn tile).
    pub patrol_dx: f32,
    /// Patrol offset in tiles along Y (symmetric around the spawn tile).
    pub patrol_dy: f32,
    pub zone: ZoneId,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct PickupDef {
    pub id: usize,
    pub kind: PickupKind,
    pub tile_x: usize,
    pub tile_y: usize,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct LoreTabletDef {
    pub tile_x: usize,
    pub tile_y: usize,
    pub title: &'static str,
    pub text: &'static str,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct TorchDef {
    pub tile_x: usize,
    pub tile_y: usize,
    pub is_brazier: bool,
    pub boss_brazier: Option<ActiveBoss>,
}

#[derive(Debug, Clone, Copy, PartialEq)]
pub struct FogGateDef {
    pub boss: ActiveBoss,
    /// Vertical fog barrier: tile_x is fixed, spanning y = tile_y..tile_y+width_tiles.
    pub tile_x: usize,
    pub tile_y: usize,
    pub width_tiles: usize,
    /// Entry push into the arena from the gate, in tiles (+X = east).
    pub entry_dx: f32,
    pub entry_dy: f32,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct PropDecorDef {
    pub tile_x: usize,
    pub tile_y: usize,
    pub prop_index: usize,
}

#[derive(Debug, Clone)]
pub struct LevelBlueprint {
    pub width: usize,
    pub height: usize,
    /// Floor/wall tile atlas index (0..=31). 0 = abyss/void.
    pub floor_tiles: Vec<u16>,
    /// Solid collision mask. Initially includes gates, pillars, walls, and void.
    pub wall_solid: Vec<bool>,
    pub zones: Vec<ZoneId>,
    pub player_start_tile: (usize, usize),
    pub bonfires: Vec<BonfireDef>,
    pub gates: Vec<ShortcutGateDef>,
    pub levers: Vec<LeverDef>,
    pub enemies: Vec<EnemySpawnDef>,
    pub bell_keeper_tile: (usize, usize),
    pub vaelor_tile: (usize, usize),
    pub pickups: Vec<PickupDef>,
    pub lore_tablets: Vec<LoreTabletDef>,
    pub torches: Vec<TorchDef>,
    pub fog_gates: Vec<FogGateDef>,
    pub decors: Vec<PropDecorDef>,
}

// ---------------------------------------------------------------------------
// Builder helpers
// ---------------------------------------------------------------------------

const TH_GOTHIC: u8 = 0;
const TH_CRYPT: u8 = 1;
const TH_BRIDGE: u8 = 2;
const TH_BELFRY: u8 = 3;

struct LevelBuilder {
    width: usize,
    height: usize,
    floor_tiles: Vec<u16>,
    wall_solid: Vec<bool>,
    zones: Vec<ZoneId>,
    wall_theme: Vec<u8>,
}

impl LevelBuilder {
    fn new() -> Self {
        let width = MAP_WIDTH;
        let height = MAP_HEIGHT;
        let n = width * height;
        Self {
            width,
            height,
            floor_tiles: vec![0; n],
            // Everything starts solid (including void); carved floors clear it.
            wall_solid: vec![true; n],
            zones: vec![ZoneId::AshenCourtyard; n],
            wall_theme: vec![TH_GOTHIC; n],
        }
    }

    #[inline]
    fn idx(&self, x: usize, y: usize) -> usize {
        y * self.width + x
    }

    fn set_floor(&mut self, x: usize, y: usize, tile: u16, zone: ZoneId, theme: u8) {
        debug_assert!(x < self.width && y < self.height, "tile out of bounds");
        debug_assert!(tile > 0 && tile < 32, "invalid floor tile index {tile}");
        let i = self.idx(x, y);
        self.floor_tiles[i] = tile;
        self.wall_solid[i] = false;
        self.zones[i] = zone;
        self.wall_theme[i] = theme;
    }

    /// Inclusive rectangle paint using a per-tile pattern closure.
    fn fill_pattern<F>(
        &mut self,
        x0: usize,
        y0: usize,
        x1: usize,
        y1: usize,
        zone: ZoneId,
        theme: u8,
        tile_fn: F,
    ) where
        F: Fn(usize, usize) -> u16,
    {
        for y in y0..=y1 {
            for x in x0..=x1 {
                let tile = tile_fn(x, y);
                self.set_floor(x, y, tile, zone, theme);
            }
        }
    }

    /// Inclusive rectangle filled with a single tile index.
    fn fill_tile(
        &mut self,
        x0: usize,
        y0: usize,
        x1: usize,
        y1: usize,
        zone: ZoneId,
        theme: u8,
        tile: u16,
    ) {
        self.fill_pattern(x0, y0, x1, y1, zone, theme, |_, _| tile);
    }

    fn paint_h_line(
        &mut self,
        x0: usize,
        x1: usize,
        y: usize,
        tile: u16,
        zone: ZoneId,
        theme: u8,
    ) {
        for x in x0..=x1 {
            self.set_floor(x, y, tile, zone, theme);
        }
    }

    /// 3-tile-tall horizontal crimson carpet (frayed edges + center).
    fn paint_carpet3(
        &mut self,
        x0: usize,
        x1: usize,
        y_mid: usize,
        zone: ZoneId,
        theme: u8,
    ) {
        self.paint_h_line(x0, x1, y_mid - 1, 13, zone, theme);
        self.paint_h_line(x0, x1, y_mid, 12, zone, theme);
        self.paint_h_line(x0, x1, y_mid + 1, 13, zone, theme);
    }

    /// 4-tile-tall horizontal crimson carpet (2-tile center aisle).
    fn paint_carpet4(
        &mut self,
        x0: usize,
        x1: usize,
        y0: usize,
        zone: ZoneId,
        theme: u8,
    ) {
        self.paint_h_line(x0, x1, y0, 13, zone, theme);
        self.paint_h_line(x0, x1, y0 + 1, 12, zone, theme);
        self.paint_h_line(x0, x1, y0 + 2, 12, zone, theme);
        self.paint_h_line(x0, x1, y0 + 3, 13, zone, theme);
    }

    /// Surrounds every carved floor region with solid masonry walls (indices
    /// 16..=23) and themes them according to the adjacent floor's zone style.
    fn generate_walls(&mut self) {
        let w = self.width;
        let h = self.height;
        let is_floor: Vec<bool> = self.floor_tiles.iter().map(|&t| t != 0).collect();
        let themes = self.wall_theme.clone();
        let zones = self.zones.clone();

        for y in 0..h {
            for x in 0..w {
                let i = y * w + x;
                if is_floor[i] {
                    continue;
                }

                // Find an adjacent walkable floor tile (8-neighborhood).
                let mut neighbor: Option<(ZoneId, u8)> = None;
                'search: for dy in -1i32..=1 {
                    for dx in -1i32..=1 {
                        if dx == 0 && dy == 0 {
                            continue;
                        }
                        let nx = x as i32 + dx;
                        let ny = y as i32 + dy;
                        if nx < 0 || ny < 0 || nx >= w as i32 || ny >= h as i32 {
                            continue;
                        }
                        let ni = ny as usize * w + nx as usize;
                        if is_floor[ni] {
                            neighbor = Some((zones[ni], themes[ni]));
                            break 'search;
                        }
                    }
                }

                let Some((zone, theme)) = neighbor else {
                    continue; // Deep abyss/void remains tile 0.
                };

                let has_floor_south = y > 0 && is_floor[(y - 1) * w + x];
                let has_floor_north = y + 1 < h && is_floor[(y + 1) * w + x];
                let tile = match theme {
                    TH_CRYPT => {
                        if has_floor_south {
                            19 // Crypt wall front
                        } else if has_floor_north {
                            20 // Crypt wall top
                        } else if (x + y) % 2 == 0 {
                            19
                        } else {
                            20
                        }
                    }
                    TH_BRIDGE => 21, // Crenellated bridge parapet wall
                    TH_BELFRY => {
                        if has_floor_south {
                            22 // Belfry obsidian pillar wall
                        } else if has_floor_north {
                            23 // Belfry wall top
                        } else if (x + y) % 3 == 0 {
                            23
                        } else {
                            22
                        }
                    }
                    _ => {
                        // Gothic cathedral stone masonry
                        if has_floor_south {
                            if (x + y) % 3 == 0 {
                                17 // Arched niche / pilaster
                            } else {
                                16 // Gothic masonry
                            }
                        } else if has_floor_north {
                            18 // Wall top bevel cap
                        } else if (x + y) % 2 == 0 {
                            16
                        } else {
                            17
                        }
                    }
                };

                self.floor_tiles[i] = tile;
                self.wall_solid[i] = true;
                self.zones[i] = zone;
            }
        }
    }

    /// Adds solid interior columns/pillars over previously carved floor.
    fn add_solid_rect(
        &mut self,
        x0: usize,
        y0: usize,
        x1: usize,
        y1: usize,
        tile: u16,
        zone: ZoneId,
    ) {
        for y in y0..=y1 {
            for x in x0..=x1 {
                let i = self.idx(x, y);
                debug_assert!(
                    self.floor_tiles[i] != 0 && !self.wall_solid[i],
                    "column at ({x},{y}) must be placed on carved floor"
                );
                self.floor_tiles[i] = tile;
                self.wall_solid[i] = true;
                self.zones[i] = zone;
            }
        }
    }

    /// Keeps gate tiles as floor visuals but marks them solid initially.
    fn make_gate_solid(&mut self, tile_x: usize, tile_y: usize, width_tiles: usize) {
        for dx in 0..width_tiles {
            let i = self.idx(tile_x + dx, tile_y);
            debug_assert!(self.floor_tiles[i] != 0, "gate must sit on carved floor");
            self.wall_solid[i] = true;
        }
    }
}

// ---------------------------------------------------------------------------
// Deterministic tile pattern functions (indices from tileset.png)
// ---------------------------------------------------------------------------

#[inline]
fn hash2(x: usize, y: usize) -> usize {
    (x * 37 + y * 91 + x * y * 13 + x * x * 3 + y * y * 5) % 101
}

/// Courtyard cobblestone: 1 (A), 2 (moss/ash), 3 (cracked), 15 (ash drift).
fn courtyard_tile(x: usize, y: usize) -> u16 {
    match hash2(x, y) % 29 {
        0 => 15,
        1 | 6 | 11 | 16 | 22 => 3,
        4 | 9 | 14 | 19 | 25 => 2,
        _ => 1,
    }
}

/// Cloister dark marble: 4 (A), 5 (inlay), 24 (iron grate), 29 (blood).
fn cloister_tile(x: usize, y: usize) -> u16 {
    match hash2(x, y) % 37 {
        0 => 29,
        1 => 24,
        3 | 7 | 12 | 19 | 27 => 5,
        _ => 4,
    }
}

/// Crypt damp stone: 6 (A), 7 (bones/grate), 24 (iron grate), 29 (blood).
fn crypt_tile(x: usize, y: usize) -> u16 {
    match hash2(x, y) % 31 {
        0 | 8 => 29,
        1 | 5 => 24,
        3 | 9 | 15 | 21 | 27 => 7,
        _ => 6,
    }
}

/// Bridge stone paving: 8 (A), 9 (ash-dusted B), 15 (ash drift).
fn bridge_tile(x: usize, y: usize) -> u16 {
    match hash2(x, y) % 23 {
        0 | 6 => 15,
        _ => {
            if hash2(x, y) % 2 == 0 {
                8
            } else {
                9
            }
        }
    }
}

/// Belfry sanctum floor: ornate bronze checker (10 / 11).
fn belfry_tile(x: usize, y: usize) -> u16 {
    if (x + y) % 2 == 0 {
        10
    } else {
        11
    }
}

// ---------------------------------------------------------------------------
// Blueprint construction
// ---------------------------------------------------------------------------

pub fn build_cathedral_level() -> LevelBlueprint {
    let mut b = LevelBuilder::new();
    let ac = ZoneId::AshenCourtyard;
    let sc = ZoneId::SunkenCloister;
    let bc = ZoneId::BridgeOfCinders;
    let hb = ZoneId::HighBelfry;

    // =======================================================================
    // ZONE 1 — ASHEN COURTYARD (south-west)
    // =======================================================================
    // Main courtyard square x=7..=42, y=7..=32
    b.fill_pattern(7, 7, 42, 32, ac, TH_GOTHIC, courtyard_tile);
    // West side alcove (Iron Poise Ring) x=3..=7, y=21..=27
    b.fill_pattern(3, 21, 7, 27, ac, TH_GOTHIC, courtyard_tile);
    // East archway threshold leading to the Cloister (y=16..=20)
    b.fill_tile(42, 16, 45, 20, ac, TH_GOTHIC, 14);
    // North-west shortcut stair #0 (courtyard y=32 -> nave y=40)
    b.fill_tile(18, 33, 20, 39, sc, TH_GOTHIC, 14);

    // =======================================================================
    // ZONE 2 — SUNKEN CLOISTER & CRYPT (south-east & center)
    // =======================================================================
    // Cloister Entry Hall x=46..=64, y=10..=24
    b.fill_pattern(46, 10, 64, 24, sc, TH_GOTHIC, cloister_tile);
    // Grand stair corridor Entry -> Mid-Cloister Nave x=42..=48, y=24..=40
    b.fill_pattern(42, 24, 48, 40, sc, TH_GOTHIC, |x, y| {
        if y % 4 == 0 {
            14
        } else {
            cloister_tile(x, y)
        }
    });
    // Mid-Cloister Nave x=18..=46, y=40..=58 (lever #0 above shortcut #0)
    b.fill_pattern(18, 40, 46, 58, sc, TH_GOTHIC, cloister_tile);
    // Winding crypt corridor Entry -> Crypt Antechamber
    b.fill_pattern(64, 17, 72, 21, sc, TH_GOTHIC, cloister_tile);
    // Crypt treasure chamber passage (x=69..=73, y=14..=18) + chamber (x=66..=80, y=8..=14)
    b.fill_pattern(69, 14, 73, 18, sc, TH_CRYPT, crypt_tile);
    b.fill_pattern(66, 8, 80, 14, sc, TH_CRYPT, crypt_tile);
    // Crypt Antechamber x=72..=84, y=14..=26
    b.fill_pattern(72, 14, 84, 26, sc, TH_CRYPT, crypt_tile);
    // Corridor Antechamber -> Crypt Hall
    b.fill_pattern(84, 16, 90, 20, sc, TH_CRYPT, crypt_tile);
    // Crypt Hall (blood-stained) x=90..=106, y=10..=24
    b.fill_pattern(90, 10, 106, 24, sc, TH_CRYPT, crypt_tile);
    // Nave -> Bonfire Hall wide corridor x=46..=54, y=44..=52
    b.fill_pattern(46, 44, 54, 52, sc, TH_GOTHIC, cloister_tile);
    // Bonfire Hall x=54..=66, y=48..=62 (Bonfire #1 at 62,56)
    b.fill_pattern(54, 48, 66, 62, sc, TH_GOTHIC, cloister_tile);
    // Arena approach corridor x=66..=76, y=48..=52
    b.fill_pattern(66, 48, 76, 52, sc, TH_GOTHIC, cloister_tile);
    // East Crypt Sanctum (Bell-Keeper arena) x=76..=108, y=38..=60
    b.fill_pattern(76, 38, 108, 60, sc, TH_GOTHIC, cloister_tile);
    // Arena east exit corridor x=108..=114, y=54..=66
    b.fill_pattern(108, 54, 114, 66, sc, TH_GOTHIC, cloister_tile);
    // Long approach corridor under the High Belfry x=70..=114, y=62..=66
    b.fill_pattern(70, 62, 114, 66, sc, TH_GOTHIC, cloister_tile);
    // Shortcut #1 stair (Bonfire Hall -> Bridge of Cinders) x=64..=66, y=63..=73
    b.fill_tile(64, 63, 66, 73, bc, TH_GOTHIC, 14);

    // =======================================================================
    // ZONE 3 — BRIDGE OF CINDERS (north-west to north-center)
    // =======================================================================
    // Main bridge walkway x=14..=68, y=73..=78 (parapets auto-generated)
    b.fill_pattern(14, 73, 68, 78, bc, TH_BRIDGE, bridge_tile);
    // Side bastion with Estus Shard: room x=30..=38, y=64..=71 + neck y=72
    b.fill_pattern(30, 64, 38, 71, bc, TH_BRIDGE, bridge_tile);
    b.fill_pattern(32, 72, 36, 72, bc, TH_BRIDGE, bridge_tile);
    // Far-west landing x=9..=14, y=70..=81 (lever #1 at 11,76)
    b.fill_pattern(9, 70, 14, 81, bc, TH_BRIDGE, bridge_tile);
    // East bridge landing / vertical connector to Belfry approach x=68..=72, y=64..=79
    b.fill_pattern(68, 64, 72, 79, bc, TH_BRIDGE, bridge_tile);

    // =======================================================================
    // ZONE 4 — HIGH BELFRY SANCTUM (north-east, final boss arena)
    // =======================================================================
    // Fog gate entrance corridor x=72..=75, y=76..=79
    b.fill_pattern(72, 76, 75, 79, hb, TH_BELFRY, belfry_tile);
    // Grand cathedral hall x=75..=116, y=68..=88
    b.fill_pattern(75, 68, 116, 88, hb, TH_BELFRY, belfry_tile);

    // =======================================================================
    // Floor features, carpets, and ornate inlays
    // =======================================================================
    // Entry Hall iron grate + blood-stained flagstones
    b.fill_tile(54, 14, 57, 16, sc, TH_GOTHIC, 24);
    for y in 18..=21 {
        for x in 49..=54 {
            if (x + y) % 3 == 0 {
                b.set_floor(x, y, 29, sc, TH_GOTHIC);
            }
        }
    }
    // Crypt Hall iron grate strip
    b.fill_tile(95, 17, 99, 18, sc, TH_CRYPT, 24);

    // Crimson cathedral carpet: Nave -> Bonfire Hall -> Bell-Keeper Arena
    b.paint_carpet3(28, 46, 50, sc, TH_GOTHIC);
    b.paint_carpet3(46, 54, 50, sc, TH_GOTHIC);
    b.paint_carpet3(54, 66, 50, sc, TH_GOTHIC);
    b.paint_carpet3(66, 75, 50, sc, TH_GOTHIC);
    b.paint_carpet3(76, 88, 50, sc, TH_GOTHIC);
    // Bell-Keeper scorched floor ring (tile 30) and bloodied inner dais (tile 29)
    for dy in -3i32..=3 {
        for dx in -3i32..=3 {
            let x = (92i32 + dx) as usize;
            let y = (50i32 + dy) as usize;
            let ring = dx.abs().max(dy.abs());
            if ring == 3 {
                b.set_floor(x, y, 30, sc, TH_GOTHIC);
            } else if dx.abs() <= 1 && dy.abs() <= 1 {
                b.set_floor(x, y, 29, sc, TH_GOTHIC);
            }
        }
    }

    // High Belfry crimson aisle leading from fog gate toward Vaelor
    b.paint_carpet4(76, 91, 76, hb, TH_BELFRY);
    // Vaelor's golden rune circle (tile 31) and scorched inner ring (tile 30)
    for y in 68..=88 {
        for x in 75..=116 {
            let dx = x as i32 - 98;
            let dy = y as i32 - 78;
            let d2 = dx * dx + dy * dy;
            if d2 == 0 {
                b.set_floor(x, y, 31, hb, TH_BELFRY);
            } else if d2 <= 4 {
                b.set_floor(x, y, 30, hb, TH_BELFRY);
            } else if (9..=20).contains(&d2) {
                b.set_floor(x, y, 31, hb, TH_BELFRY);
            }
        }
    }

    // Auto-border every carved floor region with themed solid masonry walls.
    b.generate_walls();

    // ---- Interior solid pillars / columns (placed after walls) ----
    // Courtyard pillars (4 x 2x2 blocks)
    b.add_solid_rect(22, 14, 23, 15, 17, ac);
    b.add_solid_rect(32, 14, 33, 15, 17, ac);
    b.add_solid_rect(22, 24, 23, 25, 17, ac);
    b.add_solid_rect(32, 24, 33, 25, 17, ac);
    // Mid-Cloister Nave colonnade
    b.add_solid_rect(24, 42, 25, 43, 17, sc);
    b.add_solid_rect(38, 42, 39, 43, 17, sc);
    b.add_solid_rect(24, 55, 25, 56, 17, sc);
    b.add_solid_rect(38, 55, 39, 56, 17, sc);
    // Bell-Keeper arena pillars
    b.add_solid_rect(86, 43, 87, 44, 17, sc);
    b.add_solid_rect(97, 43, 98, 44, 17, sc);
    b.add_solid_rect(86, 55, 87, 56, 17, sc);
    b.add_solid_rect(97, 55, 98, 56, 17, sc);
    // Crypt Hall pillars
    b.add_solid_rect(92, 22, 93, 23, 19, sc);
    b.add_solid_rect(104, 22, 105, 23, 19, sc);
    // High Belfry flanking obsidian columns
    b.add_solid_rect(80, 70, 81, 71, 22, hb);
    b.add_solid_rect(96, 70, 97, 71, 22, hb);
    b.add_solid_rect(112, 70, 113, 71, 22, hb);
    b.add_solid_rect(80, 85, 81, 86, 22, hb);
    b.add_solid_rect(96, 85, 97, 86, 22, hb);
    b.add_solid_rect(112, 85, 113, 86, 22, hb);

    // Gates start locked/solid; the world module toggles these open.
    b.make_gate_solid(18, 35, 3);
    b.make_gate_solid(64, 66, 3);

    let LevelBuilder {
        width,
        height,
        floor_tiles,
        wall_solid,
        zones,
        wall_theme: _,
    } = b;

    // =======================================================================
    // Entity / prop definitions
    // =======================================================================
    let bonfires = vec![
        BonfireDef {
            id: 0,
            name: "BONFIRE OF THE BROKEN BELL",
            tile_x: 14,
            tile_y: 14,
            initially_lit: true,
            zone: ZoneId::AshenCourtyard,
        },
        BonfireDef {
            id: 1,
            name: "CLOISTER NAVE",
            tile_x: 62,
            tile_y: 56,
            initially_lit: false,
            zone: ZoneId::SunkenCloister,
        },
    ];

    let gates = vec![
        ShortcutGateDef {
            id: 0,
            tile_x: 18,
            tile_y: 35,
            width_tiles: 3,
            zone: ZoneId::SunkenCloister,
        },
        ShortcutGateDef {
            id: 1,
            tile_x: 64,
            tile_y: 66,
            width_tiles: 3,
            zone: ZoneId::BridgeOfCinders,
        },
    ];

    let levers = vec![
        LeverDef {
            id: 0,
            target_gate_id: 0,
            tile_x: 19,
            tile_y: 41,
        },
        LeverDef {
            id: 1,
            target_gate_id: 1,
            tile_x: 11,
            tile_y: 76,
        },
    ];

    let enemies = vec![
        // ---- Ashen Courtyard ----
        EnemySpawnDef {
            archetype: EnemyArchetype::HollowSoldier,
            tile_x: 26,
            tile_y: 19,
            patrol_dx: 4.0,
            patrol_dy: 0.0,
            zone: ZoneId::AshenCourtyard,
        },
        EnemySpawnDef {
            archetype: EnemyArchetype::HollowSoldier,
            tile_x: 37,
            tile_y: 27,
            patrol_dx: 0.0,
            patrol_dy: 3.0,
            zone: ZoneId::AshenCourtyard,
        },
        EnemySpawnDef {
            archetype: EnemyArchetype::HollowSoldier,
            tile_x: 11,
            tile_y: 25,
            patrol_dx: 3.0,
            patrol_dy: 0.0,
            zone: ZoneId::AshenCourtyard,
        },
        EnemySpawnDef {
            archetype: EnemyArchetype::HollowSoldier,
            tile_x: 30,
            tile_y: 9,
            patrol_dx: 4.0,
            patrol_dy: 0.0,
            zone: ZoneId::AshenCourtyard,
        },
        EnemySpawnDef {
            archetype: EnemyArchetype::Crossbowman,
            tile_x: 39,
            tile_y: 29,
            patrol_dx: 0.0,
            patrol_dy: 0.0,
            zone: ZoneId::AshenCourtyard,
        },
        EnemySpawnDef {
            archetype: EnemyArchetype::Crossbowman,
            tile_x: 11,
            tile_y: 30,
            patrol_dx: 0.0,
            patrol_dy: 0.0,
            zone: ZoneId::AshenCourtyard,
        },
        // ---- Sunken Cloister: Entry & crypts ----
        EnemySpawnDef {
            archetype: EnemyArchetype::HollowSoldier,
            tile_x: 52,
            tile_y: 18,
            patrol_dx: 4.0,
            patrol_dy: 0.0,
            zone: ZoneId::SunkenCloister,
        },
        EnemySpawnDef {
            archetype: EnemyArchetype::HollowSoldier,
            tile_x: 58,
            tile_y: 13,
            patrol_dx: 0.0,
            patrol_dy: 2.0,
            zone: ZoneId::SunkenCloister,
        },
        EnemySpawnDef {
            archetype: EnemyArchetype::HollowSoldier,
            tile_x: 26,
            tile_y: 52,
            patrol_dx: 4.0,
            patrol_dy: 0.0,
            zone: ZoneId::SunkenCloister,
        },
        EnemySpawnDef {
            archetype: EnemyArchetype::Crossbowman,
            tile_x: 50,
            tile_y: 22,
            patrol_dx: 0.0,
            patrol_dy: 0.0,
            zone: ZoneId::SunkenCloister,
        },
        EnemySpawnDef {
            archetype: EnemyArchetype::Crossbowman,
            tile_x: 103,
            tile_y: 11,
            patrol_dx: 0.0,
            patrol_dy: 0.0,
            zone: ZoneId::SunkenCloister,
        },
        EnemySpawnDef {
            archetype: EnemyArchetype::Skeleton,
            tile_x: 70,
            tile_y: 13,
            patrol_dx: 2.0,
            patrol_dy: 0.0,
            zone: ZoneId::SunkenCloister,
        },
        EnemySpawnDef {
            archetype: EnemyArchetype::Skeleton,
            tile_x: 77,
            tile_y: 13,
            patrol_dx: 0.0,
            patrol_dy: 0.0,
            zone: ZoneId::SunkenCloister,
        },
        EnemySpawnDef {
            archetype: EnemyArchetype::Skeleton,
            tile_x: 95,
            tile_y: 14,
            patrol_dx: 3.0,
            patrol_dy: 0.0,
            zone: ZoneId::SunkenCloister,
        },
        EnemySpawnDef {
            archetype: EnemyArchetype::Skeleton,
            tile_x: 94,
            tile_y: 20,
            patrol_dx: 2.0,
            patrol_dy: 0.0,
            zone: ZoneId::SunkenCloister,
        },
        EnemySpawnDef {
            archetype: EnemyArchetype::Skeleton,
            tile_x: 35,
            tile_y: 46,
            patrol_dx: 4.0,
            patrol_dy: 0.0,
            zone: ZoneId::SunkenCloister,
        },
        EnemySpawnDef {
            archetype: EnemyArchetype::Acolyte,
            tile_x: 45,
            tile_y: 32,
            patrol_dx: 0.0,
            patrol_dy: 3.0,
            zone: ZoneId::SunkenCloister,
        },
        EnemySpawnDef {
            archetype: EnemyArchetype::Acolyte,
            tile_x: 80,
            tile_y: 17,
            patrol_dx: 2.0,
            patrol_dy: 0.0,
            zone: ZoneId::SunkenCloister,
        },
        EnemySpawnDef {
            archetype: EnemyArchetype::Acolyte,
            tile_x: 101,
            tile_y: 20,
            patrol_dx: 0.0,
            patrol_dy: 2.0,
            zone: ZoneId::SunkenCloister,
        },
        // ---- Bridge of Cinders ----
        EnemySpawnDef {
            archetype: EnemyArchetype::Halberdier,
            tile_x: 32,
            tile_y: 75,
            patrol_dx: 6.0,
            patrol_dy: 0.0,
            zone: ZoneId::BridgeOfCinders,
        },
        EnemySpawnDef {
            archetype: EnemyArchetype::Halberdier,
            tile_x: 52,
            tile_y: 76,
            patrol_dx: 6.0,
            patrol_dy: 0.0,
            zone: ZoneId::BridgeOfCinders,
        },
        EnemySpawnDef {
            archetype: EnemyArchetype::Crossbowman,
            tile_x: 20,
            tile_y: 75,
            patrol_dx: 0.0,
            patrol_dy: 0.0,
            zone: ZoneId::BridgeOfCinders,
        },
        EnemySpawnDef {
            archetype: EnemyArchetype::Crossbowman,
            tile_x: 60,
            tile_y: 76,
            patrol_dx: 0.0,
            patrol_dy: 0.0,
            zone: ZoneId::BridgeOfCinders,
        },
        EnemySpawnDef {
            archetype: EnemyArchetype::Acolyte,
            tile_x: 46,
            tile_y: 74,
            patrol_dx: 2.0,
            patrol_dy: 0.0,
            zone: ZoneId::BridgeOfCinders,
        },
    ];

    let pickups = vec![
        PickupDef {
            id: 0,
            kind: PickupKind::IronPoiseRing,
            tile_x: 5,
            tile_y: 24,
        },
        PickupDef {
            id: 1,
            kind: PickupKind::AshenResin,
            tile_x: 68,
            tile_y: 10,
        },
        PickupDef {
            id: 2,
            kind: PickupKind::EstusShard,
            tile_x: 73,
            tile_y: 11,
        },
        PickupDef {
            id: 3,
            kind: PickupKind::SoulCache(350),
            tile_x: 78,
            tile_y: 11,
        },
        PickupDef {
            id: 4,
            kind: PickupKind::SoulCache(500),
            tile_x: 70,
            tile_y: 50,
        },
        PickupDef {
            id: 5,
            kind: PickupKind::EstusShard,
            tile_x: 34,
            tile_y: 67,
        },
    ];

    let lore_tablets = vec![
        LoreTabletDef {
            tile_x: 10,
            tile_y: 15,
            title: "ASHEN WAYFARER'S OATH",
            text: "WASD Move · SPACE Dodge Roll (i-frames)",
        },
        LoreTabletDef {
            tile_x: 14,
            tile_y: 18,
            title: "CREED OF STEEL",
            text: "LMB Light Combo · SHIFT+LMB Heavy · RMB Block · Q/F Parry",
        },
        LoreTabletDef {
            tile_x: 18,
            tile_y: 15,
            title: "EMBERS OF THE SANCTUM",
            text: "R Estus Flask · TAB Lock-On · E Bonfire & Interact",
        },
    ];

    let mut torches = Vec::new();
    // Helper-style closures are avoided so the final vector stays pure data.
    // ---- Zone 1 torches & braziers ----
    for &(x, y) in &[(8, 8), (41, 8), (8, 31), (41, 31)] {
        torches.push(TorchDef {
            tile_x: x,
            tile_y: y,
            is_brazier: true,
            boss_brazier: None,
        });
    }
    for &(x, y) in &[
        (14, 8),
        (26, 8),
        (36, 8),
        (8, 17),
        (8, 28),
        (41, 15),
        (41, 21),
        (15, 31),
        (23, 31),
    ] {
        torches.push(TorchDef {
            tile_x: x,
            tile_y: y,
            is_brazier: false,
            boss_brazier: None,
        });
    }

    // ---- Zone 2 regular braziers ----
    for &(x, y) in &[
        (28, 42),
        (44, 42),
        (28, 56),
        (44, 56),
        (75, 48),
        (75, 52),
        (80, 41),
        (104, 41),
        (80, 57),
        (104, 57),
        (98, 11),
        (98, 23),
    ] {
        torches.push(TorchDef {
            tile_x: x,
            tile_y: y,
            is_brazier: true,
            boss_brazier: None,
        });
    }
    // ---- Zone 2 wall/standing torches ----
    for &(x, y) in &[
        // Entry
        (47, 11),
        (63, 11),
        (47, 23),
        (63, 23),
        // Entry -> Nave stair
        (43, 25),
        (47, 25),
        (43, 38),
        (47, 38),
        // Crypt corridor
        (68, 19),
        // Mid-Cloister Nave
        (19, 44),
        (19, 54),
        (36, 41),
        (36, 57),
        // Nave -> Bonfire corridor
        (47, 45),
        (53, 49),
        // Bonfire Hall
        (55, 49),
        (55, 60),
        (60, 60),
        (64, 52),
        // Arena approach
        (67, 49),
        (67, 51),
        // Bell-Keeper arena
        (78, 48),
        (78, 52),
        // Arena east exit
        (112, 56),
        (112, 63),
        // Long approach corridor under the Belfry
        (78, 63),
        (88, 65),
        (96, 63),
        (104, 65),
        // Belfry approach connector
        (69, 70),
        (71, 78),
        // Crypt treasure chamber / passage
        (67, 9),
        (79, 9),
        (71, 16),
        // Crypt Antechamber
        (74, 15),
        (82, 24),
        // Antechamber -> Crypt Hall
        (86, 17),
        (88, 19),
        // Crypt Hall
        (91, 13),
        (105, 13),
        (99, 16),
    ] {
        torches.push(TorchDef {
            tile_x: x,
            tile_y: y,
            is_brazier: false,
            boss_brazier: None,
        });
    }

    // ---- Zone 3 braziers: bridge pairs, bastion, west landing ----
    for &(x, y) in &[
        (18, 73),
        (18, 78),
        (28, 73),
        (28, 78),
        (42, 73),
        (42, 78),
        (56, 73),
        (56, 78),
        (31, 69),
        (37, 69),
        (10, 80),
        (13, 80),
    ] {
        torches.push(TorchDef {
            tile_x: x,
            tile_y: y,
            is_brazier: true,
            boss_brazier: None,
        });
    }
    // ---- Zone 3 standing torches ----
    for &(x, y) in &[(31, 65), (37, 65), (10, 71), (13, 71)] {
        torches.push(TorchDef {
            tile_x: x,
            tile_y: y,
            is_brazier: false,
            boss_brazier: None,
        });
    }

    // ---- Zone 4: 8 Vaelor boss arena braziers (ignite in Phase 2) ----
    for &(x, y) in &[
        (113, 78),
        (109, 83),
        (98, 83),
        (87, 83),
        (83, 78),
        (87, 73),
        (98, 73),
        (109, 73),
    ] {
        torches.push(TorchDef {
            tile_x: x,
            tile_y: y,
            is_brazier: true,
            boss_brazier: Some(ActiveBoss::Vaelor),
        });
    }
    // ---- Zone 4 standing torches ----
    for &(x, y) in &[(77, 73), (77, 82), (115, 72), (115, 83)] {
        torches.push(TorchDef {
            tile_x: x,
            tile_y: y,
            is_brazier: false,
            boss_brazier: None,
        });
    }

    let fog_gates = vec![
        FogGateDef {
            boss: ActiveBoss::BellKeeper,
            tile_x: 76,
            tile_y: 48,
            width_tiles: 5,
            entry_dx: 2.0,
            entry_dy: 0.0,
        },
        FogGateDef {
            boss: ActiveBoss::Vaelor,
            tile_x: 72,
            tile_y: 76,
            width_tiles: 4,
            entry_dx: 2.0,
            entry_dy: 0.0,
        },
    ];

    // Gothic gargoyle statues (props.png index 23) flanking doors and arenas.
    let decor_tiles: &[(usize, usize)] = &[
        // Courtyard: north gate + east archway
        (17, 32),
        (21, 32),
        (40, 14),
        (40, 22),
        // Entry Hall
        (50, 11),
        (50, 23),
        // Mid-Cloister Nave
        (21, 41),
        (45, 44),
        (45, 52),
        // Treasure chamber
        (66, 14),
        (80, 14),
        // Crypt Hall entrance
        (91, 16),
        (91, 20),
        // Bell-Keeper arena
        (77, 46),
        (77, 54),
        (106, 39),
        (106, 59),
        // Bridge bastion approach
        (31, 73),
        (37, 73),
        // High Belfry corners + entrance
        (76, 75),
        (76, 80),
        (76, 69),
        (76, 87),
        (115, 69),
        (115, 87),
    ];
    let decors = decor_tiles
        .iter()
        .map(|&(tile_x, tile_y)| PropDecorDef {
            tile_x,
            tile_y,
            prop_index: 23,
        })
        .collect();

    LevelBlueprint {
        width,
        height,
        floor_tiles,
        wall_solid,
        zones,
        player_start_tile: (14, 11),
        bonfires,
        gates,
        levers,
        enemies,
        bell_keeper_tile: (92, 50),
        vaelor_tile: (98, 78),
        pickups,
        lore_tablets,
        torches,
        fog_gates,
        decors,
    }
}

// ---------------------------------------------------------------------------
// Tests: map invariants, clearance, and BFS reachability
// ---------------------------------------------------------------------------

#[cfg(test)]
mod tests {
    use super::*;
    use crate::shared::components::{EnemyArchetype, PickupKind};
    use crate::shared::states::{ActiveBoss, ZoneId};
    use std::collections::VecDeque;

    fn is_walkable(bp: &LevelBlueprint, x: usize, y: usize) -> bool {
        if x >= bp.width || y >= bp.height {
            return false;
        }
        let i = y * bp.width + x;
        !bp.wall_solid[i] && bp.floor_tiles[i] != 0
    }

    fn assert_clear_walkable(bp: &LevelBlueprint, x: usize, y: usize, label: &str) {
        assert!(
            x > 0 && y > 0 && x + 1 < bp.width && y + 1 < bp.height,
            "{label} at ({x},{y}) is too close to the map edge"
        );
        for dy in -1i32..=1 {
            for dx in -1i32..=1 {
                let nx = (x as i32 + dx) as usize;
                let ny = (y as i32 + dy) as usize;
                assert!(
                    is_walkable(bp, nx, ny),
                    "{label} at ({x},{y}) lacks walkable clearance at ({nx},{ny})"
                );
            }
        }
    }

    fn bfs_from(bp: &LevelBlueprint, start: (usize, usize)) -> Vec<bool> {
        let w = bp.width;
        let h = bp.height;
        let mut seen = vec![false; w * h];
        let mut queue = VecDeque::new();
        if is_walkable(bp, start.0, start.1) {
            seen[start.1 * w + start.0] = true;
            queue.push_back(start);
        }
        while let Some((x, y)) = queue.pop_front() {
            let neighbors = [(1i32, 0i32), (-1, 0), (0, 1), (0, -1)];
            for (dx, dy) in neighbors {
                let nx = x as i32 + dx;
                let ny = y as i32 + dy;
                if nx < 0 || ny < 0 || nx >= w as i32 || ny >= h as i32 {
                    continue;
                }
                let nx = nx as usize;
                let ny = ny as usize;
                let ni = ny * w + nx;
                if !seen[ni] && is_walkable(bp, nx, ny) {
                    seen[ni] = true;
                    queue.push_back((nx, ny));
                }
            }
        }
        seen
    }

    #[test]
    fn blueprint_dimensions_and_bounds() {
        let bp = build_cathedral_level();
        assert_eq!(bp.width, MAP_WIDTH);
        assert_eq!(bp.height, MAP_HEIGHT);
        assert_eq!(bp.width, 128);
        assert_eq!(bp.height, 96);
        let n = bp.width * bp.height;
        assert_eq!(bp.floor_tiles.len(), n);
        assert_eq!(bp.wall_solid.len(), n);
        assert_eq!(bp.zones.len(), n);
        for (i, &tile) in bp.floor_tiles.iter().enumerate() {
            assert!(tile <= 31, "tile index {tile} out of range at index {i}");
        }

        assert_eq!(bp.bonfires.len(), 2);
        assert_eq!(bp.gates.len(), 2);
        assert_eq!(bp.levers.len(), 2);
        assert_eq!(bp.pickups.len(), 6);
        assert_eq!(bp.lore_tablets.len(), 3);
        assert_eq!(bp.fog_gates.len(), 2);
        assert_eq!(bp.enemies.len(), 24);
    }

    #[test]
    fn walkable_tiles_are_non_zero_and_solid_tiles_are_set() {
        let bp = build_cathedral_level();
        for i in 0..bp.floor_tiles.len() {
            if !bp.wall_solid[i] {
                assert_ne!(
                    bp.floor_tiles[i], 0,
                    "walkable tile at index {i} has void floor tile"
                );
            }
        }
        // Map borders must be solid void.
        for x in 0..bp.width {
            assert!(bp.wall_solid[x]);
            assert!(bp.wall_solid[(bp.height - 1) * bp.width + x]);
        }
        for y in 0..bp.height {
            assert!(bp.wall_solid[y * bp.width]);
            assert!(bp.wall_solid[y * bp.width + (bp.width - 1)]);
        }
    }

    #[test]
    fn required_entities_have_one_tile_clearance() {
        let bp = build_cathedral_level();

        assert_clear_walkable(&bp, bp.player_start_tile.0, bp.player_start_tile.1, "player start");

        for (i, b) in bp.bonfires.iter().enumerate() {
            assert_eq!(b.id, i);
            assert_clear_walkable(&bp, b.tile_x, b.tile_y, &format!("bonfire {i}"));
            assert_eq!(
                bp.zones[b.tile_y * bp.width + b.tile_x],
                b.zone,
                "bonfire {i} zone mismatch"
            );
        }
        assert!(bp.bonfires[0].initially_lit);
        assert!(!bp.bonfires[1].initially_lit);
        assert_eq!(bp.bonfires[0].tile_x, 14);
        assert_eq!(bp.bonfires[0].tile_y, 14);
        assert_eq!(bp.bonfires[0].name, "BONFIRE OF THE BROKEN BELL");
        assert_eq!(bp.bonfires[1].tile_x, 62);
        assert_eq!(bp.bonfires[1].tile_y, 56);
        assert_eq!(bp.bonfires[1].name, "CLOISTER NAVE");

        for (i, e) in bp.enemies.iter().enumerate() {
            assert_clear_walkable(
                &bp,
                e.tile_x,
                e.tile_y,
                &format!("enemy {i} ({:?})", e.archetype),
            );
            assert_eq!(
                bp.zones[e.tile_y * bp.width + e.tile_x],
                e.zone,
                "enemy {i} zone mismatch"
            );
        }

        assert_clear_walkable(&bp, bp.bell_keeper_tile.0, bp.bell_keeper_tile.1, "Bell-Keeper");
        assert_clear_walkable(&bp, bp.vaelor_tile.0, bp.vaelor_tile.1, "Vaelor");
        assert_eq!(
            bp.zones[bp.bell_keeper_tile.1 * bp.width + bp.bell_keeper_tile.0],
            ZoneId::SunkenCloister
        );
        assert_eq!(
            bp.zones[bp.vaelor_tile.1 * bp.width + bp.vaelor_tile.0],
            ZoneId::HighBelfry
        );

        for (i, p) in bp.pickups.iter().enumerate() {
            assert_eq!(p.id, i);
            assert_clear_walkable(&bp, p.tile_x, p.tile_y, &format!("pickup {i}"));
        }
        assert_eq!(bp.pickups[0].kind, PickupKind::IronPoiseRing);
        assert_eq!(bp.pickups[1].kind, PickupKind::AshenResin);
        assert_eq!(bp.pickups[2].kind, PickupKind::EstusShard);
        assert_eq!(bp.pickups[3].kind, PickupKind::SoulCache(350));
        assert_eq!(bp.pickups[4].kind, PickupKind::SoulCache(500));
        assert_eq!(bp.pickups[5].kind, PickupKind::EstusShard);

        for (i, l) in bp.levers.iter().enumerate() {
            assert_eq!(l.id, i);
            assert_clear_walkable(&bp, l.tile_x, l.tile_y, &format!("lever {i}"));
        }

        for (i, t) in bp.lore_tablets.iter().enumerate() {
            assert_clear_walkable(&bp, t.tile_x, t.tile_y, &format!("lore tablet {i}"));
            assert!(!t.title.is_empty());
            assert!(!t.text.is_empty());
        }

        // Torches, decors, and fog gates must sit on walkable floor tiles.
        for (i, t) in bp.torches.iter().enumerate() {
            assert!(
                is_walkable(&bp, t.tile_x, t.tile_y),
                "torch {i} at ({},{}) is not on walkable floor",
                t.tile_x,
                t.tile_y
            );
        }
        for (i, d) in bp.decors.iter().enumerate() {
            assert!(
                is_walkable(&bp, d.tile_x, d.tile_y),
                "decor {i} at ({},{}) is not on walkable floor",
                d.tile_x,
                d.tile_y
            );
        }
        for (i, g) in bp.fog_gates.iter().enumerate() {
            for dy in 0..g.width_tiles {
                assert!(
                    is_walkable(&bp, g.tile_x, g.tile_y + dy),
                    "fog gate {i} tile ({},{}) is not walkable",
                    g.tile_x,
                    g.tile_y + dy
                );
            }
        }
    }

    #[test]
    fn shortcut_gates_start_solid_with_floor_visual_and_link_to_levers() {
        let bp = build_cathedral_level();
        for (i, g) in bp.gates.iter().enumerate() {
            assert_eq!(g.id, i);
            for dx in 0..g.width_tiles {
                let x = g.tile_x + dx;
                let y = g.tile_y;
                let idx = y * bp.width + x;
                assert!(
                    bp.wall_solid[idx],
                    "gate {i} tile ({x},{y}) must start solid"
                );
                assert_ne!(
                    bp.floor_tiles[idx], 0,
                    "gate {i} tile ({x},{y}) needs a floor tile for when it opens"
                );
                assert_eq!(bp.zones[idx], g.zone, "gate {i} zone mismatch");
            }
        }
        for l in &bp.levers {
            assert!(l.target_gate_id < bp.gates.len());
        }
        assert_eq!(bp.levers[0].target_gate_id, 0);
        assert_eq!(bp.levers[1].target_gate_id, 1);
        // Lever #0 sits right above shortcut gate #0; lever #1 at far end of bridge.
        assert!(bp.levers[0].tile_y > bp.gates[0].tile_y);
        assert_eq!(bp.levers[0].tile_x, bp.gates[0].tile_x + 1);
        assert!(bp.levers[1].tile_x < bp.gates[1].tile_x);
        assert!(bp.levers[1].tile_x < 20);
    }

    #[test]
    fn main_path_bfs_reachability_with_gates_closed() {
        let bp = build_cathedral_level();
        let seen = bfs_from(&bp, bp.player_start_tile);
        let reached = |x: usize, y: usize| -> bool {
            x < bp.width && y < bp.height && seen[y * bp.width + x]
        };

        // Gates must be closed and impassable for this test.
        for g in &bp.gates {
            for dx in 0..g.width_tiles {
                assert!(bp.wall_solid[g.tile_y * bp.width + g.tile_x + dx]);
                assert!(!reached(g.tile_x + dx, g.tile_y));
            }
        }

        // Required main-path destinations.
        assert!(reached(bp.bonfires[0].tile_x, bp.bonfires[0].tile_y), "Bonfire #0 unreachable");
        assert!(reached(bp.bonfires[1].tile_x, bp.bonfires[1].tile_y), "Bonfire #1 unreachable");
        assert!(reached(bp.bell_keeper_tile.0, bp.bell_keeper_tile.1), "Bell-Keeper unreachable");
        assert!(reached(bp.vaelor_tile.0, bp.vaelor_tile.1), "Vaelor unreachable");
        assert!(reached(bp.levers[0].tile_x, bp.levers[0].tile_y), "Lever #0 unreachable");
        assert!(reached(bp.levers[1].tile_x, bp.levers[1].tile_y), "Lever #1 unreachable");

        // Every pickup, wax tablet, enemy, fog gate and decor should also be
        // reachable without opening any shortcut gate.
        for (i, p) in bp.pickups.iter().enumerate() {
            assert!(reached(p.tile_x, p.tile_y), "pickup {i} unreachable");
        }
        for (i, t) in bp.lore_tablets.iter().enumerate() {
            assert!(reached(t.tile_x, t.tile_y), "lore tablet {i} unreachable");
        }
        for (i, e) in bp.enemies.iter().enumerate() {
            assert!(reached(e.tile_x, e.tile_y), "enemy {i} unreachable");
        }
        for (i, g) in bp.fog_gates.iter().enumerate() {
            assert!(
                reached(g.tile_x, g.tile_y) || reached(g.tile_x, g.tile_y + g.width_tiles - 1),
                "fog gate {i} approach unreachable"
            );
            for dy in 0..g.width_tiles {
                assert!(reached(g.tile_x, g.tile_y + dy), "fog gate {i} tile unreachable");
            }
        }
        for (i, d) in bp.decors.iter().enumerate() {
            assert!(reached(d.tile_x, d.tile_y), "decor {i} unreachable");
        }
    }

    #[test]
    fn expected_enemy_roster_by_zone() {
        let bp = build_cathedral_level();
        let count = |zone: ZoneId, arch: EnemyArchetype| -> usize {
            bp.enemies
                .iter()
                .filter(|e| e.zone == zone && e.archetype == arch)
                .count()
        };

        assert_eq!(count(ZoneId::AshenCourtyard, EnemyArchetype::HollowSoldier), 4);
        assert_eq!(count(ZoneId::AshenCourtyard, EnemyArchetype::Crossbowman), 2);
        assert_eq!(count(ZoneId::AshenCourtyard, EnemyArchetype::Skeleton), 0);

        assert_eq!(count(ZoneId::SunkenCloister, EnemyArchetype::Skeleton), 5);
        assert_eq!(count(ZoneId::SunkenCloister, EnemyArchetype::Acolyte), 3);
        assert_eq!(count(ZoneId::SunkenCloister, EnemyArchetype::HollowSoldier), 3);
        assert_eq!(count(ZoneId::SunkenCloister, EnemyArchetype::Crossbowman), 2);

        assert_eq!(count(ZoneId::BridgeOfCinders, EnemyArchetype::Halberdier), 2);
        assert_eq!(count(ZoneId::BridgeOfCinders, EnemyArchetype::Crossbowman), 2);
        assert_eq!(count(ZoneId::BridgeOfCinders, EnemyArchetype::Acolyte), 1);

        assert_eq!(count(ZoneId::HighBelfry, EnemyArchetype::Halberdier), 0);
        assert!(!bp.enemies.iter().any(|e| e.zone == ZoneId::HighBelfry));
    }

    #[test]
    fn patrol_paths_stay_on_clear_walkable_floor() {
        let bp = build_cathedral_level();
        for (i, e) in bp.enemies.iter().enumerate() {
            for &s in &[-1.0f32, -0.5, 0.0, 0.5, 1.0] {
                let px = (e.tile_x as f32 + e.patrol_dx * s).round() as i32;
                let py = (e.tile_y as f32 + e.patrol_dy * s).round() as i32;
                assert!(
                    px >= 0 && py >= 0 && (px as usize) < bp.width && (py as usize) < bp.height,
                    "enemy {i} patrol leaves map bounds"
                );
                let x = px as usize;
                let y = py as usize;
                assert_clear_walkable(&bp, x, y, &format!("enemy {i} patrol point ({x},{y})"));
            }
        }
    }

    #[test]
    fn boss_arena_braziers_and_fog_gates_are_configured() {
        let bp = build_cathedral_level();
        let vaelor_braziers = bp
            .torches
            .iter()
            .filter(|t| t.boss_brazier == Some(ActiveBoss::Vaelor))
            .count();
        assert_eq!(vaelor_braziers, 8, "exactly 8 Vaelor boss braziers");
        assert!(bp
            .torches
            .iter()
            .filter(|t| t.boss_brazier == Some(ActiveBoss::Vaelor))
            .all(|t| t.is_brazier));
        let bell_arena_braziers = bp
            .torches
            .iter()
            .filter(|t| {
                t.is_brazier
                    && t.boss_brazier.is_none()
                    && (76..=108).contains(&t.tile_x)
                    && (38..=60).contains(&t.tile_y)
            })
            .count();
        assert_eq!(bell_arena_braziers, 4, "4 Bell-Keeper arena braziers");

        let bell_gate = bp
            .fog_gates
            .iter()
            .find(|g| g.boss == ActiveBoss::BellKeeper)
            .expect("Bell-Keeper fog gate exists");
        let vaelor_gate = bp
            .fog_gates
            .iter()
            .find(|g| g.boss == ActiveBoss::Vaelor)
            .expect("Vaelor fog gate exists");
        assert_eq!(vaelor_gate.tile_x, 72);
        assert_eq!(vaelor_gate.tile_y, 76);
        assert_eq!(vaelor_gate.width_tiles, 4);
        assert_eq!(bell_gate.tile_x, 76);
        assert_eq!(bell_gate.width_tiles, 5);
    }
}
