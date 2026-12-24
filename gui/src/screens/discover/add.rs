//! A song by name or link.

use cpui::{IconName, Ui};

use crate::components::activity::cancel_button;
use crate::components::own_keys::take_keys;
use crate::components::playlist_field::{playlist_target, refusal};
use crate::components::section::section;
use crate::screens::refused::{self, Listening};
use crate::state::jobs::Job;
use crate::state::refused::adding;
use crate::state::shared::Shared;
use crate::theme::{size, space};

#[derive(Default)]
pub struct Add {
    pub(super) song: String,
    pub(super) target: String,
    /// The number of the job that adds the song in the field, or a result in its place, and that song.
    adding: Option<(u64, String)>,
}

impl Add {
    /// It keeps the keys, as a form on a page about music.
    pub fn show(&mut self, ui: &mut Ui<'_>, shared: &mut Shared, listening: &mut Listening<'_>) {
        take_keys();
        self.follow(shared);
        shared.refusals.in_sight = true;
        ui.column().w_fill().max_w(size::FORM_SHORT).gap(space::MEDIUM).children(|ui| {
            let song = "“Artist - Title”, some words to search for, or a YouTube or Spotify link";
            let typed = ui
                .field("Song")
                .description(song)
                .children(|ui| ui.text_input(&mut self.song).aria_label("Song").w_fill().submitted());
            let playlists = shared.known_playlists();
            let typed = playlist_target(ui, &mut self.target, playlists) || typed;
            let usable = !self.target.trim().is_empty() && refusal(&self.target, playlists).is_none();
            let busy = self.adding.is_some();
            let ready = !self.song.trim().is_empty() && usable && !busy;
            let add = ui.button("Add").icon(IconName::Download).primary().disabled(!ready).clicked();
            if ready && (add || typed) {
                let song = self.song.trim().to_owned();
                self.adding = Some((shared.add_song(ui, &song, self.target.trim()), song));
            }
            match &self.adding {
                Some((number, _)) => progress(ui, shared, *number),
                None => {
                    ui.text("It is downloaded if it is not in your library yet.").muted().text_sm();
                }
            }
        });
        not_downloaded(ui, shared, listening);
    }

    /// Empties the field once its song is there. One that did not come stays: it may only need another spelling.
    fn follow(&mut self, shared: &Shared) {
        let done = self.adding.take_if(|(number, _)| !shared.jobs.is_running(*number));
        if let Some((number, song)) = done
            && song == self.song.trim()
            && shared.jobs.get(number).is_some_and(Job::went_well)
        {
            self.song.clear();
        }
        if self.adding.is_none() {
            let name = adding(self.song.trim());
            let other = shared.jobs.all().iter().find(|job| job.result.is_none() && job.title == name);
            self.adding = other.map(|job| (job.number, self.song.trim().to_owned()));
        }
    }
}

/// What the job `number` does now, and a way to stop it.
fn progress(ui: &mut Ui<'_>, shared: &mut Shared, number: u64) {
    let Some(job) = shared.jobs.get(number) else { return };
    let does = if job.message.is_empty() { "Searching…" } else { &job.message };
    let cancelled = ui.row().w_fill().gap(space::SMALL).items_center().children(|ui| {
        ui.spinner();
        ui.text(does).muted().text_sm().w_fill();
        cancel_button(ui, job)
    });
    if cancelled {
        shared.cancel(ui, number);
    }
}

/// The songs that were asked for and are not surely found, if there are any.
fn not_downloaded(ui: &mut Ui<'_>, shared: &mut Shared, listening: &mut Listening<'_>) {
    let songs = shared.refusals.list.clone();
    if songs.is_empty() {
        return;
    }
    let about = "Why, and the closest results of the search. Nothing is downloaded until you choose it.";
    section(ui, "Not downloaded", about, |ui| {
        refused::show(ui, shared, listening, &songs.iter().collect::<Vec<_>>(), true);
    });
}
