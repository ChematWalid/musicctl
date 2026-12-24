//! Playlists that musicctl fills by rules.

mod calls;
mod describe;
mod draft;

use std::collections::HashMap;

use serde::{Deserialize, Serialize};

pub use self::calls::{REBUILD_ALL, rebuild_title};
pub use self::draft::{Draft, Unsaved};
use super::loaded::Loaded;

/// Id of the dialog that asks.
pub const DELETE: &str = "delete-rule";

#[derive(Default)]
pub struct Smart {
    pub rules: Loaded<Vec<Rule>>,
    pub starters: Loaded<Vec<Starter>>,
    /// The rule that is being written.
    pub draft: Option<Draft>,
    aside: Option<Unsaved>,
    /// The name of the rule to edit once the rules are known.
    wanted: Option<String>,
    pub doomed: Doomed,
}

/// The rule that the dialog asks about before it is deleted.
#[derive(Default)]
pub struct Doomed {
    pub name: String,
    /// Whether it has filled a playlist.
    pub built: bool,
    /// Whether that goes too.
    pub with_playlist: bool,
}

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

impl Starter {
    /// The rule that it stands for, with its name.
    pub fn begin(&self) -> Rule {
        Rule { name: self.name.clone(), ..self.rule.clone() }
    }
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
}
