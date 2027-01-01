//! What was played, and what is in the library.

mod habits;
mod library;
pub mod year;

use cpui::{IconName, Response, Ui};

use self::habits::habits;
use self::library::library;
use crate::components::header::header;
use crate::components::link_text::{Words, artist_words};
use crate::components::loaded::loaded_from_library;
use crate::components::menus::known::{Known, Thing};
use crate::components::shelf::shelves;
use crate::components::song_line::{Played, play_history};
use crate::components::stats::{Rank, StatsEvent, finding, ranking, records_shelf};
use crate::state::collections::Album;
use crate::state::covers::Covers;
use crate::state::dragging::Dragged;
use crate::state::filter::Filter;
use crate::state::library::Source;
use crate::state::loaded::Loaded;
use crate::state::shared::Shared;
use crate::state::statistics::{History, Overview, Play, Statistics};
use crate::state::tabs::StatsTab as Tab;
use crate::text::{bytes, count_plays, count_tracks, mebibytes};
use crate::theme::{size, space};

#[derive(Default)]
pub struct Stats;

impl Stats {
    pub fn show(&mut self, ui: &mut Ui<'_>, shared: &mut Shared, stats: &mut Statistics) {
        ui.row().w_fill().gap(space::SMALL).items_start().children(|ui| {
            ui.column().w_fill().children(|ui| header(ui, shared.here.back.as_deref(), "Statistics", ""));
            if ui.button("Your year").icon(IconName::Sparkle).outline().clicked() {
                shared.later(ui, |model, _| model.open_year(None));
            }
            if ui.button("Refresh").icon(IconName::Refresh).icon_only().ghost().tooltip("Refresh").clicked() {
                stats.reload();
            }
        });
        let tabs = [
            (Tab::Overview, "Most played"),
            (Tab::Habits, "Habits"),
            (Tab::Library, "Library"),
            (Tab::History, "Recently played"),
        ];
        ui.tabs(&mut shared.here.tabs.stats, &tabs).line();
        match shared.here.tabs.stats {
            Tab::Overview => stats.read_overview(ui, shared),
            Tab::Habits | Tab::Library => stats.read_sections(ui, shared),
            Tab::History => stats.read_history(ui, shared),
        }
        if let Some(event) = self.tab(ui, shared, stats) {
            on_stats(ui, shared, event);
        }
    }

    fn tab(&self, ui: &mut Ui<'_>, shared: &mut Shared, stats: &Statistics) -> Option<StatsEvent> {
        if shared.here.tabs.stats == Tab::History {
            return played(ui, shared, stats);
        }
        let reading = shared.reading.now(ui);
        let Shared { covers, playlists, likes, lyrics, here, .. } = shared;
        let known = Known { playlists: playlists.value.as_deref().unwrap_or_default(), likes, lyrics };
        let mut event = None;
        ui.key(here.tabs.stats as u8, |ui| {
            let (there, area) = shelves(ui, space::WIDE, |ui| match here.tabs.stats {
                Tab::Overview => {
                    loaded_from_library(ui, &stats.overview, reading, |ui, overview| {
                        event = most_played(ui, (covers, known), overview, &stats.albums);
                    });
                    stats.overview.value.is_some()
                }
                tab => {
                    loaded_from_library(ui, &stats.sections, reading, |ui, sections| {
                        event = if tab == Tab::Habits {
                            habits(ui, (covers, known), sections)
                        } else {
                            library(ui, sections, known)
                        };
                    });
                    stats.sections.value.is_some()
                }
            });
            if there {
                here.scrolled.keep(ui, &area);
            }
        });
        event
    }
}

/// What was played last: a list of its own, which builds only the rows on screen.
fn played(ui: &mut Ui<'_>, shared: &mut Shared, stats: &Statistics) -> Option<StatsEvent> {
    let mut event = None;
    let reading = shared.reading.now(ui);
    loaded_from_library(ui, &stats.history, reading, |ui, history| {
        let Shared { covers, playlists, likes, lyrics, here, .. } = &mut *shared;
        let known = Known { playlists: playlists.value.as_deref().unwrap_or_default(), likes, lyrics };
        let (asked, area) = recent(ui, (covers, known), history);
        event = asked;
        if let Some(area) = area {
            here.scrolled.keep(ui, &area);
        }
    });
    event
}

/// Does what was asked for in the statistics or in the overview of an artist.
pub fn on_stats(ui: &mut Ui<'_>, shared: &mut Shared, event: StatsEvent) {
    match event {
        StatsEvent::Open(source) => shared.later(ui, |model, ui| model.open(ui, source)),
        StatsEvent::Filter(filter) => {
            shared.later(ui, |model, ui| model.open_filtered(ui, Filter::written(filter)))
        }
        StatsEvent::Play(file) => shared.play_song(ui, &file),
        StatsEvent::Drag(picked) => shared.dragged = Some(Dragged::new(picked)),
        StatsEvent::Songs(picked, action) => {
            shared.later(ui, move |model, ui| model.on_songs(ui, &picked, action));
        }
        StatsEvent::PlayAll(source) => shared.play_source(ui, &source),
    }
}

