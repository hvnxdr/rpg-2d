use std::path::Path;
use bevy::diagnostic::FrameTimeDiagnosticsPlugin;
use bevy::prelude::*;
use bevy::window::PresentMode;

use ashes_of_the_sunken_cathedral::{
    animation::AnimationPlugin,
    audio::GameAudioPlugin,
    camera::GameCameraPlugin,
    combat::CombatPlugin,
    dev_tools::DevToolsPlugin,
    enemies::EnemiesPlugin,
    shared::{GameState, FIXED_DT},
    spatial::SpatialPlugin,
    ui::GameUiPlugin,
    vfx::GameVfxPlugin,
    world::WorldPlugin,
    CoreMessagesPlugin,
};

fn resolve_asset_dir() -> String {
    if Path::new("assets").is_dir() {
        std::env::current_dir()
            .map(|d| d.join("assets").to_string_lossy().into_owned())
            .unwrap_or_else(|_| "assets".into())
    } else {
        "assets".into()
    }
}

fn auto_start_playing_system(mut next_state: ResMut<NextState<GameState>>) {
    next_state.set(GameState::Playing);
}

fn main() {
    let start_playing = std::env::args().any(|a| a == "--start-playing");
    let mut app = App::new();
    app.add_plugins(
        DefaultPlugins
            .set(AssetPlugin {
                file_path: resolve_asset_dir(),
                ..default()
            })
            .set(WindowPlugin {
                primary_window: Some(Window {
                    title: "Ashes of the Sunken Cathedral — 2D Souls".into(),
                    resolution: (1280u32, 720u32).into(),
                    present_mode: PresentMode::AutoVsync,
                    resizable: true,
                    ..default()
                }),
                ..default()
            })
            .set(ImagePlugin::default_nearest()),
    )
    .insert_resource(Time::<Fixed>::from_seconds(FIXED_DT as f64))
    .add_plugins((
        FrameTimeDiagnosticsPlugin::default(),
        CoreMessagesPlugin,
        SpatialPlugin,
        AnimationPlugin,
        GameCameraPlugin,
        GameVfxPlugin,
        CombatPlugin,
        WorldPlugin,
        EnemiesPlugin,
        GameAudioPlugin,
        GameUiPlugin,
        DevToolsPlugin,
    ));

    if start_playing {
        app.add_systems(PostStartup, auto_start_playing_system);
    }

    app.run();
}
