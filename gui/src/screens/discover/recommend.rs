//! Songs the user does not have yet, and their download.

use std::collections::BTreeSet;

use cpui::{Font, IconName, TableColumn, Ui};
use serde::Deserialize;
use serde_json::{Value, json};

use crate::args;
use crate::components::bare_table::bare;
use crate::components::cover::cover;
use crate::components::cut_text::cut_text;
use crate::components::empty::empty;
use crate::components::loaded::loaded;
use crate::components::playlist_menu::{Target, target_items};
use crate::components::song_names::song_names;
use crate::state::loaded::Loaded;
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
    found: Loaded<Recommendations>,
    selection: BTreeSet<usize>,
}

/// What recommendations start from.
#[derive(Clone, Copy, Default, PartialEq, Hash)]
enum Seed {
    /// First, as it needs nothing more.
    #[default]
    History,
    Playlist,
    Artist,
    Genre,
    Tag,
    Song,
}

struct Size(u32);

impl Default for Size {
    fn default() -> Self {
        Size(15)
    }
}

#[derive(Deserialize)]
struct Recommendations {
    recommendations: Vec<Song>,
}

#[derive(Deserialize)]
struct Song {
    artist: String,
    title: String,
    url: String,
    #[serde(default)]
    seed: String,
}

impl Recommend {
    pub fn show(&mut self, ui: &mut Ui<'_>, shared: &mut Shared) {
        ui.flow().w_fill().gap(space::MEDIUM).items_center().children(|ui| {
            ui.text("Based on");
            let seeds = [
                (Seed::History, "What I play most"),
                (Seed::Playlist, "Playlists"),
                (Seed::Artist, "An artist"),
                (Seed::Genre, "A genre"),
                (Seed::Tag, "A mood or theme"),
                (Seed::Song, "A song"),
            ];
            ui.select(&mut self.by, &seeds).aria_label("Based on").w(size::INPUT_KIND);
            let hint = match self.by {
                Seed::Playlist => {
                    let names = shared.playlist_options();
                    ui.multi_combobox(&mut self.playlists, &names)
                        .placeholder("Choose playlists")
                        .aria_label("Playlists")
                        .w(size::INPUT_SEED);
                    ""
                }
                Seed::History => "",
                Seed::Artist => "Name of the artist",
                Seed::Genre => "Genre, e.g. jazz",
                Seed::Tag => "Mood, e.g. late night",
                Seed::Song => "Artist - Title",
            };
            let mut find = !hint.is_empty()
                && ui
                    .text_input(&mut self.text)
                    .placeholder(hint)
                    .aria_label(hint)
                    .w(size::INPUT_SEED)
                    .submitted();
            ui.text("Songs");
            ui.number_input(&mut self.size.0, 1..=200).aria_label("Number of songs").w(size::INPUT_COUNT);
            ui.checkbox(&mut self.include_known, "Also songs I have");
            let seed = self.seed();
            let ready = seed.is_some() && !self.found.loading;
            find |= ui.button("Find").icon(IconName::Search).primary().disabled(!ready).clicked();
            if seed.is_none() {
                ui.text(self.missing()).muted();
            }
            if let Some(seed) = seed
                && find
                && ready
            {
                let mut args = args!["recommend", format!("--size={}", self.size.0)];
                args.extend(self.include_known.then(|| "--include-known".into()));
                args.extend(seed);
                self.selection.clear();
                shared.read_job(
                    ui,
                    "Find recommendations",
                    &mut self.found,
                    |g| &mut g.discover.recommend.found,
                    args,
                );
            }
        });
        loaded(ui, &self.found, |_, _| {});
        let Some(found) = &self.found.value else {
            if !self.found.loading && self.found.error.is_none() {
                let about = "Choose what they are based on, then “Find”. Nothing is downloaded yet.";
                empty(ui, IconName::Sparkle, "No recommendations yet", about);
            }
            return;
        };
        let songs = &found.recommendations;
        let mut target = None;
        ui.flow().w_fill().gap(space::SMALL).items_center().children(|ui| {
            let what = if self.selection.is_empty() { "Add all to…" } else { "Add selected to…" };
            let add = ui.button(what).icon(IconName::Plus).primary().disabled(songs.is_empty()).response();
            ui.dropdown_menu(&add).children(|ui| {
                target = target_items(ui, shared.known_playlists());
            });
            let count = match self.selection.len() {
                0 => count_tracks(songs.len()),
                n => format!("{n} of {} selected", songs.len()),
            };
            ui.text(count).muted();
        });
        let columns = [TableColumn::new("Title").w_fill(), TableColumn::new("Because of").w_fill()];
        let covers = &mut shared.covers;
        bare(ui, size::TRACK_ROW, |ui| {
            let table = ui.table(&columns, songs.len()).row_height(size::TRACK_ROW);
            table.selection(&mut self.selection).h_fill().show(|row, i| {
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
                        ui.row().w_fill().gap(space::SMALL).items_center().children(|ui| {
                            cover(ui, &art, &song.seed, size::COVER_SMALL);
                            let font = Font::ui(ui.theme().font_size);
                            ui.column().w_fill().items_start().children(|ui| {
                                cut_text(ui, &song.seed, font, |text| text.muted());
                            });
                        });
                    }
                });
            });
        });
        match target {
            Some(Target::Existing(name)) => self.download(ui, shared, &name),
            Some(Target::New) => {
                shared.prompt(ui, "New playlist", "Name", "Recommendations", "Create", |gui, ui, name| {
                    gui.discover.recommend.download(ui, &mut gui.shared, &name);
                });
            }
            None => {}
        }
    }

    /// The options for what was chosen; `None` when something is missing.
    fn seed(&self) -> Option<Vec<String>> {
        let text = self.text.trim();
        let option = match self.by {
            Seed::Playlist if self.playlists.is_empty() => return None,
            Seed::Playlist => return Some([args!["--from"], self.playlists.clone()].concat()),
            Seed::History => return Some(args!["--from-history"]),
            Seed::Artist => "artist",
            Seed::Genre => "genre",
            Seed::Tag => "tag",
            Seed::Song => "seed",
        };
        (!text.is_empty()).then(|| args![format!("--{option}={text}")])
    }

    /// What to do before "Find" works.
    fn missing(&self) -> &'static str {
        match self.by {
            Seed::History => "",
            Seed::Playlist => "Choose a playlist first.",
            Seed::Artist => "Type the name of an artist first.",
            Seed::Genre => "Type a genre first.",
            Seed::Tag => "Type a mood or theme first.",
            Seed::Song => "Type a song first.",
        }
    }

    /// Downloads the selected songs (none: all) into `playlist`.
    fn download(&self, ui: &Ui<'_>, shared: &mut Shared, playlist: &str) {
        let Some(found) = &self.found.value else { return };
        let chosen = |i: &usize| self.selection.is_empty() || self.selection.contains(i);
        let songs: Vec<Value> = (0..found.recommendations.len())
            .filter(chosen)
            .map(|i| &found.recommendations[i])
            .map(|song| json!({"url": song.url, "artist": song.artist, "title": song.title}))
            .collect();
        shared.download_songs(ui, &Value::from(songs), playlist);
    }
}
