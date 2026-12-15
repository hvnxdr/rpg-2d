//! Mini-Boss: The Bell-Keeper Knight.
//!
//! Towering bronze-and-iron cathedral sentinel wielding a Great Bell-Hammer.
//! Runs a three-move telegraphed encounter (Overhead Hammer Slam, Bronze Sweep
//! Cleave, Sacred Bell Toll) with poise stagger riposte windows and BellToll
//! shock orbs.

use bevy::prelude::*;
use crate::shared::*;

// ---------------------------------------------------------------------------
// Tuning constants
// ---------------------------------------------------------------------------

const BELL_AGGRO_RADIUS: f32 = 260.0;
const BELL_CHASE_SPEED: f32 = 78.0;
const BELL_STRAFE_SPEED: f32 = 24.0;
const BELL_BODY_RADIUS: f32 = 20.0;

// Slam: Row 2 (8f)
const SLAM_WINDUP: f32 = 0.62;
const SLAM_ACTIVE: f32 = 0.16;
const SLAM_RECOVERY: f32 = 0.72;
const SLAM_LUNGE_SPEED: f32 = 46.0;

// Sweep: Row 3 (8f)
const SWEEP_WINDUP: f32 = 0.48;
const SWEEP_ACTIVE: f32 = 0.15;
const SWEEP_RECOVERY: f32 = 0.55;
const SWEEP_STEP_SPEED: f32 = 12.0;

// BellToll: Row 4 (8f)
const TOLL_WINDUP: f32 = 0.78;
const TOLL_ACTIVE: f32 = 0.20;
const TOLL_RECOVERY: f32 = 0.72;

// Shock orb parameters
const ORB_SPEED: f32 = 112.0;
const ORB_DAMAGE: f32 = 18.0;
const ORB_POISE_DAMAGE: f32 = 18.0;
const ORB_KNOCKBACK: f32 = 110.0;
const ORB_RADIUS: f32 = 9.0;
const ORB_LIFETIME: f32 = 4.5;
const ORB_SPAWN_OFFSET: f32 = 26.0;
const ORB_PARTICLE_INDEX: usize = 28; // Row 3: dark projectile / wisp

// Rows in bell_keeper.png (8 cols x 7 rows, 80x80 cells)
const ROW_IDLE: usize = 0;
const ROW_WALK: usize = 1;
const ROW_SLAM: usize = 2;
const ROW_SWEEP: usize = 3;
const ROW_BELL_TOLL: usize = 4;
const ROW_STAGGER: usize = 5;
const ROW_DEATH: usize = 6;

// ---------------------------------------------------------------------------
// Spawning
// ---------------------------------------------------------------------------

pub fn spawn_bell_keeper(commands: &mut Commands, assets: &GameAssets, pos: Vec2) -> Entity {
    commands
        .spawn((
            (
                Sprite::from_atlas_image(
                    assets.bell_keeper_image.clone(),
                    TextureAtlas {
                        layout: assets.bell_keeper_layout.clone(),
                        index: 0,
                    },
                ),
                Transform::from_xyz(pos.x, pos.y, 0.0),
                Visibility::default(),
                SpriteAnimator::new(8, ROW_IDLE, 6, 5.0, true),
                YSorted { foot_offset: -32.0 },
                CircleCollider {
                    radius: BELL_BODY_RADIUS,
                    solid: true,
                },
                Health::new(420.0),
                Poise::new(85.0),
                CombatStats {
                    base_damage: 34.0,
                    defense: 4.0,
                    poise_damage: 36.0,
                    soul_reward: 650,
                },
            ),
            (
                Enemy,
                Faction::Enemy,
                BossTag(ActiveBoss::BellKeeper),
                WorldEntity,
                Facing(Vec2::X),
                Velocity::default(),
                KnockbackVelocity::default(),
                BellKeeperAi {
                    home: pos,
                    engaged: false,
                    state: EnemyAiState::Idle,
                    current_move: BellKeeperMove::Slam,
                    state_timer: 0.0,
                    attack_cooldown: 0.0,
                    hit_spawned: false,
                    combo_counter: 0,
                    strafe_dir: 1.0,
                },
            ),
        ))
        .id()
}

