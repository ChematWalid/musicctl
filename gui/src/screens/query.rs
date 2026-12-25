//! Pipelines typed by hand, with their result or the error as the server words it.

use std::collections::BTreeSet;

use cpui::{IconName, Key, Ui};

use crate::components::facts::facts;
use crate::components::header::header;
use crate::components::loaded::loaded;
use crate::components::menus::menu_on;
use crate::components::menus::song::SongMenu;
use crate::components::option_row::option_row;
use crate::components::query_reference::query_reference;
use crate::components::track_table::{TrackTable, TrackTableEvents};
use crate::nav::Command;
use crate::state::covers::Art;
use crate::state::dragging::Dragged;
use crate::state::library::{Source, Track};
use crate::state::picked::{Named, Picked};
use crate::state::player::Player;
use crate::state::query::{self, Answer};
use crate::state::shared::Shared;
use crate::text::count_tracks;
use crate::theme::{size, space};

struct Example {
    text: &'static str,
    /// What it does.
    about: &'static str,
    /// Whether it only shows something: then one click runs it.
    harmless: bool,
}

const EXAMPLES: [Example; 5] = [
    Example {
        text: "from library sort by plays limit 20",
        about: "The 20 songs you play most",
        harmless: true,
    },
    Example {
        text: "from library where plays:0 sort by added",
        about: "Songs you have never played, the newest first",
        harmless: true,
    },
    Example {
        text: "from library where plays:0 | add \"Never played\"",
        about: "Puts them into a playlist",
        harmless: false,
    },
    Example {
        text: "search love | play --background",
        about: "Plays every song about love",
        harmless: false,
    },
    Example {
        text: "playlist create Mix; from library where year>=2020 limit 20 | add Mix",
        about: "Makes a new playlist",
        harmless: false,
    },
];

#[derive(Default)]
pub struct Query {
    text: String,
    selection: BTreeSet<usize>,
    cursor: Option<usize>,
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
fn files(tracks: &[&Track]) -> Vec<String> {
    tracks.iter().map(|t| t.file.clone()).filter(|file| !file.is_empty()).collect()
}

/// Those of `tracks` that the library has; `None` if it has none of them.
fn pick<'a>(tracks: impl Iterator<Item = &'a Track>) -> Option<Picked> {
    let songs: Vec<_> = tracks.filter(|track| track.is_there()).map(Named::from).collect();
    (!songs.is_empty()).then(|| Picked { songs, ..Picked::all(Source::Library) })
}

impl Query {
    /// Whether something is typed that did not run.
    pub fn is_typed(&self, asked: &str) -> bool {
        let text = self.text.trim();
        !text.is_empty() && text != asked.trim()
    }

    pub fn show(&mut self, ui: &mut Ui<'_>, shared: &mut Shared, query: &mut query::Query, player: &Player) {
        self.is_answered = query.result.value.is_some();
        header(ui, "Query", "Ask your library questions and change many songs at once.");
        if self.editor(ui, query.result.loading) {
            self.run(ui, shared, query);
        }
        loaded(ui, &query.result, |_, _| {});
        query.read_help(ui, shared);
        if let Some(answer) = &query.result.value {
            show_actions(ui, answer);
            if let Some(tracks) = &answer.tracks {
                self.buttons(ui, shared, &query.asked, tracks);
                self.table(ui, shared, player, &query.asked, tracks);
            }
        } else if !query.result.loading {
            ui.scroll().fill().gap(space::LARGE).children(|ui| {
                if self.examples(ui) {
                    self.run(ui, shared, query);
                }
                ui.text("Write steps with “|” between them, and whole queries with “;”.").muted().w_fill();
                loaded(ui, &query.help, query_reference);
            });
        }
    }

    fn run(&mut self, ui: &Ui<'_>, shared: &mut Shared, query: &mut query::Query) {
        self.selection.clear();
        self.cursor = None;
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
                for example in &EXAMPLES {
                    if ui.menu_item(example.text).clicked() {
                        self.text = example.text.into();
                    }
                }
            });
            if self.is_answered && ui.button("All words").outline().clicked() {
                ui.trigger(Command::QueryWords);
            }
            ui.text("Steps that change a playlist can be undone from its “More” menu.").muted().text_sm();
        });
        run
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
            let all: Vec<_> = if some { chosen } else { tracks.iter().collect() };
            let files = files(&all);
            let (play, save) = match (some, &from) {
                (_, Some(_)) => ("Play from here", "Save selected as playlist…"),
                (true, None) => ("Play selected", "Save selected as playlist…"),
                (false, None) => ("Play", "Save as playlist…"),
            };
            if ui.button(play).icon(IconName::Play).outline().disabled(files.is_empty()).clicked() {
                if some && from.is_none() {
                    shared.play_found(ui, None, files, None);
                } else {
                    play_all(ui, shared, asked, tracks, from);
                }
            }
            if ui.button(save).icon(IconName::Plus).outline().disabled(all.is_empty()).clicked() {
                shared.save_found(ui, &all.into_iter().cloned().collect::<Vec<_>>());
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
        if tracks.is_empty() {
            return;
        }
        let table = TrackTable {
            tracks,
            numbered: false,
            lyrics: false,
            likes: None,
            sortable: false,
            menu_open: self.menu,
            order: None,
            width: 0.0,
        };
        let covers = &mut shared.covers;
        let events = table.show(ui, &mut self.selection, &mut self.cursor, player.current(), |ui, file| {
            if file.is_empty() { Art::None } else { covers.track(ui, file, size::COVER_ROW) }
        });
        self.songs_menu(ui, shared, &events, tracks);
        if let Some(rows) = &events.dragged {
            let songs = rows.iter().filter_map(|&row| tracks.get(row));
            shared.dragged = pick(songs).map(Dragged::new);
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

    /// Returns whether one was chosen that runs at once.
    ///
    /// What changes or plays something is only written down, to be read first.
    fn examples(&mut self, ui: &mut Ui<'_>) -> bool {
        let mut run = false;
        ui.column().w_fill().children(|ui| {
            for &Example { text, about, harmless } in &EXAMPLES {
                ui.key(text, |ui| {
                    option_row(ui, about, text, |ui| {
                        let name = if harmless { "Run" } else { "Write it" };
                        let button = ui.button(name).outline().small();
                        if button.aria_label(format_args!("{name}: {about}")).clicked() {
                            self.text = text.into();
                            run = harmless;
                        }
                    });
                });
            }
        });
        run
    }
}

/// Plays all that `asked` found, beginning with `from`.
fn play_all(ui: &Ui<'_>, shared: &mut Shared, asked: &str, tracks: &[Track], from: Option<String>) {
    let everything = files(&tracks.iter().collect::<Vec<_>>());
    shared.play_found(ui, Some(asked.to_owned()), everything, from);
}
