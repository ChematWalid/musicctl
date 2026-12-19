//! Tracks and playlists as musicctl lists them, and the pipelines that pick some of them.

use std::collections::HashMap;

use serde::Deserialize;

use crate::args;
use crate::client::Client;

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

#[derive(Clone, Debug, Default, PartialEq, Deserialize)]
#[serde(default)]
pub struct Track {
    /// Position in the playlist, from 1.
    pub index: usize,
    pub label: String,
    pub artist: String,
    pub title: String,
    /// Filename in the library; identifies the track.
    pub file: String,
    /// Seconds.
    pub duration: u32,
    /// Kept in the playlist by `sync`, because it was added by hand.
    pub pinned: bool,
    /// The lyric line a search matched, if any.
    #[serde(skip)]
    pub line: String,
}

#[derive(Clone, Debug, Default, Deserialize)]
#[serde(default)]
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
    pub timed: Vec<Line>,
}

/// A lyric line; times in seconds.
#[derive(Clone, Debug, Default, Deserialize)]
pub struct Line {
    pub start: f64,
    pub text: String,
    /// Empty when only the line is timed.
    #[serde(default)]
    pub words: Vec<Word>,
}

#[derive(Clone, Debug, Default, Deserialize)]
pub struct Word {
    pub start: f64,
    /// With the space that follows it.
    pub text: String,
}

pub fn playlists(client: &dyn Client) -> Result<Vec<Playlist>, String> {
    client.command(&args!["list"])?.data()
}

/// Tracks of `source` that pass `filter` (musicctl's filter language; may be empty).
pub fn tracks(client: &dyn Client, source: &Source, filter: &str) -> Result<Vec<Track>, String> {
    // A blank (not empty) filter matches everything, and makes `list` without a name mean the
    // library instead of the playlists.
    let mut args = args!["list", format!("--where={filter} ")];
    if let Source::Playlist(name) = source {
        args.extend(args!["--", name.as_str()]);
    }
    let listed: Vec<Track> = client.command(&args)?.data()?;
    match source {
        Source::Library => Ok(listed),
        Source::Playlist(name) => {
            // Only the plain list has the pins, and the entries whose file is gone.
            let entries = client.command(&args!["list", "--", name.as_str()])?.data()?;
            Ok(merge_entries(entries, listed, !filter.trim().is_empty()))
        }
        Source::Search(words) => {
            let search = args!["search", format!("--limit={SEARCH_LIMIT}"), "--", words.as_str()];
            let found = client.command(&search)?;
            if found.is_empty_result() {
                return Ok(Vec::new());
            }
            Ok(merge_hits(found.data()?, listed))
        }
    }
}

pub fn show(client: &dyn Client, file: &str) -> Result<Details, String> {
    client.command(&args!["show", "--", file])?.data()
}

