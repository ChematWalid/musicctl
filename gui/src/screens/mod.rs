//! One module per screen. Each keeps what is typed and read there, arranges
//! [components](crate::components) and turns what they return into actions on the
//! [state](crate::state).

pub mod activity;
pub mod all_playlists;
pub mod collections;
pub mod discover;
pub mod home;
pub mod playing;
pub mod playlists;
pub mod previews;
pub mod programs;
pub mod query;
pub mod refused;
pub mod services;
pub mod settings;
pub mod setup;
pub mod smart;
pub mod stats;
pub mod tracks;
pub mod upkeep;
