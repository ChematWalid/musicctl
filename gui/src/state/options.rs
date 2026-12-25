//! The settings as `musicctl config options` describes them, and the choices of commands.

use cpui::Ui;
use serde::Deserialize;
use serde_json::Value;

use super::model::Model;
use super::problem::Action;
use super::secrets::Secret;
use super::setting_groups::{Group, Part};
use super::shared::Shared;
use super::updates::MODE;
use crate::args;

#[derive(Debug, Default, Deserialize)]
#[serde(default)]
pub struct Options {
    pub settings: Vec<Setting>,
    pub parts: Vec<Part>,
    /// What is where, in the order to show it.
    pub groups: Vec<Group>,
    pub secrets: Vec<Secret>,
    pub lists: Lists,
}

/// Choices that belong to commands.
#[derive(Debug, Default, Deserialize)]
#[serde(default)]
pub struct Lists {
    /// Who can see a playlist that is new on YouTube Music; the default first.
    pub push_privacy: Vec<Choice>,
    /// Services whose playlists can be compared and pulled.
    pub remotes: Vec<Choice>,
    pub playlist_files: Vec<Choice>,
}

/// A key of the config file.
#[derive(Clone, Debug, Default, Deserialize)]
#[serde(default)]
pub struct Setting {
    pub key: String,
    #[serde(rename = "type")]
    pub kind: Kind,
    pub label: String,
    /// All that it is found by.
    pub words: String,
    pub help: String,
    /// What is asked before it is set, or switched on; empty when that destroys nothing.
    danger: String,
    /// What `help` or `danger` leads to.
    pub action: Action,
    example: String,
    default: Value,
    pub value: Value,
    pub min: Option<i64>,
    pub max: Option<i64>,
    /// Whether it takes other values than its `choices` too.
    pub others: bool,
    needs: Option<Needs>,
    pub choices: Vec<Choice>,
    pub path: PathKind,
}

#[derive(Clone, Copy, Debug, Default, Deserialize, PartialEq, Eq)]
#[serde(rename_all = "lowercase")]
pub enum Kind {
    Switch,
    Choice,
    Number,
    Text,
    Lines,
    /// One that this window does not know yet.
    #[default]
    #[serde(other)]
    Unknown,
}

/// What a text names, if that is a place on this computer.
#[derive(Clone, Copy, Debug, Default, Deserialize, PartialEq, Eq)]
#[serde(rename_all = "lowercase")]
pub enum PathKind {
    File,
    Folder,
    #[default]
    #[serde(other)]
    Nothing,
}

/// The setting is about nothing unless the one at `key` has one of `values`.
#[derive(Clone, Debug, Deserialize)]
struct Needs {
    key: String,
    values: Vec<Value>,
}

#[derive(Clone, Debug, Default, Deserialize)]
#[serde(default)]
pub struct Choice {
    pub value: String,
    pub label: String,
    /// It can work on this computer now; else `why` says what is missing.
    pub usable: bool,
    /// It can ever work on this system.
    pub here: bool,
    pub why: String,
    /// What is asked before it is chosen; empty when that destroys nothing.
    danger: String,
    /// What to know about it once it is chosen.
    pub about: String,
    /// The ends of the names of such files.
    pub extensions: Vec<String>,
}

impl Options {
    pub fn get(&self, key: &str) -> Option<&Setting> {
        self.settings.iter().find(|setting| setting.key == key)
    }

    /// The setting to show for `key`; none while another one makes it about nothing.
    pub fn wanted(&self, key: &str) -> Option<&Setting> {
        self.get(key).filter(|setting| self.first_needed(setting).is_none())
    }

    /// The one that must have another value before `setting` is about something.
    pub fn first_needed(&self, setting: &Setting) -> Option<&Setting> {
        let needs = setting.needs.as_ref()?;
        self.get(&needs.key).filter(|other| !needs.values.contains(&other.value))
    }
}

