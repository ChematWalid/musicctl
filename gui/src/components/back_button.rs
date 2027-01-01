//! The way to the page before this one.

use cpui::{IconName, Ui};

use crate::nav::{Command, with_key};

/// `to` is the name of that page; without one there is nothing to go back to, and no button.
pub fn back_button(ui: &mut Ui<'_>, to: Option<&str>) {
    let Some(to) = to else { return };
    let button = ui.button("Back").icon(IconName::ChevronLeft).icon_only().ghost();
    if button.tooltip(with_key(&format!("Back to {to}"), Command::Back)).clicked() {
        ui.trigger(Command::Back);
    }
}
