//! The way to the page before this one.

use cpui::{IconName, Ui};

use crate::nav::Command;

/// `to` is the name of that page; without one there is nothing to go back to.
pub fn back_button(ui: &mut Ui<'_>, to: Option<&str>) {
    let tip = to.map_or("Back".to_owned(), |to| format!("Back to {to} (Alt+Left)"));
    let button = ui.button("Back").icon(IconName::ChevronLeft).icon_only().ghost().disabled(to.is_none());
    if button.tooltip(tip).clicked() {
        ui.trigger(Command::Back);
    }
}
