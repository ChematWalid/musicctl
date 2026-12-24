//! Songs that were not downloaded, as no result of the search is surely the song, and what there is instead.

use std::collections::BTreeMap;

use cpui::Ui;
use serde::Deserialize;
use serde_json::Value;

use super::envelope::Envelope;
use super::job_report::report;
use super::message::message;
use super::shared::Shared;
use crate::args;
use crate::nav::Command;
use crate::text::count_tracks;

/// Another result of the search.
#[derive(Clone, Debug, Default, PartialEq, Deserialize)]
#[serde(default)]
pub struct Choice {
    pub title: String,
    pub channel: String,
    /// 0: not known.
    pub seconds: u32,
    pub url: String,
    /// What is different.
    pub why: String,
}

/// A song that was not downloaded.
#[derive(Clone, Debug, Default, PartialEq, Deserialize)]
#[serde(default)]
pub struct Refused {
    pub song: String,
    pub why: String,
    /// Where it was to go.
    pub playlist: String,
    /// The closest results. A sync names only the `url` of one.
    choices: Vec<Choice>,
    url: String,
    /// What a sync needs the file to be called, to know it the next time.
    artist: String,
    title: String,
    /// A sync did not try it this time: it failed often, or the service has no link for it.
    pub skipped: bool,
}

impl Refused {
    pub fn choices(&self) -> Vec<Choice> {
        if self.choices.is_empty() && !self.url.is_empty() {
            let title = "The closest result".to_owned();
            return vec![Choice { title, url: self.url.clone(), ..Choice::default() }];
        }
        self.choices.clone()
    }

    fn is_same(&self, other: &Refused) -> bool {
        (&self.song, &self.playlist) == (&other.song, &other.playlist)
    }

    /// The command that adds `choice` for it.
    fn command(&self, choice: &Choice) -> Vec<String> {
        let mut args = args!["add", format!("--playlist={}", self.playlist)];
        for (option, name) in [("artist", &self.artist), ("title", &self.title)] {
            if !name.is_empty() {
                args.push(format!("--{option}={name}"));
            }
        }
        args.extend(args!["--", choice.url.as_str()]);
        args
    }
}

/// Those of this run of the window.
#[derive(Default)]
pub struct Refusals {
    /// What was asked for here, the latest first.
    pub list: Vec<Refused>,
    /// Those for which something else was added: a sync forgets them only the next time.
    settled: Vec<Refused>,
    /// What the last sync of each service missed. `doctor` does not know those that have no id there.
    missed: BTreeMap<String, Vec<Refused>>,
}

impl Refusals {
    pub fn is_settled(&self, song: &Refused) -> bool {
        self.settled.iter().any(|it| it.is_same(song))
    }

    /// The `known` missing songs and those that only a sync here told of, without the settled ones.
    pub fn missing(&self, known: impl Iterator<Item = Refused>) -> Vec<Refused> {
        let mut songs: Vec<_> = known.collect();
        for song in self.missed.values().flatten() {
            if !songs.iter().any(|it| it.is_same(song)) {
                songs.push(song.clone());
            }
        }
        songs.retain(|song| !self.is_settled(song));
        songs
    }

    /// Notes what a sync missed, by its `reports`. Returns these songs.
    ///
    /// Songs that are missing again are so whatever was added for them before.
    fn note_sync(&mut self, reports: &[Value]) -> Vec<Refused> {
        for it in reports {
            let songs = read(&it["not_downloaded"], "");
            self.settled.retain(|it| !songs.iter().any(|song| song.is_same(it)));
            self.missed.insert(it["source"].as_str().unwrap_or_default().to_owned(), songs);
        }
        reports.iter().flat_map(|it| read(&it["not_downloaded"], "")).collect()
    }

    pub(super) fn note(&mut self, song: Refused) {
        self.forget(&song);
        self.list.insert(0, song);
    }

    /// Takes it off what was asked for here. What a sync misses is not touched.
    pub fn forget(&mut self, song: &Refused) {
        self.list.retain(|it| !it.is_same(song));
    }

    /// Those for the playlist `old` go to `new`: else a choice would make the old one again.
    pub fn rename(&mut self, old: &str, new: &str) {
        let songs = self.list.iter_mut().chain(&mut self.settled).chain(self.missed.values_mut().flatten());
        songs.filter(|song| song.playlist == old).for_each(|song| new.clone_into(&mut song.playlist));
    }

    fn settle(&mut self, song: Refused) {
        self.forget(&song);
        self.settled.push(song);
    }
}

/// The songs in `rows`, which were to go to `playlist` unless they say it themselves.
pub(super) fn read(rows: &Value, playlist: &str) -> Vec<Refused> {
    let mut songs: Vec<Refused> = serde_json::from_value(rows.clone()).unwrap_or_default();
    for song in songs.iter_mut().filter(|song| song.playlist.is_empty()) {
        playlist.clone_into(&mut song.playlist);
    }
    songs
}

