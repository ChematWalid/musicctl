//! Tracks and playlists as musicctl lists them.

use std::collections::{HashMap, HashSet};

use serde::{Deserialize, Serialize};

use super::client::Client;
use super::collections::{self, About};
use crate::args;

/// Most results a search returns.
pub const SEARCH_LIMIT: usize = 500;

/// Where the listed tracks come from.
#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "lowercase")]
pub enum Source {
    Library,
    Playlist(String),
    Artist(String),
    /// `artist` is that of the whole album; empty when nobody is named.
    Album {
        artist: String,
        album: String,
    },
    /// Words found in tags or lyrics, anywhere in the library.
    Search(String),
}

impl Source {
    /// What its page is called.
    pub fn title(&self) -> String {
        match self {
            Source::Library => "Library".to_owned(),
            Source::Playlist(name) | Source::Artist(name) => name.clone(),
            Source::Album { album, .. } => album.clone(),
            Source::Search(words) => format!("Results for “{words}”"),
        }
    }
}

/// A playlist, with the numbers that musicctl counted.
#[derive(Clone, Debug, Default, PartialEq, Deserialize)]
#[serde(default)]
pub struct Playlist {
    pub name: String,
    pub tracks: usize,
    /// Seconds of the songs whose length is known; `untimed` is the number of the others.
    pub duration: u64,
    pub untimed: usize,
    pub artists: usize,
    /// Songs whose file is gone.
    pub missing: usize,
    /// The user pinned it to the top.
    pub favourite: bool,
    /// Seconds since 1970.
    pub updated: f64,
    pub created: f64,
    pub kind: Kind,
    /// The service that a followed one is copied from.
    pub source: Option<String>,
    /// The name of the rule that fills a smart one.
    pub rule: Option<String>,
    /// The day that a daily one is for, `2026-12-23`.
    pub day: Option<String>,
    /// The first files, whose covers stand for it.
    pub front: Vec<String>,
    /// Of all its songs; `None` until the history was read.
    pub plays: Option<u32>,
    pub last_played: Option<f64>,
    /// The name as it is compared: without case, accents and a leading "The".
    pub sort_name: String,
}

/// Who fills a playlist.
#[derive(Clone, Copy, Debug, Default, PartialEq, Eq, Hash, Deserialize)]
#[serde(rename_all = "lowercase")]
pub enum Kind {
    /// The user.
    #[default]
    Own,
    /// A rule.
    Smart,
    /// musicctl, with recommendations for one day.
    Daily,
    /// A sync, from a service.
    Followed,
}

#[derive(Clone, Debug, Default, PartialEq, Deserialize)]
#[serde(default)]
pub struct Track {
    /// Position in the playlist, from 1.
    pub index: usize,
    pub label: String,
    pub artist: String,
    /// Each of them; `artist` has all in one text.
    pub artists: Vec<String>,
    pub title: String,
    /// Filename in the library; identifies the track.
    pub file: String,
    /// Where a song that is not in the library can be had.
    pub url: String,
    /// Seconds.
    pub duration: u32,
    pub album: String,
    /// That of the whole album.
    pub album_artist: String,
    pub year: Option<u32>,
    /// Seconds since 1970.
    pub added: Option<f64>,
    pub plays: Option<u32>,
    pub last_played: Option<f64>,
    pub sort: SortTexts,
    /// Kept in the playlist by `sync`, because it was added by hand.
    pub pinned: bool,
    /// Its file is gone, so it cannot be played.
    #[serde(skip)]
    pub missing: bool,
    /// The lyric line a search matched, if any.
    #[serde(skip)]
    pub line: String,
}

/// What a song is compared by: its texts without case, accents and a leading "The".
#[derive(Clone, Debug, Default, PartialEq, Deserialize)]
#[serde(default)]
pub struct SortTexts {
    pub title: String,
    pub artist: String,
    pub album: String,
    pub disc: u32,
    pub track: u32,
}

