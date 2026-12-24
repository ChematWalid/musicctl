//! What a command would change, before it does.

use cpui::{IconName, Ui};

use super::loaded::loaded;
use crate::state::loaded::Loaded;
use crate::state::preview::Change;
use crate::theme::{size, space};

/// Longest list of names shown in full; the rest is counted.
const NAMES: usize = 200;
/// Up to so many names are shown without a click.
const OPEN: usize = 5;

pub fn change_summary(ui: &mut Ui<'_>, changes: &Loaded<Vec<Change>>) {
    ui.column().w_fill().p(space::MEDIUM).gap(space::SMALL).bordered().rounded_md().children(|ui| {
        loaded(ui, changes, |ui, changes| {
            if changes.is_empty() {
                ui.text("Nothing would change.");
                return;
            }
            for (i, change) in changes.iter().enumerate() {
                ui.key(i, |ui| line(ui, change));
            }
            ui.text("Nothing was changed yet.").muted().text_sm();
        });
    });
}

/// The signs only repeat what the words say.
fn line(ui: &mut Ui<'_>, change: &Change) {
    let danger = ui.theme().danger;
    let words = format!("Would {}", change.what);
    ui.row().w_fill().gap(space::SMALL).items_start().children(|ui| {
        ui.column().w(size::NAV_ICON).pt(space::SNUG).children(|ui| {
            if change.deletes {
                ui.icon(IconName::Trash).text_color(danger);
            }
        });
        if change.items.is_empty() {
            ui.column().w_fill().py(space::TIGHT).children(|ui| drop(ui.text(words).w_fill()));
            return;
        }
        ui.column().w_fill().children(|ui| {
            ui.collapsible(words)
                .default_open(change.items.len() <= OPEN)
                .children(|ui| names(ui, &change.items));
        });
    });
}

fn names(ui: &mut Ui<'_>, items: &[String]) {
    for (i, name) in items.iter().take(NAMES).enumerate() {
        ui.key(i, |ui| drop(ui.text(name).muted().text_sm().w_fill().selectable()));
    }
    if items.len() > NAMES {
        ui.text(format_args!("and {} more", items.len() - NAMES)).muted().text_sm();
    }
}
