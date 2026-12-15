//! Zero-allocation pooled VFX system, custom Bevy 0.20 Material2d shaders (shockwaves & torchlight),
//! magnetic soul motes, drifting cathedral ash, and roll/dash afterimages.

use bevy::prelude::*;
use bevy::render::render_resource::AsBindGroup;
use bevy::shader::ShaderRef;
use bevy::sprite_render::{AlphaMode2d, Material2d, Material2dPlugin, MeshMaterial2d};
use rand::Rng;

use crate::camera::MainCamera;
use crate::shared::*;

// ---------------------------------------------------------------------------
// Custom 2D Shaders (Material2d)
// ---------------------------------------------------------------------------

#[derive(Asset, TypePath, AsBindGroup, Debug, Clone)]
pub struct ShockwaveMaterial {
    #[uniform(0)]
    pub color: LinearRgba,
    #[uniform(0)]
    pub params: Vec4, // x=progress, y=thickness, z=glow_boost, w=time
}

impl Material2d for ShockwaveMaterial {
    fn fragment_shader() -> ShaderRef {
        "shaders/shockwave.wesl".into()
    }

    fn alpha_mode(&self) -> AlphaMode2d {
        AlphaMode2d::Blend
    }
}

#[derive(Asset, TypePath, AsBindGroup, Debug, Clone)]
pub struct TorchAuraMaterial {
    #[uniform(0)]
    pub color: LinearRgba,
    #[uniform(0)]
    pub params: Vec4, // x=time, y=flicker_phase, z=intensity, w=unused
}

impl Material2d for TorchAuraMaterial {
    fn fragment_shader() -> ShaderRef {
        "shaders/torch_aura.wesl".into()
    }

    fn alpha_mode(&self) -> AlphaMode2d {
        AlphaMode2d::Blend
    }
}

#[derive(Asset, TypePath, AsBindGroup, Debug, Clone)]
pub struct VignetteMaterial {
    #[uniform(0)]
    pub params: Vec4, // x=time, y=low_hp_intensity, z=cinder_heat, w=base_darkness
}

impl Material2d for VignetteMaterial {
    fn fragment_shader() -> ShaderRef {
        "shaders/vignette.wesl".into()
    }

    fn alpha_mode(&self) -> AlphaMode2d {
        AlphaMode2d::Blend
    }
}

#[derive(Component)]
pub struct AtmosphericVignette {
    pub material_handle: Handle<VignetteMaterial>,
}

// ---------------------------------------------------------------------------
// Pre-allocated Pool Components & Resources
// ---------------------------------------------------------------------------

#[derive(Component)]
pub struct PooledParticle {
    pub active: bool,
    pub velocity: Vec2,
    pub drag: f32,
    pub gravity: f32,
    pub age: f32,
    pub lifetime: f32,
    pub start_scale: f32,
    pub end_scale: f32,
    pub base_color: LinearRgba,
    pub seek_player: bool,
}

#[derive(Component)]
pub struct PooledSlash {
    pub active: bool,
    pub row: usize,
    pub age: f32,
    pub duration: f32,
    pub base_color: LinearRgba,
}

#[derive(Component)]
pub struct PooledEffect {
    pub active: bool,
    pub row: usize,
    pub age: f32,
    pub duration: f32,
    pub base_color: LinearRgba,
    pub start_scale: f32,
    pub end_scale: f32,
}

#[derive(Component)]
pub struct PooledAfterimage {
    pub active: bool,
    pub age: f32,
    pub duration: f32,
    pub tint: LinearRgba,
}

#[derive(Component)]
pub struct ActiveShockwave {
    pub age: f32,
    pub duration: f32,
    pub max_radius: f32,
    pub material_handle: Handle<ShockwaveMaterial>,
}

#[derive(Resource, Default)]
pub struct VfxPools {
    pub particles: Vec<Entity>,
    pub particle_cursor: usize,
    pub slashes: Vec<Entity>,
    pub slash_cursor: usize,
    pub effects: Vec<Entity>,
    pub effect_cursor: usize,
    pub afterimages: Vec<Entity>,
    pub afterimage_cursor: usize,
    pub quad_mesh: Handle<Mesh>,
    pub ash_timer: f32,
}

pub struct GameVfxPlugin;

impl Plugin for GameVfxPlugin {
    fn build(&self, app: &mut App) {
        app.add_plugins((
            Material2dPlugin::<ShockwaveMaterial>::default(),
            Material2dPlugin::<TorchAuraMaterial>::default(),
            Material2dPlugin::<VignetteMaterial>::default(),
        ))
        .init_resource::<VfxPools>()
        .add_systems(PostStartup, init_vfx_pools_system)
        .add_systems(
            Update,
            (
                dispatch_vfx_messages_system,
                update_pooled_particles_system,
                update_pooled_slashes_system,
                update_pooled_effects_system,
                update_pooled_afterimages_system,
                update_shader_shockwaves_system,
                update_vignette_overlay_system,
                spawn_ambient_cathedral_ash_system,
                emit_world_prop_ambient_vfx_system.run_if(in_state(GameState::Playing)),
            ),
        );
    }
}

