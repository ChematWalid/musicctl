//! The columns of a list of songs. A new one is an entry in [`COLUMNS`].

use cpui::{Align, Font, IconName, Ui};

use super::column_names::ColumnName;
use super::cut_text::cut_text;
use super::track_table::TrackTable;
use crate::state::library::Track;
use crate::state::sorting::SortKey;
use crate::text::{ago, clock, date, now};
use crate::theme::{size, space};

/// What the pin before a number means.
pub const PINNED: &str = "Pinned: a sync does not remove it";

pub struct Column {
    pub name: ColumnName<SortKey>,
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
    /// The heart.
    Like,
    /// Leads to its page.
    Album,
    /// Only shows something.
    Plain(fn(&mut Ui<'_>, &Track)),
}

const COLUMNS: [Column; 9] = [
    Column {
        name: ColumnName { title: "", sort: None, width: Some(size::COLUMN_GRIP), align: Align::Start },
        cell: Cell::Grip,
        // Also empty: the other columns stay where they are when it is sorted.
        is_shown: |table| table.numbered,
    },
    Column {
        name: ColumnName { title: "#", sort: None, width: Some(size::COLUMN_INDEX), align: Align::End },
        cell: Cell::Plain(position),
        is_shown: |table| table.numbered,
    },
    Column {
        name: ColumnName { title: "Title", sort: Some(SortKey::Title), width: None, align: Align::Start },
        cell: Cell::Song,
        is_shown: |_| true,
    },
    Column {
        name: ColumnName { title: "Lyrics", sort: None, width: None, align: Align::Start },
        cell: Cell::Plain(|ui, track| one_line(ui, &track.line)),
        is_shown: |table| table.lyrics,
    },
    Column {
        name: ColumnName { title: "Album", sort: Some(SortKey::Album), width: None, align: Align::Start },
        cell: Cell::Album,
        is_shown: |table| table.has_room(size::ALBUM_FROM),
    },
    Column {
        name: ColumnName { title: "", sort: None, width: Some(size::HIT), align: Align::Center },
        cell: Cell::Like,
        is_shown: |table| table.likes.is_some(),
    },
    Column {
        name: ColumnName {
            title: "Added",
            sort: Some(SortKey::Added),
            width: Some(size::COLUMN_ADDED),
            align: Align::End,
        },
        cell: Cell::Plain(added),
        is_shown: |table| table.has_room(size::ADDED_FROM),
    },
    Column {
        name: ColumnName {
            title: "Plays",
            sort: Some(SortKey::Plays),
            width: Some(size::COLUMN_PLAYS),
            align: Align::End,
        },
        cell: Cell::Plain(|ui, track| number(ui, track.plays.map(|plays| plays.to_string()))),
        is_shown: |table| table.has_room(size::ALBUM_FROM),
    },
    Column {
        name: ColumnName {
            title: "Length",
            sort: Some(SortKey::Length),
            width: Some(size::COLUMN_LENGTH),
            align: Align::End,
        },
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
