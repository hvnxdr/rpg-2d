# Bevy 0.20.1 Verified API Notes (For All Contributors)

This project targets **Rust edition 2024** and **`bevy = "0.20.1"`** (with `features = ["wav"]`).
Follow these exact Bevy 0.20.1 idioms so code compiles cleanly on the first try:

1. **Buffered Messages (NOT `EventWriter`/`EventReader`)**:
   - Define buffered events with `#[derive(Message, Debug, Clone)]`.
   - Register with `app.add_message::<MyMessage>()`.
   - Write with `mut writer: MessageWriter<MyMessage>` -> `writer.write(msg)`.
   - Read with `mut reader: MessageReader<MyMessage>` -> `for msg in reader.read() { ... }`.

2. **State-Scoped Entities**:
   - Use `DespawnOnExit(GameState::Playing)` (replaces `StateScoped`).

3. **Sprites & Texture Atlases**:
   - `Sprite::from_atlas_image(image_handle, TextureAtlas { layout: layout_handle, index: 0 })`
   - `Sprite::from_color(color, size)`
   - `TextureAtlasLayout::from_grid(UVec2::new(w, h), cols, rows, None, None)`
   - Pixel-crisp rendering: `ImagePlugin::default_nearest()`.

4. **2D Materials & Shaders**:
   - `use bevy::sprite_render::{AlphaMode2d, Material2d, Material2dPlugin, MeshMaterial2d};`
   - `use bevy::shader::ShaderRef;`
   - `use bevy::render::render_resource::AsBindGroup;`

5. **Camera, HDR & Bloom**:
   - `Camera2d`, `bevy::camera::Hdr` (or `bevy::render::view::Hdr` — check `src/camera.rs`), `bevy::post_process::bloom::Bloom`.
   - `Projection::Orthographic(OrthographicProjection { scale: 0.5, ..OrthographicProjection::default_2d() })`.

6. **UI (`bevy::ui`)**:
   - `Node { width: Val::Px(...), height: Val::Px(...), position_type: PositionType::Absolute, ..default() }`
   - `BackgroundColor(Color::srgba(...))`
   - `BorderColor::all(Color::srgba(...))`
   - `Text::new("...")`, `TextFont { font_size: 20.0, ..default() }`, `TextColor(Color::WHITE)`
   - Children spawned via `children![ ... ]` or `.with_children(|parent| { ... })`.

7. **Audio (`bevy::audio`)**:
   - `AudioPlayer::new(handle)` + `PlaybackSettings::DESPAWN.with_volume(Volume::Linear(0.7)).with_speed(1.0)`
   - Looping ambient: `PlaybackSettings::LOOP.with_volume(Volume::Linear(0.35))`

8. **Diagnostics**:
   - `use bevy::diagnostic::{DiagnosticsStore, FrameTimeDiagnosticsPlugin};`
   - `FrameTimeDiagnosticsPlugin::FPS` and `FrameTimeDiagnosticsPlugin::FRAME_TIME`.

9. **Time**:
   - `time: Res<Time>` in `Update` or `FixedUpdate` (`time.delta_secs()`, `time.elapsed_secs()`).
