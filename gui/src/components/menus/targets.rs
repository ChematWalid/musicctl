//! Where songs can be put, and the formats of files.

use cpui::IconName;

use super::Menu;
use crate::state::library::Playlist;
use crate::state::playlists::Target;

/// From this many playlists on there is a field to find one.
const SEARCH_FROM: usize = 12;

/// A new playlist, or one of those that are filled by hand.
pub fn target_menu<'a>(playlists: impl IntoIterator<Item = &'a Playlist>) -> Menu<Target> {
    let mut menu = Menu::default();
    menu.item("New playlist…", Target::New).icon(IconName::Plus);
    menu.line();
    let mut count = 0;
    for playlist in playlists {
        count += 1;
        if playlist.refusal().is_none() {
            menu.item(&playlist.name, Target::Existing(playlist.name.clone()));
        }
    }
    menu.searchable = count >= SEARCH_FROM;
    menu
}