impl Setting {
    /// The choices to show: those of this system, and what is set.
    pub fn offered(&self) -> Vec<&Choice> {
        self.choices.iter().filter(|it| it.here || self.has(&it.value)).collect()
    }

    /// The choice that is on, for a setting with one.
    pub fn chosen(&self) -> Option<&Choice> {
        self.choices.iter().find(|it| self.has(&it.value))
    }

    fn has(&self, value: &str) -> bool {
        contains(&self.value, value)
    }

    /// What has to be asked before `value` is set, with a title: about the setting, and about each choice that
    /// was not chosen before.
    fn question(&self, value: &Value) -> Option<(String, String)> {
        let new: Vec<_> =
            self.choices.iter().filter(|it| it.is_in(value) && !it.is_in(&self.value)).collect();
        let dangers = new.iter().filter(|it| !it.danger.is_empty());
        let names: Vec<_> = dangers.clone().map(|it| it.label.as_str()).collect();
        let is_off = matches!(value, Value::Null | Value::Bool(false)) || value == "";
        let own = Some(self.danger.as_str()).filter(|danger| !danger.is_empty() && !is_off);
        let texts: Vec<_> = own.into_iter().chain(dangers.map(|it| it.danger.as_str())).collect();
        let title = if names.is_empty() { String::new() } else { format!(": {}", names.join(", ")) };
        (!texts.is_empty()).then(|| (format!("{}{title}?", self.label), texts.join("\n\n")))
    }

    /// An example of a text, else what it is when nobody sets it.
    pub fn hint(&self) -> &str {
        if self.example.is_empty() { self.default.as_str().unwrap_or_default() } else { &self.example }
    }

    /// Whether "not set" means something of its own.
    pub fn can_be_empty(&self) -> bool {
        self.default.is_null()
    }
}

/// Whether `value` is this one, or a list with it.
fn contains(value: &Value, wanted: &str) -> bool {
    match value {
        Value::Array(items) => items.iter().any(|item| item == wanted),
        Value::Null => wanted.is_empty(),
        one => one == wanted,
    }
}

impl Choice {
    fn is_in(&self, value: &Value) -> bool {
        contains(value, &self.value)
    }

    /// Its name, with the reason if it cannot be used now.
    pub fn words(&self) -> String {
        if self.usable || self.why.is_empty() {
            self.label.clone()
        } else {
            format!("{} ({})", self.label, self.why)
        }
    }
}

/// `choices` for a widget, as value and text.
pub fn pairs<'a>(choices: impl IntoIterator<Item = &'a Choice>) -> Vec<(String, String)> {
    choices.into_iter().map(|it| (it.value.clone(), it.words())).collect()
}

impl Shared {
    pub fn read_options(&mut self, ui: &Ui<'_>) {
        if self.options.is_new() && !self.options.loading {
            let mut slot = std::mem::take(&mut self.options);
            self.read(ui, &mut slot, |model| &mut model.shared.options, args!["config", "options"]);
            self.options = slot;
        }
    }

    pub fn lists(&self) -> Option<&Lists> {
        self.options.value.as_ref().map(|options| &options.lists)
    }

    /// Saves `value` for `setting`, after a question if that can destroy something.
    pub fn save_setting(&mut self, ui: &mut Ui<'_>, setting: &Setting, value: &Value) {
        let args = match value {
            Value::Null => args!["config", "unset", "--", setting.key.as_str()],
            Value::String(text) if text.is_empty() => args!["config", "unset", "--", setting.key.as_str()],
            _ => args!["config", "set", "--", setting.key.as_str(), value.to_string()],
        };
        let (key, done) = (setting.key.clone(), format!("Saved: {}", setting.label));
        let earlier = setting.action == Action::EarlierDays;
        let Some((title, danger)) = setting.question(value) else {
            self.show_setting(&key, value);
            self.write_setting(ui, args, key, done, (value.clone(), false));
            return;
        };
        let confirm = if setting.kind == Kind::Switch { "Turn on" } else { "Save" };
        let value = value.clone();
        self.ask(ui, title, danger, confirm, move |model, ui| {
            model.shared.show_setting(&key, &value);
            model.shared.write_setting(ui, args, key, done, (value, earlier));
        });
    }

