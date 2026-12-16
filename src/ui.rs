//! Dark Souls gothic-minimalism UI:
//! - Title screen with pulsing kindle prompt
//! - Gameplay HUD (HP/stamina/poise, status badges, Estus, zone, souls/level, boss bar,
//!   interaction prompt, lore panel, full-width banner overlay, F3 performance diagnostics)
//! - Bonfire level-up menu (keyboard-driven, zero pointer focus issues)
//! - Death overlay ("YOU DIED") and Victory stats screen.
//!
//! Note: Bevy's bundled FiraMono subset font covers ASCII only, so separators/dashes
//! are intentionally ASCII to avoid missing-glyph boxes.

use bevy::diagnostic::{DiagnosticsStore, FrameTimeDiagnosticsPlugin};
use bevy::prelude::*;
use bevy::text::LetterSpacing;

use crate::shared::*;

// ---------------------------------------------------------------------------
// Palette (Classic Dark Souls Gothic Minimalism)
// ---------------------------------------------------------------------------

const COL_OBSIDIAN_DEEP: Color = Color::srgb_u8(7, 6, 11);
const COL_OBSIDIAN: Color = Color::srgba_u8(10, 9, 14, 224); // rgba(10, 9, 14, 0.88)
const COL_OBSIDIAN_SOLID: Color = Color::srgba_u8(10, 9, 14, 248);
const COL_BRONZE: Color = Color::srgba_u8(166, 132, 74, 191); // rgba(166, 132, 74, 0.75)
const COL_BRONZE_SOFT: Color = Color::srgba_u8(166, 132, 74, 104);

const COL_HP: Color = Color::srgb_u8(154, 28, 36); // blood crimson
const COL_HP_DELAY: Color = Color::srgb_u8(214, 152, 54); // warm amber delayed trail
const COL_STAMINA: Color = Color::srgb_u8(48, 136, 72); // forest emerald
const COL_STAMINA_EXHAUSTED: Color = Color::srgb_u8(178, 78, 46); // dim red-orange
const COL_POISE: Color = Color::srgba_u8(180, 160, 122, 224);
const COL_BAR_TRACK: Color = Color::srgba_u8(4, 4, 8, 224);

const COL_PARCHMENT: Color = Color::srgb_u8(232, 224, 206);
const COL_ASH: Color = Color::srgb_u8(156, 148, 136);
const COL_GOLD: Color = Color::srgb_u8(206, 170, 96);
const COL_GOLD_BRIGHT: Color = Color::srgb_u8(238, 198, 118);
const COL_AMBER: Color = Color::srgb_u8(236, 174, 78);
const COL_CRIMSON: Color = Color::srgb_u8(176, 34, 40);
const COL_CRIMSON_SOFT: Color = Color::srgb_u8(214, 84, 72);

// ---------------------------------------------------------------------------
// Marker components
// ---------------------------------------------------------------------------

#[derive(Component)]
struct TitlePromptText;

#[derive(Component, Clone, Copy)]
enum HudBadgeKind {
    Resin,
    PoiseRing,
    SanctumKey,
    Blade,
}

#[derive(Component, Clone, Copy)]
enum HudNodeRole {
    HpRoot,
    HpDelay,
    HpFill,
    StaminaRoot,
    StaminaFill,
    PoiseRoot,
    PoiseFill,
    Badge(HudBadgeKind),
    BossRoot,
    BossDelay,
    BossFill,
    PromptRoot,
    LoreRoot,
    BannerRoot,
    BannerBand,
    PerfRoot,
}

#[derive(Component, Clone, Copy)]
enum HudTextRole {
    Estus,
    Zone,
    Souls,
    Level,
    BadgeBlade,
    BossName,
    BossHp,
    Prompt,
    LoreTitle,
    LoreBody,
    BannerTitle,
    BannerSubtitle,
    PerfBody,
}

#[derive(Component, Clone, Copy)]
enum BonfireTextRole {
    Souls,
    Level,
    Cost,
    Vitality,
    Endurance,
    Strength,
    Feedback,
}

#[derive(Component, Clone, Copy)]
enum BonfireRowRole {
    Vitality,
    Endurance,
    Strength,
}

#[derive(Component, Clone, Copy)]
enum DeathNodeRole {
    Backdrop,
    Band,
    PromptRoot,
}

#[derive(Component, Clone, Copy)]
enum DeathTextRole {
    Title,
    LostSouls,
    Prompt,
}

#[derive(Component)]
struct VictoryPromptText;

// ---------------------------------------------------------------------------
// Plugin-internal resources
// ---------------------------------------------------------------------------

#[derive(Resource, Default)]
struct DeathOverlayClock {
    elapsed: f32,
}

#[derive(Resource, Default)]
struct BonfireFeedbackState {
    timer: f32,
    success: bool,
    text: String,
}

// ---------------------------------------------------------------------------
// Plugin
// ---------------------------------------------------------------------------

pub struct GameUiPlugin;

impl Plugin for GameUiPlugin {
    fn build(&self, app: &mut App) {
        if !app.world().contains_resource::<State<GameState>>() {
            app.init_state::<GameState>();
        }

        // Safe, idempotent registrations so UI can run standalone or alongside core plugins.
        app.init_resource::<DiagnosticsStore>()
            .init_resource::<PlayerProgress>()
            .init_resource::<ActiveBossHud>()
            .init_resource::<BannerOverlay>()
            .init_resource::<InteractionPrompt>()
            .init_resource::<PerfOverlayState>()
            .init_resource::<DeathOverlayClock>()
            .init_resource::<BonfireFeedbackState>()
            .add_message::<PlaySfxMessage>()
            .add_message::<BonfireRestMessage>();

        // State-held UI trees (automatically despawned by DespawnOnExit).
        app.add_systems(OnEnter(GameState::Title), spawn_title_screen_system)
            .add_systems(OnEnter(GameState::Playing), spawn_playing_hud_system)
            .add_systems(
                OnEnter(GameState::BonfireMenu),
                (spawn_bonfire_hud_system, spawn_bonfire_menu_system),
            )
            .add_systems(OnEnter(GameState::Dead), spawn_death_overlay_system)
            .add_systems(OnEnter(GameState::Victory), spawn_victory_screen_system);

        // Per-frame systems.
        app.add_systems(
            Update,
            (toggle_perf_overlay_system, update_perf_enemy_counts_system),
        )
        .add_systems(Update, update_gameplay_hud_system.run_if(in_hud_state))
        .add_systems(
            Update,
            (handle_title_input_system, pulse_title_prompt_system)
                .run_if(in_state(GameState::Title)),
        )
        .add_systems(
            Update,
            bonfire_menu_system.run_if(in_state(GameState::BonfireMenu)),
        )
        .add_systems(
            Update,
            update_dead_overlay_system.run_if(in_state(GameState::Dead)),
        )
        .add_systems(
            Update,
            victory_screen_system.run_if(in_state(GameState::Victory)),
        );
    }
}

fn in_hud_state(state: Res<State<GameState>>) -> bool {
    matches!(state.get(), GameState::Playing | GameState::BonfireMenu)
}

// ---------------------------------------------------------------------------
// Helpers
// ---------------------------------------------------------------------------

fn ui_font(size: f32) -> TextFont {
    TextFont::from_font_size(size)
}

fn smoothstep(t: f32) -> f32 {
    let t = t.clamp(0.0, 1.0);
    t * t * (3.0 - 2.0 * t)
}

fn format_souls(value: u32) -> String {
    let digits = value.to_string();
    let len = digits.len();
    let mut out = String::with_capacity(len + len / 3);
    for (i, ch) in digits.chars().enumerate() {
        if i > 0 && (len - i) % 3 == 0 {
            out.push(',');
        }
        out.push(ch);
    }
    out
}

fn format_run_time(seconds: f32) -> String {
    let total = seconds.max(0.0) as u32;
    let minutes = total / 60;
    let secs = total % 60;
    format!("{:02}:{:02}", minutes, secs)
}

fn absolute_fill() -> Node {
    Node {
        position_type: PositionType::Absolute,
        left: Val::Px(0.0),
        top: Val::Px(0.0),
        width: Val::Percent(100.0),
        height: Val::Percent(100.0),
        ..default()
    }
}

fn text_shadow(y: f32) -> TextShadow {
    TextShadow {
        offset: Vec2::new(0.0, y),
        color: Color::srgba_u8(0, 0, 0, 210),
    }
}

/// Spawns a framed vitals bar shell with an optional delayed trail and a foreground fill.
fn spawn_bar_shell(
    parent: &mut ChildSpawnerCommands<'_>,
    root_role: HudNodeRole,
    delay_role: Option<HudNodeRole>,
    fill_role: HudNodeRole,
    width_px: f32,
    height_px: f32,
    border_color: Color,
    delay_color: Color,
    fill_color: Color,
) {
    parent
        .spawn((
            root_role,
            Node {
                width: Val::Px(width_px),
                height: Val::Px(height_px),
                padding: UiRect::all(Val::Px(2.0)),
                border: UiRect::all(Val::Px(1.0)),
                border_radius: BorderRadius::px(2.0, 2.0, 2.0, 2.0),
                ..default()
            },
            BackgroundColor(COL_BAR_TRACK),
            BorderColor::all(border_color),
        ))
        .with_children(|shell| {
            shell
                .spawn((
                    Node {
                        width: Val::Percent(100.0),
                        height: Val::Percent(100.0),
                        ..default()
                    },
                    BackgroundColor(Color::srgba_u8(7, 6, 10, 220)),
                ))
                .with_children(|track| {
                    if let Some(delay_role) = delay_role {
                        track.spawn((
                            delay_role,
                            Node {
                                position_type: PositionType::Absolute,
                                left: Val::Px(0.0),
                                top: Val::Px(0.0),
                                width: Val::Percent(100.0),
                                height: Val::Percent(100.0),
                                ..default()
                            },
                            BackgroundColor(delay_color),
                        ));
                    }
                    track.spawn((
                        fill_role,
                        Node {
                            position_type: PositionType::Absolute,
                            left: Val::Px(0.0),
                            top: Val::Px(0.0),
                            width: Val::Percent(100.0),
                            height: Val::Percent(100.0),
                            ..default()
                        },
                        BackgroundColor(fill_color),
                    ));
                });
        });
}

