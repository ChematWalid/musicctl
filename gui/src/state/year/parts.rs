//! What each chapter of the year shows besides its headline: which kinds of content, by the id of the chapter.

use serde::Deserialize;
use serde::de::DeserializeOwned;
use serde_json::Value;

use crate::text::{count_plays, full_day, grouped, month_name};

/// One kind of content. A chapter has some of them, below each other.
#[derive(Clone, Debug, PartialEq)]
pub enum Part {
    /// A large number, and what it counts.
    Number(String, String),
    /// A sentence.
    Fact(String),
    Song(Row),
    /// What was played most. The title may be empty. The command has up to 100 songs.
    Ranking(&'static str, Kind, Vec<Row>),
    /// Plays of each hour, and of each weekday from Monday.
    Clock(Vec<u64>, Vec<u64>),
    Months(Vec<Month>),
    Decades(Vec<Decade>),
}

/// What the rows of a ranking are.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Kind {
    Song,
    Artist,
    Album,
    Genre,
    Playlist,
}

#[derive(Clone, Debug, Default, PartialEq, Deserialize)]
#[serde(default)]
pub struct Row {
    /// Of a song or an album.
    pub artist: String,
    /// Of a song.
    pub title: String,
    /// Of anything else.
    pub name: String,
    pub plays: usize,
    pub seconds: u64,
    /// A song in the library; `None`: the library has nothing of it.
    pub file: Option<String>,
    /// A playlist that was not deleted.
    exists: bool,
    first_played: Option<String>,
    /// The best one of an artist, from 1.
    month: Option<usize>,
    silent_days: Option<u64>,
    back_on: Option<String>,
}

impl Row {
    /// What else there is to say about it.
    pub fn more(&self) -> String {
        let best = self.month.and_then(month_name).map(|month| format!("most in {month}"));
        let first = self.first_played.as_deref().and_then(|time| time.get(..10));
        let first = first.map(|day| format!("first on {}", full_day(day)));
        let back = self.back_on.as_deref().zip(self.silent_days);
        let back = back.map(|(day, silent)| format!("back on {} after {silent} days", full_day(day)));
        [best, first, back].into_iter().flatten().collect::<Vec<_>>().join(", ")
    }

    /// Whether there is something to open or play.
    pub fn is_there(&self, kind: Kind) -> bool {
        if kind == Kind::Playlist { self.exists } else { self.file.is_some() }
    }
}

#[derive(Clone, Debug, PartialEq, Deserialize)]
pub struct Month {
    /// From 1.
    pub month: usize,
    pub plays: u64,
    pub song: Row,
}

#[derive(Clone, Debug, PartialEq, Deserialize)]
pub struct Decade {
    pub decade: u32,
    pub plays: u64,
}

type Read = fn(Value) -> serde_json::Result<Vec<Part>>;

/// What the chapters consist of. For another one, add a line.
const CHAPTERS: [(&str, Read); 15] = [
    ("time", time),
    ("first", |data| Ok(vec![Part::Song(read(data)?)])),
    ("songs", |data| top(data, Kind::Song)),
    ("artists", |data| top(data, Kind::Artist)),
    ("albums", |data| top(data, Kind::Album)),
    ("genres", |data| top(data, Kind::Genre)),
    ("playlists", |data| top(data, Kind::Playlist)),
    ("discoveries", discoveries),
    ("loyal", loyal),
    ("day", day),
    ("repeat", repeat),
    ("clock", clock),
    ("streak", streak),
    ("months", |data| Ok(vec![Part::Months(field(&data, "months")?)])),
    ("decades", decades),
];

/// The content of the chapter `id`: nothing if it is not known here, or is not as it should be.
pub fn parts_of(id: &str, data: Value) -> Vec<Part> {
    let Some((_, read)) = CHAPTERS.iter().find(|(known, _)| *known == id) else { return Vec::new() };
    read(data).unwrap_or_else(|error| {
        eprintln!("musicctl-gui: only the headline of “{id}”: {error}");
        Vec::new()
    })
}

fn read<T: DeserializeOwned>(data: Value) -> serde_json::Result<T> {
    serde_json::from_value(data)
}

fn field<T: DeserializeOwned>(data: &Value, name: &str) -> serde_json::Result<T> {
    read(data[name].clone())
}

fn ranking(data: &Value, name: &str, title: &'static str, kind: Kind) -> serde_json::Result<Part> {
    Ok(Part::Ranking(title, kind, field(data, name)?))
}

