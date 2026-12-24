//! The orders a list of songs can be shown in.
//!
//! What is loaded is sorted here, so that a click answers at once. It gives the same order as
//! `musicctl/smart/sorting.py`, which sorts what is played: a test holds both to one result.

use std::cmp::Ordering;

use serde::{Deserialize, Serialize};

use super::library::{Source, Track};

/// What songs are compared by.
#[derive(Clone, Copy, Debug, Default, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum SortKey {
    /// The order the list has by itself.
    #[default]
    Own,
    Title,
    Artist,
    Album,
    Added,
    Plays,
    LastPlayed,
    Length,
    Year,
}

/// Something that a list can be sorted by.
pub trait Key: Copy + PartialEq {
    /// Both directions in words, the usual one first; `None` if it has only one.
    fn directions(self) -> Option<[&'static str; 2]>;
    /// Whether the usual one begins with the highest value.
    fn begins_with_highest(self) -> bool;
}

#[derive(Clone, Copy, Debug, Default, PartialEq, Eq, Serialize, Deserialize)]
pub struct Order<K = SortKey> {
    pub key: K,
    /// The other way round than one wants at first, which is the newest and the most played on top.
    pub reversed: bool,
}

/// How songs are sorted by one key.
struct Sorter {
    key: SortKey,
    /// What musicctl calls it.
    id: &'static str,
    /// What people call it.
    name: &'static str,
    /// Both directions in words, the usual one first.
    directions: [&'static str; 2],
    /// Whether the usual one begins with the highest value.
    descending: bool,
    /// Whether the history is needed for it.
    needs_plays: bool,
    /// Whether a song has no such value: it comes last in both directions.
    is_empty: fn(&Track) -> bool,
    compare: fn(&Track, &Track) -> Ordering,
}

pub(super) const LETTERS: [&str; 2] = ["A to Z", "Z to A"];

/// All keys but [`SortKey::Own`], as in `SORTERS` of `musicctl/smart/sorting.py`.
const SORTERS: [Sorter; 8] = [
    Sorter {
        key: SortKey::Title,
        id: "title",
        name: "Title",
        directions: LETTERS,
        descending: false,
        needs_plays: false,
        is_empty: |t| t.sort.title.is_empty(),
        compare: |a, b| a.sort.title.cmp(&b.sort.title),
    },
    Sorter {
        key: SortKey::Artist,
        id: "artist",
        name: "Artist",
        directions: LETTERS,
        descending: false,
        needs_plays: false,
        is_empty: |t| t.sort.artist.is_empty(),
        compare: |a, b| {
            let (a, b) = (&a.sort, &b.sort);
            (&a.artist, &a.album, &a.title).cmp(&(&b.artist, &b.album, &b.title))
        },
    },
    Sorter {
        key: SortKey::Album,
        id: "album",
        name: "Album",
        directions: LETTERS,
        descending: false,
        needs_plays: false,
        is_empty: |t| t.sort.album.is_empty(),
        compare: |a, b| {
            let (a, b) = (&a.sort, &b.sort);
            (&a.album, a.disc, a.track).cmp(&(&b.album, b.disc, b.track))
        },
    },
    Sorter {
        key: SortKey::Added,
        id: "added",
        name: "Date added",
        directions: ["Newest first", "Oldest first"],
        descending: true,
        needs_plays: false,
        is_empty: |t| t.added.is_none(),
        compare: |a, b| times(a.added, b.added),
    },
    Sorter {
        key: SortKey::Plays,
        id: "plays",
        name: "Plays",
        directions: ["Most played first", "Least played first"],
        descending: true,
        needs_plays: true,
        is_empty: |_| false,
        compare: |a, b| a.plays.unwrap_or(0).cmp(&b.plays.unwrap_or(0)),
    },
    Sorter {
        key: SortKey::LastPlayed,
        id: "last_played",
        name: "Last played",
        directions: ["Just played first", "Longest ago first"],
        descending: true,
        needs_plays: true,
        is_empty: |t| t.last_played.is_none(),
        compare: |a, b| times(a.last_played, b.last_played),
    },
    Sorter {
        key: SortKey::Length,
        id: "duration",
        name: "Length",
        directions: ["Shortest first", "Longest first"],
        descending: false,
        needs_plays: false,
        is_empty: |t| t.duration == 0,
        compare: |a, b| a.duration.cmp(&b.duration),
    },
    Sorter {
        key: SortKey::Year,
        id: "year",
        name: "Year",
        directions: ["Earliest first", "Latest first"],
        descending: false,
        needs_plays: false,
        is_empty: |t| t.year.is_none(),
        compare: |a, b| a.year.cmp(&b.year),
    },
];

pub(super) fn times(a: Option<f64>, b: Option<f64>) -> Ordering {
    a.unwrap_or_default().total_cmp(&b.unwrap_or_default())
}

impl SortKey {
    /// The list's own order, then the others.
    pub fn all() -> impl Iterator<Item = SortKey> {
        std::iter::once(SortKey::Own).chain(SORTERS.iter().map(|sorter| sorter.key))
    }

