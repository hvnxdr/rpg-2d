//! Core Dark Souls combat engine:
//! - Input buffering (160ms), stamina management, exhaustion, deliberate commit swings
//! - 3-hit light combo, charged heavy thrust, i-frame dodge roll with afterimages
//! - Shield block, timed parry + critical riposte, Estus Flask, target lock-on
//! - O(1) SpatialHash melee hitboxes & projectiles, poise/stagger, hitstop, death & bloodstain

use std::f32::consts::FRAC_PI_2;

use bevy::ecs::system::SystemParam;
use bevy::prelude::*;
use bevy::window::PrimaryWindow;
use crate::camera::MainCamera;
use crate::shared::*;
use crate::spatial::SpatialHash;

#[derive(SystemParam)]
struct CombatWriters<'w> {
    vfx: MessageWriter<'w, SpawnVfxMessage>,
    sfx: MessageWriter<'w, PlaySfxMessage>,
    shake: MessageWriter<'w, CameraShakeMessage>,
    hitstop: MessageWriter<'w, HitstopMessage>,
    damage: MessageWriter<'w, DamageMessage>,
}

/// Exponentially damps `current` toward `target` smoothly regardless of framerate.
#[inline]
fn damp_vec2(current: Vec2, target: Vec2, rate: f32, dt: f32) -> Vec2 {
    if rate <= 0.01 {
        return target;
    }
    let alpha = 1.0 - (-rate * dt).exp();
    current.lerp(target, alpha)
}

/// Resolves the player's combat aim direction (attacks, block, parry) according to the active `AimMode`.
pub fn resolve_combat_aim_dir(
    mode: AimMode,
    cursor_active: bool,
    mouse_aim_dir: Vec2,
    raw_cursor_dir: Vec2,
    lock_dir: Option<Vec2>,
    move_input: Vec2,
    fallback_facing: Vec2,
) -> Vec2 {
    let valid = |v: Vec2| (v.length_squared() > 0.01).then(|| v.normalize());
    let valid_lock = lock_dir.and_then(valid);
    let valid_move = valid(move_input);
    let valid_mouse_mag = if cursor_active { valid(mouse_aim_dir) } else { None };
    let valid_mouse_raw = if cursor_active { valid(raw_cursor_dir) } else { None };
    let fallback = valid(fallback_facing).unwrap_or(Vec2::X);

    match mode {
        AimMode::MoveFacing => valid_lock.or(valid_move).unwrap_or(fallback),
        AimMode::MouseAim => valid_mouse_raw.or(valid_lock).or(valid_move).unwrap_or(fallback),
        AimMode::MouseMagnet | AimMode::CursorFace => {
            valid_mouse_mag.or(valid_lock).or(valid_move).unwrap_or(fallback)
        }
        AimMode::HybridLockOn => valid_lock.or(valid_mouse_mag).or(valid_move).unwrap_or(fallback),
    }
}

pub struct CombatPlugin;

impl Plugin for CombatPlugin {
    fn build(&self, app: &mut App) {
        app.init_resource::<HitstopState>()
            .add_systems(
                Update,
                (
                    tick_hitstop_system,
                    (
                        update_mouse_aim_state_system,
                        capture_player_input_system,
                        draw_aim_reticle_system,
                    )
                        .chain()
                        .run_if(in_state(GameState::Playing)),
                    update_lock_on_reticle_system.run_if(in_state(GameState::Playing)),
                    emit_ashen_resin_blade_embers_system.run_if(in_state(GameState::Playing)),
                    highlight_riposteable_targets_system.run_if(in_state(GameState::Playing)),
                    update_delayed_health_bars_system,
                ),
            )
            .add_systems(
                FixedUpdate,
                (
                    player_combat_state_machine_system,
                    tick_stamina_and_poise_system,
                    tick_invulnerability_and_riposte_system,
                    resolve_hitboxes_system,
                    update_projectiles_system,
                    apply_damage_messages_system,
                    handle_parry_success_system,
                )
                    .chain()
                    .run_if(in_state(GameState::Playing)),
            );
    }
}

/// Spawns the player knight entity at `pos` with stats synced from `PlayerProgress`.
pub fn spawn_player(
    commands: &mut Commands,
    assets: &GameAssets,
    progress: &PlayerProgress,
    pos: Vec2,
) -> Entity {
    let player_entity = commands
        .spawn((
            (
                Sprite::from_atlas_image(
                    assets.player_image.clone(),
                    TextureAtlas {
                        layout: assets.player_layout.clone(),
                        index: 0,
                    },
                ),
                Transform::from_xyz(pos.x, pos.y, y_sort_z(pos.y)),
                Player,
                Faction::Player,
                WorldEntity,
                Velocity::default(),
                Facing(Vec2::X),
                KnockbackVelocity::default(),
                CircleCollider {
                    radius: PLAYER_RADIUS,
                    solid: true,
                },
                YSorted { foot_offset: -24.0 },
            ),
            (
                Health::new(progress.max_hp()),
                Stamina::new(progress.max_stamina()),
                Poise::new(progress.max_poise()),
                CombatStats {
                    base_damage: progress.base_attack(),
                    defense: 2.0,
                    poise_damage: 18.0,
                    soul_reward: 0,
                },
                Invulnerable::default(),
                InputBuffer::default(),
                PlayerAction::Idle,
                LockOnState::default(),
                SpriteAnimator::new(8, 0, 6, 7.0, true),
            ),
        ))
        .id();

    // Diegetic lock-on reticle (hidden until locked onto a target)
    commands.spawn((
        Sprite::from_atlas_image(
            assets.particles_image.clone(),
            TextureAtlas {
                layout: assets.particles_layout.clone(),
                index: 20,
            },
        ),
        Transform::from_xyz(0.0, 0.0, Z_LOCK_RETICLE).with_scale(Vec3::splat(1.35)),
        Visibility::Hidden,
        LockOnReticle,
        WorldEntity,
    ));

    player_entity
}

fn tick_hitstop_system(
    time: Res<Time>,
    mut hitstop: ResMut<HitstopState>,
    mut reader: MessageReader<HitstopMessage>,
) {
    for msg in reader.read() {
        hitstop.remaining = hitstop.remaining.max(msg.duration);
    }
    if hitstop.remaining > 0.0 {
        hitstop.remaining = (hitstop.remaining - time.delta_secs()).max(0.0);
    }
}

