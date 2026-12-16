//! Integration tests and headless performance benchmarks for
//! `ashes_of_the_sunken_cathedral`.

use std::collections::VecDeque;
use std::time::{Duration, Instant};

use bevy::prelude::{Entity, Vec2};

use ashes_of_the_sunken_cathedral::shared::components::{Faction, SpriteAnimator, Stamina};
use ashes_of_the_sunken_cathedral::shared::constants::{
    FIXED_DT, MAP_HEIGHT, MAP_WIDTH, STAMINA_COST_LIGHT, STAMINA_EXHAUSTED_DELAY,
    STAMINA_REGEN_DELAY, STAMINA_REGEN_PER_SEC, TILE_SIZE,
};
use ashes_of_the_sunken_cathedral::shared::resources::{PlayerProgress, WorldCollisionGrid};
use ashes_of_the_sunken_cathedral::shared::states::ZoneId;
use ashes_of_the_sunken_cathedral::spatial::{SpatialEntry, SpatialHash};
use ashes_of_the_sunken_cathedral::world::level_data::build_cathedral_level;

fn assert_close(actual: f32, expected: f32) {
    let tol = 1e-3 * expected.abs().max(1.0);
    assert!(
        (actual - expected).abs() <= tol,
        "expected {expected}, got {actual}"
    );
}

// ---------------------------------------------------------------------------
// 1. Stamina exhaustion & recovery
// ---------------------------------------------------------------------------

#[test]
fn test_stamina_exhaustion_and_recovery() {
    let mut stamina = Stamina::new(100.0);
    assert_close(stamina.current, 100.0);
    assert_close(stamina.max, 100.0);
    assert!(stamina.can_spend());
    assert_close(stamina.ratio(), 1.0);

    // Ordinary consumption does not exhaust the player.
    stamina.consume(
        STAMINA_COST_LIGHT,
        STAMINA_REGEN_DELAY,
        STAMINA_EXHAUSTED_DELAY,
    );
    assert_close(stamina.current, 100.0 - STAMINA_COST_LIGHT);
    assert_close(stamina.regen_delay, STAMINA_REGEN_DELAY);
    assert_eq!(stamina.exhausted_timer, 0.0);
    assert!(stamina.can_spend());

    // A shorter regen delay must not overwrite a longer pending delay.
    stamina.consume(10.0, 0.2, STAMINA_EXHAUSTED_DELAY);
    assert_close(stamina.current, 74.0);
    assert_close(stamina.regen_delay, STAMINA_REGEN_DELAY);
    assert_eq!(stamina.exhausted_timer, 0.0);

    // Over-consuming clamps to zero and starts the exhaustion timer.
    stamina.consume(500.0, 0.3, STAMINA_EXHAUSTED_DELAY);
    assert_eq!(stamina.current, 0.0);
    assert!(stamina.exhausted_timer >= STAMINA_EXHAUSTED_DELAY - 1e-4);
    assert!(stamina.regen_delay >= STAMINA_EXHAUSTED_DELAY - 1e-4);
    assert!(!stamina.can_spend());
    assert_eq!(stamina.ratio(), 0.0);

    // Even with stamina refilled above the threshold, exhaustion blocks spending.
    stamina.current = 80.0;
    assert!(!stamina.can_spend());
    stamina.current = 0.0;

    // Simulate fixed-tick recovery until the player can act again.
    let mut elapsed = 0.0f32;
    while !stamina.can_spend() {
        stamina.exhausted_timer = (stamina.exhausted_timer - FIXED_DT).max(0.0);
        stamina.regen_delay = (stamina.regen_delay - FIXED_DT).max(0.0);
        if stamina.regen_delay <= 0.0 {
            stamina.current = (stamina.current + STAMINA_REGEN_PER_SEC * FIXED_DT).min(stamina.max);
        }
        elapsed += FIXED_DT;
        assert!(elapsed < 5.0, "stamina never recovered");
    }
    assert!(stamina.current > 0.5);
    assert!(stamina.current <= stamina.max);
    assert_eq!(stamina.exhausted_timer, 0.0);
    assert_eq!(stamina.regen_delay, 0.0);
    assert!(elapsed >= STAMINA_EXHAUSTED_DELAY - FIXED_DT);

    // can_spend requires strictly more than 0.5 stamina.
    let mut low = Stamina::new(100.0);
    low.current = 0.5;
    assert!(!low.can_spend());
    low.current = 0.51;
    assert!(low.can_spend());
}

