//! What plays now and after it, to jump to, move and take out.

mod actions;
mod chosen;
mod handles;
mod pass;
mod rows;

use std::collections::BTreeSet;

use cpui::{Align, IconName, TableColumn, TableResponse, TableRow, Theme, Ui};

pub use self::actions::{Chosen, Direction, MoveKeys, queue_menu};
use self::actions::{actions, queue_bar};
use self::chosen::{choose_beside, keys, lit, settle};
use self::handles::{handle, remove_button};
use self::pass::Pass;
use self::rows::{NOW_ROWS, QueueOrder, Row, rows};
use super::bare_table::{bare, row_place};
use super::cover::cover_with;
use super::cover_button::play_button;
use super::draggable::drag_started;
use super::drop_target::drop_between;
use super::link_text::{Look, queue_artists};
use super::menus::known::Known;
use super::menus::rows::is_for_menu;
use super::playing_mark::playing_mark;
use super::selection_bar::Barred;
use super::song_names::title_and_artists;
use crate::state::asked::SongAction;
use crate::state::client::Repeat;
use crate::state::covers::Art;
use crate::state::dragging::{Deed, Dragged};
use crate::state::picked::Named;
use crate::state::queue::QueueTrack;
use crate::state::selection::Selection;
use crate::text::clock;
use crate::theme::{grown, size, space, track_row};

/// What the user did. Songs are told by their `id`.
#[derive(Clone, Debug, PartialEq)]
pub enum QueueEvent {
    /// Play this one now.
    Jump(String),
    Remove(Vec<String>),
    /// Together into the gap before this place in the whole list, from 0.
    Move(Vec<String>, usize),
    /// Together behind the song that plays.
    Next(Vec<String>),
    /// Take out all that comes.
    Clear,
    PlayLibrary,
    /// Something asked of these songs.
    Songs(Vec<Named>, SongAction),
    /// The one at this place of the whole list is dragged from now on, with all at these places if it is one of them.
    Dragged(usize, BTreeSet<usize>),
    /// What was dragged was dropped between the songs.
    Drop(Deed),
}

pub struct QueueList<'a> {
    /// The whole list, also what was before.
    pub tracks: &'a [QueueTrack],
    pub repeat: Option<Repeat>,
    pub playing: bool,
    pub keys: MoveKeys,
    pub known: Known<'a>,
    pub dragged: Option<&'a Dragged>,
}

