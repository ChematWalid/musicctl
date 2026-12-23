//! Where songs can be put, and the formats of files.

use cpui::IconName;

use super::Menu;
use crate::state::library::Playlist;
use crate::state::playlists::{FORMATS, Target};

/// From this many playlists on there is a field to find one.
const SEARCH_FROM: usize = 12;

/// A new playlist, or one of those that are filled by hand.
pub fn target_menu(playlists: &[Playlist]) -> Menu<Target> {
    let mut menu = Menu::default();
    menu.item("New playlist…", Target::New).icon(IconName::Plus);
    menu.line();
    for playlist in playlists.iter().filter(|playlist| playlist.refusal().is_none()) {
        menu.item(&playlist.name, Target::Existing(playlist.name.clone()));
    }
    menu.searchable = playlists.len() >= SEARCH_FROM;
    menu
}

pub fn format_menu() -> Menu<&'static str> {
    let mut menu = Menu::default();
    for (format, text) in FORMATS {
        menu.item(text, format);
    }
    menu
}
