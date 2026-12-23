//! The earlier versions of a playlist.

use cpui::{IconName, Ui};

use super::empty::empty;
use super::loaded::loaded;
use crate::state::loaded::Loaded;
use crate::state::versions::{VERSIONS, Version, Versions};
use crate::text::count_tracks;
use crate::theme::{size, space};

/// Returns the version of `playlist` that the user goes back to. It is open after
/// `ui.open_dialog(VERSIONS)`.
pub fn versions_dialog(ui: &mut Ui<'_>, playlist: &str, versions: &Loaded<Versions>) -> Option<Version> {
    let mut chosen = None;
    ui.dialog(VERSIONS).title(format_args!("Earlier versions of {playlist}")).children(|ui| {
        ui.text("Going back can be undone.").muted().w_fill();
        ui.scroll().w_fill().max_h(size::VERSIONS_MAX).children(|ui| {
            loaded(ui, versions, |ui, found| {
                if found.versions.is_empty() {
                    empty(ui, IconName::History, "No earlier versions", "This playlist was not changed yet.");
                }
                for version in &found.versions {
                    if ui.key(&version.id, |ui| row(ui, version)) {
                        chosen = Some(version.clone());
                    }
                }
            });
        });
        ui.row().w_fill().justify_end().children(|ui| {
            if ui.button("Close").outline().clicked() || chosen.is_some() {
                ui.close_dialog(VERSIONS);
            }
        });
    });
    chosen
}

fn row(ui: &mut Ui<'_>, version: &Version) -> bool {
    let until = version.until();
    ui.row().w_fill().py(space::SMALL).gap(space::MEDIUM).items_center().children(|ui| {
        ui.column().w_fill().gap(space::HAIR).children(|ui| {
            ui.text(format_args!("Until {until}")).font_medium().w_fill();
            let about = format!("{} · then: {}", count_tracks(version.tracks), version.change);
            ui.text(about).muted().text_sm().w_fill();
        });
        let back = ui.button("Go back to this").icon(IconName::Undo).outline();
        back.aria_label(format_args!("Go back to the version until {until}")).clicked()
    })
}
