//! Standard enemy AI for the five cathedral archetypes:
//! `HollowSoldier`, `Crossbowman`, `Skeleton`, `Acolyte`, and `Halberdier`.
//!
//! Modular, readable state-machine driven by `EnemyAiState`:
//! Idle / Patrol -> Chase / Strafe -> Windup -> AttackActive -> Recover.
//! All melee attacks spawn parryable `ActiveHitbox` entities; ranged archetypes
//! keep their preferred distance bands and fire `Projectile` entities with
//! telegraphs. Off-screen enemies hibernate for zero-cost AI.

use bevy::prelude::*;
use crate::shared::*;

// ---------------------------------------------------------------------------
// Sprite sheet layout (8 columns x 6 rows, 48x48 or 64x64 cells)
// ---------------------------------------------------------------------------

const SPRITE_COLS: usize = 8;

const ROW_IDLE: usize = 0; // 4f, 6 fps, loop
const ROW_WALK: usize = 1; // 6f, 9 fps, loop
const ROW_ATTACK: usize = 2; // 7f, scaled fps, one-shot
const ROW_HURT: usize = 3; // 3f, 12 fps, one-shot
const ROW_STAGGER: usize = 4; // 4f, 6 fps, loop
const ROW_DEATH: usize = 5; // 6f, 10 fps, one-shot

const ATTACK_FRAMES: usize = 7;
const HURT_FRAMES: usize = 3;
const STAGGER_FRAMES: usize = 4;
const DEATH_FRAMES: usize = 6;

// Particle atlas indices (particles.png: 8 cols x 4 rows, 16x16 cells)
const BOLT_PARTICLE_INDEX: usize = 12; // steel sparks
const ORB_PARTICLE_INDEX: usize = 28; // dark acolyte wisp

// ---------------------------------------------------------------------------
// Archetype tuning
// ---------------------------------------------------------------------------

#[derive(Debug, Clone, Copy)]
enum AttackKind {
    Melee {
        hit_offset: f32,
        hit_radius: f32,
        heavy: bool,
        vfx: VfxKind,
        vfx_scale: f32,
        sfx: SfxKind,
        sfx_volume: f32,
        camera_trauma: f32,
    },
    Crossbow {
        min_range: f32,
        max_range: f32,
        projectile_speed: f32,
    },
    Acolyte {
        min_range: f32,
        max_range: f32,
        projectile_speed: f32,
        homing_strength: f32,
    },
}

#[derive(Debug, Clone, Copy)]
struct EnemyProfile {
    hp: f32,
    poise_max: f32,
    damage: f32,
    poise_damage: f32,
    defense: f32,
    soul_reward: u32,
    move_speed: f32,
    body_radius: f32,
    aggro_radius: f32,
    leash_radius: f32,
    attack_range: f32,
    preferred_range: f32,
    windup: f32,
    active: f32,
    recover: f32,
    attack_pause: f32,
    hurt_duration: f32,
    patrol_pause: f32,
    lunge_speed: f32,
    knockback: f32,
    attack: AttackKind,
}

