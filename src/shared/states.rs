//! Game states, world zones, and boss identifiers.

use bevy::prelude::*;

#[derive(States, Debug, Clone, Copy, PartialEq, Eq, Hash, Default)]
pub enum GameState {
    #[default]
    Title,
    Playing,
    BonfireMenu,
    Dead,
    Victory,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash, Default)]
pub enum ZoneId {
    #[default]
    AshenCourtyard,
    SunkenCloister,
    BridgeOfCinders,
    HighBelfry,
}

impl ZoneId {
    pub fn display_name(self) -> &'static str {
        match self {
            ZoneId::AshenCourtyard => "ASHEN COURTYARD",
            ZoneId::SunkenCloister => "THE SUNKEN CLOISTER",
            ZoneId::BridgeOfCinders => "BRIDGE OF CINDERS",
            ZoneId::HighBelfry => "HIGH BELFRY SANCTUM",
        }
    }
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash)]
pub enum ActiveBoss {
    BellKeeper,
    Vaelor,
}

impl ActiveBoss {
    pub fn display_name(self) -> &'static str {
        match self {
            ActiveBoss::BellKeeper => "THE BELL-KEEPER KNIGHT",
            ActiveBoss::Vaelor => "VAELOR, THE CINDER ABBOT",
        }
    }

    pub fn victory_banner(self) -> &'static str {
        match self {
            ActiveBoss::BellKeeper => "SENTINEL FELLED",
            ActiveBoss::Vaelor => "HEIR OF CINDERS SLAIN",
        }
    }
}
