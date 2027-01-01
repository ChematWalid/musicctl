//! The dialog for the tags of one song.

use cpui::Ui;

use super::dialogs::staying_buttons;
use super::own_keys::take_keys;
use super::problem::problem;
use crate::state::tags::{EDIT_TAGS, FIELDS, Field, TagForm};
use crate::theme::{size, space};

/// Returns whether to save it; it stays open until that is done. While `busy`, nothing can be saved. `refused` says why it
/// could not be.
pub fn tag_form(ui: &mut Ui<'_>, form: &mut TagForm, (busy, refused): (bool, Option<&str>)) -> bool {
    let mut confirmed = false;
    ui.dialog(EDIT_TAGS).title(format_args!("Tags of {}", form.song.title)).children(|ui| {
        take_keys();
        ui.text("They are written into the file. Its name stays as it is.").muted().w_fill();
        let mut enter = false;
        ui.key(&form.song.file, |ui| {
            let room = size::VERSIONS_MAX.min(ui.window_size().1 - size::AROUND_FIELDS);
            let fields = ui.scroll().w_fill().max_h(room).p(space::TIGHT).gap(space::MEDIUM);
            fields.children(|ui| {
                for (field, words) in FIELDS.iter().zip(&mut form.now) {
                    enter |= line(ui, field, words);
                }
            });
        });
        if let Some(error) = refused {
            problem(ui, error);
        }
        let ready = form.is_ready() && !busy;
        confirmed = staying_buttons(ui, EDIT_TAGS, "Save", ready) || (enter && ready);
    });
    confirmed
}

/// Returns whether Enter was pressed in it.
fn line(ui: &mut Ui<'_>, field: &Field, words: &mut String) -> bool {
    let mut enter = false;
    let label = ui.field(field.name);
    let label = if field.needed { label.required() } else { label };
    let label = if field.hint.is_empty() { label } else { label.description(field.hint) };
    label.children(|ui| enter = ui.text_input(words).aria_label(field.name).w_fill().submitted());
    enter
}