fn profile_for(archetype: EnemyArchetype) -> EnemyProfile {
    match archetype {
        // Aggressive courtyard sword infantry: readable slash, long recovery.
        EnemyArchetype::HollowSoldier => EnemyProfile {
            hp: 65.0,
            poise_max: 24.0,
            damage: 16.0,
            poise_damage: 16.0,
            defense: 0.0,
            soul_reward: 55,
            move_speed: 76.0,
            body_radius: 13.0,
            aggro_radius: 255.0,
            leash_radius: 440.0,
            attack_range: 48.0,
            preferred_range: 34.0,
            windup: 0.42,
            active: 0.12,
            recover: 0.55,
            attack_pause: 0.30,
            hurt_duration: 0.26,
            patrol_pause: 1.05,
            lunge_speed: 0.0,
            knockback: 140.0,
            attack: AttackKind::Melee {
                hit_offset: 30.0,
                hit_radius: 24.0,
                heavy: false,
                vfx: VfxKind::SlashLight,
                vfx_scale: 1.05,
                sfx: SfxKind::SwordSwing1,
                sfx_volume: 0.76,
                camera_trauma: 0.0,
            },
        },

        // Kiting marksman: holds 140..220px, retreats if rushed, LOS required.
        EnemyArchetype::Crossbowman => EnemyProfile {
            hp: 48.0,
            poise_max: 16.0,
            damage: 18.0,
            poise_damage: 12.0,
            defense: 0.0,
            soul_reward: 65,
            move_speed: 66.0,
            body_radius: 12.0,
            aggro_radius: 330.0,
            leash_radius: 540.0,
            attack_range: 220.0,
            preferred_range: 180.0,
            windup: 0.65,
            active: 0.10,
            recover: 0.45,
            attack_pause: 0.65,
            hurt_duration: 0.25,
            patrol_pause: 1.20,
            lunge_speed: 0.0,
            knockback: 110.0,
            attack: AttackKind::Crossbow {
                min_range: 140.0,
                max_range: 220.0,
                projectile_speed: 460.0,
            },
        },

        // Agile crypt flanker: orbits the player, then darts in with a quick lunge.
        EnemyArchetype::Skeleton => EnemyProfile {
            hp: 58.0,
            poise_max: 20.0,
            damage: 19.0,
            poise_damage: 11.0,
            defense: 0.0,
            soul_reward: 85,
            move_speed: 104.0,
            body_radius: 12.0,
            aggro_radius: 300.0,
            leash_radius: 480.0,
            attack_range: 90.0,
            preferred_range: 82.0,
            windup: 0.28,
            active: 0.13,
            recover: 0.34,
            attack_pause: 0.18,
            hurt_duration: 0.22,
            patrol_pause: 0.75,
            lunge_speed: 220.0,
            knockback: 110.0,
            attack: AttackKind::Melee {
                hit_offset: 34.0,
                hit_radius: 27.0,
                heavy: false,
                vfx: VfxKind::SlashLight,
                vfx_scale: 0.95,
                sfx: SfxKind::SwordSwing2,
                sfx_volume: 0.82,
                camera_trauma: 0.0,
            },
        },

        // Robed caster: maintains 150..240px, staff charge -> homing dark orb.
        EnemyArchetype::Acolyte => EnemyProfile {
            hp: 55.0,
            poise_max: 18.0,
            damage: 22.0,
            poise_damage: 15.0,
            defense: 0.0,
            soul_reward: 105,
            move_speed: 60.0,
            body_radius: 13.0,
            aggro_radius: 350.0,
            leash_radius: 560.0,
            attack_range: 240.0,
            preferred_range: 195.0,
            windup: 0.72,
            active: 0.10,
            recover: 0.55,
            attack_pause: 0.85,
            hurt_duration: 0.26,
            patrol_pause: 1.30,
            lunge_speed: 0.0,
            knockback: 90.0,
            attack: AttackKind::Acolyte {
                min_range: 150.0,
                max_range: 240.0,
                projectile_speed: 175.0,
                homing_strength: 2.2,
            },
        },

        // Elite bridge guardian: slow march, 54px reach sweep, heavy shake, huge punish window.
        EnemyArchetype::Halberdier => EnemyProfile {
            hp: 145.0,
            poise_max: 55.0,
            damage: 34.0,
            poise_damage: 36.0,
            defense: 0.0,
            soul_reward: 190,
            move_speed: 72.0,
            body_radius: 19.0,
            aggro_radius: 300.0,
            leash_radius: 520.0,
            attack_range: 66.0,
            preferred_range: 48.0,
            windup: 0.58,
            active: 0.16,
            recover: 0.75,
            attack_pause: 0.50,
            hurt_duration: 0.30,
            patrol_pause: 1.50,
            lunge_speed: 0.0,
            knockback: 230.0,
            attack: AttackKind::Melee {
                hit_offset: 54.0,
                hit_radius: 30.0,
                heavy: true,
                vfx: VfxKind::SlashHeavy,
                vfx_scale: 1.45,
                sfx: SfxKind::SwordHeavy,
                sfx_volume: 0.92,
                camera_trauma: 0.45,
            },
        },
    }
}

fn attack_anim_fps(profile: &EnemyProfile) -> f32 {
    let total = profile.windup + profile.active + profile.recover;
    ATTACK_FRAMES as f32 / total.max(0.1)
}

fn archetype_index(archetype: EnemyArchetype) -> usize {
    match archetype {
        EnemyArchetype::HollowSoldier => 0,
        EnemyArchetype::Crossbowman => 1,
        EnemyArchetype::Skeleton => 2,
        EnemyArchetype::Acolyte => 3,
        EnemyArchetype::Halberdier => 4,
    }
}

fn deterministic_unit(seed: f32) -> f32 {
    let v = (seed * 12.9898).sin() * 43758.5453;
    v - v.floor()
}

// ---------------------------------------------------------------------------
// Spawning
// ---------------------------------------------------------------------------

