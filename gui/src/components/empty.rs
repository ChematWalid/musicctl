//! What a screen shows instead of nothing.

use cpui::{IconName, Ui};

/// `about` says what would be here, or what to do; it may be empty.
pub fn empty(ui: &mut Ui<'_>, icon: IconName, title: &str, about: &str) {
    let empty = ui.empty(title).icon(icon);
    if !about.is_empty() {
        empty.description(about);
    }
}