// ---------------------------------------------------------------------------
// 2. Player progression scaling & level-up cost
// ---------------------------------------------------------------------------

#[test]
fn test_player_progress_scaling_and_level_cost() {
    let mut progress = PlayerProgress::default();

    // Baseline stats at level 1 with all attributes at 10.
    assert_close(progress.max_hp(), 110.0);
    assert_close(progress.max_stamina(), 100.0);
    assert_close(progress.base_attack(), 24.0);
    assert_close(progress.max_poise(), 42.0);

    // Vitality scales max HP by +20 per point above 10.
    progress.vitality = 15;
    assert_close(progress.max_hp(), 110.0 + 5.0 * 20.0);
    progress.vitality = 3;
    assert_close(progress.max_hp(), 110.0); // saturates at baseline

    // Endurance scales max stamina by +12 per point above 10.
    progress.endurance = 14;
    assert_close(progress.max_stamina(), 100.0 + 4.0 * 12.0);

    // Strength, weapon upgrades, and Ashen Resin combine multiplicatively.
    progress.strength = 15;
    assert_close(progress.base_attack(), 24.0 + 5.0 * 5.0);
    progress.weapon_upgrade = 3;
    assert_close(progress.base_attack(), 24.0 + 5.0 * 5.0 + 3.0 * 9.0);
    progress.has_ashen_resin = true;
    assert_close(
        progress.base_attack(),
        (24.0 + 5.0 * 5.0 + 3.0 * 9.0) * 1.2,
    );
    assert_close(progress.base_attack(), 91.2);
    progress.weapon_upgrade = 0;
    assert_close(progress.base_attack(), 49.0 * 1.2);
    progress.has_ashen_resin = false;
    assert_close(progress.base_attack(), 49.0);

    // Iron Poise Ring grants +20 max poise.
    assert_close(progress.max_poise(), 42.0);
    progress.has_iron_poise_ring = true;
    assert_close(progress.max_poise(), 62.0);
    progress.has_iron_poise_ring = false;
    assert_close(progress.max_poise(), 42.0);

    // Level-up cost strictly increases with level.
    progress.level = 1;
    assert_eq!(progress.next_level_cost(), 120);
    progress.level = 2;
    assert_eq!(progress.next_level_cost(), 120 + 90 + 25);

    let mut previous_cost = 0;
    for level in 1..=100 {
        progress.level = level;
        let cost = progress.next_level_cost();
        assert!(
            cost > previous_cost,
            "next_level_cost must strictly increase: level {level} cost {cost} <= {previous_cost}"
        );
        previous_cost = cost;
    }
}

// ---------------------------------------------------------------------------
// 3. Spatial hash accuracy & bucket reuse
// ---------------------------------------------------------------------------

fn collect_entities(hash: &SpatialHash, center: Vec2, radius: f32) -> Vec<Entity> {
    let mut hits = Vec::new();
    hash.query_circle(center, radius, |entry| hits.push(entry.entity));
    hits.sort_by_key(|entity| entity.to_bits());
    hits
}