pub fn spawn_standard_enemy(
    commands: &mut Commands,
    assets: &GameAssets,
    archetype: EnemyArchetype,
    pos: Vec2,
    patrol_offset: Vec2,
    zone: ZoneId,
) -> Entity {
    let profile = profile_for(archetype);

    let (image, layout, cell_size) = match archetype {
        EnemyArchetype::Halberdier => (
            assets.halberdier_image.clone(),
            assets.halberdier_layout.clone(),
            64.0f32,
        ),
        EnemyArchetype::HollowSoldier => (
            assets.hollow_image.clone(),
            assets.enemy48_layout.clone(),
            48.0f32,
        ),
        EnemyArchetype::Crossbowman => (
            assets.crossbowman_image.clone(),
            assets.enemy48_layout.clone(),
            48.0f32,
        ),
        EnemyArchetype::Skeleton => (
            assets.skeleton_image.clone(),
            assets.enemy48_layout.clone(),
            48.0f32,
        ),
        EnemyArchetype::Acolyte => (
            assets.acolyte_image.clone(),
            assets.enemy48_layout.clone(),
            48.0f32,
        ),
    };

    let seed = pos.x * 0.0113
        + pos.y * 0.0177
        + archetype_index(archetype) as f32 * 1.618;
    let rand_unit = deterministic_unit(seed);
    let strafe_dir = if rand_unit >= 0.5 { 1.0f32 } else { -1.0f32 };

    let has_patrol = patrol_offset.length_squared() > 1.0;
    let initial_state = if has_patrol {
        EnemyAiState::Patrol
    } else {
        EnemyAiState::Idle
    };
    let (initial_row, frames, fps) = if has_patrol {
        (ROW_WALK, 6usize, 9.0f32)
    } else {
        (ROW_IDLE, 4usize, 6.0f32)
    };

    let animator = SpriteAnimator::new(SPRITE_COLS, initial_row, frames, fps, true);
    let mut sprite = Sprite::from_atlas_image(
        image,
        TextureAtlas {
            layout,
            index: initial_row * SPRITE_COLS,
        },
    );

    let initial_facing = if has_patrol {
        let sign = if strafe_dir >= 0.0 { 1.0f32 } else { -1.0f32 };
        facing_dir(patrol_offset * sign)
    } else {
        Vec2::X
    };
    sprite.flip_x = initial_facing.x < -0.05;

    let foot_offset = -cell_size * 0.4;
    let initial_cooldown = 0.35 + rand_unit * 0.65;

    // Bevy 0.20 tuple Bundles are limited to 15 elements; insert the rest in a second batch.
    let mut entity_commands = commands.spawn((
        sprite,
        Transform::from_xyz(pos.x, pos.y, y_sort_z(pos.y + foot_offset)),
        Visibility::default(),
        Enemy,
        Faction::Enemy,
        archetype,
        RespawnableEnemy,
        WorldEntity,
        YSorted { foot_offset },
        CircleCollider {
            radius: profile.body_radius,
            solid: true,
        },
        Health::new(profile.hp),
        Poise::new(profile.poise_max),
        CombatStats {
            base_damage: profile.damage,
            defense: profile.defense,
            poise_damage: profile.poise_damage,
            soul_reward: profile.soul_reward,
        },
        animator,
        Facing(initial_facing),
    ));

    entity_commands.insert((
        Velocity::default(),
        KnockbackVelocity::default(),
        EnemyAi {
            home: pos,
            patrol_offset,
            state: initial_state,
            state_timer: if initial_state == EnemyAiState::Idle {
                profile.patrol_pause
            } else {
                0.0
            },
            attack_cooldown: initial_cooldown,
            aggro_radius: profile.aggro_radius,
            leash_radius: profile.leash_radius,
            attack_range: profile.attack_range,
            preferred_range: profile.preferred_range,
            move_speed: profile.move_speed,
            attack_hit_spawned: false,
            strafe_dir,
            hibernating: false,
            zone,
        },
    ));

    entity_commands.id()
}

// ---------------------------------------------------------------------------
// Off-screen hibernation (runs before standard_enemy_ai_system in FixedUpdate)
// ---------------------------------------------------------------------------

pub fn update_enemy_hibernation_system(
    player_q: Query<&Transform, With<Player>>,
    mut enemy_q: Query<(&Transform, &mut EnemyAi, &mut Velocity), (With<Enemy>, Without<Player>)>,
    mut perf: ResMut<PerfOverlayState>,
) {
    let Ok(player_tf) = player_q.single() else {
        return;
    };
    let player_pos = player_tf.translation.truncate();
    let radius_sq = ENEMY_HIBERNATE_RADIUS * ENEMY_HIBERNATE_RADIUS;

    let mut active = 0usize;
    let mut hibernating = 0usize;

    for (tf, mut ai, mut vel) in &mut enemy_q {
        let pos = tf.translation.truncate();
        if pos.distance_squared(player_pos) > radius_sq {
            ai.hibernating = true;
            vel.0 = Vec2::ZERO;
            hibernating += 1;
        } else {
            ai.hibernating = false;
            active += 1;
        }
    }

    perf.active_enemies = active;
    perf.hibernating_enemies = hibernating;
}

// ---------------------------------------------------------------------------
// Standard enemy AI system (FixedUpdate, GameState::Playing, no hitstop)
// ---------------------------------------------------------------------------

#[allow(clippy::too_many_arguments)]
pub fn standard_enemy_ai_system(
    mut commands: Commands,
    time: Res<Time>,
    hitstop: Res<HitstopState>,
    state: Res<State<GameState>>,
    grid: Res<WorldCollisionGrid>,
    assets: Res<GameAssets>,
    mut vfx_writer: MessageWriter<SpawnVfxMessage>,
    mut sfx_writer: MessageWriter<PlaySfxMessage>,
    mut shake_writer: MessageWriter<CameraShakeMessage>,
    player_q: Query<(&Transform, &Health), (With<Player>, Without<EnemyAi>)>,
    mut enemy_q: Query<
        (
            Entity,
            &Transform,
            &EnemyArchetype,
            &CombatStats,
            &Health,
            &Poise,
            Option<&HitFlash>,
            &mut EnemyAi,
            &mut Velocity,
            &mut Facing,
            &mut SpriteAnimator,
            &mut Sprite,
        ),
        (With<Enemy>, With<EnemyAi>, Without<Player>),
    >,
) {
    if !matches!(state.get(), GameState::Playing) || hitstop.remaining > 0.0 {
        return;
    }
    let dt = time.delta_secs().min(0.05);
    if dt <= 0.0 {
        return;
    }

    let Ok((player_tf, player_health)) = player_q.single() else {
        return;
    };
    let player_pos = if player_health.is_dead() {
        None
    } else {
        Some(player_tf.translation.truncate())
    };

    for (
        entity,
        tf,
        &archetype,
        stats,
        health,
        poise,
        hit_flash,
        mut ai,
        mut vel,
        mut facing,
        mut animator,
        mut sprite,
    ) in &mut enemy_q
    {
        if ai.hibernating {
            vel.0 = Vec2::ZERO;
            continue;
        }

        let pos = tf.translation.truncate();
        let profile = profile_for(archetype);

        #[allow(clippy::too_many_arguments)]
        tick_standard_enemy(
            entity,
            pos,
            archetype,
            stats,
            health,
            poise,
            hit_flash.is_some(),
            player_pos,
            &grid,
            &assets,
            &profile,
            &mut ai,
            &mut vel,
            &mut facing,
            &mut animator,
            &mut commands,
            &mut vfx_writer,
            &mut sfx_writer,
            &mut shake_writer,
            dt,
        );

        // Symmetric deadzone prevents left/right flicker when aligned vertically with target
        if facing.0.x < -0.12 {
            sprite.flip_x = true;
        } else if facing.0.x > 0.12 {
            sprite.flip_x = false;
        }
    }
}

