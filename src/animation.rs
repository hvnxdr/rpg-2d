//! Sprite sheet animation state driver, prop cycling, Y-sorting, hit-flash, and death dissolve.

use bevy::prelude::*;
use crate::shared::*;

pub struct AnimationPlugin;

impl Plugin for AnimationPlugin {
    fn build(&self, app: &mut App) {
        app.add_systems(
            Update,
            (
                tick_sprite_animators_system,
                tick_prop_cycle_anims_system,
                tick_hit_flash_system,
                tick_dissolve_death_system,
                update_y_sort_system,
            )
                .chain(),
        );
    }
}

fn tick_sprite_animators_system(
    time: Res<Time>,
    hitstop: Res<HitstopState>,
    state: Res<State<GameState>>,
    mut query: Query<(&mut SpriteAnimator, &mut Sprite)>,
) {
    if matches!(state.get(), GameState::Title) {
        return;
    }
    // Freeze character animation frames during combat hitstop for crisp impact feel!
    if hitstop.remaining > 0.0 {
        return;
    }
    let dt = time.delta_secs().min(0.05);

    for (mut anim, mut sprite) in &mut query {
        if !anim.finished {
            anim.timer += dt;
            let frame_dur = 1.0 / anim.fps.max(0.1);
            while anim.timer >= frame_dur {
                anim.timer -= frame_dur;
                if anim.frame + 1 < anim.frame_count {
                    anim.frame += 1;
                } else if anim.looping {
                    anim.frame = 0;
                } else {
                    anim.finished = true;
                    break;
                }
            }
        }
        if let Some(atlas) = sprite.texture_atlas.as_mut() {
            atlas.index = anim.atlas_index();
        }
    }
}

fn tick_prop_cycle_anims_system(
    time: Res<Time>,
    mut query: Query<(&mut PropCycleAnim, &mut Sprite)>,
) {
    let dt = time.delta_secs().min(0.05);
    for (mut anim, mut sprite) in &mut query {
        anim.timer += dt;
        let frame_dur = 1.0 / anim.fps.max(0.1);
        if anim.timer >= frame_dur {
            anim.timer -= frame_dur;
            anim.frame = (anim.frame + 1) % anim.frame_count.max(1);
        }
        if let Some(atlas) = sprite.texture_atlas.as_mut() {
            atlas.index = anim.start_index + anim.frame;
        }
    }
}

fn tick_hit_flash_system(
    mut commands: Commands,
    time: Res<Time>,
    mut query: Query<(Entity, &mut HitFlash, &mut Sprite), Without<DissolveDeath>>,
) {
    let dt = time.delta_secs();
    for (entity, mut flash, mut sprite) in &mut query {
        flash.timer -= dt;
        if flash.timer <= 0.0 {
            sprite.color = Color::WHITE;
            commands.entity(entity).remove::<HitFlash>();
        } else {
            let t = (flash.timer / flash.duration.max(0.01)).clamp(0.0, 1.0);
            let lin = flash.color.to_linear();
            // HDR boost (>1.0) makes hit-flash briefly trigger subtle Bloom!
            sprite.color = Color::linear_rgba(
                1.0 + (lin.red * 2.4 - 1.0) * t,
                1.0 + (lin.green * 2.0 - 1.0) * t,
                1.0 + (lin.blue * 2.0 - 1.0) * t,
                1.0,
            );
        }
    }
}

fn tick_dissolve_death_system(
    mut commands: Commands,
    time: Res<Time>,
    mut vfx_writer: MessageWriter<SpawnVfxMessage>,
    mut query: Query<(Entity, &mut DissolveDeath, &mut Sprite, &Transform, Option<&BossTag>)>,
) {
    let dt = time.delta_secs();
    for (entity, mut dissolve, mut sprite, tf, boss_tag) in &mut query {
        let prev = dissolve.elapsed;
        dissolve.elapsed += dt;
        let t = (dissolve.elapsed / dissolve.duration.max(0.1)).clamp(0.0, 1.0);
        let is_boss = boss_tag.is_some();

        // Bosses emit rhythmic rising cinder waves throughout their death dissolve
        if is_boss {
            let prev_step = (prev / 0.26) as u32;
            let cur_step = (dissolve.elapsed / 0.26) as u32;
            if cur_step > prev_step {
                vfx_writer.write(SpawnVfxMessage {
                    kind: VfxKind::EmberBurst,
                    position: tf.translation.truncate() + Vec2::Y * 8.0,
                    direction: Vec2::Y,
                    scale: 1.2,
                    count: 8,
                });
            }
        } else if prev < dissolve.duration * 0.45 && dissolve.elapsed >= dissolve.duration * 0.45 {
            vfx_writer.write(SpawnVfxMessage {
                kind: VfxKind::EmberBurst,
                position: tf.translation.truncate(),
                direction: Vec2::Y,
                scale: 1.0,
                count: 8,
            });
        }

        // Glow warm cinder orange as sprite turns to ash and fades out
        let glow = (1.0 - (t - 0.5).abs() * 2.0).max(0.0);
        let alpha = (1.0 - t * t).clamp(0.0, 1.0);
        sprite.color = Color::linear_rgba(
            1.0 + glow * 2.2,
            1.0 - t * 0.4 + glow * 0.5,
            1.0 - t * 0.7,
            alpha,
        );

        if dissolve.elapsed >= dissolve.duration {
            if is_boss {
                vfx_writer.write(SpawnVfxMessage {
                    kind: VfxKind::ShockwaveRing,
                    position: tf.translation.truncate(),
                    direction: Vec2::Y,
                    scale: 2.0,
                    count: 1,
                });
            }
            commands.entity(entity).despawn();
        }
    }
}

fn update_y_sort_system(mut query: Query<(&mut Transform, &YSorted)>) {
    for (mut tf, ysort) in &mut query {
        let foot_y = tf.translation.y + ysort.foot_offset;
        tf.translation.z = y_sort_z(foot_y);
    }
}
