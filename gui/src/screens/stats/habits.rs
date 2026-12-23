//! When music was played: days in a row, months, and what was forgotten.

use cpui::Ui;

use super::{rank, song_thing, split};
use crate::components::link_text::{Words, artist_words};
use crate::components::menus::known::Known;
use crate::components::stats::{Rank, StatsEvent, finding, ranking};
use crate::state::covers::Covers;
use crate::state::statistics::{Sections, Streaks};
use crate::text::count_plays;
use crate::theme::size;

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

pub fn habits(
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
