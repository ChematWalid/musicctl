//! Playlists that musicctl fills by rules: the rules in plain words, and what can be done to them.

use std::collections::HashMap;

use cpui::Ui;
use serde::{Deserialize, Serialize};

use super::jobs::report;
use super::library::Source;
use super::shared::Shared;
use crate::args;
use crate::text::{capital, clock, count_tracks};

/// The tracks that rules find now, by the rule's name.
pub type Preview = HashMap<String, Vec<String>>;

/// What a playlist is filled with, as `musicctl smart` reads and writes it.
#[derive(Clone, Debug, Deserialize, PartialEq, Serialize)]
#[serde(default)]
pub struct Rule {
    #[serde(skip_serializing)]
    pub name: String,
    /// Tracks in its playlist; `None` before it is built.
    #[serde(skip_serializing)]
    pub tracks: Option<usize>,
    pub source: Vec<String>,
    pub artist: Vec<String>,
    /// A regular expression.
    pub title: String,
    pub genre: Vec<String>,
    pub year_min: u32,
    pub year_max: u32,
    /// Seconds.
    pub duration_min: u32,
    pub duration_max: u32,
    pub in_playlist: Vec<String>,
    pub not_in_playlist: Vec<String>,
    pub played_min: u32,
    /// -1: any number.
    pub played_max: i32,
    pub played_within_days: u32,
    pub never_played: bool,
    pub added_within_days: u32,
    /// A filter as in queries.
    #[serde(rename = "where")]
    pub filter: String,
    pub sort: String,
    pub reverse: bool,
    pub limit: u32,
    /// Where plays are counted; empty: as in the settings.
    pub history: String,
}

impl Default for Rule {
    /// Every track, in no order.
    fn default() -> Self {
        Rule {
            name: String::new(),
            tracks: None,
            source: Vec::new(),
            artist: Vec::new(),
            title: String::new(),
            genre: Vec::new(),
            year_min: 0,
            year_max: 0,
            duration_min: 0,
            duration_max: 0,
            in_playlist: Vec::new(),
            not_in_playlist: Vec::new(),
            played_min: 0,
            played_max: -1,
            played_within_days: 0,
            never_played: false,
            added_within_days: 0,
            filter: String::new(),
            sort: "none".into(),
            reverse: false,
            limit: 0,
            history: String::new(),
        }
    }
}

/// A rule to begin with.
#[derive(Clone, Deserialize)]
pub struct Starter {
    pub name: String,
    pub about: String,
    pub rule: Rule,
}

/// The orders of a rule, each as it is and reversed.
pub const ORDERS: [(&str, &str, &str); 11] = [
    ("plays", "most played first", "least played first"),
    ("last_played", "played most recently first", "played longest ago first"),
    ("added", "newest first", "oldest first"),
    ("artist", "by artist", "by artist, from Z to A"),
    ("title", "by title", "by title, from Z to A"),
    ("album", "by album", "by album, from Z to A"),
    ("genre", "by genre", "by genre, from Z to A"),
    ("duration", "shortest first", "longest first"),
    ("year", "earliest year first", "latest year first"),
    ("random", "in random order", "in random order"),
    ("none", "in the usual order", "in the usual order, reversed"),
];

impl Rule {
    /// As `--rule` takes it.
    pub fn json(&self) -> String {
        serde_json::to_string(self).expect("a rule is plain data")
    }

    /// "Genre Jazz, played at least 3 times; at most 50, most played first".
    pub fn describe(&self) -> String {
        let mut parts = Vec::new();
        let mut say = |yes: bool, text: String| parts.extend(yes.then_some(text));
        say(!self.source.is_empty(), format!("from {}", list(&self.source, "or")));
        say(!self.genre.is_empty(), format!("genre {}", list(&self.genre, "or")));
        say(!self.artist.is_empty(), format!("by {}", list(&self.artist, "or")));
        say(!self.title.is_empty(), format!("title like “{}”", self.title));
        match (self.year_min, self.year_max) {
            (0, 0) => {}
            (from, 0) => say(true, format!("from {from} or later")),
            (0, to) => say(true, format!("from {to} or earlier")),
            (from, to) if from == to => say(true, format!("from {from}")),
            (from, to) => say(true, format!("from {from} to {to}")),
        }
        let length = |seconds: u32| clock(f64::from(seconds));
        say(self.duration_min > 0, format!("at least {} long", length(self.duration_min)));
        say(self.duration_max > 0, format!("at most {} long", length(self.duration_max)));
        say(!self.in_playlist.is_empty(), format!("in {}", list(&self.in_playlist, "and")));
        say(!self.not_in_playlist.is_empty(), format!("not in {}", list(&self.not_in_playlist, "or")));
        self.describe_plays(&mut say);
        say(self.added_within_days > 0, format!("added in the last {}", days(self.added_within_days)));
        describe_filter(&self.filter, &mut say);
        if parts.is_empty() {
            parts.push("every song in the library".into());
        }
        let mut text = capital(&parts.join(", "));
        let order = ORDERS.iter().find(|(key, ..)| *key == self.sort);
        let order = order.map(|&(_, usual, reversed)| if self.reverse { reversed } else { usual });
        let order = order.filter(|_| self.sort != "none" || self.reverse);
        let limit = (self.limit > 0).then(|| format!("at most {}", self.limit));
        let end = limit.into_iter().chain(order.map(str::to_owned)).collect::<Vec<_>>().join(", ");
        if !end.is_empty() {
            text = format!("{text}; {end}");
        }
        text
    }

