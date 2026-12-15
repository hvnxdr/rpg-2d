//! Bevy 0.20 buffered Messages (`#[derive(Message)]`) connecting all game systems.

use bevy::prelude::*;
use crate::shared::states::ActiveBoss;

#[derive(Message, Debug, Clone)]
pub struct DamageMessage {
    pub target: Entity,
    pub attacker: Option<Entity>,
    pub amount: f32,
    pub poise_damage: f32,
    pub knockback: Vec2,
    pub parryable: bool,
    pub heavy: bool,
    pub is_fire: bool,
}

#[derive(Message, Debug, Clone, Copy)]
pub struct ParrySuccessMessage {
    pub parried_entity: Entity,
    pub position: Vec2,
}

#[derive(Message, Debug, Clone, Copy)]
pub struct EntityDeathMessage {
    pub entity: Entity,
    pub position: Vec2,
    pub soul_reward: u32,
    pub is_player: bool,
    pub boss: Option<ActiveBoss>,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum VfxKind {
    SlashLight,
    SlashHeavy,
    SlashCrimson,
    SlashFire,
    BloodBurst,
    SteelSparks,
    ParryStarburst,
    ShockwaveRing,
    FirePillar,
    DarkBurst,
    EstusHeal,
    SoulMotes,
    FootstepDust,
    RollAfterimage,
    EmberBurst,
}

#[derive(Message, Debug, Clone, Copy)]
pub struct SpawnVfxMessage {
    pub kind: VfxKind,
    pub position: Vec2,
    pub direction: Vec2,
    pub scale: f32,
    pub count: u8,
}

impl SpawnVfxMessage {
    pub fn simple(kind: VfxKind, position: Vec2) -> Self {
        Self {
            kind,
            position,
            direction: Vec2::X,
            scale: 1.0,
            count: 1,
        }
    }
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash)]
pub enum SfxKind {
    SwordSwing1,
    SwordSwing2,
    SwordHeavy,
    HitFlesh,
    HitArmor,
    HitHeavy,
    ParryChime,
    RiposteImpact,
    BlockClang,
    RollWhoosh,
    FootstepStone,
    EstusDrink,
    SoulAbsorb,
    BonfireLit,
    LeverClank,
    GateOpen,
    FogEnter,
    PlayerHurt,
    YouDied,
    BossSlain,
    BellToll,
    BossRoar,
    FireWave,
    DarkCast,
    CrossbowFire,
}

#[derive(Message, Debug, Clone, Copy)]
pub struct PlaySfxMessage {
    pub kind: SfxKind,
    pub volume: f32,
    pub pitch_jitter: f32,
}

impl PlaySfxMessage {
    pub fn new(kind: SfxKind) -> Self {
        Self {
            kind,
            volume: 0.75,
            pitch_jitter: 0.06,
        }
    }

    pub fn with_volume(kind: SfxKind, volume: f32) -> Self {
        Self {
            kind,
            volume,
            pitch_jitter: 0.05,
        }
    }
}

#[derive(Message, Debug, Clone, Copy)]
pub struct CameraShakeMessage {
    pub trauma: f32,
    pub direction: Vec2,
}

#[derive(Message, Debug, Clone, Copy)]
pub struct HitstopMessage {
    pub duration: f32,
}

#[derive(Message, Debug, Clone)]
pub struct BannerMessage {
    pub text: String,
    pub subtitle: Option<String>,
    pub color: Color,
    pub duration: f32,
}

#[derive(Message, Debug, Clone, Copy)]
pub struct BonfireRestMessage {
    pub bonfire_id: usize,
    pub bonfire_pos: Vec2,
    pub newly_lit: bool,
}

#[derive(Message, Debug, Clone, Copy)]
pub struct GateUnlockMessage {
    pub gate_id: usize,
}

#[derive(Message, Debug, Clone, Copy)]
pub struct BossEncounterMessage {
    pub boss: ActiveBoss,
    pub started: bool,
    pub phase: u8,
}
