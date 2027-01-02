//! The dialogs for changes to playlists that need more than a name. Each returns whether the user
//! confirmed it.

use cpui::{Sizing, Ui};

use super::dialogs::{dialog_buttons, staying_buttons};
use super::problem::problem;
use crate::components::own_keys::take_keys;
use crate::components::playlist_field::playlist_sources;
use crate::state::playlists::{EXPORT, Export, IMPORT, Import, MERGE, Merge, SLICE, Slice};
use crate::text::count_playlists;
use crate::theme::{grown, size, space};

/// Adds some of `playlists` to `target`.
pub fn merge_form(
    ui: &mut Ui<'_>,
    target: &str,
    playlists: &[String],
    form: &mut Merge,
    (busy, refused): (bool, Option<&str>),
) -> bool {
    let mut confirmed = false;
    ui.dialog(MERGE).title(format_args!("Add playlists to {target}")).children(|ui| {
        take_keys();
        let about = "Their songs go to the top or the bottom, as Settings > Library says. \
                     The other playlists stay as they are.";
        ui.text(about).muted().w_fill();
        ui.field("Playlists").children(|ui| {
            let none = "Choose playlists";
            playlist_sources(ui, "Playlists", none, &mut form.playlists, playlists, Sizing::FILL);
        });
        ui.checkbox(&mut form.keep_duplicates, "Also add songs that are there already");
        if let Some(why) = refused {
            problem(ui, why);
        }
        confirmed = staying_buttons(ui, MERGE, "Add", !form.playlists.is_empty() && !busy);
    });
    confirmed
}

/// Makes a playlist of a part of `source`; `others` are the playlists to leave out tracks of.
pub fn slice_form(
    ui: &mut Ui<'_>,
    source: &str,
    (others, exists): (&[String], bool),
    form: &mut Slice,
    (busy, refused): (bool, Option<&str>),
) -> bool {
    let mut confirmed = false;
    ui.dialog(SLICE).title(format_args!("New playlist from {source}")).children(|ui| {
        take_keys();
        ui.text("Takes the songs that match everything you fill in.").muted().w_fill();
        let mut enter = false;
        let is_source = form.name.trim() == source;
        let taken = about_the_name(is_source, exists);
        ui.field("Name")
            .required()
            .when(!taken.is_empty(), |f| f.error(taken))
            .children(|ui| enter |= ui.text_input(&mut form.name).w_fill().submitted());
        ui.row().w_fill().gap(space::MEDIUM).children(|ui| {
            ui.field("Artist contains")
                .children(|ui| enter |= ui.text_input(&mut form.artist).w_fill().submitted());
            ui.field("Title contains")
                .children(|ui| enter |= ui.text_input(&mut form.title).w_fill().submitted());
        });
        let without = "Leave out songs that are also in";
        ui.field(without).children(|ui| {
            playlist_sources(ui, without, "No playlist", &mut form.exclude, others, Sizing::FILL);
        });
        how_many(ui, form);
        in_which_order(ui, form);
        if let Some(why) = refused {
            problem(ui, why);
        }
        let ready = !form.name.trim().is_empty() && !is_source && !busy;
        confirmed = staying_buttons(ui, SLICE, "Create", ready) || (enter && ready);
    });
    confirmed
}

fn about_the_name(is_source: bool, exists: bool) -> &'static str {
    match (is_source, exists) {
        (true, _) => "Choose another name: the songs come from this playlist.",
        (false, true) => "This playlist exists: its songs will be replaced.",
        (false, false) => "",
    }
}

fn how_many(ui: &mut Ui<'_>, form: &mut Slice) {
    ui.row().w_fill().gap(space::MEDIUM).children(|ui| {
        for (label, value) in [
            ("From position", &mut form.first),
            ("To position", &mut form.last),
            ("Random pick of", &mut form.random),
        ] {
            ui.field(label).description("0: all").children(|ui| {
                ui.number_input(value, 0..=100_000).w_fill();
            });
        }
    });
}

fn in_which_order(ui: &mut Ui<'_>, form: &mut Slice) {
    ui.row().w_fill().gap(space::MEDIUM).items_center().children(|ui| {
        let orders =
            [("", "Same order"), ("artist", "By artist"), ("title", "By title"), ("duration", "By length")];
        let width = grown(&ui.theme(), size::INPUT_WORD);
        ui.select(&mut form.sort, &orders).aria_label("Order").w(width);
        ui.checkbox(&mut form.reverse, "Reversed");
    });
}

/// Saves `playlist`, or all, in one of `formats`.
pub fn export_form(ui: &mut Ui<'_>, playlist: &str, formats: &[(String, String)], form: &mut Export) -> bool {
    let mut confirmed = false;
    let what = match form.several.len() {
        0 if form.all => "all playlists".to_owned(),
        0 => playlist.to_owned(),
        1 => form.several[0].clone(),
        count => count_playlists(count),
    };
    ui.dialog(EXPORT).title(format_args!("Export {what}")).children(|ui| {
        take_keys();
        ui.field("Format").children(|ui| {
            ui.select(&mut form.format, formats).aria_label("Format").w_fill();
        });
        confirmed = dialog_buttons(ui, EXPORT, "Choose where…", !formats.is_empty());
    });
    confirmed
}

/// Reads the files of `form`; `exists` tells whether the playlist it names is there.
pub fn import_form(ui: &mut Ui<'_>, exists: bool, form: &mut Import) -> bool {
    let mut confirmed = false;
    ui.dialog(IMPORT).title("Import playlists").children(|ui| {
        take_keys();
        for file in &form.files {
            ui.text(file.display()).muted().text_sm().w_fill();
        }
        let (single, mut enter) = (form.files.len() == 1, false);
        if single {
            ui.field("Playlist").children(|ui| enter = ui.text_input(&mut form.name).w_fill().submitted());
            if exists {
                let about = if form.replace {
                    "This playlist exists: its songs are replaced."
                } else {
                    "This playlist exists: the songs are added to it."
                };
                ui.text(about).muted().text_sm();
            }
        }
        ui.checkbox(&mut form.replace, "Replace what is in the playlist now");
        ui.checkbox(&mut form.local_only, "Do not download songs that are missing here");
        let ready = !single || !form.name.trim().is_empty();
        confirmed = dialog_buttons(ui, IMPORT, "Import", ready) || (enter && ready);
        if confirmed {
            ui.close_dialog(IMPORT);
        }
    });
    confirmed
}
