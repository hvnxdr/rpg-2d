//! Audio asset loading, one-shot SFX playback with pitch variance, and
//! atmospheric ambient/boss music crossfading.

use std::collections::HashMap;

use bevy::audio::{AudioSink, AudioSinkPlayback, Volume};
use bevy::prelude::*;
use rand::Rng;

use crate::shared::*;

/// Minimum interval between identical SFX triggers to avoid stacking sounds
/// (e.g. multi-hit cleave procs) into clipping distortion.
const SFX_THROTTLE_SECS: f32 = 0.025;

const AMBIENT_TITLE_VOLUME: f32 = 0.14;
const AMBIENT_EXPLORE_VOLUME: f32 = 0.26;
const BOSS_BASE_VOLUME: f32 = 0.36;
const BOSS_PHASE2_VOLUME: f32 = 0.44;
const BOSS_PHASE2_SPEED: f32 = 1.06;

/// How quickly music fades toward its target linear volume (1/s, exponential).
const MUSIC_FADE_SPEED: f32 = 3.2;

/// Global audio preferences toggled at runtime (`M` to mute/unmute).
#[derive(Resource, Debug, Clone, Copy)]
pub struct AudioSettings {
    pub muted: bool,
}

impl Default for AudioSettings {
    fn default() -> Self {
        Self { muted: false }
    }
}

/// Marker for the looping exploration/title ambience entity.
#[derive(Component, Debug, Clone, Copy)]
pub struct AmbientTrack;

/// Marker for the looping boss-fight drone entity.
#[derive(Component, Debug, Clone, Copy)]
pub struct BossTrack;

/// Persistent music director state (spawn latch, smoothed volumes, boss phase).
#[derive(Resource, Debug)]
pub struct MusicDirector {
    spawned: bool,
    ambient_current: f32,
    ambient_target: f32,
    boss_current: f32,
    boss_target: f32,
    boss_speed_target: f32,
    active_boss: Option<ActiveBoss>,
    boss_phase: u8,
    hud_had_boss: bool,
}

impl Default for MusicDirector {
    fn default() -> Self {
        Self {
            spawned: false,
            ambient_current: 0.0,
            ambient_target: AMBIENT_TITLE_VOLUME,
            boss_current: 0.0,
            boss_target: 0.0,
            boss_speed_target: 1.0,
            active_boss: None,
            boss_phase: 0,
            hud_had_boss: false,
        }
    }
}

pub struct GameAudioPlugin;

impl Plugin for GameAudioPlugin {
    fn build(&self, app: &mut App) {
        // Idempotent in Bevy 0.20, keeps the audio plugin self-contained.
        app.add_message::<PlaySfxMessage>();
        app.add_message::<BossEncounterMessage>();
        app.init_resource::<AudioSettings>();
        app.init_resource::<MusicDirector>();
        app.add_systems(Startup, load_audio_assets_system);
        app.add_systems(
            Update,
            (
                toggle_mute_system,
                play_sfx_system,
                manage_ambient_music_system,
            )
                .chain(),
        );
    }
}

