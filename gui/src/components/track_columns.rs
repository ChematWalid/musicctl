//! The columns of a list of songs. A new one is an entry in [`COLUMNS`].

use cpui::{Align, Font, IconName, TableColumn, Ui};

use super::cut_text::cut_text;
use super::track_table::TrackTable;
use crate::state::library::Track;
use crate::state::sorting::SortKey;
use crate::text::{ago, clock, date, now};
use crate::theme::{size, space};

/// What the pin before a number means.
pub const PINNED: &str = "Pinned: a sync does not remove it";

pub struct Column {
    title: &'static str,
    /// What a click on its name sorts by.
    pub sort: Option<SortKey>,
    /// `None` shares the room that the others leave.
    width: Option<f32>,
    align: Align,
    pub cell: Cell,
    /// Whether a table has it.
    is_shown: fn(&TrackTable<'_>) -> bool,
}

/// What is in a column.
#[derive(Clone, Copy)]
pub enum Cell {
    /// The handle to drag a row.
    Grip,
    /// Cover, title and artist.
    Song,
    /// Only shows something.
    Plain(fn(&mut Ui<'_>, &Track)),
}

const COLUMNS: [Column; 8] = [
    Column {
        title: "",
        sort: None,
        width: Some(size::COLUMN_GRIP),
        align: Align::Start,
        cell: Cell::Grip,
        is_shown: |table| table.sortable,
    },
    Column {
        title: "#",
        sort: None,
        width: Some(size::COLUMN_INDEX),
        align: Align::End,
        cell: Cell::Plain(position),
        is_shown: |table| table.numbered,
    },
    Column {
        title: "Title",
        sort: Some(SortKey::Title),
        width: None,
        align: Align::Start,
        cell: Cell::Song,
        is_shown: |_| true,
    },
    Column {
        title: "Lyrics",
        sort: None,
        width: None,
        align: Align::Start,
        cell: Cell::Plain(|ui, track| one_line(ui, &track.line)),
        is_shown: |table| table.lyrics,
    },
    Column {
        title: "Album",
        sort: Some(SortKey::Album),
        width: None,
        align: Align::Start,
        cell: Cell::Plain(|ui, track| one_line(ui, &track.album)),
        is_shown: |table| table.has_room(size::ALBUM_FROM),
    },
    Column {
        title: "Added",
        sort: Some(SortKey::Added),
        width: Some(size::COLUMN_ADDED),
        align: Align::End,
        cell: Cell::Plain(added),
        is_shown: |table| table.has_room(size::ADDED_FROM),
    },
    Column {
        title: "Plays",
        sort: Some(SortKey::Plays),
        width: Some(size::COLUMN_PLAYS),
        align: Align::End,
        cell: Cell::Plain(|ui, track| number(ui, track.plays.map(|plays| plays.to_string()))),
        is_shown: |table| table.has_room(size::ALBUM_FROM),
    },
    Column {
        title: "Length",
        sort: Some(SortKey::Length),
        width: Some(size::COLUMN_LENGTH),
        align: Align::End,
        // A playlist that a rule filled does not know the lengths.
        cell: Cell::Plain(|ui, track| {
            number(ui, (track.duration > 0).then(|| clock(f64::from(track.duration))));
        }),
        is_shown: |_| true,
    },
];

/// The columns of `table`.
pub fn columns(table: &TrackTable<'_>) -> Vec<&'static Column> {
    COLUMNS.iter().filter(|column| (column.is_shown)(table)).collect()
}

impl Column {
    /// As CPUI takes it; `named` ones can be clicked to sort.
    pub fn declare(&self, named: bool) -> TableColumn<'static> {
        let column = TableColumn::new(self.title).align(self.align);
        let column = self
            .width
            .map_or(column.w_fill(), |width| TableColumn::new(self.title).w(width).align(self.align));
        if named && self.sort.is_some() { column.sortable() } else { column }
    }
}

fn position(ui: &mut Ui<'_>, track: &Track) {
    ui.row().w_fill().gap(space::TIGHT).items_center().justify_end().children(|ui| {
        if track.pinned {
            ui.icon(IconName::Pin).size(size::PIN).aria_label(PINNED).tooltip(PINNED);
        }
        ui.text(track.index).muted().text_sm().tabular_nums(true);
    });
}

/// "3 days ago", with the date in a tooltip; after a week the date itself.
fn added(ui: &mut Ui<'_>, track: &Track) {
    let Some(added) = track.added else { return };
    let (day, recent) = (date(added), ago((now() - added).max(0.0)));
    let text = ui.text(recent.as_ref().unwrap_or(&day)).muted().text_sm().tabular_nums(true);
    drop(if recent.is_some() { text.tooltip(&day) } else { text });
}

fn number(ui: &mut Ui<'_>, number: Option<String>) {
    ui.text(number.unwrap_or_default()).muted().tabular_nums(true);
}

/// Quiet text that is cut at the end of its cell.
fn one_line(ui: &mut Ui<'_>, text: &str) {
    let font = Font::ui(ui.theme().font_size);
    ui.column().w_fill().items_start().children(|ui| cut_text(ui, text, font, |text| text.muted()));
}
