//! The page of all playlists: which are shown, how, and in which order.

use cpui::Ui;
use serde::{Deserialize, Serialize};

use super::library::{self, Kind, Playlist, Plays};
use super::loaded::Loaded;
use super::playlist_order::{PlaylistKey, sort};
use super::selection::Selection;
use super::shared::Shared;
use super::sorting::Order;

#[derive(Default)]
pub struct Overview {
    pub look: Look,
    /// Part of the name, as it is typed.
    pub filter: String,
    /// `None` shows all.
    pub kind: Option<Kind>,
    /// Of those that are shown.
    pub selection: Selection,
    /// The keyboard is to go to the one where the cursor is.
    pub focus: bool,
    /// Those of whole playlists, by name. Read apart, as a long history takes a while.
    pub plays: Loaded<Plays>,
}

/// What is kept until the next start.
#[derive(Clone, Copy, Debug, Default, PartialEq, Serialize, Deserialize)]
#[serde(default)]
pub struct Look {
    pub view: View,
    pub order: Order<PlaylistKey>,
}

#[derive(Clone, Copy, Debug, Default, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "lowercase")]
pub enum View {
    /// To recognise playlists.
    #[default]
    Cards,
    /// To compare them.
    Table,
}

impl Overview {
    /// Those of `playlists` that pass the filters, in order. The one of the `liked` songs is always the first.
    ///
    /// The name to compare has no accents: "apfel" finds "Äpfel" too.
    pub fn shown<'a>(&self, playlists: &'a [Playlist], liked: Option<&str>) -> Vec<&'a Playlist> {
        let words = self.filter.trim().to_lowercase();
        let named =
            |p: &Playlist| p.name.to_lowercase().contains(&words) || p.sort_name.contains(words.as_str());
        let mut shown: Vec<_> =
            playlists.iter().filter(|p| self.kind.is_none_or(|kind| p.kind == kind) && named(p)).collect();
        sort(&mut shown, self.look.order);
        shown.sort_by_key(|p| liked != Some(p.name.as_str()));
        shown
    }

    /// Shows all again.
    pub fn clear_filters(&mut self) {
        self.filter.clear();
        self.kind = None;
    }

    /// Reads the plays, when they are not known or have changed.
    pub fn read_plays(&mut self, ui: &Ui<'_>, shared: &Shared) {
        if self.plays.is_new() && !self.plays.loading {
            shared.load(ui, &mut self.plays, |model| &mut model.overview.plays, library::playlist_plays);
        }
    }

    /// Notes the plays, as far as they were read, in `playlists`.
    pub fn note_plays(&self, playlists: &mut [Playlist]) {
        let Some(plays) = &self.plays.value else { return };
        for playlist in playlists {
            if let Some(&(count, last)) = plays.get(&playlist.name) {
                (playlist.plays, playlist.last_played) = (Some(count), last);
            }
        }
    }
}

/// Puts the daily ones of `shown` first, the newest before the others, and tells how many they are. ISO dates sort like
/// the days.
pub fn daily_first<'a>(shown: &mut [&'a Playlist]) -> usize {
    let day = |p: &'a Playlist| (p.kind == Kind::Daily).then_some(p.day.as_deref());
    shown.sort_by(|a, b| day(b).cmp(&day(a)));
    shown.iter().filter(|p| p.kind == Kind::Daily).count()
}

#[cfg(test)]
mod tests {
    use super::*;

    fn list(name: &str, kind: Kind, day: Option<&str>) -> Playlist {
        let sort_name = name.to_lowercase().replace('ä', "a");
        Playlist { name: name.into(), sort_name, kind, day: day.map(str::to_owned), ..Playlist::default() }
    }

    fn names(playlists: &[&Playlist]) -> Vec<String> {
        playlists.iter().map(|p| p.name.clone()).collect()
    }

    #[test]
    fn a_name_and_a_kind_narrow_the_page() {
        let lists =
            [list("Zoo", Kind::Smart, None), list("Äpfel", Kind::Own, None), list("ليل", Kind::Own, None)];
        let shown = |filter: &str, kind| {
            names(&Overview { filter: filter.into(), kind, ..Overview::default() }.shown(&lists, None))
        };
        assert_eq!(shown("", None), ["Äpfel", "Zoo", "ليل"]);
        assert_eq!(shown(" APF ", None), ["Äpfel"]);
        assert_eq!(shown("äp", None), ["Äpfel"]);
        assert_eq!(shown("ليل", None), ["ليل"]);
        assert_eq!(shown("", Some(Kind::Smart)), ["Zoo"]);
        assert!(shown("zoo", Some(Kind::Own)).is_empty());
    }

    #[test]
    fn liked_songs_are_first_whatever_the_order() {
        let lists = ["Zoo", "Liked", "Apple"].map(|name| list(name, Kind::Own, None));
        for (reversed, expected) in [(false, ["Liked", "Apple", "Zoo"]), (true, ["Liked", "Zoo", "Apple"])] {
            let look = Look { order: Order { reversed, ..Order::default() }, ..Look::default() };
            let shown = Overview { look, ..Overview::default() };
            assert_eq!(names(&shown.shown(&lists, Some("Liked"))), expected);
        }
    }

    #[test]
    fn the_newest_day_is_first_whatever_the_order() {
        let lists = [
            list("Friday", Kind::Daily, Some("2026-12-18")),
            list("Mine", Kind::Own, None),
            list("Monday", Kind::Daily, Some("2026-12-21")),
            list("Saturday", Kind::Daily, Some("2026-12-19")),
        ];
        let mut shown: Vec<_> = lists.iter().collect();
        assert_eq!(daily_first(&mut shown), 3);
        assert_eq!(names(&shown), ["Monday", "Saturday", "Friday", "Mine"]);
    }

    #[test]
    fn plays_are_noted_where_they_are_known() {
        let mut lists = [list("A", Kind::Own, None), list("New", Kind::Own, None)];
        let mut overview = Overview::default();
        overview.note_plays(&mut lists);
        assert_eq!(lists[0].plays, None);
        overview.plays.value = Some([("A".to_owned(), (3, Some(5.0)))].into());
        overview.note_plays(&mut lists);
        assert_eq!((lists[0].plays, lists[0].last_played, lists[1].plays), (Some(3), Some(5.0), None));
    }
}
