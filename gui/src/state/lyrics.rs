//! Looking for the lyrics of songs, and writing them down by listening.

use std::collections::{HashMap, HashSet};

use cpui::Ui;
use serde::Deserialize;
use serde_json::Value;

use super::envelope::Envelope;
use super::job_report::report;
use super::jobs::CANCELLED;
use super::library::{self, Details};
use super::loaded::answer;
use super::message::message;
use super::model::Model;
use super::picked::Named;
use super::shared::Shared;
use super::undo::Undo;
use crate::args;
use crate::nav::Command;
use crate::text::count_tracks;

/// What is known about the lyrics of songs, by their files.
#[derive(Default)]
pub struct SongLyrics {
    steps: HashMap<String, Step>,
    /// With times, and written by people: there is nothing better to look for.
    good: HashSet<String>,
    /// The song that a message offers to write down.
    offered: Option<Named>,
}

/// How far the search for the lyrics of a song is.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Step {
    Looking,
    /// They are written down by listening.
    Writing,
    /// Nobody has them.
    NotFound {
        /// The program that can write them down is set up.
        can_write: bool,
    },
    /// Those who may have them could not be reached.
    Offline,
}

/// What `tarab lyrics fix` says about the songs that it was given.
#[derive(Deserialize)]
struct Found {
    songs: Vec<Song>,
    /// How many questions had no answer.
    #[serde(default)]
    failed: usize,
}

#[derive(Deserialize)]
struct Song {
    file: String,
    before: Option<String>,
    now: String,
}

impl Song {
    /// Whether it has lyrics that nothing better is looked for.
    fn is_good(&self) -> bool {
        matches!(self.now.as_str(), "ready" | "fixable")
    }

    /// Whether something came of it.
    fn is_found(&self) -> bool {
        self.is_good() || self.before.as_ref().is_some_and(|before| *before != self.now)
    }
}

impl Details {
    /// What is said where it has no lyrics.
    pub fn without_lyrics(&self) -> &str {
        if self.lyrics_from.is_empty() { "No lyrics" } else { &self.lyrics_from }
    }
}

impl SongLyrics {
    pub fn step(&self, file: &str) -> Option<Step> {
        self.steps.get(file).copied()
    }

    /// Whether there is something to look for: not with good lyrics, or while it is looked for. A song of
    /// which nothing is known may have none.
    pub fn wanted(&self, file: &str) -> bool {
        !self.good.contains(file) && !matches!(self.step(file), Some(Step::Looking | Step::Writing))
    }

    /// Takes over what was read of a song.
    pub fn note(&mut self, song: &Details) {
        if song.timed.is_empty() || !song.lyrics_by.is_empty() {
            self.good.remove(&song.file);
        } else if !self.good.contains(&song.file) {
            self.good.insert(song.file.clone());
        }
    }

    fn set(&mut self, songs: &[Named], step: Step) {
        self.steps.extend(songs.iter().map(|song| (song.file.clone(), step)));
    }

    fn forget(&mut self, songs: &[Named]) {
        for song in songs {
            self.steps.remove(&song.file);
        }
    }
}

impl Shared {
    /// Looks for the lyrics of `songs` online, and puts them into the files. `here`: it was asked for where
    /// the lyrics are missing, which says what came of it; a message would lie over that.
    pub fn fetch_lyrics(&mut self, ui: &Ui<'_>, songs: &[Named], here: bool) {
        let mut seen = HashSet::new();
        let wanted = |song: &&Named| self.lyrics.wanted(&song.file) && seen.insert(song.file.clone());
        let songs: Vec<_> = songs.iter().filter(wanted).cloned().collect();
        let title = match songs.as_slice() {
            [] => return,
            [song] => format!("Fetch the lyrics of {}", song.title),
            several => format!("Fetch lyrics for {}", count_tracks(several.len())),
        };
        self.lyrics.set(&songs, Step::Looking);
        let mut args = args!["lyrics", "fix", "--"];
        args.extend(songs.iter().map(|song| song.file.clone()));
        self.start(ui, title.clone(), args, move |model, ui, result| {
            model.take_lyrics(ui, (&title, here), &songs, result);
        });
    }

