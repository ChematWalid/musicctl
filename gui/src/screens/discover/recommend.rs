//! Songs the user does not have yet, and their download.

use std::collections::BTreeSet;

use cpui::{Font, IconName, TableColumn, Ui};

use crate::args;
use crate::components::bare_table::bare;
use crate::components::cover::cover;
use crate::components::cut_text::cut_text;
use crate::components::empty::empty;
use crate::components::loaded::loaded;
use crate::components::playlist_menu::{Target, target_items};
use crate::components::song_names::song_names;
use crate::state::covers::{Art, Covers};
use crate::state::loaded::Loaded;
use crate::state::recommendations::{Recommendations, Song};
use crate::state::shared::Shared;
use crate::text::count_tracks;
use crate::theme::{size, space};

#[derive(Default)]
pub struct Recommend {
    by: Seed,
    playlists: Vec<String>,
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
    /// What to do before "Find" works.
    missing: &'static str,
}

const SEEDS: [SeedKind; 6] = [
    SeedKind { seed: Seed::History, name: "What I play most", hint: "", missing: "" },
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
    pub fn show(&mut self, ui: &mut Ui<'_>, shared: &mut Shared, slot: &mut Loaded<Recommendations>) {
        self.question(ui, shared, slot);
        loaded(ui, slot, |_, _| {});
        let Some(found) = &slot.value else {
            if !slot.loading && slot.error.is_none() {
                let about = "Choose what they are based on, then “Find”. Nothing is downloaded yet.";
                empty(ui, IconName::Sparkle, "No recommendations yet", about);
            }
            return;
        };
        let songs = &found.recommendations;
        let target = add_button(ui, shared, songs.len(), self.selection.len());
        songs_table(ui, &mut shared.covers, songs, &mut self.selection);
        match target {
            Some(Target::Existing(name)) => shared.download_recommended(ui, &self.chosen(songs), &name),
            Some(Target::New) => {
                let chosen = self.chosen(songs);
                shared.prompt(
                    ui,
                    "New playlist",
                    "Name",
                    "Recommendations",
                    "Create",
                    move |model, ui, name| {
                        model.shared.download_recommended(ui, &chosen, &name);
                    },
                );
            }
            None => {}
        }
    }

    /// What to look for, and "Find".
    fn question(&mut self, ui: &mut Ui<'_>, shared: &mut Shared, slot: &mut Loaded<Recommendations>) {
        ui.flow().w_fill().gap(space::MEDIUM).items_center().children(|ui| {
            ui.text("Based on");
            let seeds = SEEDS.map(|kind| (kind.seed, kind.name));
            ui.select(&mut self.by, &seeds).aria_label("Based on").w(size::INPUT_KIND);
            let kind = SEEDS.iter().find(|kind| kind.seed == self.by).expect("each is in the table");
            let mut find = self.details(ui, shared, kind.hint);
            ui.text("Songs");
            ui.number_input(&mut self.size.0, 1..=200).aria_label("Number of songs").w(size::INPUT_COUNT);
            ui.checkbox(&mut self.include_known, "Also songs I have");
            let seed = self.seed();
            let ready = seed.is_some() && !slot.loading;
            find |= ui.button("Find").icon(IconName::Search).primary().disabled(!ready).clicked();
            let Some(seed) = seed else {
                ui.text(kind.missing).muted();
                return;
            };
            if find && ready {
                self.find(ui, shared, slot, seed);
            }
        });
    }

    /// The field for what is chosen or typed. Returns whether Enter was pressed in it.
    fn details(&mut self, ui: &mut Ui<'_>, shared: &Shared, hint: &str) -> bool {
        if self.by == Seed::Playlist {
            let names = shared.playlist_options();
            let choice = ui.multi_combobox(&mut self.playlists, &names).placeholder("Choose playlists");
            choice.aria_label("Playlists").w(size::INPUT_SEED);
        }
        if hint.is_empty() {
            return false;
        }
        let input = ui.text_input(&mut self.text).placeholder(hint).aria_label(hint);
        input.w(size::INPUT_SEED).submitted()
    }

    fn find(
        &mut self,
        ui: &Ui<'_>,
        shared: &mut Shared,
        slot: &mut Loaded<Recommendations>,
        seed: Vec<String>,
    ) {
        let mut args = args!["recommend", format!("--size={}", self.size.0)];
        args.extend(self.include_known.then(|| "--include-known".into()));
        args.extend(seed);
        self.selection.clear();
        shared.read_job(ui, "Find recommendations", slot, |model| &mut model.recommendations, args);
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

    /// The selected ones of `songs` (none: all).
    fn chosen(&self, songs: &[Song]) -> Vec<Song> {
        let is_chosen = |i: &usize| self.selection.is_empty() || self.selection.contains(i);
        (0..songs.len()).filter(is_chosen).map(|i| songs[i].clone()).collect()
    }
}

/// The button that adds the `selected` ones of `count` songs (none: all) to a playlist.
fn add_button(ui: &mut Ui<'_>, shared: &Shared, count: usize, selected: usize) -> Option<Target> {
    let mut target = None;
    ui.flow().w_fill().gap(space::SMALL).items_center().children(|ui| {
        let what = if selected == 0 { "Add all to…" } else { "Add selected to…" };
        let add = ui.button(what).icon(IconName::Plus).primary().disabled(count == 0).response();
        ui.dropdown_menu(&add).children(|ui| {
            target = target_items(ui, shared.known_playlists());
        });
        let text = match selected {
            0 => count_tracks(count),
            n => format!("{n} of {count} selected"),
        };
        ui.text(text).muted();
    });
    target
}

fn songs_table(ui: &mut Ui<'_>, covers: &mut Covers, songs: &[Song], selection: &mut BTreeSet<usize>) {
    let columns = [TableColumn::new("Title").w_fill(), TableColumn::new("Because of").w_fill()];
    bare(ui, |ui| {
        let table = ui.table(&columns, songs.len()).row_height(size::TRACK_ROW);
        table.selection(selection).h_fill().show(|row, i| {
            let song = &songs[i];
            // Only songs in the library have a cover here.
            let label = format!("{} - {}", song.artist, song.title);
            row.cell(|ui| {
                let art = covers.song(ui, &label, size::COVER_ROW);
                song_names(ui, &art, &label, &song.title, &song.artist);
            });
            row.cell(|ui| {
                if !song.seed.is_empty() {
                    let art = covers.song(ui, &song.seed, size::COVER_SMALL);
                    because_of(ui, &art, &song.seed);
                }
            });
        });
    });
}

/// The song that a recommendation comes from.
fn because_of(ui: &mut Ui<'_>, art: &Art, song: &str) {
    ui.row().w_fill().gap(space::SMALL).items_center().children(|ui| {
        cover(ui, art, song, size::COVER_SMALL);
        let font = Font::ui(ui.theme().font_size);
        ui.column().w_fill().items_start().children(|ui| cut_text(ui, song, font, |text| text.muted()));
    });
}