// ---------------------------------------------------------------------------
// AI System
// ---------------------------------------------------------------------------

pub fn bell_keeper_ai_system(
    mut commands: Commands,
    time: Res<Time>,
    hitstop: Res<HitstopState>,
    state: Res<State<GameState>>,
    grid: Res<WorldCollisionGrid>,
    assets: Res<GameAssets>,
    mut boss_hud: ResMut<ActiveBossHud>,
    mut boss_encounter_writer: MessageWriter<BossEncounterMessage>,
    mut vfx_writer: MessageWriter<SpawnVfxMessage>,
    mut sfx_writer: MessageWriter<PlaySfxMessage>,
    mut shake_writer: MessageWriter<CameraShakeMessage>,
    player_query: Query<(&Transform, &Health), (With<Player>, Without<BellKeeperAi>)>,
    mut keeper_query: Query<
        (
            Entity,
            &Transform,
            &mut BellKeeperAi,
            &Health,
            &Poise,
            &mut Sprite,
            &mut SpriteAnimator,
            &mut Facing,
            &mut Velocity,
            Option<&Riposteable>,
        ),
        (With<BellKeeperAi>, Without<Player>),
    >,
) {
    if !matches!(state.get(), GameState::Playing) || hitstop.remaining > 0.0 {
        return;
    }

    let dt = time.delta_secs().min(0.05);
    if dt <= 0.0 {
        return;
    }

    let Ok((player_tf, player_health)) = player_query.single() else {
        return;
    };
    let player_pos = player_tf.translation.truncate();
    let player_dead = player_health.is_dead();

    for (
        entity,
        tf,
        mut ai,
        health,
        poise,
        mut sprite,
        mut anim,
        mut facing,
        mut velocity,
        riposte,
    ) in &mut keeper_query
    {
        let pos = tf.translation.truncate();

        // -----------------------------------------------------------------
        // Death: Row 6 (8f), stop movement, clear encounter bar.
        // Reward handling (sanctum key, upgrade, banner) is central.
        // -----------------------------------------------------------------
        if health.is_dead() {
            velocity.0 = Vec2::ZERO;
            if ai.state != EnemyAiState::Dead {
                ai.state = EnemyAiState::Dead;
                ai.state_timer = 0.0;
                ai.hit_spawned = false;
                anim.force_play(ROW_DEATH, 8, 9.0, false);

                if riposte.is_some() {
                    commands.entity(entity).remove::<Riposteable>();
                }
                commands.entity(entity).remove::<CircleCollider>();

                let was_engaged = ai.engaged;
                ai.engaged = false;

                if was_engaged || boss_hud.entity == Some(entity) {
                    if was_engaged {
                        boss_encounter_writer.write(BossEncounterMessage {
                            boss: ActiveBoss::BellKeeper,
                            started: false,
                            phase: 1,
                        });
                    }
                    if boss_hud.entity == Some(entity)
                        || (boss_hud.boss == Some(ActiveBoss::BellKeeper) && was_engaged)
                    {
                        boss_hud.boss = None;
                        boss_hud.entity = None;
                        boss_hud.name.clear();
                        boss_hud.hp = 0.0;
                        boss_hud.max_hp = 0.0;
                        boss_hud.delayed_hp = 0.0;
                        boss_hud.phase = 0;
                    }
                }
            }
            continue;
        }

        let to_player = player_pos - pos;
        let dist = to_player.length();

        // -----------------------------------------------------------------
        // Engagement
        // -----------------------------------------------------------------
        if !ai.engaged && !player_dead {
            let took_damage = health.current < health.max - 0.01;
            if (dist <= BELL_AGGRO_RADIUS && grid.has_line_of_sight(pos, player_pos)) || took_damage {
                ai.engaged = true;
                ai.state = EnemyAiState::Chase;
                ai.state_timer = 0.0;
                ai.attack_cooldown = 0.55;
                ai.hit_spawned = false;

                face_dir(&mut facing, &mut sprite, to_player);

                boss_hud.boss = Some(ActiveBoss::BellKeeper);
                boss_hud.entity = Some(entity);
                boss_hud.name = ActiveBoss::BellKeeper.display_name().to_string();
                boss_hud.hp = health.current.clamp(0.0, health.max);
                boss_hud.max_hp = health.max;
                boss_hud.delayed_hp = health
                    .display_delayed
                    .max(boss_hud.hp)
                    .clamp(0.0, health.max);
                boss_hud.phase = 1;

                boss_encounter_writer.write(BossEncounterMessage {
                    boss: ActiveBoss::BellKeeper,
                    started: true,
                    phase: 1,
                });
                sfx_writer.write(PlaySfxMessage::with_volume(SfxKind::BellToll, 0.8));
                shake_writer.write(CameraShakeMessage {
                    trauma: 0.22,
                    direction: Vec2::ZERO,
                });
            }
        }

        if !ai.engaged {
            velocity.0 = Vec2::ZERO;
            anim.play(ROW_IDLE, 6, 5.0, true);
            continue;
        }

        // -----------------------------------------------------------------
        // Keep the active boss HUD synchronized every tick while engaged.
        // -----------------------------------------------------------------
        if boss_hud.boss != Some(ActiveBoss::BellKeeper)
            || boss_hud.entity != Some(entity)
            || boss_hud.name.is_empty()
        {
            boss_hud.boss = Some(ActiveBoss::BellKeeper);
            boss_hud.entity = Some(entity);
            boss_hud.name = ActiveBoss::BellKeeper.display_name().to_string();
        }
        let hp = health.current.clamp(0.0, health.max);
        boss_hud.hp = hp;
        boss_hud.max_hp = health.max;
        boss_hud.delayed_hp = health
            .display_delayed
            .max(hp)
            .clamp(0.0, health.max);
        boss_hud.phase = 1;

        // If the player is dead, hold position and drop any active attack.
        if player_dead {
            velocity.0 = Vec2::ZERO;
            if !matches!(
                ai.state,
                EnemyAiState::Idle | EnemyAiState::Staggered | EnemyAiState::Dead
            ) {
                ai.state = EnemyAiState::Idle;
                ai.hit_spawned = false;
                anim.force_play(ROW_IDLE, 6, 5.0, true);
            }
            continue;
        }

        // -----------------------------------------------------------------
        // Poise stagger -> Row 5 (4f) riposte window
        // -----------------------------------------------------------------
        if poise.is_staggered() {
            velocity.0 = Vec2::ZERO;
            if ai.state != EnemyAiState::Staggered {
                ai.state = EnemyAiState::Staggered;
                ai.hit_spawned = false;
                ai.state_timer = poise.stagger_timer.max(0.0);
                anim.force_play(ROW_STAGGER, 4, 8.0, true);

                if riposte.is_none() {
                    commands.entity(entity).insert(Riposteable {
                        timer: poise.stagger_timer.max(0.6),
                    });
                }
            }
            continue;
        } else if ai.state == EnemyAiState::Staggered {
            // Recovered from stagger: clear riposte and take a short breath.
            commands.entity(entity).remove::<Riposteable>();
            ai.state = EnemyAiState::Recover;
            ai.state_timer = 0.34;
            ai.hit_spawned = false;
            ai.attack_cooldown = 0.50;
            anim.force_play(ROW_IDLE, 6, 5.0, true);
        }

        // -----------------------------------------------------------------
        // State machine
        // -----------------------------------------------------------------
        match ai.state {
            EnemyAiState::Idle | EnemyAiState::Hurt | EnemyAiState::Dead => {
                velocity.0 = Vec2::ZERO;
                anim.play(ROW_IDLE, 6, 5.0, true);
            }

            EnemyAiState::Chase | EnemyAiState::Patrol | EnemyAiState::Strafe => {
                if ai.attack_cooldown > 0.0 {
                    ai.attack_cooldown = (ai.attack_cooldown - dt).max(0.0);
                }

                let dir = to_player.normalize_or_zero();
                face_dir(&mut facing, &mut sprite, to_player);

                if ai.attack_cooldown <= 0.0 && (dist <= 95.0 || (ai.combo_counter % 3 == 2 && dist <= 170.0)) {
                    let chosen = choose_move(&mut ai, dist);
                    start_move(
                        &mut ai,
                        &mut anim,
                        chosen,
                    );
                    velocity.0 = Vec2::ZERO;
                    continue;
                }

                // Reposition / pressure the player while cooling down.
                if dist > 92.0 {
                    velocity.0 = dir * BELL_CHASE_SPEED;
                    anim.play(ROW_WALK, 6, 8.0, true);
                } else if dist > 38.0 {
                    // Careful lateral strafe between attacks.
                    let tangent = Vec2::new(-dir.y, dir.x) * ai.strafe_dir;
                    velocity.0 = tangent * BELL_STRAFE_SPEED;
                    anim.play(ROW_WALK, 6, 6.0, true);
                } else {
                    velocity.0 = Vec2::ZERO;
                    anim.play(ROW_IDLE, 6, 5.0, true);
                }
            }

            EnemyAiState::Windup => {
                ai.state_timer -= dt;

                // Telegraph facing (slight tracking) and per-move body motion.
                face_dir(&mut facing, &mut sprite, to_player);
                let dir = facing.0.normalize_or_zero();
                match ai.current_move {
                    BellKeeperMove::Slam => {
                        // Lunge slightly toward the player during the overhead windup.
                        velocity.0 = dir * SLAM_LUNGE_SPEED;
                    }
                    BellKeeperMove::Sweep => {
                        velocity.0 = dir * SWEEP_STEP_SPEED;
                    }
                    BellKeeperMove::BellToll => {
                        // Rooted while raising the bell-hammer.
                        velocity.0 = Vec2::ZERO;
                    }
                }

                if ai.state_timer <= 0.0 && !ai.hit_spawned {
                    ai.hit_spawned = true;
                    ai.state = EnemyAiState::AttackActive;
                    ai.state_timer = active_duration(ai.current_move);

                    let pos = tf.translation.truncate();
                    let dir = facing.0.normalize_or_zero();
                    let dir = if dir.length_squared() < 0.0001 {
                        Vec2::X
                    } else {
                        dir
                    };

                    match ai.current_move {
                        BellKeeperMove::Slam => {
                            let offset = dir * 24.0;
                            spawn_hitbox(
                                &mut commands,
                                entity,
                                pos,
                                offset,
                                42.0,
                                38.0,
                                45.0,
                                190.0,
                                true,
                                true,
                                0.18,
                            );
                            vfx_writer.write(SpawnVfxMessage {
                                kind: VfxKind::ShockwaveRing,
                                position: pos + dir * 16.0,
                                direction: dir,
                                scale: 1.45,
                                count: 1,
                            });
                            vfx_writer.write(SpawnVfxMessage {
                                kind: VfxKind::SlashHeavy,
                                position: pos + dir * 24.0,
                                direction: dir,
                                scale: 1.6,
                                count: 1,
                            });
                            sfx_writer.write(PlaySfxMessage::with_volume(SfxKind::HitHeavy, 0.92));
                            shake_writer.write(CameraShakeMessage {
                                trauma: 0.45,
                                direction: Vec2::ZERO,
                            });
                        }
                        BellKeeperMove::Sweep => {
                            let offset = dir * 16.0;
                            spawn_hitbox(
                                &mut commands,
                                entity,
                                pos,
                                offset,
                                52.0,
                                28.0,
                                28.0,
                                150.0,
                                true,
                                false,
                                0.16,
                            );
                            vfx_writer.write(SpawnVfxMessage {
                                kind: VfxKind::SlashCrimson,
                                position: pos + dir * 20.0,
                                direction: dir,
                                scale: 1.55,
                                count: 1,
                            });
                            sfx_writer.write(PlaySfxMessage::with_volume(SfxKind::SwordHeavy, 0.86));
                        }
                        BellKeeperMove::BellToll => {
                            // Expanding circular AoE centered on self (unparryable).
                            spawn_hitbox(
                                &mut commands,
                                entity,
                                pos,
                                Vec2::ZERO,
                                96.0,
                                26.0,
                                40.0,
                                240.0,
                                false,
                                true,
                                0.22,
                            );
                            vfx_writer.write(SpawnVfxMessage {
                                kind: VfxKind::ShockwaveRing,
                                position: pos,
                                direction: Vec2::X,
                                scale: 2.2,
                                count: 1,
                            });
                            vfx_writer.write(SpawnVfxMessage {
                                kind: VfxKind::EmberBurst,
                                position: pos,
                                direction: Vec2::Y,
                                scale: 1.4,
                                count: 12,
                            });
                            sfx_writer.write(PlaySfxMessage {
                                kind: SfxKind::BellToll,
                                volume: 1.0,
                                pitch_jitter: 0.0,
                            });
                            shake_writer.write(CameraShakeMessage {
                                trauma: 0.55,
                                direction: Vec2::ZERO,
                            });

                            // 4 cardinal golden-dark shock orbs, slow and non-homing.
                            for orb_dir in [
                                Vec2::X,
                                Vec2::NEG_X,
                                Vec2::Y,
                                Vec2::NEG_Y,
                            ] {
                                spawn_dark_orb(
                                    &mut commands,
                                    &assets,
                                    entity,
                                    pos,
                                    orb_dir,
                                );
                            }
                        }
                    }
                }
            }

            EnemyAiState::AttackActive => {
                velocity.0 = Vec2::ZERO;
                ai.state_timer -= dt;
                if ai.state_timer <= 0.0 {
                    ai.state = EnemyAiState::Recover;
                    ai.state_timer = recovery_duration(ai.current_move);
                }
            }

            EnemyAiState::Recover => {
                velocity.0 = Vec2::ZERO;
                ai.state_timer -= dt;
                if ai.state_timer <= 0.0 {
                    ai.state = EnemyAiState::Chase;
                    ai.attack_cooldown = post_attack_cooldown(ai.current_move);
                    anim.play(ROW_IDLE, 6, 5.0, true);
                }
            }

            EnemyAiState::Staggered => {
                velocity.0 = Vec2::ZERO;
            }
        }
    }
}

