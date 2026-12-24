//! The columns of a list of songs. A new one is an entry in [`COLUMNS`].

use cpui::{Align, IconName, RichTextUi, Sizing, Ui};

use super::column_names::ColumnName;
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

/// The grip has its column also while it is empty: the others stay where they are when the list is sorted. A
/// playlist that a rule filled does not know the lengths.
const COLUMNS: [Column; 9] = [
    Column {
        name: ColumnName {
            title: "",
            sort: None,
            width: Sizing::Fixed(size::COLUMN_GRIP),
            align: Align::Start,
        },
        cell: Cell::Grip,
        is_shown: |table| table.numbered,
    },
    Column {
        name: ColumnName {
            title: "#",
            sort: None,
            width: Sizing::Fixed(size::COLUMN_INDEX),
            align: Align::End,
        },
        cell: Cell::Plain(position),
        is_shown: |table| table.numbered,
    },
    Column {
        name: ColumnName {
            title: "Title",
            sort: Some(SortKey::Title),
            width: Sizing::Grow(1.5),
            align: Align::Start,
        },
        cell: Cell::Song,
        is_shown: |_| true,
    },
    Column {
        name: ColumnName { title: "Lyrics", sort: None, width: Sizing::FILL, align: Align::Start },
        cell: Cell::Plain(lyrics),
        is_shown: |table| table.lyrics,
    },
    Column {
        name: ColumnName {
            title: "Album",
            sort: Some(SortKey::Album),
            width: Sizing::FILL,
            align: Align::Start,
        },
        cell: Cell::Album,
        is_shown: |table| table.has_room(size::ALBUM_FROM),
    },
    Column {
        name: ColumnName { title: "", sort: None, width: Sizing::Fixed(size::HIT), align: Align::Center },
        cell: Cell::Like,
        is_shown: |table| table.likes.is_some(),
    },
    Column {
        name: ColumnName {
            title: "Added",
            sort: Some(SortKey::Added),
            width: Sizing::Fixed(size::COLUMN_ADDED),
            align: Align::End,
        },
        cell: Cell::Plain(added),
        is_shown: |table| table.has_room(size::ADDED_FROM),
    },
    Column {
        name: ColumnName {
            title: "Plays",
            sort: Some(SortKey::Plays),
            width: Sizing::Fixed(size::COLUMN_PLAYS),
            align: Align::End,
        },
        cell: Cell::Plain(|ui, track| number(ui, track.plays.map(|plays| plays.to_string()))),
        is_shown: |table| table.has_room(size::ALBUM_FROM),
    },
    Column {
        name: ColumnName {
            title: "Length",
            sort: Some(SortKey::Length),
            width: Sizing::Fixed(size::COLUMN_LENGTH),
            align: Align::End,
        },
        cell: Cell::Plain(|ui, track| {
            number(ui, (track.duration > 0).then(|| clock(f64::from(track.duration))));
        }),
        is_shown: |_| true,
    },
];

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

/// The line that has the words of a search, with those marked.
fn lyrics(ui: &mut Ui<'_>, track: &Track) {
    let color = ui.theme().foreground;
    let line = ui.rich_text(|rich: &mut RichTextUi<'_, '_, ()>| {
        for (text, marked) in marked(&track.line, &track.marks) {
            if marked {
                rich.bold(text).text_color(color);
            } else {
                rich.text(text);
            }
        }
    });
    drop(line.muted().w_fill().truncate());
}

/// `line` in pieces, and whether each is one of the `marks`, which count letters.
fn marked<'a>(line: &'a str, marks: &[(usize, usize)]) -> Vec<(&'a str, bool)> {
    let at = |letter: usize| line.char_indices().nth(letter).map_or(line.len(), |(byte, _)| byte);
    let (mut pieces, mut done) = (Vec::new(), 0);
    for &(from, to) in marks {
        let (from, to) = (at(from).max(done), at(to).max(done));
        pieces.extend([(&line[done..from], false), (&line[from..to], true)]);
        done = to;
    }
    pieces.push((&line[done..], false));
    pieces.retain(|(text, _)| !text.is_empty());
    pieces
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn marks_count_letters_and_not_bytes() {
        let pieces = marked("Üb the Kéttle on", &[(7, 13), (14, 16)]);
        assert_eq!(pieces, [("Üb the ", false), ("Kéttle", true), (" ", false), ("on", true)]);
        assert_eq!(marked("short", &[(3, 99)]), [("sho", false), ("rt", true)]);
        assert!(marked("", &[(0, 1)]).is_empty());
    }
}
