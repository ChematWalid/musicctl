//! Errors and warnings.

use cpui::{IconName, Ui};

use crate::theme::{size, space};

/// An error or warning of musicctl. One with several lines may point at a column with a caret.
pub fn problem(ui: &mut Ui<'_>, text: &str) {
    if !text.contains('\n') {
        let alert = ui.alert(text).danger();
        if text.contains("`musicctl auth ") {
            alert.title("Log in under Settings, Accounts");
        }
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

/// A [`problem`] with a button to close it; returns whether it was pressed.
pub fn dismissible(ui: &mut Ui<'_>, text: &str) -> bool {
    ui.row().w_fill().gap(space::SMALL).items_center().children(|ui| {
        ui.column().w_fill().children(|ui| problem(ui, text));
        ui.button("Dismiss").icon(IconName::Close).icon_only().ghost().tooltip("Dismiss").clicked()
    })
}

/// Says `why` musicctl does not answer.
pub fn offline(ui: &mut Ui<'_>, why: &str) {
    ui.alert(format_args!("{why}. Trying again…")).warning().title("No connection to musicctl");
}
