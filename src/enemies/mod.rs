//! Enemies & Bosses plugin: wires standard enemy AI, Bell-Keeper Mini-Boss, Vaelor Final Boss,
//! enemy death/dissolve/soul rewards, boss victory progression, and world-space enemy HP bars.

pub mod ai;
pub mod bell_keeper;
pub mod vaelor;

use bevy::prelude::*;
use crate::shared::*;

#[derive(Resource, Default)]
pub struct VictoryDelayTimer {
    pub active: bool,
    pub remaining: f32,
}

#[derive(Component)]
pub struct EnemyHpBarFill {
    pub owner: Entity,
    pub max_width: f32,
}

#[derive(Component)]
pub struct EnemyHpBarBg {
    pub owner: Entity,
}

pub struct EnemiesPlugin;

impl Plugin for EnemiesPlugin {
    fn build(&self, app: &mut App) {
        app.init_resource::<VictoryDelayTimer>()
            .add_systems(
                FixedUpdate,
                (
                    ai::update_enemy_hibernation_system,
                    ai::standard_enemy_ai_system,
                    bell_keeper::bell_keeper_ai_system,
                    vaelor::vaelor_ai_system,
                )
                    .chain()
                    .run_if(in_state(GameState::Playing)),
            )
            .add_systems(
                Update,
                (
                    handle_entity_deaths_system,
                    emit_enemy_parry_telegraph_glint_system.run_if(in_state(GameState::Playing)),
                    sync_enemy_world_hp_bars_system.run_if(in_state(GameState::Playing)),
                    tick_victory_transition_system.run_if(in_state(GameState::Playing)),
                ),
            );
    }
}

#[allow(clippy::too_many_arguments)]
fn handle_entity_deaths_system(
    mut commands: Commands,
    mut reader: MessageReader<EntityDeathMessage>,
    mut progress: ResMut<PlayerProgress>,
    mut grid: ResMut<WorldCollisionGrid>,
    mut active_boss: ResMut<ActiveBossHud>,
    mut victory_timer: ResMut<VictoryDelayTimer>,
    mut vfx_writer: MessageWriter<SpawnVfxMessage>,
    mut sfx_writer: MessageWriter<PlaySfxMessage>,
    mut banner_writer: MessageWriter<BannerMessage>,
    mut shake_writer: MessageWriter<CameraShakeMessage>,
    mut player_stats_q: Query<&mut CombatStats, With<Player>>,
    mut fog_gates_q: Query<(Entity, &mut FogGate)>,
) {
    for msg in reader.read() {
        if msg.is_player {
            continue;
        }

        // Award Souls & magnetic Soul Motes!
        progress.souls += msg.soul_reward;
        progress.total_souls_earned += msg.soul_reward;
        progress.enemies_slain += 1;

        vfx_writer.write(SpawnVfxMessage {
            kind: VfxKind::SoulMotes,
            position: msg.position + Vec2::Y * 8.0,
            direction: Vec2::Y,
            scale: 1.0,
            count: if msg.boss.is_some() { 26 } else { 9 },
        });
        sfx_writer.write(PlaySfxMessage::with_volume(SfxKind::SoulAbsorb, 0.7));

        // Begin ember-ash death dissolve on the corpse
        commands.entity(msg.entity).insert(DissolveDeath {
            elapsed: 0.0,
            duration: if msg.boss.is_some() { 1.9 } else { 1.05 },
        });

        // Boss defeat handling
        if let Some(boss) = msg.boss {
            progress.defeated_bosses.insert(boss);
            if active_boss.boss == Some(boss) {
                active_boss.boss = None;
                active_boss.entity = None;
            }
            sfx_writer.write(PlaySfxMessage::with_volume(SfxKind::BossSlain, 0.95));
            shake_writer.write(CameraShakeMessage {
                trauma: 0.75,
                direction: Vec2::Y,
            });

            // Dispel that boss's fog gate and open its vertical collision tiles
            for (fe, mut fg) in &mut fog_gates_q {
                if fg.boss == boss {
                    fg.active = false;
                    for dy in 0..fg.width_tiles {
                        grid.set_tile_solid(fg.tile_x, fg.tile_y + dy, false);
                    }
                    commands.entity(fe).despawn();
                }
            }

            match boss {
                ActiveBoss::BellKeeper => {
                    progress.has_sanctum_key = true;
                    progress.weapon_upgrade += 1;
                    if let Ok(mut pstats) = player_stats_q.single_mut() {
                        pstats.base_damage = progress.base_attack();
                    }
                    banner_writer.write(BannerMessage {
                        text: boss.victory_banner().into(),
                        subtitle: Some("ACQUIRED SANCTUM KEY & CRIMSON EMBER (BLADE +1)".into()),
                        color: Color::srgb(1.0, 0.80, 0.36),
                        duration: 3.6,
                    });
                }
                ActiveBoss::Vaelor => {
                    banner_writer.write(BannerMessage {
                        text: boss.victory_banner().into(),
                        subtitle: Some("THE GREAT BRAZIER OF THE CATHEDRAL IS KINDLED".into()),
                        color: Color::srgb(1.0, 0.84, 0.42),
                        duration: 3.2,
                    });
                    victory_timer.active = true;
                    victory_timer.remaining = 3.0;
                }
            }
        }
    }
}