fn init_vfx_pools_system(
    mut commands: Commands,
    assets: Res<GameAssets>,
    mut meshes: ResMut<Assets<Mesh>>,
    mut vignette_mats: ResMut<Assets<VignetteMaterial>>,
    mut pools: ResMut<VfxPools>,
) {
    pools.quad_mesh = meshes.add(Rectangle::new(1.0, 1.0));

    // Full-view atmospheric cathedral vignette quad (follows camera at Z = 90)
    let vig_mat = vignette_mats.add(VignetteMaterial {
        params: Vec4::new(0.0, 0.0, 0.0, 0.62),
    });
    commands.spawn((
        Mesh2d(pools.quad_mesh.clone()),
        MeshMaterial2d(vig_mat.clone()),
        Transform::from_xyz(0.0, 0.0, 90.0).with_scale(Vec3::new(1600.0, 1000.0, 1.0)),
        AtmosphericVignette {
            material_handle: vig_mat,
        },
    ));

    // Pre-allocate particles
    pools.particles.reserve(PARTICLE_POOL_SIZE);
    for _ in 0..PARTICLE_POOL_SIZE {
        let e = commands
            .spawn((
                Sprite::from_atlas_image(
                    assets.particles_image.clone(),
                    TextureAtlas {
                        layout: assets.particles_layout.clone(),
                        index: 0,
                    },
                ),
                Transform::from_xyz(-9999.0, -9999.0, Z_PARTICLE),
                Visibility::Hidden,
                PooledParticle {
                    active: false,
                    velocity: Vec2::ZERO,
                    drag: 3.0,
                    gravity: 0.0,
                    age: 0.0,
                    lifetime: 0.5,
                    start_scale: 1.0,
                    end_scale: 0.2,
                    base_color: LinearRgba::WHITE,
                    seek_player: false,
                },
            ))
            .id();
        pools.particles.push(e);
    }

    // Pre-allocate slash smears
    pools.slashes.reserve(SLASH_POOL_SIZE);
    for _ in 0..SLASH_POOL_SIZE {
        let e = commands
            .spawn((
                Sprite::from_atlas_image(
                    assets.slash_image.clone(),
                    TextureAtlas {
                        layout: assets.slash_layout.clone(),
                        index: 0,
                    },
                ),
                Transform::from_xyz(-9999.0, -9999.0, Z_SLASH_VFX),
                Visibility::Hidden,
                PooledSlash {
                    active: false,
                    row: 0,
                    age: 0.0,
                    duration: 0.22,
                    base_color: LinearRgba::WHITE,
                },
            ))
            .id();
        pools.slashes.push(e);
    }

    // Pre-allocate burst effects
    pools.effects.reserve(EFFECT_POOL_SIZE);
    for _ in 0..EFFECT_POOL_SIZE {
        let e = commands
            .spawn((
                Sprite::from_atlas_image(
                    assets.effects_image.clone(),
                    TextureAtlas {
                        layout: assets.effects_layout.clone(),
                        index: 0,
                    },
                ),
                Transform::from_xyz(-9999.0, -9999.0, Z_PARTICLE + 2.0),
                Visibility::Hidden,
                PooledEffect {
                    active: false,
                    row: 0,
                    age: 0.0,
                    duration: 0.35,
                    base_color: LinearRgba::WHITE,
                    start_scale: 1.0,
                    end_scale: 1.4,
                },
            ))
            .id();
        pools.effects.push(e);
    }

    // Pre-allocate ghost afterimages
    pools.afterimages.reserve(AFTERIMAGE_POOL_SIZE);
    for _ in 0..AFTERIMAGE_POOL_SIZE {
        let e = commands
            .spawn((
                Sprite::from_atlas_image(
                    assets.player_image.clone(),
                    TextureAtlas {
                        layout: assets.player_layout.clone(),
                        index: 16,
                    },
                ),
                Transform::from_xyz(-9999.0, -9999.0, Z_ACTOR_BASE - 1.0),
                Visibility::Hidden,
                PooledAfterimage {
                    active: false,
                    age: 0.0,
                    duration: 0.24,
                    tint: LinearRgba::new(0.65, 0.72, 1.0, 0.45),
                },
            ))
            .id();
        pools.afterimages.push(e);
    }
}

#[derive(Component)]
pub struct VaelorBrazierAura;

/// Helper for spawning a custom shader TorchAura entity (used by world & boss braziers).
pub fn spawn_torch_aura(
    commands: &mut Commands,
    quad_mesh: Handle<Mesh>,
    aura_mats: &mut Assets<TorchAuraMaterial>,
    pos: Vec2,
    radius: f32,
    color: LinearRgba,
    intensity: f32,
    phase: f32,
) -> Entity {
    let mat = aura_mats.add(TorchAuraMaterial {
        color,
        params: Vec4::new(0.0, phase, intensity, 0.0),
    });
    commands
        .spawn((
            Mesh2d(quad_mesh),
            MeshMaterial2d(mat),
            Transform::from_xyz(pos.x, pos.y, Z_LIGHT_GLOW)
                .with_scale(Vec3::new(radius * 2.0, radius * 2.0, 1.0)),
            TorchLight {
                base_scale: radius * 2.0,
                base_alpha: color.alpha,
                flicker_phase: phase,
                flicker_speed: 6.5,
            },
            WorldEntity,
        ))
        .id()
}

