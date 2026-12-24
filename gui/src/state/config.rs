//! The config file: its values by dotted key, and changes to them.

use std::collections::HashMap;

use cpui::Ui;
use serde_json::Value;

use super::accounts::Accounts;
use super::activity::{Entry, RunState};
use super::loaded::Loaded;
use super::model::Model;
use crate::args;

#[derive(Default)]
pub struct Settings {
    pub config: Loaded<Value>,
    pub drafts: Drafts,
    pub accounts: Accounts,
}

/// What is typed but not saved, by key.
#[derive(Default)]
pub struct Drafts {
    pub texts: HashMap<String, String>,
    pub numbers: Numbers,
}

/// Numbers are saved by themselves, once nobody types them any more.
#[derive(Default)]
pub struct Numbers {
    changed: HashMap<String, Changed>,
    typing: Option<String>,
}

struct Changed {
    value: i64,
    /// It is being saved. It is shown until the settings are read again.
    sent: bool,
}

impl Numbers {
    pub fn get(&self, key: &str) -> Option<i64> {
        self.changed.get(key).map(|number| number.value)
    }

    pub fn change(&mut self, key: &str, value: i64) {
        self.changed.insert(key.to_owned(), Changed { value, sent: false });
    }

    /// `key` has the keyboard in this frame.
    pub fn is_typed(&mut self, key: &str) {
        self.typing = Some(key.to_owned());
    }

    pub fn forget(&mut self, key: &str) {
        self.changed.remove(key);
    }

    pub fn forget_sent(&mut self) {
        self.changed.retain(|_, number| !number.sent);
    }

    /// One to save now. For the end of every frame.
    pub fn send_next(&mut self, busy: bool) -> Option<(String, i64)> {
        let typing = self.typing.take();
        let waits = |(key, number): &(&String, &mut Changed)| !number.sent && Some(*key) != typing.as_ref();
        let (key, number) = self.changed.iter_mut().find(waits).filter(|_| !busy)?;
        number.sent = true;
        Some((key.clone(), number.value))
    }

    /// All that are not saved, also the one that is typed: the GUI closes.
    pub fn send_all(&mut self) -> Vec<(String, i64)> {
        self.changed.drain().filter(|(_, number)| !number.sent).map(|(key, it)| (key, it.value)).collect()
    }
}

impl Settings {
    /// `entry` ran: it may have changed the config file, and the logins if it was about them.
    pub fn reload(&mut self, entry: &Entry) {
        self.config.reload();
        if entry.has("auth") && !entry.has("status") && !entry.has("--start") {
            self.accounts.changed(|service| entry.has(service), entry.state == RunState::Done);
        }
    }
}

impl Model {
    /// Saves a number that was typed, one after the other. For the end of every frame.
    pub fn save_numbers(&mut self, ui: &mut Ui<'_>) {
        let Model { shared, settings, .. } = self;
        let numbers = &mut settings.drafts.numbers;
        if !shared.editing && !shared.options.loading && !shared.options.is_new() {
            numbers.forget_sent();
        }
        let Some((key, value)) = numbers.send_next(shared.editing) else { return };
        let setting = shared.options.value.as_ref().and_then(|options| options.get(&key)).cloned();
        if let Some(setting) = setting.filter(|setting| setting.value != value) {
            shared.save_setting(ui, &setting, &value.into());
        }
    }

    /// Saves all numbers that were typed before the GUI closes; false if that failed, and says why.
    pub fn save_numbers_now(&mut self) -> bool {
        for (key, value) in self.settings.drafts.numbers.send_all() {
            let saved = self.shared.client.command(&args!["config", "set", "--", key, value.to_string()]);
            match saved {
                Ok(envelope) if envelope.ok => {}
                Ok(envelope) => self.shared.error = Some(envelope.problem()),
                Err(error) => self.shared.error = Some(error.into()),
            }
        }
        self.shared.error.is_none()
    }
}

/// Every value with its dotted key.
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
    fn values_have_dotted_keys() {
        let config = json!({"sync": {"sync_delete": false}});
        assert_eq!(flatten("", &config), [("sync.sync_delete".to_owned(), "false".to_owned())]);
        let smart = json!({"smart": {"On Repeat": {"sort": "plays"}}});
        assert_eq!(flatten("", &smart)[0].0, "smart.\"On Repeat\".sort");
    }
}
