//! The menus about playlists.

use cpui::{IconName, Ui};

use super::song::queue_items;
use super::{Menu, menu_button};
use crate::nav::Command;
use crate::state::asked::{CoverAction, LibraryAction, PlaylistAction, SongAction};
use crate::state::library::{Kind, Playlist, Source};
use crate::state::playlist_order::PlaylistKey;
use crate::state::sorting::{Key, Order};

/// The menu for the playlists as a whole, which the page of all shows in this `order`.
pub fn library_menu(order: Order<PlaylistKey>) -> Menu<LibraryAction> {
    let mut menu = Menu::default();
    menu.item("New playlist…", LibraryAction::New).icon(IconName::Plus);
    menu.item("New smart playlist…", LibraryAction::NewSmart).icon(IconName::Star);
    menu.item("Import files…", LibraryAction::Import).icon(IconName::Download);
    menu.item("Export all…", LibraryAction::ExportAll).icon(IconName::Upload);
    menu.line();
    menu.more("Sort by", orders(order).map(&LibraryAction::Sort));
    menu
}

/// What playlists can be sorted by, and both directions of the one that is chosen.
fn orders(now: Order<PlaylistKey>) -> Menu<Order<PlaylistKey>> {
    let mut menu = Menu::default();
    for key in PlaylistKey::all() {
        menu.item(key.name(), Order { key, reversed: false }).checked(key == now.key);
    }
    menu.line();
    for (name, reversed) in now.key.directions().into_iter().flatten().zip([false, true]) {
        menu.item(name, Order { reversed, ..now }).checked(reversed == now.reversed);
    }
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
    /// It has a picture that the user chose.
    pub own_cover: bool,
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
            own_cover: playlist.cover.is_some(),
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
        let mut elsewhere = Menu::default();
        elsewhere.item("Push to YouTube Music…", PlaylistAction::Push);
        elsewhere.item("Export…", PlaylistAction::Export);
        menu.more("Push or export", elsewhere).icon(IconName::Upload);
        menu.line();
        if self.smart {
            menu.item("Delete rule…", PlaylistAction::DeleteRule).danger().when(!self.locked);
        }
        let delete = menu.item("Delete", PlaylistAction::Delete).icon(IconName::Trash);
        delete.danger().when(!self.locked);
        menu
    }

    /// The key for a new name is told only for the playlist that is open.
    fn changes(&self, menu: &mut Menu<PlaylistAction>) {
        let ready = !self.locked;
        if self.smart {
            menu.item("Update now", PlaylistAction::Refill).icon(IconName::Refresh).when(ready);
            menu.item("Edit rule…", PlaylistAction::EditRule).icon(IconName::Star);
        }
        if self.daily {
            menu.item("Save this day…", PlaylistAction::Keep).icon(IconName::Check).when(ready);
        }
        let pin = if self.pinned { "Unpin" } else { "Pin to the top" };
        menu.item(pin, PlaylistAction::Pin(!self.pinned)).icon(IconName::Pin).when(ready);
        let by_hand = !self.smart && !self.daily;
        if self.sorted && by_hand {
            menu.item("Save this order", PlaylistAction::SaveOrder).icon(IconName::Check).when(ready);
        }
        let rename = menu.item("Rename…", PlaylistAction::Rename).icon(IconName::Edit).when(ready);
        if self.page.is_none() {
            rename.key(Command::Rename);
        }
        menu.more("Cover", self.covers().map(&PlaylistAction::Cover)).icon(IconName::Image);
        if by_hand {
            menu.item("Shuffle the order", PlaylistAction::ShuffleOrder).icon(IconName::Shuffle).when(ready);
        }
        for (text, icon, chosen) in [
            ("Add other playlists…", IconName::GitMerge, PlaylistAction::Merge),
            ("New playlist from this…", IconName::Scissors, PlaylistAction::Slice),
            ("Remove duplicates", IconName::Copy, PlaylistAction::RemoveDuplicates),
            ("Undo last change", IconName::Undo, PlaylistAction::Undo),
            ("Earlier versions…", IconName::History, PlaylistAction::Versions),
        ] {
            menu.item(text, chosen).icon(icon).when(ready);
        }
    }

    fn covers(&self) -> Menu<CoverAction> {
        let mut menu = Menu::default();
        menu.item("Choose a picture…", CoverAction::Choose).when(!self.locked);
        let clear = menu.item("Use the covers of the songs…", CoverAction::Clear);
        clear.when(self.own_cover && !self.locked);
        menu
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
        assert!(outline.ends_with("-, Delete"), "{outline}");
        assert_eq!(outline.matches(", -,").count(), 3, "four groups");
    }

    #[test]
    fn a_smart_playlist_has_what_its_rule_can_do() {
        let list = Playlist { name: "Best".into(), rule: Some("Best".into()), ..Playlist::default() };
        let outline = PlaylistMenu::of(&list, false).menu().outline();
        for item in ["Update now, Edit rule…", "Delete rule…, Delete"] {
            assert!(outline.contains(item), "{item} in {outline}");
        }
    }

    #[test]
    fn the_order_changes_only_where_tarab_does_not_give_it() {
        let own = Playlist { name: "Gym".into(), ..Playlist::default() };
        let smart = Playlist { rule: Some("Gym".into()), kind: Kind::Smart, ..own.clone() };
        let daily = Playlist { kind: Kind::Daily, ..own.clone() };
        for (list, by_hand) in [(own, true), (smart, false), (daily, false)] {
            let menu = PlaylistMenu { sorted: true, ..PlaylistMenu::of(&list, false) }.menu().outline();
            for item in ["Save this order", "Shuffle the order"] {
                assert_eq!(menu.contains(item), by_hand, "{item} in {menu}");
            }
        }
    }

    #[test]
    fn only_a_picture_that_was_chosen_can_be_given_up() {
        let list = Playlist { name: "Gym".into(), ..Playlist::default() };
        let outline = PlaylistMenu::of(&list, false).menu().outline();
        assert!(outline.contains("(Use the covers of the songs…)"), "{outline}");
        let list = Playlist { cover: Some("car.jpg".into()), ..list };
        let outline = PlaylistMenu::of(&list, false).menu().outline();
        assert!(!outline.contains("(Use the covers"), "{outline}");
    }

    #[test]
    fn what_does_not_apply_now_keeps_its_place() {
        let list = Playlist { name: "Gym".into(), ..Playlist::default() };
        let outline = PlaylistMenu::of(&list, true).menu().outline();
        for item in ["(Play)", "(Add to the queue)", "(Rename…)", "(Delete)"] {
            assert!(outline.contains(item), "{item} in {outline}");
        }
    }
}
