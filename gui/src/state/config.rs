//! The config file: its values by dotted key, and changes to them.

use std::collections::HashMap;
use std::sync::mpsc::{Receiver, channel};
use std::thread::spawn;
use std::time::{Duration, Instant};

use cpui::Ui;
use serde_json::Value;

use super::accounts::Accounts;
use super::activity::{Entry, RunState};
use super::envelope::Envelope;
use super::loaded::Loaded;
use super::model::Model;
use super::problem::Problem;
use super::setting_groups::Shown;
use super::shared::Shared;
use crate::args;

/// How long closing waits for the numbers to be saved.
const CLOSE_LIMIT: Duration = Duration::from_secs(2);

#[derive(Default)]
pub struct Settings {
    pub shown: Shown,
    pub config: Loaded<Value>,
    pub drafts: Drafts,
    pub accounts: Accounts,
}

/// What is typed but not saved, by key.
#[derive(Default)]
pub struct Drafts {
    pub texts: HashMap<String, String>,
    pub numbers: Numbers,
    /// The setting that a message led to, until the settings change.
    pub wrong: Option<Wrong>,
}

/// Why a setting is wrong, which is said beside it.
pub struct Wrong {
    pub why: Problem,
    /// The page was scrolled there.
    pub is_seen: bool,
}

/// Numbers are saved by themselves, once nobody types them any more.
#[derive(Default)]
pub struct Numbers {
    changed: HashMap<String, Changed>,
    typing: Option<String>,
}

struct Changed {
    value: i64,
    /// Nobody goes on typing it, though the keyboard may still be on the buttons beside the field.
    ready: bool,
    /// It is being saved. It is shown until the settings are read again.
    sent: bool,
}

impl Numbers {
    pub fn get(&self, key: &str) -> Option<i64> {
        self.changed.get(key).map(|number| number.value)
    }

    /// `ready`: it was not typed, but chosen with a button.
    pub fn change(&mut self, key: &str, value: i64, ready: bool) {
        self.changed.insert(key.to_owned(), Changed { value, ready, sent: false });
    }

    /// Whoever typed `key` pressed Enter or Tab.
    pub fn finish(&mut self, key: &str) {
        self.changed.entry(key.to_owned()).and_modify(|number| number.ready = true);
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
        let waits = |(key, number): &(&String, &mut Changed)| {
            !number.sent && (number.ready || Some(*key) != typing.as_ref())
        };
        let (key, number) = self.changed.iter_mut().find(waits).filter(|_| !busy)?;
        number.sent = true;
        Some((key.clone(), number.value))
    }

    /// All that are not known to be saved, also the one that is typed or on its way: the GUI closes.
    pub fn take_all(&mut self) -> Vec<(String, i64)> {
        self.changed.drain().map(|(key, number)| (key, number.value)).collect()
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

    /// Saves all numbers that were typed before the GUI closes; false if one was refused, and says why.
    ///
    /// A server that does not answer holds the GUI only for [`CLOSE_LIMIT`].
    pub fn save_numbers_now(&mut self) -> bool {
        let numbers = self.settings.drafts.numbers.take_all();
        let answers = self.shared.save_all(numbers.clone());
        let end = Instant::now() + CLOSE_LIMIT;
        let mut worked = true;
        for (i, _) in numbers.iter().enumerate() {
            let Ok(answer) = answers.recv_timeout(end.saturating_duration_since(Instant::now())) else {
                for (key, value) in &numbers[i..] {
                    eprintln!("musicctl-gui: closed without an answer that {key} = {value} is saved");
                }
                break;
            };
            let problem = match answer {
                Ok(envelope) if envelope.ok => continue,
                Ok(envelope) => envelope.problem(),
                Err(error) => error.into(),
            };
            self.shared.error = Some(problem);
            worked = false;
        }
        worked
    }
}

impl Shared {
    /// Saves `numbers` one after the other, away from the thread of the window.
    fn save_all(&self, numbers: Vec<(String, i64)>) -> Receiver<Result<Envelope, String>> {
        let (tell, answers) = channel();
        let client = self.client.clone();
        spawn(move || {
            for (key, value) in numbers {
                let answer = client.command(&args!["config", "set", "--", key, value.to_string()]);
                if tell.send(answer).is_err() {
                    return;
                }
            }
        });
        answers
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
