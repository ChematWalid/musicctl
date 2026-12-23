//! What can be done with several selected songs. Its place is below them, so that no row moves away
//! from the pointer when it appears.

use cpui::{IconName, Ui};

use super::menus::menu_button;
use super::menus::song::EntryAction;
use super::menus::targets::target_menu;
use super::track_actions::{TrackAction, TrackActions};
use crate::state::asked::SongAction;
use crate::text::count_tracks;
use crate::theme::space;

pub fn selection_bar(ui: &mut Ui<'_>, actions: &TrackActions<'_>) -> Option<TrackAction> {
    let mut action = None;
    let (selected, locked) = (actions.songs.count, actions.songs.locked);
    let songs = count_tracks(selected);
    ui.row().w_fill().gap(space::SMALL).items_center().children(|ui| {
        // Wraps where the window is narrow.
        ui.flow().w_fill().gap(space::SMALL).items_center().children(|ui| {
            ui.text(format_args!("{songs} selected")).font_medium().tabular_nums(true);
            // One plays on through the list; several are all that plays.
            let play = if selected == 1 { "Play from here".to_owned() } else { format!("Play {songs}") };
            if ui.button(play).icon(IconName::Play).primary().clicked() {
                action = Some(TrackAction::Songs(SongAction::Play));
            }
            let add = ui.button("Add to…").icon(IconName::Plus).outline().disabled(locked).response();
            let target = menu_button(ui, &add, || target_menu(actions.songs.playlists)).event;
            action = target.map(|target| TrackAction::Songs(SongAction::Add(target))).or(action.take());
            if actions.entry.is_some() {
                let remove = ui.button("Remove…").icon(IconName::Trash).outline();
                if remove.tooltip("Remove from this playlist").disabled(locked).clicked() {
                    action = Some(TrackAction::Entry(EntryAction::Remove));
                }
            }
        });
        let name = "Clear the selection";
        if ui.button(name).icon(IconName::Close).icon_only().ghost().tooltip(name).clicked() {
            action = Some(TrackAction::Deselect);
        }
    });
    action
}