// ---------------------------------------------------------------------------
// Per-enemy state machine
// ---------------------------------------------------------------------------

#[allow(clippy::too_many_arguments)]
fn tick_standard_enemy(
    entity: Entity,
    pos: Vec2,
    archetype: EnemyArchetype,
    stats: &CombatStats,
    health: &Health,
    poise: &Poise,
    hit_flash_active: bool,
    player_pos: Option<Vec2>,
    grid: &WorldCollisionGrid,
    assets: &GameAssets,
    profile: &EnemyProfile,
    ai: &mut EnemyAi,
    vel: &mut Velocity,
    facing: &mut Facing,
    animator: &mut SpriteAnimator,
    commands: &mut Commands,
    vfx_writer: &mut MessageWriter<SpawnVfxMessage>,
    sfx_writer: &mut MessageWriter<PlaySfxMessage>,
    shake_writer: &mut MessageWriter<CameraShakeMessage>,
    dt: f32,
) {
    // -----------------------------------------------------------------
    // Death -> Row 5 (6f, 10 fps, one-shot). Reward/dissolve is central.
    // -----------------------------------------------------------------
    if health.is_dead() {
        vel.0 = Vec2::ZERO;
        if ai.state != EnemyAiState::Dead {
            ai.state = EnemyAiState::Dead;
            ai.state_timer = 0.0;
            ai.attack_hit_spawned = false;
            animator.force_play(ROW_DEATH, DEATH_FRAMES, 10.0, false);
            commands.entity(entity).remove::<Riposteable>();
        } else if animator.row != ROW_DEATH {
            animator.force_play(ROW_DEATH, DEATH_FRAMES, 10.0, false);
        }
        return;
    }

    if ai.state == EnemyAiState::Dead {
        // Safety fallback if an entity is revived without being respawned.
        ai.state = EnemyAiState::Idle;
        ai.state_timer = profile.patrol_pause;
        ai.attack_hit_spawned = false;
        animator.force_play(ROW_IDLE, 4, 6.0, true);
    }

    // -----------------------------------------------------------------
    // Poise stagger -> Row 4 (4f, 6 fps, loop), completely vulnerable.
    // -----------------------------------------------------------------
    if poise.is_staggered() {
        vel.0 = Vec2::ZERO;
        if ai.state != EnemyAiState::Staggered || animator.row != ROW_STAGGER {
            ai.state = EnemyAiState::Staggered;
            ai.state_timer = poise.stagger_timer.max(0.0);
            ai.attack_hit_spawned = false;
            animator.force_play(ROW_STAGGER, STAGGER_FRAMES, 6.0, true);
        }
        return;
    }

    if ai.state == EnemyAiState::Staggered {
        vel.0 = Vec2::ZERO;
        ai.state = EnemyAiState::Idle;
        ai.state_timer = 0.0;
        ai.attack_hit_spawned = false;
        ai.attack_cooldown = ai.attack_cooldown.max(0.45);
        commands.entity(entity).remove::<Riposteable>();
        animator.play(ROW_IDLE, 4, 6.0, true);
        return;
    }

    // Cooldown ticks down while awake and not staggered/dead.
    ai.attack_cooldown = (ai.attack_cooldown - dt).max(0.0);

    // -----------------------------------------------------------------
    // Player dead / missing: drop any attack and stand down.
    // -----------------------------------------------------------------
    let Some(player_pos) = player_pos else {
        vel.0 = Vec2::ZERO;
        if ai.state != EnemyAiState::Idle {
            ai.state = EnemyAiState::Idle;
            ai.attack_hit_spawned = false;
        }
        animator.play(ROW_IDLE, 4, 6.0, true);
        return;
    };

    let to_player = player_pos - pos;
    let dist = to_player.length();
    let dir_to_player = if dist > 0.0001 {
        to_player / dist
    } else {
        facing_dir(facing.0)
    };
    let home_dist = pos.distance(ai.home);
    let in_leash = dist <= ai.leash_radius && home_dist <= ai.leash_radius;

    // -----------------------------------------------------------------
    // Brief non-staggering flinch when struck outside an attack commit.
    // Row 3 (3f, 12 fps, one-shot).
    // -----------------------------------------------------------------
    if hit_flash_active && matches!(ai.state, EnemyAiState::Idle | EnemyAiState::Patrol | EnemyAiState::Chase | EnemyAiState::Strafe) {
        ai.state = EnemyAiState::Hurt;
        ai.state_timer = profile.hurt_duration;
        ai.attack_hit_spawned = false;
        vel.0 = Vec2::ZERO;
        animator.force_play(ROW_HURT, HURT_FRAMES, 12.0, false);
        return;
    }

    if ai.state == EnemyAiState::Hurt {
        vel.0 = Vec2::ZERO;
        if animator.row != ROW_HURT {
            if ai.state_timer <= 0.0 {
                ai.state_timer = profile.hurt_duration;
            }
            animator.force_play(ROW_HURT, HURT_FRAMES, 12.0, false);
        }
        ai.state_timer -= dt;
        if ai.state_timer <= 0.0 {
            ai.state = EnemyAiState::Idle;
            ai.state_timer = 0.0;
            animator.play(ROW_IDLE, 4, 6.0, true);
        }
        return;
    }

    // -----------------------------------------------------------------
    // Telegraphed attack sequence: Windup -> AttackActive -> Recover.
    // -----------------------------------------------------------------
    if matches!(
        ai.state,
        EnemyAiState::Windup | EnemyAiState::AttackActive | EnemyAiState::Recover
    ) {
        tick_attack_phase(
            entity,
            pos,
            stats,
            profile,
            ai,
            vel,
            facing,
            animator,
            player_pos,
            commands,
            assets,
            vfx_writer,
            sfx_writer,
            shake_writer,
            dt,
        );
        return;
    }

    // Disengage when the player flees or the enemy is dragged past its leash.
    // Set a short leash-return cooldown (`state_timer = 1.4s`) plus spatial hysteresis
    // so the enemy walks back inside its territory instead of ping-ponging at the edge.
    if matches!(ai.state, EnemyAiState::Chase | EnemyAiState::Strafe) && !in_leash {
        ai.state = EnemyAiState::Patrol;
        ai.state_timer = 1.4;
        ai.attack_hit_spawned = false;
    }

    // -----------------------------------------------------------------
    // Idle / Patrol: acquire player (with leash hysteresis), otherwise patrol / return home.
    // -----------------------------------------------------------------
    let reaggro_home_limit = ai.leash_radius * 0.80;
    if matches!(ai.state, EnemyAiState::Idle | EnemyAiState::Patrol) {
        let returning_cooldown = ai.state == EnemyAiState::Patrol && ai.state_timer > 0.0;
        let can_aggro = !returning_cooldown
            && dist <= ai.aggro_radius
            && home_dist <= reaggro_home_limit;
        if can_aggro {
            ai.state = EnemyAiState::Chase;
            ai.state_timer = 0.0;
            ai.attack_hit_spawned = false;
        } else {
            tick_idle_and_patrol(pos, profile, ai, vel, facing, animator, dt);
            return;
        }
    }

    if !in_leash {
        ai.state = EnemyAiState::Patrol;
        ai.state_timer = 1.4;
        ai.attack_hit_spawned = false;
        tick_idle_and_patrol(pos, profile, ai, vel, facing, animator, dt);
        return;
    }

    // Combat locomotion: Chase / Strafe (with per-archetype behaviour).
    facing.0 = dir_to_player;

    match profile.attack {
        AttackKind::Melee { .. } => match archetype {
            EnemyArchetype::Skeleton => tick_skeleton(
                profile,
                ai,
                vel,
                facing,
                animator,
                dist,
                dir_to_player,
                dt,
            ),
            _ => tick_melee_chaser(
                profile,
                ai,
                vel,
                facing,
                animator,
                dist,
                dir_to_player,
            ),
        },
        AttackKind::Crossbow { .. } | AttackKind::Acolyte { .. } => tick_ranged(
            pos,
            player_pos,
            dist,
            dir_to_player,
            profile,
            ai,
            vel,
            facing,
            animator,
            grid,
        ),
    }
}

