//! The only connection to the library: every fact and every change comes from `musicctl`.

use std::collections::HashMap;
use std::ffi::OsString;
use std::io::Write;
use std::os::unix::process::CommandExt;
use std::process::{Command, Stdio};
use std::sync::{Mutex, PoisonError};
use std::time::Duration;

use serde::Deserialize;
use serde::de::DeserializeOwned;
use serde_json::{Value, json};

/// Most results a search returns.
const SEARCH_LIMIT: usize = 500;

/// Where the listed tracks come from.
#[derive(Clone, Debug, PartialEq, Eq)]
pub enum Source {
    Library,
    Playlist(String),
    /// Words found in tags or lyrics, anywhere in the library.
    Search(String),
}

#[derive(Clone, Debug, Deserialize)]
pub struct Playlist {
    pub name: String,
    pub tracks: usize,
}

#[derive(Clone, Debug, Deserialize)]
pub struct Track {
    pub label: String,
    pub artist: String,
    pub title: String,
    /// Filename in the library; identifies the track.
    pub file: String,
    /// Seconds.
    pub duration: u32,
    /// The lyric line a search matched, if any.
    #[serde(skip)]
    pub line: String,
}

#[derive(Clone, Debug, Deserialize)]
pub struct Details {
    pub artist: String,
    pub title: String,
    pub album: String,
    pub genre: String,
    pub year: u32,
    pub length: String,
    pub plays: u32,
    pub playlists: Vec<String>,
    pub file: String,
    pub lyrics: String,
}

/// What the interface needs from musicctl. Calls block, so make them off the UI thread.
/// Errors are messages for the user.
pub trait Client: Send + Sync {
    fn playlists(&self) -> Result<Vec<Playlist>, String>;
    /// Tracks of `source` that pass `filter` (musicctl's filter language; may be empty).
    fn tracks(&self, source: &Source, filter: &str) -> Result<Vec<Track>, String>;
    fn show(&self, file: &str) -> Result<Details, String>;
    /// Returns a summary of what changed. It starts with an English word: a name in Arabic there
    /// would turn the whole sentence right to left.
    fn add(&self, playlist: &str, tracks: &[Track]) -> Result<String, String>;
    /// Returns a summary of what changed, like `add`.
    fn remove(&self, playlist: &str, tracks: &[Track]) -> Result<String, String>;
    /// Plays `files` in the order of `source` (no files: all of it), instead of what plays now.
    /// Returns when the player exits.
    fn play(&self, source: &Source, files: &[String]) -> Result<(), String>;
    /// Stops the player `play` started, if it still runs.
    fn stop(&self) -> Result<(), String>;
}

/// Runs the `musicctl` command once per call.
pub struct Subprocess {
    program: OsString,
    config: Option<OsString>,
    /// Process group of the running player.
    player: Mutex<Option<u32>>,
}

impl Subprocess {
    pub fn new(program: OsString, config: Option<OsString>) -> Subprocess {
        Subprocess { program, config, player: Mutex::new(None) }
    }

    fn command(&self, args: &[&str]) -> Command {
        let mut command = Command::new(&self.program);
        command.arg("--json");
        if let Some(config) = &self.config {
            command.arg("--config").arg(config);
        }
        command.args(args).stdin(Stdio::null()).stdout(Stdio::piped()).stderr(Stdio::piped());
        // JSON is UTF-8 whatever the locale, also where the desktop starts programs without one.
        command.env("PYTHONUTF8", "1");
        command
    }

    fn start_error(&self, error: &std::io::Error) -> String {
        format!("Cannot run {}: {error}", self.program.to_string_lossy())
    }

    fn call(&self, args: &[&str], stdin: Option<&Value>) -> Result<Envelope, String> {
        let mut command = self.command(args);
        if stdin.is_some() {
            command.stdin(Stdio::piped());
        }
        let mut child = command.spawn().map_err(|e| self.start_error(&e))?;
        if let (Some(value), Some(mut pipe)) = (stdin, child.stdin.take()) {
            // A failed write means musicctl exited early; its own message says why.
            let _ = pipe.write_all(value.to_string().as_bytes());
        }
        let output = child.wait_with_output().map_err(|e| self.start_error(&e))?;
        parse_envelope(&output.stdout, &output.stderr)
    }

    /// `musicctl COMMAND --playlist=NAME` with the tracks on stdin, as JSON.
    fn edit(&self, command: &str, playlist: &str, tracks: &[Track]) -> Result<Envelope, String> {
        let rows: Vec<_> = tracks.iter().map(|t| json!({"label": t.label, "file": t.file})).collect();
        self.call(&[command, &format!("--playlist={playlist}")], Some(&Value::from(rows)))
    }
}

