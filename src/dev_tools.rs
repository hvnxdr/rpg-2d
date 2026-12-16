//! F-key-free playtest & developer harness for "Ashes of the Sunken Cathedral":
//! - `` ` `` (Backtick) Dev Drawer overlay (warps, gizmos, slow-mo, god mode, perf HUD, reset)
//! - `\` / Mouse Thumb (`Back`) / Gamepad `Select` -> Instant 10-second playtest telemetry clip + PNG screenshot
//! - `[` / `]` -> Step game speed down/up (`0.2x`, `0.35x`, `0.5x`, `1.0x`)
//! - Live `Gizmos` hitbox / i-frame / parry-window / telegraph visualizer
//! - Hot-reloadable `assets/tuning.json` (zero recompile feel iteration)
//! - External `dev_cmd.json` command watcher (agent/script can control the live running game)

use std::collections::VecDeque;
use std::fs;
use std::path::{Path, PathBuf};
use std::time::SystemTime;

use bevy::ecs::system::SystemParam;
use bevy::prelude::*;
use bevy::render::view::window::screenshot::{save_to_disk, Screenshot};
use serde::{Deserialize, Serialize};

use crate::enemies::{bell_keeper::spawn_bell_keeper, vaelor::spawn_vaelor};
use crate::shared::*;
use crate::vfx::VaelorBrazierAura;
use crate::world::level_data::LevelBlueprint;
use crate::world::CachedLevelBlueprint;

const SPEED_STEPS: [f32; 4] = [0.2, 0.35, 0.5, 1.0];
const MAX_TELEMETRY_SAMPLES: usize = 600; // 10 seconds @ 60Hz
const MAX_TELEMETRY_EVENTS: usize = 256;

const COL_OBSIDIAN: Color = Color::srgba(0.045, 0.042, 0.055, 0.92);
const COL_BUTTON_IDLE: Color = Color::srgba(0.11, 0.10, 0.13, 0.95);
const COL_BUTTON_HOVER: Color = Color::srgba(0.20, 0.17, 0.13, 0.98);
const COL_BUTTON_ACTIVE: Color = Color::srgba(0.28, 0.20, 0.10, 0.98);
const COL_BRONZE: Color = Color::srgba(0.56, 0.45, 0.28, 0.92);
const COL_GOLD: Color = Color::srgb(0.95, 0.78, 0.42);
const COL_PARCHMENT: Color = Color::srgb(0.92, 0.88, 0.78);
const COL_DIM: Color = Color::srgb(0.65, 0.62, 0.58);

// ---------------------------------------------------------------------------
// Public Command Schema (usable from UI, hotkeys, and external `dev_cmd.json`)
// ---------------------------------------------------------------------------

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
pub enum WarpTarget {
    Courtyard,
    Cloister,
    BellKeeper,
    Bridge,
    VaelorP1,
    VaelorP2,
}

impl WarpTarget {
    pub fn label(self) -> &'static str {
        match self {
            WarpTarget::Courtyard => "COURTYARD",
            WarpTarget::Cloister => "CLOISTER BONFIRE",
            WarpTarget::BellKeeper => "BELL-KEEPER",
            WarpTarget::Bridge => "BRIDGE OF CINDERS",
            WarpTarget::VaelorP1 => "VAELOR PHASE 1",
            WarpTarget::VaelorP2 => "VAELOR PHASE 2",
        }
    }

    pub fn tile_coords(self, bp: &LevelBlueprint) -> (usize, usize) {
        match self {
            WarpTarget::Courtyard => bp.player_start_tile,
            WarpTarget::Cloister => {
                let bf = bp.bonfires[1];
                (bf.tile_x, bf.tile_y.saturating_sub(2))
            }
            WarpTarget::BellKeeper => (84, 50),
            WarpTarget::Bridge => (18, 75),
            WarpTarget::VaelorP1 | WarpTarget::VaelorP2 => (90, 78),
        }
    }
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub enum DevCommand {
    Warp(WarpTarget),
    SetAimMode(AimMode),
    CycleAimMode,
    ToggleAimReticle,
    SetGizmos(bool),
    ToggleGizmos,
    SetGodMode(bool),
    ToggleGodMode,
    SetSlowMo(f32),
    StepSlowMo(i8),
    CycleSlowMo,
    SetPerfHud(bool),
    TogglePerfHud,
    RefillPlayer,
    ResetEncounter,
    CaptureClip(Option<String>),
    GrantSouls(u32),
    ReloadTuning,
}

#[derive(Message, Debug, Clone)]
pub struct DevCommandMessage(pub DevCommand);

/// Parses either a single `DevCommand` JSON object or a JSON array of `DevCommand`s.
pub fn parse_dev_commands_json(raw: &str) -> Result<Vec<DevCommand>, serde_json::Error> {
    let trimmed = raw.trim();
    if trimmed.starts_with('[') {
        serde_json::from_str::<Vec<DevCommand>>(trimmed)
    } else {
        serde_json::from_str::<DevCommand>(trimmed).map(|c| vec![c])
    }
}

// ---------------------------------------------------------------------------
// Telemetry Ring Buffer
// ---------------------------------------------------------------------------

#[derive(Debug, Clone, Serialize)]
pub struct TelemetryEnemySnap {
    pub kind: String,
    pub pos: [f32; 2],
    pub dist: f32,
    pub hp: f32,
    pub max_hp: f32,
    pub state: String,
    pub riposteable: bool,
}

#[derive(Debug, Clone, Serialize)]
pub struct TelemetrySample {
    pub t: f32,
    pub player_pos: [f32; 2],
    pub facing: [f32; 2],
    pub hp: f32,
    pub max_hp: f32,
    pub stamina: f32,
    pub max_stamina: f32,
    pub action: String,
    pub invuln_timer: f32,
    pub from_roll: bool,
    pub parry_window_active: bool,
    pub buffered_input: Option<String>,
    pub active_hitboxes: usize,
    pub nearest_enemies: Vec<TelemetryEnemySnap>,
}

#[derive(Debug, Clone, Serialize)]
pub struct TelemetryEvent {
    pub t: f32,
    pub kind: String,
    pub detail: String,
}

#[derive(Debug, Clone, Serialize)]
struct ClipDumpPayload {
    pub clip_id: u32,
    pub note: Option<String>,
    pub zone: String,
    pub time_scale: f32,
    pub god_mode: bool,
    pub active_boss: Option<String>,
    pub tuning: TuningConfig,
    pub events: Vec<TelemetryEvent>,
    pub samples: Vec<TelemetrySample>,
}

#[derive(Resource)]
struct PlaytestRecorder {
    samples: VecDeque<TelemetrySample>,
    events: VecDeque<TelemetryEvent>,
    next_clip_initialized: bool,
}

impl Default for PlaytestRecorder {
    fn default() -> Self {
        Self {
            samples: VecDeque::with_capacity(MAX_TELEMETRY_SAMPLES),
            events: VecDeque::with_capacity(MAX_TELEMETRY_EVENTS),
            next_clip_initialized: false,
        }
    }
}

