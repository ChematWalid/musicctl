//! The settings that have a place in the window.

use cpui::Ui;
use serde_json::Value;

use crate::args;
use crate::components::loaded::loaded;
use crate::components::setting_field::{Drafts, Kind, Setting, setting_field};
use crate::state::config::lookup;
use crate::state::loaded::Loaded;
use crate::state::shared::Shared;
use crate::state::window::WhenClosed;
use crate::theme::{size, space};

#[derive(Default)]
pub struct Options {
    pub drafts: Drafts,
}

const fn setting(key: &'static str, label: &'static str, help: &'static str, kind: Kind) -> Setting {
    Setting { key, label, help, kind }
}

/// The settings that have a place in the window, in groups.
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

/// What the window keeps itself.
pub fn window_options(ui: &mut Ui<'_>, when_closed: &mut Option<WhenClosed>) {
    let choices = [
        (None, "Ask while music plays"),
        (Some(WhenClosed::Stop), "Stop the music"),
        (Some(WhenClosed::Keep), "Keep playing"),
    ];
    ui.column().w_fill().max_w(size::FORM).gap(space::LARGE).children(|ui| {
        ui.heading("This window");
        let label = "When the window closes";
        let field = ui.field(label).description("About music that you started here.");
        field.children(|ui| {
            ui.select(when_closed, &choices).aria_label(label).w(size::INPUT_CHOICE);
        });
    });
}

impl Options {
    pub fn show(&mut self, ui: &mut Ui<'_>, shared: &mut Shared, config: &Loaded<Value>) {
        let drafts = &mut self.drafts;
        let mut change = None;
        loaded(ui, config, |ui, config| {
            ui.column().w_fill().max_w(size::FORM).gap(space::LARGE).children(|ui| {
                for (title, settings) in OPTIONS {
                    ui.heading(title);
                    for setting in *settings {
                        ui.key(setting.key, |ui| {
                            if let Some(value) =
                                setting_field(ui, setting, lookup(config, setting.key), drafts)
                            {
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
            shared.save_setting(ui, args, format!("Saved: {label}"));
        }
    }
}
