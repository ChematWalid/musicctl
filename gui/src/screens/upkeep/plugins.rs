//! The user's plugins.

use cpui::Ui;
use serde_json::Value;

use crate::args;
use crate::components::facts::facts;
use crate::components::loaded::loaded;
use crate::state::loaded::Loaded;
use crate::state::shared::Shared;

#[derive(Default)]
pub struct Plugins {
    list: Loaded<Value>,
}

impl Plugins {
    pub fn show(&mut self, ui: &mut Ui<'_>, shared: &mut Shared) {
        if self.list.is_new() {
            shared.read(ui, &mut self.list, |g| &mut g.upkeep.plugins.list, args!["plugins"]);
        }
        ui.text("Python files in this folder add commands, sources and players.").muted().w_fill();
        loaded(ui, &self.list, facts);
    }
}
