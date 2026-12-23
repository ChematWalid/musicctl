//! What a new smart playlist can begin with.

use cpui::{Response, Ui};

use crate::components::own_keys::take_keys;
use crate::state::smart::{Rule, Starter};

/// The menu of the button `new`: from scratch, or one of the `starters` that no rule is named after.
pub fn new_smart_menu(ui: &mut Ui<'_>, new: &Response, starters: &[Starter], rules: &[Rule]) -> Option<Rule> {
    let mut begin = None;
    ui.dropdown_menu(new).children(|ui| {
        take_keys();
        if ui.menu_item("From scratch").clicked() {
            begin = Some(Rule::default());
        }
        ui.separator();
        for starter in starters.iter().filter(|starter| rules.iter().all(|rule| rule.name != starter.name)) {
            if ui.menu_item(&starter.name).clicked() {
                begin = Some(starter.begin());
            }
        }
    });
    begin
}
