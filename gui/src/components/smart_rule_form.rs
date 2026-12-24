//! The settings of a rule that fills a playlist, and the tracks it finds.

use cpui::{Sizing, Ui};

use super::dialogs::dialog_buttons;
use super::loaded::loaded;
use super::menus::known::Known;
use super::playlist_field::playlist_sources;
use super::song_line::SongLine;
use super::stats::StatsEvent;
use crate::state::covers::Art;
use crate::state::loaded::Loaded;
use crate::state::smart::{DELETE, Doomed, ORDERS, Preview, Rule};
use crate::text::{capital, count_tracks};
use crate::theme::{grown, size, space, track_row};

/// What the fields offer; where it is a pair, as value and text.
#[derive(Default)]
pub struct Choices {
    pub playlists: Vec<String>,
    pub genres: Vec<(String, String)>,
    pub artists: Vec<(String, String)>,
    /// Where plays can be counted.
    pub histories: Vec<(String, String)>,
}

/// Changes `rule`. `taken` says why its name cannot be used; `None` for a rule that has its name.
pub fn smart_rule_form(ui: &mut Ui<'_>, rule: &mut Rule, taken: Option<&str>, choices: &Choices) {
    if let Some(taken) = taken {
        ui.field("Name").required().when(!taken.is_empty(), |f| f.error(taken)).children(|ui| {
            let input = ui.text_input(&mut rule.name).placeholder("Name of the playlist").w_fill();
            input.aria_label("Name").autofocus();
        });
    }
    names(ui, "Genre", "Any genre", &mut rule.genre, &choices.genres);
    names(ui, "Artist", "Anybody", &mut rule.artist, &choices.artists);
    plays(ui, rule);
    number(ui, "Added within, in days", "0: any time", &mut rule.added_within_days, DAYS);
    order(ui, rule);
    let more = Rule {
        name: rule.name.clone(),
        tracks: rule.tracks,
        genre: rule.genre.clone(),
        artist: rule.artist.clone(),
        played_min: rule.played_min,
        played_max: rule.played_max,
        played_within_days: rule.played_within_days,
        never_played: rule.never_played,
        added_within_days: rule.added_within_days,
        sort: rule.sort.clone(),
        reverse: rule.reverse,
        limit: rule.limit,
        ..Rule::default()
    };
    ui.collapsible("More conditions").default_open(*rule != more).children(|ui| {
        ui.column().w_fill().gap(space::MEDIUM).children(|ui| more_conditions(ui, rule, choices));
    });
}

/// The server takes no more (`MAX_DAYS` in `musicctl/smart/rules.py`).
const DAYS: u32 = 700_000;

fn more_conditions(ui: &mut Ui<'_>, rule: &mut Rule, choices: &Choices) {
    for (label, none, chosen) in [
        ("Only from these playlists", "The whole library", &mut rule.source),
        ("Also in all of these", "No condition", &mut rule.in_playlist),
        ("But in none of these", "No condition", &mut rule.not_in_playlist),
    ] {
        ui.field(label).children(|ui| {
            playlist_sources(ui, label, none, chosen, &choices.playlists, Sizing::FILL);
        });
    }
    ui.row().w_fill().gap(space::MEDIUM).children(|ui| {
        number(ui, "From year", "0: any", &mut rule.year_min, 9_999);
        number(ui, "To year", "0: any", &mut rule.year_max, 9_999);
    });
    ui.row().w_fill().gap(space::MEDIUM).children(|ui| {
        number(ui, "Shortest, in seconds", "0: any", &mut rule.duration_min, 86_400);
        number(ui, "Longest, in seconds", "0: any", &mut rule.duration_max, 86_400);
    });
    let about = "A regular expression, e.g. live|remix";
    ui.field("Title").description(about).children(|ui| {
        ui.text_input(&mut rule.title).aria_label("Title").w_fill();
    });
    let about = "As in queries, e.g. synced:no AND (plays>3 OR added<30)";
    ui.field("Filter").description(about).children(|ui| {
        ui.text_input(&mut rule.filter).mono().aria_label("Filter").w_fill();
    });
    let mut histories = vec![(String::new(), "As in Settings".to_owned())];
    histories.extend_from_slice(&choices.histories);
    ui.field("Where plays are counted").children(|ui| {
        let width = grown(&ui.theme(), size::INPUT_CHOICE);
        ui.select(&mut rule.history, &histories).aria_label("Where plays are counted").w(width);
    });
}

