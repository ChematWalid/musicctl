//! Songs that musicctl suggests, and what they are based on.

use std::collections::BTreeSet;

use cpui::{IconName, Ui};

use super::on_suggestion;
use crate::args;
use crate::components::bare_table::bare;
use crate::components::empty::empty;
use crate::components::loaded::loaded;
use crate::components::menus::known::Known;
use crate::components::menus::menu_button;
use crate::components::menus::rows::{hold_cursor, row_menu_on};
use crate::components::menus::targets::target_menu;
use crate::components::menus::thing::suggestion_menu;
use crate::components::own_keys::keep_keys;
use crate::components::playlist_field::playlist_sources;
use crate::components::suggestion_row::{SuggestionArt, SuggestionEvent, suggestion_columns, suggestion_row};
use crate::state::asked::Wish;
use crate::state::client::Playback;
use crate::state::covers::Covers;
use crate::state::playlists::Target;
use crate::state::shared::Shared;
use crate::state::suggestions::{FIND, Suggestion, Suggestions};
use crate::text::count_tracks;
use crate::theme::{grown, size, space, track_row};

#[derive(Default)]
pub struct Recommend {
    /// Another button of this view stands out: "Find more" does not.
    pub quiet: bool,
    by: Seed,
    pub(super) playlists: Vec<String>,
    text: String,
    size: Size,
    include_known: bool,
    selection: BTreeSet<usize>,
}

/// What recommendations start from.
#[derive(Clone, Copy, Default, PartialEq, Hash)]
enum Seed {
    /// First, as it needs nothing more.
    #[default]
    History,
    Playlist,
    /// What is typed, under this option of `recommend`.
    Typed(&'static str),
}

/// A choice of "Based on".
struct SeedKind {
    seed: Seed,
    name: &'static str,
    /// What to type; empty where nothing is typed.
    hint: &'static str,
    /// What to do before "Find more" works.
    missing: &'static str,
}

const SEEDS: [SeedKind; 6] = [
    SeedKind { seed: Seed::History, name: "What I play and like", hint: "", missing: "" },
    SeedKind { seed: Seed::Playlist, name: "Playlists", hint: "", missing: "Choose a playlist first." },
    SeedKind {
        seed: Seed::Typed("artist"),
        name: "An artist",
        hint: "Name of the artist",
        missing: "Type the name of an artist first.",
    },
    SeedKind {
        seed: Seed::Typed("genre"),
        name: "A genre",
        hint: "Genre, e.g. jazz",
        missing: "Type a genre first.",
    },
    SeedKind {
        seed: Seed::Typed("tag"),
        name: "A mood or theme",
        hint: "Mood, e.g. late night",
        missing: "Type a mood or theme first.",
    },
    SeedKind {
        seed: Seed::Typed("seed"),
        name: "A song",
        hint: "Artist - Title",
        missing: "Type a song first.",
    },
];

struct Size(u32);

impl Default for Size {
    fn default() -> Self {
        Size(15)
    }
}

impl Recommend {
    /// `now` is what the player does. There may be fewer songs than in the last frame.
    pub fn show(
        &mut self,
        ui: &mut Ui<'_>,
        shared: &mut Shared,
        suggestions: &mut Suggestions,
        now: &Playback,
    ) {
        suggestions.read(ui, shared);
        self.question(ui, shared, suggestions);
        loaded(ui, &suggestions.found, |_, _| {});
        if suggestions.songs().is_empty() {
            if !suggestions.found.loading && suggestions.found.error.is_none() {
                let about =
                    "Choose what they are based on, then “Find more”. You can listen before you download.";
                ui.scroll().fill().children(|ui| {
                    empty(ui, IconName::Sparkle, "No recommendations yet", about);
                });
            }
            return;
        }
        let songs = suggestions.songs();
        self.selection.retain(|&i| i < songs.len());
        if let Some(target) = add_button(ui, shared, songs.len(), self.selection.len()) {
            let chosen = |i: &usize| self.selection.is_empty() || self.selection.contains(i);
            let urls = (0..songs.len()).filter(chosen).map(|i| songs[i].url.clone()).collect();
            suggestions.add_to(ui, shared, urls, target);
        }
        if let Some((i, event)) = songs_table(ui, shared, suggestions, now, &mut self.selection) {
            self.carry_out(ui, shared, suggestions, i, event);
        }
    }