/// Projects the OS cursor into 2D world coordinates, detects KBM vs. Gamepad usage,
/// and computes optional soft cone magnetism toward nearby living enemies.
#[allow(clippy::too_many_arguments)]
fn update_mouse_aim_state_system(
    tuning: Res<TuningConfig>,
    mouse: Res<ButtonInput<MouseButton>>,
    gamepads: Query<&Gamepad>,
    windows: Query<&Window, With<PrimaryWindow>>,
    cam_q: Query<(&Camera, &GlobalTransform), With<MainCamera>>,
    player_q: Query<(&Transform, &Facing), With<Player>>,
    enemies_q: Query<(Entity, &Transform, &Health), (With<Enemy>, Without<Player>)>,
    mut prev_vp: Local<Option<Vec2>>,
    mut mouse_aim: ResMut<MouseAimState>,
) {
    let Ok((player_tf, facing)) = player_q.single() else {
        return;
    };
    let player_pos = player_tf.translation.truncate();

    let mut gp_used = false;
    for gp in &gamepads {
        let lx = gp.get(GamepadAxis::LeftStickX).unwrap_or(0.0);
        let ly = gp.get(GamepadAxis::LeftStickY).unwrap_or(0.0);
        if lx.abs() > 0.25
            || ly.abs() > 0.25
            || gp.just_pressed(GamepadButton::RightTrigger)
            || gp.just_pressed(GamepadButton::RightTrigger2)
            || gp.just_pressed(GamepadButton::South)
            || gp.just_pressed(GamepadButton::East)
        {
            gp_used = true;
        }
    }

    let cursor_vp = windows.single().ok().and_then(|w| w.cursor_position());
    let mouse_moved = match (cursor_vp, *prev_vp) {
        (Some(cur), Some(prev)) => cur.distance_squared(prev) > 0.25,
        (Some(_), None) => true,
        _ => false,
    };
    *prev_vp = cursor_vp;

    let mouse_clicked = mouse.just_pressed(MouseButton::Left)
        || mouse.just_pressed(MouseButton::Right)
        || mouse.just_pressed(MouseButton::Middle);

    if mouse_moved || mouse_clicked {
        mouse_aim.cursor_active = true;
    } else if gp_used {
        mouse_aim.cursor_active = false;
    }

    let world_pos = cursor_vp.and_then(|vp| {
        cam_q
            .single()
            .ok()
            .and_then(|(cam, gtf)| cam.viewport_to_world_2d(gtf, vp).ok())
    });
    mouse_aim.world_pos = world_pos;

    let raw_dir = world_pos
        .map(|wp| (wp - player_pos).normalize_or_zero())
        .filter(|d| d.length_squared() > 0.01)
        .unwrap_or_else(|| facing.0.normalize_or_zero());

    // Soft aim magnetism: gently snaps to the best enemy inside the cursor cone
    let mut magnet_target = None;
    let mut final_dir = raw_dir;
    if tuning.aim_mode.uses_magnetism()
        && mouse_aim.cursor_active
        && raw_dir.length_squared() > 0.01
    {
        let cos_threshold = tuning.aim_magnet_deg.clamp(0.0, 60.0).to_radians().cos();
        let max_range = tuning.aim_magnet_range.max(24.0);
        let mut best: Option<(Entity, Vec2, f32)> = None;
        for (entity, etf, ehp) in &enemies_q {
            if ehp.is_dead() {
                continue;
            }
            let to_enemy = etf.translation.truncate() - player_pos;
            let dist = to_enemy.length();
            if dist < 4.0 || dist > max_range {
                continue;
            }
            let dir_to_enemy = to_enemy / dist;
            let dot = raw_dir.dot(dir_to_enemy);
            if dot >= cos_threshold {
                // Prefer tighter angular match, tie-breaking by closer target
                let score = (1.0 - dot) * 3.0 + (dist / max_range) * 0.35;
                if best.is_none_or(|(_, _, bs)| score < bs) {
                    best = Some((entity, dir_to_enemy, score));
                }
            }
        }
        if let Some((entity, dir, _)) = best {
            magnet_target = Some(entity);
            final_dir = dir;
        }
    }

    mouse_aim.magnet_target = magnet_target;
    mouse_aim.aim_dir = final_dir;
}

/// Captures keyboard, mouse, and gamepad actions into `InputBuffer` and handles lock-on toggle.
#[allow(clippy::too_many_arguments)]
fn capture_player_input_system(
    time: Res<Time>,
    tuning: Res<TuningConfig>,
    mouse_aim: Res<MouseAimState>,
    dev: Res<DevToolsState>,
    keys: Res<ButtonInput<KeyCode>>,
    mouse: Res<ButtonInput<MouseButton>>,
    gamepads: Query<&Gamepad>,
    mut player_q: Query<(&Transform, &mut InputBuffer, &mut LockOnState), With<Player>>,
    enemies_q: Query<(Entity, &Transform, &Health), (With<Enemy>, Without<Player>)>,
) {
    let Ok((player_tf, mut buffer, mut lock_on)) = player_q.single_mut() else {
        return;
    };

    if buffer.timer > 0.0 {
        buffer.timer -= time.delta_secs();
        if buffer.timer <= 0.0 {
            buffer.action = None;
            buffer.move_dir = Vec2::ZERO;
        }
    }

    if dev.drawer_open {
        return;
    }

    let move_dir = read_move_vector(&keys, &gamepads);

    let shift_held = keys.pressed(KeyCode::ShiftLeft) || keys.pressed(KeyCode::ShiftRight);
    let mut gp_light = false;
    let mut gp_heavy = false;
    let mut gp_roll = false;
    let mut gp_parry = false;
    let mut gp_estus = false;
    let mut gp_lock = false;

    for gp in &gamepads {
        gp_light |= gp.just_pressed(GamepadButton::RightTrigger);
        gp_heavy |= gp.just_pressed(GamepadButton::RightTrigger2);
        gp_roll |= gp.just_pressed(GamepadButton::East) || gp.just_pressed(GamepadButton::South);
        gp_parry |= gp.just_pressed(GamepadButton::LeftTrigger2);
        gp_estus |= gp.just_pressed(GamepadButton::West);
        gp_lock |= gp.just_pressed(GamepadButton::RightThumb);
    }

    let heavy_pressed =
        (mouse.just_pressed(MouseButton::Left) && shift_held)
            || keys.just_pressed(KeyCode::KeyK)
            || gp_heavy;
    let light_pressed =
        (mouse.just_pressed(MouseButton::Left) && !shift_held)
            || keys.just_pressed(KeyCode::KeyJ)
            || gp_light;
    let roll_pressed = keys.just_pressed(KeyCode::Space) || gp_roll;
    let parry_pressed =
        keys.just_pressed(KeyCode::KeyQ) || keys.just_pressed(KeyCode::KeyF) || gp_parry;
    let estus_pressed = keys.just_pressed(KeyCode::KeyR) || gp_estus;
    let lock_pressed =
        keys.just_pressed(KeyCode::Tab) || mouse.just_pressed(MouseButton::Middle) || gp_lock;

    let buf_window = tuning.input_buffer_window.max(0.02);
    if parry_pressed {
        buffer.push(BufferedInput::Parry, buf_window, move_dir);
    } else if roll_pressed {
        buffer.push(BufferedInput::Roll, buf_window, move_dir);
    } else if heavy_pressed {
        buffer.push(BufferedInput::HeavyAttack, buf_window, move_dir);
    } else if light_pressed {
        buffer.push(BufferedInput::LightAttack, buf_window, move_dir);
    } else if estus_pressed {
        buffer.push(BufferedInput::Estus, buf_window, move_dir);
    }

    // Lock-on validation & toggle
    let player_pos = player_tf.translation.truncate();
    if let Some(target) = lock_on.target {
        let valid = enemies_q.get(target).ok().is_some_and(|(_, tf, hp)| {
            !hp.is_dead() && tf.translation.truncate().distance(player_pos) <= LOCK_ON_BREAK_RANGE
        });
        if !valid {
            lock_on.target = None;
        }
    }

    if lock_pressed {
        if lock_on.target.is_some() {
            lock_on.target = None;
        } else {
            // In mouse aim modes, Tab / MMB locks onto the enemy closest to the mouse cursor!
            let anchor = if tuning.aim_mode.uses_mouse() && mouse_aim.cursor_active {
                mouse_aim.world_pos.unwrap_or(player_pos)
            } else {
                player_pos
            };
            let mut best: Option<(Entity, f32)> = None;
            for (entity, tf, hp) in &enemies_q {
                if hp.is_dead() {
                    continue;
                }
                let epos = tf.translation.truncate();
                if epos.distance(player_pos) > LOCK_ON_RANGE {
                    continue;
                }
                let score_dist = epos.distance(anchor);
                if best.is_none_or(|(_, d)| score_dist < d) {
                    best = Some((entity, score_dist));
                }
            }
            lock_on.target = best.map(|(e, _)| e);
        }
    }
}

fn read_move_vector(keys: &ButtonInput<KeyCode>, gamepads: &Query<&Gamepad>) -> Vec2 {
    let mut v = Vec2::ZERO;
    if keys.pressed(KeyCode::KeyW) || keys.pressed(KeyCode::ArrowUp) {
        v.y += 1.0;
    }
    if keys.pressed(KeyCode::KeyS) || keys.pressed(KeyCode::ArrowDown) {
        v.y -= 1.0;
    }
    if keys.pressed(KeyCode::KeyA) || keys.pressed(KeyCode::ArrowLeft) {
        v.x -= 1.0;
    }
    if keys.pressed(KeyCode::KeyD) || keys.pressed(KeyCode::ArrowRight) {
        v.x += 1.0;
    }
    for gp in gamepads {
        let lx = gp.get(GamepadAxis::LeftStickX).unwrap_or(0.0);
        let ly = gp.get(GamepadAxis::LeftStickY).unwrap_or(0.0);
        if lx.abs() > 0.18 || ly.abs() > 0.18 {
            v += Vec2::new(lx, ly);
        }
    }
    if v.length_squared() > 1.0 {
        v.normalize()
    } else {
        v
    }
}

