//! The user's plugins.

use cpui::Ui;
use serde_json::Value;

use crate::components::facts::facts;
use crate::components::loaded::loaded;
use crate::state::loaded::Loaded;
use crate::state::shared::Shared;

pub fn show(ui: &mut Ui<'_>, shared: &Shared, slot: &mut Loaded<Value>) {
    if slot.is_new() {
        shared.read_plugins(ui, slot);
    }
    ui.text("Python files in this folder add commands, sources and players.").muted().w_fill();
    loaded(ui, slot, facts);
}
