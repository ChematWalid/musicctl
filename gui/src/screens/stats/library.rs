//! What the library is made of: genres, decades, and how complete its tags are.

use cpui::Ui;
use serde_json::Value;

use super::rank;
use crate::components::link_text::Words;
use crate::components::menus::known::Known;
use crate::components::stats::{Rank, StatsEvent, finding, ranking};
use crate::state::pipeline::quote;
use crate::state::statistics::{Group, Sections};
use crate::text::{count_plays, count_tracks, words};
use crate::theme::space;

/// The filter for the songs of a genre.
pub fn of_genre(genre: &str) -> String {
    format!("genre={}", quote(genre))
}

/// The same for a decade, such as "1990s".
fn of_decade(decade: &str) -> Option<String> {
    let first: u32 = decade.strip_suffix('s')?.parse().ok()?;
    Some(format!("year>={first} year<{}", first + 10))
}

pub fn library(ui: &mut Ui<'_>, stats: &Sections, known: Known<'_>) -> Option<StatsEvent> {
    let mut event = None;
    let groups = |groups: &[Group], none: &str, filter: fn(&str) -> Option<String>| -> Vec<_> {
        let one = |group: &Group| {
            let unnamed = group.name.is_empty();
            let name = if unnamed { none } else { &group.name };
            let open = if unnamed { None } else { filter(&group.name).map(StatsEvent::Filter) };
            let about = vec![Words::plain(count_plays(group.plays))];
            Rank { open, about, ..rank(name, group.tracks, count_tracks(group.tracks)) }
        };
        groups.iter().map(one).collect()
    };
    if let Some(first) = stats.genres.iter().find(|group| !group.name.is_empty()) {
        let sentence = format!("{} is your biggest genre", first.name);
        let more = format!("{}, played {} times.", count_tracks(first.tracks), first.plays);
        finding(ui, None, &sentence, &[Words::plain(more)]);
    }
    ui.row().w_fill().gap(space::WIDE).items_start().children(|ui| {
        let genres = groups(&stats.genres, "No genre", |genre| Some(of_genre(genre)));
        event = ranking(ui, "Genres", &genres, None, known);
        event = ranking(ui, "Decades", &groups(&stats.decades, "No year", of_decade), None, known)
            .or(event.take());
    });
    coverage(ui, stats, known);
    event
}

/// How complete the tags are, and what files there are.
///
/// The numbers are shares of all songs, and lists of such shares.
fn coverage(ui: &mut Ui<'_>, stats: &Sections, known: Known<'_>) {
    let share = |name: String, part: &Value| {
        let percent = part["percent"].as_f64()?;
        let about = vec![Words::plain(count_tracks(part["tracks"].as_u64()? as usize))];
        Some(Rank { name, about, amount: percent, shown: format!("{percent:.0}%"), ..Rank::default() })
    };
    let complete: Vec<_> = stats.coverage.iter().filter_map(|(key, part)| share(words(key), part)).collect();
    let parts = |list: &str, key: &str| -> Vec<_> {
        let parts = stats.coverage.get(list).and_then(Value::as_array).map_or(&[][..], Vec::as_slice);
        parts.iter().filter_map(|part| share(part[key].as_str()?.to_owned(), part)).collect()
    };
    ui.row().w_fill().gap(space::WIDE).items_start().children(|ui| {
        ranking(ui, "Songs that have", &complete, Some(100.0), known);
        ui.column().w_fill().gap(space::WIDE).children(|ui| {
            ranking(ui, "File formats", &parts("formats", "format"), Some(100.0), known);
            ranking(ui, "Quality", &parts("bitrates", "kbps"), Some(100.0), known);
        });
    });
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn a_decade_is_a_filter() {
        assert_eq!(of_decade("1990s").as_deref(), Some("year>=1990 year<2000"));
        assert_eq!(of_decade(""), None);
        assert_eq!(of_genre("Hip \"Hop\""), r#"genre="Hip \"Hop\"""#);
    }
}