/// `Artist - Title` as title and artist.
fn split(label: &str) -> (&str, &str) {
    label.split_once(" - ").map_or((label, ""), |(artist, title)| (title, artist))
}

/// What the menu of the song `label` in the file `file` is about.
fn song_thing(file: &str, label: &str) -> Thing {
    Thing::labelled(file.to_owned(), label)
}

/// How much there is of everything.
fn library_size(stats: &Overview) -> String {
    let size = bytes(mebibytes(stats.total_mib));
    let playlists = match stats.playlists.len() {
        1 => "1 playlist".to_owned(),
        n => format!("{n} playlists"),
    };
    format!("Your library: {} ({size}) in {playlists}.", count_tracks(stats.unique_tracks))
}

/// Albums in the row of those that were played most.
const RECORDS: usize = 8;

fn most_played(
    ui: &mut Ui<'_>,
    (covers, known): (&mut Covers, Known<'_>),
    stats: &Overview,
    albums: &Loaded<Vec<Album>>,
) -> Option<StatsEvent> {
    let library = library_size(stats);
    let Some(first) = stats.top_tracks.first() else {
        let hint = format!("Play something, and what you play most appears here. {library}");
        return finding(ui, None, "No plays are recorded yet", &[Words::plain(hint)]);
    };
    let (title, artist) = split(&first.track);
    let art = covers.song(ui, &first.track, size::COVER_SHELF);
    let plays = count_plays(stats.total_plays);
    let mut more = vec![Words::plain("By ")];
    more.extend(artist_words(artist, &[]));
    more.push(Words::plain(format!(", {} of {plays} in all. {library}", first.plays)));
    let sentence = format!("“{title}” is what you play most");
    let songs = top_songs(ui, covers, stats);
    let mut event = finding(ui, songs.first().map(|song| (&art, song, known)), &sentence, &more);
    let played = albums.value.iter().flatten().filter(|album| album.plays > 0);
    let records: Vec<_> = played.take(RECORDS).collect();
    if !records.is_empty() {
        let art = |ui: &Ui<'_>, file: &str| covers.track(ui, file, size::COVER_CARD);
        event = records_shelf(ui, "Records you keep coming back to", (&records, known), art).or(event);
    }
    let artists = top_artists(ui, covers, stats);
    ui.row().w_fill().gap(space::WIDE).items_start().children(|ui| {
        event = ranking(ui, "Songs", &songs, None, known).or(event.take());
        event = ranking(ui, "Artists", &artists, None, known).or(event.take());
    });
    event
}

fn top_songs(ui: &Ui<'_>, covers: &mut Covers, stats: &Overview) -> Vec<Rank> {
    stats
        .top_tracks
        .iter()
        .map(|top| {
            let (title, artist) = split(&top.track);
            let art = Some(covers.song(ui, &top.track, size::COVER_ROW));
            let play = top.file.clone().map(StatsEvent::Play);
            let about = artist_words(artist, &[]);
            let thing = top.file.as_ref().map(|file| song_thing(file, &top.track));
            Rank { art, play, about, thing, ..rank(title, top.plays, top.plays.to_string()) }
        })
        .collect()
}

fn top_artists(ui: &Ui<'_>, covers: &mut Covers, stats: &Overview) -> Vec<Rank> {
    stats
        .top_artists
        .iter()
        .map(|top| {
            let art = Some(covers.artist(ui, &top.artist, size::COVER_ROW));
            let source = Source::Artist(top.artist.clone());
            let (open, play) = (StatsEvent::Open(source.clone()), StatsEvent::PlayAll(source));
            let rank = rank(&top.artist, top.plays, top.plays.to_string());
            let thing = Some(Thing::artist(&top.artist));
            Rank { art, open: Some(open), play: Some(play), thing, ..rank }
        })
        .collect()
}

fn rank(name: &str, amount: usize, shown: String) -> Rank {
    Rank { name: name.to_owned(), amount: amount as f64, shown, ..Rank::default() }
}

/// The newest plays, and their area. The time is told to the minute.
fn recent(
    ui: &mut Ui<'_>,
    (covers, known): (&mut Covers, Known<'_>),
    history: &History,
) -> (Option<StatsEvent>, Option<Response>) {
    if history.plays.is_empty() {
        let hint = Words::plain("Play something, and it appears here.");
        return (finding(ui, None, "No plays are recorded yet", &[hint]), None);
    }
    let (event, area) = play_history(ui, history.plays.len(), known, |ui, i| {
        let Play { played_at, artist, title, file } = &history.plays[i];
        let when = played_at.get(..16).unwrap_or(played_at).replace('T', " ");
        let art = covers.song(ui, &format!("{artist} - {title}"), size::COVER_ROW);
        Played { art, title: title.clone(), artist: artist.clone(), file: file.clone(), when }
    });
    (event, Some(area))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn the_library_has_its_size_as_everywhere_else() {
        let of = |total_mib| library_size(&Overview { total_mib, ..Overview::default() });
        assert!(of(300.0).contains("(0.3 GB)") && of(50.0).contains("(50 MB)"), "{}", of(300.0));
        assert!(of(2048.0).contains("(2.0 GB)"));
    }
}