#[test]
fn test_spatial_hash_accuracy_and_reuse() {
    let mut hash = SpatialHash::default();

    let e_a = Entity::from_raw_u32(1).unwrap();
    let e_b = Entity::from_raw_u32(2).unwrap();
    let e_c = Entity::from_raw_u32(3).unwrap();
    let e_edge = Entity::from_raw_u32(4).unwrap();
    let world_w = MAP_WIDTH as f32 * TILE_SIZE;
    let world_h = MAP_HEIGHT as f32 * TILE_SIZE;

    let entries = [
        SpatialEntry {
            entity: e_a,
            pos: Vec2::new(100.0, 100.0),
            radius: 16.0,
            faction: Faction::Player,
            solid: true,
        },
        SpatialEntry {
            entity: e_b,
            pos: Vec2::new(300.0, 100.0),
            radius: 16.0,
            faction: Faction::Enemy,
            solid: true,
        },
        SpatialEntry {
            entity: e_c,
            pos: Vec2::new(2000.0, 1500.0),
            radius: 16.0,
            faction: Faction::Enemy,
            solid: false,
        },
        SpatialEntry {
            entity: e_edge,
            pos: Vec2::new(world_w - 8.0, world_h - 8.0),
            radius: 8.0,
            faction: Faction::Player,
            solid: true,
        },
    ];
    for entry in entries {
        hash.insert(entry);
    }

    // Exact hits and misses using combined radius (entry radius + query radius).
    assert_eq!(
        collect_entities(&hash, Vec2::new(100.0, 100.0), 20.0),
        vec![e_a]
    );
    assert_eq!(
        collect_entities(&hash, Vec2::new(120.0, 100.0), 20.0),
        vec![e_a]
    );
    // 40 units apart with combined radius 36 -> miss.
    assert!(collect_entities(&hash, Vec2::new(140.0, 100.0), 20.0).is_empty());
    assert_eq!(
        collect_entities(&hash, Vec2::new(2000.0, 1530.0), 20.0),
        vec![e_c]
    );
    assert!(collect_entities(&hash, Vec2::new(2000.0, 1540.0), 20.0).is_empty());
    assert!(collect_entities(&hash, Vec2::new(100.0, 400.0), 20.0).is_empty());
    assert_eq!(
        collect_entities(&hash, Vec2::new(world_w - 8.0, world_h - 8.0), 10.0),
        vec![e_edge]
    );

    // Clearing removes every entry, including edge-clamped buckets.
    hash.clear();
    let mut remaining = 0usize;
    hash.query_circle(Vec2::new(world_w * 0.5, world_h * 0.5), 10_000.0, |_| {
        remaining += 1;
    });
    assert_eq!(remaining, 0, "stale entries remained after clear");
    assert!(collect_entities(&hash, Vec2::new(100.0, 100.0), 100.0).is_empty());
    assert!(collect_entities(&hash, Vec2::new(2000.0, 1500.0), 100.0).is_empty());

    // Reusing the same buckets returns only newly inserted entries.
    let e_new_a = Entity::from_raw_u32(10).unwrap();
    let e_new_c = Entity::from_raw_u32(11).unwrap();
    hash.insert(SpatialEntry {
        entity: e_new_a,
        pos: Vec2::new(100.0, 100.0),
        radius: 16.0,
        faction: Faction::Enemy,
        solid: true,
    });
    hash.insert(SpatialEntry {
        entity: e_new_c,
        pos: Vec2::new(2000.0, 1500.0),
        radius: 16.0,
        faction: Faction::Player,
        solid: true,
    });

    assert_eq!(
        collect_entities(&hash, Vec2::new(100.0, 100.0), 20.0),
        vec![e_new_a]
    );
    assert_eq!(
        collect_entities(&hash, Vec2::new(2000.0, 1500.0), 20.0),
        vec![e_new_c]
    );
    // Old location occupied by e_b was never re-populated.
    assert!(collect_entities(&hash, Vec2::new(300.0, 100.0), 20.0).is_empty());

    // A full-world query should see exactly the two fresh entries.
    let mut all = Vec::new();
    hash.query_circle(
        Vec2::new(world_w * 0.5, world_h * 0.5),
        10_000.0,
        |entry| all.push(entry.entity),
    );
    all.sort_by_key(|entity| entity.to_bits());
    let mut expected = vec![e_new_a, e_new_c];
    expected.sort_by_key(|entity| entity.to_bits());
    assert_eq!(all, expected);
}

// ---------------------------------------------------------------------------
// 4. Spatial hash performance stress benchmark
// ---------------------------------------------------------------------------