impl PlaytestRecorder {
    fn push_sample(&mut self, sample: TelemetrySample) {
        if self.samples.len() >= MAX_TELEMETRY_SAMPLES {
            self.samples.pop_front();
        }
        self.samples.push_back(sample);
    }

    fn push_event(&mut self, t: f32, kind: impl Into<String>, detail: impl Into<String>) {
        if self.events.len() >= MAX_TELEMETRY_EVENTS {
            self.events.pop_front();
        }
        self.events.push_back(TelemetryEvent {
            t,
            kind: kind.into(),
            detail: detail.into(),
        });
    }
}

// ---------------------------------------------------------------------------
// File Watchers (Tuning & External Dev Commands)
// ---------------------------------------------------------------------------

#[derive(Resource)]
struct FileWatchState {
    tuning_path: PathBuf,
    tuning_mtime: Option<SystemTime>,
    cmd_path: PathBuf,
    poll_accum: f32,
    loaded_once: bool,
}

impl Default for FileWatchState {
    fn default() -> Self {
        Self {
            tuning_path: PathBuf::from("assets/tuning.json"),
            tuning_mtime: None,
            cmd_path: PathBuf::from("dev_cmd.json"),
            poll_accum: 0.0,
            loaded_once: false,
        }
    }
}

// ---------------------------------------------------------------------------
// UI Marker Components
// ---------------------------------------------------------------------------

#[derive(Component)]
struct DevDrawerRoot;

#[derive(Component)]
struct DevStatusBadgeRoot;

#[derive(Component)]
struct DevStatusBadgeText;

#[derive(Component)]
struct DevDrawerHeaderStatus;

#[derive(Component, Clone)]
struct DevButtonAction(DevCommand);

#[derive(Component, Clone, Copy)]
enum DevToggleKind {
    AimMode,
    AimReticle,
    Gizmos,
    GodMode,
    SlowMo,
    PerfHud,
}

#[derive(Component)]
struct DevToggleLabel(DevToggleKind);

// ---------------------------------------------------------------------------
// Plugin
// ---------------------------------------------------------------------------

pub struct DevToolsPlugin;

impl Plugin for DevToolsPlugin {
    fn build(&self, app: &mut App) {
        app.add_message::<DevCommandMessage>()
            .init_resource::<PlaytestRecorder>()
            .init_resource::<FileWatchState>()
            .add_systems(Startup, (load_initial_tuning_system, spawn_dev_overlay_ui_system))
            .add_systems(
                FixedUpdate,
                record_telemetry_sample_system.run_if(in_state(GameState::Playing)),
            )
            .add_systems(
                Update,
                (
                    poll_tuning_and_dev_cmd_files_system,
                    dev_hotkeys_system,
                    record_telemetry_events_system,
                    execute_dev_commands_system,
                    draw_dev_gizmos_system.run_if(in_state(GameState::Playing)),
                    sync_dev_ui_system,
                )
                    .chain(),
            );
    }
}

// ---------------------------------------------------------------------------
// Tuning & External Command Watching
// ---------------------------------------------------------------------------

fn reload_tuning_from_disk(
    path: &Path,
    tuning: &mut TuningConfig,
    dev: &mut DevToolsState,
    announce: bool,
) -> Option<SystemTime> {
    let meta = fs::metadata(path).ok();
    let mtime = meta.and_then(|m| m.modified().ok());
    let Ok(raw) = fs::read_to_string(path) else {
        return mtime;
    };
    match serde_json::from_str::<TuningConfig>(&raw) {
        Ok(parsed) => {
            *tuning = parsed;
            dev.last_tuning_status = "tuning.json: OK".into();
            if announce {
                dev.show_toast("TUNING.JSON RELOADED");
                info!("Hot-reloaded assets/tuning.json");
            }
        }
        Err(err) => {
            dev.last_tuning_status = format!("tuning.json ERR: {}", err);
            dev.show_toast("TUNING.JSON PARSE ERROR");
            warn!("Failed to parse {}: {}", path.display(), err);
        }
    }
    mtime
}

fn load_initial_tuning_system(
    mut watcher: ResMut<FileWatchState>,
    mut tuning: ResMut<TuningConfig>,
    mut dev: ResMut<DevToolsState>,
) {
    let mtime = reload_tuning_from_disk(&watcher.tuning_path, &mut tuning, &mut dev, false);
    watcher.tuning_mtime = mtime;
    watcher.loaded_once = true;
}

fn poll_tuning_and_dev_cmd_files_system(
    real_time: Res<Time<Real>>,
    mut watcher: ResMut<FileWatchState>,
    mut tuning: ResMut<TuningConfig>,
    mut dev: ResMut<DevToolsState>,
    mut cmd_writer: MessageWriter<DevCommandMessage>,
) {
    if dev.toast_timer > 0.0 {
        dev.toast_timer = (dev.toast_timer - real_time.delta_secs()).max(0.0);
    }

    watcher.poll_accum += real_time.delta_secs();
    if watcher.poll_accum < 0.22 {
        return;
    }
    watcher.poll_accum = 0.0;

    // 1. Check `assets/tuning.json` for mtime change
    if let Ok(meta) = fs::metadata(&watcher.tuning_path) {
        if let Ok(mtime) = meta.modified() {
            if watcher.tuning_mtime != Some(mtime) {
                watcher.tuning_mtime =
                    reload_tuning_from_disk(&watcher.tuning_path, &mut tuning, &mut dev, watcher.loaded_once);
            }
        }
    }

    // 2. Check `dev_cmd.json` for external agent/script commands
    if watcher.cmd_path.is_file() {
        match fs::read_to_string(&watcher.cmd_path) {
            Ok(raw) => {
                let _ = fs::remove_file(&watcher.cmd_path);
                if !raw.trim().is_empty() {
                    match parse_dev_commands_json(&raw) {
                        Ok(cmds) => {
                            let count = cmds.len();
                            for c in cmds {
                                cmd_writer.write(DevCommandMessage(c));
                            }
                            info!("Executed {} command(s) from dev_cmd.json", count);
                        }
                        Err(err) => {
                            dev.show_toast("DEV_CMD.JSON PARSE ERROR");
                            warn!("Invalid dev_cmd.json: {}", err);
                        }
                    }
                }
            }
            Err(err) => {
                warn!("Could not read dev_cmd.json: {}", err);
            }
        }
    }
}

// ---------------------------------------------------------------------------
// F-Key-Free Hotkeys (Backtick Drawer, `\` / Mouse Back / Select Clip, `[` `]` Slow-Mo)
// ---------------------------------------------------------------------------

