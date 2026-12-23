//! The button beside one that changes much.

use cpui::{IconName, Ui};

/// Returns whether the user wants to know first what the button `name` would do.
pub fn preview_button(ui: &mut Ui<'_>, name: &str, disabled: bool) -> bool {
    let button = ui.button("Preview").icon(IconName::Eye).ghost().disabled(disabled);
    let button = button.aria_label(format_args!("Preview: {name}"));
    button.tooltip(format_args!("Lists what “{name}” would change. Nothing is changed yet.")).clicked()
}