fn spawn_status_badge(
    parent: &mut ChildSpawnerCommands<'_>,
    kind: HudBadgeKind,
    label: &str,
    text_role: Option<HudTextRole>,
    visible: bool,
) {
    parent
        .spawn((
            HudNodeRole::Badge(kind),
            Node {
                display: if visible {
                    Display::Flex
                } else {
                    Display::None
                },
                padding: UiRect::axes(Val::Px(7.0), Val::Px(2.5)),
                border: UiRect::all(Val::Px(1.0)),
                border_radius: BorderRadius::px(2.0, 2.0, 2.0, 2.0),
                ..default()
            },
            BackgroundColor(Color::srgba_u8(18, 15, 22, 224)),
            BorderColor::all(COL_BRONZE_SOFT),
        ))
        .with_children(|badge| {
            if let Some(role) = text_role {
                badge.spawn((
                    role,
                    Text::new(label),
                    ui_font(10.0),
                    TextColor(COL_GOLD),
                    LetterSpacing::Px(1.0),
                    TextLayout::no_wrap(),
                ));
            } else {
                badge.spawn((
                    Text::new(label),
                    ui_font(10.0),
                    TextColor(COL_GOLD),
                    LetterSpacing::Px(1.0),
                    TextLayout::no_wrap(),
                ));
            }
        });
}

fn spawn_key_pill(parent: &mut ChildSpawnerCommands<'_>, label: &str) {
    parent
        .spawn((
            Node {
                padding: UiRect::axes(Val::Px(8.0), Val::Px(3.0)),
                border: UiRect::all(Val::Px(1.0)),
                border_radius: BorderRadius::px(2.0, 2.0, 2.0, 2.0),
                ..default()
            },
            BackgroundColor(Color::srgba_u8(18, 15, 22, 235)),
            BorderColor::all(COL_BRONZE),
        ))
        .with_children(|pill| {
            pill.spawn((
                Text::new(label),
                ui_font(13.0),
                TextColor(COL_GOLD_BRIGHT),
                LetterSpacing::Px(1.0),
                TextLayout::no_wrap(),
            ));
        });
}

fn spawn_backdrop_image(
    root: &mut ChildSpawnerCommands<'_>,
    handle: Option<&Handle<Image>>,
    tint: Color,
) {
    let Some(handle) = handle else { return };
    if *handle == Handle::<Image>::default() {
        return;
    }
    root.spawn((
        absolute_fill(),
        ImageNode {
            image: handle.clone(),
            image_mode: NodeImageMode::Stretch,
            color: tint,
            ..default()
        },
    ));
}

// ---------------------------------------------------------------------------
// 1. Title Screen
// ---------------------------------------------------------------------------

fn spawn_title_screen_system(
    mut commands: Commands,
    assets: Option<Res<GameAssets>>,
    asset_server: Option<Res<AssetServer>>,
) {
    let backdrop = assets
        .as_deref()
        .map(|a| a.title_backdrop.clone())
        .filter(|h| *h != Handle::<Image>::default())
        .or_else(|| {
            asset_server
                .as_deref()
                .map(|s| s.load("sprites/ui/title_backdrop.png"))
        });

    commands
        .spawn((
            DespawnOnExit(GameState::Title),
            GlobalZIndex(100),
            Node {
                position_type: PositionType::Absolute,
                left: Val::Px(0.0),
                top: Val::Px(0.0),
                width: Val::Percent(100.0),
                height: Val::Percent(100.0),
                flex_direction: FlexDirection::Column,
                align_items: AlignItems::Center,
                justify_content: JustifyContent::Center,
                row_gap: Val::Px(12.0),
                ..default()
            },
            BackgroundColor(COL_OBSIDIAN_DEEP),
        ))
        .with_children(|root| {
            spawn_backdrop_image(root, backdrop.as_ref(), Color::srgba_u8(255, 244, 228, 255));

            // Moody darkening overlay for legibility over the cathedral backdrop.
            root.spawn((absolute_fill(), BackgroundColor(Color::srgba_u8(4, 3, 9, 140))));

            // Stacked lower nave darkness (vignette-like grounding).
            for (height, alpha) in [(210.0_f32, 70_u8), (130.0, 54), (64.0, 36)] {
                root.spawn((
                    Node {
                        position_type: PositionType::Absolute,
                        left: Val::Px(0.0),
                        right: Val::Px(0.0),
                        bottom: Val::Px(0.0),
                        height: Val::Px(height),
                        ..default()
                    },
                    BackgroundColor(Color::srgba_u8(3, 2, 6, alpha)),
                ));
            }

            // Bronze frame hairlines near top and bottom.
            root.spawn((
                Node {
                    position_type: PositionType::Absolute,
                    left: Val::Px(36.0),
                    right: Val::Px(36.0),
                    top: Val::Px(18.0),
                    height: Val::Px(1.0),
                    ..default()
                },
                BackgroundColor(COL_BRONZE.with_alpha(0.32)),
            ));
            root.spawn((
                Node {
                    position_type: PositionType::Absolute,
                    left: Val::Px(36.0),
                    right: Val::Px(36.0),
                    bottom: Val::Px(18.0),
                    height: Val::Px(1.0),
                    ..default()
                },
                BackgroundColor(COL_BRONZE.with_alpha(0.32)),
            ));

            // Main content column.
            root.spawn((
                Node {
                    flex_direction: FlexDirection::Column,
                    align_items: AlignItems::Center,
                    row_gap: Val::Px(13.0),
                    padding: UiRect::axes(Val::Px(30.0), Val::Px(0.0)),
                    ..default()
                },
            ))
            .with_children(|content| {
                content.spawn((
                    Text::new("A DARK FANTASY SOULS-LIKE"),
                    ui_font(12.5),
                    TextColor(COL_ASH.with_alpha(0.95)),
                    LetterSpacing::Px(4.2),
                    TextLayout::no_wrap().with_justify(Justify::Center),
                ));

                content.spawn((
                    Text::new("ASHES OF THE SUNKEN CATHEDRAL"),
                    ui_font(48.0),
                    TextColor(COL_PARCHMENT),
                    LetterSpacing::Px(6.0),
                    TextLayout::no_wrap().with_justify(Justify::Center),
                    text_shadow(4.0),
                ));

                // Ornamental divider.
                content
                    .spawn((Node {
                        flex_direction: FlexDirection::Row,
                        align_items: AlignItems::Center,
                        column_gap: Val::Px(12.0),
                        ..default()
                    },))
                    .with_children(|row| {
                        row.spawn((
                            Node {
                                width: Val::Px(128.0),
                                height: Val::Px(1.0),
                                ..default()
                            },
                            BackgroundColor(COL_BRONZE_SOFT),
                        ));
                        row.spawn((
                            Node {
                                width: Val::Px(7.0),
                                height: Val::Px(7.0),
                                border: UiRect::all(Val::Px(1.0)),
                                ..default()
                            },
                            BorderColor::all(COL_BRONZE),
                            BackgroundColor(Color::srgba_u8(18, 14, 20, 220)),
                        ));
                        row.spawn((
                            Node {
                                width: Val::Px(128.0),
                                height: Val::Px(1.0),
                                ..default()
                            },
                            BackgroundColor(COL_BRONZE_SOFT),
                        ));
                    });

                content.spawn((
                    Text::new("A 2D SOULS-LIKE VERTICAL SLICE"),
                    ui_font(18.0),
                    TextColor(COL_ASH),
                    LetterSpacing::Px(4.5),
                    TextLayout::no_wrap().with_justify(Justify::Center),
                ));

                content.spawn((Node {
                    height: Val::Px(10.0),
                    ..default()
                },));

                // Compact control legend box.
                content
                    .spawn((
                        Node {
                            flex_direction: FlexDirection::Column,
                            align_items: AlignItems::Center,
                            row_gap: Val::Px(5.0),
                            padding: UiRect::axes(Val::Px(26.0), Val::Px(14.0)),
                            border: UiRect::all(Val::Px(1.0)),
                            border_radius: BorderRadius::px(3.0, 3.0, 3.0, 3.0),
                            ..default()
                        },
                        BackgroundColor(COL_OBSIDIAN),
                        BorderColor::all(COL_BRONZE),
                        BoxShadow::new(
                            Color::srgba_u8(0, 0, 0, 160),
                            Val::Px(0.0),
                            Val::Px(8.0),
                            Val::Px(0.0),
                            Val::Px(22.0),
                        ),
                    ))
                    .with_children(|legend| {
                        legend.spawn((
                            Text::new(
                                "WASD Move  |  Space Roll  |  LMB Light  |  Shift+LMB Heavy  |  RMB Block",
                            ),
                            ui_font(13.5),
                            TextColor(COL_PARCHMENT.with_alpha(0.92)),
                            LetterSpacing::Px(0.6),
                            TextLayout::no_wrap().with_justify(Justify::Center),
                        ));
                        legend.spawn((
                            Text::new(
                                "Q/F Parry  |  R Estus  |  Tab Lock-On  |  E Interact  |  ` Dev Drawer",
                            ),
                            ui_font(13.5),
                            TextColor(COL_PARCHMENT.with_alpha(0.92)),
                            LetterSpacing::Px(0.6),
                            TextLayout::no_wrap().with_justify(Justify::Center),
                        ));
                    });

                content.spawn((Node {
                    height: Val::Px(8.0),
                    ..default()
                },));

                content.spawn((
                    TitlePromptText,
                    Text::new("PRESS [ENTER] OR [SPACE] TO KINDLE THE FLAME"),
                    ui_font(19.0),
                    TextColor(COL_GOLD_BRIGHT),
                    LetterSpacing::Px(3.0),
                    TextLayout::no_wrap().with_justify(Justify::Center),
                    text_shadow(2.0),
                ));
            });

            // Small footer epitaph.
            root.spawn((
                Node {
                    position_type: PositionType::Absolute,
                    left: Val::Px(0.0),
                    right: Val::Px(0.0),
                    bottom: Val::Px(24.0),
                    justify_content: JustifyContent::Center,
                    ..default()
                },
            ))
            .with_children(|footer| {
                footer.spawn((
                    Text::new("THE FLAME FADES. THE CATHEDRAL WAITS."),
                    ui_font(11.0),
                    TextColor(COL_ASH.with_alpha(0.55)),
                    LetterSpacing::Px(3.0),
                    TextLayout::no_wrap().with_justify(Justify::Center),
                ));
            });
        });
}

