//! What the sidebar remembers, and which playlists are in it.

use std::collections::BTreeSet;

use serde::{Deserialize, Serialize};

use super::library::Playlist;
use crate::nav::{NAV, Page};
use crate::theme::size;

/// So many playlists are in the sidebar; those that the user pinned always are.
pub const AT_HAND: usize = 10;

/// What is kept until the next start.
#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(default)]
pub struct SidebarState {
    /// The user wants a rail of icons, whatever the window has room for.
    pub collapsed: bool,
    /// While it is not collapsed.
    pub width: f32,
    /// The groups that are open, by the `id` in [`NAV`].
    pub open: BTreeSet<String>,
    /// The playlists that were played last, the last one first: they are known at the start, long before
    /// the history was read.
    pub recent: Vec<String>,
}

impl Default for SidebarState {
    fn default() -> Self {
        SidebarState { collapsed: false, width: size::SIDEBAR, open: BTreeSet::new(), recent: Vec::new() }
    }
}

impl SidebarState {
    /// The user drags its edge to `width`: far to the left it becomes a rail.
    pub fn resize(&mut self, width: f32) {
        self.collapsed = width < size::SIDEBAR_SNAP;
        if !self.collapsed {
            self.width = width.clamp(size::SIDEBAR_MIN, size::SIDEBAR_MAX);
        }
    }

    /// Opens or closes the group `id`.
    pub fn toggle(&mut self, id: &str) {
        if !self.open.remove(id) {
            self.open.insert(id.to_owned());
        }
    }

    /// Opens the group that `page` is in.
    pub fn reveal(&mut self, page: Page) {
        let group = NAV.iter().find(|group| group.closable && group.has(page));
        self.open.extend(group.map(|group| group.id.to_owned()));
    }

    /// Notes which of `playlists` were played last, if the history was read.
    pub fn note_recent(&mut self, playlists: &[Playlist]) {
        if playlists.iter().all(|playlist| playlist.plays.is_none()) {
            return;
        }
        let mut played: Vec<_> = playlists.iter().filter_map(|p| Some((p.last_played?, &p.name))).collect();
        played.sort_by(|a, b| b.0.total_cmp(&a.0));
        self.recent = played.into_iter().take(AT_HAND).map(|(_, name)| name.clone()).collect();
    }

    /// The playlists for the sidebar: the pinned ones, then those that were played last, then the others by
    /// name. The one that is `playing` is always among them.
    ///
    /// The one played last is shown, though the history does not know that yet.
    pub fn at_hand<'a>(&self, playlists: &'a [Playlist], playing: Option<&str>) -> Vec<&'a Playlist> {
        let mut sorted: Vec<_> = playlists.iter().collect();
        sorted.sort_by_cached_key(|playlist| {
            let played = self.recent.iter().position(|name| *name == playlist.name);
            let played = played.filter(|_| !playlist.favourite);
            (!playlist.favourite, played.unwrap_or(usize::MAX), &playlist.sort_name, &playlist.name)
        });
        let pinned = playlists.iter().filter(|playlist| playlist.favourite).count();
        let room = AT_HAND.max(pinned);
        let hidden = sorted.iter().skip(room).position(|p| Some(p.name.as_str()) == playing);
        if let Some(hidden) = hidden {
            let playlist = sorted.remove(room + hidden);
            sorted.insert(pinned, playlist);
        }
        sorted.truncate(room.max(if hidden.is_some() { pinned + 1 } else { 0 }));
        sorted
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn list(name: &str) -> Playlist {
        Playlist { name: name.into(), sort_name: name.to_lowercase(), ..Playlist::default() }
    }

    fn lists(count: usize) -> Vec<Playlist> {
        (0..count).map(|i| list(&format!("L{i:02}"))).collect()
    }

    fn names(playlists: &[&Playlist]) -> Vec<String> {
        playlists.iter().map(|p| p.name.clone()).collect()
    }

    #[test]
    fn dragged_far_to_the_left_it_becomes_a_rail_and_keeps_its_width() {
        let mut state = SidebarState::default();
        for (to, now) in [
            (300.0, (false, 300.0)),
            (900.0, (false, 360.0)),
            (150.0, (false, 180.0)),
            (139.0, (true, 180.0)),
            (140.0, (false, 180.0)),
        ] {
            state.resize(to);
            assert_eq!((state.collapsed, state.width), now, "{to}");
        }
    }

    #[test]
    fn pinned_ones_come_first_then_those_played_last_then_by_name() {
        let mut lists = lists(6);
        lists[4].favourite = true;
        lists[2].favourite = true;
        let state = SidebarState {
            recent: ["L05", "L04", "gone", "L01"].map(String::from).into(),
            ..Default::default()
        };
        let shown = names(&state.at_hand(&lists, None));
        assert_eq!(shown, ["L02", "L04", "L05", "L01", "L00", "L03"], "and none twice");
    }

    #[test]
    fn there_are_ten_and_all_pinned_ones() {
        let state = SidebarState::default();
        for (count, shown) in [(0, 0), (10, 10), (11, 10), (300, 10)] {
            assert_eq!(state.at_hand(&lists(count), None).len(), shown);
        }
        let mut lists = lists(20);
        lists.iter_mut().skip(5).take(12).for_each(|list| list.favourite = true);
        assert_eq!(state.at_hand(&lists, None).len(), 12);
        let shown = names(&state.at_hand(&lists, Some("L19")));
        assert_eq!((shown.len(), shown[12].as_str()), (13, "L19"));
    }

    #[test]
    fn what_plays_is_there_and_moves_nothing_that_was_there() {
        let (state, lists) = (SidebarState::default(), lists(20));
        assert_eq!(names(&state.at_hand(&lists, Some("L03"))), names(&state.at_hand(&lists, None)));
        let shown = names(&state.at_hand(&lists, Some("L15")));
        assert_eq!((shown.len(), shown[0].as_str(), shown[1].as_str()), (10, "L15", "L00"));
        assert_eq!(state.at_hand(&lists, Some("Deleted")).len(), 10);
    }

    #[test]
    fn the_history_says_what_was_played_last_once_it_was_read() {
        let mut lists = lists(3);
        let mut state = SidebarState { recent: vec!["L01".into()], ..Default::default() };
        state.note_recent(&lists);
        assert_eq!(state.recent, ["L01"], "nothing is known yet");
        for (list, last) in lists.iter_mut().zip([Some(5.0), None, Some(9.0)]) {
            (list.plays, list.last_played) = (Some(1), last);
        }
        state.note_recent(&lists);
        assert_eq!(state.recent, ["L02", "L00"]);
    }
}
