//! The orders that playlists can be shown in, and what a playlist says about each.
//!
//! They are the same as `PLAYLIST_SORTERS` in `musicctl/core/playlist_info.py`: a test holds both to one
//! result.

use std::cmp::Ordering;

use serde::{Deserialize, Serialize};

use super::library::Playlist;
use super::sorting::{Key, LETTERS, Order, times};
use crate::text::{ago, count_plays, date, now};

/// What playlists are compared by. In JSON as musicctl calls it.
#[derive(Clone, Copy, Debug, Default, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum PlaylistKey {
    #[default]
    Name,
    Tracks,
    Duration,
    Plays,
    LastPlayed,
    Updated,
    Created,
    Artists,
}

/// How playlists are sorted by one key.
struct Sorter {
    key: PlaylistKey,
    /// What people call it.
    name: &'static str,
    /// Both directions in words, the usual one first.
    directions: [&'static str; 2],
    /// Whether the usual one begins with the highest value.
    descending: bool,
    /// Whether the history is needed for it.
    needs_plays: bool,
    /// Whether a playlist has no such value: it comes last in both directions.
    is_empty: fn(&Playlist) -> bool,
    compare: fn(&Playlist, &Playlist) -> Ordering,
    /// The value in words, where it is not said of every playlist anyway.
    fact: fn(&Playlist) -> Option<String>,
}

const NEWEST: [&str; 2] = ["Newest first", "Oldest first"];

const SORTERS: [Sorter; 8] = [
    Sorter {
        key: PlaylistKey::Name,
        name: "Name",
        directions: LETTERS,
        descending: false,
        needs_plays: false,
        is_empty: |_| false,
        compare: |a, b| a.sort_name.cmp(&b.sort_name),
        fact: |_| None,
    },
    Sorter {
        key: PlaylistKey::Tracks,
        name: "Songs",
        directions: ["Most songs first", "Fewest songs first"],
        descending: true,
        needs_plays: false,
        is_empty: |_| false,
        compare: |a, b| a.tracks.cmp(&b.tracks),
        fact: |_| None,
    },
    Sorter {
        key: PlaylistKey::Duration,
        name: "Playing time",
        directions: ["Shortest first", "Longest first"],
        descending: false,
        needs_plays: false,
        is_empty: |p| p.duration == 0,
        compare: |a, b| a.duration.cmp(&b.duration),
        fact: |_| None,
    },
    Sorter {
        key: PlaylistKey::Plays,
        name: "Plays",
        directions: ["Most played first", "Least played first"],
        descending: true,
        needs_plays: true,
        is_empty: |p| p.plays.is_none(),
        compare: |a, b| a.plays.cmp(&b.plays),
        fact: |p| p.plays.map(plays),
    },
    Sorter {
        key: PlaylistKey::LastPlayed,
        name: "Last played",
        directions: ["Just played first", "Longest ago first"],
        descending: true,
        needs_plays: true,
        is_empty: |p| p.last_played.is_none(),
        compare: |a, b| times(a.last_played, b.last_played),
        fact: |p| match p.last_played {
            Some(at) => Some(format!("Played {}", when(at))),
            None => p.plays.map(plays),
        },
    },
    Sorter {
        key: PlaylistKey::Updated,
        name: "Last changed",
        directions: NEWEST,
        descending: true,
        needs_plays: false,
        is_empty: |_| false,
        compare: |a, b| a.updated.total_cmp(&b.updated),
        fact: |p| Some(format!("Changed {}", when(p.updated))),
    },
    Sorter {
        key: PlaylistKey::Created,
        name: "Created",
        directions: NEWEST,
        descending: true,
        needs_plays: false,
        is_empty: |_| false,
        compare: |a, b| a.created.total_cmp(&b.created),
        fact: |p| Some(format!("Created {}", when(p.created))),
    },
    Sorter {
        key: PlaylistKey::Artists,
        name: "Artists",
        directions: ["Most artists first", "Fewest artists first"],
        descending: true,
        needs_plays: false,
        is_empty: |_| false,
        compare: |a, b| a.artists.cmp(&b.artists),
        fact: |p| Some(format!("{} artist{}", p.artists, if p.artists == 1 { "" } else { "s" })),
    },
];

/// "3 days ago", or the date.
pub fn when(at: f64) -> String {
    ago((now() - at).max(0.0)).unwrap_or_else(|| date(at))
}

fn plays(count: u32) -> String {
    if count == 0 { "Never played".to_owned() } else { count_plays(count as usize) }
}

impl PlaylistKey {
    pub fn all() -> impl Iterator<Item = PlaylistKey> {
        SORTERS.iter().map(|sorter| sorter.key)
    }