fn handle_title_input_system(
    keys: Res<ButtonInput<KeyCode>>,
    mut next_state: ResMut<NextState<GameState>>,
) {
    if keys.just_pressed(KeyCode::Enter)
        || keys.just_pressed(KeyCode::NumpadEnter)
        || keys.just_pressed(KeyCode::Space)
    {
        next_state.set(GameState::Playing);
    }
}

fn pulse_title_prompt_system(
    time: Res<Time>,
    mut prompt_q: Query<&mut TextColor, With<TitlePromptText>>,
) {
    let t = time.elapsed_secs();
    let alpha = 0.58 + 0.42 * (0.5 + 0.5 * (t * 2.6).sin());
    if let Ok(mut color) = prompt_q.single_mut() {
        *color = TextColor(COL_GOLD_BRIGHT.with_alpha(alpha));
    }
}

// ---------------------------------------------------------------------------
// 2. Gameplay HUD
// ---------------------------------------------------------------------------

fn spawn_playing_hud_system(mut commands: Commands) {
    spawn_hud_for_state(&mut commands, GameState::Playing);
}

fn spawn_bonfire_hud_system(mut commands: Commands) {
    spawn_hud_for_state(&mut commands, GameState::BonfireMenu);
}

fn spawn_hud_for_state(commands: &mut Commands, state: GameState) {
    commands
        .spawn((
            DespawnOnExit(state),
            GlobalZIndex(20),
            Node {
                position_type: PositionType::Absolute,
                left: Val::Px(0.0),
                top: Val::Px(0.0),
                width: Val::Percent(100.0),
                height: Val::Percent(100.0),
                ..default()
            },
        ))
        .with_children(|root| {
            // --- TOP LEFT: Vitals ---
            root.spawn((Node {
                position_type: PositionType::Absolute,
                left: Val::Px(28.0),
                top: Val::Px(24.0),
                flex_direction: FlexDirection::Column,
                align_items: AlignItems::FlexStart,
                row_gap: Val::Px(7.0),
                ..default()
            },))
                .with_children(|tl| {
                    spawn_bar_shell(
                        tl,
                        HudNodeRole::HpRoot,
                        Some(HudNodeRole::HpDelay),
                        HudNodeRole::HpFill,
                        300.0,
                        18.0,
                        COL_BRONZE,
                        COL_HP_DELAY,
                        COL_HP,
                    );
                    spawn_bar_shell(
                        tl,
                        HudNodeRole::StaminaRoot,
                        None,
                        HudNodeRole::StaminaFill,
                        230.0,
                        12.0,
                        COL_BRONZE.with_alpha(0.62),
                        Color::NONE,
                        COL_STAMINA,
                    );

                    // Thin poise bar.
                    tl.spawn((
                        HudNodeRole::PoiseRoot,
                        Node {
                            width: Val::Px(172.0),
                            height: Val::Px(5.0),
                            border_radius: BorderRadius::px(2.0, 2.0, 2.0, 2.0),
                            ..default()
                        },
                        BackgroundColor(Color::srgba_u8(5, 4, 8, 210)),
                    ))
                    .with_children(|track| {
                        track.spawn((
                            HudNodeRole::PoiseFill,
                            Node {
                                position_type: PositionType::Absolute,
                                left: Val::Px(0.0),
                                top: Val::Px(0.0),
                                width: Val::Percent(100.0),
                                height: Val::Percent(100.0),
                                ..default()
                            },
                            BackgroundColor(COL_POISE),
                        ));
                    });

                    // Status badges row.
                    tl.spawn((Node {
                        flex_direction: FlexDirection::Row,
                        align_items: AlignItems::Center,
                        column_gap: Val::Px(6.0),
                        ..default()
                    },))
                        .with_children(|badges| {
                            spawn_status_badge(badges, HudBadgeKind::Resin, "RESIN", None, false);
                            spawn_status_badge(
                                badges,
                                HudBadgeKind::PoiseRing,
                                "POISE RING",
                                None,
                                false,
                            );
                            spawn_status_badge(
                                badges,
                                HudBadgeKind::SanctumKey,
                                "SANCTUM KEY",
                                None,
                                false,
                            );
                            spawn_status_badge(
                                badges,
                                HudBadgeKind::Blade,
                                "BLADE +0",
                                Some(HudTextRole::BadgeBlade),
                                false,
                            );
                        });
                });

            // --- BOTTOM LEFT: Estus & Active Zone ---
            root.spawn((Node {
                position_type: PositionType::Absolute,
                left: Val::Px(28.0),
                bottom: Val::Px(24.0),
                flex_direction: FlexDirection::Column,
                align_items: AlignItems::FlexStart,
                row_gap: Val::Px(8.0),
                ..default()
            },))
                .with_children(|bl| {
                    bl.spawn((
                        Node {
                            flex_direction: FlexDirection::Row,
                            align_items: AlignItems::Center,
                            column_gap: Val::Px(10.0),
                            padding: UiRect::axes(Val::Px(14.0), Val::Px(8.0)),
                            border: UiRect::all(Val::Px(1.0)),
                            border_radius: BorderRadius::px(2.0, 2.0, 2.0, 2.0),
                            ..default()
                        },
                        BackgroundColor(COL_OBSIDIAN),
                        BorderColor::all(COL_BRONZE),
                    ))
                    .with_children(|flask| {
                        flask.spawn((
                            Text::new("[R]"),
                            ui_font(12.0),
                            TextColor(COL_AMBER.with_alpha(0.85)),
                            LetterSpacing::Px(1.0),
                            TextLayout::no_wrap(),
                        ));
                        flask.spawn((
                            HudTextRole::Estus,
                            Text::new("ESTUS  5/5"),
                            ui_font(16.0),
                            TextColor(COL_AMBER),
                            LetterSpacing::Px(1.6),
                            TextLayout::no_wrap(),
                            text_shadow(2.0),
                        ));
                    });

                    bl.spawn((
                        HudTextRole::Zone,
                        Text::new(ZoneId::AshenCourtyard.display_name()),
                        ui_font(12.0),
                        TextColor(COL_GOLD.with_alpha(0.85)),
                        LetterSpacing::Px(2.4),
                        TextLayout::no_wrap(),
                    ));
                });

            // --- BOTTOM RIGHT: Souls & Level ---
            root.spawn((Node {
                position_type: PositionType::Absolute,
                right: Val::Px(28.0),
                bottom: Val::Px(24.0),
                flex_direction: FlexDirection::Row,
                align_items: AlignItems::FlexEnd,
                column_gap: Val::Px(10.0),
                ..default()
            },))
                .with_children(|br| {
                    br.spawn((
                        Node {
                            flex_direction: FlexDirection::Column,
                            align_items: AlignItems::FlexEnd,
                            row_gap: Val::Px(1.0),
                            padding: UiRect::axes(Val::Px(16.0), Val::Px(7.0)),
                            border: UiRect::all(Val::Px(1.0)),
                            border_radius: BorderRadius::px(2.0, 2.0, 2.0, 2.0),
                            ..default()
                        },
                        BackgroundColor(COL_OBSIDIAN),
                        BorderColor::all(COL_BRONZE),
                    ))
                    .with_children(|souls| {
                        souls.spawn((
                            Text::new("SOULS"),
                            ui_font(10.5),
                            TextColor(COL_ASH),
                            LetterSpacing::Px(2.4),
                            TextLayout::no_wrap(),
                        ));
                        souls.spawn((
                            HudTextRole::Souls,
                            Text::new("0"),
                            ui_font(23.0),
                            TextColor(COL_PARCHMENT),
                            LetterSpacing::Px(1.2),
                            TextLayout::no_wrap(),
                        ));
                    });

                    br.spawn((
                        Node {
                            flex_direction: FlexDirection::Column,
                            align_items: AlignItems::Center,
                            row_gap: Val::Px(1.0),
                            padding: UiRect::axes(Val::Px(12.0), Val::Px(7.0)),
                            border: UiRect::all(Val::Px(1.0)),
                            border_radius: BorderRadius::px(2.0, 2.0, 2.0, 2.0),
                            ..default()
                        },
                        BackgroundColor(COL_OBSIDIAN),
                        BorderColor::all(COL_BRONZE_SOFT),
                    ))
                    .with_children(|lvl| {
                        lvl.spawn((
                            Text::new("LEVEL"),
                            ui_font(10.0),
                            TextColor(COL_ASH),
                            LetterSpacing::Px(2.0),
                            TextLayout::no_wrap(),
                        ));
                        lvl.spawn((
                            HudTextRole::Level,
                            Text::new("SL 1"),
                            ui_font(17.0),
                            TextColor(COL_GOLD_BRIGHT),
                            LetterSpacing::Px(1.0),
                            TextLayout::no_wrap(),
                        ));
                    });
                });

            // --- BOTTOM CENTER: Boss Health Bar ---
            root.spawn((
                HudNodeRole::BossRoot,
                Node {
                    position_type: PositionType::Absolute,
                    left: Val::Px(0.0),
                    right: Val::Px(0.0),
                    bottom: Val::Px(48.0),
                    display: Display::None,
                    flex_direction: FlexDirection::Column,
                    align_items: AlignItems::Center,
                    row_gap: Val::Px(6.0),
                    ..default()
                },
            ))
            .with_children(|boss| {
                boss.spawn((
                    HudTextRole::BossName,
                    Text::new(""),
                    ui_font(25.0),
                    TextColor(COL_PARCHMENT),
                    LetterSpacing::Px(3.6),
                    TextLayout::no_wrap().with_justify(Justify::Center),
                    text_shadow(2.0),
                ));

                boss.spawn((
                    Node {
                        width: Val::Percent(48.0),
                        min_width: Val::Px(360.0),
                        max_width: Val::Px(680.0),
                        height: Val::Px(20.0),
                        padding: UiRect::all(Val::Px(2.0)),
                        border: UiRect::all(Val::Px(1.0)),
                        border_radius: BorderRadius::px(2.0, 2.0, 2.0, 2.0),
                        ..default()
                    },
                    BackgroundColor(COL_BAR_TRACK),
                    BorderColor::all(COL_BRONZE),
                ))
                .with_children(|shell| {
                    shell
                        .spawn((
                            Node {
                                width: Val::Percent(100.0),
                                height: Val::Percent(100.0),
                                ..default()
                            },
                            BackgroundColor(Color::srgba_u8(7, 6, 10, 220)),
                        ))
                        .with_children(|track| {
                            track.spawn((
                                HudNodeRole::BossDelay,
                                Node {
                                    position_type: PositionType::Absolute,
                                    left: Val::Px(0.0),
                                    top: Val::Px(0.0),
                                    width: Val::Percent(100.0),
                                    height: Val::Percent(100.0),
                                    ..default()
                                },
                                BackgroundColor(COL_HP_DELAY),
                            ));
                            track.spawn((
                                HudNodeRole::BossFill,
                                Node {
                                    position_type: PositionType::Absolute,
                                    left: Val::Px(0.0),
                                    top: Val::Px(0.0),
                                    width: Val::Percent(100.0),
                                    height: Val::Percent(100.0),
                                    ..default()
                                },
                                BackgroundColor(COL_HP),
                            ));
                        });
                });

                boss.spawn((
                    HudTextRole::BossHp,
                    Text::new(""),
                    ui_font(12.5),
                    TextColor(COL_ASH),
                    LetterSpacing::Px(1.6),
                    TextLayout::no_wrap().with_justify(Justify::Center),
                ));
            });

            // --- LOWER-CENTER: Interaction Prompt ---
            root.spawn((
                HudNodeRole::PromptRoot,
                Node {
                    position_type: PositionType::Absolute,
                    left: Val::Px(0.0),
                    right: Val::Px(0.0),
                    bottom: Val::Px(140.0),
                    display: Display::None,
                    justify_content: JustifyContent::Center,
                    align_items: AlignItems::Center,
                    ..default()
                },
            ))
            .with_children(|row| {
                row.spawn((
                    Node {
                        padding: UiRect::axes(Val::Px(18.0), Val::Px(7.0)),
                        border: UiRect::all(Val::Px(1.0)),
                        border_radius: BorderRadius::px(20.0, 20.0, 20.0, 20.0),
                        ..default()
                    },
                    BackgroundColor(COL_OBSIDIAN),
                    BorderColor::all(COL_BRONZE),
                ))
                .with_children(|pill| {
                    pill.spawn((
                        HudTextRole::Prompt,
                        Text::new(""),
                        ui_font(15.0),
                        TextColor(COL_PARCHMENT),
                        LetterSpacing::Px(1.2),
                        TextLayout::no_wrap(),
                    ));
                });
            });

            // --- LOWER-CENTER: Lore Panel ---
            root.spawn((
                HudNodeRole::LoreRoot,
                Node {
                    position_type: PositionType::Absolute,
                    left: Val::Px(0.0),
                    right: Val::Px(0.0),
                    bottom: Val::Px(30.0),
                    display: Display::None,
                    justify_content: JustifyContent::Center,
                    ..default()
                },
            ))
            .with_children(|row| {
                row.spawn((
                    Node {
                        width: Val::Percent(64.0),
                        max_width: Val::Px(820.0),
                        min_width: Val::Px(420.0),
                        padding: UiRect::axes(Val::Px(26.0), Val::Px(16.0)),
                        border: UiRect::all(Val::Px(1.0)),
                        border_radius: BorderRadius::px(3.0, 3.0, 3.0, 3.0),
                        flex_direction: FlexDirection::Column,
                        align_items: AlignItems::Center,
                        row_gap: Val::Px(7.0),
                        ..default()
                    },
                    BackgroundColor(Color::srgba_u8(20, 16, 13, 242)),
                    BorderColor::all(COL_BRONZE),
                    BoxShadow::new(
                        Color::srgba_u8(0, 0, 0, 140),
                        Val::Px(0.0),
                        Val::Px(6.0),
                        Val::Px(0.0),
                        Val::Px(18.0),
                    ),
                ))
                .with_children(|panel| {
                    panel.spawn((
                        HudTextRole::LoreTitle,
                        Text::new(""),
                        ui_font(16.0),
                        TextColor(COL_GOLD_BRIGHT),
                        LetterSpacing::Px(2.8),
                        TextLayout::no_wrap().with_justify(Justify::Center),
                    ));
                    panel.spawn((
                        HudTextRole::LoreBody,
                        Text::new(""),
                        ui_font(14.0),
                        TextColor(COL_PARCHMENT.with_alpha(0.92)),
                        LetterSpacing::Px(0.4),
                        TextLayout::justify(Justify::Left),
                        Node {
                            width: Val::Percent(100.0),
                            ..default()
                        },
                    ));
                });
            });

            // --- CENTER: Full-Width Dark Souls Banner ---
            root.spawn((
                HudNodeRole::BannerRoot,
                Node {
                    position_type: PositionType::Absolute,
                    left: Val::Px(0.0),
                    right: Val::Px(0.0),
                    top: Val::Percent(26.0),
                    display: Display::None,
                    ..default()
                },
            ))
            .with_children(|row| {
                row.spawn((
                    HudNodeRole::BannerBand,
                    Node {
                        width: Val::Percent(100.0),
                        padding: UiRect::axes(Val::Px(30.0), Val::Px(18.0)),
                        border: UiRect::axes(Val::Px(0.0), Val::Px(1.0)),
                        flex_direction: FlexDirection::Column,
                        align_items: AlignItems::Center,
                        row_gap: Val::Px(4.0),
                        ..default()
                    },
                    BackgroundColor(Color::srgba_u8(5, 4, 8, 0)),
                    BorderColor::all(COL_BRONZE.with_alpha(0.0)),
                ))
                .with_children(|band| {
                    band.spawn((
                        HudTextRole::BannerTitle,
                        Text::new(""),
                        ui_font(38.0),
                        TextColor(COL_GOLD_BRIGHT.with_alpha(0.0)),
                        LetterSpacing::Px(6.0),
                        TextLayout::default().with_justify(Justify::Center),
                        TextShadow {
                            offset: Vec2::new(0.0, 4.0),
                            color: Color::srgba(0.0, 0.0, 0.0, 0.0),
                        },
                    ));
                    band.spawn((
                        HudTextRole::BannerSubtitle,
                        Text::new(""),
                        ui_font(16.0),
                        TextColor(COL_ASH.with_alpha(0.0)),
                        LetterSpacing::Px(3.0),
                        TextLayout::no_wrap().with_justify(Justify::Center),
                    ));
                });
            });

            // --- TOP RIGHT: F3 Performance Diagnostics ---
            root.spawn((
                HudNodeRole::PerfRoot,
                Node {
                    position_type: PositionType::Absolute,
                    right: Val::Px(20.0),
                    top: Val::Px(20.0),
                    width: Val::Px(268.0),
                    display: Display::None,
                    flex_direction: FlexDirection::Column,
                    row_gap: Val::Px(7.0),
                    padding: UiRect::axes(Val::Px(14.0), Val::Px(11.0)),
                    border: UiRect::all(Val::Px(1.0)),
                    border_radius: BorderRadius::px(2.0, 2.0, 2.0, 2.0),
                    ..default()
                },
                BackgroundColor(COL_OBSIDIAN),
                BorderColor::all(COL_BRONZE),
            ))
            .with_children(|perf| {
                perf.spawn((
                    Text::new("PERFORMANCE  [` -> P / F3]"),
                    ui_font(11.5),
                    TextColor(COL_GOLD),
                    LetterSpacing::Px(2.2),
                    TextLayout::no_wrap(),
                ));
                perf.spawn((
                    Node {
                        width: Val::Percent(100.0),
                        height: Val::Px(1.0),
                        ..default()
                    },
                    BackgroundColor(COL_BRONZE_SOFT),
                ));
                perf.spawn((
                    HudTextRole::PerfBody,
                    Text::new(""),
                    ui_font(12.0),
                    TextColor(COL_PARCHMENT.with_alpha(0.9)),
                    LetterSpacing::Px(0.3),
                    TextLayout::no_wrap(),
                ));
            });
        });
}

