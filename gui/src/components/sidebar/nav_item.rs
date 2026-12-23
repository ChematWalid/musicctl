//! An entry of the sidebar that leads to a page.

use cpui::accesskit::Role;
use cpui::{IconName, Ui};

use crate::components::pressable::{Pressable, Pressed};
use crate::theme::{size, space};

/// What there is to know about a page without opening it.
#[derive(Clone, Copy, Default)]
pub struct Badge {
    /// Number of jobs that run now.
    pub running: usize,
    /// Something failed that nobody has looked at yet.
    pub failed: bool,
}

impl Badge {
    /// In words, with `state` before it.
    pub fn about(self, state: Option<&str>) -> String {
        let running = (self.running > 0).then(|| format!("{} running", self.running));
        let failed = self.failed.then(|| "Something failed".to_owned());
        let parts = [state.map(str::to_owned), running, failed];
        parts.into_iter().flatten().collect::<Vec<_>>().join(", ")
    }

    /// The number, and a red dot for a failure.
    pub fn show(self, ui: &mut Ui<'_>) {
        if self.failed {
            let danger = ui.theme().danger;
            ui.column().size(size::DOT, size::DOT).rounded(size::DOT / 2.0).bg(danger).children(|_| {});
        }
        if self.running > 0 {
            ui.text(self.running).muted().text_sm().tabular_nums(true);
        }
    }
}

/// A line with an icon and a name.
pub struct Line<'a> {
    pub role: Role,
    pub name: &'a str,
    /// What else a screen reader says; may be empty.
    pub about: &'a str,
    pub icon: IconName,
    /// It leads to what the window shows.
    pub chosen: bool,
    pub badge: Badge,
}

impl Line<'_> {
    pub fn show(&self, ui: &mut Ui<'_>) -> Pressed {
        let height = size::NAV_ROW;
        let area =
            Pressable { role: self.role, name: self.name, about: self.about, height, chosen: self.chosen };
        area.show(ui, |ui| {
            let row = ui.row().w_fill().h(height).px(space::SMALL).gap(space::SMALL).items_center();
            row.children(|ui| {
                let t = ui.theme();
                let color = if self.chosen { t.foreground } else { t.muted_foreground };
                ui.icon(self.icon).size(size::NAV_ICON).text_color(color);
                ui.column().w_fill().children(|ui| drop(ui.text(self.name).truncate()));
                self.badge.show(ui);
            });
        })
    }
}
