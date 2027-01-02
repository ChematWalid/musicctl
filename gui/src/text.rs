//! Values as people read them.

use std::time::{SystemTime, UNIX_EPOCH};

use cpui::{Date, Locale};
use serde_json::Value;

/// What is said and pressed wherever the GUI has to start again.
pub const RESTARTS: &str = "The GUI closes and opens again. Music that plays goes on.";
pub const RESTART: &str = "Restart now";

const WEEKDAYS: [&str; 7] = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"];

/// `name`, cut after `most` letters: for controls that do not cut what they show.
pub fn shortened(name: &str, most: usize) -> String {
    match name.char_indices().nth(most) {
        Some((end, _)) => format!("{}…", &name[..end]),
        None => name.to_owned(),
    }
}

/// `2,168`
pub fn grouped(count: u64) -> String {
    let digits = count.to_string();
    let mut text = String::new();
    for (i, digit) in digits.chars().enumerate() {
        if i > 0 && (digits.len() - i).is_multiple_of(3) {
            text.push(',');
        }
        text.push(digit);
    }
    text
}

/// `1 problem`, `35 problems`.
pub fn count(number: usize, noun: &str) -> String {
    format!("{} {noun}{}", grouped(number as u64), if number == 1 { "" } else { "s" })
}

pub fn count_playlists(number: usize) -> String {
    count(number, "playlist")
}

pub fn count_tracks(number: usize) -> String {
    count(number, "song")
}

pub fn count_plays(number: usize) -> String {
    count(number, "play")
}

/// A long time, in words: "1 hour 5 min".
pub fn long_time(seconds: u64) -> String {
    match (seconds / 3600, seconds / 60 % 60) {
        (0, 0) => format!("{seconds} s"),
        (0, minutes) => format!("{minutes} min"),
        (1, 0) => "1 hour".to_owned(),
        (1, minutes) => format!("1 hour {minutes} min"),
        (hours, minutes) if hours >= 24 || minutes == 0 => format!("{hours} hours"),
        (hours, minutes) => format!("{hours} hours {minutes} min"),
    }
}

/// The same where there is little room: "1 h 5 min".
pub fn short_time(seconds: u64) -> String {
    match (seconds / 3600, seconds / 60 % 60) {
        (0, 0) => format!("{seconds} s"),
        (0, minutes) => format!("{minutes} min"),
        (hours, 0) => format!("{hours} h"),
        (hours, minutes) => format!("{hours} h {minutes} min"),
    }
}

/// `2026-12-14` as "Monday 14 December"; anything else as it is.
pub fn long_day(day: &str) -> String {
    let mut parts = day.split('-').map(str::parse::<u16>);
    let mut next = || parts.next().and_then(Result::ok);
    let date = next().zip(next()).zip(next()).and_then(|((year, month), day)| {
        Date::new(year.into(), month.try_into().ok()?, day.try_into().ok()?)
    });
    date.map_or_else(
        || day.to_owned(),
        |date| day_title(WEEKDAYS[usize::from(date.weekday())], day, &Locale::en().months),
    )
}

/// The name of a month, counted from 1.
pub fn month_name(month: usize) -> Option<&'static str> {
    Locale::en().months.get(month.checked_sub(1)?).copied()
}

/// `2026-12-14` as "14 December 2026"; anything else as it is.
pub fn full_day(day: &str) -> String {
    let parts: Vec<_> = day.split('-').filter_map(|part| part.parse::<usize>().ok()).collect();
    match parts[..] {
        [year, month, date] => month_name(month).map(|month| format!("{date} {month} {year}")),
        _ => None,
    }
    .unwrap_or_else(|| day.to_owned())
}

/// So many MiB as bytes, for [`bytes`].
pub fn mebibytes(count: f64) -> u64 {
    (count * f64::from(1 << 20)) as u64
}

/// The size of files, as Tarab writes it: "1.5 GB".
pub fn bytes(size: u64) -> String {
    let (size, mega) = (size as f64, f64::from(1 << 20));
    let giga = mega * 1024.0;
    if size >= giga / 10.0 {
        format!("{:.1} GB", size / giga)
    } else {
        format!("{:.0} MB", (size / mega).ceil())
    }
}

