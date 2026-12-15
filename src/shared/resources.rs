//! Shared ECS resources: assets, progression, collision grid, HUD overlays, diagnostics.

use bevy::prelude::*;
use std::collections::{HashMap, HashSet};

use crate::shared::constants::{MAP_HEIGHT, MAP_WIDTH, TILE_SIZE};
use crate::shared::events::SfxKind;
use crate::shared::states::{ActiveBoss, ZoneId};

/// All pre-loaded images, texture atlas layouts, and audio clips.
#[derive(Resource, Default)]
pub struct GameAssets {
    pub player_image: Handle<Image>,
    pub player_layout: Handle<TextureAtlasLayout>,

    pub hollow_image: Handle<Image>,
    pub crossbowman_image: Handle<Image>,
    pub skeleton_image: Handle<Image>,
    pub acolyte_image: Handle<Image>,
    pub enemy48_layout: Handle<TextureAtlasLayout>,

    pub halberdier_image: Handle<Image>,
    pub halberdier_layout: Handle<TextureAtlasLayout>,

    pub bell_keeper_image: Handle<Image>,
    pub bell_keeper_layout: Handle<TextureAtlasLayout>,

    pub vaelor_image: Handle<Image>,
    pub vaelor_layout: Handle<TextureAtlasLayout>,

    pub tileset_image: Handle<Image>,
    pub tileset_layout: Handle<TextureAtlasLayout>,

    pub props_image: Handle<Image>,
    pub props_layout: Handle<TextureAtlasLayout>,

    pub slash_image: Handle<Image>,
    pub slash_layout: Handle<TextureAtlasLayout>,

    pub particles_image: Handle<Image>,
    pub particles_layout: Handle<TextureAtlasLayout>,

    pub effects_image: Handle<Image>,
    pub effects_layout: Handle<TextureAtlasLayout>,

    pub title_backdrop: Handle<Image>,
    pub victory_backdrop: Handle<Image>,

    pub sfx: HashMap<SfxKind, Handle<AudioSource>>,
    pub ambient_cathedral: Handle<AudioSource>,
    pub boss_drone: Handle<AudioSource>,
    pub bonfire_loop: Handle<AudioSource>,
}

#[derive(Debug, Clone, Copy)]
pub struct BloodstainData {
    pub position: Vec2,
    pub souls: u32,
}

/// Persistent Souls-like player progression & run metrics.
#[derive(Resource, Debug, Clone)]
pub struct PlayerProgress {
    pub souls: u32,
    pub total_souls_earned: u32,
    pub level: u32,
    pub vitality: u32,  // +18 Max HP per point
    pub endurance: u32, // +10 Max Stamina per point
    pub strength: u32,  // +5 Base Attack per point
    pub weapon_upgrade: u32,
    pub estus_charges: u32,
    pub max_estus: u32,

    pub has_sanctum_key: bool,
    pub has_iron_poise_ring: bool,
    pub has_ashen_resin: bool,

    pub active_bonfire_id: usize,
    pub active_bonfire_pos: Vec2,
    pub lit_bonfires: HashSet<usize>,
    pub opened_gates: HashSet<usize>,
    pub collected_pickups: HashSet<usize>,
    pub defeated_bosses: HashSet<ActiveBoss>,

    pub bloodstain: Option<BloodstainData>,
    pub current_zone: ZoneId,
    pub visited_zones: HashSet<ZoneId>,

    // End-of-run statistics
    pub run_time_secs: f32,
    pub deaths: u32,
    pub parries: u32,
    pub enemies_slain: u32,
}

impl Default for PlayerProgress {
    fn default() -> Self {
        let mut lit_bonfires = HashSet::new();
        lit_bonfires.insert(0);
        let mut visited_zones = HashSet::new();
        visited_zones.insert(ZoneId::AshenCourtyard);
        Self {
            souls: 0,
            total_souls_earned: 0,
            level: 1,
            vitality: 10,
            endurance: 10,
            strength: 10,
            weapon_upgrade: 0,
            estus_charges: 5,
            max_estus: 5,
            has_sanctum_key: false,
            has_iron_poise_ring: false,
            has_ashen_resin: false,
            active_bonfire_id: 0,
            active_bonfire_pos: Vec2::new(14.0 * TILE_SIZE, 14.0 * TILE_SIZE),
            lit_bonfires,
            opened_gates: HashSet::new(),
            collected_pickups: HashSet::new(),
            defeated_bosses: HashSet::new(),
            bloodstain: None,
            current_zone: ZoneId::AshenCourtyard,
            visited_zones,
            run_time_secs: 0.0,
            deaths: 0,
            parries: 0,
            enemies_slain: 0,
        }
    }
}

