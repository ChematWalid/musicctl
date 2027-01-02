//! What lies above the cover and what is beside it.

use cpui::{IconName, Ui};

use crate::components::back_button::back_button;
use crate::state::lyrics_form::EDIT;
use crate::state::picked::Named;
use crate::state::shared::Shared;
use crate::state::tabs::Beside;
use crate::theme::{size, space};

/// The way back, and the choice of what is beside the cover. They lie above the rest. Beside the lyrics there is also
/// who those of the `song` are from, and the way to change them.
pub fn above(ui: &mut Ui<'_>, shared: &mut Shared, song: Option<(Named, String)>) {
    let height = choice_height(ui, shared.top());
    way_back(ui, shared);
    ui.key("choice", |ui| {
        let back = ui.theme().control_height + space::WIDE;
        let row = ui.row().absolute().top(0).left(back).right(space::WIDE).h(height).items_end();
        row.gap(space::MEDIUM).justify_end().children(|ui| {
            if let Some((song, from)) = song.filter(|_| shared.here.tabs.beside == Beside::Lyrics) {
                edit_lyrics(ui, shared, song, &from);
            }
            ui.segmented(&mut shared.here.tabs.beside).aria_label("Beside the cover").children(|g| {
                g.item(Beside::Lyrics, "Lyrics");
                g.item(Beside::UpNext, "Up next");
            });
        });
    });
}

fn edit_lyrics(ui: &mut Ui<'_>, shared: &Shared, song: Named, from: &str) {
    let height = ui.theme().control_height;
    ui.row().h(height).gap(space::SMALL).items_center().children(|ui| {
        ui.text(from).muted().text_sm().truncate();
        if ui.button(EDIT).icon(IconName::Edit).ghost().clicked() {
            shared.later(ui, |model, ui| model.edit_lyrics(ui, song));
        }
    });
}

/// At the top left, as on the other pages.
pub fn way_back(ui: &mut Ui<'_>, shared: &Shared) {
    let height = choice_height(ui, shared.top());
    let row = ui.row().absolute().top(0).left(space::SMALL).h(height).items_end();
    row.children(|ui| back_button(ui, shared.here.back.as_deref()));
}

/// The room above the lyrics, which has the choice at its end. Where that begins `top` lower, it does so with large
/// text too.
pub fn choice_height(ui: &Ui<'_>, top: f32) -> f32 {
    if top > 0.0 {
        top + size::STAGE_CHOICE.max(ui.theme().control_height + space::PAGE)
    } else {
        size::STAGE_CHOICE
    }
}
