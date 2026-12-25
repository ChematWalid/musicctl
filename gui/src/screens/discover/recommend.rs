//! Songs that musicctl suggests, and what they are based on.

use std::collections::BTreeSet;

use cpui::{IconName, Ui};

use super::found_table::{add_button, songs_table};
use super::on_suggestion;
use crate::args;
use crate::components::empty::empty;
use crate::components::loaded::loaded;
use crate::components::own_keys::keep_keys;
use crate::components::playlist_field::playlist_sources;
use crate::components::suggestion_row::SuggestionEvent;
use crate::state::asked::Wish;
use crate::state::client::Playback;
use crate::state::shared::Shared;
use crate::state::suggestions::{FIND, Suggestion, Suggestions};
use crate::theme::{grown, size, space};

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
    /// The songs of the last frame: the selection is about their rows.
    shown: Vec<String>,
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
        self.follow_songs(songs);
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

    /// Keeps the selection on its songs when others come or go, here or elsewhere.
    fn follow_songs(&mut self, songs: &[Suggestion]) {
        if songs.iter().map(|song| &song.url).eq(&self.shown) {
            return;
        }
        let shown: Vec<_> = songs.iter().map(|song| song.url.clone()).collect();
        let row = |row: &usize| shown.iter().position(|url| Some(url) == self.shown.get(*row));
        self.selection = self.selection.iter().filter_map(row).collect();
        self.shown = shown;
    }

    /// Does what was asked of the song at `i`. When it goes, nothing stays selected.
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
