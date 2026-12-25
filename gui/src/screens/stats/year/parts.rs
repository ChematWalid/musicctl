//! How each kind of content of a chapter looks.

use cpui::Ui;

use super::super::library::of_genre;
use super::super::{rank, song_thing};
use crate::components::bar_chart::{Bar, bar_chart};
use crate::components::link_text::{Words, artist_words};
use crate::components::menus::known::{Known, Thing};
use crate::components::song_line::SongLine;
use crate::components::stats::{Rank, StatsEvent, ranking};
use crate::state::covers::{Art, Covers};
use crate::state::library::Source;
use crate::state::year::parts::{Kind, Month, Part, Row};
use crate::text::{count_plays, month_name, short_time};
use crate::theme::{DISPLAY, growth, size, space, text, track_row};

const WEEKDAYS: [&str; 7] = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"];

/// Rows of a ranking on the page.
const SHOWN: usize = 5;

/// Two rankings are beside each other where there is room.
pub fn show(
    ui: &mut Ui<'_>,
    (covers, known): (&mut Covers, Known<'_>),
    parts: &[Part],
) -> Option<StatsEvent> {
    let mut event = None;
    for (i, part) in parts.iter().enumerate().filter(|(_, part)| !matches!(part, Part::Ranking(..))) {
        event = ui.key(i, |ui| one(ui, (covers, known), part)).or(event.take());
    }
    let rankings = parts.iter().filter(|part| matches!(part, Part::Ranking(..))).count();
    beside(ui, |ui| {
        for (i, part) in parts.iter().enumerate() {
            let Part::Ranking(title, kind, rows) = part else { continue };
            let rows = rows.iter().take(SHOWN);
            let ranks: Vec<_> = rows.map(|row| rank_of(ui, covers, *kind, row, rankings == 1)).collect();
            event = ui.key(i, |ui| ranking(ui, title, &ranks, None, known)).or(event.take());
        }
    });
    event
}

/// Columns, or in a narrow window all below each other.
fn beside(ui: &mut Ui<'_>, content: impl FnOnce(&mut Ui<'_>)) {
    if ui.window_size().0 / growth(&ui.theme()) < size::YEAR_WIDE_FROM {
        ui.column().w_fill().gap(space::LARGE).children(content);
    } else {
        ui.row().w_fill().gap(space::WIDE).items_start().children(content);
    }
}

fn one(ui: &mut Ui<'_>, about: (&mut Covers, Known<'_>), part: &Part) -> Option<StatsEvent> {
    match part {
        Part::Number(value, what) => number(ui, value, what),
        Part::Fact(fact) => drop(ui.text(fact).w_fill()),
        Part::Clock(hours, weekdays) => clock(ui, hours, weekdays),
        Part::Song(song) => return song_line(ui, about, song, ""),
        Part::Months(months) => return by_month(ui, about, months),
        Part::Decades(decades) => {
            let bar = |name: String, plays| Bar { label: name.clone(), name, plays };
            let bars: Vec<_> = decades.iter().map(|it| bar(format!("{}s", it.decade), it.plays)).collect();
            bar_chart(ui, "Decades", &bars);
        }
        Part::Ranking(..) => {}
    }
    None
}

fn number(ui: &mut Ui<'_>, value: &str, what: &str) {
    let low = ui.window_size().1 < size::ROOMY_FROM;
    let size = if low { text::NUMBER_LOW } else { text::NUMBER };
    ui.row().w_fill().gap(space::MEDIUM).items_baseline().children(|ui| {
        let accent = ui.theme().accent;
        ui.text(value).font(DISPLAY).font_bold().text_size(size).line_height(size).text_color(accent);
        ui.text(what).font(DISPLAY).text_size(text::SUBTITLE);
    });
}

fn clock(ui: &mut Ui<'_>, hours: &[u64], weekdays: &[u64]) {
    let hours = hours.iter().enumerate().map(|(hour, &plays)| Bar {
        label: if hour % 6 == 0 { hour.to_string() } else { String::new() },
        name: format!("{hour}:00"),
        plays,
    });
    bar_chart(ui, "Hours", &hours.collect::<Vec<_>>());
    let days = WEEKDAYS.iter().zip(weekdays);
    let days = days.map(|(name, &plays)| Bar { label: name[..3].into(), name: (*name).into(), plays });
    ui.key("weekdays", |ui| bar_chart(ui, "Weekdays", &days.collect::<Vec<_>>()));
}

