//! What is done with songs that were not downloaded, wherever they are listed.

use cpui::Ui;

use crate::components::refused_songs::{RefusedEvent, refused_songs};
use crate::state::refused::{Refused, adding};
use crate::state::shared::Shared;

/// See [`refused_songs`].
pub fn show(ui: &mut Ui<'_>, shared: &mut Shared, songs: &[&Refused], forget: bool) {
    match refused_songs(ui, songs, forget, |song| shared.jobs.runs(&adding(song))) {
        Some(RefusedEvent::Add(song, choice)) => shared.add_choice(ui, song, &choice),
        Some(RefusedEvent::Open(url)) => shared.open_url(ui, url),
        Some(RefusedEvent::Forget(song)) => shared.refusals.forget(&song),
        None => {}
    }
}
