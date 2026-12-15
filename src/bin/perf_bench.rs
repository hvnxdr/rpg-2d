//! Headless performance benchmark for Ashes of the Sunken Cathedral.
//! Measures O(1) SpatialHash broad-phase + WorldCollisionGrid circle sliding +
//! simulated 320-particle update + 40-actor combat tick latency over 1,200 fixed ticks (20s).

use std::time::Instant;
use bevy::prelude::*;
use ashes_of_the_sunken_cathedral::shared::*;
use ashes_of_the_sunken_cathedral::spatial::{SpatialEntry, SpatialHash};
use ashes_of_the_sunken_cathedral::world::level_data::build_cathedral_level;

fn main() {
    let bp = build_cathedral_level();
    let grid = WorldCollisionGrid {
        width: bp.width,
        height: bp.height,
        solid: bp.wall_solid.clone(),
        zones: bp.zones.clone(),
    };

    let mut hash = SpatialHash::default();

    // Seed 40 actors at valid walkable positions across the cathedral
    let mut actors: Vec<(Entity, Vec2, Vec2, Faction)> = Vec::with_capacity(40);
    let start_pos = WorldCollisionGrid::tile_to_world_center(
        bp.player_start_tile.0,
        bp.player_start_tile.1,
    );
    actors.push((Entity::from_raw_u32(1).unwrap(), start_pos, Vec2::new(90.0, 45.0), Faction::Player));
    for (i, spawn) in bp.enemies.iter().take(39).enumerate() {
        let p = WorldCollisionGrid::tile_to_world_center(spawn.tile_x, spawn.tile_y);
        let ang = (i as f32) * 1.1;
        actors.push((
            Entity::from_raw_u32((i + 2) as u32).unwrap(),
            p,
            Vec2::from_angle(ang) * 75.0,
            Faction::Enemy,
        ));
    }

    // Simulated 320 pooled particles
    let mut particles: Vec<(Vec2, Vec2, f32)> = (0..PARTICLE_POOL_SIZE)
        .map(|i| {
            let a = (i as f32) * 0.37;
            (start_pos, Vec2::from_angle(a) * 120.0, 0.5)
        })
        .collect();

    const TICKS: usize = 1200;
    let mut tick_us: Vec<f64> = Vec::with_capacity(TICKS);
    let mut total_hits: usize = 0;

    let bench_start = Instant::now();
    for _ in 0..TICKS {
        let t0 = Instant::now();

        // 1. Rebuild SpatialHash (zero-alloc clear + insert)
        hash.clear();
        for &(entity, pos, _, faction) in &actors {
            hash.insert(SpatialEntry {
                entity,
                pos,
                radius: 14.0,
                faction,
                solid: true,
            });
        }

        // 2. Circle separation + sliding tile collision for all actors
        for i in 0..actors.len() {
            let (e, pos, vel, _) = actors[i];
            let mut push = Vec2::ZERO;
            hash.query_circle(pos, 14.0, |other| {
                if other.entity != e {
                    let diff = pos - other.pos;
                    if diff.length_squared() > 0.001 {
                        push += diff.normalize() * 2.0;
                    }
                }
            });
            let next = grid.resolve_circle_movement(pos, (vel + push) * FIXED_DT, 14.0);
            actors[i].1 = next;
        }

        // 3. Simulated melee + projectile spatial queries
        for &(e, pos, _, faction) in actors.iter().take(12) {
            hash.query_circle(pos + Vec2::X * 24.0, 32.0, |other| {
                if other.entity != e && other.faction != faction {
                    total_hits += 1;
                }
            });
        }

        // 4. Pooled 320-particle integration
        let damp = (-3.0f32 * FIXED_DT).exp();
        for (p, v, life) in &mut particles {
            *v *= damp;
            *p += *v * FIXED_DT;
            *life -= FIXED_DT;
            if *life <= 0.0 {
                *p = start_pos;
                *life = 0.5;
            }
        }

        tick_us.push(t0.elapsed().as_secs_f64() * 1_000_000.0);
    }
    let total_ms = bench_start.elapsed().as_secs_f64() * 1000.0;

    tick_us.sort_by(|a, b| a.total_cmp(b));
    let mean = tick_us.iter().sum::<f64>() / (TICKS as f64);
    let p50 = tick_us[TICKS / 2];
    let p95 = tick_us[(TICKS * 95) / 100];
    let p99 = tick_us[(TICKS * 99) / 100];
    let max = *tick_us.last().unwrap_or(&0.0);

    println!("=== Ashes of the Sunken Cathedral — Headless Perf Benchmark ===");
    println!("Map: {}x{} tiles ({} total tiles)", bp.width, bp.height, bp.width * bp.height);
    println!("Actors: {} | Pooled Particles: {} | Ticks: {}", actors.len(), particles.len(), TICKS);
    println!("Total elapsed: {:.2} ms | Simulated hits: {}", total_ms, total_hits);
    println!(
        "Fixed-tick budget (16,667 us @ 60Hz): mean={:.1} us | p50={:.1} us | p95={:.1} us | p99={:.1} us | max={:.1} us",
        mean, p50, p95, p99, max
    );
}