/// The plays of each month, and its song. They go down the first column, then the second.
fn by_month(
    ui: &mut Ui<'_>,
    (covers, known): (&mut Covers, Known<'_>),
    months: &[Month],
) -> Option<StatsEvent> {
    let name = |month: &Month| month_name(month.month).unwrap_or_default();
    let bar = |month: &Month| Bar {
        label: name(month).chars().take(3).collect(),
        name: name(month).to_owned(),
        plays: month.plays,
    };
    bar_chart(ui, "Months", &months.iter().map(bar).collect::<Vec<_>>());
    let mut event = None;
    beside(ui, |ui| {
        for half in months.chunks(months.len().div_ceil(2).max(1)) {
            ui.column().w_fill().children(|ui| {
                for month in half {
                    let asked =
                        ui.key(month.month, |ui| song_line(ui, (covers, known), &month.song, name(month)));
                    event = asked.or(event.take());
                }
            });
        }
    });
    event
}

/// One song, with `more` at its end.
fn song_line(
    ui: &mut Ui<'_>,
    (covers, known): (&mut Covers, Known<'_>),
    song: &Row,
    more: &str,
) -> Option<StatsEvent> {
    let art = art_of(ui, covers, song);
    let file = song.file.as_deref();
    let line = SongLine { art: &art, title: &song.title, artist: &song.artist, file };
    let height = track_row(&ui.theme());
    ui.column()
        .w_fill()
        .h(height)
        .children(|ui| line.show(ui, known, |ui| drop(ui.text(more).muted().text_sm())))
}

fn art_of(ui: &Ui<'_>, covers: &mut Covers, row: &Row) -> Art {
    let file = row.file.as_deref();
    file.map_or(Art::None, |file| covers.track(ui, file, size::COVER_ROW))
}

/// `full`: there is room for the time too.
fn rank_of(ui: &Ui<'_>, covers: &mut Covers, kind: Kind, row: &Row, full: bool) -> Rank {
    let name = if kind == Kind::Song { &row.title } else { &row.name };
    let plays = count_plays(row.plays);
    let shown = if full { format!("{plays}, {}", short_time(row.seconds)) } else { plays };
    let art = (kind != Kind::Playlist).then(|| art_of(ui, covers, row));
    let more = row.more();
    let about = if more.is_empty() { artist_words(&row.artist, &[]) } else { vec![Words::plain(more)] };
    let rank = Rank { art, about, ..rank(name, row.plays, shown) };
    if row.is_there(kind) { usable(rank, kind, row) } else { rank }
}

/// `rank` with what can be done with it.
fn usable(rank: Rank, kind: Kind, row: &Row) -> Rank {
    let source = match kind {
        Kind::Song => {
            let file = row.file.clone().unwrap_or_default();
            let thing = song_thing(&file, &format!("{} - {}", row.artist, row.title));
            return Rank { play: Some(StatsEvent::Play(file)), thing: Some(thing), ..rank };
        }
        Kind::Genre => return Rank { open: Some(StatsEvent::Filter(of_genre(&row.name))), ..rank },
        Kind::Playlist => {
            return Rank { open: Some(StatsEvent::Open(Source::Playlist(row.name.clone()))), ..rank };
        }
        Kind::Artist => Source::Artist(row.name.clone()),
        Kind::Album => Source::Album { artist: row.artist.clone(), album: row.name.clone() },
    };
    let thing = Thing::All { source: source.clone(), artist: row.artist.clone() };
    let (open, play) = (StatsEvent::Open(source.clone()), StatsEvent::PlayAll(source));
    Rank { open: Some(open), play: Some(play), thing: Some(thing), ..rank }
}

/// What the large cover of a chapter does, and what it says of that: it opens what the chapter is about, or
/// plays its song `file`. The menu is of that too.
pub fn hero_of(parts: &[Part], file: &str) -> (StatsEvent, String, Option<Thing>) {
    let first = parts.iter().find_map(|part| match part {
        Part::Ranking(_, kind, rows) if *kind != Kind::Song => {
            rows.first().filter(|row| row.is_there(*kind)).zip(Some(*kind))
        }
        _ => None,
    });
    if let Some((row, kind)) = first
        && let Rank { open: Some(open), thing, .. } = usable(Rank::default(), kind, row)
    {
        return (open, format!("Open {}", row.name), thing);
    }
    let label = file.rsplit_once('.').map_or(file, |(name, _)| name);
    (StatsEvent::Play(file.to_owned()), format!("Play {label}"), Some(song_thing(file, label)))
}