#[allow(clippy::too_many_arguments)]
fn player_combat_state_machine_system(
    mut commands: Commands,
    time: Res<Time>,
    tuning: Res<TuningConfig>,
    mouse_aim: Res<MouseAimState>,
    dev: Res<DevToolsState>,
    hitstop: Res<HitstopState>,
    keys: Res<ButtonInput<KeyCode>>,
    mouse: Res<ButtonInput<MouseButton>>,
    gamepads: Query<&Gamepad>,
    mut progress: ResMut<PlayerProgress>,
    mut next_state: ResMut<NextState<GameState>>,
    mut writers: CombatWriters,
    mut player_q: Query<
        (
            Entity,
            &Transform,
            &mut Velocity,
            &mut Facing,
            &mut Health,
            &mut Stamina,
            &CombatStats,
            &mut Invulnerable,
            &mut InputBuffer,
            &mut PlayerAction,
            &LockOnState,
            &mut SpriteAnimator,
            &mut Sprite,
        ),
        With<Player>,
    >,
    targets_q: Query<(Entity, &Transform, &Health, Option<&Riposteable>), (With<Enemy>, Without<Player>)>,
) {
    let vfx_writer = &mut writers.vfx;
    let sfx_writer = &mut writers.sfx;
    let shake_writer = &mut writers.shake;
    let hitstop_writer = &mut writers.hitstop;
    let damage_writer = &mut writers.damage;
    if hitstop.remaining > 0.0 {
        return;
    }
    let dt = time.delta_secs().min(0.05);
    progress.run_time_secs += dt;

    let Ok((
        player_entity,
        tf,
        mut vel,
        mut facing,
        mut hp,
        mut stamina,
        stats,
        mut invuln,
        mut buffer,
        mut action,
        lock_on,
        mut anim,
        mut sprite,
    )) = player_q.single_mut()
    else {
        return;
    };

    let pos = tf.translation.truncate();
    let move_input = if dev.drawer_open {
        Vec2::ZERO
    } else {
        read_move_vector(&keys, &gamepads)
    };
    let mut gp_block = false;
    let mut gp_sprint = false;
    if !dev.drawer_open {
        for gp in &gamepads {
            gp_block |= gp.pressed(GamepadButton::LeftTrigger);
            gp_sprint |= gp.pressed(GamepadButton::East);
        }
    }
    let block_held = !dev.drawer_open
        && (mouse.pressed(MouseButton::Right) || keys.pressed(KeyCode::KeyL) || gp_block);
    let sprint_held = !dev.drawer_open
        && (keys.pressed(KeyCode::ShiftLeft) || keys.pressed(KeyCode::ShiftRight) || gp_sprint)
        && move_input.length_squared() > 0.1
        && stamina.can_spend();

    // Update locked-on and mouse combat aim vectors
    let lock_dir = lock_on.target.and_then(|t| {
        targets_q
            .get(t)
            .ok()
            .map(|(_, ttf, _, _)| (ttf.translation.truncate() - pos).normalize_or_zero())
    });
    let raw_cursor_dir = mouse_aim
        .world_pos
        .map(|wp| (wp - pos).normalize_or_zero())
        .unwrap_or(Vec2::ZERO);
    let combat_aim_dir = resolve_combat_aim_dir(
        tuning.aim_mode,
        mouse_aim.cursor_active,
        mouse_aim.aim_dir,
        raw_cursor_dir,
        lock_dir,
        move_input,
        facing.0,
    );
    let standing_roll_fallback = if tuning.aim_mode.uses_mouse() && mouse_aim.cursor_active {
        combat_aim_dir
    } else {
        facing.0
    };

    // Helper: check for nearby Riposteable enemy when pressing light attack
    let find_riposte_target = || -> Option<(Entity, Vec2)> {
        let mut best: Option<(Entity, Vec2, f32)> = None;
        for (e, etf, ehp, rip) in &targets_q {
            if ehp.is_dead() || rip.is_none() {
                continue;
            }
            let epos = etf.translation.truncate();
            let d = epos.distance(pos);
            if d <= tuning.riposte_range && best.is_none_or(|(_, _, bd)| d < bd) {
                best = Some((e, epos, d));
            }
        }
        best.map(|(e, p, _)| (e, p))
    };

    // Determine if we can accept a new buffered action right now
    let mut next_action: Option<PlayerAction> = None;

    match action.clone() {
        PlayerAction::Dead { mut elapsed } => {
            vel.0 = Vec2::ZERO;
            elapsed += dt;
            anim.play(11, 6, 8.0, false);
            *action = PlayerAction::Dead { elapsed };
            if elapsed >= 1.35 {
                next_state.set(GameState::Dead);
            }
            return;
        }

        PlayerAction::Hurt { mut timer } => {
            vel.0 = Vec2::ZERO;
            timer -= dt;
            anim.play(10, 4, 12.0, false);
            if timer <= 0.0 {
                *action = PlayerAction::Idle;
            } else {
                *action = PlayerAction::Hurt { timer };
            }
        }

        PlayerAction::Rolling {
            dir,
            mut elapsed,
            duration,
            mut afterimage_accum,
        } => {
            elapsed += dt;
            afterimage_accum += dt;

            // Smooth velocity curve: burst out fast, settle smoothly at recovery
            let t = (elapsed / duration).clamp(0.0, 1.0);
            let speed_mult = if t < 0.72 { 1.0 } else { 0.35 };
            vel.0 = dir * tuning.player_roll_speed * speed_mult;

            // Exact Souls i-frames window
            if elapsed >= tuning.player_roll_iframe_start && elapsed <= tuning.player_roll_iframe_end {
                invuln.timer = invuln.timer.max(0.03);
                invuln.from_roll = true;
            }

            // Ghost afterimages during i-frames
            if afterimage_accum >= 0.075 && t < 0.75 {
                afterimage_accum = 0.0;
                vfx_writer.write(SpawnVfxMessage {
                    kind: VfxKind::RollAfterimage,
                    position: pos,
                    direction: dir,
                    scale: 1.0,
                    count: 1,
                });
            }

            // Allow snappy Souls roll-attack cancel in late roll recovery (re-aimed via active AimMode!)
            if t >= 0.72 {
                if let Some(BufferedInput::LightAttack) = buffer.action {
                    if stamina.can_spend() {
                        buffer.take();
                        let attack_dir = if tuning.aim_mode.uses_mouse() && mouse_aim.cursor_active {
                            combat_aim_dir
                        } else {
                            lock_dir
                                .filter(|d| d.length_squared() > 0.01)
                                .unwrap_or(dir)
                        };
                        next_action = Some(start_attack(
                            2,
                            false,
                            attack_dir,
                            &tuning,
                            &mut stamina,
                            &mut anim,
                            &mut facing,
                        ));
                    }
                }
            }

            if let Some(na) = next_action.take() {
                *action = na;
            } else if elapsed >= duration {
                *action = PlayerAction::Idle;
            } else {
                *action = PlayerAction::Rolling {
                    dir,
                    elapsed,
                    duration,
                    afterimage_accum,
                };
            }
        }

        PlayerAction::Attacking {
            combo_step,
            heavy,
            mut elapsed,
            duration,
            active_start,
            mut hit_spawned,
            mut combo_window_open,
            lunge_dir,
        } => {
            elapsed += dt;
            let t = (elapsed / duration).clamp(0.0, 1.0);

            // Controlled forward step during windup/strike with smooth momentum decay in recovery
            if elapsed >= active_start - 0.05 && elapsed <= active_start + 0.10 {
                let lunge_spd = if heavy { 175.0 } else { 115.0 };
                vel.0 = damp_vec2(vel.0, lunge_dir * lunge_spd, 28.0, dt);
            } else {
                vel.0 = damp_vec2(vel.0, Vec2::ZERO, tuning.velocity_damping, dt);
            }

            // Spawn active hitbox + weapon slash VFX + audio on exact active frame
            if !hit_spawned && elapsed >= active_start {
                hit_spawned = true;
                let dmg_mult = if heavy {
                    tuning.heavy_damage_mult
                } else if combo_step == 3 {
                    1.35 * tuning.light_damage_mult
                } else if combo_step == 2 {
                    1.08 * tuning.light_damage_mult
                } else {
                    tuning.light_damage_mult
                };
                let poise_mult = if heavy {
                    2.1
                } else if combo_step == 3 {
                    1.55
                } else {
                    1.0
                };
                let reach = if heavy { 30.0 } else { 25.0 };
                let radius = if heavy { 26.0 } else if combo_step == 3 { 28.0 } else { 24.0 };

                commands.spawn((
                    ActiveHitbox {
                        owner: player_entity,
                        faction: Faction::Player,
                        offset: lunge_dir * reach,
                        radius,
                        damage: stats.base_damage * dmg_mult,
                        poise_damage: stats.poise_damage * poise_mult,
                        knockback: if heavy || combo_step == 3 { 210.0 } else { 115.0 },
                        parryable: false,
                        heavy: heavy || combo_step == 3,
                        is_fire: progress.has_ashen_resin,
                        timer: 0.11,
                        already_hit: Vec::with_capacity(4),
                    },
                    WorldEntity,
                ));

                let slash_kind = if progress.has_ashen_resin && (heavy || combo_step == 3) {
                    VfxKind::SlashFire
                } else if heavy || combo_step == 3 {
                    VfxKind::SlashHeavy
                } else {
                    VfxKind::SlashLight
                };
                vfx_writer.write(SpawnVfxMessage {
                    kind: slash_kind,
                    position: pos + lunge_dir * 20.0,
                    direction: lunge_dir,
                    scale: if heavy { 1.25 } else { 1.05 },
                    count: 1,
                });
                sfx_writer.write(PlaySfxMessage::new(if heavy {
                    SfxKind::SwordHeavy
                } else if combo_step % 2 == 1 {
                    SfxKind::SwordSwing1
                } else {
                    SfxKind::SwordSwing2
                }));
            }

            // Open combo / roll / parry / block cancel window in late recovery
            let cancel_ratio = tuning.attack_cancel_ratio.clamp(0.35, 0.90);
            if t >= cancel_ratio {
                combo_window_open = true;
            }

            if combo_window_open {
                if let Some(BufferedInput::Roll) = buffer.action {
                    if stamina.can_spend() {
                        buffer.take();
                        next_action = Some(start_roll(
                            &tuning,
                            &mut stamina,
                            &mut anim,
                            &mut facing,
                            move_input,
                            buffer.move_dir,
                            standing_roll_fallback,
                            sfx_writer,
                            vfx_writer,
                            pos,
                        ));
                    }
                } else if let Some(BufferedInput::Parry) = buffer.action {
                    if stamina.can_spend() {
                        buffer.take();
                        facing.0 = combat_aim_dir;
                        stamina.consume(
                            tuning.stamina_cost_parry,
                            tuning.stamina_regen_delay,
                            tuning.stamina_exhausted_delay,
                        );
                        anim.force_play(8, 5, 13.0, false);
                        sfx_writer.write(PlaySfxMessage::new(SfxKind::SwordSwing2));
                        next_action = Some(PlayerAction::Parrying {
                            elapsed: 0.0,
                            duration: tuning.parry_duration,
                        });
                    }
                } else if !heavy && combo_step < 3 {
                    if let Some(BufferedInput::LightAttack) = buffer.action {
                        if stamina.can_spend() {
                            buffer.take();
                            next_action = Some(start_attack(
                                combo_step + 1,
                                false,
                                combat_aim_dir,
                                &tuning,
                                &mut stamina,
                                &mut anim,
                                &mut facing,
                            ));
                        }
                    } else if let Some(BufferedInput::HeavyAttack) = buffer.action {
                        if stamina.can_spend() {
                            buffer.take();
                            next_action = Some(start_attack(
                                1,
                                true,
                                combat_aim_dir,
                                &tuning,
                                &mut stamina,
                                &mut anim,
                                &mut facing,
                            ));
                        }
                    }
                }

                // Allow raising shield smoothly out of late recovery
                if next_action.is_none()
                    && block_held
                    && stamina.exhausted_timer <= 0.0
                    && t >= (cancel_ratio + 0.08).min(0.85)
                {
                    facing.0 = combat_aim_dir;
                    anim.play(7, 4, 6.0, true);
                    next_action = Some(PlayerAction::Blocking);
                }
            }

            if let Some(na) = next_action.take() {
                *action = na;
            } else if elapsed >= duration {
                *action = PlayerAction::Idle;
            } else {
                *action = PlayerAction::Attacking {
                    combo_step,
                    heavy,
                    elapsed,
                    duration,
                    active_start,
                    hit_spawned,
                    combo_window_open,
                    lunge_dir,
                };
            }
        }

        PlayerAction::Parrying {
            mut elapsed,
            duration,
        } => {
            vel.0 = Vec2::ZERO;
            elapsed += dt;
            if elapsed >= duration {
                *action = PlayerAction::Idle;
            } else {
                *action = PlayerAction::Parrying { elapsed, duration };
            }
        }

        PlayerAction::Riposting {
            target,
            mut elapsed,
            duration,
            mut strike_done,
        } => {
            vel.0 = Vec2::ZERO;
            invuln.timer = invuln.timer.max(0.08);
            invuln.from_roll = false;
            elapsed += dt;

            if !strike_done && elapsed >= 0.22 {
                strike_done = true;
                if let Ok((_, etf, ehp, _)) = targets_q.get(target) {
                    if !ehp.is_dead() {
                        let epos = etf.translation.truncate();
                        let dir = (epos - pos).normalize_or_zero();
                        damage_writer.write(DamageMessage {
                            target,
                            attacker: Some(player_entity),
                            amount: stats.base_damage * tuning.riposte_damage_mult,
                            poise_damage: 0.0,
                            knockback: dir * 280.0,
                            parryable: false,
                            heavy: true,
                            is_fire: progress.has_ashen_resin,
                        });
                        vfx_writer.write(SpawnVfxMessage {
                            kind: VfxKind::ParryStarburst,
                            position: epos,
                            direction: dir,
                            scale: 1.35,
                            count: 1,
                        });
                        vfx_writer.write(SpawnVfxMessage {
                            kind: VfxKind::BloodBurst,
                            position: epos,
                            direction: dir,
                            scale: 1.4,
                            count: 18,
                        });
                        sfx_writer.write(PlaySfxMessage::with_volume(SfxKind::RiposteImpact, 0.95));
                        shake_writer.write(CameraShakeMessage {
                            trauma: 0.72,
                            direction: dir,
                        });
                        hitstop_writer.write(HitstopMessage {
                            duration: tuning.hitstop_riposte,
                        });
                        commands.entity(target).remove::<Riposteable>();
                    }
                }
            }

            if elapsed >= duration {
                *action = PlayerAction::Idle;
            } else {
                *action = PlayerAction::Riposting {
                    target,
                    elapsed,
                    duration,
                    strike_done,
                };
            }
        }

        PlayerAction::DrinkingEstus {
            mut elapsed,
            duration,
            mut healed,
        } => {
            // Slow walk while drinking Estus (just like DS3!)
            vel.0 = move_input * (tuning.player_walk_speed * 0.32);
            elapsed += dt;
            if !healed && elapsed >= tuning.estus_heal_trigger_time {
                healed = true;
                hp.current = (hp.current + tuning.estus_heal_amount).min(hp.max);
                hp.display_delayed = hp.display_delayed.max(hp.current);
                vfx_writer.write(SpawnVfxMessage {
                    kind: VfxKind::EstusHeal,
                    position: pos + Vec2::Y * 8.0,
                    direction: Vec2::Y,
                    scale: 1.0,
                    count: 18,
                });
                sfx_writer.write(PlaySfxMessage::with_volume(SfxKind::EstusDrink, 0.85));
            }
            if elapsed >= duration {
                *action = PlayerAction::Idle;
            } else {
                *action = PlayerAction::DrinkingEstus {
                    elapsed,
                    duration,
                    healed,
                };
            }
        }

        PlayerAction::Idle | PlayerAction::Moving { .. } | PlayerAction::Blocking => {
            let was_sprinting = matches!(&*action, PlayerAction::Moving { sprinting: true });
            // Check buffered combat actions first!
            if let Some(buffered) = buffer.action {
                let buffered_dir = buffer.move_dir;
                match buffered {
                    BufferedInput::Roll if stamina.can_spend() => {
                        buffer.take();
                        next_action = Some(start_roll(
                            &tuning,
                            &mut stamina,
                            &mut anim,
                            &mut facing,
                            move_input,
                            buffered_dir,
                            standing_roll_fallback,
                            sfx_writer,
                            vfx_writer,
                            pos,
                        ));
                    }
                    BufferedInput::Parry if stamina.can_spend() => {
                        buffer.take();
                        facing.0 = combat_aim_dir;
                        stamina.consume(
                            tuning.stamina_cost_parry,
                            tuning.stamina_regen_delay,
                            tuning.stamina_exhausted_delay,
                        );
                        anim.force_play(8, 5, 13.0, false);
                        sfx_writer.write(PlaySfxMessage::new(SfxKind::SwordSwing2));
                        next_action = Some(PlayerAction::Parrying {
                            elapsed: 0.0,
                            duration: tuning.parry_duration,
                        });
                    }
                    BufferedInput::LightAttack if stamina.can_spend() => {
                        buffer.take();
                        if let Some((rip_target, rip_pos)) = find_riposte_target() {
                            let dir = (rip_pos - pos).normalize_or_zero();
                            if dir.length_squared() > 0.01 {
                                facing.0 = dir;
                            }
                            anim.force_play(6, 8, 15.0, false);
                            sfx_writer.write(PlaySfxMessage::new(SfxKind::SwordHeavy));
                            next_action = Some(PlayerAction::Riposting {
                                target: rip_target,
                                elapsed: 0.0,
                                duration: 0.56,
                                strike_done: false,
                            });
                        } else {
                            // Running attack leaps into a snappy diagonal cleave (combo step 2)
                            let step = if was_sprinting { 2 } else { 1 };
                            next_action = Some(start_attack(
                                step,
                                false,
                                combat_aim_dir,
                                &tuning,
                                &mut stamina,
                                &mut anim,
                                &mut facing,
                            ));
                        }
                    }
                    BufferedInput::HeavyAttack if stamina.can_spend() => {
                        buffer.take();
                        next_action = Some(start_attack(
                            1,
                            true,
                            combat_aim_dir,
                            &tuning,
                            &mut stamina,
                            &mut anim,
                            &mut facing,
                        ));
                    }
                    BufferedInput::Estus => {
                        buffer.take();
                        if progress.estus_charges > 0 && hp.current < hp.max {
                            progress.estus_charges -= 1;
                            anim.force_play(9, 6, 8.5, false);
                            next_action = Some(PlayerAction::DrinkingEstus {
                                elapsed: 0.0,
                                duration: tuning.estus_drink_duration,
                                healed: false,
                            });
                        }
                    }
                    // Keep stamina-gated inputs buffered so they fire on the first frame stamina recovers
                    _ => {}
                }
            }

            if let Some(na) = next_action.take() {
                *action = na;
            } else if block_held && stamina.exhausted_timer <= 0.0 {
                // Shield faces cursor (or locked target) so you can backpedal while guarding!
                facing.0 = combat_aim_dir;
                vel.0 = damp_vec2(vel.0, move_input * tuning.player_block_speed, tuning.move_accel, dt);
                anim.play(7, 4, 6.0, true);
                *action = PlayerAction::Blocking;
            } else if move_input.length_squared() > 0.01 {
                if tuning.aim_mode == AimMode::CursorFace && mouse_aim.cursor_active && !sprint_held {
                    facing.0 = combat_aim_dir;
                } else if let Some(ld) = lock_dir {
                    if ld.length_squared() > 0.01 && !sprint_held {
                        facing.0 = ld;
                    } else {
                        facing.0 = move_input.normalize();
                    }
                } else {
                    facing.0 = move_input.normalize();
                }
                let speed = if sprint_held {
                    stamina.consume(
                        tuning.stamina_cost_sprint_per_sec * dt,
                        0.28,
                        tuning.stamina_exhausted_delay,
                    );
                    tuning.player_sprint_speed
                } else {
                    tuning.player_walk_speed
                };
                vel.0 = damp_vec2(vel.0, move_input * speed, tuning.move_accel, dt);
                anim.play(1, 8, if sprint_held { 14.5 } else { 10.5 }, true);

                // Subtle footstep audio & dust on stride peaks
                if (anim.frame == 2 || anim.frame == 6) && anim.timer < dt * 1.1 {
                    sfx_writer.write(PlaySfxMessage::with_volume(SfxKind::FootstepStone, 0.24));
                    vfx_writer.write(SpawnVfxMessage {
                        kind: VfxKind::FootstepDust,
                        position: pos + Vec2::new(0.0, -18.0),
                        direction: move_input,
                        scale: 0.8,
                        count: 2,
                    });
                }
                *action = PlayerAction::Moving {
                    sprinting: sprint_held,
                };
            } else {
                if tuning.aim_mode == AimMode::CursorFace && mouse_aim.cursor_active {
                    facing.0 = combat_aim_dir;
                } else if let Some(ld) = lock_dir {
                    if ld.length_squared() > 0.01 {
                        facing.0 = ld;
                    }
                }
                vel.0 = damp_vec2(vel.0, Vec2::ZERO, tuning.velocity_damping, dt);
                anim.play(0, 6, 6.5, true);
                *action = PlayerAction::Idle;
            }
        }
    }

    // Flip sprite horizontally cleanly based on facing X
    if facing.0.x.abs() > 0.08 {
        sprite.flip_x = facing.0.x < 0.0;
    }
}