fn dev_hotkeys_system(
    keys: Res<ButtonInput<KeyCode>>,
    mouse: Res<ButtonInput<MouseButton>>,
    gamepads: Query<&Gamepad>,
    mut dev: ResMut<DevToolsState>,
    mut cmd_writer: MessageWriter<DevCommandMessage>,
) {
    // 1. Toggle Dev Drawer with Backtick (`)
    if keys.just_pressed(KeyCode::Backquote) {
        dev.drawer_open = !dev.drawer_open;
        return;
    }

    // 2. Always-live mid-combat "Pin Telemetry Clip" (`\` or Mouse Back thumb or Gamepad Select)
    let mut gp_select = false;
    for gp in &gamepads {
        gp_select |= gp.just_pressed(GamepadButton::Select);
    }
    if keys.just_pressed(KeyCode::Backslash) || mouse.just_pressed(MouseButton::Back) || gp_select {
        cmd_writer.write(DevCommandMessage(DevCommand::CaptureClip(None)));
    }

    // 3. Always-live Slow-Mo step (`[` slower, `]` faster)
    if keys.just_pressed(KeyCode::BracketLeft) {
        cmd_writer.write(DevCommandMessage(DevCommand::StepSlowMo(-1)));
    }
    if keys.just_pressed(KeyCode::BracketRight) {
        cmd_writer.write(DevCommandMessage(DevCommand::StepSlowMo(1)));
    }

    // 4. Single-key shortcuts ONLY when Dev Drawer is open (zero combat keybind collision)
    if !dev.drawer_open {
        return;
    }

    if keys.just_pressed(KeyCode::Escape) {
        dev.drawer_open = false;
        return;
    }
    if keys.just_pressed(KeyCode::Digit1) {
        cmd_writer.write(DevCommandMessage(DevCommand::Warp(WarpTarget::Courtyard)));
    } else if keys.just_pressed(KeyCode::Digit2) {
        cmd_writer.write(DevCommandMessage(DevCommand::Warp(WarpTarget::Cloister)));
    } else if keys.just_pressed(KeyCode::Digit3) {
        cmd_writer.write(DevCommandMessage(DevCommand::Warp(WarpTarget::BellKeeper)));
    } else if keys.just_pressed(KeyCode::Digit4) {
        cmd_writer.write(DevCommandMessage(DevCommand::Warp(WarpTarget::Bridge)));
    } else if keys.just_pressed(KeyCode::Digit5) {
        cmd_writer.write(DevCommandMessage(DevCommand::Warp(WarpTarget::VaelorP1)));
    } else if keys.just_pressed(KeyCode::Digit6) {
        cmd_writer.write(DevCommandMessage(DevCommand::Warp(WarpTarget::VaelorP2)));
    } else if keys.just_pressed(KeyCode::KeyA) {
        cmd_writer.write(DevCommandMessage(DevCommand::CycleAimMode));
    } else if keys.just_pressed(KeyCode::KeyV) {
        cmd_writer.write(DevCommandMessage(DevCommand::ToggleAimReticle));
    } else if keys.just_pressed(KeyCode::KeyG) {
        cmd_writer.write(DevCommandMessage(DevCommand::ToggleGizmos));
    } else if keys.just_pressed(KeyCode::KeyI) {
        cmd_writer.write(DevCommandMessage(DevCommand::ToggleGodMode));
    } else if keys.just_pressed(KeyCode::KeyS) {
        cmd_writer.write(DevCommandMessage(DevCommand::CycleSlowMo));
    } else if keys.just_pressed(KeyCode::KeyP) {
        cmd_writer.write(DevCommandMessage(DevCommand::TogglePerfHud));
    } else if keys.just_pressed(KeyCode::KeyH) {
        cmd_writer.write(DevCommandMessage(DevCommand::RefillPlayer));
    } else if keys.just_pressed(KeyCode::KeyR) {
        cmd_writer.write(DevCommandMessage(DevCommand::ResetEncounter));
    } else if keys.just_pressed(KeyCode::KeyC) {
        cmd_writer.write(DevCommandMessage(DevCommand::CaptureClip(None)));
    } else if keys.just_pressed(KeyCode::KeyT) {
        cmd_writer.write(DevCommandMessage(DevCommand::ReloadTuning));
    }
}

// ---------------------------------------------------------------------------
// Command Execution (Warps, Boss Respawn/Reset, Slow-Mo, Clip Dump, Tuning)
// ---------------------------------------------------------------------------

#[derive(SystemParam)]
struct DevWorldQueries<'w, 's> {
    player: Query<
        'w,
        's,
        (
            &'static mut Transform,
            &'static mut Health,
            &'static mut Stamina,
            &'static mut Poise,
            &'static mut CombatStats,
            &'static mut PlayerAction,
            &'static mut LockOnState,
            &'static mut Velocity,
            &'static mut KnockbackVelocity,
            &'static mut Sprite,
            &'static mut InputBuffer,
        ),
        With<Player>,
    >,
    bosses: Query<
        'w,
        's,
        (
            Entity,
            &'static BossTag,
            &'static mut Transform,
            &'static mut Velocity,
            &'static mut KnockbackVelocity,
            &'static mut Health,
            &'static mut Poise,
            &'static mut Sprite,
            &'static mut SpriteAnimator,
            Option<&'static mut BellKeeperAi>,
            Option<&'static mut VaelorAi>,
        ),
        Without<Player>,
    >,
    braziers: Query<
        'w,
        's,
        (Entity, &'static mut BossArenaBrazier, &'static mut Sprite),
        (Without<Player>, Without<BossTag>),
    >,
    transient: Query<
        'w,
        's,
        Entity,
        Or<(With<Projectile>, With<ActiveHitbox>, With<VaelorBrazierAura>)>,
    >,
}

#[derive(SystemParam)]
struct DevResources<'w> {
    blueprint: Res<'w, CachedLevelBlueprint>,
    assets: Res<'w, GameAssets>,
    progress: ResMut<'w, PlayerProgress>,
    active_boss: ResMut<'w, ActiveBossHud>,
    perf: ResMut<'w, PerfOverlayState>,
    tuning: ResMut<'w, TuningConfig>,
    dev: ResMut<'w, DevToolsState>,
    watcher: ResMut<'w, FileWatchState>,
    recorder: ResMut<'w, PlaytestRecorder>,
    virtual_time: ResMut<'w, Time<Virtual>>,
    next_state: ResMut<'w, NextState<GameState>>,
    boss_msg: MessageWriter<'w, BossEncounterMessage>,
}