fn toggle_perf_overlay_system(keys: Res<ButtonInput<KeyCode>>, mut perf: ResMut<PerfOverlayState>) {
    if keys.just_pressed(KeyCode::F3) {
        perf.visible = !perf.visible;
    }
}

/// `total_entities` is maintained by WorldPlugin and `active_particles` by VFX;
/// UI owns the enemy bucket counts shown in the F3 diagnostics overlay.
fn update_perf_enemy_counts_system(
    enemies: Query<(Option<&EnemyAi>, Option<&Health>), Or<(With<Enemy>, With<BossTag>)>>,
    mut perf: ResMut<PerfOverlayState>,
) {
    let mut active = 0_usize;
    let mut hibernating = 0_usize;
    for (ai, hp) in &enemies {
        if hp.is_some_and(|h| h.is_dead()) {
            continue;
        }
        if ai.is_some_and(|a| a.hibernating) {
            hibernating += 1;
        } else {
            active += 1;
        }
    }
    perf.active_enemies = active;
    perf.hibernating_enemies = hibernating;
}

#[allow(clippy::too_many_arguments)]
fn update_gameplay_hud_system(
    time: Res<Time>,
    state: Res<State<GameState>>,
    diagnostics: Res<DiagnosticsStore>,
    progress: Res<PlayerProgress>,
    boss_hud: Res<ActiveBossHud>,
    prompt: Res<InteractionPrompt>,
    banner: Res<BannerOverlay>,
    perf: Res<PerfOverlayState>,
    player_q: Query<(&Health, &Stamina, Option<&Poise>), With<Player>>,
    mut node_q: Query<(
        &HudNodeRole,
        &mut Node,
        &mut BackgroundColor,
        &mut BorderColor,
    )>,
    mut text_q: Query<(&HudTextRole, &mut Text, &mut TextColor, Option<&mut TextShadow>)>,
) {
    // --- Player vitals snapshot ---
    let mut hp_ratio = 1.0_f32;
    let mut hp_delay_ratio = 1.0_f32;
    let mut hp_bar_width = 300.0_f32;
    let mut stamina_ratio = 1.0_f32;
    let mut stamina_bar_width = 230.0_f32;
    let mut stamina_exhausted = false;
    let mut has_poise = false;
    let mut poise_ratio = 1.0_f32;
    let mut poise_staggered = false;

    if let Ok((hp, stamina, poise)) = player_q.single() {
        let max_hp = hp.max.max(1.0);
        hp_ratio = (hp.current / max_hp).clamp(0.0, 1.0);
        hp_delay_ratio = (hp.display_delayed.max(hp.current) / max_hp).clamp(0.0, 1.0);
        hp_bar_width = (300.0 + (max_hp - 110.0).max(0.0) * 0.7).clamp(300.0, 480.0);

        let max_stamina = stamina.max.max(1.0);
        stamina_ratio = (stamina.current / max_stamina).clamp(0.0, 1.0);
        stamina_bar_width = (230.0 + (max_stamina - 100.0).max(0.0) * 0.85).clamp(230.0, 390.0);
        stamina_exhausted = stamina.exhausted_timer > 0.0;

        if let Some(poise) = poise {
            has_poise = true;
            poise_ratio = (poise.current / poise.max.max(1.0)).clamp(0.0, 1.0);
            poise_staggered = poise.is_staggered();
        }
    }

    // --- Boss snapshot ---
    let boss_active = boss_hud.boss.is_some();
    let boss_max = boss_hud.max_hp.max(1.0);
    let boss_ratio = (boss_hud.hp / boss_max).clamp(0.0, 1.0);
    let boss_delay_ratio = (boss_hud.delayed_hp.max(boss_hud.hp) / boss_max).clamp(0.0, 1.0);
    let boss_name = boss_hud
        .boss
        .map(|kind| {
            if boss_hud.name.trim().is_empty() {
                kind.display_name().to_string()
            } else {
                boss_hud.name.clone()
            }
        })
        .unwrap_or_default();
    let boss_hp_text = if boss_active {
        let phase = if boss_hud.phase >= 2 {
            "  -  PHASE II"
        } else {
            ""
        };
        format!(
            "{:.0} / {:.0}{}",
            boss_hud.hp.max(0.0),
            boss_hud.max_hp.max(0.0),
            phase
        )
    } else {
        String::new()
    };

    // --- Banner fade envelope --- (timing advanced by WorldPlugin)
    let show_banner = banner.is_active() && !banner.text.is_empty();
    let banner_alpha = if show_banner {
        let dur = banner.duration.max(0.001);
        let t = banner.elapsed.clamp(0.0, dur);
        let fade_in = 0.32_f32.min(dur * 0.25).max(0.01);
        let fade_out = 0.55_f32.min(dur * 0.35).max(0.01);
        let a_in = (t / fade_in).clamp(0.0, 1.0);
        let a_out = ((dur - t) / fade_out).clamp(0.0, 1.0);
        smoothstep(a_in.min(a_out))
    } else {
        0.0
    };
    let banner_color_base = if banner.color.alpha() <= 0.001 {
        COL_GOLD_BRIGHT
    } else {
        banner.color
    };
    let banner_subtitle = banner.subtitle.clone().unwrap_or_default();

    // --- Performance metrics from DiagnosticsStore (fallback to live frame delta) ---
    let fps = diagnostics
        .get(&FrameTimeDiagnosticsPlugin::FPS)
        .and_then(|d| d.smoothed().or_else(|| d.value()))
        .unwrap_or_else(|| {
            let dt = time.delta_secs().max(0.0001);
            (1.0 / dt) as f64
        });
    let frame_ms = diagnostics
        .get(&FrameTimeDiagnosticsPlugin::FRAME_TIME)
        .and_then(|d| d.smoothed().or_else(|| d.value()))
        .unwrap_or(1000.0 / fps.max(1.0));
    let perf_body = format!(
        "FPS        {:>7.1}\nFRAME      {:>7.2} ms\nENTITIES   {:>7}\nPARTICLES  {:>7}\nENEMIES  {:>3} ACT / {:>3} HIB",
        fps,
        frame_ms,
        perf.total_entities,
        perf.active_particles,
        perf.active_enemies,
        perf.hibernating_enemies
    );

    let prompt_visible = *state.get() == GameState::Playing
        && prompt.lore_timer <= 0.0
        && prompt
            .label
            .as_deref()
            .is_some_and(|label| !label.is_empty());

    // --- Update nodes ---
    for (role, mut node, mut bg, mut border) in &mut node_q {
        match *role {
            HudNodeRole::HpRoot => {
                node.display = Display::Flex;
                node.width = Val::Px(hp_bar_width);
            }
            HudNodeRole::HpDelay => {
                node.width = Val::Percent(hp_delay_ratio * 100.0);
                *bg = BackgroundColor(COL_HP_DELAY.with_alpha(0.95));
            }
            HudNodeRole::HpFill => {
                node.width = Val::Percent(hp_ratio * 100.0);
                *bg = BackgroundColor(COL_HP);
            }
            HudNodeRole::StaminaRoot => {
                node.display = Display::Flex;
                node.width = Val::Px(stamina_bar_width);
            }
            HudNodeRole::StaminaFill => {
                node.width = Val::Percent(stamina_ratio * 100.0);
                *bg = BackgroundColor(if stamina_exhausted {
                    COL_STAMINA_EXHAUSTED
                } else {
                    COL_STAMINA
                });
            }
            HudNodeRole::PoiseRoot => {
                node.display = if has_poise {
                    Display::Flex
                } else {
                    Display::None
                };
            }
            HudNodeRole::PoiseFill => {
                node.width = Val::Percent(poise_ratio * 100.0);
                *bg = BackgroundColor(if poise_staggered {
                    COL_CRIMSON_SOFT
                } else {
                    COL_POISE
                });
            }
            HudNodeRole::Badge(kind) => {
                let visible = match kind {
                    HudBadgeKind::Resin => progress.has_ashen_resin,
                    HudBadgeKind::PoiseRing => progress.has_iron_poise_ring,
                    HudBadgeKind::SanctumKey => progress.has_sanctum_key,
                    HudBadgeKind::Blade => progress.weapon_upgrade > 0,
                };
                node.display = if visible {
                    Display::Flex
                } else {
                    Display::None
                };
            }
            HudNodeRole::BossRoot => {
                node.display = if boss_active {
                    Display::Flex
                } else {
                    Display::None
                };
            }
            HudNodeRole::BossDelay => {
                node.width = Val::Percent(boss_delay_ratio * 100.0);
                *bg = BackgroundColor(COL_HP_DELAY);
            }
            HudNodeRole::BossFill => {
                node.width = Val::Percent(boss_ratio * 100.0);
                *bg = BackgroundColor(COL_HP);
            }
            HudNodeRole::PromptRoot => {
                node.display = if prompt_visible {
                    Display::Flex
                } else {
                    Display::None
                };
            }
            HudNodeRole::LoreRoot => {
                node.display = if prompt.lore_timer > 0.0 {
                    Display::Flex
                } else {
                    Display::None
                };
            }
            HudNodeRole::BannerRoot => {
                node.display = if show_banner {
                    Display::Flex
                } else {
                    Display::None
                };
            }
            HudNodeRole::BannerBand => {
                *bg = BackgroundColor(Color::srgba(0.018, 0.015, 0.026, 0.84 * banner_alpha));
                *border = BorderColor::all(COL_BRONZE.with_alpha(0.72 * banner_alpha));
            }
            HudNodeRole::PerfRoot => {
                node.display = if perf.visible {
                    Display::Flex
                } else {
                    Display::None
                };
            }
        }
    }

    // --- Update texts ---
    for (role, mut text, mut color, shadow_opt) in &mut text_q {
        match *role {
            HudTextRole::Estus => {
                text.0 = format!("ESTUS  {}/{}", progress.estus_charges, progress.max_estus);
                *color = TextColor(if progress.estus_charges > 0 {
                    COL_AMBER
                } else {
                    COL_ASH.with_alpha(0.5)
                });
            }
            HudTextRole::Zone => {
                text.0 = progress.current_zone.display_name().to_string();
                *color = TextColor(COL_GOLD.with_alpha(0.85));
            }
            HudTextRole::Souls => {
                text.0 = format_souls(progress.souls);
            }
            HudTextRole::Level => {
                text.0 = format!("SL {}", progress.level);
            }
            HudTextRole::BadgeBlade => {
                text.0 = format!("BLADE +{}", progress.weapon_upgrade);
            }
            HudTextRole::BossName => {
                text.0 = boss_name.clone();
            }
            HudTextRole::BossHp => {
                text.0 = boss_hp_text.clone();
            }
            HudTextRole::Prompt => {
                text.0 = match &prompt.label {
                    Some(label) => format!("[E]  {}", label),
                    None => String::new(),
                };
            }
            HudTextRole::LoreTitle => {
                text.0 = prompt.lore_title.clone().unwrap_or_default();
            }
            HudTextRole::LoreBody => {
                text.0 = prompt.lore_text.clone().unwrap_or_default();
            }
            HudTextRole::BannerTitle => {
                text.0 = banner.text.clone();
                *color = TextColor(banner_color_base.with_alpha(banner_alpha));
                if let Some(mut shadow) = shadow_opt {
                    shadow.color = Color::srgba(0.0, 0.0, 0.0, 0.82 * banner_alpha);
                }
            }
            HudTextRole::BannerSubtitle => {
                text.0 = banner_subtitle.clone();
                *color = TextColor(COL_ASH.with_alpha(banner_alpha * 0.95));
            }
            HudTextRole::PerfBody => {
                text.0 = perf_body.clone();
            }
        }
    }
}