#[allow(clippy::too_many_arguments)]
fn start_roll(
    tuning: &TuningConfig,
    stamina: &mut Stamina,
    anim: &mut SpriteAnimator,
    facing: &mut Facing,
    move_input: Vec2,
    buffered_dir: Vec2,
    standing_fallback: Vec2,
    sfx_writer: &mut MessageWriter<PlaySfxMessage>,
    vfx_writer: &mut MessageWriter<SpawnVfxMessage>,
    pos: Vec2,
) -> PlayerAction {
    let dir = if move_input.length_squared() > 0.01 {
        move_input.normalize()
    } else if buffered_dir.length_squared() > 0.01 {
        buffered_dir.normalize()
    } else {
        standing_fallback.normalize_or_zero()
    };
    let dir = if dir.length_squared() > 0.01 { dir } else { Vec2::X };
    facing.0 = dir;
    stamina.consume(
        tuning.stamina_cost_roll,
        tuning.stamina_regen_delay,
        tuning.stamina_exhausted_delay,
    );
    let dur = tuning.player_roll_duration.max(0.12);
    anim.force_play(2, 6, 6.0 / dur, false);
    sfx_writer.write(PlaySfxMessage::with_volume(SfxKind::RollWhoosh, 0.65));
    vfx_writer.write(SpawnVfxMessage {
        kind: VfxKind::FootstepDust,
        position: pos + Vec2::new(0.0, -16.0),
        direction: dir,
        scale: 1.1,
        count: 5,
    });
    PlayerAction::Rolling {
        dir,
        elapsed: 0.0,
        duration: dur,
        afterimage_accum: 0.0,
    }
}

