//! The list that played last, to go on with it.

use cpui::{Font, IconName, Response, Ui};

use super::cover::cover;
use super::cut_text::cut_text;
use super::link_text::{Letters, Look, Words, link_text};
use super::play_cover::{CoverUse, cover_button};
use crate::state::covers::Art;
use crate::state::library::Source;
use crate::theme::{size, space, text};

pub struct ResumeRow<'a> {
    pub art: &'a Art,
    /// Names the cover, see [`cover`].
    pub of: &'a str,
    pub title: &'a str,
    pub about: &'a str,
    /// Whether it plays now.
    pub playing: bool,
    /// The page of the list, if there is one.
    pub page: Option<&'a Source>,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum ResumeEvent {
    /// Go on, or pause.
    Toggle,
    Open,
}

impl ResumeRow<'_> {
    /// Returns its area too, and the button for the page if there is one: for a menu.
    pub fn show(&self, ui: &mut Ui<'_>) -> (Option<ResumeEvent>, Option<(Response, Response)>) {
        let row = ui.row().w_fill().gap(space::LARGE).items_center();
        let ((event, button), area) = row.children_with_response(|ui| {
            let mut opened = self.cover(ui);
            ui.column().w_fill().gap(space::HAIR).items_start().children(|ui| {
                let name = Words { text: self.title.to_owned(), to: self.page.cloned() };
                let look = Look { size: Letters::Large(text::SUBTITLE), ..Look::name(ui) };
                opened |= link_text(ui, &[name], look).0.is_some();
                let small = Font::ui(ui.theme().font_size);
                cut_text(ui, self.about, small, |line| line.muted().tabular_nums(true));
            });
            let button =
                self.page.map(|_| ui.button("Open").large().ghost().aria_label("Open the list").response());
            opened |= button.as_ref().is_some_and(Response::clicked);
            let (icon, name) =
                if self.playing { (IconName::Pause, "Pause") } else { (IconName::Play, "Continue") };
            let go = ui.key("go", |ui| ui.button(name).icon(icon).large().primary().clicked());
            let event = if go { Some(ResumeEvent::Toggle) } else { opened.then_some(ResumeEvent::Open) };
            (event, button)
        });
        (event, button.map(|button| (area, button)))
    }

    /// Returns whether it was clicked.
    fn cover(&self, ui: &mut Ui<'_>) -> bool {
        let side = size::COVER_HEADER_LOW;
        if self.page.is_none() {
            cover(ui, self.art, self.of, side);
            return false;
        }
        let label = format!("Open the list of {}", self.title);
        cover_button(ui, (self.art, self.of, side), CoverUse::Open, &label, false).clicked()
    }
}