    fn describe_plays(&self, say: &mut impl FnMut(bool, String)) {
        let within = match self.played_within_days {
            0 => String::new(),
            n => format!(" in the last {}", days(n)),
        };
        if self.never_played || self.played_max == 0 {
            let text = if within.is_empty() { "never played".into() } else { format!("not played{within}") };
            return say(true, text);
        }
        let (least, most) = (self.played_min, self.played_max);
        say(least > 0, format!("played at least {}{within}", times(least)));
        if let Ok(most) = u32::try_from(most) {
            let within = if least > 0 { "" } else { within.as_str() };
            say(true, format!("played at most {}{within}", times(most)));
        } else if least == 0 {
            say(!within.is_empty(), format!("with the plays{within}"));
        }
    }
}

/// The terms about plays and dates in words; any other filter as it was written.
fn describe_filter(filter: &str, say: &mut impl FnMut(bool, String)) {
    let term = |text: &str| {
        let at = text.find(|c: char| !c.is_ascii_lowercase() && c != '_')?;
        let (field, rest) = text.split_at(at);
        let digits = rest.find(|c: char| c.is_ascii_digit())?;
        let (operator, number) = rest.split_at(digits);
        let n: u32 = number.parse().ok()?;
        match (field, operator) {
            ("plays", ":" | "=") if n == 0 => Some("never played".into()),
            ("plays", ":" | "=") => Some(format!("played {}", times(n))),
            ("plays", ">=") => Some(format!("played at least {}", times(n))),
            ("plays", ">") => Some(format!("played more than {}", times(n))),
            ("plays", "<=") => Some(format!("played at most {}", times(n))),
            ("plays", "<") => Some(format!("played fewer than {}", times(n))),
            ("last_played", ">" | ">=") => Some(format!("not in the last {}", days(n))),
            ("last_played", "<" | "<=") => Some(format!("played in the last {}", days(n))),
            ("added", ">" | ">=") => Some(format!("added more than {} ago", days(n))),
            ("added", "<" | "<=") => Some(format!("added in the last {}", days(n))),
            _ => None,
        }
    };
    let words = filter.split_whitespace().filter(|word| !word.eq_ignore_ascii_case("and"));
    let mut terms: Option<Vec<String>> = words.map(term).collect();
    match &mut terms {
        Some(terms) => {
            // "Played at least 3 times, not in the last 180 days", but not without the first part.
            if let Some(first) = terms.first_mut()
                && let Some(rest) = first.strip_prefix("not in")
            {
                *first = format!("not played in{rest}");
            }
            say(!terms.is_empty(), terms.join(", "));
        }
        None => say(true, format!("matching “{}”", filter.trim())),
    }
}

fn times(n: u32) -> String {
    if n == 1 { "once".into() } else { format!("{n} times") }
}

fn days(n: u32) -> String {
    if n == 1 { "day".into() } else { format!("{n} days") }
}

/// "A, B or C".
fn list(names: &[String], last: &str) -> String {
    match names {
        [names @ .., end] if !names.is_empty() => format!("{} {last} {end}", names.join(", ")),
        _ => names.concat(),
    }
}

/// Title of the job that fills the playlist `name`.
pub fn rebuild_title(name: &str) -> String {
    format!("Rebuild {name}")
}

pub const REBUILD_ALL: &str = "Rebuild smart playlists";

impl Shared {
    /// Shows the playlist that `rule` fills, and fills it first if that was never done.
    pub fn open_smart(&mut self, ui: &mut Ui<'_>, rule: &Rule) {
        let name = rule.name.clone();
        if rule.tracks.is_some() {
            self.later(ui, |gui, ui| gui.open(ui, Source::Playlist(name)));
        } else {
            self.build_smart(ui, name, true);
        }
    }

    pub fn rebuild_smart(&mut self, ui: &Ui<'_>, name: String) {
        self.build_smart(ui, name, false);
    }

