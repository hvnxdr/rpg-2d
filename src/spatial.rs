//! O(1) flat spatial hash grid and actor movement/separation physics.
//! Reuses bucket capacity every fixed tick for zero heap allocations in the hot loop.

use bevy::prelude::*;
use crate::shared::*;

pub const CELL_SIZE: f32 = 64.0;
pub const GRID_COLS: usize = ((MAP_WIDTH as f32 * TILE_SIZE) / CELL_SIZE) as usize + 2;
pub const GRID_ROWS: usize = ((MAP_HEIGHT as f32 * TILE_SIZE) / CELL_SIZE) as usize + 2;

#[derive(Debug, Clone, Copy)]
pub struct SpatialEntry {
    pub entity: Entity,
    pub pos: Vec2,
    pub radius: f32,
    pub faction: Faction,
    pub solid: bool,
}

#[derive(Resource)]
pub struct SpatialHash {
    buckets: Vec<Vec<SpatialEntry>>,
    occupied: Vec<usize>,
}

impl Default for SpatialHash {
    fn default() -> Self {
        let total = GRID_COLS * GRID_ROWS;
        let mut buckets = Vec::with_capacity(total);
        for _ in 0..total {
            buckets.push(Vec::new());
        }
        Self {
            buckets,
            occupied: Vec::with_capacity(256),
        }
    }
}

impl SpatialHash {
    #[inline]
    fn cell_coords(pos: Vec2) -> (usize, usize) {
        let cx = ((pos.x / CELL_SIZE).floor() as isize).clamp(0, (GRID_COLS - 1) as isize) as usize;
        let cy = ((pos.y / CELL_SIZE).floor() as isize).clamp(0, (GRID_ROWS - 1) as isize) as usize;
        (cx, cy)
    }

    /// Clears only previously-occupied buckets in O(active_entities), preserving Vec capacity.
    pub fn clear(&mut self) {
        for &idx in &self.occupied {
            self.buckets[idx].clear();
        }
        self.occupied.clear();
    }

    pub fn insert(&mut self, entry: SpatialEntry) {
        let (cx, cy) = Self::cell_coords(entry.pos);
        let idx = cy * GRID_COLS + cx;
        if self.buckets[idx].is_empty() {
            self.occupied.push(idx);
        }
        self.buckets[idx].push(entry);
    }

    /// Visits every entity whose bounding circle could overlap `(center, radius)`.
    pub fn query_circle(&self, center: Vec2, radius: f32, mut f: impl FnMut(&SpatialEntry)) {
        let min_cx = (((center.x - radius - 24.0) / CELL_SIZE).floor() as isize)
            .clamp(0, (GRID_COLS - 1) as isize) as usize;
        let max_cx = (((center.x + radius + 24.0) / CELL_SIZE).floor() as isize)
            .clamp(0, (GRID_COLS - 1) as isize) as usize;
        let min_cy = (((center.y - radius - 24.0) / CELL_SIZE).floor() as isize)
            .clamp(0, (GRID_ROWS - 1) as isize) as usize;
        let max_cy = (((center.y + radius + 24.0) / CELL_SIZE).floor() as isize)
            .clamp(0, (GRID_ROWS - 1) as isize) as usize;

        for cy in min_cy..=max_cy {
            let row = cy * GRID_COLS;
            for cx in min_cx..=max_cx {
                for entry in &self.buckets[row + cx] {
                    let combined = radius + entry.radius;
                    if center.distance_squared(entry.pos) <= combined * combined {
                        f(entry);
                    }
                }
            }
        }
    }
}

pub struct SpatialPlugin;

impl Plugin for SpatialPlugin {
    fn build(&self, app: &mut App) {
        app.init_resource::<SpatialHash>().add_systems(
            FixedUpdate,
            (
                rebuild_spatial_hash_system,
                integrate_movement_and_collision_system,
            )
                .chain()
                .run_if(in_state(GameState::Playing)),
        );
    }
}

pub fn rebuild_spatial_hash_system(
    mut hash: ResMut<SpatialHash>,
    query: Query<(Entity, &Transform, &CircleCollider, &Faction, Option<&Health>)>,
) {
    hash.clear();
    for (entity, tf, col, &faction, hp) in &query {
        if hp.is_some_and(|h| h.is_dead()) {
            continue;
        }
        hash.insert(SpatialEntry {
            entity,
            pos: tf.translation.truncate(),
            radius: col.radius,
            faction,
            solid: col.solid,
        });
    }
}

pub fn integrate_movement_and_collision_system(
    time: Res<Time>,
    hitstop: Res<HitstopState>,
    grid: Res<WorldCollisionGrid>,
    hash: Res<SpatialHash>,
    mut query: Query<(
        Entity,
        &mut Transform,
        &Velocity,
        &mut KnockbackVelocity,
        &CircleCollider,
        Option<&Invulnerable>,
        Option<&Health>,
    )>,
) {
    if hitstop.remaining > 0.0 {
        return;
    }
    let dt = time.delta_secs().min(0.05);

    for (entity, mut tf, vel, mut kb, col, invuln, hp) in &mut query {
        if hp.is_some_and(|h| h.is_dead()) {
            kb.0 = Vec2::ZERO;
            continue;
        }

        let total_vel = vel.0 + kb.0;
        // Exponential knockback damping
        let damp = (-11.0 * dt).exp();
        kb.0 *= damp;
        if kb.0.length_squared() < 4.0 {
            kb.0 = Vec2::ZERO;
        }

        let pos = tf.translation.truncate();
        let mut delta = total_vel * dt;

        // Soft circle-circle separation (skip while rolling through enemies!)
        let is_rolling_through = invuln.is_some_and(|i| i.from_roll && i.timer > 0.0);
        if col.solid && !is_rolling_through {
            let mut push = Vec2::ZERO;
            hash.query_circle(pos, col.radius, |other| {
                if other.entity == entity || !other.solid {
                    return;
                }
                let diff = pos - other.pos;
                let dist_sq = diff.length_squared();
                let min_dist = col.radius + other.radius;
                if dist_sq < min_dist * min_dist {
                    let (dir, dist) = if dist_sq > 0.001 {
                        let d = dist_sq.sqrt();
                        (diff / d, d)
                    } else {
                        (Vec2::X, 0.0)
                    };
                    let overlap = min_dist - dist;
                    push += dir * overlap * 0.45;
                }
            });
            delta += push.clamp_length_max(180.0 * dt);
        }

        let resolved = grid.resolve_circle_movement(pos, delta, col.radius);
        tf.translation.x = resolved.x;
        tf.translation.y = resolved.y;
    }
}