/// How often and when something was played last: songs by their files, playlists by their names.
pub type Plays = HashMap<String, (u32, Option<f64>)>;

#[derive(Clone, Debug, Default, Deserialize)]
#[serde(default)]
pub struct Details {
    pub artist: String,
    pub artists: Vec<String>,
    pub title: String,
    pub album: String,
    pub album_artist: String,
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

/// The songs that are shown, and how much there is without the filter.
pub struct Listing {
    pub tracks: Vec<Track>,
    pub whole: Amount,
    /// Of an artist or album.
    pub about: Option<About>,
}

#[derive(Clone, Copy, Debug, Default, PartialEq)]
pub struct Amount {
    pub songs: usize,
    pub seconds: u64,
}

impl Amount {
    fn of(tracks: &[Track]) -> Amount {
        Amount { songs: tracks.len(), seconds: tracks.iter().map(|t| u64::from(t.duration)).sum() }
    }
}

/// The songs of `source` that pass `filter`, which may be empty.
pub fn listing(client: &dyn Client, source: &Source, filter: &str) -> Result<Listing, String> {
    if let Some((about, songs)) = collections::page(client, source)? {
        let whole = Amount::of(&songs);
        let tracks = if filter.is_empty() { songs } else { passing(client, songs, filter)? };
        return Ok(Listing { tracks, whole, about: Some(about) });
    }
    let tracks = tracks(client, source, filter)?;
    let whole = match filter.is_empty() {
        true => Amount::of(&tracks),
        false => Amount::of(&self::tracks(client, source, "")?),
    };
    Ok(Listing { tracks, whole, about: None })
}

/// Those of `songs` that pass `filter`.
fn passing(client: &dyn Client, songs: Vec<Track>, filter: &str) -> Result<Vec<Track>, String> {
    let passed: HashSet<_> =
        tracks(client, &Source::Library, filter)?.into_iter().map(|track| track.file).collect();
    Ok(songs.into_iter().filter(|song| passed.contains(&song.file)).collect())
}

pub fn playlists(client: &dyn Client) -> Result<Vec<Playlist>, String> {
    client.command(&args!["list"])?.data()
}

/// The plays of every playlist.
pub fn playlist_plays(client: &dyn Client) -> Result<Plays, String> {
    let playlists: Vec<Playlist> = client.command(&args!["list", "--playlists", "--with=plays"])?.data()?;
    Ok(playlists.into_iter().filter_map(|p| Some((p.name, (p.plays?, p.last_played)))).collect())
}

/// The plays of every song in the library. Read apart from the songs, as a long history takes a while.
pub fn plays(client: &dyn Client) -> Result<Plays, String> {
    let tracks: Vec<Track> = client.command(&args!["list", "--with=plays"])?.data()?;
    Ok(tracks.into_iter().filter_map(|t| Some((t.file, (t.plays?, t.last_played)))).collect())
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
        // The pages of artists and albums are read by `collections::page`.
        Source::Library | Source::Artist(_) | Source::Album { .. } => Ok(listed),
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

/// The playlist's `entries` with what is known of them in `listed`, which has the files that pass the filter.
fn merge_entries(entries: Vec<Track>, listed: Vec<Track>, filtered: bool) -> Vec<Track> {
    let known: HashMap<_, _> = listed.into_iter().map(|t| (t.file.clone(), t)).collect();
    let merge = |entry: Track| match known.get(&entry.file) {
        Some(track) => {
            Some(Track { index: entry.index, label: entry.label, pinned: entry.pinned, ..track.clone() })
        }
        None if filtered => None,
        None => Some(Track { title: entry.label.clone(), missing: true, ..entry }),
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
    let mut found: Vec<_> = hits
        .into_iter()
        .filter_map(|hit| Some(Track { line: hit.line, ..by_file.remove(&hit.file)? }))
        .collect();
    for (i, track) in found.iter_mut().enumerate() {
        track.index = i + 1;
    }
    found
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
}