// ---------------------------------------------------------------------------
// Helpers
// ---------------------------------------------------------------------------

fn face_dir(facing: &mut Facing, sprite: &mut Sprite, dir: Vec2) {
    if dir.length_squared() > 0.0001 {
        let d = dir.normalize();
        facing.0 = d;
        if d.x.abs() > 0.05 {
            sprite.flip_x = d.x < 0.0;
        }
    }
}

fn windup_duration(mv: BellKeeperMove) -> f32 {
    match mv {
        BellKeeperMove::Slam => SLAM_WINDUP,
        BellKeeperMove::Sweep => SWEEP_WINDUP,
        BellKeeperMove::BellToll => TOLL_WINDUP,
    }
}

fn active_duration(mv: BellKeeperMove) -> f32 {
    match mv {
        BellKeeperMove::Slam => SLAM_ACTIVE,
        BellKeeperMove::Sweep => SWEEP_ACTIVE,
        BellKeeperMove::BellToll => TOLL_ACTIVE,
    }
}

fn recovery_duration(mv: BellKeeperMove) -> f32 {
    match mv {
        BellKeeperMove::Slam => SLAM_RECOVERY,
        BellKeeperMove::Sweep => SWEEP_RECOVERY,
        BellKeeperMove::BellToll => TOLL_RECOVERY,
    }
}

