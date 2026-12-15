//! Final Boss: Vaelor, the Cinder Abbot — 2-Phase Dark Souls Boss Encounter.
//! Phase 1: Measured, parryable sweeping censer combos, lunging skewer thrusts, and overhead slams.
//! Phase 2 (50% HP): Dramatic eruption igniting all 8 High Belfry arena braziers, blazing Dash-Cleaves
//! with fiery afterimages, and 3-way Cinder Fire Waves + ground flame pillars.

use bevy::ecs::system::SystemParam;
use bevy::prelude::*;
use crate::shared::*;
use crate::vfx::{spawn_torch_aura, TorchAuraMaterial, VaelorBrazierAura, VfxPools};

#[derive(SystemParam)]
pub struct VaelorWriters<'w> {
    pub boss_msg: MessageWriter<'w, BossEncounterMessage>,
    pub vfx: MessageWriter<'w, SpawnVfxMessage>,
    pub sfx: MessageWriter<'w, PlaySfxMessage>,
    pub shake: MessageWriter<'w, CameraShakeMessage>,
    pub banner: MessageWriter<'w, BannerMessage>,
}

pub fn spawn_vaelor(commands: &mut Commands, assets: &GameAssets, pos: Vec2) -> Entity {
    commands
        .spawn((
            (
                Sprite::from_atlas_image(
                    assets.vaelor_image.clone(),
                    TextureAtlas {
                        layout: assets.vaelor_layout.clone(),
                        index: 0,
                    },
                ),
                Transform::from_xyz(pos.x, pos.y, y_sort_z(pos.y)),
                Enemy,
                Faction::Enemy,
                BossTag(ActiveBoss::Vaelor),
                WorldEntity,
                Velocity::default(),
                Facing(Vec2::NEG_X),
                KnockbackVelocity::default(),
            ),
            (
                CircleCollider {
                    radius: 22.0,
                    solid: true,
                },
                YSorted { foot_offset: -40.0 },
                Health::new(680.0),
                Poise::new(110.0),
                CombatStats {
                    base_damage: 36.0,
                    defense: 5.0,
                    poise_damage: 38.0,
                    soul_reward: 2500,
                },
                SpriteAnimator::new(8, 0, 6, 7.0, true),
                VaelorAi {
                    home: pos,
                    engaged: false,
                    phase: 1,
                    phase2_triggered: false,
                    state: EnemyAiState::Idle,
                    current_move: VaelorMove::CenserCombo,
                    state_timer: 0.0,
                    attack_cooldown: 1.1,
                    hit_spawned: false,
                    second_hit_spawned: false,
                    dash_dir: Vec2::NEG_X,
                    afterimage_accum: 0.0,
                    strafe_dir: 1.0,
                    pattern_index: 0,
                },
            ),
        ))
        .id()
}

