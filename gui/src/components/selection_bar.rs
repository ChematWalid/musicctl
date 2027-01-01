//! What can be done with what is selected. Its place is below the list, so that no row moves away from the pointer when
//! it appears.

use cpui::accesskit::Role;
use cpui::{IconName, Ui};

use super::menus::menu_button;
use super::menus::playlists::PlaylistsMenu;
use super::menus::song::{EntryAction, add_menu};
use super::track_actions::{TrackAction, TrackActions};
use crate::state::asked::{PlaylistsAction, SongAction};
use crate::state::library::Playlist;
use crate::text::count_tracks;
use crate::theme::space;

/// What was asked in it.
pub enum Barred<A> {
    Did(A),
    /// Select nothing.
    Clear,
}

/// Says that `what`, such as "3 songs", is selected, beside the `buttons` for that. It wraps where the window is narrow.
pub fn selection_bar<A>(
    ui: &mut Ui<'_>,
    what: &str,
    buttons: impl FnOnce(&mut Ui<'_>) -> Option<A>,
) -> Option<Barred<A>> {
    ui.row().w_fill().gap(space::SMALL).items_center().children(|ui| {
        let done = ui.flow().w_fill().gap(space::SMALL).items_center().children(|ui| {
            let text = format!("{what} selected");
            let told = ui.text(&text).font_medium().tabular_nums(true);
            told.aria_role(Role::Status).aria_label(&text);
            buttons(ui)
        });
        let name = "Clear the selection";
        let clear = ui.button(name).icon(IconName::Close).icon_only().ghost().tooltip(name).clicked();
        clear.then_some(Barred::Clear).or(done.map(Barred::Did))
    })
}

/// The button that adds the songs to one of `playlists`.
pub fn add_button(ui: &mut Ui<'_>, playlists: &[Playlist], ready: bool) -> Option<SongAction> {
    let add = ui.button("Add to…").icon(IconName::Plus).outline().disabled(!ready).response();
    menu_button(ui, &add, || add_menu(playlists)).event
}

/// The button that takes them out of where they are, which its `tip` says.
pub fn remove_button(ui: &mut Ui<'_>, tip: &str, ready: bool) -> bool {
    ui.button("Remove").icon(IconName::Trash).outline().tooltip(tip).disabled(!ready).clicked()
}

/// For playlists.
pub fn playlist_bar(ui: &mut Ui<'_>, all: &PlaylistsMenu<'_>) -> Option<Barred<PlaylistsAction>> {
    selection_bar(ui, &all.what(), |ui| {
        let play = ui.button(format_args!("Play {}", all.what())).icon(IconName::Play).primary();
        let play =
            play.disabled(!all.can_play()).clicked().then_some(PlaylistsAction::Songs(SongAction::Play));
        let add = ui.button("Add to…").icon(IconName::Plus).outline();
        let add = add.disabled(all.locked || !all.can_play()).response();
        let add = menu_button(ui, &add, || all.targets()).event;
        let more = ui.button("More").icon(IconName::More).outline().response();
        let more = menu_button(ui, &more, || all.more()).event;
        let delete = ui.button("Delete").icon(IconName::Trash).outline().disabled(all.locked).clicked();
        play.or(add).or(more).or(delete.then_some(PlaylistsAction::Delete))
    })
}

/// For songs of a list. One song plays on through the list; several are all that plays.
pub fn song_bar(ui: &mut Ui<'_>, actions: &TrackActions<'_>) -> Option<TrackAction> {
    let (selected, ready) = (actions.songs.count, !actions.songs.locked);
    let songs = count_tracks(selected);
    let done = selection_bar(ui, &songs, |ui| {
        let play = if selected == 1 { "Play from here".to_owned() } else { format!("Play {songs}") };
        let play = ui.button(play).icon(IconName::Play).primary().clicked();
        let mut action = play.then_some(TrackAction::Songs(SongAction::Play));
        action = add_button(ui, actions.songs.playlists, ready).map(TrackAction::Songs).or(action);
        if actions.entry.is_some() && remove_button(ui, "Remove from this playlist", ready) {
            action = Some(TrackAction::Entry(EntryAction::Remove));
        }
        action
    });
    Some(match done? {
        Barred::Did(action) => action,
        Barred::Clear => TrackAction::Deselect,
    })
}
