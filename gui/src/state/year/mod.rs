//! The year in music: the chapters that `musicctl wrapped` tells, and which one is open.

pub mod parts;

use cpui::{FileDialog, Ui};
use serde::Deserialize;
use serde_json::Value;

use self::parts::{Part, parts_of};
use super::job_report::report;
use super::library::Source;
use super::loaded::{Loaded, answer};
use super::message::message;
use super::model::Model;
use super::pipeline::pick;
use super::problem::Action;
use super::shared::Shared;
use crate::args;
use crate::nav::Page;
use crate::text::{count_plays, count_tracks, full_day};

/// The review of one year.
#[derive(Default, Deserialize)]
#[serde(default)]
pub struct Review {
    pub year: i32,
    /// All that have plays.
    pub years: Vec<i32>,
    /// Since when plays are known, or why there is nothing.
    pub note: String,
    /// What helps when there is nothing.
    pub action: Action,
    pub chapters: Vec<Chapter>,
}

#[derive(Clone, Deserialize)]
#[serde(from = "Raw")]
pub struct Chapter {
    id: String,
    pub title: String,
    /// All of it in one sentence.
    pub headline: String,
    /// Songs whose covers fit, the best first.
    pub files: Vec<String>,
    /// What is estimated or not known.
    pub note: String,
    /// What there is besides the headline: nothing for a chapter of a newer musicctl.
    pub parts: Vec<Part>,
}

#[derive(Default, Deserialize)]
#[serde(default)]
struct Raw {
    id: String,
    title: String,
    headline: String,
    data: Value,
    files: Vec<String>,
    note: String,
}

impl From<Raw> for Chapter {
    fn from(raw: Raw) -> Chapter {
        let Raw { id, title, headline, data, files, note } = raw;
        Chapter { parts: parts_of(&id, data), id, title, headline, files, note }
    }
}

impl Review {
    /// The most played songs that are in the library, up to 100.
    pub fn top_songs(&self) -> Vec<String> {
        let songs = self.chapters.iter().filter(|chapter| chapter.id == "songs").flat_map(|it| &it.parts);
        let rows = songs.flat_map(|part| match part {
            Part::Ranking(_, _, rows) => rows.as_slice(),
            _ => &[],
        });
        rows.filter_map(|row| row.file.clone()).collect()
    }
}

/// What was made with `wrapped --save`.
#[derive(Deserialize)]
struct Saved {
    playlist: String,
    songs: usize,
    missing: usize,
}

/// What an import found.
#[derive(Deserialize)]
struct Imported {
    added: usize,
    first: Option<String>,
}

#[derive(Default)]
pub struct Year {
    pub review: Loaded<Review>,
    /// The year that was asked for; `None`: this one.
    wanted: Option<i32>,
    /// The open chapter; the one after the last tells where earlier years come from.
    open: usize,
    /// Changes with each step, and the last one went back: for the movement.
    pub turned: (bool, bool),
}

/// The name of the job that brings in plays from a file of Spotify.
pub const IMPORT: &str = "Import plays from Spotify";

impl Year {
    /// Reads the review when it is not there. For every frame in which it is shown.
    pub fn read(&mut self, ui: &Ui<'_>, shared: &Shared) {
        if self.review.is_new() && !self.review.loading {
            let mut args = args!["wrapped"];
            args.extend(self.wanted.map(|year| year.to_string()));
            shared.read(ui, &mut self.review, |model| &mut model.year.review, args);
        }
    }

    /// Shows this year (`None`: the present one) from its beginning.
    pub fn choose(&mut self, year: Option<i32>) {
        (self.wanted, self.open) = (year, 0);
        self.review.reload();
    }

    fn chapters(&self) -> &[Chapter] {
        self.review.value.as_ref().map_or(&[], |review| &review.chapters)
    }

    /// The number of the open chapter: another year may have fewer.
    pub fn open(&self) -> usize {
        self.open.min(self.chapters().len())
    }