impl VfxPools {
    pub fn next_particle(&mut self) -> Option<Entity> {
        next_slot(&self.particles, &mut self.particle_cursor)
    }

    pub fn next_slash(&mut self) -> Option<Entity> {
        next_slot(&self.slashes, &mut self.slash_cursor)
    }

    pub fn next_effect(&mut self) -> Option<Entity> {
        next_slot(&self.effects, &mut self.effect_cursor)
    }

    pub fn next_afterimage(&mut self) -> Option<Entity> {
        next_slot(&self.afterimages, &mut self.afterimage_cursor)
    }
}

fn next_slot(entities: &[Entity], cursor: &mut usize) -> Option<Entity> {
    if entities.is_empty() {
        return None;
    }
    let e = entities[*cursor % entities.len()];
    *cursor = (*cursor + 1) % entities.len();
    Some(e)
}

#[allow(clippy::too_many_arguments)]
fn dispatch_vfx_messages_system(
    mut commands: Commands,
    mut reader: MessageReader<SpawnVfxMessage>,
    mut pools: ResMut<VfxPools>,
    assets: Res<GameAssets>,
    mut shockwave_mats: ResMut<Assets<ShockwaveMaterial>>,
    mut particle_q: Query<(&mut PooledParticle, &mut Sprite, &mut Transform, &mut Visibility), (Without<PooledSlash>, Without<PooledEffect>, Without<PooledAfterimage>)>,
    mut slash_q: Query<(&mut PooledSlash, &mut Sprite, &mut Transform, &mut Visibility), (Without<PooledParticle>, Without<PooledEffect>, Without<PooledAfterimage>)>,
    mut effect_q: Query<(&mut PooledEffect, &mut Sprite, &mut Transform, &mut Visibility), (Without<PooledParticle>, Without<PooledSlash>, Without<PooledAfterimage>)>,
    mut afterimage_q: Query<(&mut PooledAfterimage, &mut Sprite, &mut Transform, &mut Visibility), (Without<PooledParticle>, Without<PooledSlash>, Without<PooledEffect>)>,
) {
    let mut rng = rand::rng();

    for msg in reader.read() {
        let dir = msg.direction.normalize_or_zero();
        let angle = dir.y.atan2(dir.x);

        match msg.kind {
            VfxKind::SlashLight | VfxKind::SlashHeavy | VfxKind::SlashCrimson | VfxKind::SlashFire => {
                let (row, dur, col) = match msg.kind {
                    VfxKind::SlashLight => (0, 0.20, LinearRgba::new(1.35, 1.45, 1.75, 0.95)),
                    VfxKind::SlashHeavy => (1, 0.26, LinearRgba::new(2.0, 1.75, 1.0, 1.0)),
                    VfxKind::SlashCrimson => (2, 0.28, LinearRgba::new(2.2, 0.45, 0.45, 0.95)),
                    VfxKind::SlashFire => (3, 0.28, LinearRgba::new(2.8, 1.25, 0.32, 1.0)),
                    _ => unreachable!(),
                };
                if let Some(e) = pools.next_slash() {
                    if let Ok((mut s, mut sprite, mut tf, mut vis)) = slash_q.get_mut(e) {
                        s.active = true;
                        s.row = row;
                        s.age = 0.0;
                        s.duration = dur;
                        s.base_color = col;
                        tf.translation = Vec3::new(msg.position.x, msg.position.y, Z_SLASH_VFX);
                        tf.rotation = Quat::from_rotation_z(angle);
                        tf.scale = Vec3::splat(msg.scale);
                        sprite.color = Color::LinearRgba(col);
                        if let Some(atlas) = sprite.texture_atlas.as_mut() {
                            atlas.index = row * 6;
                        }
                        *vis = Visibility::Visible;
                    }
                }
            }

            VfxKind::ParryStarburst => {
                // Burst effect sprite + custom WGSL golden shockwave ring + radial golden sparks!
                if let Some(e) = pools.next_effect() {
                    if let Ok((mut ef, mut sprite, mut tf, mut vis)) = effect_q.get_mut(e) {
                        ef.active = true;
                        ef.row = 0;
                        ef.age = 0.0;
                        ef.duration = 0.34;
                        ef.base_color = LinearRgba::new(3.2, 2.5, 0.95, 1.0);
                        ef.start_scale = 0.9 * msg.scale;
                        ef.end_scale = 1.65 * msg.scale;
                        tf.translation = Vec3::new(msg.position.x, msg.position.y, Z_SHOCKWAVE + 1.0);
                        tf.rotation = Quat::IDENTITY;
                        tf.scale = Vec3::splat(ef.start_scale);
                        sprite.color = Color::LinearRgba(ef.base_color);
                        *vis = Visibility::Visible;
                    }
                }
                spawn_shader_shockwave(
                    &mut commands,
                    pools.quad_mesh.clone(),
                    &mut shockwave_mats,
                    msg.position,
                    92.0 * msg.scale,
                    0.34,
                    LinearRgba::new(1.0, 0.82, 0.34, 0.95),
                    2.6,
                );
                emit_particle_burst(
                    &mut pools,
                    &mut particle_q,
                    &mut rng,
                    msg.position,
                    Vec2::ZERO,
                    18,
                    12..16,
                    95.0..230.0,
                    0.25..0.55,
                    0.7..1.35,
                    LinearRgba::new(2.8, 2.2, 0.9, 1.0),
                    4.0,
                    0.0,
                    false,
                );
            }

            VfxKind::ShockwaveRing => {
                let is_fire = msg.scale >= 1.5;
                let col = if is_fire {
                    LinearRgba::new(1.0, 0.45, 0.14, 0.92)
                } else {
                    LinearRgba::new(0.88, 0.72, 0.44, 0.85)
                };
                spawn_shader_shockwave(
                    &mut commands,
                    pools.quad_mesh.clone(),
                    &mut shockwave_mats,
                    msg.position,
                    88.0 * msg.scale,
                    0.42,
                    col,
                    if is_fire { 2.4 } else { 1.8 },
                );
                if let Some(e) = pools.next_effect() {
                    if let Ok((mut ef, mut sprite, mut tf, mut vis)) = effect_q.get_mut(e) {
                        ef.active = true;
                        ef.row = 1;
                        ef.age = 0.0;
                        ef.duration = 0.38;
                        ef.base_color = LinearRgba::new(col.red * 1.8, col.green * 1.8, col.blue * 1.8, 0.85);
                        ef.start_scale = 0.75 * msg.scale;
                        ef.end_scale = 1.8 * msg.scale;
                        tf.translation = Vec3::new(msg.position.x, msg.position.y, Z_DECAL + 1.0);
                        tf.rotation = Quat::IDENTITY;
                        tf.scale = Vec3::splat(ef.start_scale);
                        sprite.color = Color::LinearRgba(ef.base_color);
                        *vis = Visibility::Visible;
                    }
                }
            }

            VfxKind::FirePillar => {
                if let Some(e) = pools.next_effect() {
                    if let Ok((mut ef, mut sprite, mut tf, mut vis)) = effect_q.get_mut(e) {
                        ef.active = true;
                        ef.row = 2;
                        ef.age = 0.0;
                        ef.duration = 0.48;
                        ef.base_color = LinearRgba::new(3.0, 1.35, 0.32, 1.0);
                        ef.start_scale = 0.95 * msg.scale;
                        ef.end_scale = 1.45 * msg.scale;
                        tf.translation = Vec3::new(msg.position.x, msg.position.y + 12.0, Z_PARTICLE + 2.0);
                        tf.rotation = Quat::IDENTITY;
                        tf.scale = Vec3::splat(ef.start_scale);
                        sprite.color = Color::LinearRgba(ef.base_color);
                        *vis = Visibility::Visible;
                    }
                }
                emit_particle_burst(
                    &mut pools,
                    &mut particle_q,
                    &mut rng,
                    msg.position,
                    Vec2::Y * 45.0,
                    12,
                    0..4,
                    40.0..120.0,
                    0.35..0.75,
                    0.6..1.2,
                    LinearRgba::new(3.0, 1.3, 0.28, 1.0),
                    2.5,
                    35.0,
                    false,
                );
            }

            VfxKind::DarkBurst => {
                if msg.scale >= 0.5 {
                    if let Some(e) = pools.next_effect() {
                        if let Ok((mut ef, mut sprite, mut tf, mut vis)) = effect_q.get_mut(e) {
                            ef.active = true;
                            ef.row = 3;
                            ef.age = 0.0;
                            ef.duration = 0.36;
                            ef.base_color = LinearRgba::new(1.8, 0.65, 2.8, 0.95);
                            ef.start_scale = 0.7 * msg.scale;
                            ef.end_scale = 1.4 * msg.scale;
                            tf.translation = Vec3::new(msg.position.x, msg.position.y, Z_PARTICLE + 1.0);
                            tf.rotation = Quat::IDENTITY;
                            tf.scale = Vec3::splat(ef.start_scale);
                            sprite.color = Color::LinearRgba(ef.base_color);
                            *vis = Visibility::Visible;
                        }
                    }
                }
                let cnt = if msg.count > 0 { msg.count as usize } else { 8 };
                emit_particle_burst(
                    &mut pools,
                    &mut particle_q,
                    &mut rng,
                    msg.position,
                    Vec2::ZERO,
                    cnt,
                    28..32,
                    35.0..110.0,
                    0.25..0.55,
                    0.45..0.9,
                    LinearRgba::new(1.9, 0.65, 2.8, 0.95),
                    3.5,
                    0.0,
                    false,
                );
            }

            VfxKind::BloodBurst => {
                let cnt = if msg.count > 0 { msg.count as usize } else { 8 };
                emit_particle_burst(
                    &mut pools,
                    &mut particle_q,
                    &mut rng,
                    msg.position,
                    dir * 65.0,
                    cnt,
                    8..12,
                    50.0..160.0,
                    0.22..0.48,
                    0.6..1.15,
                    LinearRgba::new(1.15, 0.14, 0.18, 0.95),
                    5.5,
                    -90.0,
                    false,
                );
            }

            VfxKind::SteelSparks => {
                let cnt = if msg.count > 0 { msg.count as usize } else { 10 };
                emit_particle_burst(
                    &mut pools,
                    &mut particle_q,
                    &mut rng,
                    msg.position,
                    dir * 50.0,
                    cnt,
                    12..16,
                    80.0..210.0,
                    0.16..0.38,
                    0.55..1.05,
                    LinearRgba::new(2.8, 2.1, 0.95, 1.0),
                    5.0,
                    -60.0,
                    false,
                );
            }

            VfxKind::EstusHeal => {
                let cnt = if msg.count > 0 { msg.count as usize } else { 16 };
                emit_particle_burst(
                    &mut pools,
                    &mut particle_q,
                    &mut rng,
                    msg.position,
                    Vec2::Y * 40.0,
                    cnt,
                    24..28,
                    25.0..85.0,
                    0.45..0.95,
                    0.6..1.15,
                    LinearRgba::new(2.8, 1.9, 0.45, 1.0),
                    2.2,
                    55.0,
                    false,
                );
            }

            VfxKind::SoulMotes => {
                let cnt = if msg.count > 0 { msg.count as usize } else { 8 };
                emit_particle_burst(
                    &mut pools,
                    &mut particle_q,
                    &mut rng,
                    msg.position,
                    Vec2::Y * 30.0,
                    cnt,
                    20..24,
                    45.0..130.0,
                    0.85..1.35,
                    0.65..1.1,
                    LinearRgba::new(2.4, 2.25, 1.65, 1.0),
                    2.8,
                    0.0,
                    true,
                );
            }

            VfxKind::FootstepDust => {
                let cnt = if msg.count > 0 { msg.count as usize } else { 3 };
                emit_particle_burst(
                    &mut pools,
                    &mut particle_q,
                    &mut rng,
                    msg.position,
                    -dir * 20.0,
                    cnt,
                    16..20,
                    14.0..42.0,
                    0.22..0.42,
                    0.45..0.85,
                    LinearRgba::new(0.62, 0.60, 0.66, 0.55),
                    5.0,
                    12.0,
                    false,
                );
            }

            VfxKind::EmberBurst => {
                let cnt = if msg.count > 0 { msg.count as usize } else { 10 };
                emit_particle_burst(
                    &mut pools,
                    &mut particle_q,
                    &mut rng,
                    msg.position,
                    Vec2::Y * 32.0,
                    cnt,
                    0..4,
                    30.0..115.0,
                    0.40..0.95,
                    0.5..1.1,
                    LinearRgba::new(2.9, 1.15, 0.22, 1.0),
                    2.2,
                    42.0,
                    false,
                );
            }

            VfxKind::RollAfterimage => {
                if let Some(e) = pools.next_afterimage() {
                    if let Ok((mut ai, mut sprite, mut tf, mut vis)) = afterimage_q.get_mut(e) {
                        let is_boss_fire = msg.scale > 1.2;
                        ai.active = true;
                        ai.age = 0.0;
                        ai.duration = if is_boss_fire { 0.30 } else { 0.22 };
                        ai.tint = if is_boss_fire {
                            LinearRgba::new(2.6, 0.9, 0.25, 0.65)
                        } else {
                            LinearRgba::new(0.62, 0.72, 1.05, 0.48)
                        };
                        if is_boss_fire {
                            sprite.image = assets.vaelor_image.clone();
                            sprite.texture_atlas = Some(TextureAtlas {
                                layout: assets.vaelor_layout.clone(),
                                index: 6 * 8 + 3,
                            });
                        } else {
                            sprite.image = assets.player_image.clone();
                            sprite.texture_atlas = Some(TextureAtlas {
                                layout: assets.player_layout.clone(),
                                index: 2 * 8 + 2,
                            });
                        }
                        sprite.flip_x = dir.x < -0.05;
                        sprite.color = Color::LinearRgba(ai.tint);
                        tf.translation = Vec3::new(msg.position.x, msg.position.y, y_sort_z(msg.position.y) - 0.15);
                        tf.scale = Vec3::splat(if is_boss_fire { 1.0 } else { msg.scale });
                        *vis = Visibility::Visible;
                    }
                }
            }
        }
    }
}

