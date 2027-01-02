//! Songs that were picked somewhere, and what can be done with them.

use cpui::Ui;

use super::asked::{SongAction, Wish};
use super::library::{Details, Source, Track};
use super::message::message;
use super::model::Model;
use super::pipeline::{pick, quote};
use super::placing::Placed;
use super::playlists::Target;
use super::problem::Problem;
use super::queue::{Place, Queue};
use super::several::called;
use super::shared::Shared;
use crate::args;
use crate::text::count_tracks;

/// A song as people and as files name it.
#[derive(Clone, Debug, Default, PartialEq)]
pub struct Named {
    pub file: String,
    /// `Artist - Title`
    pub label: String,
    pub title: String,
}

#[derive(Clone, Debug, PartialEq)]
pub struct Picked {
    /// Where they are, and the stage of a pipeline that puts them in the order that is shown.
    pub source: Source,
    pub order: String,
    /// None: all of `source`.
    pub songs: Vec<Named>,
    /// They have an order of their own, which is that of `songs`.
    listed: bool,
    /// Or all songs of these playlists.
    playlists: Vec<String>,
}

impl From<&Track> for Named {
    fn from(track: &Track) -> Named {
        Named { file: track.file.clone(), label: track.label.clone(), title: track.title.clone() }
    }
}

impl From<&Details> for Named {
    fn from(track: &Details) -> Named {
        let label = format!("{} - {}", track.artist, track.title);
        Named { file: track.file.clone(), label, title: track.title.clone() }
    }
}

impl Picked {
    /// All of an artist, an album or a playlist.
    pub fn all(source: Source) -> Picked {
        Picked { source, order: String::new(), songs: Vec::new(), listed: false, playlists: Vec::new() }
    }

    /// These `tracks` of `source`, in this `order`. `None` without any, which would mean all.
    pub fn of<'a>(source: &Source, order: String, tracks: impl Iterator<Item = &'a Track>) -> Option<Picked> {
        let songs: Vec<_> = tracks.map(Named::from).collect();
        (!songs.is_empty()).then(|| Picked { order, songs, ..Picked::all(source.clone()) })
    }

    /// One song of the library.
    pub fn song(song: Named) -> Picked {
        Picked { songs: vec![song], ..Picked::all(Source::Library) }
    }

    /// Songs of the library in the order of something that is no playlist.
    pub fn listed(songs: Vec<Named>) -> Picked {
        Picked { listed: songs.len() > 1, songs, ..Picked::all(Source::Library) }
    }

    /// All songs of these playlists, one after the other.
    pub fn playlists(names: Vec<String>) -> Picked {
        Picked { playlists: names, ..Picked::all(Source::Library) }
    }

    /// Whether they are from the playlist `name`.
    pub fn is_from(&self, name: &str) -> bool {
        matches!(&self.source, Source::Playlist(source) if source == name)
            || self.playlists.iter().any(|playlist| playlist == name)
    }

    /// What people call them.
    pub fn name(&self) -> String {
        match self.songs.as_slice() {
            [] if !self.playlists.is_empty() => called(&self.playlists),
            [] => self.source.title(),
            [song] => song.title.clone(),
            songs => count_tracks(songs.len()),
        }
    }

    /// The pipeline that has them.
    pub fn pipeline(&self) -> String {
        if self.listed {
            let files: Vec<_> = self.songs.iter().map(|song| quote(&song.file)).collect();
            return format!("files -- {}", files.join(" "));
        }
        if !self.playlists.is_empty() {
            let names: Vec<_> = self.playlists.iter().map(|name| quote(name)).collect();
            return format!("list --repeats -- {}", names.join(" "));
        }
        pick(&self.source, &self.files()) + &self.order
    }

    fn files(&self) -> Vec<String> {
        self.songs.iter().map(|song| song.file.clone()).collect()
    }

    /// Adds them to a playlist, where the setting `library.add_to` says; those that are there already are left out.
    pub fn add(&self, ui: &mut Ui<'_>, shared: &mut Shared, target: Target) {
        match target {
            Target::Existing(name) => self.add_to(ui, shared, &name, None),
            Target::New => {
                let picked = self.clone();
                shared.prompt(ui, "New playlist", "Name", "", "Create", move |model, ui, name| {
                    picked.add_to(ui, &mut model.shared, &name, None);
                });
            }
        }
    }

    /// Adds them at this position, as `--at` of `tarab add` has it; `None`: where the setting says.
    pub(super) fn add_to(&self, ui: &Ui<'_>, shared: &mut Shared, playlist: &str, at: Option<&str>) {
        let at = at.map_or(String::new(), |at| format!(" --at={at}"));
        let pipeline = format!("{} | add{at} -- {}", self.pipeline(), quote(playlist));
        shared.add_songs(ui, playlist, args!["query", "--", pipeline]);
    }

    fn enqueue(&self, ui: &Ui<'_>, shared: &Shared, place: Place) {
        Queue::add(ui, shared, &self.pipeline(), &self.name(), place);
    }

    /// Plays them with this option of `play`.
    fn play(&self, ui: &Ui<'_>, shared: &mut Shared, option: &str) {
        shared.play(ui, args!["query", "--", format!("{} | play --background{option}", self.pipeline())]);
    }
}

impl Model {
    /// Does with `picked` what was asked.
    pub fn on_songs(&mut self, ui: &mut Ui<'_>, picked: &Picked, action: SongAction) {
        let shared = &mut self.shared;
        let label = picked.songs.first().map(|song| song.label.clone());
        match action {
            SongAction::Play | SongAction::PlayOnly => picked.play(ui, shared, ""),
            SongAction::Shuffle => picked.play(ui, shared, " --shuffle=on"),
            SongAction::PlayNext => picked.enqueue(ui, shared, Place::Next),
            SongAction::Queue => picked.enqueue(ui, shared, Place::End),
            SongAction::Add(target) => picked.add(ui, shared, target),
            SongAction::AddAt => self.ask_place(ui, Placed::Added(picked.clone()), String::new()),
            SongAction::Like(like) => shared.like(ui, picked.files(), like),
            SongAction::Open(source) => self.open(ui, source),
            SongAction::Similar => self.wish = label.map(Wish::Like),
            SongAction::FetchLyrics => shared.fetch_lyrics(ui, &picked.songs, false),
            SongAction::Copy => {
                let labels: Vec<_> = picked.songs.iter().map(|song| song.label.as_str()).collect();
                copy(ui, &labels.join("\n"), "Copied artist and title");
            }
            SongAction::EditTags => {
                if let Some(song) = picked.songs.first() {
                    shared.ask_for_tags(ui, song.clone());
                }
            }
            SongAction::EditLyrics => {
                if let Some(song) = picked.songs.first() {
                    self.edit_lyrics(ui, song.clone());
                }
            }
            SongAction::Reveal => {
                if let Some(song) = picked.songs.first() {
                    shared.reveal(ui, &song.file);
                }
            }
        }
    }
}

impl Shared {
    /// Shows a file of the library in the file manager.
    fn reveal(&self, ui: &Ui<'_>, file: &str) {
        let args = args!["reveal", "--", file];
        self.call(
            ui,
            move |client| {
                let done = client.command(&args).map_err(Problem::from)?;
                if done.ok { Ok(()) } else { Err(done.problem()) }
            },
            |model, _, result| model.shared.error = result.err().or(model.shared.error.take()),
        );
    }
}

/// Puts `text` on the clipboard, and says that it is `done`.
pub fn copy(ui: &mut Ui<'_>, text: &str, done: &str) {
    ui.copy_text(text);
    message(ui, done).success().key("copy");
}
