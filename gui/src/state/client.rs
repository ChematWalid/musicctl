//! What the window needs from musicctl: every fact and every change comes through [`Client`].

use serde::Deserialize;
use serde_json::Value;

use super::activity::Entry;
use super::envelope::Envelope;
use super::source::Source;

/// A command line without `musicctl`: `args!["list", "--", name]`.
#[macro_export]
macro_rules! args {
    ($($arg:expr),* $(,)?) => { Vec::from([$(String::from($arg)),*]) };
}

/// Identifies a job; whatever JSON value the server chose.
pub type JobId = Value;

/// A job that the server has accepted.
#[derive(Clone, Debug, Deserialize)]
pub struct Started {
    pub job: JobId,
    /// The id that the log of what ran gives it.
    pub entry: String,
}

/// The connection to musicctl. Calls block, so make them off the UI thread.
/// Errors are messages for the user.
pub trait Client: Send + Sync {
    /// Runs a command line and waits for its result. `Err` means that no result came back; a
    /// command that failed is an [`Envelope`] that says so.
    fn command(&self, args: &[String]) -> Result<Envelope, String>;
    /// The same for one that changes something. [`Client::cancel_change`] finds it by `request` while it runs.
    fn change(&self, args: &[String], request: &str) -> Result<Envelope, String>;
    /// Stops the change `request` if it has not begun. What that returns says what became of it.
    fn cancel_change(&self, request: &str) -> Result<(), String>;
    /// Starts a command line that takes long; its progress and result arrive as events. The log calls it `title`.
    fn start(&self, args: &[String], title: &str) -> Result<Started, String>;
    fn cancel(&self, job: &JobId) -> Result<(), String>;
    /// Saves the key or password `value` of a service, or removes it; returns how it is then, without the value. It is
    /// no command: those are logged.
    fn secret(&self, key: &str, value: Option<&str>) -> Result<Value, String>;
    /// Makes a new password for the apps on the phone, and returns it with the user. It is no command either.
    fn phone_password(&self) -> Result<Value, String>;
    /// What the server offers and refuses: methods, commands, pipeline stages and filter fields.
    fn capabilities(&self) -> Result<Value, String>;
    /// The results of the jobs that ended.
    fn ended(&self) -> Result<Vec<(JobId, Envelope)>, String>;
    /// Starts a command as a program of its own, which goes on when the GUI is gone. `Err` says why it did not start.
    fn start_apart(&self, args: &[String]) -> Result<(), String>;
    /// Whether the server ends with the window, and what it does with it.
    fn ends_with_window(&self) -> bool;
    /// Remembers that `player` was started from this window, and must end with it; with `None`, that
    /// none must.
    fn own_player(&self, player: Option<&str>);
    /// The player that must end with the window.
    fn owned_player(&self) -> Option<String>;
    /// Remembers that `player` plays a preview for this window, over the music that waits: it ends with
    /// the window too. With `None`, there is none any more.
    fn own_preview(&self, player: Option<&str>);
    /// Reports what happens, until the window closes.
    fn listen(&self, report: &dyn Fn(Event));
}

#[derive(Debug, Deserialize)]
#[serde(tag = "type", rename_all = "lowercase")]
pub enum Event {
    /// The server answers. Anything may have changed since it last did.
    #[serde(skip)]
    Connected,
    /// The server is gone or does not start; another attempt follows.
    #[serde(skip)]
    Lost(String),
    Progress {
        job: JobId,
        #[serde(default)]
        done: Option<f64>,
        #[serde(default)]
        total: Option<f64>,
        #[serde(default)]
        message: String,
    },
    Log {
        #[serde(default)]
        job: JobId,
        #[serde(default)]
        level: String,
        message: String,
    },
    Finished {
        job: JobId,
        envelope: Envelope,
    },
    /// A request has to read many files first, and has read `done`.
    Reading {
        done: u64,
        total: u64,
    },
    /// Playlists or tracks changed, by anyone.
    Library,
    Player(Playback),
    /// A run began or ended, anywhere.
    Activity {
        entry: Entry,
    },
    /// Events were lost, because they were read too slowly.
    Missed,
    /// Of a newer server.
    #[serde(other)]
    Unknown,
}

/// What plays; times in seconds.
#[derive(Clone, Debug, Default, Deserialize, PartialEq)]
#[serde(default)]
pub struct Playback {
    pub player: Option<String>,
    pub state: State,
    pub artist: Option<String>,
    pub title: Option<String>,
    pub album: Option<String>,
    pub file: Option<String>,
    pub position: Option<f64>,
    pub duration: Option<f64>,
    pub volume: Option<f64>,
    pub can_seek: Option<bool>,
    /// Whether Next leads to another song; `None` if the player does not say.
    pub has_next: Option<bool>,
    /// The same for Previous.
    pub has_previous: Option<bool>,
    /// `None` if the player cannot do it, as for the two below.
    pub muted: Option<bool>,
    pub shuffle: Option<Shuffle>,
    /// What `shuffle` can be set to.
    pub shuffle_modes: Vec<Shuffle>,
    pub repeat: Option<Repeat>,
    /// Another one after every change of the queue; `None` if the player has none.
    pub queue_version: Option<i64>,
    /// What was chosen to play; `None` for a player that musicctl did not start.
    pub source: Option<PlayingSource>,
    /// Of a song that is streamed.
    pub url: Option<String>,
    /// It is not in the library: somebody listens before downloading it. What played before waits.
    pub preview: bool,
    /// Each artist of the song; `artist` has all in one text.
    pub artists: Vec<String>,
    /// That of the whole album.
    pub album_artist: Option<String>,
}

