//! Pipelines typed by hand, with their result or the error as the server words it.

mod examples;

use std::collections::BTreeSet;

use cpui::{IconName, Key, Ui};

use self::examples::{EXAMPLES, examples};
use crate::components::empty::empty;
use crate::components::facts::facts;
use crate::components::header::header;
use crate::components::loaded::loaded;
use crate::components::menus::menu_on;
use crate::components::menus::song::SongMenu;
use crate::components::own_keys::take_keys;
use crate::components::query_reference::query_reference;
use crate::components::track_table::{TrackTable, TrackTableEvents};
use crate::nav::Command;
use crate::state::covers::Art;
use crate::state::dragging::{Draggable, Dragged};
use crate::state::library::{Source, Track};
use crate::state::picked::Picked;
use crate::state::player::Player;
use crate::state::query::{self, Answer};
use crate::state::selection::Selection;
use crate::state::shared::Shared;
use crate::text::count_tracks;
use crate::theme::{size, space};

#[derive(Default)]
pub struct Query {
    text: String,
    /// What was in the text box before an example took its place.
    typed: Option<String>,
    selection: Selection,
    /// Whether the menu of the songs was open in the last pass.
    menu: bool,
    is_answered: bool,
}

/// What was done, and what plain commands returned.
fn show_actions(ui: &mut Ui<'_>, answer: &Answer) {
    for (i, action) in answer.actions.iter().enumerate() {
        ui.key(i, |ui| drop(ui.text(action).w_fill().selectable()));
    }
    if answer.commands.is_empty() {
        return;
    }
    let height = if answer.tracks.is_some() { size::RESULT_MAX } else { f32::MAX };
    ui.scroll().w_fill().max_h(height).children(|ui| {
        for (i, data) in answer.commands.iter().enumerate() {
            ui.key(i, |ui| facts(ui, data));
        }
    });
}

/// The files of `tracks`. Songs that are not in the library can be saved, which downloads them, but
/// not played.
fn files<'a>(tracks: impl IntoIterator<Item = &'a Track>) -> Vec<String> {
    tracks.into_iter().filter(|track| has_file(track)).map(|track| track.file.clone()).collect()
}

fn has_file(track: &Track) -> bool {
    !track.file.is_empty()
}

/// Those of `tracks` that the library has; `None` if it has none of them.
fn pick<'a>(tracks: impl Iterator<Item = &'a Track>) -> Option<Picked> {
    Picked::of(&Source::Library, String::new(), tracks.filter(|track| track.is_there()))
}

/// The songs that a query found.
struct Found<'a>(&'a [Track]);

impl Draggable for Found<'_> {
    fn carries(&self, rows: &BTreeSet<usize>) -> Option<Dragged> {
        pick(rows.iter().filter_map(|&row| self.0.get(row))).map(Dragged::new)
    }
}

impl Query {
    /// Whether something is typed that did not run.
    pub fn is_typed(&self, asked: &str) -> bool {
        let text = self.text.trim();
        !text.is_empty() && text != asked.trim()
    }

    pub fn show(&mut self, ui: &mut Ui<'_>, shared: &mut Shared, query: &mut query::Query, player: &Player) {
        self.is_answered = query.result.value.is_some();
        header(
            ui,
            shared.here.back.as_deref(),
            "Query",
            "Ask your library questions and change many songs at once.",
        );
        if self.editor(ui, query.result.loading) {
            self.run(ui, shared, query);
        }
        loaded(ui, &query.result, |_, _| {});
        query.read_help(ui, shared);
        if let Some(answer) = &query.result.value {
            show_actions(ui, answer);
            if let Some(tracks) = &answer.tracks {
                self.buttons(ui, shared, &query.asked, tracks);
                if tracks.is_empty() {
                    let hint = "Change it above, or begin with an example.";
                    empty(ui, IconName::Search, "Nothing matches this query", hint);
                } else {
                    self.table(ui, shared, player, &query.asked, tracks);
                }
            }
        } else if !query.result.loading {
            let ((), area) = ui.scroll().fill().gap(space::LARGE).children_with_response(|ui| {
                if let Some(example) = examples(ui) {
                    self.write(example.text);
                    if example.harmless {
                        self.run(ui, shared, query);
                    }
                }
                ui.text("Write steps with “|” between them, and whole queries with “;”.").muted().w_fill();
                loaded(ui, &query.help, query_reference);
            });
            if query.help.value.is_some() {
                shared.here.scrolled.keep(ui, &area);
            }
        }
    }

    fn run(&mut self, ui: &Ui<'_>, shared: &mut Shared, query: &mut query::Query) {
        self.selection = Selection::default();
        query.run(ui, shared, &self.text);
    }