fn top(data: Value, kind: Kind) -> serde_json::Result<Vec<Part>> {
    Ok(vec![ranking(&data, "top", "", kind)?])
}

fn number(value: u64, what: &str) -> Part {
    Part::Number(grouped(value), what.to_owned())
}

fn time(data: Value) -> serde_json::Result<Vec<Part>> {
    #[derive(Deserialize)]
    struct Before {
        year: i32,
        plays: usize,
        seconds: u64,
    }
    let seconds: u64 = field(&data, "seconds")?;
    let mut parts = vec![number(seconds / 60, "minutes of music")];
    if let Some(before) = field::<Option<Before>>(&data, "before")? {
        let (minutes, plays) = (grouped(before.seconds / 60), count_plays(before.plays));
        parts.push(Part::Fact(format!("In the same part of {}: {minutes} minutes, {plays}.", before.year)));
    }
    Ok(parts)
}

fn discoveries(data: Value) -> serde_json::Result<Vec<Part>> {
    let share = |name| field::<f64>(&data, name).map(|part| part * 100.0);
    let (songs, artists) = (share("share_of_songs")?, share("share_of_artists")?);
    Ok(vec![
        Part::Fact(format!("{songs:.0}% of the songs and {artists:.0}% of the artists were new to you.")),
        ranking(&data, "artists", "Artists", Kind::Artist)?,
        ranking(&data, "songs", "Songs", Kind::Song)?,
    ])
}

fn loyal(data: Value) -> serde_json::Result<Vec<Part>> {
    let mut parts = vec![
        ranking(&data, "always", "In every year", Kind::Artist)?,
        ranking(&data, "comebacks", "Back again", Kind::Artist)?,
    ];
    parts.retain(|part| !matches!(part, Part::Ranking(_, _, rows) if rows.is_empty()));
    Ok(parts)
}

fn day(data: Value) -> serde_json::Result<Vec<Part>> {
    Ok(vec![number(field(&data, "plays")?, "plays in one day"), ranking(&data, "top", "", Kind::Song)?])
}

fn repeat(data: Value) -> serde_json::Result<Vec<Part>> {
    let more = data["at_least"] == true;
    let song: Row = read(data)?;
    let what = if more { "times in one day, or more" } else { "times in one day" };
    Ok(vec![number(song.plays as u64, what), Part::Song(song)])
}

fn clock(data: Value) -> serde_json::Result<Vec<Part>> {
    Ok(vec![Part::Clock(field(&data, "hours")?, field(&data, "weekdays")?)])
}

fn streak(data: Value) -> serde_json::Result<Vec<Part>> {
    Ok(vec![number(field(&data, "days")?, "days in a row")])
}

fn decades(data: Value) -> serde_json::Result<Vec<Part>> {
    let age: u64 = field(&data, "age")?;
    Ok(vec![number(age, "is your listening age"), Part::Decades(field(&data, "decades")?)])
}

#[cfg(test)]
mod tests {
    use serde_json::json;

    use super::*;
    use crate::state::year::Review;

    #[test]
    fn every_chapter_that_musicctl_tells_has_content() {
        let review: Review = serde_json::from_str(include_str!("../../app/tests/year.json")).unwrap();
        assert_eq!(review.chapters.len(), 14);
        for chapter in &review.chapters {
            assert!(!chapter.parts.is_empty(), "{}", chapter.title);
        }
    }

    #[test]
    fn a_chapter_that_is_not_known_or_broken_has_only_its_headline() {
        assert_eq!(parts_of("weather", json!({"rain": 1})), []);
        assert_eq!(parts_of("clock", json!({"hours": "many"})), []);
    }

    #[test]
    fn numbers_say_what_they_count() {
        let once = |at_least| json!({"artist": "A", "title": "B", "plays": 1234, "at_least": at_least});
        let said = |data| match &parts_of("repeat", data)[0] {
            Part::Number(value, what) => format!("{value} {what}"),
            other => panic!("{other:?}"),
        };
        assert_eq!(said(once(false)), "1,234 times in one day");
        assert_eq!(said(once(true)), "1,234 times in one day, or more");
        let days = parts_of("streak", json!({"days": 17}));
        assert_eq!(days, [Part::Number("17".into(), "days in a row".into())]);
        let time = parts_of("time", json!({"seconds": 3700, "before": null}));
        assert_eq!(time, [Part::Number("61".into(), "minutes of music".into())]);
    }
}