    /// Begins with what `wish` names, unless the last search is still running.
    pub fn look_for(&mut self, ui: &Ui<'_>, shared: &mut Shared, suggestions: &mut Suggestions, wish: Wish) {
        match wish {
            Wish::New => self.by = Seed::History,
            Wish::Song(song) | Wish::Like(song) => (self.by, self.text) = (Seed::Typed("seed"), song),
            Wish::SongFor(playlist) | Wish::For(playlist) => {
                (self.by, self.playlists) = (Seed::Playlist, vec![playlist]);
            }
        }
        if !shared.jobs.runs(FIND) {
            self.find(ui, shared, suggestions);
        }
    }

    /// Does what was asked of the song at `i`.
    ///
    /// When a row goes, those below it move up, so nothing stays selected.
    fn carry_out(
        &mut self,
        ui: &mut Ui<'_>,
        shared: &mut Shared,
        suggestions: &mut Suggestions,
        i: usize,
        event: SuggestionEvent,
    ) {
        if matches!(event, SuggestionEvent::Dismiss) {
            self.selection.clear();
        }
        let song = suggestions.songs()[i].clone();
        on_suggestion(ui, shared, suggestions, song, event);
    }

    /// What to look for, and "Find more".
    fn question(&mut self, ui: &mut Ui<'_>, shared: &mut Shared, suggestions: &mut Suggestions) {
        ui.flow().w_fill().gap(space::MEDIUM).items_center().children(|ui| {
            ui.text("Based on");
            let width = grown(&ui.theme(), size::INPUT_KIND);
            let by = SEEDS.map(|kind| (kind.seed, kind.name));
            keep_keys(&ui.select(&mut self.by, &by).aria_label("Based on").w(width).response());
            let kind = SEEDS.iter().find(|kind| kind.seed == self.by).expect("each is in the table");
            let mut find = self.details(ui, shared, kind.hint);
            ui.text("Songs");
            let width = grown(&ui.theme(), size::INPUT_COUNT);
            let count = ui.number_input(&mut self.size.0, 1..=200).aria_label("Number of songs");
            keep_keys(&count.w(width).response());
            keep_keys(&ui.checkbox(&mut self.include_known, "Also songs I have").response());
            let (ready, free) = (self.seed().is_some(), !shared.jobs.runs(FIND));
            let button = ui.button("Find more").icon(IconName::Search).disabled(!ready || !free);
            find |= if self.quiet { button.outline() } else { button.primary() }.clicked();
            if !ready {
                ui.text(kind.missing).muted();
            } else if find && free {
                self.find(ui, shared, suggestions);
            }
        });
    }

    /// The field for what is chosen or typed. Returns whether Enter was pressed in it.
    fn details(&mut self, ui: &mut Ui<'_>, shared: &Shared, hint: &str) -> bool {
        let width = grown(&ui.theme(), size::INPUT_SEED);
        if self.by == Seed::Playlist {
            let (none, names) = ("Choose playlists", shared.playlist_names());
            keep_keys(&playlist_sources(ui, "Playlists", none, &mut self.playlists, &names, width));
        }
        if hint.is_empty() {
            return false;
        }
        let input = ui.text_input(&mut self.text).placeholder(hint).aria_label(hint);
        let input = input.w(width).response();
        keep_keys(&input);
        input.submitted()
    }