/// Loads all 25 SFX WAVs plus the three looping/music tracks into [`GameAssets`].
///
/// Can be called directly from another startup system, or left to this plugin's
/// own `Startup` system.
pub fn load_audio_assets(asset_server: &AssetServer, assets: &mut GameAssets) {
    const SFX_FILES: [(SfxKind, &str); 25] = [
        (SfxKind::SwordSwing1, "audio/sword_swing_1.wav"),
        (SfxKind::SwordSwing2, "audio/sword_swing_2.wav"),
        (SfxKind::SwordHeavy, "audio/sword_heavy.wav"),
        (SfxKind::HitFlesh, "audio/hit_flesh.wav"),
        (SfxKind::HitArmor, "audio/hit_armor.wav"),
        (SfxKind::HitHeavy, "audio/hit_heavy.wav"),
        (SfxKind::ParryChime, "audio/parry_chime.wav"),
        (SfxKind::RiposteImpact, "audio/riposte_impact.wav"),
        (SfxKind::BlockClang, "audio/block_clang.wav"),
        (SfxKind::RollWhoosh, "audio/roll_whoosh.wav"),
        (SfxKind::FootstepStone, "audio/footstep_stone.wav"),
        (SfxKind::EstusDrink, "audio/estus_drink.wav"),
        (SfxKind::SoulAbsorb, "audio/soul_absorb.wav"),
        (SfxKind::BonfireLit, "audio/bonfire_lit.wav"),
        (SfxKind::LeverClank, "audio/lever_clank.wav"),
        (SfxKind::GateOpen, "audio/gate_open.wav"),
        (SfxKind::FogEnter, "audio/fog_enter.wav"),
        (SfxKind::PlayerHurt, "audio/player_hurt.wav"),
        (SfxKind::YouDied, "audio/you_died.wav"),
        (SfxKind::BossSlain, "audio/boss_slain.wav"),
        (SfxKind::BellToll, "audio/bell_toll.wav"),
        (SfxKind::BossRoar, "audio/boss_roar.wav"),
        (SfxKind::FireWave, "audio/fire_wave.wav"),
        (SfxKind::DarkCast, "audio/dark_cast.wav"),
        (SfxKind::CrossbowFire, "audio/crossbow_fire.wav"),
    ];

    for (kind, path) in SFX_FILES {
        assets
            .sfx
            .insert(kind, asset_server.load::<AudioSource>(path));
    }

    assets.ambient_cathedral = asset_server.load("audio/ambient_cathedral.wav");
    assets.boss_drone = asset_server.load("audio/boss_drone.wav");
    assets.bonfire_loop = asset_server.load("audio/bonfire_loop.wav");
}

fn load_audio_assets_system(
    asset_server: Option<Res<AssetServer>>,
    assets: Option<ResMut<GameAssets>>,
) {
    if let (Some(asset_server), Some(mut assets)) = (asset_server, assets) {
        load_audio_assets(&asset_server, &mut assets);
    }
}

fn toggle_mute_system(
    keys: Option<Res<ButtonInput<KeyCode>>>,
    mut settings: ResMut<AudioSettings>,
) {
    let Some(keys) = keys else {
        return;
    };
    if keys.just_pressed(KeyCode::KeyM) {
        settings.muted = !settings.muted;
    }
}

/// Plays one-shot SFX messages with pitch variance and per-kind throttling.
pub fn play_sfx_system(
    time: Res<Time>,
    settings: Res<AudioSettings>,
    assets: Option<Res<GameAssets>>,
    mut reader: MessageReader<PlaySfxMessage>,
    mut last_played: Local<HashMap<SfxKind, f32>>,
    mut commands: Commands,
) {
    let now = time.elapsed_secs();

    for msg in reader.read() {
        if settings.muted {
            continue;
        }
        let Some(assets) = assets.as_ref() else {
            continue;
        };
        let Some(handle) = assets.sfx.get(&msg.kind) else {
            continue;
        };

        if let Some(&last) = last_played.get(&msg.kind) {
            if now - last < SFX_THROTTLE_SECS {
                continue;
            }
        }

        let jitter = msg.pitch_jitter.abs();
        let offset = if jitter > 0.0 {
            rand::rng().random_range(-jitter..=jitter)
        } else {
            0.0
        };
        let speed = (1.0 + offset).clamp(0.25, 4.0);
        let volume = msg.volume.max(0.0);

        last_played.insert(msg.kind, now);

        commands.spawn((
            AudioPlayer::new(handle.clone()),
            PlaybackSettings::DESPAWN
                .with_volume(Volume::Linear(volume))
                .with_speed(speed),
        ));
    }
}