/// Minutes and seconds.
pub fn clock(seconds: f64) -> String {
    let seconds = seconds.max(0.0) as u64;
    match seconds / 3600 {
        0 => format!("{}:{:02}", seconds / 60, seconds % 60),
        hours => format!("{hours}:{:02}:{:02}", seconds / 60 % 60, seconds % 60),
    }
}

/// Seconds since 1970, now.
pub fn now() -> f64 {
    SystemTime::now().duration_since(UNIX_EPOCH).map_or(0.0, |passed| passed.as_secs_f64())
}

/// Seconds since 1970 of an ISO 8601 time with offset, as Python writes it.
///
/// Days count from 1970-01-01, with years that begin in March, so that a leap day is their last.
pub fn unix_time(iso: &str) -> Option<f64> {
    let (date, time) = iso.split_once('T')?;
    let at = time.find(['+', '-', 'Z'])?;
    let (time, offset) = time.split_at(at);
    let seconds = |text: &str| {
        let parts = text.split(':').map(|part| part.parse::<f64>().ok());
        parts.zip([3600.0, 60.0, 1.0]).try_fold(0.0, |sum, (part, unit)| Some(sum + part? * unit))
    };
    let offset = match offset.split_at(1) {
        ("+", offset) => seconds(offset)?,
        ("-", offset) => -seconds(offset)?,
        _ => 0.0,
    };
    let mut date = date.split('-').map(|part| part.parse::<i64>().ok());
    let (year, month, day) = (date.next()??, date.next()??, date.next()??);
    let (year, month) = if month > 2 { (year, month - 3) } else { (year - 1, month + 9) };
    let days = year * 365 + year / 4 - year / 100 + year / 400 + (month * 153 + 2) / 5 + day - 719_469;
    Some(days as f64 * 86_400.0 + seconds(time)? - offset)
}

/// How long ago something was; `None` after a week, when its date says more.
pub fn ago(seconds: f64) -> Option<String> {
    let count = |n: f64, unit: &str| {
        let n = n as u64;
        Some(format!("{n} {unit}{} ago", if n == 1 { "" } else { "s" }))
    };
    match seconds {
        s if s < 60.0 => Some("just now".into()),
        s if s < 3_600.0 => count(s / 60.0, "minute"),
        s if s < 86_400.0 => count(s / 3_600.0, "hour"),
        s if s < 7.0 * 86_400.0 => count(s / 86_400.0, "day"),
        _ => None,
    }
}

/// The date of a time in seconds since 1970.
/// shortcut: in UTC, so near midnight it is the day before or after; needs a time zone library.
///
/// Years begin in March, so that a leap day is their last.
pub fn date(time: f64) -> String {
    let days = (time / 86_400.0).floor() as i64 + 719_468;
    let era = days.div_euclid(146_097);
    let day = days.rem_euclid(146_097);
    let year = (day - day / 1_460 + day / 36_524 - day / 146_096) / 365;
    let day = day - (365 * year + year / 4 - year / 100);
    let month = (5 * day + 2) / 153;
    let day = day - (153 * month + 2) / 5 + 1;
    let (year, month) = if month < 10 { (year, month + 3) } else { (year + 1, month - 9) };
    format!("{:04}-{month:02}-{day:02}", era * 400 + year)
}

/// `2026-12-31` as "Thursday 31 December"; `months` begin with January.
pub fn day_title(weekday: &str, date: &str, months: &[&str; 12]) -> String {
    let mut parts = date.split('-').skip(1).map(|part| part.parse::<usize>().ok());
    let month = parts.next().flatten().and_then(|month| months.get(month.checked_sub(1)?));
    match (month, parts.next().flatten()) {
        (Some(month), Some(day)) => format!("{weekday} {day} {month}"),
        _ => format!("{weekday} {date}"),
    }
}

/// How long something took.
pub fn took(seconds: f64) -> String {
    let whole = seconds.round() as u64;
    match whole {
        0 => "less than a second".into(),
        1..60 => format!("{whole} s"),
        60..3_600 => format!("{} min {} s", whole / 60, whole % 60),
        _ => format!("{} h {} min", whole / 3_600, whole / 60 % 60),
    }
}

