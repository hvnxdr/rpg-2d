//! Live-reloadable game-feel tuning configuration (`assets/tuning.json`) and dev-tool state.

use bevy::prelude::*;
use serde::{Deserialize, Serialize};

use crate::shared::constants::*;

/// Selectable top-down combat aiming scheme (live-switchable via `assets/tuning.json` or `` ` `` -> `A`).
#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize, Default)]
pub enum AimMode {
    /// Attacks, block, and parry aim toward the mouse cursor; dodge roll follows WASD.
    MouseAim,
    /// Mouse aim + gentle cone magnetism toward nearby enemies so fast targets don't cause 3px whiffs.
    #[default]
    MouseMagnet,
    /// Mouse free-aim (+ soft magnetism) normally; tight target lock-on when locked (`Tab`/`MMB`).
    HybridLockOn,
    /// Knight constantly faces the mouse cursor while idling/walking; attacks & block track cursor.
    CursorFace,
    /// Classic movement-direction facing (original Stardew-like mode, kept for A/B comparison).
    MoveFacing,
}

impl AimMode {
    pub const ALL: [AimMode; 5] = [
        AimMode::MouseMagnet,
        AimMode::MouseAim,
        AimMode::HybridLockOn,
        AimMode::CursorFace,
        AimMode::MoveFacing,
    ];

    pub fn next(self) -> Self {
        let idx = Self::ALL.iter().position(|&m| m == self).unwrap_or(0);
        Self::ALL[(idx + 1) % Self::ALL.len()]
    }

    pub fn label(self) -> &'static str {
        match self {
            AimMode::MouseAim => "Mouse Free-Aim",
            AimMode::MouseMagnet => "Mouse + Magnet",
            AimMode::HybridLockOn => "Hybrid Lock-On",
            AimMode::CursorFace => "Twin-Stick Face",
            AimMode::MoveFacing => "Move Facing (Old)",
        }
    }

    pub fn uses_mouse(self) -> bool {
        !matches!(self, AimMode::MoveFacing)
    }

    pub fn uses_magnetism(self) -> bool {
        matches!(
            self,
            AimMode::MouseMagnet | AimMode::HybridLockOn | AimMode::CursorFace
        )
    }
}

/// Live world-space mouse cursor position & aiming state updated every frame.
#[derive(Resource, Debug, Clone, Default)]
pub struct MouseAimState {
    pub world_pos: Option<Vec2>,
    pub aim_dir: Vec2,
    pub magnet_target: Option<Entity>,
    pub cursor_active: bool,
}

/// Live-reloadable combat, movement, and camera feel parameters.
/// Loaded from `assets/tuning.json` on startup and whenever the file changes on disk.
#[derive(Resource, Debug, Clone, Serialize, Deserialize)]
#[serde(default)]
pub struct TuningConfig {
    // Aiming & Combat Fluidity
    pub aim_mode: AimMode,
    pub aim_magnet_deg: f32,
    pub aim_magnet_range: f32,
    pub attack_cancel_ratio: f32,
    pub move_accel: f32,
    pub velocity_damping: f32,
    pub show_aim_reticle: bool,

    // Movement & Roll
    pub player_walk_speed: f32,
    pub player_sprint_speed: f32,
    pub player_block_speed: f32,
    pub player_roll_speed: f32,
    pub player_roll_duration: f32,
    pub player_roll_iframe_start: f32,
    pub player_roll_iframe_end: f32,
    pub input_buffer_window: f32,

    // Stamina
    pub stamina_regen_per_sec: f32,
    pub stamina_regen_block_mult: f32,
    pub stamina_regen_delay: f32,
    pub stamina_exhausted_delay: f32,
    pub stamina_cost_light: f32,
    pub stamina_cost_heavy: f32,
    pub stamina_cost_roll: f32,
    pub stamina_cost_parry: f32,
    pub stamina_cost_sprint_per_sec: f32,

    // Parry & Riposte
    pub parry_duration: f32,
    pub parry_active_start: f32,
    pub parry_active_end: f32,
    pub riposte_window: f32,
    pub riposte_range: f32,
    pub riposte_damage_mult: f32,

