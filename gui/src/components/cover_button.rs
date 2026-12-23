//! A button on a cover, which it darkens.

use cpui::{IconName, Response, Theme, Ui};

use super::own_keys::pass_press;
use crate::theme::{COVER_SCRIM, ON_SCRIM, cover_radius, size};

pub struct CoverButton<'a> {
    pub icon: IconName,
    /// For a screen reader.
    pub name: &'a str,
    pub tooltip: &'static str,
    pub disabled: bool,
    /// Whether Tab stops here; not where another key does the same.
    pub tab_stop: bool,
}

impl CoverButton<'_> {
    /// Draws it as large as a cover in a row.
    pub fn show(&self, ui: &mut Ui<'_>) -> Response {
        let side = size::COVER_ROW;
        let over = Theme {
            muted: COVER_SCRIM,
            foreground: ON_SCRIM,
            control_height: side,
            radius: cover_radius(side),
            ..ui.theme()
        };
        let around = ui.column().size(side, side).rounded(cover_radius(side)).bg(COVER_SCRIM);
        let button = around.children(|ui| {
            ui.with_theme(over, |ui| {
                let button = ui.button(self.name).icon(self.icon).icon_only().ghost();
                button.tab_stop(self.tab_stop).disabled(self.disabled).tooltip(self.tooltip).response()
            })
        });
        pass_press(ui, &button);
        button
    }
}

/// Plays the song `title`, and what follows it. For a row where Enter does so too.
pub fn play_button(ui: &mut Ui<'_>, title: &str) -> Response {
    let name = format!("Play {title}");
    let button = CoverButton {
        icon: IconName::Play,
        name: &name,
        tooltip: "Play from here",
        disabled: false,
        tab_stop: false,
    };
    button.show(ui)
}