    /// The text box and what is below it. Returns whether to run the query.
    ///
    /// The key to run it is taken before the text box, which would take Enter for a new line.
    fn editor(&mut self, ui: &mut Ui<'_>, busy: bool) -> bool {
        let mut run = ui.input().command && ui.take_key(Key::Enter);
        ui.textarea(&mut self.text)
            .multiline(3)
            .max_rows(8)
            .mono()
            .placeholder(EXAMPLES[0].text)
            .aria_label("Query")
            .w_fill();
        ui.flow().w_fill().gap(space::SMALL).children(|ui| {
            let ready = !self.text.trim().is_empty() && !busy;
            let button = ui.button("Run").icon(IconName::Play).primary().tooltip("Ctrl+Enter");
            run |= button.disabled(!ready).clicked();
            run &= ready;
            let examples = ui.button("Examples").outline().response();
            ui.dropdown_menu(&examples).children(|ui| {
                take_keys();
                for example in &EXAMPLES {
                    if ui.menu_item(example.text).clicked() {
                        self.write(example.text);
                    }
                }
            });
            if self.typed.is_some() && ui.button("Back to what I typed").ghost().clicked() {
                self.text = self.typed.take().unwrap_or_default();
            }
            if self.is_answered && ui.button("All words").outline().clicked() {
                ui.trigger(Command::QueryWords);
            }
            ui.text("Steps that change a playlist can be undone from its “More” menu.").muted().text_sm();
        });
        run
    }

    /// Puts an example into the text box; what was typed there can be had back.
    fn write(&mut self, example: &str) {
        let before = std::mem::replace(&mut self.text, example.into());
        if !before.trim().is_empty() && EXAMPLES.iter().all(|it| it.text != before) {
            self.typed = Some(before);
        }
    }

    /// The selected ones of `tracks`.
    fn chosen<'a>(&self, tracks: &'a [Track]) -> Vec<&'a Track> {
        self.selection.iter().filter_map(|&row| tracks.get(row)).collect()
    }

    /// What can be done with the `tracks` that were found.
    fn buttons(&self, ui: &mut Ui<'_>, shared: &mut Shared, asked: &str, tracks: &[Track]) {
        let chosen = self.chosen(tracks);
        let some = !chosen.is_empty();
        let from = if let [track] = chosen[..] { Some(track.file.clone()) } else { None };
        ui.flow().w_fill().gap(space::SMALL).items_center().children(|ui| {
            let can_play =
                if some { chosen.iter().any(|track| has_file(track)) } else { tracks.iter().any(has_file) };
            let (play, save) = match (some, &from) {
                (_, Some(_)) => ("Play from here", "Save selected as playlist…"),
                (true, None) => ("Play selected", "Save selected as playlist…"),
                (false, None) => ("Play", "Save as playlist…"),
            };
            if ui.button(play).icon(IconName::Play).outline().disabled(!can_play).clicked() {
                if some && from.is_none() {
                    shared.play_found(ui, None, files(chosen.iter().copied()), None);
                } else {
                    play_all(ui, shared, asked, tracks, from);
                }
            }
            if ui.button(save).icon(IconName::Plus).outline().disabled(tracks.is_empty()).clicked() {
                let selected: Vec<_> = chosen.into_iter().cloned().collect();
                shared.save_found(ui, if some { &selected } else { tracks });
            }
            let count = count_tracks(tracks.len());
            let count = if some { format!("{} of {count} selected", self.selection.len()) } else { count };
            ui.text(count).muted();
        });
    }

    /// Songs found online have no cover here.
    fn table(
        &mut self,
        ui: &mut Ui<'_>,
        shared: &mut Shared,
        player: &Player,
        asked: &str,
        tracks: &[Track],
    ) {
        let table = TrackTable {
            tracks,
            numbered: false,
            lyrics: false,
            likes: None,
            place: None,
            dragged: shared.dragged.as_ref(),
            menu_open: self.menu,
            order: None,
            width: 0.0,
        };
        let covers = &mut shared.covers;
        let events = table.show(ui, &mut self.selection, player.current(), |ui, file| {
            if file.is_empty() { Art::None } else { covers.track(ui, file, size::COVER_ROW) }
        });
        self.songs_menu(ui, shared, &events, tracks);
        if let Some(row) = events.dragged {
            shared.dragged = Found(tracks).lift(row, &self.selection);
        }
        if let Some(source) = events.opened {
            shared.later(ui, |model, ui| model.open(ui, source));
        }
        if let Some(track) = events.activated.and_then(|row| tracks.get(row))
            && !track.file.is_empty()
        {
            play_all(ui, shared, asked, tracks, Some(track.file.clone()));
        }
    }

    /// The menu of the selected ones of `tracks`.
    ///
    /// What follows a song here is for the button above: the list is no place that can be played by name.
    fn songs_menu(&mut self, ui: &mut Ui<'_>, shared: &Shared, events: &TrackTableEvents, tracks: &[Track]) {
        let chosen = self.chosen(tracks);
        if chosen.is_empty() {
            self.menu = false;
            return;
        }
        let liked = chosen.iter().all(|track| shared.likes.has(&track.file));
        let songs = SongMenu::of(&chosen, liked, shared.known_playlists());
        let lyrics = chosen.iter().any(|track| shared.lyrics.wanted(&track.file));
        let songs = SongMenu { in_list: false, lyrics, ..songs };
        let menu = menu_on(ui, events.spot(), || songs.menu());
        if let Some(action) = menu.event
            && let Some(picked) = pick(chosen.iter().copied())
        {
            shared.later(ui, move |model, ui| model.on_songs(ui, &picked, action));
        }
        self.menu = menu.open;
    }
}

/// Plays all that `asked` found, beginning with `from`.
fn play_all(ui: &Ui<'_>, shared: &mut Shared, asked: &str, tracks: &[Track], from: Option<String>) {
    shared.play_found(ui, Some(asked.to_owned()), files(tracks), from);
}