#[test]
fn test_spatial_hash_perf_stress() {
    const ENTITY_COUNT: usize = 250;
    const TICK_COUNT: usize = 300;
    const QUERY_RADIUS: f32 = 40.0;

    let world_w = MAP_WIDTH as f32 * TILE_SIZE;
    let world_h = MAP_HEIGHT as f32 * TILE_SIZE;

    let entities: Vec<Entity> = (0..ENTITY_COUNT)
        .map(|i| Entity::from_raw_u32(i as u32).unwrap())
        .collect();

    // Deterministic spread across the entire map, inside a safe margin.
    let base_positions: Vec<Vec2> = (0..ENTITY_COUNT)
        .map(|i| {
            let fx = ((i * 73 + 19) % 257) as f32 / 256.0;
            let fy = ((i * 131 + 7) % 251) as f32 / 250.0;
            Vec2::new(128.0 + fx * (world_w - 256.0), 128.0 + fy * (world_h - 256.0))
        })
        .collect();

    let mut hash = SpatialHash::default();
    let start = Instant::now();
    let mut checksum: usize = 0;

    for tick in 0..TICK_COUNT {
        let offset = Vec2::new(
            ((tick * 7) % 33) as f32 - 16.0,
            ((tick * 11) % 29) as f32 - 14.0,
        );

        hash.clear();
        for (i, base) in base_positions.iter().enumerate() {
            let shifted = *base + offset;
            let pos = Vec2::new(
                shifted.x.clamp(0.0, world_w - 1.0),
                shifted.y.clamp(0.0, world_h - 1.0),
            );
            hash.insert(SpatialEntry {
                entity: entities[i],
                pos,
                radius: 12.0,
                faction: if i % 2 == 0 {
                    Faction::Player
                } else {
                    Faction::Enemy
                },
                solid: true,
            });
        }

        for i in 0..ENTITY_COUNT {
            hash.query_circle(base_positions[i] + offset, QUERY_RADIUS, |entry| {
                checksum += entry.pos.x as usize % 7 + 1;
            });
        }
    }

    let elapsed = start.elapsed();
    assert!(checksum > 0, "stress benchmark must exercise query hits");
    assert!(
        elapsed < Duration::from_millis(250),
        "spatial hash stress benchmark too slow: {elapsed:?} (limit 250ms)"
    );
}

// ---------------------------------------------------------------------------
// 5. World collision sliding, LOS, and gate toggling
// ---------------------------------------------------------------------------

fn open_grid(width: usize, height: usize) -> WorldCollisionGrid {
    WorldCollisionGrid {
        width,
        height,
        solid: vec![false; width * height],
        zones: vec![ZoneId::AshenCourtyard; width * height],
    }
}

