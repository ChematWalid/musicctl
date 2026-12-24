//! Errors and warnings.

use std::cell::RefCell;

use cpui::{IconName, Ui};

use super::remedy::remedies;
use crate::state::problem::{Action, Problem};
use crate::state::remedy::way_out;
use crate::theme::{size, space};

thread_local! {
    /// What the page says since this was last asked. Here, as whoever draws a problem has only the [`Ui`].
    static TOLD: RefCell<Vec<String>> = const { RefCell::new(Vec::new()) };
}

/// The problems that were drawn since the last time.
pub fn take_told() -> Vec<String> {
    TOLD.take()
}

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
    if why.action.is_missing_disk() {
        remedies(ui, &[why.action]);
    } else if let Some((name, command)) = way_out(why)
        && ui.button(name).outline().small().clicked()
    {
        why.remember();
        ui.trigger(command);
    }
    if why.action == Action::RestoreConfig {
        ui.text("The file as it is now is kept beside it.").muted().text_sm().w_fill();
    }
}

/// Without the button. A hint is no error, so it is not red.
pub fn explained(ui: &mut Ui<'_>, why: &Problem) {
    TOLD.with_borrow_mut(|told| told.push(why.text.clone()));
    if why.is_hint {
        ui.text(&why.text).muted().w_fill().selectable();
    } else {
        problem(ui, &why.text);
    }
    if !why.detail.is_empty() {
        ui.text(&why.detail).muted().text_sm().w_fill().selectable();
    }
}

/// Says `why` musicctl does not answer.
pub fn offline(ui: &mut Ui<'_>, why: &str) {
    ui.alert(format_args!("{why}. Trying again…")).warning().title("No connection to musicctl");
}
