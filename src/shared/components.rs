//! Shared ECS components across combat, animation, AI, world, VFX, and UI.

use bevy::prelude::*;
use crate::shared::states::{ActiveBoss, ZoneId};

// ---------------------------------------------------------------------------
// Actor markers & identity
// ---------------------------------------------------------------------------

#[derive(Component, Debug, Clone, Copy)]
pub struct Player;

#[derive(Component, Debug, Clone, Copy)]
pub struct Enemy;

#[derive(Component, Debug, Clone, Copy, PartialEq, Eq, Hash)]
pub enum Faction {
    Player,
    Enemy,
}

#[derive(Component, Debug, Clone, Copy, PartialEq, Eq, Hash)]
pub enum EnemyArchetype {
    HollowSoldier,
    Crossbowman,
    Skeleton,
    Acolyte,
    Halberdier,
}

#[derive(Component, Debug, Clone, Copy, PartialEq, Eq, Hash)]
pub struct BossTag(pub ActiveBoss);

/// Marker for world-spawned dynamic entities that reset on bonfire rest / respawn.
#[derive(Component, Debug, Clone, Copy)]
pub struct RespawnableEnemy;

/// Marker for entities tied to the current gameplay run (despawned on full restart).
#[derive(Component, Debug, Clone, Copy)]
pub struct WorldEntity;

// ---------------------------------------------------------------------------
// Spatial, movement & sorting
// ---------------------------------------------------------------------------

#[derive(Component, Debug, Clone, Copy, Default)]
pub struct Velocity(pub Vec2);

#[derive(Component, Debug, Clone, Copy)]
pub struct Facing(pub Vec2);

impl Default for Facing {
    fn default() -> Self {
        Self(Vec2::X)
    }
}

#[derive(Component, Debug, Clone, Copy, Default)]
pub struct KnockbackVelocity(pub Vec2);

#[derive(Component, Debug, Clone, Copy)]
pub struct CircleCollider {
    pub radius: f32,
    pub solid: bool,
}

#[derive(Component, Debug, Clone, Copy)]
pub struct YSorted {
    /// World-space vertical offset from transform.y to character feet.
    pub foot_offset: f32,
}

// ---------------------------------------------------------------------------
// Combat resources & stats
// ---------------------------------------------------------------------------

#[derive(Component, Debug, Clone)]
pub struct Health {
    pub current: f32,
    pub max: f32,
    /// Trailing red damage bar for Souls-like feedback.
    pub display_delayed: f32,
    pub delay_timer: f32,
}

impl Health {
    pub fn new(max: f32) -> Self {
        Self {
            current: max,
            max,
            display_delayed: max,
            delay_timer: 0.0,
        }
    }

    pub fn ratio(&self) -> f32 {
        (self.current / self.max.max(1.0)).clamp(0.0, 1.0)
    }

    pub fn is_dead(&self) -> bool {
        self.current <= 0.0
    }
}

#[derive(Component, Debug, Clone)]
pub struct Stamina {
    pub current: f32,
    pub max: f32,
    pub regen_delay: f32,
    pub exhausted_timer: f32,
}

impl Stamina {
    pub fn new(max: f32) -> Self {
        Self {
            current: max,
            max,
            regen_delay: 0.0,
            exhausted_timer: 0.0,
        }
    }

    pub fn can_spend(&self) -> bool {
        self.current > 0.5 && self.exhausted_timer <= 0.0
    }

    pub fn consume(&mut self, amount: f32, regen_delay: f32, exhausted_delay: f32) {
        self.current = (self.current - amount).max(0.0);
        self.regen_delay = self.regen_delay.max(regen_delay);
        if self.current <= 0.01 {
            self.exhausted_timer = self.exhausted_timer.max(exhausted_delay);
            self.regen_delay = self.regen_delay.max(exhausted_delay);
        }
    }

    pub fn ratio(&self) -> f32 {
        (self.current / self.max.max(1.0)).clamp(0.0, 1.0)
    }
}

#[derive(Component, Debug, Clone)]
pub struct Poise {
    pub current: f32,
    pub max: f32,
    pub regen_delay: f32,
    pub stagger_timer: f32,
}

impl Poise {
    pub fn new(max: f32) -> Self {
        Self {
            current: max,
            max,
            regen_delay: 0.0,
            stagger_timer: 0.0,
        }
    }

    pub fn is_staggered(&self) -> bool {
        self.stagger_timer > 0.0
    }
}

#[derive(Component, Debug, Clone, Copy)]
pub struct CombatStats {
    pub base_damage: f32,
    pub defense: f32,
    pub poise_damage: f32,
    pub soul_reward: u32,
}

#[derive(Component, Debug, Clone, Copy, Default)]
pub struct Invulnerable {
    pub timer: f32,
    pub from_roll: bool,
}

#[derive(Component, Debug, Clone, Copy)]
pub struct HitFlash {
    pub timer: f32,
    pub duration: f32,
    pub color: Color,
}