    /// Writes down the lyrics of `song` by listening to it: after it was looked for elsewhere, or `again` in place of
    /// those that were written down before.
    pub fn write_lyrics(&mut self, ui: &Ui<'_>, song: Named, again: bool) {
        if self.lyrics.step(&song.file) == Some(Step::Writing) {
            return;
        }
        self.lyrics.set(std::slice::from_ref(&song), Step::Writing);
        let title = format!("Write down the lyrics of {}", song.title);
        let mut args = args!["lyrics", "--no-fetch", "transcribe"];
        args.extend(again.then(|| "--force".to_owned()));
        args.extend(args!["--", song.file.as_str()]);
        self.start(ui, title.clone(), args, move |model, ui, result| {
            model.shared.lyrics.forget(std::slice::from_ref(&song));
            let is_in = |list: &str| {
                let data = result.as_ref().map(|envelope| &envelope.data[list]);
                data.is_ok_and(|songs| songs.as_array().is_some_and(|it| !it.is_empty()))
            };
            if is_in("no_speech") {
                let stays = if again { ". Its lyrics stay as they are." } else { "" };
                message(ui, format_args!("No words were heard in “{}”{stays}", song.title));
                return;
            }
            model.read_lyrics_again(ui, std::slice::from_ref(&song.file));
            if is_in("written") {
                let done = format!("Wrote down the lyrics of {}", song.title);
                drop(model.shared.say_changed(ui, &done, "Undo", Undo::Lyrics(song.file)));
                return;
            }
            report(model, ui, &title, result);
        });
    }
}

impl Model {
    /// Writes down the lyrics of the song that a message was about.
    pub fn write_offered_lyrics(&mut self, ui: &Ui<'_>) {
        if let Some(song) = self.shared.lyrics.offered.take() {
            self.shared.write_lyrics(ui, song, false);
        }
    }

    /// Takes what came of looking for the lyrics of `songs`.
    fn take_lyrics(
        &mut self,
        ui: &mut Ui<'_>,
        (title, here): (&str, bool),
        songs: &[Named],
        result: Result<Envelope, String>,
    ) {
        let lyrics = &mut self.shared.lyrics;
        lyrics.forget(songs);
        if result.as_ref().is_err_and(|why| why == CANCELLED) {
            return;
        }
        let Some(found) = answer::<Found>(result.clone()).value else {
            report(self, ui, title, result);
            return;
        };
        let good = found.songs.iter().filter(|song| song.is_good());
        lyrics.good.extend(good.map(|song| song.file.clone()));
        let came: Vec<_> =
            found.songs.iter().filter(|song| song.is_found()).map(|song| song.file.clone()).collect();
        let left: Vec<_> = songs.iter().filter(|song| !came.contains(&song.file)).cloned().collect();
        let offline = found.failed > 0;
        lyrics.set(&left, if offline { Step::Offline } else { Step::NotFound { can_write: false } });
        self.read_lyrics_again(ui, &came);
        match songs {
            [song] if left.is_empty() && !here => {
                message(ui, format_args!("Found the lyrics of “{}”", song.title)).success();
            }
            [song] if !offline => self.shared.offer_to_write(ui, song.clone(), here),
            _ if here => {}
            _ => say_how_many(ui, songs, came.len(), offline),
        }
    }

    /// Shows the lyrics of these files where they are on screen, also of the song that plays.
    pub(super) fn read_lyrics_again(&mut self, ui: &Ui<'_>, files: &[String]) {
        let Model { shared, words, browse, player, .. } = self;
        let playing = player.now.file.clone().filter(|file| files.contains(file));
        if let Some(file) = playing.filter(|_| !words.is_new()) {
            shared.load(ui, words, |model| &mut model.words, move |client| library::show(client, &file));
        }
        if files.contains(&browse.inspected) {
            browse.inspect(ui, shared, browse.inspected.clone());
        }
    }
}

impl Shared {
    /// Says that nobody has the lyrics of `song`, and offers to write them down if that is set up: a dry run
    /// tells.
    ///
    /// It may have been asked for again by the time of the answer.
    fn offer_to_write(&self, ui: &Ui<'_>, song: Named, here: bool) {
        let args = args!["--dry-run", "lyrics", "--no-fetch", "transcribe", "--", song.file.as_str()];
        let can_write = |data: &Value| data["would_transcribe"].as_array().is_some_and(|it| !it.is_empty());
        self.call(
            ui,
            move |client| {
                client.command(&args).is_ok_and(|envelope| envelope.ok && can_write(&envelope.data))
            },
            move |model, ui, can_write| {
                let lyrics = &mut model.shared.lyrics;
                if let Some(Step::NotFound { can_write: known }) = lyrics.steps.get_mut(&song.file) {
                    *known = can_write;
                }
                if here {
                    return;
                }
                let toast = message(ui, format_args!("No lyrics found for “{}”", song.title));
                if can_write {
                    toast.action(WRITE, Command::WriteLyrics);
                    lyrics.offered = Some(song);
                }
            },
        );
    }
}

/// What the button is called that writes lyrics down.
pub const WRITE: &str = "Write them down by listening";

fn say_how_many(ui: &mut Ui<'_>, songs: &[Named], came: usize, offline: bool) {
    let unreached = "The places that have lyrics could not be reached. Is there a network?";
    match songs {
        [song] => {
            message(ui, format_args!("Could not look for the lyrics of “{}”", song.title))
                .warning()
                .description(unreached);
        }
        _ => {
            let toast = message(ui, format_args!("Lyrics found for {came} of {}", count_tracks(songs.len())));
            if offline {
                toast.warning().description(unreached);
            }
        }
    }
}