fn post_attack_cooldown(mv: BellKeeperMove) -> f32 {
    match mv {
        BellKeeperMove::Slam => 0.85,
        BellKeeperMove::Sweep => 0.62,
        BellKeeperMove::BellToll => 0.95,
    }
}

fn move_row_and_fps(mv: BellKeeperMove) -> (usize, f32) {
    let total = windup_duration(mv) + active_duration(mv) + recovery_duration(mv);
    let fps = 8.0 / total.max(0.1);
    let row = match mv {
        BellKeeperMove::Slam => ROW_SLAM,
        BellKeeperMove::Sweep => ROW_SWEEP,
        BellKeeperMove::BellToll => ROW_BELL_TOLL,
    };
    (row, fps)
}

/// Picks the next telegraphed move from distance and pattern rotation.
/// Every 3rd attack is a Sacred Bell Toll; close range alternates Slam/Sweep.
fn choose_move(ai: &mut BellKeeperAi, dist: f32) -> BellKeeperMove {
    let third_attack = ai.combo_counter % 3 == 2;
    let mv = if third_attack {
        BellKeeperMove::BellToll
    } else if dist <= 75.0 {
        if ai.combo_counter % 2 == 0 {
            BellKeeperMove::Slam
        } else {
            BellKeeperMove::Sweep
        }
    } else if dist <= 85.0 {
        BellKeeperMove::Slam
    } else {
        BellKeeperMove::BellToll
    };
    ai.combo_counter = ai.combo_counter.wrapping_add(1);
    mv
}

