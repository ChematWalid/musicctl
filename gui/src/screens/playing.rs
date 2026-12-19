//! The lyrics of the track that plays, in time with it.

use std::time::Duration;

use cpui::{Align, IconName, Ui};

use crate::args;
use crate::components::empty::empty;
use crate::components::loaded::loaded;
use crate::components::lyric_line::lyric_line;
use crate::state::client::{Client, State};
use crate::state::library::{self, Details, Line};
use crate::state::loaded::Loaded;
use crate::state::player::Player;
use crate::state::shared::Shared;
use crate::theme::space;

#[derive(Default)]
pub struct Playing {
    details: Loaded<Details>,
    /// File whose lyrics are loaded.
    file: Option<String>,
    /// The line scrolled to last.
    line: Option<usize>,
}

impl Playing {
    pub fn show(&mut self, ui: &mut Ui<'_>, shared: &mut Shared, player: &Player) {
        let now = &player.now;
        if self.file != now.file {
            self.file.clone_from(&now.file);
            self.line = None;
            self.details.clear();
            if let Some(file) = now.file.clone() {
                let show = move |client: &dyn Client| library::show(client, &file);
                shared.load(ui, &mut self.details, |gui| &mut gui.playing.details, show);
            }
        }
        if now.player.is_none() {
            let hint = "Play something from the library: its lyrics appear here as it goes.";
            empty(ui, IconName::Music, "Nothing is playing", hint);
            return;
        }
        ui.column().w_fill().gap(space::TIGHT).children(|ui| {
            ui.title(now.title.as_deref().unwrap_or("Unknown track")).truncate();
            ui.text(now.artist.as_deref().unwrap_or_default()).muted().truncate();
        });
        if now.file.is_none() {
            empty(ui, IconName::Mic, "No lyrics", "This track is not in your library.");
            return;
        }
        let Some(track) = &self.details.value else {
            loaded(ui, &self.details, |_, _| {});
            return;
        };
        if track.timed.is_empty() {
            let without = "Maintenance → Lyrics can look for them.";
            if track.lyrics.is_empty() {
                empty(ui, IconName::Mic, "No lyrics", without);
                return;
            }
            ui.text("These lyrics have no times, so they do not follow the music.").muted().text_sm();
            ui.key(&track.file, |ui| {
                ui.scroll().fill().gap(space::SMALL).children(|ui| {
                    for line in track.lyrics.lines() {
                        ui.text(line).w_fill().text_align(Align::Center).selectable();
                    }
                });
            });
            return;
        }
        let position = player.position(ui);
        let current = position.and_then(|at| current(&track.timed, at));
        let follow = current != self.line;
        self.line = current;
        let mut seek = None;
        ui.key(&track.file, |ui| {
            let mut sung_at = None;
            let ((), area) =
                ui.scroll().fill().gap(space::SNUG).py(space::WIDE).children_with_response(|ui| {
                    for (i, line) in track.timed.iter().enumerate() {
                        let sung = position.filter(|_| current == Some(i));
                        ui.key(i, |ui| {
                            let shown = lyric_line(ui, line, sung);
                            if shown.clicked() {
                                seek = Some(line.start);
                            }
                            if follow && current == Some(i) {
                                sung_at = Some(shown.rect());
                            }
                        });
                    }
                });
            if let (Some(line), Some(view)) = (sung_at, ui.scroll_viewport(&area)) {
                let middle = line.y - view.y - (view.h - line.h) / 2.0;
                let offset = ui.scroll_offset(&area) + middle;
                ui.set_scroll_offset(&area, offset.max(0.0));
            }
        });
        if let Some(start) = seek.filter(|_| now.can_seek != Some(false)) {
            shared.control(ui, args!["seek", format!("{start:.2}")]);
        }
        if now.state == State::Playing {
            ui.request_repaint_after(Duration::from_millis(60));
        }
    }
}

/// The line sung at `position`: the last one that has started.
fn current(lines: &[Line], position: f64) -> Option<usize> {
    lines.partition_point(|line| line.start <= position).checked_sub(1)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn the_current_line_has_started() {
        let lines = [2.0, 5.0].map(|start| Line { start, ..Line::default() });
        let at = |position| current(&lines, position);
        assert_eq!((at(1.9), at(2.0), at(4.9), at(60.0)), (None, Some(0), Some(0), Some(1)));
    }
}
