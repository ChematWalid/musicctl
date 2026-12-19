//! One module per screen. Each keeps its own state and gets [`Shared`](crate::shared::Shared).

pub mod activity;
pub mod browse;
pub mod discover;
pub mod playing;
pub mod playlists;
pub mod query;
pub mod services;
pub mod settings;
pub mod smart;
pub mod stats;
pub mod upkeep;