fn tick_idle_and_patrol(
    pos: Vec2,
    profile: &EnemyProfile,
    ai: &mut EnemyAi,
    vel: &mut Velocity,
    facing: &mut Facing,
    animator: &mut SpriteAnimator,
    dt: f32,
) {
    match ai.state {
        EnemyAiState::Idle => {
            vel.0 = Vec2::ZERO;
            animator.play(ROW_IDLE, 4, 6.0, true);
            ai.state_timer -= dt;
            if ai.state_timer <= 0.0 {
                if ai.patrol_offset.length_squared() > 4.0 || pos.distance(ai.home) > 12.0 {
                    ai.state = EnemyAiState::Patrol;
                    ai.state_timer = 0.0;
                } else {
                    ai.state_timer = 0.5;
                }
            }
        }
        EnemyAiState::Patrol => {
            // Tick down leash-return cooldown if active
            if ai.state_timer > 0.0 {
                ai.state_timer = (ai.state_timer - dt).max(0.0);
            }

            let offset_len = ai.patrol_offset.length();
            let home_dist = pos.distance(ai.home);
            let returning_home = home_dist > offset_len + 24.0;

            // Stationary guards still walk back to `ai.home` after a chase!
            if offset_len < 2.0 && !returning_home {
                if home_dist > 8.0 {
                    let to_home = ai.home - pos;
                    let dir = to_home / home_dist;
                    facing.0 = dir;
                    vel.0 = dir * ai.move_speed * 0.55;
                    animator.play(ROW_WALK, 6, 9.0, true);
                } else {
                    ai.state = EnemyAiState::Idle;
                    ai.state_timer = profile.patrol_pause;
                    vel.0 = Vec2::ZERO;
                    animator.play(ROW_IDLE, 4, 6.0, true);
                }
                return;
            }

            let sign = if ai.strafe_dir >= 0.0 { 1.0f32 } else { -1.0f32 };
            let target = if returning_home {
                ai.home
            } else {
                ai.home + ai.patrol_offset * sign
            };
            let to_target = target - pos;
            let d = to_target.length();

            if d < 6.0 {
                ai.strafe_dir = -sign;
                ai.state = EnemyAiState::Idle;
                ai.state_timer = profile.patrol_pause;
                vel.0 = Vec2::ZERO;
                animator.play(ROW_IDLE, 4, 6.0, true);
            } else {
                let dir = to_target / d;
                facing.0 = dir;
                let speed_mult = if returning_home { 0.65 } else { 0.45 };
                vel.0 = dir * ai.move_speed * speed_mult;
                animator.play(ROW_WALK, 6, 9.0, true);
            }
        }
        _ => {}
    }
}