#[allow(clippy::too_many_arguments)]
fn emit_particle_burst(
    pools: &mut VfxPools,
    particle_q: &mut Query<(&mut PooledParticle, &mut Sprite, &mut Transform, &mut Visibility), (Without<PooledSlash>, Without<PooledEffect>, Without<PooledAfterimage>)>,
    rng: &mut impl Rng,
    pos: Vec2,
    bias_vel: Vec2,
    count: usize,
    atlas_range: std::ops::Range<usize>,
    speed_range: std::ops::Range<f32>,
    life_range: std::ops::Range<f32>,
    scale_range: std::ops::Range<f32>,
    color: LinearRgba,
    drag: f32,
    gravity: f32,
    seek_player: bool,
) {
    for _ in 0..count {
        let Some(e) = pools.next_particle() else {
            break;
        };
        if let Ok((mut p, mut sprite, mut tf, mut vis)) = particle_q.get_mut(e) {
            let ang = rng.random_range(0.0..std::f32::consts::TAU);
            let spd = rng.random_range(speed_range.clone());
            p.active = true;
            p.velocity = Vec2::from_angle(ang) * spd + bias_vel;
            p.drag = drag;
            p.gravity = gravity;
            p.age = 0.0;
            p.lifetime = rng.random_range(life_range.clone());
            p.start_scale = rng.random_range(scale_range.clone());
            p.end_scale = p.start_scale * 0.25;
            p.base_color = color;
            p.seek_player = seek_player;

            tf.translation = Vec3::new(
                pos.x + rng.random_range(-6.0..6.0),
                pos.y + rng.random_range(-6.0..6.0),
                Z_PARTICLE,
            );
            tf.scale = Vec3::splat(p.start_scale);
            sprite.color = Color::LinearRgba(color);
            if let Some(atlas) = sprite.texture_atlas.as_mut() {
                atlas.index = rng.random_range(atlas_range.clone());
            }
            *vis = Visibility::Visible;
        }
    }
}

