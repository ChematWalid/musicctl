//! A song in a list that is only read: its cover plays it, its artists lead to their pages.

use cpui::{Response, Ui};

use super::cover::cover;
use super::link_text::{Look, artist_words};
use super::menus::known::{Known, Thing};
use super::play_cover::play_cover;
use super::song_names::title_and_artists;
use super::stats::{StatsEvent, thing_menu};
use crate::state::covers::Art;
use crate::state::picked::Named;
use crate::theme::{size, space, track_row};

/// A play, and when it was.
pub struct Played {
    pub art: Art,
    pub title: String,
    pub artist: String,
    /// `None` for a song that is not in the library: it cannot be played.
    pub file: Option<String>,
    pub when: String,
}

/// The newest plays; `play` gives one of them by its place, for those on screen only. Returns the area too,
/// for its scroll position.
pub fn play_history(
    ui: &mut Ui<'_>,
    count: usize,
    known: Known<'_>,
    mut play: impl FnMut(&Ui<'_>, usize) -> Played,
) -> (Option<StatsEvent>, Response) {
    let mut event = None;
    let height = track_row(&ui.theme());
    let area = ui.list(count).row_height(height).fill().show(|ui, i| {
        let Played { art, title, artist, file, when } = play(ui, i);
        let line = SongLine { art: &art, title: &title, artist: &artist, file: file.as_deref() };
        let asked = line.show(ui, known, |ui| {
            ui.text(when).muted().text_sm().tabular_nums(true);
        });
        event = asked.or(event.take());
    });
    (event, area)
}

/// One of them.
pub struct SongLine<'a> {
    pub art: &'a Art,
    pub title: &'a str,
    pub artist: &'a str,
    /// `None` for a song that is not in the library: it cannot be played, and has no menu.
    pub file: Option<&'a str>,
}

impl SongLine<'_> {
    /// `more` is drawn at its end.
    pub fn show(
        &self,
        ui: &mut Ui<'_>,
        known: Known<'_>,
        more: impl FnOnce(&mut Ui<'_>),
    ) -> Option<StatsEvent> {
        let of = format!("{} - {}", self.artist, self.title);
        let row = ui.row().fill().pr(space::LARGE).gap(space::MEDIUM).items_center();
        let ((opened, button), row) = row.children_with_response(|ui| {
            let button = self.file.map(|_| play_cover(ui, self.art, &of, size::COVER_ROW, self.title, true));
            if button.is_none() {
                cover(ui, self.art, &of, size::COVER_ROW);
            }
            let (artists, small) = (artist_words(self.artist, &[]), Look::small(ui));
            let (opened, _) = title_and_artists(ui, self.title, &artists, small, false);
            more(ui);
            (opened, button)
        });
        let opened = opened.map(StatsEvent::Open);
        let (Some(file), Some(button)) = (self.file, button) else { return opened };
        let song = Named { file: file.to_owned(), label: of, title: self.title.to_owned() };
        let thing = Thing::Song { song, artist: self.artist.to_owned() };
        let asked = thing_menu(ui, (&row, &button), &thing, known).or(opened);
        asked.or(button.clicked().then(|| StatsEvent::Play(file.to_owned())))
    }
}
