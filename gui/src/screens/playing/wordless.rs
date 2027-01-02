//! The page of a song without lyrics, or with some that have no times.

use cpui::{Response, Ui};

use super::measures::Measures;
use crate::components::like_button::SongEvent;
use crate::components::lyrics_gap::{LyricsEvent, lyrics_gap};
use crate::components::track_stage::{NextLine, TrackStage};
use crate::state::client::Playback;
use crate::state::library::{Details, Source};
use crate::state::loaded::Loaded;
use crate::state::lyrics::Step;
use crate::theme::space;

/// What the stage returned.
pub struct Used {
    pub cover: Option<(Response, Source)>,
    pub named: Option<SongEvent>,
    pub next: Option<NextLine>,
    pub lyrics: Option<LyricsEvent>,
}

/// The song alone in the middle, and why no lyrics are there.
pub fn without_words(
    ui: &mut Ui<'_>,
    stage: &TrackStage<'_>,
    measures: &Measures,
    (gap_says, step): (&str, Option<Step>),
) -> (Used, Response) {
    let around = if measures.beside { ui.row() } else { ui.column() };
    let gap = if measures.beside { space::WIDE } else { space::LARGE };
    around.fill().center().gap(gap).children_with_response(|ui| {
        let cover = stage.cover(ui);
        ui.column().gap(space::LARGE).children(|ui| {
            let (named, next) = (stage.names(ui, measures.lines), stage.next(ui));
            let lyrics = if stage.now.file.is_some() {
                ui.column().w(measures.names).children(|ui| lyrics_gap(ui, gap_says, step))
            } else {
                ui.text("This song is not in your library, so its lyrics are not known.").muted().text_sm();
                None
            };
            Used { cover, named, next, lyrics }
        })
    })
}

pub fn is_wordless(words: &Loaded<Details>, now: &Playback) -> bool {
    let none = |track: &Details| track.timed.is_empty() && track.lyrics.is_empty();
    now.file.is_none() || words.value.as_ref().is_some_and(none)
}

/// Lyrics without times, for the user to scroll.
pub fn untimed(ui: &mut Ui<'_>, track: &Details, size: f32, step: Option<Step>) -> Option<LyricsEvent> {
    ui.key(&track.file, |ui| {
        ui.scroll().fill().py(space::WIDE).gap(size * 0.4).children(|ui| {
            let gap = "These lyrics have no times, so they do not follow the music.";
            let event = lyrics_gap(ui, gap, step);
            for line in track.lyrics.lines() {
                ui.text(line).w_fill().text_size(size).line_height(size * 1.25).selectable();
            }
            event
        })
    })
}
