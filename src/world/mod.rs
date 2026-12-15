//! World management: static 16x16 chunked tilemap mesh builder (ultra-low draw calls),
//! asset loading, bonfires, shortcut gates/levers, pickups, fog gates, lore slabs,
//! bloodstain recovery, zone banners, and bonfire rest/respawn.

pub mod level_data;

use bevy::asset::RenderAssetUsages;
use bevy::audio::{AudioSink, AudioSinkPlayback, Volume};
use bevy::ecs::system::SystemParam;
use bevy::mesh::{Indices, PrimitiveTopology};
use bevy::prelude::*;
use bevy::sprite_render::{AlphaMode2d, ColorMaterial, MeshMaterial2d};

use crate::audio::AudioSettings;

use crate::combat::spawn_player;
use crate::enemies::ai::spawn_standard_enemy;
use crate::enemies::bell_keeper::spawn_bell_keeper;
use crate::enemies::vaelor::spawn_vaelor;
use crate::shared::*;
use crate::vfx::{spawn_torch_aura, TorchAuraMaterial, VaelorBrazierAura, VfxPools};
use crate::world::level_data::{build_cathedral_level, LevelBlueprint};

const CHUNK_TILES: usize = 16;

#[derive(Resource)]
pub struct CachedLevelBlueprint(pub LevelBlueprint);

#[derive(Component)]
pub struct BonfireCrackleTrack;

#[derive(Resource, Default)]
pub struct WorldSpawnState {
    pub spawned: bool,
}

pub struct WorldPlugin;

impl Plugin for WorldPlugin {
    fn build(&self, app: &mut App) {
        let blueprint = build_cathedral_level();
        let mut grid = WorldCollisionGrid {
            width: blueprint.width,
            height: blueprint.height,
            solid: blueprint.wall_solid.clone(),
            zones: blueprint.zones.clone(),
        };
        // Ensure initially-closed shortcut gate tiles and active boss fog gates are solid
        for gate in &blueprint.gates {
            for dx in 0..gate.width_tiles {
                grid.set_tile_solid(gate.tile_x + dx, gate.tile_y, true);
            }
        }
        for fg in &blueprint.fog_gates {
            for dy in 0..fg.width_tiles {
                grid.set_tile_solid(fg.tile_x, fg.tile_y + dy, true);
            }
        }

        let start_pos = WorldCollisionGrid::tile_to_world_center(
            blueprint.player_start_tile.0,
            blueprint.player_start_tile.1,
        );
        let mut progress = PlayerProgress::default();
        progress.active_bonfire_pos = start_pos;

        app.insert_resource(CachedLevelBlueprint(blueprint))
            .insert_resource(grid)
            .insert_resource(progress)
            .init_resource::<GameAssets>()
            .init_resource::<ActiveBossHud>()
            .init_resource::<BannerOverlay>()
            .init_resource::<InteractionPrompt>()
            .init_resource::<PerfOverlayState>()
            .init_resource::<WorldSpawnState>()
            .add_systems(Startup, load_sprite_assets_system)
            .add_systems(OnEnter(GameState::Title), reset_world_on_title_system)
            .add_systems(OnEnter(GameState::Playing), ensure_world_spawned_system)
            .add_systems(
                Update,
                (
                    interaction_and_prompt_system.run_if(in_state(GameState::Playing)),
                    handle_bonfire_rest_system,
                    handle_gate_unlock_system,
                    track_zone_transitions_system.run_if(in_state(GameState::Playing)),
                    update_bonfire_crackle_audio_system,
                    tick_banner_and_lore_timers_system,
                    sync_perf_entity_count_system,
                ),
            );
    }
}

fn load_sprite_assets_system(
    asset_server: Res<AssetServer>,
    mut layouts: ResMut<Assets<TextureAtlasLayout>>,
    mut assets: ResMut<GameAssets>,
) {
    assets.player_image = asset_server.load("sprites/player.png");
    assets.player_layout = layouts.add(TextureAtlasLayout::from_grid(
        UVec2::new(64, 64),
        8,
        12,
        None,
        None,
    ));

    assets.hollow_image = asset_server.load("sprites/enemies/hollow_soldier.png");
    assets.crossbowman_image = asset_server.load("sprites/enemies/crossbowman.png");
    assets.skeleton_image = asset_server.load("sprites/enemies/skeleton.png");
    assets.acolyte_image = asset_server.load("sprites/enemies/acolyte.png");
    assets.enemy48_layout = layouts.add(TextureAtlasLayout::from_grid(
        UVec2::new(48, 48),
        8,
        6,
        None,
        None,
    ));

    assets.halberdier_image = asset_server.load("sprites/enemies/halberdier.png");
    assets.halberdier_layout = layouts.add(TextureAtlasLayout::from_grid(
        UVec2::new(64, 64),
        8,
        6,
        None,
        None,
    ));

    assets.bell_keeper_image = asset_server.load("sprites/bosses/bell_keeper.png");
    assets.bell_keeper_layout = layouts.add(TextureAtlasLayout::from_grid(
        UVec2::new(80, 80),
        8,
        7,
        None,
        None,
    ));

    assets.vaelor_image = asset_server.load("sprites/bosses/vaelor.png");
    assets.vaelor_layout = layouts.add(TextureAtlasLayout::from_grid(
        UVec2::new(96, 96),
        8,
        9,
        None,
        None,
    ));

    assets.tileset_image = asset_server.load("sprites/world/tileset.png");
    assets.tileset_layout = layouts.add(TextureAtlasLayout::from_grid(
        UVec2::new(32, 32),
        8,
        4,
        None,
        None,
    ));

    assets.props_image = asset_server.load("sprites/world/props.png");
    assets.props_layout = layouts.add(TextureAtlasLayout::from_grid(
        UVec2::new(48, 48),
        8,
        4,
        None,
        None,
    ));

    assets.slash_image = asset_server.load("sprites/vfx/slash_arcs.png");
    assets.slash_layout = layouts.add(TextureAtlasLayout::from_grid(
        UVec2::new(64, 64),
        6,
        4,
        None,
        None,
    ));

    assets.particles_image = asset_server.load("sprites/vfx/particles.png");
    assets.particles_layout = layouts.add(TextureAtlasLayout::from_grid(
        UVec2::new(16, 16),
        8,
        4,
        None,
        None,
    ));

    assets.effects_image = asset_server.load("sprites/vfx/effects.png");
    assets.effects_layout = layouts.add(TextureAtlasLayout::from_grid(
        UVec2::new(64, 64),
        6,
        4,
        None,
        None,
    ));

    assets.title_backdrop = asset_server.load("sprites/ui/title_backdrop.png");
    assets.victory_backdrop = asset_server.load("sprites/ui/victory_backdrop.png");
}

