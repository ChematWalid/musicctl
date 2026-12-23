//! What was played, and what is in the library.

mod library;

use cpui::{IconName, Response, Ui};

use self::library::library;
use crate::components::header::header;
use crate::components::link_text::{Words, artist_words};
use crate::components::loaded::loaded;
use crate::components::menus::known::{Known, Thing};
use crate::components::stats::{Played, Rank, StatsEvent, finding, play_history, ranking, shelf};
use crate::state::covers::Covers;
use crate::state::library::Source;
use crate::state::listening::Record;
use crate::state::loaded::Loaded;
use crate::state::picked::Named;
use crate::state::shared::Shared;
use crate::state::statistics::{History, Overview, Play, Sections, Statistics, Streaks};
use crate::text::{count_plays, count_tracks};
use crate::theme::{size, space};

#[derive(Default)]
pub struct Stats {
    tab: Tab,
}

#[derive(Clone, Copy, Default, PartialEq)]
enum Tab {
    #[default]
    Overview,
    Habits,
    Library,
    History,
}

impl Stats {
    pub fn show(&mut self, ui: &mut Ui<'_>, shared: &mut Shared, stats: &mut Statistics) {
        ui.row().w_fill().items_start().children(|ui| {
            ui.column().w_fill().children(|ui| header(ui, "Statistics", ""));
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
        ui.tabs(&mut self.tab, &tabs).line();
        match self.tab {
            Tab::Overview => stats.read_overview(ui, shared),
            Tab::Habits | Tab::Library => stats.read_sections(ui, shared),
            Tab::History => stats.read_history(ui, shared),
        }
        if let Some(event) = self.tab(ui, shared, stats) {
            on_stats(ui, shared, event);
        }
    }

    fn tab(&self, ui: &mut Ui<'_>, shared: &mut Shared, stats: &Statistics) -> Option<StatsEvent> {
        if self.tab == Tab::History {
            return played(ui, shared, stats);
        }
        let Shared { covers, playlists, likes, scrolled, .. } = shared;
        let known = Known { playlists: playlists.value.as_deref().unwrap_or_default(), likes };
        let mut event = None;
        ui.key(self.tab as u8, |ui| {
            let page = ui.scroll().fill().gap(space::WIDE).py(space::SMALL).pr(space::LARGE);
            let (there, area) = page.children_with_response(|ui| match self.tab {
                Tab::Overview => {
                    loaded(ui, &stats.overview, |ui, overview| {
                        event = most_played(ui, (covers, known), overview, &stats.records, width);
                    });
                    stats.overview.value.is_some()
                }
                tab => {
                    loaded(ui, &stats.sections, |ui, sections| {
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
                scrolled.keep(ui, &area);
            }
        });
        event
    }
}

/// What was played last: a list of its own, which builds only the rows on screen.
fn played(ui: &mut Ui<'_>, shared: &mut Shared, stats: &Statistics) -> Option<StatsEvent> {
    let mut event = None;
    loaded(ui, &stats.history, |ui, history| {
        let Shared { covers, playlists, likes, scrolled, .. } = &mut *shared;
        let known = Known { playlists: playlists.value.as_deref().unwrap_or_default(), likes };
        let (asked, area) = recent(ui, (covers, known), history);
        event = asked;
        if let Some(area) = area {
            scrolled.keep(ui, &area);
        }
    });
    event
}

/// Does what was asked for in the statistics or in the overview of an artist.
pub fn on_stats(ui: &mut Ui<'_>, shared: &mut Shared, event: StatsEvent) {
    match event {
        StatsEvent::Open(source) => shared.later(ui, |model, ui| model.open(ui, source)),
        StatsEvent::Filter(filter) => shared.later(ui, |model, ui| model.open_filtered(ui, filter)),
        StatsEvent::Play(file) => shared.play_song(ui, &file),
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
    let (title, artist) = split(label);
    let song = Named { file: file.to_owned(), label: label.to_owned(), title: title.to_owned() };
    Thing::Song { song, artist: artist.to_owned() }
}

/// How much there is of everything.
fn library_size(stats: &Overview) -> String {
    let size = stats.total_mib / 1024.0;
    let size = if size < 1.0 { format!("{:.0} MiB", stats.total_mib) } else { format!("{size:.1} GiB") };
    let playlists = match stats.playlists.len() {
        1 => "1 playlist".to_owned(),
        n => format!("{n} playlists"),
    };
    format!("Your library: {} ({size}) in {playlists}.", count_tracks(stats.unique_tracks))
}

fn most_played(
    ui: &mut Ui<'_>,
    (covers, known): (&mut Covers, Known<'_>),
    stats: &Overview,
    records: &Loaded<Vec<Record>>,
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
    let mut event = finding(ui, Some((&art, &first.track)), &sentence, &more);
    if let Some(records) = records.value.as_ref().filter(|records| !records.is_empty()) {
        let art = |ui: &Ui<'_>, file: &str| covers.track(ui, file, size::COVER_SHELF);
        event = shelf(ui, "Records you keep coming back to", width, (records, known), art).or(event);
    }
    let (songs, artists) = (top_songs(ui, covers, stats), top_artists(ui, covers, stats));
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

/// On how many days in a row music was played: the sentence, and more about it.
fn runs_of_days(streaks: &Streaks) -> (String, String) {
    let days = |n: usize| if n == 1 { "1 day".to_owned() } else { format!("{n} days") };
    let sentence = match streaks.current {
        _ if streaks.active_days == 0 => "No plays are recorded yet".to_owned(),
        0 => format!("Your longest run was {} of music in a row", days(streaks.longest)),
        n if n == streaks.longest => format!("{} of music in a row, your longest run so far", days(n)),
        n => format!("{} of music in a row", days(n)),
    };
    let mut more = format!("You played music on {} in all.", days(streaks.active_days));
    if let (Some(from), Some(to)) = (&streaks.longest_from, &streaks.longest_to)
        && streaks.longest > streaks.current
    {
        more += &format!(" Your longest run had {}, from {from} to {to}.", days(streaks.longest));
    }
    (sentence, more)
}

fn habits(
    ui: &mut Ui<'_>,
    (covers, known): (&mut Covers, Known<'_>),
    stats: &Sections,
) -> Option<StatsEvent> {
    let (sentence, more) = runs_of_days(&stats.streaks);
    finding(ui, None, &sentence, &[Words::plain(more)]);
    let months: Vec<_> = stats
        .trends
        .iter()
        .rev()
        .map(|month| {
            let mut about = artist_words(&month.top_artist, &[]);
            if !about.is_empty() {
                about.insert(0, Words::plain("mostly "));
            }
            Rank { about, ..rank(&month_name(&month.month), month.plays, count_plays(month.plays)) }
        })
        .collect();
    let mut event = ranking(ui, "Month by month", &months, None, known);
    let forgotten: Vec<_> = stats
        .forgotten
        .iter()
        .map(|song| {
            let (title, artist) = split(&song.label);
            let art = Some(covers.track(ui, &song.file, size::COVER_ROW));
            let last = song.last_played.get(..10).unwrap_or(&song.last_played);
            let shown = format!("{}, last on {last}", count_plays(song.plays));
            let play = Some(StatsEvent::Play(song.file.clone()));
            let thing = Some(song_thing(&song.file, &song.label));
            Rank { art, play, about: artist_words(artist, &[]), thing, ..rank(title, song.plays, shown) }
        })
        .collect();
    if !forgotten.is_empty() {
        event = ranking(ui, "Played a lot once, not for half a year", &forgotten, None, known).or(event);
    }
    event
}

/// `2026-01` as "January 2026".
fn month_name(month: &str) -> String {
    const NAMES: [&str; 12] = [
        "January",
        "February",
        "March",
        "April",
        "May",
        "June",
        "July",
        "August",
        "September",
        "October",
        "November",
        "December",
    ];
    let parts = month.split_once('-').and_then(|(year, n)| Some((year, n.parse::<usize>().ok()?)));
    match parts.and_then(|(year, n)| Some((year, NAMES.get(n.checked_sub(1)?)?))) {
        Some((year, name)) => format!("{name} {year}"),
        None => month.to_owned(),
    }
}

/// The newest plays, and their area.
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
        // To the minute.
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
    fn months_have_names() {
        assert_eq!(
            ["2026-01", "2025-12", "2025-13", "?"].map(month_name)[..3],
            ["January 2026", "December 2025", "2025-13"]
        );
    }
}