// ---------------------------------------------------------------------------
// 3. Bonfire Level-Up Menu
// ---------------------------------------------------------------------------

fn spawn_bonfire_menu_system(mut commands: Commands, mut feedback: ResMut<BonfireFeedbackState>) {
    *feedback = BonfireFeedbackState::default();

    commands
        .spawn((
            DespawnOnExit(GameState::BonfireMenu),
            GlobalZIndex(100),
            BackgroundColor(Color::srgba_u8(2, 2, 5, 168)),
            Node {
                position_type: PositionType::Absolute,
                left: Val::Px(0.0),
                top: Val::Px(0.0),
                width: Val::Percent(100.0),
                height: Val::Percent(100.0),
                flex_direction: FlexDirection::Column,
                align_items: AlignItems::Center,
                justify_content: JustifyContent::Center,
                ..default()
            },
        ))
        .with_children(|root| {
            root.spawn((
                Node {
                    width: Val::Px(660.0),
                    max_width: Val::Percent(92.0),
                    flex_direction: FlexDirection::Column,
                    align_items: AlignItems::Stretch,
                    row_gap: Val::Px(12.0),
                    padding: UiRect::axes(Val::Px(34.0), Val::Px(24.0)),
                    border: UiRect::all(Val::Px(2.0)),
                    border_radius: BorderRadius::px(4.0, 4.0, 4.0, 4.0),
                    ..default()
                },
                BackgroundColor(COL_OBSIDIAN_SOLID),
                BorderColor::all(COL_BRONZE),
                BoxShadow::new(
                    Color::srgba_u8(0, 0, 0, 190),
                    Val::Px(0.0),
                    Val::Px(12.0),
                    Val::Px(0.0),
                    Val::Px(34.0),
                ),
            ))
            .with_children(|modal| {
                // Header
                modal.spawn((
                    Text::new("BONFIRE - LEVEL UP & PREPARE"),
                    ui_font(31.0),
                    TextColor(COL_GOLD_BRIGHT),
                    LetterSpacing::Px(3.6),
                    TextLayout::no_wrap().with_justify(Justify::Center),
                    text_shadow(3.0),
                    Node {
                        width: Val::Percent(100.0),
                        ..default()
                    },
                ));
                modal.spawn((
                    Text::new("THE FLAME STIRS  -  OFFER SOULS TO GROW STRONGER"),
                    ui_font(11.5),
                    TextColor(COL_ASH),
                    LetterSpacing::Px(2.0),
                    TextLayout::no_wrap().with_justify(Justify::Center),
                    Node {
                        width: Val::Percent(100.0),
                        ..default()
                    },
                ));

                // Divider
                modal.spawn((
                    Node {
                        width: Val::Percent(100.0),
                        height: Val::Px(1.0),
                        margin: UiRect::axes(Val::Px(0.0), Val::Px(2.0)),
                        ..default()
                    },
                    BackgroundColor(COL_BRONZE_SOFT),
                ));

                // Summary boxes: Souls / Level / Next Cost
                modal
                    .spawn((Node {
                        width: Val::Percent(100.0),
                        flex_direction: FlexDirection::Row,
                        justify_content: JustifyContent::SpaceBetween,
                        column_gap: Val::Px(10.0),
                        ..default()
                    },))
                    .with_children(|row| {
                        let stat_box =
                            |parent: &mut ChildSpawnerCommands<'_>,
                             label: &'static str,
                             value_role: BonfireTextRole,
                             initial: &'static str| {
                                parent
                                    .spawn((
                                        Node {
                                            flex_grow: 1.0,
                                            flex_basis: Val::Px(0.0),
                                            flex_direction: FlexDirection::Column,
                                            align_items: AlignItems::Center,
                                            row_gap: Val::Px(3.0),
                                            padding: UiRect::axes(Val::Px(12.0), Val::Px(8.0)),
                                            border: UiRect::all(Val::Px(1.0)),
                                            border_radius: BorderRadius::px(2.0, 2.0, 2.0, 2.0),
                                            ..default()
                                        },
                                        BackgroundColor(Color::srgba_u8(17, 14, 21, 228)),
                                        BorderColor::all(COL_BRONZE_SOFT),
                                    ))
                                    .with_children(|box_node| {
                                        box_node.spawn((
                                            Text::new(label),
                                            ui_font(10.5),
                                            TextColor(COL_ASH),
                                            LetterSpacing::Px(2.0),
                                            TextLayout::no_wrap(),
                                        ));
                                        box_node.spawn((
                                            value_role,
                                            Text::new(initial),
                                            ui_font(20.0),
                                            TextColor(COL_GOLD_BRIGHT),
                                            LetterSpacing::Px(1.0),
                                            TextLayout::no_wrap(),
                                        ));
                                    });
                            };
                        stat_box(row, "SOULS", BonfireTextRole::Souls, "0");
                        stat_box(row, "LEVEL", BonfireTextRole::Level, "1");
                        stat_box(row, "NEXT LEVEL", BonfireTextRole::Cost, "120");
                    });

                // Upgrade options
                let spawn_option = |parent: &mut ChildSpawnerCommands<'_>,
                                    role: BonfireRowRole,
                                    key: &'static str,
                                    name: &'static str,
                                    value_role: BonfireTextRole,
                                    initial: &'static str,
                                    effect: &'static str| {
                    parent
                        .spawn((
                            role,
                            Node {
                                width: Val::Percent(100.0),
                                flex_direction: FlexDirection::Row,
                                align_items: AlignItems::Center,
                                column_gap: Val::Px(12.0),
                                padding: UiRect::axes(Val::Px(14.0), Val::Px(9.0)),
                                border: UiRect::all(Val::Px(1.0)),
                                border_radius: BorderRadius::px(2.0, 2.0, 2.0, 2.0),
                                ..default()
                            },
                            BackgroundColor(Color::srgba_u8(24, 21, 30, 225)),
                            BorderColor::all(COL_BRONZE),
                        ))
                        .with_children(|row| {
                            spawn_key_pill(row, key);
                            row.spawn((
                                Text::new(name),
                                ui_font(15.0),
                                TextColor(COL_PARCHMENT),
                                LetterSpacing::Px(2.0),
                                TextLayout::no_wrap(),
                                Node {
                                    width: Val::Px(136.0),
                                    ..default()
                                },
                            ));
                            row.spawn((
                                value_role,
                                Text::new(initial),
                                ui_font(16.0),
                                TextColor(COL_GOLD_BRIGHT),
                                LetterSpacing::Px(1.0),
                                TextLayout::no_wrap(),
                                Node {
                                    width: Val::Px(42.0),
                                    ..default()
                                },
                            ));
                            row.spawn((
                                Text::new(effect),
                                ui_font(13.0),
                                TextColor(COL_ASH),
                                LetterSpacing::Px(0.8),
                                TextLayout::no_wrap(),
                            ));
                        });
                };

                spawn_option(
                    modal,
                    BonfireRowRole::Vitality,
                    "[1]",
                    "VITALITY",
                    BonfireTextRole::Vitality,
                    "10",
                    "+20 Max HP",
                );
                spawn_option(
                    modal,
                    BonfireRowRole::Endurance,
                    "[2]",
                    "ENDURANCE",
                    BonfireTextRole::Endurance,
                    "10",
                    "+12 Max Stamina",
                );
                spawn_option(
                    modal,
                    BonfireRowRole::Strength,
                    "[3]",
                    "STRENGTH",
                    BonfireTextRole::Strength,
                    "10",
                    "+5 Attack Damage",
                );

                modal.spawn((
                    Node {
                        width: Val::Percent(100.0),
                        height: Val::Px(1.0),
                        margin: UiRect::axes(Val::Px(0.0), Val::Px(2.0)),
                        ..default()
                    },
                    BackgroundColor(COL_BRONZE_SOFT),
                ));

                // Feedback line (reserved height to avoid layout jumps)
                modal.spawn((
                    BonfireTextRole::Feedback,
                    Text::new(""),
                    ui_font(13.5),
                    TextColor(COL_GOLD_BRIGHT.with_alpha(0.0)),
                    LetterSpacing::Px(1.6),
                    TextLayout::no_wrap().with_justify(Justify::Center),
                    Node {
                        width: Val::Percent(100.0),
                        min_height: Val::Px(18.0),
                        ..default()
                    },
                ));

                modal.spawn((
                    Text::new("[Esc] / [E]   LEAVE BONFIRE"),
                    ui_font(13.0),
                    TextColor(COL_ASH),
                    LetterSpacing::Px(2.0),
                    TextLayout::no_wrap().with_justify(Justify::Center),
                    Node {
                        width: Val::Percent(100.0),
                        ..default()
                    },
                ));
            });
        });
}