/// Cleans up previous run entities when returning to the Title screen (e.g., after Victory -> Play Again).
fn reset_world_on_title_system(
    mut commands: Commands,
    mut spawn_state: ResMut<WorldSpawnState>,
    blueprint: Res<CachedLevelBlueprint>,
    mut grid: ResMut<WorldCollisionGrid>,
    mut progress: ResMut<PlayerProgress>,
    mut active_boss: ResMut<ActiveBossHud>,
    world_entities: Query<Entity, With<WorldEntity>>,
) {
    if !spawn_state.spawned {
        return;
    }
    spawn_state.spawned = false;
    for e in &world_entities {
        commands.entity(e).despawn();
    }
    let bp = &blueprint.0;
    grid.solid = bp.wall_solid.clone();
    for gate in &bp.gates {
        for dx in 0..gate.width_tiles {
            grid.set_tile_solid(gate.tile_x + dx, gate.tile_y, true);
        }
    }
    for fg in &bp.fog_gates {
        for dy in 0..fg.width_tiles {
            grid.set_tile_solid(fg.tile_x, fg.tile_y + dy, true);
        }
    }
    let start_pos = WorldCollisionGrid::tile_to_world_center(
        bp.player_start_tile.0,
        bp.player_start_tile.1,
    );
    progress.reset_full_run(start_pos);
    active_boss.boss = None;
    active_boss.entity = None;
}

