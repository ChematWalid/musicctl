//! One of the fonts of the GUI, and a line that is written in it.

use cpui::{Bitmap, Ui};
use serde_json::Value;

use super::problem::problem;
use super::setting_field::choose;
use crate::state::options::Setting;
use crate::theme::{grown, grown_by_text, size, space};

/// The font for `setting` in one line with its label. Returns another one that is chosen.
pub fn font_choice(ui: &mut Ui<'_>, setting: &Setting) -> Option<Value> {
    ui.row().gap(space::SMALL).items_center().children(|ui| {
        ui.text(&setting.label);
        let width = grown(&ui.theme(), size::INPUT_FILTER);
        ui.column().w(width).children(|ui| choose(ui, setting))
    })
}

/// What there is to know about a font that is not the usual one.
pub struct FontSample<'a> {
    pub setting: &'a Setting,
    /// How it looks, or why it cannot be used; `None` while it is drawn.
    pub sample: Option<&'a Result<Bitmap, String>>,
    /// Why it is not on.
    pub problem: Option<&'a str>,
}

impl FontSample<'_> {
    pub fn show(&self, ui: &mut Ui<'_>) {
        let (width, height) = size::FONT_SAMPLE;
        let height = grown_by_text(&ui.theme(), height);
        let broken = self.sample.and_then(|sample| sample.as_ref().err()).map(String::as_str);
        ui.column().w_fill().gap(space::TIGHT).children(|ui| {
            ui.text(&self.setting.label).muted().text_sm();
            if let Some(why) = self.problem.or(broken) {
                problem(ui, why);
                return;
            }
            ui.row().w_fill().h(height).overflow_hidden().children(|ui| {
                if let Some(Ok(sample)) = self.sample {
                    let alt = format!("{}: how it looks", self.setting.label);
                    ui.image(sample).size(width, height).alt(alt);
                }
            });
            let about = self.setting.chosen().map(|choice| choice.about.as_str()).unwrap_or_default();
            if !about.is_empty() {
                ui.text(about).muted().text_sm().w_fill();
            }
        });
    }
}

/// Returns whether the GUI is to start again. `busy` while something is being saved.
pub fn restart_line(ui: &mut Ui<'_>, busy: bool) -> bool {
    ui.flow().w_fill().gap(space::SMALL).items_center().children(|ui| {
        ui.text("The GUI has the font that you chose from its next start on. The music goes on meanwhile.");
        ui.button("Restart now").primary().disabled(busy).clicked()
    })
}