    /// Shows `value` while it is being saved; if that fails, the settings are read again.
    fn show_setting(&mut self, key: &str, value: &Value) {
        let known = self.options.value.iter_mut().flat_map(|options| &mut options.settings);
        if !value.is_null() {
            known.filter(|setting| setting.key == key).for_each(|setting| setting.value = value.clone());
        }
    }

    /// What was typed since `value` was sent stays in its field. `earlier`: asks then about the days that were there
    /// before.
    fn write_setting(
        &mut self,
        ui: &Ui<'_>,
        args: Vec<String>,
        key: String,
        done: String,
        (value, earlier): (Value, bool),
    ) {
        self.act_then(ui, args, done, move |model, ui| {
            model.phone.status.reload();
            if key == MODE {
                model.updates.look_again();
            }
            if earlier {
                model.daily.offer_earlier(ui, &mut model.shared);
            }
            let texts = &mut model.settings.drafts.texts;
            texts.retain(|of, text| {
                *of != key || !value.is_null() && typed_value(text, value.is_array()) != value
            });
            model.config_changed();
            model.daily.reload();
            model.sinks.reload();
        });
    }
}

/// What `text` in the field of a setting stands for: one text, or one in each of the `lines`.
pub fn typed_value(text: &str, lines: bool) -> Value {
    if lines {
        return text.lines().map(str::trim).filter(|line| !line.is_empty()).collect();
    }
    text.trim().into()
}

impl Model {
    /// Shows the config file as it is now.
    pub fn config_changed(&mut self) {
        self.settings.config.reload();
        self.settings.drafts.wrong = None;
        self.shared.options.reload();
        self.themes.list.reload();
    }
}

#[cfg(test)]
mod tests {
    use serde_json::json;

    use super::*;

    fn options(format: &str) -> Options {
        serde_json::from_value(json!({"settings": [
            {"key": "a.format", "type": "choice", "value": format, "choices": [
                {"value": "mp3", "label": "MP3", "usable": true, "here": true},
                {"value": "flac", "label": "FLAC", "usable": false, "here": true, "why": "ffmpeg is missing"},
                {"value": "wav", "label": "WAV", "usable": false, "here": false}]},
            {"key": "a.rate", "type": "number", "needs": {"key": "a.format", "values": ["mp3"]}},
            {"key": "b.new", "type": "colour", "action": "dance", "path": "moon"},
            {"key": "a.rare", "type": "text", "advanced": true}]}))
        .unwrap()
    }

    #[test]
    fn a_setting_is_shown_only_while_what_it_needs_is_so() {
        for (format, there) in [("mp3", true), ("flac", false)] {
            let options = options(format);
            assert_eq!(options.wanted("a.rate").is_some(), there, "{format}");
            assert!(options.wanted("a.format").is_some());
        }
    }

    #[test]
    fn choices_say_why_not_and_what_is_set_stays() {
        let words = |format: &str| {
            pairs(options(format).settings[0].offered()).into_iter().map(|(_, text)| text).collect::<Vec<_>>()
        };
        assert_eq!(words("mp3"), ["MP3", "FLAC (ffmpeg is missing)"]);
        assert_eq!(words("wav"), ["MP3", "FLAC (ffmpeg is missing)", "WAV"]);
    }

    #[test]
    fn what_a_newer_musicctl_says_does_no_harm() {
        let new = &options("mp3").settings[2];
        assert_eq!((new.kind, new.action, new.path), (Kind::Unknown, Action::Nothing, PathKind::Nothing));
    }
}
