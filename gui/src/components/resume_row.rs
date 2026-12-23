//! The list that played last, to go on with it.

use cpui::{Font, IconName, Ui};

use super::cover::cover;
use super::cut_text::cut_text;
use crate::state::covers::Art;
use crate::theme::{size, space, text};

pub struct ResumeRow<'a> {
    pub art: &'a Art,
    /// Names the cover, see [`cover`].
    pub of: &'a str,
    pub title: &'a str,
    pub about: &'a str,
    /// Whether it plays now.
    pub playing: bool,
    /// Whether there is a page of it.
    pub opens: bool,
    /// Another button stands out.
    pub quiet: bool,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum ResumeEvent {
    /// Go on, or pause.
    Toggle,
    Open,
}

impl ResumeRow<'_> {
    pub fn show(&self, ui: &mut Ui<'_>) -> Option<ResumeEvent> {
        ui.row().w_fill().gap(space::LARGE).items_center().children(|ui| {
            cover(ui, self.art, self.of, size::COVER_HEADER_LOW);
            ui.column().w_fill().gap(space::HAIR).items_start().children(|ui| {
                let font = Font::ui(text::SUBTITLE);
                cut_text(ui, self.title, font, |line| line.text_size(text::SUBTITLE).font_medium());
                let small = Font::ui(ui.theme().font_size);
                cut_text(ui, self.about, small, |line| line.muted().tabular_nums(true));
            });
            let open = self.opens && ui.button("Open").large().ghost().aria_label("Open the list").clicked();
            let (icon, name) =
                if self.playing { (IconName::Pause, "Pause") } else { (IconName::Play, "Continue") };
            let go = ui.key("go", |ui| {
                let button = ui.button(name).icon(icon).large();
                if self.quiet { button.outline() } else { button.primary() }.clicked()
            });
            if go { Some(ResumeEvent::Toggle) } else { open.then_some(ResumeEvent::Open) }
        })
    }
}
