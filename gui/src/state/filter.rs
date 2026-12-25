//! What a list is narrowed down to: chosen from menus, or written in musicctl's filter language.

use std::collections::BTreeMap;

use super::library::Track;
use super::pipeline::is;

/// A choice in a menu, and the filter that it stands for.
#[derive(Clone, Copy, Debug, PartialEq)]
pub struct Choice {
    pub name: &'static str,
    filter: &'static str,
}

const fn choice(name: &'static str, filter: &'static str) -> Choice {
    Choice { name, filter }
}

/// A new choice is an entry here.
pub const PLAYS: [Choice; 4] = [
    choice("Never played", "plays:0"),
    choice("Played 1 to 5 times", "plays>=1 plays<=5"),
    choice("Played more than 5 times", "plays>5"),
    choice("Played more than 20 times", "plays>20"),
];

pub const ADDED: [Choice; 4] = [
    choice("Added in the last week", "added<7"),
    choice("Added in the last month", "added<30"),
    choice("Added in the last year", "added<365"),
    choice("Added more than a year ago", "added>=365"),
];

#[derive(Clone, Debug, Default, PartialEq)]
pub struct Filter {
    pub genre: Option<String>,
    /// Its first year.
    pub decade: Option<u32>,
    pub plays: Option<Choice>,
    pub added: Option<Choice>,
    pub in_no_playlist: bool,
    /// Written by the user, in the language of `musicctl query`.
    pub text: String,
    /// What is typed instead of `text` and not used yet, as half of a filter is a mistake.
    pub typed: Option<String>,
}

impl Filter {
    /// Uses what is typed.
    pub fn use_typed(&mut self) {
        self.text = self.typed.take().unwrap_or_else(|| std::mem::take(&mut self.text));
    }

    /// One in the words of the filter language.
    pub fn written(text: String) -> Filter {
        Filter { text, ..Filter::default() }
    }

    /// All of it in the filter language; empty when everything passes.
    ///
    /// The text is in brackets: it may have an `OR`, which is only about itself.
    pub fn expression(&self) -> String {
        let text = self.text.trim();
        let mut parts: Vec<String> = Vec::new();
        parts.extend(self.genre.as_ref().map(|genre| is("genre", genre)));
        parts.extend(self.decade.map(|from| format!("year>={from} year<{}", from + 10)));
        parts.extend([self.plays, self.added].into_iter().flatten().map(|chosen| chosen.filter.into()));
        parts.extend(self.in_no_playlist.then(|| "playlist=\"\"".into()));
        if parts.is_empty() {
            return text.to_owned();
        }
        parts.extend((!text.is_empty()).then(|| format!("({text})")));
        parts.join(" ")
    }

    /// The same for people.
    pub fn in_words(&self) -> String {
        let text = self.text.trim();
        let mut parts: Vec<String> = Vec::new();
        parts.extend(self.genre.clone());
        parts.extend(self.decade.map(decade_name));
        parts.extend([self.plays, self.added].into_iter().flatten().map(|chosen| chosen.name.to_lowercase()));
        parts.extend(self.in_no_playlist.then(|| "in no playlist".into()));
        parts.extend((!text.is_empty()).then(|| text.to_owned()));
        parts.join(", ")
    }

    /// How many conditions there are.
    pub fn count(&self) -> usize {
        let conditions = [
            self.genre.is_some(),
            self.decade.is_some(),
            self.plays.is_some(),
            self.added.is_some(),
            self.in_no_playlist,
            !self.text.trim().is_empty(),
        ];
        conditions.into_iter().filter(|&is_set| is_set).count()
    }
}

/// `1990s`.
pub fn decade_name(from: u32) -> String {
    format!("{from}s")
}

/// What the songs of a list have, to choose from.
#[derive(Clone, Debug, Default, PartialEq)]
pub struct Facets {
    /// By name.
    pub genres: Vec<String>,
    /// The first year of each decade, the latest first.
    pub decades: Vec<u32>,
}

impl Facets {
    /// Genres are kept by how musicctl compares them, so that "Pop" and "pop" are one.
    pub fn of(tracks: &[Track]) -> Facets {
        let mut genres = BTreeMap::new();
        for genre in tracks.iter().map(|track| &track.genre) {
            if !genre.is_empty() {
                genres.entry(genre.to_lowercase()).or_insert_with(|| genre.clone());
            }
        }
        let mut decades: Vec<_> = tracks.iter().filter_map(|t| t.year).map(|year| year / 10 * 10).collect();
        decades.sort_unstable_by(|a, b| b.cmp(a));
        decades.dedup();
        Facets { genres: genres.into_values().collect(), decades }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn choices_and_text_make_one_filter() {
        let mut filter = Filter { text: " rap OR jazz ".into(), ..Filter::default() };
        assert_eq!((filter.expression().as_str(), filter.count()), ("rap OR jazz", 1));
        filter = Filter {
            genre: Some("Hip-Hop".into()),
            decade: Some(1990),
            plays: Some(PLAYS[0]),
            added: Some(ADDED[1]),
            in_no_playlist: true,
            ..filter
        };
        let whole = "genre=\"Hip-Hop\" year>=1990 year<2000 plays:0 added<30 playlist=\"\" (rap OR jazz)";
        assert_eq!((filter.expression().as_str(), filter.count()), (whole, 6));
        let words = "Hip-Hop, 1990s, never played, added in the last month, in no playlist, rap OR jazz";
        assert_eq!(filter.in_words(), words);
        assert_eq!((Filter::default().expression().as_str(), Filter::default().count()), ("", 0));
    }

    #[test]
    fn facets_are_what_the_songs_have() {
        let track = |genre: &str, year| Track { genre: genre.into(), year, ..Track::default() };
        let tracks = [
            track("Rock", Some(1999)),
            track("jazz", Some(2003)),
            track("Jazz", Some(2009)),
            track("", None),
            track("7\" mix", None),
        ];
        let facets = Facets::of(&tracks);
        assert_eq!(
            (facets.genres, facets.decades),
            (vec!["7\" mix".into(), "jazz".into(), "Rock".into()], vec![2000, 1990])
        );
    }
}