impl PlayerProgress {
    pub fn max_hp(&self) -> f32 {
        110.0 + ((self.vitality.saturating_sub(10)) as f32) * 20.0
    }

    pub fn max_stamina(&self) -> f32 {
        100.0 + ((self.endurance.saturating_sub(10)) as f32) * 12.0
    }

    pub fn base_attack(&self) -> f32 {
        let raw = 24.0
            + ((self.strength.saturating_sub(10)) as f32) * 5.0
            + (self.weapon_upgrade as f32) * 9.0;
        if self.has_ashen_resin {
            raw * 1.2
        } else {
            raw
        }
    }

    pub fn max_poise(&self) -> f32 {
        if self.has_iron_poise_ring {
            62.0
        } else {
            42.0
        }
    }

    pub fn next_level_cost(&self) -> u32 {
        120 + (self.level.saturating_sub(1)) * 90 + (self.level.saturating_sub(1)).pow(2) * 25
    }

    pub fn reset_full_run(&mut self, start_pos: Vec2) {
        *self = Self::default();
        self.active_bonfire_pos = start_pos;
    }
}

/// Global combat micro-freeze (hitstop) state.
#[derive(Resource, Debug, Default)]
pub struct HitstopState {
    pub remaining: f32,
}

/// Trauma-based camera shake state.
#[derive(Resource, Debug, Default)]
pub struct CameraTrauma {
    pub trauma: f32,
    pub bias_dir: Vec2,
}

/// Active boss bar state read by HUD.
#[derive(Resource, Debug, Default)]
pub struct ActiveBossHud {
    pub boss: Option<ActiveBoss>,
    pub entity: Option<Entity>,
    pub name: String,
    pub hp: f32,
    pub max_hp: f32,
    pub delayed_hp: f32,
    pub phase: u8,
}

/// Dramatic full-width Dark Souls banner overlay state ("BONFIRE LIT", "YOU DIED", zone titles).
#[derive(Resource, Debug, Default)]
pub struct BannerOverlay {
    pub text: String,
    pub subtitle: Option<String>,
    pub color: Color,
    pub elapsed: f32,
    pub duration: f32,
}

impl BannerOverlay {
    pub fn show(&mut self, text: impl Into<String>, subtitle: Option<String>, color: Color, duration: f32) {
        self.text = text.into();
        self.subtitle = subtitle;
        self.color = color;
        self.elapsed = 0.0;
        self.duration = duration;
    }

    pub fn is_active(&self) -> bool {
        self.duration > 0.0 && self.elapsed < self.duration
    }
}

/// Context-sensitive `[E] ...` interaction & lore reading prompt.
#[derive(Resource, Debug, Default)]
pub struct InteractionPrompt {
    pub label: Option<String>,
    pub lore_title: Option<String>,
    pub lore_text: Option<String>,
    pub lore_timer: f32,
}

/// Toggleable `F3` performance overlay metrics.
#[derive(Resource, Debug, Default)]
pub struct PerfOverlayState {
    pub visible: bool,
    pub active_particles: usize,
    pub active_enemies: usize,
    pub hibernating_enemies: usize,
    pub total_entities: usize,
}

/// O(1) flat tile collision & zone lookup grid.
#[derive(Resource, Debug, Clone)]
pub struct WorldCollisionGrid {
    pub width: usize,
    pub height: usize,
    pub solid: Vec<bool>,
    pub zones: Vec<ZoneId>,
}

impl Default for WorldCollisionGrid {
    fn default() -> Self {
        Self {
            width: MAP_WIDTH,
            height: MAP_HEIGHT,
            solid: vec![true; MAP_WIDTH * MAP_HEIGHT],
            zones: vec![ZoneId::AshenCourtyard; MAP_WIDTH * MAP_HEIGHT],
        }
    }
}

impl WorldCollisionGrid {
    #[inline]
    pub fn world_to_tile(&self, pos: Vec2) -> Option<(usize, usize)> {
        let tx = (pos.x / TILE_SIZE).floor() as i32;
        let ty = (pos.y / TILE_SIZE).floor() as i32;
        if tx >= 0 && ty >= 0 && (tx as usize) < self.width && (ty as usize) < self.height {
            Some((tx as usize, ty as usize))
        } else {
            None
        }
    }