#[test]
fn test_world_collision_sliding_and_gate_toggle() {
    const W: usize = 24;
    const H: usize = 24;
    const WALL_X: usize = 10;
    const RADIUS: f32 = 6.0;

    let mut grid = open_grid(W, H);
    // Full-height vertical wall at x = 10.
    for ty in 0..H {
        grid.set_tile_solid(WALL_X, ty, true);
    }

    // Walk diagonally into the wall: X must stop cleanly while Y keeps sliding.
    let wall_left = WALL_X as f32 * TILE_SIZE;
    let start = Vec2::new(8.5 * TILE_SIZE, 8.5 * TILE_SIZE);
    let mut pos = start;
    for _ in 0..20 {
        pos = grid.resolve_circle_movement(pos, Vec2::new(8.0, 6.0), RADIUS);
        assert!(
            !grid.circle_hits_solid(pos, RADIUS),
            "circle penetrated a solid tile at {pos:?}"
        );
        assert!(
            pos.x + RADIUS <= wall_left + 1e-3,
            "circle crossed wall boundary: x={}, limit={}",
            pos.x,
            wall_left - RADIUS
        );
    }
    assert!(pos.x > start.x + 20.0, "player should advance toward the wall");
    assert!(pos.y > start.y + 80.0, "player should slide along the wall");
    assert!(
        grid.is_world_solid(Vec2::new(wall_left + TILE_SIZE * 0.5, pos.y)),
        "wall should remain solid"
    );

    // Line of sight is blocked through the wall but clear on the same side.
    let left_center = WorldCollisionGrid::tile_to_world_center(8, 8);
    let right_center = WorldCollisionGrid::tile_to_world_center(12, 8);
    let left_other = WorldCollisionGrid::tile_to_world_center(8, 10);
    assert!(!grid.has_line_of_sight(left_center, right_center));
    assert!(grid.has_line_of_sight(left_center, left_other));

    // Toggling the gate tile open creates a real traversal shortcut.
    grid.set_tile_solid(WALL_X, 8, false);
    assert!(!grid.is_tile_solid(WALL_X, 8));
    assert!(grid.has_line_of_sight(left_center, right_center));

    let gate_start = WorldCollisionGrid::tile_to_world_center(8, 8);
    let delta = Vec2::new(8.0, 0.0);
    let mut walker = gate_start;
    for step in 1..=20 {
        walker = grid.resolve_circle_movement(walker, delta, RADIUS);
        assert!(
            !grid.circle_hits_solid(walker, RADIUS),
            "walker collided in opened passage at {walker:?}"
        );
        assert!(
            (walker.x - (gate_start.x + delta.x * step as f32)).abs() < 1e-3,
            "opened passage should allow free horizontal movement"
        );
    }
    let right_edge = (WALL_X as f32 + 1.0) * TILE_SIZE;
    assert!(
        walker.x > right_edge + RADIUS,
        "player should pass through the opened gate, ended at x={}",
        walker.x
    );

    // Closing the gate again restores collision and blocks line of sight.
    grid.set_tile_solid(WALL_X, 8, true);
    assert!(grid.is_tile_solid(WALL_X, 8));
    assert!(!grid.has_line_of_sight(left_center, right_center));

    let mut blocked_walker = gate_start;
    for _ in 0..20 {
        blocked_walker =
            grid.resolve_circle_movement(blocked_walker, Vec2::new(8.0, 0.0), RADIUS);
        assert!(!grid.circle_hits_solid(blocked_walker, RADIUS));
    }
    assert!(
        blocked_walker.x + RADIUS <= wall_left + 1e-3,
        "closed gate must block passage, ended at x={}",
        blocked_walker.x
    );
}

// ---------------------------------------------------------------------------
// 6. Cathedral level connectivity & shortcut distance reduction
// ---------------------------------------------------------------------------

fn bfs_distances(
    width: usize,
    height: usize,
    blocked: &[bool],
    start: (usize, usize),
) -> Vec<Option<u32>> {
    assert_eq!(blocked.len(), width * height, "blocked grid size mismatch");
    assert!(
        start.0 < width && start.1 < height,
        "start tile out of bounds: {start:?}"
    );
    assert!(
        !blocked[start.1 * width + start.0],
        "start tile {start:?} is blocked"
    );

    let mut dist = vec![None; width * height];
    let mut queue = VecDeque::new();
    dist[start.1 * width + start.0] = Some(0);
    queue.push_back(start);

    const NEIGHBORS: [(i32, i32); 4] = [(1, 0), (-1, 0), (0, 1), (0, -1)];
    while let Some((x, y)) = queue.pop_front() {
        let current_dist = dist[y * width + x].unwrap();
        for (dx, dy) in NEIGHBORS {
            let nx = x as i32 + dx;
            let ny = y as i32 + dy;
            if nx < 0 || ny < 0 || nx as usize >= width || ny as usize >= height {
                continue;
            }
            let (nx, ny) = (nx as usize, ny as usize);
            let idx = ny * width + nx;
            if blocked[idx] || dist[idx].is_some() {
                continue;
            }
            dist[idx] = Some(current_dist + 1);
            queue.push_back((nx, ny));
        }
    }
    dist
}