#[allow(clippy::too_many_arguments)]
fn bonfire_menu_system(
    time: Res<Time>,
    keys: Res<ButtonInput<KeyCode>>,
    mut progress: ResMut<PlayerProgress>,
    mut next_state: ResMut<NextState<GameState>>,
    mut sfx_writer: MessageWriter<PlaySfxMessage>,
    mut feedback: ResMut<BonfireFeedbackState>,
    mut player_q: Query<(&mut Health, &mut Stamina, &mut CombatStats), With<Player>>,
    mut text_q: Query<(&BonfireTextRole, &mut Text, &mut TextColor)>,
    mut row_q: Query<(&BonfireRowRole, &mut BackgroundColor, &mut BorderColor)>,
) {
    // Leave bonfire.
    if keys.just_pressed(KeyCode::Escape) || keys.just_pressed(KeyCode::KeyE) {
        next_state.set(GameState::Playing);
        return;
    }

    let mut chosen: Option<u8> = None;
    if keys.just_pressed(KeyCode::Digit1) || keys.just_pressed(KeyCode::Numpad1) {
        chosen = Some(1);
    } else if keys.just_pressed(KeyCode::Digit2) || keys.just_pressed(KeyCode::Numpad2) {
        chosen = Some(2);
    } else if keys.just_pressed(KeyCode::Digit3) || keys.just_pressed(KeyCode::Numpad3) {
        chosen = Some(3);
    }

    let cost = progress.next_level_cost();

    if let Some(which) = chosen {
        if progress.souls >= cost {
            progress.souls -= cost;
            progress.level += 1;
            let stat_name = match which {
                1 => {
                    progress.vitality += 1;
                    "VITALITY"
                }
                2 => {
                    progress.endurance += 1;
                    "ENDURANCE"
                }
                _ => {
                    progress.strength += 1;
                    "STRENGTH"
                }
            };

            if let Ok((mut health, mut stamina, mut stats)) = player_q.single_mut() {
                match which {
                    1 => {
                        let new_max = progress.max_hp();
                        let delta = (new_max - health.max).max(0.0);
                        health.max = new_max;
                        health.current = (health.current + delta).min(new_max);
                        health.display_delayed =
                            health.display_delayed.max(health.current).min(new_max);
                    }
                    2 => {
                        let new_max = progress.max_stamina();
                        let delta = (new_max - stamina.max).max(0.0);
                        stamina.max = new_max;
                        stamina.current = (stamina.current + delta).min(new_max);
                    }
                    _ => {}
                }
                stats.base_damage = progress.base_attack();
            }

            feedback.text = format!("{} RAISED  -  SOUL ABSORBED", stat_name);
            feedback.timer = 1.5;
            feedback.success = true;
            sfx_writer.write(PlaySfxMessage::new(SfxKind::SoulAbsorb));
        } else {
            feedback.text = "INSUFFICIENT SOULS".to_string();
            feedback.timer = 1.2;
            feedback.success = false;
        }
    }

    if feedback.timer > 0.0 {
        feedback.timer = (feedback.timer - time.delta_secs()).max(0.0);
        if feedback.timer <= 0.0 {
            feedback.text.clear();
        }
    }

    let cost = progress.next_level_cost();
    let can_afford = progress.souls >= cost;
    let feedback_alpha = (feedback.timer / 0.35).clamp(0.0, 1.0);

    for (role, mut text, mut color) in &mut text_q {
        match *role {
            BonfireTextRole::Souls => {
                text.0 = format_souls(progress.souls);
                *color = TextColor(if progress.souls > 0 {
                    COL_GOLD_BRIGHT
                } else {
                    COL_ASH
                });
            }
            BonfireTextRole::Level => {
                text.0 = progress.level.to_string();
                *color = TextColor(COL_PARCHMENT);
            }
            BonfireTextRole::Cost => {
                text.0 = format_souls(cost);
                *color = TextColor(if can_afford {
                    COL_AMBER
                } else {
                    COL_CRIMSON_SOFT
                });
            }
            BonfireTextRole::Vitality => {
                text.0 = progress.vitality.to_string();
                *color = TextColor(if can_afford { COL_GOLD_BRIGHT } else { COL_ASH });
            }
            BonfireTextRole::Endurance => {
                text.0 = progress.endurance.to_string();
                *color = TextColor(if can_afford { COL_GOLD_BRIGHT } else { COL_ASH });
            }
            BonfireTextRole::Strength => {
                text.0 = progress.strength.to_string();
                *color = TextColor(if can_afford { COL_GOLD_BRIGHT } else { COL_ASH });
            }
            BonfireTextRole::Feedback => {
                text.0 = feedback.text.clone();
                *color = TextColor(if feedback.success {
                    COL_GOLD_BRIGHT.with_alpha(feedback_alpha)
                } else {
                    COL_CRIMSON_SOFT.with_alpha(feedback_alpha)
                });
            }
        }
    }

    for (_role, mut bg, mut border) in &mut row_q {
        if can_afford {
            *bg = BackgroundColor(Color::srgba_u8(24, 21, 30, 228));
            *border = BorderColor::all(COL_BRONZE);
        } else {
            *bg = BackgroundColor(Color::srgba_u8(14, 12, 18, 184));
            *border = BorderColor::all(COL_BRONZE.with_alpha(0.24));
        }
    }
}

