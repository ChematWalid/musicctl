//! What was played, and what is in the library.

use cpui::{IconName, Ui};
use serde_json::Value;

use crate::components::header::header;
use crate::components::loaded::loaded;
use crate::components::stats::{Played, Rank, finding, play_history, ranking, shelf};
use crate::state::covers::Covers;
use crate::state::listening::Record;
use crate::state::loaded::Loaded;
use crate::state::shared::Shared;
use crate::state::statistics::{Group, History, Overview, Play, Sections, Statistics, Streaks};
use crate::text::{count_plays, count_tracks, words};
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
    /// `width` is that of the page.
    pub fn show(&mut self, ui: &mut Ui<'_>, shared: &mut Shared, stats: &mut Statistics, width: f32) {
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
        let covers = &mut shared.covers;
        if self.tab == Tab::History {
            // A list of its own, which builds only the rows on screen.
            loaded(ui, &stats.history, |ui, history| recent(ui, covers, history));
            return;
        }
        ui.key(self.tab as u8, |ui| {
            let page = ui.scroll().fill().gap(space::WIDE).py(space::SMALL).pr(space::LARGE);
            page.children(|ui| match self.tab {
                Tab::Overview => loaded(ui, &stats.overview, |ui, overview| {
                    most_played(ui, covers, overview, &stats.records, width);
                }),
                Tab::Habits => loaded(ui, &stats.sections, |ui, sections| habits(ui, covers, sections)),
                _ => loaded(ui, &stats.sections, library),
            });
        });
    }
}

