//! Errors and warnings.

use cpui::{IconName, Ui};

use super::remedy::remedies;
use crate::state::problem::Problem;
use crate::theme::{size, space};

/// An error or warning of musicctl. One with several lines may point at a column with a caret.
pub fn problem(ui: &mut Ui<'_>, text: &str) {
    if !text.contains('\n') {
        ui.alert(text).danger();
        return;
    }
    let danger = ui.theme().danger;
    ui.row().w_fill().p(space::MEDIUM).gap(space::MEDIUM).rounded_md().border(1, danger).children(|ui| {
        ui.icon(IconName::Error).text_color(danger);
        ui.scroll().both_axes().w_fill().max_h(size::PROBLEM_MAX).children(|ui| {
            for line in text.lines() {
                ui.text(if line.is_empty() { " " } else { line }).mono().selectable();
            }
        });
    });
}

/// The same, with a button for what helps.
pub fn problem_with_help(ui: &mut Ui<'_>, why: &Problem) {
    explained(ui, why);
    remedies(ui, &[why.action]);
}

/// Without the button. A hint is no error, so it is not red.
pub fn explained(ui: &mut Ui<'_>, why: &Problem) {
    if why.is_hint {
        ui.text(&why.text).muted().w_fill().selectable();
    } else {
        problem(ui, &why.text);
    }
}

/// Says `why` musicctl does not answer.
pub fn offline(ui: &mut Ui<'_>, why: &str) {
    ui.alert(format_args!("{why}. Trying again…")).warning().title("No connection to musicctl");
}