    // Attack feel & Hitstop
    pub light_damage_mult: f32,
    pub heavy_damage_mult: f32,
    pub hitstop_light: f32,
    pub hitstop_heavy: f32,
    pub hitstop_parry: f32,
    pub hitstop_riposte: f32,

    // Estus Flask
    pub estus_drink_duration: f32,
    pub estus_heal_trigger_time: f32,
    pub estus_heal_amount: f32,

    // Camera
    pub camera_follow_speed: f32,
    pub camera_normal_zoom: f32,
    pub camera_boss_zoom: f32,
    pub camera_shake_scale: f32,
}

impl Default for TuningConfig {
    fn default() -> Self {
        Self {
            aim_mode: AimMode::MouseMagnet,
            aim_magnet_deg: 22.0,
            aim_magnet_range: 115.0,
            attack_cancel_ratio: 0.58,
            move_accel: 22.0,
            velocity_damping: 18.0,
            show_aim_reticle: true,

            player_walk_speed: PLAYER_WALK_SPEED,
            player_sprint_speed: PLAYER_SPRINT_SPEED,
            player_block_speed: PLAYER_BLOCK_SPEED,
            player_roll_speed: PLAYER_ROLL_SPEED,
            player_roll_duration: PLAYER_ROLL_DURATION,
            player_roll_iframe_start: PLAYER_ROLL_IFRAME_START,
            player_roll_iframe_end: PLAYER_ROLL_IFRAME_END,
            input_buffer_window: INPUT_BUFFER_WINDOW,

            stamina_regen_per_sec: STAMINA_REGEN_PER_SEC,
            stamina_regen_block_mult: STAMINA_REGEN_BLOCK_MULT,
            stamina_regen_delay: STAMINA_REGEN_DELAY,
            stamina_exhausted_delay: STAMINA_EXHAUSTED_DELAY,
            stamina_cost_light: STAMINA_COST_LIGHT,
            stamina_cost_heavy: STAMINA_COST_HEAVY,
            stamina_cost_roll: STAMINA_COST_ROLL,
            stamina_cost_parry: STAMINA_COST_PARRY,
            stamina_cost_sprint_per_sec: STAMINA_COST_SPRINT_PER_SEC,

            parry_duration: PARRY_DURATION,
            parry_active_start: PARRY_ACTIVE_START,
            parry_active_end: PARRY_ACTIVE_END,
            riposte_window: RIPOSTE_WINDOW,
            riposte_range: RIPOSTE_RANGE,
            riposte_damage_mult: RIPOSTE_DAMAGE_MULT,

            light_damage_mult: 1.0,
            heavy_damage_mult: 1.75,
            hitstop_light: 0.032,
            hitstop_heavy: 0.068,
            hitstop_parry: 0.11,
            hitstop_riposte: 0.12,

            estus_drink_duration: ESTUS_DRINK_DURATION,
            estus_heal_trigger_time: ESTUS_HEAL_TRIGGER_TIME,
            estus_heal_amount: ESTUS_HEAL_AMOUNT,

            camera_follow_speed: 8.5,
            camera_normal_zoom: 0.46,
            camera_boss_zoom: 0.54,
            camera_shake_scale: 1.0,
        }
    }
}

/// Runtime playtest & dev-tool flags shared across combat, camera, and dev overlay systems.
#[derive(Resource, Debug, Clone)]
pub struct DevToolsState {
    pub drawer_open: bool,
    pub show_gizmos: bool,
    pub god_mode: bool,
    pub time_scale: f32,
    pub clip_counter: u32,
    pub toast_text: String,
    pub toast_timer: f32,
    pub last_tuning_status: String,
}

impl Default for DevToolsState {
    fn default() -> Self {
        Self {
            drawer_open: false,
            show_gizmos: false,
            god_mode: false,
            time_scale: 1.0,
            clip_counter: 0,
            toast_text: String::new(),
            toast_timer: 0.0,
            last_tuning_status: "tuning.json: default".into(),
        }
    }
}

impl DevToolsState {
    pub fn show_toast(&mut self, msg: impl Into<String>) {
        self.toast_text = msg.into();
        self.toast_timer = 2.4;
    }
}
