//! An entry of the sidebar that leads to a page.

use std::time::Duration;

use cpui::accesskit::Role;
use cpui::{IconName, Response, Side, Ui};

use super::SidebarForm;
use crate::components::pressable::{Pressable, Pressed};
use crate::nav::{Command, keymap};
use crate::theme::{motion, size, space};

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
            dot(ui);
        }
        if self.running > 0 {
            ui.text(self.running).muted().text_sm().tabular_nums(true);
        }
    }

    /// The same in a corner of an icon.
    pub fn on_icon(self, ui: &mut Ui<'_>) {
        ui.row().absolute().top(space::HAIR).right(space::HAIR).gap(space::HAIR).items_center().children(
            |ui| {
                self.show(ui);
            },
        );
    }
}

/// A line with an icon and a name, or the icon alone.
pub struct Line<'a> {
    pub role: Role,
    pub name: &'a str,
    /// What else a screen reader says; may be empty.
    pub about: &'a str,
    pub icon: IconName,
    /// What goes there from the keyboard.
    pub key: Option<Command>,
    /// It leads to what the window shows.
    pub chosen: bool,
    pub badge: Badge,
}

impl Line<'_> {
    /// Both forms are one widget: what has the keyboard keeps it when the form changes.
    pub fn show(&self, ui: &mut Ui<'_>, form: SidebarForm) -> Pressed {
        ui.key((self.role as u8, self.name), |ui| match form {
            SidebarForm::Full(_) => self.wide(ui),
            SidebarForm::Rail => self.icon(ui),
        })
    }

    fn icon(&self, ui: &mut Ui<'_>) -> Pressed {
        let height = size::HIT;
        let area =
            Pressable { role: self.role, name: self.name, about: self.about, height, chosen: self.chosen };
        let pressed = area.show(ui, |ui| {
            ui.row().w_fill().h(height).center().children(|ui| self.sign(ui));
            self.badge.on_icon(ui);
            if self.chosen {
                open_bar(ui);
            }
        });
        let shortcut = self.key.and_then(|key| keymap().keys(key).next());
        let name = match shortcut {
            Some(shortcut) => format!("{} ({shortcut})", self.name),
            None => self.name.to_owned(),
        };
        name_beside(ui, &pressed.whole, &name);
        pressed
    }

    fn sign(&self, ui: &mut Ui<'_>) {
        let t = ui.theme();
        let color = if self.chosen { t.foreground } else { t.muted_foreground };
        ui.icon(self.icon).size(size::NAV_ICON).text_color(color);
    }

    fn wide(&self, ui: &mut Ui<'_>) -> Pressed {
        let height = size::NAV_ROW;
        let area =
            Pressable { role: self.role, name: self.name, about: self.about, height, chosen: self.chosen };
        area.show(ui, |ui| {
            let row = ui.row().w_fill().h(height).px(space::SMALL).gap(space::SMALL).items_center();
            row.children(|ui| {
                self.sign(ui);
                ui.column().w_fill().children(|ui| drop(ui.text(self.name).truncate()));
                self.badge.show(ui);
            });
        })
    }
}

fn dot(ui: &mut Ui<'_>) {
    let danger = ui.theme().danger;
    ui.column().size(size::DOT, size::DOT).rounded(size::DOT / 2.0).bg(danger).children(|_| {});
}

/// Says in the rail that this is what the window shows, besides the background.
pub fn open_bar(ui: &mut Ui<'_>) {
    let accent = ui.theme().accent;
    let bar = ui.column().absolute().left(0).top(space::SMALL).bottom(space::SMALL).w(size::BAR_OPEN);
    bar.rounded(size::BAR_OPEN / 2.0).bg(accent).children(|_| {});
}

/// The `name` of what the rail shows as a picture.
pub fn name_beside(ui: &mut Ui<'_>, target: &Response, name: &str) {
    ui.tooltip_with(target, name).side(Side::Right).delay(Duration::from_secs_f32(motion::NAME));
}