#[allow(clippy::too_many_arguments)]
fn spawn_shader_shockwave(
    commands: &mut Commands,
    quad_mesh: Handle<Mesh>,
    mats: &mut Assets<ShockwaveMaterial>,
    pos: Vec2,
    max_radius: f32,
    duration: f32,
    color: LinearRgba,
    glow_boost: f32,
) {
    let mat = mats.add(ShockwaveMaterial {
        color,
        params: Vec4::new(0.0, 0.14, glow_boost, 0.0),
    });
    commands.spawn((
        Mesh2d(quad_mesh),
        MeshMaterial2d(mat.clone()),
        Transform::from_xyz(pos.x, pos.y, Z_SHOCKWAVE)
            .with_scale(Vec3::new(max_radius * 2.0, max_radius * 2.0, 1.0)),
        ActiveShockwave {
            age: 0.0,
            duration,
            max_radius,
            material_handle: mat,
        },
        WorldEntity,
    ));
}

fn update_pooled_particles_system(
    time: Res<Time>,
    player_q: Query<&Transform, (With<Player>, Without<PooledParticle>)>,
    mut perf: ResMut<PerfOverlayState>,
    mut query: Query<(&mut PooledParticle, &mut Transform, &mut Sprite, &mut Visibility)>,
) {
    let dt = time.delta_secs().min(0.05);
    let player_pos = player_q.single().ok().map(|t| t.translation.truncate());
    let mut active_count = 0usize;

    for (mut p, mut tf, mut sprite, mut vis) in &mut query {
        if !p.active {
            continue;
        }
        p.age += dt;
        if p.age >= p.lifetime {
            p.active = false;
            *vis = Visibility::Hidden;
            continue;
        }
        active_count += 1;

        if p.seek_player {
            if let Some(target) = player_pos {
                let to_player = target - tf.translation.truncate();
                let dist = to_player.length();
                if dist < 14.0 {
                    p.active = false;
                    *vis = Visibility::Hidden;
                    continue;
                }
                let accel = to_player.normalize_or_zero() * (420.0 + p.age * 520.0);
                p.velocity += accel * dt;
                p.velocity = p.velocity.clamp_length_max(360.0);
            }
        } else {
            let damp = (-p.drag * dt).exp();
            p.velocity *= damp;
            p.velocity.y += p.gravity * dt;
        }

        tf.translation.x += p.velocity.x * dt;
        tf.translation.y += p.velocity.y * dt;

        let t = (p.age / p.lifetime).clamp(0.0, 1.0);
        let scale = p.start_scale + (p.end_scale - p.start_scale) * t;
        tf.scale = Vec3::splat(scale);

        let alpha = p.base_color.alpha * (1.0 - t * t);
        sprite.color = Color::LinearRgba(LinearRgba::new(
            p.base_color.red,
            p.base_color.green,
            p.base_color.blue,
            alpha,
        ));
    }
    perf.active_particles = active_count;
}

