//! What the window needs from musicctl: every fact and every change comes through [`Client`].

use serde::Deserialize;
use serde::de::DeserializeOwned;
use serde_json::Value;

/// A command line without `musicctl`: `args!["list", "--", name]`.
#[macro_export]
macro_rules! args {
    ($($arg:expr),* $(,)?) => { Vec::from([$(String::from($arg)),*]) };
}

/// Identifies a job; whatever JSON value the server chose.
pub type JobId = Value;

/// The connection to musicctl. Calls block, so make them off the UI thread.
/// Errors are messages for the user.
pub trait Client: Send + Sync {
    /// Runs a command line and waits for its result. `Err` means that no result came back; a
    /// command that failed is an [`Envelope`] that says so.
    fn command(&self, args: &[String]) -> Result<Envelope, String>;
    /// Starts a command line that takes long; its progress and result arrive as events.
    fn start(&self, args: &[String]) -> Result<JobId, String>;
    fn cancel(&self, job: &JobId) -> Result<(), String>;
    /// The results of the jobs that ended.
    fn ended(&self) -> Result<Vec<(JobId, Envelope)>, String>;
    /// Remembers that `player` was started from this window, and must end with it.
    fn own_player(&self, player: &str);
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
    /// Playlists or tracks changed, by anyone.
    Library,
    Player(Playback),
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
    pub file: Option<String>,
    pub position: Option<f64>,
    pub duration: Option<f64>,
    pub volume: Option<f64>,
    pub can_seek: Option<bool>,
}

#[derive(Clone, Copy, Debug, Default, Deserialize, PartialEq, Eq)]
#[serde(rename_all = "lowercase")]
pub enum State {
    Playing,
    Paused,
    #[default]
    Stopped,
}

/// What `musicctl --json` answers, see `musicctl/ui/output.py`.
#[derive(Clone, Debug, Deserialize)]
pub struct Envelope {
    pub ok: bool,
    #[serde(default)]
    pub data: Value,
    #[serde(default)]
    pub error: Option<Failure>,
    pub meta: Meta,
}

#[derive(Clone, Debug, Deserialize)]
pub struct Failure {
    #[serde(rename = "type")]
    pub kind: String,
    pub message: String,
    pub exit_code: i32,
}

#[derive(Clone, Debug, Default, Deserialize)]
#[serde(default)]
pub struct Meta {
    pub warnings: Vec<String>,
    pub dry_run: bool,
}

impl Envelope {
    /// The data of a command that succeeded.
    pub fn data<T: DeserializeOwned>(self) -> Result<T, String> {
        if !self.ok {
            return Err(self.message());
        }
        read(self.data)
    }

    /// The player that the command started.
    pub fn started_player(&self) -> Option<&str> {
        // The `play` command says it at the top, a pipeline in the report of its stage, a program in
        // that of one of its statements.
        fn find(data: &Value) -> Option<&str> {
            let parts = ["actions", "statements"].iter().filter_map(|list| data[list].as_array());
            let mut parts = parts.flatten().rev();
            data["player"]
                .as_str()
                .or_else(|| parts.find_map(|part| find(part).or_else(|| find(&part["data"]))))
        }
        find(&self.data)
    }

    /// Whether the command worked but had nothing to return (exit code 1 without an exception).
    pub fn is_empty_result(&self) -> bool {
        self.data.is_null() && self.error.as_ref().is_some_and(|e| e.exit_code == 1 && e.is_bare())
    }

    /// Why the command failed.
    pub fn message(&self) -> String {
        match &self.error {
            Some(e) if !e.message.is_empty() => e.message.clone(),
            _ if !self.meta.warnings.is_empty() => self.meta.warnings.join("\n"),
            Some(e) => format!("musicctl failed with exit code {}", e.exit_code),
            None => "musicctl failed".into(),
        }
    }
}

impl Failure {
    /// Only an exit code: the command said what is wrong in its data or warnings.
    pub fn is_bare(&self) -> bool {
        self.kind == "ExitCode" && self.message.is_empty()
    }
}

pub fn read<T: DeserializeOwned>(value: Value) -> Result<T, String> {
    serde_json::from_value(value).map_err(|e| format!("Unexpected answer from musicctl: {e}"))
}

#[cfg(test)]
pub mod tests {
    use super::*;
    use serde_json::json;

    const NOTHING: &str = r#"{"ok": false, "command": "search", "data": null,
        "error": {"type": "ExitCode", "message": "", "exit_code": 1},
        "meta": {"version": "0.1.0", "dry_run": false, "warnings": ["Nothing found."]}}"#;

    fn envelope(text: &str) -> Envelope {
        serde_json::from_str(text).unwrap()
    }

    #[test]
    fn errors_have_a_message() {
        let failed = NOTHING.replace(r#""message": """#, r#""message": "Library is busy""#);
        assert_eq!(envelope(&failed).data::<Value>().unwrap_err(), "Library is busy");
        assert_eq!(envelope(NOTHING).message(), "Nothing found.");
    }

    #[test]
    fn only_an_empty_search_is_empty() {
        assert!(envelope(NOTHING).is_empty_result());
        assert!(!envelope(&NOTHING.replace("ExitCode", "MusicctlError")).is_empty_result());
    }

    #[test]
    fn events_are_read_also_from_a_newer_server() {
        let read = |text: &str| serde_json::from_str::<Event>(text).unwrap();
        assert!(matches!(read(r#"{"type":"library","playlists":null}"#), Event::Library));
        let player =
            read(r#"{"type":"player","player":"mpv","state":"paused","position":1.5,"volume":null}"#);
        assert!(matches!(player, Event::Player(Playback { state: State::Paused, volume: None, .. })));
        assert!(matches!(read(r#"{"type":"weather","sun":true}"#), Event::Unknown));
    }

    #[test]
    fn players_are_found_in_every_result() {
        let started = |data: Value| {
            let envelope = json!({"ok": true, "data": data, "meta": {"warnings": []}});
            read::<Envelope>(envelope).unwrap().started_player().map(str::to_owned)
        };
        let pipeline =
            json!({"tracks": [], "actions": [{"action": "add"}, {"action": "play", "player": "mpv"}]});
        assert_eq!(started(json!({"player": "mpv"})).as_deref(), Some("mpv"));
        assert_eq!(started(pipeline.clone()).as_deref(), Some("mpv"));
        assert_eq!(
            started(json!({"statements": [{"data": pipeline}, {"data": null}]})).as_deref(),
            Some("mpv")
        );
        assert_eq!(started(Value::Null), None);
    }
}
