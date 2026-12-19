//! Numbers and lists of the statistics.

use cpui::{Align, TableColumn, Ui};
use serde_json::Value;

use super::plain_table::plain_table;
use crate::text::{scalar, words};
use crate::theme::{size, space};

/// The plain values of `value`, large.
pub fn stat_tiles(ui: &mut Ui<'_>, value: &Value) {
    let Some(map) = value.as_object() else { return };
    ui.grid(size::STAT_TILE).w_fill().gap(space::MEDIUM).children(|ui| {
        for (key, value) in map {
            let Some(text) = scalar(value) else { continue };
            ui.key(key, |ui| {
                let tile = ui.column().w_fill().p(space::MEDIUM).gap(space::TIGHT);
                tile.bordered().rounded_md().children(|ui| {
                    ui.text(words(key)).muted().text_sm();
                    ui.text(&text).font_semibold().truncate().w_fill().tooltip(&text);
                });
            });
        }
    });
}

/// The newest plays, with their time to the minute.
pub fn play_history(ui: &mut Ui<'_>, value: &Value) {
    ui.heading("Newest first");
    let plays = value.as_array().map_or(&[][..], Vec::as_slice);
    if plays.is_empty() {
        ui.text("Nothing here yet.").muted();
        return;
    }
    let text = |play: &Value, key: &str| play[key].as_str().unwrap_or_default().to_owned();
    let when = |play: &Value| text(play, "played_at").chars().take(16).collect::<String>().replace('T', " ");
    let cells: Vec<_> = plays
        .iter()
        .map(|play| vec![when(play), text(play, "title"), text(play, "artist"), text(play, "player")])
        .collect();
    let columns = [
        TableColumn::new("When").w(size::COLUMN_TIME),
        TableColumn::new("Title").w_fill(),
        TableColumn::new("Artist").w_fill(),
        TableColumn::new("Player").w(size::COLUMN_NAME),
    ];
    plain_table(ui, &columns, &cells);
}

/// A list of objects as a table, with their keys as columns.
pub fn ranking(ui: &mut Ui<'_>, title: &str, value: &Value) {
    ui.heading(title);
    let items = value.as_array().map_or(&[][..], Vec::as_slice);
    let Some(first) = items.first().and_then(Value::as_object) else {
        ui.text("Nothing here yet.").muted();
        return;
    };
    let keys: Vec<_> =
        first.iter().filter(|(_, v)| !v.is_array() && !v.is_object()).map(|(k, _)| k).collect();
    let titles: Vec<_> = keys.iter().map(|key| words(key)).collect();
    let columns: Vec<_> = keys
        .iter()
        .zip(&titles)
        .map(|(key, title)| match first[*key].is_number() {
            true => TableColumn::new(title).w(size::COLUMN_NUMBER).align(Align::End),
            false => TableColumn::new(title).w_fill(),
        })
        .collect();
    let cell = |item: &Value, key: &String| match scalar(&item[key]) {
        Some(text) if !text.is_empty() => text,
        _ => "—".into(),
    };
    let cells: Vec<Vec<_>> =
        items.iter().map(|item| keys.iter().map(|key| cell(item, key)).collect()).collect();
    ui.key(title, |ui| plain_table(ui, &columns, &cells));
}