fn update_pooled_slashes_system(
    time: Res<Time>,
    mut query: Query<(&mut PooledSlash, &mut Sprite, &mut Visibility)>,
) {
    let dt = time.delta_secs().min(0.05);
    for (mut s, mut sprite, mut vis) in &mut query {
        if !s.active {
            continue;
        }
        s.age += dt;
        if s.age >= s.duration {
            s.active = false;
            *vis = Visibility::Hidden;
            continue;
        }
        let t = (s.age / s.duration).clamp(0.0, 0.999);
        let frame = (t * 6.0) as usize;
        if let Some(atlas) = sprite.texture_atlas.as_mut() {
            atlas.index = s.row * 6 + frame;
        }
        let alpha = s.base_color.alpha * (1.0 - t * 0.45);
        sprite.color = Color::LinearRgba(LinearRgba::new(
            s.base_color.red,
            s.base_color.green,
            s.base_color.blue,
            alpha,
        ));
    }
}

fn update_pooled_effects_system(
    time: Res<Time>,
    mut query: Query<(&mut PooledEffect, &mut Transform, &mut Sprite, &mut Visibility)>,
) {
    let dt = time.delta_secs().min(0.05);
    for (mut ef, mut tf, mut sprite, mut vis) in &mut query {
        if !ef.active {
            continue;
        }
        ef.age += dt;
        if ef.age >= ef.duration {
            ef.active = false;
            *vis = Visibility::Hidden;
            continue;
        }
        let t = (ef.age / ef.duration).clamp(0.0, 0.999);
        let frame = (t * 6.0) as usize;
        if let Some(atlas) = sprite.texture_atlas.as_mut() {
            atlas.index = ef.row * 6 + frame;
        }
        let scale = ef.start_scale + (ef.end_scale - ef.start_scale) * t;
        tf.scale = Vec3::splat(scale);
        let alpha = ef.base_color.alpha * (1.0 - t * 0.55);
        sprite.color = Color::LinearRgba(LinearRgba::new(
            ef.base_color.red,
            ef.base_color.green,
            ef.base_color.blue,
            alpha,
        ));
    }
}