#[allow(clippy::too_many_arguments)]
pub fn vaelor_ai_system(
    mut commands: Commands,
    time: Res<Time>,
    hitstop: Res<HitstopState>,
    grid: Res<WorldCollisionGrid>,
    assets: Res<GameAssets>,
    pools: Res<VfxPools>,
    mut aura_mats: ResMut<Assets<TorchAuraMaterial>>,
    mut active_boss: ResMut<ActiveBossHud>,
    mut ember_accum: Local<f32>,
    mut writers: VaelorWriters,
    player_q: Query<(&Transform, &Health), (With<Player>, Without<VaelorAi>)>,
    mut braziers_q: Query<(Entity, &Transform, &mut BossArenaBrazier, &mut Sprite), Without<VaelorAi>>,
    mut boss_q: Query<(
        Entity,
        &Transform,
        &mut Velocity,
        &mut Facing,
        &Health,
        &Poise,
        &mut SpriteAnimator,
        &mut Sprite,
        &mut VaelorAi,
    )>,
) {
    let boss_msg = &mut writers.boss_msg;
    let vfx_writer = &mut writers.vfx;
    let sfx_writer = &mut writers.sfx;
    let shake_writer = &mut writers.shake;
    let banner_writer = &mut writers.banner;
    if hitstop.remaining > 0.0 {
        return;
    }
    let dt = time.delta_secs().min(0.05);

    let Ok((player_tf, player_hp)) = player_q.single() else {
        return;
    };
    let player_pos = player_tf.translation.truncate();

    for (entity, tf, mut vel, mut facing, hp, poise, mut anim, mut sprite, mut ai) in &mut boss_q {
        let pos = tf.translation.truncate();

        if hp.is_dead() {
            vel.0 = Vec2::ZERO;
            if ai.state != EnemyAiState::Dead {
                ai.state = EnemyAiState::Dead;
                anim.force_play(8, 8, 7.0, false);
                commands.entity(entity).remove::<Riposteable>();
                commands.entity(entity).remove::<CircleCollider>();
                if ai.engaged {
                    ai.engaged = false;
                    boss_msg.write(BossEncounterMessage {
                        boss: ActiveBoss::Vaelor,
                        started: false,
                        phase: ai.phase,
                    });
                }
            }
            continue;
        }

        if player_hp.is_dead() {
            vel.0 = Vec2::ZERO;
            anim.play(0, 6, 6.0, true);
            continue;
        }

        let to_player = player_pos - pos;
        let dist = to_player.length();
        let dir_to_player = to_player.normalize_or_zero();

        // Engage when player crosses the High Belfry fog gate (with line of sight) or damages Vaelor
        if !ai.engaged && ((dist < 320.0 && grid.has_line_of_sight(pos, player_pos)) || hp.current < hp.max) {
            ai.engaged = true;
            ai.state = EnemyAiState::Chase;
            ai.attack_cooldown = 0.85;
            active_boss.boss = Some(ActiveBoss::Vaelor);
            active_boss.entity = Some(entity);
            active_boss.name = ActiveBoss::Vaelor.display_name().to_string();
            active_boss.hp = hp.current;
            active_boss.max_hp = hp.max;
            active_boss.delayed_hp = hp.display_delayed;
            active_boss.phase = 1;
            boss_msg.write(BossEncounterMessage {
                boss: ActiveBoss::Vaelor,
                started: true,
                phase: 1,
            });
            sfx_writer.write(PlaySfxMessage::with_volume(SfxKind::BossRoar, 0.85));
            shake_writer.write(CameraShakeMessage {
                trauma: 0.35,
                direction: Vec2::Y,
            });
        }

        if !ai.engaged {
            vel.0 = Vec2::ZERO;
            anim.play(0, 6, 6.0, true);
            continue;
        }

        // Sync Boss HUD bar
        active_boss.boss = Some(ActiveBoss::Vaelor);
        active_boss.entity = Some(entity);
        active_boss.hp = hp.current;
        active_boss.max_hp = hp.max;
        active_boss.delayed_hp = hp.display_delayed;
        active_boss.phase = ai.phase;

        // Trigger Phase 2 Cinder Eruption at <= 50% HP!
        if !ai.phase2_triggered && hp.ratio() <= 0.50 {
            ai.phase2_triggered = true;
            ai.phase = 2;
            ai.state = EnemyAiState::Windup;
            ai.current_move = VaelorMove::PhaseTransition;
            ai.state_timer = 1.45;
            ai.hit_spawned = false;
            vel.0 = Vec2::ZERO;
            anim.force_play(5, 8, 6.0, false);
            commands.entity(entity).insert(Invulnerable {
                timer: 1.45,
                from_roll: false,
            });
            sfx_writer.write(PlaySfxMessage::with_volume(SfxKind::BossRoar, 1.0));
            shake_writer.write(CameraShakeMessage {
                trauma: 0.78,
                direction: Vec2::Y,
            });
            boss_msg.write(BossEncounterMessage {
                boss: ActiveBoss::Vaelor,
                started: true,
                phase: 2,
            });
            banner_writer.write(BannerMessage {
                text: "THE CINDERS AWAKEN".into(),
                subtitle: Some("VAELOR KINDLES THE SANCTUM BRAZIERS".into()),
                color: Color::srgb(1.0, 0.58, 0.18),
                duration: 2.6,
            });

            // Ignite all 8 High Belfry Boss Arena Braziers!
            let mut idx = 0.0f32;
            for (be, btf, mut brazier, _bsprite) in &mut braziers_q {
                if brazier.boss == ActiveBoss::Vaelor && !brazier.lit {
                    brazier.lit = true;
                    let bpos = btf.translation.truncate();
                    commands.entity(be).insert(PropCycleAnim {
                        start_index: 8,
                        frame_count: 4,
                        fps: 8.5,
                        timer: 0.0,
                        frame: (idx as usize) % 4,
                    });
                    let aura_e = spawn_torch_aura(
                        &mut commands,
                        pools.quad_mesh.clone(),
                        &mut aura_mats,
                        bpos + Vec2::Y * 8.0,
                        110.0,
                        LinearRgba::new(1.0, 0.45, 0.14, 0.48),
                        1.45,
                        idx * 1.1,
                    );
                    commands.entity(aura_e).insert(VaelorBrazierAura);
                    vfx_writer.write(SpawnVfxMessage {
                        kind: VfxKind::FirePillar,
                        position: bpos,
                        direction: Vec2::Y,
                        scale: 1.1,
                        count: 1,
                    });
                    idx += 1.0;
                }
            }
            continue;
        }

        // Phase 2 ambient cinder aura embers (throttled cleanly with Local accumulator)
        if ai.phase == 2 {
            *ember_accum += dt;
            if *ember_accum >= 0.22 {
                *ember_accum = 0.0;
                vfx_writer.write(SpawnVfxMessage {
                    kind: VfxKind::EmberBurst,
                    position: pos + Vec2::Y * 8.0,
                    direction: Vec2::Y,
                    scale: 0.65,
                    count: 1,
                });
            }
        }

        // Staggered / Riposteable state (immune only during active PhaseTransition eruption)
        let in_transition = ai.current_move == VaelorMove::PhaseTransition
            && matches!(ai.state, EnemyAiState::Windup | EnemyAiState::AttackActive);
        if poise.is_staggered() && !in_transition {
            vel.0 = Vec2::ZERO;
            ai.state = EnemyAiState::Staggered;
            anim.play(0, 6, 3.0, true);
            continue;
        } else if ai.state == EnemyAiState::Staggered {
            ai.state = EnemyAiState::Chase;
            ai.attack_cooldown = 0.6;
        }

        ai.attack_cooldown = (ai.attack_cooldown - dt).max(0.0);

        match ai.state {
            EnemyAiState::Idle | EnemyAiState::Patrol | EnemyAiState::Chase | EnemyAiState::Strafe => {
                facing.0 = dir_to_player;
                let move_speed = if ai.phase == 2 { 102.0 } else { 82.0 };

                if ai.attack_cooldown <= 0.0 && dist < 245.0 {
                    // Pick move based on distance, phase, and rotation pattern for engaging rhythm
                    let chosen = choose_vaelor_move(dist, ai.phase, ai.pattern_index);
                    ai.pattern_index = ai.pattern_index.wrapping_add(1);
                    ai.current_move = chosen;
                    ai.state = EnemyAiState::Windup;
                    ai.hit_spawned = false;
                    ai.second_hit_spawned = false;
                    ai.dash_dir = dir_to_player;
                    ai.afterimage_accum = 0.0;

                    let (row, windup, fps) = match chosen {
                        VaelorMove::CenserCombo => (2, if ai.phase == 2 { 0.42 } else { 0.50 }, 9.5),
                        VaelorMove::Thrust => (3, if ai.phase == 2 { 0.46 } else { 0.56 }, 9.5),
                        VaelorMove::OverheadSlam => (4, 0.68, 8.0),
                        VaelorMove::DashCleave => (6, 0.36, 11.0),
                        VaelorMove::FireWave => (7, 0.62, 8.5),
                        VaelorMove::PhaseTransition => (5, 1.45, 6.0),
                    };
                    ai.state_timer = windup;
                    anim.force_play(row, 8, fps, false);
                    vel.0 = Vec2::ZERO;
                } else if dist > 95.0 {
                    vel.0 = dir_to_player * move_speed;
                    anim.play(1, 6, if ai.phase == 2 { 10.5 } else { 8.5 }, true);
                } else {
                    // Menacing Souls boss circle-strafe while awaiting cooldown
                    let perp = Vec2::new(-dir_to_player.y, dir_to_player.x) * ai.strafe_dir;
                    vel.0 = perp * (move_speed * 0.55);
                    anim.play(1, 6, 7.0, true);
                }
            }

            EnemyAiState::Windup => {
                ai.state_timer -= dt;
                if ai.current_move != VaelorMove::PhaseTransition && ai.state_timer > 0.14 {
                    facing.0 = dir_to_player;
                    ai.dash_dir = dir_to_player;
                }
                vel.0 = Vec2::ZERO;

                if ai.state_timer <= 0.0 {
                    ai.state = EnemyAiState::AttackActive;
                    ai.state_timer = match ai.current_move {
                        VaelorMove::CenserCombo => 0.46,
                        VaelorMove::Thrust => 0.28,
                        VaelorMove::OverheadSlam => 0.26,
                        VaelorMove::DashCleave => 0.36,
                        VaelorMove::FireWave => 0.32,
                        VaelorMove::PhaseTransition => 0.30,
                    };
                }
            }

            EnemyAiState::AttackActive => {
                ai.state_timer -= dt;
                let dir = ai.dash_dir.normalize_or_zero();
                let is_p2 = ai.phase == 2;

                match ai.current_move {
                    VaelorMove::PhaseTransition => {
                        vel.0 = Vec2::ZERO;
                        if !ai.hit_spawned {
                            ai.hit_spawned = true;
                            commands.spawn((
                                ActiveHitbox {
                                    owner: entity,
                                    faction: Faction::Enemy,
                                    offset: Vec2::ZERO,
                                    radius: 112.0,
                                    damage: 24.0,
                                    poise_damage: 45.0,
                                    knockback: 260.0,
                                    parryable: false,
                                    heavy: true,
                                    is_fire: true,
                                    timer: 0.14,
                                    already_hit: Vec::new(),
                                },
                                WorldEntity,
                            ));
                            vfx_writer.write(SpawnVfxMessage {
                                kind: VfxKind::ShockwaveRing,
                                position: pos,
                                direction: Vec2::Y,
                                scale: 2.3,
                                count: 1,
                            });
                            vfx_writer.write(SpawnVfxMessage {
                                kind: VfxKind::FirePillar,
                                position: pos,
                                direction: Vec2::Y,
                                scale: 1.8,
                                count: 1,
                            });
                            sfx_writer.write(PlaySfxMessage::with_volume(SfxKind::FireWave, 0.95));
                        }
                    }

                    VaelorMove::CenserCombo => {
                        // Two-hit sweeping censer combo!
                        vel.0 = dir * 95.0;
                        if !ai.hit_spawned {
                            ai.hit_spawned = true;
                            spawn_vaelor_melee(
                                &mut commands,
                                entity,
                                dir * 34.0,
                                48.0,
                                28.0,
                                28.0,
                                150.0,
                                true,
                                false,
                                is_p2,
                            );
                            vfx_writer.write(SpawnVfxMessage {
                                kind: if is_p2 { VfxKind::SlashFire } else { VfxKind::SlashCrimson },
                                position: pos + dir * 28.0,
                                direction: dir,
                                scale: 1.55,
                                count: 1,
                            });
                            sfx_writer.write(PlaySfxMessage::new(SfxKind::SwordHeavy));
                        } else if !ai.second_hit_spawned && ai.state_timer <= 0.22 {
                            ai.second_hit_spawned = true;
                            let follow_dir = dir_to_player;
                            facing.0 = follow_dir;
                            spawn_vaelor_melee(
                                &mut commands,
                                entity,
                                follow_dir * 38.0,
                                52.0,
                                if is_p2 { 34.0 } else { 30.0 },
                                32.0,
                                185.0,
                                true,
                                is_p2,
                                is_p2,
                            );
                            vfx_writer.write(SpawnVfxMessage {
                                kind: if is_p2 { VfxKind::SlashFire } else { VfxKind::SlashCrimson },
                                position: pos + follow_dir * 30.0,
                                direction: -follow_dir,
                                scale: 1.65,
                                count: 1,
                            });
                            sfx_writer.write(PlaySfxMessage::new(SfxKind::SwordHeavy));
                        }
                    }

                    VaelorMove::Thrust => {
                        vel.0 = dir * 270.0;
                        if !ai.hit_spawned {
                            ai.hit_spawned = true;
                            spawn_vaelor_melee(
                                &mut commands,
                                entity,
                                dir * 46.0,
                                34.0,
                                38.0,
                                40.0,
                                220.0,
                                true,
                                true,
                                is_p2,
                            );
                            vfx_writer.write(SpawnVfxMessage {
                                kind: if is_p2 { VfxKind::SlashFire } else { VfxKind::SlashHeavy },
                                position: pos + dir * 40.0,
                                direction: dir,
                                scale: 1.5,
                                count: 1,
                            });
                            sfx_writer.write(PlaySfxMessage::with_volume(SfxKind::SwordHeavy, 0.9));
                        }
                    }

                    VaelorMove::OverheadSlam => {
                        vel.0 = dir * 65.0;
                        if !ai.hit_spawned {
                            ai.hit_spawned = true;
                            let impact_pos = pos + dir * 36.0;
                            spawn_vaelor_melee(
                                &mut commands,
                                entity,
                                dir * 36.0,
                                56.0,
                                if is_p2 { 46.0 } else { 42.0 },
                                55.0,
                                240.0,
                                true,
                                true,
                                true,
                            );
                            vfx_writer.write(SpawnVfxMessage {
                                kind: VfxKind::ShockwaveRing,
                                position: impact_pos,
                                direction: dir,
                                scale: if is_p2 { 1.9 } else { 1.45 },
                                count: 1,
                            });
                            if is_p2 {
                                vfx_writer.write(SpawnVfxMessage {
                                    kind: VfxKind::FirePillar,
                                    position: impact_pos,
                                    direction: Vec2::Y,
                                    scale: 1.35,
                                    count: 1,
                                });
                            }
                            sfx_writer.write(PlaySfxMessage::with_volume(SfxKind::HitHeavy, 0.95));
                            shake_writer.write(CameraShakeMessage {
                                trauma: 0.58,
                                direction: Vec2::NEG_Y,
                            });
                        }
                    }

                    VaelorMove::DashCleave => {
                        vel.0 = dir * 365.0;
                        ai.afterimage_accum += dt;
                        if ai.afterimage_accum >= 0.055 {
                            ai.afterimage_accum = 0.0;
                            vfx_writer.write(SpawnVfxMessage {
                                kind: VfxKind::RollAfterimage,
                                position: pos,
                                direction: dir,
                                scale: 1.5, // signals fiery Vaelor afterimage
                                count: 1,
                            });
                        }
                        if !ai.hit_spawned {
                            ai.hit_spawned = true;
                            spawn_vaelor_melee(
                                &mut commands,
                                entity,
                                dir * 34.0,
                                52.0,
                                36.0,
                                38.0,
                                210.0,
                                true,
                                true,
                                true,
                            );
                            vfx_writer.write(SpawnVfxMessage {
                                kind: VfxKind::SlashFire,
                                position: pos + dir * 24.0,
                                direction: dir,
                                scale: 1.8,
                                count: 1,
                            });
                            sfx_writer.write(PlaySfxMessage::with_volume(SfxKind::FireWave, 0.85));
                            shake_writer.write(CameraShakeMessage {
                                trauma: 0.42,
                                direction: dir,
                            });
                        }
                    }

                    VaelorMove::FireWave => {
                        vel.0 = Vec2::ZERO;
                        if !ai.hit_spawned {
                            ai.hit_spawned = true;
                            // Launch 3-way fan of blazing Cinder Fire Waves + shockwave!
                            let base_angle = dir.y.atan2(dir.x);
                            for offset_deg in [-22.0f32, 0.0, 22.0] {
                                let wave_dir = Vec2::from_angle(base_angle + offset_deg.to_radians());
                                commands.spawn((
                                    Sprite {
                                        image: assets.particles_image.clone(),
                                        texture_atlas: Some(TextureAtlas {
                                            layout: assets.particles_layout.clone(),
                                            index: 0,
                                        }),
                                        color: Color::linear_rgba(3.2, 1.35, 0.28, 1.0),
                                        ..default()
                                    },
                                    Transform::from_xyz(
                                        pos.x + wave_dir.x * 26.0,
                                        pos.y + wave_dir.y * 26.0,
                                        Z_PROJECTILE,
                                    )
                                    .with_scale(Vec3::splat(2.1)),
                                    Projectile {
                                        owner: entity,
                                        faction: Faction::Enemy,
                                        velocity: wave_dir * 235.0,
                                        homing_strength: 0.0,
                                        damage: 30.0,
                                        poise_damage: 32.0,
                                        knockback: 180.0,
                                        radius: 15.0,
                                        lifetime: 1.85,
                                        kind: ProjectileKind::CinderFireWave,
                                        trail_timer: 0.0,
                                    },
                                    WorldEntity,
                                ));
                            }
                            vfx_writer.write(SpawnVfxMessage {
                                kind: VfxKind::ShockwaveRing,
                                position: pos,
                                direction: dir,
                                scale: 1.75,
                                count: 1,
                            });
                            vfx_writer.write(SpawnVfxMessage {
                                kind: VfxKind::FirePillar,
                                position: pos + dir * 28.0,
                                direction: Vec2::Y,
                                scale: 1.3,
                                count: 1,
                            });
                            sfx_writer.write(PlaySfxMessage::with_volume(SfxKind::FireWave, 0.95));
                            shake_writer.write(CameraShakeMessage {
                                trauma: 0.52,
                                direction: dir,
                            });
                        }
                    }
                }

                if ai.state_timer <= 0.0 {
                    ai.state = EnemyAiState::Recover;
                    ai.state_timer = match ai.current_move {
                        VaelorMove::OverheadSlam => 0.88,
                        VaelorMove::FireWave => 0.78,
                        VaelorMove::DashCleave => 0.68,
                        VaelorMove::PhaseTransition => 0.45,
                        _ => if is_p2 { 0.56 } else { 0.72 },
                    };
                    ai.strafe_dir = -ai.strafe_dir;
                }
            }

            EnemyAiState::Recover | EnemyAiState::Hurt => {
                vel.0 = Vec2::ZERO;
                ai.state_timer -= dt;
                if ai.state_timer <= 0.0 {
                    ai.state = EnemyAiState::Chase;
                    ai.attack_cooldown = if ai.phase == 2 { 0.65 } else { 0.95 };
                }
            }

            EnemyAiState::Staggered | EnemyAiState::Dead => {}
        }

        if facing.0.x.abs() > 0.05 {
            sprite.flip_x = facing.0.x < 0.0;
        }
    }
}

