//! The top of a list of tracks: the covers in it, its name, and what can be done with it.

use cpui::{Font, Ui};

use super::cover::mosaic;
use super::cut_text::cut_text;
use super::link_text::{Look, Words, link_text};
use super::playing_glow::playing_glow;
use crate::state::covers::Art;
use crate::state::library::Source;
use crate::theme::{DISPLAY, size, space, text};

pub struct CollectionHeader<'a> {
    pub title: &'a str,
    /// How much there is of it, and who made it, maybe with links.
    pub about: &'a [Words],
    /// Covers of what is in it; `None` while they are not known.
    pub art: Option<&'a [Art]>,
    /// Whether it plays or is paused; `None` if it is not in the player.
    pub playing: Option<bool>,
    /// For a low window.
    pub low: bool,
}

impl CollectionHeader<'_> {
    /// Draws `controls` below the name. Returns the page of the name that was clicked.
    ///
    /// What is said about it gets only the room that the name leaves.
    pub fn show(&self, ui: &mut Ui<'_>, controls: impl FnOnce(&mut Ui<'_>)) -> Option<Source> {
        let look = Look::quiet(ui);
        let (side, title) = match self.low {
            true => (size::COVER_HEADER_LOW, text::DISPLAY_SMALL),
            false => (size::COVER_HEADER, text::DISPLAY),
        };
        ui.row().w_fill().gap(space::WIDE / 2.0).items_center().children(|ui| {
            playing_glow(ui, side, self.playing, |ui| mosaic(ui, self.art, self.title, side));
            ui.column().w_fill().gap(space::TIGHT).children(|ui| {
                let opened = if self.low {
                    ui.row().w_fill().gap(space::MEDIUM).items_baseline().children(|ui| {
                        name(ui, self.title, title);
                        ui.column().w_fill().children(|ui| link_text(ui, self.about, look).0)
                    })
                } else {
                    name(ui, self.title, title);
                    let opened = link_text(ui, self.about, look).0;
                    ui.column().h(space::SMALL).children(|_| {});
                    opened
                };
                controls(ui);
                opened
            })
        })
    }
}

fn name(ui: &mut Ui<'_>, name: &str, size: f32) {
    cut_text(ui, name, Font::new(DISPLAY, size).bold(), |name| {
        name.font(DISPLAY).font_bold().text_size(size).line_height(size * 1.15).letter_spacing(-0.3)
    });
}