impl Client for Subprocess {
    fn playlists(&self) -> Result<Vec<Playlist>, String> {
        self.call(&["list"], None)?.data()
    }

    fn tracks(&self, source: &Source, filter: &str) -> Result<Vec<Track>, String> {
        // A blank (not empty) filter matches everything, and makes `list` without a name mean
        // the library instead of the playlists.
        let filter = format!("--where={filter} ");
        let mut args = vec!["list", &filter];
        if let Source::Playlist(name) = source {
            args.extend(["--", name]);
        }
        let Source::Search(words) = source else {
            return self.call(&args, None)?.data();
        };
        let limit = format!("--limit={SEARCH_LIMIT}");
        let found = self.call(&["search", &limit, "--", words], None)?;
        if found.is_empty_result() {
            return Ok(Vec::new());
        }
        Ok(merge_hits(found.data()?, self.call(&args, None)?.data()?))
    }

    fn show(&self, file: &str) -> Result<Details, String> {
        self.call(&["show", "--", file], None)?.data()
    }

    fn add(&self, playlist: &str, tracks: &[Track]) -> Result<String, String> {
        let envelope = self.edit("add", playlist, tracks)?;
        let Some(result) = envelope.data["results"].as_object().and_then(|r| r.values().next()) else {
            return Err(envelope.message());
        };
        let summary = format!("Added {} to {playlist}, skipped {}", result["added"], result["skipped"]);
        if envelope.ok { Ok(summary) } else { Err(format!("{summary}. {}", envelope.message())) }
    }

    fn remove(&self, playlist: &str, tracks: &[Track]) -> Result<String, String> {
        #[derive(Deserialize)]
        struct Removed {
            removed: HashMap<String, Vec<String>>,
        }
        let removed: Removed = self.edit("remove", playlist, tracks)?.data()?;
        let count: usize = removed.removed.values().map(Vec::len).sum();
        Ok(format!("Removed {count} from {playlist}"))
    }

    fn play(&self, source: &Source, files: &[String]) -> Result<(), String> {
        let mut command = self.command(&["query", &play_pipeline(source, files)]);
        // Its own process group, so that `stop` reaches the player musicctl starts.
        command.process_group(0);
        let child = {
            self.stop()?;
            let mut player = self.player.lock().unwrap_or_else(PoisonError::into_inner);
            let child = command.spawn().map_err(|e| self.start_error(&e))?;
            *player = Some(child.id());
            child
        };
        let pid = child.id();
        let output = child.wait_with_output();
        let mut player = self.player.lock().unwrap_or_else(PoisonError::into_inner);
        if *player == Some(pid) {
            *player = None;
        }
        let output = output.map_err(|e| self.start_error(&e))?;
        let envelope = parse_envelope(&output.stdout, &output.stderr)?;
        if envelope.ok { Ok(()) } else { Err(envelope.message()) }
    }

    fn stop(&self) -> Result<(), String> {
        // Taken first: `play` needs the lock to see that its player has ended.
        let player = self.player.lock().unwrap_or_else(PoisonError::into_inner).take();
        interrupt(player)
    }
}

/// Sends Ctrl+C to a process group: musicctl then ends the player and removes its temporary files.
/// A program started by a script with `&` ignores Ctrl+C, so what still runs after 2 s is terminated.
fn interrupt(group: Option<u32>) -> Result<(), String> {
    let Some(group) = group else {
        return Ok(());
    };
    // Whether the group existed.
    let kill = |signal: &str| {
        Command::new("kill")
            .args([signal, "--", &format!("-{group}")])
            .stderr(Stdio::null())
            .status()
            .map(|status| status.success())
            .map_err(|e| format!("Cannot stop the player: {e}"))
    };
    kill("-INT")?;
    for _ in 0..20 {
        if !kill("-0")? {
            return Ok(());
        }
        std::thread::sleep(Duration::from_millis(100));
    }
    kill("-TERM").map(|_| ())
}

/// What `musicctl --json` prints, see `musicctl/ui/output.py`.
#[derive(Debug, Deserialize)]
struct Envelope {
    ok: bool,
    data: Value,
    error: Option<Failure>,
    meta: Meta,
}

#[derive(Debug, Deserialize)]
struct Failure {
    #[serde(rename = "type")]
    kind: String,
    message: String,
    exit_code: i32,
}

#[derive(Debug, Deserialize)]
struct Meta {
    warnings: Vec<String>,
}

impl Envelope {
    fn data<T: DeserializeOwned>(self) -> Result<T, String> {
        if !self.ok {
            return Err(self.message());
        }
        serde_json::from_value(self.data).map_err(|e| format!("Unexpected answer from musicctl: {e}"))
    }

