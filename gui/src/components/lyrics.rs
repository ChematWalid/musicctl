//! Lyrics with times that scroll with the song.

use std::time::Duration;

use cpui::{Color, Response, Ui};

use super::lyric_line::lyric_line;
use super::menus::thing::{LineAction, line_menu};
use super::menus::{Spot, menu_on};
use crate::state::library::Line;
use crate::theme::space;

/// How long the lyrics stay where the user scrolled them while the music goes on.
const READING: Duration = Duration::from_secs(5);
/// How fast they move to the sung line: the part of the way that is left shrinks to a third in
/// one `SPEED`th of a second.
const SPEED: f32 = 7.0;
/// Longest step of that movement in seconds, so that it also starts softly after a pause.
const STEP: f32 = 0.02;

#[derive(Default)]
pub struct Lyrics {
    /// Where the lyrics were scrolled to from here; `None` until they are laid out.
    offset: Option<f32>,
    /// When the user last scrolled them, until they follow the song again.
    scrolled_at: Option<Duration>,
    drawn_at: Duration,
}

/// One of `lines` with its menu. Returns what was asked of it, and where it is.
///
/// The column is there for its place: a paragraph of links does not tell its own.
fn asked(
    ui: &mut Ui<'_>,
    lines: &[Line],
    line: &Line,
    (position, size, unsung): (Option<f64>, f32, Color),
    can_seek: bool,
) -> (Option<LineAction>, Response) {
    let (shown, place) =
        ui.column().w_fill().children_with_response(|ui| lyric_line(ui, line, position, (size, unsung)));
    let start = can_seek.then_some(line.start);
    let menu = menu_on(ui, Spot::of(&shown), || line_menu(&line.text, start, &whole(lines)));
    let clicked = start.filter(|_| shown.clicked()).map(LineAction::Seek);
    (menu.event.or(clicked), place)
}

impl Lyrics {
    /// The user scrolled away from the sung line.
    pub fn is_away(&self) -> bool {
        self.scrolled_at.is_some()
    }

    /// Goes back to the sung line, and on with the song.
    pub fn follow(&mut self) {
        self.scrolled_at = None;
    }

    /// `position` is in seconds; `size` is that of the text and `unsung` its colour before and after it
    /// is sung. Returns what was asked of a line; one
    /// whose start is not in reach of the player, because it `can_seek` nowhere, plays from nowhere.
    pub fn show(
        &mut self,
        ui: &mut Ui<'_>,
        lines: &[Line],
        position: Option<f64>,
        playing: bool,
        (size, unsung): (f32, Color),
        can_seek: bool,
    ) -> Option<LineAction> {
        let current = position.and_then(|at| current(lines, at));
        let mut clicked = None;
        let (mut first, mut sung) = (None, None);
        let ((), area) = ui.scroll().fill().gap(size * 0.6).py(space::WIDE).children_with_response(|ui| {
            for (i, line) in lines.iter().enumerate() {
                let is_sung = current == Some(i);
                ui.key(i, |ui| {
                    let look = (position.filter(|_| is_sung), size, unsung);
                    let (event, place) = asked(ui, lines, line, look, can_seek);
                    clicked = event.or(clicked.take());
                    if is_sung {
                        sung = Some(place);
                    }
                    first.get_or_insert(place);
                });
            }
        });
        if matches!(clicked, Some(LineAction::Seek(_))) {
            self.follow();
        }
        if position.is_some() {
            self.scroll(ui, &area, first.zip(sung), playing);
        }
        clicked
    }

    /// Moves the sung line towards the middle of `area`, unless the user scrolled. `sung` is the
    /// first line of all and the sung one.
    ///
    /// Places count from the first line, as those in the window are from before the last scroll.
    fn scroll(
        &mut self,
        ui: &mut Ui<'_>,
        area: &Response,
        sung: Option<(Response, Response)>,
        playing: bool,
    ) {
        let now = ui.elapsed();
        let passed = now.saturating_sub(self.drawn_at).as_secs_f32().min(STEP);
        self.drawn_at = now;
        let Some(metrics) = ui.scroll_metrics(area) else {
            *self = Self { drawn_at: now, ..Self::default() };
            ui.request_repaint();
            return;
        };
        if self.offset.is_some_and(|offset| offset.min(metrics.max_offset()) != metrics.offset) {
            self.scrolled_at = Some(now);
        }
        let is_new = self.offset.replace(metrics.offset).is_none();
        if self.is_reading(now, playing) {
            return;
        }
        let middle = sung.map_or(0.0, |(first, line)| {
            let (first, line) = (first.rect(), line.rect());
            line.y - first.y + (line.h - metrics.viewport) / 2.0
        });
        let way = middle.clamp(0.0, metrics.max_offset()) - metrics.offset;
        if way.abs() < 1.0 {
            return;
        }
        let at_once = is_new || ui.theme().motion == 0.0;
        let part = if at_once { 1.0 } else { 1.0 - (-passed * SPEED).exp() };
        let offset = metrics.offset + way * part;
        self.offset = Some(offset);
        ui.set_scroll_offset(area, offset);
        ui.request_repaint();
    }

    /// Whether the user looks at other lines. That ends some time after they were scrolled, while the
    /// music plays.
    fn is_reading(&mut self, now: Duration, playing: bool) -> bool {
        let Some(at) = self.scrolled_at else { return false };
        if !playing || now < at + READING {
            return true;
        }
        self.follow();
        false
    }
}

/// All lines as text.
fn whole(lines: &[Line]) -> String {
    lines.iter().map(|line| line.text.as_str()).collect::<Vec<_>>().join("\n")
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