/// Spawns the entire cathedral world on entering Playing (if not already spawned).
#[allow(clippy::too_many_arguments)]
fn ensure_world_spawned_system(
    mut commands: Commands,
    mut spawn_state: ResMut<WorldSpawnState>,
    blueprint: Res<CachedLevelBlueprint>,
    assets: Res<GameAssets>,
    pools: Res<VfxPools>,
    progress: Res<PlayerProgress>,
    mut meshes: ResMut<Assets<Mesh>>,
    mut color_mats: ResMut<Assets<ColorMaterial>>,
    mut aura_mats: ResMut<Assets<TorchAuraMaterial>>,
    mut banner_writer: MessageWriter<BannerMessage>,
) {
    if spawn_state.spawned {
        return;
    }
    spawn_state.spawned = true;

    let bp = &blueprint.0;

    // 1. Build static 16x16 chunked tilemap meshes (~48 draw calls for 12,288 tiles!)
    let tile_material = color_mats.add(ColorMaterial {
        color: Color::WHITE,
        texture: Some(assets.tileset_image.clone()),
        alpha_mode: AlphaMode2d::Mask(0.5),
        ..default()
    });
    spawn_chunked_tilemap(&mut commands, bp, &mut meshes, tile_material);

    // 2. Spawn Bonfires
    for (idx, bf) in bp.bonfires.iter().enumerate() {
        let pos = WorldCollisionGrid::tile_to_world_center(bf.tile_x, bf.tile_y);
        let lit = bf.initially_lit || progress.lit_bonfires.contains(&bf.id);
        let mut ecmd = commands.spawn((
            Sprite::from_atlas_image(
                assets.props_image.clone(),
                TextureAtlas {
                    layout: assets.props_layout.clone(),
                    index: if lit { 0 } else { 6 },
                },
            ),
            Transform::from_xyz(pos.x, pos.y, y_sort_z(pos.y)),
            YSorted { foot_offset: -18.0 },
            Bonfire {
                id: bf.id,
                name: bf.name,
                lit,
                zone: bf.zone,
            },
            WorldEntity,
        ));
        if lit {
            ecmd.insert(PropCycleAnim {
                start_index: 0,
                frame_count: 6,
                fps: 9.0,
                timer: 0.0,
                frame: 0,
            });
            spawn_torch_aura(
                &mut commands,
                pools.quad_mesh.clone(),
                &mut aura_mats,
                pos + Vec2::Y * 4.0,
                140.0,
                LinearRgba::new(1.0, 0.56, 0.18, 0.48),
                1.45,
                idx as f32 * 1.7,
            );
        }
    }

    // 3. Spawn Torches & Braziers (custom WGSL flickering firelight auras!)
    for (idx, torch) in bp.torches.iter().enumerate() {
        let pos = WorldCollisionGrid::tile_to_world_center(torch.tile_x, torch.tile_y);
        let is_unlit_boss_brazier = torch.boss_brazier == Some(ActiveBoss::Vaelor);

        let mut ecmd = commands.spawn((
            Sprite::from_atlas_image(
                assets.props_image.clone(),
                TextureAtlas {
                    layout: assets.props_layout.clone(),
                    index: if is_unlit_boss_brazier {
                        7
                    } else if torch.is_brazier {
                        8
                    } else {
                        12
                    },
                },
            ),
            Transform::from_xyz(pos.x, pos.y, y_sort_z(pos.y)),
            YSorted { foot_offset: -16.0 },
            WorldEntity,
        ));

        if let Some(boss) = torch.boss_brazier {
            ecmd.insert(BossArenaBrazier {
                boss,
                lit: !is_unlit_boss_brazier,
            });
        }

        if !is_unlit_boss_brazier {
            ecmd.insert(PropCycleAnim {
                start_index: if torch.is_brazier { 8 } else { 12 },
                frame_count: 4,
                fps: 8.0,
                timer: 0.0,
                frame: idx % 4,
            });
            spawn_torch_aura(
                &mut commands,
                pools.quad_mesh.clone(),
                &mut aura_mats,
                pos + Vec2::Y * 6.0,
                if torch.is_brazier { 112.0 } else { 88.0 },
                LinearRgba::new(1.0, 0.52, 0.16, 0.36),
                1.25,
                idx as f32 * 0.93,
            );
        }
    }

    // 4. Spawn Shortcut Gates
    for gate in &bp.gates {
        let open = progress.opened_gates.contains(&gate.id);
        let center_x = (gate.tile_x as f32 + gate.width_tiles as f32 * 0.5) * TILE_SIZE;
        let center_y = (gate.tile_y as f32 + 0.5) * TILE_SIZE;
        commands.spawn((
            Sprite::from_atlas_image(
                assets.props_image.clone(),
                TextureAtlas {
                    layout: assets.props_layout.clone(),
                    index: if open { 17 } else { 16 },
                },
            ),
            Transform::from_xyz(center_x, center_y, y_sort_z(center_y))
                .with_scale(Vec3::new((gate.width_tiles as f32 * 0.68).max(1.0), 1.15, 1.0)),
            YSorted { foot_offset: -18.0 },
            ShortcutGate {
                id: gate.id,
                open,
                tile_x: gate.tile_x,
                tile_y: gate.tile_y,
                width_tiles: gate.width_tiles,
            },
            WorldEntity,
        ));
    }

    // 5. Spawn Shortcut Levers
    for lever in &bp.levers {
        let pos = WorldCollisionGrid::tile_to_world_center(lever.tile_x, lever.tile_y);
        let pulled = progress.opened_gates.contains(&lever.target_gate_id);
        commands.spawn((
            Sprite::from_atlas_image(
                assets.props_image.clone(),
                TextureAtlas {
                    layout: assets.props_layout.clone(),
                    index: if pulled { 19 } else { 18 },
                },
            ),
            Transform::from_xyz(pos.x, pos.y, y_sort_z(pos.y)),
            YSorted { foot_offset: -16.0 },
            Lever {
                id: lever.id,
                target_gate_id: lever.target_gate_id,
                pulled,
            },
            WorldEntity,
        ));
    }

    // 6. Spawn Item Pickups (glowing golden-white cathedral treasures)
    for pickup in &bp.pickups {
        if progress.collected_pickups.contains(&pickup.id) {
            continue;
        }
        let pos = WorldCollisionGrid::tile_to_world_center(pickup.tile_x, pickup.tile_y);
        commands.spawn((
            Sprite {
                image: assets.particles_image.clone(),
                texture_atlas: Some(TextureAtlas {
                    layout: assets.particles_layout.clone(),
                    index: 20,
                }),
                color: Color::linear_rgba(2.5, 2.1, 1.15, 1.0),
                ..default()
            },
            Transform::from_xyz(pos.x, pos.y, y_sort_z(pos.y)).with_scale(Vec3::splat(1.65)),
            YSorted { foot_offset: -8.0 },
            PropCycleAnim {
                start_index: 20,
                frame_count: 4,
                fps: 6.0,
                timer: 0.0,
                frame: 0,
            },
            PickupItem {
                id: pickup.id,
                kind: pickup.kind,
                collected: false,
            },
            WorldEntity,
        ));
    }

    // 7. Spawn Lore Stone Tablets
    for tablet in &bp.lore_tablets {
        let pos = WorldCollisionGrid::tile_to_world_center(tablet.tile_x, tablet.tile_y);
        commands.spawn((
            Sprite::from_atlas_image(
                assets.props_image.clone(),
                TextureAtlas {
                    layout: assets.props_layout.clone(),
                    index: 22,
                },
            ),
            Transform::from_xyz(pos.x, pos.y, y_sort_z(pos.y)),
            YSorted { foot_offset: -18.0 },
            LoreTablet {
                title: tablet.title,
                text: tablet.text,
            },
            WorldEntity,
        ));
    }

    // 8. Spawn Decorative Gothic Statues / Chests
    for decor in &bp.decors {
        let pos = WorldCollisionGrid::tile_to_world_center(decor.tile_x, decor.tile_y);
        commands.spawn((
            Sprite::from_atlas_image(
                assets.props_image.clone(),
                TextureAtlas {
                    layout: assets.props_layout.clone(),
                    index: decor.prop_index,
                },
            ),
            Transform::from_xyz(pos.x, pos.y, y_sort_z(pos.y)),
            YSorted { foot_offset: -18.0 },
            WorldEntity,
        ));
    }

    // 9. Spawn Boss Fog Gates (vertical barriers spanning y = tile_y..tile_y+width_tiles)
    for fg in &bp.fog_gates {
        if progress.defeated_bosses.contains(&fg.boss) {
            continue;
        }
        let center_x = (fg.tile_x as f32 + 0.5) * TILE_SIZE;
        let center_y = (fg.tile_y as f32 + fg.width_tiles as f32 * 0.5) * TILE_SIZE;
        commands.spawn((
            Sprite {
                image: assets.props_image.clone(),
                texture_atlas: Some(TextureAtlas {
                    layout: assets.props_layout.clone(),
                    index: 24,
                }),
                color: Color::linear_rgba(1.4, 1.35, 1.9, 0.88),
                ..default()
            },
            Transform::from_xyz(center_x, center_y, y_sort_z(center_y))
                .with_scale(Vec3::new(0.85, (fg.width_tiles as f32 * 0.72).max(1.2), 1.0)),
            YSorted { foot_offset: -18.0 },
            PropCycleAnim {
                start_index: 24,
                frame_count: 4,
                fps: 7.0,
                timer: 0.0,
                frame: 0,
            },
            FogGate {
                boss: fg.boss,
                active: true,
                entry_offset: Vec2::new(fg.entry_dx * TILE_SIZE, fg.entry_dy * TILE_SIZE),
                tile_x: fg.tile_x,
                tile_y: fg.tile_y,
                width_tiles: fg.width_tiles,
            },
            WorldEntity,
        ));
    }

    // 10. Spawn Player, Standard Enemies, Mini-Boss, and Final Boss
    let start_pos = WorldCollisionGrid::tile_to_world_center(
        bp.player_start_tile.0,
        bp.player_start_tile.1,
    );
    spawn_player(&mut commands, &assets, &progress, start_pos);
    spawn_all_standard_enemies(&mut commands, bp, &assets);

    if !progress.defeated_bosses.contains(&ActiveBoss::BellKeeper) {
        let bk_pos = WorldCollisionGrid::tile_to_world_center(
            bp.bell_keeper_tile.0,
            bp.bell_keeper_tile.1,
        );
        spawn_bell_keeper(&mut commands, &assets, bk_pos);
    }
    if !progress.defeated_bosses.contains(&ActiveBoss::Vaelor) {
        let v_pos = WorldCollisionGrid::tile_to_world_center(bp.vaelor_tile.0, bp.vaelor_tile.1);
        spawn_vaelor(&mut commands, &assets, v_pos);
    }

    banner_writer.write(BannerMessage {
        text: ZoneId::AshenCourtyard.display_name().into(),
        subtitle: Some("SEEK THE BELL-KEEPER | CLAIM THE SANCTUM KEY | SLAY THE CINDER ABBOT".into()),
        color: Color::srgb(0.92, 0.85, 0.72),
        duration: 3.4,
    });
}

