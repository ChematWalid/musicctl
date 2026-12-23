//! Errors and warnings.

use cpui::{IconName, Ui};

use super::remedy::remedy;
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
pub fn problem_with_help(ui: &mut Ui<'_>, Problem { text, action }: &Problem) {
    problem(ui, text);
    if let Some((name, command)) = remedy(*action)
        && ui.button(name).outline().small().clicked()
    {
        ui.trigger(command);
    }
}

/// Says `why` musicctl does not answer.
pub fn offline(ui: &mut Ui<'_>, why: &str) {
    ui.alert(format_args!("{why}. Trying again…")).warning().title("No connection to musicctl");
}