/// A value that fits in a line; `None` for lists, objects and nothing.
pub fn scalar(value: &Value) -> Option<String> {
    match value {
        Value::Bool(yes) => Some(if *yes { "Yes" } else { "No" }.into()),
        Value::Number(n) => Some(n.to_string()),
        Value::String(text) if text.is_empty() => None,
        Value::String(text) => Some(text.clone()),
        _ => None,
    }
}

/// `failed_downloads` as "Failed downloads", and tracks as songs. Names of playlists and files stay as they are.
///
/// `unique_tracks` counts each file once.
pub fn words(key: &str) -> String {
    match key {
        "total_mib" => return "Size in MB".into(),
        "tracks_dir" => return "Folder".into(),
        "unique_tracks" => return "Songs".into(),
        "history_source" => return "Plays recorded by".into(),
        "current" => return "Days in a row, now".into(),
        "longest" => return "Most days in a row".into(),
        "longest_from" => return "Most days, from".into(),
        "longest_to" => return "Most days, to".into(),
        _ => {}
    }
    if !key.chars().all(|c| c.is_ascii_lowercase() || c == '_') {
        return key.to_owned();
    }
    capital(&key.replace("track", "song").replace('_', " "))
}

/// `text` with a capital first letter.
pub fn capital(text: &str) -> String {
    let mut chars = text.chars();
    chars.next().map_or(String::new(), |first| first.to_uppercase().to_string() + chars.as_str())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn thousands_are_grouped() {
        let texts = [0, 999, 2_168, 1_000_000].map(grouped);
        assert_eq!(texts, ["0", "999", "2,168", "1,000,000"]);
    }

    #[test]
    fn clocks() {
        assert_eq!(
            (clock(65.9), clock(3_605.0), clock(-1.0)),
            ("1:05".into(), "1:00:05".into(), "0:00".into())
        );
    }

    #[test]
    fn times_are_read_and_worded() {
        assert_eq!(unix_time("1970-01-01T00:00:00+00:00"), Some(0.0));
        assert_eq!(unix_time("2024-02-29T13:30:00.500+01:30"), Some(1_709_208_000.5));
        assert_eq!(unix_time("2026-12-19T19:06:56Z"), Some(1_797_707_216.0));
        assert_eq!(unix_time("yesterday"), None);
        for day in ["1970-01-01", "2000-02-29", "2024-03-01", "2026-12-31", "2100-01-01"] {
            assert_eq!(date(unix_time(&format!("{day}T23:59:59Z")).unwrap()), day);
        }
        assert_eq!(ago(125.0).as_deref(), Some("2 minutes ago"));
        assert_eq!(ago(3_700.0).as_deref(), Some("1 hour ago"));
        assert_eq!(ago(700_000.0), None);
        assert_eq!((took(0.2), took(200.0)), ("less than a second".into(), "3 min 20 s".into()));
    }

    #[test]
    fn days_have_a_date() {
        let months = &cpui::Locale::en().months;
        assert_eq!(day_title("Monday", "2026-12-07", months), "Monday 7 December");
        assert_eq!(day_title("Monday", "2026-00-07", months), "Monday 2026-00-07");
    }

    #[test]
    fn days_have_names() {
        assert_eq!(long_day("2026-12-14"), "Monday 14 December");
        assert_eq!([long_day("2026-13-14"), long_day("soon")], ["2026-13-14", "soon"]);
        assert_eq!([40, 65, 3_600, 3_900].map(short_time), ["40 s", "1 min", "1 h", "1 h 5 min"]);
    }

    #[test]
    fn long_times() {
        let words = [40, 65, 3_900, 7_260, 100_000].map(long_time);
        assert_eq!(words, ["40 s", "1 min", "1 hour 5 min", "2 hours 1 min", "27 hours"]);
    }

    #[test]
    fn keys_become_words() {
        assert_eq!(words("failed_downloads"), "Failed downloads");
        assert_eq!(words("total_mib"), "Size in MB");
        assert_eq!(words("My_Mix"), "My_Mix");
    }
}