    /// Whether the command worked but had nothing to return (exit code 1 without an exception).
    fn is_empty_result(&self) -> bool {
        self.data.is_null()
            && self
                .error
                .as_ref()
                .is_some_and(|e| e.exit_code == 1 && e.kind == "ExitCode" && e.message.is_empty())
    }

    /// Why the command failed.
    fn message(&self) -> String {
        match &self.error {
            Some(e) if !e.message.is_empty() => e.message.clone(),
            _ if !self.meta.warnings.is_empty() => self.meta.warnings.join("\n"),
            Some(e) => format!("musicctl failed with exit code {}", e.exit_code),
            None => "musicctl failed".into(),
        }
    }
}

/// The envelope at the end of `stdout`, after anything a player printed. Without one, the error is
/// the last line of `stderr`.
fn parse_envelope(stdout: &[u8], stderr: &[u8]) -> Result<Envelope, String> {
    let text = String::from_utf8_lossy(stdout);
    // Only the envelope's own brace stands alone on a line: what is inside it is indented.
    let start = text.rfind("\n{\n").map_or(0, |i| i + 1);
    serde_json::from_str(&text[start..]).map_err(|e| {
        let stderr = String::from_utf8_lossy(stderr);
        match stderr.lines().rfind(|line| !line.trim().is_empty()) {
            Some(line) => line.trim().to_owned(),
            None => format!("Unexpected answer from musicctl: {e}"),
        }
    })
}

#[derive(Deserialize)]
struct Hit {
    file: String,
    line: String,
}

/// The `tracks` that were found, best match first.
fn merge_hits(hits: Vec<Hit>, tracks: Vec<Track>) -> Vec<Track> {
    let mut by_file: HashMap<_, _> = tracks.into_iter().map(|t| (t.file.clone(), t)).collect();
    hits.into_iter().filter_map(|hit| Some(Track { line: hit.line, ..by_file.remove(&hit.file)? })).collect()
}

/// Pipeline that plays `files` (none: everything) of `source`. The user's filter never becomes part
/// of a pipeline, where a `|` in it would start another stage.
fn play_pipeline(source: &Source, files: &[String]) -> String {
    let tracks = match source {
        Source::Library => "library".to_owned(),
        Source::Playlist(name) => format!("list -- {}", quote(name)),
        Source::Search(words) => format!("search --limit {SEARCH_LIMIT} -- {}", quote(words)),
    };
    if files.is_empty() {
        return format!("{tracks} | play");
    }
    format!("{tracks} | where file~{} | play", file_pattern(files))
}

/// `text` as one argument of a pipeline stage (`musicctl/query/pipeline.py`).
fn quote(text: &str) -> String {
    format!("\"{}\"", text.replace('\\', r"\\").replace('"', "\\\""))
}

/// Quoted regular expression that matches exactly `files`. Filter values have no escape for quotes,
/// so special characters are written as `\xNN`, which the pipeline and the filter parser pass on.
fn file_pattern(files: &[String]) -> String {
    let mut pattern = String::from("\"^(?-i:");
    for (i, file) in files.iter().enumerate() {
        if i > 0 {
            pattern.push('|');
        }
        for c in file.chars() {
            if c.is_ascii_alphanumeric() || !c.is_ascii() || " -_,&".contains(c) {
                pattern.push(c);
            } else {
                pattern.push_str(&format!("\\x{:02x}", u32::from(c)));
            }
        }
    }
    pattern + ")\\Z\""
}

#[cfg(test)]
mod tests {
    use super::*;

    fn envelope(stdout: &str) -> Envelope {
        parse_envelope(stdout.as_bytes(), b"").unwrap()
    }

