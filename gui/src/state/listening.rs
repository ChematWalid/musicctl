//! The records that were played most.

use std::collections::HashMap;

use serde::Deserialize;

use super::client::Client;
use super::covers::{Labels, ask};
use super::library;
use crate::args;

/// Plays looked back on, and records shown.
const PLAYS: usize = 1000;
const RECORDS: usize = 8;

/// Songs that share a cover.
#[derive(Clone, Debug, Default, PartialEq)]
pub struct Record {
    pub album: String,
    /// That of the whole album.
    pub artist: String,
    pub plays: usize,
    /// The song of it that was played most.
    pub file: String,
}

#[derive(Deserialize)]
struct History {
    plays: Vec<Play>,
}

#[derive(Deserialize)]
struct Play {
    artist: String,
    title: String,
}

/// The records of the last plays, the one played most first. Songs without a cover are left out.
pub fn records(client: &dyn Client) -> Result<Vec<Record>, String> {
    let history: History = client.command(&args!["history", format!("--limit={PLAYS}")])?.data()?;
    let labels = Labels::read(client)?;
    let mut plays: HashMap<String, usize> = HashMap::new();
    for play in history.plays {
        if let Some(file) = labels.file(&format!("{} - {}", play.artist, play.title)) {
            *plays.entry(file.to_owned()).or_default() += 1;
        }
    }
    if plays.is_empty() {
        return Ok(Vec::new());
    }
    let mut covers = HashMap::new();
    for row in ask(client, plays.keys().cloned().collect())? {
        covers.extend(row.cover.map(|cover| (row.file, cover)));
    }
    let mut records = grouped(plays, &covers);
    for record in &mut records {
        let track = library::show(client, &record.file)?;
        (record.album, record.artist) = (track.album, track.album_artist);
    }
    records.retain(|record| !record.album.is_empty());
    Ok(records)
}

fn grouped<C: std::hash::Hash + Eq>(
    plays: HashMap<String, usize>,
    covers: &HashMap<String, C>,
) -> Vec<Record> {
    let mut by_cover: HashMap<&C, (Record, usize)> = HashMap::new();
    for (file, count) in plays {
        let Some(cover) = covers.get(&file) else { continue };
        let (record, most) = by_cover.entry(cover).or_default();
        record.plays += count;
        if (count, &record.file) > (*most, &file) {
            (*most, record.file) = (count, file);
        }
    }
    let mut records: Vec<_> = by_cover.into_values().map(|(record, _)| record).collect();
    records.sort_by(|a, b| b.plays.cmp(&a.plays).then_with(|| a.file.cmp(&b.file)));
    records.truncate(RECORDS);
    records
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn songs_with_one_cover_are_one_record() {
        let plays = [("a1", 2), ("a2", 3), ("b", 4), ("none", 9)];
        let plays = plays.map(|(file, count)| (file.to_owned(), count)).into();
        let covers = [("a1", 1), ("a2", 1), ("b", 2)].map(|(file, cover)| (file.to_owned(), cover)).into();
        let records = grouped(plays, &covers);
        let seen: Vec<_> = records.iter().map(|r| (r.file.as_str(), r.plays)).collect();
        assert_eq!(seen, [("a2", 5), ("b", 4)]);
    }
}