fn execute_dev_commands_system(
    mut commands: Commands,
    mut reader: MessageReader<DevCommandMessage>,
    mut res: DevResources,
    mut queries: DevWorldQueries,
) {
    for DevCommandMessage(cmd) in reader.read().cloned() {
        match cmd {
            DevCommand::SetAimMode(mode) => {
                res.tuning.aim_mode = mode;
                res.dev.show_toast(format!("AIM: {}", mode.label()));
            }
            DevCommand::CycleAimMode => {
                let next = res.tuning.aim_mode.next();
                res.tuning.aim_mode = next;
                res.dev.show_toast(format!("AIM: {}", next.label()));
            }
            DevCommand::ToggleAimReticle => {
                res.tuning.show_aim_reticle = !res.tuning.show_aim_reticle;
                let on = res.tuning.show_aim_reticle;
                res.dev.show_toast(if on {
                    "AIM RETICLE: ON"
                } else {
                    "AIM RETICLE: OFF"
                });
            }
            DevCommand::SetGizmos(v) => {
                res.dev.show_gizmos = v;
                res.dev.show_toast(if v { "GIZMOS: ON" } else { "GIZMOS: OFF" });
            }
            DevCommand::ToggleGizmos => {
                res.dev.show_gizmos = !res.dev.show_gizmos;
                let on = res.dev.show_gizmos;
                res.dev.show_toast(if on { "GIZMOS: ON" } else { "GIZMOS: OFF" });
            }
            DevCommand::SetGodMode(v) => {
                res.dev.god_mode = v;
                res.dev.show_toast(if v { "GOD MODE: ON" } else { "GOD MODE: OFF" });
            }
            DevCommand::ToggleGodMode => {
                res.dev.god_mode = !res.dev.god_mode;
                let on = res.dev.god_mode;
                res.dev.show_toast(if on { "GOD MODE: ON" } else { "GOD MODE: OFF" });
            }
            DevCommand::SetSlowMo(scale) => {
                let clamped = scale.clamp(0.1, 2.0);
                res.dev.time_scale = clamped;
                res.virtual_time.set_relative_speed(clamped);
                res.dev.show_toast(format!("SPEED: {:.2}x", clamped));
            }
            DevCommand::StepSlowMo(delta) => {
                let idx = nearest_speed_step(res.dev.time_scale);
                let next_idx = (idx as i32 + delta as i32).clamp(0, (SPEED_STEPS.len() - 1) as i32) as usize;
                let next = SPEED_STEPS[next_idx];
                res.dev.time_scale = next;
                res.virtual_time.set_relative_speed(next);
                res.dev.show_toast(format!("SPEED: {:.2}x", next));
            }
            DevCommand::CycleSlowMo => {
                let idx = nearest_speed_step(res.dev.time_scale);
                let next = if idx == 0 {
                    SPEED_STEPS[SPEED_STEPS.len() - 1]
                } else {
                    SPEED_STEPS[idx - 1]
                };
                res.dev.time_scale = next;
                res.virtual_time.set_relative_speed(next);
                res.dev.show_toast(format!("SPEED: {:.2}x", next));
            }
            DevCommand::SetPerfHud(v) => {
                res.perf.visible = v;
                res.dev.show_toast(if v { "PERF HUD: ON" } else { "PERF HUD: OFF" });
            }
            DevCommand::TogglePerfHud => {
                res.perf.visible = !res.perf.visible;
                let on = res.perf.visible;
                res.dev.show_toast(if on { "PERF HUD: ON" } else { "PERF HUD: OFF" });
            }
            DevCommand::GrantSouls(amount) => {
                res.progress.souls += amount;
                res.progress.total_souls_earned += amount;
                res.dev.show_toast(format!("+{} SOULS", amount));
            }
            DevCommand::ReloadTuning => {
                let path = res.watcher.tuning_path.clone();
                let mtime = reload_tuning_from_disk(&path, &mut res.tuning, &mut res.dev, true);
                res.watcher.tuning_mtime = mtime;
            }
            DevCommand::RefillPlayer => {
                refill_player(&mut res.progress, &mut queries.player);
                res.dev.show_toast("PLAYER REFILLED");
            }
            DevCommand::ResetEncounter => {
                clear_transients(&mut commands, &queries.transient);
                refill_player(&mut res.progress, &mut queries.player);
                reset_all_bosses(
                    &mut commands,
                    &res.blueprint.0,
                    &res.assets,
                    &mut res.progress,
                    &mut res.active_boss,
                    &mut res.boss_msg,
                    &mut queries.bosses,
                    &mut queries.braziers,
                    None,
                );
                res.dev.show_toast("ENCOUNTER RESET");
            }
            DevCommand::Warp(target) => {
                res.next_state.set(GameState::Playing);
                clear_transients(&mut commands, &queries.transient);
                refill_player(&mut res.progress, &mut queries.player);

                let (tx, ty) = target.tile_coords(&res.blueprint.0);
                let world_pos = WorldCollisionGrid::tile_to_world_center(tx, ty);
                if let Ok((mut tf, ..)) = queries.player.single_mut() {
                    tf.translation.x = world_pos.x;
                    tf.translation.y = world_pos.y;
                    tf.translation.z = y_sort_z(world_pos.y);
                }

                let boss_override = match target {
                    WarpTarget::BellKeeper => Some((ActiveBoss::BellKeeper, false)),
                    WarpTarget::VaelorP1 => Some((ActiveBoss::Vaelor, false)),
                    WarpTarget::VaelorP2 => Some((ActiveBoss::Vaelor, true)),
                    _ => None,
                };
                reset_all_bosses(
                    &mut commands,
                    &res.blueprint.0,
                    &res.assets,
                    &mut res.progress,
                    &mut res.active_boss,
                    &mut res.boss_msg,
                    &mut queries.bosses,
                    &mut queries.braziers,
                    boss_override,
                );
                res.dev.drawer_open = false;
                res.dev.show_toast(format!("WARPED: {}", target.label()));
            }
            DevCommand::CaptureClip(note) => {
                capture_playtest_clip(
                    &mut commands,
                    &mut res.recorder,
                    &mut res.dev,
                    &res.progress,
                    &res.active_boss,
                    &res.tuning,
                    note,
                );
            }
        }
    }
}

fn nearest_speed_step(current: f32) -> usize {
    let mut best_i = SPEED_STEPS.len() - 1;
    let mut best_diff = f32::MAX;
    for (i, &s) in SPEED_STEPS.iter().enumerate() {
        let d = (s - current).abs();
        if d < best_diff {
            best_diff = d;
            best_i = i;
        }
    }
    best_i
}

fn clear_transients(
    commands: &mut Commands,
    q: &Query<Entity, Or<(With<Projectile>, With<ActiveHitbox>, With<VaelorBrazierAura>)>>,
) {
    for e in q {
        commands.entity(e).despawn();
    }
}

fn refill_player(
    progress: &mut PlayerProgress,
    player_q: &mut Query<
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
            &mut InputBuffer,
        ),
        With<Player>,
    >,
) {
    progress.estus_charges = progress.max_estus;
    if let Ok((
        _,
        mut hp,
        mut stam,
        mut poise,
        mut stats,
        mut action,
        mut lock_on,
        mut vel,
        mut kb,
        mut sprite,
        mut buf,
    )) = player_q.single_mut()
    {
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
        buf.take();
    }
}