/// Maintains two looping music sinks and smoothly crossfades them based on game
/// state and boss encounter status. Safe when assets are missing/unloaded or
/// when no audio device/sink exists (headless runs).
pub fn manage_ambient_music_system(
    mut commands: Commands,
    asset_server: Option<Res<AssetServer>>,
    assets: Option<Res<GameAssets>>,
    time: Res<Time>,
    settings: Res<AudioSettings>,
    game_state: Option<Res<State<GameState>>>,
    hud: Option<Res<ActiveBossHud>>,
    mut boss_messages: MessageReader<BossEncounterMessage>,
    mut director: ResMut<MusicDirector>,
    mut ambient_sinks: Query<&mut AudioSink, (With<AmbientTrack>, Without<BossTrack>)>,
    mut boss_sinks: Query<&mut AudioSink, (With<BossTrack>, Without<AmbientTrack>)>,
) {
    // Boss encounter messages are authoritative for start/stop/phase changes.
    for msg in boss_messages.read() {
        if msg.started {
            director.active_boss = Some(msg.boss);
            director.boss_phase = msg.phase;
        } else if director.active_boss == Some(msg.boss) || director.active_boss.is_none() {
            director.active_boss = None;
            director.boss_phase = 0;
        }
    }

    // Also mirror ActiveBossHud when present, including clearing when the HUD
    // transitions from an active boss to none.
    if let Some(hud) = hud.as_deref() {
        if let Some(hud_boss) = hud.boss {
            director.active_boss = Some(hud_boss);
            director.boss_phase = hud.phase;
            director.hud_had_boss = true;
        } else if director.hud_had_boss {
            director.active_boss = None;
            director.boss_phase = 0;
            director.hud_had_boss = false;
        }
    }

    let state = game_state
        .as_ref()
        .map(|state| *state.get())
        .unwrap_or(GameState::Title);

    let boss_active = director.active_boss.is_some() && matches!(state, GameState::Playing);
    let vaelor_phase2 = boss_active
        && director.active_boss == Some(ActiveBoss::Vaelor)
        && director.boss_phase >= 2;

    let ambient_base = if boss_active {
        0.05
    } else {
        match state {
            GameState::Title | GameState::Dead => AMBIENT_TITLE_VOLUME,
            _ => AMBIENT_EXPLORE_VOLUME,
        }
    };
    let boss_base = if boss_active {
        if vaelor_phase2 {
            BOSS_PHASE2_VOLUME
        } else {
            BOSS_BASE_VOLUME
        }
    } else {
        0.0
    };

    director.ambient_target = if settings.muted { 0.0 } else { ambient_base };
    director.boss_target = if settings.muted { 0.0 } else { boss_base };
    director.boss_speed_target = if vaelor_phase2 {
        BOSS_PHASE2_SPEED
    } else {
        1.0
    };

    // Smooth exponential crossfade toward targets.
    let dt = time.delta_secs().clamp(0.0, 0.1);
    let blend = 1.0 - (-MUSIC_FADE_SPEED * dt).exp();
    director.ambient_current += (director.ambient_target - director.ambient_current) * blend;
    director.boss_current += (director.boss_target - director.boss_current) * blend;
    if (director.ambient_target - director.ambient_current).abs() < 0.0005 {
        director.ambient_current = director.ambient_target;
    }
    if (director.boss_target - director.boss_current).abs() < 0.0005 {
        director.boss_current = director.boss_target;
    }

    // Spawn the two looping track entities once their assets finish loading.
    if !director.spawned {
        if let (Some(asset_server), Some(assets)) = (asset_server.as_deref(), assets.as_deref()) {
            let ambient_loaded = assets.ambient_cathedral.is_strong()
                && asset_server.is_loaded(&assets.ambient_cathedral);
            let boss_loaded = assets.boss_drone.is_strong()
                && asset_server.is_loaded(&assets.boss_drone);

            if ambient_loaded && boss_loaded {
                director.spawned = true;
                commands.spawn((
                    AmbientTrack,
                    AudioPlayer::new(assets.ambient_cathedral.clone()),
                    PlaybackSettings::LOOP
                        .with_volume(Volume::Linear(director.ambient_current)),
                ));
                commands.spawn((
                    BossTrack,
                    AudioPlayer::new(assets.boss_drone.clone()),
                    PlaybackSettings::LOOP.with_volume(Volume::Linear(director.boss_current)),
                ));
            }
        }
    }

    // Apply smoothed volumes to whichever sinks currently exist. If the audio
    // device/sink is absent (headless tests), these loops simply do nothing.
    for mut sink in &mut ambient_sinks {
        sink.set_volume(Volume::Linear(director.ambient_current));
    }
    for mut sink in &mut boss_sinks {
        sink.set_volume(Volume::Linear(director.boss_current));
        if (sink.speed() - director.boss_speed_target).abs() > 0.001 {
            sink.set_speed(director.boss_speed_target);
        }
    }
}
