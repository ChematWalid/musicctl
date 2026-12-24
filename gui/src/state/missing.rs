//! Songs that a command could not download although it did the rest.

use serde_json::Value;

use super::loaded::Answer;
use super::problem::Action;
use super::refused::{Refused, read};
use crate::nav::Command;
use crate::text::count_tracks;

/// How musicctl says it, too.
pub const NOT_DOWNLOADED: &str = "could not be downloaded";
const ROWS: &str = "not_downloaded";

pub struct Missing {
    pub songs: Vec<Refused>,
    /// A sync has them among the problems, until it finds them.
    of_sync: bool,
    /// Nothing else went wrong.
    pub is_all: bool,
}

impl Missing {
    /// What `data`, the answer of a command, says; `None` if no song is missing. An import tells itself which it has
    /// left for later: for these, there is nothing to choose.
    pub fn of(data: &Value) -> Option<Missing> {
        let reports = each(&data["reports"]);
        let synced: Vec<_> = reports.iter().flat_map(|report| read(&report[ROWS], "")).collect();
        let of_sync = !synced.is_empty();
        let imports = each(&data["imports"]).iter().flat_map(|file| read(&file["failed"], ""));
        let imports = imports.filter(|song| !song.later);
        let others = asked(data).into_iter().chain(read(&data["failed"], "")).chain(imports);
        let songs: Vec<_> = synced.into_iter().chain(others).collect();
        let is_all = !reports.iter().any(|report| report["fetched_nothing"] == true);
        (!songs.is_empty()).then_some(Missing { songs, of_sync, is_all })
    }

    /// Whether `text` is about one of them.
    pub fn names(&self, text: &str) -> bool {
        self.songs.iter().any(|it| !it.song.is_empty() && text.contains(&it.song))
    }

    pub fn in_words(&self) -> String {
        not_downloaded(self.songs.len())
    }

    /// Leads to the list of them.
    pub fn list(&self) -> Command {
        if self.of_sync { Command::Problems } else { Command::AddSong }
    }
}

pub fn not_downloaded(songs: usize) -> String {
    format!("{} {NOT_DOWNLOADED}", count_tracks(songs))
}

/// The songs that `data` misses and that nobody else puts on the list: a sync has its own, and who starts an
/// import or a download of several notes theirs.
pub fn asked(data: &Value) -> Vec<Refused> {
    let parts = std::iter::once(data).chain(each(data));
    parts.flat_map(|part| read(&part[ROWS], "")).collect()
}

/// `answer` without what is said about `missing` songs in one line, or in a list with their results.
pub fn without_missing(mut answer: Answer<Value>, missing: Option<&Missing>) -> Answer<Value> {
    if let Some(missing) = missing {
        answer.warnings.retain(|warning| !missing.names(warning));
        answer.error.take_if(|error| missing.names(error));
        answer.actions.retain(|action| *action != Action::AddSong);
        answer.value.iter_mut().for_each(without_rows);
    }
    answer
}

/// Takes the rows about them, and how many they are, out of `data`, for a place that has a line about them.
/// Nothing is left of an answer that had only these.
pub fn without_rows(data: &mut Value) {
    match data {
        Value::Object(map) => {
            let listed = map.get("failed").is_some_and(Value::is_array);
            if map.remove(ROWS).is_some() || listed {
                map.remove("failed");
                map.remove("choices");
            }
            map.values_mut().for_each(without_rows);
            if map.values().all(Value::is_null) {
                *data = Value::Null;
            }
        }
        Value::Array(items) => items.iter_mut().for_each(without_rows),
        _ => {}
    }
}

fn each(list: &Value) -> &[Value] {
    list.as_array().map_or(&[], Vec::as_slice)
}
