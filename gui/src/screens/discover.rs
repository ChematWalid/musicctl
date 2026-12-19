//! New music: recommendations, and songs added by name or link.

use std::collections::BTreeSet;
use std::io::Write;
use std::os::unix::fs::OpenOptionsExt;
use std::path::PathBuf;
use std::sync::atomic::{AtomicU64, Ordering};

use cpui::{IconName, TableColumn, Ui};
use serde::Deserialize;
use serde_json::{Value, json};

use crate::args;
use crate::components::header::header;
use crate::components::loaded::loaded;
use crate::state::jobs::report;
use crate::state::loaded::Loaded;
use crate::state::shared::Shared;
use crate::text::count_tracks;

#[derive(Default)]
pub struct Discover {
    tab: Tab,
    by: Seed,
    playlists: Vec<String>,
    text: String,
    size: Size,
    include_known: bool,
    found: Loaded<Recommendations>,
    selection: BTreeSet<usize>,
    song: String,
    target: String,
}

#[derive(Clone, Copy, Default, PartialEq)]
enum Tab {
    #[default]
    Recommend,
    Add,
}

/// What recommendations start from.
#[derive(Clone, Copy, Default, PartialEq, Hash)]
enum Seed {
    #[default]
    Playlist,
    History,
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

impl Discover {
    pub fn show(&mut self, ui: &mut Ui<'_>, shared: &mut Shared) {
        header(ui, "Discover", "Find music you do not have yet, and download it into a playlist.");
        ui.tabs(&mut self.tab, &[(Tab::Recommend, "Recommendations"), (Tab::Add, "Add a song")]).line();
        match self.tab {
            Tab::Recommend => self.recommend(ui, shared),
            Tab::Add => self.add(ui, shared),
        }
    }

