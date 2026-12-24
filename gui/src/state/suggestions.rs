//! Songs that musicctl suggests, and what is done with each of them.

use std::collections::HashMap;
use std::path::PathBuf;

use cpui::Ui;
use serde::Deserialize;
use serde_json::{Value, json};

use super::client::{Playback, State};
use super::envelope::Envelope;
use super::jobs::CANCELLED;
use super::loaded::{Loaded, answer};
use super::message::message;
use super::model::Model;
use super::playlists::Target;
use super::shared::{Shared, Undo};
use crate::args;
use crate::nav::Command;

/// The title of the job that looks for songs.
pub const FIND: &str = "Find recommendations";

#[derive(Clone, Debug, Default, Deserialize, PartialEq)]
#[serde(default)]
pub struct Suggestion {
    pub artist: String,
    pub title: String,
    pub url: String,
    /// The song, artist, genre... that it was found with.
    pub seed: String,
    /// Seconds.
    pub duration: Option<f64>,
    /// Its name in the library, once it is there.
    pub file: Option<String>,
    /// A picture on this computer.
    pub cover: Option<PathBuf>,
}

impl Suggestion {
    /// See [`Playback::cover_name`].
    pub fn cover_name(&self) -> &str {
        self.file.as_deref().unwrap_or(&self.url)
    }

    pub fn label(&self) -> String {
        format!("{} - {}", self.artist, self.title)
    }
}

/// How it is with one of them.
#[derive(Clone, Debug, PartialEq)]
pub enum Progress {
    New,
    /// Its preview is about to begin; whether that can be cancelled yet.
    Loading {
        can_cancel: bool,
    },
    /// Its preview is in the player, and plays now or is paused.
    Previewed {
        playing: bool,
    },
    /// From 0 to 1, when that is known.
    Downloading(Option<f64>),
    InLibrary,
    /// Why there is no preview of it.
    Blocked(String),
}

/// What `recommend` and `recommend last` return.
#[derive(Default, Deserialize)]
pub struct Found {
    recommendations: Vec<Suggestion>,
}

#[derive(Default)]
pub struct Suggestions {
    pub found: Loaded<Found>,
    /// The address of the song whose preview is loading, and the number of that job.
    loading: Option<(String, u64)>,
    /// Songs without a preview, and why, by address.
    blocked: HashMap<String, String>,
    /// The number of each download, and the addresses of its songs.
    downloads: Vec<(u64, Vec<String>)>,
    /// The address of the song whose preview failed last.
    failed: Option<String>,
}

impl Suggestions {
    /// Reads the last ones again after a change. For every frame that shows them.
    ///
    /// Not while others are looked for: their answer would be dropped.
    pub fn read(&mut self, ui: &Ui<'_>, shared: &Shared) {
        if self.found.is_new() && !self.found.loading {
            let args = args!["recommend", "last"];
            shared.read(ui, &mut self.found, |model| &mut model.suggestions.found, args);
        }
    }

    pub fn songs(&self) -> &[Suggestion] {
        self.found.value.as_ref().map_or(&[], |found| &found.recommendations)
    }

    /// The one with this address.
    pub fn get(&self, url: &str) -> Option<&Suggestion> {
        self.songs().iter().find(|song| song.url == url)
    }

    /// The library may have more songs, or fewer.
    pub fn reload(&mut self) {
        self.found.reload();
    }

    /// Looks for others with these options of `recommend`.
    ///
    /// When that fails, the old ones are better than none. Returns the number of the job.
    pub fn find(&mut self, ui: &Ui<'_>, shared: &mut Shared, options: Vec<String>) -> u64 {
        let request = self.found.begin();
        let args = [args!["recommend"], options].concat();
        shared.start(ui, FIND, args, move |model, _, result| {
            let found = &mut model.suggestions.found;
            let mut answer = answer(result);
            if answer.value.is_none() {
                answer.value = found.value.take();
            }
            found.finish(request, answer);
            model.home.found();
        })
    }

    /// Of several songs, the job tells only how far it is with all of them.
    pub fn progress(&self, song: &Suggestion, shared: &Shared, now: &Playback) -> Progress {
        if let Some((_, number)) = self.loading.as_ref().filter(|(url, _)| *url == song.url) {
            let job = shared.jobs.get(*number);
            return Progress::Loading { can_cancel: job.is_some_and(|job| job.can_cancel()) };
        }
        if now.preview && now.url.as_ref() == Some(&song.url) {
            return Progress::Previewed { playing: now.state == State::Playing };
        }
        if song.file.is_some() {
            return Progress::InLibrary;
        }
        if let Some((number, songs)) = self.downloads.iter().find(|(_, songs)| songs.contains(&song.url)) {
            let job = shared.jobs.get(*number).filter(|_| songs.len() == 1);
            return Progress::Downloading(job.and_then(|job| job.fraction()));
        }
        match self.blocked.get(&song.url) {
            Some(why) => Progress::Blocked(why.clone()),
            None => Progress::New,
        }
    }

    /// Streams the song at `url`; Next and Previous go to the other suggestions.
    pub fn preview(&mut self, ui: &Ui<'_>, shared: &mut Shared, url: &str) {
        self.cancel(ui, shared);
        let songs = self
            .songs()
            .iter()
            .filter(|song| song.url == url || (song.file.is_none() && !self.blocked.contains_key(&song.url)));
        let urls: Vec<_> = songs.map(|song| song.url.clone()).collect();
        let Some(start) = urls.iter().position(|it| it == url) else { return };
        let title =
            self.get(url).map_or_else(|| "Preview".into(), |song| format!("Preview {}", song.label()));
        let args = [args!["play", "--background", format!("--start={}", start + 1), "--url"], urls].concat();
        let wanted = url.to_owned();
        let number =
            shared.start(ui, title, args, move |model, ui, result| model.previewed(ui, &wanted, result));
        self.loading = Some((url.to_owned(), number));
    }

