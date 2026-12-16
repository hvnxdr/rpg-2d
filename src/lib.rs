pub mod animation;
pub mod audio;
pub mod camera;
pub mod combat;
pub mod dev_tools;
pub mod enemies;
pub mod shared;
pub mod spatial;
pub mod ui;
pub mod vfx;
pub mod world;

use bevy::prelude::*;
use crate::shared::*;

/// Registers all Bevy 0.20 game messages, tuning/dev resources, and states.
pub struct CoreMessagesPlugin;

impl Plugin for CoreMessagesPlugin {
    fn build(&self, app: &mut App) {
        app.init_state::<GameState>()
            .init_resource::<TuningConfig>()
            .init_resource::<MouseAimState>()
            .init_resource::<DevToolsState>()
            .add_message::<DamageMessage>()
            .add_message::<ParrySuccessMessage>()
            .add_message::<EntityDeathMessage>()
            .add_message::<SpawnVfxMessage>()
            .add_message::<PlaySfxMessage>()
            .add_message::<CameraShakeMessage>()
            .add_message::<HitstopMessage>()
            .add_message::<BannerMessage>()
            .add_message::<BonfireRestMessage>()
            .add_message::<GateUnlockMessage>()
            .add_message::<BossEncounterMessage>();
    }
}
