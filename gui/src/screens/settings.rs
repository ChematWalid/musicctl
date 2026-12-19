//! The config file and the logins.

use std::collections::HashMap;

use cpui::{Field, IconName, Ui};
use serde_json::Value;

use crate::args;
use crate::components::header::header;
use crate::components::loaded::loaded;
use crate::state::loaded::Loaded;
use crate::state::shared::Shared;

#[derive(Default)]
pub struct Settings {
    tab: Tab,
    config: Loaded<Value>,
    /// Text that is typed but not saved, by key.
    drafts: HashMap<&'static str, String>,
    login: Loaded<Value>,
    /// Service of the login that was started.
    service: &'static str,
    /// What the user pasted to finish the login. Secret.
    code: String,
}

#[derive(Clone, Copy, Default, PartialEq)]
enum Tab {
    #[default]
    Options,
    Accounts,
    Other,
}

enum Kind {
    /// What it is when the config does not say.
    Switch(bool),
    Choice(&'static [(&'static str, &'static str)]),
    Number(i64),
    Text(&'static str),
    /// One per line.
    Lines(&'static str),
}

struct Setting {
    key: &'static str,
    label: &'static str,
    help: &'static str,
    kind: Kind,
}

const fn setting(key: &'static str, label: &'static str, help: &'static str, kind: Kind) -> Setting {
    Setting { key, label, help, kind }
}

const OPTIONS: &[(&str, &[Setting])] = &[
    (
        "Playing",
        &[
            setting(
                "play.player",
                "Player",
                "",
                Kind::Choice(&[
                    ("", "First one installed"),
                    ("mpv", "mpv"),
                    ("vlc", "VLC"),
                    ("cliamp", "cliamp"),
                    ("audacious", "Audacious"),
                ]),
            ),
            setting(
                "history.source",
                "Where your plays are counted",
                "Used by the statistics and recommendations.",
                Kind::Choice(&[
                    ("cliamp", "cliamp"),
                    ("mpris", "musicctl watch"),
                    ("listenbrainz", "ListenBrainz"),
                    ("lastfm", "Last.fm"),
                ]),
            ),
        ],
    ),
    (
        "Downloads",
        &[
            setting(
                "download.format",
                "Audio format",
                "",
                Kind::Choice(&[
                    ("mp3", "MP3"),
                    ("opus", "Opus"),
                    ("flac", "FLAC"),
                    ("m4a", "M4A"),
                    ("ogg", "Ogg"),
                    ("wav", "WAV"),
                ]),
            ),
            setting("download.bitrate", "Quality", "", Kind::Text("320k")),
        ],
    ),
    (
        "Sync",
        &[
            setting(
                "spotify.queries",
                "Spotify playlists to follow",
                "One link per line: playlists, albums or your profile.",
                Kind::Lines("https://open.spotify.com/…"),
            ),
            setting(
                "ytmusic.playlists",
                "YouTube Music playlists to follow",
                "One link per line, or “library” for all of yours (needs a login).",
                Kind::Lines("library"),
            ),
            setting(
                "sync.sync_delete",
                "Remove tracks that were removed there",
                "Tracks you added by hand stay.",
                Kind::Switch(true),
            ),
            setting(
                "sync.remove_deleted_playlists",
                "Remove playlists that were deleted there",
                "",
                Kind::Switch(false),
            ),
            setting("tagging.auto_genres", "Look up genres of new downloads", "", Kind::Switch(false)),
            setting("tagging.max_genres", "Genres per track", "", Kind::Number(2)),
            setting("lyrics.after_sync", "Look up lyrics of new downloads", "", Kind::Switch(true)),
        ],
    ),
    (
        "Other",
        &[
            setting("listenbrainz.user", "ListenBrainz user name", "", Kind::Text("")),
            setting("lastfm.user", "Last.fm user name", "", Kind::Text("")),
            setting(
                "lyrics.whisper_model",
                "Model for writing lyrics down",
                "Path of a whisper.cpp model file.",
                Kind::Text(""),
            ),
            setting("plugins.enabled", "Use plugins", "Takes effect at the next start.", Kind::Switch(true)),
        ],
    ),
];

impl Settings {
    pub fn show(&mut self, ui: &mut Ui<'_>, shared: &mut Shared) {
        header(ui, "Settings", "Changes are saved in musicctl's config file at once.");
        let tabs =
            [(Tab::Options, "Options"), (Tab::Accounts, "Accounts"), (Tab::Other, "Whole config file")];
        ui.tabs(&mut self.tab, &tabs).line();
        if self.config.is_new() {
            shared.read(ui, &mut self.config, |g| &mut g.settings.config, args!["config", "show"]);
        }
        ui.key(self.tab as u8, |ui| {
            ui.scroll().fill().gap(16).children(|ui| match self.tab {
                Tab::Options => self.options(ui, shared),
                Tab::Accounts => self.accounts(ui, shared),
                Tab::Other => {
                    ui.text("Other keys can be changed in the file itself, or here by name.")
                        .muted()
                        .w_fill();
                    if ui.button("Set a key…").icon(IconName::Edit).outline().clicked() {
                        ask_key(ui, shared);
                    }
                    loaded(ui, &self.config, |ui, config| {
                        ui.description_list().children(|list| {
                            for (key, value) in flatten("", config) {
                                list.key(&key, |list| list.item(&key).text(value));
                            }
                        });
                    });
                }
            });
        });
    }

    fn options(&mut self, ui: &mut Ui<'_>, shared: &mut Shared) {
        let drafts = &mut self.drafts;
        let mut change = None;
        loaded(ui, &self.config, |ui, config| {
            ui.column().w_fill().max_w(640).gap(16).children(|ui| {
                for (title, settings) in OPTIONS {
                    ui.heading(title);
                    for setting in *settings {
                        ui.key(setting.key, |ui| {
                            if let Some(value) = edit(ui, setting, lookup(config, setting.key), drafts) {
                                change = Some((setting.key, setting.label, value));
                            }
                        });
                    }
                }
            });
        });
        if let Some((key, label, value)) = change {
            // JSON strings, numbers, booleans and lists of strings are also TOML.
            let args = match value.as_str() {
                Some("") => args!["config", "unset", "--", key],
                _ => args!["config", "set", "--", key, value.to_string()],
            };
            save(ui, shared, args, format!("Saved: {label}"));
        }
    }

    fn accounts(&mut self, ui: &mut Ui<'_>, shared: &mut Shared) {
        for (service, name, about) in [
            ("spotify", "Spotify", "For your Liked Songs and private playlists."),
            ("ytmusic", "YouTube Music", "To push playlists, and to sync your own ones."),
            ("lastfm", "Last.fm", "To send what you play."),
        ] {
            ui.key(service, |ui| {
                ui.card().w_fill().children(|ui| {
                    ui.row().w_fill().gap(12).items_center().children(|ui| {
                        ui.column().w_fill().gap(2).children(|ui| {
                            ui.heading(name);
                            ui.text(about).muted().w_fill();
                        });
                        let login = ui.button("Log in").icon(IconName::LogIn).outline();
                        if login.aria_label(format_args!("Log in to {name}")).clicked() {
                            (self.service, self.code) = (service, String::new());
                            let args = args!["auth", service, "--start"];
                            shared.read(ui, &mut self.login, |g| &mut g.settings.login, args);
                        }
                    });
                    if self.service == service {
                        self.login_steps(ui, shared, name);
                    }
                });
            });
        }
        let about = "ListenBrainz, Subsonic and Jellyfin use a token or password. For safety it never passes \
                     through this window: put it in secrets.toml next to the config file.";
        ui.text(about).muted().w_fill();
    }

    fn login_steps(&mut self, ui: &mut Ui<'_>, shared: &mut Shared, name: &str) {
        loaded(ui, &self.login, |_, _| {});
        let Some(login) = &self.login.value else { return };
        // musicctl's own instructions end with a command for the terminal.
        let steps = match self.service {
            "spotify" => {
                "Open the page and allow access. The browser then shows an error page, which is expected: \
                 copy its whole address and give it here."
            }
            "ytmusic" => {
                "Open https://music.youtube.com in a browser where you are logged in. Open the developer \
                 tools (F12), tab Network, click a POST request named “browse” and copy its request \
                 headers. Then use the clipboard here."
            }
            _ => "Open the page, allow access, then come back and finish.",
        };
        ui.text(steps).w_fill().selectable();
        if let Some(url) = login["url"].as_str() {
            ui.text(url).muted().text_sm().w_fill().selectable();
            if ui.button("Open in the browser").icon(IconName::ExternalLink).primary().clicked() {
                open_url(ui, shared, url.to_owned());
            }
        }
        let service = self.service;
        let mut finish = None;
        ui.flow().w_fill().gap(8).items_center().children(|ui| {
            if service != "lastfm" {
                let input = ui.text_input(&mut self.code).password().w(320);
                input.placeholder("Paste what you copied").aria_label("What you copied");
                if ui.button("Use the clipboard").outline().clicked() {
                    match ui.clipboard_text().filter(|text| !text.trim().is_empty()) {
                        Some(text) => finish = Some(text),
                        None => shared.error = Some("The clipboard is empty.".into()),
                    }
                }
            }
            let ready = service == "lastfm" || !self.code.trim().is_empty();
            if ui.button("Finish").primary().disabled(!ready || shared.editing).clicked() {
                finish = Some(std::mem::take(&mut self.code));
            }
        });
        if let Some(code) = finish {
            let code = code.trim();
            let last = if code.is_empty() { "--finish".into() } else { format!("--finish={code}") };
            let args = args!["auth", service, last];
            shared.act_then(ui, args, format!("Logged in to {name}"), |gui, _| gui.settings.service = "");
        }
    }
}

fn field<'r, 'a>(ui: &'r mut Ui<'a>, setting: &Setting) -> Field<'r, 'a> {
    // An empty description would leave a gap.
    ui.field(setting.label).when(!setting.help.is_empty(), |f| f.description(setting.help))
}

/// A widget for `setting`; returns the new value when it is to be saved.
fn edit(
    ui: &mut Ui<'_>,
    setting: &Setting,
    value: &Value,
    drafts: &mut HashMap<&'static str, String>,
) -> Option<Value> {
    let label = setting.label;
    match setting.kind {
        Kind::Switch(default) => {
            let mut on = value.as_bool().unwrap_or(default);
            let changed = ui.switch(&mut on, label).changed();
            if !setting.help.is_empty() {
                ui.text(setting.help).muted().text_sm().w_fill();
            }
            changed.then(|| on.into())
        }
        Kind::Choice(choices) => field(ui, setting).children(|ui| {
            let mut chosen = value.as_str().unwrap_or(choices[0].0).to_owned();
            let mut items: Vec<_> =
                choices.iter().map(|(v, text)| (v.to_string(), text.to_string())).collect();
            if !choices.iter().any(|(v, _)| *v == chosen) {
                items.push((chosen.clone(), chosen.clone())); // of a plugin
            }
            ui.select(&mut chosen, &items).aria_label(label).w(260).changed().then(|| chosen.into())
        }),
        Kind::Number(default) => field(ui, setting).children(|ui| {
            let mut number = value.as_i64().unwrap_or(default);
            let changed = ui.number_input(&mut number, 1..=100).aria_label(label).w(120).changed();
            changed.then(|| number.into())
        }),
        Kind::Text(hint) | Kind::Lines(hint) => field(ui, setting).children(|ui| {
            let lines = matches!(setting.kind, Kind::Lines(_));
            let saved = match value {
                Value::Array(items) => items.iter().filter_map(Value::as_str).collect::<Vec<_>>().join("\n"),
                value => value.as_str().unwrap_or_default().to_owned(),
            };
            let mut text = drafts.get(setting.key).unwrap_or(&saved).clone();
            let mut save = false;
            ui.row().w_fill().gap(8).items_end().children(|ui| {
                let input =
                    if lines { ui.textarea(&mut text).multiline(3) } else { ui.text_input(&mut text) };
                save = input.placeholder(hint).aria_label(label).w_fill().submitted() && !lines;
                if text != saved {
                    save |= ui.button("Save").primary().aria_label(format_args!("Save {label}")).clicked();
                }
            });
            if text == saved {
                drafts.remove(setting.key);
                return None;
            }
            drafts.insert(setting.key, text.clone());
            save.then(|| match lines {
                true => text.lines().map(str::trim).filter(|line| !line.is_empty()).collect(),
                false => text.trim().into(),
            })
        }),
    }
}

fn ask_key(ui: &mut Ui<'_>, shared: &mut Shared) {
    shared.prompt(ui, "Set a key", "Key and value", "", "Save", |gui, ui, text| match text.split_once('=') {
        Some((key, value)) => {
            let (key, value) = (key.trim(), value.trim());
            let args = args!["config", "set", "--", key, value];
            save(ui, &mut gui.shared, args, format!("Saved: {key}"));
        }
        None => gui.shared.error = Some("Write it as key = value, e.g. sync.link_mode = \"m3u\".".into()),
    });
}

fn save(ui: &Ui<'_>, shared: &mut Shared, args: Vec<String>, done: String) {
    shared.act_then(ui, args, done, |gui, _| {
        gui.settings.drafts.clear();
        gui.settings.config.reload();
    });
}

/// The value at a dotted `key`.
fn lookup<'a>(config: &'a Value, key: &str) -> &'a Value {
    key.split('.').fold(config, |value, part| &value[part])
}

/// Every setting with its dotted key, as `Set a key…` wants it.
fn flatten(prefix: &str, value: &Value) -> Vec<(String, String)> {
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

fn open_url(ui: &Ui<'_>, shared: &Shared, url: String) {
    if !url.starts_with("https://") && !url.starts_with("http://") {
        return;
    }
    shared.call(
        ui,
        move |_| std::process::Command::new("xdg-open").arg(url).status(),
        |gui, _, status| {
            if !status.is_ok_and(|status| status.success()) {
                gui.shared.error = Some("Cannot open the browser: copy the address instead.".into());
            }
        },
    );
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