    fn build_smart(&mut self, ui: &Ui<'_>, name: String, open: bool) {
        let args = args!["smart", "refresh", "--", name.as_str()];
        let title = rebuild_title(&name);
        self.start(ui, title.clone(), args, move |gui, ui, result| {
            gui.smart.reload();
            let Some(envelope) = result.as_ref().ok().filter(|e| e.ok) else {
                report(gui, ui, &title, result);
                return;
            };
            let found = envelope.data[0]["tracks"].as_u64().unwrap_or_default();
            let done = format!("{name} has {} now", count_tracks(found as usize));
            gui.shared.changed(ui, &name, &done);
            // Only if the user still waits for it here.
            if open && gui.page == crate::app::Page::Smart {
                gui.open(ui, Source::Playlist(name));
            }
        });
    }

    pub fn rebuild_all_smart(&mut self, ui: &mut Ui<'_>) {
        let text = "Their songs are replaced by what the rules find now. \
                    Each playlist's “More” menu can undo it.";
        self.ask(ui, "Rebuild all smart playlists?", text, "Rebuild", |gui, ui| {
            gui.shared.run(ui, REBUILD_ALL, args!["smart", "refresh"]);
        });
    }

    /// Saves `rule` and fills its playlist. What is wrong with it goes to the editor.
    pub fn save_smart(&mut self, ui: &Ui<'_>, rule: &Rule) {
        self.editing = true;
        let args = args!["smart", "save", format!("--rule={}", rule.json()), "--", rule.name.trim()];
        let name = rule.name.trim().to_owned();
        self.call(
            ui,
            move |client| client.command(&args),
            move |gui, ui, result| {
                gui.shared.editing = false;
                match result.and_then(|e| if e.ok { Ok(e) } else { Err(e.message()) }) {
                    Ok(saved) => {
                        // It may be spelled as an older one that only differs in case.
                        let name = saved.data["name"].as_str().unwrap_or(&name).to_owned();
                        gui.smart.saved();
                        gui.shared.rebuild_smart(ui, name);
                    }
                    Err(error) => gui.smart.refused(error),
                }
            },
        );
    }

    /// Deletes the rule `name`, and what it filled if `playlist`.
    pub fn delete_smart(&mut self, ui: &Ui<'_>, name: &str, playlist: bool) {
        if playlist {
            let args = args!["smart", "delete", "--playlist", "--", name];
            let done = format!("Deleted the rule and the playlist {name}. Undo brings the playlist back.");
            self.edit_then(ui, name, args, done, |gui, _, _| gui.smart.reload());
        } else {
            let done = format!("Deleted the rule of {name}");
            self.act_then(ui, args!["smart", "delete", "--", name], done, |gui, _| gui.smart.reload());
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn words(rule: &str) -> String {
        serde_json::from_str::<Rule>(rule).unwrap().describe()
    }

    #[test]
    fn rules_read_like_sentences() {
        assert_eq!(
            words(r#"{"where": "plays>=3 last_played>=180", "sort": "plays", "limit": 50}"#),
            "Played at least 3 times, not in the last 180 days; at most 50, most played first"
        );
        assert_eq!(words("{}"), "Every song in the library");
        assert_eq!(
            words(
                r#"{"genre": ["Jazz", "Soul"], "artist": ["A", "B", "C"], "year_min": 1990, "year_max": 1999}"#
            ),
            "Genre Jazz or Soul, by A, B or C, from 1990 to 1999"
        );
        assert_eq!(
            words(
                r#"{"played_min": 1, "played_max": 4, "played_within_days": 30, "sort": "added", "reverse": true}"#
            ),
            "Played at least once in the last 30 days, played at most 4 times; oldest first"
        );
        assert_eq!(
            words(r#"{"never_played": true, "duration_max": 200}"#),
            "At most 3:20 long, never played"
        );
        assert_eq!(words(r#"{"where": "last_played>90"}"#), "Not played in the last 90 days");
        assert_eq!(words(r#"{"where": "genre:rap OR plays>3"}"#), "Matching “genre:rap OR plays>3”");
    }

    #[test]
    fn rules_are_sent_without_what_is_not_theirs() {
        let rule: Rule =
            serde_json::from_str(r#"{"name": "X", "built": true, "tracks": 3, "where": "a"}"#).unwrap();
        let sent: serde_json::Value = serde_json::from_str(&rule.json()).unwrap();
        assert!(sent.get("name").is_none() && sent.get("tracks").is_none() && sent.get("built").is_none());
        assert_eq!((&sent["where"], &sent["played_max"]), (&"a".into(), &(-1).into()));
    }
}