/// HollowSoldier / Halberdier: close the distance, stop at preferred range,
/// commit to a telegraphed slash once in reach and off cooldown.
fn tick_melee_chaser(
    profile: &EnemyProfile,
    ai: &mut EnemyAi,
    vel: &mut Velocity,
    facing: &mut Facing,
    animator: &mut SpriteAnimator,
    dist: f32,
    dir_to_player: Vec2,
) {
    if dist <= ai.attack_range && ai.attack_cooldown <= 0.0 {
        begin_windup(ai, vel, facing, animator, profile, dir_to_player);
        return;
    }

    let keep_distance = ai.preferred_range.max(26.0);
    let was_moving = vel.0.length_squared() > 1.0;
    let resume_distance = if was_moving {
        keep_distance
    } else {
        keep_distance + 6.0
    };
    if dist > resume_distance {
        vel.0 = dir_to_player * ai.move_speed;
        animator.play(ROW_WALK, 6, 9.0, true);
    } else {
        vel.0 = Vec2::ZERO;
        animator.play(ROW_IDLE, 4, 6.0, true);
    }
}

/// Skeleton: keep orbiting at preferred range, reversing direction between
/// orbit beats, then dart straight in with a quick lunging scimitar slash.
fn tick_skeleton(
    profile: &EnemyProfile,
    ai: &mut EnemyAi,
    vel: &mut Velocity,
    facing: &mut Facing,
    animator: &mut SpriteAnimator,
    dist: f32,
    dir_to_player: Vec2,
    dt: f32,
) {
    let orbit_radius = ai.preferred_range.max(48.0);
    let enter_strafe_dist = orbit_radius + 30.0;
    let leave_strafe_dist = orbit_radius + 54.0;

    match ai.state {
        EnemyAiState::Strafe => {
            ai.state_timer -= dt;
            if ai.state_timer <= 0.0 {
                if ai.attack_cooldown <= 0.0 && dist <= ai.attack_range {
                    begin_windup(ai, vel, facing, animator, profile, dir_to_player);
                    return;
                }
                ai.strafe_dir = if ai.strafe_dir >= 0.0 { -1.0 } else { 1.0 };
                ai.state_timer = 0.45;
            }

            if dist > leave_strafe_dist {
                ai.state = EnemyAiState::Chase;
                ai.state_timer = 0.0;
                vel.0 = dir_to_player * ai.move_speed;
                animator.play(ROW_WALK, 6, 9.0, true);
                return;
            }

            let radial_error = dist - orbit_radius;
            let perp = Vec2::new(-dir_to_player.y, dir_to_player.x) * ai.strafe_dir;
            let radial = dir_to_player * (radial_error * 0.05).clamp(-1.0, 1.0);
            let mut move_dir = perp + radial;
            if move_dir.length_squared() < 0.0001 {
                move_dir = perp;
            }
            let move_dir = move_dir.normalize_or_zero();
            vel.0 = move_dir * ai.move_speed * 0.82;
            animator.play(ROW_WALK, 6, 9.0, true);
        }
        _ => {
            // Chase: approach until close enough to begin the orbiting dance.
            if dist <= enter_strafe_dist {
                ai.state = EnemyAiState::Strafe;
                ai.state_timer = 0.22;
                vel.0 = Vec2::ZERO;
                animator.play(ROW_IDLE, 4, 6.0, true);
            } else {
                vel.0 = dir_to_player * ai.move_speed;
                animator.play(ROW_WALK, 6, 9.0, true);
            }
        }
    }
}