#[test]
fn test_cathedral_level_connectivity_and_shortcuts() {
    let blueprint = build_cathedral_level();
    let width = blueprint.width;
    let height = blueprint.height;
    assert_eq!(blueprint.wall_solid.len(), width * height);
    assert!(blueprint.floor_tiles.len() >= width * height);

    // Match runtime collision: walls plus all initially-closed shortcut gates.
    let mut blocked = blueprint.wall_solid.clone();
    for gate in &blueprint.gates {
        for dx in 0..gate.width_tiles {
            let gx = gate.tile_x + dx;
            assert!(gx < width && gate.tile_y < height);
            blocked[gate.tile_y * width + gx] = true;
        }
    }

    let start = blueprint.player_start_tile;
    let distances = bfs_distances(width, height, &blocked, start);

    let assert_reachable = |label: &str, tile: (usize, usize)| {
        assert!(
            tile.0 < width && tile.1 < height,
            "{label} tile {tile:?} is out of bounds"
        );
        let d = distances[tile.1 * width + tile.0];
        assert!(
            d.is_some(),
            "{label} tile {tile:?} is unreachable from player start {start:?} with gates closed"
        );
    };

    assert!(!blueprint.bonfires.is_empty(), "level has no bonfires");
    for bonfire in &blueprint.bonfires {
        assert_reachable(
            &format!("bonfire #{} ({})", bonfire.id, bonfire.name),
            (bonfire.tile_x, bonfire.tile_y),
        );
    }

    assert!(!blueprint.levers.is_empty(), "level has no levers");
    for lever in &blueprint.levers {
        assert_reachable(
            &format!("lever #{}", lever.id),
            (lever.tile_x, lever.tile_y),
        );
    }

    assert_reachable("bell_keeper_tile", blueprint.bell_keeper_tile);
    assert_reachable("vaelor_tile", blueprint.vaelor_tile);

    assert!(!blueprint.pickups.is_empty(), "level has no pickups");
    for pickup in &blueprint.pickups {
        assert_reachable(
            &format!("pickup #{}", pickup.id),
            (pickup.tile_x, pickup.tile_y),
        );
    }

    assert!(
        !blueprint.lore_tablets.is_empty(),
        "level has no lore tablets"
    );
    for (i, tablet) in blueprint.lore_tablets.iter().enumerate() {
        assert_reachable(
            &format!("lore tablet #{i} ({})", tablet.title),
            (tablet.tile_x, tablet.tile_y),
        );
    }

    // Identify Shortcut Gate #0, Lever #0 (Cloister), and Bonfire #0 (Courtyard).
    let gate0 = blueprint
        .gates
        .iter()
        .find(|gate| gate.id == 0)
        .expect("Shortcut Gate #0 must exist");
    let lever0 = blueprint
        .levers
        .iter()
        .find(|lever| lever.id == 0)
        .expect("Lever #0 must exist");
    let bonfire0 = blueprint
        .bonfires
        .iter()
        .find(|bonfire| bonfire.id == 0)
        .expect("Bonfire #0 must exist");

    let lever0_tile = (lever0.tile_x, lever0.tile_y);
    let bonfire0_tile = (bonfire0.tile_x, bonfire0.tile_y);

    let closed_from_lever = bfs_distances(width, height, &blocked, lever0_tile);
    let closed_distance = closed_from_lever[bonfire0_tile.1 * width + bonfire0_tile.0]
        .expect("Bonfire #0 must be reachable from Lever #0 with gates closed");

    // Unlock Shortcut Gate #0 only.
    let mut unlocked = blocked.clone();
    for dx in 0..gate0.width_tiles {
        let gx = gate0.tile_x + dx;
        assert!(gx < width && gate0.tile_y < height);
        unlocked[gate0.tile_y * width + gx] = false;
    }

    let open_from_lever = bfs_distances(width, height, &unlocked, lever0_tile);
    let open_distance = open_from_lever[bonfire0_tile.1 * width + bonfire0_tile.0]
        .expect("Bonfire #0 must be reachable from Lever #0 with Shortcut Gate #0 open");

    assert!(
        open_distance < closed_distance,
        "opening Shortcut Gate #0 must strictly shorten Lever #0 -> Bonfire #0 distance \
         (closed={closed_distance}, open={open_distance})"
    );
}