impl Playback {
    /// Whether it is in the library, or can get there.
    pub fn can_be_liked(&self) -> bool {
        self.file.is_some() || (self.preview && self.url.is_some())
    }

    /// What names the cover of the song, for the sleeve of one without. A suggestion has the same.
    pub fn cover_name(&self) -> Option<&str> {
        self.file.as_deref().or(self.url.as_deref()).or(self.title.as_deref())
    }

    /// Whether there is a song: in a player, or without one the last song, which can go on.
    pub fn has_song(&self) -> bool {
        self.player.is_some() || self.title.is_some()
    }
}

/// Where the songs come from.
#[derive(Clone, Debug, Deserialize, PartialEq, Eq)]
pub struct PlayingSource {
    pub kind: SourceKind,
    /// Of the playlist, artist..., or the words of a search; empty for the library.
    #[serde(default)]
    pub name: String,
    /// Of an album, if it is known.
    #[serde(default)]
    pub artist: Option<String>,
}

impl PlayingSource {
    /// Its page, if the window has one.
    pub fn page(&self) -> Option<Source> {
        let name = self.name.clone();
        match self.kind {
            SourceKind::Library => Some(Source::Library),
            SourceKind::Playlist => Some(Source::Playlist(name)),
            SourceKind::Artist => Some(Source::Artist(name)),
            SourceKind::Album => Some(Source::Album { artist: self.artist.clone()?, album: name }),
            SourceKind::Search => Some(Source::Search(name)),
            _ => None,
        }
    }
}

#[derive(Clone, Copy, Debug, Deserialize, PartialEq, Eq)]
#[serde(rename_all = "lowercase")]
pub enum SourceKind {
    Playlist,
    Library,
    Artist,
    Album,
    Search,
    /// The rule of a smart playlist, tried out.
    Smart,
    /// Any other query.
    Query,
    /// Of a newer server.
    #[serde(other)]
    Unknown,
}

#[derive(Clone, Copy, Debug, Default, Deserialize, PartialEq, Eq)]
#[serde(rename_all = "lowercase")]
pub enum State {
    Playing,
    Paused,
    #[default]
    Stopped,
}

/// The order of the songs.
#[derive(Clone, Copy, Debug, Deserialize, PartialEq, Eq)]
#[serde(rename_all = "lowercase")]
pub enum Shuffle {
    Off,
    On,
    /// Prefers what was not heard lately, and mixes the artists.
    Smart,
    /// Of a newer server.
    #[serde(other)]
    Unknown,
}

impl Shuffle {
    /// The word for `musicctl player shuffle`.
    pub fn word(self) -> &'static str {
        match self {
            Shuffle::Off => "off",
            Shuffle::On => "on",
            Shuffle::Smart => "smart",
            Shuffle::Unknown => "",
        }
    }
}

/// What plays after the last song, or after each.
#[derive(Clone, Copy, Debug, Deserialize, PartialEq, Eq)]
#[serde(rename_all = "lowercase")]
pub enum Repeat {
    Off,
    All,
    One,
    /// Of a newer server.
    #[serde(other)]
    Unknown,
}

impl Repeat {
    /// The word for `musicctl player repeat`.
    pub fn word(self) -> &'static str {
        match self {
            Repeat::Off => "off",
            Repeat::All => "all",
            Repeat::One => "one",
            Repeat::Unknown => "",
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn events_are_read_also_from_a_newer_server() {
        let read = |text: &str| serde_json::from_str::<Event>(text).unwrap();
        assert!(matches!(read(r#"{"type":"library","playlists":null}"#), Event::Library));
        let player = read(
            r#"{"type":"player","player":"mpv","state":"paused","position":1.5,"volume":null,"has_next":false,
                "shuffle":"genius","repeat":"one","queue_version":7,"source":{"kind":"radio","name":"x"}}"#,
        );
        let Event::Player(now) = player else { panic!("{player:?}") };
        assert_eq!((now.state, now.volume), (State::Paused, None));
        assert_eq!((now.has_next, now.has_previous), (Some(false), None));
        assert_eq!((now.shuffle, now.repeat), (Some(Shuffle::Unknown), Some(Repeat::One)));
        assert_eq!((now.muted, now.queue_version), (None, Some(7)));
        assert_eq!(now.source.map(|source| source.kind), Some(SourceKind::Unknown));
        assert!(matches!(read(r#"{"type":"weather","sun":true}"#), Event::Unknown));
    }
}