/// Crossbowman / Acolyte: maintain preferred range band, back away when the
/// player closes in, hold ground in the band, and fire only with clear LOS.
#[allow(clippy::too_many_arguments)]
fn tick_ranged(
    pos: Vec2,
    player_pos: Vec2,
    dist: f32,
    dir_to_player: Vec2,
    profile: &EnemyProfile,
    ai: &mut EnemyAi,
    vel: &mut Velocity,
    facing: &mut Facing,
    animator: &mut SpriteAnimator,
    grid: &WorldCollisionGrid,
) {
    let (min_range, max_range) = match profile.attack {
        AttackKind::Crossbow {
            min_range,
            max_range,
            ..
        } => (min_range, max_range),
        AttackKind::Acolyte {
            min_range,
            max_range,
            ..
        } => (min_range, max_range),
        AttackKind::Melee { .. } => (150.0, 240.0),
    };

    let has_los = grid.has_line_of_sight(pos, player_pos);

    // Fire when ready, with LOS, and inside the preferred band.
    if has_los
        && ai.attack_cooldown <= 0.0
        && dist >= min_range
        && dist <= max_range + 4.0
    {
        begin_windup(ai, vel, facing, animator, profile, dir_to_player);
        return;
    }

    let perp = Vec2::new(-dir_to_player.y, dir_to_player.x) * ai.strafe_dir;
    let was_moving = vel.0.length_squared() > 1.0;
    let retreat_threshold = if was_moving { min_range + 8.0 } else { min_range - 4.0 };
    let advance_threshold = if was_moving { max_range - 6.0 } else { max_range + 4.0 };
    let move_dir = if !has_los {
        // Reposition to regain line of sight with a slight diagonal cut.
        (dir_to_player + perp * 0.2).normalize_or_zero()
    } else if dist < retreat_threshold {
        // Player closed in: retreat while keeping a shallow sidestep.
        let away = -dir_to_player + perp * 0.3;
        away.normalize_or_zero()
    } else if dist > advance_threshold {
        dir_to_player
    } else {
        // In the preferred band: root and aim (or recover after firing).
        Vec2::ZERO
    };

    if move_dir.length_squared() > 0.001 {
        vel.0 = move_dir * ai.move_speed;
        animator.play(ROW_WALK, 6, 9.0, true);
    } else {
        vel.0 = Vec2::ZERO;
        animator.play(ROW_IDLE, 4, 6.0, true);
    }
}

fn begin_windup(
    ai: &mut EnemyAi,
    vel: &mut Velocity,
    facing: &mut Facing,
    animator: &mut SpriteAnimator,
    profile: &EnemyProfile,
    dir: Vec2,
) {
    ai.state = EnemyAiState::Windup;
    ai.state_timer = profile.windup;
    ai.attack_hit_spawned = false;
    facing.0 = facing_dir(dir);
    vel.0 = Vec2::ZERO;
    animator.force_play(
        ROW_ATTACK,
        ATTACK_FRAMES,
        attack_anim_fps(profile),
        false,
    );
}

#[allow(clippy::too_many_arguments)]
fn tick_attack_phase(
    entity: Entity,
    pos: Vec2,
    stats: &CombatStats,
    profile: &EnemyProfile,
    ai: &mut EnemyAi,
    vel: &mut Velocity,
    facing: &mut Facing,
    animator: &mut SpriteAnimator,
    player_pos: Vec2,
    commands: &mut Commands,
    assets: &GameAssets,
    vfx_writer: &mut MessageWriter<SpawnVfxMessage>,
    sfx_writer: &mut MessageWriter<PlaySfxMessage>,
    shake_writer: &mut MessageWriter<CameraShakeMessage>,
    dt: f32,
) {
    match ai.state {
        EnemyAiState::Windup => {
            vel.0 = Vec2::ZERO;
            if animator.row != ROW_ATTACK {
                animator.force_play(
                    ROW_ATTACK,
                    ATTACK_FRAMES,
                    attack_anim_fps(profile),
                    false,
                );
            }

            // Track the player during the telegraph, then commit on active start.
            let to_player = player_pos - pos;
            if to_player.length_squared() > 0.01 {
                facing.0 = to_player.normalize();
            }

            ai.state_timer -= dt;
            if ai.state_timer <= 0.0 {
                let dir = facing_dir(facing.0);
                ai.state = EnemyAiState::AttackActive;
                ai.state_timer = profile.active;
                perform_attack_start(
                    entity,
                    pos,
                    dir,
                    stats,
                    profile,
                    ai,
                    commands,
                    assets,
                    vfx_writer,
                    sfx_writer,
                    shake_writer,
                );
                ai.attack_hit_spawned = true;
                if profile.lunge_speed > 0.0 {
                    vel.0 = dir * profile.lunge_speed;
                }
            }
        }
        EnemyAiState::AttackActive => {
            if !ai.attack_hit_spawned {
                let dir = facing_dir(facing.0);
                perform_attack_start(
                    entity,
                    pos,
                    dir,
                    stats,
                    profile,
                    ai,
                    commands,
                    assets,
                    vfx_writer,
                    sfx_writer,
                    shake_writer,
                );
                ai.attack_hit_spawned = true;
            }

            let dir = facing_dir(facing.0);
            if profile.lunge_speed > 0.0 {
                vel.0 = dir * profile.lunge_speed;
            } else {
                vel.0 = Vec2::ZERO;
            }

            ai.state_timer -= dt;
            if ai.state_timer <= 0.0 {
                vel.0 = Vec2::ZERO;
                ai.state = EnemyAiState::Recover;
                ai.state_timer = profile.recover;
            }
        }
        EnemyAiState::Recover => {
            vel.0 = Vec2::ZERO;
            if animator.row != ROW_ATTACK {
                animator.force_play(
                    ROW_ATTACK,
                    ATTACK_FRAMES,
                    attack_anim_fps(profile),
                    false,
                );
            }
            ai.state_timer -= dt;
            if ai.state_timer <= 0.0 {
                ai.state = EnemyAiState::Chase;
                ai.state_timer = 0.0;
                ai.attack_hit_spawned = false;
                animator.play(ROW_IDLE, 4, 6.0, true);
            }
        }
        _ => {}
    }
}

