//! Recommended songs on Home: they are not in the library.

use cpui::{IconName, Ui};

use super::asked::Asked;
use super::sections::{Done, Drawer};
use crate::components::problem::problem_with_help;
use crate::components::shelf::{Shelf, waiting_row};
use crate::components::suggestion_card::suggestion_card;
use crate::state::covers::{Art, Covers};
use crate::state::home::OLD;
use crate::state::problem::Problem;
use crate::state::shared::Shared;
use crate::state::suggestions::{FIND, Suggestion, Suggestions};
use crate::text::{date, long_day, now};
use crate::theme::size;

/// Grey cards while the first songs are looked for.
const WAITING: usize = 8;

impl Drawer<'_> {
    /// `made` is when `songs` were found.
    ///
    /// After a search, the songs of this section are the old ones until it is read again.
    pub fn found(
        &mut self,
        ui: &mut Ui<'_>,
        shelf: &Shelf<'_>,
        songs: &[Suggestion],
        made: Option<f64>,
    ) -> Done {
        let replaced = self.reading && !songs.is_empty();
        let songs = still_wanted(self.suggestions, songs);
        let searching = self.shared.jobs.runs(FIND) || self.suggestions.found.loading;
        let about = about(shelf.about, made);
        let shelf = Shelf { about: &about, more: Some("More"), ..*shelf };
        let error = self.suggestions.found.error.as_ref();
        let (mut refresh, mut asked) = (false, None);
        let above = |ui: &mut Ui<'_>| state(ui, error, songs.is_empty(), searching || replaced);
        let now = &self.player.now;
        let progress: Vec<_> =
            songs.iter().map(|song| self.suggestions.progress(song, self.shared, now)).collect();
        let Shared { covers, playlists, .. } = &mut *self.shared;
        let playlists = playlists.value.as_deref().unwrap_or_default();
        let went = shelf.show(
            ui,
            songs.len(),
            |ui| refresh = refresh_button(ui, searching),
            above,
            |ui, i, tab_stop| {
                let song = songs[i];
                let art = picture(ui, covers, song);
                let (event, area) = ui
                    .key(&song.url, |ui| suggestion_card(ui, song, &progress[i], &art, playlists, tab_stop));
                if let Some(event) = event {
                    asked = Some(Asked::Suggestion(song.clone(), Box::new(event)));
                }
                area
            },
        );
        (asked.or(refresh.then_some(Asked::Refresh)), went)
    }
}

/// `songs` as they are now: one may be downloaded, or not wanted, since they were read.
fn still_wanted<'a>(known: &'a Suggestions, songs: &'a [Suggestion]) -> Vec<&'a Suggestion> {
    let is_known = known.found.value.is_some();
    songs.iter().filter_map(|song| if is_known { known.get(&song.url) } else { Some(song) }).collect()
}

fn refresh_button(ui: &mut Ui<'_>, searching: bool) -> bool {
    let button = ui.button("Refresh").icon(IconName::Refresh).ghost().disabled(searching);
    button.focusable_when_disabled(true).aria_label("Find other recommended songs").clicked()
}

/// What is said before the songs, or instead of them.
fn state(ui: &mut Ui<'_>, error: Option<&Problem>, none: bool, searching: bool) {
    if let Some(why) = error {
        problem_with_help(ui, why);
    } else if none && searching {
        waiting_row(ui, WAITING);
    } else if none {
        ui.text("Nothing new was found. “Refresh” looks again.").muted();
    }
}

fn picture(ui: &Ui<'_>, covers: &mut Covers, song: &Suggestion) -> Art {
    match (&song.cover, &song.file) {
        (Some(path), _) => covers.at(ui, path, size::COVER_CARD),
        (None, Some(file)) => covers.track(ui, file, size::COVER_CARD),
        (None, None) => Art::None,
    }
}

/// The reason, and the day when they were found if that is not just now.
fn about(reason: &str, made: Option<f64>) -> String {
    let old = made.filter(|made| now() - made > OLD);
    let found = old.map(|made| format!("Found on {}", long_day(&date(made))));
    match (reason, found) {
        (reason, None) => reason.to_owned(),
        ("", Some(found)) => found,
        (reason, Some(found)) => format!("{reason} · {found}"),
    }
}