    fn find(&mut self, ui: &Ui<'_>, shared: &mut Shared, suggestions: &mut Suggestions) {
        let Some(seed) = self.seed() else { return };
        let mut options = args![format!("--size={}", self.size.0)];
        options.extend(self.include_known.then(|| "--include-known".into()));
        options.extend(seed);
        self.selection.clear();
        suggestions.find(ui, shared, options);
    }

    /// The options for what was chosen; `None` when something is missing.
    fn seed(&self) -> Option<Vec<String>> {
        let text = self.text.trim();
        match self.by {
            Seed::History => Some(args!["--from-history"]),
            Seed::Playlist => {
                (!self.playlists.is_empty()).then(|| [args!["--from"], self.playlists.clone()].concat())
            }
            Seed::Typed(option) => (!text.is_empty()).then(|| args![format!("--{option}={text}")]),
        }
    }
}

/// The button that adds the `selected` ones of `count` songs (none: all) to a playlist.
fn add_button(ui: &mut Ui<'_>, shared: &Shared, count: usize, selected: usize) -> Option<Target> {
    let mut target = None;
    ui.flow().w_fill().gap(space::SMALL).items_center().children(|ui| {
        let what = if selected == 0 { "Add all to…" } else { "Add selected to…" };
        let add = ui.button(what).icon(IconName::Plus).outline().disabled(count == 0).response();
        target = menu_button(ui, &add, || target_menu(shared.known_playlists())).event;
        let text = match selected {
            0 => count_tracks(count),
            n => format!("{n} of {count} selected"),
        };
        ui.text(text).muted();
    });
    target
}

/// Returns what was asked, and of which song.
///
/// Songs are taken one at a time: what the menu says depends on the song.
fn songs_table(
    ui: &mut Ui<'_>,
    shared: &mut Shared,
    suggestions: &Suggestions,
    now: &Playback,
    selection: &mut BTreeSet<usize>,
) -> Option<(usize, SuggestionEvent)> {
    let songs = suggestions.songs();
    let columns = suggestion_columns(&ui.theme());
    let (mut asked, before, height) = (None, selection.clone(), track_row(&ui.theme()));
    let table = bare(ui, |ui| {
        let table = ui.table(&columns, songs.len()).row_height(height);
        table.selection(selection).h_fill().show(|row, i| {
            let song = &songs[i];
            let progress = suggestions.progress(song, shared, now);
            let Shared { covers, playlists, likes, lyrics, .. } = &mut *shared;
            let known = Known { playlists: playlists.value.as_deref().unwrap_or_default(), likes, lyrics };
            let art = |ui: &Ui<'_>| pictures(ui, covers, song);
            if let Some(event) = suggestion_row(row, song, &progress, art, known) {
                asked = Some((i, event));
            }
        })
    });
    let area = table.response();
    let one = |rows: &BTreeSet<usize>| rows.first().copied().filter(|_| rows.len() == 1);
    let mut cursor = one(selection);
    if hold_cursor(ui, &area, songs.len(), (&mut cursor, one(&before))) {
        *selection = before;
    } else if cursor != one(selection) {
        *selection = cursor.into_iter().collect();
    }
    let known = cursor.map(|row| &songs[row].artist).filter(|artist| shared.covers.has_artist(artist));
    let menu = |row: usize| {
        let progress = suggestions.progress(&songs[row], shared, now);
        suggestion_menu(&progress, shared.known_playlists(), known.map(String::as_str))
    };
    row_menu_on(ui, &area, cursor, menu).and_then(|event| Some((cursor?, event))).or(asked)
}

fn pictures(ui: &Ui<'_>, covers: &mut Covers, song: &Suggestion) -> SuggestionArt {
    SuggestionArt {
        song: match &song.cover {
            Some(path) => covers.at(ui, path, size::COVER_ROW),
            None => covers.song(ui, &song.label(), size::COVER_ROW),
        },
        seed: covers.song(ui, &song.seed, size::COVER_SMALL),
        seed_file: covers.file_of(&song.seed),
        known_artist: covers.has_artist(&song.artist),
    }
}