fn start_attack(
    combo_step: u8,
    heavy: bool,
    dir: Vec2,
    tuning: &TuningConfig,
    stamina: &mut Stamina,
    anim: &mut SpriteAnimator,
    facing: &mut Facing,
) -> PlayerAction {
    let dir = if dir.length_squared() > 0.01 {
        dir.normalize()
    } else {
        Vec2::X
    };
    facing.0 = dir;
    let cost = if heavy {
        tuning.stamina_cost_heavy
    } else {
        tuning.stamina_cost_light
    };
    stamina.consume(
        cost,
        tuning.stamina_regen_delay,
        tuning.stamina_exhausted_delay,
    );

    let (row, frames, duration, active_start) = if heavy {
        (6, 8, 0.58, 0.25)
    } else {
        match combo_step {
            1 => (3, 6, 0.38, 0.13),
            2 => (4, 6, 0.38, 0.13),
            _ => (5, 8, 0.52, 0.20),
        }
    };
    anim.force_play(row, frames, frames as f32 / duration, false);

    PlayerAction::Attacking {
        combo_step,
        heavy,
        elapsed: 0.0,
        duration,
        active_start,
        hit_spawned: false,
        combo_window_open: false,
        lunge_dir: dir,
    }
}

fn tick_stamina_and_poise_system(
    time: Res<Time>,
    tuning: Res<TuningConfig>,
    hitstop: Res<HitstopState>,
    mut stamina_q: Query<(&mut Stamina, Option<&PlayerAction>)>,
    mut poise_q: Query<&mut Poise>,
) {
    if hitstop.remaining > 0.0 {
        return;
    }
    let dt = time.delta_secs().min(0.05);

    for (mut stam, action) in &mut stamina_q {
        if stam.exhausted_timer > 0.0 {
            stam.exhausted_timer = (stam.exhausted_timer - dt).max(0.0);
        }
        if stam.regen_delay > 0.0 {
            stam.regen_delay = (stam.regen_delay - dt).max(0.0);
        } else {
            let mult = if matches!(action, Some(PlayerAction::Blocking)) {
                tuning.stamina_regen_block_mult
            } else {
                1.0
            };
            stam.current = (stam.current + tuning.stamina_regen_per_sec * mult * dt).min(stam.max);
        }
    }

    for mut poise in &mut poise_q {
        if poise.stagger_timer > 0.0 {
            poise.stagger_timer = (poise.stagger_timer - dt).max(0.0);
            if poise.stagger_timer <= 0.0 {
                poise.current = poise.max;
            }
        } else if poise.regen_delay > 0.0 {
            poise.regen_delay = (poise.regen_delay - dt).max(0.0);
        } else if poise.current < poise.max {
            poise.current = (poise.current + 14.0 * dt).min(poise.max);
        }
    }
}