fn spawn_all_standard_enemies(
    commands: &mut Commands,
    bp: &LevelBlueprint,
    assets: &GameAssets,
) {
    for spawn in &bp.enemies {
        let pos = WorldCollisionGrid::tile_to_world_center(spawn.tile_x, spawn.tile_y);
        spawn_standard_enemy(
            commands,
            assets,
            spawn.archetype,
            pos,
            Vec2::new(spawn.patrol_dx * TILE_SIZE, spawn.patrol_dy * TILE_SIZE),
            spawn.zone,
        );
    }
}

/// Builds static 16x16 tilemap chunk meshes directly from `tileset.png` (8x4 grid of 32x32 tiles).
fn spawn_chunked_tilemap(
    commands: &mut Commands,
    bp: &LevelBlueprint,
    meshes: &mut Assets<Mesh>,
    material: Handle<ColorMaterial>,
) {
    let chunks_x = bp.width.div_ceil(CHUNK_TILES);
    let chunks_y = bp.height.div_ceil(CHUNK_TILES);
    let cols = 8.0f32;
    let rows = 4.0f32;
    // Tiny half-texel inset prevents UV seam bleeding at non-integer zoom scales
    let eps_u = 0.0008f32;
    let eps_v = 0.0016f32;

    for cy in 0..chunks_y {
        for cx in 0..chunks_x {
            let x0 = cx * CHUNK_TILES;
            let y0 = cy * CHUNK_TILES;
            let x1 = (x0 + CHUNK_TILES).min(bp.width);
            let y1 = (y0 + CHUNK_TILES).min(bp.height);

            let mut positions: Vec<[f32; 3]> = Vec::with_capacity(CHUNK_TILES * CHUNK_TILES * 4);
            let mut normals: Vec<[f32; 3]> = Vec::with_capacity(CHUNK_TILES * CHUNK_TILES * 4);
            let mut uvs: Vec<[f32; 2]> = Vec::with_capacity(CHUNK_TILES * CHUNK_TILES * 4);
            let mut indices: Vec<u32> = Vec::with_capacity(CHUNK_TILES * CHUNK_TILES * 6);

            for ty in y0..y1 {
                for tx in x0..x1 {
                    let tile = bp.floor_tiles[ty * bp.width + tx] as usize;
                    if tile == 0 {
                        continue; // Void uses dark camera clear color -> zero wasted triangles!
                    }
                    let tc = (tile % 8) as f32;
                    let tr = ((tile / 8).min(3)) as f32;

                    let u0 = tc / cols + eps_u;
                    let u1 = (tc + 1.0) / cols - eps_u;
                    let v0 = tr / rows + eps_v;
                    let v1 = (tr + 1.0) / rows - eps_v;

                    let wx0 = tx as f32 * TILE_SIZE;
                    let wy0 = ty as f32 * TILE_SIZE;
                    let wx1 = wx0 + TILE_SIZE;
                    let wy1 = wy0 + TILE_SIZE;

                    let base = positions.len() as u32;
                    // Bottom-left, bottom-right, top-right, top-left (note V=0 is top of PNG in Bevy!)
                    positions.push([wx0, wy0, 0.0]);
                    positions.push([wx1, wy0, 0.0]);
                    positions.push([wx1, wy1, 0.0]);
                    positions.push([wx0, wy1, 0.0]);

                    normals.extend_from_slice(&[[0.0, 0.0, 1.0]; 4]);
                    uvs.push([u0, v1]);
                    uvs.push([u1, v1]);
                    uvs.push([u1, v0]);
                    uvs.push([u0, v0]);

                    indices.extend_from_slice(&[base, base + 1, base + 2, base, base + 2, base + 3]);
                }
            }

            if positions.is_empty() {
                continue;
            }

            let mut mesh = Mesh::new(
                PrimitiveTopology::TriangleList,
                RenderAssetUsages::RENDER_WORLD,
            );
            mesh.insert_attribute(Mesh::ATTRIBUTE_POSITION, positions);
            mesh.insert_attribute(Mesh::ATTRIBUTE_NORMAL, normals);
            mesh.insert_attribute(Mesh::ATTRIBUTE_UV_0, uvs);
            mesh.insert_indices(Indices::U32(indices));

            commands.spawn((
                Mesh2d(meshes.add(mesh)),
                MeshMaterial2d(material.clone()),
                Transform::from_xyz(0.0, 0.0, Z_FLOOR),
                WorldEntity,
            ));
        }
    }
}

