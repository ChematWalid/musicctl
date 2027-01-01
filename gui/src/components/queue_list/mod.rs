//! What plays now and after it, to jump to, move and take out.

mod actions;
mod handles;
mod pass;
mod rows;

use cpui::{Align, IconName, TableColumn, TableResponse, TableRow, Theme, Ui};

pub use self::actions::{Direction, MoveKeys, queue_menu};
use self::handles::{grip, remove_button};
use self::pass::{Carried, Pass};
use self::rows::{NOW_ROWS, Row, gap_for, place_of, rows, song_at};
use super::bare_table::{bare, row_place};
use super::cover::cover_with;
use super::cover_button::play_button;
use super::drag_rows::drag_started;
use super::drop_target::drop_between;
use super::link_text::{Look, queue_artists};
use super::menus::known::Known;
use super::menus::rows::hold_cursor;
use super::playing_mark::playing_mark;
use super::song_names::title_and_artists;
use crate::state::asked::SongAction;
use crate::state::client::Repeat;
use crate::state::covers::Art;
use crate::state::picked::Named;
use crate::state::queue::QueueTrack;
use crate::text::clock;
use crate::theme::{grown, size, space, track_row};

/// What the user did. Songs are told by their `id`.
#[derive(Clone, Debug, PartialEq)]
pub enum QueueEvent {
    /// Play this one now.
    Jump(String),
    Remove(String),
    /// Into the gap before this place in the whole list, from 0.
    Move(String, usize),
    /// Take out all that comes.
    Clear,
    PlayLibrary,
    /// Something asked of this song.
    Song(Named, SongAction),
    /// This one is dragged from now on.
    Dragged(Named),
}

pub struct QueueList<'a> {
    /// The whole list, also what was before.
    pub tracks: &'a [QueueTrack],
    pub repeat: Option<Repeat>,
    pub playing: bool,
    pub keys: MoveKeys,
    pub known: Known<'a>,
}