#[allow(clippy::too_many_arguments)]
fn reset_all_bosses(
    commands: &mut Commands,
    bp: &LevelBlueprint,
    assets: &GameAssets,
    progress: &mut PlayerProgress,
    active_boss: &mut ActiveBossHud,
    boss_msg: &mut MessageWriter<BossEncounterMessage>,
    bosses_q: &mut Query<
        (
            Entity,
            &BossTag,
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
        Without<Player>,
    >,
    braziers_q: &mut Query<
        (Entity, &mut BossArenaBrazier, &mut Sprite),
        (Without<Player>, Without<BossTag>),
    >,
    target_boss: Option<(ActiveBoss, bool)>,
) {
    let mut found_bk = false;
    let mut found_vaelor = false;

    for (be, tag, mut btf, mut bvel, mut bkb, mut bhp, mut bpoise, mut bsprite, mut banim, bk_opt, v_opt) in
        bosses_q.iter_mut()
    {
        let force_revive = target_boss.is_some_and(|(tb, _)| tb == tag.0);
        if tag.0 == ActiveBoss::BellKeeper {
            found_bk = true;
        }
        if tag.0 == ActiveBoss::Vaelor {
            found_vaelor = true;
        }

        if bhp.is_dead() && !force_revive {
            continue;
        }
        if force_revive {
            progress.defeated_bosses.remove(&tag.0);
            commands.entity(be).remove::<DissolveDeath>();
            let radius = match tag.0 {
                ActiveBoss::BellKeeper => 20.0,
                ActiveBoss::Vaelor => 22.0,
            };
            commands.entity(be).insert(CircleCollider { radius, solid: true });
        }

        let start_phase2 = target_boss.is_some_and(|(tb, p2)| tb == tag.0 && p2);
        bhp.current = if start_phase2 { bhp.max * 0.49 } else { bhp.max };
        bhp.display_delayed = bhp.current;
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
            v.attack_cooldown = 0.6;
            v.hit_spawned = false;
            v.second_hit_spawned = false;
            v.pattern_index = 0;
        }
    }

    // If a warped-to boss was previously dissolved/despawned, respawn it cleanly!
    if let Some((tb, start_p2)) = target_boss {
        progress.defeated_bosses.remove(&tb);
        match tb {
            ActiveBoss::BellKeeper if !found_bk => {
                let pos = WorldCollisionGrid::tile_to_world_center(
                    bp.bell_keeper_tile.0,
                    bp.bell_keeper_tile.1,
                );
                spawn_bell_keeper(commands, assets, pos);
            }
            ActiveBoss::Vaelor if !found_vaelor => {
                let pos = WorldCollisionGrid::tile_to_world_center(bp.vaelor_tile.0, bp.vaelor_tile.1);
                let entity = spawn_vaelor(commands, assets, pos);
                if start_p2 {
                    // Vaelor's default max HP is 680.0; 49% triggers Phase 2 immediately.
                    commands.entity(entity).insert(Health {
                        current: 680.0 * 0.49,
                        max: 680.0,
                        display_delayed: 680.0 * 0.49,
                        delay_timer: 0.0,
                    });
                }
            }
            _ => {}
        }
    }

    // Extinguish Vaelor's arena braziers so Phase 2 ignites fresh
    for (be, mut brazier, mut bsprite) in braziers_q.iter_mut() {
        if brazier.boss == ActiveBoss::Vaelor && brazier.lit {
            brazier.lit = false;
            commands.entity(be).remove::<PropCycleAnim>();
            if let Some(atlas) = bsprite.texture_atlas.as_mut() {
                atlas.index = 7;
            }
        }
    }

    if let Some(prev) = active_boss.boss {
        boss_msg.write(BossEncounterMessage {
            boss: prev,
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

// ---------------------------------------------------------------------------
// Telemetry Recording & Clip Dump (+ Screenshot)
// ---------------------------------------------------------------------------

#[allow(clippy::too_many_arguments)]
fn record_telemetry_sample_system(
    time: Res<Time>,
    tuning: Res<TuningConfig>,
    mut recorder: ResMut<PlaytestRecorder>,
    player_q: Query<
        (
            &Transform,
            &Facing,
            &Health,
            &Stamina,
            &PlayerAction,
            &Invulnerable,
            &InputBuffer,
        ),
        With<Player>,
    >,
    enemies_q: Query<
        (
            &Transform,
            &Health,
            Option<&EnemyArchetype>,
            Option<&BossTag>,
            Option<&EnemyAi>,
            Option<&BellKeeperAi>,
            Option<&VaelorAi>,
            Option<&Riposteable>,
        ),
        (With<Enemy>, Without<Player>),
    >,
    hitboxes_q: Query<&ActiveHitbox>,
) {
    let Ok((ptf, facing, hp, stam, action, invuln, buf)) = player_q.single() else {
        return;
    };
    let ppos = ptf.translation.truncate();

    let (action_str, parry_active) = match action {
        PlayerAction::Idle => ("Idle".to_string(), false),
        PlayerAction::Moving { sprinting } => (
            if *sprinting { "Sprint" } else { "Walk" }.to_string(),
            false,
        ),
        PlayerAction::Rolling { elapsed, duration, .. } => (
            format!("Rolling({:.3}/{:.2})", elapsed, duration),
            false,
        ),
        PlayerAction::Attacking {
            combo_step,
            heavy,
            elapsed,
            duration,
            hit_spawned,
            ..
        } => (
            format!(
                "{}Attack#{}({:.3}/{:.2},hit={})",
                if *heavy { "Heavy" } else { "Light" },
                combo_step,
                elapsed,
                duration,
                hit_spawned
            ),
            false,
        ),
        PlayerAction::Blocking => ("Blocking".to_string(), false),
        PlayerAction::Parrying { elapsed, duration } => {
            let active = *elapsed >= tuning.parry_active_start && *elapsed <= tuning.parry_active_end;
            (format!("Parrying({:.3}/{:.2})", elapsed, duration), active)
        }
        PlayerAction::Riposting { elapsed, duration, .. } => {
            (format!("Riposting({:.3}/{:.2})", elapsed, duration), false)
        }
        PlayerAction::DrinkingEstus { elapsed, duration, healed } => (
            format!("Estus({:.3}/{:.2},healed={})", elapsed, duration, healed),
            false,
        ),
        PlayerAction::Hurt { timer } => (format!("Hurt({:.3})", timer), false),
        PlayerAction::Dead { elapsed } => (format!("Dead({:.2})", elapsed), false),
    };

    let mut nearby: Vec<TelemetryEnemySnap> = Vec::with_capacity(8);
    for (etf, ehp, arch, boss, eai, bkai, vai, rip) in &enemies_q {
        if ehp.is_dead() {
            continue;
        }
        let epos = etf.translation.truncate();
        let dist = epos.distance(ppos);
        if dist > 420.0 {
            continue;
        }
        let kind = if let Some(b) = boss {
            format!("{:?}", b.0)
        } else if let Some(a) = arch {
            format!("{:?}", a)
        } else {
            "Enemy".into()
        };
        let state = if let Some(v) = vai {
            format!("P{}:{:?}/{:?}({:.2})", v.phase, v.state, v.current_move, v.state_timer)
        } else if let Some(bk) = bkai {
            format!("{:?}/{:?}({:.2})", bk.state, bk.current_move, bk.state_timer)
        } else if let Some(ai) = eai {
            format!("{:?}({:.2})", ai.state, ai.state_timer)
        } else {
            "Unknown".into()
        };
        nearby.push(TelemetryEnemySnap {
            kind,
            pos: [epos.x.round(), epos.y.round()],
            dist: (dist * 10.0).round() / 10.0,
            hp: ehp.current.round(),
            max_hp: ehp.max.round(),
            state,
            riposteable: rip.is_some(),
        });
    }
    nearby.sort_by(|a, b| a.dist.total_cmp(&b.dist));
    nearby.truncate(3);

    recorder.push_sample(TelemetrySample {
        t: (time.elapsed_secs() * 1000.0).round() / 1000.0,
        player_pos: [ppos.x.round(), ppos.y.round()],
        facing: [
            (facing.0.x * 100.0).round() / 100.0,
            (facing.0.y * 100.0).round() / 100.0,
        ],
        hp: hp.current.round(),
        max_hp: hp.max.round(),
        stamina: stam.current.round(),
        max_stamina: stam.max.round(),
        action: action_str,
        invuln_timer: (invuln.timer * 1000.0).round() / 1000.0,
        from_roll: invuln.from_roll,
        parry_window_active: parry_active,
        buffered_input: buf.action.map(|a| format!("{:?}({:.3})", a, buf.timer)),
        active_hitboxes: hitboxes_q.iter().count(),
        nearest_enemies: nearby,
    });
}

fn record_telemetry_events_system(
    time: Res<Time>,
    mut recorder: ResMut<PlaytestRecorder>,
    mut dmg: MessageReader<DamageMessage>,
    mut parry: MessageReader<ParrySuccessMessage>,
    mut death: MessageReader<EntityDeathMessage>,
    mut hitstop: MessageReader<HitstopMessage>,
) {
    let t = (time.elapsed_secs() * 1000.0).round() / 1000.0;
    for m in dmg.read() {
        recorder.push_event(
            t,
            "Damage",
            format!(
                "dmg={:.1} poise={:.1} parryable={} heavy={} fire={}",
                m.amount, m.poise_damage, m.parryable, m.heavy, m.is_fire
            ),
        );
    }
    for m in parry.read() {
        recorder.push_event(
            t,
            "ParrySuccess",
            format!("pos=({:.0},{:.0})", m.position.x, m.position.y),
        );
    }
    for m in death.read() {
        recorder.push_event(
            t,
            "Death",
            format!("is_player={} boss={:?} souls={}", m.is_player, m.boss, m.soul_reward),
        );
    }
    for m in hitstop.read() {
        recorder.push_event(t, "Hitstop", format!("dur={:.3}s", m.duration));
    }
}

fn capture_playtest_clip(
    commands: &mut Commands,
    recorder: &mut PlaytestRecorder,
    dev: &mut DevToolsState,
    progress: &PlayerProgress,
    active_boss: &ActiveBossHud,
    tuning: &TuningConfig,
    note: Option<String>,
) {
    let base_dir = PathBuf::from("playtest_clips");
    if !recorder.next_clip_initialized {
        recorder.next_clip_initialized = true;
        let mut max_id = 0u32;
        if let Ok(entries) = fs::read_dir(&base_dir) {
            for entry in entries.flatten() {
                if let Some(name) = entry.file_name().to_str() {
                    if let Some(num) = name.strip_prefix("clip_").and_then(|s| s.parse::<u32>().ok()) {
                        max_id = max_id.max(num);
                    }
                }
            }
        }
        dev.clip_counter = max_id;
    }

    dev.clip_counter += 1;
    let clip_id = dev.clip_counter;
    let clip_dir = base_dir.join(format!("clip_{:03}", clip_id));
    if let Err(err) = fs::create_dir_all(&clip_dir) {
        dev.show_toast("CLIP SAVE FAILED");
        warn!("Failed to create {}: {}", clip_dir.display(), err);
        return;
    }

    // Keep full 60Hz detail for the most recent 2s (120 ticks) and 20Hz for the prior 8s
    let total = recorder.samples.len();
    let cutoff = total.saturating_sub(120);
    let mut compact_samples = Vec::with_capacity(280);
    for (idx, s) in recorder.samples.iter().enumerate() {
        if idx >= cutoff || idx % 3 == 0 {
            compact_samples.push(s.clone());
        }
    }

    let payload = ClipDumpPayload {
        clip_id,
        note,
        zone: progress.current_zone.display_name().to_string(),
        time_scale: dev.time_scale,
        god_mode: dev.god_mode,
        active_boss: active_boss.boss.map(|b| b.display_name().to_string()),
        tuning: tuning.clone(),
        events: recorder.events.iter().cloned().collect(),
        samples: compact_samples,
    };

    let json_path = clip_dir.join("timeline.json");
    if let Ok(serialized) = serde_json::to_string_pretty(&payload) {
        let _ = fs::write(&json_path, serialized);
    }

    let png_path = clip_dir.join("frame.png");
    commands
        .spawn(Screenshot::primary_window())
        .observe(save_to_disk(png_path));

    dev.show_toast(format!("CLIP {:03} SAVED", clip_id));
    info!("Captured playtest clip to {}", clip_dir.display());
}

// ---------------------------------------------------------------------------
// Live 2D Gizmos Overlay (Hitboxes, Hurtboxes, I-Frames, Parry Windows, Telegraphs)
// ---------------------------------------------------------------------------

#[allow(clippy::too_many_arguments)]
fn draw_dev_gizmos_system(
    mut gizmos: Gizmos,
    dev: Res<DevToolsState>,
    tuning: Res<TuningConfig>,
    player_q: Query<
        (
            &Transform,
            &CircleCollider,
            &Facing,
            &Invulnerable,
            &PlayerAction,
            &LockOnState,
        ),
        With<Player>,
    >,
    enemies_q: Query<
        (
            &Transform,
            &CircleCollider,
            &Health,
            Option<&EnemyAi>,
            Option<&BellKeeperAi>,
            Option<&VaelorAi>,
            Option<&Riposteable>,
        ),
        (With<Enemy>, Without<Player>),
    >,
    owners_q: Query<&Transform, Without<ActiveHitbox>>,
    hitboxes_q: Query<&ActiveHitbox>,
    projectiles_q: Query<(&Transform, &Projectile)>,
) {
    if !dev.show_gizmos {
        return;
    }

    // 1. Player hurtbox, i-frame ring, parry window ring, facing vector, lock-on line
    if let Ok((ptf, col, facing, invuln, action, lock_on)) = player_q.single() {
        let pos = ptf.translation.truncate();
        let parry_active = matches!(
            action,
            PlayerAction::Parrying { elapsed, .. }
            if *elapsed >= tuning.parry_active_start && *elapsed <= tuning.parry_active_end
        );
        let color = if parry_active {
            Color::srgb(1.0, 0.88, 0.18)
        } else if invuln.timer > 0.0 {
            Color::srgb(0.18, 1.0, 0.45)
        } else {
            Color::srgb(0.28, 0.88, 1.0)
        };
        gizmos.circle_2d(Isometry2d::from_translation(pos), col.radius, color);
        if invuln.timer > 0.0 || parry_active {
            gizmos.circle_2d(Isometry2d::from_translation(pos), col.radius + 4.0, color);
        }
        if dev.god_mode {
            gizmos.circle_2d(
                Isometry2d::from_translation(pos),
                col.radius + 7.5,
                Color::srgb(1.0, 0.35, 0.92),
            );
        }

        // Facing ray
        let fdir = facing.0.normalize_or_zero();
        if fdir.length_squared() > 0.01 {
            gizmos.line_2d(pos, pos + fdir * 26.0, color);
        }

        // Lock-on tether
        if let Some(target) = lock_on.target {
            if let Ok(ttf) = owners_q.get(target) {
                gizmos.line_2d(pos, ttf.translation.truncate(), Color::srgba(1.0, 0.85, 0.3, 0.55));
            }
        }
    }

    // 2. Enemy & Boss hurtboxes + AI windup/stagger state color
    for (tf, col, hp, eai, bkai, vai, rip) in &enemies_q {
        if hp.is_dead() {
            continue;
        }
        let pos = tf.translation.truncate();
        let state = vai
            .map(|v| v.state)
            .or_else(|| bkai.map(|b| b.state))
            .or_else(|| eai.map(|a| a.state));

        let color = if rip.is_some() || state == Some(EnemyAiState::Staggered) {
            Color::WHITE
        } else if state == Some(EnemyAiState::Windup) {
            Color::srgb(1.0, 0.92, 0.22)
        } else if state == Some(EnemyAiState::AttackActive) {
            Color::srgb(1.0, 0.22, 0.18)
        } else {
            Color::srgba(1.0, 0.55, 0.2, 0.72)
        };
        gizmos.circle_2d(Isometry2d::from_translation(pos), col.radius, color);
        if state == Some(EnemyAiState::Windup) || rip.is_some() {
            gizmos.circle_2d(Isometry2d::from_translation(pos), col.radius + 4.5, color);
        }
    }

    // 3. Active melee hitboxes
    for hb in &hitboxes_q {
        let Ok(owner_tf) = owners_q.get(hb.owner) else {
            continue;
        };
        let origin = owner_tf.translation.truncate() + hb.offset;
        let color = match hb.faction {
            Faction::Player => Color::srgb(0.32, 0.82, 1.0),
            Faction::Enemy => Color::srgb(1.0, 0.18, 0.22),
        };
        gizmos.circle_2d(Isometry2d::from_translation(origin), hb.radius, color);
        if hb.parryable {
            gizmos.circle_2d(
                Isometry2d::from_translation(origin),
                (hb.radius - 4.0).max(4.0),
                Color::srgb(1.0, 0.86, 0.2),
            );
        }
    }

    // 4. Active projectiles
    for (tf, proj) in &projectiles_q {
        let pos = tf.translation.truncate();
        let color = match proj.kind {
            ProjectileKind::CrossbowBolt => Color::srgb(1.0, 0.72, 0.35),
            ProjectileKind::DarkOrb => Color::srgb(0.75, 0.35, 1.0),
            ProjectileKind::CinderFireWave => Color::srgb(1.0, 0.38, 0.12),
        };
        gizmos.circle_2d(Isometry2d::from_translation(pos), proj.radius, color);
    }
}

// ---------------------------------------------------------------------------
// Dev Drawer & Status Badge UI
// ---------------------------------------------------------------------------

fn dev_font(size: f32) -> TextFont {
    TextFont::from_font_size(size)
}

fn spawn_dev_overlay_ui_system(mut commands: Commands) {
    // 1. Compact active-flags & toast pill (top-center, hidden when idle)
    commands
        .spawn((
            DevStatusBadgeRoot,
            Node {
                position_type: PositionType::Absolute,
                top: Val::Px(14.0),
                left: Val::Percent(50.0),
                margin: UiRect::left(Val::Px(-170.0)),
                width: Val::Px(340.0),
                display: Display::None,
                justify_content: JustifyContent::Center,
                align_items: AlignItems::Center,
                padding: UiRect::axes(Val::Px(12.0), Val::Px(6.0)),
                border: UiRect::all(Val::Px(1.0)),
                border_radius: BorderRadius::px(2.0, 2.0, 2.0, 2.0),
                ..default()
            },
            BackgroundColor(COL_OBSIDIAN),
            BorderColor::all(COL_BRONZE),
            GlobalZIndex(250),
        ))
        .with_children(|pill| {
            pill.spawn((
                DevStatusBadgeText,
                Text::new(""),
                dev_font(12.0),
                TextColor(COL_GOLD),
                TextLayout::no_wrap().with_justify(Justify::Center),
            ));
        });

    // 2. Backtick (`) Dev Drawer (top-left, below player vitals)
    commands
        .spawn((
            DevDrawerRoot,
            Node {
                position_type: PositionType::Absolute,
                left: Val::Px(20.0),
                top: Val::Px(112.0),
                width: Val::Px(296.0),
                display: Display::None,
                flex_direction: FlexDirection::Column,
                row_gap: Val::Px(6.0),
                padding: UiRect::all(Val::Px(12.0)),
                border: UiRect::all(Val::Px(1.0)),
                border_radius: BorderRadius::px(3.0, 3.0, 3.0, 3.0),
                ..default()
            },
            BackgroundColor(COL_OBSIDIAN),
            BorderColor::all(COL_BRONZE),
            GlobalZIndex(260),
        ))
        .with_children(|root| {
            root.spawn((
                Text::new("DEV DRAWER  [`] CLOSE"),
                dev_font(12.5),
                TextColor(COL_GOLD),
                TextLayout::no_wrap(),
            ));
            root.spawn((
                DevDrawerHeaderStatus,
                Text::new("tuning.json: default  |  [\\] Pin Clip  |  [ / ] Speed"),
                dev_font(10.5),
                TextColor(COL_DIM),
                TextLayout::no_wrap(),
            ));

            // Divider
            root.spawn((
                Node {
                    width: Val::Percent(100.0),
                    height: Val::Px(1.0),
                    margin: UiRect::vertical(Val::Px(2.0)),
                    ..default()
                },
                BackgroundColor(COL_BRONZE),
            ));

            root.spawn((
                Text::new("WARPS (KEYS 1-6 OR CLICK)"),
                dev_font(10.5),
                TextColor(COL_DIM),
            ));

            let warps = [
                ("[1] Courtyard Bonfire", WarpTarget::Courtyard),
                ("[2] Cloister Bonfire", WarpTarget::Cloister),
                ("[3] Bell-Keeper Arena", WarpTarget::BellKeeper),
                ("[4] Bridge of Cinders", WarpTarget::Bridge),
                ("[5] Vaelor Phase 1", WarpTarget::VaelorP1),
                ("[6] Vaelor Phase 2 (Lit)", WarpTarget::VaelorP2),
            ];
            for (label, target) in warps {
                spawn_dev_button(root, label, DevCommand::Warp(target), None);
            }

            root.spawn((
                Node {
                    width: Val::Percent(100.0),
                    height: Val::Px(1.0),
                    margin: UiRect::vertical(Val::Px(2.0)),
                    ..default()
                },
                BackgroundColor(COL_BRONZE),
            ));

            root.spawn((
                Text::new("PLAYTEST TOOLS"),
                dev_font(10.5),
                TextColor(COL_DIM),
            ));

            spawn_dev_button(root, "[A] Aim: Mouse + Magnet", DevCommand::CycleAimMode, Some(DevToggleKind::AimMode));
            spawn_dev_button(root, "[V] Aim Reticle: ON", DevCommand::ToggleAimReticle, Some(DevToggleKind::AimReticle));
            spawn_dev_button(root, "[G] Hitbox Gizmos: OFF", DevCommand::ToggleGizmos, Some(DevToggleKind::Gizmos));
            spawn_dev_button(root, "[S] Game Speed: 1.00x", DevCommand::CycleSlowMo, Some(DevToggleKind::SlowMo));
            spawn_dev_button(root, "[I] God Mode: OFF", DevCommand::ToggleGodMode, Some(DevToggleKind::GodMode));
            spawn_dev_button(root, "[P] Perf HUD: OFF", DevCommand::TogglePerfHud, Some(DevToggleKind::PerfHud));
            spawn_dev_button(root, "[H] Refill HP / Stam / Estus", DevCommand::RefillPlayer, None);
            spawn_dev_button(root, "[R] Reset Boss / Encounter", DevCommand::ResetEncounter, None);
            spawn_dev_button(root, "[C] Pin Clip + Screenshot (\\)", DevCommand::CaptureClip(None), None);
            spawn_dev_button(root, "[T] Reload assets/tuning.json", DevCommand::ReloadTuning, None);
        });
}

fn spawn_dev_button(
    parent: &mut ChildSpawnerCommands,
    label: &str,
    cmd: DevCommand,
    toggle: Option<DevToggleKind>,
) {
    parent
        .spawn((
            DevButtonAction(cmd),
            Node {
                width: Val::Percent(100.0),
                padding: UiRect::axes(Val::Px(8.0), Val::Px(5.0)),
                border: UiRect::all(Val::Px(1.0)),
                border_radius: BorderRadius::px(2.0, 2.0, 2.0, 2.0),
                ..default()
            },
            BackgroundColor(COL_BUTTON_IDLE),
            BorderColor::all(Color::srgba(0.45, 0.36, 0.24, 0.65)),
        ))
        .observe(
            |mut click: On<PointerClick>,
             dev: Res<DevToolsState>,
             q: Query<&DevButtonAction>,
             mut bg_q: Query<&mut BackgroundColor>,
             mut cmd_writer: MessageWriter<DevCommandMessage>| {
                if !dev.drawer_open {
                    return;
                }
                click.propagate(false);
                if let Ok(mut bg) = bg_q.get_mut(click.entity) {
                    *bg = BackgroundColor(COL_BUTTON_ACTIVE);
                }
                if let Ok(action) = q.get(click.entity) {
                    cmd_writer.write(DevCommandMessage(action.0.clone()));
                }
            },
        )
        .observe(|over: On<PointerOver>, mut bg_q: Query<&mut BackgroundColor>| {
            if let Ok(mut bg) = bg_q.get_mut(over.entity) {
                *bg = BackgroundColor(COL_BUTTON_HOVER);
            }
        })
        .observe(|out: On<PointerOut>, mut bg_q: Query<&mut BackgroundColor>| {
            if let Ok(mut bg) = bg_q.get_mut(out.entity) {
                *bg = BackgroundColor(COL_BUTTON_IDLE);
            }
        })
        .with_children(|btn| {
            let mut text_cmd = btn.spawn((
                Text::new(label),
                dev_font(11.5),
                TextColor(COL_PARCHMENT),
                TextLayout::no_wrap(),
                Pickable::IGNORE,
            ));
            if let Some(kind) = toggle {
                text_cmd.insert(DevToggleLabel(kind));
            }
        });
}

fn sync_dev_ui_system(
    dev: Res<DevToolsState>,
    tuning: Res<TuningConfig>,
    perf: Res<PerfOverlayState>,
    mut drawer_q: Query<&mut Node, (With<DevDrawerRoot>, Without<DevStatusBadgeRoot>)>,
    mut badge_root_q: Query<&mut Node, (With<DevStatusBadgeRoot>, Without<DevDrawerRoot>)>,
    mut badge_text_q: Query<&mut Text, (With<DevStatusBadgeText>, Without<DevDrawerHeaderStatus>, Without<DevToggleLabel>)>,
    mut header_q: Query<&mut Text, (With<DevDrawerHeaderStatus>, Without<DevStatusBadgeText>, Without<DevToggleLabel>)>,
    mut toggle_q: Query<(&DevToggleLabel, &mut Text, &mut TextColor), (Without<DevStatusBadgeText>, Without<DevDrawerHeaderStatus>)>,
) {
    if let Ok(mut node) = drawer_q.single_mut() {
        node.display = if dev.drawer_open {
            Display::Flex
        } else {
            Display::None
        };
    }

    if let Ok(mut header) = header_q.single_mut() {
        **header = format!("{}  |  [\\] Clip  |  [ / ] Speed", dev.last_tuning_status);
    }

    for (label, mut text, mut color) in &mut toggle_q {
        match label.0 {
            DevToggleKind::AimMode => {
                **text = format!("[A] Aim: {}", tuning.aim_mode.label());
                *color = TextColor(COL_GOLD);
            }
            DevToggleKind::AimReticle => {
                **text = format!(
                    "[V] Aim Reticle: {}",
                    if tuning.show_aim_reticle { "ON" } else { "OFF" }
                );
                *color = TextColor(if tuning.show_aim_reticle {
                    COL_GOLD
                } else {
                    COL_PARCHMENT
                });
            }
            DevToggleKind::Gizmos => {
                **text = format!(
                    "[G] Hitbox Gizmos: {}",
                    if dev.show_gizmos { "ON" } else { "OFF" }
                );
                *color = TextColor(if dev.show_gizmos { COL_GOLD } else { COL_PARCHMENT });
            }
            DevToggleKind::GodMode => {
                **text = format!("[I] God Mode: {}", if dev.god_mode { "ON" } else { "OFF" });
                *color = TextColor(if dev.god_mode { COL_GOLD } else { COL_PARCHMENT });
            }
            DevToggleKind::SlowMo => {
                **text = format!("[S] Game Speed: {:.2}x", dev.time_scale);
                *color = TextColor(if (dev.time_scale - 1.0).abs() > 0.02 {
                    COL_GOLD
                } else {
                    COL_PARCHMENT
                });
            }
            DevToggleKind::PerfHud => {
                **text = format!("[P] Perf HUD: {}", if perf.visible { "ON" } else { "OFF" });
                *color = TextColor(if perf.visible { COL_GOLD } else { COL_PARCHMENT });
            }
        }
    }

    // Status pill shows active dev modifiers or recent toast (hidden during normal play)
    let mut parts: Vec<String> = Vec::new();
    if dev.toast_timer > 0.0 && !dev.toast_text.is_empty() {
        parts.push(dev.toast_text.clone());
    }
    if dev.show_gizmos {
        parts.push("GIZMOS".into());
    }
    if dev.god_mode {
        parts.push("GOD".into());
    }
    if (dev.time_scale - 1.0).abs() > 0.02 {
        parts.push(format!("{:.2}x", dev.time_scale));
    }

    if let Ok(mut node) = badge_root_q.single_mut() {
        node.display = if parts.is_empty() {
            Display::None
        } else {
            Display::Flex
        };
    }
    if let Ok(mut text) = badge_text_q.single_mut() {
        **text = parts.join("  |  ");
    }
}