#[derive(SystemParam)]
struct InteractWriters<'w> {
    bonfire: MessageWriter<'w, BonfireRestMessage>,
    gate: MessageWriter<'w, GateUnlockMessage>,
    banner: MessageWriter<'w, BannerMessage>,
    vfx: MessageWriter<'w, SpawnVfxMessage>,
    sfx: MessageWriter<'w, PlaySfxMessage>,
}

#[derive(SystemParam)]
struct InteractObjects<'w, 's> {
    bonfires: Query<'w, 's, (Entity, &'static Transform, &'static mut Bonfire), Without<Player>>,
    levers: Query<'w, 's, (&'static Transform, &'static mut Lever, &'static mut Sprite), Without<Player>>,
    pickups: Query<'w, 's, (Entity, &'static Transform, &'static mut PickupItem), Without<Player>>,
    tablets: Query<'w, 's, (&'static Transform, &'static LoreTablet), Without<Player>>,
    fog_gates: Query<'w, 's, (&'static Transform, &'static FogGate), Without<Player>>,
    bloodstains: Query<'w, 's, (Entity, &'static Transform), (With<BloodstainEntity>, Without<Player>)>,
}

/// Context-sensitive `[E]` interaction for Bonfires, Levers, Pickups, Lore Tablets, Bloodstain, and Fog Gates.
#[allow(clippy::too_many_arguments)]
fn interaction_and_prompt_system(
    mut commands: Commands,
    keys: Res<ButtonInput<KeyCode>>,
    gamepads: Query<&Gamepad>,
    grid: Res<WorldCollisionGrid>,
    mut progress: ResMut<PlayerProgress>,
    mut prompt: ResMut<InteractionPrompt>,
    mut next_state: ResMut<NextState<GameState>>,
    pools: Res<VfxPools>,
    mut aura_mats: ResMut<Assets<TorchAuraMaterial>>,
    mut writers: InteractWriters,
    mut player_q: Query<(&mut Transform, &mut Velocity, &mut Health, &mut Poise, &mut CombatStats), With<Player>>,
    mut objs: InteractObjects,
) {
    let bonfire_writer = &mut writers.bonfire;
    let gate_writer = &mut writers.gate;
    let banner_writer = &mut writers.banner;
    let vfx_writer = &mut writers.vfx;
    let sfx_writer = &mut writers.sfx;
    let bonfires_q = &mut objs.bonfires;
    let levers_q = &mut objs.levers;
    let pickups_q = &mut objs.pickups;
    let tablets_q = &objs.tablets;
    let fog_gates_q = &objs.fog_gates;
    let bloodstain_q = &objs.bloodstains;
    let Ok((mut player_tf, mut player_vel, mut player_hp, mut player_poise, mut player_stats)) =
        player_q.single_mut()
    else {
        return;
    };
    let ppos = player_tf.translation.truncate();

    let mut gp_interact = false;
    for gp in &gamepads {
        gp_interact |= gp.just_pressed(GamepadButton::North);
    }
    let interact = keys.just_pressed(KeyCode::KeyE) || gp_interact;

    prompt.label = None;

    // 1. Bloodstain recovery (highest priority!)
    if let Some(bs) = progress.bloodstain {
        if bs.position.distance(ppos) <= 44.0 {
            prompt.label = Some(format!("RECOVER {} SOULS", bs.souls));
            if interact {
                progress.souls += bs.souls;
                progress.bloodstain = None;
                for (be, _) in bloodstain_q {
                    commands.entity(be).despawn();
                }
                vfx_writer.write(SpawnVfxMessage {
                    kind: VfxKind::SoulMotes,
                    position: bs.position,
                    direction: Vec2::Y,
                    scale: 1.2,
                    count: 14,
                });
                sfx_writer.write(PlaySfxMessage::with_volume(SfxKind::SoulAbsorb, 0.9));
                banner_writer.write(BannerMessage {
                    text: "SOULS RETRIEVED".into(),
                    subtitle: Some(format!("+{} SOULS RESTORED", bs.souls)),
                    color: Color::srgb(0.45, 0.95, 0.65),
                    duration: 2.2,
                });
                return;
            }
        }
    }

    // 2. Bonfires
    for (bf_entity, btf, mut bf) in bonfires_q {
        let bpos = btf.translation.truncate();
        if bpos.distance(ppos) <= 52.0 {
            prompt.label = Some(if bf.lit {
                format!("REST AT {}", bf.name)
            } else {
                format!("KINDLE {}", bf.name)
            });
            if interact {
                let newly_lit = !bf.lit;
                if newly_lit {
                    bf.lit = true;
                    progress.lit_bonfires.insert(bf.id);
                    commands.entity(bf_entity).insert(PropCycleAnim {
                        start_index: 0,
                        frame_count: 6,
                        fps: 9.0,
                        timer: 0.0,
                        frame: 0,
                    });
                    spawn_torch_aura(
                        &mut commands,
                        pools.quad_mesh.clone(),
                        &mut aura_mats,
                        bpos + Vec2::Y * 4.0,
                        140.0,
                        LinearRgba::new(1.0, 0.56, 0.18, 0.48),
                        1.45,
                        bf.id as f32 * 2.1,
                    );
                }
                progress.active_bonfire_id = bf.id;
                let respawn_offset = [
                    Vec2::new(0.0, -34.0),
                    Vec2::new(0.0, 34.0),
                    Vec2::new(-34.0, 0.0),
                    Vec2::new(34.0, 0.0),
                    Vec2::ZERO,
                ]
                .into_iter()
                .find(|off| !grid.circle_hits_solid(bpos + *off, PLAYER_RADIUS))
                .unwrap_or(Vec2::ZERO);
                progress.active_bonfire_pos = bpos + respawn_offset;
                bonfire_writer.write(BonfireRestMessage {
                    bonfire_id: bf.id,
                    bonfire_pos: bpos,
                    newly_lit,
                });
                if newly_lit {
                    banner_writer.write(BannerMessage {
                        text: "BONFIRE LIT".into(),
                        subtitle: Some(bf.name.into()),
                        color: Color::srgb(1.0, 0.72, 0.28),
                        duration: 2.8,
                    });
                }
                sfx_writer.write(PlaySfxMessage::with_volume(SfxKind::BonfireLit, 0.9));
                vfx_writer.write(SpawnVfxMessage {
                    kind: VfxKind::EmberBurst,
                    position: bpos + Vec2::Y * 8.0,
                    direction: Vec2::Y,
                    scale: 1.35,
                    count: 20,
                });
                next_state.set(GameState::BonfireMenu);
                return;
            }
        }
    }

    // 3. Shortcut Levers
    for (ltf, mut lever, mut sprite) in levers_q {
        if lever.pulled {
            continue;
        }
        let lpos = ltf.translation.truncate();
        if lpos.distance(ppos) <= 46.0 {
            prompt.label = Some("PULL SHORTCUT LEVER".into());
            if interact {
                lever.pulled = true;
                if let Some(atlas) = sprite.texture_atlas.as_mut() {
                    atlas.index = 19;
                }
                gate_writer.write(GateUnlockMessage {
                    gate_id: lever.target_gate_id,
                });
                sfx_writer.write(PlaySfxMessage::with_volume(SfxKind::LeverClank, 0.9));
                sfx_writer.write(PlaySfxMessage::with_volume(SfxKind::GateOpen, 0.85));
                banner_writer.write(BannerMessage {
                    text: "SHORTCUT OPENED".into(),
                    subtitle: Some("AN IRON GATE UNLOCKS IN THE DISTANCE".into()),
                    color: Color::srgb(0.92, 0.84, 0.62),
                    duration: 2.6,
                });
                return;
            }
        }
    }

    // 4. Item Pickups
    for (pe, ptf, mut item) in pickups_q {
        if item.collected {
            continue;
        }
        let ipos = ptf.translation.truncate();
        if ipos.distance(ppos) <= 44.0 {
            prompt.label = Some(format!("PILLAGE: {}", item.kind.display_name()));
            if interact {
                item.collected = true;
                progress.collected_pickups.insert(item.id);
                match item.kind {
                    PickupKind::IronPoiseRing => {
                        progress.has_iron_poise_ring = true;
                        player_poise.max = progress.max_poise();
                        player_poise.current = player_poise.max;
                    }
                    PickupKind::AshenResin => {
                        progress.has_ashen_resin = true;
                        player_stats.base_damage = progress.base_attack();
                    }
                    PickupKind::EstusShard => {
                        progress.max_estus += 1;
                        progress.estus_charges = progress.max_estus;
                    }
                    PickupKind::SoulCache(amount) => {
                        progress.souls += amount;
                        progress.total_souls_earned += amount;
                    }
                    PickupKind::SanctumKey => {
                        progress.has_sanctum_key = true;
                    }
                }
                player_hp.max = progress.max_hp();
                commands.entity(pe).despawn();
                vfx_writer.write(SpawnVfxMessage {
                    kind: VfxKind::SoulMotes,
                    position: ipos,
                    direction: Vec2::Y,
                    scale: 1.15,
                    count: 14,
                });
                sfx_writer.write(PlaySfxMessage::with_volume(SfxKind::SoulAbsorb, 0.9));
                banner_writer.write(BannerMessage {
                    text: item.kind.display_name().into(),
                    subtitle: None,
                    color: Color::srgb(1.0, 0.84, 0.45),
                    duration: 2.4,
                });
                return;
            }
        }
    }

    // 5. Boss Fog Gates (vertical barriers, only traversable from the approach side!)
    for (ftf, fg) in fog_gates_q {
        if !fg.active {
            continue;
        }
        let fpos = ftf.translation.truncate();
        let half_h = fg.width_tiles as f32 * TILE_SIZE * 0.5 + 12.0;
        let on_approach_side = (ppos - fpos).dot(fg.entry_offset) < 0.0;
        let near_gate = (ppos.x - fpos.x).abs() <= 54.0 && (ppos.y - fpos.y).abs() <= half_h;
        if on_approach_side && near_gate {
            let locked = fg.boss == ActiveBoss::Vaelor && !progress.has_sanctum_key;
            prompt.label = Some(if locked {
                "SEALED - REQUIRES SANCTUM KEY (DEFEAT BELL-KEEPER)".into()
            } else {
                format!("TRAVERSE THE FOG ({})", fg.boss.display_name())
            });
            if interact {
                if locked {
                    sfx_writer.write(PlaySfxMessage::with_volume(SfxKind::LeverClank, 0.7));
                    banner_writer.write(BannerMessage {
                        text: "SEALED BY SANCTUM WARD".into(),
                        subtitle: Some("DEFEAT THE BELL-KEEPER KNIGHT IN THE SUNKEN CLOISTER".into()),
                        color: Color::srgb(0.86, 0.42, 0.38),
                        duration: 2.8,
                    });
                } else {
                    let clamp_y = ppos.y.clamp(
                        fpos.y - (fg.width_tiles as f32 * TILE_SIZE * 0.38),
                        fpos.y + (fg.width_tiles as f32 * TILE_SIZE * 0.38),
                    );
                    let target_pos = Vec2::new(fpos.x + fg.entry_offset.x, clamp_y + fg.entry_offset.y);
                    player_tf.translation.x = target_pos.x;
                    player_tf.translation.y = target_pos.y;
                    player_vel.0 = Vec2::ZERO;
                    sfx_writer.write(PlaySfxMessage::with_volume(SfxKind::FogEnter, 0.9));
                    vfx_writer.write(SpawnVfxMessage {
                        kind: VfxKind::DarkBurst,
                        position: target_pos,
                        direction: Vec2::Y,
                        scale: 1.35,
                        count: 10,
                    });
                }
                return;
            }
        }
    }

    // 6. Lore Stone Tablets
    for (ttf, tablet) in tablets_q {
        if ttf.translation.truncate().distance(ppos) <= 46.0 {
            prompt.label = Some(format!("READ: {}", tablet.title));
            if interact {
                prompt.lore_title = Some(tablet.title.to_string());
                prompt.lore_text = Some(tablet.text.to_string());
                prompt.lore_timer = 7.5;
                sfx_writer.write(PlaySfxMessage::with_volume(SfxKind::SoulAbsorb, 0.4));
                return;
            }
        }
    }
}

/// Rests at bonfire or respawns player after death: restores HP/Stamina/Estus, resets standard enemies, spawns bloodstain.
#[allow(clippy::too_many_arguments)]
fn handle_bonfire_rest_system(
    mut commands: Commands,
    mut reader: MessageReader<BonfireRestMessage>,
    blueprint: Res<CachedLevelBlueprint>,
    assets: Res<GameAssets>,
    mut progress: ResMut<PlayerProgress>,
    mut active_boss: ResMut<ActiveBossHud>,
    mut boss_msg_writer: MessageWriter<BossEncounterMessage>,
    mut player_q: Query<
        (
            &mut Transform,
            &mut Health,
            &mut Stamina,
            &mut Poise,
            &mut CombatStats,
            &mut PlayerAction,
            &mut LockOnState,
            &mut Velocity,
            &mut KnockbackVelocity,
            &mut Sprite,
        ),
        With<Player>,
    >,
    respawnables_q: Query<Entity, With<RespawnableEnemy>>,
    projectiles_q: Query<Entity, Or<(With<Projectile>, With<ActiveHitbox>, With<BloodstainEntity>, With<VaelorBrazierAura>)>>,
    mut braziers_q: Query<(Entity, &mut BossArenaBrazier, &mut Sprite), (Without<Player>, Without<BossTag>)>,
    mut bosses_q: Query<
        (
            Entity,
            &mut Transform,
            &mut Velocity,
            &mut KnockbackVelocity,
            &mut Health,
            &mut Poise,
            &mut Sprite,
            &mut SpriteAnimator,
            Option<&mut BellKeeperAi>,
            Option<&mut VaelorAi>,
        ),
        (With<BossTag>, Without<Player>),
    >,
) {
    let mut should_rest = false;
    for _ in reader.read() {
        should_rest = true;
    }
    if !should_rest {
        return;
    }

    // Refill Estus & heal player at active bonfire
    progress.estus_charges = progress.max_estus;
    if let Ok((
        mut tf,
        mut hp,
        mut stam,
        mut poise,
        mut stats,
        mut action,
        mut lock_on,
        mut vel,
        mut kb,
        mut sprite,
    )) = player_q.single_mut()
    {
        tf.translation.x = progress.active_bonfire_pos.x;
        tf.translation.y = progress.active_bonfire_pos.y;
        hp.max = progress.max_hp();
        hp.current = hp.max;
        hp.display_delayed = hp.max;
        stam.max = progress.max_stamina();
        stam.current = stam.max;
        stam.exhausted_timer = 0.0;
        poise.max = progress.max_poise();
        poise.current = poise.max;
        poise.stagger_timer = 0.0;
        stats.base_damage = progress.base_attack();
        *action = PlayerAction::Idle;
        lock_on.target = None;
        vel.0 = Vec2::ZERO;
        kb.0 = Vec2::ZERO;
        sprite.color = Color::WHITE;
    }

    // Clear lingering projectiles, hitboxes, old bloodstains
    for e in &projectiles_q {
        commands.entity(e).despawn();
    }

    // Respawn bloodstain entity if player has dropped souls
    if let Some(bs) = progress.bloodstain {
        commands.spawn((
            Sprite {
                image: assets.props_image.clone(),
                texture_atlas: Some(TextureAtlas {
                    layout: assets.props_layout.clone(),
                    index: 28,
                }),
                color: Color::linear_rgba(2.2, 1.4, 0.75, 1.0),
                ..default()
            },
            Transform::from_xyz(bs.position.x, bs.position.y, y_sort_z(bs.position.y)),
            YSorted { foot_offset: -14.0 },
            PropCycleAnim {
                start_index: 28,
                frame_count: 4,
                fps: 7.0,
                timer: 0.0,
                frame: 0,
            },
            BloodstainEntity,
            WorldEntity,
        ));
    }

    // Respawn all standard enemies
    for e in &respawnables_q {
        commands.entity(e).despawn();
    }
    spawn_all_standard_enemies(&mut commands, &blueprint.0, &assets);

    // Reset any living (undefeated) bosses cleanly back to their home anchor and initial state
    for (be, mut btf, mut bvel, mut bkb, mut bhp, mut bpoise, mut bsprite, mut banim, bk_opt, v_opt) in &mut bosses_q {
        if !bhp.is_dead() {
            bhp.current = bhp.max;
            bhp.display_delayed = bhp.max;
            bpoise.current = bpoise.max;
            bpoise.stagger_timer = 0.0;
            bvel.0 = Vec2::ZERO;
            bkb.0 = Vec2::ZERO;
            bsprite.color = Color::WHITE;
            commands.entity(be).remove::<Riposteable>();
            commands.entity(be).remove::<Invulnerable>();
            commands.entity(be).remove::<HitFlash>();
            banim.force_play(0, 6, 6.0, true);
            if let Some(mut bk) = bk_opt {
                btf.translation.x = bk.home.x;
                btf.translation.y = bk.home.y;
                bk.engaged = false;
                bk.state = EnemyAiState::Idle;
                bk.state_timer = 0.0;
                bk.attack_cooldown = 0.0;
                bk.hit_spawned = false;
                bk.combo_counter = 0;
            }
            if let Some(mut v) = v_opt {
                btf.translation.x = v.home.x;
                btf.translation.y = v.home.y;
                v.engaged = false;
                v.phase = 1;
                v.phase2_triggered = false;
                v.state = EnemyAiState::Idle;
                v.state_timer = 0.0;
                v.attack_cooldown = 1.1;
                v.hit_spawned = false;
                v.second_hit_spawned = false;
                v.pattern_index = 0;
            }
        }
    }

    // Extinguish Vaelor's Phase-2 braziers if Vaelor has not been defeated yet
    if !progress.defeated_bosses.contains(&ActiveBoss::Vaelor) {
        for (be, mut brazier, mut bsprite) in &mut braziers_q {
            if brazier.boss == ActiveBoss::Vaelor && brazier.lit {
                brazier.lit = false;
                commands.entity(be).remove::<PropCycleAnim>();
                if let Some(atlas) = bsprite.texture_atlas.as_mut() {
                    atlas.index = 7; // Unlit great brazier
                }
            }
        }
    }

    // Clear active boss HUD bar and notify audio director
    if let Some(prev_boss) = active_boss.boss {
        boss_msg_writer.write(BossEncounterMessage {
            boss: prev_boss,
            started: false,
            phase: 0,
        });
    }
    active_boss.boss = None;
    active_boss.entity = None;
    active_boss.name.clear();
    active_boss.hp = 0.0;
    active_boss.max_hp = 0.0;
    active_boss.delayed_hp = 0.0;
    active_boss.phase = 0;
}

fn handle_gate_unlock_system(
    mut reader: MessageReader<GateUnlockMessage>,
    mut grid: ResMut<WorldCollisionGrid>,
    mut progress: ResMut<PlayerProgress>,
    mut gates_q: Query<(&mut ShortcutGate, &mut Sprite)>,
) {
    for msg in reader.read() {
        progress.opened_gates.insert(msg.gate_id);
        for (mut gate, mut sprite) in &mut gates_q {
            if gate.id == msg.gate_id && !gate.open {
                gate.open = true;
                if let Some(atlas) = sprite.texture_atlas.as_mut() {
                    atlas.index = 17; // Open iron gate
                }
                for dx in 0..gate.width_tiles {
                    grid.set_tile_solid(gate.tile_x + dx, gate.tile_y, false);
                }
            }
        }
    }
}

fn track_zone_transitions_system(
    grid: Res<WorldCollisionGrid>,
    mut progress: ResMut<PlayerProgress>,
    mut banner_writer: MessageWriter<BannerMessage>,
    player_q: Query<&Transform, With<Player>>,
) {
    let Ok(tf) = player_q.single() else {
        return;
    };
    let zone = grid.zone_at(tf.translation.truncate());
    if zone != progress.current_zone {
        progress.current_zone = zone;
        if progress.visited_zones.insert(zone) {
            banner_writer.write(BannerMessage {
                text: zone.display_name().into(),
                subtitle: None,
                color: Color::srgb(0.92, 0.85, 0.72),
                duration: 2.8,
            });
        }
    }
}

fn tick_banner_and_lore_timers_system(
    time: Res<Time>,
    mut reader: MessageReader<BannerMessage>,
    mut banner: ResMut<BannerOverlay>,
    mut prompt: ResMut<InteractionPrompt>,
) {
    let dt = time.delta_secs();
    for msg in reader.read() {
        banner.show(msg.text.clone(), msg.subtitle.clone(), msg.color, msg.duration);
    }
    if banner.is_active() {
        banner.elapsed += dt;
    }
    if prompt.lore_timer > 0.0 {
        prompt.lore_timer = (prompt.lore_timer - dt).max(0.0);
        if prompt.lore_timer <= 0.0 {
            prompt.lore_title = None;
            prompt.lore_text = None;
        }
    }
}

fn sync_perf_entity_count_system(
    mut perf: ResMut<PerfOverlayState>,
    all_entities: Query<Entity>,
) {
    perf.total_entities = all_entities.iter().count();
}

/// Plays looping bonfire crackle audio modulated smoothly by distance to the nearest lit bonfire.
fn update_bonfire_crackle_audio_system(
    mut commands: Commands,
    asset_server: Option<Res<AssetServer>>,
    assets: Option<Res<GameAssets>>,
    audio_settings: Option<Res<AudioSettings>>,
    state: Res<State<GameState>>,
    mut spawned: Local<bool>,
    player_q: Query<&Transform, With<Player>>,
    bonfires_q: Query<(&Transform, &Bonfire)>,
    mut sinks: Query<&mut AudioSink, With<BonfireCrackleTrack>>,
) {
    if !*spawned {
        if let (Some(server), Some(assets)) = (asset_server.as_deref(), assets.as_deref()) {
            if assets.bonfire_loop.is_strong() && server.is_loaded(&assets.bonfire_loop) {
                *spawned = true;
                commands.spawn((
                    BonfireCrackleTrack,
                    AudioPlayer::new(assets.bonfire_loop.clone()),
                    PlaybackSettings::LOOP.with_volume(Volume::Linear(0.0)),
                ));
            }
        }
    }

    let muted = audio_settings.as_deref().is_some_and(|s| s.muted);
    let mut target_vol = 0.0f32;
    if !muted && matches!(state.get(), GameState::Playing | GameState::BonfireMenu) {
        if let Ok(ptf) = player_q.single() {
            let ppos = ptf.translation.truncate();
            let mut min_dist = f32::MAX;
            for (btf, bf) in &bonfires_q {
                if bf.lit {
                    min_dist = min_dist.min(btf.translation.truncate().distance(ppos));
                }
            }
            if min_dist < 260.0 {
                let t = (1.0 - min_dist / 260.0).clamp(0.0, 1.0);
                target_vol = t * t * 0.42;
            }
        }
    }

    for mut sink in &mut sinks {
        sink.set_volume(Volume::Linear(target_vol));
    }
}