impl QueueList<'_> {
    /// `art` tells the cover of a file; it is asked only for rows on screen, or near it.
    pub fn show(
        &self,
        ui: &mut Ui<'_>,
        mut art: impl FnMut(&Ui<'_>, Option<&str>) -> Art,
    ) -> Option<QueueEvent> {
        let current = self.tracks.iter().position(|track| track.current)?;
        let rows = rows(self.tracks, current, self.repeat);
        let alone = rows.len() == NOW_ROWS;
        let height = track_row(&ui.theme());
        let area = ui.column().w_fill();
        let area = if alone { area.h(NOW_ROWS as f32 * height) } else { area.fill() };
        let event = area.children(|ui| self.table(ui, &rows, current, &mut art));
        if alone { nothing_comes(ui).or(event) } else { event }
    }

    /// The chosen one is kept by its id: it stays the same song when the list changes.
    fn table(
        &self,
        ui: &mut Ui<'_>,
        rows: &[Row],
        current: usize,
        art: &mut impl FnMut(&Ui<'_>, Option<&str>) -> Art,
    ) -> Option<QueueEvent> {
        let id = ui.local("chosen", || None::<String>);
        let is_chosen = |row: &Row| matches!(row, Row::Song(i) if Some(&self.tracks[*i].id) == id.as_ref());
        let mut pass = Pass {
            hovered: ui.local("hovered", || None),
            chosen: rows.iter().position(is_chosen),
            dragging: ui.is_dragging(),
            ..Pass::default()
        };
        let columns = columns(&ui.theme());
        let mut selected = pass.chosen;
        let table = bare(ui, |ui| {
            let height = track_row(&ui.theme());
            let table = ui.table(&columns, rows.len()).row_height(height).selected(&mut selected);
            let table = table.h_fill().show(|row, at| match &rows[at] {
                Row::Heading(text) => heading(row, text, at, rows.len(), &mut pass),
                Row::Song(i) => self.song(row, *i, at, &mut pass, art),
            });
            let takes = |over, gap| gap_for(rows, over, gap);
            let dropped = drop_between(ui, &table.response(), rows.len(), takes);
            pass.dropped = dropped.and_then(|(Carried(id), gap)| Some((id, place_of(rows, gap)?)));
            table
        });
        self.drag_preview(ui);
        let event = self.settle(ui, &table, rows, (selected, current), pass);
        if let Some(QueueEvent::Remove(id)) = &event {
            self.choose_beside(ui, id);
        }
        event
    }

    /// When the chosen song `id` goes, the keyboard stays beside it.
    fn choose_beside(&self, ui: &mut Ui<'_>, id: &str) {
        let next = self.beside(id);
        let choose = |kept: &mut Option<String>| kept.take_if(|kept| kept == id).map_or((), |_| *kept = next);
        ui.local_mut("chosen", || None, choose);
    }

    /// The song after the one that goes, else the one before it.
    fn beside(&self, id: &str) -> Option<String> {
        let at = self.tracks.iter().position(|track| track.id == id)?;
        let next = self.tracks.get(at + 1).or_else(|| self.tracks.get(at.checked_sub(1)?));
        next.map(|track| track.id.clone())
    }

    /// Keeps what this frame found out for the next one, and tells what the user did.
    ///
    /// A row is not hovered while its button is, so the button counts too: it would go away under the
    /// pointer.
    fn settle(
        &self,
        ui: &mut Ui<'_>,
        table: &TableResponse,
        rows: &[Row],
        (mut selected, current): (Option<usize>, usize),
        pass: Pass,
    ) -> Option<QueueEvent> {
        let hovered = pass.on_button.or(table.hovered());
        let dragged = drag_started(ui, hovered).and_then(|at| self.named(&rows[at]));
        if hovered != pass.hovered {
            ui.local_mut("hovered", || None, |kept| *kept = hovered);
            ui.request_repaint();
        }
        let id = |i: usize| self.tracks[i].id.clone();
        let mut event = dragged.map(QueueEvent::Dragged).or(pass.event);
        if let Some((id, gap)) = pass.dropped {
            event = Some(QueueEvent::Move(id, gap));
        }
        let area = table.response();
        let in_menu = hold_cursor(ui, &area, rows.len(), (&mut selected, pass.chosen));
        let song = selected.and_then(|at| song_at(rows, at, pass.chosen));
        if selected != pass.chosen {
            ui.local_mut("chosen", || None, |kept| *kept = song.map(id));
            ui.request_repaint();
        }
        if let Some(at) = table.activated().filter(|_| !in_menu)
            && let Row::Song(i) = rows[at]
            && i != current
        {
            event = Some(QueueEvent::Jump(id(i)));
        }
        let Some(song) = song else { return event };
        let place = row_place(ui, &area, selected.unwrap_or_default());
        let (done, open) =
            actions::actions(ui, (&area, place), self.tracks, (song, current), &self.keys, self.known);
        ui.local_mut("menu", || false, |kept| *kept = open);
        done.or(event)
    }

    fn song(
        &self,
        row: &mut TableRow<'_, '_>,
        i: usize,
        at: usize,
        pass: &mut Pass,
        art: &mut impl FnMut(&Ui<'_>, Option<&str>) -> Art,
    ) {
        let track = &self.tracks[i];
        let shown = pass.is_shown(at);
        row.cell(|ui| {
            if !track.current {
                grip(ui, track, shown);
            }
        });
        row.cell(|ui| {
            let of = track.file.as_deref();
            let art = art(ui, of);
            ui.row().fill().gap(space::MEDIUM).items_center().children(|ui| {
                cover_with(ui, &art, of.unwrap_or(&track.label), size::COVER_ROW, "", |ui| {
                    self.on_cover(ui, track, at, pass);
                });
                names(ui, track, at, pass);
            });
        });
        let length = (track.duration > 0).then(|| clock(f64::from(track.duration)));
        row.text(length.unwrap_or_default()).muted().tabular_nums(true);
        row.cell(|ui| {
            if shown && !track.current && !pass.dragging {
                remove_button(ui, track, at, pass);
            }
        });
    }

    /// The key keeps the button the same when its cover arrives.
    fn on_cover(&self, ui: &mut Ui<'_>, track: &QueueTrack, at: usize, pass: &mut Pass) {
        if track.current {
            playing_mark(ui, size::COVER_ROW, self.playing);
        } else if pass.is_shown(at) && !pass.dragging {
            let play = ui.key("play", |ui| play_button(ui, &track.title));
            if play.clicked() {
                pass.event = Some(QueueEvent::Jump(track.id.clone()));
            }
            pass.on_button = play.hovered().then_some(at).or(pass.on_button);
        }
    }

    /// The song of a row, if the library has it.
    fn named(&self, row: &Row) -> Option<Named> {
        let Row::Song(i) = row else { return None };
        named(&self.tracks[*i])
    }

    /// The window shows songs of the library that are dragged; this is for the others.
    fn drag_preview(&self, ui: &mut Ui<'_>) {
        let carried = ui.drag_payload::<Carried>();
        let song = carried.and_then(|Carried(id)| self.tracks.iter().find(|track| track.id == *id));
        let Some(song) = song.filter(|song| song.file.is_none()) else { return };
        ui.drag_preview(|ui| drop(ui.text(format_args!("Move “{}”", song.title))));
    }
}

fn columns(theme: &Theme) -> [TableColumn<'static>; 4] {
    let of = |title, width| TableColumn::new(title).w(grown(theme, width));
    [
        of("", size::COLUMN_GRIP),
        TableColumn::new("Title").w_fill(),
        of("Length", size::COLUMN_LENGTH).align(Align::End),
        of("", size::COLUMN_ACTION),
    ]
}

/// The title and the artists of `track`, in row `at`.
fn names(ui: &mut Ui<'_>, track: &QueueTrack, at: usize, pass: &mut Pass) {
    let look = Look::small(ui).in_row();
    let (opened, area) = title_and_artists(ui, &track.title, &queue_artists(track), look, track.current);
    if let Some((source, song)) = opened.zip(named(track)) {
        pass.event = Some(QueueEvent::Song(song, SongAction::Open(source)));
    }
    pass.on_button = area.filter(|area| area.hovered()).map(|_| at).or(pass.on_button);
}

/// It as a song of the library, if it is one.
fn named(track: &QueueTrack) -> Option<Named> {
    let QueueTrack { file, label, title, .. } = track;
    Some(Named { file: file.clone()?, label: label.clone(), title: title.clone() })
}

fn heading(row: &mut TableRow<'_, '_>, text: &str, at: usize, count: usize, pass: &mut Pass) {
    row.text("");
    row.cell(|ui| {
        ui.column().fill().justify_end().pb(space::SMALL).children(|ui| {
            ui.text(text).muted().text_sm().font_semibold().truncate();
        });
    });
    row.cell(|ui| {
        if at == NOW_ROWS && count > NOW_ROWS {
            let clear = ui.button("Clear").ghost().small().tooltip("Remove all that comes next").response();
            if clear.clicked() {
                pass.event = Some(QueueEvent::Clear);
            }
            pass.on_button = clear.hovered().then_some(at).or(pass.on_button);
        }
    });
    row.text("");
}

fn nothing_comes(ui: &mut Ui<'_>) -> Option<QueueEvent> {
    ui.column().w_fill().gap(space::MEDIUM).items_start().children(|ui| {
        ui.text("Nothing comes after this song.").muted();
        let play = ui.button("Play your library").icon(IconName::Play).outline();
        play.clicked().then_some(QueueEvent::PlayLibrary)
    })
}