    fn recommend(&mut self, ui: &mut Ui<'_>, shared: &mut Shared) {
        ui.flow().w_fill().gap(12).items_center().children(|ui| {
            ui.text("Based on");
            let seeds = [
                (Seed::Playlist, "Playlists"),
                (Seed::History, "What I play most"),
                (Seed::Artist, "An artist"),
                (Seed::Genre, "A genre"),
                (Seed::Tag, "A mood or theme"),
                (Seed::Song, "A song"),
            ];
            ui.select(&mut self.by, &seeds).aria_label("Based on").w(180);
            let hint = match self.by {
                Seed::Playlist => {
                    let names = shared.playlist_options();
                    ui.multi_combobox(&mut self.playlists, &names)
                        .placeholder("Choose playlists")
                        .aria_label("Playlists")
                        .w(280);
                    ""
                }
                Seed::History => "",
                Seed::Artist => "Name of the artist",
                Seed::Genre => "Genre, e.g. jazz",
                Seed::Tag => "Mood, e.g. late night",
                Seed::Song => "Artist - Title",
            };
            let mut find = !hint.is_empty()
                && ui.text_input(&mut self.text).placeholder(hint).aria_label(hint).w(280).submitted();
            ui.text("Songs");
            ui.number_input(&mut self.size.0, 1..=200).aria_label("Number of songs").w(110);
            ui.checkbox(&mut self.include_known, "Also songs I have");
            let seed = self.seed();
            let ready = seed.is_some() && !self.found.loading;
            find |= ui.button("Find").icon(IconName::Search).primary().disabled(!ready).clicked();
            if let Some(seed) = seed
                && find
                && ready
            {
                let mut args = args!["recommend", format!("--size={}", self.size.0)];
                args.extend(self.include_known.then(|| "--include-known".into()));
                args.extend(seed);
                self.selection.clear();
                shared.read_job(ui, "Find recommendations", &mut self.found, |g| &mut g.discover.found, args);
            }
        });
        loaded(ui, &self.found, |_, _| {});
        let Some(found) = &self.found.value else {
            if !self.found.loading && self.found.error.is_none() {
                ui.empty("No recommendations yet")
                    .icon(IconName::Sparkle)
                    .description("Choose what they are based on, then “Find”. Nothing is downloaded yet.");
            }
            return;
        };
        let songs = &found.recommendations;
        let mut target = None;
        ui.flow().w_fill().gap(8).items_center().children(|ui| {
            let what = if self.selection.is_empty() { "Add all to…" } else { "Add selected to…" };
            let add = ui.button(what).icon(IconName::Plus).primary().disabled(songs.is_empty()).response();
            ui.dropdown_menu(&add).children(|ui| {
                if ui.menu_item("New playlist…").icon(IconName::Plus).clicked() {
                    target = Some(None);
                }
                ui.menu_separator();
                for name in shared.playlist_names() {
                    if ui.key(&name, |ui| ui.menu_item(&name).clicked()) {
                        target = Some(Some(name));
                    }
                }
            });
            let count = match self.selection.len() {
                0 => count_tracks(songs.len()),
                n => format!("{n} of {} selected", songs.len()),
            };
            ui.text(count).muted();
        });
        let columns = [
            TableColumn::new("Title").w_fill(),
            TableColumn::new("Artist").w_fill(),
            TableColumn::new("Because of").w_fill(),
        ];
        ui.table(&columns, songs.len()).selection(&mut self.selection).h_fill().show(|row, i| {
            row.text(&songs[i].title).truncate();
            row.text(&songs[i].artist).truncate();
            row.text(&songs[i].seed).muted().truncate();
        });
        match target {
            Some(Some(name)) => self.download(ui, shared, &name),
            Some(None) => {
                shared.prompt(ui, "New playlist", "Name", "Recommendations", "Create", |gui, ui, name| {
                    gui.discover.download(ui, &mut gui.shared, &name);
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

    /// Downloads the selected songs (none: all) into `playlist`.
    fn download(&self, ui: &Ui<'_>, shared: &mut Shared, playlist: &str) {
        let Some(found) = &self.found.value else { return };
        let chosen = |i: &usize| self.selection.is_empty() || self.selection.contains(i);
        let songs: Vec<Value> = (0..found.recommendations.len())
            .filter(chosen)
            .map(|i| &found.recommendations[i])
            .map(|song| json!({"url": song.url, "artist": song.artist, "title": song.title}))
            .collect();
        let file = match temporary_file(&Value::from(songs).to_string()) {
            Ok(file) => file,
            Err(error) => {
                shared.error = Some(format!("Cannot pass the songs to musicctl: {error}"));
                return;
            }
        };
        let title = format!("Download songs into {playlist}");
        let args = args!["batch", format!("--playlist={playlist}"), "--", file.to_string_lossy()];
        shared.start(ui, title.clone(), args, move |gui, ui, result| {
            if let Err(error) = std::fs::remove_file(&file) {
                eprintln!("musicctl-gui: {}: {error}", file.display());
            }
            report(gui, ui, &title, result);
        });
    }

    fn add(&mut self, ui: &mut Ui<'_>, shared: &mut Shared) {
        ui.column().w_fill().max_w(560).gap(12).children(|ui| {
            let song = "“Artist - Title”, or a YouTube or Spotify link";
            let typed = ui
                .field("Song")
                .description(song)
                .children(|ui| ui.text_input(&mut self.song).aria_label("Song").w_fill().submitted());
            let names = shared.playlist_options();
            let mut created = None;
            ui.field("Playlist").children(|ui| {
                ui.combobox(&mut self.target, &names)
                    .creatable(&mut created)
                    .placeholder("Choose one, or type a new name")
                    .aria_label("Playlist")
                    .w_fill();
            });
            if let Some(name) = created {
                self.target = name;
            }
            if !self.target.is_empty() && !names.iter().any(|(name, _)| *name == self.target) {
                ui.text(format_args!("New playlist: {}", self.target)).muted().text_sm();
            }
            let ready = !self.song.trim().is_empty() && !self.target.trim().is_empty();
            let add = ui.button("Add").icon(IconName::Download).primary().disabled(!ready).clicked();
            if ready && (add || typed) {
                let song = std::mem::take(&mut self.song);
                let args = args!["add", format!("--playlist={}", self.target.trim()), "--", song.trim()];
                shared.run(ui, format!("Add {}", song.trim()), args);
            }
            ui.text("It is downloaded if it is not in your library yet.").muted().text_sm();
        });
    }
}

/// A new file that only this user can read. The server has no other way to take a list.
fn temporary_file(text: &str) -> std::io::Result<PathBuf> {
    static COUNT: AtomicU64 = AtomicU64::new(0);
    let number = COUNT.fetch_add(1, Ordering::Relaxed);
    let path = std::env::temp_dir().join(format!("musicctl-gui-{}-{number}.json", std::process::id()));
    let mut file = std::fs::OpenOptions::new().write(true).create_new(true).mode(0o600).open(&path)?;
    file.write_all(text.as_bytes())?;
    Ok(path)
}