/// Spawns & updates compact diegetic HP bars above damaged non-boss enemies.
fn sync_enemy_world_hp_bars_system(
    mut commands: Commands,
    mut existing: Local<std::collections::HashSet<Entity>>,
    enemies_q: Query<(Entity, &Transform, &Health), (With<Enemy>, Without<BossTag>)>,
    mut bg_q: Query<(Entity, &EnemyHpBarBg, &mut Transform), (Without<Enemy>, Without<EnemyHpBarFill>)>,
    mut fill_q: Query<(Entity, &EnemyHpBarFill, &mut Transform, &mut Sprite), (Without<Enemy>, Without<EnemyHpBarBg>)>,
) {
    // Reuse HashSet capacity every frame for zero heap allocation
    existing.clear();

    for (bg_e, bg, mut bg_tf) in &mut bg_q {
        if let Ok((_, etf, ehp)) = enemies_q.get(bg.owner) {
            if ehp.is_dead() {
                commands.entity(bg_e).despawn();
            } else {
                existing.insert(bg.owner);
                bg_tf.translation.x = etf.translation.x;
                bg_tf.translation.y = etf.translation.y + 30.0;
                bg_tf.translation.z = Z_LOCK_RETICLE - 2.0;
            }
        } else {
            commands.entity(bg_e).despawn();
        }
    }

    for (fill_e, fill, mut f_tf, mut sprite) in &mut fill_q {
        if let Ok((_, etf, ehp)) = enemies_q.get(fill.owner) {
            if ehp.is_dead() {
                commands.entity(fill_e).despawn();
            } else {
                let w = (fill.max_width * ehp.ratio()).max(0.5);
                sprite.custom_size = Some(Vec2::new(w, 3.5));
                f_tf.translation.x = etf.translation.x - (fill.max_width - w) * 0.5;
                f_tf.translation.y = etf.translation.y + 30.0;
                f_tf.translation.z = Z_LOCK_RETICLE - 1.0;
            }
        } else {
            commands.entity(fill_e).despawn();
        }
    }

    // Spawn bar only once an enemy has taken damage (keeps screen clean & Dark Souls authentic!)
    for (enemy_e, etf, ehp) in &enemies_q {
        if !ehp.is_dead() && ehp.current < ehp.max && !existing.contains(&enemy_e) {
            let max_w = 34.0;
            commands.spawn((
                Sprite::from_color(Color::srgba(0.05, 0.04, 0.06, 0.88), Vec2::new(max_w + 2.0, 5.5)),
                Transform::from_xyz(etf.translation.x, etf.translation.y + 30.0, Z_LOCK_RETICLE - 2.0),
                EnemyHpBarBg { owner: enemy_e },
                WorldEntity,
            ));
            commands.spawn((
                Sprite::from_color(Color::srgb(0.76, 0.14, 0.18), Vec2::new(max_w, 3.5)),
                Transform::from_xyz(etf.translation.x, etf.translation.y + 30.0, Z_LOCK_RETICLE - 1.0),
                EnemyHpBarFill {
                    owner: enemy_e,
                    max_width: max_w,
                },
                WorldEntity,
            ));
        }
    }
}

fn tick_victory_transition_system(
    time: Res<Time>,
    mut timer: ResMut<VictoryDelayTimer>,
    mut next_state: ResMut<NextState<GameState>>,
) {
    if !timer.active {
        return;
    }
    timer.remaining -= time.delta_secs();
    if timer.remaining <= 0.0 {
        timer.active = false;
        next_state.set(GameState::Victory);
    }
}

/// Emits a sharp golden-white glint spark during the late windup window of melee enemies & bosses
/// so players can visually read parry & dodge timings cleanly.
fn emit_enemy_parry_telegraph_glint_system(
    time: Res<Time>,
    mut accum: Local<f32>,
    mut vfx_writer: MessageWriter<SpawnVfxMessage>,
    std_q: Query<(&Transform, &EnemyAi, &Facing)>,
    bk_q: Query<(&Transform, &BellKeeperAi, &Facing)>,
    vaelor_q: Query<(&Transform, &VaelorAi, &Facing)>,
) {
    *accum += time.delta_secs();
    if *accum < 0.14 {
        return;
    }
    *accum = 0.0;

    for (tf, ai, facing) in &std_q {
        if !ai.hibernating && ai.state == EnemyAiState::Windup && ai.state_timer <= 0.24 {
            vfx_writer.write(SpawnVfxMessage {
                kind: VfxKind::SteelSparks,
                position: tf.translation.truncate() + facing.0.normalize_or_zero() * 14.0 + Vec2::Y * 8.0,
                direction: Vec2::Y,
                scale: 0.65,
                count: 2,
            });
        }
    }

    for (tf, bk, facing) in &bk_q {
        if bk.engaged && bk.state == EnemyAiState::Windup && bk.state_timer <= 0.26 {
            vfx_writer.write(SpawnVfxMessage {
                kind: VfxKind::SteelSparks,
                position: tf.translation.truncate() + facing.0.normalize_or_zero() * 20.0 + Vec2::Y * 14.0,
                direction: Vec2::Y,
                scale: 0.9,
                count: 3,
            });
        }
    }

    for (tf, v, facing) in &vaelor_q {
        if v.engaged && v.state == EnemyAiState::Windup && v.state_timer <= 0.26 {
            vfx_writer.write(SpawnVfxMessage {
                kind: if v.phase >= 2 { VfxKind::EmberBurst } else { VfxKind::SteelSparks },
                position: tf.translation.truncate() + facing.0.normalize_or_zero() * 24.0 + Vec2::Y * 16.0,
                direction: Vec2::Y,
                scale: 1.0,
                count: 3,
            });
        }
    }
}