/// `Artist - Title` as title and artist.
fn split(label: &str) -> (&str, &str) {
    label.split_once(" - ").map_or((label, ""), |(artist, title)| (title, artist))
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

/// `width` is that of the page.
fn most_played(
    ui: &mut Ui<'_>,
    covers: &mut Covers,
    stats: &Overview,
    records: &Loaded<Vec<Record>>,
    width: f32,
) {
    let library = library_size(stats);
    let Some(first) = stats.top_tracks.first() else {
        let hint = format!("Play something, and what you play most appears here. {library}");
        finding(ui, None, "No plays are recorded yet", &hint);
        return;
    };
    let (title, artist) = split(&first.track);
    let art = covers.song(ui, &first.track, size::COVER_SHELF);
    let plays = count_plays(stats.total_plays);
    let more = format!("By {artist}, {} of {plays} in all. {library}", first.plays);
    finding(ui, Some((&art, &first.track)), &format!("“{title}” is what you play most"), &more);
    if let Some(records) = records.value.as_ref().filter(|records| !records.is_empty()) {
        let art = |ui: &Ui<'_>, file: &str| covers.track(ui, file, size::COVER_SHELF);
        shelf(ui, "Records you keep coming back to", width, records, art);
    }
    rankings(ui, covers, stats);
}

/// The songs and the artists that were played most.
fn rankings(ui: &mut Ui<'_>, covers: &mut Covers, stats: &Overview) {
    let songs: Vec<_> = stats
        .top_tracks
        .iter()
        .map(|top| {
            let (title, artist) = split(&top.track);
            let art = Some(covers.song(ui, &top.track, size::COVER_ROW));
            rank(art, title, artist, top.plays, top.plays.to_string())
        })
        .collect();
    let artists: Vec<_> = stats
        .top_artists
        .iter()
        .map(|top| {
            let art = Some(covers.artist(ui, &top.artist, size::COVER_ROW));
            rank(art, &top.artist, "", top.plays, top.plays.to_string())
        })
        .collect();
    ui.row().w_fill().gap(space::WIDE).items_start().children(|ui| {
        ranking(ui, "Songs", &songs, None);
        ranking(ui, "Artists", &artists, None);
    });
}

fn rank(
    art: Option<crate::state::covers::Art>,
    name: &str,
    about: &str,
    amount: usize,
    shown: String,
) -> Rank {
    Rank { art, name: name.to_owned(), about: about.to_owned(), amount: amount as f64, shown }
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

fn habits(ui: &mut Ui<'_>, covers: &mut Covers, stats: &Sections) {
    let (sentence, more) = runs_of_days(&stats.streaks);
    finding(ui, None, &sentence, &more);
    let months: Vec<_> = stats
        .trends
        .iter()
        .rev()
        .map(|month| {
            let mostly = match month.top_artist.as_str() {
                "" => String::new(),
                artist => format!("mostly {artist}"),
            };
            rank(None, &month_name(&month.month), &mostly, month.plays, count_plays(month.plays))
        })
        .collect();
    ranking(ui, "Month by month", &months, None);
    let forgotten: Vec<_> = stats
        .forgotten
        .iter()
        .map(|song| {
            let (title, artist) = split(&song.label);
            let art = Some(covers.track(ui, &song.file, size::COVER_ROW));
            let last = song.last_played.get(..10).unwrap_or(&song.last_played);
            rank(art, title, artist, song.plays, format!("{}, last on {last}", count_plays(song.plays)))
        })
        .collect();
    if !forgotten.is_empty() {
        ranking(ui, "Played a lot once, not for half a year", &forgotten, None);
    }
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

fn library(ui: &mut Ui<'_>, stats: &Sections) {
    let named = |group: &Group, none: &str| {
        if group.name.is_empty() { none.to_owned() } else { group.name.clone() }
    };
    let groups = |groups: &[Group], none: &str| -> Vec<_> {
        let rank = |g| rank(None, &named(g, none), &count_plays(g.plays), g.tracks, count_tracks(g.tracks));
        groups.iter().map(rank).collect()
    };
    if let Some(first) = stats.genres.iter().find(|group| !group.name.is_empty()) {
        let sentence = format!("{} is your biggest genre", first.name);
        let more = format!("{}, played {} times.", count_tracks(first.tracks), first.plays);
        finding(ui, None, &sentence, &more);
    }
    ui.row().w_fill().gap(space::WIDE).items_start().children(|ui| {
        ranking(ui, "Genres", &groups(&stats.genres, "No genre"), None);
        ranking(ui, "Decades", &groups(&stats.decades, "No year"), None);
    });
    // Shares of all tracks, and lists of such shares.
    let share = |name: String, part: &Value| {
        let percent = part["percent"].as_f64()?;
        let tracks = count_tracks(part["tracks"].as_u64()? as usize);
        Some(Rank { art: None, name, about: tracks, amount: percent, shown: format!("{percent:.0}%") })
    };
    let complete: Vec<_> = stats.coverage.iter().filter_map(|(key, part)| share(words(key), part)).collect();
    let parts = |list: &str, key: &str| -> Vec<_> {
        let parts = stats.coverage.get(list).and_then(Value::as_array).map_or(&[][..], Vec::as_slice);
        parts.iter().filter_map(|part| share(part[key].as_str()?.to_owned(), part)).collect()
    };
    ui.row().w_fill().gap(space::WIDE).items_start().children(|ui| {
        ranking(ui, "Songs that have", &complete, Some(100.0));
        ui.column().w_fill().gap(space::WIDE).children(|ui| {
            ranking(ui, "File formats", &parts("formats", "format"), Some(100.0));
            ranking(ui, "Quality", &parts("bitrates", "kbps"), Some(100.0));
        });
    });
}

fn recent(ui: &mut Ui<'_>, covers: &mut Covers, history: &History) {
    if history.plays.is_empty() {
        finding(ui, None, "No plays are recorded yet", "Play something, and it appears here.");
        return;
    }
    play_history(ui, history.plays.len(), |ui, i| {
        let Play { played_at, artist, title } = &history.plays[i];
        // To the minute.
        let when = played_at.get(..16).unwrap_or(played_at).replace('T', " ");
        let art = covers.song(ui, &format!("{artist} - {title}"), size::COVER_ROW);
        Played { art, title: title.clone(), artist: artist.clone(), when }
    });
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
