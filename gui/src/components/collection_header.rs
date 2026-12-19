//! The top of a list of tracks: the covers in it, its name, and what can be done with it.

use cpui::Ui;

use super::cover::mosaic;
use crate::state::covers::Art;
use crate::theme::{DISPLAY, size, space, text};

pub struct CollectionHeader<'a> {
    pub title: &'a str,
    /// How much there is of it.
    pub about: &'a str,
    /// Covers of what is in it; `None` while they are not known.
    pub art: Option<&'a [Art]>,
    /// For a low window.
    pub low: bool,
}

impl CollectionHeader<'_> {
    /// Returns what `controls`, which are below the name, return.
    pub fn show<R>(&self, ui: &mut Ui<'_>, controls: impl FnOnce(&mut Ui<'_>) -> R) -> R {
        let (side, title) = match self.low {
            true => (size::COVER_HEADER_LOW, text::DISPLAY_SMALL),
            false => (size::COVER_HEADER, text::DISPLAY),
        };
        ui.row().w_fill().gap(space::WIDE / 2.0).items_center().children(|ui| {
            mosaic(ui, self.art, self.title, side);
            ui.column().w_fill().gap(space::TIGHT).children(|ui| {
                if self.low {
                    ui.row().w_fill().gap(space::MEDIUM).items_baseline().children(|ui| {
                        name(ui, self.title, title);
                        ui.text(self.about).muted().tabular_nums(true);
                    });
                } else {
                    name(ui, self.title, title);
                    ui.text(self.about).muted().tabular_nums(true);
                    ui.column().h(space::SMALL).children(|_| {});
                }
                controls(ui)
            })
        })
    }
}

fn name(ui: &mut Ui<'_>, name: &str, size: f32) {
    let name = ui.text(name).font(DISPLAY).font_bold().text_size(size).line_height(size * 1.15);
    name.letter_spacing(-0.3).truncate();
}