/// The playlist's `entries` with the names in `listed`, which has the files that pass the filter.
fn merge_entries(entries: Vec<Track>, listed: Vec<Track>, filtered: bool) -> Vec<Track> {
    let names: HashMap<_, _> = listed.into_iter().map(|t| (t.file, (t.artist, t.title))).collect();
    let merge = |entry: Track| match names.get(&entry.file) {
        Some((artist, title)) => Some(Track { artist: artist.clone(), title: title.clone(), ..entry }),
        None if filtered => None,
        None => Some(Track { title: entry.label.clone(), ..entry }),
    };
    entries.into_iter().filter_map(merge).collect()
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

/// Start of a pipeline: `files` (none: everything) of `source`, in its order. The user's filter never
/// becomes part of a pipeline, where a `|` in it would start another stage.
pub fn pick(source: &Source, files: &[String]) -> String {
    let tracks = match source {
        Source::Library => "library".to_owned(),
        Source::Playlist(name) => format!("list -- {}", quote(name)),
        Source::Search(words) => format!("search --limit {SEARCH_LIMIT} -- {}", quote(words)),
    };
    if files.is_empty() { tracks } else { format!("{tracks} | where file~{}", file_pattern(files)) }
}

/// `text` as one argument of a pipeline stage (`musicctl/query/lexer.py`).
pub fn quote(text: &str) -> String {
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

/// The `--to` of `playlist move` that drops the entries at `positions` (from 1) into the gap before
/// row `gap` (from 0) of the list as it is now. `None`: they are there already.
pub fn move_target(positions: &[usize], gap: usize) -> Option<usize> {
    let before = positions.iter().filter(|&&p| p <= gap).count();
    let to = gap - before + 1;
    let there = positions.iter().enumerate().all(|(i, &p)| p == to + i);
    (!there && !positions.is_empty()).then_some(to)
}

pub fn count_tracks(count: usize) -> String {
    format!("{count} track{}", if count == 1 { "" } else { "s" })
}

/// Minutes and seconds.
pub fn clock(seconds: f64) -> String {
    let seconds = seconds.max(0.0) as u64;
    match seconds / 3600 {
        0 => format!("{}:{:02}", seconds / 60, seconds % 60),
        hours => format!("{hours}:{:02}:{:02}", seconds / 60 % 60, seconds % 60),
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn track(file: &str) -> Track {
        Track { label: format!("label {file}"), file: file.into(), ..Track::default() }
    }

    #[test]
    fn hits_keep_their_order_and_the_filter() {
        let hit = |file: &str| Hit { file: file.into(), line: format!("in {file}") };
        let merged = merge_hits(vec![hit("b"), hit("filtered"), hit("a")], vec![track("a"), track("b")]);
        let lines: Vec<_> = merged.iter().map(|t| t.line.as_str()).collect();
        assert_eq!(lines, ["in b", "in a"]);
    }

    #[test]
    fn playlists_keep_duplicates_and_missing_files() {
        let entry = |index, file| Track { index, pinned: true, ..track(file) };
        let entries = vec![entry(1, "a"), entry(2, "gone"), entry(3, "a")];
        let listed = vec![Track { title: "A".into(), ..track("a") }];
        let rows = |filtered| -> Vec<_> {
            let merged = merge_entries(entries.clone(), listed.clone(), filtered);
            merged.into_iter().map(|t| (t.index, t.title)).collect()
        };
        assert_eq!(rows(false), [(1, "A".into()), (2, "label gone".into()), (3, "A".into())]);
        assert_eq!(rows(true), [(1, "A".into()), (3, "A".into())]);
    }

    #[test]
    fn pipelines_quote_text() {
        assert_eq!(pick(&Source::Library, &[]), "library");
        let name = Source::Playlist(r#"Don't | "x" \ (y)"#.into());
        assert_eq!(pick(&name, &[]), r#"list -- "Don't | \"x\" \\ (y)""#);
        assert_eq!(
            pick(&Source::Search("a b".into()), &["It\"s (é) $1.mp3".into(), "b".into()]),
            r#"search --limit 500 -- "a b" | where file~"^(?-i:It\x22s \x28é\x29 \x241\x2emp3|b)\Z""#
        );
    }

    #[test]
    fn moves_go_to_the_gap() {
        // a b c d e: the result of removing the entries and inserting them as a block at the target.
        let moved = |positions: &[usize], gap| {
            move_target(positions, gap).map(|to| {
                let mut rest: Vec<_> =
                    "abcde".chars().enumerate().filter(|(i, _)| !positions.contains(&(i + 1))).collect();
                let block = positions.iter().map(|&p| (p, "abcde".chars().nth(p - 1).unwrap()));
                rest.splice(to - 1..to - 1, block);
                rest.into_iter().map(|(_, c)| c).collect::<String>()
            })
        };
        assert_eq!(moved(&[1], 3).as_deref(), Some("bcade"));
        assert_eq!(moved(&[4], 1).as_deref(), Some("adbce"));
        assert_eq!(moved(&[1, 5], 3).as_deref(), Some("bcaed"));
        assert_eq!(moved(&[2], 5).as_deref(), Some("acdeb"));
        assert_eq!(moved(&[2], 1), None);
        assert_eq!(moved(&[2], 2), None);
        assert_eq!(moved(&[2, 3], 2), None);
    }

    #[test]
    fn clocks() {
        assert_eq!(
            (clock(65.9), clock(3_605.0), clock(-1.0)),
            ("1:05".into(), "1:00:05".into(), "0:00".into())
        );
    }
}