fn start_move(ai: &mut BellKeeperAi, anim: &mut SpriteAnimator, mv: BellKeeperMove) {
    let (row, fps) = move_row_and_fps(mv);
    ai.current_move = mv;
    ai.state = EnemyAiState::Windup;
    ai.state_timer = windup_duration(mv);
    ai.hit_spawned = false;
    anim.force_play(row, 8, fps, false);
}

#[allow(clippy::too_many_arguments)]
fn spawn_hitbox(
    commands: &mut Commands,
    owner: Entity,
    _owner_pos: Vec2,
    offset: Vec2,
    radius: f32,
    damage: f32,
    poise_damage: f32,
    knockback: f32,
    parryable: bool,
    heavy: bool,
    timer: f32,
) {
    commands.spawn((
        ActiveHitbox {
            owner,
            faction: Faction::Enemy,
            offset,
            radius,
            damage,
            poise_damage,
            knockback,
            parryable,
            heavy,
            is_fire: false,
            timer,
            already_hit: Vec::new(),
        },
        WorldEntity,
    ));
}

fn spawn_dark_orb(
    commands: &mut Commands,
    assets: &GameAssets,
    owner: Entity,
    origin: Vec2,
    dir: Vec2,
) {
    let dir = dir.normalize_or_zero();
    let spawn_pos = origin + dir * ORB_SPAWN_OFFSET;
    let velocity = dir * ORB_SPEED;

    commands.spawn((
        Projectile {
            owner,
            faction: Faction::Enemy,
            velocity,
            homing_strength: 0.0,
            damage: ORB_DAMAGE,
            poise_damage: ORB_POISE_DAMAGE,
            knockback: ORB_KNOCKBACK,
            radius: ORB_RADIUS,
            lifetime: ORB_LIFETIME,
            kind: ProjectileKind::DarkOrb,
            trail_timer: 0.0,
        },
        Sprite::from_atlas_image(
            assets.particles_image.clone(),
            TextureAtlas {
                layout: assets.particles_layout.clone(),
                index: ORB_PARTICLE_INDEX,
            },
        ),
        Transform::from_xyz(spawn_pos.x, spawn_pos.y, Z_PROJECTILE).with_scale(Vec3::splat(1.4)),
        WorldEntity,
    ));
}
