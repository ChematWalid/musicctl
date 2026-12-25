//! Which songs are selected, whatever rows they are in.

use std::collections::{BTreeSet, HashMap};

use crate::state::library::Track;

/// Some entries of a list. The same file may be there twice: the second one stays the second one.
#[derive(Clone, Debug, Default, PartialEq)]
pub struct Selected {
    rows: BTreeSet<usize>,
    /// The files, and which of its entries it is, from 1.
    entries: BTreeSet<(String, usize)>,
}

impl Selected {
    /// Those in these `rows` of `tracks`.
    pub fn of(tracks: &[Track], rows: &BTreeSet<usize>) -> Selected {
        if rows.is_empty() {
            return Selected::default();
        }
        let chosen = counted(tracks).enumerate().filter(|(row, _)| rows.contains(row));
        let entries = chosen.map(|(_, (file, nth))| (file.to_owned(), nth)).collect();
        Selected { rows: rows.clone(), entries }
    }

    /// Whether they were chosen in these `rows`.
    pub fn is_of(&self, rows: &BTreeSet<usize>) -> bool {
        self.rows == *rows
    }

    /// The rows in which they are in `tracks`.
    pub fn rows_in(&self, tracks: &[Track]) -> BTreeSet<usize> {
        if self.entries.is_empty() {
            return BTreeSet::new();
        }
        let entries: BTreeSet<_> = self.entries.iter().map(|(file, nth)| (file.as_str(), *nth)).collect();
        let there = counted(tracks).enumerate().filter(|(_, entry)| entries.contains(entry));
        there.map(|(row, _)| row).collect()
    }
}

/// The file of each entry, and how often it was there until then.
fn counted(tracks: &[Track]) -> impl Iterator<Item = (&str, usize)> {
    let mut seen = HashMap::new();
    tracks.iter().map(move |track| {
        let nth = seen.entry(track.file.as_str()).or_insert(0);
        *nth += 1;
        (track.file.as_str(), *nth)
    })
}

#[cfg(test)]
mod tests {
    use super::*;

    /// The second "a" is selected, not the first.
    #[test]
    fn the_selection_follows_its_entries() {
        let list = |files: &str| -> Vec<_> {
            files.chars().map(|c| Track { file: c.to_string(), ..Track::default() }).collect()
        };
        let follow = |before: &str, after: &str, rows: &[usize]| {
            Selected::of(&list(before), &rows.iter().copied().collect()).rows_in(&list(after))
        };
        assert_eq!(follow("aba", "baac", &[2]), [2].into());
        assert_eq!(follow("abc", "xc", &[0, 2]), [1].into());
    }
}
