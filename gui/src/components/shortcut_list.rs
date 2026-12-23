//! The list of all keys.

use cpui::{Side, Ui};

use crate::components::own_keys::take_keys;
use crate::nav::{Group, KEYS, KeyLine};
use crate::theme::{size, space};

/// Open after `ui.open_dialog(SHORTCUTS)`.
pub const SHORTCUTS: &str = "shortcuts";

/// At the side, in two columns: a dialog of CPUI is too narrow for these.
pub fn shortcut_list(ui: &mut Ui<'_>) {
    let sheet = ui.sheet(SHORTCUTS).title("Keyboard shortcuts").side(Side::Right).size(size::SHORTCUTS);
    sheet.children(|ui| {
        take_keys();
        ui.scroll().fill().children(|ui| {
            ui.row().w_fill().gap(space::PAGE).items_start().children(|ui| {
                let [playback, lists, places] = Group::ALL;
                for groups in [&[playback, places][..], &[lists]] {
                    ui.column().w_fill().gap(space::LARGE).children(|ui| {
                        groups.iter().for_each(|group| group_of(ui, *group));
                    });
                }
            });
        });
    });
}

fn group_of(ui: &mut Ui<'_>, group: Group) {
    ui.column().w_fill().gap(space::SMALL).children(|ui| {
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