    /// Gives up the preview that is loading. What played before was not touched yet.
    pub fn cancel(&mut self, ui: &Ui<'_>, shared: &mut Shared) {
        if let Some((_, number)) = self.loading.take() {
            shared.cancel(ui, number);
        }
    }

    /// The first song after `url` that may have a preview.
    fn after(&self, url: &str) -> Option<&Suggestion> {
        let behind = self.songs().iter().skip_while(|song| song.url != url).skip(1);
        behind.into_iter().find(|song| song.file.is_none() && !self.blocked.contains_key(&song.url))
    }

    /// Previews the song after the one that could not be played.
    pub fn preview_next(&mut self, ui: &Ui<'_>, shared: &mut Shared) {
        let Some(failed) = self.failed.take() else { return };
        if let Some(url) = self.after(&failed).map(|song| song.url.clone()) {
            self.preview(ui, shared, &url);
        }
    }

    /// Plays a song that is in the library by now.
    pub fn play(ui: &Ui<'_>, shared: &mut Shared, song: &Suggestion) {
        let Some(file) = &song.file else { return };
        shared.play_song(ui, file);
    }

    /// Downloads the songs with these addresses into `target`, and asks for the name of a new playlist.
    pub fn add_to(&mut self, ui: &mut Ui<'_>, shared: &mut Shared, urls: Vec<String>, target: Target) {
        match target {
            Target::Existing(name) => self.add(ui, shared, urls, &name),
            Target::New => {
                shared.prompt(ui, "New playlist", "Name", "Recommendations", "Create", |model, ui, name| {
                    model.suggestions.add(ui, &mut model.shared, urls, &name);
                });
            }
        }
    }

    /// Downloads the songs with these addresses into `playlist`.
    ///
    /// Downloads that still run are kept, without the one that called this.
    pub fn add(&mut self, ui: &Ui<'_>, shared: &mut Shared, urls: Vec<String>, playlist: &str) {
        let songs: Vec<&Suggestion> = urls.iter().filter_map(|url| self.get(url)).collect();
        let title = match songs.as_slice() {
            [] => return,
            [song] => format!("Add {} to {playlist}", song.label()),
            _ => format!("Download songs into {playlist}"),
        };
        let list: Vec<Value> = songs
            .iter()
            .map(|song| json!({"url": song.url, "artist": song.artist, "title": song.title}))
            .collect();
        let started = shared.download_songs(ui, &list.into(), playlist, title, |model| {
            let shared = &model.shared;
            model.suggestions.downloads.retain(|(number, _)| shared.jobs.is_running(*number));
            model.suggestions.reload();
        });
        self.downloads.extend(started.map(|number| (number, urls)));
    }

    /// Leaves the song at `url` out from now on. Undo brings it back.
    pub fn dismiss(&self, ui: &Ui<'_>, shared: &Shared, song: &Suggestion) {
        let label = song.label();
        self.change(ui, shared, "dismiss", song.url.clone(), move |model, ui, url| {
            model.shared.undo = Some(Undo::Dismissed(url));
            let toast = message(ui, format_args!("Not suggested again: {label}"));
            toast.action("Undo", Command::Undo).key("edit");
        });
    }

    pub fn restore(&self, ui: &Ui<'_>, shared: &Shared, url: String) {
        self.change(ui, shared, "restore", url, |model, _, _| model.shared.undo = None);
    }

    fn change(
        &self,
        ui: &Ui<'_>,
        shared: &Shared,
        action: &str,
        url: String,
        then: impl FnOnce(&mut Model, &mut Ui<'_>, String) + Send + 'static,
    ) {
        let args = args!["recommend", action, url.as_str()];
        shared.call(
            ui,
            move |client| client.command(&args)?.data::<Value>(),
            move |model, ui, result| match result {
                Ok(_) => {
                    model.suggestions.reload();
                    then(model, ui, url);
                }
                Err(error) => model.shared.error = Some(error.into()),
            },
        );
    }
}

impl Model {
    /// The preview of `url` plays, or could not begin. Another one may have been asked for since.
    fn previewed(&mut self, ui: &mut Ui<'_>, url: &str, result: Result<Envelope, String>) {
        let waits = self.preview_waits(ui, url, &result);
        let suggestions = &mut self.suggestions;
        if suggestions.loading.as_ref().is_some_and(|(loading, _)| loading == url) {
            suggestions.loading = None;
        }
        let failed = match result {
            Ok(envelope) if envelope.ok => {
                suggestions.blocked.remove(url);
                self.shared.own_preview(envelope.started_player());
                None
            }
            _ if waits => None,
            Ok(envelope) => Some(envelope.message()),
            Err(error) if error == CANCELLED => None,
            Err(error) => Some(error),
        };
        if let Some(why) = failed {
            let toast = message(ui, "No preview of this song").warning().description(&why).key("preview");
            suggestions.blocked.insert(url.to_owned(), why);
            if suggestions.after(url).is_some() {
                toast.action("Try the next one", Command::NextPreview);
            }
            suggestions.failed = Some(url.to_owned());
        }
        self.shared.control(ui, args!["status"]);
    }
}
