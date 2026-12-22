//! What can be done with several selected songs. Its place is below them, so that no row moves away
//! from the pointer when it appears.

use cpui::{IconName, Ui};

use super::playlist_menu::target_items;
use super::track_actions::{TrackAction, TrackActions};
use crate::text::count_tracks;
use crate::theme::space;

pub fn selection_bar(ui: &mut Ui<'_>, actions: &TrackActions<'_>) -> Option<TrackAction> {
    let mut action = None;
    let songs = count_tracks(actions.selected);
    ui.row().w_fill().gap(space::SMALL).items_center().children(|ui| {
        // Wraps where the window is narrow.
        ui.flow().w_fill().gap(space::SMALL).items_center().children(|ui| {
            ui.text(format_args!("{songs} selected")).font_medium().tabular_nums(true);
            // One plays on through the list; several are all that plays.
            let play =
                if actions.selected == 1 { "Play from here".to_owned() } else { format!("Play {songs}") };
            if ui.button(play).icon(IconName::Play).primary().clicked() {
                action = Some(TrackAction::Play);
            }
            let add =
                ui.button("Add to…").icon(IconName::Plus).outline().disabled(actions.editing).response();
            ui.dropdown_menu(&add).children(|ui| {
                if let Some(target) = target_items(ui, actions.playlists) {
                    action = Some(TrackAction::Add(target));
                }
            });
            if actions.in_playlist {
                let remove = ui.button("Remove…").icon(IconName::Trash).outline();
                if remove.tooltip("Remove from this playlist").disabled(actions.editing).clicked() {
                    action = Some(TrackAction::Remove);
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