// ---------------------------------------------------------------------------
// Attack spawning
// ---------------------------------------------------------------------------

#[allow(clippy::too_many_arguments)]
fn perform_attack_start(
    entity: Entity,
    pos: Vec2,
    dir: Vec2,
    stats: &CombatStats,
    profile: &EnemyProfile,
    ai: &mut EnemyAi,
    commands: &mut Commands,
    assets: &GameAssets,
    vfx_writer: &mut MessageWriter<SpawnVfxMessage>,
    sfx_writer: &mut MessageWriter<PlaySfxMessage>,
    shake_writer: &mut MessageWriter<CameraShakeMessage>,
) {
    let dir = facing_dir(dir);
    ai.attack_cooldown = profile.active + profile.recover + profile.attack_pause;

    match profile.attack {
        AttackKind::Melee {
            hit_offset,
            hit_radius,
            heavy,
            vfx,
            vfx_scale,
            sfx,
            sfx_volume,
            camera_trauma,
        } => {
            let offset = dir * hit_offset;
            commands.spawn((
                ActiveHitbox {
                    owner: entity,
                    faction: Faction::Enemy,
                    offset,
                    radius: hit_radius,
                    damage: stats.base_damage,
                    poise_damage: profile.poise_damage,
                    knockback: profile.knockback,
                    parryable: true,
                    heavy,
                    is_fire: false,
                    timer: profile.active,
                    already_hit: Vec::with_capacity(2),
                },
                Faction::Enemy,
                WorldEntity,
                Transform::from_xyz(pos.x + offset.x, pos.y + offset.y, Z_SLASH_VFX),
            ));

            vfx_writer.write(SpawnVfxMessage {
                kind: vfx,
                position: pos + dir * (hit_offset * 0.8),
                direction: dir,
                scale: vfx_scale,
                count: 1,
            });
            sfx_writer.write(PlaySfxMessage::with_volume(sfx, sfx_volume));
            if camera_trauma > 0.0 {
                shake_writer.write(CameraShakeMessage {
                    trauma: camera_trauma,
                    direction: dir,
                });
            }
        }
        AttackKind::Crossbow { projectile_speed, .. } => {
            let muzzle = pos + dir * 16.0;
            spawn_enemy_projectile(
                commands,
                assets,
                entity,
                ProjectileKind::CrossbowBolt,
                muzzle,
                dir,
                projectile_speed,
                0.0,
                stats,
                profile,
            );
            sfx_writer.write(PlaySfxMessage::with_volume(SfxKind::CrossbowFire, 0.80));
        }
        AttackKind::Acolyte {
            projectile_speed,
            homing_strength,
            ..
        } => {
            let muzzle = pos + dir * 18.0;
            spawn_enemy_projectile(
                commands,
                assets,
                entity,
                ProjectileKind::DarkOrb,
                muzzle,
                dir,
                projectile_speed,
                homing_strength,
                stats,
                profile,
            );
            sfx_writer.write(PlaySfxMessage::with_volume(SfxKind::DarkCast, 0.85));
            vfx_writer.write(SpawnVfxMessage {
                kind: VfxKind::DarkBurst,
                position: muzzle,
                direction: dir,
                scale: 0.9,
                count: 6,
            });
        }
    }
}

#[allow(clippy::too_many_arguments)]
fn spawn_enemy_projectile(
    commands: &mut Commands,
    assets: &GameAssets,
    owner: Entity,
    kind: ProjectileKind,
    pos: Vec2,
    dir: Vec2,
    speed: f32,
    homing_strength: f32,
    stats: &CombatStats,
    profile: &EnemyProfile,
) {
    let (particle_index, radius, lifetime, scale) = match kind {
        ProjectileKind::CrossbowBolt => (BOLT_PARTICLE_INDEX, 4.0f32, 2.6f32, 1.15f32),
        ProjectileKind::DarkOrb => (ORB_PARTICLE_INDEX, 7.0f32, 4.0f32, 1.45f32),
        ProjectileKind::CinderFireWave => (0usize, 8.0f32, 3.0f32, 1.4f32),
    };

    commands.spawn((
        Projectile {
            owner,
            faction: Faction::Enemy,
            velocity: dir * speed,
            homing_strength,
            damage: stats.base_damage,
            poise_damage: profile.poise_damage,
            knockback: profile.knockback,
            radius,
            lifetime,
            kind,
            trail_timer: 0.0,
        },
        Sprite::from_atlas_image(
            assets.particles_image.clone(),
            TextureAtlas {
                layout: assets.particles_layout.clone(),
                index: particle_index,
            },
        ),
        Transform::from_xyz(pos.x, pos.y, Z_PROJECTILE).with_scale(Vec3::splat(scale)),
        WorldEntity,
    ));
}

fn facing_dir(v: Vec2) -> Vec2 {
    if v.length_squared() > 0.0001 {
        v.normalize()
    } else {
        Vec2::X
    }
}