// ---------------------------------------------------------------------------
// 7. Sprite animator frame indexing & playback control
// ---------------------------------------------------------------------------

#[test]
fn test_sprite_animator_frame_indexing() {
    let mut animator = SpriteAnimator::new(8, 2, 5, 10.0, true);
    assert_eq!(animator.row, 2);
    assert_eq!(animator.frame, 0);
    assert_eq!(animator.frame_count, 5);
    assert_eq!(animator.cols, 8);
    assert_eq!(animator.atlas_index(), 2 * 8 + 0);

    animator.frame = 3;
    assert_eq!(animator.atlas_index(), 2 * 8 + 3);

    // Replaying the same looping row preserves frame/timer progress and updates fps.
    animator.timer = 0.4;
    animator.play(2, 9, 16.0, true);
    assert_eq!(animator.row, 2);
    assert_eq!(animator.frame, 3);
    assert_eq!(animator.frame_count, 5);
    assert_eq!(animator.fps, 16.0);
    assert_eq!(animator.timer, 0.4);
    assert!(animator.looping);
    assert_eq!(animator.atlas_index(), 19);

    // Switching rows resets playback state.
    animator.finished = true;
    animator.play(4, 6, 12.0, false);
    assert_eq!(animator.row, 4);
    assert_eq!(animator.frame, 0);
    assert_eq!(animator.frame_count, 6);
    assert_eq!(animator.fps, 12.0);
    assert_eq!(animator.timer, 0.0);
    assert!(!animator.looping);
    assert!(!animator.finished);
    assert_eq!(animator.atlas_index(), 4 * 8);

    // Playing the same row when it was not looping must reset even if now looping.
    animator.frame = 2;
    animator.timer = 0.25;
    animator.play(4, 3, 8.0, true);
    assert_eq!(animator.row, 4);
    assert_eq!(animator.frame, 0);
    assert_eq!(animator.frame_count, 3);
    assert_eq!(animator.fps, 8.0);
    assert_eq!(animator.timer, 0.0);
    assert!(animator.looping);
    assert_eq!(animator.atlas_index(), 32);

    // force_play resets even when replaying the same looping row.
    animator.frame = 2;
    animator.timer = 0.5;
    animator.finished = true;
    animator.force_play(4, 4, 18.0, true);
    assert_eq!(animator.row, 4);
    assert_eq!(animator.frame, 0);
    assert_eq!(animator.frame_count, 4);
    assert_eq!(animator.fps, 18.0);
    assert_eq!(animator.timer, 0.0);
    assert!(animator.looping);
    assert!(!animator.finished);
    assert_eq!(animator.atlas_index(), 32);

    // Constructor clamps degenerate inputs.
    let clamped = SpriteAnimator::new(0, 0, 0, 0.0, true);
    assert_eq!(clamped.cols, 1);
    assert_eq!(clamped.frame_count, 1);
    assert_eq!(clamped.fps, 0.1);
    assert_eq!(clamped.atlas_index(), 0);
}

// ---------------------------------------------------------------------------
// 8. Playtest Dev Tools: Warps, Tuning JSON, and External Dev Commands
// ---------------------------------------------------------------------------

