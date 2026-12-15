//! Core game tuning constants and rendering Z-layers.

pub const TILE_SIZE: f32 = 32.0;
pub const MAP_WIDTH: usize = 128;
pub const MAP_HEIGHT: usize = 96;

// Z-Layers (back to front)
pub const Z_FLOOR: f32 = 0.0;
pub const Z_DECAL: f32 = 1.0;
pub const Z_SHADOW: f32 = 2.0;
pub const Z_ACTOR_BASE: f32 = 10.0;
pub const Z_ACTOR_SPAN: f32 = 40.0; // Y-sorted actors occupy Z in [10.0, 50.0]
pub const Z_WALL_OVERHANG: f32 = 52.0;
pub const Z_SLASH_VFX: f32 = 58.0;
pub const Z_PROJECTILE: f32 = 60.0;
pub const Z_PARTICLE: f32 = 65.0;
pub const Z_LIGHT_GLOW: f32 = 70.0;
pub const Z_SHOCKWAVE: f32 = 75.0;
pub const Z_LOCK_RETICLE: f32 = 80.0;

// Fixed physics/combat step (60 Hz)
pub const FIXED_DT: f32 = 1.0 / 60.0;

// Player movement & Souls combat tuning
pub const PLAYER_WALK_SPEED: f32 = 128.0;
pub const PLAYER_SPRINT_SPEED: f32 = 188.0;
pub const PLAYER_BLOCK_SPEED: f32 = 74.0;
pub const PLAYER_ROLL_SPEED: f32 = 285.0;
pub const PLAYER_ROLL_DURATION: f32 = 0.40;
pub const PLAYER_ROLL_IFRAME_START: f32 = 0.02;
pub const PLAYER_ROLL_IFRAME_END: f32 = 0.30;

pub const PLAYER_RADIUS: f32 = 11.0;
pub const INPUT_BUFFER_WINDOW: f32 = 0.16;

// Stamina costs & regen
pub const STAMINA_REGEN_PER_SEC: f32 = 36.0;
pub const STAMINA_REGEN_BLOCK_MULT: f32 = 0.28;
pub const STAMINA_REGEN_DELAY: f32 = 0.55;
pub const STAMINA_EXHAUSTED_DELAY: f32 = 1.10;
pub const STAMINA_COST_LIGHT: f32 = 16.0;
pub const STAMINA_COST_HEAVY: f32 = 30.0;
pub const STAMINA_COST_ROLL: f32 = 22.0;
pub const STAMINA_COST_PARRY: f32 = 14.0;
pub const STAMINA_COST_SPRINT_PER_SEC: f32 = 20.0;

// Parry & Riposte
pub const PARRY_DURATION: f32 = 0.42;
pub const PARRY_ACTIVE_START: f32 = 0.05;
pub const PARRY_ACTIVE_END: f32 = 0.24;
pub const RIPOSTE_WINDOW: f32 = 2.6;
pub const RIPOSTE_RANGE: f32 = 44.0;
pub const RIPOSTE_DAMAGE_MULT: f32 = 2.8;

// Estus Flask
pub const ESTUS_DRINK_DURATION: f32 = 0.72;
pub const ESTUS_HEAL_TRIGGER_TIME: f32 = 0.38;
pub const ESTUS_HEAL_AMOUNT: f32 = 70.0;

// Lock-on & Hibernation
pub const LOCK_ON_RANGE: f32 = 290.0;
pub const LOCK_ON_BREAK_RANGE: f32 = 360.0;
pub const ENEMY_HIBERNATE_RADIUS: f32 = 620.0;

// Pooling budgets (zero runtime allocation during boss fights)
pub const PARTICLE_POOL_SIZE: usize = 320;
pub const SLASH_POOL_SIZE: usize = 24;
pub const EFFECT_POOL_SIZE: usize = 24;
pub const AFTERIMAGE_POOL_SIZE: usize = 16;

/// Converts a world Y coordinate into a Y-sorted Z layer within `[Z_ACTOR_BASE, Z_ACTOR_BASE + Z_ACTOR_SPAN]`.
/// Entities lower on screen (smaller Y) render in front (larger Z).
#[inline]
pub fn y_sort_z(world_y: f32) -> f32 {
    let max_world_y = (MAP_HEIGHT as f32) * TILE_SIZE;
    let t = (1.0 - (world_y / max_world_y).clamp(0.0, 1.0)).clamp(0.0, 1.0);
    Z_ACTOR_BASE + t * Z_ACTOR_SPAN
}