fn tick_invulnerability_and_riposte_system(
    mut commands: Commands,
    time: Res<Time>,
    hitstop: Res<HitstopState>,
    mut invuln_q: Query<&mut Invulnerable>,
    mut riposte_q: Query<(Entity, &mut Riposteable)>,
) {
    if hitstop.remaining > 0.0 {
        return;
    }
    let dt = time.delta_secs().min(0.05);

    for mut inv in &mut invuln_q {
        if inv.timer > 0.0 {
            inv.timer = (inv.timer - dt).max(0.0);
            if inv.timer <= 0.0 {
                inv.from_roll = false;
            }
        }
    }

    for (entity, mut rip) in &mut riposte_q {
        rip.timer -= dt;
        if rip.timer <= 0.0 {
            commands.entity(entity).remove::<Riposteable>();
        }
    }
}

fn resolve_hitboxes_system(
    mut commands: Commands,
    time: Res<Time>,
    hitstop: Res<HitstopState>,
    hash: Res<SpatialHash>,
    mut damage_writer: MessageWriter<DamageMessage>,
    owners_q: Query<(&Transform, Option<&Health>, Option<&Poise>), Without<ActiveHitbox>>,
    mut hitbox_q: Query<(Entity, &mut ActiveHitbox)>,
) {
    if hitstop.remaining > 0.0 {
        return;
    }
    let dt = time.delta_secs().min(0.05);

    for (hb_entity, mut hb) in &mut hitbox_q {
        hb.timer -= dt;
        let Ok((owner_tf, owner_hp, owner_poise)) = owners_q.get(hb.owner) else {
            commands.entity(hb_entity).despawn();
            continue;
        };
        // Immediately cancel hitboxes if owner died or got staggered/parried
        if owner_hp.is_some_and(|h| h.is_dead()) || owner_poise.is_some_and(|p| p.is_staggered()) {
            commands.entity(hb_entity).despawn();
            continue;
        }

        let origin = owner_tf.translation.truncate() + hb.offset;
        hash.query_circle(origin, hb.radius, |entry| {
            if entry.faction == hb.faction || hb.already_hit.contains(&entry.entity) {
                return;
            }
            hb.already_hit.push(entry.entity);
            let kb_dir = (entry.pos - owner_tf.translation.truncate()).normalize_or_zero();
            damage_writer.write(DamageMessage {
                target: entry.entity,
                attacker: Some(hb.owner),
                amount: hb.damage,
                poise_damage: hb.poise_damage,
                knockback: kb_dir * hb.knockback,
                parryable: hb.parryable,
                heavy: hb.heavy,
                is_fire: hb.is_fire,
            });
        });

        if hb.timer <= 0.0 {
            commands.entity(hb_entity).despawn();
        }
    }
}

fn update_projectiles_system(
    mut commands: Commands,
    time: Res<Time>,
    hitstop: Res<HitstopState>,
    grid: Res<WorldCollisionGrid>,
    hash: Res<SpatialHash>,
    player_q: Query<&Transform, (With<Player>, Without<Projectile>)>,
    mut damage_writer: MessageWriter<DamageMessage>,
    mut vfx_writer: MessageWriter<SpawnVfxMessage>,
    mut proj_q: Query<(Entity, &mut Transform, &mut Projectile)>,
) {
    if hitstop.remaining > 0.0 {
        return;
    }
    let dt = time.delta_secs().min(0.05);
    let player_pos = player_q.single().ok().map(|t| t.translation.truncate());

    for (entity, mut tf, mut proj) in &mut proj_q {
        proj.lifetime -= dt;
        if proj.lifetime <= 0.0 {
            commands.entity(entity).despawn();
            continue;
        }

        // Gentle homing for Acolyte dark orbs
        if proj.homing_strength > 0.0 && proj.faction == Faction::Enemy {
            if let Some(target) = player_pos {
                let speed = proj.velocity.length().max(1.0);
                let desired_dir = (target - tf.translation.truncate()).normalize_or_zero();
                let current_dir = proj.velocity / speed;
                let blended = (current_dir + desired_dir * proj.homing_strength * dt).normalize_or_zero();
                proj.velocity = blended * speed;
            }
        }

        let next_pos = tf.translation.truncate() + proj.velocity * dt;
        tf.translation.x = next_pos.x;
        tf.translation.y = next_pos.y;
        tf.translation.z = Z_PROJECTILE;
        tf.rotation = Quat::from_rotation_z(proj.velocity.y.atan2(proj.velocity.x));

        // Trail VFX for dark orbs and cinder fire waves
        proj.trail_timer += dt;
        if proj.trail_timer >= 0.06 {
            proj.trail_timer = 0.0;
            match proj.kind {
                ProjectileKind::DarkOrb => {
                    vfx_writer.write(SpawnVfxMessage {
                        kind: VfxKind::DarkBurst,
                        position: next_pos,
                        direction: -proj.velocity.normalize_or_zero(),
                        scale: 0.35,
                        count: 2,
                    });
                }
                ProjectileKind::CinderFireWave => {
                    vfx_writer.write(SpawnVfxMessage {
                        kind: VfxKind::EmberBurst,
                        position: next_pos,
                        direction: Vec2::Y,
                        scale: 0.75,
                        count: 4,
                    });
                }
                ProjectileKind::CrossbowBolt => {}
            }
        }

        // Wall collision
        if grid.is_world_solid(next_pos) {
            let impact_vfx = match proj.kind {
                ProjectileKind::CrossbowBolt => VfxKind::SteelSparks,
                ProjectileKind::DarkOrb => VfxKind::DarkBurst,
                ProjectileKind::CinderFireWave => VfxKind::FirePillar,
            };
            vfx_writer.write(SpawnVfxMessage {
                kind: impact_vfx,
                position: next_pos,
                direction: -proj.velocity.normalize_or_zero(),
                scale: 0.7,
                count: 6,
            });
            commands.entity(entity).despawn();
            continue;
        }

        // Actor hit detection via SpatialHash
        let mut hit = false;
        hash.query_circle(next_pos, proj.radius, |entry| {
            if hit || entry.faction == proj.faction {
                return;
            }
            hit = true;
            damage_writer.write(DamageMessage {
                target: entry.entity,
                attacker: Some(proj.owner),
                amount: proj.damage,
                poise_damage: proj.poise_damage,
                knockback: proj.velocity.normalize_or_zero() * proj.knockback,
                parryable: false,
                heavy: proj.kind == ProjectileKind::CinderFireWave,
                is_fire: proj.kind == ProjectileKind::CinderFireWave,
            });
        });

        if hit {
            commands.entity(entity).despawn();
        }
    }
}