// ---------------------------------------------------------------------------
// 4. Death Overlay
// ---------------------------------------------------------------------------

fn spawn_death_overlay_system(mut commands: Commands, mut clock: ResMut<DeathOverlayClock>) {
    clock.elapsed = 0.0;

    commands
        .spawn((
            DespawnOnExit(GameState::Dead),
            GlobalZIndex(120),
            Node {
                position_type: PositionType::Absolute,
                left: Val::Px(0.0),
                top: Val::Px(0.0),
                width: Val::Percent(100.0),
                height: Val::Percent(100.0),
                flex_direction: FlexDirection::Column,
                align_items: AlignItems::Center,
                justify_content: JustifyContent::Center,
                row_gap: Val::Px(24.0),
                ..default()
            },
        ))
        .with_children(|root| {
            root.spawn((
                DeathNodeRole::Backdrop,
                absolute_fill(),
                BackgroundColor(Color::srgba_u8(4, 2, 5, 0)),
            ));

            // Full-width dark crimson "YOU DIED" band.
            root.spawn((
                DeathNodeRole::Band,
                Node {
                    width: Val::Percent(100.0),
                    padding: UiRect::axes(Val::Px(24.0), Val::Px(26.0)),
                    border: UiRect::axes(Val::Px(0.0), Val::Px(1.0)),
                    flex_direction: FlexDirection::Column,
                    align_items: AlignItems::Center,
                    justify_content: JustifyContent::Center,
                    ..default()
                },
                BackgroundColor(Color::srgba_u8(6, 4, 8, 0)),
                BorderColor::all(Color::srgba_u8(126, 26, 32, 0)),
            ))
            .with_children(|band| {
                band.spawn((
                    DeathTextRole::Title,
                    Text::new("YOU DIED"),
                    ui_font(76.0),
                    TextColor(COL_CRIMSON.with_alpha(0.0)),
                    LetterSpacing::Px(11.0),
                    TextLayout::no_wrap().with_justify(Justify::Center),
                    TextShadow {
                        offset: Vec2::new(0.0, 5.0),
                        color: Color::srgba(0.0, 0.0, 0.0, 0.0),
                    },
                ));
            });

            root.spawn((
                DeathTextRole::LostSouls,
                Text::new("Lost Souls left at Bloodstain"),
                ui_font(18.0),
                TextColor(COL_PARCHMENT.with_alpha(0.0)),
                LetterSpacing::Px(2.4),
                TextLayout::no_wrap().with_justify(Justify::Center),
                TextShadow {
                    offset: Vec2::new(0.0, 2.0),
                    color: Color::srgba(0.0, 0.0, 0.0, 0.0),
                },
            ));

            root.spawn((
                DeathNodeRole::PromptRoot,
                Node {
                    display: Display::None,
                    padding: UiRect::axes(Val::Px(18.0), Val::Px(8.0)),
                    border: UiRect::all(Val::Px(1.0)),
                    border_radius: BorderRadius::px(2.0, 2.0, 2.0, 2.0),
                    ..default()
                },
                BackgroundColor(COL_OBSIDIAN),
                BorderColor::all(COL_BRONZE_SOFT),
            ))
            .with_children(|pill| {
                pill.spawn((
                    DeathTextRole::Prompt,
                    Text::new("PRESS [ENTER] OR [SPACE] TO RISE AT BONFIRE"),
                    ui_font(15.0),
                    TextColor(COL_GOLD.with_alpha(0.0)),
                    LetterSpacing::Px(2.0),
                    TextLayout::no_wrap().with_justify(Justify::Center),
                ));
            });
        });
}

#[allow(clippy::too_many_arguments)]
fn update_dead_overlay_system(
    time: Res<Time>,
    mut clock: ResMut<DeathOverlayClock>,
    progress: Res<PlayerProgress>,
    keys: Res<ButtonInput<KeyCode>>,
    mut next_state: ResMut<NextState<GameState>>,
    mut rest_writer: MessageWriter<BonfireRestMessage>,
    mut player_q: Query<(&mut PlayerAction, &mut Health), With<Player>>,
    mut node_q: Query<(
        &DeathNodeRole,
        &mut Node,
        &mut BackgroundColor,
        &mut BorderColor,
    )>,
    mut text_q: Query<(&DeathTextRole, &mut Text, &mut TextColor, Option<&mut TextShadow>)>,
) {
    let dt = time.delta_secs().min(0.1);
    clock.elapsed += dt;
    let t = clock.elapsed;

    let fade = smoothstep((t / 0.9).clamp(0.0, 1.0));
    let prompt_visible = t >= 1.6;
    let prompt_fade = smoothstep(((t - 1.6) / 0.4).clamp(0.0, 1.0));
    let pulse = 0.72 + 0.28 * (0.5 + 0.5 * (t * 4.2).sin());

    for (role, mut node, mut bg, mut border) in &mut node_q {
        match *role {
            DeathNodeRole::Backdrop => {
                *bg = BackgroundColor(Color::srgba_u8(4, 2, 5, (204.0 * fade) as u8));
            }
            DeathNodeRole::Band => {
                *bg = BackgroundColor(Color::srgba_u8(7, 4, 9, (224.0 * fade) as u8));
                *border = BorderColor::all(Color::srgba_u8(134, 28, 34, (200.0 * fade) as u8));
            }
            DeathNodeRole::PromptRoot => {
                node.display = if prompt_visible {
                    Display::Flex
                } else {
                    Display::None
                };
            }
        }
    }

    let lost_souls_text = match progress.bloodstain {
        Some(bs) if bs.souls > 0 => {
            format!(
                "Lost Souls left at Bloodstain  -  {} SOULS",
                format_souls(bs.souls)
            )
        }
        _ => "Lost Souls left at Bloodstain".to_string(),
    };

    for (role, mut text, mut color, shadow_opt) in &mut text_q {
        match *role {
            DeathTextRole::Title => {
                *color = TextColor(Color::srgb_u8(188, 36, 42).with_alpha(fade));
                if let Some(mut shadow) = shadow_opt {
                    shadow.color = Color::srgba(0.0, 0.0, 0.0, 0.78 * fade);
                }
            }
            DeathTextRole::LostSouls => {
                text.0 = lost_souls_text.clone();
                *color = TextColor(COL_PARCHMENT.with_alpha(fade * 0.92));
                if let Some(mut shadow) = shadow_opt {
                    shadow.color = Color::srgba(0.0, 0.0, 0.0, 0.78 * fade);
                }
            }
            DeathTextRole::Prompt => {
                *color = TextColor(COL_GOLD_BRIGHT.with_alpha(prompt_fade * pulse));
            }
        }
    }

    if t >= 1.6
        && (keys.just_pressed(KeyCode::Enter)
            || keys.just_pressed(KeyCode::NumpadEnter)
            || keys.just_pressed(KeyCode::Space))
    {
        // Reset player action/HP immediately so FixedUpdate on the first Playing frame
        // never sees stale PlayerAction::Dead before handle_bonfire_rest_system runs!
        if let Ok((mut action, mut hp)) = player_q.single_mut() {
            *action = PlayerAction::Idle;
            hp.current = progress.max_hp();
            hp.display_delayed = hp.current;
        }
        rest_writer.write(BonfireRestMessage {
            bonfire_id: progress.active_bonfire_id,
            bonfire_pos: progress.active_bonfire_pos,
            newly_lit: false,
        });
        next_state.set(GameState::Playing);
    }
}

