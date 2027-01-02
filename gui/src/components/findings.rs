//! What is wrong with the library, each with its next step close to it.

use cpui::Ui;

use super::remedy::helps;
use crate::state::upkeep::Finding;
use crate::theme::space;

/// Findings that lead to the same: one button, or none if they `can_repair`, as their section has the one for that.
pub fn finding_group(ui: &mut Ui<'_>, group: &[&Finding], can_repair: bool) {
    let Some(first) = group.first() else { return };
    ui.column().w_fill().gap(space::TIGHT).children(|ui| {
        if first.is_about_duplicates() {
            let files = group.iter().map(|finding| finding.subject.as_str()).collect::<Vec<_>>().join("\n");
            alert(ui, &first.severity, &files, "These files may be the same song:");
        } else {
            group.iter().for_each(|finding| alert(ui, &finding.severity, &finding.message, ""));
        }
        if !first.advice.is_empty() {
            ui.text(&first.advice).muted().text_sm().w_fill();
        }
        if !can_repair {
            helps(ui, *first);
        }
    });
}

fn alert(ui: &mut Ui<'_>, severity: &str, text: &str, title: &str) {
    let alert = ui.alert(text);
    let alert = match severity {
        "error" => alert.danger(),
        "warning" => alert.warning(),
        _ => alert,
    };
    if !title.is_empty() {
        alert.title(title);
    }
}