#[allow(clippy::too_many_arguments)]
fn apply_damage_messages_system(
    mut commands: Commands,
    tuning: Res<TuningConfig>,
    dev: Res<DevToolsState>,
    mut reader: MessageReader<DamageMessage>,
    mut progress: ResMut<PlayerProgress>,
    mut parry_writer: MessageWriter<ParrySuccessMessage>,
    mut death_writer: MessageWriter<EntityDeathMessage>,
    mut vfx_writer: MessageWriter<SpawnVfxMessage>,
    mut sfx_writer: MessageWriter<PlaySfxMessage>,
    mut shake_writer: MessageWriter<CameraShakeMessage>,
    mut hitstop_writer: MessageWriter<HitstopMessage>,
    mut target_q: Query<(
        Entity,
        &Transform,
        &mut Health,
        &mut Poise,
        &CombatStats,
        &mut KnockbackVelocity,
        Option<&mut Stamina>,
        Option<&Invulnerable>,
        Option<&mut PlayerAction>,
        Option<&Facing>,
        Option<&Player>,
        Option<&BossTag>,
    )>,
) {
    for msg in reader.read() {
        let Ok((
            entity,
            tf,
            mut hp,
            mut poise,
            stats,
            mut kb,
            mut stamina_opt,
            invuln_opt,
            mut player_action_opt,
            facing_opt,
            is_player_opt,
            boss_tag_opt,
        )) = target_q.get_mut(msg.target)
        else {
            continue;
        };

        if hp.is_dead() {
            continue;
        }

        let pos = tf.translation.truncate();
        let is_player = is_player_opt.is_some();

        // 1. Check active Parry Window (Player only!)
        if is_player && msg.parryable {
            if let Some(PlayerAction::Parrying { elapsed, .. }) = player_action_opt.as_deref() {
                if *elapsed >= tuning.parry_active_start && *elapsed <= tuning.parry_active_end {
                    if let Some(attacker) = msg.attacker {
                        progress.parries += 1;
                        parry_writer.write(ParrySuccessMessage {
                            parried_entity: attacker,
                            position: pos,
                        });
                        vfx_writer.write(SpawnVfxMessage {
                            kind: VfxKind::ParryStarburst,
                            position: pos + Vec2::Y * 8.0,
                            direction: Vec2::Y,
                            scale: 1.35,
                            count: 1,
                        });
                        sfx_writer.write(PlaySfxMessage::with_volume(SfxKind::ParryChime, 0.95));
                        shake_writer.write(CameraShakeMessage {
                            trauma: 0.62,
                            direction: -msg.knockback.normalize_or_zero(),
                        });
                        hitstop_writer.write(HitstopMessage {
                            duration: tuning.hitstop_parry,
                        });
                        continue;
                    }
                }
            }
        }

        // 2. Check Roll / Riposte i-frames
        if invuln_opt.is_some_and(|i| i.timer > 0.0) {
            continue;
        }

        // 3. Check Shield Block (Player facing the blow)
        let mut final_damage = (msg.amount - stats.defense).max(3.0);
        let mut blocked = false;
        if is_player {
            if let Some(PlayerAction::Blocking) = player_action_opt.as_deref() {
                let incoming_dir = -msg.knockback.normalize_or_zero();
                let facing_dot = facing_opt
                    .map(|f| f.0.normalize_or_zero().dot(incoming_dir))
                    .unwrap_or(1.0);
                if facing_dot > -0.25 {
                    blocked = true;
                    let block_stam_cost = (msg.poise_damage * 0.95).clamp(14.0, 48.0);
                    let mut guard_broken = false;
                    if let Some(ref mut stam) = stamina_opt {
                        stam.consume(
                            block_stam_cost,
                            tuning.stamina_regen_delay,
                            tuning.stamina_exhausted_delay,
                        );
                        if stam.exhausted_timer > 0.0 {
                            guard_broken = true;
                        }
                    }
                    final_damage = if msg.is_fire {
                        final_damage * 0.35
                    } else {
                        final_damage * 0.18
                    };
                    kb.0 += msg.knockback * 0.45;
                    vfx_writer.write(SpawnVfxMessage {
                        kind: VfxKind::SteelSparks,
                        position: pos + Vec2::Y * 6.0,
                        direction: -msg.knockback.normalize_or_zero(),
                        scale: 1.0,
                        count: 10,
                    });
                    sfx_writer.write(PlaySfxMessage::with_volume(SfxKind::BlockClang, 0.85));
                    shake_writer.write(CameraShakeMessage {
                        trauma: if guard_broken { 0.48 } else { 0.24 },
                        direction: msg.knockback.normalize_or_zero(),
                    });
                    hitstop_writer.write(HitstopMessage { duration: 0.045 });
                    if guard_broken {
                        if let Some(ref mut pa) = player_action_opt {
                            **pa = PlayerAction::Hurt { timer: 0.48 };
                        }
                    }
                }
            }
        }

        // Apply HP loss (preserve trailing display_delayed for Souls damage drain!)
        // In Dev God Mode, player still feels hitstop/knockback/flash but never drops below 1 HP.
        let min_hp = if is_player && dev.god_mode { 1.0 } else { 0.0 };
        hp.current = (hp.current - final_damage).max(min_hp);
        hp.delay_timer = 0.42;

        if !blocked {
            kb.0 += msg.knockback;
            commands.entity(entity).insert(HitFlash {
                timer: 0.13,
                duration: 0.13,
                color: if msg.is_fire {
                    Color::srgb(1.0, 0.55, 0.18)
                } else {
                    Color::srgb(1.0, 0.92, 0.88)
                },
            });

            // Poise damage & stagger break
            poise.current = (poise.current - msg.poise_damage).max(0.0);
            poise.regen_delay = 2.4;
            if poise.current <= 0.0 && poise.stagger_timer <= 0.0 {
                let stagger_dur = if boss_tag_opt.is_some() { 1.65 } else { 1.25 };
                poise.stagger_timer = stagger_dur;
                if !is_player {
                    commands.entity(entity).insert(Riposteable {
                        timer: tuning.riposte_window,
                    });
                } else if let Some(ref mut pa) = player_action_opt {
                    **pa = PlayerAction::Hurt { timer: 0.34 };
                }
            }

            // Impact VFX, SFX, hitstop, camera shake
            vfx_writer.write(SpawnVfxMessage {
                kind: if msg.is_fire {
                    VfxKind::EmberBurst
                } else {
                    VfxKind::BloodBurst
                },
                position: pos + Vec2::Y * 4.0,
                direction: msg.knockback.normalize_or_zero(),
                scale: if msg.heavy { 1.2 } else { 0.9 },
                count: if msg.heavy { 12 } else { 7 },
            });
            if msg.heavy {
                vfx_writer.write(SpawnVfxMessage {
                    kind: VfxKind::SteelSparks,
                    position: pos,
                    direction: msg.knockback.normalize_or_zero(),
                    scale: 1.0,
                    count: 8,
                });
            }

            let sfx = if is_player {
                SfxKind::PlayerHurt
            } else if msg.heavy {
                SfxKind::HitHeavy
            } else if boss_tag_opt.is_some() {
                SfxKind::HitArmor
            } else {
                SfxKind::HitFlesh
            };
            sfx_writer.write(PlaySfxMessage::new(sfx));
            shake_writer.write(CameraShakeMessage {
                trauma: if msg.heavy || is_player { 0.38 } else { 0.18 },
                direction: msg.knockback.normalize_or_zero(),
            });
            hitstop_writer.write(HitstopMessage {
                duration: if msg.heavy {
                    tuning.hitstop_heavy
                } else {
                    tuning.hitstop_light
                },
            });
        }

        // Death check
        if hp.is_dead() {
            if is_player {
                if let Some(ref mut pa) = player_action_opt {
                    **pa = PlayerAction::Dead { elapsed: 0.0 };
                }
                // Drop retrievable Bloodstain with current Souls
                if progress.souls > 0 {
                    progress.bloodstain = Some(BloodstainData {
                        position: pos,
                        souls: progress.souls,
                    });
                    progress.souls = 0;
                }
                progress.deaths += 1;
                sfx_writer.write(PlaySfxMessage::with_volume(SfxKind::YouDied, 0.92));
            }
            death_writer.write(EntityDeathMessage {
                entity,
                position: pos,
                soul_reward: stats.soul_reward,
                is_player,
                boss: boss_tag_opt.map(|b| b.0),
            });
        }
    }
}

