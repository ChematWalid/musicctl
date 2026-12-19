//! The lyrics of the track that plays, in time with it.

use std::time::Duration;

use cpui::{Align, FontWeight, IconName, Ui};

use crate::args;
use crate::components::loaded::loaded;
use crate::state::library::{self, Details, Line};
use crate::state::loaded::Loaded;
use crate::state::player::Player;
use crate::state::shared::Shared;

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
                let show = move |client: &dyn crate::state::client::Client| library::show(client, &file);
                shared.load(ui, &mut self.details, |gui| &mut gui.playing.details, show);
            }
        }
        if now.player.is_none() {
            let hint = "Play something from the library: its lyrics appear here as it goes.";
            ui.empty("Nothing is playing").icon(IconName::Music).description(hint);
            return;
        }
        ui.column().w_fill().gap(4).children(|ui| {
            ui.title(now.title.as_deref().unwrap_or("Unknown track")).truncate();
            ui.text(now.artist.as_deref().unwrap_or_default()).muted().truncate();
        });
        if now.file.is_none() {
            ui.empty("No lyrics").icon(IconName::Mic).description("This track is not in your library.");
            return;
        }
        let Some(track) = &self.details.value else {
            loaded(ui, &self.details, |_, _| {});
            return;
        };
        if track.timed.is_empty() {
            let without = "Maintenance → Lyrics can look for them.";
            if track.lyrics.is_empty() {
                ui.empty("No lyrics").icon(IconName::Mic).description(without);
                return;
            }
            ui.text("These lyrics have no times, so they do not follow the music.").muted().text_sm();
            ui.key(&track.file, |ui| {
                ui.scroll().fill().gap(8).children(|ui| {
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
            let ((), area) = ui.scroll().fill().gap(6).py(40).children_with_response(|ui| {
                for (i, line) in track.timed.iter().enumerate() {
                    let sung = position.filter(|_| current == Some(i));
                    ui.key(i, |ui| {
                        let shown = lyric(ui, line, sung);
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
        if now.state == crate::state::client::State::Playing {
            ui.request_repaint_after(Duration::from_millis(60));
        }
    }
}

/// One line; `sung` is the position when it is sung now.
fn lyric(ui: &mut Ui<'_>, line: &Line, sung: Option<f64>) -> cpui::Response {
    let theme = ui.theme();
    let text = if line.text.is_empty() { "♪" } else { &line.text };
    let (_, shown) = ui
        .rich_text(|rich| {
            let Some(at) = sung else {
                rich.link(text, ()).text_color(theme.muted_foreground);
                return;
            };
            if line.words.is_empty() {
                rich.link(text, ()).text_color(theme.accent).font_weight(FontWeight::BOLD);
                return;
            }
            // Runs, not one text per word: only a whole line can be laid out right to left.
            let split = line.words.partition_point(|word| word.start <= at);
            for (words, color) in
                [(&line.words[..split], theme.accent), (&line.words[split..], theme.foreground)]
            {
                let text: String = words.iter().map(|word| word.text.as_str()).collect();
                if !text.is_empty() {
                    rich.link(text, ()).text_color(color).font_weight(FontWeight::BOLD);
                }
            }
        })
        .text_size(if sung.is_some() { 24 } else { 18 })
        .text_align(Align::Center)
        .w_fill()
        .key_with_response();
    shown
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
