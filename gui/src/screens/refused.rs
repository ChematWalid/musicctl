//! What is done with songs that were not downloaded, wherever they are listed.

use cpui::Ui;

use crate::args;
use crate::components::refused_songs::{RefusedEvent, refused_songs};
use crate::state::client::Playback;
use crate::state::covers::Covers;
use crate::state::refused::{Refused, adding};
use crate::state::shared::Shared;
use crate::state::suggestions::Suggestions;
use crate::theme::size;

/// What plays the results, to choose by ear.
pub struct Listening<'a> {
    pub suggestions: &'a mut Suggestions,
    /// What the player does.
    pub now: &'a Playback,
}

/// See [`refused_songs`].
pub fn show(
    ui: &mut Ui<'_>,
    shared: &mut Shared,
    listening: &mut Listening<'_>,
    songs: &[&Refused],
    forget: bool,
) {
    let mut covers = std::mem::take(&mut shared.covers);
    let event = draw(ui, shared, &mut covers, listening, songs, forget);
    shared.covers = covers;
    if let Some(event) = event {
        follow(ui, shared, listening, event);
    }
}

/// The same for a place that has taken the covers apart. What is asked for is left to [`follow`].
pub fn draw(
    ui: &mut Ui<'_>,
    shared: &Shared,
    covers: &mut Covers,
    listening: &Listening<'_>,
    songs: &[&Refused],
    forget: bool,
) -> Option<RefusedEvent> {
    let busy = |song: &Refused| shared.jobs.runs(&adding(&song.song));
    refused_songs(ui, songs, forget, busy, |ui, result| {
        let art = match &result.cover {
            Some(path) => covers.at(ui, path, size::COVER_ROW),
            None => covers.song(ui, &result.label(), size::COVER_ROW),
        };
        (listening.suggestions.progress(result, shared, listening.now), art)
    })
}

pub fn follow(ui: &mut Ui<'_>, shared: &mut Shared, listening: &mut Listening<'_>, event: RefusedEvent) {
    match event {
        RefusedEvent::Add(song, choice) => shared.add_choice(ui, song, &choice),
        RefusedEvent::Preview(choice) => {
            listening.suggestions.listen(ui, shared, &choice.url, &choice.title);
        }
        RefusedEvent::Cancel => listening.suggestions.cancel(ui, shared),
        RefusedEvent::Stop => shared.control(ui, args!["stop"]),
        RefusedEvent::Open(url) => shared.open_url(ui, url),
        RefusedEvent::Forget(song) => shared.refusals.forget(&song),
    }
}