    #[inline]
    pub fn tile_to_world_center(tx: usize, ty: usize) -> Vec2 {
        Vec2::new((tx as f32 + 0.5) * TILE_SIZE, (ty as f32 + 0.5) * TILE_SIZE)
    }

    #[inline]
    pub fn is_tile_solid(&self, tx: usize, ty: usize) -> bool {
        if tx >= self.width || ty >= self.height {
            return true;
        }
        self.solid[ty * self.width + tx]
    }

    #[inline]
    pub fn set_tile_solid(&mut self, tx: usize, ty: usize, is_solid: bool) {
        if tx < self.width && ty < self.height {
            self.solid[ty * self.width + tx] = is_solid;
        }
    }

    #[inline]
    pub fn is_world_solid(&self, pos: Vec2) -> bool {
        match self.world_to_tile(pos) {
            Some((tx, ty)) => self.is_tile_solid(tx, ty),
            None => true,
        }
    }

    #[inline]
    pub fn zone_at(&self, pos: Vec2) -> ZoneId {
        match self.world_to_tile(pos) {
            Some((tx, ty)) => self.zones[ty * self.width + tx],
            None => ZoneId::AshenCourtyard,
        }
    }

    /// Resolves a circle against solid tiles using axis-separated sliding collision.
    pub fn resolve_circle_movement(&self, pos: Vec2, delta: Vec2, radius: f32) -> Vec2 {
        let mut next = pos;
        // Move X
        let try_x = Vec2::new(next.x + delta.x, next.y);
        if !self.circle_hits_solid(try_x, radius) {
            next.x = try_x.x;
        } else {
            next.x = self.slide_axis_x(next, delta.x, radius);
        }
        // Move Y
        let try_y = Vec2::new(next.x, next.y + delta.y);
        if !self.circle_hits_solid(try_y, radius) {
            next.y = try_y.y;
        } else {
            next.y = self.slide_axis_y(next, delta.y, radius);
        }
        next
    }

    pub fn circle_hits_solid(&self, center: Vec2, radius: f32) -> bool {
        let min_x = ((center.x - radius) / TILE_SIZE).floor() as i32;
        let max_x = ((center.x + radius) / TILE_SIZE).floor() as i32;
        let min_y = ((center.y - radius) / TILE_SIZE).floor() as i32;
        let max_y = ((center.y + radius) / TILE_SIZE).floor() as i32;
        let r2 = radius * radius;
        for ty in min_y..=max_y {
            for tx in min_x..=max_x {
                if tx < 0 || ty < 0 || tx as usize >= self.width || ty as usize >= self.height {
                    return true;
                }
                if self.is_tile_solid(tx as usize, ty as usize) {
                    let rx0 = tx as f32 * TILE_SIZE;
                    let ry0 = ty as f32 * TILE_SIZE;
                    let rx1 = rx0 + TILE_SIZE;
                    let ry1 = ry0 + TILE_SIZE;
                    let cx = center.x.clamp(rx0, rx1);
                    let cy = center.y.clamp(ry0, ry1);
                    let dx = center.x - cx;
                    let dy = center.y - cy;
                    if dx * dx + dy * dy < r2 {
                        return true;
                    }
                }
            }
        }
        false
    }

    fn slide_axis_x(&self, pos: Vec2, dx: f32, radius: f32) -> f32 {
        if dx.abs() < 1e-4 {
            return pos.x;
        }
        let half = Vec2::new(pos.x + dx * 0.5, pos.y);
        if !self.circle_hits_solid(half, radius) {
            half.x
        } else {
            pos.x
        }
    }

    fn slide_axis_y(&self, pos: Vec2, dy: f32, radius: f32) -> f32 {
        if dy.abs() < 1e-4 {
            return pos.y;
        }
        let half = Vec2::new(pos.x, pos.y + dy * 0.5);
        if !self.circle_hits_solid(half, radius) {
            half.y
        } else {
            pos.y
        }
    }

    /// Fast DDA/stepped line-of-sight check between two world positions.
    pub fn has_line_of_sight(&self, a: Vec2, b: Vec2) -> bool {
        let diff = b - a;
        let dist = diff.length();
        if dist < 1.0 {
            return true;
        }
        let steps = (dist / (TILE_SIZE * 0.45)).ceil() as usize;
        for i in 1..steps {
            let t = i as f32 / steps as f32;
            let p = a + diff * t;
            if self.is_world_solid(p) {
                return false;
            }
        }
        true
    }
}