/// Says that a sync missed `songs`, and where they are.
///
/// Those that are skipped are known, or nothing can download them: no reason to stay on the screen.
fn tell_missing(ui: &mut Ui<'_>, title: &str, songs: &[Refused]) {
    let new = songs.iter().filter(|song| !song.skipped).count();
    if new > 0 {
        let text = format!("{} could not be downloaded", count_tracks(new));
        let toast = message(ui, text).warning().description("The rest of the sync is done.");
        toast.action("Show", Command::Problems).persistent();
    } else if !songs.is_empty() {
        let missing = format!("Still missing: {}", count_tracks(songs.len()));
        let toast = message(ui, format_args!("Finished: {title}")).success().description(missing);
        toast.action("Show", Command::Problems);
    }
}

impl Shared {
    /// Downloads `song`, a name or a link, into `playlist`.
    pub fn add_song(&mut self, ui: &Ui<'_>, song: &str, playlist: &str) {
        let title = format!("Add {song}");
        let args = args!["add", format!("--playlist={playlist}"), "--", song];
        let (song, playlist) = (song.to_owned(), playlist.to_owned());
        self.start(ui, title.clone(), args, move |model, ui, result| {
            let choices = result.as_ref().ok().map(|it| it.data["choices"].clone());
            let choices = choices.and_then(|it| serde_json::from_value::<Vec<Choice>>(it).ok());
            let Some(choices) = choices.filter(|choices| !choices.is_empty()) else {
                if !result.as_ref().is_ok_and(|it| model.shared.tell_added(ui, &song, &playlist, it)) {
                    report(model, ui, &title, result);
                }
                return;
            };
            let why = "No result is surely this song.".to_owned();
            let refused = Refused { song, why, playlist, choices, ..Refused::default() };
            model.shared.tell_refused(ui, vec![refused]);
        });
    }

    /// Says which playlist has `song` now, and offers to open it: it may be called otherwise than `asked`. Returns
    /// whether that went well.
    fn tell_added(&mut self, ui: &mut Ui<'_>, song: &str, asked: &str, answer: &Envelope) -> bool {
        let landed = &answer.data["results"][0];
        let Some(playlist) = landed["playlist"].as_str().filter(|_| answer.ok) else { return false };
        if playlist != asked {
            self.renamed.push((asked.to_owned(), playlist.to_owned()));
        }
        let text = match landed["status"] == "skipped" {
            true => format!("{song} is in {playlist} already"),
            false => format!("Added {song} to {playlist}"),
        };
        let toast = self.offer_playlist(ui, playlist, text);
        if !answer.meta.warnings.is_empty() {
            toast.description(answer.meta.warnings.join("\n"));
        }
        true
    }

    /// Notes these songs, and says where they are. Returns whether there are any.
    fn tell_refused(&mut self, ui: &mut Ui<'_>, songs: Vec<Refused>) -> bool {
        let toast = match &songs[..] {
            [] => return false,
            [one] => message(ui, format_args!("Not downloaded: {}", one.song)),
            many => message(ui, format_args!("{} were not downloaded", count_tracks(many.len()))),
        };
        toast
            .warning()
            .description("The list says why, and what there is instead.")
            .action("Show", Command::AddSong);
        songs.into_iter().rev().for_each(|song| self.refusals.note(song));
        true
    }

    /// The same for the rows of `batch`, all for `playlist`, in what it answered.
    pub fn tell_failed_rows(&mut self, ui: &mut Ui<'_>, answer: &Envelope, playlist: &str) -> bool {
        self.tell_refused(ui, read(&answer.data["failed"], playlist))
    }

    /// The same for an import of playlists.
    pub fn tell_failed_imports(&mut self, ui: &mut Ui<'_>, answer: &Envelope) -> bool {
        let files = answer.data["imports"].as_array().into_iter().flatten();
        let songs =
            files.flat_map(|file| read(&file["failed"], file["playlist"].as_str().unwrap_or_default()));
        self.tell_refused(ui, songs.collect())
    }

    /// Runs a sync. Songs that it could not download now are in the list of problems from then on.
    ///
    /// The other messages do not say that a service gave nothing at all.
    pub fn sync(&mut self, ui: &Ui<'_>, title: &str, args: Vec<String>) {
        let title = title.to_owned();
        self.start(ui, title.clone(), args, move |model, ui, result| {
            let reports = result.as_ref().ok().and_then(|it| it.data["reports"].as_array());
            let reports = reports.map_or(&[][..], Vec::as_slice);
            let unread = reports.iter().any(|it| it["fetched_nothing"] == true);
            let songs = model.shared.refusals.note_sync(reports);
            if songs.is_empty() || unread {
                report(model, ui, &title, result);
            }
            tell_missing(ui, &title, &songs);
        });
    }

    /// Adds `choice` in place of `song`: a link is taken as it is.
    pub fn add_choice(&mut self, ui: &Ui<'_>, song: Refused, choice: &Choice) {
        let title = adding(&song);
        self.start(ui, title.clone(), song.command(choice), move |model, ui, result| {
            if result.as_ref().is_ok_and(|it| it.ok) {
                model.shared.refusals.settle(song);
            }
            report(model, ui, &title, result);
        });
    }
}

/// The name of the job that adds something in place of `song`.
pub fn adding(song: &Refused) -> String {
    format!("Add another result for {}", song.song)
}
