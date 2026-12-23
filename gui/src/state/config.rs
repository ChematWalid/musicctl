//! The config file: its values by dotted key, and changes to them.

use std::collections::HashMap;

use cpui::Ui;
use serde_json::Value;

use super::accounts::Accounts;
use super::activity::{Entry, RunState};
use super::loaded::Loaded;
use super::shared::Shared;
use crate::args;

#[derive(Default)]
pub struct Settings {
    pub config: Loaded<Value>,
    pub drafts: Drafts,
    pub accounts: Accounts,
}

/// Text that is typed but not saved, by key.
pub type Drafts = HashMap<&'static str, String>;

impl Settings {
    /// The config file was changed: shows it as it is now.
    pub fn saved(&mut self) {
        self.drafts.clear();
        self.config.reload();
    }

    /// `entry` ran: it may have changed the config file, and the logins if it was about them.
    pub fn reload(&mut self, entry: &Entry) {
        self.config.reload();
        if entry.has("auth") && !entry.has("status") && !entry.has("--start") {
            self.accounts.changed(|service| entry.has(service), entry.state == RunState::Done);
        }
    }
}

impl Shared {
    /// Runs `args`, a change of the config file.
    pub fn save_setting(&mut self, ui: &Ui<'_>, args: Vec<String>, done: String) {
        self.act_then(ui, args, done, |model, _| {
            model.settings.saved();
            model.daily.reload();
        });
    }

    /// Sets a key that the user types with its value.
    pub fn set_typed_key(&mut self, ui: &mut Ui<'_>) {
        self.prompt(
            ui,
            "Set a key",
            "Key and value, e.g. sync.link_mode = \"m3u\"",
            "",
            "Save",
            |model, ui, text| match text.split_once('=') {
                Some((key, value)) => {
                    let (key, value) = (key.trim(), value.trim());
                    let args = args!["config", "set", "--", key, value];
                    model.shared.save_setting(ui, args, format!("Saved: {key}"));
                }
                None => {
                    let how = "Write it as key = value, e.g. sync.link_mode = \"m3u\".";
                    model.shared.error = Some(how.into());
                }
            },
        );
    }
}

/// The value at a dotted `key`.
pub fn lookup<'a>(config: &'a Value, key: &str) -> &'a Value {
    key.split('.').fold(config, |value, part| &value[part])
}

/// Every setting with its dotted key, as `Set a key…` wants it.
pub fn flatten(prefix: &str, value: &Value) -> Vec<(String, String)> {
    match value {
        Value::Object(map) => {
            let dot = if prefix.is_empty() { "" } else { "." };
            let bare = |key: &str| key.chars().all(|c| c.is_ascii_alphanumeric() || "_-".contains(c));
            let name = |key: &String| if bare(key) { key.clone() } else { format!("{key:?}") };
            map.iter().flat_map(|(key, v)| flatten(&format!("{prefix}{dot}{}", name(key)), v)).collect()
        }
        Value::String(text) => vec![(prefix.into(), text.clone())],
        other => vec![(prefix.into(), other.to_string())],
    }
}

#[cfg(test)]
mod tests {
    use serde_json::json;

    use super::*;

    #[test]
    fn values_are_found_by_dotted_keys() {
        let config = json!({"sync": {"sync_delete": false}});
        assert_eq!(flatten("", &config), [("sync.sync_delete".to_owned(), "false".to_owned())]);
        let smart = json!({"smart": {"On Repeat": {"sort": "plays"}}});
        assert_eq!(flatten("", &smart)[0].0, "smart.\"On Repeat\".sort");
        assert_eq!(lookup(&config, "sync.sync_delete"), &json!(false));
        assert_eq!(lookup(&config, "play.player"), &Value::Null);
    }
}