#[test]
fn test_dev_warp_targets_and_tuning_and_commands() {
    use ashes_of_the_sunken_cathedral::dev_tools::{parse_dev_commands_json, DevCommand, WarpTarget};
    use ashes_of_the_sunken_cathedral::shared::{AimMode, TuningConfig};

    let bp = build_cathedral_level();
    let targets = [
        WarpTarget::Courtyard,
        WarpTarget::Cloister,
        WarpTarget::BellKeeper,
        WarpTarget::Bridge,
        WarpTarget::VaelorP1,
        WarpTarget::VaelorP2,
    ];
    for target in targets {
        let (tx, ty) = target.tile_coords(&bp);
        assert!(tx < bp.width && ty < bp.height, "{:?} out of bounds", target);
        assert!(
            !bp.wall_solid[ty * bp.width + tx],
            "Warp target {:?} at ({}, {}) landed on a solid tile",
            target,
            tx,
            ty
        );
    }

    // Verify assets/tuning.json parses cleanly into TuningConfig
    let raw_tuning = std::fs::read_to_string("assets/tuning.json")
        .expect("assets/tuning.json must exist");
    let parsed_tuning: TuningConfig =
        serde_json::from_str(&raw_tuning).expect("assets/tuning.json must be valid JSON");
    assert!(parsed_tuning.player_roll_duration > 0.1);
    assert!(parsed_tuning.parry_active_end > parsed_tuning.parry_active_start);

    // Verify single and batched dev_cmd.json parsing
    let single = parse_dev_commands_json(r#"{"Warp": "BellKeeper"}"#).unwrap();
    assert_eq!(single.len(), 1);
    assert!(matches!(single[0], DevCommand::Warp(WarpTarget::BellKeeper)));

    let batch = parse_dev_commands_json(
        r#"[{"Warp": "VaelorP2"}, {"SetAimMode": "HybridLockOn"}, {"SetGizmos": true}, {"SetSlowMo": 0.35}, {"CaptureClip": "test"}]"#,
    )
    .unwrap();
    assert_eq!(batch.len(), 5);
    assert!(matches!(batch[0], DevCommand::Warp(WarpTarget::VaelorP2)));
    assert!(matches!(batch[1], DevCommand::SetAimMode(AimMode::HybridLockOn)));
    assert!(matches!(batch[2], DevCommand::SetGizmos(true)));
}

#[test]
fn test_combat_aim_modes_resolution() {
    use ashes_of_the_sunken_cathedral::combat::resolve_combat_aim_dir;
    use ashes_of_the_sunken_cathedral::shared::AimMode;

    let mouse_mag = Vec2::new(0.0, 1.0);
    let mouse_raw = Vec2::new(0.6, 0.8).normalize();
    let lock_dir = Some(Vec2::new(-1.0, 0.0));
    let move_dir = Vec2::new(0.0, -1.0);
    let fallback = Vec2::X;

    // MouseAim uses raw cursor even when locked on or walking away
    let d_raw = resolve_combat_aim_dir(AimMode::MouseAim, true, mouse_mag, mouse_raw, lock_dir, move_dir, fallback);
    assert!(d_raw.distance(mouse_raw) < 1e-4);

    // MouseMagnet uses magnetized cursor dir
    let d_mag = resolve_combat_aim_dir(AimMode::MouseMagnet, true, mouse_mag, mouse_raw, lock_dir, move_dir, fallback);
    assert!(d_mag.distance(mouse_mag) < 1e-4);

    // HybridLockOn prioritizes lock_dir when locked, else mouse_mag
    let d_hyb_locked = resolve_combat_aim_dir(AimMode::HybridLockOn, true, mouse_mag, mouse_raw, lock_dir, move_dir, fallback);
    assert!(d_hyb_locked.distance(Vec2::NEG_X) < 1e-4);
    let d_hyb_free = resolve_combat_aim_dir(AimMode::HybridLockOn, true, mouse_mag, mouse_raw, None, move_dir, fallback);
    assert!(d_hyb_free.distance(mouse_mag) < 1e-4);

    // MoveFacing ignores mouse and uses move_dir (or lock_dir if locked)
    let d_move = resolve_combat_aim_dir(AimMode::MoveFacing, true, mouse_mag, mouse_raw, None, move_dir, fallback);
    assert!(d_move.distance(move_dir) < 1e-4);

    // Gamepad fallback (cursor_active = false) falls back cleanly to lock / move
    let d_gp = resolve_combat_aim_dir(AimMode::MouseMagnet, false, mouse_mag, mouse_raw, None, move_dir, fallback);
    assert!(d_gp.distance(move_dir) < 1e-4);
}
