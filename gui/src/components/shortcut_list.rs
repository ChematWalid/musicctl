//! The list of all keys.

use cpui::Ui;

use crate::components::own_keys::take_keys;
use crate::nav::{Group, KEYS, KeyLine};
use crate::theme::space;

/// Open after `ui.open_dialog(SHORTCUTS)`.
pub const SHORTCUTS: &str = "shortcuts";

/// In two columns of about the same height, so that all of it is seen at once in a window of the usual size.
pub fn shortcut_list(ui: &mut Ui<'_>) {
    ui.dialog(SHORTCUTS).title("Keyboard shortcuts").children(|ui| {
        take_keys();
        ui.row().w_fill().gap(space::LARGE).items_start().children(|ui| {
            for groups in [[Group::Playback, Group::Window], [Group::Lists, Group::Places]] {
                ui.column().w_fill().gap(space::LARGE).children(|ui| {
                    groups.into_iter().for_each(|group| group_of(ui, group));
                });
            }
        });
    });
}

fn group_of(ui: &mut Ui<'_>, group: Group) {
    ui.column().w_fill().gap(space::TIGHT).children(|ui| {
        ui.heading(group.name());
        for line in KEYS.iter().filter(|line| line.group == group) {
            line_of(ui, line);
        }
    });
}

fn line_of(ui: &mut Ui<'_>, line: &KeyLine) {
    ui.row().w_fill().gap(space::SMALL).items_center().children(|ui| {
        ui.text(line.about).w_fill();
        for key in line.shown() {
            ui.kbd(key);
        }
    });
}
