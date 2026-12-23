//! The config file: its values by dotted key, and changes to them.

use std::collections::HashMap;

use serde_json::Value;

use super::accounts::Accounts;
use super::activity::{Entry, RunState};
use super::loaded::Loaded;

#[derive(Default)]
pub struct Settings {
    pub config: Loaded<Value>,
    pub drafts: Drafts,
    pub accounts: Accounts,
}

/// Text that is typed but not saved, by key.
pub type Drafts = HashMap<String, String>;

impl Settings {
    /// `entry` ran: it may have changed the config file, and the logins if it was about them.
    pub fn reload(&mut self, entry: &Entry) {
        self.config.reload();
        if entry.has("auth") && !entry.has("status") && !entry.has("--start") {
            self.accounts.changed(|service| entry.has(service), entry.state == RunState::Done);
        }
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