#[derive(Component, Debug, Clone, Copy)]
pub struct DissolveDeath {
    pub elapsed: f32,
    pub duration: f32,
}

#[derive(Component, Debug, Clone, Copy)]
pub struct Riposteable {
    pub timer: f32,
}

// ---------------------------------------------------------------------------
// Player action state machine & input buffering
// ---------------------------------------------------------------------------

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum BufferedInput {
    LightAttack,
    HeavyAttack,
    Roll,
    Parry,
    Estus,
}

#[derive(Component, Debug, Clone, Default)]
pub struct InputBuffer {
    pub action: Option<BufferedInput>,
    pub timer: f32,
    pub move_dir: Vec2,
}

impl InputBuffer {
    pub fn push(&mut self, action: BufferedInput, window: f32, dir: Vec2) {
        self.action = Some(action);
        self.timer = window;
        self.move_dir = dir.normalize_or_zero();
    }

    pub fn take(&mut self) -> Option<BufferedInput> {
        self.timer = 0.0;
        self.move_dir = Vec2::ZERO;
        self.action.take()
    }
}

#[derive(Component, Debug, Clone)]
pub enum PlayerAction {
    Idle,
    Moving { sprinting: bool },
    Rolling {
        dir: Vec2,
        elapsed: f32,
        duration: f32,
        afterimage_accum: f32,
    },
    Attacking {
        combo_step: u8, // 1, 2, 3
        heavy: bool,
        elapsed: f32,
        duration: f32,
        active_start: f32,
        hit_spawned: bool,
        combo_window_open: bool,
        lunge_dir: Vec2,
    },
    Blocking,
    Parrying {
        elapsed: f32,
        duration: f32,
    },
    Riposting {
        target: Entity,
        elapsed: f32,
        duration: f32,
        strike_done: bool,
    },
    DrinkingEstus {
        elapsed: f32,
        duration: f32,
        healed: bool,
    },
    Hurt {
        timer: f32,
    },
    Dead {
        elapsed: f32,
    },
}

#[derive(Component, Debug, Clone, Default)]
pub struct LockOnState {
    pub target: Option<Entity>,
}

// ---------------------------------------------------------------------------
// Hitboxes & Projectiles
// ---------------------------------------------------------------------------

#[derive(Component, Debug, Clone)]
pub struct ActiveHitbox {
    pub owner: Entity,
    pub faction: Faction,
    pub offset: Vec2,
    pub radius: f32,
    pub damage: f32,
    pub poise_damage: f32,
    pub knockback: f32,
    pub parryable: bool,
    pub heavy: bool,
    pub is_fire: bool,
    pub timer: f32,
    pub already_hit: Vec<Entity>,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum ProjectileKind {
    CrossbowBolt,
    DarkOrb,
    CinderFireWave,
}

#[derive(Component, Debug, Clone)]
pub struct Projectile {
    pub owner: Entity,
    pub faction: Faction,
    pub velocity: Vec2,
    pub homing_strength: f32,
    pub damage: f32,
    pub poise_damage: f32,
    pub knockback: f32,
    pub radius: f32,
    pub lifetime: f32,
    pub kind: ProjectileKind,
    pub trail_timer: f32,
}

// ---------------------------------------------------------------------------
// Sprite Animation
// ---------------------------------------------------------------------------

#[derive(Component, Debug, Clone)]
pub struct SpriteAnimator {
    pub row: usize,
    pub frame: usize,
    pub frame_count: usize,
    pub cols: usize,
    pub fps: f32,
    pub timer: f32,
    pub looping: bool,
    pub finished: bool,
}

impl SpriteAnimator {
    pub fn new(cols: usize, row: usize, frame_count: usize, fps: f32, looping: bool) -> Self {
        Self {
            row,
            frame: 0,
            frame_count: frame_count.max(1),
            cols: cols.max(1),
            fps: fps.max(0.1),
            timer: 0.0,
            looping,
            finished: false,
        }
    }

    pub fn play(&mut self, row: usize, frame_count: usize, fps: f32, looping: bool) {
        if self.row == row && self.looping && looping {
            self.fps = fps.max(0.1);
            return;
        }
        self.row = row;
        self.frame = 0;
        self.frame_count = frame_count.max(1);
        self.fps = fps.max(0.1);
        self.timer = 0.0;
        self.looping = looping;
        self.finished = false;
    }

    pub fn force_play(&mut self, row: usize, frame_count: usize, fps: f32, looping: bool) {
        self.row = row;
        self.frame = 0;
        self.frame_count = frame_count.max(1);
        self.fps = fps.max(0.1);
        self.timer = 0.0;
        self.looping = looping;
        self.finished = false;
    }