fn handle_parry_success_system(
    mut commands: Commands,
    tuning: Res<TuningConfig>,
    mut reader: MessageReader<ParrySuccessMessage>,
    mut query: Query<(&mut Poise, Option<&mut EnemyAi>, Option<&mut BellKeeperAi>, Option<&mut VaelorAi>)>,
) {
    let window = tuning.riposte_window.max(0.5);
    for msg in reader.read() {
        if let Ok((mut poise, enemy_ai, bk_ai, vaelor_ai)) = query.get_mut(msg.parried_entity) {
            poise.current = 0.0;
            poise.stagger_timer = window;
            commands.entity(msg.parried_entity).insert(Riposteable { timer: window });
            if let Some(mut ai) = enemy_ai {
                ai.state = EnemyAiState::Staggered;
                ai.state_timer = window;
            }
            if let Some(mut bk) = bk_ai {
                bk.state = EnemyAiState::Staggered;
                bk.state_timer = window;
            }
            if let Some(mut v) = vaelor_ai {
                v.state = EnemyAiState::Staggered;
                v.state_timer = window;
            }
        }
    }
}

fn update_lock_on_reticle_system(
    time: Res<Time>,
    player_q: Query<&LockOnState, With<Player>>,
    target_q: Query<&Transform, (With<Enemy>, Without<LockOnReticle>)>,
    mut reticle_q: Query<(&mut Transform, &mut Visibility, &mut Sprite), With<LockOnReticle>>,
) {
    let Ok((mut rtf, mut vis, mut sprite)) = reticle_q.single_mut() else {
        return;
    };
    let Some(target) = player_q.single().ok().and_then(|l| l.target) else {
        *vis = Visibility::Hidden;
        return;
    };
    if let Ok(ttf) = target_q.get(target) {
        *vis = Visibility::Visible;
        rtf.translation.x = ttf.translation.x;
        rtf.translation.y = ttf.translation.y + 6.0;
        rtf.translation.z = Z_LOCK_RETICLE;
        let pulse = 1.25 + (time.elapsed_secs() * 7.0).sin() * 0.16;
        rtf.scale = Vec3::splat(pulse);
        sprite.color = Color::linear_rgba(2.4, 2.1, 1.3, 0.92);
    } else {
        *vis = Visibility::Hidden;
    }
}

fn update_delayed_health_bars_system(time: Res<Time>, mut query: Query<&mut Health>) {
    let dt = time.delta_secs().min(0.05);
    for mut hp in &mut query {
        if hp.display_delayed > hp.current {
            if hp.delay_timer > 0.0 {
                hp.delay_timer -= dt;
            } else {
                let speed = (hp.max * 0.42).max(28.0);
                hp.display_delayed = (hp.display_delayed - speed * dt).max(hp.current);
            }
        } else {
            hp.display_delayed = hp.current;
        }
    }
}

/// Emits subtle Charcoal-Pine-Resin style blade embers when the player has Ashen Resin active.
fn emit_ashen_resin_blade_embers_system(
    time: Res<Time>,
    progress: Res<PlayerProgress>,
    mut accum: Local<f32>,
    mut vfx_writer: MessageWriter<SpawnVfxMessage>,
    player_q: Query<(&Transform, &Facing, &Health), With<Player>>,
) {
    if !progress.has_ashen_resin {
        return;
    }
    *accum += time.delta_secs();
    if *accum < 0.22 {
        return;
    }
    *accum = 0.0;
    let Ok((tf, facing, hp)) = player_q.single() else {
        return;
    };
    if hp.is_dead() {
        return;
    }
    let blade_pos = tf.translation.truncate() + facing.0.normalize_or_zero() * 14.0 + Vec2::Y * 4.0;
    vfx_writer.write(SpawnVfxMessage {
        kind: VfxKind::EmberBurst,
        position: blade_pos,
        direction: Vec2::Y,
        scale: 0.55,
        count: 1,
    });
}

/// Pulses a golden critical-vulnerability shimmer on staggered/parried enemies so riposte windows pop.
fn highlight_riposteable_targets_system(
    time: Res<Time>,
    mut removed: RemovedComponents<Riposteable>,
    mut riposte_q: Query<&mut Sprite, (With<Riposteable>, Without<HitFlash>, Without<DissolveDeath>)>,
    mut all_sprites: Query<&mut Sprite, (Without<Riposteable>, Without<HitFlash>, Without<DissolveDeath>)>,
) {
    for entity in removed.read() {
        if let Ok(mut sprite) = all_sprites.get_mut(entity) {
            sprite.color = Color::WHITE;
        }
    }
    let pulse = 0.5 + 0.5 * (time.elapsed_secs() * 14.0).sin();
    let tint = Color::linear_rgba(1.0 + 0.85 * pulse, 1.0 + 0.55 * pulse, 0.85, 1.0);
    for mut sprite in &mut riposte_q {
        sprite.color = tint;
    }
}

/// Renders a subtle diegetic directional arc at the knight's feet and a brass crosshair
/// at the world mouse cursor whenever a mouse-aiming mode is active.
fn draw_aim_reticle_system(
    mut gizmos: Gizmos,
    tuning: Res<TuningConfig>,
    dev: Res<DevToolsState>,
    mouse_aim: Res<MouseAimState>,
    player_q: Query<(&Transform, &Health, &PlayerAction, &LockOnState), With<Player>>,
    target_q: Query<&Transform, (With<Enemy>, Without<Player>)>,
) {
    if !tuning.show_aim_reticle
        || !tuning.aim_mode.uses_mouse()
        || !mouse_aim.cursor_active
        || dev.drawer_open
    {
        return;
    }
    let Ok((ptf, hp, action, lock_on)) = player_q.single() else {
        return;
    };
    if hp.is_dead() {
        return;
    }

    let ppos = ptf.translation.truncate();
    let Some(cursor_world) = mouse_aim.world_pos else {
        return;
    };
    let raw_dir = (cursor_world - ppos).normalize_or_zero();
    let lock_dir = lock_on.target.and_then(|t| {
        target_q
            .get(t)
            .ok()
            .map(|ttf| (ttf.translation.truncate() - ppos).normalize_or_zero())
    });
    let display_dir = resolve_combat_aim_dir(
        tuning.aim_mode,
        true,
        mouse_aim.aim_dir,
        raw_dir,
        lock_dir,
        Vec2::ZERO,
        raw_dir,
    );
    if display_dir.length_squared() < 0.01 {
        return;
    }

    let magnetized = mouse_aim.magnet_target.is_some()
        && !(tuning.aim_mode == AimMode::HybridLockOn && lock_on.target.is_some());
    let blocking = matches!(action, PlayerAction::Blocking);

    // 1. Subtle ground aim arc at knight's feet (offset slightly down toward feet)
    let feet = ppos + Vec2::new(0.0, -10.0);
    let arc_span = if blocking { 1.05 } else { 0.72 };
    let arc_radius = if blocking { 20.0 } else { 22.0 };
    let angle = display_dir.y.atan2(display_dir.x);
    let arc_color = if blocking {
        Color::srgba(0.65, 0.85, 1.0, 0.65)
    } else if magnetized {
        Color::srgba(1.0, 0.78, 0.30, 0.72)
    } else {
        Color::srgba(0.92, 0.78, 0.48, 0.45)
    };
    gizmos.arc_2d(
        Isometry2d::new(feet, Rot2::radians(angle - FRAC_PI_2 - arc_span * 0.5)),
        arc_span,
        arc_radius,
        arc_color,
    );

    // Tiny chevron tip pointing exactly along aim vector
    let perp = Vec2::new(-display_dir.y, display_dir.x);
    let tip = feet + display_dir * (arc_radius + 4.5);
    let base_l = feet + display_dir * (arc_radius + 0.5) + perp * 3.0;
    let base_r = feet + display_dir * (arc_radius + 0.5) - perp * 3.0;
    gizmos.line_2d(base_l, tip, arc_color);
    gizmos.line_2d(base_r, tip, arc_color);

    // 2. Crisp diegetic brass crosshair at mouse world position
    let reticle_color = if magnetized {
        Color::srgba(1.0, 0.62, 0.24, 0.92)
    } else {
        Color::srgba(0.96, 0.84, 0.54, 0.82)
    };
    let r = if magnetized { 6.5 } else { 5.2 };
    gizmos.circle_2d(Isometry2d::from_translation(cursor_world), r, reticle_color);
    let tick_in = r + 1.8;
    let tick_out = r + 5.2;
    for dir in [Vec2::X, Vec2::NEG_X, Vec2::Y, Vec2::NEG_Y] {
        gizmos.line_2d(
            cursor_world + dir * tick_in,
            cursor_world + dir * tick_out,
            reticle_color,
        );
    }
}