    const NOTHING: &str = r#"{"ok": false, "command": "search", "data": null,
        "error": {"type": "ExitCode", "message": "", "exit_code": 1},
        "meta": {"version": "0.1.0", "dry_run": false, "warnings": ["Nothing found."]}}"#;

    #[test]
    fn reads_rows() {
        let tracks: Vec<Track> = envelope(
            r#"{"ok": true, "command": "list", "data": [{"index": 1, "label": "فيروز - نسم",
            "artist": "فيروز", "title": "نسم", "file": "فيروز - نسم.mp3", "url": "", "duration": 125}],
            "error": null, "meta": {"version": "0.1.0", "dry_run": false, "warnings": []}}"#,
        )
        .data()
        .unwrap();
        assert_eq!((tracks[0].title.as_str(), tracks[0].duration), ("نسم", 125));
    }

    #[test]
    fn skips_what_the_player_printed() {
        let noisy = "{\nAV: 00:01\n{\n  \"ok\": true,\n  \"data\": {\n  },\n  \"error\": null,\n  \"meta\": {\n    \"warnings\": []\n  }\n}\n";
        assert!(envelope(noisy).ok);
    }

    #[test]
    fn errors_have_a_message() {
        let failed = NOTHING.replace(r#""message": """#, r#""message": "Library is busy""#);
        assert_eq!(envelope(&failed).data::<Vec<Track>>().unwrap_err(), "Library is busy");
        assert_eq!(envelope(NOTHING).message(), "Nothing found.");
        let usage = b"usage: musicctl\nmusicctl: error: bad choice\n";
        assert_eq!(parse_envelope(b"", usage).unwrap_err(), "musicctl: error: bad choice");
        assert!(parse_envelope(b"", b"").is_err());
    }

    #[test]
    fn only_an_empty_search_is_empty() {
        assert!(envelope(NOTHING).is_empty_result());
        assert!(!envelope(&NOTHING.replace("ExitCode", "MusicctlError")).is_empty_result());
    }

    #[test]
    fn hits_keep_their_order_and_the_filter() {
        let track = |file: &str| Track {
            label: String::new(),
            artist: String::new(),
            title: String::new(),
            file: file.into(),
            duration: 0,
            line: String::new(),
        };
        let hit = |file: &str| Hit { file: file.into(), line: format!("in {file}") };
        let merged = merge_hits(vec![hit("b"), hit("filtered"), hit("a")], vec![track("a"), track("b")]);
        let lines: Vec<_> = merged.iter().map(|t| t.line.as_str()).collect();
        assert_eq!(lines, ["in b", "in a"]);
    }

    #[test]
    fn pipelines_quote_text() {
        assert_eq!(play_pipeline(&Source::Library, &[]), "library | play");
        let name = Source::Playlist(r#"Don't | "x" \ (y)"#.into());
        assert_eq!(play_pipeline(&name, &[]), r#"list -- "Don't | \"x\" \\ (y)" | play"#);
        assert_eq!(
            play_pipeline(&Source::Search("a b".into()), &["It\"s (é) $1.mp3".into(), "b".into()]),
            r#"search --limit 500 -- "a b" | where file~"^(?-i:It\x22s \x28é\x29 \x241\x2emp3|b)\Z" | play"#
        );
    }

    /// Runs `script` as musicctl.
    fn fake(script: &str) -> Subprocess {
        use std::os::unix::fs::PermissionsExt;
        use std::sync::atomic::{AtomicU32, Ordering};
        static COUNT: AtomicU32 = AtomicU32::new(0);
        let n = COUNT.fetch_add(1, Ordering::Relaxed);
        let path = std::env::temp_dir().join(format!("musicctl-gui-test-{}-{n}", std::process::id()));
        std::fs::write(&path, format!("#!/bin/sh\nrm -- \"$0\"\n{script}\n")).unwrap();
        std::fs::set_permissions(&path, std::fs::Permissions::from_mode(0o700)).unwrap();
        Subprocess::new(path.into(), Some("/my config.toml".into()))
    }

    const REPLY: &str = r#"printf '{"ok": true, "data": {"results": {"P": {"added": 1, "skipped": 0}}}, "error": null, "meta": {"warnings": []}}'"#;

    #[test]
    fn user_text_is_one_argument() {
        let check = r#"[ "$1|$2|$3|$4|$5|$#" = "--json|--config|/my config.toml|add|--playlist=-x; \$(y)|5" ] || exit 9
            [ "$(cat)" = '[{"file":"a.mp3","label":"a"}]' ] || exit 9"#;
        let track: Track =
            serde_json::from_str(r#"{"label":"a","artist":"","title":"a","file":"a.mp3","duration":1}"#)
                .unwrap();
        let summary = fake(&format!("{check}\n{REPLY}")).add("-x; $(y)", &[track]);
        assert_eq!(summary.unwrap(), "Added 1 to -x; $(y), skipped 0");
    }

    #[test]
    fn a_missing_program_is_an_error() {
        let client = Subprocess::new("/nonexistent/musicctl".into(), None);
        assert!(client.playlists().unwrap_err().starts_with("Cannot run /nonexistent/musicctl"));
    }

    #[test]
    fn stop_ends_a_player_that_ignores_ctrl_c() {
        let client = fake("trap '' INT\nsleep 60");
        std::thread::scope(|scope| {
            let playing = scope.spawn(|| client.play(&Source::Library, &[]));
            while client.player.lock().unwrap().is_none() {
                std::thread::yield_now();
            }
            client.stop().unwrap();
            assert!(playing.join().unwrap().is_err());
        });
    }
}
