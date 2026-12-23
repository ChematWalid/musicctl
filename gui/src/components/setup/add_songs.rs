//! Songs from any folder into the library: which, and what happens to the files.

use cpui::{IconName, Ui};

use crate::state::setup::{Added, Adding, How, Look};
use crate::text::{bytes, count_tracks};
use crate::theme::space;

#[derive(Clone, Debug, PartialEq)]
pub enum AddSongs {
    /// Choose a folder.
    Choose,
    /// These were found already.
    Take(Look),
    Add,
}

const WAYS: [(How, &str, &str); 3] = [
    (How::Copy, "Copy them", "Nothing changes in the old folder."),
    (How::Move, "Move them", "Each old file is deleted, but only after its copy was compared."),
    (
        How::Link,
        "Leave them where they are",
        "They take no room twice. If you delete or move them there, they are gone here too.",
    ),
];

/// `found` are folders to offer; `busy` while something is being looked for or added.
pub fn add_songs(ui: &mut Ui<'_>, found: &[Look], adding: &mut Adding, busy: bool) -> Option<AddSongs> {
    let mut event = None;
    ui.column().w_fill().gap(space::MEDIUM).children(|ui| {
        if let Some(added) = &adding.added {
            outcome(ui, added);
        }
        let Some(looked) = &adding.looked else {
            event = choose(ui, found, busy);
            return;
        };
        ui.text(format_args!("{} in {}", said(looked), looked.folder)).font_medium().w_fill().selectable();
        if looked.songs > 0 {
            for (way, name, about) in WAYS {
                ui.column().w_fill().gap(space::HAIR).children(|ui| {
                    ui.radio(&mut adding.how, way, name);
                    ui.text(about).muted().text_sm().w_fill();
                });
            }
        } else {
            ui.text("There are no songs in it that the library does not have.").w_fill();
        }
        ui.flow().w_fill().gap(space::SMALL).children(|ui| {
            if looked.songs > 0 {
                let add = ui.button(format_args!("Add {}", count_tracks(looked.songs))).primary();
                event = add.disabled(busy).clicked().then_some(AddSongs::Add);
            }
            event = other(ui, busy).or(event.take());
        });
    });
    event
}

fn said(look: &Look) -> String {
    format!("{} ({})", count_tracks(look.songs), bytes(look.size))
}

fn other(ui: &mut Ui<'_>, busy: bool) -> Option<AddSongs> {
    let button = ui.button("Choose a folder…").icon(IconName::Folder).outline();
    button.disabled(busy).clicked().then_some(AddSongs::Choose)
}

fn choose(ui: &mut Ui<'_>, found: &[Look], busy: bool) -> Option<AddSongs> {
    let mut event = None;
    ui.text("Folders inside it are searched too.").muted().w_fill();
    for look in found.iter().filter(|look| look.songs > 0) {
        ui.key(&look.folder, |ui| {
            ui.row().w_fill().gap(space::MEDIUM).items_center().children(|ui| {
                ui.column().w_fill().children(|ui| {
                    ui.text(&look.folder).font_medium().w_fill();
                    ui.text(said(look)).muted().text_sm();
                });
                let take = ui.button("Take these").outline().disabled(busy);
                if take.aria_label(format_args!("Take the songs in {}", look.folder)).clicked() {
                    event = Some(AddSongs::Take(look.clone()));
                }
            });
        });
    }
    other(ui, busy).or(event)
}

fn outcome(ui: &mut Ui<'_>, added: &Added) {
    let mut text = format!("{} added.", count_tracks(added.added));
    if !added.doubles.is_empty() {
        text += &format!(" {} in the library already.", added.doubles.len());
    }
    ui.text(text).font_medium().w_fill();
    if !added.failed.is_empty() {
        ui.collapsible(format_args!("Not added: {}", added.failed.len())).default_open(true).children(|ui| {
            for (i, file) in added.failed.iter().enumerate() {
                ui.key(i, |ui| drop(ui.text(file).muted().text_sm().w_fill().selectable()));
            }
        });
    }
}