fn update_pooled_afterimages_system(
    time: Res<Time>,
    mut query: Query<(&mut PooledAfterimage, &mut Sprite, &mut Visibility)>,
) {
    let dt = time.delta_secs().min(0.05);
    for (mut ai, mut sprite, mut vis) in &mut query {
        if !ai.active {
            continue;
        }
        ai.age += dt;
        if ai.age >= ai.duration {
            ai.active = false;
            *vis = Visibility::Hidden;
            continue;
        }
        let t = (ai.age / ai.duration).clamp(0.0, 1.0);
        sprite.color = Color::LinearRgba(LinearRgba::new(
            ai.tint.red,
            ai.tint.green,
            ai.tint.blue,
            ai.tint.alpha * (1.0 - t),
        ));
    }
}

fn update_shader_shockwaves_system(
    mut commands: Commands,
    time: Res<Time>,
    mut mats: ResMut<Assets<ShockwaveMaterial>>,
    mut query: Query<(Entity, &mut ActiveShockwave)>,
) {
    let dt = time.delta_secs().min(0.05);
    let elapsed = time.elapsed_secs();
    for (entity, mut sw) in &mut query {
        sw.age += dt;
        if sw.age >= sw.duration {
            commands.entity(entity).despawn();
            continue;
        }
        let progress = (sw.age / sw.duration).clamp(0.0, 1.0);
        if let Some(mut mat) = mats.get_mut(&sw.material_handle) {
            mat.params.x = progress;
            mat.params.w = elapsed;
        }
    }
}

fn update_vignette_overlay_system(
    time: Res<Time>,
    active_boss: Res<ActiveBossHud>,
    cam_q: Query<(&Transform, &Projection), (With<MainCamera>, Without<AtmosphericVignette>)>,
    player_q: Query<&Health, With<Player>>,
    mut vig_mats: ResMut<Assets<VignetteMaterial>>,
    mut vig_q: Query<(&mut Transform, &AtmosphericVignette)>,
) {
    let Ok((cam_tf, projection)) = cam_q.single() else {
        return;
    };
    let Ok((mut vtf, vig)) = vig_q.single_mut() else {
        return;
    };
    vtf.translation.x = cam_tf.translation.x;
    vtf.translation.y = cam_tf.translation.y;

    // Fit vignette quad exactly to the active orthographic camera viewport so corners reach UV 1.0!
    if let Projection::Orthographic(ortho) = projection {
        let size = ortho.area.size();
        if size.x > 1.0 && size.y > 1.0 {
            vtf.scale = Vec3::new(size.x + 8.0, size.y + 8.0, 1.0);
        }
    }

    let low_hp = player_q
        .single()
        .ok()
        .map(|hp| {
            let ratio = hp.ratio();
            if ratio < 0.30 {
                ((0.30 - ratio) / 0.30).clamp(0.0, 1.0)
            } else {
                0.0
            }
        })
        .unwrap_or(0.0);

    let cinder_heat = if active_boss.boss == Some(ActiveBoss::Vaelor) && active_boss.phase >= 2 {
        1.0
    } else {
        0.0
    };

    if let Some(mut mat) = vig_mats.get_mut(&vig.material_handle) {
        mat.params.x = time.elapsed_secs();
        mat.params.y = low_hp;
        mat.params.z = cinder_heat;
        mat.params.w = 0.58;
    }
}