// ---------------------------------------------------------------------------
// 5. Victory Screen
// ---------------------------------------------------------------------------

fn spawn_victory_screen_system(
    mut commands: Commands,
    assets: Option<Res<GameAssets>>,
    progress: Res<PlayerProgress>,
) {
    let backdrop = assets.as_deref().map(|a| a.victory_backdrop.clone());

    let stats: [(&'static str, String); 6] = [
        ("PLAY TIME", format_run_time(progress.run_time_secs)),
        ("DEATHS", progress.deaths.to_string()),
        ("SUCCESSFUL PARRIES", progress.parries.to_string()),
        ("ENEMIES SLAIN", progress.enemies_slain.to_string()),
        ("FINAL SOUL LEVEL", progress.level.to_string()),
        (
            "TOTAL SOULS EARNED",
            format_souls(progress.total_souls_earned),
        ),
    ];

    commands
        .spawn((
            DespawnOnExit(GameState::Victory),
            GlobalZIndex(120),
            Node {
                position_type: PositionType::Absolute,
                left: Val::Px(0.0),
                top: Val::Px(0.0),
                width: Val::Percent(100.0),
                height: Val::Percent(100.0),
                flex_direction: FlexDirection::Column,
                align_items: AlignItems::Center,
                justify_content: JustifyContent::Center,
                row_gap: Val::Px(12.0),
                ..default()
            },
            BackgroundColor(COL_OBSIDIAN_DEEP),
        ))
        .with_children(|root| {
            spawn_backdrop_image(root, backdrop.as_ref(), Color::srgba_u8(255, 242, 216, 255));
            root.spawn((
                absolute_fill(),
                BackgroundColor(Color::srgba_u8(6, 4, 10, 150)),
            ));

            // Warm golden glow strips grounded at the bottom.
            for (height, alpha) in [(200.0_f32, 48_u8), (120.0, 34), (58.0, 22)] {
                root.spawn((
                    Node {
                        position_type: PositionType::Absolute,
                        left: Val::Px(0.0),
                        right: Val::Px(0.0),
                        bottom: Val::Px(0.0),
                        height: Val::Px(height),
                        ..default()
                    },
                    BackgroundColor(Color::srgba_u8(180, 122, 42, alpha)),
                ));
            }

            root.spawn((Node {
                flex_direction: FlexDirection::Column,
                align_items: AlignItems::Center,
                row_gap: Val::Px(12.0),
                padding: UiRect::axes(Val::Px(30.0), Val::Px(0.0)),
                ..default()
            },))
                .with_children(|content| {
                    content.spawn((
                        Text::new("THE GREAT BRAZIER IS KINDLED"),
                        ui_font(18.0),
                        TextColor(COL_AMBER),
                        LetterSpacing::Px(4.4),
                        TextLayout::no_wrap().with_justify(Justify::Center),
                        text_shadow(2.0),
                    ));

                    content.spawn((
                        Text::new("HEIR OF CINDERS SLAIN"),
                        ui_font(52.0),
                        TextColor(COL_GOLD_BRIGHT),
                        LetterSpacing::Px(7.0),
                        TextLayout::no_wrap().with_justify(Justify::Center),
                        text_shadow(4.0),
                    ));

                    content
                        .spawn((Node {
                            flex_direction: FlexDirection::Row,
                            align_items: AlignItems::Center,
                            column_gap: Val::Px(12.0),
                            ..default()
                        },))
                        .with_children(|row| {
                            row.spawn((
                                Node {
                                    width: Val::Px(128.0),
                                    height: Val::Px(1.0),
                                    ..default()
                                },
                                BackgroundColor(COL_BRONZE_SOFT),
                            ));
                            row.spawn((
                                Node {
                                    width: Val::Px(7.0),
                                    height: Val::Px(7.0),
                                    border: UiRect::all(Val::Px(1.0)),
                                    ..default()
                                },
                                BorderColor::all(COL_BRONZE),
                                BackgroundColor(Color::srgba_u8(18, 14, 20, 220)),
                            ));
                            row.spawn((
                                Node {
                                    width: Val::Px(128.0),
                                    height: Val::Px(1.0),
                                    ..default()
                                },
                                BackgroundColor(COL_BRONZE_SOFT),
                            ));
                        });

                    // Playthrough statistics panel.
                    content
                        .spawn((
                            Node {
                                width: Val::Px(580.0),
                                max_width: Val::Percent(90.0),
                                flex_direction: FlexDirection::Column,
                                row_gap: Val::Px(9.0),
                                padding: UiRect::axes(Val::Px(28.0), Val::Px(20.0)),
                                border: UiRect::all(Val::Px(1.0)),
                                border_radius: BorderRadius::px(3.0, 3.0, 3.0, 3.0),
                                ..default()
                            },
                            BackgroundColor(COL_OBSIDIAN),
                            BorderColor::all(COL_BRONZE),
                            BoxShadow::new(
                                Color::srgba_u8(0, 0, 0, 170),
                                Val::Px(0.0),
                                Val::Px(10.0),
                                Val::Px(0.0),
                                Val::Px(28.0),
                            ),
                        ))
                        .with_children(|panel| {
                            for (label, value) in stats {
                                panel
                                    .spawn((Node {
                                        width: Val::Percent(100.0),
                                        flex_direction: FlexDirection::Row,
                                        align_items: AlignItems::Center,
                                        justify_content: JustifyContent::SpaceBetween,
                                        column_gap: Val::Px(20.0),
                                        ..default()
                                    },))
                                    .with_children(|row| {
                                        row.spawn((
                                            Text::new(label),
                                            ui_font(13.0),
                                            TextColor(COL_ASH),
                                            LetterSpacing::Px(2.0),
                                            TextLayout::no_wrap(),
                                        ));
                                        row.spawn((
                                            Text::new(value),
                                            ui_font(17.5),
                                            TextColor(COL_PARCHMENT),
                                            LetterSpacing::Px(1.0),
                                            TextLayout::no_wrap().with_justify(Justify::Right),
                                        ));
                                    });
                            }
                        });

                    content.spawn((Node {
                        height: Val::Px(8.0),
                        ..default()
                    },));

                    content.spawn((
                        VictoryPromptText,
                        Text::new("PRESS [ENTER] TO PLAY AGAIN"),
                        ui_font(18.0),
                        TextColor(COL_GOLD_BRIGHT),
                        LetterSpacing::Px(3.0),
                        TextLayout::no_wrap().with_justify(Justify::Center),
                        text_shadow(2.0),
                    ));
                });

            root.spawn((Node {
                position_type: PositionType::Absolute,
                left: Val::Px(0.0),
                right: Val::Px(0.0),
                bottom: Val::Px(22.0),
                justify_content: JustifyContent::Center,
                ..default()
            },))
                .with_children(|footer| {
                    footer.spawn((
                        Text::new("THE CINDERS SETTLE. THE CATHEDRAL SLEEPS."),
                        ui_font(11.0),
                        TextColor(COL_ASH.with_alpha(0.55)),
                        LetterSpacing::Px(3.0),
                        TextLayout::no_wrap().with_justify(Justify::Center),
                    ));
                });
        });
}

#[allow(clippy::too_many_arguments)]
fn victory_screen_system(
    time: Res<Time>,
    keys: Res<ButtonInput<KeyCode>>,
    mut progress: ResMut<PlayerProgress>,
    mut next_state: ResMut<NextState<GameState>>,
    mut banner: ResMut<BannerOverlay>,
    mut prompt: ResMut<InteractionPrompt>,
    mut active_boss: ResMut<ActiveBossHud>,
    mut prompt_q: Query<&mut TextColor, With<VictoryPromptText>>,
) {
    let t = time.elapsed_secs();
    let alpha = 0.64 + 0.36 * (0.5 + 0.5 * (t * 3.2).sin());
    if let Ok(mut color) = prompt_q.single_mut() {
        *color = TextColor(COL_GOLD_BRIGHT.with_alpha(alpha));
    }

    if keys.just_pressed(KeyCode::Enter) || keys.just_pressed(KeyCode::NumpadEnter) {
        *progress = PlayerProgress::default();
        banner.text.clear();
        banner.subtitle = None;
        banner.elapsed = 0.0;
        banner.duration = 0.0;
        prompt.label = None;
        prompt.lore_title = None;
        prompt.lore_text = None;
        prompt.lore_timer = 0.0;
        active_boss.boss = None;
        active_boss.entity = None;
        active_boss.name.clear();
        active_boss.hp = 0.0;
        active_boss.max_hp = 0.0;
        active_boss.delayed_hp = 0.0;
        active_boss.phase = 0;
        next_state.set(GameState::Title);
    }
}
