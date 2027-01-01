//! What can be done with several playlists at once.

use std::collections::BTreeSet;

use cpui::IconName;

use super::Menu;
use super::song::add_menu;
use crate::state::asked::{PlaylistsAction, SongAction};
use crate::state::library::Playlist;
use crate::state::selection::Selection;
use crate::text::count_playlists;

const QUEUE: PlaylistsAction = PlaylistsAction::Songs(SongAction::Queue);

/// What decides about it.
pub struct PlaylistsMenu<'a> {
    /// All in the list, and which of them it is about.
    all: &'a [&'a Playlist],
    selection: &'a Selection,
    /// All that there are: what their songs can be added to.
    known: &'a [Playlist],
    /// A playlist is being changed.
    pub locked: bool,
}

impl<'a> PlaylistsMenu<'a> {
    pub fn of(
        (all, selection): (&'a [&'a Playlist], &'a Selection),
        known: &'a [Playlist],
        locked: bool,
    ) -> PlaylistsMenu<'a> {
        PlaylistsMenu { all, selection, known, locked }
    }

    fn chosen(&self) -> impl Iterator<Item = &'a Playlist> {
        self.selection.iter().filter_map(|&row| self.all.get(row).copied())
    }

    /// "3 playlists"
    pub fn what(&self) -> String {
        count_playlists(self.selection.len())
    }

    pub fn can_play(&self) -> bool {
        self.chosen().any(|playlist| playlist.tracks > 0)
    }

    pub fn menu(&self) -> Menu<PlaylistsAction> {
        let mut menu = Menu::default();
        let play = menu.item(format!("Play {}", self.what()), PlaylistsAction::Songs(SongAction::Play));
        play.icon(IconName::Play).when(self.can_play());
        menu.item("Add to the queue", QUEUE).when(self.can_play());
        menu.line();
        menu.more("Add to", self.targets()).icon(IconName::Plus).when(!self.locked && self.can_play());
        self.keep(&mut menu);
        menu.line();
        menu.item("Delete", PlaylistsAction::Delete).icon(IconName::Trash).danger().when(!self.locked);
        menu
    }

    /// What has no button of its own in the bar.
    pub fn more(&self) -> Menu<PlaylistsAction> {
        let mut menu = Menu::default();
        let queue = menu.item("Add to the queue", QUEUE);
        queue.icon(IconName::ListOrdered).when(self.can_play());
        self.keep(&mut menu);
        menu
    }

    /// The playlists that their songs can go to: none of themselves.
    pub fn targets(&self) -> Menu<PlaylistsAction> {
        let own: BTreeSet<_> = self.chosen().map(|playlist| &playlist.name).collect();
        let others = self.known.iter().filter(|playlist| !own.contains(&playlist.name));
        add_menu(others).map(&PlaylistsAction::Songs)
    }

    fn keep(&self, menu: &mut Menu<PlaylistsAction>) {
        let pinned = self.chosen().all(|playlist| playlist.favourite);
        let pin = if pinned { "Unpin" } else { "Pin to the top" };
        menu.item(pin, PlaylistsAction::Pin(!pinned)).icon(IconName::Pin).when(!self.locked);
        menu.item("Push to YouTube Music…", PlaylistsAction::Push).icon(IconName::Upload);
        menu.item("Export…", PlaylistsAction::Export).icon(IconName::Upload);
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn several_have_what_fits_all_of_them() {
        let list = |name: &str, favourite| Playlist {
            name: name.into(),
            favourite,
            tracks: 1,
            ..Playlist::default()
        };
        let known = [list("A", true), list("B", true), list("C", false), list("Hidden", false)];
        let all: Vec<_> = known.iter().take(3).collect();
        let menu = |rows: [usize; 2]| PlaylistsMenu::of((&all, &rows.into()), &known, false).menu().outline();
        assert_eq!(
            menu([0, 1]),
            "Play 2 playlists, Add to the queue, -, Add to > [New playlist…, Choose the place…, -, C, Hidden], Unpin, \
             Push to YouTube Music…, Export…, -, Delete"
        );
        assert!(menu([1, 2]).contains("Pin to the top"));
    }
}