    #[inline]
    pub fn atlas_index(&self) -> usize {
        self.row * self.cols + self.frame
    }
}

/// Simple cycling animation for world props (bonfire, brazier, torch, fog gate, bloodstain).
#[derive(Component, Debug, Clone)]
pub struct PropCycleAnim {
    pub start_index: usize,
    pub frame_count: usize,
    pub fps: f32,
    pub timer: f32,
    pub frame: usize,
}

// ---------------------------------------------------------------------------
// Enemy & Boss AI Components
// ---------------------------------------------------------------------------

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum EnemyAiState {
    Idle,
    Patrol,
    Chase,
    Strafe,
    Windup,
    AttackActive,
    Recover,
    Hurt,
    Staggered,
    Dead,
}

#[derive(Component, Debug, Clone)]
pub struct EnemyAi {
    pub home: Vec2,
    pub patrol_offset: Vec2,
    pub state: EnemyAiState,
    pub state_timer: f32,
    pub attack_cooldown: f32,
    pub aggro_radius: f32,
    pub leash_radius: f32,
    pub attack_range: f32,
    pub preferred_range: f32,
    pub move_speed: f32,
    pub attack_hit_spawned: bool,
    pub strafe_dir: f32,
    pub hibernating: bool,
    pub zone: ZoneId,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum BellKeeperMove {
    Slam,
    Sweep,
    BellToll,
}

#[derive(Component, Debug, Clone)]
pub struct BellKeeperAi {
    pub home: Vec2,
    pub engaged: bool,
    pub state: EnemyAiState,
    pub current_move: BellKeeperMove,
    pub state_timer: f32,
    pub attack_cooldown: f32,
    pub hit_spawned: bool,
    pub combo_counter: u8,
    pub strafe_dir: f32,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum VaelorMove {
    CenserCombo,
    Thrust,
    OverheadSlam,
    PhaseTransition,
    DashCleave,
    FireWave,
}

#[derive(Component, Debug, Clone)]
pub struct VaelorAi {
    pub home: Vec2,
    pub engaged: bool,
    pub phase: u8, // 1 or 2
    pub phase2_triggered: bool,
    pub state: EnemyAiState,
    pub current_move: VaelorMove,
    pub state_timer: f32,
    pub attack_cooldown: f32,
    pub hit_spawned: bool,
    pub second_hit_spawned: bool,
    pub dash_dir: Vec2,
    pub afterimage_accum: f32,
    pub strafe_dir: f32,
    pub pattern_index: usize,
}

// ---------------------------------------------------------------------------
// World Interactables, Lighting & Atmospheric Props
// ---------------------------------------------------------------------------

#[derive(Component, Debug, Clone)]
pub struct Bonfire {
    pub id: usize,
    pub name: &'static str,
    pub lit: bool,
    pub zone: ZoneId,
}

#[derive(Component, Debug, Clone, Copy)]
pub struct ShortcutGate {
    pub id: usize,
    pub open: bool,
    pub tile_x: usize,
    pub tile_y: usize,
    pub width_tiles: usize,
}

#[derive(Component, Debug, Clone, Copy)]
pub struct Lever {
    pub id: usize,
    pub target_gate_id: usize,
    pub pulled: bool,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum PickupKind {
    IronPoiseRing,
    AshenResin,
    EstusShard,
    SoulCache(u32),
    SanctumKey,
}

impl PickupKind {
    pub fn display_name(self) -> &'static str {
        match self {
            PickupKind::IronPoiseRing => "RING OF IRON POISE (+40% POISE)",
            PickupKind::AshenResin => "ASHEN EMBER RESIN (+20% BLADE DMG)",
            PickupKind::EstusShard => "ESTUS SHARD (+1 FLASK CHARGE)",
            PickupKind::SoulCache(_) => "SOUL OF A FALLEN KNIGHT",
            PickupKind::SanctumKey => "SANCTUM BELFRY KEY",
        }
    }
}

#[derive(Component, Debug, Clone, Copy)]
pub struct PickupItem {
    pub id: usize,
    pub kind: PickupKind,
    pub collected: bool,
}

#[derive(Component, Debug, Clone, Copy)]
pub struct LoreTablet {
    pub title: &'static str,
    pub text: &'static str,
}

#[derive(Component, Debug, Clone, Copy)]
pub struct FogGate {
    pub boss: ActiveBoss,
    pub active: bool,
    pub entry_offset: Vec2,
    pub tile_x: usize,
    pub tile_y: usize,
    pub width_tiles: usize,
}

#[derive(Component, Debug, Clone, Copy)]
pub struct BloodstainEntity;

#[derive(Component, Debug, Clone, Copy)]
pub struct TorchLight {
    pub base_scale: f32,
    pub base_alpha: f32,
    pub flicker_phase: f32,
    pub flicker_speed: f32,
}

#[derive(Component, Debug, Clone, Copy)]
pub struct BossArenaBrazier {
    pub boss: ActiveBoss,
    pub lit: bool,
}

#[derive(Component, Debug, Clone, Copy)]
pub struct LockOnReticle;

#[derive(Component, Debug, Clone, Copy)]
pub struct WorldSpaceEnemyHpBar {
    pub owner: Entity,
    pub max_width: f32,
}