fn choose_vaelor_move(dist: f32, phase: u8, pattern_idx: usize) -> VaelorMove {
    if phase == 2 {
        if dist > 155.0 {
            if pattern_idx % 2 == 0 {
                VaelorMove::DashCleave
            } else {
                VaelorMove::FireWave
            }
        } else {
            match pattern_idx % 5 {
                0 => VaelorMove::CenserCombo,
                1 => VaelorMove::DashCleave,
                2 => VaelorMove::OverheadSlam,
                3 => VaelorMove::FireWave,
                _ => VaelorMove::Thrust,
            }
        }
    } else if dist > 130.0 {
        VaelorMove::Thrust
    } else {
        match pattern_idx % 3 {
            0 => VaelorMove::CenserCombo,
            1 => VaelorMove::OverheadSlam,
            _ => VaelorMove::Thrust,
        }
    }
}

#[allow(clippy::too_many_arguments)]
fn spawn_vaelor_melee(
    commands: &mut Commands,
    owner: Entity,
    offset: Vec2,
    radius: f32,
    damage: f32,
    poise_damage: f32,
    knockback: f32,
    parryable: bool,
    heavy: bool,
    is_fire: bool,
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
            is_fire,
            timer: 0.14,
            already_hit: Vec::with_capacity(2),
        },
        WorldEntity,
    ));
}