fn spawn_ambient_cathedral_ash_system(
    time: Res<Time>,
    state: Res<State<GameState>>,
    cam_q: Query<&Transform, (With<MainCamera>, Without<PooledParticle>)>,
    mut pools: ResMut<VfxPools>,
    mut particle_q: Query<(&mut PooledParticle, &mut Sprite, &mut Transform, &mut Visibility)>,
) {
    if matches!(state.get(), GameState::Title) {
        return;
    }
    let dt = time.delta_secs().min(0.05);
    pools.ash_timer += dt;
    if pools.ash_timer < 0.085 {
        return;
    }
    pools.ash_timer = 0.0;

    let Ok(cam_tf) = cam_q.single() else {
        return;
    };
    let Some(e) = pools.next_particle() else {
        return;
    };
    let mut rng = rand::rng();
    if let Ok((mut p, mut sprite, mut tf, mut vis)) = particle_q.get_mut(e) {
        if p.active && p.seek_player {
            return; // Never steal an active soul mote!
        }
        let is_ember = rng.random_bool(0.22);
        p.active = true;
        p.velocity = Vec2::new(rng.random_range(-24.0..-8.0), rng.random_range(-16.0..8.0));
        p.drag = 0.15;
        p.gravity = if is_ember { 6.0 } else { -4.0 };
        p.age = 0.0;
        p.lifetime = rng.random_range(2.2..4.0);
        p.start_scale = rng.random_range(0.35..0.75);
        p.end_scale = p.start_scale * 0.5;
        p.seek_player = false;
        p.base_color = if is_ember {
            LinearRgba::new(2.2, 0.9, 0.25, 0.72)
        } else {
            LinearRgba::new(0.75, 0.76, 0.84, 0.36)
        };

        let center = cam_tf.translation.truncate();
        tf.translation = Vec3::new(
            center.x + rng.random_range(-340.0..340.0),
            center.y + rng.random_range(-210.0..210.0),
            Z_PARTICLE - 1.0,
        );
        tf.scale = Vec3::splat(p.start_scale);
        sprite.color = Color::LinearRgba(p.base_color);
        if let Some(atlas) = sprite.texture_atlas.as_mut() {
            atlas.index = if is_ember {
                rng.random_range(0..4)
            } else {
                rng.random_range(16..20)
            };
        }
        *vis = Visibility::Visible;
    }
}

/// Continuously emits rising embers from nearby lit bonfires/braziers, pale mist from fog gates,
/// and pulsing soul wisps from dropped bloodstains.
fn emit_world_prop_ambient_vfx_system(
    time: Res<Time>,
    mut timer: Local<f32>,
    cam_q: Query<&Transform, With<MainCamera>>,
    bonfires_q: Query<(&Transform, &Bonfire)>,
    braziers_q: Query<(&Transform, &BossArenaBrazier)>,
    fog_q: Query<(&Transform, &FogGate)>,
    blood_q: Query<&Transform, With<BloodstainEntity>>,
    mut vfx_writer: MessageWriter<SpawnVfxMessage>,
) {
    *timer += time.delta_secs();
    if *timer < 0.28 {
        return;
    }
    *timer = 0.0;

    let Ok(cam_tf) = cam_q.single() else {
        return;
    };
    let cam_pos = cam_tf.translation.truncate();
    let cull_r2 = 420.0 * 420.0;

    for (tf, bf) in &bonfires_q {
        if !bf.lit {
            continue;
        }
        let p = tf.translation.truncate();
        if p.distance_squared(cam_pos) <= cull_r2 {
            vfx_writer.write(SpawnVfxMessage {
                kind: VfxKind::EmberBurst,
                position: p + Vec2::Y * 6.0,
                direction: Vec2::Y,
                scale: 0.65,
                count: 2,
            });
        }
    }

    for (tf, br) in &braziers_q {
        if !br.lit {
            continue;
        }
        let p = tf.translation.truncate();
        if p.distance_squared(cam_pos) <= cull_r2 {
            vfx_writer.write(SpawnVfxMessage {
                kind: VfxKind::EmberBurst,
                position: p + Vec2::Y * 8.0,
                direction: Vec2::Y,
                scale: 0.6,
                count: 1,
            });
        }
    }

    for (tf, fg) in &fog_q {
        if !fg.active {
            continue;
        }
        let p = tf.translation.truncate();
        if p.distance_squared(cam_pos) <= cull_r2 {
            vfx_writer.write(SpawnVfxMessage {
                kind: VfxKind::FootstepDust,
                position: p,
                direction: Vec2::Y,
                scale: 1.0,
                count: 2,
            });
        }
    }

    for tf in &blood_q {
        let p = tf.translation.truncate();
        if p.distance_squared(cam_pos) <= cull_r2 {
            vfx_writer.write(SpawnVfxMessage {
                kind: VfxKind::EstusHeal,
                position: p + Vec2::Y * 6.0,
                direction: Vec2::Y,
                scale: 0.7,
                count: 2,
            });
        }
    }
}