    /// `None` where it tells about earlier years.
    pub fn chapter(&self) -> Option<&Chapter> {
        self.chapters().get(self.open())
    }

    pub fn go_to(&mut self, chapter: usize) {
        let (here, there) = (self.open(), chapter.min(self.chapters().len()));
        if here != there {
            self.turned = (!self.turned.0, there < here);
            self.open = there;
        }
    }

    /// Goes to the chapter before or after this one.
    pub fn step(&mut self, back: bool) {
        let here = self.open();
        self.go_to(if back { here.saturating_sub(1) } else { here + 1 });
    }
}

impl Model {
    /// Shows the review of a year; `None` is the present one.
    pub fn open_year(&mut self, year: Option<i32>) {
        self.year.choose(year);
        self.page = Page::Year;
    }
}

impl Shared {
    /// Plays these songs, the most played first.
    pub fn play_most_played(&mut self, ui: &Ui<'_>, songs: &[String]) {
        let songs = pick(&Source::Library, songs);
        self.play(ui, args!["query", "--", format!("{songs} | sort plays | play --background")]);
    }

    /// Makes the playlist of the top songs of `year`, or brings it up to date.
    pub fn save_top_songs(&mut self, ui: &Ui<'_>, year: i32) {
        let title = save_title(year);
        let args = args!["wrapped", year.to_string(), "--only=songs", "--save"];
        self.start(ui, title.clone(), args, move |model, ui, result| {
            let saved = result.as_ref().ok().filter(|it| it.ok);
            let saved = saved.and_then(|it| serde_json::from_value::<Saved>(it.data["saved"].clone()).ok());
            let Some(Saved { playlist, songs, missing }) = saved else {
                report(model, ui, &title, result);
                return;
            };
            let toast = message(ui, format_args!("Saved {} as “{playlist}”", count_tracks(songs))).success();
            if missing > 0 {
                toast.description(format_args!("{missing} more are not in your library."));
            }
        });
    }

    /// Lets the user choose the file from Spotify, and adds the plays in it to the history.
    pub fn import_plays(&mut self, ui: &mut Ui<'_>) {
        let dialog =
            FileDialog::open_files().title("The file from Spotify").filter("Spotify", &["zip", "json"]);
        self.choose(ui, dialog, |model, ui, files| {
            let mut args = args!["history", "import", "--"];
            args.extend(files.iter().map(|file| file.to_string_lossy().into_owned()));
            model.shared.start(ui, IMPORT, args, |model, ui, result| {
                let Some(Imported { added, first }) = answer(result.clone()).value else {
                    report(model, ui, IMPORT, result);
                    return;
                };
                let toast = message(ui, format_args!("{} added", count_plays(added))).success();
                if let Some(first) = first.as_deref().and_then(|time| time.get(..10)) {
                    toast.description(format_args!("The oldest is from {}.", full_day(first)));
                }
                model.year.review.reload();
                model.stats.reload();
            });
        });
    }
}

/// The name of the job that saves the top songs of `year`.
pub fn save_title(year: i32) -> String {
    format!("Save the top songs of {year}")
}

/// The year that a card on Home shows on this day: this one in December, the last one in January.
pub fn season(today: cpui::Date) -> Option<i32> {
    match today.month() {
        12 => Some(today.year()),
        1 => Some(today.year() - 1),
        _ => None,
    }
}

#[cfg(test)]
mod tests {
    use cpui::Date;

    use super::*;

    #[test]
    fn home_shows_the_year_around_its_end() {
        let on = |year, month, day| season(Date::new(year, month, day).unwrap());
        assert_eq!([on(2026, 11, 30), on(2026, 12, 1), on(2026, 12, 31)], [None, Some(2026), Some(2026)]);
        assert_eq!([on(2027, 1, 1), on(2027, 1, 31), on(2027, 2, 1)], [Some(2026), Some(2026), None]);
    }
}