    /// `None` for the list's own order.
    fn sorter(self) -> Option<&'static Sorter> {
        SORTERS.iter().find(|sorter| sorter.key == self)
    }

    /// What musicctl calls it.
    pub fn id(self) -> Option<&'static str> {
        self.sorter().map(|sorter| sorter.id)
    }

    /// What people call it in a list of `source`.
    pub fn name(self, source: &Source) -> &'static str {
        self.sorter().map_or_else(|| own_order(source), |sorter| sorter.name)
    }

    /// Whether the history is needed for it.
    pub fn needs_plays(self) -> bool {
        self.sorter().is_some_and(|sorter| sorter.needs_plays)
    }
}

impl Key for SortKey {
    fn directions(self) -> Option<[&'static str; 2]> {
        self.sorter().map(|sorter| sorter.directions)
    }

    fn begins_with_highest(self) -> bool {
        self.sorter().is_some_and(|sorter| sorter.descending)
    }
}

/// What a list is in when it is not sorted.
fn own_order(source: &Source) -> &'static str {
    match source {
        Source::Library => "File name",
        Source::Playlist(_) => "Own order",
        Source::Artist(_) => "By album",
        Source::Album { .. } => "Album order",
        Source::Search(_) | Source::Within { .. } => "Best match",
    }
}

impl<K: Key> Order<K> {
    /// Whether the highest value is on top.
    pub fn is_descending(self) -> bool {
        self.key.begins_with_highest() != self.reversed
    }

    /// The direction in words, if there are two.
    pub fn direction(self) -> Option<&'static str> {
        Some(self.key.directions()?[usize::from(self.reversed)])
    }
}

impl Order {
    /// That of a list which the user did not sort yet.
    pub fn first(source: &Source) -> Order {
        let key = if *source == Source::Library { SortKey::Artist } else { SortKey::Own };
        Order { key, reversed: false }
    }

    /// After a click on the header of `key`: that order, the other way round, the list's own order.
    pub fn clicked(self, key: SortKey) -> Order {
        match (self.key == key, self.reversed) {
            (false, _) => Order { key, reversed: false },
            (true, false) => Order { key, reversed: true },
            (true, true) => Order::default(),
        }
    }

    /// The step of a pipeline that sorts like this, with the "|" before it.
    pub fn stage(self) -> String {
        let reverse = if self.reversed { " --reverse" } else { "" };
        self.key.id().map_or(String::new(), |id| format!(" | sort {id}{reverse}"))
    }
}

/// Puts `tracks` into `order`. Equal ones are in the order of the list itself, in both directions;
/// those whose file is gone are last, as nothing is known of them.
pub fn sort(tracks: &mut [Track], order: Order) {
    let Some(sorter) = order.key.sorter() else {
        tracks.sort_by_key(|track| track.index);
        return;
    };
    let is_last = |track: &Track| track.missing || (sorter.is_empty)(track);
    let compare = |a: &Track, b: &Track| {
        let compared = (sorter.compare)(a, b);
        if order.is_descending() { compared.reverse() } else { compared }
    };
    tracks.sort_by(|a, b| {
        is_last(a).cmp(&is_last(b)).then_with(|| compare(a, b)).then_with(|| a.index.cmp(&b.index))
    });
}

#[cfg(test)]
mod tests {
    use serde_json::Value;

    use super::*;

    /// Written by `tests/test_sorting.py`, which sorts the same songs with musicctl.
    ///
    /// They begin in another order, as it must not matter what they were sorted by before.
    #[test]
    fn the_order_is_that_of_musicctl() {
        let shared = include_str!("../../../tests/golden/sorting.json");
        let mut shared: Value = serde_json::from_str(shared).unwrap();
        let tracks: Vec<Track> = serde_json::from_value(shared["tracks"].take()).unwrap();
        for key in SortKey::all() {
            let Some(id) = key.id() else { continue };
            for reversed in [false, true] {
                let order = Order { key, reversed };
                let mut sorted = tracks.clone();
                sorted.reverse();
                sort(&mut sorted, order);
                let name = if reversed { format!("{id} --reverse") } else { id.to_owned() };
                let expected: Vec<usize> = serde_json::from_value(shared["orders"][&name].take()).unwrap();
                assert_eq!(sorted.iter().map(|t| t.index).collect::<Vec<_>>(), expected, "{name}");
            }
        }
    }

    #[test]
    fn the_third_click_gives_the_own_order_back() {
        let first = Order::default().clicked(SortKey::Plays);
        assert_eq!((first.stage().as_str(), first.is_descending()), (" | sort plays", true));
        let second = first.clicked(SortKey::Plays);
        assert_eq!((second.stage().as_str(), second.is_descending()), (" | sort plays --reverse", false));
        assert_eq!(second.clicked(SortKey::Plays), Order::default());
        assert_eq!(second.clicked(SortKey::Title), Order { key: SortKey::Title, reversed: false });
        assert_eq!(Order::default().stage(), "");
    }
}
