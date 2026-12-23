//! The settings that have a place in the window.

use cpui::{Time, Ui};
use serde_json::Value;

use crate::args;
use crate::components::counting_settings::{COUNTED_HERE, counting_settings};
use crate::components::daily_settings::{DailyChange, daily_settings};
use crate::components::loaded::loaded;
use crate::components::setting_field::{Kind, Setting, setting_field};
use crate::state::config::{Settings, lookup};
use crate::state::counting::Counting;
use crate::state::daily::Daily;
use crate::state::shared::Shared;
use crate::state::window::WhenClosed;
use crate::theme::{size, space};

const fn setting(key: &'static str, label: &'static str, help: &'static str, kind: Kind) -> Setting {
    Setting { key, label, help, kind, danger: "" }
}

/// Is asked about before it is switched on, with the reason `danger`.
const fn dangerous(setting: Setting, danger: &'static str) -> Setting {
    Setting { danger, ..setting }
}

const HISTORY_SOURCE: &str = "history.source";
/// The group that begins with what [`daily_settings`] shows.
const DAILY: &str = "New recommendations each day";
/// The group that begins with what [`counting_settings`] shows.
const PLAYS: &str = "What you listen to";

/// The settings that have a place in the window, in groups.
const OPTIONS: &[(&str, &[Setting])] = &[
    (
        "Folders",
        &[
            setting(
                "paths.tracks_dir",
                "Your songs",
                "Every song is in here once. Choosing another folder moves no files.",
                Kind::Text("~/Music/musicctl/Tracks"),
            ),
            setting(
                "paths.playlists_dir",
                "Your playlists",
                "Choosing another folder moves no files.",
                Kind::Text("~/Music/musicctl/Playlists"),
            ),
        ],
    ),
    (
        "Playing",
        &[setting(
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
        )],
    ),
    (
        PLAYS,
        &[setting(
            HISTORY_SOURCE,
            "Plays that the statistics use",
            "Recommendations are based on them too.",
            Kind::Choice(&[
                ("cliamp", "cliamp"),
                (COUNTED_HERE, "Counted by musicctl"),
                ("listenbrainz", "ListenBrainz"),
                ("lastfm", "Last.fm"),
            ]),
        )],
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
    (DAILY, &[setting("recommend.daily_size", "Songs in each", "", Kind::Number(20))]),
    (
        "Home",
        &[setting(
            "recommend.suggestions",
            "Show songs that you do not have yet",
            "To find them, the names of songs that you play are sent to YouTube Music, about once a day.",
            Kind::Switch(false),
        )],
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
                "spotify.include_liked",
                "Follow my Liked Songs on Spotify too",
                "Needs the login under “Accounts”.",
                Kind::Switch(false),
            ),
            setting(
                "sync.sync_delete",
                "Clean up the folders of playlists",
                "Deletes files: when a song was removed there, its copy in the folder of the playlist goes too. \
                 The song itself stays in your library, and songs you added by hand stay.",
                Kind::Switch(true),
            ),
            dangerous(
                setting(
                    "sync.remove_deleted_playlists",
                    "Delete playlists that were deleted there",
                    "Deletes files: the playlist here and its folder, not the songs. “musicctl undo” brings it back.",
                    Kind::Switch(false),
                ),
                "When a playlist is gone from the service, the next sync deletes it here too, with its \
                 folder. Playlists that you made here and the songs themselves stay.",
            ),
            dangerous(
                setting(
                    "sync.prune_orphans",
                    "Delete songs that are in no playlist",
                    "Deletes files for good: after each sync, every song that no playlist uses.",
                    Kind::Switch(false),
                ),
                "Each sync then deletes every song of your library that is in no playlist, also those you \
                 added yourself. They cannot be brought back. “Preview” beside “Sync everything” lists them \
                 before.",
            ),
            setting(
                "sync.link_mode",
                "Folders of playlists",
                "Other players can read them. Folders that are there already stay when you choose none.",
                Kind::Choice(&[
                    ("hardlink", "Hard links, no extra space"),
                    ("symlink", "Symbolic links"),
                    ("m3u", "None, only playlist files"),
                ]),
            ),
            setting(
                "sync.playlist_numbering",
                "Number the songs in these folders",
                "“001 - Song.mp3”, for players that sort by name.",
                Kind::Switch(false),
            ),
            setting("tagging.auto_genres", "Look up genres of new downloads", "", Kind::Switch(false)),
            setting("tagging.max_genres", "Genres per song", "", Kind::Number(2)),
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

/// What the settings are about besides the config file.
pub struct Around<'a> {
    pub daily: &'a mut Daily,
    pub counting: &'a mut Counting,
    /// One for the playlist of each day that is not saved yet.
    pub time: &'a mut Option<Time>,
}

/// What the user changed.
enum Changed {
    Setting(&'static Setting, Value),
    Daily(DailyChange),
    Counting(bool),
}

pub fn show(
    ui: &mut Ui<'_>,
    shared: &mut Shared,
    Settings { config, drafts, .. }: &mut Settings,
    mut around: Around<'_>,
) {
    around.counting.follow(ui, shared);
    let mut changed = None;
    loaded(ui, config, |ui, config| {
        ui.column().w_fill().max_w(size::FORM).gap(space::LARGE).children(|ui| {
            for (title, settings) in OPTIONS {
                ui.heading(title);
                changed = head(ui, title, config, shared.editing, &mut around).or(changed.take());
                for setting in *settings {
                    ui.key(setting.key, |ui| {
                        if let Some(value) = setting_field(ui, setting, lookup(config, setting.key), drafts) {
                            changed = Some(Changed::Setting(setting, value));
                        }
                    });
                }
            }
        });
    });
    match changed {
        Some(Changed::Daily(DailyChange::On(at))) => around.daily.turn_on(ui, shared, at),
        Some(Changed::Daily(DailyChange::Off)) => around.daily.turn_off(ui, shared),
        Some(Changed::Counting(on)) => around.counting.switch(ui, shared, on),
        Some(Changed::Setting(setting, value)) => save(ui, shared, setting, value),
        None => {}
    }
}

/// What a group begins with that is no key of the config file.
fn head(
    ui: &mut Ui<'_>,
    title: &str,
    config: &Value,
    busy: bool,
    Around { daily, counting, time }: &mut Around<'_>,
) -> Option<Changed> {
    match title {
        DAILY => daily_settings(ui, daily, time).map(Changed::Daily),
        PLAYS => {
            let source = lookup(config, HISTORY_SOURCE).as_str().unwrap_or_default();
            counting_settings(ui, &counting.service, source, busy).map(Changed::Counting)
        }
        _ => None,
    }
}

fn save(ui: &mut Ui<'_>, shared: &mut Shared, setting: &'static Setting, value: Value) {
    // JSON strings, numbers, booleans and lists of strings are also TOML.
    let args = match value.as_str() {
        Some("") => args!["config", "unset", "--", setting.key],
        _ => args!["config", "set", "--", setting.key, value.to_string()],
    };
    let done = format!("Saved: {}", setting.label);
    if !setting.danger.is_empty() && value == true {
        let title = format!("{}?", setting.label);
        shared.ask(ui, title, setting.danger, "Turn on", move |model, ui| {
            model.shared.save_setting(ui, args, done);
        });
    } else {
        shared.save_setting(ui, args, done);
    }
}