impl QueueList<'_> {
    /// `art` tells the cover of a file; it is asked only for rows on screen, or near it.
    pub fn show(
        &self,
        ui: &mut Ui<'_>,
        selection: &mut Selection,
        mut art: impl FnMut(&Ui<'_>, Option<&str>) -> Art,
    ) -> Option<QueueEvent> {
        let current = self.tracks.iter().position(|track| track.current)?;
        let rows = rows(self.tracks, current, self.repeat);
        let alone = rows.len() == NOW_ROWS;
        let height = track_row(&ui.theme());
        let area = ui.column().w_fill();
        let area = if alone { area.h(NOW_ROWS as f32 * height) } else { area.fill() };
        let event = area.children(|ui| {
            let event = self.table(ui, (&rows, current), selection, &mut art);
            self.bar(ui, (&rows, current), selection).or(event)
        });
        if alone { nothing_comes(ui).or(event) } else { event }
    }

    /// They stay selected by their ids: they are the same songs when the list changes.
    fn table(
        &self,
        ui: &mut Ui<'_>,
        (rows, current): (&[Row], usize),
        selection: &mut Selection,
        art: &mut impl FnMut(&Ui<'_>, Option<&str>) -> Art,
    ) -> Option<QueueEvent> {
        let keys = keys(rows, self.tracks);
        selection.recall(&keys);
        let before = selection.clone();
        let mut pass = Pass {
            hovered: ui.local("hovered", || None),
            chosen: selection.cursor.filter(|_| selection.len() < 2),
            dragging: self.dragged.is_some(),
            ..Pass::default()
        };
        let columns = columns(&ui.theme());
        selection.rows = lit(selection);
        let Selection { rows: lit, cursor, .. } = &mut *selection;
        let table = bare(ui, |ui| {
            let height = track_row(&ui.theme());
            let table = ui.table(&columns, rows.len()).row_height(height).selection(lit).selected(cursor);
            let table = table.h_fill().show(|row, at| match &rows[at] {
                Row::Heading(text) => heading(row, text, at, rows.len(), &mut pass),
                Row::Song(i) => self.song(row, *i, at, &mut pass, art),
            });
            pass.dropped = drop_between(ui, self.dragged, &table.response(), rows.len(), &QueueOrder(rows));
            table
        });
        settle(ui, &table, (rows, &keys), (selection, &before));
        let event = self.used(ui, &table, (rows, current), selection, pass);
        self.after(&event, (rows, &keys), selection);
        selection.remember(&keys);
        event
    }

    /// When what is selected goes, the keyboard stays beside it.
    fn after(
        &self,
        event: &Option<QueueEvent>,
        (rows, keys): (&[Row], &[Option<&str>]),
        selection: &mut Selection,
    ) {
        if let Some(QueueEvent::Remove(ids)) = event
            && selection.iter().filter_map(|&row| keys[row]).eq(ids)
        {
            choose_beside(rows, keys, selection);
        }
    }

    /// The places of the songs that are selected, or of the one that the keyboard is on.
    fn chosen(rows: &[Row], selection: &Selection) -> Vec<usize> {
        let of = |row: &usize| match rows.get(*row) {
            Some(Row::Song(i)) => Some(*i),
            _ => None,
        };
        let songs: Vec<_> = selection.iter().filter_map(of).collect();
        if songs.is_empty() { selection.cursor.iter().filter_map(of).collect() } else { songs }
    }

    fn bar(
        &self,
        ui: &mut Ui<'_>,
        (rows, current): (&[Row], usize),
        selection: &mut Selection,
    ) -> Option<QueueEvent> {
        if !selection.has_bar() {
            return None;
        }
        let songs = Self::chosen(rows, selection);
        let chosen = Chosen { tracks: self.tracks, songs: &songs, current };
        match queue_bar(ui, chosen, self.known)? {
            Barred::Did(event) => {
                self.after(&Some(event.clone()), (rows, &keys(rows, self.tracks)), selection);
                Some(event)
            }
            Barred::Clear => {
                selection.clear();
                None
            }
        }
    }

    /// Keeps what this frame found out for the next one, and tells what the user did.
    ///
    /// A row is not hovered while its button is, so the button counts too: it would go away under the
    /// pointer.
    fn used(
        &self,
        ui: &mut Ui<'_>,
        table: &TableResponse,
        (rows, current): (&[Row], usize),
        selection: &Selection,
        pass: Pass,
    ) -> Option<QueueEvent> {
        let hovered = pass.on_button.or(table.hovered());
        if hovered != pass.hovered {
            ui.local_mut("hovered", || None, |kept| *kept = hovered);
            ui.request_repaint();
        }
        let songs = Self::chosen(rows, selection);
        let dragged = drag_started(ui, hovered).or(pass.held).and_then(|at| match rows[at] {
            Row::Song(i) => Some(QueueEvent::Dragged(i, songs.iter().copied().collect())),
            Row::Heading(_) => None,
        });
        let mut event = pass.dropped.map(QueueEvent::Drop).or(dragged).or(pass.event);
        let menu_open = ui.local("menu", || false);
        if let Some(at) = table.activated().filter(|_| !is_for_menu(ui, menu_open))
            && let Row::Song(i) = rows[at]
            && i != current
        {
            event = Some(QueueEvent::Jump(self.tracks[i].id.clone()));
        }
        if songs.is_empty() {
            return event;
        }
        let area = table.response();
        let place = row_place(ui, &area, selection.cursor.or(selection.first().copied()).unwrap_or_default());
        let chosen = Chosen { tracks: self.tracks, songs: &songs, current };
        let (done, open) = actions(ui, (&area, place), chosen, &self.keys, self.known);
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
                handle(ui, track, at, pass);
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
    if let Some((source, song)) = opened.zip(track.named()) {
        pass.event = Some(QueueEvent::Songs(vec![song], SongAction::Open(source)));
    }
    pass.on_button = area.filter(|area| area.hovered()).map(|_| at).or(pass.on_button);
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