/// Plays are counted from 1 here: 0 stands for no limit, like in the other fields.
fn plays(ui: &mut Ui<'_>, rule: &mut Rule) {
    ui.checkbox(&mut rule.never_played, "Only songs that were not played");
    if !rule.never_played {
        ui.row().w_fill().gap(space::MEDIUM).items_start().children(|ui| {
            number(ui, "Played at least", "times; 0: any", &mut rule.played_min, 1_000_000);
            let mut most = u32::try_from(rule.played_max).map_or(0, |most| most + 1);
            number(ui, "Played fewer than", "times; 0: any", &mut most, 1_000_000);
            rule.played_max = i32::try_from(most).map_or(-1, |most| most - 1);
        });
    }
    number(ui, "Plays within, in days", "0: all plays", &mut rule.played_within_days, DAYS);
}

fn order(ui: &mut Ui<'_>, rule: &mut Rule) {
    ui.row().w_fill().gap(space::MEDIUM).items_start().children(|ui| {
        ui.field("Order").children(|ui| {
            let reverse = rule.reverse;
            let orders = ORDERS.map(|(key, usual, reversed)| {
                (key.to_owned(), capital(if reverse { reversed } else { usual }))
            });
            ui.column().w_fill().gap(space::SMALL).children(|ui| {
                ui.select(&mut rule.sort, &orders).aria_label("Order").w_fill();
                ui.checkbox(&mut rule.reverse, "Reversed");
            });
        });
        number(ui, "At most", "songs; 0: all", &mut rule.limit, 100_000);
    });
}

fn number(ui: &mut Ui<'_>, label: &str, about: &str, value: &mut u32, most: u32) {
    ui.field(label).description(about).children(|ui| {
        ui.number_input(value, 0..=most).w_fill();
    });
}

/// Several of `known`, or others that are typed.
///
/// A value without an option would not be shown, so it gets one.
fn names(ui: &mut Ui<'_>, label: &str, none: &str, values: &mut Vec<String>, known: &[(String, String)]) {
    let others = values.iter().filter(|value| known.iter().all(|(it, _)| it != *value));
    let others: Vec<_> = others.map(|value| (value.clone(), value.clone())).collect();
    let options = [known, &others].concat();
    let mut typed = None;
    ui.field(label).children(|ui| {
        let choice = ui.multi_combobox(values, &options).placeholder(none).aria_label(label).w_fill();
        choice.creatable(&mut typed);
    });
    values.extend(typed);
}

/// The tracks that the rule finds now. `find` tells the cover and the file of a song on screen, `Artist - Title`.
pub fn rule_preview(
    ui: &mut Ui<'_>,
    preview: &Loaded<Preview>,
    known: Known<'_>,
    mut find: impl FnMut(&Ui<'_>, &str) -> (Art, Option<String>),
) -> Option<StatsEvent> {
    let mut event = None;
    ui.row().gap(space::SMALL).items_center().children(|ui| {
        ui.heading("Found now");
        if preview.loading && preview.value.is_some() {
            ui.spinner();
        }
    });
    loaded(ui, preview, |ui, found| {
        let labels = found.values().next().map_or(&[][..], Vec::as_slice);
        ui.text(count_tracks(labels.len())).muted();
        let height = track_row(&ui.theme());
        ui.list(labels.len()).row_height(height).fill().show(|ui, i| {
            let label = &labels[i];
            let (artist, title) = label.split_once(" - ").unwrap_or(("", label));
            let (art, file) = find(ui, label);
            let line = SongLine { art: &art, title, artist, file: file.as_deref() };
            event = line.show(ui, known, |_| {}).or(event.take());
        });
    });
    event
}

/// Asks whether to delete a rule, and with it its playlist if there is one.
pub fn delete_form(ui: &mut Ui<'_>, doomed: &mut Doomed) -> bool {
    let Doomed { name, built, with_playlist } = doomed;
    let mut confirmed = false;
    ui.dialog(DELETE).title(format_args!("Delete the rule of {name}?")).children(|ui| {
        if *built {
            let about = "Without its rule, the playlist stays as it is and you can change it by hand.";
            ui.text(about).muted().w_fill();
            ui.checkbox(with_playlist, "Also delete the playlist");
        } else {
            ui.text("It has not filled a playlist yet.").muted().w_fill();
        }
        confirmed = dialog_buttons(ui, DELETE, "Delete", true);
    });
    confirmed
}
