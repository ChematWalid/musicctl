//! Which songs of the queue are selected, between its headings.

use std::collections::BTreeSet;

use cpui::{TableResponse, Ui};

use super::rows::{NOW_ROWS, Row, song_row};
use crate::components::menus::rows::{all_or_none, is_for_menu, select_rows};
use crate::state::queue::QueueTrack;
use crate::state::selection::{Selectable, Selection};

/// What each row is known by.
pub fn keys<'a>(rows: &[Row], tracks: &'a [QueueTrack]) -> Vec<Option<&'a str>> {
    let key = |row: &Row| match row {
        Row::Heading(_) => None,
        Row::Song(i) => tracks[*i].key(),
    };
    rows.iter().map(key).collect()
}

/// The places of the songs that are selected, or of the one that the keyboard is on.
pub fn places(rows: &[Row], selection: &Selection) -> Vec<usize> {
    let of = |row: &usize| match rows.get(*row) {
        Some(Row::Song(i)) => Some(*i),
        _ => None,
    };
    let songs: Vec<_> = selection.iter().filter_map(of).collect();
    if songs.is_empty() { selection.cursor.iter().filter_map(of).collect() } else { songs }
}

/// The rows that look selected: also the song that plays while the keyboard is on it, for its menu.
pub fn lit(selection: &Selection) -> BTreeSet<usize> {
    if selection.is_empty() {
        selection.cursor.filter(|&row| row < NOW_ROWS).into_iter().collect()
    } else {
        selection.rows.clone()
    }
}

/// Settles the `selection` after the table has changed it, which was `before`.
pub fn settle(
    ui: &mut Ui<'_>,
    table: &TableResponse,
    (rows, keys): (&[Row], &[Option<&str>]),
    (selection, before): (&mut Selection, &Selection),
) {
    let menu_open = ui.local("menu", || false);
    select_rows(ui, table, keys, (selection, before), menu_open);
    if is_for_menu(ui, menu_open) {
        return;
    }
    all_or_none(ui, keys, selection);
    if let Some(at) = selection.cursor.filter(|_| selection.cursor != before.cursor) {
        pass_heading(rows, keys, selection, (at, before.cursor));
    }
    if selection.rows != before.rows || selection.cursor != before.cursor {
        ui.request_repaint();
    }
}

/// The keyboard goes from a heading at `at` to the song beside it, which is selected in its place.
fn pass_heading(
    rows: &[Row],
    keys: &[Option<&str>],
    selection: &mut Selection,
    (at, before): (usize, Option<usize>),
) {
    let row = song_row(rows, at, before);
    selection.cursor = row;
    if let Some(row) = row.filter(|&row| row != at && keys[row].is_some()) {
        selection.rows.insert(row);
    }
}

/// When all that is selected goes, the keyboard stays beside it: on the song after it, else on the one before.
pub fn choose_beside(rows: &[Row], keys: &[Option<&str>], selection: &mut Selection) {
    selection.leave(rows.len(), |row| matches!(rows[row], Row::Song(_)));
    selection.rows = selection.cursor.into_iter().filter(|&row| keys[row].is_some()).collect();
}

#[cfg(test)]
mod tests {
    use super::*;

    /// A heading is "-", and the song that plays "*".
    fn list(text: &str) -> (Vec<Row>, Vec<Option<&str>>) {
        let row = |(i, c)| if c == '-' { Row::Heading(String::new()) } else { Row::Song(i) };
        let key = |(i, c)| (!"-*".contains(c)).then(|| &text[i..=i]);
        (text.chars().enumerate().map(row).collect(), text.char_indices().map(key).collect())
    }

    #[test]
    fn the_keyboard_stays_beside_what_goes() {
        let (rows, keys) = list("-*-ab-cd");
        let beside = |selected: &[usize]| {
            let mut selection = selected.iter().copied().collect();
            choose_beside(&rows, &keys, &mut selection);
            (selection.cursor, selection.rows)
        };
        assert_eq!(beside(&[3, 4]), (Some(6), [6].into()));
        assert_eq!(beside(&[6, 7]), (Some(4), [4].into()));
        assert_eq!(beside(&[3, 4, 6, 7]), (Some(1), [].into()), "the one that plays is not selected");
    }

    #[test]
    fn arrows_take_the_song_behind_a_heading() {
        let (rows, keys) = list("-*-ab-cd");
        let mut selection = Selection::from([4]);
        pass_heading(&rows, &keys, &mut selection, (5, Some(4)));
        assert_eq!((selection.cursor, selection.rows.clone()), (Some(6), [4, 6].into()));
        let mut selection = Selection::default();
        pass_heading(&rows, &keys, &mut selection, (2, Some(3)));
        assert_eq!((selection.cursor, selection.rows), (Some(1), [].into()));
    }
}
