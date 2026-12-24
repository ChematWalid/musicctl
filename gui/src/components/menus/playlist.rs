//! The menus about playlists.

use cpui::{IconName, Ui};

use super::song::queue_items;
use super::{Menu, menu_button};
use crate::nav::Command;
use crate::state::asked::{LibraryAction, PlaylistAction, SongAction};
use crate::state::library::{Kind, Playlist, Source};

/// The menu for the playlists as a whole.
pub fn library_menu() -> Menu<LibraryAction> {
    let mut menu = Menu::default();
    menu.item("New playlist…", LibraryAction::New).icon(IconName::Plus);
    menu.item("New smart playlist…", LibraryAction::NewSmart).icon(IconName::Star);
    menu.item("Import files…", LibraryAction::Import).icon(IconName::Download);
    menu.item("Export all…", LibraryAction::ExportAll).icon(IconName::Upload);
    menu
}

/// What decides about the menu of a playlist.
#[derive(Clone)]
pub struct PlaylistMenu {
    /// Its page, unless that is what the window shows.
    pub page: Option<Source>,
    /// A playlist is being changed.
    pub locked: bool,
    /// It is shown in another order than its own.
    pub sorted: bool,
    /// A rule fills it.
    pub smart: bool,
    /// It is the one of a day, which the next one replaces.
    pub daily: bool,
    /// It is at the top.
    pub pinned: bool,
    pub empty: bool,
}

impl PlaylistMenu {
    /// Where `playlist` is one of several.
    pub fn of(playlist: &Playlist, locked: bool) -> PlaylistMenu {
        PlaylistMenu {
            page: Some(Source::Playlist(playlist.name.clone())),
            locked,
            sorted: false,
            smart: playlist.rule.is_some(),
            daily: playlist.kind == Kind::Daily,
            pinned: playlist.favourite,
            empty: playlist.tracks == 0,
        }
    }

    /// The "More" button.
    pub fn button(&self, ui: &mut Ui<'_>) -> Option<PlaylistAction> {
        let more = ui.button("More").icon(IconName::More).outline().response();
        menu_button(ui, &more, || self.menu()).event
    }

    pub fn menu(&self) -> Menu<PlaylistAction> {
        let mut songs = Menu::default();
        songs.item("Play", SongAction::Play).icon(IconName::Play).when(!self.empty);
        songs.item("Shuffle", SongAction::Shuffle).icon(IconName::Shuffle).when(!self.empty);
        queue_items(&mut songs, !self.empty);
        songs.line();
        if let Some(page) = &self.page {
            songs.item("Open", SongAction::Open(page.clone())).icon(IconName::Music);
        }
        let mut menu = songs.map(&PlaylistAction::Songs);
        self.changes(&mut menu);
        menu.line();
        menu.item("Recommendations from this", PlaylistAction::Recommend).icon(IconName::Sparkle);
        menu.item("Push to YouTube Music…", PlaylistAction::Push).icon(IconName::Upload);
        menu.item("Export…", PlaylistAction::Export).icon(IconName::Upload);
        menu.line();
        let delete = menu.item("Delete…", PlaylistAction::Delete).icon(IconName::Trash);
        delete.danger().when(!self.locked);
        menu
    }

    /// The key for a new name is told only for the playlist that is open.
    fn changes(&self, menu: &mut Menu<PlaylistAction>) {
        let ready = !self.locked;
        if self.smart {
            menu.item("Edit rule…", PlaylistAction::EditRule).icon(IconName::Star);
        }
        if self.daily {
            menu.item("Save this day…", PlaylistAction::Keep).icon(IconName::Check).when(ready);
        }
        let pin = if self.pinned { "Unpin" } else { "Pin to the top" };
        menu.item(pin, PlaylistAction::Pin(!self.pinned)).icon(IconName::Pin).when(ready);
        if self.sorted {
            menu.item("Save this order", PlaylistAction::SaveOrder).icon(IconName::Check).when(ready);
        }
        for (text, icon, chosen) in [
            ("Rename…", IconName::Edit, PlaylistAction::Rename),
            ("Shuffle the order", IconName::Shuffle, PlaylistAction::ShuffleOrder),
            ("Add other playlists…", IconName::GitMerge, PlaylistAction::Merge),
            ("New playlist from this…", IconName::Scissors, PlaylistAction::Slice),
            ("Remove duplicates", IconName::Copy, PlaylistAction::RemoveDuplicates),
            ("Undo last change", IconName::Undo, PlaylistAction::Undo),
            ("Earlier versions…", IconName::History, PlaylistAction::Versions),
        ] {
            let key = (chosen == PlaylistAction::Rename && self.page.is_none()).then_some(Command::Rename);
            let item = menu.item(text, chosen).icon(icon).when(ready);
            if let Some(key) = key {
                item.key(key);
            }
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn a_playlist_plays_first_and_goes_last() {
        let list = Playlist { name: "Gym".into(), tracks: 3, ..Playlist::default() };
        let outline = PlaylistMenu::of(&list, false).menu().outline();
        let begin = "Play, Shuffle, Play next, Add to the queue, -, Open, Pin to the top, Rename…";
        assert!(outline.starts_with(begin), "{outline}");
        assert!(outline.contains("Earlier versions…"), "{outline}");
        assert!(outline.ends_with("-, Delete…"), "{outline}");
        assert_eq!(outline.matches(", -,").count(), 3, "four groups");
    }

    #[test]
    fn what_does_not_apply_now_keeps_its_place() {
        let list = Playlist { name: "Gym".into(), ..Playlist::default() };
        let outline = PlaylistMenu::of(&list, true).menu().outline();
        for item in ["(Play)", "(Add to the queue)", "(Rename…)", "(Delete…)"] {
            assert!(outline.contains(item), "{item} in {outline}");
        }
    }
}