    fn sorter(self) -> &'static Sorter {
        SORTERS.iter().find(|sorter| sorter.key == self).expect("every key has a sorter")
    }

    /// What people call it.
    pub fn name(self) -> &'static str {
        self.sorter().name
    }

    /// Whether the history is needed for it.
    pub fn needs_plays(self) -> bool {
        self.sorter().needs_plays
    }

    /// What `playlist` has of it, in words; `None` if that is not known, or said anyway.
    pub fn fact(self, playlist: &Playlist) -> Option<String> {
        (self.sorter().fact)(playlist)
    }
}

impl Key for PlaylistKey {
    fn directions(self) -> Option<[&'static str; 2]> {
        Some(self.sorter().directions)
    }

    fn begins_with_highest(self) -> bool {
        self.sorter().descending
    }
}

impl Order<PlaylistKey> {
    /// After a click on the header of `key`: that order, then the other way round.
    pub fn turned(self, key: PlaylistKey) -> Self {
        Order { key, reversed: self.key == key && !self.reversed }
    }
}

/// Puts `playlists` into `order`. Equal ones keep theirs.
pub fn sort(playlists: &mut [&Playlist], order: Order<PlaylistKey>) {
    let sorter = order.key.sorter();
    playlists.sort_by(|a, b| {
        let compared = (sorter.compare)(a, b);
        let compared = if order.is_descending() { compared.reverse() } else { compared };
        (sorter.is_empty)(a).cmp(&(sorter.is_empty)(b)).then(compared)
    });
}

#[cfg(test)]
mod tests {
    use serde_json::{Value, json};

    use super::*;

    /// Written by `tests/test_playlist_info.py`, which sorts the same playlists with musicctl.
    #[test]
    fn the_order_is_that_of_musicctl() {
        let shared = include_str!("../../../tests/golden/playlists.json");
        let mut shared: Value = serde_json::from_str(shared).unwrap();
        let playlists: Vec<Playlist> = serde_json::from_value(shared["playlists"].take()).unwrap();
        assert_eq!(shared["orders"].as_object().unwrap().len(), 2 * SORTERS.len());
        for key in PlaylistKey::all() {
            let id = json!(key).as_str().unwrap().to_owned();
            for reversed in [false, true] {
                let mut sorted: Vec<_> = playlists.iter().collect();
                sort(&mut sorted, Order { key, reversed });
                let name = if reversed { format!("{id} --reverse") } else { id.clone() };
                let expected: Vec<String> = serde_json::from_value(shared["orders"][&name].take()).unwrap();
                assert_eq!(sorted.iter().map(|p| p.name.as_str()).collect::<Vec<_>>(), expected, "{name}");
            }
        }
    }

    #[test]
    fn a_playlist_says_what_it_is_sorted_by() {
        let new = Playlist { plays: Some(0), artists: 1, ..Playlist::default() };
        let unread = Playlist::default();
        let heard = Playlist { plays: Some(142), last_played: Some(now() - 90_000.0), ..new.clone() };
        let says = |key: PlaylistKey, playlist: &Playlist| key.fact(playlist).unwrap_or_default();
        assert_eq!(says(PlaylistKey::Plays, &heard), "142 plays");
        assert_eq!(says(PlaylistKey::LastPlayed, &heard), "Played 1 day ago");
        assert_eq!(says(PlaylistKey::LastPlayed, &new), "Never played");
        assert_eq!(says(PlaylistKey::Plays, &unread), "", "not read yet");
        assert_eq!(says(PlaylistKey::Artists, &new), "1 artist");
        assert_eq!(says(PlaylistKey::Tracks, &new), "", "every card says that");
    }
}
