//! 2D HDR + Bloom Dark Fantasy Camera with lock-on midpoint framing and directional trauma shake.

use bevy::camera::Hdr;
use bevy::post_process::bloom::Bloom;
use bevy::prelude::*;
use crate::shared::*;

#[derive(Component)]
pub struct MainCamera {
    pub base_pos: Vec2,
    pub target_scale: f32,
    pub current_scale: f32,
    pub shake_time: f32,
}

impl Default for MainCamera {
    fn default() -> Self {
        Self {
            base_pos: Vec2::ZERO,
            target_scale: 0.46,
            current_scale: 0.46,
            shake_time: 0.0,
        }
    }
}

pub struct GameCameraPlugin;

impl Plugin for GameCameraPlugin {
    fn build(&self, app: &mut App) {
        app.init_resource::<CameraTrauma>()
            .add_systems(Startup, spawn_main_camera_system)
            .add_systems(
                Update,
                (ingest_camera_shake_system, update_camera_follow_system).chain(),
            );
    }
}

fn spawn_main_camera_system(mut commands: Commands) {
    let mut bloom = Bloom::NATURAL;
    bloom.intensity = 0.24;
    bloom.low_frequency_boost = 0.45;
    bloom.high_pass_frequency = 0.85;

    commands.spawn((
        Camera2d,
        Hdr,
        bloom,
        Camera {
            clear_color: ClearColorConfig::Custom(Color::srgb(0.035, 0.031, 0.052)),
            ..default()
        },
        Projection::Orthographic(OrthographicProjection {
            scale: 0.46,
            ..OrthographicProjection::default_2d()
        }),
        Transform::from_xyz(14.0 * TILE_SIZE, 14.0 * TILE_SIZE, 999.0),
        MainCamera {
            base_pos: Vec2::new(14.0 * TILE_SIZE, 14.0 * TILE_SIZE),
            ..default()
        },
    ));
}

fn ingest_camera_shake_system(
    mut reader: MessageReader<CameraShakeMessage>,
    mut trauma: ResMut<CameraTrauma>,
) {
    for msg in reader.read() {
        trauma.trauma = (trauma.trauma + msg.trauma).min(1.0);
        if msg.direction.length_squared() > 0.01 {
            trauma.bias_dir = msg.direction.normalize();
        }
    }
}

fn update_camera_follow_system(
    time: Res<Time>,
    tuning: Res<TuningConfig>,
    mut trauma: ResMut<CameraTrauma>,
    active_boss: Res<ActiveBossHud>,
    player_q: Query<(&Transform, &LockOnState, &Facing), (With<Player>, Without<MainCamera>)>,
    target_q: Query<&Transform, (Without<Player>, Without<MainCamera>)>,
    mut cam_q: Query<(&mut Transform, &mut Projection, &mut MainCamera)>,
) {
    let dt = time.delta_secs().min(0.05);
    let Ok((mut cam_tf, mut projection, mut cam)) = cam_q.single_mut() else {
        return;
    };

    if let Ok((player_tf, lock_on, facing)) = player_q.single() {
        let player_pos = player_tf.translation.truncate();
        let mut desired = player_pos + facing.0.normalize_or_zero() * 18.0;

        // Midpoint framing when locked onto an enemy or boss
        if let Some(target_entity) = lock_on.target {
            if let Ok(target_tf) = target_q.get(target_entity) {
                let target_pos = target_tf.translation.truncate();
                desired = player_pos.lerp(target_pos, 0.30);
            }
        }

        // Slightly pull camera back during boss encounters for full arena telegraph visibility
        cam.target_scale = if active_boss.boss.is_some() {
            tuning.camera_boss_zoom.clamp(0.25, 1.25)
        } else {
            tuning.camera_normal_zoom.clamp(0.25, 1.25)
        };

        if cam.base_pos.distance_squared(desired) > 400.0 * 400.0 {
            cam.base_pos = desired;
        } else {
            let follow_lerp = 1.0 - (-tuning.camera_follow_speed.max(1.0) * dt).exp();
            cam.base_pos = cam.base_pos.lerp(desired, follow_lerp);
        }
    }

    // Zoom interpolation
    let zoom_lerp = 1.0 - (-4.5 * dt).exp();
    cam.current_scale += (cam.target_scale - cam.current_scale) * zoom_lerp;

    // Trauma decay + layered directional shake
    let shake_offset = if trauma.trauma > 0.001 {
        cam.shake_time += dt * 42.0;
        let sq = trauma.trauma * trauma.trauma;
        let max_px = 14.0 * sq * tuning.camera_shake_scale.max(0.0);
        let ox = (cam.shake_time * 1.37).sin() * max_px + trauma.bias_dir.x * max_px * 0.45;
        let oy = (cam.shake_time * 1.93 + 1.1).cos() * max_px + trauma.bias_dir.y * max_px * 0.45;
        trauma.trauma = (trauma.trauma - dt * 2.1).max(0.0);
        Vec2::new(ox, oy)
    } else {
        Vec2::ZERO
    };

    // Subtle zoom punch on heavy trauma
    let trauma_zoom = 1.0 - trauma.trauma * trauma.trauma * 0.04;
    if let Projection::Orthographic(ref mut ortho) = *projection {
        ortho.scale = cam.current_scale * trauma_zoom;
    }

    cam_tf.translation.x = cam.base_pos.x + shake_offset.x;
    cam_tf.translation.y = cam.base_pos.y + shake_offset.y;
}
